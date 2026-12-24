"""Scheduled jobs (phase 6, ADR-002 "Zamanlanmış işler"): a job the server adds by itself at a local time of day.

Definitions are trusted server files, durum/zamanlanmis/<ad>.json, changed only through `ofis.py zamanla …`
(ekle, listele, durdur, devam, sil; project sessions are denied the command, see launch.DENIED_COMMANDS). A definition
holds the brief, the Kontrol with its sha256 (kontrol_ozet, checked before every run), the tier (model/effort only
when given explicitly, else the tier's current mapping), the approved budget (the default is fixed at `zamanla ekle`),
the time (saat, HH:MM local) and the weekdays (gunler: pzt sal car per cum cmt paz), the status (etkin, durduruldu,
kaldirildi — `sil` never deletes: the file and its history stay, the name is never reused) and the run state the
server keeps: son_slot (the last slot handled), acik_slot (a slot whose job is being added: crash recovery), kosular
(runs: slot, job, outcome), atlananlar (skipped slots and why), sayim_baslangic (failures before it do not count;
set by `devam`), son_hata (the last refused add), bildirilen (CEO notice keys sent). Every write is a temp file +
os.replace under the job lock (jobs.locked), so the CLI and the server never interleave.

The server's pass (Scheduler.run_once, called by the post office right before each dispatcher pass; deterministic, no
model call, local time):
- the latest slot at or before now (on an allowed weekday, not before the schedule was added or resumed) is due when
  it is after son_slot. Only that latest slot is ever looked at, so a computer that was off for days catches up at
  most once; a due slot more than 24 hours old is recorded as missed (kaçırıldı) and not run.
- never two open runs: when an earlier run's job (followed through an escalation, records `yukseltildi`) is not final,
  the slot is recorded as skipped (atlandı) and logged.
- the run is a normal `sirada` job added through ofis.add_job (Sıradakiler limit, server record, trusted Kontrol and
  brief) with grup = "<ad>-<YYYYMMDD-HHMM>" (so each run is reportable, bin/rapor.py) and `zamanlama: <ad>` on the
  note; the dispatcher starts it like any job. A refused add (e.g. "Sıradakiler dolu") leaves the slot due: it is
  retried every pass, logged and told to the CEO once per slot and reason.
- idempotent: the grup is a deterministic key per schedule and slot. acik_slot is written before the add; a slot
  whose key already names a job (a server record, or — after a crash between the note and its record — a note) is
  adopted instead of adding a second job, and its missing record / trusted Kontrol / trusted brief are written from
  the definition (never from the note).
- after MAX_FAILURES consecutive finished runs that ended tikandi or basarisiz (iptal and open runs neither count nor
  reset; bitti resets) the schedule pauses itself and the CEO gets one notice to ask the owner.
- a Kontrol whose digest no longer matches pauses the schedule (nothing runs) with one notice.
- the run's brief is the definition's with the Ar-Ge placeholders filled at add time (_run_brief: {{son_rapor}} = the
  last written report of the same title, {{projeler:a,b}} = those projects' descriptions; bin/arge.py).
The server also writes the display note OFIS/Zamanlanmis/<ad>.md (what, when, next run, last runs with links, paused
or not); it is display only and never read back. summaries() feeds the page.
"""
import hashlib
import json
import os
import re
from datetime import datetime, time, timedelta

import dil
import jobs
import kontrol
import launch
import names as nm  # `names` is this module's own function (the schedules' names)
import records
import sahip
import uyarilar

# Names (bin/names.py): the definition's fields that are brief fields (ad, proje, baslik, kontrol, katman, model,
# effort, saat, gunler, deneme, uzmanlik, api_kredisi and the nested brief) are written in the BRIEF_KEYS write form
# and read in any spelling (load: names.canon_brief, as bin/migrate_en.py rewrites them); the store-internal keys
# (durum, kontrol_ozet, butce_usd, kosular, son_slot, …) keep their names, the `durum` value is a SCHEDULE_STATUS.
B = nm.BRIEF_KEYS
K = nm.FM_KEYS
S = nm.STATUS
FOLDER = nm.STATE_DIRS.SCHEDULES  # durum/zamanlanmis/<ad>.json (written in the write form, read in every spelling)
NOTES = nm.VAULT_DIRS.SCHEDULES  # OFIS/Zamanlanmis/<ad>.md
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
TIME = re.compile(r"([01][0-9]|2[0-3]):([0-5][0-9])")
DAYS = tuple(nm.DAYS)  # pzt … paz (Monday first); parse_days accepts every spelling (mon … sun too)
DAY_TR = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")
MONTH_TR = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım",
            "Aralık")
ACTIVE, PAUSED, REMOVED = nm.SCHEDULE_STATUS.ACTIVE, nm.SCHEDULE_STATUS.PAUSED, nm.SCHEDULE_STATUS.REMOVED
STATUS_TR = {ACTIVE: dil.N_("etkin"), PAUSED: dil.N_("duraklatıldı"), REMOVED: dil.N_("kaldırıldı")}
MISSING = "yok"  # a run whose job note is gone (store-internal value, not a job status)
RESULT_TR = {S.DONE: dil.N_("bitti"), S.STUCK: dil.N_("takıldı"), S.FAILED: dil.N_("başlatılamadı"),
             S.CANCELLED: dil.N_("iptal edildi"), MISSING: dil.N_("not bulunamadı"), "": dil.N_("sürüyor")}
SLOT = "%Y-%m-%dT%H:%M"
CATCH_UP = timedelta(hours=24)
MAX_FAILURES = 2
FAILED = (S.STUCK, S.FAILED)
KEEP = 30  # runs and skipped slots kept in a definition
PAGE_RUNS = 5  # runs per schedule sent to the page (summaries)
RETRY = timedelta(seconds=60)  # a refused add is tried again at most this often
MAX_CHAIN = 10  # escalations followed
BRIEF_KEYS = (B.GOAL, B.WHY, B.CONSTRAINTS, B.OUT_OF_SCOPE, B.CONTEXT, B.FILES)  # dosyalar: one path a line
SYSTEM_PREFIX = nm.PREFIXES.SYSTEM


