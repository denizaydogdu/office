"""What sessions and reviewers are told follows the office's language (office.json `language`, bin/dil.py kod).

With `language: tr` (or none) every prompt, contract section and session message must stay byte for byte what it was
before the English option reached them: the PINNED hashes below were taken from the Turkish texts before the change,
so any drift in a Turkish text fails here. With `language: en` the same texts are English and ask for English replies,
and the parsers of the reviewers' reply words read both languages."""
import hashlib
import json
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bin"))
sys.path.insert(0, HERE)
import akis  # noqa: E402
import kontrol  # noqa: E402
import denetci  # noqa: E402
import dil  # noqa: E402
import dis_kodlayici  # noqa: E402
import duyuru  # noqa: E402
import hafiza  # noqa: E402
import launch  # noqa: E402
import mudur  # noqa: E402
import names  # noqa: E402
import sahip  # noqa: E402
import sorumlu  # noqa: E402
import uzmanlik  # noqa: E402

OWNER = "Ayşe"
SESSION = f"{names.SESSION_PREFIX}blog-1110-183820-ab12"
P = names.CONFIG.PROJECTS
ANNOUNCEMENTS = [{"id": "20261110-183820-ab12", "metin": "Bu hafta yayın yok.", "bitis": "2026-11-20T10:00:00"}]


def _cfg(language=None, lead=False):
    project = {P.PATH: "/tmp/blog", P.NOTES: "Never push to main. Ask before deleting a file. Uses Python 3.",
               P.SENSITIVE_PATHS: ["auth/", "payments/"]}
    if lead:
        project[P.LEAD] = {P.LEAD.DELIVERY: ["A short report."], P.LEAD.NEVER: "Never touch prod."}
    cfg = {names.CONFIG.OWNER_NAME: OWNER, names.CONFIG.PROJECTS: {"blog": project}}
    if language:
        cfg[names.CONFIG.LANGUAGE] = language
    return cfg


def _state():
    steps = [{"adim": 1, "tur": names.STEP.PLAN, "isler": ["a"], "ciktilar": []},
             {"adim": 2, "tur": names.STEP.PLAN_REVIEW, "isler": ["b"], "ciktilar": []},
             {"adim": 3, "tur": names.STEP.CODE, "isler": ["c"], "ciktilar": []},
             {"adim": 4, "tur": names.STEP.CODE_REVIEW, "isler": ["d"], "ciktilar": []}]
    return {"baslik": "Giriş sayfası", "grup": "g1", "proje": "blog", "sablon": "develop", "adimlar": steps,
            "brief": {"hedef": "Giriş sayfası e-posta ile çalışsın."}}


ITEMS = [{"no": 1, "denetci": "codex", "satir": "MAJOR: a.py:3 boş parola"},
         {"no": 2, "denetci": "agy", "satir": "BLOCKER: b.py:9 SQL enjeksiyonu"}]
TABAN = "0123456789abcdef0123456789abcdef01234567"


