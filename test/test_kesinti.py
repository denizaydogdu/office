"""The office stopped at a bad moment: nothing is sent, run or asked twice, and a damaged record is never passed over.

A stop is a BaseException the code under test does not catch; the "restarted" office is a new object on the same files.
"""
import glob
import io
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bin"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import akis  # noqa: E402
import ceo  # noqa: E402
import channel  # noqa: E402
import durable  # noqa: E402
import fakes  # noqa: E402
import jobs  # noqa: E402
import names  # noqa: E402
import paralel  # noqa: E402
import postoffice  # noqa: E402
import records  # noqa: E402
import test_akis  # noqa: E402
import test_ceo  # noqa: E402
import test_paralel  # noqa: E402
import test_postoffice  # noqa: E402

K, S = names.RECORD_KEYS, names.STATUS
part = test_paralel.part


class Stopped(BaseException):
    """The server process ends here."""


def stop_after(real):
    def run(*args, **kw):
        real(*args, **kw)
        raise Stopped
    return run


def empty(path):
    with open(path, "w", encoding="utf-8"):
        pass


def restart(t):
    kw = {"clock": lambda: t.t, "sleep": lambda s: None, "find_attempts": 3}
    t.ceo = ceo.CeoController(t.cli, t.root, "ofis-ceo", t.durum, t.projects_dir, **kw)
    t.po = postoffice.PostOffice(t.cfg, t.cli, t.ceo, t.durum, t.projects_dir, now=lambda: test_akis.NOW,
                                 channel_kwargs=kw, log=io.StringIO(), clock=lambda: t.t)


