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


if __name__ == "__main__":
    unittest.main()
