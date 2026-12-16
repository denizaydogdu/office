"""Tests for bin/migrate_en.py on a temp office shaped like the real one (temp dirs only: never the real vault, the
real repository's state or ~/.claude). Section C of the phase-1 plan and the "Migration additions" of its `office`
addendum."""
import fcntl
import io
import json
import os
import stat
import sys
import tarfile
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "bin"))
import migrate_en  # noqa: E402
import names  # noqa: E402

KONTROL = "pytest -q tests/test_x.py && grep -q 'ok: yes' rapor.md"
DIGEST = "0123456789abcdef" * 4


def job_note(status, extra=""):
    return (f"---\ntags: [ofis, is, blog]\nproje: blog\nbaslik: Giriş düzeltmesi\ndurum: {status}\nkatman: kod\n"
            f"uzmanlik: mobil\nkontrol: \"{KONTROL}\"\nkontrol_ozet: {DIGEST}\noturum: ofis-blog-1\n{extra}---\n\n"
            "# blog — Giriş düzeltmesi\n\n## Görev\n\n### Hedef\nGiriş çalışsın.\n\n### Kontrol\n"
            f"{KONTROL}\n\n## Sonuç\n> bitti\n\n### Kontrol (kanıt)\nexit 0\n\n"
            "```\n## Sonuç (bir çıktı satırı)\n```\n\n"
            "## Cevap (Deniz)\nevet\n\n## İlgili Kararlar\n- [[2026-12-01-blog-soru-1]]\n")


CARD = ("---\nproje: blog\ndurum: cevaplandi\ntur: akis-onay\nsoruldu: 2026-12-01\nis: 2026-12-01-100000-blog\n---\n\n"
        "# Onay\n\n## Soru\nOnaylıyor musun?\n\n## Seçenekler\n- A\n\n## İlgili Sayfalar\n- [[Ozet]]\n")
KARNE_RECORDS = ("---\ntags: [ofis, karne]\n---\n\n# Kayıtlar\n\n"
                 "| Tarih | Proje | İş | Katman | Model | Sonuç | Deneme | Uzmanlık |\n"
                 "|---|---|---|---|---|---|---|---|\n"
                 "| 2026-12-01 | blog | [[2026-12-01-100000-blog]] | kod | Kıdemli (opus) | bitti | evet | mobil |\n"
                 "| 2026-12-02 | arge | [[2026-12-02-100000-arge]] | genel | Uzman (sonnet) | tikandi |  | analiz |\n")
KARNE_SUMMARY = ("---\ntags: [ofis, karne]\n---\n\n# Özet\n\n## Toplamlar\n"
                 "| Proje | Katman |\n|---|---|\n| blog | kod |\n")
CORRECTIONS = ("# Düzeltmeler\n\n| Tarih | İş | Tür | Alıntı | Kimlik |\n|---|---|---|---|---|\n"
               "| 2026-12-01 | [[x]] | kontrol-basarisiz | a \\| b | k1 |\n")
ACTIVE_STATUS = ("# Aktif Durum\n\n- Karne: [[Ozet#Toplamlar|karne]] ve [[Kayitlar-2026-12]]\n"
                 "- İş: [[OFIS/Isler/Bitenler/2026-12-01-100000-blog#Sonuç|iş notu]]\n"
                 "- Bellek: [[mobil-hafiza]] · rol [[Calisanlar/mobil|Mobil]]\n"
                 "- Klasör: `OFIS/Kararlar/` ve OFIS/Isler/Siradakiler.\n")
LOG = ("# Log\n\n## [2026-12-01] ofis | blog — Giriş\n- Detay: [[2026-12-01-100000-blog]] · [[OFIS/Karne/Ozet]].\n"
       "- Başka: [[Baska/not]] ve [[OFIS/README]].\n")
INDEX = "| [[OFIS/README]] | MOC |\n| `OFIS/Kararlar/`, `OFIS/Isler/` | Her iş ayrı not |\n"
VAULT_CLAUDE = "# Vault\n\nYazma alanı: `OFIS/**` ve log.md.\nBaşka satır.\n"
OUTSIDE = "Ofisin dışında: [[OFIS/Isler/Bitenler/2026-12-01-100000-blog]] ve [[Ozet]]\n"
PRIVATE = "gizli içerik\n"
RECORD = {"proje": "blog", "katman": "kod","kontrol_ozet": DIGEST, "uzmanlik": "mobil",
          "deneme": "evet", "model_kaynagi": "katman", "kota_devam": {"sayi": 1, "elle": False}, "is": "x"}