class DeliveryTest(unittest.TestCase):
    record, make = test_ceo.CeoTest.record, test_ceo.CeoTest.make

    def setUp(self):
        test_ceo.CeoTest.setUp(self)
        self.addCleanup(self.tmp.cleanup)
        self.record()
        self.idle()

    def idle(self):
        self.fake.set_agents([fakes.agent("ofis-ceo", self.root, test_ceo.SID, "idle")])

    def sent(self, text):
        return sum(1 for c in self.fake.calls() if "--resume" in c["args"] and text in c["args"][-1])

    def restarted(self):
        self.t += 600
        self.idle()
        self.ctl = self.make()

    def test_a_message_is_not_sent_again_when_the_office_stopped_right_after_it(self):
        self.ctl.enqueue("[Owner · office page]\nblog işini başlat", "k1")
        with mock.patch.object(self.ctl, "_send", stop_after(self.ctl._send)), self.assertRaises(Stopped):
            self.ctl.drain_once()
        self.assertEqual(self.sent("[Owner · office page]"), 1)
        self.restarted()
        self.assertFalse(self.ctl.drain_once())
        self.assertIn("unconfirmed", self.ctl.last_error)
        self.assertTrue(self.ctl.was_sent("k1"))
        notice, = self.ctl.queue()
        self.assertIn("> blog işini başlat", notice["text"])
        self.assertIn("> (office page)", notice["text"])
        self.assertNotIn("Owner ·", notice["text"], "the quote cannot pass for a prompt of the owner")
        self.assertTrue(self.ctl.drain_once())
        self.assertEqual((self.sent("[Owner · office page]"), self.sent("ulaşıp ulaşmadığı bilinmiyor")), (1, 1))
        self.assertEqual(self.ctl.queue(), [])

    def test_a_stop_after_the_delivery_was_recorded_asks_nothing(self):
        self.ctl.enqueue("bir", "k1")
        with mock.patch.object(self.ctl, "_clear_sending", side_effect=Stopped), self.assertRaises(Stopped):
            self.ctl.drain_once()
        self.restarted()
        self.ctl.enqueue("iki", "k2")
        self.assertTrue(self.ctl.drain_once())
        self.assertEqual((self.sent("bir"), self.sent("iki"), self.ctl.queue()), (1, 1, []))

    def test_a_stop_between_the_queue_and_the_sent_log_keeps_the_key(self):
        self.ctl.enqueue("bir", "k1")
        with mock.patch.object(self.ctl, "_log_sent", side_effect=Stopped), self.assertRaises(Stopped):
            self.ctl.drain_once()
        self.restarted()
        self.ctl.enqueue("iki", "k2")
        self.assertTrue(self.ctl.drain_once())
        self.assertEqual(self.ctl.enqueue("bir", "k1"), "duplicate")
        self.assertEqual(self.sent("bir"), 1)

    def test_an_interrupted_answer_names_its_card(self):
        self.ctl._interrupted({"id": "x", "text": "[Owner · decision answer] 2026-11-11-blog-soru.md\nA"})
        self.assertIn("> (decision answer: 2026-11-11-blog-soru.md)\n> A\n", self.ctl.queue()[0]["text"])

    def test_an_error_before_claude_was_asked_is_tried_again(self):
        self.ctl.enqueue("bir", "k1")
        with mock.patch.object(durable, "sync_folder", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.ctl.drain_once()
        with mock.patch.object(self.ctl, "_record_instructions_once", side_effect=OSError("disk full")), \
                self.assertRaises(OSError):
            self.ctl.drain_once()
        self.assertEqual(self.sent("bir"), 0)
        self.assertTrue(self.ctl.drain_once())
        self.assertEqual((self.sent("bir"), self.ctl.queue()), (1, []))

    def test_an_error_after_claude_was_asked_is_not(self):
        self.ctl.enqueue("bir", "k1")
        real = self.ctl._send

        def fail(*args):
            real(*args)
            raise OSError("disk full")
        with mock.patch.object(self.ctl, "_send", fail), self.assertRaises(OSError):
            self.ctl.drain_once()
        self.assertFalse(self.ctl.drain_once())
        self.assertEqual(self.sent("bir"), 1)

    def test_a_try_that_sent_nothing_is_sent_after_a_restart(self):
        self.ctl.enqueue("bir", "k1")
        with mock.patch.object(self.ctl, "_send", side_effect=channel.ChannelUnavailable("yok")):
            self.assertFalse(self.ctl.drain_once())
        self.restarted()
        self.assertTrue(self.ctl.drain_once())
        self.assertEqual(self.sent("bir"), 1)

    def test_a_damaged_mark_sends_neither_message_it_can_mean_again(self):
        self.ctl.enqueue("bildirim", "k1")
        self.ctl._append_queue("sahibin mesajı")
        self.ctl.enqueue("sonraki", "k2")
        for mark in ("", '{"id": null}', '[{"id": null, "keyed": true}]', "[]"):
            with self.subTest(mark=mark):
                with open(self.ctl.sending_file, "w", encoding="utf-8") as f:
                    f.write(mark)
                self.assertIsNone(self.ctl._read_mark())
        self.restarted()
        real = self.ctl._drop_delivered
        with mock.patch.object(self.ctl, "_drop_delivered", stop_after(real)), self.assertRaises(Stopped):
            self.ctl.drain_once()  # stopped again after the first of the two
        self.restarted()
        for _ in range(6):
            self.ctl.drain_once()
            self.idle()
            self.t += 600
        self.assertEqual((self.sent("bildirim\n("), self.sent("\nsahibin mesajı"), self.sent("sonraki")), (0, 0, 1))
        self.assertEqual(self.sent("ulaşıp ulaşmadığı bilinmiyor"), 2)

    def test_a_damaged_mark_can_mean_the_notice_that_starts_a_new_ceo(self):
        self.ctl.enqueue("bildirim", "k1")
        self.ctl.enqueue("haber", ceo.INTERRUPTED + "x")
        self.ctl._append_queue("sahibin mesajı")
        self.assertEqual([i["text"].splitlines()[0] for i in self.ctl._candidates(self.ctl.queue())],
                         ["bildirim", "haber"])

    def test_an_interrupted_first_message_is_told_to_a_ceo_that_never_started(self):
        os.unlink(os.path.join(self.durum, "ceo.json"))
        self.fake.set_agents([])
        self.ctl.enqueue("sabah özeti", "k1")
        self.ctl._append_queue("ilk mesaj")
        with mock.patch.object(self.ctl, "_send", side_effect=Stopped), self.assertRaises(Stopped):
            self.ctl.drain_once()
        self.t += 600
        self.ctl = self.make()
        self.assertFalse(self.ctl.drain_once())
        self.assertFalse(self.ctl.ever_started())
        self.assertTrue(self.ctl.drain_once())
        self.assertIn("> ilk mesaj", self.fake.calls()[-1]["args"][-1])

    def test_a_message_without_a_word_never_blocks_the_queue(self):
        self.ctl._interrupted({"id": "x", "text": "\n" + ceo.sahip.hatirlatma("Selin")})
        self.assertEqual(len(self.ctl.queue()), 1)

    def test_nothing_is_sent_without_the_mark(self):
        self.ctl.enqueue("bir", "k1")
        with mock.patch.object(durable, "sync", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.ctl.drain_once()
        self.assertEqual((self.sent("bir"), len(self.ctl.queue())), (0, 1))


class ParallelTest(test_paralel.Base):
    def merge_ready(self):
        grup, _ = self.plan([part("P1", ["a.py"]), part("P2", ["b.py"])])
        self.answer(self.state(grup)["bolme_karti"], "Onaylıyorum")
        self.po.dispatch()
        self.po.dispatch()
        job_of = {p["kod"]: p["is"] for p in self.state(grup)["parcalar"]}
        self.finish(job_of["P1"], {"a.py": "P1 = 1\n"})
        self.finish(job_of["P2"], {"b.py": "P2 = 2\n"})
        self.po.dispatch()
        self.assertEqual(self.state(grup)["durum"], "birlestiriliyor")
        return grup

    def cards(self, kind):
        return glob.glob(os.path.join(self.vault, test_paralel.V.DECISIONS, f"*{kind}*.md"))

    def count_runs(self):
        runs, real = [], self.po.birlestirici.runner

        def run(*args, **kw):
            runs.append(1)
            return real(*args, **kw)
        self.po.birlestirici.runner = run
        return runs

    def merge(self):
        self.po.dispatch()
        self.po.birlestirici.run_pending()

    def test_an_interrupted_combined_kontrol_is_not_repeated_without_the_owner(self):
        grup = self.merge_ready()
        self.po.birlestirici.runner = mock.Mock(side_effect=Stopped)
        with self.assertRaises(Stopped):
            self.po.birlestirici.run_pending()
        for _ in range(2):  # two restarts, one notice
            restart(self)
            runs = self.count_runs()
            self.merge()
            self.assertEqual(runs, [])
        self.assertEqual((self.state(grup)["durum"], self.state(grup)["durdu_nedeni"]), ("durdu", "birlestirme"))
        self.assertEqual(self.cards("merge"), [])
        notice, = [t for t in self.ceo_queue() if "sonucu bilinmiyor" in t]
        self.assertIn(paralel._commands(grup)["yeniden"], notice)
        self.ok("paralel", "karar", grup, "yeniden")
        self.merge()
        self.assertEqual((len(runs), self.state(grup)["durum"]), (1, "birlestirme-karti"))

    def test_a_stop_around_the_merge_card_leaves_one_card_and_one_run(self):
        for when in ("before the card", "after the card"):
            with self.subTest(when):
                grup = self.merge_ready()
                runs = self.count_runs()
                wrong = Stopped if when == "before the card" else stop_after(paralel._write_card)
                before = len(self.cards("merge"))
                with mock.patch.object(paralel, "_write_card", side_effect=wrong), self.assertRaises(Stopped):
                    self.po.birlestirici.run_pending()
                restart(self)
                again = self.count_runs()
                self.merge()
                self.assertEqual((len(runs), len(again), len(self.cards("merge")) - before), (1, 0, 1))
                self.assertEqual(self.state(grup)["durum"], "birlestirme-karti")
                self.assertEqual(self.answer(self.state(grup)["birlestirme_karti"], "Onaylıyorum")["durum"], "bitti")
            self.tearDown()
            self.setUp()

    def test_a_stop_after_the_split_card_leaves_one_card(self):
        plan_job = self.request()["plan_isi"]
        self.po.dispatch()
        with mock.patch.object(paralel, "_write_card", side_effect=stop_after(paralel._write_card)), \
                self.assertRaises(Stopped):
            self.report(plan_job, "bitti", test_paralel.block([part("P1", ["a.py"]), part("P2", ["b.py"])]))
            self.po.dispatch()
        restart(self)
        self.po.dispatch()
        self.assertEqual(len(self.cards("split")), 1)

    def test_a_damaged_group_is_told_once_and_never_reported_as_finished(self):
        grup = self.merge_ready()
        path = os.path.join(paralel._dir(self.durum, grup), paralel.STATE_FILE)
        with open(path, encoding="utf-8") as f:
            saved = f.read()
        empty(path)
        os.chmod(path, 0)  # refused for now: no notice, no report
        self.po.check_records()
        self.po.dispatch()
        self.po.process_karne()
        self.assertFalse(any("bozuk" in t or "grubu bitti" in t for t in self.ceo_queue()))
        os.chmod(path, 0o600)
        for _ in range(2):
            restart(self)
            self.po.check_records()
            self.po.dispatch()
            self.po.process_karne()
            with mock.patch.object(self.po.ceo, "enqueue") as again:  # also when the sent log forgot the key
                self.po.check_records()
            again.assert_not_called()
        self.assertEqual(sum(f"{grup} grubunun ofis kaydı bozuk" in t for t in self.ceo_queue()), 1)
        self.assertFalse(any("grubu bitti" in t for t in self.ceo_queue()))
        with open(path, "w", encoding="utf-8") as f:
            f.write(saved)  # put back from a backup: it goes on
        self.merge()
        self.assertEqual(self.state(grup)["durum"], "birlestirme-karti")


class RecordTest(test_akis.Base):
    def test_a_damaged_workflow_starts_no_step(self):
        grup = self.start("gelistir")["grup"]
        self.po.dispatch()
        plan = self.latest(grup, "plan")
        review = self.latest(grup, "plan-inceleme")
        empty(os.path.join(akis._dir(self.durum, grup), akis.STATE_FILE))
        restart(self)
        self.po.check_records()
        self.report(plan, "bitti", "1. x")
        self.assertEqual(self.po.dispatch(), [])
        self.assertEqual(self.status(review), S.QUEUED)
        self.assertEqual(sum("ofis kaydı bozuk" in t for t in self.ceo_queue()), 1)
        self.assertFalse(any("başlatılamadı" in t for t in self.ceo_queue()))

    def stopped(self, name):
        path = records.existing_path(self.durum, name)
        for text in ("", '{"job": "x', "[]"):
            with self.subTest(text):
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)
                self.assertTrue(records.damaged(self.durum, name))
                for _ in range(2):
                    restart(self)
                    self.po.check_records()
                    self.assertEqual(self.po.dispatch(), [])
                self.assertEqual(self.status(name), S.STUCK)
                with open(path, encoding="utf-8") as f:
                    self.assertEqual(f.read(), text, "never written over")
        notice, = [t for t in self.ceo_queue() if "İşin ofis kaydı bozuk" in t]
        self.assertIn("[[recovery-", notice)
        self.assertIn("damaged", self.refused("devam", name))
        self.assertEqual(self.status(name), S.STUCK)

    def add(self):
        self.ok("ekle", "--proje", "blog", "--baslik", "T", "--hedef", "H", "--katman", "kod", "--kontrol", "false")
        return next(j.name for j in jobs.list_jobs(self.vault, (jobs.QUEUED,)))

    def test_a_queued_job_with_a_damaged_record_is_not_started_from_its_note(self):
        self.stopped(self.add())

    def test_a_running_job_with_a_damaged_record_is_stopped(self):
        name = self.add()
        self.assertEqual(self.po.dispatch(), [name])
        self.stopped(name)

    def test_a_record_the_system_refuses_for_now_is_not_damage(self):
        name = self.add()
        with mock.patch("builtins.open", side_effect=PermissionError):
            self.assertFalse(records.damaged(self.durum, name))
        self.assertFalse(records.damaged(self.durum, "2026-11-11-100000-yok.md"))

    def test_a_record_that_cannot_be_read_now_is_neither_replaced_nor_started_from(self):
        name = self.add()
        path = records.existing_path(self.durum, name)
        with open(path, encoding="utf-8") as f:
            saved = f.read()
        os.chmod(path, 0)
        restart(self)
        self.po.check_records()
        self.assertEqual(self.po.dispatch(), [])
        self.assertIn("cannot be read", self.refused("baslat", name))
        with self.assertRaises(records.Unreadable):
            records.update(self.durum, name, {K.SPENT_USD: "1"})
        self.assertIsNone(records.ensure(self.durum, self.job(name)._replace(meta={"status": S.RUNNING})))
        self.assertEqual(self.status(name), S.QUEUED)
        os.chmod(path, 0o600)
        with open(path, encoding="utf-8") as f:
            self.assertEqual(f.read(), saved)
        self.assertEqual(self.po.dispatch(), [name])

    def test_a_read_that_fails_once_is_neither_damage_nor_a_missing_record(self):
        name = self.add()
        records.update(self.durum, name, {K.SPENT_USD: "1"})
        real = records.load

        def once():
            left = [None]
            return mock.patch.object(records, "load", side_effect=lambda *a: left.pop() if left else real(*a))
        with once():
            self.assertFalse(records.damaged(self.durum, name))
        with once():
            records.update(self.durum, name, {K.SPENT_TOKENS: "2"})
        self.assertEqual(records.load(self.durum, name)[K.SPENT_USD], "1")

    def test_one_failing_job_does_not_hide_the_next(self):
        self.add()
        self.ok("ekle", "--proje", "blog", "--baslik", "U", "--hedef", "H", "--katman", "genel")
        first, second = sorted(j.name for j in jobs.list_jobs(self.vault, (jobs.QUEUED,)))
        for name in (first, second):
            empty(records.existing_path(self.durum, name))
        import ofis
        real = ofis.recovery_card
        with mock.patch.object(ofis, "recovery_card", side_effect=lambda cfg, job, *a: (_ for _ in ()).throw(
                OSError("x")) if job.name == first else real(cfg, job, *a)):
            self.po.check_records()
        self.assertEqual((self.status(first), self.status(second)), (S.QUEUED, S.STUCK))
        self.po.check_records()
        self.assertEqual(self.status(first), S.STUCK)

    def test_the_group_report_counts_a_job_with_a_damaged_record(self):
        for title in "TU":
            self.ok("ekle", "--proje", "blog", "--baslik", title, "--hedef", "H", "--katman", "genel", "--grup", "g1")
        first, second = sorted(j.name for j in jobs.list_jobs(self.vault, (jobs.QUEUED,)))
        self.assertEqual(self.po.dispatch(), [first])
        empty(records.existing_path(self.durum, second))
        self.po.check_records()
        self.report(first, "bitti", "tamam")
        for _ in range(3):
            self.po.process_karne()
        notice, = [t for t in self.ceo_queue() if "g1 grubu" in t]
        self.assertIn("2 iş", notice)
        self.assertIn("1 takıldı", notice)

    def test_a_review_the_office_stopped_in_runs_again_once(self):
        grup = self.start("kucuk-is")["grup"]
        self.run_kod(grup)
        self.po.dispatch()
        review = self.latest(grup, "kod-inceleme")
        with mock.patch.object(akis.DenetciHeyeti, "run_one", side_effect=Stopped), self.assertRaises(Stopped):
            self.codex_review()
        self.assertEqual(self.status(review), S.IN_REVIEW)
        restart(self)
        with mock.patch.object(akis.DenetciHeyeti, "run_one") as run:
            self.codex_review()
        run.assert_called_once_with(review)


class SessionMessageTest(unittest.TestCase):
    _base = test_postoffice.PostOfficeTest

    def __getattr__(self, name):  # its helpers, without running its tests again
        if name.startswith("test"):
            raise AttributeError(name)
        return getattr(self._base, name).__get__(self)

    def setUp(self):
        test_postoffice.PostOfficeTest.setUp(self)
        self.addCleanup(self.tmp.cleanup)

    def test_an_interrupted_answer_to_a_session_is_told_to_the_ceo_and_not_sent_again(self):
        name = self.running_job()
        self.fake.set_agents([fakes.agent(test_postoffice.SESSION, self.project, test_postoffice.PROJECT_SID, "idle")])
        self.answer(name)
        with mock.patch.object(channel.Channel, "_send", side_effect=Stopped), self.assertRaises(Stopped):
            self.po.process_outbox()
        log = io.StringIO()
        self.po = postoffice.PostOffice(self.cfg, self.cli, self.ceo, self.durum, self.projects_dir,
                                        now=lambda: test_postoffice.NOW, log=log)
        with mock.patch.object(channel.Channel, "_send") as send:
            self.po.process_outbox()
            self.po.process_outbox()
        send.assert_not_called()
        self.assertEqual(sum("Bir oturuma giden mesajın" in i["text"] for i in self.ceo.queue()), 1)
        self.assertIn(f"delivery to {test_postoffice.SESSION} unconfirmed", log.getvalue())
        self.assertNotIn("answer delivered", log.getvalue())


class DurableTest(unittest.TestCase):
    def test_the_text_is_on_the_disk_before_the_file_replaces_another(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            order = []
            sync, replace = durable.sync, os.replace
            with mock.patch.object(durable, "sync", side_effect=lambda f: (order.append("sync"), sync(f))), \
                    mock.patch.object(os, "replace", side_effect=lambda a, b: (order.append("replace"), replace(a, b))):
                akis.kontrol._write_json(os.path.join(folder, "a.json"), {"a": 1}, overwrite=True)
                jobs._write_atomic(os.path.join(folder, "b.md"), "b")
                records._write(os.path.join(folder, "c.json"), {"c": 1})
            self.assertEqual(order, ["sync", "replace"] * 3)
            with open(os.path.join(folder, "a.json"), encoding="utf-8") as f:
                self.assertEqual(json.load(f), {"a": 1})


if __name__ == "__main__":
    unittest.main()
