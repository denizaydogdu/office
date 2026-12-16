"""Tests for bin/studyo.py, the Video Studio (owner decisions 2026-11-25): the request (`ofis.py studyo iste`), the
per-project studio profiles (bin/ayarlar.py), the worker's state machine against a fake engine (a fake `java` that
writes plan.json / sonuc.json like videoGenerator's studio commands), the caps at $2 / $20, the ledger (latest per key,
idempotent), the card answer through `ofis.py cevapla` (yes -> produce, other -> re-plan, third -> reddedildi), the
restart safety, GET /api/studyo and the video route (traversal, Range), the web helpers (node) and the separate
real-money line of the Muhasebe. Temp vault/durum only; the real engine is never run.
Run: python3 -I test/test_studyo.py"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bin"))
sys.path.insert(0, HERE)
import fakes  # noqa: E402,F401  (isolates the job lock)
import webkopya  # noqa: E402
import ayarlar  # noqa: E402
import jobs  # noqa: E402
import launch  # noqa: E402
import names  # noqa: E402

S = names.STUDIO_STATUS
import ofis  # noqa: E402
import state  # noqa: E402
import studyo  # noqa: E402

NOW = datetime(2026, 11, 25, 10, 0, 0)
NODE = shutil.which("node")
WEB = Path(HERE).parent / "web"

# The fake engine: called as `<java> -jar <jar> studio-plan <req> --out <dir> [--sahte]` or `studio-produce <dir>
# --max-usd X [--sahte]`. Behaviour from $FAKE_STUDYO_DIR/ayar.json: estimate, llm, cost, plan_fail, produce (ok |
# failed | refused | outside); every call is logged to calls.jsonl.
FAKE_JAVA = r'''#!{python} -I
import json, os, sys
d = os.environ["FAKE_STUDYO_DIR"]
args = sys.argv[1:]
with open(os.path.join(d, "calls.jsonl"), "a") as f:
    f.write(json.dumps({"args": args, "cwd": os.getcwd(), "budget": os.environ.get("BUDGET_MONTHLY_USD")}) + "\n")
p = os.path.join(d, "ayar.json")
cfg = json.load(open(p)) if os.path.exists(p) else {}
assert args[0] == "-jar" and os.path.isfile(args[1]), args
rest = args[2:]
sahte = "--sahte" in rest
if rest[0] == "studio-plan":
    req = json.load(open(rest[1]))
    out = rest[rest.index("--out") + 1]
    with open(os.path.join(d, "requests.jsonl"), "a") as f:
        f.write(json.dumps(req, ensure_ascii=False) + "\n")
    if cfg.get("plan_fail"):
        print("plan failed"); sys.exit(1)
    os.makedirs(out, exist_ok=True)
    est = cfg.get("estimate", 1.5)
    plan = {"version": 1, "sahte": sahte, "format": req.get("bicim", "shorts"), "width": 1080, "height": 1920,
            "language": req["dil"], "target_duration_s": 60, "title": "Başlık [[gizli]] " + req["konu"],
            "hook_text": "Kanca", "script": "Satır bir.\nSatır iki <img src=x>.",
            "scenes": [{"index": 1, "narration": "Sahne bir", "image_prompts": ["a"]},
                       {"index": 2, "narration": "Sahne iki", "image_prompts": ["b"]}],
            "estimate": {"images": est * 0.6, "tts": est * 0.1, "music": est * 0.3, "llm": 0.0, "total_usd": est},
            "llm_spent_usd": 0.0 if sahte else cfg.get("llm", 0.01)}
    json.dump(plan, open(os.path.join(out, "plan.json"), "w"))
    sys.exit(0)
if rest[0] == "studio-produce":
    out = rest[1]
    mx = float(rest[rest.index("--max-usd") + 1])
    mode = cfg.get("produce", "ok")
    total = 0.0 if sahte else cfg.get("cost", 1.2)  # cumulative for the folder, the plan's LLM included
    if mode == "crash_early":
        sys.exit(1)  # died before creating its job: nothing spent
    if mode in ("crash_after_job", "hang"):
        os.makedirs(os.path.join(out, "work", "job1"), exist_ok=True)
        json.dump({"cost": {}}, open(os.path.join(out, "work", "job1", "job.json"), "w"))
        if mode == "hang":
            import time; time.sleep(60)
        sys.exit(1)
    res = {"status": "ok", "sahte": sahte, "width": 1080, "height": 1920, "duration_s": 35.04, "total_usd": total,
           "max_usd": mx, "plan_sha256": "x", "finished_at": "2026-11-25T10:01:00"}
    if mode == "refused":
        res.update(status="refused", reason="estimate above --max-usd", total_usd=0.0)
        json.dump(res, open(os.path.join(out, "sonuc.json"), "w")); sys.exit(2)
    if mode == "failed":
        res.update(status="failed", reason="ffmpeg failed", total_usd=total / 2)
        json.dump(res, open(os.path.join(out, "sonuc.json"), "w")); sys.exit(1)
    target = os.path.join(out, "work", "v.mp4") if mode != "outside" else os.path.join(d, "v.mp4")
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "wb") as f:
        f.write(b"\x00\x00\x00\x18ftypmp42" + bytes(range(256)) * 40)
    res["video_path"] = target
    json.dump(res, open(os.path.join(out, "sonuc.json"), "w"))
    sys.exit(0)
sys.exit(3)
'''


class FakeCeo:
    def __init__(self):
        self.sent = []

    def enqueue(self, text, key):
        if any(k == key for _, k in self.sent):
            return "duplicate"
        self.sent.append((text, key))
        return "queued"


PROFIL = {"youtube_kanali": "https://www.youtube.com/@ornekapp", "dil": "tr", "ses": "voice_1",
          "stil": "sıcak renkler", "icerik_turleri": [
              {"ad": "dilek-hikayesi", "aciklama": "Bir dileğin kısa hikâyesi", "bicim": "shorts"},
              {"ad": "rehber", "aciklama": "Uzun anlatım", "bicim": "uzun"}]}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = os.path.realpath(self.tmp.name)
        self.vault = os.path.join(base, "vault", "OFIS")
        self.durum = os.path.join(base, "durum")
        self.motor = os.path.join(base, "motor")
        self.fake = os.path.join(base, "fake")
        for d in (self.vault, self.durum, os.path.join(self.motor, "target"), self.fake,
                  os.path.join(base, "Dev", "blog"), os.path.join(base, "Dev", "ornekapp")):
            os.makedirs(d, exist_ok=True)
        for name in ("original-x.jar", "motor-1.0.jar"):
            Path(self.motor, "target", name).write_bytes(b"PK")
        self.java = os.path.join(base, "java")
        Path(self.java).write_text(FAKE_JAVA.replace("{python}", sys.executable), encoding="utf-8")
        os.chmod(self.java, 0o755)
        os.environ["FAKE_STUDYO_DIR"] = self.fake
        self.cfg = names.canon_config({"ceo_session": "ofis-ceo", "vault_ofis": self.vault,
                                       "ofis_sahnesi": {"saat_dilimi": "Europe/Istanbul"},
                                       "projects": {"ornekapp": {"path": os.path.join(base, "Dev", "ornekapp"), "description": "Dilek"},
                                                    "blog": {"path": os.path.join(base, "Dev", "blog"), "description": "Blog"}},
                                       "studyo": {"acik": True, "video_usd": 2, "aylik_usd": 20, "motor_klasoru": self.motor,
                                                  "zaman_asimi_s": 120, "java_bin": self.java},
                                       "studyo_profilleri": {"ornekapp": json.loads(json.dumps(PROFIL))}})
        self.ceo = FakeCeo()
        self.isci = studyo.StudyoIsci(lambda: self.cfg, self.durum, self.ceo, now=lambda: NOW)

    def tearDown(self):
        self.tmp.cleanup()

    def fake_ayar(self, **kw):
        Path(self.fake, "ayar.json").write_text(json.dumps(kw), encoding="utf-8")

    def calls(self):
        p = Path(self.fake, "calls.jsonl")
        return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []

    def requests(self):
        p = Path(self.fake, "requests.jsonl")
        return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []

    def iste(self, **over):
        girdi = {"proje": "ornekapp", "tur": "dilek-hikayesi", "konu": "Kayıp kedinin dileği", **over}
        return studyo.iste(self.cfg, self.durum, girdi, now=NOW)

    def item(self, item_id):
        return studyo.yukle(self.durum, item_id)

    def cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        code = ofis.main(["ofis.py", *argv], cfg=self.cfg, durum_dir=self.durum, now=lambda: NOW, out=out, err=err,
                         cwd=os.path.dirname(self.durum))
        return code, out.getvalue(), err.getvalue()

    def cevapla(self, note, text):
        return self.cli("cevapla", note, text)

    def kart_meta(self, note):
        with open(os.path.join(self.vault, names.VAULT_DIRS.DECISIONS, note), encoding="utf-8") as f:
            return jobs.parse(f.read())[1]


class ProfileTest(Base):
    def test_a_valid_profile_and_its_errors(self):
        self.assertEqual(ayarlar.studyo_profili_dogrula(PROFIL), [])
        bad = (({**PROFIL, "x": 1}, "bilinmeyen alan"), ({**PROFIL, "dil": "Türkçe"}, "dil kodu"),
               ({**PROFIL, "icerik_turleri": []}, "En az bir"),
               ({**PROFIL, "icerik_turleri": [{"ad": "A B", "aciklama": "x", "bicim": "shorts"}]}, "küçük harf"),
               ({**PROFIL, "icerik_turleri": [PROFIL["icerik_turleri"][0]] * 2}, "iki kez"),
               ({**PROFIL, "icerik_turleri": [{"ad": "a", "aciklama": "x", "bicim": "kare"}]}, "shorts ya da uzun"),
               ({**PROFIL, "icerik_turleri": [{"ad": "a", "aciklama": "", "bicim": "uzun"}]}, "zorunlu"),
               ({**PROFIL, "youtube_kanali": "kanal adı [[x]]"}, "YouTube kanalı"),
               ({**PROFIL, "ses": "a b"}, "Ses kimliği"), ({**PROFIL, "stil": "a\nb"}, "tek bir satır"))
        for profil, word in bad:
            with self.subTest(word=word):
                errors = ayarlar.studyo_profili_dogrula(profil)
                self.assertTrue(errors and any(word in str(e) for e in errors), errors)

    def test_only_a_registered_project_with_a_valid_profile_has_one(self):
        self.assertEqual(ayarlar.studyo_profili(self.cfg, "ornekapp")["dil"], "tr")
        self.assertIsNone(ayarlar.studyo_profili(self.cfg, "blog"))
        self.cfg[names.CONFIG.STUDIO_PROFILES]["yok"] = names.canon_config({"studyo_profilleri": {"x": PROFIL}})[names.CONFIG.STUDIO_PROFILES]["x"]
        self.assertIsNone(ayarlar.studyo_profili(self.cfg, "yok"))
        self.cfg[names.CONFIG.STUDIO_PROFILES]["ornekapp"][names.CONFIG.STUDIO_PROFILES.LANGUAGE] = 5
        self.assertIsNone(ayarlar.studyo_profili(self.cfg, "ornekapp"))

    def test_the_settings_path_writes_and_removes_a_profile(self):
        path = os.path.join(os.path.dirname(self.durum), "ofis.json")
        cfg = dict(self.cfg)
        cfg.pop(names.CONFIG.STUDIO_PROFILES)
        Path(path).write_text(json.dumps(cfg) + "\n", encoding="utf-8")
        with self.assertRaises(ayarlar.Hata) as e:
            ayarlar.islem(path, self.durum, {"islem": "studyo-profili", "proje": "blog",
                                             "profil": {**PROFIL, "dil": ""}})
        self.assertEqual(e.exception.durum, 400)
        with self.assertRaises(ayarlar.Hata) as e:
            ayarlar.islem(path, self.durum, {"islem": "studyo-profili", "proje": "yok", "profil": PROFIL})
        self.assertEqual(e.exception.durum, 404)
        out = ayarlar.islem(path, self.durum, {"islem": "studyo-profili", "proje": "blog",
                                               "profil": {**PROFIL, "stil": "  ", "ses": ""}})
        self.assertEqual(out, {"islem": "studyo-profili", "ad": "blog", "silindi": False})
        data = json.loads(Path(path).read_text())
        P = names.CONFIG.STUDIO_PROFILES
        self.assertEqual(list(data[P]["blog"]), [P.YOUTUBE_CHANNEL, P.CONTENT_TYPES, P.LANGUAGE])
        self.assertNotIn("studyo_profilleri", data)
        self.assertIn("blog", ayarlar.ozet(data)["studyo_profilleri"])  # the page's field (phase 3)
        self.assertIn(P, ayarlar.CANLI_ANAHTARLAR)
        # a body without the profil key is incomplete: never read as a delete
        with self.assertRaises(ayarlar.Hata) as e:
            ayarlar.islem(path, self.durum, {"islem": "studyo-profili", "proje": "blog"})
        self.assertEqual(e.exception.durum, 400)
        self.assertIn("blog", json.loads(Path(path).read_text())[names.CONFIG.STUDIO_PROFILES])
        ayarlar.islem(path, self.durum, {"islem": "studyo-profili", "proje": "blog", "profil": None})
        self.assertNotIn("studyo_profilleri", json.loads(Path(path).read_text()))
        # deleting a project drops its profile in the same write
        ayarlar.islem(path, self.durum, {"islem": "studyo-profili", "proje": "blog", "profil": PROFIL})
        ayarlar.islem(path, self.durum, {"islem": "proje-sil", "ad": "blog"})
        self.assertNotIn("studyo_profilleri", json.loads(Path(path).read_text()))

    def test_the_studio_block_is_validated(self):
        self.assertEqual(ayarlar.studyo_ayari_dogrula(self.cfg[names.CONFIG.STUDIO]), [])
        for blok in ({"acik": "evet"}, {"video_usd": 0}, {"aylik_usd": 1000}, {"video_usd": 5, "aylik_usd": 3}, {"aylik_usd": 0.01}, {"video_usd": 25},
                     {"motor_klasoru": "relative/x"}, {"zaman_asimi_s": 5}, {"bilinmeyen": 1}):
            with self.subTest(blok=blok):
                self.assertTrue(ayarlar.studyo_ayari_dogrula(blok))
        self.assertEqual(ayarlar.studyo_ayari_dogrula({"aylik_usd": 5, "video_usd": 1}), [])
        self.assertIn("aylık sınırdan büyük", str(ayarlar.studyo_ayari_dogrula({"aylik_usd": 0.01})))
        self.cfg[names.CONFIG.STUDIO][names.CONFIG.STUDIO.VIDEO_USD] = "2"
        self.assertIsNone(studyo.ayar(self.cfg))  # an invalid block is off
        self.assertIn("geçersiz", studyo.kapali_nedeni(self.cfg))


class RequestTest(Base):
    def test_refusals(self):
        for girdi, word in (({"proje": "blog", "tur": "x", "konu": "k"}, "stüdyo profili yok"),
                            ({"proje": "ornekapp", "tur": "yok", "konu": "k"}, "içerik türü yok"),
                            ({"proje": "zz", "tur": "x", "konu": "k"}, "bilinmeyen proje"),
                            ({"proje": "ornekapp", "tur": "rehber", "konu": ""}, f"{names.BRIEF_KEYS.TOPIC} zorunlu"),
                            ({"proje": "ornekapp", "tur": "rehber", "konu": "k", "bicim": "kare"}, names.BRIEF_KEYS.FORMAT),
                            ({"proje": "ornekapp", "tur": "rehber", "konu": "k", "fazla": 1}, "bilinmeyen alan")):
            with self.subTest(word=word):
                with self.assertRaises(studyo.Refused) as e:
                    studyo.iste(self.cfg, self.durum, girdi, now=NOW)
                self.assertIn(word, str(e.exception))
        self.cfg[names.CONFIG.STUDIO][names.CONFIG.STUDIO.ENABLED] = False
        with self.assertRaises(studyo.Refused) as e:
            self.iste()
        self.assertIn("Stüdyo kapalı", str(e.exception))

    def test_the_type_gives_the_format_and_the_same_request_is_not_added_twice(self):
        a = self.iste(tur="rehber")
        self.assertEqual((a["durum"], a["bicim"], a["sahte"]), (S.SCRIPT, names.FORMAT.LONG, False))
        b = self.iste(tur="rehber")
        self.assertEqual((b["studyo"], b[names.OUTPUT_KEYS.REPEAT]), (a["studyo"], True))
        self.assertEqual(self.iste(tur="rehber", bicim="shorts")["bicim"], "shorts")
        self.iste(konu="üçüncü")
        with self.assertRaises(studyo.Refused) as e:
            self.iste(konu="dördüncü")
        self.assertIn("en çok 3", str(e.exception))

    def test_a_full_month_refuses_a_real_request_but_not_a_dry_run(self):
        studyo.defter_yaz(self.durum, "x:uretim", {"id": "x", "proje": "ornekapp"}, "uretim", 20.0, False, NOW)
        with self.assertRaises(studyo.Refused) as e:
            self.iste()
        self.assertIn("sınırı doldu", str(e.exception))
        self.assertTrue(self.iste(deneme=True)["sahte"])

    def test_the_cli_and_the_denial_for_project_sessions(self):
        draft = os.path.join(self.durum, "taslak")
        os.makedirs(draft)
        Path(draft, "v.json").write_text(json.dumps({"proje": "ornekapp", "tur": "dilek-hikayesi", "konu": "Deniz",
                                                     "not": "neşeli"}), encoding="utf-8")
        code, out, err = self.cli("studyo", "iste", "--dosya", os.path.join(draft, "v.json"))
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["durum"], S.SCRIPT)  # the request's summary (studyo.ozeti; page field)
        self.assertFalse(os.path.exists(os.path.join(draft, "v.json")))
        Path(draft, "w.json").write_text(json.dumps({"proje": "blog", "tur": "x", "konu": "k"}), encoding="utf-8")
        code, _, err = self.cli("studyo", "iste", "--dosya", os.path.join(draft, "w.json"))
        self.assertEqual(code, 1)
        self.assertIn("REFUSED", err)
        self.assertTrue(os.path.exists(os.path.join(draft, "w.json")))  # kept on refusal
        code, out, _ = self.cli("studyo", "durum")
        self.assertEqual(code, 0)
        self.assertIn(S.SCRIPT, out)
        self.assertIn("Bu ay gerçek para", out)
        self.assertIn("studyo", launch.DENIED_COMMANDS)
        flags = launch.session_flags("blog", "ofis-blog-x")
        rules = flags[flags.index("--disallowedTools") + 1:flags.index("--append-system-prompt")]
        self.assertIn(f"Bash(python3 {launch.OFIS_PY} studyo:*)", rules)


class FlowTest(Base):
    def plan(self, **over):
        item_id = self.iste(**over)["studyo"]
        self.isci.kontrol()
        return item_id, self.item(item_id)

    def test_plan_card_yes_production_note_and_notices(self):
        self.fake_ayar(estimate=1.5, llm=0.02, cost=1.3)
        item_id, it = self.plan(**{"not": "girişte soru sor"})
        self.assertEqual(it["durum"], S.AWAITING_APPROVAL)
        req = self.requests()[0]
        self.assertEqual((req["dil"], req["bicim"], req["stil"], req["ses"]), ("tr", "shorts", "sıcak renkler",
                                                                                "voice_1"))
        self.assertIn("Bir dileğin kısa hikâyesi", req["not"])
        self.assertIn("girişte soru sor", req["not"])
        self.assertEqual(self.calls()[0]["cwd"], os.path.realpath(self.motor))
        self.assertIn("motor-1.0.jar", self.calls()[0]["args"][1])  # never maven's original-*.jar
        note = it["kart"]
        meta = self.kart_meta(note)
        K = names.FM_KEYS
        self.assertEqual((meta[K.KIND], meta[K.STATUS], meta[K.STUDIO], meta[K.ESTIMATE_USD]),
                         (studyo.TUR, names.CARD_STATUS.PENDING, item_id, "1.5000"))
        card = Path(self.vault, names.VAULT_DIRS.DECISIONS, note).read_text(encoding="utf-8")
        self.assertNotIn("[[gizli]]", card)  # the engine's text is quoted inert
        self.assertNotIn("<img", card)
        self.assertIn("GERÇEK PARA", card)
        # the page's card: the evidence sections and the money line
        d = [x for x in state.pending_decisions(self.vault) if x["note"] == note][0]
        self.assertEqual(d["kind"], studyo.TUR)
        self.assertEqual([e["title"] for e in d["evidence"]], ["Tahmin ve sınırlar", "Senaryo", "Sahneler", "Ne olur"])
        self.assertEqual(d["studyo"]["tahmin_usd"], 1.5)
        self.assertEqual(len(self.ceo.sent), 1)
        self.assertIn(f"[[{note[:-3]}]]", self.ceo.sent[0][0])
        self.assertTrue(self.ceo.sent[0][0].startswith(names.PREFIXES.SYSTEM))
        self.isci.kontrol()
        self.assertEqual(len(self.ceo.sent), 1, "the card notice is sent once")
        code, out, err = self.cevapla(note, "Onaylıyorum")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)[names.OUTPUT_KEYS.STATUS], S.PRODUCING)
        self.assertEqual(self.kart_meta(note)[names.FM_KEYS.STATUS], names.CARD_STATUS.ANSWERED)
        self.isci.kontrol()
        it = self.item(item_id)
        self.assertEqual(it["durum"], S.READY, it)
        produce = self.calls()[-1]["args"]
        self.assertEqual(produce[2], "studio-produce")
        self.assertEqual(produce[produce.index("--max-usd") + 1], "2.00")  # min(video cap, month remaining)
        self.assertNotIn("--sahte", produce)
        self.assertTrue(os.path.isfile(studyo.video_yolu(self.durum, item_id)))
        # the engine's total is cumulative for the folder (the plan's $0.02 included): it replaces the plan's record
        self.assertEqual(studyo.harcanan(self.durum, item_id=item_id), 1.3)
        self.assertEqual(self.calls()[-1]["budget"], "20.00")  # the engine's own monthly cap is the office's
        self.assertTrue(it["not_yazildi"])
        text = Path(self.vault, names.VAULT_DIRS.STUDIO, it["not_adi"] + ".md").read_text(encoding="utf-8")
        self.assertIn("gerçek para", text.lower())
        self.assertIn("$1.30", text)
        self.assertTrue(it["not_adi"].startswith(f"{names.NOTE_PREFIXES.STUDIO}2026-11-25-ornekapp-kayip-kedinin-dilegi-"))
        self.assertEqual(len(self.ceo.sent), 2)
        self.assertIn("videosu hazır", self.ceo.sent[1][0])
        self.isci.kontrol()
        self.assertEqual(len(self.ceo.sent), 2)
        self.assertEqual(len(self.calls()), 2, "nothing runs again")
        page = studyo.sayfa(self.cfg, self.durum, now=NOW)
        self.assertEqual(page["istekler"][0]["video"], True)
        self.assertEqual(page["ay_harcanan_usd"], 1.3)
        self.assertNotIn(self.durum, json.dumps(page))

    def test_max_usd_is_the_month_remaining_when_smaller(self):
        studyo.defter_yaz(self.durum, "y:uretim", {"id": "y", "proje": "ornekapp"}, "uretim", 18.2, False, NOW)
        self.fake_ayar(estimate=1.5, llm=0.0)
        item_id, it = self.plan()
        self.cevapla(it["kart"], "evet")
        self.isci.kontrol()
        produce = self.calls()[-1]["args"]
        self.assertEqual(produce[produce.index("--max-usd") + 1], "1.80")
        studyo.defter_yaz(self.durum, "y:uretim", {"id": "y", "proje": "ornekapp"}, "uretim", 18.4, False, NOW)
        item2, it2 = self.plan(konu="ikinci")
        self.assertEqual(it2["durum"], S.REFUSED)  # 18.4 + 1.2 + 1.5 > 20

    def test_cap_at_two_dollars_refuses_after_the_plan(self):
        self.fake_ayar(estimate=2.5)
        item_id, it = self.plan()
        self.assertEqual((it["durum"], it["neden_turu"]), (S.REFUSED, "sinir"))
        self.assertIn("video başına sınır $2.00", it["neden"])
        self.assertFalse(os.listdir(os.path.join(self.vault, names.VAULT_DIRS.DECISIONS)) if os.path.isdir(
            os.path.join(self.vault, names.VAULT_DIRS.DECISIONS)) else [])
        self.isci.kontrol()
        self.assertEqual(len(self.ceo.sent), 1)
        self.assertIn("sınır yüzünden reddedildi", self.ceo.sent[0][0])
        self.assertTrue(Path(self.vault, names.VAULT_DIRS.STUDIO, self.item(item_id)["not_adi"] + ".md").exists())

    def test_cap_at_twenty_dollars_before_the_card_and_at_the_answer(self):
        studyo.defter_yaz(self.durum, "z:uretim", {"id": "z", "proje": "ornekapp"}, "uretim", 19.0, False, NOW)
        self.fake_ayar(estimate=1.5, llm=0.0)
        _, it = self.plan()
        self.assertEqual(it["durum"], S.REFUSED)
        self.assertIn("aylık sınır $20.00", it["neden"])
        # a card opened under the cap, then the month fills before the answer
        studyo.defter_yaz(self.durum, "z:uretim", {"id": "z", "proje": "ornekapp"}, "uretim", 10.0, False, NOW)
        item_id, it = self.plan(konu="ikinci")
        self.assertEqual(it["durum"], S.AWAITING_APPROVAL)
        studyo.defter_yaz(self.durum, "z:uretim", {"id": "z", "proje": "ornekapp"}, "uretim", 19.5, False, NOW)
        code, out, err = self.cevapla(it["kart"], "Onaylıyorum")
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertEqual(result[names.OUTPUT_KEYS.STATUS], S.REFUSED)
        self.assertIn("aylık sınır", result[names.OUTPUT_KEYS.REASON])
        n = len(self.calls())
        sent = len(self.ceo.sent)
        self.isci.kontrol()
        self.assertEqual(len(self.calls()), n, "never produced")
        self.assertEqual(len(self.ceo.sent), sent, "the CEO read the refusal in the answer: no second notice")

    def test_replan_twice_then_refused(self):
        self.fake_ayar(estimate=1.0)
        item_id, it = self.plan()
        code, out, err = self.cevapla(it["kart"], "Daha kısa olsun, sonunda soru sor")
        self.assertEqual(code, 0, err)
        self.assertEqual((json.loads(out)[names.OUTPUT_KEYS.STATUS], json.loads(out)[names.OUTPUT_KEYS.REWRITES_LEFT]), (S.SCRIPT, 1))
        self.isci.kontrol()
        it = self.item(item_id)
        self.assertEqual((it["durum"], it["plan_turu"]), (S.AWAITING_APPROVAL, 2))
        self.assertIn("Düzeltme 1: Daha kısa olsun, sonunda soru sor", self.requests()[-1]["not"])
        self.assertTrue(it["kart"].endswith("-2.md"))
        self.cevapla(it["kart"], "Bir daha dene")
        self.isci.kontrol()
        it = self.item(item_id)
        self.assertEqual(it["plan_turu"], 3)
        self.assertIn("Düzeltme 2: Bir daha dene", self.requests()[-1]["not"])
        code, out, _ = self.cevapla(it["kart"], "Yine olmadı")
        self.assertEqual(json.loads(out)[names.OUTPUT_KEYS.STATUS], S.REFUSED)
        self.isci.kontrol()
        it = self.item(item_id)
        self.assertEqual(len(it["kartlar"]), 3)
        self.assertNotIn("uretim", [c["args"][2] for c in self.calls()][-1])
        self.assertEqual([k for _, k in self.ceo.sent], [f"studyo-{item_id}-kart-1", f"studyo-{item_id}-kart-2",
                                                        f"studyo-{item_id}-kart-3"])

    def test_a_plain_no_closes_and_a_stale_card_is_refused(self):
        self.fake_ayar(estimate=1.0)
        item_id, it = self.plan()
        code, out, _ = self.cevapla(it["kart"], "Hayır.")
        self.assertEqual(json.loads(out)[names.OUTPUT_KEYS.STATUS], S.REFUSED)
        self.assertEqual(self.item(item_id)["neden_turu"], "sahip")
        # a card whose record moved on (or a forged one) is refused and stays pending
        item2, it2 = self.plan(konu="iki")
        rec = self.item(item2)
        rec["durum"] = "uretiliyor"
        studyo._kaydet(self.durum, rec)
        code, _, err = self.cevapla(it2["kart"], "evet")
        self.assertEqual(code, 1)
        self.assertIn("uyuşmuyor", err)
        self.assertEqual(self.kart_meta(it2["kart"])[names.FM_KEYS.STATUS], names.CARD_STATUS.PENDING)

    def test_failed_and_refused_productions(self):
        for mode, durum, word in (("failed", S.FAILED, "üretilemedi"), ("refused", S.REFUSED, "sınır")):
            with self.subTest(mode=mode):
                self.fake_ayar(estimate=1.0, produce=mode, cost=0.8)
                item_id, it = self.plan(konu=mode)
                self.cevapla(it["kart"], "tamam")
                self.isci.kontrol()
                self.assertEqual(self.item(item_id)["durum"], durum)
                self.isci.kontrol()
                self.assertIn(word, self.ceo.sent[-1][0])
                self.assertIsNone(studyo.video_yolu(self.durum, item_id))
        self.assertEqual(studyo.harcanan(self.durum, item_id=item_id), 0.01)  # the refused one: only its plan

    def test_a_video_outside_the_plan_folder_is_never_copied(self):
        self.fake_ayar(estimate=1.0, produce="outside")
        item_id, it = self.plan()
        self.cevapla(it["kart"], "evet")
        self.isci.kontrol()
        self.assertEqual(self.item(item_id)["durum"], S.FAILED)

    def test_a_dry_run_passes_sahte_and_spends_nothing(self):
        self.cfg[names.CONFIG.STUDIO][names.CONFIG.STUDIO.FAKE] = True
        self.fake_ayar(estimate=1.5, cost=1.3, llm=0.05)
        item_id, it = self.plan()
        self.assertIn("--sahte", self.calls()[0]["args"])
        self.assertEqual(self.kart_meta(it["kart"])[names.FM_KEYS.FAKE], names.YESNO.YES)
        self.cevapla(it["kart"], "evet")
        self.isci.kontrol()
        self.assertEqual(self.item(item_id)["durum"], S.READY)
        self.assertIn("--sahte", self.calls()[-1]["args"])
        self.assertEqual(studyo.ay_harcanan(self.cfg, self.durum, NOW), 0.0)

    def test_a_production_cut_by_a_restart_is_never_started_again(self):
        self.fake_ayar(estimate=1.0)
        item_id, it = self.plan()
        self.cevapla(it["kart"], "evet")
        rec = self.item(item_id)
        rec["calisiyor"] = {"asama": "uretim", "tur": 1, "pid": 999999, "deneme": 1}
        studyo._kaydet(self.durum, rec)
        n = len(self.calls())
        studyo.StudyoIsci(lambda: self.cfg, self.durum, self.ceo, now=lambda: NOW).kontrol()
        self.assertEqual(len(self.calls()), n)
        rec = self.item(item_id)
        self.assertEqual(rec["durum"], S.FAILED)
        self.assertIn("yarıda kaldı", rec["neden"])
        self.assertEqual(studyo.harcanan(self.durum, item_id=item_id), 0.01, "never started its job: released")

    def adopted(self, item_id, basladi=NOW, **over):
        """A live stand-in engine (its command line names the jar) recorded as an adopted production."""
        jar = os.path.join(self.motor, "target", "motor-1.0.jar")
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)", jar], start_new_session=True)
        self.addCleanup(lambda: (proc.kill(), proc.wait()))
        rec = self.item(item_id)
        rec["calisiyor"] = {"asama": "uretim", "tur": 1, "pid": proc.pid, "deneme": 1, "jar": jar,
                            "baslangic": studyo.surec_kimligi(proc.pid)[0], "basladi": studyo._stamp(basladi),
                            "zaman_asimi": 120, **over}
        studyo._kaydet(self.durum, rec)
        return proc

    def test_an_adopted_engine_is_waited_for_then_stopped_and_a_reused_pid_is_not_it(self):
        self.fake_ayar(estimate=1.0)
        item_id, it = self.plan()
        self.cevapla(it["kart"], "evet")
        proc = self.adopted(item_id)
        isci = studyo.StudyoIsci(lambda: self.cfg, self.durum, self.ceo, now=lambda: NOW)
        isci.kontrol()
        self.assertEqual(self.item(item_id)["durum"], S.PRODUCING)  # still running: waited for
        self.assertIsNone(proc.poll())
        late = datetime(2026, 11, 25, 10, 5, 0)  # 300 s > 120 s timeout + 120 s margin
        studyo.StudyoIsci(lambda: self.cfg, self.durum, self.ceo, now=lambda: late).kontrol()
        self.assertIsNotNone(proc.wait(timeout=10), "the outlived engine was stopped")
        self.assertEqual(self.item(item_id)["durum"], S.FAILED)
        # a live process with another start time (a reused pid) is not the engine: never waited for, never killed
        item2, it2 = self.plan(konu="iki")
        self.cevapla(it2["kart"], "evet")
        other = self.adopted(item2, baslangic="Mon Jan  1 00:00:00 2024")
        n = len(self.calls())
        isci.kontrol()
        self.assertEqual(self.item(item2)["durum"], S.FAILED)
        self.assertIsNone(other.poll())
        self.assertEqual(len(self.calls()), n)

    def test_the_owner_can_stop_a_request_and_its_engine(self):
        self.fake_ayar(estimate=1.0)
        item_id, it = self.plan()
        self.cevapla(it["kart"], "evet")
        proc = self.adopted(item_id)
        code, out, err = self.cli("studyo", "iptal", item_id)
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["motor_durduruldu"], True)
        self.assertIsNotNone(proc.wait(timeout=10))
        rec = self.item(item_id)
        self.assertEqual((rec["durum"], rec["neden_turu"]), (S.REFUSED, "sahip"))
        code, _, err = self.cli("studyo", "iptal", item_id)
        self.assertIn("zaten kapanmış", err)
        # a waiting card is closed with it
        item2, it2 = self.plan(konu="iki")
        code, out, _ = self.cli("studyo", "iptal", item2)
        self.assertTrue(json.loads(out)["kart_kapandi"])
        self.assertEqual(self.kart_meta(it2["kart"])[names.FM_KEYS.STATUS], names.STATUS.CANCELLED)
        self.assertNotIn(it2["kart"], [d["note"] for d in state.pending_decisions(self.vault)])

    def test_a_failed_plan_and_a_missing_engine(self):
        self.fake_ayar(plan_fail=True)
        item_id, it = self.plan()
        self.assertEqual((it["durum"], it["asama"]), (S.FAILED, "plan"))
        self.isci.kontrol()
        self.assertIn("üretilemedi", self.ceo.sent[-1][0])
        os.unlink(os.path.join(self.motor, "target", "motor-1.0.jar"))
        _, it = self.plan(konu="iki")
        self.assertIn("motor bulunamadı", it["neden"])


class ReservationTest(Base):
    def plan(self, **over):
        item_id = self.iste(**over)["studyo"]
        self.isci.kontrol()
        return item_id, self.item(item_id)

    def produce(self, mode, **kw):
        self.fake_ayar(estimate=1.0, llm=0.02, produce=mode, **kw)
        item_id, it = self.plan(konu=mode)
        self.cevapla(it["kart"], "evet")
        self.isci.kontrol()
        return item_id

    def test_a_crash_after_the_job_started_keeps_the_reservation(self):
        item_id = self.produce("crash_after_job")
        self.assertEqual(self.item(item_id)["durum"], S.FAILED)
        self.assertEqual(studyo.harcanan(self.durum, item_id=item_id), 2.0)  # max_usd stays counted
        self.assertEqual(studyo.ay_harcanan(self.cfg, self.durum, NOW), 2.0)

    def test_a_crash_before_the_job_releases_it_to_the_plan(self):
        item_id = self.produce("crash_early")
        self.assertEqual(studyo.harcanan(self.durum, item_id=item_id), 0.02)

    def test_a_timeout_keeps_the_reservation(self):
        self.cfg[names.CONFIG.STUDIO][names.CONFIG.STUDIO.TIMEOUT_S] = 60
        self.fake_ayar(estimate=1.0, llm=0.02, produce="hang")
        item_id, it = self.plan()
        self.cevapla(it["kart"], "evet")
        orig = studyo.StudyoIsci._calistir

        def short(isci, cfg, a, item, asama, n, args, timeout, deneme, max_usd=None):
            return orig(isci, cfg, a, item, asama, n, args, 2 if asama == "uretim" else timeout, deneme, max_usd)
        studyo.StudyoIsci._calistir = short
        try:
            self.isci.kontrol()
        finally:
            studyo.StudyoIsci._calistir = orig
        rec = self.item(item_id)
        self.assertEqual(rec["durum"], S.FAILED)
        self.assertIn("zaman aşımı", rec["neden"])
        self.assertEqual(studyo.harcanan(self.durum, item_id=item_id), 2.0)

    def test_a_failed_plan_keeps_its_small_reservation(self):
        self.fake_ayar(plan_fail=True)
        item_id, _ = self.plan()
        self.assertEqual(studyo.harcanan(self.durum, item_id=item_id), studyo.PLAN_REZERV)

    def test_earlier_rounds_count_against_the_video_cap(self):
        self.fake_ayar(estimate=1.0, llm=0.3, cost=1.5)
        item_id, it = self.plan()
        self.cevapla(it["kart"], "kısalt")
        self.isci.kontrol()
        it = self.item(item_id)
        self.cevapla(it["kart"], "evet")
        self.isci.kontrol()
        produce = self.calls()[-1]["args"]
        self.assertEqual(produce[produce.index("--max-usd") + 1], "1.70")  # $2 − round 1's $0.30
        # round 1's plan + round 2's folder total (its plan included once)
        self.assertEqual(studyo.harcanan(self.durum, item_id=item_id), 1.8)
        # an estimate that fits alone but not with the earlier rounds is refused
        self.fake_ayar(estimate=1.5, llm=0.3)
        item2, it2 = self.plan(konu="iki")
        self.cevapla(it2["kart"], "kısalt")
        self.isci.kontrol()
        rec = self.item(item2)
        self.assertEqual(rec["durum"], S.REFUSED)
        self.assertIn("bu video için ~$2.10", rec["neden"])

    def test_an_error_after_popen_stops_the_engine(self):
        self.fake_ayar(estimate=1.0, produce="hang")
        item_id, it = self.plan()
        self.cevapla(it["kart"], "evet")
        seen = {}
        real = studyo.surec_kimligi

        def boom(pid):
            seen["pid"] = pid
            raise RuntimeError("record failed")
        studyo.surec_kimligi = boom
        try:
            with self.assertRaises(RuntimeError):
                self.isci.kontrol()
        finally:
            studyo.surec_kimligi = real
        self.assertEqual(studyo.surec_kimligi(seen["pid"]), ("", ""), "no engine left running")


class LedgerTest(Base):
    def test_the_latest_value_per_key_counts_and_a_repeat_is_not_written(self):
        item = {"id": "a", "proje": "ornekapp"}
        self.assertTrue(studyo.defter_yaz(self.durum, "a:uretim", item, "uretim", 0.5, False, NOW))
        self.assertFalse(studyo.defter_yaz(self.durum, "a:uretim", item, "uretim", 0.5, False, NOW))
        studyo.defter_yaz(self.durum, "a:uretim", item, "uretim", 1.25, False, NOW)  # cumulative, not added
        studyo.defter_yaz(self.durum, "a:plan:1", item, "plan", 0.03, False, NOW)
        studyo.defter_yaz(self.durum, "b:uretim", {"id": "b"}, "uretim", 9.0, True, NOW)  # a dry run counts 0
        studyo.defter_yaz(self.durum, "c:uretim", {"id": "c"}, "uretim", 4.0, False, datetime(2026, 10, 31, 23))
        self.assertEqual(len(studyo.defter(self.durum)), 5)
        self.assertEqual(studyo.harcanan(self.durum, "2026-11"), 1.28)
        self.assertEqual(studyo.harcanan(self.durum, item_id="a"), 1.28)
        self.assertEqual(studyo.harcanan(self.durum, "2026-10"), 4.0)
        path = os.path.join(self.durum, names.STATE_DIRS.STUDIO, "harcama.jsonl")
        with open(path, "ab") as f:
            f.write(b'{"torn": ')  # a torn ASCII line
        self.assertEqual(studyo.harcanan(self.durum, "2026-11"), 1.28)
        studyo.defter_yaz(self.durum, "a:uretim", item, "uretim", 1.4, False, NOW)
        self.assertEqual(studyo.harcanan(self.durum, "2026-11"), 1.43)
        with open(path, "ab") as f:
            f.write('{"anahtar": "ç'.encode()[:-1])  # a torn multibyte line
        self.assertEqual(studyo.harcanan(self.durum, "2026-11"), 1.43)
        studyo.defter_yaz(self.durum, "a:uretim", item, "uretim", 1.5, False, NOW)
        # each record after a torn line starts on its own line and is read
        self.assertEqual(studyo.harcanan(self.durum, item_id="a"), 1.53)

    def test_an_untrusted_ledger_fails_closed(self):
        path = os.path.join(self.durum, names.STATE_DIRS.STUDIO, "harcama.jsonl")
        os.makedirs(os.path.dirname(path))
        Path(self.durum, "elsewhere.jsonl").write_text("")
        os.symlink(os.path.join(self.durum, "elsewhere.jsonl"), path)
        with self.assertRaises(studyo.DefterHatasi):
            studyo.harcanan(self.durum)
        with self.assertRaises(studyo.Refused) as e:
            self.iste()
        self.assertIn("defteri okunamadı", str(e.exception))
        ok, reason, _ = studyo.sinir_kontrolu(self.cfg, self.durum, {"id": "x", "plan": {"tahmin_usd": 0.1}}, NOW)
        self.assertFalse(ok)
        self.assertTrue(studyo.sayfa(self.cfg, self.durum, NOW)["defter_hatasi"])
        os.unlink(path)
        Path(path).write_text("{}\n")
        os.chmod(path, 0)
        try:
            if os.access(path, os.R_OK):
                self.skipTest("running as a user who can read anything")
            with self.assertRaises(studyo.DefterHatasi):
                studyo.defter(self.durum)
        finally:
            os.chmod(path, 0o600)

    def test_the_muhasebe_line_is_separate(self):
        import muhasebe
        studyo.defter_yaz(self.durum, "a:uretim", {"id": "a"}, "uretim", 1.5, False, NOW)
        out = muhasebe.ozet(self.vault, [], now=NOW, tz="Europe/Istanbul", durum_dir=self.durum, cfg=self.cfg)
        self.assertEqual((out["studyo"]["bu_ay_usd"], out["studyo"]["aylik_usd"]), (1.5, 20.0))
        self.assertIn("gerçek para", out["studyo"]["etiket"])
        self.assertNotEqual(out["bu_ay"].get("usd"), 1.5)  # never in the Claude usage


class VideoRouteTest(unittest.TestCase):
    """GET /api/studyo and /api/studyo/video on a live test server (test_server.ServerTest's harness)."""

    def setUp(self):
        import test_server
        self.ts = test_server
        test_server.ServerTest.setUp(self)
        self.id = "20261125-100000-abcdef"
        folder = os.path.join(self.durum, "studyo", self.id)
        os.makedirs(folder)
        self.data = bytes(range(256)) * 8
        Path(folder, "video.mp4").write_bytes(self.data)
        Path(folder, "istek.json").write_text(json.dumps({"id": self.id, "proje": "blog", "durum": "hazir",
                                                          "video": True, "zaman": "2026-11-25T10:00:00"}))
        Path(self.durum, "studyo", "secret.mp4").write_bytes(b"secret")
        other = os.path.join(self.durum, "studyo", "20261125-100000-000000")
        os.makedirs(other)
        os.symlink(os.path.join(self.root, "secret.txt"), os.path.join(other, "video.mp4"))

    def tearDown(self):
        self.ts.ServerTest.tearDown(self)

    def get(self, path, headers=None):
        return self.ts.ServerTest.raw(self, "GET", path, {"Host": f"127.0.0.1:{self.port}", **(headers or {})})

    def test_the_whole_file_and_ranges(self):
        resp, body = self.get(f"/api/studyo/video?id={self.id}")
        self.assertEqual((resp.status, resp.getheader("Content-Type"), body), (200, "video/mp4", self.data))
        self.assertEqual(resp.getheader("Accept-Ranges"), "bytes")
        resp, body = self.get(f"/api/studyo/video?id={self.id}", {"Range": "bytes=10-19"})
        self.assertEqual((resp.status, body, resp.getheader("Content-Range")),
                         (206, self.data[10:20], f"bytes 10-19/{len(self.data)}"))
        resp, body = self.get(f"/api/studyo/video?id={self.id}", {"Range": "bytes=2040-"})
        self.assertEqual((resp.status, body), (206, self.data[2040:]))
        resp, body = self.get(f"/api/studyo/video?id={self.id}", {"Range": "bytes=-5"})
        self.assertEqual((resp.status, body), (206, self.data[-5:]))
        for bad in ("bytes=5000-", "bytes=9-3", "bytes=-0", "items=1-2", "bytes=1-2,4-5"):
            with self.subTest(bad=bad):
                resp, _ = self.get(f"/api/studyo/video?id={self.id}", {"Range": bad})
                self.assertEqual(resp.status, 416)
                self.assertEqual(resp.getheader("Content-Range"), f"bytes */{len(self.data)}")

    def test_no_traversal_and_no_link(self):
        for q in ("../secret", "..%2F..%2Fsecret.txt", "20261125-100000-ABCDEF", "", "20261125-100000-abcdef/../x",
                  f"{self.id}&id={self.id}"):
            with self.subTest(q=q):
                resp, body = self.get(f"/api/studyo/video?id={q}")
                self.assertEqual(resp.status, 400, body)
        resp, _ = self.get("/api/studyo/video?id=20261125-100000-000000")  # a link: never followed
        self.assertEqual(resp.status, 404)
        resp, _ = self.get("/api/studyo/video?id=20261125-100000-111111")
        self.assertEqual(resp.status, 404)

    def test_the_list_and_the_csp(self):
        resp, body = self.get("/api/studyo")
        self.assertEqual(resp.status, 200)
        data = json.loads(body)
        self.assertFalse(data["acik"])
        self.assertEqual(data["istekler"][0]["studyo"], self.id)
        resp, _ = self.get("/")
        self.assertIn("media-src 'self'", resp.getheader("Content-Security-Policy"))


class GuardTest(unittest.TestCase):
    def test_the_ceo_cannot_write_the_studio_records(self):
        import guard
        self.assertIn("studyo", guard.TRUSTED_DIRS)
        self.assertTrue(guard.TRUSTED_PATH.search("/x/" + "durum" + "/studyo/a/istek.json"))
        self.assertTrue(guard.TRUSTED_IN_SHELL.search("echo x > " + "durum" + "/studyo/harcama.jsonl"))
        self.assertFalse(guard.TRUSTED_IN_SHELL.search("python3 -I bin/studyo.py"))


def run_s(expr):
    """Evaluates `expr` with web/studyo.js imported as `s`; returns the JSON-decoded result."""
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "package.json").write_text('{"type": "module"}', encoding="utf-8")
        shutil.copyfile(WEB / "studyo.js", Path(tmp) / "studyo.js")
        webkopya.i18n_ekle(tmp)
        uri = json.dumps((Path(tmp) / "studyo.js").as_uri())
        code = f"import * as s from {uri};\nprocess.stdout.write(JSON.stringify({expr}));"
        proc = subprocess.run([NODE, "--input-type=module", "-e", code], capture_output=True, text=True, timeout=30,
                              cwd=tmp)
    if proc.returncode != 0:
        raise AssertionError(proc.stderr)
    return json.loads(proc.stdout)


