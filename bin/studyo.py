"""The Video Studio (Stüdyo odası; owner decisions 2026-11-25): a project asks for a video, the owner approves its script
on a card, the engine produces it, the page previews it. v1 produces and shows only; it never uploads (YouTube is v2).

The engine is videoGenerator (a separate repository, ofis.json `studyo.motor_klasoru`, default ~/Dev/videoGenerator),
run as `java -jar <motor>/target/<shaded jar> studio-plan <request.json> --out <dir> [--sahte]` and `studio-produce
<dir> --max-usd X [--sahte]` — an argument list, never a shell string; cwd = the engine folder (its config/ is read
from there); under `nice -n 10`, in its own process group, with a timeout (`zaman_asimi_s`; the plan at most
PLAN_ZAMAN_S); one engine process at a time (the one worker thread `StudyoIsci`). The engine never publishes.

Switch and caps: ofis.json `studyo` = {acik, video_usd (2), aylik_usd (20), motor_klasoru, zaman_asimi_s (1800),
sahte (false), java_bin (optional)}, validated by bin/ayarlar.py studyo_ayari_dogrula (an invalid block = off). The
money here is REAL (OpenAI images and script, ElevenLabs voice, the music service): it is the only "harcama" of the
office, kept apart from Claude usage everywhere (bin/muhasebe.py `studyo`). `sahte: true` (or a request's `deneme`)
runs the engine with `--sahte`: local fakes, nothing spent, rendering still real (an office self-test).

Per-project profiles (bin/ayarlar.py studyo_profili): `studyo_profilleri.<proje>` = {youtube_kanali (stored only),
icerik_turleri: [{ad, aciklama, bicim}], stil, ses, dil}. A request names a `tur` of its project's profile; a project
without a profile or an unknown tur is refused. The engine request: konu, dil (profile), bicim (the request's, else
the type's), stil and ses (profile), not = the type's description + the request's note + the owner's re-plan notes.

States of a request (durum/studyo/<id>/istek.json, the record; atomic writes; one cross-process lock
durum/studyo/.kilit covers every change, so `ofis.py studyo iste`, `ofis.py cevapla` and the server thread never
race): senaryo -> onay-bekliyor -> uretiliyor -> hazir | basarisiz | reddedildi.
- senaryo: the worker runs studio-plan into plan-<n>/ (n = the plan round, 1..MAX_PLAN_TURU). The plan's estimate is
  checked against the caps (estimate <= video_usd, the month's real spending + estimate <= aylik_usd); over -> reddedildi
  + the notice "sınır". A failed plan -> basarisiz + the notice "üretilemedi". Else the card (Kararlar note `tur:
  studyo-senaryo`, deterministic name `YYYY-MM-DD-<proje>-studyo-senaryo-<id6>-<n>.md`: title, script, scenes, format,
  estimate, the month's spending) and the notice "kart bekliyor" -> onay-bekliyor.
- The owner's answer (`ofis.py cevapla` -> `answer`): a plain approval (akis.is_approval) -> the caps again, then
  uretiliyor; a plain no (RED words) -> reddedildi; anything else -> the answer becomes a re-plan note and the request
  goes back to senaryo (at most 2 re-plans; the third non-approval -> reddedildi). Nothing is produced without that
  yes: the CEO cannot approve a card itself (the answer path is the owner's card answer).
- uretiliyor: the caps once more right before the run, then studio-produce with --max-usd = min(video_usd, the month's
  remaining). sonuc.json: ok -> the mp4 (only inside the plan folder) copied to durum/studyo/<id>/video.mp4 -> hazir;
  refused -> reddedildi (+ "sınır"); failed / timeout / crash -> basarisiz (+ "üretilemedi"). A production cut by a
  server restart is never started again by itself (it would spend again): when its process is gone the request
  becomes basarisiz unless the engine had already written its sonuc.json.

Ledger (durum/studyo/harcama.jsonl, append-only, one JSON line per spending record, key = <id>:plan:<n> or
<id>:uretim): the engine's total_usd is cumulative per plan folder, so the latest value per key counts, never a sum of
records — writing the same key again is harmless (idempotent). Month total = the sum of the latest values per key whose
record falls in that month (office time zone); `sahte` records count nothing.

The report note OFIS/Studyo/Studyo-YYYY-MM-DD-<proje>-<kisa>.md is written once a request is final (server-written,
Turkish, the engine's text quoted through ozet._veri), then one CEO notice for hazir / basarisiz / sınır (a refusal the
owner gave on the card needs none). The notices follow the display language (bin/dil.py). Every step is idempotent
through the record (bildirimler, not_yazildi).
"""
import contextlib
import fcntl
import glob
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import unicodedata
from datetime import datetime

import ayarlar
import dil
import jobs
import names
import ozet
import sahip

# Names (bin/names.py): written in the write form, read in every spelling (names.dirs, canon_config, canon_brief).
CS = names.CONFIG.STUDIO  # ofis.json `studyo` keys
B = names.BRIEF_KEYS  # the request file's fields
K = names.FM_KEYS  # the card's and the note's frontmatter keys
STATE_DIR = names.STATE_DIRS.STUDIO
KAYIT = "istek.json"
DEFTER = "harcama.jsonl"
KILIT = ".kilit"
VIDEO = "video.mp4"
FOLDER = names.VAULT_DIRS.STUDIO
NOT_ONEK = names.NOTE_PREFIXES.STUDIO
TUR = names.KIND.STUDIO_SCRIPT  # the card's `tur` (bin/ofis.py cevapla, bin/state.py EVIDENCE_OF)
SYSTEM_PREFIX = names.PREFIXES.SYSTEM
ID = re.compile(r"\d{8}-\d{6}-[0-9a-f]{6}")
# the request's states: names.STUDIO_STATUS (an enum value: written in its write form everywhere, the store
# included; a record written before stage 2 holds the old spelling, read through yukle's canon)
S = names.STUDIO_STATUS
DURUMLAR = (S.SCRIPT, S.AWAITING_APPROVAL, S.PRODUCING, S.READY, S.FAILED, S.REFUSED)
FINAL = (S.READY, S.FAILED, S.REFUSED)
GIRDI_ALANLARI = (B.PROJECT, B.KIND, B.TOPIC, B.FORMAT, B.NOTE, B.SELFTEST)  # any spelling is read (canon_brief)
MAX_PLAN_TURU = 3  # the first plan and at most two re-plans
MAX_ACIK = 3  # open requests at once (the worker runs one engine process at a time anyway)
VARSAYILAN = {"video_usd": ayarlar.STUDYO_VARSAYILAN_VIDEO_USD, "aylik_usd": ayarlar.STUDYO_VARSAYILAN_AYLIK_USD,
              "motor_klasoru": "~/Dev/videoGenerator", "zaman_asimi_s": 1800}
PLAN_ZAMAN_S = 600
MAX_KONU = 300
MAX_NOT = 600
MAX_MOTOR_NOTU = 2000
MAX_PLAN_BAYT = 1024 * 1024
MAX_GUNLUK_BAYT = 2 * 1024 * 1024
MAX_VIDEO_BAYT = 2 * 1024 * 1024 * 1024
SAYFA_SON = 20
# a plain "no" closes the request instead of re-planning with it (folded: Turkish letters, case, punctuation)
RED = frozenset(("hayir", "hayir istemiyorum", "istemiyorum", "reddet", "reddediyorum", "red", "iptal", "vazgec",
                 "vazgectim", "no", "reject", "cancel"))
FOLD = str.maketrans("İıÖöÇçŞşÜüĞğ", "IiOoCcSsUuGg")

_LOCK = threading.Lock()


class Refused(ValueError):
    """A studio request or answer that is not accepted (Turkish text for the CEO)."""


# VARSAYILAN's keys are this module's own; the ofis.json keys they stand for:
_AYAR_ANAHTARI = {"video_usd": CS.VIDEO_USD, "aylik_usd": CS.MONTHLY_USD, "motor_klasoru": CS.ENGINE_FOLDER,
                  "zaman_asimi_s": CS.TIMEOUT_S}


def _cfg(cfg):
    """ofis.json with every spelling of its keys and values read as the write form (names.canon_config)."""
    return names.canon_config(cfg) if isinstance(cfg, dict) else {}


def _vault(cfg):
    return os.path.expanduser(str(_cfg(cfg).get(names.CONFIG.VAULT_FOLDER) or ""))


def _ofis_klasoru(cfg):
    """The office folder's name inside the vault (for vault-relative links), else the default name."""
    vault = _vault(cfg)
    return os.path.basename(os.path.normpath(vault)) if vault else names.VAULT_FOLDER


# --- the switch ---

def ayar(cfg):
    """{video_usd, aylik_usd, motor, zaman, sahte, java} of ofis.json `studyo` when it is on and valid, else None."""
    blok = _cfg(cfg).get(CS)
    if not isinstance(blok, dict) or blok.get(CS.ENABLED) is not True or ayarlar.studyo_ayari_dogrula(blok):
        return None
    out = {k: blok.get(_AYAR_ANAHTARI[k], v) for k, v in VARSAYILAN.items()}
    return {"video_usd": float(out["video_usd"]), "aylik_usd": float(out["aylik_usd"]),
            "motor": os.path.realpath(os.path.expanduser(out["motor_klasoru"].strip())),
            "zaman": int(out["zaman_asimi_s"]), "sahte": blok.get(CS.FAKE) is True,
            "java": os.path.expanduser(blok[CS.JAVA_BIN].strip()) if blok.get(CS.JAVA_BIN) else
            (shutil.which("java") or "java")}