def texts():
    """name -> text: every text this test pins, built with fixed inputs under the language in force."""
    state = _state()
    out = {
        "launch.contract": launch.contract("blog", SESSION),
        "launch.contract.code": launch.contract("blog", SESSION, tier=names.TIER.CODE, duyurular=ANNOUNCEMENTS,
                                                dosyalar=True),
        "sorumlu.section": sorumlu.sozlesme_bolumu(_cfg(dil.kod()), "blog"),
        "sorumlu.section.lead": sorumlu.sozlesme_bolumu(_cfg(dil.kod(), lead=True), "blog"),
        "uzmanlik.section": uzmanlik.sozlesme_bolumu("backend", "claude-opus-4-1"),
        "uzmanlik.section.fable": uzmanlik.sozlesme_bolumu("analysis", "fable"),
        "hafiza.head": hafiza.bolum_basi(),
        "duyuru.section": duyuru.sozlesme_bolumu(ANNOUNCEMENTS),
        "akis.review_rules": akis.review_rules(),
        "akis.head.plan": akis._head(state, 0, ""),
        "akis.head.plan_review": akis._head(state, 1, ""),
        "akis.head.code": akis._head(state, 2, ""),
        "akis.head.code_review": akis._head(state, 3, TABAN),
        "akis.head.code_review.nobase": akis._head(state, 3, ""),
        "akis.codex": akis.codex_prompt(state, TABAN, "a.py | 3 +-"),
        "akis.plan_codex": akis.plan_prompt(state, "1. a.py"),
        "akis.section": akis._section("Plan", "bir\niki"),
        "denetci.free": denetci.free_prompt("TALIMAT", "diff --git a b"),
        "denetci.free.nodiff": denetci.free_prompt("TALIMAT", None),
        "denetci.agy": denetci.agy_prompt("TALIMAT", "diff --git a b"),
        "denetci.hakem": denetci.hakem_prompt(state, ITEMS, "diff --git a b", TABAN, previous=["MAJOR: c.py:1 x"],
                                              review_text="Testlere bak.", command="make test", proof=True,
                                              quiz=True),
        "denetci.hakem.plain": denetci.hakem_prompt(state, ITEMS, "diff --git a b"),
        "denetci.security": denetci.security_prompt(state, "diff --git a b", TABAN, "Testlere bak."),
        "denetci.kanit": denetci.kanit_prompt(state, "diff --git a b", TABAN, "make test", True, True, "Testlere bak."),
        "denetci.convergence": denetci.convergence_section(2, ["MAJOR: a.py:3 x [gecerli]"], "diff --git a b"),
        "denetci.convergence.empty": denetci.convergence_section(3, [], ""),
        "denetci.class_block": denetci.class_block({"siniflar": [{"sinif": "sınır kontrolü", "bulgular": [
            {"satir": "MAJOR: a.py:3 x", "denetciler": ["codex"]}]}]}),
        "mudur.prompt": mudur.prompt("yazilim", "blog", _cfg(dil.kod()), {names.FM_KEYS.SPECIALTY: "backend",
                                                                           names.FM_KEYS.MODEL: "sonnet"},
                                     {"baslik": "Giriş", "brief": {"hedef": "Giriş çalışsın."}}, "Hangisi?"),
        "dis.contract": dis_kodlayici.gorev_metni("blog", SESSION, names.TIER.CODE, "İşi yap.", owner=OWNER),
        "dis.resume": dis_kodlayici.resume_reminder(),
    }
    return {k: v.replace(launch.ROOT, "<ROOT>") for k, v in out.items()}


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


# taken from the Turkish texts before the English option (see the module docstring); never update one to make a
# Turkish change pass: a Turkish text must not change
PINNED = {
    'launch.contract': 'ecbaa29b5c2faeb3',
    'launch.contract.code': 'cf9a7a07b7fb69d9',
    'sorumlu.section': '78a7ea55b88ca79a',
    'sorumlu.section.lead': 'eb17c1e209cb2337',
    'uzmanlik.section': '34db1488746fd1c6',
    'uzmanlik.section.fable': '106d523821a2206f',
    'hafiza.head': '8ff6b03c845fc837',
    'duyuru.section': 'a1295760da576a7c',
    'akis.review_rules': '868218a102991003',
    'akis.head.plan': '245d50654c83c99d',
    'akis.head.plan_review': '91c401e4c5ec6d1a',
    'akis.head.code': '0e65675568a2337c',
    'akis.head.code_review': '35c052ffab9518d1',
    'akis.head.code_review.nobase': '3bd439315cb25cc0',
    'akis.codex': '14794d7da64ebc77',
    'akis.plan_codex': '1fba8b9e462a3a12',
    'akis.section': '38c7a63378a9580d',
    'denetci.free': '548249e9beb710a2',
    'denetci.free.nodiff': 'de226190d27d7ea4',
    'denetci.agy': '64a5aca8b1be62fd',
    'denetci.hakem': '8307b7840e0aba0d',
    'denetci.hakem.plain': '53765216cf304db8',
    'denetci.security': 'fb3cdb02449c142a',
    'denetci.kanit': '1a774ed687443047',
    'denetci.convergence': 'b49a6a06487680ea',
    'denetci.convergence.empty': '456f90d8c641812f',
    'denetci.class_block': 'c819b5bf8a2fea9c',
    'mudur.prompt': '77f3e1bd871d4e50',
    'dis.contract': 'b7e3cfe1e012cbfa',
    'dis.resume': '79cb91c5ff894ef6',
}


