"""The notes the server writes into the Obsidian folder follow the office's language (office.json `language`, bin/dil.py
kod): English in an English office, byte for byte the same in a Turkish one, and every reader of a note accepts both.

texts(kod) builds each note text this test pins with fixed inputs. Under "tr" its sha256 must equal PINNED, which was
taken by running the same builders against the code before the notes followed the language (a builder calls a writer
with only the keyword arguments it accepts, so the same builders ran there): a Turkish note changes only on purpose,
and then its pin is taken again in the same commit (paralel: the shared contract and the files outside the lists;
sorumlu: a session asks before a commit, a push is refused). Under
"en" no line may hold a Turkish-only letter outside the quoted project text ("> " lines) and the given names. The
round-trip tests parse the English and the Turkish version of a note to the same result."""
import hashlib
import inspect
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
import akis  # noqa: E402
import arge  # noqa: E402
import budget  # noqa: E402
import danisman  # noqa: E402
import denetci  # noqa: E402
import gunsonu  # noqa: E402
import hafiza  # noqa: E402
import hafiza_saglik  # noqa: E402
import jobs  # noqa: E402
import karne  # noqa: E402
import kontrol  # noqa: E402
import model_secimi  # noqa: E402
import mudur  # noqa: E402
import names  # noqa: E402
import ofis  # noqa: E402
import ozet  # noqa: E402
import paralel  # noqa: E402
import rapor  # noqa: E402
import risk  # noqa: E402
import state  # noqa: E402
import studyo  # noqa: E402
import talimat_denetimi  # noqa: E402
import task_detail  # noqa: E402
import sorumlu  # noqa: E402
import uzmanlik  # noqa: E402
import zamanla  # noqa: E402
import duyuru  # noqa: E402
import yakala  # noqa: E402

TR_HARF = re.compile(r"[çğıöşüÇĞİÖŞÜ]")
NOW = datetime(2026, 12, 17, 9, 30, 0)


def _c(fn, *args, **kw):
    """fn(*args, **kw) with only the keyword arguments fn accepts (the pins were taken against the older signatures)."""
    params = inspect.signature(fn).parameters
    if not any(p.kind == p.VAR_KEYWORD for p in params.values()):
        kw = {k: v for k, v in kw.items() if k in params}
    return fn(*args, **kw)


def _cfg(kod):
    return {names.CONFIG.LANGUAGE: kod, names.CONFIG.OWNER_NAME: "Selin"}


def _job_note(kod):
    with tempfile.TemporaryDirectory() as tmp:
        os.environ[jobs.LOCK_ENV] = os.path.join(tmp, "jobs.lock")
        try:
            job = _c(jobs.create, tmp, "blog", "Giriş hatası", now=NOW, brief={"hedef": "Giriş çalışsın."},
                     cfg=_cfg(kod))
            with open(job.path, encoding="utf-8") as f:
                return f.read()
        finally:
            os.environ.pop(jobs.LOCK_ENV, None)


def _usage(cost, calls):
    return budget.Usage(cost, calls, 0, "s", ("s",), 1000, 0, 0, *([None] * (len(budget.Usage._fields) - 8)))


MEASURE = {"is_sayisi": 6, "ilk_tur_olculen": 5, "ilk_tur_gecen": 5, "yeniden_is": 0, "yukseltme": 0,
           "dogrulanmis_is_basina_usd": 0.27, "dogrulanmis_is_basina_token": 182000,
           "isler": ["2026-12-01-100000-blog", "2026-12-02-100000-blog"]}
PILOT = {"pilot_is": 3, "yukari_ilk_tur": 0.6, "asagi_ilk_tur": 0.9, "asagi_yeniden_is": 0.1, "yukari_yukseltme": 0.3,
         "min_is": 5}
ROUND = {  # the last code review round of a workflow (bin/akis.py _last_round): proof, quiz and security
    "kanit": {"durum": "tamam", "kaynak": "hakem", "model": "sonnet", "kanitladi": ["login returns 200"],
              "kanitlamadi": ["the mobile client was not tried"]},
    "sinav": [{"soru": "Which file holds the token check?", "cevap": "src/auth.py"}],
    "guvenlik": {"durum": "karar", "karar": "APPROVE", "usd": 0.12, "acik": [], "onceden": ["old weak hash"],
                 "reddedilen": [], "minorler": []},
    "derin": True,
}
ROLLBACK = {"taban": "3f2a9c1d2e4b", "top": "/tmp/blog", "before": None, "commits": [], "commits_cut": False,
            "changed": [("M", "src/auth.py"), ("A", "src/new.py")], "uncommitted": [("M", "src/auth.py")],
            "untracked": ["notes.txt"]}
SPLIT = {"proje": "yok-boyle-proje", "baslik": "Export", "grup": "paralel-1", "kontrol": "pytest -q", "butce_parca": 4,
         "plan_isi": "2026-12-17-093000-yok-boyle-proje.md", "sira_nedenleri": [],
         "parcalar": [{"kod": "H1", "baslik": "CSV", "hedef": "CSV export.", "kontrol": "pytest -q t1.py",
                       "dosyalar": ["a.py"], "sonra": [], "hat": "1"},
                      {"kod": "H2", "baslik": "PDF", "hedef": "PDF export.", "kontrol": "pytest -q t2.py",
                       "dosyalar": ["b.py"], "sonra": ["H1"], "hat": "1"}],
         "hatlar": [{"ad": "1", "parcalar": ["H1", "H2"], "klasor": "/tmp/w/h1", "dal": "office/parallel/p/h1"}],
         "taban": "3f2a9c1d2e4b",
         "birlestirme": {"birlesen": ["1"], "cakismalar": [], "dal": "office/parallel/p/birlesik-1",
                         "klasor": "/tmp/w/b1", "kontrol": {"cikis": 0, "sure_sn": 3, "cikti": "2 passed"},
                         "diff_stat": " a.py | 2 +-"}}


