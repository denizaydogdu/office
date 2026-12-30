"""Tests for the English option (ofis.json `dil`): the page's dictionary (web/i18n.js, web/i18n-en.js) and the server's
(bin/dil.py) against the strings the code marks for translation, the language setting on the Ayarlar path, the CEO's
reminder line and system text, and a few renderers under English. node runs the JavaScript (no browser); the node
parts are skipped without it."""
import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sahip_yasaklari  # noqa: E402,F401  (the owner's name as in his ofis.json; node reads it too)
import webkopya  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
BIN = ROOT / "bin"
sys.path.insert(0, str(BIN))
import ayarlar  # noqa: E402
import ceo  # noqa: E402
import dil  # noqa: E402
import names  # noqa: E402
import npc_sohbet  # noqa: E402
import sahip  # noqa: E402
import akis  # noqa: E402
import arge  # noqa: E402
import danisman  # noqa: E402
import dis_kodlayici  # noqa: E402
import duyuru  # noqa: E402
import gunsonu  # noqa: E402
import hafiza_saglik  # noqa: E402
import kontrol  # noqa: E402
import limitler  # noqa: E402
import model_secimi  # noqa: E402
import ozet  # noqa: E402
import rapor  # noqa: E402
import sahipsiz  # noqa: E402
import sistem  # noqa: E402
import talimat_denetimi  # noqa: E402
import yakala  # noqa: E402
import zamanla  # noqa: E402

NODE = shutil.which("node")

# Phase 1 (the page) and phase 2 (the scene, its cards, the demo): the page's files translated in full.
JS_DOSYALARI = ("app.js", "ofis-text.js", "komuta.js", "ayarlar.js", "is-akisi.js", "limitler.js", "ofis-sahne.js",
                "ofis-davranis.js", "scene.js", "demo.js", "studyo.js", "calisanlar.js", "setup.js", "tur.js", "is-karti.js",
                "sunucu-sozu.js")
HTML = "index.html"
HTML_DOSYALARI = (HTML, "setup.html")  # the page and the first start's setup page
# The server's display texts: bin/dil.py t("…") / Metin("…") / N_("…") (and ayarlar.py's M = dil.Metin). The CEO
# notices of the job lifecycle (postoffice, kontrol, akis, mudur, dispatcher) follow ofis.json `dil` too since
# 2026-11-19, and every other CEO notice since 2026-12-17, so they are checked here as well.
PY_DOSYALARI = ("dil.py", "ayarlar.py", "sahip.py", "ceo_yedegi.py", "npc_sohbet.py", "server.py", "state.py", "kullanim.py", "danisman.py",
                "limitler.py", "credit_limits.py", "sistem.py", "postoffice.py", "kontrol.py", "akis.py", "mudur.py", "dispatcher.py",
                "studyo.py", "paralel.py", "olaylar.py",
                # the rest of the CEO notices (since 2026-12-17): summaries, cards, reminders, Ar-Ge, Yakala, ...
                "ozet.py", "gunsonu.py", "model_secimi.py", "arge.py", "yakala.py", "hafiza_saglik.py", "notion.py", "zamanla.py",
                "duyuru.py", "rapor.py", "sahipsiz.py", "bozuk.py", "ceo.py", "talimat_denetimi.py", "model_durum.py", "dis_kodlayici.py",
                # the vault notes the server writes (since 2026-12-17): job notes, cards, reports, ...
                "launch.py", "ofis.py", "uyarilar.py", "budget.py", "api_kredisi.py", "uzmanlik.py", "denetci.py", "risk.py", "karne.py", "sorumlu.py", "hafiza.py", "surtunme.py",
                # memberships, the first start, the Codex coder (since 2026-12-23)
                "workers.py", "first_run.py", "codex_runner.py", "trust.py", "plan_usage.py")

_JS_LIT = r"""('(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*"|`(?:[^`\\$]|\\.|\$(?!\{))*`)"""
JS_CAGRI = re.compile(r"(?<![\w.$])(?:T|N_)\(\s*" + _JS_LIT)
JS_SABLON = re.compile(r"(?<![\w.$])(?:T|N_)\(\s*`(?:[^`\\]|\\.)*?\$\{")
JS_BIRLESIK = re.compile(r"(?<![\w.$])(?:T|N_)\(\s*" + _JS_LIT + r"\s*\+")
HTML_ATTR = re.compile(r"""\bdata-t(?:-title|-placeholder|-aria-label)?="([^"]*)\"""")
YER = re.compile(r"\{(\w+)\}")


def js_coz(lit):
    """A JS string literal's value (the escapes these files use)."""
    body = lit[1:-1]
    out, i = [], 0
    while i < len(body):
        c = body[i]
        if c == "\\" and i + 1 < len(body):
            n = body[i + 1]
            if n == "u" and body[i + 2:i + 3] == "{":
                j = body.index("}", i)
                out.append(chr(int(body[i + 3:j], 16)))
                i = j + 1
                continue
            if n == "u":
                out.append(chr(int(body[i + 2:i + 6], 16)))
                i += 6
                continue
            out.append({"n": "\n", "t": "\t", "\\": "\\", "'": "'", '"': '"', "`": "`", "$": "$"}.get(n, n))
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out)


def html_coz(v):
    return v.replace("&quot;", '"').replace("&#39;", "'").replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")


def js_anahtarlari():
    """{key: [file, …]} of every T('…') / N_('…') literal and data-t value; plus the problems found on the way."""
    keys, sorunlar = {}, []
    for name in JS_DOSYALARI:
        text = (WEB / name).read_text(encoding="utf-8")
        for m in JS_SABLON.finditer(text):
            sorunlar.append(f"{name}: a template literal with ${{…}} in T(): use {{placeholders}} ({text[m.start():m.start() + 60]!r})")
        for m in JS_BIRLESIK.finditer(text):
            sorunlar.append(f"{name}: a concatenated literal in T(): one literal per key ({text[m.start():m.start() + 60]!r})")
        for m in JS_CAGRI.finditer(text):
            keys.setdefault(js_coz(m.group(1)), []).append(name)
    for name in HTML_DOSYALARI:
        for m in HTML_ATTR.finditer((WEB / name).read_text(encoding="utf-8")):
            keys.setdefault(html_coz(m.group(1)), []).append(name)
    return keys, sorunlar