class Refused(launch.Refused):
    """A `zamanla` command was refused; the message is shown to the CEO."""


def _stamp(now):
    return f"{now:%Y-%m-%dT%H:%M:%S}"


def _parse(value):
    try:
        return datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def check_name(ad):
    if not isinstance(ad, str) or not NAME.fullmatch(ad):
        raise Refused(f"invalid schedule name {ad!r}: lowercase letters, digits and dashes, at most 40 characters")
    return ad


def parse_time(value):
    value = (value or "").strip()
    if not TIME.fullmatch(value):
        raise Refused(f"invalid time {value!r}: expected HH:MM (00:00-23:59)")
    return value


def parse_days(value):
    """['pzt', …] in week order from "pzt,car" (or a list); empty = every day. Every spelling of a day is read
    ("mon,wed" too) and stored in the write form."""
    if isinstance(value, (list, tuple)):
        parts = [str(v) for v in value]
    else:
        parts = (value or "").split(",")
    parts = [nm.canon(nm.DAYS, p.strip().lower().replace("ç", "c")) for p in parts if p.strip()]
    if not parts:
        return list(DAYS)
    unknown = [p for p in parts if p not in DAYS]
    if unknown:
        raise Refused(f"unknown days: {', '.join(unknown)} (use {','.join(DAYS)})")
    return [d for d in DAYS if d in parts]


# --- storage ---

def folder(durum_dir):
    return os.path.join(durum_dir, FOLDER)


def path(durum_dir, ad):
    """Where a definition is written (the write-form folder)."""
    return os.path.join(folder(durum_dir), f"{check_name(ad)}.json")


def _folders(durum_dir):
    """The definitions folder in every spelling (names.dirs: the write form first)."""
    return [os.path.join(durum_dir, f) for f in nm.dirs(FOLDER, "state_dirs")]


def _existing(durum_dir, ad):
    """The definition file to read: the first one found among the folder's spellings, else path()."""
    base = f"{check_name(ad)}.json"
    for f in _folders(durum_dir):
        p = os.path.join(f, base)
        if os.path.lexists(p):
            return p
    return path(durum_dir, ad)


def canon(data):
    """A definition in the write form whatever spelling it was stored in (bin/migrate_en.py `_schedule`): the brief
    fields at the top and in the nested brief (names.canon_brief: keys and the tier, specialty and days values), the
    status value and the runs' job outcomes. The Kontrol text and its digest are never touched."""
    if not isinstance(data, dict):
        return data
    data = nm.canon_brief(data)
    if isinstance(data.get("brief"), dict):
        data["brief"] = nm.canon_brief(data["brief"])
    if isinstance(data.get("durum"), str):
        data["durum"] = nm.canon(nm.SCHEDULE_STATUS, data["durum"])
    if isinstance(data.get("kosular"), list):
        data["kosular"] = [dict(r, sonuc=nm.canon(S, r["sonuc"])) if isinstance(r, dict) and
                           isinstance(r.get("sonuc"), str) else r for r in data["kosular"]]
    return data


def _valid(data, ad):
    if not isinstance(data, dict) or data.get(B.NAME) != ad:
        return False
    if not isinstance(data.get(B.TIME), str) or not TIME.fullmatch(data[B.TIME]):
        return False
    if not isinstance(data.get(B.DAYS), list) or not data[B.DAYS] or \
            any(d not in DAYS for d in data[B.DAYS]):
        return False
    if data.get("durum") not in STATUS_TR or not isinstance(data.get(B.PROJECT), str):
        return False
    brief = data.get("brief")
    return isinstance(brief, dict) and isinstance(brief.get(B.GOAL), str) and bool(brief[B.GOAL].strip())


def load(durum_dir, ad):
    """The definition of a schedule, or None (missing, a link, unreadable, invalid, or written for another name).
    Read from any spelling of the folder and of the fields (canon); returned in the write form."""
    try:
        p = _existing(durum_dir, ad)
    except Refused:
        return None
    if os.path.islink(p) or not os.path.isfile(p):
        return None
    try:
        with open(p, encoding="utf-8") as f:
            data = json.loads(f.read(512 * 1024))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    data = canon(data)
    if not _valid(data, ad):
        return None
    for key in ("kosular", "atlananlar", "bildirilen"):
        if not isinstance(data.get(key), list):
            data[key] = []
    data["kosular"] = [r for r in data["kosular"] if isinstance(r, dict) and isinstance(r.get("is"), str)
                       and isinstance(r.get("slot"), str)]
    return data


def _save(durum_dir, data):
    """Atomic write of a definition (temp file + os.replace), always to the write-form folder: a definition read from
    an older spelling's folder moves there (the next load finds the write form's file first)."""
    data["guncellendi"] = _stamp(datetime.now())
    kontrol._write_json(path(durum_dir, data[B.NAME]), data, overwrite=True)


def names(durum_dir):
    """The schedules' names, from every spelling of the definitions folder (each name once)."""
    found = set()
    for f in _folders(durum_dir):
        try:
            entries = os.listdir(f)
        except OSError:
            continue
        found.update(n[:-5] for n in entries if n.endswith(".json") and not n.startswith(".")
                     and NAME.fullmatch(n[:-5]))
    return sorted(found)


# --- time ---

def _at(day, defn):
    h, m = (int(x) for x in defn[B.TIME].split(":"))
    return datetime.combine(day, time(h, m))