def cards(kod, tmp):
    """{name: text} of the decision cards, in language kod; tmp = an empty folder (state and vault)."""
    cfg = dict(_cfg(kod), **{names.CONFIG.VAULT_FOLDER: os.path.join(tmp, "vault"), names.CONFIG.PROJECTS: {}})
    up = dict(MEASURE, ilk_tur_gecen=2)
    found = _c(model_secimi.verdict, up, "sonnet", PILOT, cfg=cfg)
    m_state = {"proje": "blog", "katman": "kod", "yon": found[0], "mevcut_model": "sonnet", "onerilen_model": found[1],
               "onerilen_effort": "high", "kanit": up, "neden": found[2], "kimlik": "pilot-1",
               "oneri_notu": "2026-12-17-blog-model-onerisi.md", "sonuc": MEASURE, "basari": True,
               "pilot_isler": ["2026-12-10-100000-blog.md"]}
    a_arm = dict(MEASURE, yeniden_is_turu=0)
    b_arm = dict(MEASURE, yeniden_is_turu=1, ilk_tur_gecen=4,
                 danisman={"bilinen": True, "cagri": 3, "bilinmeyen": 1, "hic_cagrilmayan": 1,
                           "hata": {"unavailable": 1}, "iterasyon": 0})
    ok, why = _c(danisman.success, a_arm, b_arm, cfg=cfg)
    d_state = {"katman": "kod", "model": "fable", "is_sayisi": 6, "kimlik": "danisman-kod-1", "neden": why,
               "basari": ok, "sonuc": {"A": a_arm, "B": b_arm}, "oneri_notu": "2026-12-17-ofis-danisman-onerisi.md"}
    item = {"proje": "blog", "tur": "tanitim", "bicim": "shorts", "konu": "Yeni giriş", "id": "s-20261217-abcdef",
            "plan_turu": 2, "sahte": False,
            "plan": {"baslik": "Login", "kanca": "Why?", "senaryo": "Line one.", "sahneler": [{"sira": 1, "metin": "A"}],
                     "sahne_sayisi": 1, "bicim": "shorts", "genislik": 1080, "yukseklik": 1920, "dil": "en",
                     "hedef_sure_s": 30, "tahmin": {"images": 0.4, "tts": 0.1, "music": 0.05, "llm": 0.01},
                     "tahmin_usd": 0.56}}
    audit = {"is": "2026-12-17-093000-arge.md", "not_adi": "PromptAudit-2026-12-17",
             "rapor": {"oneriler": [{"tur": "proje", "proje": "blog", "dosya": "CLAUDE.md", "ozet": "Shorter."},
                                    {"tur": "ofis", "dosya": "roles/x.md", "ozet": "Clearer."},
                                    {"tur": "bilinmeyen", "yol": "/etc/x", "ozet": ""}]}}
    durum = os.path.join(tmp, "state")
    os.makedirs(durum, exist_ok=True)
    return {
        "model_secimi.proposal_card": _c(model_secimi.proposal_card, m_state, NOW, PILOT, cfg=cfg),
        "model_secimi.result_card": _c(model_secimi.result_card, m_state, NOW, PILOT, cfg=cfg),
        "model_secimi.result_card.failed": _c(model_secimi.result_card, dict(m_state, basari=False, yon="asagi"), NOW,
                                              PILOT, cfg=cfg),
        "danisman.proposal_card": danisman.proposal_card(cfg, os.path.join(tmp, "vault"), d_state, NOW),
        "danisman.result_card": _c(danisman.result_card, d_state, NOW, cfg=cfg),
        "danisman.result_card.success": _c(danisman.result_card, dict(d_state, basari=True), NOW, cfg=cfg),
        "paralel.split_card": paralel.split_card(cfg, durum, SPLIT, NOW),
        "paralel.merge_card": paralel.merge_card(cfg, durum, SPLIT, NOW),
        "studyo.kart_metni": studyo.kart_metni(cfg, durum, item, NOW),
        "arge.kart_metni": _c(arge.kart_metni, {"model": "free/model-x", "lisans": "MIT", "neden": ""}, "2026-12-17",
                              "2026-12-17-093000-arge.md", NOW, cfg=cfg),
        "talimat_denetimi.kart_metni": _c(talimat_denetimi.kart_metni, audit, NOW, cfg=cfg),
        "akis.proof": _c(akis._proof_section, ROUND, names.RISK.HIGH, cfg=cfg),
        "akis.proof.none": _c(akis._proof_section, {}, names.RISK.NORMAL, cfg=cfg),
        "akis.quiz": _c(akis._quiz_section, ROUND, cfg=cfg),
        "akis.security": _c(akis._security_section, ROUND, names.RISK.HIGH, cfg=cfg)[0],
        "akis.risk_line": _c(akis._risk_line, names.RISK.HIGH, ["kimlik doğrulama / oturum / yetki: `src/auth.py`"],
                             ROUND, cfg=cfg),
        "akis.risk_line.low": _c(akis._risk_line, names.RISK.LOW,
                                 ["yalnız belge ve test dosyaları, 2 dosya, 10 satır"], {}, cfg=cfg),
        "akis.rollback": _c(akis.rollback_text, ROLLBACK, cfg=cfg),
    }


def _report_summary(parallel=False):
    C = names.CORRECTION

    def job(name, status, body=""):
        return jobs.Job(name, jobs.DONE, "", names.canon_meta({"proje": "blog", "durum": status, "baslik": "Giriş"}),
                        body)
    stuck = job("2026-12-17-2-blog.md", "tikandi", f"## {names.HEADINGS.RESULT}\n\n> the test keeps failing\n")
    row = {"tier": f"{names.TIER.CODE} / Kıdemli (opus)", "tries": 1, "devam": 0, "escalation": "—", "minutes": 30, "moved": "",
           "step": "kod", "codex": False, "tokens": 182000}
    rows = [dict(row, job=job("2026-12-17-1-blog.md", "bitti"), status=names.STATUS.DONE, first=names.YESNO.YES,
                 cost=1.0),
            dict(row, job=stuck, status=names.STATUS.STUCK, first=names.YESNO.NO, cost=0.5, tries=2, devam=1,
                 minutes=150),
            dict(row, job=job("2026-12-17-3-blog.md", "bitti"), status=names.STATUS.DONE, first=names.CHECK_RESULT.NONE, cost=None,
                 step="kod-inceleme", tier=f"{names.TIER.REVIEW} / Dış denetçi (codex)", tokens=None, minutes=None),
            dict(row, job=job("2026-12-17-4-blog.md", "bitti"), status=names.STATUS.DONE, first=names.CHECK_RESULT.NONE, cost=0.1,
                 trial=True, tier=f"{names.TIER.CODE} / Dış kodlayıcı (opencode/x)", external=True)]
    rework = dict.fromkeys(karne.REWORK_KINDS, 0)
    rework[C.CHECK_FAILED] = 1
    events = [{"tarih": "2026-12-17 09:00", "is": "2026-12-17-2-blog", "tur": C.CHECK_FAILED, "alinti": "“exit 1”"},
              {"tarih": "2026-12-17 09:10", "is": "2026-12-17-1-blog", "tur": C.NOT_APPROVAL, "alinti": "“later”"}]
    flow = {"durum": "done", "sablon": "develop", "plan_turu": 1, "inceleme_turu": 2,
            "adimlar": [{"tur": "kod-inceleme", "isler": ["2026-12-17-3-blog.md"]}],
            "kararlar": {"2026-12-17-3-blog.md": {"karar": akis.OUTCOME_APPROVE, "bulgular": ["MINOR: naming"]}},
            "deniz_kararlari": [{"zaman": "2026-12-17 09:20", "karar": "devam"}]}
    par = {"durum": "done", "parcalar": [{}, {}], "hatlar": [{}], "bolme_karti": "2026-12-17-blog-paralel-bolme.md",
           "birlestirme": {"dal": "office/parallel/p/birlesik-1", "kontrol": {"cikis": 1}, "cakismalar": []}}
    return {"group": "g", "projects": ["blog"], "correction_notes": ["blog"], "rows": rows, "events": events,
            "total": 1.6, "unknown": True, "verified": 1, "per_verified": 1.6, "first": [names.YESNO.YES, names.YESNO.NO],
            "rework": rework, "statuses": {names.STATUS.DONE: 3, names.STATUS.STUCK: 1},
            "start": datetime(2026, 12, 17, 8), "end": datetime(2026, 12, 17, 10, 40),
            "state": None if parallel else flow, "paralel": par if parallel else None, "tokens": 364000,
            "tokens_missing": 1, "tokens_per_verified": 364000, "trial_count": 1, "trial_total": 0.1, "dis_jobs": 1,
            "dis_tokens": 5000}


