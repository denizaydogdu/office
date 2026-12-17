"""The server's error record (bin/olaylar.py) and the Video Studio's report note (bin/studyo.py not_metni) follow the
office's language (office.json `language`, bin/dil.py kod): English in an English office, byte for byte the same in a
Turkish one (PINNED: the sha256 of the Turkish texts taken against the code before they followed the language), and
the error record's reader counts the rows of a month file written in either language the same way."""
import hashlib
import os
import re
import sys
import tempfile
import unittest
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bin"))
sys.path.insert(0, HERE)
import sahip_yasaklari  # noqa: E402,F401  (the owner's name: Selin)
import names  # noqa: E402
import olaylar  # noqa: E402
import studyo  # noqa: E402

TR_HARF = re.compile(r"[çğıöşüÇĞİÖŞÜ]")
S = names.STUDIO_STATUS
NOW = datetime(2026, 12, 17, 9, 30)


def _cfg(kod):
    return {names.CONFIG.LANGUAGE: kod, names.CONFIG.OWNER_NAME: "Selin"}


def _item(durum, sahte):
    return {"id": "st-20261217-abcdef123456", "proje": "blog", "gun": "2026-12-17", "tur": "tanitim", "bicim": "shorts",
            "konu": "Yeni özellik: karanlık tema", "not": "Kısa tut", "zaman": "2026-12-17T09:30:00", "sahte": sahte,
            "notlar": ["girişte soru sor"], "durum": durum, "neden": "motor hata verdi" if durum == S.FAILED else "",
            "kartlar": ["2026-12-17-blog-studyo-senaryo-123456-1.md"],
            "plan": {"baslik": "Karanlık tema geldi", "senaryo": "Sahne bir.\nSahne iki.", "tahmin_usd": 0.42,
                     "sahneler": [{"sira": 1, "metin": "Açılış"}, {"sira": 2, "metin": "Kapanış"}]},
            "sonuc": {"sure_s": 30, "genislik": 1080, "yukseklik": 1920}}


# the given (user / model) texts of _item: allowed to keep their letters in an English note
GIVEN = ("Yeni özellik: karanlık tema", "Kısa tut", "girişte soru sor", "Karanlık tema geldi", "motor hata verdi",
         "Açılış", "Kapanış")


def _events(cfg):
    ev = olaylar.Olaylar("/nonexistent", now=lambda: NOW, cfg=cfg)
    ev.month = "2026-12"
    ev.rows = {("hata", "x"): ["2026-12-17 09:30", "2026-12-17 09:31", 2, "hata", "ValueError: bad"]}
    return ev


def texts(cfg):
    out = {}
    for d in (S.READY, S.FAILED, S.REFUSED):
        for sahte in (False, True):
            out[f"studio-{d}-{sahte}"] = studyo.not_metni(_item(d, sahte), 0.05, 0.31, cfg)
    out["server"] = _events(cfg).text()
    return out


PINNED = {
    "studio-ready-False": "f128c6c5588df2ea",
    "studio-ready-True": "4fb317426e51f5b8",
    "studio-failed-False": "1fed3484b6de2dc1",
    "studio-failed-True": "f23171612d4f43c9",
    "studio-refused-False": "a8833f7a3eb270aa",
    "studio-refused-True": "9af0026c1f3142d6",
    "server": "2aed7b5da506294d",
}


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


class TurkishStaysTest(unittest.TestCase):
    def test_turkish_notes_are_byte_for_byte_what_they_were(self):
        for cfg in ("tr", _cfg("tr")):
            for name, text in texts(cfg).items():
                with self.subTest(name=name, cfg=cfg):
                    self.assertEqual(digest(text), PINNED[name])

    def test_the_default_is_turkish(self):
        self.assertEqual(olaylar.Olaylar("/nonexistent").cfg, "tr")
        self.assertEqual(studyo.not_metni(_item(S.READY, False), 0.05, 0.31),
                         studyo.not_metni(_item(S.READY, False), 0.05, 0.31, "tr"))


class EnglishNotesTest(unittest.TestCase):
    def test_no_turkish_letter_outside_the_quotes_and_the_given_text(self):
        for name, text in texts(_cfg("en")).items():
            for line in text.splitlines():
                if line.startswith("> ") and name.startswith("studio") and line[2:] in ("Sahne bir.", "Sahne iki."):
                    continue  # the engine's quoted script
                rest = line
                for g in GIVEN:
                    rest = rest.replace(g, "")
                with self.subTest(name=name, line=line):
                    self.assertIsNone(TR_HARF.search(rest))

    def test_english_wording(self):
        t = texts(_cfg("en"))
        self.assertIn("# Server errors — 2026-12", t["server"])
        self.assertIn("| First seen | Last seen | Count | Kind | Message |", t["server"])
        self.assertIn("## Request", t["studio-ready-False"])
        self.assertIn("- Change 1 (Selin's answer): girişte soru sor", t["studio-ready-False"])
        self.assertIn("## Script", t["studio-ready-False"])
        self.assertIn("- Status: **ready**", t["studio-ready-False"])
        self.assertIn("trial: nothing was spent", t["studio-ready-True"])
        for name, text in t.items():
            with self.subTest(name=name):
                self.assertNotEqual(text, texts("tr")[name])

    def test_codes_and_frontmatter_stay(self):
        en, tr = texts(_cfg("en")), texts("tr")
        for name in en:
            with self.subTest(name=name):
                self.assertEqual(en[name].split("\n---\n", 1)[0], tr[name].split("\n---\n", 1)[0])
        self.assertIn("| hata | ValueError: bad |", en["server"])


class ServerRecordReaderTest(unittest.TestCase):
    def test_a_month_file_in_either_language_reads_to_the_same_rows(self):
        found = {}
        for kod in ("tr", "en"):
            with tempfile.TemporaryDirectory() as vault:
                ev = _events(_cfg(kod))
                ev.vault = vault
                path = ev.path("2026-12")
                os.makedirs(os.path.dirname(path))
                with open(path, "w", encoding="utf-8") as f:
                    f.write(ev.text())
                fresh = olaylar.Olaylar(vault, now=lambda: NOW, cfg=_cfg("tr" if kod == "en" else "en"))
                found[kod] = fresh._read_rows("2026-12")
        self.assertEqual(found["tr"], found["en"])
        self.assertEqual(len(found["en"]), 1)

    def test_a_language_switch_mid_month_keeps_counting(self):
        with tempfile.TemporaryDirectory() as vault:
            first = olaylar.Olaylar(vault, now=lambda: NOW, cfg=_cfg("tr"))
            first.record("hata", "ValueError: bad 1")
            first.flush(force=True)
            second = olaylar.Olaylar(vault, now=lambda: NOW, cfg=_cfg("en"))
            second.record("hata", "ValueError: bad 2")
            second.flush(force=True)
            with open(second.path("2026-12"), encoding="utf-8") as f:
                text = f.read()
        self.assertIn("# Server errors — 2026-12", text)
        self.assertRegex(text, r"\| 2 \| hata \| ValueError: bad 2 \|")


if __name__ == "__main__":
    unittest.main()