TRUSTED_CHECK = {"is": "2026-12-01-100000-blog", "kontrol": KONTROL, "kontrol_ozet": DIGEST}
SCHEDULE = {"ad": "arge-gunluk-2", "proje": "arge", "baslik": "Günlük tarama",
            "brief": {"hedef": "Tara {{son_rapor}}", "kontrol": KONTROL}, "kontrol": KONTROL, "kontrol_ozet": DIGEST,
            "katman": "genel", "saat": "09:00", "gunler": ["pzt", "sal"], "uzmanlik": "analiz", "durum": "etkin"}
DRAFT = {"proje": "blog", "baslik": "x", "hedef": "y", "katman": "kolay", "kontrol": KONTROL, "gunler": "pzt,cum"}
WORKFLOW = {"grup": "g1", "sablon": "gelistir", "durum": "calisiyor", "uzmanlik": "backend",
            "brief": {"hedef": "h", "kontrol": KONTROL}, "paylar": {"kod": 3.0, "onay": 0},
            "adimlar": [{"adim": 1, "tur": "kod", "katman": "kod", "yurutucu": "bg", "sonuc": "gecti"},
                        {"adim": 2, "tur": "onay", "katman": "onay", "yurutucu": "deniz", "sonuc": ""}]}
CONFIG = {
    "ofis_adi": "Ofis", "sahip_adi": "Deniz", "dil": "tr", "ceo_session": "ofis-ceo",
    "ceo_yenileme": {"acik": True, "gunluk": True},
    "vault_ofis": None,  # set per test
    "projects": {"blog": {"path": "~/blog", "sorumlu": {"asla": "push"}}},
    "tiers": {"kod": {"model": "opus", "effort": "high", "butce_usd": 6}},
    "guvenlik": {"yasak_yollar": ["gizliproje"], "ozel_klasorler": ["Gizli"], "yasak_kelimeler": ["sifre"]},
    "benim_anahtarim": {"x": 1},
}


def fake_sessions():
    return [{"name": "ofis-ceo", "cwd": "/x"}, {"name": "ofis-blog-20261201-ab12", "cwd": "/x/blog"},
            {"name": "office-blog-1", "cwd": "/x"}, {"name": "ofis-gizliproje-1", "cwd": "/x/gizliproje"},
            {"name": "baska", "cwd": "/x"}]


class MigrateEnTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = os.path.realpath(self.tmp.name)
        self.vault = os.path.join(self.base, "Vault")
        self.ofis = os.path.join(self.vault, "OFIS")
        self.office = os.path.join(self.vault, "Office")
        self.repo = os.path.join(self.base, "repo")
        self.backups = os.path.join(self.base, "yedek")
        self.job = "2026-12-01-100000-blog"
        vault_files = {
            f"OFIS/Isler/Bitenler/{self.job}.md": job_note("bitti"),
            "OFIS/Isler/Siradakiler/2026-12-02-100000-blog.md": job_note("sirada"),
            "OFIS/Kararlar/2026-12-01-blog-soru-1.md": CARD,
            "OFIS/Karne/Ozet.md": KARNE_SUMMARY,
            "OFIS/Karne/Kayitlar-2026-12.md": KARNE_RECORDS,
            "OFIS/Karne/Duzeltmeler-blog.md": CORRECTIONS,
            "OFIS/Calisanlar/mobil-hafiza.md": "---\ntur: calisan-hafizasi\nuzmanlik: mobil\ndurum: aktif\n---\n",
            "OFIS/Calisanlar/mobil.md": "---\ntur: rol-profili\nuzmanlik: mobil\n---\n\n## Öğrendiklerim\n",
            "OFIS/04-Aktif-Durum/Index.md": ACTIVE_STATUS,
            "OFIS/README.md": "# OFIS\n\nBkz. [[Ozet]] ve `OFIS/Karne/`.\n",
            "OFIS/Kararlar/Gizli/not.md": PRIVATE,
            "OFIS/Kararlar/2026-12-03-blog-sifre-notu.md": PRIVATE,
            "log.md": LOG, "index.md": INDEX, "CLAUDE.md": VAULT_CLAUDE,
            "Diger/not.md": OUTSIDE, "Gizli/kasa.md": PRIVATE,
        }
        for rel, text in vault_files.items():
            self.write(os.path.join(self.vault, rel), text)
        os.makedirs(os.path.join(self.ofis, "Isler", "Devam-Edenler"))
        cfg = dict(CONFIG, vault_ofis=self.ofis)
        self.config_path = os.path.join(self.repo, "ofis.json")
        self.write(self.config_path, json.dumps(cfg, ensure_ascii=False, indent=2) + "\n")
        os.chmod(self.config_path, 0o600)
        state = {
            f"durum/isler/{self.job}.json": RECORD,
            f"durum/kontroller/{self.job}.json": TRUSTED_CHECK,
            "durum/zamanlanmis/arge-gunluk-2.json": SCHEDULE,
            "durum/taslak/is-1.json": DRAFT,
            "durum/akislar/g1/akis.json": WORKFLOW,
            "durum/model_secimi/blog__kod.json": {"proje": "blog", "katman": "kod", "durum": "bos",
                                                  "gecmis": [{"katman": "kod"}]},
            "durum/hafiza/mobil.json": {"uzmanlik": "mobil", "dersler": []},
            "durum/hafiza/izler.json": {"j": {"iz": "a", "uzmanlik": "mobil"}},
            "durum/denetciler/turlar/j.json": {"risk": "yuksek", "turlar": []},
        }
        for rel, data in state.items():
            self.write(os.path.join(self.repo, rel), json.dumps(data, ensure_ascii=False, indent=1))
        for rel in ("durum/server.lock", "durum/jobs.lock", "durum/ceo-cevaplar.txt", "durum/sunucu.json",
                    "durum/kuyruk/ofis-blog-1.json", "durum/kuyruk/ofis-blog-1.jsonl"):
            self.write(os.path.join(self.repo, rel), "")
        os.makedirs(os.path.join(self.repo, "durum", "giden", "reddedilen"))
        os.makedirs(os.path.join(self.repo, "durum", "gelen"))
        for rel in ("OFIS/Kararlar/Gizli/not.md", "OFIS/Kararlar/2026-12-03-blog-sifre-notu.md", "Gizli/kasa.md"):
            os.chmod(os.path.join(self.vault, rel), 0)  # any attempt to read them fails the run

    def tearDown(self):
        for folder, dirs, files in os.walk(self.base):
            for n in dirs + files:
                p = os.path.join(folder, n)
                if not os.path.islink(p):
                    os.chmod(p, 0o700)
        self.tmp.cleanup()

    # --- helpers ---
    @staticmethod
    def write(path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    @staticmethod
    def read(path):
        with open(path, encoding="utf-8") as f:
            return f.read()

    def read_json(self, path):
        return json.loads(self.read(path))

    def snapshot(self, root=None):
        out = {}
        root = root or self.base
        for folder, dirs, files in os.walk(root):
            for n in dirs + files:
                p = os.path.join(folder, n)
                st = os.lstat(p)
                content = None
                if stat.S_ISREG(st.st_mode) and st.st_mode & 0o400:
                    with open(p, "rb") as f:
                        content = f.read()
                elif stat.S_ISLNK(st.st_mode):
                    content = os.readlink(p)
                out[os.path.relpath(p, root)] = (stat.S_IFMT(st.st_mode), st.st_mode & 0o7777, content)
        return out

    def run_migration(self, *extra, vault=None):
        out = io.StringIO()
        argv = ["migrate_en.py", "--repo", self.repo, "--backup-dir", self.backups, *extra]
        if vault:
            argv += ["--vault", vault]
        code = migrate_en.main(argv, out=out, sessions=fake_sessions)
        return code, out.getvalue()

    # --- the dry run ---
    def test_dry_run_changes_nothing_and_prints_the_full_plan(self):
        before = self.snapshot()
        code, out = self.run_migration("--dry-run")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(os.path.exists(self.backups), "a dry run makes no backup")
        for text in ("would write office.json", "would rename durum/ -> state/", "state/isler -> state/jobs",
                     "would rename note Karne/Ozet.md -> Scorecard/Scorecard-Summary.md",
                     "Isler/Bitenler/ -> Jobs/Finished/", "would rewrite log.md at the vault root",
                     "would rename office folder OFIS/ -> Office/", "would set vault_folder", "Obsidian must be closed",
                     "CLAUDE.md:3:", "ofis-blog-20261201-ab12"):
            self.assertIn(text, out)

    # --- the full run ---
    def test_full_run(self):
        code, out = self.run_migration()
        self.assertEqual(code, 0, out)
        # config
        new_cfg = os.path.join(self.repo, "office.json")
        self.assertFalse(os.path.exists(self.config_path))
        self.assertEqual(stat.S_IMODE(os.stat(new_cfg).st_mode), 0o600)
        cfg = self.read_json(new_cfg)
        self.assertEqual(cfg["office_name"], "Ofis")
        self.assertEqual(cfg["owner_name"], "Deniz")
        self.assertEqual(cfg["ceo_session"], "office-ceo")
        self.assertEqual(cfg["vault_folder"], self.office)
        self.assertEqual(cfg["ceo_rotation"], {"enabled": True, "daily": True})
        self.assertEqual(cfg["projects"]["blog"]["lead"], {"never": "push"})
        self.assertEqual(cfg["tiers"], {"code": {"model": "opus", "effort": "high", "budget_usd": 6}})
        self.assertEqual(cfg["privacy"]["private_folders"], ["Gizli"])
        self.assertEqual(cfg["benim_anahtarim"], {"x": 1}, "unknown config keys are kept")
        self.assertEqual(list(cfg)[:4], ["office_name", "owner_name", "language", "ceo_session"], "key order kept")
        self.assertIn("benim_anahtarim", out, "unknown keys are reported")
        # state
        state = os.path.join(self.repo, "state")
        self.assertFalse(os.path.exists(os.path.join(self.repo, "durum")))
        rec = self.read_json(os.path.join(state, "jobs", f"{self.job}.json"))
        self.assertEqual(rec["project"], "blog")
        self.assertEqual(rec["tier"], "code")
        self.assertEqual(rec["specialty"], "mobile")
        self.assertEqual(rec["selftest"], "yes")
        self.assertEqual(rec["model_source"], "tier")
        self.assertEqual(rec["quota_resume"], {"count": 1, "manual": False})
        self.assertEqual(rec["check_digest"], DIGEST, "the Kontrol digest is unchanged")
        self.assertEqual(self.read_json(os.path.join(state, "checks", f"{self.job}.json")), TRUSTED_CHECK,
                         "the trusted Kontrol store is never changed")
        sched = self.read_json(os.path.join(state, "schedules", "arge-gunluk-2.json"))
        self.assertEqual(sched["days"], ["mon", "tue"])
        self.assertEqual(sched["tier"], "general")
        self.assertEqual(sched["specialty"], "analysis")
        self.assertEqual(sched["durum"], "active")
        self.assertEqual(sched["check"], KONTROL)
        self.assertEqual(sched["kontrol_ozet"], DIGEST)
        self.assertEqual(sched["brief"], {"goal": "Tara {{son_rapor}}", "check": KONTROL}, "free text untouched")
        draft = self.read_json(os.path.join(state, "drafts", "is-1.json"))
        self.assertEqual(draft, {"project": "blog", "title": "x", "goal": "y", "tier": "easy", "check": KONTROL,
                                 "days": "mon,fri"})
        wf = self.read_json(os.path.join(state, "workflows", "g1", "akis.json"))
        self.assertEqual((wf["sablon"], wf["durum"], wf["uzmanlik"]), ("develop", "running", "backend"))
        self.assertEqual(wf["paylar"], {"code": 3.0, "approval": 0})
        self.assertEqual([(s["tur"], s["katman"], s["yurutucu"]) for s in wf["adimlar"]],
                         [("code", "code", "bg"), ("approval", "approval", "owner")])
        self.assertEqual(wf["brief"]["check"], KONTROL)
        ms = self.read_json(os.path.join(state, "model_selection", "blog__code.json"))
        self.assertEqual((ms["katman"], ms["gecmis"]), ("code", [{"katman": "code"}]))
        self.assertEqual(self.read_json(os.path.join(state, "memory", "mobile.json"))["uzmanlik"], "mobile")
        self.assertEqual(self.read_json(os.path.join(state, "memory", "izler.json")),
                         {"j": {"iz": "a", "uzmanlik": "mobile"}})
        self.assertEqual(self.read_json(os.path.join(state, "reviewers", "turlar", "j.json"))["risk"], "high")
        for name in ("ceo-answers.txt", "server.json", "queue/ofis-blog-1.json", "outbox/reddedilen", "inbox"):
            self.assertTrue(os.path.exists(os.path.join(state, name)), name)
        marker = self.read_json(os.path.join(state, "ad-degisimi.json"))
        self.assertTrue(marker["backup"].startswith(self.backups) and os.path.isfile(marker["backup"]))
        self.assertIn("date", marker)
        # vault: the office folder moved as one rename, the old one gone
        self.assertFalse(os.path.exists(self.ofis))
        note = self.read(os.path.join(self.office, "Jobs", "Finished", f"{self.job}.md"))
        self.assertIn("tags: [office, job, blog]\n", note)
        self.assertIn("project: blog\ntitle: Giriş düzeltmesi\nstatus: done\ntier: code\nspecialty: mobile\n", note)
        self.assertIn(f"check: \"{KONTROL}\"\ncheck_digest: {DIGEST}\nsession: ofis-blog-1\n", note,
                      "Kontrol text and digest unchanged; values that are names of live things stay")
        for heading in ("## Task", "### Goal", "### Check", "## Result", "### Check (evidence)", "## Answer (Deniz)",
                        "## Related Decisions"):
            self.assertIn(f"\n{heading}\n", note)
        self.assertIn(f"### Check\n{KONTROL}\n", note)
        self.assertIn("```\n## Sonuç (bir çıktı satırı)\n```", note, "fenced code is left alone")
        self.assertIn("status: queued", self.read(os.path.join(self.office, "Jobs", "Queued",
                                                               "2026-12-02-100000-blog.md")))
        self.assertTrue(os.path.isdir(os.path.join(self.office, "Jobs", "Active")))
        card = self.read(os.path.join(self.office, "Decisions", "2026-12-01-blog-soru-1.md"))
        self.assertIn("project: blog\nstatus: answered\nkind: workflow-approval\nasked: 2026-12-01\njob: ", card)
        self.assertIn("## Question\n", card)
        self.assertIn("## Options\n", card)
        self.assertIn("- [[Scorecard-Summary]]", card)
        # Karne: headers kept, enum cells mapped, escaped pipes kept
        records = self.read(os.path.join(self.office, "Scorecard", "Records-2026-12.md"))
        self.assertIn("| Tarih | Proje | İş | Katman | Model | Sonuç | Deneme | Uzmanlık |", records)
        self.assertIn("| 2026-12-01 | blog | [[2026-12-01-100000-blog]] | code | Kıdemli (opus) | done | yes "
                      "| mobile |", records)
        self.assertIn("| general | Uzman (sonnet) | stuck |  | analysis |", records)
        self.assertIn("tags: [office, scorecard]", records)
        corr = self.read(os.path.join(self.office, "Scorecard", "Corrections-blog.md"))
        self.assertIn("| check-failed | a \\| b | k1 |", corr)
        summary = self.read(os.path.join(self.office, "Scorecard", "Scorecard-Summary.md"))
        self.assertIn("## Totals\n| Proje | Katman |\n|---|---|\n| blog | code |", summary)
        staff = os.path.join(self.office, "Staff")
        self.assertEqual(sorted(os.listdir(staff)), ["mobile-memory.md", "mobile.md"])
        self.assertIn("kind: staff-memory\nspecialty: mobile\nstatus: active",
                      self.read(os.path.join(staff, "mobile-memory.md")))
        self.assertIn("## Lessons learned", self.read(os.path.join(staff, "mobile.md")))
        # links with heading and alias, path text
        active = self.read(os.path.join(self.office, "04-Active-Status", "Index.md"))
        self.assertIn("[[Scorecard-Summary#Totals|karne]] ve [[Records-2026-12]]", active)
        self.assertIn("[[Office/Jobs/Finished/2026-12-01-100000-blog#Result|iş notu]]", active)
        self.assertIn("[[mobile-memory]] · rol [[Staff/mobile|Mobil]]", active)
        self.assertIn("`Office/Decisions/` ve Office/Jobs/Queued.", active)
        self.assertEqual(self.read(os.path.join(self.office, "README.md")),
                         "# OFIS\n\nBkz. [[Scorecard-Summary]] ve `Office/Scorecard/`.\n")
        # vault root: log.md / index.md rewritten, CLAUDE.md only printed, the rest untouched
        self.assertEqual(self.read(os.path.join(self.vault, "log.md")),
                         LOG.replace("[[OFIS/Karne/Ozet]]", "[[Office/Scorecard/Scorecard-Summary]]")
                         .replace("[[OFIS/README]]", "[[Office/README]]"))
        self.assertEqual(self.read(os.path.join(self.vault, "index.md")),
                         "| [[Office/README]] | MOC |\n| `Office/Decisions/`, `Office/Jobs/` | Her iş ayrı not |\n")
        self.assertEqual(self.read(os.path.join(self.vault, "CLAUDE.md")), VAULT_CLAUDE)
        self.assertIn("CLAUDE.md:3: Yazma alanı: `OFIS/**` ve log.md.", out)
        self.assertEqual(self.read(os.path.join(self.vault, "Diger", "not.md")), OUTSIDE)
        # old sessions listed only (forbidden ones hidden)
        self.assertIn("ofis-blog-20261201-ab12", out)
        self.assertIn("  ofis-ceo\n", out)
        self.assertNotIn("gizliproje", out)
        self.assertNotIn("office-blog-1", out)

    def test_r0_names_migrate(self):
        # the names stage R0 gave a registry entry (announcement, studio, server error, report, card and memory notes;
        # the Karne's first-round cells; record values)
        notes = {
            "OFIS/Duyurular/2026-12-01-1000-duyuru.md":
                "---\ntags: [ofis, duyuru]\nproje: ofis\ndurum: iletildi\n---\n\n# Duyuru\n",
            "OFIS/Duyurular/2026-12-02-1000-duyuru.md":
                "---\ntags: [ofis, duyuru]\nproje: ofis\ndurum: iletiliyor\n---\n\n# Duyuru\n",
            "OFIS/Studyo/Studyo-2026-12-01-blog-ab12.md":
                "---\ntags: [ofis, studyo]\ntur: studyo\nproje: blog\ndurum: hazir\nharcama_usd: 0.1200\n"
                "sahte: hayir\n---\n\n# Video\n",
            "OFIS/Sunucu/Hatalar-2026-12.md": "---\ntags: [ofis, sunucu]\nay: 2026-12\n---\n\n# Sunucu hataları\n",
            "OFIS/Raporlar/akis-1201-100000-blog.md":
                "---\ntags: [ofis, rapor]\nproje: blog\ndurum: tamam\nyazildi: 2026-12-01T10:00:00\n"
                "deneme_usd: 0.0000\n---\n\n# blog — x\n",
            "OFIS/Kararlar/2026-12-01-blog-kadro.md":
                "---\nproje: blog\ndurum: bekliyor\ntur: model-pilot-sonucu\nmevcut_model: opus\n"
                "onerilen_model: sonnet\nyon: asagi\nbasari: hayır\n---\n\n# Kadro\n",
            "OFIS/Kararlar/2026-12-01-blog-akis-onay.md":
                "---\nproje: blog\ndurum: bekliyor\ntur: akis-onay\nguvenlik: acik-bulgu\nsecenekler: A,B\n---\n",
            "OFIS/Calisanlar/backend-hafiza.md":
                "---\ntur: calisan-hafizasi\nuzmanlik: backend\ndurum: aktif\n---\n\n## Dersler (doğrulanmış)\n\n"
                "## Dersler (doğrulanmamış)\n",
            "OFIS/Karne/Kayitlar-2026-11.md":
                "| Tarih | Proje | Katman | Kontrol ilk turda | Yükseltme |\n|---|---|---|---|---|\n"
                "| 2026-11-01 | blog | kod | evet | hayır |\n| 2026-11-02 | blog | genel | yok | evet |\n",
            f"OFIS/Isler/Bitenler/{self.job}-2.md":
                job_note("tikandi", "durdurma_nedeni: butce\nkontrol_sonuc: yok\nuzmanlik_kaynagi: kural\n"),
        }
        for rel, text in notes.items():
            self.write(os.path.join(self.vault, rel), text)
        rec = dict(RECORD, dis_durum="geri_donus", uzmanlik_kaynagi="kural", paralel_rol="parca",
                   kontrol_sonuc="kayit-yok", model_kaynagi="dis")
        self.write(os.path.join(self.repo, "durum", "isler", f"{self.job}.json"), json.dumps(rec, ensure_ascii=False))
        code, out = self.run_migration()
        self.assertEqual(code, 0, out)

        def note(rel):
            return self.read(os.path.join(self.office, rel))
        self.assertIn("status: delivered", note("Announcements/2026-12-01-1000-duyuru.md"))
        self.assertIn("status: delivering", note("Announcements/2026-12-02-1000-duyuru.md"))
        studio = note("Studio/Studio-2026-12-01-blog-ab12.md")
        self.assertIn("kind: studio\nproject: blog\nstatus: ready\nspend_usd: 0.1200\nfake: no\n", studio)
        self.assertIn("month: 2026-12", note("Server/Errors-2026-12.md"))
        report = note("Reports/akis-1201-100000-blog.md")
        self.assertIn("status: complete\nwritten: 2026-12-01T10:00:00\nselftest_usd: 0.0000\n", report)
        self.assertIn("current_model: opus\nproposed_model: sonnet\ndirection: down\nsuccess: no\n",
                      note("Decisions/2026-12-01-blog-kadro.md"))
        self.assertIn("security: open-finding\noptions: A,B\n", note("Decisions/2026-12-01-blog-akis-onay.md"))
        memory = note("Staff/backend-memory.md")
        self.assertIn("## Lessons (verified)\n", memory)
        self.assertIn("## Lessons (unverified)\n", memory)
        records = note("Scorecard/Records-2026-11.md")
        self.assertIn("| 2026-11-01 | blog | code | yes | no |", records)
        self.assertIn("| 2026-11-02 | blog | general | none | yes |", records)
        job = note(f"Jobs/Finished/{self.job}-2.md")
        self.assertIn("stop_reason: budget\ncheck_result: none\nspecialty_source: rule\n", job)
        new = self.read_json(os.path.join(self.repo, "state", "jobs", f"{self.job}.json"))
        self.assertEqual((new["external_state"], new["specialty_source"], new["parallel_role"], new["check_result"],
                          new["model_source"]), ("fallback", "rule", "part", "no-record", "external"))

    def test_backup_holds_the_office_state_and_config_and_lies_outside(self):
        self.run_migration()
        files = [os.path.join(self.backups, n) for n in os.listdir(self.backups)]
        self.assertEqual(len(files), 1)
        self.assertEqual(stat.S_IMODE(os.stat(files[0]).st_mode), 0o600)
        with tarfile.open(files[0]) as tar:
            members = set(tar.getnames())
            self.assertEqual(tar.extractfile("vault/OFIS/Karne/Ozet.md").read().decode(), KARNE_SUMMARY)
            self.assertEqual(tar.extractfile("vault/log.md").read().decode(), LOG)
            self.assertIn(f"repo/durum/isler/{self.job}.json", members)
            self.assertIn("repo/ofis.json", members)
        self.assertFalse(any("Gizli" in m or "sifre" in m for m in members), "private entries stay out")
        self.assertFalse(any(m.startswith("vault/Diger") or m == "vault/CLAUDE.md" for m in members))

    def test_backup_folder_inside_the_vault_or_the_repo_is_refused(self):
        before = self.snapshot()
        for inside in (os.path.join(self.vault, "yedek"), os.path.join(self.repo, "yedek")):
            out = io.StringIO()
            code = migrate_en.main(["m", "--repo", self.repo, "--backup-dir", inside], out=out, sessions=fake_sessions)
            self.assertEqual(code, 2)
            self.assertIn("REFUSED", out.getvalue())
        self.assertEqual(self.snapshot(), before)

    def test_second_run_is_a_no_op(self):
        self.assertEqual(self.run_migration()[0], 0)
        after = self.snapshot()
        code, out = self.run_migration()
        self.assertEqual(code, 0, out)
        self.assertIn("nothing to do", out)
        self.assertEqual(self.snapshot(), after)
        self.assertEqual(len(os.listdir(self.backups)), 1, "no second backup")
        code, out = self.run_migration(vault=self.ofis)  # the old path still finds the renamed folder
        self.assertEqual(code, 0, out)
        self.assertIn("nothing to do", out)

    def test_existing_target_is_never_overwritten(self):
        target = os.path.join(self.ofis, "Jobs", "Finished", f"{self.job}.md")
        self.write(target, "başka içerik")
        source_before = job_note("bitti")
        code, out = self.run_migration()
        self.assertEqual(code, 1, out)
        self.assertIn("CONFLICT", out)
        self.assertIn("target exists", out)
        self.assertEqual(self.read(os.path.join(self.office, "Jobs", "Finished", f"{self.job}.md")), "başka içerik")
        kept = self.read(os.path.join(self.office, "Isler", "Bitenler", f"{self.job}.md"))
        self.assertNotEqual(kept, source_before, "the source was rewritten in place")
        self.assertIn("status: done", kept)
        self.assertTrue(os.path.isfile(os.path.join(self.office, "Jobs", "Queued", "2026-12-02-100000-blog.md")),
                        "the other moves still happen")

    def test_symlinks_are_left_alone(self):
        outside = os.path.join(self.vault, "Diger", "hedef.md")
        self.write(outside, job_note("bitti"))
        link = os.path.join(self.ofis, "Isler", "Bitenler", "link.md")
        os.symlink(outside, link)
        os.symlink(os.path.join(self.vault, "Diger"), os.path.join(self.ofis, "Baglanti"))
        code, out = self.run_migration()
        self.assertEqual(code, 0, out)
        moved = os.path.join(self.office, "Isler", "Bitenler", "link.md")
        self.assertTrue(os.path.islink(moved), "left in its folder (which moved with the office folder)")
        self.assertFalse(os.path.lexists(os.path.join(self.office, "Jobs", "Finished", "link.md")))
        self.assertEqual(self.read(outside), job_note("bitti"), "the target is not rewritten")
        self.assertTrue(os.path.islink(os.path.join(self.office, "Baglanti")))
        self.assertIn("(symlink)", out)

    def test_private_entries_are_never_read_or_moved(self):
        code, out = self.run_migration()
        self.assertEqual(code, 0, out)
        for rel in ("Kararlar/Gizli/not.md", "Kararlar/2026-12-03-blog-sifre-notu.md"):
            path = os.path.join(self.office, rel)
            self.assertTrue(os.path.isfile(path), f"{rel} stays where it was")
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0)
        self.assertFalse(os.path.exists(os.path.join(self.office, "Decisions", "Gizli")))
        self.assertTrue(os.path.isfile(os.path.join(self.vault, "Gizli", "kasa.md")))
        self.assertIn("private: left in place, not read", out)

    # --- refusals ---
    def assert_refused(self, *extra, text):
        before = self.snapshot()
        code, out = self.run_migration(*extra)
        self.assertEqual(code, 2, out)
        self.assertIn("REFUSED", out)
        self.assertIn(text, out)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(os.path.exists(self.backups))

    def hold(self, rel):
        f = open(os.path.join(self.repo, rel), "a")  # noqa: SIM115
        fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        self.addCleanup(f.close)

    def test_refused_while_the_server_lock_is_held(self):
        self.hold("durum/server.lock")
        self.assert_refused(text="server.lock is held")

    def test_refused_while_the_jobs_lock_is_held(self):
        self.hold("durum/jobs.lock")
        self.assert_refused(text="jobs.lock is held")

    def test_refused_while_a_job_is_active_unless_allowed(self):
        self.write(os.path.join(self.ofis, "Isler", "Devam-Edenler", "2026-12-04-100000-blog.md"),
                   job_note("calisiyor"))
        self.assert_refused(text="active")
        code, out = self.run_migration("--allow-active")
        self.assertEqual(code, 0, out)
        self.assertIn("status: running",
                      self.read(os.path.join(self.office, "Jobs", "Active", "2026-12-04-100000-blog.md")))

    def test_refused_while_a_queue_holds_a_message(self):
        self.write(os.path.join(self.repo, "durum", "kuyruk", "ofis-blog-1.jsonl"), '{"id": "a", "text": "x"}\n')
        self.assert_refused(text="messages are waiting")

    def test_refused_while_the_outbox_or_inbox_holds_a_message(self):
        self.write(os.path.join(self.repo, "durum", "giden", "1-a.json"), "{}")
        self.assert_refused(text="giden/1-a.json")
        os.remove(os.path.join(self.repo, "durum", "giden", "1-a.json"))
        self.write(os.path.join(self.repo, "durum", "gelen", "1-b.json"), "{}")
        self.assert_refused(text="gelen/1-b.json")

    def test_refused_when_the_vault_is_not_an_office_folder(self):
        self.assert_refused("--vault", os.path.join(self.vault, "Diger"), text="not an office folder")

    def test_refused_when_both_config_files_exist(self):
        self.write(os.path.join(self.repo, "office.json"), "{}")
        self.assert_refused(text="both office.json and ofis.json exist")

    def test_refused_when_the_new_office_folder_exists(self):
        os.makedirs(self.office)
        self.assert_refused(text="already exists")

    def test_refused_when_the_privacy_rules_are_malformed(self):
        cfg = dict(CONFIG, vault_ofis=self.ofis, guvenlik={"yasak_yolar": ["x"]})
        self.write(self.config_path, json.dumps(cfg))
        self.assert_refused(text="unknown fields")

    # --- names ---
    def test_the_write_mode_is_restored_and_an_english_office_is_understood(self):
        before = names.WRITE
        self.assertEqual(before, "en")  # stage 2: the code writes the English names
        self.run_migration("--dry-run")
        self.assertEqual(names.WRITE, before)
        with names.write_mode("tr"):  # an office rolled back to the old names: the migration still writes English
            self.run_migration("--dry-run")
            self.assertEqual(names.WRITE, "tr")
        # an office already in the English layout needs nothing but the root
        self.assertEqual(self.run_migration()[0], 0)
        code, out = self.run_migration()
        self.assertEqual((code, "nothing to do" in out), (0, True), out)
        with names.write_mode("tr"):
            code, out = self.run_migration()
        self.assertEqual((code, "nothing to do" in out), (0, True), out)


if __name__ == "__main__":
    unittest.main()