def _morning():
    done = {"note": "2026-12-16-1-blog.md", "title": "Giriş", "status": names.STATUS.DONE, "_kayit": True,
            "kontrol_sonuc": names.CHECK_RESULT.PASSED, "kontrol_deneme": 2, "spent": 0.41, "tokens": 182000}
    stuck = {"note": "2026-12-16-2-blog.md", "title": "Liste", "status": names.STATUS.STUCK, "_kayit": False,
             "finished": "2026-12-16T18:30:00"}
    queued = {"note": "2026-12-17-1-blog.md", "title": "Menu", "project": "blog", "held": True, "blocked": True}
    return {"biten": [done, stuck], "kararlar": [{"note": "2026-12-16-blog-soru.md", "title": "Hangisi?",
                                                  "project": "blog"}],
            "mudur": [{"note": "2026-12-16-blog-soru2.md", "unvan": "Tech Lead", "proje": "blog", "degisti": True}],
            "mudur_deniz": [{"note": "2026-12-16-blog-soru3.md", "neden": "x", "proje": "blog", "acik": True}],
            "gun_sonu": {"not": "EndOfDay-2026-12-16", "kotu": 2, "is": "2026-12-16-3-arge.md"},
            "saglik": {"sorun": 3, "not": "Health-2026-12-17"}, "limitler": "Claude kullanım sınırı: x",
            "limitler_en": "Claude usage limit: x", "takilan": [stuck], "sirada": [queued],
            "zamanlanmis": [{"ad": "arge", "proje": "arge", "sonraki": "2026-12-17 09:00"}],
            "projeler": [("blog", "1 · 0 · 1")],
            "harcama": {"usd": 0.41, "token": 182000, "is_sayisi": 1}, "oneriler": ["Docker kapat"],
            "domain": ["blog: a.com — down"]}


def _end_of_day(report=None, job="2026-12-17-5-arge.md"):
    row = {"is": "2026-12-17-1-blog.md", "proje": "blog", "baslik": "Giriş", "durum": names.STATUS.DONE,
           "kim": "Senior Backend (opus)", "deneme": False, "kontrol_sonuc": names.CHECK_RESULT.PASSED,
           "kontrol_deneme": 1, "ilk_tur": names.YESNO.YES, "duzeltme": {}, "durdurma": "", "usd": 0.41,
           "token": 182000}
    rows = [row, dict(row, **{"is": "2026-12-17-2-blog.md", "durum": names.STATUS.STUCK, "kontrol_deneme": 2,
                              "kontrol_sonuc": names.CHECK_RESULT.FAILED, "ilk_tur": names.YESNO.NO,
                              "duzeltme": {names.CORRECTION.CHECK_FAILED: 2}, "durdurma": names.STOP_REASON.BUDGET}),
            dict(row, **{"is": "2026-12-17-3-blog.md", "kontrol_deneme": 3, "ilk_tur": names.YESNO.NO}),
            dict(row, **{"is": "2026-12-17-4-blog.md", "kontrol_deneme": 0, "kontrol_sonuc": "", "usd": None})]
    sayilar = {"bitti": 3, "tikandi": 1, "basarisiz": 0, "iptal": 0, "acik": 2, "kontrol_ilk": 1, "kontrol": 3,
               "kontrol_iki_kez": 1, "devam": 1, "inceleme_duzelt": 0, "yukseltme": 1, "butce": 1, "cagri": 0,
               "kota_devam": 0, "kota_yedek": 1, "usd": 0.82, "token": 364000, "harcama_is": 2, "deneme": 1}
    denetci = {"tur": 2, "ciddi": 3, "gecerli": 2, "reddedilen": 1, "hakem_gecersiz": 0,
               "denetciler": [{"ad": "codex", "ciddi": 3, "gecerli": 2, "reddedilen": 1}]}
    mud = {"cevap": 1, "degisti": 1, "denize": 1,
           "liste": [{"note": "2026-12-17-blog-soru.md", "unvan": "Tech Lead", "proje": "blog", "degisti": True},
                     {"note": "2026-12-17-blog-soru2.md", "unvan": "Tech Lead", "proje": "blog", "deniz": True}]}
    kotu = [{"is": "2026-12-17-2-blog.md", "proje": "blog", "baslik": "Giriş", "tur": names.STOP_REASON.BUDGET},
            {"is": "2026-12-17-2-blog.md", "proje": "blog", "baslik": "Giriş", "tur": "kontrol-iki-kez"},
            {"is": "2026-12-17-6-blog.md", "proje": "blog", "baslik": "Giriş", "tur": names.STATUS.FAILED,
             "neden": "trust"},
            {"karar": "2026-12-17-blog-soru.md", "baslik": "Hangisi?", "tur": "mudur-degisti"},
            {"baslik": "OSError", "tur": "sunucu-hatasi", "sayi": 2}]
    hatalar = [{"tur": "hata", "ileti": "OSError: x", "sayi": 2, "son": "2026-12-17 20:01"}]
    return {"gun": "2026-12-17", "bas": "2026-12-16 20:00:00", "son": "2026-12-17 20:00:00", "butce": 0.5,
            "atlananlar": ["2026-12-15"], "limitler": "Claude kullanım sınırı: x", "limitler_en": "Claude usage limit: x",
            "olcum": {"isler": rows, "sayilar": sayilar, "denetci": denetci, "mudur": mud, "hatalar": hatalar,
                      "kotu": kotu},
            "is": job, "rapor": report or {}, "kaynaklar": ["Office/Reports/g.md"]}


