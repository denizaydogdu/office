"""Tests for bin/sinir_kancasi.py (the project sessions' PostToolUse hook that hands over the limit warning) and the
hook command bin/launch.py puts into their --settings. Temp folders only: the live durum/ is never touched."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bin"))
import launch  # noqa: E402
import sinir_kancasi  # noqa: E402

SESSION = "ofis-blog-abc123"


class HookTest(unittest.TestCase):
    def setUp(self):
        self.durum = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.durum, True)

    def flag(self, data, session=SESSION):
        os.makedirs(os.path.join(self.durum, sinir_kancasi.FOLDER), exist_ok=True)
        with open(sinir_kancasi.flag_path(self.durum, session), "w", encoding="utf-8") as f:
            f.write(data if isinstance(data, str) else json.dumps(data))

    def run_hook(self, *args):
        proc = subprocess.run([sys.executable, "-I", os.path.join(HERE, "..", "bin", "sinir_kancasi.py"), *args],
                              input='{"tool_name": "Bash"}', capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def test_no_flag_is_a_silent_no_op(self):
        self.assertEqual(self.run_hook(SESSION, self.durum), "")

    def test_a_flag_is_handed_over_once_as_additional_context(self):
        self.flag({"id": "k", "is": "a.md", "metin": "[Ofis · sınır uyarısı] a\nŞimdi toparla."})
        out = json.loads(self.run_hook(SESSION, self.durum))
        self.assertEqual(out, {"hookSpecificOutput": {"hookEventName": "PostToolUse",
                                                      "additionalContext": "[Ofis · sınır uyarısı] a\nŞimdi toparla."}})
        self.assertEqual(self.run_hook(SESSION, self.durum), "")
        self.assertFalse(os.path.exists(sinir_kancasi.flag_path(self.durum, SESSION)))

    def test_bad_input_never_fails_a_tool_call(self):
        self.flag("{bozuk")
        self.assertEqual(self.run_hook(SESSION, self.durum), "")
        self.flag({"metin": 42})
        self.assertEqual(self.run_hook(SESSION, self.durum), "")
        self.flag(["liste"])
        self.assertEqual(self.run_hook(SESSION, self.durum), "")
        self.flag({"metin": "x"}, session="ofis-baska")
        self.assertEqual(self.run_hook("../ofis-baska", self.durum), "", "only a valid session name")
        self.assertEqual(self.run_hook(), "")
        self.assertEqual(self.run_hook(SESSION, "/var/empty/yok"), "")

    def test_another_sessions_flag_is_not_taken(self):
        self.flag({"metin": "başkası"}, session="ofis-yayin-x")
        self.assertEqual(self.run_hook(SESSION, self.durum), "")
        self.assertTrue(os.path.exists(sinir_kancasi.flag_path(self.durum, "ofis-yayin-x")))


class SettingsTest(unittest.TestCase):
    def test_project_sessions_carry_the_hook(self):
        settings = json.loads(launch.bg_settings(SESSION))
        self.assertEqual(settings["worktree"], {"bgIsolation": "none"})
        [entry] = settings["hooks"]["PostToolUse"]
        command = entry["hooks"][0]["command"]
        self.assertIn(SESSION, command)
        self.assertIn("sinir_kancasi.py", command)
        self.assertTrue(command.endswith("|| true"))
        self.assertEqual(json.loads(launch.bg_settings("bozuk ad")), {"worktree": {"bgIsolation": "none"}, "enableArtifact": False})

    def test_the_hook_command_runs_in_a_shell(self):
        durum = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, durum, True)
        command = json.loads(launch.bg_settings(SESSION))["hooks"]["PostToolUse"][0]["hooks"][0]["command"]
        self.assertIn(launch.DURUM_DIR, command)
        command = command.replace(launch.DURUM_DIR, durum)  # never the live durum/

        def run():
            proc = subprocess.run(["/bin/sh", "-c", command], input="{}", capture_output=True, text=True, timeout=30)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return proc.stdout
        self.assertEqual(run(), "", "no flag: exit 0, nothing printed")
        os.makedirs(os.path.join(durum, sinir_kancasi.FOLDER))
        with open(sinir_kancasi.flag_path(durum, SESSION), "w", encoding="utf-8") as f:
            json.dump({"metin": "uyarı"}, f)
        self.assertEqual(json.loads(run())["hookSpecificOutput"]["additionalContext"], "uyarı")
        self.assertEqual(run(), "")


class EnglishNamesTest(unittest.TestCase):
    """English infrastructure, stage 1 (S3): the flag folder and the session name in their English spellings."""

    def test_a_flag_in_limit_warnings_for_an_office_session_is_claimed_once(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            folder = os.path.join(d, "limit_warnings")
            os.makedirs(folder)
            with open(os.path.join(folder, "office-blog.json"), "w", encoding="utf-8") as f:
                json.dump({"metin": "Toparla."}, f)
            self.assertEqual(sinir_kancasi.claim(d, "office-blog"), "Toparla.")
            self.assertIsNone(sinir_kancasi.claim(d, "office-blog"))
            self.assertIsNone(sinir_kancasi.claim(d, "other-blog"))


if __name__ == "__main__":
    unittest.main()