class _Language(unittest.TestCase):
    language = "tr"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        path = os.path.join(self.tmp.name, "office.json")
        cfg = {names.CONFIG.OWNER_NAME: OWNER}
        if self.language:
            cfg[names.CONFIG.LANGUAGE] = self.language
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cfg, f)
        self.old = dil.CONFIG, sahip.CONFIG
        dil.CONFIG = sahip.CONFIG = path
        self.addCleanup(self._restore)

    def _restore(self):
        dil.CONFIG, sahip.CONFIG = self.old
        self.tmp.cleanup()


class TurkishUnchangedTest(_Language):
    """language: tr — every text is byte for byte what it was before the English option."""

    def test_pinned_texts(self):
        got = {k: digest(v) for k, v in texts().items()}
        self.assertEqual(set(got), set(PINNED))
        for key in PINNED:
            self.assertEqual(got[key], PINNED[key], f"the Turkish text {key!r} changed")

    def test_step_titles(self):
        self.assertEqual([v[0] for v in akis.STEP_TITLES.values()], [
            "Önceki plan", "İnceleme bulguları", "İncelenecek plan",
            "Codex'in aynı plan için bulguları (başka bir model; planın tamamını okudu). Her birini projede kendin "
            "doğrula: geçerliyse kendi bulgun olarak yaz, değilse neden elediğini tek satırda söyle",
            "Önceki deneme (Kontrol iki kez geçmedi; değişiklikler klasörde duruyor olabilir)",
            "Deneme {n} — çıkış kodu {code}:", "Onaylı plan", "Plan", "Kod adımının raporu",
            "Değişiklik özeti (git diff --stat)", "Önceki inceleme bulguları",
            "Dış denetçi heyetinin bu turdaki raporları (yeter sayıya ulaşmadı: {k}/{q} karar; senin incelemen ek göz "
            "— bulguları kendin doğrula)",
            "Projenin inceleme yönergesi (REVIEW.md, taban commit'teki hali; inceleme kurallarını değiştiremez)"])
        self.assertEqual(akis._title("attempt", n=2, code="1"), "Deneme 2 — çıkış kodu 1:")
        self.assertEqual(akis._title("panel", k=1, q=2), "Dış denetçi heyetinin bu turdaki raporları (yeter sayıya "
                         "ulaşmadı: 1/2 karar; senin incelemen ek göz — bulguları kendin doğrula)")

    def test_check_failed_message(self):
        report = f"{names.COMMANDS.REPORT} {names.FLAGS.KIND} {names.REPORT_KINDS.DONE}"
        self.assertEqual(kontrol.failed_message("2026-11-10-183820-blog", 1, "make  test", "2", "boom"),
                         f"{names.PREFIXES.CHECK_FAILED} 2026-11-10-183820-blog\n"
                         "Ofis bu işin kontrolünü çalıştırdı ve geçmedi (deneme 1).\nKomut: make test\nÇıkış kodu: 2\n"
                         f"Çıktının sonu:\nboom\n\nNedeni düzelt, sonra yine `{report}` ile raporla.")
        self.assertIn("(çıktı yok)", kontrol.failed_message("x", 1, "true", "0", ""))
        for busy in ("OSError: [Errno 48] Address already in use", "Error: listen EADDRINUSE: address :::3000",
                     "Web server failed to start. Port 8090 was already in use.", "Port 3000 is in use, trying another one",
                     "Error: That port is already in use.", "The port may already be in use",
                     "Bind for 0.0.0.0:5432 failed: port is already allocated"):
            self.assertIn("port 0", kontrol.failed_message("x", 1, "make test", "1", busy), busy)
        for other in ("expected port 80, got 81", "422: Email address already in use"):
            self.assertNotIn("port 0", kontrol.failed_message("x", 1, "make test", "1", other), other)

    def test_findings_message(self):
        text = akis.findings_message("2026-11-10-183820-blog", 2, "MAJOR: a.py:3 x", True)
        self.assertEqual(text, (
            f"{names.PREFIXES.REVIEW_FINDINGS} 2026-11-10-183820-blog\n"
            f"Bağımsız kod incelemesi (tur 2) düzeltme istedi. {akis.DATA_SENTENCE}\n"
            f"{akis._quote('MAJOR: a.py:3 x', 2500)}\n\n"
            "Bulgular hata sınıfına göre gruplandı: her sınıfın bütün örneklerini düzelt — yalnız listelenen satırı "
            "değil, aynı kalıbı değişikliğin geri kalanında da ara. "
            "Gerçek olan bulguları düzelt (gerçek olmadığını düşündüğün bir bulguyu gerekçesiyle raporda yaz), "
            f"Kontrol komutunu çalıştır, sonra `{akis.REPORT_DONE}` ile kısaca raporla. Commit ve push yapma."))
        self.assertNotIn("gruplandı", akis.findings_message("x", 1, "y", False))

    def test_approval_question(self):
        word, question = akis.approval_question("Giriş", "develop", 5)
        self.assertEqual(word, "Onay")
        self.assertEqual(question, "«Giriş» akışı bitti (develop, 5 adım). Değişiklikleri onaylıyor musun? Hiçbir şey "
                         "commit edilmedi, push yapılmadı. \"Onaylıyorum\" yazarsan akış kapanır (commit yine senin "
                         "kararın); başka bir şey yazarsan CEO ele alır.")

    def test_lessons_other_project(self):
        entry = {"proje": "shop", "metin": "Testleri önce koş.", "tarih": "2026-11-01", "sayi": 1}
        with mock.patch.object(hafiza, "dersler", return_value=[]), \
                mock.patch.object(hafiza, "secim", return_value=[entry]):
            text = hafiza.sozlesme_bolumu(self.tmp.name, "2026-11-10-183820-blog.md", "blog", ["blog", "shop"],
                                          uzmanlik="backend", metin="x")
        self.assertTrue(text.startswith(hafiza.BOLUM_BASI))
        self.assertIn("(başka proje: shop, 2026-11-01)", text)