def summaries(kod, tmp):
    cfg = _cfg(kod)
    done = {"durum": names.STATUS.DONE, "metin": "line one\n\nline two", "eksik_bolumler": ["Kod"],
            "oneriler": [{"tur": "kod", "proje": "blog", "bilinen": True, "metin": "fix x"},
                         {"tur": "claude-md", "proje": "ofis", "gelistirici": True, "metin": "add y"},
                         {"tur": "review-md", "proje": "zzz", "metin": "add z"}]}
    eod = {"gunsonu.metin": _c(gunsonu.metin, _end_of_day(done), cfg=cfg),
           "gunsonu.metin.waiting": _c(gunsonu.metin, _end_of_day(), cfg=cfg),
           "gunsonu.metin.no_report": _c(gunsonu.metin, _end_of_day({"durum": "raporsuz kapandı"}), cfg=cfg),
           "gunsonu.metin.add_failed": _c(gunsonu.metin, dict(_end_of_day(job=""), is_hatasi="full"), cfg=cfg),
           "gunsonu.gelistirici_metni": _c(gunsonu.gelistirici_metni, _end_of_day(done), cfg=cfg),
           "gunsonu.gelistirici_metni.waiting": _c(gunsonu.gelistirici_metni, _end_of_day(), cfg=cfg)}
    quiet = _end_of_day(job="")
    quiet["olcum"] = dict(quiet["olcum"], kotu=[], hatalar=[], isler=[], mudur={"cevap": 0, "degisti": 0, "denize": 0,
                                                                                "liste": []},
                          denetci={"tur": 0, "ciddi": 0, "gecerli": 0, "reddedilen": 0, "hakem_gecersiz": 0,
                                   "denetciler": []},
                          sayilar=dict(quiet["olcum"]["sayilar"], kontrol=0, harcama_is=0))
    eod["gunsonu.metin.quiet"] = _c(gunsonu.metin, quiet, cfg=cfg)
    eod["gunsonu.gelistirici_metni.quiet"] = _c(gunsonu.gelistirici_metni, quiet, cfg=cfg)
    return {**eod, **_morning_texts(cfg)}


def _morning_texts(cfg):
    empty = {k: [] for k in ("biten", "kararlar", "takilan", "sirada", "zamanlanmis", "projeler", "oneriler",
                             "domain")}
    return {"ozet.metin": _c(ozet.metin, "2026-12-17", _morning(), cfg=cfg),
            "ozet.metin.empty": _c(ozet.metin, "2026-12-17", dict(empty, harcama={}), cfg=cfg),
            "ozet.metin.skipped": _c(ozet.metin, "2026-12-17", dict(empty, harcama={}, gun_sonu={"atlandi": True}),
                                     cfg=cfg)}


def research(kod, tmp):
    cfg = _cfg(kod)
    rep = {"is": "2026-12-17-1-arge.md", "baslik": "Daily scan", "metin": "## Findings\n- x",
           "oneriler": [{"model": "m1", "lisans": "MIT", "kart": "2026-12-17-arge-denetci.md"},
                        {"model": "m2", "lisans": ""},
                        {"model": "m3", "lisans": "MIT", "sebep": _c(arge.dil.t, "bir raporda en çok {n} kart açılır",
                                                                       cfg, n=2)}]}
    diff = {"onceki_gun": "2026-12-16", "modeller": {"sayi": 4, "yeni": ["a"], "kalkan": ["b"],
                                                     "ad_degisen": [["c", "d"]]},
            "surumler": [{"arac": "claude", "onceki": "1", "simdi": "2"}]}
    same = {"onceki_gun": "2026-12-16", "modeller": {"sayi": 4}, "araclar": {"claude": "2"}}
    url = {"id": "abcd1234", "tur": "url", "host": "example.com", "url": "https://example.com/x",
           "zaman": "2026-12-17T09:30:00", "gun": "2026-12-17", "not": "look", "kaynak": "ceo",
           "is": "2026-12-17-2-arge.md", "rapor": {"durum": "bitti", "metin": "## Ne\nx", "oneri": "fikir al",
                                                    "eksik_bolumler": ["Risk"]}}
    dosya = {"id": "efgh5678", "tur": "dosya", "dosya_adi": "notes.pdf", "dosya_turu": "pdf", "boyut": 2048,
             "dosya": "notes.pdf", "zaman": "", "gun": "2026-12-17", "kaynak": "sayfa",
             "rapor": {"durum": "raporsuz kapandı"}}
    return {"arge._not_metni": _c(arge._not_metni, "2026-12-17", [rep], diff, cfg=cfg),
            "arge.fark_metni.same": _c(arge.fark_metni, same, cfg=cfg),
            "arge.fark_metni.first": _c(arge.fark_metni, {"modeller": {"durum": "ilk", "sayi": 3}}, cfg=cfg),
            "arge.fark_metni.unknown": _c(arge.fark_metni, {"modeller": {"durum": arge.BILINMIYOR}}, cfg=cfg),
            "arge.fark_metni.none": _c(arge.fark_metni, None, cfg=cfg),
            "yakala.metin.url": _c(yakala.metin, url, cfg=cfg),
            "yakala.metin.url.unclear": _c(yakala.metin, dict(url, rapor={"durum": "bitti", "metin": ""}), cfg=cfg),
            "yakala.metin.file": _c(yakala.metin, dosya, cfg=cfg),
            "talimat_denetimi.metin": _c(talimat_denetimi.metin, AUDIT, cfg=cfg),
            "talimat_denetimi.metin.manual": _c(talimat_denetimi.metin, dict(AUDIT, fark=[], neden="elle",
                                                                            rapor={"durum": "iptal"}), cfg=cfg)}


# a prompt audit after a mapping change (bin/talimat_denetimi.py: fark lines as stored, plain Turkish)
AUDIT = {"gun": "2026-12-17", "is": "2026-12-17-093000-arge.md", "kart": "2026-12-17-office-talimat-denetimi-x.md",
         "fark": ["code: opus → fable", "code danışman: yok → fable", "blog · general: genel eşleme → sonnet"],
         "eslem": {"katmanlar": {"code": {"model": "fable", "danisman": "fable"}, "general": {"model": "sonnet"}},
                   "projeler": {"blog": {"general": "sonnet"}}},
         "rapor": {"durum": "bitti", "metin": "## Findings\n- shorter", "eksik_bolumler": [],
                   "oneriler": [{"tur": "proje", "proje": "blog", "dosya": "CLAUDE.md", "ozet": "Shorter."}]}}


def _announcement(kod, tmp, rec):
    cfg = _cfg(kod)
    tmp = os.path.join(tmp, "Office")  # the note links the vault folder's README by its name
    path = os.path.join(tmp, duyuru.VAULT_FOLDER, rec["not"])
    if os.path.exists(path):
        os.unlink(path)
    if "cfg" in inspect.signature(duyuru.write_note).parameters:
        duyuru.write_note(tmp, rec, None, cfg)
    else:
        duyuru.write_note(tmp, rec)
    with open(path, encoding="utf-8") as f:
        return f.read()


