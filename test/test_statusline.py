"""Tests for bin/statusline.py: the Claude Code statusline command that saves the plan's usage limits for the office
(bin/limitler.py reads them). It runs as a separate process with the statusline JSON on stdin; temp files only."""
import json
import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BIN = os.path.join(HERE, "..", "bin")
sys.path.insert(0, BIN)
import limitler  # noqa: E402

SCRIPT = os.path.join(BIN, "statusline.py")


def run(stdin, *args):
    return subprocess.run([sys.executable, "-I", SCRIPT, *args], input=stdin, capture_output=True, text=True,
                          timeout=30)


class StatuslineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "sub", "limits.json")

    def tearDown(self):
        self.tmp.cleanup()

    def payload(self, five=42, week=18):
        now = int(time.time())
        return json.dumps({"model": {"display_name": "Opus"}, "rate_limits": {
            "five_hour": {"used_percentage": five, "resets_at": now + 3600},
            "seven_day": {"used_percentage": week, "resets_at": now + 86400}}})

    def test_saves_the_limits_privately_and_the_office_reads_them(self):
        out = run(self.payload(), "--file", self.path)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o600)
        data = json.load(open(self.path, encoding="utf-8"))
        self.assertEqual(sorted(data), ["five_hour", "saved_at", "seven_day"])  # only the limits, nothing else
        read = limitler.oku(yol=self.path)
        self.assertEqual((read["bes_saat"]["yuzde"], read["haftalik"]["yuzde"], read["eski"]), (42, 18, False))
        self.assertEqual(out.stdout.strip(), "5h 42% · week 18%")

    def test_quiet_prints_nothing(self):
        out = run(self.payload(), "--file", self.path, "--quiet")
        self.assertEqual((out.returncode, out.stdout), (0, ""))
        self.assertTrue(os.path.exists(self.path))

    def test_no_limits_or_bad_input_writes_nothing_and_never_fails(self):
        for text in ("", "not json", "[]", json.dumps({"model": {}}), json.dumps({"rate_limits": None})):
            with self.subTest(text=text):
                out = run(text, "--file", self.path)
                self.assertEqual(out.returncode, 0, out.stderr)
                self.assertFalse(os.path.exists(self.path))

    def test_a_later_turn_replaces_the_file(self):
        run(self.payload(five=10), "--file", self.path)
        run(self.payload(five=55), "--file", self.path)
        self.assertEqual(limitler.oku(yol=self.path)["bes_saat"]["yuzde"], 55)
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["limits.json"])  # no temp file left behind


if __name__ == "__main__":
    unittest.main()