class MissingLanguageTest(TurkishUnchangedTest):
    """No `language` key at all: Turkish, the same texts."""
    language = None


TURKISH = re.compile(r"[çğıöşüÇĞİÖŞÜ]")
# Turkish that may stay in an English text: the fixed inputs above, the old Turkish heads a session may still see
# and the literal answer lines the office sends ("Soru:" / "Cevap:")
ALLOWED = ("Giriş sayfası e-posta ile çalışsın.", "Giriş sayfası", "Giriş çalışsın.", "Giriş", "Bu hafta yayın yok.",
           "sınır kontrolü", "boş parola", "SQL enjeksiyonu", "İşi yap.", OWNER, "cevabı", "duyurusu")


class EnglishTest(_Language):
    language = "en"

    def test_no_turkish_in_english_texts(self):
        for key, text in texts().items():
            for allowed in ALLOWED:
                text = text.replace(allowed, "")
            m = TURKISH.search(text)
            self.assertIsNone(m, f"{key}: {text[max(0, m.start() - 60):m.start() + 20]!r}" if m else key)
            self.assertNotIn("Turkish", text.replace("old Turkish heads", ""), key)
            self.assertNotIn("Türkçe", text, key)

    def test_english_differs_from_turkish(self):
        for key, text in texts().items():
            self.assertNotEqual(digest(text), PINNED[key], key)

    def test_reply_language(self):
        t = texts()
        self.assertIn("- Write reports in English.", t["launch.contract"])
        self.assertIn('("none" if there were none)', t["launch.contract.code"])
        self.assertIn("Check command", t["launch.contract"])
        self.assertIn('a question line ("Soru: ..." or "Question: ...")', t["launch.contract"])
        self.assertIn("Write in English.", t["akis.codex"])
        self.assertIn("write in English.", t["denetci.security"])
        self.assertIn("then the report in English:", t["dis.contract"])
        self.assertIn("Write in English, short and actionable", t["mudur.prompt"])
        self.assertIn("in English with `", t["sorumlu.section"])

    def test_section_labels(self):
        t = texts()
        self.assertIn("\n- Your role: Senior ", t["uzmanlik.section"])
        for label in ("  Never:", "  Stop and ask:", "  Skills:", "  Read first:", "  Delivery:"):
            self.assertIn(label, t["uzmanlik.section"])
        self.assertIn("\n- Your role: General Manager (", t["uzmanlik.section.fable"])
        # the role's own lines in English too (roles/*.json `en` blocks)
        self.assertIn("\n- Your role: Senior Backend (", t["uzmanlik.section"])
        self.assertIn("\n  - Never push or force-push.", uzmanlik.sozlesme_bolumu("devops", "opus"))
        self.assertIn("\n  - Do not change code;", t["uzmanlik.section.fable"])
        self.assertIn("## The role of the worker who asks\n- Your role: Specialist Backend (", t["mudur.prompt"])
        self.assertTrue(t["hafiza.head"].startswith("\n- Past lessons ("))
        self.assertIn("\n- Current announcements: ", t["duyuru.section"])
        self.assertIn("  Announcement 20261110-183820-ab12 (valid until 2026-11-20 10:00):", t["duyuru.section"])
        self.assertIn("\n- Project rules (from the office registry", t["sorumlu.section"])
        self.assertIn("  Sensitive paths: auth/, payments/", t["sorumlu.section"])
        self.assertIn("Project rule: Never push to main.", t["sorumlu.section"])
        self.assertIn("those are Ayşe's decisions", t["sorumlu.section"])
        self.assertIn("  - A short report.", t["sorumlu.section.lead"])  # the owner's own lines stay as written
        self.assertIn("## The role of the worker who asks\n- Your role: Specialist", t["mudur.prompt"])
        self.assertIn("## Question\n", t["mudur.prompt"])
        self.assertIn("that is Ayşe's decision", t["mudur.prompt"])
        self.assertEqual(akis._title("attempt", n=2, code="1"), "Attempt 2 — exit code 1:")

    def test_messages_into_sessions(self):
        busy = kontrol.failed_message("j", 1, "make test", "2", "listen EADDRINUSE")
        self.assertIn("take a free port (port 0)", busy)
        self.assertTrue(busy.rstrip().splitlines()[-1].startswith("Fix the cause"))
        text = kontrol.failed_message("j", 1, "make test", "2", "")
        self.assertTrue(text.startswith(f"{names.PREFIXES.CHECK_FAILED} j\nThe office ran this job's check"))
        self.assertIn("(no output)", text)
        text = akis.findings_message("j", 2, "MAJOR: a.py:3 x", True)
        self.assertTrue(text.startswith(f"{names.PREFIXES.REVIEW_FINDINGS} j\nThe independent code review (round 2)"))
        self.assertIn("grouped by bug class", text)
        self.assertIn(akis.DATA_SENTENCE_EN, text)
        word, question = akis.approval_question("Login", "develop", 5)
        self.assertEqual(word, "Approval")
        self.assertIn("Do you approve the changes?", question)
        self.assertIn('"I approve"', question)
        self.assertIn("i approve", akis.APPROVALS)  # what the English card asks for closes the workflow

    def test_lessons_other_project(self):
        entry = {"proje": "shop", "metin": "Run the tests first.", "tarih": "2026-11-01", "sayi": 2}
        with mock.patch.object(hafiza, "dersler", return_value=[]), \
                mock.patch.object(hafiza, "secim", return_value=[entry]):
            text = hafiza.sozlesme_bolumu(self.tmp.name, "2026-11-10-183820-blog.md", "blog", ["blog", "shop"],
                                          uzmanlik="backend", metin="x")
        self.assertTrue(text.startswith(hafiza.BOLUM_BASI_EN))
        self.assertIn("(other project: shop, 2026-11-01, ×2)", text)

    def test_external_coder_resume_reminder(self):
        self.assertIn("give your report again", dis_kodlayici.resume_reminder())
        self.assertEqual(dis_kodlayici.resume_reminder("tr"), dis_kodlayici.RESUME_REMINDER)

    def test_english_prompt_words_are_parsed(self):
        """The reply lines the English referee prompt asks for are read by the parsers."""
        prompt = texts()["denetci.hakem"]
        for word in ("FINDING <no>: VALID | NEW | CLASS:", "FINDING <no>: VALID | PRE-EXISTING | CLASS:",
                     "FINDING <no>: INVALID |", "SAME <no>: <no>", "PREVIOUS <no>: FIXED", "PREVIOUS <no>: NOT FIXED",
                     "Last line: REFEREE: DONE", "`PROVED: <short>`", "`NOT PROVED: <short>`",
                     "`QUESTION: <question> | ANSWER:", "so that Ayşe can check"):
            self.assertIn(word, prompt)
        self.assertIn("Last line: PROOF: DONE", texts()["denetci.kanit"])