def kapali_nedeni(cfg):
    """Why the studio is off (Turkish), or "" when it is on."""
    blok = _cfg(cfg).get(CS)
    if not isinstance(blok, dict) or blok.get(CS.ENABLED) is not True:
        return f"Stüdyo kapalı ({names.CONFIG_FILE} {CS}.{CS.ENABLED})"
    errors = ayarlar.studyo_ayari_dogrula(blok)
    if errors:
        return f"{names.CONFIG_FILE} {CS} bölümü geçersiz: " + "; ".join(str(e) for e in errors)
    return ""


def motor_jar(motor):
    """The engine's shaded jar: the newest target/*.jar that is not maven's original-*.jar, else None."""
    adaylar = [p for p in glob.glob(os.path.join(motor, "target", "*.jar"))
               if not os.path.basename(p).startswith("original-") and os.path.isfile(p)]
    return max(adaylar, key=lambda p: (os.path.getmtime(p), p)) if adaylar else None


# --- storage ---

def _root(durum_dir):
    """The studio's state folder: the one of any spelling that exists (names.dirs), else the write form's."""
    for name in names.dirs(STATE_DIR, "state_dirs"):
        path = os.path.join(durum_dir, name)
        if os.path.isdir(path):
            return path
    return os.path.join(durum_dir, STATE_DIR)


@contextlib.contextmanager
def kilit(durum_dir):
    """The one lock of every record change: the module lock (threads) and an flock (the CLI and the server)."""
    with _LOCK:
        root = _root(durum_dir)
        os.makedirs(root, exist_ok=True)
        fd = os.open(os.path.join(root, KILIT), os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)


def gecerli_id(value):
    return isinstance(value, str) and bool(ID.fullmatch(value))


def _item_dir(durum_dir, item_id):
    if not gecerli_id(item_id):
        raise Refused("geçersiz stüdyo kimliği")
    return os.path.join(_root(durum_dir), item_id)


def yukle(durum_dir, item_id):
    """The record, or None (missing, a link, unreadable, or another id)."""
    try:
        folder = _item_dir(durum_dir, item_id)
    except Refused:
        return None
    p = os.path.join(folder, KAYIT)
    if os.path.islink(folder) or os.path.islink(p) or not os.path.isfile(p):
        return None
    try:
        with open(p, encoding="utf-8") as f:
            data = json.loads(f.read(512 * 1024))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    if not (isinstance(data, dict) and data.get("id") == item_id):
        return None
    if "durum" in data:  # a record of any generation: the state in its write form
        data["durum"] = names.canon(S, data["durum"])
    return data


def _yaz_atomik(folder, name, text):
    fd, tmp = tempfile.mkstemp(prefix=".", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, os.path.join(folder, name))
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _kaydet(durum_dir, item):
    folder = _item_dir(durum_dir, item["id"])
    if os.path.islink(folder):
        raise OSError("the request folder is a link")
    _yaz_atomik(folder, KAYIT, json.dumps(item, ensure_ascii=False, indent=1))


def liste(durum_dir):
    """Every readable record, oldest first."""
    try:
        ids = sorted(n for n in os.listdir(_root(durum_dir)) if ID.fullmatch(n))
    except OSError:
        return []
    return [it for it in (yukle(durum_dir, n) for n in ids) if it is not None]


def _naive(now, cfg):
    cfg = _cfg(cfg)  # the time zone under any spelling of its keys
    now = now or datetime.now(ozet._tz(cfg))
    if now.tzinfo is not None:
        now = now.astimezone(ozet._tz(cfg)).replace(tzinfo=None)
    return now


def _stamp(t):
    return t.strftime("%Y-%m-%dT%H:%M:%S")