def latest_slot(defn, now):
    """The latest slot at or before now on an allowed weekday, or None when it is before baslangic (the schedule was
    added or resumed after it)."""
    start = _parse(defn.get("baslangic"))
    for back in range(8):
        day = now.date() - timedelta(days=back)
        if DAYS[day.weekday()] not in defn[B.DAYS]:
            continue
        slot = _at(day, defn)
        if slot > now:
            continue
        return None if start and slot < start else slot
    return None


def next_slot(defn, after):
    """The first slot strictly after `after` (and not before baslangic)."""
    start = _parse(defn.get("baslangic"))
    for fwd in range(9):
        day = after.date() + timedelta(days=fwd)
        if DAYS[day.weekday()] not in defn[B.DAYS]:
            continue
        slot = _at(day, defn)
        if slot > after and (not start or slot >= start):
            return slot
    return None


def when_text(defn, cfg="tr"):
    """"her gün 09:00", "hafta içi her gün 09:00", "hafta sonu 09:00", "Pazartesi, Cuma 09:00"; cfg in English
    (bin/dil.py kod): "every day 09:00", "Monday, Friday 09:00"."""
    days = list(defn[B.DAYS])
    if days == list(DAYS):
        head = dil.t("her gün", cfg)
    elif days == list(DAYS[:5]):
        head = dil.t("hafta içi her gün", cfg)
    elif days == list(DAYS[5:]):
        head = dil.t("hafta sonu", cfg)
    else:
        names_ = DAY_EN if dil.kod(cfg) == "en" else DAY_TR
        head = ", ".join(names_[DAYS.index(d)] for d in days)
    return f"{head} {defn[B.TIME]}"


MONTH_EN = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
            "November", "December")
DAY_EN = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def date_text(when, cfg="tr"):
    """"17 Aralık 2026 Perşembe 09:00"; cfg in English (bin/dil.py kod, the CEO notices): "Thursday 17 December 2026
    09:00". The default stays Turkish (the schedule notes)."""
    if dil.kod(cfg) == "en":
        return f"{DAY_EN[when.weekday()]} {when.day} {MONTH_EN[when.month - 1]} {when.year} {when:%H:%M}"
    return f"{when.day} {MONTH_TR[when.month - 1]} {when.year} {DAY_TR[when.weekday()]} {when:%H:%M}"


def slot_text(slot, cfg="tr"):
    when = _parse(slot)
    return date_text(when, cfg) if when else str(slot)


# --- the CEO notices (the text after the system prefix; the display language of cfg, bin/dil.py) ---

def notice_paused(defn, count, final, sonuc, cfg=None):
    """A schedule paused after `count` failed runs in a row (`final`: the last run's job, `sonuc`: its result)."""
    ad = defn[B.NAME]
    result = RESULT_TR.get(sonuc)
    return dil.t(
        "{proje} zamanlanmış işi duraklatıldı: {baslik} ({ad}). Art arda {n} koşu başarısız oldu (son koşu: "
        "[[{kosu}]] {sonuc}). Sunucu yeni koşu eklemeyecek. {sahip_e} sor: sorun giderilip yeniden başlasın mı "
        "(`{devam}`), yoksa kaldırılsın mı (`{kaldir}`)?", cfg, proje=defn[B.PROJECT], baslik=defn.get(B.TITLE),
        ad=ad, n=count, kosu=jobs.stem(final), sonuc=dil.t(result, cfg) if result is not None else sonuc,
        sahip_e=sahip.dilde("e", cfg), devam=_command(nm.COMMANDS.SCHEDULE.RESUME, ad),
        kaldir=_command(nm.COMMANDS.SCHEDULE.REMOVE, ad))


def notice_check_changed(defn, cfg=None):
    """A schedule paused because its stored Check no longer matches the approved one."""
    return dil.t(
        "{proje} zamanlanmış işi duraklatıldı: {baslik} ({ad}). Kontrol kaydı onaylanan hâlinden farklı; iş "
        "çalıştırılmadı. {sahip_e} bildir; zamanlanmış iş yeniden eklenmeli.", cfg, proje=defn[B.PROJECT],
        baslik=defn.get(B.TITLE), ad=defn[B.NAME], sahip_e=sahip.dilde("e", cfg))


def notice_add_failed(defn, slot, error, cfg=None):
    """A run of a schedule that could not be added (retried; skipped after 24 hours)."""
    return dil.t(
        "{proje} zamanlanmış işi eklenemedi: {baslik} ({ad}), {slot} koşusu. Neden: {neden}. Sunucu yeniden "
        "deneyecek; 24 saat içinde eklenemezse bu koşu atlanır. {sahip_e} bildir.", cfg, proje=defn[B.PROJECT],
        baslik=defn.get(B.TITLE), ad=defn[B.NAME], slot=slot_text(slot, cfg), neden=error,
        sahip_e=sahip.dilde("e", cfg))


def group_key(ad, slot):
    return f"{ad}-{slot:%Y%m%d-%H%M}"


def upcoming(defn, now):
    """The next run (datetime) of an active schedule, else None."""
    return next_slot(defn, now) if defn.get("durum") == ACTIVE else None


# --- commands (ofis.py zamanla …) ---