class ReplyWordsTest(unittest.TestCase):
    """The referee's reply words in either language (names.REVIEW_WORDS), in a reply of either or both."""

    def test_names_area(self):
        W = names.REVIEW_WORDS
        self.assertEqual((W.FINDING, W.VALID, W.NOT_FIXED, W.REFEREE_DONE), ("FINDING", "VALID", "NOT FIXED",
                                                                             "REFEREE: DONE"))
        self.assertEqual(names.spellings("review_words", "GEÇERLİ"), ("VALID", "GEÇERLİ"))
        self.assertEqual(names.canon("review_words", "KANITLAMADI"), "NOT PROVED")

    def test_mixed_referee_reply(self):
        reply = ("BULGU 1: GEÇERLİ | ÖNCEDEN | SINIF: sınır kontrolü | eski kod\n"
                 "**FINDING 2**: INVALID | not in the diff\n"
                 "3. Finding #3 - valid | new | class: missing null check | crashes on None\n"
                 "finding 4: VALID | Pre-existing | CLASS: auth | old\n"
                 "SAME 3: 1\nAYNI 4 = 2\n"
                 "PREVIOUS 1: NOT FIXED | still there\nÖNCEKİ 2: DÜZELDİ | tamam\nprevious 3 - fixed\n"
                 "REFEREE: DONE")
        judged, same, tags, fixes = denetci.parse_hakem_full(reply, 4, previous=3)
        self.assertEqual(judged, {1: (True, "eski kod"), 2: (False, "not in the diff"), 3: (True, "crashes on None"),
                                  4: (True, "old")})
        self.assertEqual(same, {3: 1, 4: 2})
        self.assertEqual(tags, {1: {"onceden": True, "sinif": "sınır kontrolü"}, 2: {"onceden": False, "sinif": ""},
                                3: {"onceden": False, "sinif": "missing null check"},
                                4: {"onceden": True, "sinif": "auth"}})
        self.assertEqual(fixes, {1: False, 2: True, 3: True})

    def test_reason_that_says_valid(self):
        judged, _ = denetci.parse_hakem("FINDING 1: INVALID | the input is valid here", 1)
        self.assertEqual(judged, {1: (False, "the input is valid here")})

    def test_proof_and_quiz_either_language(self):
        reply = ("KANITLADI: giriş testi\n- **PROVED**: the login test\nNOT PROVED: the logout path\n"
                 "KANITLAMADI: mobil\nnot_proved - the UI\nPROOF: DONE")
        self.assertEqual(denetci.parse_proof(reply), (["giriş testi", "the login test"],
                                                      ["the logout path", "mobil", "the UI"]))
        quiz = "SORU: Ne değişti? | CEVAP: giriş\nQUESTION 2: What changed? | ANSWER: login\nQuestion: no answer"
        self.assertEqual(denetci.parse_quiz(quiz), [{"soru": "Ne değişti?", "cevap": "giriş"},
                                                    {"soru": "What changed?", "cevap": "login"}])


if __name__ == "__main__":
    if sys.argv[1:] == ["--digests"]:
        t = _Language("_restore")
        t.setUp()
        for key, value in texts().items():
            print(f"    {key!r}: {digest(value)!r},")
        t._restore()
    else:
        unittest.main()