def _health(kod, tmp):
    cfg = _cfg(kod)
    office = os.path.join(tmp, "Office")
    notes = {(names.VAULT_DIRS.DECISIONS, "2026-11-01-blog-soru.md"):
             "---\nproject: blog\nstatus: pending\nasked: 2026-11-01\n---\n\n## Question\nx [[gone-note]]\n"
             "## Answer (Selin)\na\n## Answer (Selin)\nb\n",
             (names.VAULT_DIRS.DECISIONS, "2026-11-02-blog-soru.md"): "---\nproject: blog\nstatus: odd\nasked: x\n---\n",
             (names.VAULT_DIRS.REPORTS, "g.md"): "", (names.VAULT_DIRS.REPORTS, "h.md"): "---\nproject: blog\n"}
    for (folder, name), text in notes.items():
        os.makedirs(os.path.join(office, folder), exist_ok=True)
        with open(os.path.join(office, folder, name), "w", encoding="utf-8") as f:
            f.write(text)
    problems, count = _c(hafiza_saglik.tara, office, datetime(2026, 12, 17, 9, 0), 30, cfg=cfg)
    return {"hafiza_saglik.metin": _c(hafiza_saglik.metin, "2026-12-17", problems, count, 30, 2, cfg=cfg),
            "hafiza_saglik.metin.clean": _c(hafiza_saglik.metin, "2026-12-17", [], 0, 30, cfg=cfg)}


def rest(kod, tmp):
    cfg = _cfg(kod)
    B = names.BRIEF_KEYS
    sched = {B.NAME: "arge-gunluk", B.PROJECT: "arge", B.TITLE: "Daily scan", B.TIME: "09:00",
             B.DAYS: list(zamanla.DAYS), B.TIER: names.TIER.GENERAL, B.CHECK: "test -s r.md", "butce_usd": 2,
             "baslangic": "2026-12-01T00:00:00", "olusturuldu": "2026-12-01T10:00:00",
             "durum": names.SCHEDULE_STATUS.ACTIVE, "brief": {B.GOAL: "Scan."},
             "kosular": [{"slot": "2026-12-16T09:00", "is": "2026-12-16-090000-arge.md", "sonuc": names.STATUS.DONE},
                         {"slot": "2026-12-17T09:00", "is": "2026-12-17-090000-arge.md", "sonuc": ""}],
             "atlananlar": [{"slot": "2026-12-15T09:00", "neden": zamanla.SKIP_MISSED if hasattr(zamanla, "SKIP_MISSED")
                             else "kaçırıldı (bilgisayar ya da sunucu kapalıydı; 24 saatten eski koşu yapılmaz)"},
                            {"slot": "2026-12-14T09:00", "neden": "önceki koşu sürüyor ([[2026-12-13-090000-arge]])"}]}
    paused = dict(sched, **{B.DAYS: [names.DAYS.MON, names.DAYS.FRI], "durum": names.SCHEDULE_STATUS.PAUSED,
                            "durdurma_nedeni": "art arda 2 koşu başarısız oldu", B.CHECK: "", "kosular": [],
                            "atlananlar": [], "butce_usd": None})
    ann = {"id": "a1b2c3d4", "not": "Duyuru-2026-12-17-0930.md", "metin": "Freeze deploys.",
           "olusturuldu": "2026-12-17T09:30:00", "bitis": "2026-12-17T23:59:59", "sure": "today", "kaynak": "sayfa",
           "bildirildi": "2026-12-17T09:31:00",
           "teslim": {"office-blog": {"is": "2026-12-17-1-blog.md", "durum": "iletildi", "zaman": "2026-12-17T09:30:10"},
                      "office-x": {"is": "2026-12-17-2-x.md", "durum": "iletilemedi",
                                   # stored in the office's language when it is recorded (duyuru.create)
                                   "neden": "could not be queued (OSError)" if kod == "en"
                                   else "kuyruğa yazılamadı (OSError)"},
                      "office-y": {"is": "2026-12-17-3-y.md", "durum": "bekliyor"}}}
    return {"zamanla.note_text": _c(zamanla.note_text, sched, NOW, cfg=cfg),
            "zamanla.note_text.paused": _c(zamanla.note_text, paused, NOW, cfg=cfg),
            "duyuru.write_note": _announcement(kod, tmp, ann),
            "duyuru.write_note.nobody": _announcement(kod, tmp, dict(ann, teslim={}, bitis="", bildirildi="")),
            **_with_tmp(_health, kod), **_project_notes(cfg), **_staff_notes(cfg, tmp)}


def _staff_notes(cfg, tmp):
    lesson = {"dogrulanmis": True, "tarih": "2026-12-16", "proje": "blog", "is": "2026-12-16-1-blog", "kaynak": "rapor",
              "metin": "Run the migrations first.", "sayi": 2}
    entries = [lesson, dict(lesson, dogrulanmis=False, kaynak="inceleme", metin="Check the cache.", sayi=1)]
    tasks = [{"note": "2026-12-17-1-blog.md", "project": "blog", "title": "Login", "uzmanlik": "backend",
              "status": names.STATUS.RUNNING, "model": "claude-opus-4"},
             {"note": "2026-12-16-1-blog.md", "project": "blog", "title": "List", "uzmanlik": "backend",
              "status": names.STATUS.DONE, "finished": "2026-12-16T18:00:00", "tier": names.TIER.CODE,
              "model": "claude-sonnet-4"},
             {"note": "2026-12-17-2-blog.md", "project": "blog", "title": "Menu", "uzmanlik": "backend",
              "status": names.STATUS.QUEUED}]
    corrections = [{"is": "2026-12-16-1-blog", "tur": names.CORRECTION.CHECK_FAILED}]
    profs = uzmanlik.profiller(cache=False)
    return {"hafiza.not_metni": _c(hafiza.not_metni, "backend", entries, tasks, tmp, corrections, cfg=cfg),
            "hafiza.not_metni.empty": _c(hafiza.not_metni, "mobile", [], [], tmp, cfg=cfg),
            "uzmanlik.not_metni": _c(uzmanlik.not_metni, profs[names.SPECIALTY.BACKEND], cfg=cfg),
            "uzmanlik.not_metni.general": _c(uzmanlik.not_metni, profs[names.SPECIALTY.GENERAL], cfg=cfg)}


def _project_notes(cfg):
    P = names.CONFIG.PROJECTS
    full = dict(cfg, **{names.CONFIG.PROJECTS: {
        "blog": {P.PATH: "/x/blog", P.DESCRIPTION: "The blog.", P.NOTES: "Never deploy on Friday. Ask before a release.",
                 P.SENSITIVE_PATHS: ["src/auth"]},
        "bare": {P.PATH: "/x/bare"}}})
    tasks = [{"project": "blog", "note": "2026-12-17-1-blog.md", "title": "Login", "status": names.STATUS.RUNNING,
              "tier": names.TIER.CODE},
             {"project": "blog", "note": "2026-12-17-2-blog.md", "title": "Menu", "status": names.STATUS.QUEUED},
             {"project": "blog", "note": "2026-12-16-1-blog.md", "title": "List", "status": names.STATUS.DONE,
              "finished": "2026-12-16T18:00:00", "spent": 0.41, "tokens": 182000}]
    veri = {"tasks": tasks, "decisions": [{"project": "blog", "note": "2026-12-17-blog-soru.md", "title": "Which?"}],
            "ay": {"proje": [{"proje": "blog", "usd": 1.2, "token": 500000, "is_sayisi": 3}]},
            "raporlar": [{"proje": "blog", "grup": "g1", "baslik": "Login", "bitis": "2026-12-16T18:00:00"}]}
    return {"sorumlu.not_metni": sorumlu.not_metni(full, "blog", veri),
            "sorumlu.not_metni.bare": sorumlu.not_metni(full, "bare", {})}


