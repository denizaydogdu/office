"""Tests for the suite runner's command line (test/hepsi.py); nothing is run."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import hepsi  # noqa: E402


class ArgsTest(unittest.TestCase):
    def test_fast_is_the_english_name_of_hizli(self):
        self.assertTrue(hepsi.parser().parse_args(["--fast"]).hizli)
        self.assertTrue(hepsi.parser().parse_args(["--hizli"]).hizli)  # the old spelling still works
        self.assertFalse(hepsi.parser().parse_args([]).hizli)

    def test_help_shows_only_fast(self):
        text = hepsi.parser().format_help()
        self.assertIn("--fast", text)
        self.assertNotIn("--hizli", text)

    def test_skipped_tests_are_counted_and_named(self):
        ok = "....\nRan 5 tests in 1.0s\n\nOK (skipped=2)\n"
        self.assertEqual(hepsi.sayilar(ok), (5, 2))
        self.assertEqual(hepsi.sayilar("Ran 1 test in 1s\n\nFAILED (failures=1, skipped=1)\n"), (1, 1))
        self.assertEqual(hepsi.sayilar("Traceback"), (0, 0))
        text = "\n".join(hepsi.atlananlar([("test_dis_kodlayici.SandboxCanaryTest", "OK", 1, ok),
                                           ("test_guard", "OK", 1, "Ran 3 tests in 1s\n\nOK\n")]))
        self.assertIn("isolation: 5 tests, 2 skipped, 0 failed jobs", text)
        self.assertIn("skipped in all: 2\n  test_dis_kodlayici.SandboxCanaryTest: 2", text)
        self.assertNotIn("test_guard", text)
        self.assertTrue(hepsi.javascript_isi("test_dis_kodlayici.PageTest"))
        self.assertFalse(hepsi.javascript_isi("test_dis_kodlayici.RunTest"))


if __name__ == "__main__":
    unittest.main()
