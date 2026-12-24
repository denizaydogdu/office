"""Tests for bin/credit_limits.py (the office's limits on the API credit and its totals) and the ledger's reliability
(docs/developer/budgets.md). No paid call: the fake SDK and key of test/fakes.py, as in test_api_kredisi.py."""
import contextlib
import io
import json
import os
import sys
import threading
import unittest
from datetime import datetime, timedelta
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bin"))
sys.path.insert(0, HERE)
import api_kredisi as api  # noqa: E402
import ayarlar  # noqa: E402
import credit_limits as cl  # noqa: E402
import dispatcher  # noqa: E402
import jobs  # noqa: E402
import muhasebe  # noqa: E402
import names  # noqa: E402
import ofis  # noqa: E402
import pricing  # noqa: E402
import records  # noqa: E402
import test_api_kredisi  # noqa: E402

A = names.CONFIG.API_CREDIT
K = names.RECORD_KEYS
S = names.STATUS
JOB = names.OUTPUT_KEYS.JOB
WED = datetime(2026, 12, 16, 12, 0, 0)  # a Wednesday


class FakeCeo:
    def __init__(self):
        self.sent = []

    def enqueue(self, text, key):
        self.sent.append((key, text))
        return "queued"


class Base(test_api_kredisi.Base):
    def setUp(self):
        super().setUp()
        self.cfg[A][A.EXPIRES] = ""
        self.cfg[names.CONFIG.MAX_RUNNING_PER_PROJECT] = 5
        self.told = FakeCeo()

    def limit(self, day=None, week=None, month=None):
        self.cfg[A].update({A.DAILY_LIMIT_USD: day, A.WEEKLY_LIMIT_USD: week, A.MONTHLY_LIMIT_USD: month})

    def book(self, usd, when, name="ceo", **kw):
        self.n = getattr(self, "n", 0) + 1
        self.assertTrue(api.defter_ekle(self.durum, name, self.n, "", usd, when, **kw))

    def check(self, now):
        return cl.CreditLimits(lambda: self.cfg, self.durum, self.told, now=lambda: now).check()

    def card(self):
        return cl._load(self.durum)["card"].get("note")

    def card_text(self, note):
        import model_secimi
        with open(model_secimi.decision_path(self.vault, note), encoding="utf-8") as f:
            return f.read()

    def answer(self, text, now=None):
        out, err = io.StringIO(), io.StringIO()
        code = ofis.main(["ofis.py", "cevapla", self.card(), text], cfg=self.cfg, durum_dir=self.durum,
                         claude_bin=self.fake.path, now=lambda: now or datetime.now(), out=out, err=err, cwd=self.alistirma)
        self.assertEqual(code, 0, err.getvalue())
        return json.loads(out.getvalue())

    def queued(self, name):
        return jobs.load(self.vault, name).meta[names.FM_KEYS.STATUS] == S.QUEUED


class StatusTest(Base):
    def test_no_limit_no_work(self):
        self.book(500, WED)
        self.assertEqual(cl.status(self.cfg, self.durum, WED), [])
        self.assertEqual(self.check(WED), [])
        self.assertIsNone(cl.hold_reason(self.cfg, self.durum, WED))

    def test_periods_start_at_midnight_on_monday_and_on_the_first(self):
        self.limit(day=10, week=10, month=10)
        for when, usd in ((datetime(2026, 11, 30, 23, 59), 1), (datetime(2026, 12, 1, 0, 0), 2),
                          (datetime(2026, 12, 13, 23, 59), 4), (datetime(2026, 12, 14, 0, 0), 8),
                          (datetime(2026, 12, 15, 23, 59, 59), 16), (datetime(2026, 12, 16, 0, 0), 32)):
            self.book(usd, when)
        used = {r["period"]: r["used"] for r in cl.status(self.cfg, self.durum, WED)}
        self.assertEqual(used, {"day": 32, "week": 56, "month": 62})

    def test_a_later_period_and_float_rounding(self):
        self.limit(day=1)
        self.book(50, WED + timedelta(days=1))  # a clock set back: it belongs to its own day
        for _ in range(10):
            self.book(0.1, WED)
        [row] = cl.status(self.cfg, self.durum, WED)
        self.assertEqual((row["used"], row["full"]), (1.0, True))
        self.assertEqual(cl.totals(self.cfg, self.durum, WED)["periods"][0]["usd"], 1.0)

    def test_counting_starts_when_the_limit_is_set(self):
        self.limit(month=60)
        self.book(100, datetime(2026, 12, 8))
        self.cfg[A][A.LIMITS_SINCE] = datetime(2026, 12, 10).astimezone().isoformat()
        self.book(5, datetime(2026, 12, 11))
        [row] = cl.status(self.cfg, self.durum, WED)
        self.assertEqual((row["used"], row["full"]), (5, False))

    def test_a_job_that_left_the_credit_counts_only_its_credit_part(self):
        self.limit(day=10)
        name = self.add()[JOB]
        self.book(1.5, WED, name)
        records.update(self.durum, name, {K.BILLING: api.ABONELIK, K.SPENT_USD: "9"}, create=False)
        self.assertEqual(cl.status(self.cfg, self.durum, WED)[0]["used"], 1.5)