def create(cfg, durum_dir, now, ad, proje, baslik, brief, katman=None, model=None, effort=None, butce=None,
           saat=None, gunler=None, deneme=False, uzmanlik=None, api_kredisi=False):
    """Validates like `ofis.py ekle` and writes a new definition (never overwrites; a name is never reused).
    The budget is fixed here (the tier's default when none is given). deneme: every run is an office self-test (the
    job's record `deneme: evet`). A kod schedule whose Kontrol always passes is refused (bin/uyarilar.py).
    uzmanlik: every run's explicit specialisation (Refused when unknown); without it each run is routed when it is
    added (bin/uzmanlik.py). api_kredisi: every run's Claude session is paid from the API credit (bin/api_kredisi.py;
    Refused while it is off); without it each run takes ofis.json's default payer when it is added. Returns the
    definition."""
    check_name(ad)
    katman, uzmanlik = nm.canon(nm.TIER, katman), nm.canon(nm.SPECIALTY, uzmanlik)  # any spelling in
    if api_kredisi:
        import api_kredisi as api
        try:
            api.kimlik_sec(cfg, api.API)
        except api.Hata as e:
            raise Refused(str(e)) from None
    saat = parse_time(saat)
    days = parse_days(gunler)
    brief = {k: v for k, v in (brief or {}).items() if isinstance(v, str) and v.strip()}
    check = (brief.get(B.CHECK) or "").strip()
    if check and kontrol.forbidden_command(check):
        raise Refused("the Kontrol names a forbidden path (a forbidden project is outside the office)")
    title, brief, tier, _, _, budget = launch.validate_job(cfg, proje, baslik, brief, katman, model, effort, butce)
    refusal = uyarilar.kontrol_reddi(tier, check, cfg)
    if refusal:
        raise Refused(refusal)
    launch.check_options(model, effort, None)
    if "{{" in brief.get(B.FILES, ""):  # a filled report is never a path: every run would be refused
        raise Refused(f"{B.FILES} cannot hold a placeholder ({{{{…}}}})")
    if _has_placeholder(brief):
        import arge  # lazy: arge imports ozet, which imports this module
        problem = arge.yer_tutucu_hatasi(cfg, dict(brief, **{B.CHECK: check}) if check else brief)
        if problem:
            raise Refused(problem)
    if uzmanlik not in (None, ""):
        launch.route(cfg, proje, title, brief, tier, uzmanlik)  # Refused for an unknown one
    data = {B.NAME: ad, B.PROJECT: proje, B.TITLE: title,
            "brief": {k: brief[k].strip() for k in BRIEF_KEYS if k in brief},
            B.CHECK: check, "kontrol_ozet": jobs.kontrol_digest(check) if check else "",
            B.TIER: tier, B.MODEL: model or "", B.EFFORT: effort or "", "butce_usd": budget or "",
            B.TIME: saat, B.DAYS: days, B.SELFTEST: bool(deneme), B.SPECIALTY: uzmanlik or "",
            B.API_CREDIT: bool(api_kredisi), "durum": ACTIVE,
            "durdurma_nedeni": "",
            "olusturuldu": _stamp(now), "baslangic": _stamp(now), "sayim_baslangic": "",
            "son_slot": "", "acik_slot": "", "son_hata": "", "kosular": [], "atlananlar": [], "bildirilen": []}
    with jobs.locked():
        p = path(durum_dir, ad)
        if any(os.path.lexists(os.path.join(f, os.path.basename(p))) for f in _folders(durum_dir)):
            raise Refused(f"a schedule named {ad} exists (or existed: names are never reused); choose another name")
        kontrol._write_json(p, data, overwrite=False)
    return data


def _change(durum_dir, ad, allowed, fields_of):
    with jobs.locked():
        data = load(durum_dir, check_name(ad))
        if data is None:
            raise Refused(f"no such schedule: {ad}")
        if data["durum"] not in allowed:
            raise Refused(f"{ad} is '{data['durum']}', expected {' or '.join(allowed)}")
        data.update(fields_of(data))
        _save(durum_dir, data)
        return data


def pause(durum_dir, ad, now, reason=None):
    reason = reason if reason is not None else f"{sahip.in_()} isteğiyle duraklatıldı"
    return _change(durum_dir, ad, (ACTIVE,), lambda d: {"durum": PAUSED, "durdurma_nedeni": reason,
                                                         "durduruldu": _stamp(now)})


def resume(durum_dir, ad, now):
    """Active again: slots before now are not run, failures before now no longer count."""
    return _change(durum_dir, ad, (PAUSED,), lambda d: {"durum": ACTIVE, "durdurma_nedeni": "",
                                                        "baslangic": _stamp(now), "sayim_baslangic": f"{now:{SLOT}}",
                                                        "son_hata": ""})


def remove(durum_dir, ad, now):
    """Marks a schedule removed; the file and its history stay (nothing is deleted)."""
    return _change(durum_dir, ad, (ACTIVE, PAUSED), lambda d: {"durum": REMOVED, "kaldirildi": _stamp(now)})


def table(durum_dir, now):
    rows = []
    for ad in names(durum_dir):
        d = load(durum_dir, ad)
        if d is None:
            rows.append((ad, "", "", "", "okunamadı", ""))
            continue
        nxt = upcoming(d, now)
        last = d["kosular"][-1] if d["kosular"] else None
        rows.append((ad, d[B.PROJECT], when_text(d), f"{nxt:%Y-%m-%d %H:%M}" if nxt else "—",
                     STATUS_TR[d["durum"]], f"{jobs.stem(last['is'])} {RESULT_TR.get(last.get('sonuc'), '')}"
                     if last else ""))
    header = ("AD", "PROJE", "ZAMAN", "SONRAKİ", "DURUM", "SON KOŞU")
    widths = [max(len(r[i]) for r in rows + [header]) for i in range(len(header))]
    lines = ["  ".join(c.ljust(w) for c, w in zip(r, widths)).rstrip() for r in [header] + rows]
    if not rows:
        lines.append("(zamanlanmış iş yok)")
    return "\n".join(lines) + "\n"


