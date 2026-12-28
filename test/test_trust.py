"""Tests for bin/trust.py: the folders Claude does not trust yet and the Terminal window that asks about one."""
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bin"))
import launch  # noqa: E402
import trust  # noqa: E402


class TrustTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = os.path.realpath(tmp.name)
        self.path = os.path.join(self.tmp, "it's; a $(folder)")
        os.mkdir(self.path)
        self.cfg = {"language": "tr", "projects": {"blog": {"path": self.path}, "known": {"path": "/known"},
                                                   "unsure": {"path": "/unsure"}, "broken": None}}
        self.answers = {self.path: False, "/known": True, launch.ROOT: True}
        self.ran = []
        for p in (patch.object(launch, "folder_trusted", lambda path, *a, **k: self.answers.get(path)),
                  patch.object(trust, "can_open", lambda: True),
                  patch.object(trust.shutil, "which", lambda name: "/opt/my tools/claude")):
            p.start()
            self.addCleanup(p.stop)

    def run_ok(self, args, **kw):
        self.ran.append(args)
        return subprocess.CompletedProcess(args, 0, "", "")

    def ask(self, name, run=None):
        return trust.ask(self.cfg, self.tmp, name, run or self.run_ok)

    def test_only_the_folders_known_to_be_untrusted_wait(self):
        self.assertEqual([k["ad"] for k in trust.waiting(self.cfg)["klasorler"]], ["blog"])
        self.assertEqual(trust.waiting(self.cfg)["onayli"], ["", "known"])  # an unknown one is not called approved
        self.answers[launch.ROOT] = False
        self.assertEqual([k["ad"] for k in trust.waiting(self.cfg)["klasorler"]], ["", "blog"])

    def test_the_terminal_opens_with_a_script_for_that_folder(self):
        code, _ = self.ask("blog")
        self.assertEqual(code, 202)
        target = self.ran[0][-1]
        self.assertEqual(self.ran, [[trust.OPEN, "-a", "Terminal", target]])
        self.assertEqual(os.path.dirname(target), os.path.join(self.tmp, "trust"))
        self.assertEqual(stat.S_IMODE(os.stat(target).st_mode), 0o700)
        self.assertEqual(os.listdir(os.path.dirname(target)), [os.path.basename(target)])
        with open(target, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("exec '/opt/my tools/claude'", text)
        # a real shell lands in the folder, whatever its name holds
        where = subprocess.run(["/bin/sh", "-c", text.replace("exec '/opt/my tools/claude'", "pwd").replace("clear\n", "")],
                               capture_output=True, text=True, check=True).stdout
        self.assertEqual(where.splitlines()[-1], self.path)
        self.assertIn("/exit", where)

    def test_a_second_folder_does_not_change_the_first_ones_script(self):
        other = os.path.join(self.tmp, "other")
        os.mkdir(other)
        self.answers[other] = False
        self.cfg["projects"]["other"] = {"path": other}
        self.ask("blog")
        first = self.ran[0][-1]
        with open(first, encoding="utf-8") as f:
            before = f.read()
        self.ask("other")
        self.assertNotEqual(self.ran[1][-1], first)
        with open(first, encoding="utf-8") as f:
            self.assertEqual(f.read(), before)

    def test_unknown_names_and_trusted_folders_open_nothing(self):
        for name in ("yok", None, 3, ["blog"], self.path, "broken"):
            self.assertEqual(self.ask(name)[0], 404, name)
        self.assertEqual(self.ask("known"), (200, {"tamam": True, "guven": True}))
        self.assertEqual(self.ask("unsure"), (200, {"tamam": True, "guven": None}))
        self.assertEqual(self.ran, [])

    def test_a_window_that_cannot_open_gives_the_command(self):
        failed = lambda args, **kw: subprocess.CompletedProcess(args, 1, "", "")  # noqa: E731
        code, body = self.ask("blog", failed)
        self.assertEqual(code, 500)
        self.assertTrue(body["komut"].endswith("&& claude"))

        def broken(args, **kw):
            raise subprocess.TimeoutExpired(args, 20)
        self.assertEqual(self.ask("blog", broken)[0], 500)
        with patch.object(trust, "can_open", lambda: False):
            self.assertEqual(self.ask("blog")[0], 409)


class ApproveTest(unittest.TestCase):
    """Claude does not ask under a trusted parent folder: the owner's yes on the page is written for that folder only."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = os.path.realpath(tmp.name)
        self.home, self.config = os.path.join(self.tmp, "home"), os.path.join(self.tmp, "claude.json")
        self.blog = os.path.join(self.home, "blog")
        os.makedirs(self.blog)
        self.cfg = {"projects": {"blog": {"path": self.blog}}}
        p = patch.dict(os.environ, {"OFIS_CLAUDE_JSON": self.config})
        p.start()
        self.addCleanup(p.stop)
        self.data = {"userID": "ç", "projects": {self.home: {"hasTrustDialogAccepted": True}, self.blog: {"history": [1]}}}
        self.save(self.data)

    def save(self, data):
        with open(self.config, "w", encoding="utf-8") as f:
            f.write(json.dumps(data))
        os.chmod(self.config, 0o600)

    def read(self, path=None):
        with open(path or self.config, encoding="utf-8") as f:
            return json.load(f)

    def approve(self, name="blog"):
        return trust.approve(self.cfg, os.path.join(self.tmp, "state"), name)

    def test_only_that_folder_is_added_and_the_old_file_is_kept(self):
        row = next(k for k in trust.waiting(self.cfg)["klasorler"] if k["ad"] == "blog")
        self.assertEqual((row["sorulmaz"], row["yol"]), (True, self.blog))
        self.assertEqual(self.approve(), (200, {"tamam": True, "guven": True}))
        want = json.loads(json.dumps(self.data))
        want["projects"][self.blog]["hasTrustDialogAccepted"] = True
        self.assertEqual(self.read(), want)
        self.assertEqual(stat.S_IMODE(os.stat(self.config).st_mode), 0o600)
        self.assertEqual(self.read(os.path.join(self.tmp, "state", "trust", "claude.json.backup")), self.data)
        self.assertFalse(os.path.exists(self.config + ".lock"))
        self.assertIn("blog", trust.waiting(self.cfg)["onayli"])

    def test_where_claude_asks_by_itself_nothing_is_written(self):
        self.data["projects"][self.home]["hasTrustDialogAccepted"] = False
        self.save(self.data)
        self.assertEqual(self.approve()[0], 409)
        self.assertEqual(self.approve("other")[0], 404)
        self.assertEqual(self.read(), self.data)

    def test_a_busy_or_changed_config_is_left_alone(self):
        os.mkdir(self.config + ".lock")
        with patch.object(trust, "LOCK_WAIT_S", 0.1):
            self.assertEqual(self.approve()[0], 500)
        self.assertEqual(self.read(), self.data)
        os.utime(self.config + ".lock", (1, 1))  # left behind by a dead program
        write, other = trust._write, {**self.data, "userID": "another program"}

        def meanwhile(target, data, mode):
            write(target, data, mode)
            if target != self.config:
                self.save(other)
        with patch.object(trust, "_write", meanwhile):
            self.assertEqual(self.approve()[0], 500)
        self.assertEqual(self.read(), other)


if __name__ == "__main__":
    unittest.main()