class GateTest(Base):
    def test_a_full_limit_holds_only_credit_jobs_and_never_moves_them(self):
        self.limit(day=1)
        self.book(1, datetime.now())
        name = self.add()[JOB]
        self.assertIn("sınırı doldu", self.cli("baslat", name, ok=False))
        self.assertTrue(self.queued(name))
        self.assertEqual(records.load(self.durum, name)[K.BILLING], api.API)
        info = dispatcher.queue_info(self.cfg, self.vault, self.durum)[name]
        self.assertIn("$1.00 / $1.00", info["credit_wait"])
        self.assertIn("$1.00 / $1.00", dispatcher.waiting_text(self.durum, jobs.load(self.vault, name), self.cfg))
        other = self.add(api_flag=False)[JOB]
        self.cli("baslat", other)
        self.assertFalse(self.queued(other))

    def test_the_dispatcher_passes_over_a_held_job(self):
        self.limit(day=1)
        self.book(1, datetime.now())
        held, free = self.add()[JOB], self.add(api_flag=False)[JOB]
        started = []
        d = dispatcher.Dispatcher(self.cfg, self.durum, self.told, started.append, log=io.StringIO())
        self.assertEqual(d.run_once(), [free])
        self.assertEqual(started, [free])
        self.assertTrue(self.queued(held))

    def test_two_starts_never_take_the_last_share(self):
        self.sdk.flag("yavas")
        self.limit(day=1)
        names_ = [self.add()[JOB], self.add()[JOB]]
        barrier, refused = threading.Barrier(2), []

        def go(name):
            barrier.wait()
            try:
                ofis.start_job(self.cfg, name, self.durum, self.fake.path)
            except dispatcher.LimitReached as e:
                refused.append(str(e))
        with self.starter(go) as run:
            run(names_)
        self.assertEqual(len(refused), 1, refused)
        self.assertEqual(sorted(self.queued(n) for n in names_), [False, True])
        for n in names_:
            self.cli("iptal", n)

    @contextlib.contextmanager
    def starter(self, go):
        def run(items):
            threads = [threading.Thread(target=go, args=(i,)) for i in items]
            for t in threads:
                t.start()
            for t in threads:
                t.join(60)
        yield run

    def test_a_job_between_its_gate_and_its_first_run_holds_its_budget(self):
        self.limit(day=1)
        name = self.add()[JOB]
        jobs.update(self.vault, name, status=S.STARTING)
        reason = cl.hold_reason(self.cfg, self.durum)
        self.assertEqual((reason["full"], reason["reserved"]), (False, 1.5))


    def test_corrections_and_jobs_leaving_the_credit_are_not_held(self):
        self.limit(day=1)
        self.book(1, datetime.now())
        name = self.add()[JOB]
        job = jobs.load(self.vault, name)
        with self.assertRaises(dispatcher.LimitReached):
            dispatcher.start_gate(self.cfg, self.durum, resume=True)(job)
        dispatcher.start_gate(self.cfg, self.durum, resume=True, correction=True)(job)
        for state in (api.SORULDU, api.GERI_DONUS):
            records.update(self.durum, name, {K.SDK_STATE: state}, create=False)
            dispatcher.start_gate(self.cfg, self.durum, resume=True)(job)

    def test_a_resumed_job_holds_its_budget_until_its_run_starts(self):
        self.limit(day=1)
        name = self.add()[JOB]
        jobs.update(self.vault, name, status=S.RUNNING)
        records.update(self.durum, name, {K.SDK_STATE: api.BEKLIYOR, K.SPENT_USD: "0.4"}, create=False)
        self.assertIsNone(cl.hold_reason(self.cfg, self.durum))  # idle: it holds nothing
        ofis.write_json_atomic(os.path.join(self.durum, names.STATE_DIRS.OUTBOX), "1-devam.json", {"id": "devam", "is": name})
        self.assertEqual(cl.hold_reason(self.cfg, self.durum)["reserved"], 1.1)