def summaries(durum_dir, now):
    """For the page: the schedules that are not removed."""
    out = []
    for ad in names(durum_dir):
        d = load(durum_dir, ad)
        if d is None or d["durum"] == REMOVED:
            continue
        nxt = upcoming(d, now)
        last = d["kosular"][-1] if d["kosular"] else None
        # the page's field names stay (phase 3: /api/* fields)
        out.append({"ad": ad, "proje": d[B.PROJECT], "baslik": d.get(B.TITLE, ""), "zaman": when_text(d),
                    # the same as data (weekday indices, Monday 0; HH:MM): the page writes it in its language
                    "gunler": [DAYS.index(x) for x in d[B.DAYS]], "saat": d[B.TIME],
                    "sonraki": f"{nxt:{SLOT}}" if nxt else "", "duraklatildi": d["durum"] == PAUSED,
                    "neden": d.get("durdurma_nedeni", "") if d["durum"] == PAUSED else "",
                    "son_is": last["is"] if last else "", "son_sonuc": (last.get("sonuc") or "") if last else "",
                    # the newest runs first (at most PAGE_RUNS): the page's Zamanlanmış tab links each run's job note
                    "kosular": [{"slot": r["slot"], "is": r["is"], "sonuc": r.get("sonuc") or "",
                                 "son_is": r.get("son_is") or ""}
                                for r in sorted(d["kosular"], key=lambda r: r["slot"], reverse=True)[:PAGE_RUNS]]})
    return out


# --- the display note ---

def _cell(text):
    return " ".join(str(text or "").split()).replace("|", "/")


def note_text(defn, now, office_folder=None, cfg="tr"):
    """The display note, in cfg's display language (bin/dil.py kod; a Turkish note is unchanged). office_folder: the
    office's vault folder name (its README link); default the write form's folder name."""
    office_folder = office_folder or nm.VAULT_FOLDER
    nxt = upcoming(defn, now)
    status = dil.t(STATUS_TR[defn["durum"]], cfg)
    if defn["durum"] == PAUSED and defn.get("durdurma_nedeni"):
        status += f" ({reason_text(defn['durdurma_nedeni'], cfg)})"
    proje = defn[B.PROJECT]
    lines = ["---", f"{K.TAGS}: [{nm.TAGS.OFFICE}, {nm.TAGS.SCHEDULE}, {proje}]", f"{K.PROJECT}: {proje}",
             f"{K.SCHEDULE}: {defn[B.NAME]}", f"{K.STATUS}: {defn['durum']}", f"{B.TIME}: \"{defn[B.TIME]}\"",
             f"{B.DAYS}: {','.join(defn[B.DAYS])}", f"{K.CREATED}: {defn.get('olusturuldu', '')}", "---", ""]
    body = ["# " + dil.t("Zamanlanmış iş — {ad}", cfg, ad=defn.get(B.TITLE) or defn[B.NAME]), "",
            dil.t("> Bu notu ofis sunucusu yazar; burada yapılan değişiklikler dikkate alınmaz. Değişiklik için CEO'ya "
                  "söyle.", cfg), "",
            dil.t("- **Proje:** {proje}", cfg, proje=proje),
            dil.t("- **Ne zaman:** {zaman}", cfg, zaman=when_text(defn, cfg)),
            dil.t("- **Durum:** {durum}", cfg, durum=status),
            dil.t("- **Sonraki koşu:** {zaman}", cfg, zaman=date_text(nxt, cfg) if nxt else "—"),
            dil.t("- **Katman:** {katman}", cfg, katman=defn.get(B.TIER, "")) + (
                dil.t(" · kullanım sınırı ~${usd} (API karşılığı)", cfg, usd=defn["butce_usd"])
                if defn.get("butce_usd") else ""),
            dil.t("- **Kontrol:** `{kontrol}`", cfg, kontrol=defn[B.CHECK]) if defn.get(B.CHECK)
            else dil.t("- **Kontrol:** yok", cfg), ""]
    for key, heading in jobs.BRIEF_ORDER:
        text = (defn["brief"].get(key) or "").strip()
        if text:
            body += [f"## {heading}", "", jobs.brief_metni(key, text), ""]
    body += ["## " + dil.t("Son koşular", cfg), ""]
    rows = [(r["slot"], f"[[{jobs.stem(r['is'])}]]", _result_text(r.get("sonuc") or "", cfg)
             + (f" → [[{jobs.stem(r['son_is'])}]]" if r.get("son_is") else "")) for r in defn["kosular"]]
    rows += [(s.get("slot", ""), "—", dil.t("atlandı: {neden}", cfg, neden=reason_text(s.get("neden", ""), cfg))) for s in defn["atlananlar"]
             if isinstance(s, dict)]
    rows.sort(key=lambda r: r[0], reverse=True)
    if rows:
        body += [dil.t("| Zaman | İş | Sonuç |", cfg), "|---|---|---|"]
        body += [f"| {_cell(slot_text(s, cfg))} | {j} | {_cell(r)} |" for s, j, r in rows[:KEEP]]
    else:
        body.append(dil.t("Henüz koşu yok.", cfg))
    body += ["", f"## {nm.HEADINGS.RELATED_PAGES}", f"- [[{office_folder}/README]]", ""]
    return "\n".join(lines + body)


# The reasons the server records (in Turkish, as the page's ofis_text.duraklatmaNedeni reads them) and their words in
# an English office's note; any other reason (the owner's own words) stays as written.
SKIP_MISSED = dil.N_("kaçırıldı (bilgisayar ya da sunucu kapalıydı; 24 saatten eski koşu yapılmaz)")
CHECK_CHANGED = dil.N_("Kontrol kaydı değişmiş")
_REASONS = ((re.compile(r"art arda (\d+) koşu başarısız oldu"), dil.N_("art arda {n} koşu başarısız oldu")),
            (re.compile(r"önceki koşu sürüyor \(\[\[(.+)\]\]\)"), dil.N_("önceki koşu sürüyor ([[{is_}]])")),
            (re.compile(r"(.+)'(?:n?[iıuü]n) isteğiyle duraklatıldı"), dil.N_("{sahip_in} isteğiyle duraklatıldı")))