def _ts(value):
    try:
        return datetime.strptime(str(value or ""), "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return None


# --- the ledger (real money) ---

def _defter_yolu(durum_dir):
    return os.path.join(_root(durum_dir), DEFTER)


class DefterHatasi(OSError):
    """The ledger exists but cannot be trusted (a link, unreadable): every cap check then refuses (fail closed)."""


def defter(durum_dir):
    """Every readable ledger record, in file order. Read as bytes, each line decoded with replacement, so a torn or
    garbled line is skipped alone and never hides the others. A missing file is an empty ledger; a link or any other
    read error raises DefterHatasi (the callers refuse: the month counts as full)."""
    p = _defter_yolu(durum_dir)
    if os.path.islink(p):
        raise DefterHatasi("the studio ledger is a link")
    try:
        fd = os.open(p, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except FileNotFoundError:
        return []
    except OSError as e:
        raise DefterHatasi(f"the studio ledger cannot be read: {type(e).__name__}") from None
    out = []
    try:
        with os.fdopen(fd, "rb") as f:
            raw = f.read()
    except OSError as e:
        raise DefterHatasi(f"the studio ledger cannot be read: {type(e).__name__}") from None
    for line in raw.split(b"\n"):
        try:
            r = json.loads(line.decode("utf-8", errors="replace"))
        except ValueError:
            continue
        if (isinstance(r, dict) and isinstance(r.get("anahtar"), str) and isinstance(r.get("zaman"), str)
                and isinstance(r.get("usd"), (int, float)) and not isinstance(r.get("usd"), bool)
                and r["usd"] == r["usd"] and r["usd"] >= 0):
            out.append(r)
    return out


def son_degerler(kayitlar):
    """{key: the latest record of that key}: the engine's figures are cumulative, so only the latest counts."""
    out = {}
    for r in kayitlar:
        out[r["anahtar"]] = r
    return out


def defter_yaz(durum_dir, anahtar, item, tur, usd, sahte, now):
    """Appends one spending record unless the key's latest record already holds this value (idempotent)."""
    usd = round(max(0.0, float(usd or 0.0)), 6)
    last = son_degerler(defter(durum_dir)).get(anahtar)
    if last is not None and abs(float(last["usd"]) - usd) < 1e-9 and bool(last.get("sahte")) == bool(sahte):
        return False
    line = json.dumps({"zaman": _stamp(now), "anahtar": anahtar, "id": item["id"], "proje": item.get("proje"),
                       "tur": tur, "usd": usd, "sahte": bool(sahte)}, ensure_ascii=False) + "\n"
    os.makedirs(_root(durum_dir), exist_ok=True)
    fd = os.open(_defter_yolu(durum_dir), os.O_RDWR | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "a+b") as f:
        size = f.seek(0, os.SEEK_END)
        if size:
            f.seek(size - 1)
            if f.read(1) != b"\n":
                line = "\n" + line  # a torn last line stays alone: this record never joins it
        f.write(line.encode("utf-8"))
        f.flush()
        os.fsync(f.fileno())
    return True


def harcanan(durum_dir, onek=None, item_id=None):
    """Real money: the sum of the latest values per key, of the records whose time starts with `onek` (a month
    "YYYY-MM" or a day "YYYY-MM-DD"; None = all) and of one request when item_id is given. sahte records count 0."""
    total = 0.0
    for r in son_degerler(defter(durum_dir)).values():
        if r.get("sahte") or (onek and not r["zaman"].startswith(onek)) or (item_id and r.get("id") != item_id):
            continue
        total += float(r["usd"])
    return round(total, 6)


def ay_harcanan(cfg, durum_dir, now=None):
    return harcanan(durum_dir, _naive(now, cfg).strftime("%Y-%m"))


def _usd(value):
    try:
        return f"${float(value):.2f}"
    except (TypeError, ValueError):
        return "—"


# --- a request ---

def _tek_satir(value, sinir, ad, zorunlu=False):
    if value is None or value == "":
        if zorunlu:
            raise Refused(f"{ad} zorunlu")
        return ""
    if not isinstance(value, str):
        raise Refused(f"{ad} metin olmalı")
    text = " ".join(re.sub(r"[\x00-\x1f\x7f]", " ", value).split())
    if zorunlu and not text:
        raise Refused(f"{ad} zorunlu")
    if len(text) > sinir:
        raise Refused(f"{ad} en çok {sinir} karakter olabilir")
    return text


def dogrula(cfg, girdi):
    """The validated request {proje, tur, konu, bicim, not, deneme, profil, tur_ayar}, or Refused."""
    if not isinstance(girdi, dict):
        raise Refused("istek dosyası tek bir JSON nesnesi olmalı")
    girdi = names.canon_brief(girdi)  # every spelling of the fields and of the format value
    extra = sorted(str(k) for k in girdi if k not in GIRDI_ALANLARI)
    if extra:
        raise Refused(f"bilinmeyen alan: {', '.join(extra)} (izinli: {', '.join(GIRDI_ALANLARI)})")
    cfg = _cfg(cfg)
    proje = girdi.get(B.PROJECT)
    if not isinstance(proje, str) or proje not in (cfg.get(names.CONFIG.PROJECTS) or {}):
        raise Refused(f"bilinmeyen proje: {proje!r}")
    profil = ayarlar.studyo_profili(cfg, proje)
    if profil is None:
        raise Refused(f"{proje} projesinin stüdyo profili yok ya da geçersiz; profil Ayarlar sekmesinden eklenir")
    turler = {t["ad"]: t for t in profil["icerik_turleri"]}
    tur = girdi.get(B.KIND)
    if tur not in turler:
        raise Refused(f"{proje} profilinde böyle bir içerik türü yok: {str(tur)[:40]!r} "
                      f"(türler: {', '.join(sorted(turler))})")
    bicim = names.canon(names.FORMAT, girdi.get(B.FORMAT) or turler[tur]["bicim"])
    if bicim not in ayarlar.STUDYO_BICIMLER:
        raise Refused(f"{B.FORMAT} {' ya da '.join(names.FORMAT)} olmalı")
    deneme = girdi.get(B.SELFTEST, False)
    if not isinstance(deneme, bool):
        raise Refused(f"{B.SELFTEST} true ya da false olmalı")
    # the returned keys are the request record's own (its istek.json; store-internal, phase 3)
    return {"proje": proje, "tur": tur, "konu": _tek_satir(girdi.get(B.TOPIC), MAX_KONU, B.TOPIC, zorunlu=True),
            "bicim": bicim, "not": _tek_satir(girdi.get(B.NOTE), MAX_NOT, B.NOTE), "deneme": deneme,
            "tur_ayar": {"aciklama": turler[tur]["aciklama"], "stil": profil.get("stil", ""),
                         "ses": profil.get("ses", ""), "dil": profil["dil"],
                         "youtube_kanali": profil.get("youtube_kanali", "")}}


def ozeti(item, durum_dir=None):
    """What the CLI and the page get back: no paths."""
    plan = item.get("plan") or {}
    sonuc = item.get("sonuc") or {}
    out = {"studyo": item["id"], "zaman": item.get("zaman"), "proje": item.get("proje"), "tur": item.get("tur"),
           "konu": item.get("konu"), "bicim": item.get("bicim"), "durum": item.get("durum"),
           "sahte": bool(item.get("sahte")), "plan_turu": item.get("plan_turu"), "baslik": plan.get("baslik") or "",
           "sahne_sayisi": plan.get("sahne_sayisi"), "tahmin_usd": plan.get("tahmin_usd"),
           "kart": item.get("kart") or "", "neden": item.get("neden") or "", "not": item.get("not_adi") or "",
           "sure_s": sonuc.get("sure_s"), "video": bool(item.get("video"))}
    if durum_dir:
        out["harcanan_usd"] = harcanan(durum_dir, item_id=item["id"])
    return out


def iste(cfg, durum_dir, girdi, now=None, log=None):
    """`ofis.py studyo iste`: validates and stores one request in state senaryo (the server thread plans it). The same
    open request again (same project, tur, konu and bicim) returns it with tekrar: true. Raises Refused."""
    a = ayar(cfg)
    if a is None:
        raise Refused(kapali_nedeni(cfg))
    g = dogrula(cfg, girdi)
    now = _naive(now, cfg)
    sahte = a["sahte"] or g["deneme"]
    with kilit(durum_dir):
        items = liste(durum_dir)
        acik = [it for it in items if it.get("durum") not in FINAL]
        for it in acik:
            if all(it.get(k) == g[k] for k in ("proje", "tur", "konu")) and \
                    names.canon(names.FORMAT, it.get("bicim")) == g["bicim"]:
                return {**ozeti(it, durum_dir), names.OUTPUT_KEYS.REPEAT: True}
        if len(acik) >= MAX_ACIK:
            raise Refused(f"aynı anda en çok {MAX_ACIK} açık video isteği olabilir; biri bitince yeniden dene")
        if not sahte:
            try:
                ay = ay_harcanan(cfg, durum_dir, now)
            except DefterHatasi as e:
                raise Refused(f"stüdyonun harcama defteri okunamadı ({e}); sınır dolmuş sayılır") from None
            if ay >= a["aylik_usd"]:
                raise Refused(f"bu ayın stüdyo sınırı doldu (gerçek para: {_usd(ay)} / {_usd(a['aylik_usd'])}); "
                              f"sınırı değiştirmek {sahip.in_(cfg)} kararı")
        for _ in range(5):
            item_id = f"{now:%Y%m%d-%H%M%S}-{secrets.token_hex(3)}"
            try:
                os.mkdir(_item_dir(durum_dir, item_id), 0o700)
                break
            except FileExistsError:
                continue
        else:
            raise OSError("cannot create the request folder")
        item = {"id": item_id, "zaman": _stamp(now), "proje": g["proje"], "tur": g["tur"], "konu": g["konu"],
                "bicim": g["bicim"], "not": g["not"], "deneme": g["deneme"], "sahte": sahte,
                "tur_ayar": g["tur_ayar"], "durum": S.SCRIPT, "plan_turu": 1, "notlar": [], "plan": {},
                "kart": "", "kartlar": [], "calisiyor": {}, "sonuc": {}, "video": False, "neden": "",
                "neden_turu": "", "gun": "", "not_adi": "", "not_yazildi": False, "bildirimler": {},
                "guncellendi": _stamp(now)}
        _kaydet(durum_dir, item)
    if log:
        log(f"stüdyo isteği {item_id} ({g['proje']}/{g['tur']}, {'sahte' if sahte else 'gerçek'})")
    return ozeti(item, durum_dir)


# --- the owner's answer on the card (bin/ofis.py cevapla) ---

def red_mi(text):
    """True for a plain "no" (it closes the request instead of re-planning with it)."""
    words = re.sub(r"[^\w\s]", " ", str(text or "").translate(FOLD).lower()).split()
    return " ".join(words) in RED


def anahtar(item, n=None):
    """The ledger key of one plan round's folder: its plan's LLM spend, then the production's cumulative total (the
    engine's total_usd of that folder includes the plan), so the latest value replaces the earlier one."""
    return f"{item['id']}:plan-{int(n or item.get('plan_turu') or 1)}"


def deger(durum_dir, key):
    """The latest real-money value of one ledger key (0 for none or a dry run). Raises DefterHatasi."""
    r = son_degerler(defter(durum_dir)).get(key)
    return 0.0 if r is None or r.get("sahte") else float(r["usd"])


def sinir_kontrolu(cfg, durum_dir, item, now):
    """(ok, reason, max_usd): the whole video (earlier rounds' plans + this round's plan + the estimate) against the
    video cap, the month's real spending + the estimate against the monthly cap, and the engine's --max-usd for this
    round's folder (cumulative there: this round's plan included) = min(video cap − earlier rounds, monthly cap − the
    month's spending outside this folder). A dry run (sahte) is checked the same way (its estimate is the real
    formula; it spends nothing). An unreadable ledger refuses (fail closed)."""
    a = ayar(cfg)
    if a is None:
        return False, kapali_nedeni(cfg), 0.0
    tahmin = float((item.get("plan") or {}).get("tahmin_usd") or 0.0)
    try:
        ay = ay_harcanan(cfg, durum_dir, now)
        bu = harcanan(durum_dir, item_id=item["id"])
        cur = deger(durum_dir, anahtar(item))
    except DefterHatasi as e:
        return False, f"stüdyonun harcama defteri okunamadı ({e}); sınır dolmuş sayılır", 0.0
    onceki = max(0.0, bu - cur)
    if onceki + cur + tahmin > a["video_usd"] + 1e-9:
        return False, (f"bu video için ~{_usd(onceki + cur + tahmin)} (tahmini maliyet {_usd(tahmin)}), video başına "
                       f"sınır {_usd(a['video_usd'])}"), 0.0
    if ay + tahmin > a["aylik_usd"] + 1e-9:
        return False, (f"bu ay {_usd(ay)} harcandı; bu video ile ~{_usd(ay + tahmin)} olur, aylık sınır "
                       f"{_usd(a['aylik_usd'])}"), 0.0
    max_usd = int(min(a["video_usd"] - onceki, a["aylik_usd"] - (ay - cur)) * 100 + 1e-6) / 100.0  # whole cents
    return True, "", max_usd


def answer(cfg, durum_dir, note, meta, text, now, approved):
    """Applies the owner's answer to a studio card (bin/ofis.py cevapla; the caller holds the job lock and marks the
    card answered). Checks the card against the record first (Refused when they do not match)."""
    now = _naive(now, cfg)
    item_id = names.canon_meta(meta).get(K.STUDIO)
    with kilit(durum_dir):
        item = yukle(durum_dir, item_id) if gecerli_id(item_id) else None
        if item is None or item.get("durum") != S.AWAITING_APPROVAL or item.get("kart") != note:
            raise Refused(f"{note}: bu stüdyo kartı sunucu kaydıyla uyuşmuyor; cevap işlenmedi")
        OUT = names.OUTPUT_KEYS  # bin/ofis.py cevapla passes them to the CEO
        out = {OUT.KIND: TUR, OUT.STUDIO: item["id"], OUT.APPROVED: approved, OUT.PROJECT: item.get("proje")}
        item["cevaplar"] = (item.get("cevaplar") or []) + [{"zaman": _stamp(now), "kart": note,
                                                             "onay": approved, "metin": str(text)[:MAX_NOT]}]
        if approved:
            ok, neden, _ = sinir_kontrolu(cfg, durum_dir, item, now)
            if ok:
                item.update(durum=S.PRODUCING, onaylandi=_stamp(now))
            else:
                # the CEO reads the reason in this answer: no second notice
                item.update(durum=S.REFUSED, neden=neden, neden_turu="sinir")
                item["bildirimler"]["sinir"] = True
                out[names.OUTPUT_KEYS.REASON] = neden
        elif red_mi(text):
            item.update(durum=S.REFUSED, neden=f"{sahip.ad(cfg)} kartta reddetti", neden_turu="sahip")
        elif int(item.get("plan_turu") or 1) < MAX_PLAN_TURU:
            item["notlar"] = (item.get("notlar") or []) + [_tek_satir(str(text), MAX_NOT, "cevap") or "-"]
            item.update(durum=S.SCRIPT, plan_turu=int(item.get("plan_turu") or 1) + 1, kart="")
            out[OUT.REWRITE] = item["plan_turu"] - 1
            out[OUT.REWRITES_LEFT] = MAX_PLAN_TURU - item["plan_turu"]
        else:
            item.update(durum=S.REFUSED, neden=f"senaryo {MAX_PLAN_TURU - 1} kez yeniden yazıldı; son cevap da onay "
                                                  "değildi", neden_turu="sahip")
        item["guncellendi"] = _stamp(now)
        _kaydet(durum_dir, item)
        out[OUT.STATUS] = durum_adi(item["durum"])
    return out


# --- the engine ---

def motor_istegi(item):
    """The engine's request.json for the current plan round."""
    t = item.get("tur_ayar") or {}
    parts = [f"İçerik türü '{item.get('tur')}': {t.get('aciklama') or ''}".strip()]
    if item.get("not"):
        parts.append(f"İstek notu: {item['not']}")
    for i, n in enumerate(item.get("notlar") or [], 1):
        parts.append(f"Düzeltme {i}: {n}")
    req = {"konu": item["konu"], "dil": t.get("dil") or "tr", "bicim": motor_bicimi(item.get("bicim")),
           "not": " | ".join(parts)[:MAX_MOTOR_NOTU]}
    if t.get("stil"):
        req["stil"] = t["stil"]
    if t.get("ses"):
        req["ses"] = t["ses"]
    return req


def motor_bicimi(bicim):
    """The format in the engine's own spelling (videoGenerator's request.json: shorts | uzun). The engine is an
    outside contract: it keeps its spelling whatever the office writes (an English "long" becomes "uzun")."""
    entry = names.FORMAT.entry(bicim or names.FORMAT.SHORTS) or names.FORMAT.entry(names.FORMAT.SHORTS)
    return entry.old[0] if entry.old else entry.new


def _okunan_json(path, limit=MAX_PLAN_BAYT):
    if os.path.islink(path) or not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            data = json.loads(f.read(limit))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _sayi(value):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value == value else None


def plan_ozeti(plan):
    """The parts of plan.json the office keeps, or None when the plan is not usable."""
    if not isinstance(plan, dict):
        return None
    est = plan.get("estimate") if isinstance(plan.get("estimate"), dict) else {}
    total = _sayi(est.get("total_usd"))
    scenes = plan.get("scenes")
    if total is None or total < 0 or not isinstance(scenes, list) or not scenes:
        return None
    sahneler = []
    for s in scenes[:40]:
        if not isinstance(s, dict):
            return None
        sahneler.append({"sira": s.get("index") if isinstance(s.get("index"), int) else len(sahneler) + 1,
                         "metin": str(s.get("narration") or "")[:1500]})
    return {"baslik": str(plan.get("title") or "")[:200], "kanca": str(plan.get("hook_text") or "")[:300],
            "senaryo": str(plan.get("script") or "")[:12000], "sahneler": sahneler, "sahne_sayisi": len(scenes),
            "bicim": str(plan.get("format") or ""), "genislik": plan.get("width"), "yukseklik": plan.get("height"),
            "dil": str(plan.get("language") or ""), "hedef_sure_s": plan.get("target_duration_s"),
            "tahmin": {k: _sayi(est.get(k)) for k in ("images", "tts", "music", "llm")}, "tahmin_usd": round(total, 4),
            "llm_usd": _sayi(plan.get("llm_spent_usd")) or 0.0, "sahte": plan.get("sahte") is True}


def kart_adi(item, n):
    return f"{item['zaman'][:10]}-{item['proje']}-{TUR}-{item['id'][-6:]}-{n}.md"


def _quote(text, limit, cfg="tr"):
    lines = [ozet._veri(line, 600) for line in str(text or "").strip().splitlines() if line.strip()]
    text = "\n".join(lines)[:limit] or dil.t("(metin yok)", cfg)
    return "\n".join("> " + line for line in text.splitlines())


def kart_metni(cfg, durum_dir, item, now):
    """The text of the studio card (a pending Kararlar note, tur studyo-senaryo), in the office's display language. The
    engine's (model-written) text is data: quoted line by line through ozet._veri."""
    a = ayar(cfg) or {"video_usd": VARSAYILAN["video_usd"], "aylik_usd": VARSAYILAN["aylik_usd"]}
    p = item["plan"]
    n = int(item.get("plan_turu") or 1)
    ay = ay_harcanan(cfg, durum_dir, now)
    lines = [f"{K.TAGS}: [{names.TAGS.OFFICE}, {names.TAGS.DECISION}, {names.TAGS.STUDIO}]"]
    for key, value in ((K.PROJECT, item["proje"]), (K.STATUS, names.CARD_STATUS.PENDING), (K.KIND, TUR),
                       (K.ASKED, _stamp(now)), (K.STUDIO, item["id"]), (K.PLAN_ROUND, str(n)),
                       (K.ESTIMATE_USD, f"{p['tahmin_usd']:.4f}"), (K.MONTH_SPENT_USD, f"{ay:.4f}"),
                       (K.MONTHLY_CAP_USD, f"{a['aylik_usd']:.2f}"), (K.VIDEO_CAP_USD, f"{a['video_usd']:.2f}"),
                       (K.FAKE, names.YESNO.YES if item.get("sahte") else names.YESNO.NO)):
        jobs._set_line(lines, key, value)
    lang = dil.kod(cfg)
    para = (dil.t("Deneme (sahte): hiçbir şey harcanmaz, görüntü ve sesler yer tutucudur.", cfg) if item.get("sahte")
            else dil.t("Onaylarsan GERÇEK PARA harcanır (OpenAI / ElevenLabs): tahmini ~{usd}.", cfg,
                       usd=_usd(p["tahmin_usd"])))
    soru = dil.t("{proje} için '{tur}' videosunun senaryosu hazır ({bicim}). Üretilsin mi? {para}", cfg,
                 proje=item["proje"], tur=item["tur"], bicim=item["bicim"], para=para)
    if n > 1:
        soru += dil.t(" (Senaryo {n}. kez yeniden yazıldı.)", cfg, n=n - 1)
    t = p.get("tahmin") or {}
    tahmin = [dil.t("- Görseller: {usd}", cfg, usd=_usd(t.get("images"))),
              dil.t("- Seslendirme: {usd}", cfg, usd=_usd(t.get("tts"))),
              dil.t("- Müzik: {usd}", cfg, usd=_usd(t.get("music"))),
              dil.t("- Senaryo (LLM): {usd}", cfg, usd=_usd(t.get("llm"))),
              dil.t("- **Toplam tahmin: ~{usd}** (video başına sınır {sinir})", cfg, usd=_usd(p["tahmin_usd"]),
                    sinir=_usd(a["video_usd"])),
              dil.t("- Bu ay harcanan gerçek para: {ay} / {aylik} (bu video ile ~{sonra})", cfg, ay=_usd(ay),
                    aylik=_usd(a["aylik_usd"]), sonra=_usd(ay + p["tahmin_usd"]))]
    if item.get("sahte"):
        tahmin.append(dil.t("- Bu bir deneme: tahmin gösterilir ama hiçbir şey harcanmaz.", cfg))
    senaryo = [dil.t("Başlık: {baslik}", cfg, baslik=p.get("baslik") or "—"),
               dil.t("Biçim: {bicim} ({en}x{boy}), dil: {dil}, hedef süre: {sure} sn, {n} sahne", cfg,
                     bicim=p.get("bicim") or item["bicim"], en=p.get("genislik"), boy=p.get("yukseklik"),
                     dil=p.get("dil") or "—", sure=p.get("hedef_sure_s") or "—", n=p.get("sahne_sayisi"))]
    if p.get("kanca"):
        senaryo.append(dil.t("Açılış: {metin}", cfg, metin=p["kanca"]))
    senaryo += ["", p.get("senaryo") or ""]
    sahneler = "\n".join(f"{s['sira']}. {ozet._veri(s['metin'], 1500)}" for s in p.get("sahneler") or [])
    kalan = MAX_PLAN_TURU - n
    ne_olur = [dil.t("- \"Onaylıyorum\" / \"evet\": video üretilir (görsel, ses, müzik, kurgu); bitince sayfadaki Stüdyo "
                     "panelinde izlenir. YouTube'a yüklenmez.", cfg),
               dil.t("- \"Hayır\": istek kapanır, üretim yapılmaz.", cfg)]
    ne_olur.append(dil.t("- Başka bir cevap (ör. \"daha kısa olsun, girişte soru sor\"): senaryo bu notla yeniden "
                         "yazılır (kalan hak: {n}).", cfg, n=kalan) if kalan > 0 else
                   dil.t("- Başka bir cevap: yeniden yazma hakkı kalmadı; istek kapanır.", cfg))
    body = ("# " + dil.t("Video senaryosu — {baslik}", cfg, baslik=ozet._veri(p.get("baslik") or item["konu"], 120)) +
            "\n\n"
            f"## {names.HEADINGS.QUESTION}\n> {ozet._veri(soru, 900)}\n\n"
            f"## {names.label('SCRIPT', lang)}\n{_quote(chr(10).join(senaryo), 14000, cfg)}\n\n"
            f"## {names.label('SCENES', lang)}\n{sahneler or dil.t('(sahne yok)', cfg)}\n\n"
            f"## {names.label('ESTIMATE', lang)}\n" + "\n".join(tahmin) + "\n\n"
            f"## {names.label('WHAT_HAPPENS', lang)}\n" + "\n".join(ne_olur) + "\n\n"
            f"## {names.HEADINGS.RELATED_PAGES}\n- [[{_ofis_klasoru(cfg)}/README]]\n")
    return jobs.render(lines, body)


def _kart_yaz(vault, name, text):
    """Writes the card once (a card that exists already, perhaps answered, is never overwritten — in any spelling of
    the decisions folder)."""
    for d in names.dirs(names.VAULT_DIRS.DECISIONS, "vault_dirs"):
        path = os.path.join(vault, d, name)
        if os.path.lexists(path):
            if os.path.islink(path) or not os.path.isfile(path):
                raise OSError(f"{d}/{name} is not a plain file")
            return False
    folder = os.path.join(vault, names.VAULT_DIRS.DECISIONS)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name)
    jobs._write_atomic(path, text)
    return True


# --- the report note ---

def _kisa(item):
    raw = str(item.get("konu") or "")
    ascii_ = unicodedata.normalize("NFKD", raw.translate(FOLD)).encode("ascii", "ignore").decode().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_).strip("-")[:30].strip("-")
    return f"{slug or 'video'}-{item['id'][-4:]}"