class CardTest(Base):
    def test_notices_once_and_one_card(self):
        self.limit(day=10)
        self.book(8, WED)
        self.assertEqual(self.check(WED), [("day", "80")])
        self.assertEqual(self.check(WED), [])
        self.assertIsNone(self.card())
        self.book(2, WED)
        self.assertEqual(self.check(WED), [("day", "100")])
        note = self.card()
        self.assertIn("$10.00 / $10.00", self.card_text(note))
        self.assertIn("günlük $20.00", self.card_text(note))
        self.assertEqual(self.check(WED), [])
        self.assertEqual(self.card(), note)
        self.assertEqual(len(self.told.sent), 2)

    def test_wait_keeps_the_jobs_and_asks_again_only_in_the_next_period(self):
        now = datetime.now()
        self.limit(day=1)
        self.book(1, now)
        self.check(now)
        name, note = self.add()[JOB], self.card()
        self.assertEqual(self.answer("A")["credit_limit"]["choice"], "A")
        self.check(now)
        self.assertEqual(self.card(), note)
        self.assertIsNotNone(cl.hold(self.cfg, self.durum, jobs.load(self.vault, name), now))
        self.assertIsNone(cl.hold(self.cfg, self.durum, jobs.load(self.vault, name), now + timedelta(days=1)))

    def test_raise_is_for_this_period_only_and_asks_again_when_used_up(self):
        now = datetime.now()
        self.limit(day=1)
        self.book(1, now)
        self.check(now)
        first = self.card()
        self.assertEqual(self.answer("B")["credit_limit"]["raised"], {"day": 2.0})
        self.assertEqual(cl.status(self.cfg, self.durum, now)[0]["limit"], 2.0)
        self.assertEqual(cl.status(self.cfg, self.durum, now + timedelta(days=1))[0]["limit"], 1.0)
        self.book(1, now)
        self.assertEqual(self.check(now), [("day", "100")])
        self.assertNotEqual(self.card(), first)
        self.assertEqual(self.answer("B")["credit_limit"]["raised"], {"day": 3.0})

    def test_a_changed_or_reset_limit_ends_the_raise(self):
        now = datetime.now()
        self.limit(day=1)
        self.cfg[A][A.LIMITS_SINCE] = (now - timedelta(minutes=5)).astimezone().isoformat()
        self.book(1, now)
        self.check(now)
        self.answer("B")
        self.assertEqual(cl.status(self.cfg, self.durum, now)[0]["limit"], 2.0)
        self.limit(day=1.5)
        self.assertEqual(cl.status(self.cfg, self.durum, now)[0]["limit"], 1.5)
        self.limit(day=1)
        self.cfg[A][A.LIMITS_SINCE] = (now - timedelta(minutes=1)).astimezone().isoformat()  # removed and set again
        self.assertEqual(cl.status(self.cfg, self.durum, now)[0]["limit"], 1.0)

    def test_a_late_subscription_answer_moves_nothing(self):
        now = datetime.now()
        self.limit(day=1)
        self.book(1, now)
        self.check(now)
        name = self.add()[JOB]
        out = cl.answer(self.cfg, self.durum, "C", now + timedelta(days=1))
        self.assertEqual((out["moved"], out["expired"]), ([], True))
        self.assertEqual(records.load(self.durum, name)[K.BILLING], api.API)

    def test_an_unknown_choice_leaves_the_card_open(self):
        now = datetime.now()
        self.limit(day=1)
        self.book(1, now)
        self.check(now)
        cl.answer(self.cfg, self.durum, "", now)
        self.assertEqual(cl.answer(self.cfg, self.durum, "B", now)["raised"], {"day": 2.0})

    def test_a_repeated_answer_raises_once_and_only_to_the_shown_amount(self):
        now = datetime.now()
        self.limit(day=1)
        self.book(1, now)
        self.check(now)
        self.cfg[A][A.DAILY_LIMIT_USD] = 1.5  # changed after the card was written
        self.assertEqual(cl.answer(self.cfg, self.durum, "B", now)["raised"], {"day": 2.0})
        self.assertTrue(cl.answer(self.cfg, self.durum, "B", now)["already"])
        self.assertEqual(cl.status(self.cfg, self.durum, now)[0]["limit"], 2.0)

    def test_an_answer_cut_before_the_card_was_marked_can_be_given_again(self):
        now = datetime.now()
        self.limit(day=1)
        self.book(1, now)
        self.check(now)
        cl.answer(self.cfg, self.durum, "B", now)  # then the office stopped: the card is still pending
        self.assertTrue(self.answer("B")["credit_limit"]["already"])
        self.assertEqual(cl.status(self.cfg, self.durum, now)[0]["limit"], 2.0)

    def test_a_changed_or_second_full_limit_replaces_the_open_card(self):
        self.limit(day=2, week=3)
        self.book(2, WED)
        self.check(WED)
        first = self.card()
        self.book(1, WED)
        self.check(WED)
        second = self.card()
        self.assertNotEqual(first, second)
        self.assertIn(f"status: {names.CARD_STATUS.CLOSED}", self.card_text(first))
        self.assertIn("haftalık $6.00", self.card_text(second))
        self.limit(day=2.5, week=3)
        self.check(WED)
        self.assertIn("günlük $5.00", self.card_text(self.card()))

    def test_subscription_moves_the_queued_credit_jobs(self):
        now = datetime.now()
        self.limit(day=1)
        self.book(1, now)
        self.check(now)
        name = self.add()[JOB]
        self.assertEqual(self.answer("C")["credit_limit"]["moved"], [jobs.stem(name)])
        self.assertEqual(records.load(self.durum, name)[K.BILLING], api.ABONELIK)
        first = self.card()
        self.check(now)
        self.assertEqual(self.card(), first)  # nothing waits: no new question
        self.add()
        self.check(now)
        self.assertNotEqual(self.card(), first)

    def test_only_a_bare_option_acts_and_the_card_keeps_waiting(self):
        now = datetime.now()
        self.limit(day=1)
        self.book(1, now)
        self.check(now)
        name = self.add()[JOB]
        for text in ("yirmi dolar yapalım", "evet", "B) ama yalnız 3 dolar", "C - hayır, önce sor"):
            err = self.cli("cevapla", self.card(), text, ok=False)
            self.assertIn("still waits", err)
        self.assertEqual(records.load(self.durum, name)[K.BILLING], api.API)
        self.assertEqual(cl.status(self.cfg, self.durum, now)[0]["limit"], 1.0)
        [line] = [o for o in jobs.question_options(jobs.parse(self.card_text(self.card()))[2]) if o["kod"] == "B"]
        self.assertEqual(self.answer(f"B) {line['metin']}")["credit_limit"]["raised"], {"day": 2.0})

    def test_an_open_card_closes_when_the_limit_no_longer_holds(self):
        self.limit(day=1)
        self.book(1, WED)
        self.check(WED)
        note = self.card()
        self.limit(day=5)
        self.check(WED)
        self.assertIsNone(self.card())
        self.assertIn(f"status: {names.CARD_STATUS.CLOSED}", self.card_text(note))