def reason_text(reason, cfg="tr"):
    """A recorded pause or skip reason for the note in cfg's display language; unknown text as it is."""
    reason = str(reason or "")
    if dil.kod(cfg) != "en":
        return reason
    if reason in (CHECK_CHANGED, SKIP_MISSED):
        return dil.t(reason, cfg)
    for rx, text in _REASONS:
        m = rx.fullmatch(reason)
        if m:
            key = "n" if "{n}" in text else "is_" if "{is_}" in text else "sahip_in"
            value = int(m.group(1)) if key == "n" else m.group(1)
            return dil.t(text, cfg, **{key: value if key != "sahip_in" else sahip.dilde("in", cfg)})
    return reason


def _result_text(sonuc, cfg="tr"):
    """A run's result for the note: RESULT_TR's word in cfg's language, an unknown code as it is."""
    return dil.t(RESULT_TR[sonuc], cfg) if sonuc in RESULT_TR else sonuc


def write_note(vault, defn, now, cache=None, cfg="tr"):
    """Writes OFIS/Zamanlanmis/<ad>.md when its text changed (in the write-form folder; the note is display only,
    never read back). Returns True when written."""
    text = note_text(defn, now, os.path.basename(os.path.normpath(vault)), cfg)
    target = os.path.join(vault, NOTES, f"{defn[B.NAME]}.md")
    if cache is not None and cache.get(defn[B.NAME]) == text:
        return False
    try:
        with open(target, encoding="utf-8") as f:
            same = f.read(256 * 1024) == text
    except (OSError, UnicodeDecodeError):
        same = False
    if not same:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        if os.path.islink(target):
            raise OSError(f"refusing to write through a link: {target}")
        jobs._write_atomic(target, text)
    if cache is not None:
        cache[defn[B.NAME]] = text
    return not same


# --- the server's pass ---

def _run_brief(cfg, durum_dir, defn):
    """The brief one run gets (with its Kontrol as `kontrol` when it has one): the definition's brief with the Ar-Ge
    placeholders ({{son_rapor}}, {{projeler:…}}) filled from the server's own data at the moment the run is added,
    sized so the prompt stays within launch.MAX_TASK (bin/arge.py brief_doldur). The definition keeps the
    placeholders, so every run sees the then-latest report."""
    brief = dict(defn["brief"])
    if defn.get(B.CHECK):
        brief[B.CHECK] = defn[B.CHECK]
    if not _has_placeholder(brief):
        return brief
    import arge  # lazy: arge imports ozet, which imports this module
    return arge.brief_doldur(cfg, durum_dir, defn[B.TITLE], brief)


def _command(action, *args):
    """A `ofis.py zamanla <action> …` command line for a notice, in the write form (names.CMD_FILE, COMMANDS)."""
    return " ".join([nm.CMD_FILE, nm.COMMANDS.SCHEDULE, action, *args])


def _has_placeholder(brief):
    return any("{{" in v for v in (brief or {}).values() if isinstance(v, str))


def _role(cfg, defn):
    """The specialisation of a run, routed on the definition's own brief (never on the filled one: a quoted report's
    words must not count as keywords); an explicit choice wins. The normal add and _adopt both use it."""
    tier = launch.resolve_tier(cfg, defn.get(B.TIER) or None, defn.get(B.MODEL) or None,
                               defn.get(B.EFFORT) or None)[0]
    return launch.route(cfg, defn[B.PROJECT], defn[B.TITLE], defn["brief"], tier, defn.get(B.SPECIALTY) or None)