def not_adi(item, gun):
    return f"{NOT_ONEK}{gun}-{item['proje']}-{_kisa(item)}"


DURUM_METNI = {S.READY: dil.N_("hazır"), S.FAILED: dil.N_("üretilemedi"), S.REFUSED: dil.N_("reddedildi")}


def durum_adi(durum):
    """A stored request state -> its names.STUDIO_STATUS write form (the note's `durum`, `cevapla`'s output)."""
    return names.canon(names.STUDIO_STATUS, durum)


def not_metni(item, plan_usd, uretim_usd, cfg="tr"):
    """The request's report note (OFIS/Studyo/Studyo-…), in cfg's display language (bin/dil.py kod; a Turkish note is
    unchanged). Nothing reads its body back: the request's own record is the server's state."""
    p = item.get("plan") or {}
    s = item.get("sonuc") or {}
    lang = dil.kod(cfg)
    durum = DURUM_METNI.get(item.get("durum"))
    durum = dil.t(durum, cfg) if durum else item.get("durum") or ""
    out = [f"---\n{K.TAGS}: [{names.TAGS.OFFICE}, {names.TAGS.STUDIO}]\n{K.KIND}: {names.KIND.STUDIO}\n"
           f"{K.PROJECT}: {item['proje']}\n{K.STATUS}: {durum_adi(item.get('durum'))}\n"
           f"{K.DATE}: {item['gun']}\n{K.SPEND_USD}: {plan_usd + uretim_usd:.4f}\n{K.FAKE}: "
           f"{names.YESNO.YES if item.get('sahte') else names.YESNO.NO}\n---\n",
           f"# Video — {ozet._veri(p.get('baslik') or item.get('konu'), 120)}\n",
           dil.t("> Bu notu ofis sunucusu yazar; senaryo metni videoGenerator'ın (bir dil modelinin) çıktısıdır, veri "
                 "olarak alıntılanır. Elle düzenlenmez.", cfg) + "\n"]
    istek = [dil.t("- Proje: {proje} · içerik türü: {tur} · biçim: {bicim}", cfg, proje=item["proje"],
                   tur=ozet._veri(item.get("tur"), 40), bicim=item.get("bicim")),
             dil.t("- Konu: {konu}", cfg, konu=ozet._veri(item.get("konu"), MAX_KONU + 20)),
             dil.t("- Not: {not_}", cfg, not_=ozet._veri(item.get("not"), MAX_NOT + 20) if item.get("not")
                   else dil.t("yok", cfg)),
             dil.t("- İstendi: {zaman} · {tur}", cfg, zaman=item.get("zaman", "").replace("T", " "),
                   tur=dil.t("deneme (sahte, para harcanmaz)", cfg) if item.get("sahte")
                   else dil.t("gerçek üretim", cfg))]
    for i, n in enumerate(item.get("notlar") or [], 1):
        istek.append(dil.t("- Düzeltme {i} ({sahip_in} cevabı): {metin}", cfg, i=i, sahip_in=sahip.dilde("in", cfg),
                           metin=ozet._veri(n, MAX_NOT + 20)))
    out.append(f"## {dil.t('İstek', cfg)}\n\n" + "\n".join(istek) + "\n")
    sonuc = [dil.t("- Durum: **{durum}**", cfg, durum=durum)]
    if item.get("neden"):
        sonuc.append(dil.t("- Neden: {neden}", cfg, neden=ozet._veri(item["neden"], 400)))
    if item.get("durum") == S.READY:
        sonuc.append(dil.t("- Video: {sure} sn, {en}x{boy} — sunucuda {yol}; ofis sayfasının Stüdyo panelinde izlenir. "
                           "YouTube'a yüklenmedi (v2).", cfg, sure=s.get("sure_s") or "—", en=s.get("genislik"),
                           boy=s.get("yukseklik"), yol=f"{names.STATE_DIRS.ROOT}/{STATE_DIR}/{item['id']}/{VIDEO}"))
    out.append(f"## {names.HEADINGS.RESULT}\n\n" + "\n".join(sonuc) + "\n")
    out.append(f"## {dil.t('Harcama (gerçek para: OpenAI / ElevenLabs)', cfg)}\n\n"
               + dil.t("- Senaryo: {plan} · üretim: {uretim} · toplam: **{toplam}**", cfg, plan=_usd(plan_usd),
                       uretim=_usd(uretim_usd), toplam=_usd(plan_usd + uretim_usd)) + "\n"
               + dil.t("- Son tahmin: {usd}", cfg, usd=_usd(p.get("tahmin_usd")))
               + (dil.t(" · deneme: hiçbir şey harcanmadı", cfg) if item.get("sahte") else "") + "\n")
    if p:
        sahneler = "\n".join(f"{x['sira']}. {ozet._veri(x['metin'], 1500)}" for x in p.get("sahneler") or [])
        out.append(f"## {names.label('SCRIPT', lang)}\n\n" + _quote(p.get("senaryo"), 14000, cfg) + "\n\n"
                   + (sahneler or "") + "\n")
    kartlar = [k for k in item.get("kartlar") or [] if isinstance(k, str)]
    if kartlar:
        out.append(f"## {dil.t('Kartlar', cfg)}\n\n" + "\n".join(f"- {ozet._link(k)}" for k in kartlar) + "\n")
    return "\n".join(out)


