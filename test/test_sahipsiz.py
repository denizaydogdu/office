"""Tests for bin/sahipsiz.py (orphan office sessions, owner decision 2026-11-16) and its hook in bin/postoffice.py: one CEO
notice per `ofis-` session no job references, past the threshold; never a stop. Temp vault/durum only."""
import io
import os
import sys
import tempfile
import unittest
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bin"))
sys.path.insert(0, HERE)
import sahip_yasaklari  # noqa: E402,F401 (the tests' neutral config, test/sahip_yasaklari.py)
import jobs  # noqa: E402
import records  # noqa: E402
import names  # noqa: E402
import sahipsiz  # noqa: E402

NOW = datetime(2026, 11, 16, 10, 0, 0)
ORPHAN = "ofis-atolye-1114-184955-399f"
ORPHAN_SID = "399f0000-1111-2222-3333-444455556666"


def ms(dt):
    return int(dt.timestamp() * 1000)


def row(name, cwd, sid, started, **extra):
    return dict({"cwd": cwd, "kind": "background", "startedAt": ms(started), "sessionId": sid, "name": name,
                 "state": "blocked"}, **extra)


class FakeCeo:
    def __init__(self):
        self.sent = []

    def enqueue(self, text, key):
        if any(k == key for _, k in self.sent):
            return "duplicate"
        self.sent.append((text, key))
        return "queued"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = os.path.realpath(self.tmp.name)
        self.vault = os.path.join(base, "vault", "OFIS")
        self.durum = os.path.join(base, "durum")
        self.project = os.path.join(base, "Dev", "atolye")
        self.zim = os.path.join(base, "Dev", "zim")
        for d in (self.project, self.zim, jobs.folder_path(self.vault, jobs.ACTIVE)):
            os.makedirs(d)
        # the server's config is read through names.canon_config: the old keys here, the write form inside
        self.cfg = names.canon_config({"ceo_session": "ofis-ceo", "vault_ofis": self.vault,
                                       "projects": {"atolye": {"path": self.project}}})
        self.ceo = FakeCeo()
        self.check = sahipsiz.Sahipsiz(self.cfg, self.durum, self.ceo, now=lambda: NOW)

    def tearDown(self):
        self.tmp.cleanup()

    def old(self):
        return datetime(2026, 11, 14, 18, 49, 55)


class DetectTest(Base):
    def test_orphan_past_threshold_gets_one_notice(self):
        sent = self.check.check([row(ORPHAN, self.project, ORPHAN_SID, self.old())])
        self.assertEqual(sent, [ORPHAN])
        self.assertEqual(len(self.ceo.sent), 1)
        text, key = self.ceo.sent[0]
        self.assertEqual(key, f"sahipsiz-{ORPHAN_SID}")
        self.assertTrue(text.startswith(names.PREFIXES.SYSTEM + "Sahipsiz oturum: " + ORPHAN + " (atolye) 39 saattir"))
        self.assertIn("başlangıç 14 Kasım 18:49", text)
        self.assertIn("`claude stop 399f0000`", text)
        self.assertIn("`claude rm` asla", text)

    def test_ignored_sessions(self):
        job = jobs.create(self.vault, "atolye", "İş", brief={"hedef": "Yap."}, now=NOW)
        jobs.update(self.vault, job.name, fields={"oturum": "ofis-atolye-1114-100000-aaaa"})
        records.update(self.durum, "2026-11-14-090000-atolye.md", {"oturum": "ofis-atolye-1114-090000-bbbb"})
        sid = "aaaa0000-1111-2222-3333-4444555566%02d"
        rows = [row("ofis-ceo", self.project, sid % 1, self.old()),
                row("ofis-atolye-1114-100000-aaaa", self.project, sid % 2, self.old()),  # a job's note names it
                row("ofis-atolye-1114-090000-bbbb", self.project, sid % 3, self.old()),  # a server record names it
                row("ofis-atolye-1116-083000-cccc", self.project, sid % 4, datetime(2026, 11, 16, 8, 30)),  # young
                row("review", self.project, sid % 5, self.old()),  # not an office session
                row("ofis-zim-1114-100000-dddd", self.zim, sid % 6, self.old()),  # ZIM: out of scope
                row("ofis-atolye-1114-100000-eeee", self.project, "../x", self.old()),
                row("ofis-atolye-1114-100000-ffff", self.project, sid % 8, self.old(), startedAt=None)]
        self.assertEqual(self.check.check(rows), [])
        self.assertEqual(self.ceo.sent, [])

    def test_threshold_from_config(self):
        young = row(ORPHAN, self.project, ORPHAN_SID, datetime(2026, 11, 16, 8, 30))
        self.assertEqual(self.check.check([young]), [])
        self.cfg[names.CONFIG.ORPHAN_SESSION_HOURS] = 1
        self.assertEqual(self.check.check([young]), [ORPHAN])
        for bad in ("3", 0, -1, True, None):
            self.assertEqual(sahipsiz.threshold_hours({names.CONFIG.ORPHAN_SESSION_HOURS: bad}), 3.0)
        self.assertEqual(sahipsiz.threshold_hours({}), 3.0)

    def test_unreadable_job_folder_skips_the_check(self):
        cfg = dict(self.cfg, **{names.CONFIG.VAULT_FOLDER: os.path.join(self.tmp.name, "missing")})
        check = sahipsiz.Sahipsiz(cfg, self.durum, self.ceo, now=lambda: NOW)
        self.assertEqual(check.check([row(ORPHAN, self.project, ORPHAN_SID, self.old())]), [])
        self.assertEqual(self.ceo.sent, [])


