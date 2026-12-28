"""Tests for bin/notyolu.py: a bare [[note]] name -> its path under OFIS/ for an obsidian:// link (GET
/api/not-yolu). Temp vault only."""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bin"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sahip_yasaklari  # noqa: E402,F401 (the tests' neutral config, test/sahip_yasaklari.py)
import notyolu  # noqa: E402


class NotYoluTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = os.path.realpath(self.tmp.name)
        self.root = os.path.join(base, "Obsidian Kasası")
        self.vault = os.path.join(self.root, "OFIS")
        os.makedirs(self.vault)

    def tearDown(self):
        self.tmp.cleanup()

    def note(self, rel, age=0):
        path = os.path.join(self.vault, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write("x")
        if age:
            t = time.time() - age
            os.utime(path, (t, t))
        return path

    def test_a_unique_name_resolves_to_its_path_relative_to_the_vault(self):
        self.note("Raporlar/giris.md")
        self.assertEqual(notyolu.bul(self.vault, "giris"), {"yol": "OFIS/Raporlar/giris", "kasa": "Obsidian Kasası", "obsidian": False})
        self.assertEqual(notyolu.bul(self.vault, "giris.md")["yol"], "OFIS/Raporlar/giris")

    def test_the_note_itself_is_read_by_the_same_rules(self):
        path = self.note("Raporlar/giris.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write("---\nproject: blog\n---\n# Giriş\n\nşu [[baska]]\n")
        self.assertEqual(notyolu.oku(self.vault, "giris"), {"ad": "giris", "yol": "Raporlar/giris.md",
                                                             "metin": "# Giriş\n\nşu [[baska]]\n", "kesik": False})
        with open(path, "w", encoding="utf-8") as f:
            f.write("ş" * notyolu.MAX_BYTES)
        long = notyolu.oku(self.vault, "giris")
        self.assertTrue(long["kesik"])
        self.assertLessEqual(len(long["metin"]), notyolu.MAX_BYTES)
        with open(os.path.join(self.root, "disarida.md"), "w", encoding="utf-8") as f:
            f.write("x")
        os.symlink(os.path.join(self.root, "disarida.md"), os.path.join(self.vault, "kacak.md"))
        os.makedirs(os.path.join(self.root, "baska"))
        with open(os.path.join(self.root, "baska", "giris.md"), "w", encoding="utf-8") as f:
            f.write("gizli")
        os.symlink(os.path.join(self.root, "baska"), os.path.join(self.vault, "Link"))
        with mock.patch.object(notyolu, "_ara", return_value=(self.vault, "Link/giris.md")):
            self.assertIsNone(notyolu.oku(self.vault, "giris"), "a folder that became a link after the search")
        for bad in ("disarida", "kacak", "../disarida", "Raporlar/giris", "", "yok"):
            self.assertIsNone(notyolu.oku(self.vault, bad), bad)

    def test_turkish_letters_and_spaces_are_kept(self):
        self.note("Kararlar/Ağaç ölçümü ş.md")
        self.assertEqual(notyolu.bul(self.vault, "Ağaç ölçümü ş")["yol"], "OFIS/Kararlar/Ağaç ölçümü ş")

    def test_an_ambiguous_name_prefers_the_hinted_folder_else_the_newest(self):
        self.note("Ozetler/2026-11-13.md", age=600)
        self.note("Isler/Bitenler/2026-11-13.md", age=60)
        self.assertEqual(notyolu.bul(self.vault, "2026-11-13", "Ozetler")["yol"], "OFIS/Ozetler/2026-11-13")
        self.assertEqual(notyolu.bul(self.vault, "2026-11-13", "Isler")["yol"], "OFIS/Isler/Bitenler/2026-11-13")
        self.assertEqual(notyolu.bul(self.vault, "2026-11-13")["yol"], "OFIS/Isler/Bitenler/2026-11-13", "newest")
        self.assertEqual(notyolu.bul(self.vault, "2026-11-13", "Raporlar")["yol"], "OFIS/Isler/Bitenler/2026-11-13",
                         "a hint that matches nothing falls back to the newest")

    def test_the_link_uses_the_office_folders_real_name(self):
        # the folder is the owner's choice (vault_ofis): "Office" for new installs, anything else is allowed
        for name in ("Office", "X"):
            with self.subTest(name=name):
                vault = os.path.join(self.root, name)
                os.makedirs(os.path.join(vault, "Reports"))
                with open(os.path.join(vault, "Reports", "giris.md"), "w", encoding="utf-8") as f:
                    f.write("x")
                self.assertEqual(notyolu.bul(vault, "giris"), {"yol": f"{name}/Reports/giris", "kasa": "Obsidian Kasası", "obsidian": False})

    def test_an_office_folder_deeper_in_the_vault_links_from_the_vault_root(self):
        # the vault root is the nearest folder above that holds .obsidian; the link path starts there
        os.makedirs(os.path.join(self.root, ".obsidian"))
        vault = os.path.join(self.root, "Is", "Office")
        os.makedirs(os.path.join(vault, "Reports"))
        with open(os.path.join(vault, "Reports", "giris.md"), "w", encoding="utf-8") as f:
            f.write("x")
        self.assertEqual(notyolu.bul(vault, "giris"), {"yol": "Is/Office/Reports/giris", "kasa": "Obsidian Kasası", "obsidian": True})

    def test_a_renamed_fixed_note_is_found_by_its_other_name(self):
        # names.note_aliases: an old [[Ozet]] / [[Kayitlar-2026-12]] link opens the renamed note, and back (rollback)
        self.note("Scorecard/Scorecard-Summary.md")
        self.note("Karne/Kayitlar-2026-12.md")
        self.note("Calisanlar/mobile-memory.md")
        self.assertEqual(notyolu.bul(self.vault, "Ozet")["yol"], "OFIS/Scorecard/Scorecard-Summary")
        self.assertEqual(notyolu.bul(self.vault, "Records-2026-12")["yol"], "OFIS/Karne/Kayitlar-2026-12")
        self.assertEqual(notyolu.bul(self.vault, "mobil-hafiza")["yol"], "OFIS/Calisanlar/mobile-memory")
        self.assertIsNone(notyolu.bul(self.vault, "Degisiklikler"))

    def test_the_hint_matches_every_spelling_of_its_folder(self):
        self.note("Summaries/2026-11-13.md", age=600)
        self.note("Jobs/Finished/2026-11-13.md", age=60)
        self.assertEqual(notyolu.bul(self.vault, "2026-11-13", "Ozetler")["yol"], "OFIS/Summaries/2026-11-13")
        self.assertEqual(notyolu.bul(self.vault, "2026-11-13", "Isler")["yol"], "OFIS/Jobs/Finished/2026-11-13")

    def test_names_that_are_paths_or_odd_are_refused(self):
        self.note("Raporlar/giris.md")
        for bad in ("", "../giris", "Raporlar/giris", "a\\b", ".gizli", "a\x00b", "x" * 300, None, 5, "a\nb",
                    "a[b", "a|b", "a#b"):
            with self.subTest(bad=bad):
                self.assertIsNone(notyolu.bul(self.vault, bad))
        self.assertIsNone(notyolu.bul(self.vault, "giris", "../x"), "a bad hint is refused too")

    def test_nothing_outside_ofis_and_no_private_folder(self):
        with open(os.path.join(self.root, "disarida.md"), "w") as f:
            f.write("x")
        self.assertIsNone(notyolu.bul(self.vault, "disarida"))
        self.note("Mektuplar/posta.md")
        self.note("SİGORTA/sigorta-notu.md")
        self.note("Projeler/zim-notlari.md")
        self.note(".obsidian/gizli.md")
        for name in ("posta", "sigorta-notu", "zim-notlari", "gizli"):
            with self.subTest(name=name):
                self.assertIsNone(notyolu.bul(self.vault, name))

    def test_a_symlink_is_never_followed(self):
        outside = os.path.join(self.root, "dis")
        os.makedirs(outside)
        with open(os.path.join(outside, "kacak.md"), "w") as f:
            f.write("x")
        os.symlink(outside, os.path.join(self.vault, "Baglanti"))
        os.symlink(os.path.join(outside, "kacak.md"), os.path.join(self.vault, "kacak2.md"))
        self.assertIsNone(notyolu.bul(self.vault, "kacak"))
        self.assertIsNone(notyolu.bul(self.vault, "kacak2"))

    def test_a_missing_vault_is_none(self):
        self.assertIsNone(notyolu.bul(os.path.join(self.vault, "yok"), "x"))


if __name__ == "__main__":
    unittest.main()