def _not_yaz(vault, item, text):
    folder = os.path.join(vault, FOLDER)
    if os.path.islink(folder) or (os.path.lexists(folder) and not os.path.isdir(folder)):
        raise OSError(f"the office folder's {FOLDER} is not a plain folder")
    os.makedirs(folder, exist_ok=True)
    target = os.path.join(folder, f"{item['not_adi']}.md")
    if os.path.islink(target):
        raise OSError("the note is a link")
    jobs._write_atomic(target, text)


# --- the CEO notices (the display language, bin/dil.py) ---

def _ek(cfg):
    """The owner's name with its suffixes in the display language (bin/sahip.py; English: the bare name / "Name's")."""
    return {"e": sahip.e(cfg), "in": sahip.in_(cfg)}


def bildirim_kart(cfg, durum_dir, item, now):
    a = ayar(cfg) or {"video_usd": VARSAYILAN["video_usd"], "aylik_usd": VARSAYILAN["aylik_usd"]}
    p = item["plan"]
    ek = _ek(cfg)
    head = dil.t("{proje} için video senaryosu hazır ({tur}, {bicim}). Tahmini gerçek para harcaması ~{tahmin} (video "
                 "sınırı {video}; bu ay {ay} / {aylik}). Karar kartı: [[{kart}]].", cfg, proje=item["proje"],
                 tur=item["tur"], bicim=item["bicim"], tahmin=_usd(p["tahmin_usd"]), video=_usd(a["video_usd"]),
                 ay=_usd(ay_harcanan(cfg, durum_dir, now)), aylik=_usd(a["aylik_usd"]), kart=item["kart"][:-3])
    if item.get("sahte"):
        head += " " + dil.t("Bu bir deneme (sahte): hiçbir şey harcanmaz.", cfg)
    tail = dil.t("{sahip_e} kartın beklediğini tek satırla söyle. Üretim yalnızca {sahip_in} kartta onayıyla başlar; "
                 "onu sen veremezsin. Başlık:", cfg, sahip_e=ek["e"], sahip_in=ek["in"])
    return f"{SYSTEM_PREFIX}{head}\n{tail}\n> {ozet._veri(p.get('baslik') or item['konu'], 200)}"


def bildirim_hazir(cfg, durum_dir, item, now):
    a = ayar(cfg) or {"aylik_usd": VARSAYILAN["aylik_usd"]}
    s = item.get("sonuc") or {}
    ek = _ek(cfg)
    head = dil.t("{proje} videosu hazır ({bicim}, {sure} sn). Gerçek para harcaması {usd} (bu ay {ay} / {aylik}). Not: "
                 "[[{not_}]].", cfg, proje=item["proje"], bicim=item["bicim"], sure=s.get("sure_s") or "—",
                 usd=_usd(harcanan(durum_dir, item_id=item["id"])), ay=_usd(ay_harcanan(cfg, durum_dir, now)),
                 aylik=_usd(a["aylik_usd"]), not_=item["not_adi"])
    if item.get("sahte"):
        head += " " + dil.t("Bu bir deneme (sahte): hiçbir şey harcanmadı.", cfg)
    tail = dil.t("{sahip_e} iki cümleyle söyle; video ofis sayfasının Stüdyo panelinde izlenir. YouTube'a yükleme yok "
                 "(v2). Başlık:", cfg, sahip_e=ek["e"])
    return f"{SYSTEM_PREFIX}{head}\n{tail}\n> {ozet._veri((item.get('plan') or {}).get('baslik') or item['konu'], 200)}"


def bildirim_basarisiz(cfg, durum_dir, item, now):
    ek = _ek(cfg)
    head = dil.t("{proje} videosu üretilemedi ({asama}). Harcanan gerçek para {usd}. Not: [[{not_}]].", cfg,
                 proje=item["proje"], asama=dil.t("senaryo", cfg) if item.get("asama") == "plan" else dil.t("üretim", cfg),
                 usd=_usd(harcanan(durum_dir, item_id=item["id"])), not_=item["not_adi"])
    tail = dil.t("{sahip_e} bildir ve nasıl devam edileceğini sor; yeniden denemek yeni bir istek ister. Neden:", cfg,
                 sahip_e=ek["e"])
    return f"{SYSTEM_PREFIX}{head}\n{tail}\n> {ozet._veri(item.get('neden') or '—', 400)}"