def py_anahtarlari():
    """{key: [file, …]} of every literal first argument of dil.t / dil.Metin / dil.N_ (and M / Metin / t imported
    from dil), plus the problems (an f-string or a non-literal template where a literal is expected)."""
    keys, sorunlar = {}, []
    for name in PY_DOSYALARI:
        tree = ast.parse((BIN / name).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            f = node.func
            hit = (isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id == "dil"
                   and f.attr in ("t", "Metin", "N_")) or \
                  (isinstance(f, ast.Name) and f.id in ("M", "Metin", "N_") and name != "dil.py") or \
                  (name == "dil.py" and isinstance(f, ast.Name) and f.id in ("Metin",))
            if not hit:
                continue
            a = node.args[0]
            if isinstance(a, ast.Constant) and isinstance(a.value, str):
                keys.setdefault(a.value, []).append(name)
            elif isinstance(a, ast.BinOp) and isinstance(a.op, ast.Add) and \
                    all(isinstance(x, ast.Constant) and isinstance(x.value, str) for x in _flat_concat(a)):
                # implicit/explicit concatenation of string literals: one key, the joined text
                keys.setdefault("".join(x.value for x in _flat_concat(a)), []).append(name)
            elif isinstance(a, ast.IfExp) and all(isinstance(x, ast.Constant) for x in (a.body, a.orelse)):
                for x in (a.body, a.orelse):
                    keys.setdefault(x.value, []).append(name)
            elif isinstance(a, ast.JoinedStr):
                sorunlar.append(f"{name}:{node.lineno}: an f-string as a translation key: use {{placeholders}}")
    return keys, sorunlar


def _flat_concat(node):
    """The leaves of a `a + b + …` chain (only string constants; anything else breaks the caller's check)."""
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return _flat_concat(node.left) + _flat_concat(node.right)
    return [node]


def en_sozluk():
    """web/i18n-en.js EN as a dict (node)."""
    with tempfile.TemporaryDirectory() as tmp:
        webkopya.i18n_ekle(tmp, mjs=True)
        code = (f"import {{ EN }} from {json.dumps((Path(tmp) / 'i18n-en.mjs').as_uri())};\n"
                "process.stdout.write(JSON.stringify(EN));")
        proc = subprocess.run([NODE, "--input-type=module", "-e", code], capture_output=True, text=True, timeout=30)
    if proc.returncode != 0:
        raise AssertionError(proc.stderr)
    return json.loads(proc.stdout)


def formlar(value):
    """The English forms of an entry: a string, {one, other} (JS) or a (one, other) tuple (Python)."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [value.get("one"), value.get("other")]
    if isinstance(value, tuple):
        return list(value)
    return [None]


def yer_sorunlari(sozluk):
    out = []
    for key, value in sozluk.items():
        want = set(YER.findall(key))
        for form in formlar(value):
            if not isinstance(form, str) or not form.strip():
                out.append(f"{key!r}: an empty or malformed English entry")
            elif set(YER.findall(form)) != want:
                out.append(f"{key!r}: placeholders {sorted(want)} != {sorted(set(YER.findall(form)))} in {form!r}")
    return out


def run_js(expr, dil_kodu="en", files=("ayarlar.js",)):
    """Evaluates `expr` with the given web modules imported by their stem (dashes as underscores) under OFIS_DIL."""
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "package.json").write_text('{"type": "module"}', encoding="utf-8")
        for name in set(files) | {"ofis-davranis.js", "ofis-text.js", "ofis-sahne.js"}:
            shutil.copyfile(WEB / name, Path(tmp) / name)
        webkopya.i18n_ekle(tmp)
        imports = "".join(f"import * as {Path(n).stem.replace('-', '_')} from {json.dumps((Path(tmp) / n).as_uri())};\n"
                          for n in files)
        code = imports + f"process.stdout.write(JSON.stringify({expr}));"
        proc = subprocess.run([NODE, "--input-type=module", "-e", code], capture_output=True, text=True, timeout=30,
                              cwd=tmp, env=dict(os.environ, TZ="UTC", OFIS_DIL=dil_kodu))
    if proc.returncode != 0:
        raise AssertionError(proc.stderr)
    return json.loads(proc.stdout)


@unittest.skipUnless(NODE, "node is not installed")
class SayfaSozluguTest(unittest.TestCase):
    """web/i18n-en.js against the marked strings of the phase-1 files."""

    @classmethod
    def setUpClass(cls):
        cls.keys, cls.sorunlar = js_anahtarlari()
        cls.en = en_sozluk()

    def test_no_template_or_concatenated_keys(self):
        self.assertEqual(self.sorunlar, [])

    def test_every_marked_string_has_an_english_entry(self):
        eksik = sorted(f"{k!r} ({', '.join(sorted(set(v)))})" for k, v in self.keys.items() if k not in self.en)
        self.assertEqual(eksik, [], f"{len(eksik)} missing")

    def test_no_unused_entries(self):
        self.assertEqual(sorted(k for k in self.en if k not in self.keys), [])

    def test_placeholders_match(self):
        self.assertEqual(yer_sorunlari(self.en), [])

    def test_every_page_module_with_texts_is_checked(self):
        # a web module that draws Turkish text must be in JS_DOSYALARI (or the texts escape the checks above);
        # the dictionaries and the generated code tables are not page texts
        disari = {"i18n.js", "i18n-en.js", "names.js"}
        tr_literal = re.compile("'[^'\\n]*[çğıöşüÇĞİÖŞÜ][^'\\n]*'|\"[^\"\\n]*[çğıöşüÇĞİÖŞÜ][^\"\\n]*\"")
        missing = []
        for path in sorted(WEB.glob("*.js")):
            if path.name in disari or path.name in JS_DOSYALARI:
                continue
            code = "\n".join(line for line in path.read_text(encoding="utf-8").splitlines()
                             if not line.lstrip().startswith("//"))
            if JS_CAGRI.search(code) or tr_literal.search(code):
                missing.append(path.name)
        self.assertEqual(missing, [])

    @unittest.skipUnless(NODE, "node is not installed")
    def test_every_page_module_parses(self):
        # one name declared twice stops the whole page, and no other test loads web/app.js as a module
        with tempfile.TemporaryDirectory() as tmp:
            for path in sorted(WEB.glob("*.js")):
                copy = Path(tmp) / (path.stem + ".mjs")
                shutil.copyfile(path, copy)
                done = subprocess.run([NODE, "--check", str(copy)], capture_output=True, text=True, timeout=30)
                self.assertEqual(done.returncode, 0, f"{path.name}: {done.stderr[:400]}")

    def test_no_english_entry_is_written_twice(self):
        text = (WEB / "i18n-en.js").read_text(encoding="utf-8")
        keys = re.findall(r'^  ("(?:[^"\\]|\\.)*"):', text, re.M)
        self.assertEqual(sorted({k for k in keys if keys.count(k) > 1}), [])

    def test_the_static_page_marks_its_texts(self):
        html = (WEB / HTML).read_text(encoding="utf-8")
        self.assertIn('data-t="', html)
        self.assertIn('id="ayar-dil"', html)


class SunucuSozluguTest(unittest.TestCase):
    """bin/dil.py EN against the server's marked display texts."""

    @classmethod
    def setUpClass(cls):
        cls.keys, cls.sorunlar = py_anahtarlari()

    def test_every_module_that_translates_is_checked(self):
        # a bin module calling dil.t / dil.Metin / dil.N_ / dil.cevir must be in PY_DOSYALARI
        use = re.compile(r"\bdil\.(?:t|Metin|N_|cevir)\(|\bM = dil\.Metin\b")
        missing = sorted(p.name for p in BIN.glob("*.py")
                         if p.name not in PY_DOSYALARI and use.search(p.read_text(encoding="utf-8")))
        self.assertEqual(missing, [])

    def test_no_fstring_keys(self):
        self.assertEqual(self.sorunlar, [])

    def test_every_marked_string_has_an_english_entry(self):
        eksik = sorted(f"{k!r} ({', '.join(sorted(set(v)))})" for k, v in self.keys.items() if k not in dil.EN)
        self.assertEqual(eksik, [], f"{len(eksik)} missing")

    def test_no_unused_entries(self):
        self.assertEqual(sorted(k for k in dil.EN if k not in self.keys), [])

    def test_placeholders_match(self):
        self.assertEqual(yer_sorunlari(dil.EN), [])

    def test_no_key_is_written_twice(self):
        # a second entry silently replaces the first (one Turkish word, two English uses: give it one meaning)
        tree = ast.parse((BIN / "dil.py").read_text(encoding="utf-8"))
        twice = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Dict):
                keys = [k.value for k in node.keys if isinstance(k, ast.Constant)]
                twice += sorted({k for k in keys if keys.count(k) > 1})
        self.assertEqual(twice, [])

    def test_the_english_texts_use_the_english_names(self):
        # the Check (never "Kontrol") and the `ask` card (never `sor`) in every English entry
        bad = [form for v in dil.EN.values() for form in formlar(v)
               if isinstance(form, str) and re.search(r"\bKontrol\b|`sor`", form)]
        self.assertEqual(bad, [])