REVIEW_ROUND = {"is": "2026-12-17-1-blog.md", "bitis": "2026-12-17T09:00:00", "sonuc": "onay", "kural": "2/3",
         "risk": "high", "yeter_sayi": 2, "karar_sayisi": 2,
         "denetciler": [{"ad": "codex", "durum": "karar", "karar": "APPROVE", "sure": 30, "ciddi": 2, "gecerli": 1},
                        {"ad": "kimi", "model": "kimi-k2", "durum": "kota", "sure": 5, "yedek": True},
                        {"ad": "guvenlik", "model": "opus", "durum": "karar", "karar": "FIX", "usd": 0.2, "sure": 60}],
         "hakem": {"durum": "tamam", "usd": 0.1, "gecerli": 1, "gecersiz": 1},
         "kanit": {"kaynak": "kanit", "usd": 0.02},
         "sonuclar": [{"durum": "duzeltildi", "denetciler": ["codex"]}, {"durum": "reddedildi", "denetciler": ["codex"]}]}


def scorecard(kod, tmp):
    """The Scorecard notes: a month's records, the summary, a project's corrections, the mapping changes and the
    reviewers' note."""
    cfg = _cfg(kod)
    vault = os.path.join(tmp, "Office")
    os.makedirs(vault)
    os.environ[jobs.LOCK_ENV] = os.path.join(tmp, "jobs.lock")
    K = names.FM_KEYS
    try:
        made = []
        for project, model, cost in (("blog", "opus", 0.5), ("shop", "claude-haiku-4-5", 0.02)):
            job = jobs.create(vault, project, "Login", brief={"hedef": "Fix."}, now=NOW,
                              fields={K.TIER: names.TIER.CODE, K.MODEL: model, K.EFFORT: "high"})
            jobs.update(vault, job.name, status=names.STATUS.RUNNING)
            job = jobs.update(vault, job.name, status=names.STATUS.DONE,
                              fields={K.STARTED: "2026-12-17T09:00:00", K.FINISHED: "2026-12-17T09:30:00",
                                      K.CHECK_RESULT: names.CHECK_RESULT.PASSED, K.CHECK_ATTEMPT: "1"})
            _c(karne.write_row, vault, job, _usage(cost, 3), NOW, cfg=cfg)
            made.append(job.name)
        _c(karne.record_correction, vault, "blog", made[0], names.CORRECTION.CHECK_FAILED, "1 failed", "k-1", NOW,
           cfg=cfg)
        _c(model_secimi.record_change, vault, NOW, "blog", names.TIER.CODE, "opus/high", "sonnet/medium",
           "Pilot 3", "2026-12-17-blog-model.md", cfg=cfg)
        folder = karne._folder(vault)

        def read(name):
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                return f.read()
        return {"karne.records": read(names.NOTE_PREFIXES.RECORDS + "2026-12.md"),
                "karne.summary_text": _c(karne.summary_text, vault, cfg=cfg),
                "karne.summary_text.empty": _c(karne.summary_text, tmp, cfg=cfg),
                "karne.corrections": read(names.NOTE_PREFIXES.CORRECTIONS + "blog.md"),
                "karne.changes": read(karne.CHANGES),
                "denetci.note_text": _c(denetci.note_text, [REVIEW_ROUND], cfg=cfg),
                "denetci.note_text.empty": _c(denetci.note_text, [], cfg=cfg)}
    finally:
        os.environ.pop(jobs.LOCK_ENV, None)


def reports(kod, tmp):
    cfg = _cfg(kod)
    return {"rapor.report_text": _c(rapor.report_text, tmp, _report_summary(), 2, NOW, cfg=cfg),
            "rapor.report_text.parallel": _c(rapor.report_text, tmp, _report_summary(True), 1, NOW, cfg=cfg)}


def texts(kod):
    """{family: {name: text}} of every note text this test pins, in language kod."""
    cfg = _cfg(kod)
    passed = kontrol.Result(exit_code=0, seconds=12.34, output="12 passed\n", timed_out=False)
    timeout = kontrol.Result(exit_code=None, seconds=900, output="", timed_out=True)
    job = jobs.Job("2026-12-17-093000-blog.md", jobs.ACTIVE, "", {names.FM_KEYS.BUDGET_USD: "1",
                                                                     names.FM_KEYS.MAX_CALLS: "10"}, "")
    reasons = [_c(uzmanlik.sec, "Giriş", {"hedef": "Giriş hatasını düzelt.", "dosyalar": ["src/api/login.py"]},
                  katman="kod", cfg=cfg),
               _c(uzmanlik.sec, "Rapor", {"hedef": "Araştır."}, proje="arge", katman="genel", cfg=cfg),
               _c(uzmanlik.sec, "x", {"hedef": "x"}, cfg=cfg),
               _c(uzmanlik.sec, "x", {"hedef": "x"}, adim="kod-inceleme", cfg=cfg),
               _c(uzmanlik.sec, "x", {"hedef": "x"}, secilen="backend", cfg=cfg)]
    return {"jobs": {
        "jobs.create": _job_note(kod),
        "kontrol.evidence.passed": _c(kontrol.evidence_block, "pytest -q", passed, 1, cfg=cfg),
        "kontrol.evidence.timeout": _c(kontrol.evidence_block, "sleep 1000", timeout, 2, cfg=cfg),
        "budget.exceeded.usd": _c(budget.exceeded, cfg, job, _usage(2.5, 3))[1],
        "budget.exceeded.calls": _c(budget.exceeded, cfg, job, _usage(0.1, 30))[1],
        "akis.step_title": _c(akis._step_title, names.STEP.CODE_REVIEW, "Giriş", 2, cfg=cfg),
        "akis.step_title.approval": _c(akis._step_title, names.STEP.APPROVAL, "Giriş", cfg=cfg),
        "uzmanlik.reasons": "\n".join(r["neden"] for r in reasons),
    }, "cards": {
        "ofis.question_card": _c(ofis.question_card, "", "Hangisi?", "blog", [], [], NOW, cfg=cfg),
        **_with_tmp(cards, kod),
    }, "reports": _with_tmp(reports, kod), "summaries": _with_tmp(summaries, kod),
            "research": _with_tmp(research, kod), "rest": _with_tmp(rest, kod),
            "scorecard": _with_tmp(scorecard, kod)}


def _with_tmp(fn, kod):
    with tempfile.TemporaryDirectory() as tmp:
        return fn(kod, tmp)


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