class LedgerTest(Base):
    def test_one_shot_calls_together_never_take_the_last_share(self):
        self.cfg[A][A.TOTAL_USD] = 0.5
        argv = ["claude", "-p", "--output-format", "json", "--max-budget-usd", "0.4", "soru"]
        barrier, got = threading.Barrier(4), []

        def go():
            barrier.wait()
            got.append(api.tek_argv(self.cfg, self.durum, argv, "hakem") != argv)
        threads = [threading.Thread(target=go) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        self.assertEqual(sorted(got), [False, False, False, True])

    def test_a_job_and_the_ceo_never_take_the_same_share(self):
        self.cfg[A][A.TOTAL_USD] = 1.6
        api.rezerv_yaz(self.durum, "ceo-1", 1.6, pid=os.getpid())  # what ceo_baslat holds under the lock
        name, _ = self.start()  # needs $1.50
        self.assertEqual(records.load(self.durum, name)[K.BILLING], api.ABONELIK)

    def test_a_stop_between_the_ledger_line_and_the_reservation_counts_once(self):
        api.rezerv_yaz(self.durum, "tek-1", 0.4, pid=99999999, **{"is": "tek:hakem", "n": 7, "oturum": ""})
        api.defter_ekle(self.durum, "tek:hakem", 7, "", 0.1)  # booked; the server stopped before rezerv_sil
        self.assertEqual(api.rezerv_kurtar(self.durum), 1)
        self.assertEqual([e["usd"] for e in api.defter(self.durum)], [0.1])
        self.assertEqual(api.rezervler(self.durum), 0)

    def test_settling_a_dead_run_races_with_its_late_result(self):
        req = {"rezerv": "tek-1", "n": 7, "kaynak": "hakem", "butce": 0.4, "model": "sonnet"}
        api.rezerv_yaz(self.durum, "tek-1", 0.4, pid=99999999, **{"is": "tek:hakem", "n": 7, "oturum": ""})
        threads = [threading.Thread(target=api.rezerv_kurtar, args=(self.durum,)),
                   threading.Thread(target=api.tek_defter, args=(self.durum, req, {"usd": 0.1}, self.alistirma))]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        self.assertEqual(len(api.defter(self.durum)), 1)

    def test_a_half_written_line_loses_only_itself(self):
        self.book(1, WED)
        with open(api._ledger_path(self.durum), "a", encoding="utf-8") as f:
            f.write('{"is": "ceo", "n": 9, "us')
        self.book(2, WED)
        broken = []
        self.assertEqual([e["usd"] for e in api.defter(self.durum, broken)], [1, 2])
        self.assertEqual(broken, [2])
        self.assertEqual(cl.totals(self.cfg, self.durum, WED)["broken_lines"], 1)

    def test_a_write_cut_inside_a_character(self):
        self.book(1, WED)
        with open(api._ledger_path(self.durum), "ab") as f:
            f.write('{"is": "ş'.encode()[:-1])
        self.book(2, WED)
        broken = []
        self.assertEqual([e["usd"] for e in api.defter(self.durum, broken)], [1, 2])
        self.assertEqual(broken, [2])

    def test_lines_carry_basis_project_and_model(self):
        name, _ = self.start()
        self.wait(name)
        [entry] = api.defter(self.durum)
        self.assertEqual((entry["basis"], entry["project"], entry["model"]), (api.MEASURED, "alistirma", "sonnet"))
        api.tek_defter(self.durum, {"n": 3, "kaynak": "hakem", "butce": 0.4}, {}, "relative")
        self.assertEqual(api.defter(self.durum)[-1]["basis"], api.MEASURED)  # nothing ran: measured as nothing
        with mock.patch.object(api, "_oturum_olcumu", return_value=(0.0, 2)):
            api.tek_defter(self.durum, {"n": 4, "kaynak": "hakem", "butce": 0.4}, {"oturum": "x"}, self.alistirma)
        self.assertEqual([api.defter(self.durum)[-1][k] for k in ("basis", "usd")], [api.RESERVED, 0.4])


class PricesTest(unittest.TestCase):
    def test_new_models_and_snapshots(self):
        full = {"input_tokens": 1_000_000, "output_tokens": 1_000_000, "cache_read_input_tokens": 1_000_000}
        self.assertAlmostEqual(pricing.call_cost("claude-opus-5-6", full)["total"], 24.20)
        self.assertAlmostEqual(pricing.call_cost("claude-sonnet-5-6", full)["total"], 12.10)
        self.assertEqual(pricing.call_cost("claude-opus-5-6-20261201", full), pricing.call_cost("claude-opus-5-6", full))

    def test_a_newer_model_never_gets_an_older_price_and_is_named_once(self):
        with contextlib.redirect_stderr(io.StringIO()) as err, mock.patch.object(pricing, "_unpriced", set()):
            for _ in range(3):
                self.assertIsNone(pricing.call_cost("claude-opus-5-9", {"input_tokens": 5}))
            pricing.call_cost("<synthetic>", {})
            self.assertEqual(pricing.unpriced_models(), ["claude-opus-5-9"])
        self.assertEqual(err.getvalue().count("claude-opus-5-9"), 1)


class TotalsTest(Base):
    def test_totals(self):
        old = self.add()[JOB]
        self.book(3, WED, old, basis=api.RESERVED, project="blog", model="claude-opus-5-5")
        self.book(1, WED - timedelta(days=1), old, project="blog", model="opus")
        self.book(2, WED)
        self.book(0.5, WED, "tek:hakem", model="sonnet")
        self.book(7, WED - timedelta(days=10), "z.md", project="alistirma", model="haiku")
        self.limit(day=10)
        t = cl.totals(self.cfg, self.durum, WED)
        day, week, month = t["periods"]
        self.assertEqual([day[k] for k in ("usd", "job", "ceo", "other", "unknown", "limit")], [5.5, 3, 2, 0.5, 3, 10])
        self.assertEqual((week["usd"], month["usd"], month["limit"]), (6.5, 13.5, None))
        self.assertEqual([(p["name"], p["usd"]) for p in t["projects"]],
                         [("alistirma", 7), ("blog", 4), ("CEO", 2), (cl.OTHER, 0.5)])
        self.assertEqual([(p["name"], p["usd"]) for p in t["models"]],
                         [("haiku", 7), ("opus", 4), ("CEO", 2), ("sonnet", 0.5)])
        self.assertEqual([(i["note"], i["usd"], i["unknown"]) for i in t["top"]], [(old, 4, True)])

    def test_an_old_line_takes_project_and_model_from_the_record(self):
        name = self.add()[JOB]
        with open(api._ledger_path(self.durum), "a", encoding="utf-8") if os.path.isdir(
                os.path.dirname(api._ledger_path(self.durum))) else self.ledger() as f:
            f.write(json.dumps({"is": name, "n": 1, "oturum": "", "usd": 1, "zaman": "2026-12-16T10:00:00"}) + "\n")
        t = cl.totals(self.cfg, self.durum, WED)
        self.assertEqual((t["projects"][0]["name"], t["models"][0]["name"]), ("alistirma", "sonnet"))

    def ledger(self):
        os.makedirs(os.path.dirname(api._ledger_path(self.durum)))
        return open(api._ledger_path(self.durum), "a", encoding="utf-8")

    def test_the_console_difference(self):
        self.book(1, WED)
        cl.note_reading(self.durum, 50, WED)
        self.assertIsNone(cl.totals(self.cfg, self.durum, WED)["console"])
        self.book(4, WED)
        cl.note_reading(self.durum, 45.5, WED + timedelta(days=1))
        self.assertEqual(cl.totals(self.cfg, self.durum, WED)["console"],
                         {"from": "2026-12-16", "to": "2026-12-17", "charged": 4.5, "booked": 4.0})
        cl.note_reading(self.durum, 100, WED + timedelta(days=2))  # credit was added
        self.assertIsNone(cl.totals(self.cfg, self.durum, WED)["console"])

    def test_the_accounting_card_keeps_real_money_apart(self):
        self.book(2, WED)
        out = muhasebe.ozet(self.vault, [], now=WED.astimezone(), tz="Europe/Istanbul", durum_dir=self.durum, cfg=self.cfg)
        self.assertEqual(out["bugun"]["usd"], 0)
        self.assertEqual(out["credit"]["periods"][0]["usd"], 2)
        self.assertEqual(out["week_usage_top"], [])
        self.assertIn("unpriced_models", out)

    def test_a_running_credit_job_is_not_subscription_usage(self):
        name = self.add()[JOB]
        records.update(self.durum, name, {K.SDK_STATE: api.CALISIYOR, K.SPENT_USD: "3"}, create=False)
        items = [{"not": n, "usd": 3.0, "tarih": "2026-12-16", "baslik": n, "proje": "p"} for n in (name, "b.md")]
        top = muhasebe._abonelik_haftasi(items, "2026-12-14", "2026-12-16", self.durum)
        self.assertEqual([i["note"] for i in top], ["b.md"])


class SettingsTest(Base):
    def setUp(self):
        super().setUp()
        self.path = os.path.join(self.base, "office.json")
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.cfg, f)

    def save(self, **limits):
        ayarlar.islem(self.path, self.durum, {"islem": "genel", "api_kredisi_sinirlar": limits})
        with open(self.path, encoding="utf-8") as f:
            return json.load(f)[A]

    def test_save_change_and_clear(self):
        block = self.save(day=10, week=30, month=60)
        since = block[A.LIMITS_SINCE]
        self.assertEqual([block[k] for k in cl.KEYS.values()], [10, 30, 60])
        self.assertEqual(cl.limits({A: block}), {"day": 10, "week": 30, "month": 60})
        block = self.save(day=20, week=None)
        self.assertEqual((cl.limits({A: block}), block[A.LIMITS_SINCE]), ({"day": 20}, since))
        self.assertEqual(ayarlar.api_kredisi_ozet({A: block}, self.durum)["sinirlar"], {"day": 20})
        self.assertNotIn(A.LIMITS_SINCE, self.save())

    def test_bad_values_are_refused(self):
        for bad in ({"day": 0}, {"day": -1}, {"day": "10"}, {"day": True}, {"year": 5}, []):
            with self.assertRaises(ayarlar.Hata):
                ayarlar.islem(self.path, self.durum, {"islem": "genel", "api_kredisi_sinirlar": bad})


if __name__ == "__main__":
    unittest.main()