class DilTest(unittest.TestCase):
    def test_the_code_and_its_default(self):
        self.assertEqual(dil.kod({}), "tr")
        self.assertEqual(dil.kod({"dil": "en"}), "en")
        self.assertEqual(dil.kod({"dil": "de"}), "tr")
        self.assertEqual(dil.kod("en"), "en")
        # every spelling of the key (bin/names.py: dil / language), the write form first when both are there
        self.assertEqual(dil.kod({"language": "en"}), "en")
        self.assertEqual(dil.kod({names.CONFIG.LANGUAGE: "tr", "dil": "en"}), "tr")
        self.assertEqual(dil.kod({"dil": "tr", names.CONFIG.LANGUAGE: "en"}), "en")

    def test_the_file_is_read_in_any_spelling(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "office.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"language": "en"}, f)
            old, dil.CONFIG = dil.CONFIG, path
            try:
                self.assertEqual(dil.kod(), "en")
            finally:
                dil.CONFIG = old

    def test_turkish_is_the_source_and_placeholders_fill_in_both(self):
        self.assertEqual(dil.t("Dil şunlardan biri olmalı: {diller}.", "tr", diller="tr, en"),
                         "Dil şunlardan biri olmalı: tr, en.")
        self.assertEqual(dil.t("Dil şunlardan biri olmalı: {diller}.", "en", diller="tr, en"),
                         "Language must be one of: tr, en.")
        self.assertEqual(dil.t("bilinmeyen bir metin", "en"), "bilinmeyen bir metin")

    def test_an_error_keeps_its_field_and_translates_later(self):
        e = ayarlar.proje_dogrula({}, "Kötü Ad", {"description": ""})
        self.assertIn("Açıklama zorunlu.", e)  # still the Turkish string itself
        self.assertEqual([x.alan for x in e], ["ad", "description", "path"])
        self.assertNotIn("Açıklama zorunlu.", [dil.cevir(x, {"dil": "en"}) for x in e])
        # the page's form field (the /api/ayarlar body's names wait for phase 3), whatever key the validator names
        with self.assertRaises(ayarlar.Hata) as c:
            with tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "office.json")
                with open(path, "w", encoding="utf-8") as f:
                    json.dump({"projects": {}}, f)
                ayarlar.islem(path, tmp, {"islem": "genel", "sahip_adi": ""})
        self.assertEqual([x.alan for x in c.exception.hatalar], ["sahip_adi"])
        self.assertEqual(npc_sohbet.dogrula({"acik": 1})[0].alan, "npc_sohbet")
        self.assertEqual(dil.dogrula("de")[0].alan, "dil")


