"""Tests for bin/ceo_yedegi.py: the CEO's stand-in while Claude is on quota (the owner, 2026-12-27)."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bin"))
sys.path.insert(0, HERE)
import ayarlar  # noqa: E402
import ceo_yedegi as cy  # noqa: E402
import codex_runner  # noqa: E402
import names  # noqa: E402
import test_ceo  # noqa: E402 — its CEO controller over a fake claude
import test_codex_runner as tc  # noqa: E402 — its fake codex
import transcript  # noqa: E402

SID = test_ceo.SID
CFG = {"ceo_backup": {"enabled": True}, "language": "tr", "projects": {}}


def kayit(model="claude-opus-5-6", limit=False, uuid="u1"):
    now = datetime.now(timezone.utc)
    rec = {"type": "assistant", "uuid": uuid, "timestamp": now.isoformat().replace("+00:00", "Z"),
           "message": {"model": model, "role": "assistant", "content": [{"type": "text", "text": "Merhaba"}]}}
    if limit:
        rec.update(isApiErrorMessage=True, error="rate_limit", apiError="usage_limit_reached",
                   quotaLimits={"status": "rejected", "resetsAt": int((now + timedelta(hours=2)).timestamp()),
                                "rateLimitType": "five_hour"})
        rec["message"].update(model="<synthetic>", content=[{"type": "text", "text": "You've hit your 5-hour limit"}])
    return rec


class Base(unittest.TestCase):
    def setUp(self):
        test_ceo.CeoTest.setUp(self)
        self.addCleanup(self.tmp.cleanup)
        self.cfg, self.kotalar, self.chat, self.now = dict(CFG), {}, [], 1_800_000_000.0
        self.record()
        self.path = transcript.transcript_path(self.projects, self.root, SID)
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self.yaz(kayit())
        self.y = cy.Yedek(self.durum, lambda: self.cfg, self.ctl, lambda: self.kotalar,
                          lambda: {"tasks": [], "decisions": []}, lambda sid: self.chat, clock=self.saat)
        self.ctl.kota_bekle = self.y.kota

    make = test_ceo.CeoTest.make
    record = test_ceo.CeoTest.record

    def saat(self):
        self.now += 60  # every look reads the quota again
        return self.now

    def yaz(self, *records):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("".join(json.dumps(r) + "\n" for r in records))

    def kotada(self):
        self.kotalar = {"opus": datetime.now(timezone.utc) + timedelta(hours=2)}


class HoldTest(Base):
    def test_a_message_waits_only_while_the_ceos_own_model_is_on_quota(self):
        self.kotalar = {"haiku": None}
        self.assertIsNone(self.y.kota())
        self.kotada()
        self.assertEqual(self.ctl.deliver("[Owner · office page]\ndurum?"), "queued")
        self.assertFalse(self.ctl.drain_once())
        self.assertEqual(self.ctl.pending(), 1)
        self.kotalar = {}
        self.t += 1000
        self.assertTrue(self.ctl.drain_once(), "the same message goes to the CEO when the quota is back")
        self.assertEqual(self.ctl.pending(), 0)

    def test_off_or_without_the_membership_or_on_the_credit_nothing_changes(self):
        self.kotada()
        for cfg in ({}, {"ceo_backup": {"enabled": "yes"}}, {**CFG, "memberships": {"codex": False}}):
            with self.subTest(cfg=cfg):
                self.cfg = cfg
                self.assertIsNone(self.y.kota())
        self.cfg = dict(CFG)
        with mock.patch.object(self.ctl, "kredi_nedeni", return_value=""):
            self.assertIsNone(self.y.kota())
        self.assertIsNotNone(self.y.kota())

    def test_switching_it_off_counts_at_once(self):
        self.y.clock = lambda: 5.0  # the quota reading stays fresh
        self.kotada()
        self.assertIsNotNone(self.y.kota())
        self.cfg = {**CFG, "ceo_backup": {"enabled": False}}
        self.assertIsNone(self.y.kota())
        self.assertIsNone(self.y.cevapla("durum?"))

    def test_an_unreadable_quota_is_no_quota(self):
        self.y.kotalar = mock.Mock(side_effect=OSError)
        self.assertIsNone(self.y.kota())
        self.assertIsNone(self.y.sayfa())

    def test_an_unreadable_quota_never_holds_a_message(self):
        self.ctl.kota_bekle = mock.Mock(side_effect=ValueError)
        self.assertEqual(self.ctl.deliver("merhaba"), "delivered")


    def test_a_new_session_whose_first_turn_hit_the_limit_waits_too(self):
        self.yaz(kayit(limit=True))
        self.kotada()
        self.assertIsNotNone(self.y.kota())

    def test_try_now_lets_messages_go_until_the_ceo_hits_a_new_limit(self):
        self.assertFalse(self.y.dene(), "nothing waits")
        self.yaz(kayit(), kayit(limit=True, uuid="q1"))
        self.kotada()
        self.assertTrue(self.y.dene())
        self.assertIsNone(self.y.kota())
        self.assertEqual(self.ctl.deliver("durum?"), "delivered")
        self.yaz(kayit(), kayit(limit=True, uuid="q1"), kayit(limit=True, uuid="q2"))
        self.assertIsNotNone(self.y.kota(), "still on quota: messages wait again")


class PromptTest(Base):
    def test_isolated_projects_and_secrets_stay_out(self):
        self.cfg["projects"] = {"gizli": {"path": "/x", "isolation": {"model_host": "example.com"}}, "blog": {"path": "/y"}}
        self.y.state = lambda: {"decisions": [], "tasks": [
            {"project": p, "title": f"{p} isi", "status": "running", "tier": "code", "note": p} for p in ("gizli", "blog")]}
        text = self.y.istem("Bearer abcdefghijklmnop1234567890 ile durum?", self.cfg, {"donus": None})
        self.assertIn("blog isi", text)
        self.assertNotIn("gizli isi", text)
        self.assertNotIn("abcdefghijklmnop1234567890", text)

    def test_too_many_questions_are_told_in_the_chat(self):
        for _ in range(5):
            self.assertTrue(self.y.sor("durum?"))
        self.assertFalse(self.y.sor("durum?"))
        self.assertIn("çok soru birikti", self.y.satirlar()[0]["text"])


class InterruptedTest(Base):
    def test_a_turn_that_ended_with_the_limit_is_told_once_and_its_message_answered(self):
        self.yaz(kayit(), kayit(limit=True, uuid="q1"))
        # the error line exactly as the chat parser makes it
        self.chat = [{"role": "sahip", "text": "durum?", "time": "x"},
                     {"role": "ceo", "text": "Bakıyorum", "time": "y"}, *transcript.chat_lines(kayit(limit=True))]
        self.assertFalse(self.y.yarim_kalan(), "no quota now")
        self.kotada()
        self.assertTrue(self.y.yarim_kalan())
        self.assertFalse(self.y.yarim_kalan())
        self.assertEqual([i["id"] for i in self.ctl.queue()], ["ceo-kota-q1"])
        self.assertTrue(self.ctl.queue()[0]["text"].startswith(names.PREFIXES.SYSTEM))
        self.assertEqual(self.y._sorular.get_nowait(), "durum?")

    def test_a_decision_answer_is_not_a_question_for_the_stand_in(self):
        self.yaz(kayit(), kayit(limit=True))
        self.kotada()
        self.chat = [{"role": "sahip", "text": "A", "note": "n.md", "time": "x"}, {"role": "ceo", "text": "l", "time": "y"}]
        self.assertTrue(self.y.yarim_kalan())
        self.assertTrue(self.y._sorular.empty())


class AnswerTest(Base):
    def setUp(self):
        super().setUp()
        self.d = tempfile.mkdtemp(dir=os.path.realpath(self.tmp.name))
        codex = os.path.join(self.d, "codex")
        with open(codex, "w", encoding="utf-8") as f:
            f.write(tc.FAKE_CODEX.replace("{python}", sys.executable).replace("THREAD", tc.THREAD))
        os.chmod(codex, 0o755)
        env = mock.patch.dict(os.environ, {"FAKE_DK_DIR": self.d, "OFIS_DIS_ALAN_KOK": os.path.join(self.d, "alan")})
        env.start()
        self.addCleanup(env.stop)
        self.cfg["codex_bin"] = codex
        self.flag("rapor.txt", "İki iş çalışıyor.")
        self.kotada()

    def flag(self, name, text=""):
        with open(os.path.join(self.d, name), "w", encoding="utf-8") as f:
            f.write(text)

    def test_the_answer_is_kept_for_the_chat_and_the_run_can_only_read_an_empty_folder(self):
        self.assertEqual(self.y.cevapla("durum?"), "İki iş çalışıyor.")
        line = self.y.satirlar()[0]
        self.assertEqual((line["role"], line["yedek"], line["text"]), ("ceo", "Codex", "İki iş çalışıyor."))
        with open(os.path.join(self.d, "codex.jsonl"), encoding="utf-8") as f:
            run = next(c for c in map(json.loads, f) if c["args"][0] == "exec")["args"]
        self.assertIn("durum?", run[-1])
        self.assertIn("iş açamaz", run[-1])
        self.assertTrue(any('":workspace_roots"={".")="read"'.replace(")", "") in a for a in run), run)
        self.assertEqual(os.listdir(os.path.join(self.d, "alan")), [], "its folder is removed")

    def test_a_failure_says_why_and_that_the_message_still_waits(self):
        for flag, why in (("limit", "Codex de kotada"), ("nologin", "giriş yapılmamış"), ("hole", "başlatılamadı")):
            with self.subTest(flag=flag):
                self.flag(flag)
                text = self.y.cevapla("durum?")
                self.assertIn(why, text)
                self.assertIn("Mesajın sırada", text)
                os.unlink(os.path.join(self.d, flag))

    def test_a_key_that_bills_every_token_is_never_used(self):
        with mock.patch.object(codex_runner, "login", return_value="api"):
            self.assertIn("giriş yapılmamış", self.y.cevapla("durum?"))
        self.assertFalse(os.path.exists(os.path.join(self.d, "codex.jsonl")))

    def test_no_answer_once_the_quota_is_back(self):
        self.kotalar = {}
        self.assertIsNone(self.y.cevapla("durum?"))
        self.assertEqual(self.y.satirlar(), [])


class ChatTest(unittest.TestCase):
    def test_the_lines_go_in_by_time_and_the_chat_keeps_its_order(self):
        chat = [{"time": "2026-12-27T09:00:00.000Z", "n": 1}, {"time": None, "n": 2}, {"time": "2026-12-27T11:00:00.000Z", "n": 3}]
        out = cy.araya_koy(chat, [{"time": "2026-12-27T10:00:00.000Z", "n": 9}])
        self.assertEqual([m["n"] for m in out], [1, 2, 9, 3])


class ServerTest(unittest.TestCase):
    """The whole way on a live test server (test_server.ServerTest's harness, without its tests)."""

    def setUp(self):
        import test_server
        self.ts = test_server.ServerTest
        self.ts.setUp(self)
        self.addCleanup(self.ts.tearDown, self)

    def api(self, path):
        return json.loads(self.ts.raw(self, "GET", path, {"Host": f"127.0.0.1:{self.port}"})[1])

    def send(self, text):
        return json.loads(self.ts.post(self, "/api/chat", {"text": text})[1])["status"]

    raw = property(lambda self: lambda *a, **kw: self.ts.raw(self, *a, **kw))

    def test_a_message_on_quota_waits_and_the_stand_ins_answer_is_in_the_chat(self):
        self.assertEqual(self.send("ilk mesaj"), "delivered")
        y = self.app.yedek
        self.assertIsNone(self.api("/api/state")["ceo"]["kota"])
        y.kota = self.app.ceo.kota_bekle = lambda: {"donus": None}
        y.cagir = lambda prompt, cfg: "İki iş çalışıyor."
        self.app.ceo._delivered_at = None
        self.assertEqual(self.send("durum?"), "queued")
        self.assertEqual(y.cevapla(y._sorular.get_nowait()), "İki iş çalışıyor.")
        self.assertEqual(self.api("/api/state")["ceo"]["kota"], {"donus": ""})
        self.assertEqual([m["text"] for m in self.api("/api/chat")["messages"] if m.get("yedek")], ["İki iş çalışıyor."])
        self.assertEqual(self.app.ceo.pending(), 1, "the CEO still gets it")
        y.sor = mock.Mock(side_effect=OSError)
        self.assertEqual(self.send("ikinci"), "queued", "a failing stand-in never fails the message")


class SettingTest(unittest.TestCase):
    def test_it_is_saved_and_needs_the_codex_membership(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "office.json")

            def kaydet(value, **more):
                with open(path, "w", encoding="utf-8") as f:
                    json.dump({"ceo_session": "x", "projects": {}, **more}, f)
                ayarlar.islem(path, tmp, {"islem": "genel", "ceo_yedegi": value})
                with open(path, encoding="utf-8") as f:
                    return json.load(f)["ceo_backup"]
            self.assertEqual(kaydet(True), {"enabled": True})
            self.assertEqual(kaydet(False, memberships={"codex": False}), {"enabled": False})
            for value, more in (("evet", {}), (True, {"memberships": {"codex": False}})):
                with self.assertRaises(ayarlar.Hata):
                    kaydet(value, **more)


if __name__ == "__main__":
    unittest.main()