# taken from the Turkish notes before they followed the language (see the module docstring); never update one to make
# a Turkish change pass: a Turkish note must not change
PINNED = {
    "jobs": {
        "jobs.create": "a6b29d8e84fda7af",
        "kontrol.evidence.passed": "cd1d62dd47969950",
        "kontrol.evidence.timeout": "ead385a5f380aef3",
        "budget.exceeded.usd": "c6413f975289598c",
        "budget.exceeded.calls": "687c14d7e795b5f4",
        "akis.step_title": "9880276db27f2f9d",
        "akis.step_title.approval": "9f74ad6631ec06d8",
        "uzmanlik.reasons": "3cfbaaf7d2b77b40",
    },
    "cards": {
        "ofis.question_card": "3d2b877047cd4c42",
        "model_secimi.proposal_card": "8d14a554216e050d",
        "model_secimi.result_card": "09f16c778743154c",
        "model_secimi.result_card.failed": "fdf719888d9bf37c",
        "danisman.proposal_card": "2d6fedb7cf1c9a03",
        "danisman.result_card": "d763c51dd3ccae66",
        "danisman.result_card.success": "18202db69922783c",
        "paralel.split_card": "378fa5bfa69bdf0a",
        "paralel.merge_card": "207dab7b568ad86f",
        "studyo.kart_metni": "a31fc08fac4b79ae",
        "arge.kart_metni": "8095fe98310c4548",
        "talimat_denetimi.kart_metni": "bd4f6c595fbf36d2",
        "akis.proof": "5a73878637ad1e0e",
        "akis.proof.none": "4c330673079a4be8",
        "akis.quiz": "297353f35d354db9",
        "akis.security": "8026c8d57d5c4164",
        "akis.risk_line": "15da79ce8e2caa10",
        "akis.risk_line.low": "ec65680655454459",
        "akis.rollback": "0596f4f0637994bc",
    },
    "reports": {
        "rapor.report_text": "44760a483170bbd8",
        "rapor.report_text.parallel": "245cdae22013e5bd",
    },
    "summaries": {
        "gunsonu.metin": "3206ea52d091d0e4",
        "gunsonu.metin.waiting": "5bc409d5cc411dfb",
        "gunsonu.metin.no_report": "b365d65804e8f31a",
        "gunsonu.metin.add_failed": "241b0b5403b5c915",
        "gunsonu.gelistirici_metni": "8efee77812718b4f",
        "gunsonu.gelistirici_metni.waiting": "6013eba9efb29e8f",
        "gunsonu.metin.quiet": "123664da5e97c4a1",
        "gunsonu.gelistirici_metni.quiet": "4b332364916c2db4",
        "ozet.metin": "1eaac7b40140576b",
        "ozet.metin.empty": "214ffa661d7ca902",
        "ozet.metin.skipped": "1d283079b31babfd",
    },
    "research": {
        "arge._not_metni": "17c5409fe8eb47f7",
        "arge.fark_metni.same": "729bd97d4524f3f9",
        "arge.fark_metni.first": "1c092753e11b42e5",
        "arge.fark_metni.unknown": "cec4b08d0ce59a0d",
        "arge.fark_metni.none": "06ee9fccb463b02f",
        "yakala.metin.url": "7e3bead2f9d7f105",
        "yakala.metin.url.unclear": "3abf94d91405880d",
        "yakala.metin.file": "f9daf6cb352d708b",
        "talimat_denetimi.metin": "80d5ef8436e7fb7f",
        "talimat_denetimi.metin.manual": "6bb56f6d32da767e",
    },
    "rest": {
        "zamanla.note_text": "43bd9e4359618fe0",
        "zamanla.note_text.paused": "a235e396d40f0bff",
        "duyuru.write_note": "5cdc194ff9593312",
        "duyuru.write_note.nobody": "ba91cd35cf475bcb",
        "hafiza_saglik.metin": "39e67f4951da3a85",
        "hafiza_saglik.metin.clean": "7cede04b6a2d93f7",
        "sorumlu.not_metni": "544e6898acc5a555",
        "sorumlu.not_metni.bare": "af138e2a4f00f726",
        "hafiza.not_metni": "b4c384f0393ae87a",
        "hafiza.not_metni.empty": "32f27ca67fbbaf42",
        "uzmanlik.not_metni": "ff5a31c6a68e1831",
        "uzmanlik.not_metni.general": "62f29d919e055c4a",
    },
    "scorecard": {
        "karne.records": "8bb97a909db15079",
        "karne.summary_text": "0ba8c9a8fc40b108",
        "karne.summary_text.empty": "c44bdfa5af99db81",
        "karne.corrections": "d7ba42469e1e407c",
        "karne.changes": "a22ecfb6731d791b",
        "denetci.note_text": "26d92b616db38936",
        "denetci.note_text.empty": "0e8c61b5d6683965",
    },
}


def english_lines(text):
    """The lines of an English note that hold a Turkish-only letter, leaving out the quoted project text."""
    # a role profile's routing keywords match the briefs in both languages (data of the router, roles/*.json)
    return [line for line in text.splitlines() if not line.lstrip().startswith((">", "- Keywords:", "- Weak keywords:"))
            and TR_HARF.search(line)]


class TurkishStaysTest(unittest.TestCase):
    def test_every_turkish_note_is_byte_for_byte_what_it_was(self):
        for family, built in texts("tr").items():
            for name, text in built.items():
                with self.subTest(name=name):
                    self.assertEqual(digest(text), PINNED[family][name])


class EnglishNotesTest(unittest.TestCase):
    INPUT = ("Giriş", "Giriş hatası", "Giriş çalışsın.", "Giriş hatasını düzelt.", "Araştır.",  # given text
             "ÖNERİ")  # the review jobs' line markers: a protocol word, kept as it is (bin/gunsonu.py ONERI)

    def test_no_turkish_word_outside_the_quotes_and_the_given_text(self):
        for family, built in texts("en").items():
            for name, text in built.items():
                with self.subTest(name=name):
                    for given in sorted(self.INPUT, key=len, reverse=True):
                        text = text.replace(given, "")
                    self.assertEqual(english_lines(text), [])

    def test_english_differs_from_turkish(self):
        tr, en = texts("tr"), texts("en")
        for family in tr:
            for name in tr[family]:
                with self.subTest(name=name):
                    self.assertNotEqual(tr[family][name], en[family][name])