class AyarTest(unittest.TestCase):
    """The language on the Ayarlar path (bin/ayarlar.py islem genel)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "ofis.json")
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"ofis_adi": "Ofis", "projects": {}}, f)

    def oku(self):
        with open(self.path, encoding="utf-8") as f:
            return json.load(f)

    def test_saving_english_writes_it_and_says_it_changed(self):
        out = ayarlar.islem(self.path, self.tmp.name, {"islem": "genel", "dil": "en"})
        self.assertEqual(self.oku()[names.CONFIG.LANGUAGE], "en")
        self.assertNotIn("dil", self.oku())  # the old file is written whole in the write form's keys
        self.assertEqual(self.oku()[names.CONFIG.OFFICE_NAME], "Ofis")
        self.assertTrue(out["dil_degisti"])
        self.assertEqual(out["alanlar"], ["dil"])
        again = ayarlar.islem(self.path, self.tmp.name, {"islem": "genel", "dil": "en"})
        self.assertFalse(again["dil_degisti"])

    def test_an_unknown_language_is_refused_under_its_field(self):
        with self.assertRaises(ayarlar.Hata) as c:
            ayarlar.islem(self.path, self.tmp.name, {"islem": "genel", "dil": "de"})
        self.assertEqual(c.exception.durum, 400)
        self.assertEqual([x.alan for x in c.exception.hatalar], ["dil"])
        self.assertNotIn(names.CONFIG.LANGUAGE, self.oku())
        for bad in (None, 1, "EN", ["en"]):
            with self.assertRaises(ayarlar.Hata):
                ayarlar.islem(self.path, self.tmp.name, {"islem": "genel", "dil": bad})

    def test_the_settings_answer_and_the_live_keys_carry_it(self):
        self.assertIn(names.CONFIG.LANGUAGE, ayarlar.CANLI_ANAHTARLAR)
        o = ayarlar.ozet({names.CONFIG.LANGUAGE: "en", "projects": {}})
        self.assertEqual(o["dil"], "en")
        self.assertEqual(o["kurallar"]["diller"], ["tr", "en"])
        self.assertEqual(ayarlar.ozet({"projects": {}})["dil"], "tr")

    def test_the_flag_for_a_fresh_ceo_session(self):
        self.assertTrue(ceo.yenile_iste(self.tmp.name, "2026-11-18T10:00:00"))
        self.assertTrue(os.path.exists(os.path.join(self.tmp.name, ceo.YENILE_DOSYASI)))
        self.assertFalse(ceo.yenile_iste(self.tmp.name, "2026-11-18T10:01:00"))


class CeoTest(unittest.TestCase):
    def test_the_reminder_line_in_both_languages_is_added_and_stripped(self):
        tr = sahip.hatirlatma("Ayşe")
        en = sahip.hatirlatma("Ayşe", "en")
        self.assertEqual(tr, "(Ayşe'ye Türkçe ve sade yaz.)")
        self.assertEqual(en, "(Reply to Ayşe in plain English.)")
        for line in (tr, en):
            self.assertEqual(sahip.hatirlatmayi_sil("Merhaba\n" + line), "Merhaba")
        self.assertEqual(ceo.with_reminder("Merhaba", "Ayşe", "en"), "Merhaba\n" + en)
        self.assertEqual(ceo.with_reminder("Merhaba\n" + tr, "Ayşe", "en"), "Merhaba\n" + tr)  # once
        # only as its own last line
        self.assertEqual(sahip.hatirlatmayi_sil("x (Reply to Ayşe in plain English.)"),
                         "x (Reply to Ayşe in plain English.)")

    def test_the_system_text_follows_the_language(self):
        self.assertIn("Türkçe", ceo.ceo_system_prompt("Ayşe"))
        en = ceo.ceo_system_prompt("Ayşe", "en")
        self.assertIn("in English", en)
        self.assertIn("Ayşe", en)

    def test_the_owner_suffixes_in_english(self):
        self.assertEqual(sahip.ek_dilde("Ayşe", "in", "en"), "Ayşe's")
        self.assertEqual(sahip.ek_dilde("Ayşe", "e", "en"), "Ayşe")
        self.assertEqual(sahip.ek_dilde("Ayşe", "e"), "Ayşe'ye")
        self.assertEqual(sahip.ekler({"sahip_adi": "Ayşe", "dil": "en"})["in"], "Ayşe's")
        self.assertEqual(sahip.ekler({"sahip_adi": "Ayşe"})["in"], "Ayşe'nin")


@unittest.skipUnless(NODE, "node is not installed")
class SayfaTest(unittest.TestCase):
    """A few page helpers under English (OFIS_DIL=en) and unchanged under Turkish."""

    def test_the_server_sends_the_field_with_each_error(self):
        body = {"hatalar": ["Description is required.", "Folder not found: /x"], "alanlar": ["description", "path"]}
        self.assertEqual(run_js(f"ayarlar.sunucuHatalari({json.dumps(body)})"),
                         [{"alan": "description", "metin": "Description is required."},
                          {"alan": "path", "metin": "Folder not found: /x"}])
        # an older answer without alanlar: the Turkish text still finds its field
        self.assertEqual(run_js("ayarlar.sunucuHatalari({hatalar: ['Açıklama zorunlu.']})", "tr"),
                         [{"alan": "description", "metin": "Açıklama zorunlu."}])

    def test_the_language_body(self):
        self.assertEqual(run_js("ayarlar.dilGovdesi('en', {diller: ['tr', 'en']})"),
                         {"govde": {"islem": "genel", "dil": "en"}})
        self.assertIn("hata", run_js("ayarlar.dilGovdesi('de', {diller: ['tr', 'en']})"))

    def test_a_tier_shows_the_turkish_word_under_tr_and_the_code_under_en(self):
        # the page holds the write form (web/kanon.js); an older spelling and an unknown value are read too
        expr = "['code', 'kod', 'easy', 'review', 'approval', 'uydurma', ''].map((x) => ofis_text.katmanAdi(x))"
        files = ("ofis-text.js",)
        self.assertEqual(run_js(expr, "tr", files), ["kod", "kod", "kolay", "inceleme", "onay", "uydurma", ""])
        self.assertEqual(run_js(expr, "en", files), ["code", "code", "easy", "review", "approval", "uydurma", ""])

    def test_t_and_the_locale(self):
        files = ("i18n.js",)
        self.assertEqual(run_js("[i18n.t('Dil kaydedildi.'), i18n.yerel()]", "en", files), ["Language saved.", "en-GB"])
        self.assertEqual(run_js("[i18n.t('Dil kaydedildi.'), i18n.yerel()]", "tr", files), ["Dil kaydedildi.", "tr-TR"])
        self.assertEqual(run_js("i18n.t('yok {x}', {x: 3})", "en", files), "yok 3")

    def test_a_few_renderers_in_both_languages(self):
        files = ("ayarlar.js", "limitler.js", "ofis-text.js")
        expr = ("[ayarlar.acikIsMetni(1), ayarlar.acikIsMetni(3), "
                "limitler.limitPill({haftalik: {yuzde: 54}, bes_saat: {yuzde: 12}}).metin, ofis_text.tokenMetni(182000)]")
        self.assertEqual(run_js(expr, "en", files), ["1 open job", "3 open jobs", "Subscription: Claude weekly 54% · 5-hour 12%", "182K tokens"])
        self.assertEqual(run_js(expr, "tr", files), ["1 açık iş", "3 açık iş", "Abonelik: Claude haftalık %54 · 5 saatlik %12", "182 bin token"])

    def test_the_owner_suffix_in_english(self):
        files = ("ofis-davranis.js",)
        self.assertEqual(run_js("[ofis_davranis.sahipEk('Ayşe', 'in'), ofis_davranis.sahipEk('Ayşe', 'e')]", "en", files),
                         ["Ayşe's", "Ayşe"])
        self.assertEqual(run_js("ofis_davranis.sahipEk('Ayşe', 'in')", "tr", files), "Ayşe'nin")

    def test_the_scene_in_english_and_unchanged_in_turkish(self):
        # phase 2: the org chart's root, a staff card, an NPC's desk line and an actor's label
        files = ("ofis-sahne.js", "ofis-davranis.js")
        expr = ("(() => { const g = ofis_sahne.orgSemasi({tasks: [], sessions: []}, '2026-11-18T10:30:00'); "
                "const kart = ofis_sahne.doktorKarti({tasks: []}, Date.parse('2026-11-18T10:00:00Z')); "
                "return [g.alt, kart.satirlar[0].ad, kart.satirlar[0].metin, ofis_davranis.masaSozu('ik', {tasks: []}, 0), "
                "ofis_davranis.etiketCevir('blog · Kıdemli Backend', 'blog'), ofis_davranis.etiketCevir('Yazılım Müdürü')]; })()")
        self.assertEqual(run_js(expr, "en", files),
                         ["founder", "Status", "The office is healthy", "at the desk · no jobs at work right now",
                          "blog · Senior Backend", "Software Manager"])
        self.assertEqual(run_js(expr, "tr", files),
                         ["kurucu", "Durum", "Ofis sağlıklı", "masasında · şu an çalışan iş yok",
                          "blog · Kıdemli Backend", "Yazılım Müdürü"])

    def test_the_schedule_tab_follows_the_language(self):
        import zamanla  # noqa: E402
        files = ("ofis-text.js",)
        cases = [list(range(7)), [0, 1, 2, 3, 4], [5, 6], [0, 4], [2]]
        expr = json.dumps([{"gunler": g, "saat": "09:00", "zaman": "eski"} for g in cases]) + \
            ".map((s) => ofis_text.zamanlamaMetni(s))"
        # Turkish: word for word what bin/zamanla.py when_text writes
        defs = [{zamanla.B.DAYS: [zamanla.DAYS[i] for i in g], zamanla.B.TIME: "09:00"} for g in cases]
        self.assertEqual(run_js(expr, "tr", files), [zamanla.when_text(d) for d in defs])
        self.assertEqual(run_js(expr, "en", files), ["every day 09:00", "every weekday 09:00", "weekend 09:00",
                                                     "Monday, Friday 09:00", "Wednesday 09:00"])
        self.assertEqual(run_js("ofis_text.zamanlamaMetni({zaman: 'her gün 07:00'})", "en", files), "her gün 07:00")
        reasons = ["art arda 2 koşu başarısız oldu", "Kontrol kaydı değişmiş", "Selin'in isteğiyle duraklatıldı",
                   "elle: tatil"]
        expr = json.dumps(reasons) + ".map((r) => ofis_text.duraklatmaNedeni(r))"
        self.assertEqual(run_js(expr, "tr", files), reasons)
        self.assertEqual(run_js(expr, "en", files), ["2 runs in a row failed", "the Check record changed",
                                                     "paused at Selin's request", "elle: tatil"])
        # the reasons the page knows are the ones bin/zamanla.py writes
        code = (BIN / "zamanla.py").read_text(encoding="utf-8")
        for src in ("art arda {count} koşu başarısız oldu", '"Kontrol kaydı değişmiş"', "isteğiyle duraklatıldı"):
            self.assertIn(src, code)

    def test_the_answered_refusals_and_the_manager_titles_in_english(self):
        files = ("ofis-text.js",)
        server = (BIN / "server.py").read_text(encoding="utf-8")
        sent = re.search(r'^ALREADY_SENT_TEXT = "(.+)"$', server, re.M).group(1)
        answered = re.search(r'^ANSWERED_TEXT = "(.+)"$', server, re.M).group(1)
        expr = (f"[ofis_text.answerResult(409, {{kod: 'cevap-iletildi', error: {json.dumps(sent)}}}).text, "
                f"ofis_text.answerResult(409, {{kod: 'cevap-iletildi', error: {json.dumps(answered)}}}).text, "
                "ofis_text.mudurKarti({durum: 'cevapladi', unvan: 'Yazılım Müdürü', cevap: 'x'}).rozet, "
                "ofis_text.mudurKarti({durum: 'bakiyor', unvan: 'QA Müdürü'}).rozet, "
                "ofis_text.bolumBasligi('Nasıl geri alınır'), ofis_text.bolumBasligi('Check (evidence)'), "
                "ofis_text.bolumBasligi('Bilinmeyen')]")
        self.assertEqual(run_js(expr, "en", files),
                         ["Your answer to this decision was already delivered; the CEO will update the note.",
                          "This decision has already been answered.", "Manager's decision · Software Manager",
                          "QA Manager is looking", "How to undo it", "Check (evidence)", "Bilinmeyen"])
        self.assertEqual(run_js(expr, "tr", files),
                         [sent, answered, "Müdür kararı · Yazılım Müdürü", "QA Müdürü bakıyor", "Nasıl geri alınır",
                          "Kontrol (kanıt)", "Bilinmeyen"])
        # every section title bin/state.py sends has its English title on the page
        import state  # noqa: E402
        titles = sorted({t for v in state.EVIDENCE_OF.values() for t in v})
        shown = run_js(json.dumps(titles) + ".map((x) => ofis_text.bolumBasligi(x))", "en", files)
        self.assertEqual([t for t, e in zip(titles, shown) if TR_HARF.search(e) or e == t and t != "Check (evidence)"],
                         [])

    def test_the_approval_buttons_send_what_the_parser_accepts(self):
        import akis  # noqa: E402
        sent = run_js("[i18n.t('Onaylıyorum'), i18n.t('Hayır')]", "en", ("i18n.js",))
        self.assertEqual(sent, ["I approve", "No"])
        self.assertTrue(akis.is_approval(sent[0]))
        self.assertFalse(akis.is_approval(sent[1]))
        self.assertIn("submit(T('Onaylıyorum'))", (WEB / "app.js").read_text(encoding="utf-8"))


TR_HARF = re.compile(r"[çğıöşüÇĞİÖŞÜ]")


def anahtar(*parcalar):
    """The one bin/dil.py EN key that starts with parcalar[0] and contains the rest."""
    found = [k for k in dil.EN if k.startswith(parcalar[0]) and all(p in k for p in parcalar[1:])]
    if len(found) != 1:
        raise AssertionError(f"{parcalar!r}: {len(found)} keys")
    return found[0]


def yasam_bildirimleri(kod, used=None):
    """[(name, notice text without the system prefix)] of every job lifecycle template of bin/dil.py in language kod,
    filled the way bin/postoffice.py, kontrol.py, akis.py, mudur.py and dispatcher.py fill them."""
    cfg = {"dil": kod}
    ek = sahip.ekler(cfg)
    stem = "2026-12-16-101500-blog"
    v = dict(proje="blog", what=f"Login fix ({stem})", baslik="Login fix", stem=stem, sahip_e=ek["e"],
             sahip_in=ek["in"], sahip=ek["adi"], cevapla="office.py answer", dk=12, n=2, cikis=1, son="> exit 1",
             grup="akis-2612-101500-blog", kart="2026-12-16-blog-approval-akis", karar="2026-12-16-blog-soru-1a2b3c4d",
             middle="", quote_metin="> Which date format?", unvan="Yazılım Müdürü", soru="> Which date format?",
             cevap_metni="> ISO 8601.", dep="2026-12-16-100000-blog", sinir=2, rapor="> Fixed; 12 tests pass.",
             eski="easy", yeni_katman="general", yeni="2026-12-16-101600-blog", why="", adim=3, turu="code",
             devam="office.py workflow-decision g resume", iptal="office.py workflow-decision g cancel",
             yedek="Uzman (Sonnet)", saat="14:00", metin="Disk full.", arac="Bash", raise_it="`office.py budget x 6`")
    used = set() if used is None else used

    def t(key, **x):
        used.add(key)
        return dil.t(key, cfg, **{**v, **x})

    nok = t("Güvenilir kontrol kaydı bulunamadı; iş kanıtsız kapatılmadı.")
    step_head = t("{proje} akış adımı bitti ({adim}/{toplam} · {turu})", adim=2, toplam=5)
    return [
        ("adim", t(anahtar("{step_head}: {what}."), step_head=step_head) + "\n> Plan written."),
        ("takildi", t(anahtar("{proje} işi takıldı: {what}. {nok}", "Projenin raporu:"), nok=nok) + "\n> Half done."),
        ("bitti", t(anahtar("{proje} işi bitti: {what}. Kontrol yok (yalnız")) + "\n> Fixed."),
        ("takildi", t("{proje} işi takıldı: {what}. Neden:") + "\n> The build is red."),
        ("durduruldu", t(anahtar("{proje} işi durduruldu:"), stop=t("Oturum durduruldu."),
                         reason=t("İşin çağrı sınırı aşıldı: {kullanilan} / {sinir} model çağrısı", kullanilan=41,
                                  sinir=40))),
        ("kota", t(anahtar("{proje} işi: {stem} üçüncü kez"))),
        ("kota", t(anahtar("{proje} işi: {stem} kota döndüğü"))),
        ("izin", t(anahtar("{proje} işi izin onayı bekliyor:"))),
        ("ilerlemiyor", t(anahtar("{proje} işi ilerlemiyor:"))),
        ("ilerlemiyor", t(anahtar("{proje} işinin oturumu kapanmış:"))),
        ("diger", t(anahtar("{proje} işi Claude ile sürüyor:", "iş sahibin onayıyla"), neden="limit")),
        ("diger", t(anahtar("{proje} işi Claude ile sürüyor:", "ikinci seçenek"), neden="limit")),
        ("diger", t(anahtar("{proje} işi yeniden sırada:"), neden="limit")),
        ("diger", t(anahtar("{proje} işi abonelikle sürüyor:"), neden="limit")),
        ("diger", t(anahtar("{proje} işi izin onayı istedi:"))),
        ("takildi", t("{proje} işi takıldı: {baslik} ({stem}). {metin} {sahip_e} sor.")),
        ("takildi", t("{proje} işi takıldı: {what}. {nok} {sahip_e} bildir.", nok=nok)),
        ("takildi", t(anahtar("{proje} işi takıldı: {what}. Kontrol çalıştırılmadı"), neden="timeout")),
        ("bitti", t("{proje} işi bitti: {what}. Kontrol yok. Özet:\n{rapor}")),
        ("bitti", t(anahtar("{proje} işi bitti: {what}. Kontrol geçti"), n=1)),
        ("yukseltme", t(anahtar("{proje} işi bir üst katmana taşındı:"))),
        ("takildi", t(anahtar("{proje} işi takıldı: {what}. Kontrol {n}."))),
        ("akis-durdu", t(anahtar("{proje} akışı durdu:"), neden=t("bulunamadı"), baslik="Login fix")),
        ("onay", t(anahtar("{proje} akışı onay bekliyor:"))),
        ("soru", t(anahtar("{proje} soruyor (karar:"))),
        ("mudur", t(anahtar("{proje} sorusunu {unvan} cevapladı:"), stem=v["karar"])),
        ("engel", t(anahtar("{proje} işi bekliyor:"), durum=t("takıldı"))),
        ("birikti", t(anahtar("Onay bekleyen {n} kart var"), n=3)),
        ("diger", t(anahtar("{unvan} kotada;"))),
        ("diger", t(anahtar("{proje} işinin başlatılması doğrulanamadı:"))),
        ("diger", t(anahtar("{proje} işi sırada bekliyor:", "güvenmiyor"), neden="not trusted")),
        ("diger", t(anahtar("{proje} işi sırada bekliyor:", "bulunamadı"))),
        ("baslatilamadi", t(anahtar("{proje} işi başlatılamadı:"), neden="claude not found")),
    ]


@unittest.skipUnless(NODE, "node is not installed")
class BildirimKartiTest(unittest.TestCase):
    """Every job lifecycle notice of bin/dil.py, rendered in English on an English page, gets the same chat card as
    its Turkish twin on a Turkish page (web/ofis-text.js bildirimKarti): kind, tone, links and the same table, its
    labels translated; no Turkish word left on the English card."""

    @classmethod
    def setUpClass(cls):
        files = ("ofis-text.js",)
        cls.kartlar = {}
        for kod in ("tr", "en"):
            notices = yasam_bildirimleri(kod)
            cls.kartlar[kod] = list(zip(notices, run_js(
                f"{json.dumps([n for _, n in notices])}.map((x) => ofis_text.bildirimKarti(x))", kod, files)))
        cls.en = en_sozluk()

    def test_every_template_is_covered(self):
        # a new lifecycle template must be added to yasam_bildirimleri (and get its English card pattern)
        used = set()
        yasam_bildirimleri("en", used)
        lifecycle = [k for k in dil.EN if re.match(r"\{(proje|step_head|unvan)\}(:| (işi|işinin|akış|akışı|soruyor|"
                                                    r"sorusunu|kotada)\b)", k) and len(k) > 20]  # not the bare "{proje} işi" label
        self.assertGreater(len(lifecycle), 25)
        self.assertEqual([k[:60] for k in lifecycle if k not in used], [])

    def test_the_english_card_matches_the_turkish_one(self):
        for ((tur, tr_text), tr), ((_, en_text), en) in zip(self.kartlar["tr"], self.kartlar["en"]):
            with self.subTest(tur=tur, en=en_text[:70]):
                self.assertEqual(tr["tur"], tur, tr_text[:120])
                self.assertEqual(en["tur"], tur, en_text[:120])
                for key in ("tone", "ikon", "is", "karar", "not", "klasor"):
                    self.assertEqual(en[key], tr[key], key)
                self.assertEqual([lbl for lbl, _ in en["satirlar"]],
                                 [self.en.get(lbl, lbl) for lbl, _ in tr["satirlar"]])
                self.assertEqual(en["etiket"], self.en.get(tr["etiket"], tr["etiket"]))
                for (lbl, tr_val), (_, en_val) in zip(tr["satirlar"], en["satirlar"]):
                    if lbl in ("Proje", "İş", "Karar kartı", "Yeni iş", "Akış", "Bekleyen kart"):
                        self.assertEqual(en_val, tr_val, lbl)
                if tur != "diger":
                    shown = [en["etiket"], en["baslik"]] + [x for row in en["satirlar"] for x in row]
                    self.assertEqual([s for s in shown if TR_HARF.search(str(s)) or "Kontrol" in str(s)], [])

    def test_the_ceo_only_parts_are_hidden_in_english_too(self):
        for (_, en_text), en in self.kartlar["en"]:
            with self.subTest(en=en_text[:70]):
                self.assertNotIn("office.py", en["ham"])
                self.assertNotRegex(en["ham"], r"\bSelin\b")


def diger_bildirimleri(kod):
    """[(card kind, notice text without the system prefix)] of every other CEO notice (morning summary, end of day,
    model cards and reminders, the advisor pilot, Ar-Ge, Yakala, memory health, schedules, announcements, group
    reports, orphan sessions, prompt audits, usage limits, the server room, settings) in language kod, built by the
    functions the server calls. The data is plain ASCII, so any Turkish letter in an English notice is the office's."""
    S = names.STATUS
    cfg = {"dil": kod, names.CONFIG.VAULT_FOLDER: "/tmp/v/OFIS"}
    v = {"biten": [{"_kayit": True, "kontrol_sonuc": names.CHECK_RESULT.PASSED}, {"_kayit": False}],
         "harcama": {"usd": 0.41, "token": 182000}, "kararlar": [1, 2], "mudur": [{"degisti": True}, {}],
         "mudur_deniz": [1], "takilan": [{"status": S.FAILED, "title": "Daily scan"}, {"status": S.STUCK}],
         "sirada": [1], "zamanlanmis": [1, 2], "oneriler": [1], "domain": [],
         "limitler": "Claude kullanım sınırı: x", "limitler_en": "Claude usage limit: x"}
    st = {"gun": "2026-12-16", "olcum": {"sayilar": {"bitti": 4, "tikandi": 1, "basarisiz": 0, "kontrol_ilk": 3,
                                                       "kontrol": 4, "harcama_is": 4, "usd": 1.2, "token": 250000},
                                         "kotu": [1, 2]},
          "is": "2026-12-16-210000-arge.md", "butce": 1.5, "atlananlar": ["2026-12-14"],
          "limitler": "Claude kullanım sınırı: x", "limitler_en": "Claude usage limit: x",
          "rapor": {"oneriler": [{"tur": "kod"}, {"tur": "claude-md"}, {"gelistirici": True}], "metin": "Two fixes."}}
    ms = {"proje": "blog", "katman": "code", "mevcut_model": "opus", "onerilen_model": "sonnet",
          "oneri_notu": "2026-12-16-blog-model.md", "basari": True, "pilot_isler": [1, 2, 3],
          "sonuc_notu": "2026-12-16-blog-result.md"}
    entry = {"is": "2026-12-16-090000-arge.md", "baslik": "New models", "gun": "2026-12-16", "metin": "Found two.",
             "kartlar": [{"kart": "2026-12-16-arge-card.md"}]}
    item = {"tur": "url", "host": "example.com", "not_adi": "Capture-2026-12-16-ab", "is": "2026-12-16-100000-arge.md",
            "rapor": {"oneri": "fikir al", "metin": "Nice."}}
    rec = {"teslim": {"a": {"durum": duyuru.ILETILDI}, "b": {"durum": duyuru.ILETILEMEDI}}, "not": "Duyuru-x.md",
           "metin": "No release this week.", "bitis": "2026-12-20"}
    group = {"projects": ["blog"], "statuses": {S.DONE: 2, S.STUCK: 1}, "per_verified": 0.2,
             "tokens_per_verified": 40000, "rows": [{"status": S.DONE, "moved": False, "step": ""}] * 3,
             "state": {"baslik": "Login fix"}, "group": "akis-2612-101500-blog", "tokens": 120000, "total": 0.61,
             "rework": {"x": 1}, "events": [], "trial_count": 1, "trial_total": 0.05}
    audit = {"rapor": {"oneriler": [1, 2], "metin": "## Özet\nTwo lines."}, "not_adi": "PromptAudit-2026-12-16",
             "kart": "2026-12-16-audit-card.md", "is": "2026-12-16-110000-arge.md"}
    defn = {zamanla.B.PROJECT: "blog", zamanla.B.TITLE: "Daily scan", zamanla.B.NAME: "daily-scan"}
    now = datetime(2026, 12, 16, 9, 0, tzinfo=timezone.utc).timestamp()
    domain = sistem.DomainKontrol._metin
    sp = names.PREFIXES.SYSTEM
    out = [
        ("sabah", ozet.bildirim("2026-12-16", v, cfg)),
        ("gunsonu", gunsonu.bildirim(st, cfg)),
        ("gunsonu", gunsonu.bildirim(dict(st, olcum={"sayilar": st["olcum"]["sayilar"], "kotu": []}), cfg)),
        ("gunsonu", gunsonu.bildirim(dict(st, **{"is": "", "is_hatasi": "queue full"}), cfg)),
        ("gunsonu-oneri", gunsonu.oneri_bildirimi(st, cfg)),
        ("kadro", model_secimi.proposal_notice(ms, {"pilot_is": 3}, cfg)),
        ("kadro-sonuc", model_secimi.result_notice(ms, cfg)),
        ("kadro-sonuc", model_secimi.result_notice(dict(ms, basari=False), cfg)),
        ("hatirlatma", model_secimi.card_reminder(ms, "2026-12-16-blog-model.md", 4, cfg)),
        ("hatirlatma", model_secimi.job_reminder(ms, "2026-12-16-090000-blog.md", 3, cfg)),
        ("diger", danisman.result_notice({"basari": True, "katman": "code", "model": "fable", "isler": [1, 2],
                                          "sonuc_notu": "2026-12-16-advisor.md"}, cfg)),
        ("arge", arge.bildirim(entry, None, cfg)),
        ("yakala", yakala.bildirim(item, cfg)),
        ("yakala", yakala.bildirim(dict(item, tur="dosya", dosya_adi="notes.pdf", rapor={"metin": ""}), cfg)),
        ("saglik", hafiza_saglik.bildirim("2026-12-16", [{"grup": "baglanti"}, {"grup": "eski"}, {"grup": "eski"}], 2,
                                         cfg)),
        ("zamanlama", sp + zamanla.notice_paused(defn, 2, "2026-12-16-090000-blog.md", S.STUCK, cfg)),
        ("zamanlama", sp + zamanla.notice_check_changed(defn, cfg)),
        ("zamanlama", sp + zamanla.notice_add_failed(defn, "2026-12-17T09:00", "queue full", cfg)),
        ("duyuru", duyuru.notice(rec, cfg)),
        ("duyuru", duyuru.notice({"teslim": {}, "not": "Duyuru-y.md", "metin": "Hi."}, cfg)),
        ("grup", rapor.notice_text(group, 2, cfg)),
        ("grup", rapor.notice_text(dict(group, per_verified=None, trial_count=0, tokens=0), 1, cfg)),
        ("diger", sahipsiz.notice("office-blog-1", "blog", "1a2b3c4d", datetime(2026, 12, 16, 9, 30, tzinfo=timezone.utc),
                                  5.5, timezone.utc, cfg)),
        ("diger", talimat_denetimi.bildirim(audit, cfg)),
        ("diger", talimat_denetimi.bildirim(dict(audit, kart="", rapor={"oneriler": [], "metin": ""}), cfg)),
        ("diger", limitler.bildirim("Haftalık", 80, {"yuzde": 83, "sifirlanma": now + 3 * 86400}, now, timezone.utc,
                                    cfg)),
        ("diger", limitler.bildirim("5 saatlik", 95, {"yuzde": 95, "sifirlanma": now + 3600}, now, timezone.utc, cfg)),
        ("sunucu", domain("blog", "blog.example.com", "acilmiyor", "timeout", [], cfg)),
        ("sunucu", domain("blog", "blog.example.com", "acilmiyor", "", [], cfg)),
        ("sunucu", domain("blog", "blog.example.com", "sertifika", 5, [], cfg)),
        ("sunucu", domain("blog", "blog.example.com", "sertifika", -1, [], cfg)),
        ("sunucu", domain("blog", "blog.example.com", "dns", "1.2.3.4", ["9.9.9.9"], cfg)),
        ("diger", ayarlar.bildirim({"islem": "proje-ekle", "ad": "blog"}, cfg)),
        ("diger", ayarlar.bildirim({"islem": "proje-guncelle", "ad": "blog", "ucretsiz_denetci_kaldirildi": True}, cfg)),
        ("diger", ayarlar.bildirim({"islem": "proje-sil", "ad": "blog"}, cfg)),
    ]
    for _, text in out:
        assert text.startswith(sp), text[:60]
    return [(tur, text[len(sp):]) for tur, text in out]