class Scheduler:
    def __init__(self, cfg, durum_dir, ceo, add, now=datetime.now, log=None):
        """add(project=, title=, brief=, now=, tier=, model=, effort=, budget=, group=, extra=[, uzmanlik=,
        uzmanlik_secimi=]) adds a queued job (ofis.add_job) and returns (job, warning); it raises launch.Refused."""
        self.cfg = cfg
        self.durum_dir = durum_dir
        self.ceo = ceo
        self.add = add
        self.now = now
        self.log_file = log
        self.last_error = None
        self._notes = {}  # ad -> the display note text last written
        self._tried = {}  # ad -> (slot, time) of the last refused add (retries are throttled; memory only)

    @property
    def vault(self):
        return os.path.expanduser(self.cfg[nm.CONFIG.VAULT_FOLDER])

    def log(self, text):
        if self.log_file is None:
            return
        try:
            self.log_file.write(f"ofis scheduler: {text}\n")
            self.log_file.flush()
        except (OSError, ValueError):
            pass

    def run_once(self):
        """One pass over every schedule. Returns the names of the jobs added."""
        self.last_error = None
        added = []
        schedules = names(self.durum_dir)
        if schedules:
            try:
                self._check_vault()
            except OSError as e:  # e.g. macOS privacy refuses ~/Documents: never read a run as gone
                self.last_error = f"scheduler: the job folders cannot be read ({type(e).__name__}: {e}); pass skipped"
                self.log(self.last_error)
                return []
        for ad in schedules:
            try:
                job = self._one(ad)
            except (OSError, ValueError, jobs.JobError, launch.Refused) as e:
                self.last_error = f"schedule {ad}: {type(e).__name__}: {e}"
                self.log(self.last_error)
                continue
            if job:
                added.append(job)
        return added

    def _check_vault(self):
        """Raises OSError unless the vault and its job folders can be listed (a missing job folder is fine)."""
        os.listdir(self.vault)
        for f in jobs.FOLDERS:
            try:
                os.listdir(jobs.folder_path(self.vault, f))
            except FileNotFoundError:
                continue

    def _notify_once(self, defn, text, key):
        if key in defn["bildirilen"]:
            return False
        self.ceo.enqueue(SYSTEM_PREFIX + text, key)
        defn["bildirilen"] = (defn["bildirilen"] + [key])[-50:]
        return True

    def _one(self, ad):
        now = self.now()
        added = None
        with jobs.locked():
            defn = load(self.durum_dir, ad)
            if defn is None:
                return None
            if defn["durum"] != REMOVED:
                changed, open_runs = self._settle(defn, now)
                if defn["durum"] == ACTIVE:
                    ran, added = self._maybe_run(defn, now, open_runs)
                    changed = changed or ran
                if changed:
                    _save(self.durum_dir, defn)
        write_note(self.vault, defn, now, self._notes, self.cfg)
        return added

    # outcomes and the auto-pause

    def _follow(self, name):
        """(status, final job name) of a run's job, followed through escalations (records `yukseltildi`)."""
        seen = []
        while True:
            try:
                job = jobs.find(self.vault, name)
            except jobs.JobError:
                return "?", name  # e.g. a note in two folders: unknown, counted as open
            status = job.meta.get(K.STATUS, "") if job is not None else MISSING
            if status == S.STUCK and len(seen) < MAX_CHAIN:
                nxt = records.server_value(self.durum_dir, name, K.ESCALATED_TO)
                if nxt and nxt != name and nxt not in seen:
                    seen.append(name)
                    name = nxt
                    continue
            return status, name

    def _settle(self, defn, now):
        """Records the outcome of finished runs and pauses after MAX_FAILURES failures in a row. Returns (changed,
        open runs). A run that ended tikandi is checked again (it may go on with `devam` or be escalated)."""
        changed, open_runs = False, []
        for run in defn["kosular"]:
            if run.get("sonuc") not in ("", None, S.STUCK, MISSING):  # yok: re-checked (a misread corrects itself)
                continue
            status, final = self._follow(run["is"])
            result = status if status in jobs.FINAL_STATUSES or status == MISSING else ""
            last = final if final != run["is"] else ""
            if result != (run.get("sonuc") or "") or last != (run.get("son_is") or ""):
                run["sonuc"], run["son_is"] = result, last
                changed = True
            if not result:
                open_runs.append(run)
        count, latest = self.failures(defn)
        if defn.get("ardisik_basarisiz") != count:
            defn["ardisik_basarisiz"] = count
            changed = True
        if count >= MAX_FAILURES and defn["durum"] == ACTIVE:
            defn.update({"durum": PAUSED, "durduruldu": _stamp(now),
                         "durdurma_nedeni": f"art arda {count} koşu başarısız oldu"})
            final = latest.get("son_is") or latest["is"]
            ad = defn[B.NAME]
            self.log(f"schedule {ad} paused after {count} failed runs")
            self._notify_once(defn, notice_paused(defn, count, final, latest["sonuc"], self.cfg),
                              f"zamanla-durdu-{ad}-{latest['slot']}")
            changed = True
        return changed, open_runs

    @staticmethod
    def failures(defn):
        """(number of the latest finished runs in a row that failed, the latest failed run). Open, iptal and missing
        runs neither count nor reset; bitti resets; runs before sayim_baslangic are not counted."""
        since = defn.get("sayim_baslangic") or ""
        count, latest = 0, None
        for run in sorted(defn["kosular"], key=lambda r: r["slot"], reverse=True):
            if run["slot"] < since:
                break
            result = run.get("sonuc") or ""
            if result in FAILED:
                count += 1
                latest = latest or run
            elif result == S.DONE:
                break
        return count, latest

    # a due slot

    def _skip(self, defn, key, reason, log):
        defn["atlananlar"] = (defn["atlananlar"] + [{"slot": key, "neden": reason}])[-KEEP:]
        defn["son_slot"] = key
        defn["acik_slot"] = ""
        self.log(f"schedule {defn[B.NAME]}: slot {key} skipped: {log}")

    def _maybe_run(self, defn, now, open_runs):
        """Returns (changed, added job name or None)."""
        stale = defn.get("acik_slot") or ""
        if stale:  # a crash during an add of an earlier slot: adopt its job before anything else
            when = _parse(stale)
            due = latest_slot(defn, now)
            if when is not None and (due is None or f"{due:{SLOT}}" != stale):
                group = group_key(defn[B.NAME], when)
                found = self._existing(group, deep=True)
                if found:
                    self._adopt(defn, found, group, now)
                    keep = defn.get("son_slot") or ""
                    self._record(defn, stale, found)
                    defn["son_slot"] = max(keep, stale)
                    self.log(f"schedule {defn[B.NAME]}: slot {stale} already had {found} (adopted after a crash)")
                    return True, None  # the next pass sees it as a run (open or finished)
                defn["acik_slot"] = ""
                return True, None
        due = latest_slot(defn, now)
        if due is None:
            return False, None
        key = f"{due:{SLOT}}"
        if defn.get("son_slot") and key <= defn["son_slot"]:
            return False, None
        if now - due > CATCH_UP:
            self._skip(defn, key, SKIP_MISSED,
                       "missed more than 24 hours ago")
            return True, None
        group = group_key(defn[B.NAME], due)
        retrying = defn.get("son_hata_slot") == key and defn.get("acik_slot") != key  # a refused add made no job
        tried = self._tried.get(defn[B.NAME])
        if retrying and tried and tried[0] == key and now - tried[1] < RETRY:
            return False, None
        existing = None if retrying else self._existing(group, deep=defn.get("acik_slot") == key)
        if existing:
            self._adopt(defn, existing, group, now)
            self._record(defn, key, existing)
            self.log(f"schedule {defn[B.NAME]}: slot {key} already had {existing} (adopted)")
            return True, None
        if open_runs:
            other = open_runs[-1]["is"]
            self._skip(defn, key, f"önceki koşu sürüyor ([[{jobs.stem(other)}]])",
                       f"the previous run {other} is still open")
            return True, None
        check = defn.get(B.CHECK) or ""
        if (jobs.kontrol_digest(check) if check else "") != (defn.get("kontrol_ozet") or ""):
            defn.update({"durum": PAUSED, "durduruldu": _stamp(now), "durdurma_nedeni": "Kontrol kaydı değişmiş"})
            self.log(f"schedule {defn[B.NAME]}: the Kontrol does not match its digest; paused, nothing added")
            self._notify_once(defn, notice_check_changed(defn, self.cfg), f"zamanla-kontrol-{defn[B.NAME]}-{key}")
            return True, None
        defn["acik_slot"] = key
        _save(self.durum_dir, defn)  # the intent first: a crash after the add is adopted, never added twice
        brief = _run_brief(self.cfg, self.durum_dir, defn)
        role = {} if defn.get(B.SPECIALTY) or not _has_placeholder(defn["brief"]) else \
            {"uzmanlik_secimi": _role(self.cfg, defn)}
        try:
            # the add() keyword names (uzmanlik, kimlik, uzmanlik_secimi) are ofis.add_job's Python parameters
            job, warning = self.add(project=defn[B.PROJECT], title=defn[B.TITLE], brief=brief, now=now,
                                    tier=defn.get(B.TIER) or None, model=defn.get(B.MODEL) or None,
                                    effort=defn.get(B.EFFORT) or None, budget=defn.get("butce_usd") or None,
                                    group=group, extra={K.SCHEDULE: defn[B.NAME],
                                                        **({K.SELFTEST: nm.YESNO.YES} if defn.get(B.SELFTEST)
                                                           else {})},
                                    **({"uzmanlik": defn[B.SPECIALTY]} if defn.get(B.SPECIALTY) else {}),
                                    **({"kimlik": "api-miras"} if defn.get(B.API_CREDIT) else {}), **role)
        except launch.Refused as e:
            defn["acik_slot"] = ""
            error = str(e)
            defn["son_hata_slot"] = key
            self._tried[defn[B.NAME]] = (key, now)
            if defn.get("son_hata") != error:
                defn["son_hata"] = error
                self.log(f"schedule {defn[B.NAME]}: slot {key} not added ({error}); retried every pass")
            digest = hashlib.sha256(error.encode()).hexdigest()[:8]
            self._notify_once(defn, notice_add_failed(defn, key, error, self.cfg),
                              f"zamanla-hata-{defn[B.NAME]}-{key}-{digest}")
            return True, None
        if warning:
            self.log(f"schedule {defn[B.NAME]}: {job.name}: {warning}")
        self._record(defn, key, job.name)
        self.log(f"schedule {defn[B.NAME]}: slot {key} added {job.name}")
        return True, job.name

    def _record(self, defn, key, name):
        defn["kosular"] = (defn["kosular"] + [{"slot": key, "is": name, "sonuc": "", "son_is": ""}])[-KEEP:]
        defn["son_slot"] = key
        defn["acik_slot"] = ""
        defn["son_hata"] = ""
        defn["son_hata_slot"] = ""

    def _existing(self, group, deep):
        """A job already added for this slot (its grup is the slot's key): a server record names it, or — deep, after a
        crash between the note and its record — a note does. A cancelled job (e.g. its Kontrol could not be stored)
        does not count."""
        candidates = []
        entries = set()
        for folder_name in nm.dirs(records.FOLDER, "state_dirs"):  # the records folder in every spelling
            try:
                entries.update(os.listdir(os.path.join(self.durum_dir, folder_name)))
            except OSError:
                continue
        for n in sorted(entries):
            if not n.endswith(".json") or n.startswith("."):
                continue
            try:
                name = jobs.check_name(n[:-5])
            except jobs.JobError:
                continue
            if (records.load(self.durum_dir, name) or {}).get(K.GROUP) == group:
                candidates.append(name)
        if deep:
            candidates += [j.name for j in jobs.list_jobs(self.vault) if j.meta.get(K.GROUP) == group]
        for name in candidates:
            try:
                job = jobs.find(self.vault, name)
            except jobs.JobError:
                continue
            if job is not None and job.meta.get(K.STATUS) != S.CANCELLED:
                return job.name
        return None

    def _adopt(self, defn, name, group, now):
        """Completes a job added before a crash: its server record, trusted Kontrol and trusted brief, from the
        definition (never from the note)."""
        job = jobs.find(self.vault, name)
        if job is None:
            return
        if records.load(self.durum_dir, name) is None:
            tier, model, effort = launch.resolve_tier(self.cfg, defn.get(B.TIER) or None,
                                                      defn.get(B.MODEL) or None, defn.get(B.EFFORT) or None)
            role = _role(self.cfg, defn)
            # role: launch.route's result dict (its keys are launch's, S2)
            trusted = {K.PROJECT: defn[B.PROJECT], K.TIER: tier, K.MODEL: model or "", K.EFFORT: effort or "",
                       K.BUDGET_USD: defn.get("butce_usd") or "",
                       K.MAX_CALLS: launch.default_max_calls(self.cfg, tier) or "", K.GROUP: group,
                       K.CHECK_DIGEST: defn.get("kontrol_ozet") or "",
                       K.SELFTEST: nm.YESNO.YES if defn.get(B.SELFTEST) else "", K.SPECIALTY: role["uzmanlik"],
                       K.SPECIALTY_REASON: role["neden"], K.SPECIALTY_SOURCE: role["kaynak"]}
            records.update(self.durum_dir, name, {**records.from_note(job), **trusted})
        if job.meta.get(K.STATUS) != S.QUEUED:
            return
        if defn.get(B.CHECK) and kontrol.load(self.durum_dir, name) is None:
            kontrol.save(self.durum_dir, name, defn[B.CHECK], now)
        if kontrol.load_brief(self.durum_dir, name) is None:
            brief = dict(_run_brief(self.cfg, self.durum_dir, defn), **{B.CHECK: defn.get(B.CHECK) or None})  # same
            kontrol.save_brief(self.durum_dir, name, defn[B.TITLE], brief, group, now)