@unittest.skipUnless(NODE, "node is not installed")
class WebTest(unittest.TestCase):
    def test_the_panel_view(self):
        out = run_s("""s.studyoOzeti({acik: true, video_usd: 2, aylik_usd: 20, ay_harcanan_usd: 5,
          istekler: [{studyo: '20261125-100000-abcdef', proje: 'ornekapp', tur: 'dilek', bicim: 'shorts',
            zaman: '2026-11-25T10:00:00', durum: 'hazir', baslik: 'B', tahmin_usd: 1.5, harcanan_usd: 1.32,
            video: true, sure_s: 35}, {studyo: 'x/../y', durum: 'onay-bekliyor', kart: 'k.md', video: true}, 5]})""")
        self.assertEqual(out["oran"], 25)
        self.assertIn("$5.00 / $20.00", out["ust"])
        a, b = out["istekler"]
        self.assertEqual((a["durum"], a["ton"], a["video"]), ("hazır", "ok", "/api/studyo/video?id=20261125-100000-abcdef"))
        self.assertIn("harcanan $1.32", a["para"])
        self.assertEqual((b["video"], b["kart"]), (None, "k.md"))

    def test_the_card_line(self):
        out = run_s("""[s.studyoKartSatiri({kind: 'studyo-senaryo', studyo: {tahmin_usd: 1.5, ay_harcanan_usd: 2,
          aylik_sinir_usd: 20}}), s.studyoKartSatiri({kind: 'studyo-senaryo', studyo: {tahmin_usd: 1, sahte: true}}),
          s.studyoKartSatiri({kind: 'akis-onay'})]""")
        self.assertIn("Gerçek para: tahmini ~$1.50 · bu ay $2.00 / $20.00 (bu video ile ~$3.50)", out[0])
        self.assertIn("para harcanmaz", out[1])
        self.assertEqual(out[2], "")

    def test_the_profile_form_round_trip(self):
        out = run_s("""(() => { const v = s.profilFormDegerleri(%s); return [v, s.profilGovdesi('ornekapp', v),
          s.profilGovdesi('w', {...v, turler: 'a | kare | x'}), s.profilGovdesi('w', {...v, dil: 'Türkçe'}),
          s.profilGovdesi('w', {...v, turler: ''}), s.profilGovdesi('w', {...v, turler: 'a | uzun | x | y'})]; })()"""
                    % json.dumps(PROFIL))
        v, ok, kare, dil, bos, boru = out
        self.assertEqual(v["turler"].splitlines()[0], "dilek-hikayesi | shorts | Bir dileğin kısa hikâyesi")
        # the format goes in its write form (names.FORMAT): the old 'uzun' of the form becomes 'long'
        turler = [{**t, "bicim": names.canon(names.FORMAT, t["bicim"])} for t in PROFIL["icerik_turleri"]]
        self.assertEqual(ok["govde"], {"islem": "studyo-profili", "proje": "ornekapp", "profil": {
            "icerik_turleri": turler, "dil": "tr", "youtube_kanali": PROFIL["youtube_kanali"],
            "ses": "voice_1", "stil": "sıcak renkler"}})
        self.assertEqual(ayarlar.studyo_profili_dogrula(ok["govde"]["profil"]), [])
        self.assertEqual((kare["alan"], dil["alan"], bos["alan"]), ("turler", "dil", "turler"))
        self.assertEqual(boru["govde"]["profil"]["icerik_turleri"][0]["aciklama"], "x | y")

    def test_the_page_is_wired(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        app = (WEB / "app.js").read_text(encoding="utf-8")
        self.assertIn('data-tab="studyo"', html)
        self.assertIn('id="overlay-studyo"', html)
        self.assertIn("'studyo'", app.split("const OVERLAYS")[1].split("\n")[0])
        self.assertIn("from './studyo.js'", app)


class EnglishNamesTest(Base):
    """Phase 1 of the English names: the request file, ofis.json, the state folder and the cards are read in every
    spelling (the English one fed here); the office still writes today's names."""

    def english_cfg(self):
        p = PROFIL
        self.cfg = names.canon_config({"ceo_session": "ofis-ceo", "vault_folder": self.vault,
                                       "office_scene": {"time_zone": "Europe/Istanbul"},
                                       "projects": self.cfg["projects"],
                                       "studio": {"enabled": True, "video_usd": 2, "monthly_usd": 20, "engine_folder": self.motor,
                                                  "timeout_s": 120, "java_bin": self.java},
                                       "studio_profiles": {"ornekapp": {
                                           "youtube_channel": p["youtube_kanali"], "language": p["dil"], "voice": p["ses"],
                                           "style": p["stil"], "content_types": [
                                               {"name": t["ad"], "description": t["aciklama"],
                                                "format": names.spellings(names.FORMAT, t["bicim"])[-1]}  # English: long
                                               for t in p["icerik_turleri"]]}}})

    def test_an_english_request_file_and_config(self):
        self.english_cfg()
        self.assertIsNotNone(studyo.ayar(self.cfg))
        a = studyo.iste(self.cfg, self.durum, {"project": "ornekapp", "kind": "rehber", "topic": "Kayıp kedi",
                                               "format": "long", "note": "kısa", "selftest": True}, now=NOW)
        self.assertEqual((a["bicim"], a["sahte"]), (names.FORMAT.LONG, True))
        # the same request in Turkish fields is the same open request
        b = self.iste(tur="rehber", konu="Kayıp kedi", bicim="uzun")
        self.assertEqual((b["studyo"], b[names.OUTPUT_KEYS.REPEAT]), (a["studyo"], True))
        with self.assertRaises(studyo.Refused) as e:
            studyo.iste(self.cfg, self.durum, {"project": "ornekapp", "kind": "rehber", "topic": "x",
                                               "format": "medium"}, now=NOW)
        self.assertIn(names.BRIEF_KEYS.FORMAT, str(e.exception))
        # the plan and the card: the engine still gets its own spelling, the card is written in the write form
        self.isci.kontrol()
        it = self.item(a["studyo"])
        self.assertEqual(it["durum"], S.AWAITING_APPROVAL, it)
        self.assertEqual(self.requests()[0]["bicim"], "uzun")
        meta = self.kart_meta(it["kart"])
        self.assertEqual((meta[names.FM_KEYS.KIND], meta[names.FM_KEYS.STATUS]),
                         (names.KIND.STUDIO_SCRIPT, names.CARD_STATUS.PENDING))
        self.assertEqual(studyo.sayfa(self.cfg, self.durum, now=NOW)["profilli_projeler"], ["ornekapp"])
        self.assertEqual(studyo.kapali_nedeni(self.cfg), "")
        self.assertTrue(studyo.kapali_nedeni({"studio": {"enabled": False}}).startswith("Stüdyo kapalı"))

    def test_the_engine_keeps_its_own_format_spelling(self):
        for value in ("uzun", "long", None, "shorts"):
            with self.subTest(value=value):
                self.assertEqual(studyo.motor_bicimi(value), "shorts" if value in (None, "shorts") else "uzun")
        with names.write_mode("en"):
            self.assertEqual(studyo.motor_bicimi("long"), "uzun")
            self.assertEqual(names.canon(names.FORMAT, "uzun"), "long")

    def test_an_old_state_folder_and_card_folder(self):
        os.makedirs(os.path.join(self.durum, "studyo"))
        item_id = self.iste()["studyo"]
        self.assertTrue(os.path.isfile(os.path.join(self.durum, "studyo", item_id, studyo.KAYIT)))
        self.assertFalse(os.path.exists(os.path.join(self.durum, names.STATE_DIRS.STUDIO)))
        self.assertEqual([x["id"] for x in studyo.liste(self.durum)], [item_id])
        self.isci.kontrol()
        it = self.item(item_id)
        # a card in the old folder with the old keys (written before stage 2): the stop finds and closes it there
        src = os.path.join(self.vault, names.VAULT_DIRS.DECISIONS, it["kart"])
        os.makedirs(os.path.join(self.vault, "Kararlar"))
        dst = os.path.join(self.vault, "Kararlar", it["kart"])
        text = Path(src).read_text(encoding="utf-8").replace(
            f"\n{names.FM_KEYS.STATUS}: {names.CARD_STATUS.PENDING}\n", "\ndurum: bekliyor\n")
        self.assertIn("\ndurum: bekliyor\n", text)
        Path(dst).write_text(text, encoding="utf-8")
        os.unlink(src)
        self.assertFalse(studyo._kart_yaz(self.vault, it["kart"], "x"))  # never written twice in another spelling
        self.assertFalse(os.path.exists(src))
        out = studyo.iptal(self.cfg, self.durum, item_id, now=NOW)
        self.assertTrue(out["kart_kapandi"])
        with open(dst, encoding="utf-8") as f:
            meta = jobs.parse(f.read())[1]
        self.assertEqual(meta[names.FM_KEYS.STATUS], names.STATUS.CANCELLED)

    def test_an_answer_reads_the_english_card_key(self):
        self.fake_ayar(estimate=1.0)
        item_id = self.iste()["studyo"]
        self.isci.kontrol()
        it = self.item(item_id)
        out = studyo.answer(self.cfg, self.durum, it["kart"], {"studio": item_id}, "Onaylıyorum", NOW, True)
        self.assertEqual((out[names.OUTPUT_KEYS.STATUS], out[names.OUTPUT_KEYS.APPROVED]), (S.PRODUCING, True))


if __name__ == "__main__":
    unittest.main()