# sha256 of every Turkish notice of diger_bildirimleri, taken from the code before these notices followed the language
# (2026-12-17): a Turkish office's notices must stay byte for byte what they were. Taken again on 2026-12-30:
# the notices that go straight to the page (bin/dogrudan.py) lost the sentences written for the CEO.
DIGER_TR = "a3b3ba4c052e152e04e5e506d7b8114dbdb96742a96ca969c837b5a1d4f7b4c9"


class DigerBildirimlerTest(unittest.TestCase):
    """The CEO notices outside the job lifecycle follow ofis.json `language`: English in an English office, byte for
    byte the same in a Turkish one."""

    def test_turkish_stays_byte_for_byte(self):
        texts = "\n\x00".join(text for _, text in diger_bildirimleri("tr"))
        self.assertEqual(hashlib.sha256(texts.encode("utf-8")).hexdigest(), DIGER_TR)

    def test_english_has_no_turkish_word_outside_the_quotes(self):
        for tur, text in diger_bildirimleri("en"):
            with self.subTest(text=text[:70]):
                own = [line for line in text.splitlines() if not line.startswith(">")]
                self.assertEqual([line for line in own if TR_HARF.search(line)], [])
                self.assertNotRegex(text, r"\bKontrol\b|\bSelin['’](e|in)\b|\b(?:işi|iş|kartı|notu)\b")

    def test_english_differs_and_names_the_owner_bare(self):
        for (_, tr), (_, en) in zip(diger_bildirimleri("tr"), diger_bildirimleri("en")):
            with self.subTest(en=en[:70]):
                self.assertNotEqual(tr, en)
                if "Selin'e" in tr:
                    self.assertRegex(en, r"\bSelin\b")

    def test_the_parts_in_english(self):
        en = {"dil": "en"}
        self.assertEqual(model_secimi.who("sonnet", en), "Specialist (Sonnet)")
        self.assertEqual(model_secimi.who("claude-opus-5", en), "Senior (Claude-opus-5)")
        self.assertEqual(model_secimi.who("sonnet"), "Uzman (Sonnet)")
        self.assertEqual(dis_kodlayici.unvan("opencode-go/glm-5", en), "External coder (opencode-go/glm-5)")
        self.assertEqual(dis_kodlayici.unvan("opencode-go/glm-5"), "Dış kodlayıcı (opencode-go/glm-5)")
        self.assertEqual(ozet.tarih_metni("2026-12-17", en), "17 December 2026")
        self.assertEqual(ozet.tarih_metni("2026-12-17"), "17 Aralık 2026")
        self.assertEqual(zamanla.slot_text("2026-12-17T09:00", en), "Thursday 17 December 2026 09:00")
        self.assertEqual(zamanla.slot_text("2026-12-17T09:00"), "17 Aralık 2026 Perşembe 09:00")
        self.assertEqual(kontrol._quote("", cfg=en), "> (no text)")
        self.assertEqual(kontrol._quote(""), "> (metin yok)")
        self.assertEqual(akis._quote("x" * 20, 5, en).splitlines()[-1], "> (… shortened)")
        self.assertEqual(akis._quote("x" * 20, 5).splitlines()[-1], "> (… kısaltıldı)")
        self.assertEqual(limitler.satir({}, dil_kodu="en"), None)  # off without data: no line in either language

    def test_the_morning_and_end_of_day_lines_use_the_language_line_they_were_given(self):
        [(_, sabah)] = [x for x in diger_bildirimleri("en") if x[0] == "sabah"]
        self.assertIn("- Claude usage limit: x", sabah)
        [(_, sabah_tr)] = [x for x in diger_bildirimleri("tr") if x[0] == "sabah"]
        self.assertIn("- Claude kullanım sınırı: x", sabah_tr)