class OnceTest(Base):
    def test_notifies_once_across_a_restart_and_forgets_gone_sessions(self):
        rows = [row(ORPHAN, self.project, ORPHAN_SID, self.old())]
        self.assertEqual(self.check.check(rows), [ORPHAN])
        self.assertEqual(self.check.check(rows), [])
        restarted_ceo = FakeCeo()  # a fresh queue: only the state file prevents a repeat
        restarted = sahipsiz.Sahipsiz(self.cfg, self.durum, restarted_ceo, now=lambda: NOW)
        self.assertEqual(restarted.check(rows), [])
        self.assertEqual(restarted_ceo.sent, [])
        restarted.check([])  # the session is gone
        self.assertEqual(restarted._load(), {})


class EnglishNamesTest(Base):
    """Stage 1 of the English names (bin/names.py): office-* sessions, office-ceo, English config keys, record keys
    and state folders are read like the Turkish ones."""

    def test_an_office_session_is_an_orphan_and_office_ceo_is_not(self):
        sid = "aaaa0000-1111-2222-3333-4444555566%02d"
        rows = [row("office-atolye-1114-184955-399f", self.project, sid % 1, self.old()),
                row("office-ceo", self.project, sid % 2, self.old())]
        self.assertEqual(self.check.check(rows), ["office-atolye-1114-184955-399f"])

    def test_an_english_record_and_config_are_read(self):
        import json
        import names
        folder = os.path.join(self.durum, "jobs")  # the records folder's English name
        os.makedirs(folder)
        with open(os.path.join(folder, "2026-11-14-090000-atolye.json"), "w", encoding="utf-8") as f:
            json.dump({"job": "2026-11-14-090000-atolye.md", "session": ORPHAN}, f)
        eng = {"ceo_session": "office-ceo", "vault_folder": self.vault, "orphan_session_hours": 1,
               "projects": {"atolye": {"path": self.project}}}
        check = sahipsiz.Sahipsiz(names.canon_config(eng), self.durum, self.ceo, now=lambda: NOW)
        young = row("office-atolye-1116-083000-cccc", self.project, "cccc0000-1111-2222-3333-444455556666",
                    datetime(2026, 11, 16, 8, 30))
        self.assertEqual(check.check([row(ORPHAN, self.project, ORPHAN_SID, self.old()), young]),
                         ["office-atolye-1116-083000-cccc"])  # the record names ORPHAN; the 1-hour threshold

    def test_the_state_in_the_old_folder_is_read(self):
        import json
        folder = os.path.join(self.durum, "sahipsiz")
        os.makedirs(folder)
        with open(os.path.join(folder, "bildirilen.json"), "w", encoding="utf-8") as f:
            json.dump({"oturumlar": {ORPHAN_SID: {"ad": ORPHAN, "bildirildi": "2026-11-16T09:00:00"}}}, f)
        self.assertEqual(self.check.check([row(ORPHAN, self.project, ORPHAN_SID, self.old())]), [])
        self.assertEqual(self.ceo.sent, [])


class NeverStopsTest(Base):
    def test_post_office_hook_only_lists_agents(self):
        import postoffice

        class RecordingCli:
            def __init__(self, agents):
                self.calls, self._agents = [], agents

            def agents(self, fresh=False):
                self.calls.append("agents")
                return self._agents

            def __getattr__(self, name):  # stop, rm, kill, send, …: recorded, never expected
                def call(*args, **kwargs):
                    self.calls.append(name)
                return call

        cli = RecordingCli([row(ORPHAN, self.project, ORPHAN_SID, self.old())])
        po = postoffice.PostOffice.__new__(postoffice.PostOffice)  # only the fields the hook uses
        po.cli, po.clock, po.log_file, po.last_error = cli, (lambda: 1000.0), io.StringIO(), None
        po.orphans, po._orphans_checked_at = self.check, None
        po._maybe_check_orphans()
        po._maybe_check_orphans()  # throttled: no second listing
        self.assertEqual(cli.calls, ["agents"])
        self.assertEqual([k for _, k in self.ceo.sent], [f"sahipsiz-{ORPHAN_SID}"])
        self.assertIsNone(po.last_error)


if __name__ == "__main__":
    unittest.main()