class CardReadersTest(unittest.TestCase):
    """Readers of the decision cards take the English and the Turkish card to the same result."""

    @staticmethod
    def approval_body(kod):
        lang = "tr" if kod == "tr" else "en"
        return "\n\n".join(f"## {names.label(attr, lang)}\n{text}" for attr, text in (
            ("HOW_TESTED", "- pytest -q"), ("PROOF", _c(akis._proof_section, ROUND, names.RISK.HIGH, cfg=_cfg(kod))),
            ("UNDO", "git restore"), ("QUIZ", _c(akis._quiz_section, ROUND, cfg=_cfg(kod))))) + \
            f"\n\n## {names.HEADINGS.RELATED_PAGES}\n- [[x]]\n"

    def test_the_quiz_reads_the_same(self):
        got = {kod: state.quiz(self.approval_body(kod)) for kod in ("tr", "en")}
        self.assertEqual(got["tr"], [{"soru": "Which file holds the token check?", "cevap": "src/auth.py"}])
        self.assertEqual(got["en"], got["tr"])

    def test_the_evidence_sections_are_found_in_both_languages(self):
        for kod in ("tr", "en"):
            with self.subTest(kod=kod):
                found = {e["title"]: e["text"] for e in state._evidence(self.approval_body(kod))}
                self.assertEqual(found.get(names.label("HOW_TESTED", "tr")), "- pytest -q")
                self.assertEqual(found.get(names.label("UNDO", "tr")), "git restore")
                self.assertIn("login returns 200", found.get(names.label("PROOF", "tr"), ""))

    def test_the_parallel_cards_options_and_answers_read_the_same(self):
        for kod in ("tr", "en"):
            with self.subTest(kod=kod):
                body = jobs.parse(_with_tmp(cards, kod)["paralel.split_card"])[2]
                options = jobs.question_options(body)
                self.assertEqual([o["kod"] for o in options], ["A", "B"])
                for o in options:  # the page's button sends "A) <text>"
                    self.assertEqual(paralel._choice(f"{o['kod']}) {o['metin']}", paralel.TUR_BOLME), o["kod"])
                self.assertEqual(paralel._choice(options[0]["metin"] + " but wait", paralel.TUR_BOLME), "")

    def test_a_managers_answer_is_found_under_either_title(self):
        for lang in ("tr", "en"):
            with self.subTest(lang=lang):
                body = f"## {names.manager_answer_heading(mudur.unvan('qa', lang))}\n> Use the fixture.\n"
                self.assertEqual(mudur.answer_section(body, "qa"), "> Use the fixture.")

    def test_risk_reasons_stay_as_stored_in_turkish(self):
        reason = "kimlik doğrulama / oturum / yetki: `src/auth.py`"
        self.assertEqual(risk.reason_text(reason, "tr"), reason)
        self.assertEqual(risk.reason_text(reason, "en"), "authentication / sessions / permissions: `src/auth.py`")


class ReportReadersTest(unittest.TestCase):
    def test_an_english_and_a_turkish_report_parse_to_the_same_summary(self):
        got = {}
        for kod in ("tr", "en"):
            text = _with_tmp(reports, kod)["rapor.report_text"]
            got[kod] = rapor.parse_report("g", text)
        self.assertEqual(got["tr"]["sonuclar"], {names.STATUS.DONE: 3, names.STATUS.STUCK: 1})
        self.assertEqual((got["tr"]["ilk_tur_gecen"], got["tr"]["ilk_tur_olculen"], got["tr"]["dogrulanan"],
                          got["tr"]["yeniden_is"], got["tr"]["acik"], got["tr"]["fiyat_bilinmiyor"]), (1, 2, 1, 1, 2, True))
        self.assertEqual(got["en"], got["tr"])

    def test_nothing_left_open_counts_zero_in_both_languages(self):
        for kod in ("tr", "en"):
            with self.subTest(kod=kod):
                s = _report_summary()
                s.update(rows=s["rows"][:1], events=[], statuses={names.STATUS.DONE: 1})
                with tempfile.TemporaryDirectory() as tmp:
                    text = rapor.report_text(tmp, s, 1, NOW, _cfg(kod))
                self.assertEqual(rapor.parse_report("g", text)["acik"], 0)


class JobNoteReadersTest(unittest.TestCase):
    """Readers of the job note take the English and the Turkish version to the same result."""

    def test_the_empty_result_is_a_placeholder_in_both_languages(self):
        for kod in ("tr", "en"):
            with self.subTest(kod=kod):
                body = jobs.parse(_job_note(kod))[2]
                self.assertIn(jobs.section(body, names.HEADINGS.RESULT), jobs.OLD_PLACEHOLDERS)
                self.assertEqual(task_detail._clip(jobs.section(body, names.HEADINGS.RESULT)), "")

    def test_the_evidence_block_reads_the_same(self):
        result = kontrol.Result(exit_code=3, seconds=4.0, output="boom\n", timed_out=False)
        got = {}
        for kod in ("tr", "en"):
            block = kontrol.evidence_block("make test", result, 2, _cfg(kod))
            rest, blocks = task_detail._split_kontrol("> report\n\n" + block + "\n\n> later")
            self.assertEqual([x for x in rest.splitlines() if x], ["> report", "> later"])
            parsed = task_detail._kontrol_block(blocks[0])
            got[kod] = {k: v for k, v in parsed.items() if k != "title"}
            self.assertEqual(parsed["exit_code"], "3")
        self.assertEqual(got["tr"], dict(got["en"], duration="4.0 sn"))
        self.assertEqual(got["en"]["duration"], "4.0 s")

    def test_a_failed_launch_reason_reads_the_same(self):
        for label in names.label_aliases("LAUNCH_FAILED"):
            with self.subTest(label=label):
                body = f"## {names.HEADINGS.RESULT}\n\n{label}: claude did not print the expected launch line\n\n" \
                       "```\nWorkspace not trusted. Run claude once.\n```\n"
                self.assertEqual(gunsonu._baslatma_nedeni(body), "Workspace not trusted. Run claude once.")



class ScorecardReadersTest(unittest.TestCase):
    """The Scorecard notes written in English read back to the same rows, corrections and numbers as the Turkish ones."""

    def read_back(self, kod):
        with tempfile.TemporaryDirectory() as tmp:
            scorecard(kod, tmp)
            vault = os.path.join(tmp, "Office")
            rows = [{k: (karne.model_of(v) if k == "Model" else v) for k, v in r.items()} for r in karne._rows(vault)]
            events = [{k: v for k, v in e.items() if k != "alinti"} for e in karne.corrections(vault, "blog")]
            with open(os.path.join(karne._folder(vault), karne.CHANGES), encoding="utf-8") as f:
                changes = [line for line in f.read().splitlines() if line.startswith("| 2026")]
            # a second change in the other language's file is added under the existing header, never a second one
            other = "tr" if kod == "en" else "en"
            model_secimi.record_change(vault, NOW, "shop", names.TIER.CODE, "a", "b", "r", "2026-12-17-x.md",
                                       _cfg(other))
            with open(os.path.join(karne._folder(vault), karne.CHANGES), encoding="utf-8") as f:
                heads = f.read().count("|---|---|---|---|")
            return rows, events, changes, heads

    def test_both_languages_read_the_same(self):
        tr, en = self.read_back("tr"), self.read_back("en")
        self.assertEqual(len(tr[0]), 2)
        self.assertEqual([r["Model"] for r in en[0]], ["opus", "claude-haiku-4-5"])
        self.assertEqual(tr[0], en[0])
        self.assertEqual(tr[1], en[1])
        self.assertEqual(len(tr[1]), 1)
        self.assertEqual(tr[2], en[2])
        self.assertEqual((tr[3], en[3]), (1, 1))


if __name__ == "__main__":
    unittest.main()