@unittest.skipUnless(NODE, "node is not installed")
class DigerBildirimKartiTest(unittest.TestCase):
    """The chat card of every other CEO notice: an English notice on an English page gets the same card as its
    Turkish twin on a Turkish page (kind, tone, links, the table's labels translated), and the parts written for the
    CEO stay hidden in English too."""

    @classmethod
    def setUpClass(cls):
        cls.kartlar = {}
        for kod in ("tr", "en"):
            notices = diger_bildirimleri(kod)
            cls.kartlar[kod] = list(zip(notices, run_js(
                f"{json.dumps([n for _, n in notices])}.map((x) => ofis_text.bildirimKarti(x))", kod,
                ("ofis-text.js",))))
        cls.en = en_sozluk()

    def test_an_old_turkish_notice_on_an_english_page_reads_like_the_english_one(self):
        # a notice stays as it was written; after a language change the card says its fixed words in English
        texts = [(i, text) for i, ((tur, text), _) in enumerate(self.kartlar["tr"]) if tur in ("sabah", "gunsonu", "saglik")]
        self.assertGreaterEqual(len(texts), 3)
        cards = run_js(f"{json.dumps([t for _, t in texts])}.map((x) => ofis_text.bildirimKarti(x))", "en", ("ofis-text.js",))
        for (i, text), card in zip(texts, cards):
            with self.subTest(text=text[:60]):
                en = self.kartlar["en"][i][1]
                self.assertEqual((card["baslik"], card["satirlar"]), (en["baslik"], en["satirlar"]))

    def test_a_language_change_redraws_what_a_state_push_does_not(self):
        app = (WEB / "app.js").read_text(encoding="utf-8")
        body = app[app.index("dilDinle(() => {"):]
        body = body[:body.index("\n});\n")]
        for call in ("renderChat(false)",
                     "renderFeed()",
                     "renderGuven()",
                     "renderCeoRozet()",
                     "delete kartVeriZamani[k]",
                     "kartGoster(false)"):
            self.assertIn(call, body)
        # a feed line keeps a function, not a text frozen in the language of its moment
        self.assertNotRegex(app, r"pushFeed\((?!\(\) =>|text, )[^)]*T\(")

    def test_the_servers_events_on_an_english_page(self):
        import transcript
        events = {transcript.HANDOFF_LINE: "The CEO goes on in a fresh session · handoff note given",
                  "CEO yeni oturumla devam ediyor (yeni gün); devir notu verildi":
                      "The CEO goes on in a fresh session (a new day); handoff note given",
                  "CEO oturumu yenilenemedi (2 iş, yeni gün); mesaj eski oturuma iletiliyor":  # an error's text stays
                      "The CEO session could not be renewed (2 iş, yeni gün); the message goes to the old session",
                  "hata: 2 iş, 3 öneri": "hata: 2 iş, 3 öneri"}
        cases = {"2 iş: 1 bitti, 1 takıldı": "2 jobs: 1 done, 1 stuck",
                 "446 bin token · API karşılığı ~$1.18": "446k tokens · API equivalent ~$1.18",
                 "1 (başlatılamayan 1: 3 iş ve 2 öneri)": "1 (could not start 1: 3 iş ve 2 öneri)",  # a title is never touched
                 "1; değerlendirme işi eklenemedi (2 iş (3 öneri)), sunucu yeniden deniyor.":
                     "1; the review job could not be added (2 iş (3 öneri)), the server is trying again.",
                 "2 işlem · 2 işA · 2 iş2 · x2 iş": "2 işlem · 2 işA · 2 iş2 · x2 iş"}  # only whole words
        files = ("sunucu-sozu.js",)
        expr = f"{json.dumps(list(events))}.map(sunucu_sozu.olaySozu)"
        self.assertEqual(run_js(expr, "en", files), list(events.values()))
        self.assertEqual(run_js(expr, "tr", files), list(events))
        expr = f"{json.dumps(list(cases))}.map(sunucu_sozu.sunucuSozu)"
        self.assertEqual(run_js(expr, "en", files), list(cases.values()))
        self.assertEqual(run_js(expr, "tr", files), list(cases))

    def test_the_english_card_matches_the_turkish_one(self):
        for ((tur, tr_text), tr), ((_, en_text), en) in zip(self.kartlar["tr"], self.kartlar["en"]):
            with self.subTest(tur=tur, en=en_text[:70]):
                self.assertEqual(tr["tur"], tur, tr_text[:120])
                self.assertEqual(en["tur"], tur, en_text[:120])
                for key in ("tone", "ikon", "is", "karar", "not", "klasor"):
                    self.assertEqual(en[key], tr[key], key)
                self.assertEqual([lbl for lbl, _ in en["satirlar"]],
                                 [self.en.get(lbl, lbl) for lbl, _ in tr["satirlar"]])
                self.assertEqual(en["etiket"], self.en.get(tr["etiket"], tr["etiket"]))
                for (lbl, tr_val), (_, en_val) in zip(tr["satirlar"], en["satirlar"]):
                    if lbl in ("Proje", "Not", "Rapor", "Rapor notu", "Kart sayısı", "Bağlantı", "Dosya", "Açık kalan",
                               "Kod düzeltmesi", "Kural önerisi", "Kontrol geçen"):
                        self.assertEqual(en_val, tr_val, lbl)
                shown = [en["etiket"], en["baslik"]] + [x for row in en["satirlar"] for x in row]
                self.assertEqual([s for s in shown if TR_HARF.search(str(s)) or "Kontrol" in str(s)], [])

    def test_the_ceo_only_parts_are_hidden_in_english_too(self):
        for (_, en_text), en in self.kartlar["en"]:
            with self.subTest(en=en_text[:70]):
                self.assertNotIn("office.py", en["ham"])
                self.assertNotIn("log.md", en["ham"])
                self.assertNotRegex(en["ham"], r"\bSelin\b")


if __name__ == "__main__":
    unittest.main()