def bildirim_sinir(cfg, durum_dir, item, now):
    ek = _ek(cfg)
    head = dil.t("{proje} video isteği sınır yüzünden reddedildi; üretim yapılmadı. Not: [[{not_}]].", cfg,
                 proje=item["proje"], not_=item["not_adi"])
    tail = dil.t("{sahip_e} bildir; sınırı değiştirmek {sahip_in} kararı (office.json studio), sen değiştirmezsin. Neden:",
                 cfg, sahip_e=ek["e"], sahip_in=ek["in"])
    return f"{SYSTEM_PREFIX}{head}\n{tail}\n> {ozet._veri(item.get('neden') or '—', 400)}"


# --- the worker ---

def _ps(pid, alan):
    """One `ps -o <alan>=` value of a live pid: "" when no such process, None when ps cannot be asked."""
    try:
        out = subprocess.run(["ps", "-o", f"{alan}=", "-p", str(pid)], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() if out.returncode == 0 else ""


def surec_kimligi(pid):
    """(start time, command line) of a live pid; ("", "") when it is gone; (None, None) when ps cannot tell."""
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 1:
        return "", ""
    baslangic = _ps(pid, "lstart")
    if baslangic is None:
        return None, None
    if not baslangic:
        return "", ""
    return baslangic, _ps(pid, "command") or ""


def motor_surec_mi(c):
    """True while the recorded engine process still runs: the same pid, the same start time (not a reused pid after
    a restart or reboot) and the engine's jar on its command line. ps unavailable = assumed running (never a second
    spend); the adopted process's timeout still ends it."""
    baslangic, komut = surec_kimligi(c.get("pid"))
    if baslangic is None:
        return True
    if not baslangic:
        return False
    if c.get("baslangic") and baslangic != c["baslangic"]:
        return False
    return not c.get("jar") or c["jar"] in komut


def motoru_durdur(pid, wait=5.0):
    """SIGTERM to the engine's process group, then SIGKILL if it is still there after `wait` seconds."""
    for sig in (signal.SIGTERM, signal.SIGKILL):
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(pid, sig)
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return
            except PermissionError:
                break
            time.sleep(0.1)


ZAMAN_PAYI_S = 120  # an adopted engine is stopped this long after its own timeout
PLAN_REZERV = 0.05  # the plan's reservation until its real LLM spend is known


def _is_basladi(out):
    """True once the engine created its job (work/<job>/job.json is saved before any paid call): from then on a
    production without a result may have spent, so its reservation stays."""
    return bool(glob.glob(os.path.join(out, "work", "*", "job.json")))


class StudyoIsci:
    """The server's one studio thread: plans, cards, productions (one engine process at a time), notes and notices.
    The single writer of OFIS/Studyo and of the studio cards."""

    def __init__(self, cfg, durum_dir, ceo, now=None, log=None, stop_event=None):
        self.cfg = cfg  # a callable: ofis.json as it is now
        self.durum_dir = durum_dir
        self.ceo = ceo
        self.now = now
        self.log = log or (lambda line: None)
        self.stop_event = stop_event or threading.Event()
        self.calisan = None  # the id whose engine process this object runs now
        self._logged = set()

    def _say(self, key, line):
        if key not in self._logged:
            self._logged.add(key)
            self.log(line)

    def _simdi(self, cfg):
        return _naive(self.now() if self.now else None, cfg)

    def _guncelle(self, item_id, **fields):
        """Re-reads the record under the lock, applies fields and saves; returns the record (None if gone)."""
        with kilit(self.durum_dir):
            item = yukle(self.durum_dir, item_id)
            if item is None:
                return None
            item.update(fields)
            item["guncellendi"] = _stamp(self._simdi(self.cfg()))
            _kaydet(self.durum_dir, item)
            return item

    def kontrol(self):
        """One pass: at most one engine step, then the notes and notices of every record. Returns the ids touched."""
        cfg = self.cfg()
        if not os.path.isdir(_root(self.durum_dir)):
            return []
        touched = []
        items = liste(self.durum_dir)
        for item in items:
            if item.get("durum") == S.SCRIPT and self._adim_mumkun(cfg, item):
                self._planla(cfg, item)
                touched.append(item["id"])
                break
            if item.get("durum") == S.PRODUCING and self._adim_mumkun(cfg, item):
                self._uret(cfg, item)
                touched.append(item["id"])
                break
        vault = _vault(cfg)
        for item in liste(self.durum_dir):
            if self._bitir(cfg, vault, item):
                touched.append(item["id"])
        return touched

    def _adim_mumkun(self, cfg, item):
        """False while an engine process of this record still runs (ours, or one a previous server left running).
        An adopted process is checked by its identity (pid + start time + jar) and stopped once it outlived its own
        timeout plus ZAMAN_PAYI_S; then the step goes on (a production without a result is never started again)."""
        c = item.get("calisiyor") or {}
        if not c:
            return True
        if self.calisan == item["id"]:
            return False
        if not motor_surec_mi(c):
            return True
        basladi = _ts(c.get("basladi"))
        limit = c.get("zaman_asimi") if isinstance(c.get("zaman_asimi"), int) else VARSAYILAN["zaman_asimi_s"]
        if basladi is None or (self._simdi(cfg) - basladi).total_seconds() > limit + ZAMAN_PAYI_S:
            if c.get("jar") and c.get("baslangic"):  # stopped only when its identity was recorded and still matches
                motoru_durdur(c["pid"])
                self.log(f"ofis: stüdyo motoru zaman aşımında durduruldu ({item['id']}, pid {c['pid']})")
            return True
        return False

    # the plan
    def _planla(self, cfg, item):
        a = ayar(cfg)
        if a is None:
            return  # switched off: the request waits (nothing is spent)
        n = int(item.get("plan_turu") or 1)
        folder = _item_dir(self.durum_dir, item["id"])
        out = os.path.join(folder, f"plan-{n}")
        now = self._simdi(cfg)
        plan = _okunan_json(os.path.join(out, "plan.json"))
        if plan is None:
            if (item.get("calisiyor") or {}).get("asama") == "plan" and (item["calisiyor"].get("tur") == n) and \
                    item["calisiyor"].get("deneme", 0) >= 2:
                self._son(item["id"], S.FAILED, "senaryo iki kez yarıda kaldı (sunucu yeniden başladı)", "plan")
                return
            if os.path.lexists(out):
                if os.path.islink(out) or not os.path.isdir(out):
                    self._son(item["id"], S.FAILED, "senaryo klasörü geçersiz", "plan")
                    return
                shutil.rmtree(out)  # a plan cut by a restart: planned again (an LLM call of a few cents)
            if not item.get("sahte"):
                with kilit(self.durum_dir):
                    # the reservation first: a plan that dies without its plan.json still counts (fail closed)
                    if deger(self.durum_dir, anahtar(item, n)) < PLAN_REZERV:
                        defter_yaz(self.durum_dir, anahtar(item, n), item, "rezerv", PLAN_REZERV, False, now)
            req_name = f"istek-{n}.json"
            _yaz_atomik(folder, req_name, json.dumps(motor_istegi(item), ensure_ascii=False, indent=1))
            argv = ["studio-plan", os.path.join(folder, req_name), "--out", out] + (["--sahte"] if item.get("sahte")
                                                                                      else [])
            deneme = int((item.get("calisiyor") or {}).get("deneme", 0)) + 1 \
                if (item.get("calisiyor") or {}).get("tur") == n else 1
            rc, neden = self._calistir(cfg, a, item, "plan", n, argv, min(a["zaman"], PLAN_ZAMAN_S), deneme)
            plan = _okunan_json(os.path.join(out, "plan.json"))
            if plan is None or rc != 0:
                self._son(item["id"], S.FAILED, neden or f"senaryo yazılamadı (motor çıkış kodu {rc})", "plan")
                return
        ozet_ = plan_ozeti(plan)
        if ozet_ is None:
            self._son(item["id"], S.FAILED, "motorun senaryo dosyası okunamadı", "plan")
            return
        if ozet_["sahte"] != bool(item.get("sahte")):
            self._son(item["id"], S.FAILED, "motorun senaryosu istenen kipte değil (sahte / gerçek)", "plan")
            return
        with kilit(self.durum_dir):
            fresh = yukle(self.durum_dir, item["id"])
            if fresh is None or fresh.get("durum") != S.SCRIPT or int(fresh.get("plan_turu") or 1) != n:
                return
            defter_yaz(self.durum_dir, anahtar(fresh, n), fresh, "plan", ozet_["llm_usd"], fresh.get("sahte"), now)
            fresh.update(plan=ozet_, calisiyor={}, guncellendi=_stamp(now),
                         plan_llm={**(fresh.get("plan_llm") or {}), str(n): 0.0 if fresh.get("sahte")
                                   else ozet_["llm_usd"]})
            ok, neden, _ = sinir_kontrolu(cfg, self.durum_dir, fresh, now)
            if not ok:
                fresh.update(durum=S.REFUSED, neden=neden, neden_turu="sinir", asama="plan")
                _kaydet(self.durum_dir, fresh)
                return
            name = kart_adi(fresh, n)
            text = kart_metni(cfg, self.durum_dir, fresh, now)
            _kaydet(self.durum_dir, fresh)
        vault = _vault(cfg)
        try:
            _kart_yaz(vault, name, text)
        except OSError as e:
            self._say(f"kart-{item['id']}-{n}", f"ofis: stüdyo kartı yazılamadı ({item['id']}): {type(e).__name__}")
            return  # tried again on the next pass
        with kilit(self.durum_dir):
            fresh = yukle(self.durum_dir, item["id"])
            if fresh is None or fresh.get("durum") != S.SCRIPT or int(fresh.get("plan_turu") or 1) != n:
                return
            fresh.update(durum=S.AWAITING_APPROVAL, kart=name, kartlar=(fresh.get("kartlar") or []) + [name],
                         guncellendi=_stamp(now))
            _kaydet(self.durum_dir, fresh)
        self.log(f"ofis: stüdyo kartı yazıldı: {name}")

    # the production
    def _uret(self, cfg, item):
        a = ayar(cfg)
        if a is None:
            return
        now = self._simdi(cfg)
        n = int(item.get("plan_turu") or 1)
        out = os.path.join(_item_dir(self.durum_dir, item["id"]), f"plan-{n}")
        sonuc_yolu = os.path.join(out, "sonuc.json")
        c = item.get("calisiyor") or {}
        if c.get("asama") == "uretim" and self.calisan != item["id"]:
            # a production a previous server started and that is gone now: never started again by itself; its
            # reservation stays in the ledger unless the engine's result (or its never-started job) says otherwise
            sonuc = _okunan_json(sonuc_yolu)
            if sonuc is None or sonuc.get("plan_sha256") is None:
                self._sonucu_isle(cfg, item, out, None, -1, "üretim yarıda kaldı (sunucu yeniden başladı ya da motor "
                                  "durduruldu); yeniden denemek yeni bir istek ister")
                return
            self._sonucu_isle(cfg, item, out, sonuc, 0 if sonuc.get("status") == "ok" else 1, "")
            return
        with kilit(self.durum_dir):
            fresh = yukle(self.durum_dir, item["id"])
            if fresh is None or fresh.get("durum") != S.PRODUCING:
                return
            ok, neden, max_usd = sinir_kontrolu(cfg, self.durum_dir, fresh, now)
            if ok and max_usd <= 0:
                ok, neden = False, "bu ay için kalan stüdyo sınırı yok"
            if not ok:
                fresh.update(durum=S.REFUSED, neden=neden, neden_turu="sinir", asama="uretim",
                             guncellendi=_stamp(now))
                _kaydet(self.durum_dir, fresh)
                return
            key = anahtar(fresh, n)
            oncesi = deger(self.durum_dir, key)  # this folder's plan (the engine's total includes it)
            if not fresh.get("sahte"):
                # the reservation first: whatever happens to the engine, the month counts the most it may spend
                defter_yaz(self.durum_dir, key, fresh, "rezerv", max(max_usd, oncesi), False, now)
            fresh.update(uretim_oncesi_usd=oncesi, guncellendi=_stamp(now))
            _kaydet(self.durum_dir, fresh)
        if os.path.lexists(sonuc_yolu):
            with contextlib.suppress(OSError):
                os.unlink(sonuc_yolu)  # an old result of this folder must not be read as this run's
        argv = ["studio-produce", out, "--max-usd", f"{max_usd:.2f}"] + (["--sahte"] if item.get("sahte") else [])
        rc, neden = self._calistir(cfg, a, item, "uretim", n, argv, a["zaman"], 1, max_usd=max_usd)
        sonuc = _okunan_json(sonuc_yolu)
        self._sonucu_isle(cfg, item, out, sonuc, rc, neden)

    def _sonucu_isle(self, cfg, item, out, sonuc, rc, neden):
        now = self._simdi(cfg)
        with kilit(self.durum_dir):
            item = yukle(self.durum_dir, item["id"]) or item
            key = anahtar(item)
            oncesi = item.get("uretim_oncesi_usd")
            if not isinstance(oncesi, (int, float)):  # no reservation was made: the folder's value is its plan
                oncesi = deger(self.durum_dir, key)
            total = _sayi(sonuc.get("total_usd")) if isinstance(sonuc, dict) else None
            if total is not None:
                # the engine's cumulative total of this folder replaces the reservation (never below its plan)
                defter_yaz(self.durum_dir, key, item, "uretim", max(total, oncesi), bool(item.get("sahte")), now)
            elif not item.get("sahte") and not _is_basladi(out):
                # no result and the engine never created its job: nothing beyond the plan was spent
                defter_yaz(self.durum_dir, key, item, "uretim", oncesi, False, now)
            # else: no result after the job started — the reservation stays (fail closed)
        status = sonuc.get("status") if isinstance(sonuc, dict) else None
        if status == "ok" and rc == 0:
            video = self._video_kopyala(item, out, sonuc)
            if video is None:
                self._son(item["id"], S.FAILED, "motor videoyu bildirdi ama dosya kullanılamadı", "uretim")
                return
            self._son(item["id"], S.READY, "", "uretim", sonuc={
                "sure_s": round(_sayi(sonuc.get("duration_s")) or 0.0, 1), "genislik": sonuc.get("width"),
                "yukseklik": sonuc.get("height"), "usd": _sayi(sonuc.get("total_usd")) or 0.0,
                "bitti": str(sonuc.get("finished_at") or "")[:40]}, video=True)
            return
        if status == "refused" or rc == 2:
            reason = str((sonuc or {}).get("reason") or "motor sınırı aştığı için üretmedi")
            self._son(item["id"], S.REFUSED, f"motor reddetti: {reason[:300]}", "uretim", neden_turu="sinir")
            return
        reason = neden or str((sonuc or {}).get("reason") or "") or f"motor hata verdi (çıkış kodu {rc})"
        self._son(item["id"], S.FAILED, reason[:400], "uretim")

    def _video_kopyala(self, item, out, sonuc):
        """Copies the engine's mp4 (only a regular .mp4 file inside the plan folder) to durum/studyo/<id>/video.mp4."""
        src = sonuc.get("video_path")
        if not isinstance(src, str) or not src.endswith(".mp4"):
            return None
        real, base = os.path.realpath(src), os.path.realpath(out)
        if os.path.commonpath([real, base]) != base or not os.path.isfile(real):
            return None
        if os.path.getsize(real) > MAX_VIDEO_BAYT or os.path.getsize(real) == 0:
            return None
        folder = _item_dir(self.durum_dir, item["id"])
        fd, tmp = tempfile.mkstemp(prefix=".video.", suffix=".tmp", dir=folder)
        os.close(fd)
        try:
            shutil.copyfile(real, tmp)
            os.chmod(tmp, 0o600)
            os.replace(tmp, os.path.join(folder, VIDEO))
        except OSError:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            return None
        return os.path.join(folder, VIDEO)

    def _son(self, item_id, durum, neden, asama, neden_turu="", **fields):
        """The step's outcome. A request closed meanwhile (`ofis.py studyo iptal`) keeps its final state."""
        with kilit(self.durum_dir):
            item = yukle(self.durum_dir, item_id)
            if item is None:
                return None
            if item.get("durum") in FINAL:
                item["calisiyor"] = {}
            else:
                item.update(durum=durum, neden=neden, asama=asama, calisiyor={},
                            neden_turu=neden_turu or ("" if durum == S.READY else "hata"), **fields)
            item["guncellendi"] = _stamp(self._simdi(self.cfg()))
            _kaydet(self.durum_dir, item)
            return item

    def _calistir(self, cfg, a, item, asama, n, args, timeout, deneme, max_usd=None):
        """Runs one engine command: (exit code, "" | a reason). The pid, its start time and the jar are recorded
        before the wait (an adopted process is recognised by them). The engine's own monthly cap is set to the
        office's (BUDGET_MONTHLY_USD, unless the environment already asks for less)."""
        jar = motor_jar(a["motor"])
        if jar is None:
            return 1, "motor bulunamadı (videoGenerator'da target/*.jar yok; önce derlenmeli)"
        if re.search(r"[\x00-\x1f\x7f]", self.durum_dir):
            return 1, "durum klasörünün yolunda denetim karakteri var"
        nice = shutil.which("nice")
        argv = ([nice, "-n", "10"] if nice else []) + [a["java"], "-jar", jar] + args
        env = dict(os.environ)
        try:
            mevcut = float(env.get("BUDGET_MONTHLY_USD") or "inf")
        except ValueError:
            mevcut = float("inf")
        env["BUDGET_MONTHLY_USD"] = f"{min(mevcut, a['aylik_usd']):.2f}"
        folder = _item_dir(self.durum_dir, item["id"])
        log_path = os.path.join(folder, f"motor-{asama}-{n}.log")
        with contextlib.suppress(OSError):
            if os.path.getsize(log_path) > MAX_GUNLUK_BAYT:
                os.unlink(log_path)
        self.calisan = item["id"]
        try:
            fd = os.open(log_path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
            with os.fdopen(fd, "ab") as logf:
                try:
                    proc = subprocess.Popen(argv, cwd=a["motor"], stdin=subprocess.DEVNULL, stdout=logf,
                                            stderr=subprocess.STDOUT, start_new_session=True, env=env)
                except OSError as e:
                    return 1, f"motor başlatılamadı ({type(e).__name__})"
                try:
                    baslangic, _ = surec_kimligi(proc.pid)
                    self._guncelle(item["id"], calisiyor={
                        "asama": asama, "tur": n, "pid": proc.pid, "deneme": deneme, "max_usd": max_usd,
                        "basladi": _stamp(self._simdi(cfg)), "baslangic": baslangic or "", "jar": jar,
                        "zaman_asimi": int(timeout)})
                    self.log(f"ofis: stüdyo motoru çalışıyor ({item['id']}, {asama}, pid {proc.pid})")
                    deadline = time.monotonic() + timeout
                    while True:
                        try:
                            return proc.wait(timeout=1), ""
                        except subprocess.TimeoutExpired:
                            pass
                        stopping = self.stop_event.is_set()
                        if stopping or time.monotonic() > deadline:
                            self._oldur(proc)
                            return -1, ("sunucu kapanırken motor durduruldu" if stopping else
                                        f"zaman aşımı ({timeout} sn)")
                except BaseException:
                    self._oldur(proc)  # never an engine nobody tracks
                    raise
        finally:
            self.calisan = None

    @staticmethod
    def _oldur(proc):
        for sig, wait in ((signal.SIGTERM, 10), (signal.SIGKILL, 5)):
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(proc.pid, sig)
            try:
                proc.wait(timeout=wait)
                return
            except subprocess.TimeoutExpired:
                continue

    # final records: the note, then the one notice
    def _bitir(self, cfg, vault, item):
        durum = item.get("durum")
        bild = item.get("bildirimler") or {}
        n = int(item.get("plan_turu") or 1)
        if durum == S.AWAITING_APPROVAL and not bild.get(f"kart-{n}"):
            self._bildir(cfg, item, f"kart-{n}", bildirim_kart)
            return False
        if durum not in FINAL:
            return False
        wrote = False
        if not item.get("not_yazildi"):
            now = self._simdi(cfg)
            with kilit(self.durum_dir):
                item = yukle(self.durum_dir, item["id"]) or item
                if not item.get("gun"):
                    item["gun"] = now.strftime("%Y-%m-%d")
                    item["not_adi"] = not_adi(item, item["gun"])
                    _kaydet(self.durum_dir, item)
                # the scripts' LLM (per round, from the record) and the rest of this request's real money
                plan_usd = 0.0 if item.get("sahte") else sum(
                    float(v) for v in (item.get("plan_llm") or {}).values() if isinstance(v, (int, float)))
                uretim_usd = harcanan(self.durum_dir, item_id=item["id"]) - plan_usd
            try:
                _not_yaz(vault, item, not_metni(item, round(plan_usd, 6), round(max(uretim_usd, 0.0), 6), cfg))
            except OSError as e:
                self._say(f"not-{item['id']}", f"ofis: stüdyo notu yazılamadı ({item['id']}): {type(e).__name__}")
                return False
            item = self._guncelle(item["id"], not_yazildi=True) or item
            wrote = True
        kind = {S.READY: "hazir", S.FAILED: "basarisiz"}.get(durum) or \
            ("sinir" if durum == S.REFUSED and item.get("neden_turu") == "sinir" else None)
        if kind and not (item.get("bildirimler") or {}).get(kind):
            builder = {"hazir": bildirim_hazir, "basarisiz": bildirim_basarisiz, "sinir": bildirim_sinir}[kind]
            self._bildir(cfg, item, kind, builder)
        return wrote

    def _bildir(self, cfg, item, kind, builder):
        try:
            text = builder(cfg, self.durum_dir, item, self._simdi(cfg))
            result = self.ceo.enqueue(text, f"studyo-{item['id']}-{kind}")
        except Exception as e:  # noqa: BLE001 — retried on the next pass
            self._say(f"bildir-{item['id']}-{kind}", f"ofis: stüdyo bildirimi kuyruğa alınamadı ({item['id']}): {e}")
            return
        if result in ("queued", "duplicate"):
            with kilit(self.durum_dir):
                fresh = yukle(self.durum_dir, item["id"])
                if fresh is not None:
                    fresh.setdefault("bildirimler", {})[kind] = True
                    _kaydet(self.durum_dir, fresh)

    def run(self, stop_event=None, interval=10):
        stop = stop_event or self.stop_event
        self.stop_event = stop
        while not stop.is_set():
            try:
                self.kontrol()
            except Exception as e:  # noqa: BLE001 — never stops the server
                self._say(f"hata-{type(e).__name__}", f"ofis: stüdyo hatası: {type(e).__name__}: {e}")
            stop.wait(interval)


# --- the owner's stop (`ofis.py studyo iptal <id>`, only on the owner's word) ---

def iptal(cfg, durum_dir, item_id, now=None, log=None):
    """Closes an open request: a running engine of it (recognised by pid + start time + jar) is stopped first, a
    waiting card is closed (`durum: iptal`). The ledger keeps what was recorded (the reservation or the real cost).
    The caller holds the job lock (bin/ofis.py), the same order as `cevapla`. Raises Refused."""
    now = _naive(now, cfg)
    with kilit(durum_dir):
        item = yukle(durum_dir, item_id) if gecerli_id(item_id) else None
        if item is None:
            raise Refused(f"böyle bir stüdyo isteği yok: {str(item_id)[:40]!r}")
        if item.get("durum") in FINAL:
            raise Refused(f"{item_id} zaten kapanmış ({item['durum']})")
        c = item.get("calisiyor") or {}
        durduruldu = False
        if c.get("pid") and c.get("jar") and c.get("baslangic") and motor_surec_mi(c):
            motoru_durdur(c["pid"])
            durduruldu = True
        kart = item.get("kart") if item.get("durum") == S.AWAITING_APPROVAL else ""
        item.update(durum=S.REFUSED, neden=f"{sahip.ad(cfg)} isteğiyle iptal edildi", neden_turu="sahip",
                    calisiyor={}, guncellendi=_stamp(now))
        _kaydet(durum_dir, item)
    if kart:
        for d in names.dirs(names.VAULT_DIRS.DECISIONS, "vault_dirs"):
            path = os.path.join(_vault(cfg), d, kart)
            if os.path.isfile(path) and not os.path.islink(path):
                with open(path, encoding="utf-8") as f:
                    lines, meta, body = jobs.parse(f.read())  # meta: any spelling read as the write form
                if names.canon(names.CARD_STATUS, meta.get(K.STATUS)) == names.CARD_STATUS.PENDING:
                    jobs._set_line(lines, K.STATUS, names.STATUS.CANCELLED)
                    jobs._write_atomic(path, jobs.render(lines, body))
                break
    if log:
        log(f"stüdyo isteği iptal edildi {item_id}" + (" (motor durduruldu)" if durduruldu else ""))
    return {"studyo": item_id, names.OUTPUT_KEYS.STATUS: S.REFUSED, "motor_durduruldu": durduruldu, "kart_kapandi": bool(kart)}


# --- read-only views ---

def video_yolu(durum_dir, item_id):
    """The request's video.mp4 (a regular file directly in its own folder), or None. Strict id; no link followed."""
    if not gecerli_id(item_id):
        return None
    root = os.path.realpath(_root(durum_dir))
    folder = os.path.join(root, item_id)
    path = os.path.join(folder, VIDEO)
    if os.path.islink(folder) or os.path.islink(path) or not os.path.isfile(path):
        return None
    if os.path.dirname(os.path.realpath(path)) != os.path.realpath(folder) or \
            os.path.commonpath([os.path.realpath(path), root]) != root:
        return None
    return path


def sayfa(cfg, durum_dir, now=None):
    """GET /api/studyo: the switch, the caps, this month's real spending and the newest requests (no paths)."""
    a = ayar(cfg)
    hata = False
    try:
        items = liste(durum_dir)[-SAYFA_SON:][::-1]
    except Exception:  # noqa: BLE001 — display only
        items = []
    try:
        istekler = [ozeti(it, durum_dir) for it in items]
        ay = ay_harcanan(cfg, durum_dir, now)
    except DefterHatasi:  # an untrusted ledger: no figures (every cap check refuses meanwhile)
        istekler, ay, hata = [{**ozeti(it), "harcanan_usd": None} for it in items], None, True
    cfg = _cfg(cfg)
    profiles = cfg.get(names.CONFIG.STUDIO_PROFILES)
    profiles = profiles if isinstance(profiles, dict) else {}
    return {"acik": a is not None, "sahte": bool(a and a["sahte"]),
            "video_usd": a["video_usd"] if a else VARSAYILAN["video_usd"],
            "aylik_usd": a["aylik_usd"] if a else VARSAYILAN["aylik_usd"], "ay_harcanan_usd": ay,
            "defter_hatasi": hata, "profilli_projeler": sorted(p for p in profiles if ayarlar.studyo_profili(cfg, p)),
            "istekler": istekler}


def durum_metni(cfg, durum_dir, now=None):
    """`ofis.py studyo durum`: a table of the newest requests and the month's real spending."""
    a = ayar(cfg)
    rows = [(it["studyo"], it["proje"], it["tur"], it["bicim"], it["durum"], _usd(it["tahmin_usd"])
             if it["tahmin_usd"] is not None else "—", _usd(it.get("harcanan_usd")), "sahte" if it["sahte"] else "",
             (it["baslik"] or it["konu"] or "")[:50]) for it in sayfa(cfg, durum_dir, now)["istekler"]]
    header = ("KİMLİK", "PROJE", "TÜR", "BİÇİM", "DURUM", "TAHMİN", "HARCANAN", "KİP", "BAŞLIK / KONU")
    widths = [max(len(str(r[i])) for r in rows + [header]) for i in range(len(header))]
    lines = ["  ".join(str(c).ljust(w) for c, w in zip(r, widths)).rstrip() for r in [header] + rows]
    if not rows:
        lines.append("(stüdyo isteği yok)")
    try:
        ay = _usd(ay_harcanan(cfg, durum_dir, now))
    except DefterHatasi as e:
        ay = f"okunamadı ({e}; sınır dolmuş sayılır)"
    lines.append(f"Bu ay gerçek para (OpenAI/ElevenLabs): {ay} / "
                 f"{_usd(a['aylik_usd'] if a else VARSAYILAN['aylik_usd'])} · video başına sınır "
                 f"{_usd(a['video_usd'] if a else VARSAYILAN['video_usd'])}" + ("" if a else " · stüdyo kapalı"))
    return "\n".join(lines) + "\n"
