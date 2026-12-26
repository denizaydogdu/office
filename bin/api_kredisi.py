#!/usr/bin/env python3
"""The API credit (API kredisi, owner decisions 2026-12-07): a job's Claude session paid from the Anthropic API credit
through the Agent SDK instead of the Claude subscription — with FULL parity: kod jobs, workflows, parallel parts,
questions and answers, devam, the job's limits, the Kontrol and the escalation work exactly as for a subscription job.

    "api_kredisi": {"acik": true, "varsayilan": "abonelik", "toplam_usd": 100, "bitis": "2026-12-09T11:53:00+03:00",
                    "is_basi_sinir_usd": null, "python": "~/.venvs/claude-sdk/bin/python",
                    "fatura_url": "https://platform.claude.com/settings/billing"}

Who pays (the record's `kimlik`: abonelik | api) is chosen in three places: the default (`varsayilan`, the Ayarlar tab),
a queued job's Abonelik / API toggle on the page (only while `sirada`), and the CEO's flag (`ofis.py ekle / akis /
paralel / zamanla ekle --api-kredisi`, brief field `api_kredisi: true`). The external coder's jobs always stay
`abonelik` (their fallback is a subscription session).

Start (launch.start_job → _start_sdk): an API job whose credit cannot cover it — the switch off, the credit expired, or
the estimated remaining credit below the job's budget (yetmez_nedeni) — starts on the subscription instead: the
record gets kimlik abonelik and api_geri_donus = the reason, the note one line, the CEO one notice (the post office,
key `api-abonelik`). Otherwise baslat_calisma(ilk=True) writes durum/sdk/<stem>/1.istek.json (the prompt, the folder,
model, effort, permission mode, the very same contract / deny rules / settings with the limit hook a subscription
session gets — launch.resume_parts —, a pre-assigned session id, max_budget_usd = the job's remaining budget capped by
the remaining credit) and starts the runner `<venv python> -I bin/sdk_kosucu.py calistir <durum> <job> <n>` detached
in its own process group (a server restart does not stop it). The record: sdk_durum calisiyor, sdk_pid, sdk_calisma,
kisa_id = the session id's first 8 characters (the transcript lands in ~/.claude/projects like a CLI session's, so
budget.UsageMeter meters it and the job's own limits apply).

The runner (bin/sdk_kosucu.py) runs one turn per run, writes <n>.sonuc.json and calls uygula(). It parses no report:
the session reports itself with `ofis.py bildir` through its Bash tool, exactly as every Claude session does.

Messages (a Kontrol failure, review findings, an answer, `devam`): the post office's outbox starts run n+1 with
`resume = sdk_oturum` once the previous run is over (sdk_durum bekliyor); while a run goes the message waits.

Credit too low during a run ("Credit balance is too low"): uygula sets sdk_durum geri_donus; the post office then hands
the job to a subscription session (launch.devral, kimlik → abonelik, sdk_durum abonelige_dondu) when no run used a tool,
else the job stops `tikandi` (sdk_durum devir_soruldu) and the CEO asks the owner; only `ofis.py devam` hands it over.

The money: the credit is real money (say "API kredisi", never "kullanım"). No endpoint returns the remaining
promotional balance, so the page shows an ESTIMATE: toplam_usd − the ledger (durum/api_kredisi/defter.jsonl) − the
running runs (kalan). When a run ends — with or without a ResultMessage (a stop, a limit stop, a crash, kurtar's
`kesildi`) — it is booked once per (job, run): the larger of the transcript meter's growth (budget.UsageMeter, list
prices: the job's metered credit spending minus what the ledger already holds for it) and the run's own cost from its
ResultMessage. The meter alone books $0 for a model pricing.PRICES does not know, or when it reads the wrong transcript
folder. The run's own cost: the bundled CLI restores a resumed session's cost state (the transcript's last
`"type": "cost-state"` line) and reports total_cost_usd CUMULATIVE for the session (verified in CLI 2.1.337,
2026-12-10), so a run's cost is total_cost_usd minus that restored baseline (the request's usd_once, read before the
run starts; 0 for a fresh session). A meter reading with unpriced calls is not trusted: it is logged, and a run without
a ResultMessage is then booked at its reservation (azami_usd, the conservative choice). A running run counts with the
larger of its metered, not yet booked cost and its reservation (the request's azami_usd), so runs started together can
never promise the same credit twice.

Secrets: the key is read ONLY by the runner, from the Keychain, right before it starts the SDK; it goes only into the
SDK child's environment. Nothing here ever reads, stores, logs or shows it.
"""
import contextlib
import json
import os
import re
import signal
import subprocess
import sys
import time
import uuid
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # the runner imports this as `python3 -I`

import ariza
import dil  # noqa: E402
import jobs  # noqa: E402
import names  # noqa: E402
import records  # noqa: E402
import yasaklar  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNNER = os.path.join(ROOT, "bin", "sdk_kosucu.py")
KEY = names.CONFIG.API_CREDIT  # the ofis.json block (write form); every spelling is read (config_value)
K = names.RECORD_KEYS  # the record's keys (records.load gives them in the write form)
ABONELIK, API = names.BILLING.SUBSCRIPTION, names.BILLING.API  # the record's `kimlik`; input: names.canon(BILLING)
KIMLIKLER = (ABONELIK, API)
# durum/sdk/<job stem>/<n>.istek.json, <n>.sonuc.json, <n>.log, <n>.calisma.json
FOLDER = names.STATE_DIRS.SDK  # durum/sdk/ (the same word in both languages)
LEDGER_FOLDER = names.STATE_DIRS.API_CREDIT  # durum/api_kredisi/defter.jsonl; every spelling is read (_ledger_dir)
LEDGER = "defter.jsonl"
PROJECTS_ENV = "OFIS_PROJECTS_DIR"  # the transcript folder (tests); default ~/.claude/projects like the server's
DEFAULT_PYTHON = "~/.venvs/claude-sdk/bin/python"
DEFAULT_BILLING = "https://platform.claude.com/settings/billing"
# record sdk_durum
CALISIYOR, BEKLIYOR, GERI_DONUS, SORULDU, DONDU = "calisiyor", "bekliyor", "geri_donus", "devir_soruldu", \
    "abonelige_dondu"
SESSION_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
STOP_WAIT_S = 5
REZERV_FOLDER = "canli"  # durum/api_kredisi/canli/<id>.json: what a CEO / one-shot run holds of the credit
REZERV_TTL_S = 300
REZERV_ID = re.compile(r"[a-z0-9-]{1,64}")
# a ledger line's `basis`: how its amount is known (docs/developer/budgets.md)
MEASURED, RESERVED = "measured", "reserved"
MIN_RUN_USD = 0.01  # a run never starts with less than this left of the job's budget or of the credit
YURUTUCU_NOTU = "claude-api"  # the note's `yurutucu` of an API job (display only)
UNVAN = "API kredisi"
# lines of the job note's Result, in the office's language (dil.t(…, cfg) where they are written, bin/launch.py)
START_FALLBACK = dil.N_("API kredisi kullanılamadı: {neden}; iş abonelikle ({model}) başlatıldı.")
TAKEOVER_LINE = dil.N_("API kredisi bitti ya da yetmedi: {neden}; iş abonelikle ({model}) sürüyor.")


class Hata(ariza.Ariza):
    """The API credit cannot run this (the message says why, in Turkish where the owner may read it)."""


class Reddedildi(Hata):
    """The job no longer takes a run (cancelled, finished, stuck): the message is rejected, never handed over."""
    tur = ariza.CLOSED


class KrediYok(Hata):
    """The credit itself cannot take the run (switched off, expired, its estimate too short, the SDK's python missing):
    the subscription takes the job over. Any other Hata is a real fault of the run (the job stops with its reason)."""
    tur = ariza.QUOTA


def _log(text):
    """One line on stderr (the runner's log file, or the server's log)."""
    with contextlib.suppress(Exception):
        print(f"api_kredisi: {text}", file=sys.stderr, flush=True)


# --- config ---

def _number(value):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value == value \
        and abs(value) != float("inf") else None


def _when(value):
    """An ISO time with its offset (aware), else None."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        out = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    return out if out.tzinfo is not None else None


def config_value(cfg, key):
    """The value of ofis.json's top-level `key` (a names.CONFIG write form) in any spelling (office.json's English
    keys or the Turkish ones); a block comes back with its keys and enum values in the write form
    (names.canon_config). None when it is missing."""
    if not isinstance(cfg, dict):
        return None
    for spelling in names.spellings(names.CONFIG, key):
        if spelling in cfg:
            value = cfg[spelling]
            return names.canon_config({key: value})[key] if isinstance(value, dict) else value
    return None


def _vault(cfg):
    return os.path.expanduser(config_value(cfg, names.CONFIG.VAULT_FOLDER) or "")


def ayarlar(cfg):
    """The validated `api_kredisi` block (missing = off): {acik, varsayilan, toplam_usd, bitis (aware datetime or
    None), is_basi_sinir_usd (None = the job's budget), python, fatura_url}. The block and its keys are read in any
    spelling (names.CONFIG.API_CREDIT); the returned keys are the page's (/api/ayarlar, phase 3)."""
    c = names.CONFIG.API_CREDIT
    raw = config_value(cfg, c)
    raw = raw if isinstance(raw, dict) else {}
    total = _number(raw.get(c.TOTAL_USD))
    cap = _number(raw.get(c.PER_JOB_CAP_USD))
    python = raw.get(c.PYTHON) if isinstance(raw.get(c.PYTHON), str) and raw.get(c.PYTHON).strip() else DEFAULT_PYTHON
    billing = raw.get(c.BILLING_URL) if isinstance(raw.get(c.BILLING_URL), str) and \
        raw[c.BILLING_URL].startswith("https://") else DEFAULT_BILLING
    return {"acik": raw.get(c.ENABLED) is True,
            "varsayilan": API if names.canon(names.BILLING, raw.get(c.DEFAULT)) == API else ABONELIK,
            "toplam_usd": total if total is not None and total >= 0 else 0.0, "bitis": _when(raw.get(c.EXPIRES)),
            "is_basi_sinir_usd": cap if cap is not None and cap > 0 else None,
            "python": os.path.expanduser(python.strip()), "fatura_url": billing}


def varsayilan_kimlik(cfg):
    """The default payer of a new job: api only while the switch is on and the default says so."""
    s = ayarlar(cfg)
    return API if s["acik"] and s["varsayilan"] == API else ABONELIK


MIRAS = "api-miras"  # see kimlik_sec


def kimlik_sec(cfg, istenen=None):
    """The payer of a new job: istenen (abonelik | api) or the default. Raises Hata for api while the switch is off.
    MIRAS ("api-miras"): a payer inherited from a job or schedule the owner already chose (a workflow round, an
    escalation, a parallel part, a scheduled run) — the API credit while the switch is on, else the subscription, so
    the chain goes on instead of failing (the start-time credit check still applies)."""
    if istenen in (None, ""):
        return varsayilan_kimlik(cfg)
    istenen = names.canon(names.BILLING, istenen)  # abonelik | subscription | api
    if istenen == MIRAS:
        return API if ayarlar(cfg)["acik"] else ABONELIK
    if istenen not in KIMLIKLER:
        raise Hata(f"kimlik must be one of {', '.join(KIMLIKLER)}")
    if istenen == API and not ayarlar(cfg)["acik"]:
        raise Hata(f"the API credit ({names.CONFIG.API_CREDIT}) is off in {names.CONFIG_FILE}")
    return istenen


def varsayilan_dogrula(value):
    """The Ayarlar tab's default switch: the errors of a value (plain Turkish), [] when it is valid. Any spelling of a
    payer is valid (names.BILLING)."""
    if names.BILLING.entry(value) is None:
        return [f"API kredisi varsayılanı şunlardan biri olmalı: {', '.join(KIMLIKLER)}"]
    return []


# --- the ledger and the estimate ---

def _ledger_dir(durum_dir):
    """durum/api_kredisi in the spelling that exists (the write form first), else the write form's."""
    for folder_name in names.dirs(LEDGER_FOLDER, "state_dirs"):
        path = os.path.join(durum_dir, folder_name)
        if os.path.isdir(path):
            return path
    return os.path.join(durum_dir, LEDGER_FOLDER)


def _ledger_path(durum_dir):
    return os.path.join(_ledger_dir(durum_dir), LEDGER)


def defter(durum_dir, bozuk=None):
    """The ledger's entries ({is, n, oturum, usd, zaman}, since 2026-12-22 also basis, project, model); unreadable
    lines are skipped, and their line numbers go to the list `bozuk` when one is given."""
    out = []
    try:
        # errors="replace": a write cut inside a character damages its own line only, never the whole reading
        with open(_ledger_path(durum_dir), encoding="utf-8", errors="replace") as f:
            for number, line in enumerate(f, 1):
                try:
                    entry = json.loads(line)
                except ValueError:
                    entry = None
                if isinstance(entry, dict) and isinstance(entry.get("is"), str) and _number(entry.get("usd")) is not None:
                    out.append(entry)
                elif bozuk is not None and line.strip():
                    bozuk.append(number)
    except OSError:
        pass
    return out


def _yarim_satir(path):
    """True when the file's last line has no line end (a write that was cut off)."""
    try:
        with open(path, "rb") as f:
            f.seek(-1, os.SEEK_END)
            return f.read(1) != b"\n"
    except OSError:  # missing or empty
        return False


def defter_ekle(durum_dir, job_name, n, session, usd, now=None, basis=MEASURED, project="", model=""):
    """Appends one run's credit use; idempotent by (job, run): a second call for the same run writes nothing.
    basis: MEASURED (the CLI's or the transcript's list-price cost) or RESERVED (it could not be measured, the run's cap
    was booked: the real cost is unknown and at most this). Returns True when the line was written."""
    usd = _number(usd)
    if usd is None or usd < 0:
        return False
    with jobs.locked():
        if any(e["is"] == job_name and str(e.get("n")) == str(n) for e in defter(durum_dir)):
            return False
        path = _ledger_path(durum_dir)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        cut = _yarim_satir(path)  # never glue this entry to a half-written line: both would be lost
        with open(path, "a", encoding="utf-8") as f:
            f.write(("\n" if cut else "") + json.dumps({"is": job_name, "n": int(n), "oturum": session or "", "usd": round(usd, 6),
                                "zaman": f"{(now or datetime.now()):%Y-%m-%dT%H:%M:%S}", "basis": basis,
                                "project": str(project or ""), "model": str(model or "")},
                               ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())
    return True


def is_harcamasi(durum_dir, job_name):
    return round(sum(float(e["usd"]) for e in defter(durum_dir) if e["is"] == job_name), 6)


def _job_folders(durum_dir):
    base = os.path.join(durum_dir, FOLDER)
    try:
        entries = os.listdir(base)
    except OSError:
        return []
    return sorted(n for n in entries if os.path.isdir(os.path.join(base, n)) and not n.startswith("."))


def projeler_dizini():
    return os.environ.get(PROJECTS_ENV) or os.path.expanduser("~/.claude/projects")


def _base_cost(rec):
    """The job's spending outside its own transcripts (budget.base_cost: the review panel's and the managers' calls,
    which run on the subscription, never on the credit)."""
    total = 0.0
    for key in (K.PRE_SPENT_USD, K.MANAGER_USD):
        value = _float_or_none(rec.get(key))
        total += value if value is not None and 0 < value < 1000 else 0.0
    return total


def olcum(rec, taze=False, ayrinti=False):
    """(job total, credit part) in USD of a server record: the job's whole metered spending (what its own limit counts:
    harcanan_usd, the post office's meter reading) and the part its API sessions spent (without _base_cost). taze=True
    also reads the transcripts now (budget.UsageMeter) and takes the larger value; a meter that cannot be read leaves
    the recorded value. The transcripts are looked up under the real path of the job's folder: every request's cwd is
    that real path, and the CLI names the transcript folder after it. ayrinti=True adds a third value: the number of
    model calls the meter could not price (unknown model; None when the meter could not be read)."""
    rec = rec or {}
    total = max(0.0, _float_or_none(rec.get(K.SPENT_USD)) or 0.0)
    unpriced = 0 if not taze else None
    if taze:
        try:
            import types
            import budget  # lazy: it imports launch
            meta = dict(rec)
            cwd = meta.get(K.WORKDIR) or ""
            if isinstance(cwd, str) and os.path.isabs(cwd):
                meta[K.WORKDIR] = os.path.realpath(cwd)
            usage = budget.UsageMeter(projeler_dizini()).usage(types.SimpleNamespace(name="", meta=meta))
            unpriced = 0
            if usage is not None and usage.cost == usage.cost:
                total = max(total, float(usage.cost))
                unpriced = int(usage.unpriced or 0)
        except Exception:  # noqa: BLE001 — never fails a run's settlement: the recorded value stays
            pass
    if ayrinti:
        return total, max(0.0, total - _base_cost(rec)), unpriced
    return total, max(0.0, total - _base_cost(rec))


COST_STATE = '"type":"cost-state"'


def son_maliyet(cwd, sid, projects_dir=None):
    """The cumulative cost the CLI restores when it resumes session sid in folder cwd: the totalCostUSD of the last
    `"type": "cost-state"` line of its transcript (0.0 when there is none: the CLI then restores nothing, and a resumed
    run's total_cost_usd is its own cost)."""
    if not isinstance(sid, str) or not SESSION_ID.fullmatch(sid) or not isinstance(cwd, str) or \
            not os.path.isabs(cwd):
        return 0.0
    try:
        import transcript
        path = transcript.transcript_path(projects_dir or projeler_dizini(), cwd, sid)
        last = 0.0
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                if COST_STATE not in line.replace(" ", ""):
                    continue
                with contextlib.suppress(ValueError):
                    entry = json.loads(line)
                    value = _number(entry.get("totalCostUSD")) if isinstance(entry, dict) else None
                    if value is not None and value >= 0:
                        last = value
        return last
    except Exception:  # noqa: BLE001 — no transcript yet, or unreadable: nothing is restored from it
        return 0.0


def tur_maliyeti(result, req):
    """One run's own cost from its ResultMessage: total_cost_usd minus the baseline the CLI restored (the request's
    usd_once); a total below that baseline means nothing was restored, so it is the run's own. None without a cost."""
    usd = _number((result or {}).get("usd"))
    if usd is None or usd < 0:
        return None
    base = _number((req or {}).get("usd_once")) or 0.0
    return usd - base if usd >= base else usd


def _booked(durum_dir):
    """{job name: the ledger's total for it}."""
    out = {}
    for e in defter(durum_dir):
        out[e["is"]] = out.get(e["is"], 0.0) + float(e["usd"])
    return out


def canli(durum_dir, yalniz_olculen=False):
    """What the API runs going now hold of the credit that the ledger does not: per running run, the larger of its
    metered, not yet booked cost (the job's credit part minus its ledger total) and its reservation (the request's
    azami_usd, the cap it was started with). yalniz_olculen: only the metered, not yet booked cost (what the Console
    has already deducted; no reservations) — the Ayarlar tab's balance field (bin/ayarlar.py)."""
    total, booked = 0.0, None
    for stem in _job_folders(durum_dir):
        name = stem + ".md"
        try:
            rec = records.load(durum_dir, name) or {}
        except (OSError, ValueError, jobs.JobError):
            continue
        if rec.get(K.BILLING) != API or rec.get(K.SDK_STATE) != CALISIYOR:
            continue
        if booked is None:
            booked = _booked(durum_dir)
        _, api_spent = olcum(rec)
        metered = max(0.0, api_spent - booked.get(name, 0.0))
        if yalniz_olculen:
            total += metered
            continue
        n = str(rec.get(K.SDK_RUN) or "")
        req = istek(durum_dir, name, n) if n.isdigit() else None
        reserved = _number((req or {}).get("azami_usd")) or 0.0
        total += max(metered, reserved, 0.0)
    if yalniz_olculen:
        return round(total, 6)
    total += rezervler(durum_dir)  # the CEO's run and the one-shot calls (managers, the review panel, the NPC chat)
    return round(total, 6)


def _rezerv_folder(durum_dir):
    return os.path.join(_ledger_dir(durum_dir), REZERV_FOLDER)


def rezerv_yaz(durum_dir, rid, usd, pid=None, **fields):
    """Reserves `usd` of the credit for a CEO or one-shot run (durum/api_kredisi/canli/<rid>.json) until the run is
    booked (rezerv_sil): runs started together never promise the same credit twice (canli). `fields` names what
    rezerv_kurtar needs to book a runner that died: the ledger key (`is`, `n`), the pre-assigned session id
    (`oturum`), and for the CEO the meter before the run (`olcum_once`, `usd_once`)."""
    if not REZERV_ID.fullmatch(str(rid)):
        raise Hata("geçersiz ayırma kimliği")
    path = os.path.join(_rezerv_folder(durum_dir), f"{rid}.json")
    records._write(path, {**fields, "usd": round(float(usd), 6), "pid": pid, "zaman": time.time()})


def rezerv_pid(durum_dir, rid, pid, cwd=None):
    """Notes the runner's pid (and the folder it runs in) on its reservation; the runner calls it first."""
    if not REZERV_ID.fullmatch(str(rid)):
        return
    path = os.path.join(_rezerv_folder(durum_dir), f"{rid}.json")
    with jobs.locked():
        data = _read_json(path)
        if data is not None:
            data["pid"] = int(pid)
            if cwd:
                data["cwd"] = cwd
            records._write(path, data)


def rezerv_sil(durum_dir, rid):
    if REZERV_ID.fullmatch(str(rid)):
        with contextlib.suppress(OSError):
            os.unlink(os.path.join(_rezerv_folder(durum_dir), f"{rid}.json"))


def _rezerv_listesi(durum_dir):
    """[(rid, data)] of every readable reservation."""
    base = _rezerv_folder(durum_dir)
    try:
        files = sorted(n for n in os.listdir(base) if n.endswith(".json"))
    except OSError:
        return []
    out = []
    for name in files:
        rid = name[:-5]
        data = _read_json(os.path.join(base, name))
        if REZERV_ID.fullmatch(rid) and data is not None and _number(data.get("usd")) is not None:
            out.append((rid, data))
    return out


def rezervler(durum_dir, now=None):  # noqa: ARG001 — kept for the callers
    """The total the CEO's and the one-shot calls' runs hold: every reservation counts until its run is booked — by
    its runner, or, when the runner died, by the post office's rezerv_kurtar (which alone removes an unbooked one)."""
    return round(sum(max(0.0, _number(data.get("usd")) or 0.0) for _, data in _rezerv_listesi(durum_dir)), 6)


def _rezerv_canli(data):
    pid = data.get("pid")
    return pid is not None and _alive(pid) and _is_runner(pid)


def rezerv_kurtar(durum_dir, now=None, projects_dir=None):
    """The post office's sweep of the reservations whose runner is gone (SIGKILLed by a caller's timeout, a crash, a
    reboot) or never noted its pid within REZERV_TTL_S: each is booked once (defter_ekle is idempotent per (is, n))
    and removed. The CEO's go through ceo_kurtar (its meter growth). A one-shot call is booked from the transcript
    meter of its pre-assigned session; when the meter cannot be read or holds unpriced calls, the reservation amount is
    booked instead — the conservative fallback: a dead run may have spent up to its cap. Returns the number settled."""
    now = time.time() if now is None else now
    done = 0
    for rid, data in _rezerv_listesi(durum_dir):
        if _rezerv_canli(data):
            continue
        if data.get("pid") is None and now - (_number(data.get("zaman")) or 0.0) < REZERV_TTL_S:
            continue  # the runner may not have started yet
        try:
            if rid.startswith("ceo-") and str(rid[4:]).isdigit():
                pid = data.get("pid")
                if ceo_kurtar(durum_dir, int(rid[4:]), pid, projects_dir=projects_dir) is not None:
                    rezerv_sil(durum_dir, rid)  # booked (or already) by ceo_kurtar
                    done += 1
                continue
            job_name, n = data.get("is"), data.get("n")
            if data.get("pid") is None or not isinstance(job_name, str) or not isinstance(n, int):
                # the runner notes its pid before anything else, so one that never did spent nothing (the caller
                # never ran it, or it failed to start); an old reservation without its ledger key has nothing to
                # book it under
                rezerv_sil(durum_dir, rid)
                with contextlib.suppress(OSError):
                    os.unlink(os.path.join(_ledger_dir(durum_dir), TEK_FOLDER, f"{rid}.istek.json"))
                done += 1
                continue
            sid = data.get("oturum") or ""
            cwd = data.get("cwd") or ""
            olc = _oturum_olcumu(cwd, [sid], projects_dir) if sid and cwd else None
            if olc is None or olc[1] > 0:
                if olc is not None:
                    _log(f"{rid}: {olc[1]} model call(s) without a price; booked at the reservation")
                usd, basis = _number(data.get("usd")) or 0.0, RESERVED
            else:
                usd, basis = olc[0], MEASURED
            defter_ekle(durum_dir, job_name, n, sid if olc and olc[0] > 0 else "", usd, basis=basis,
                        model=data.get("model"))
            rezerv_sil(durum_dir, rid)
            done += 1
        except (OSError, ValueError, Hata) as e:
            _log(f"{rid}: not settled ({type(e).__name__})")
    return done


def rezerv_durdur(durum_dir, wait=STOP_WAIT_S):
    """Stops every live CEO and one-shot runner that holds a reservation (the credit was switched off or expired):
    SIGTERM to its process group (its handler ends the turn and books it), then SIGKILL to what is left. The sweep
    (rezerv_kurtar) books any it could not. Returns the pids signalled."""
    pids = []
    for _, data in _rezerv_listesi(durum_dir):
        if _rezerv_canli(data):
            pid = int(data["pid"])
            _sinyal(pid, signal.SIGTERM)
            pids.append(pid)
    deadline = time.monotonic() + wait
    while pids and time.monotonic() < deadline and any(_alive(p) and _is_runner(p) for p in pids):
        time.sleep(0.2)
        reap()
    for pid in pids:
        if _alive(pid) and _is_runner(pid):
            _sinyal(pid, signal.SIGKILL)
        else:
            yetimleri_durdur(pid)  # its claude child must not go on spending
    reap()
    return pids


def _sinyal(pid, sig):
    """sig to the runner's process group (it leads one when started detached), else to the runner alone."""
    try:
        os.killpg(pid, sig)
    except OSError:
        with contextlib.suppress(OSError):
            os.kill(pid, sig)


def _is_runner(pid):
    try:
        out = subprocess.run(["ps", "-ww", "-o", "command=", "-p", str(int(pid))], capture_output=True, text=True,
                             timeout=10).stdout
    except (OSError, subprocess.SubprocessError, ValueError):
        return True  # cannot tell: a live process keeps its reservation
    return "sdk_kosucu.py" in out


def _now_aware(now=None):
    now = now or datetime.now()
    return now if now.tzinfo is not None else now.astimezone()


def kalan(cfg, durum_dir, now=None):
    """The credit estimate: {acik, toplam_usd, harcanan_usd (the ledger), canli_usd, kalan_tahmini_usd, bitis (ISO),
    kalan_sure_s (None without an end), suresi_doldu, fatura_url, varsayilan}. Never anything about the key."""
    s = ayarlar(cfg)
    spent = round(sum(float(e["usd"]) for e in defter(durum_dir)), 6)
    live = canli(durum_dir)
    left = max(0.0, s["toplam_usd"] - spent - live)
    end = s["bitis"]
    rest = None if end is None else (end - _now_aware(now)).total_seconds()
    return {"acik": s["acik"], "varsayilan": s["varsayilan"], "toplam_usd": s["toplam_usd"], "harcanan_usd": spent,
            "canli_usd": live, "kalan_tahmini_usd": round(left, 4), "bitis": end.isoformat() if end else "",
            "kalan_sure_s": None if rest is None else max(0, int(rest)), "suresi_doldu": rest is not None and rest <= 0,
            "fatura_url": s["fatura_url"]}


def _money(value):
    return f"{value:.2f}" if value >= 0.1 else f"{value:.4f}".rstrip("0").rstrip(".")


def gereken(cfg, butce):
    """What one job needs from the credit: its budget, or the per-job cap when that is lower (or when it has none)."""
    s = ayarlar(cfg)
    budget = _float_or_none(butce)
    values = [v for v in (budget, s["is_basi_sinir_usd"]) if v is not None and v > 0]
    return min(values) if values else MIN_RUN_USD


def _float_or_none(text):
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def yetmez_nedeni(cfg, durum_dir, butce, now=None):
    """Why an API job cannot start on the credit now ("" when it can): the switch, the end date, the estimate below
    what the job needs (gereken), the runner's python missing. Turkish: the owner reads it in the note."""
    s = ayarlar(cfg)
    if not s["acik"]:
        return f"API kredisi kapalı ({names.CONFIG_FILE} {names.CONFIG.API_CREDIT}.{names.CONFIG.API_CREDIT.ENABLED})"
    state = kalan(cfg, durum_dir, now)
    if state["suresi_doldu"]:
        return f"API kredisinin süresi doldu ({s['bitis']:%Y-%m-%d %H:%M})"
    need = gereken(cfg, butce)
    if state["kalan_tahmini_usd"] < need:
        return (f"kalan API kredisi (tahmini ~${_money(state['kalan_tahmini_usd'])}) işin kullanım sınırından "
                f"(~${_money(need)}) az")
    if not python_var(cfg):
        return "Agent SDK'nın python'ı bulunamadı"
    return ""


def python_var(cfg):
    path = ayarlar(cfg)["python"]
    return os.path.isfile(path) and os.access(path, os.X_OK)


# --- the record ---

def aktif(rec):
    """True while the job's Claude session is the API credit's (started on it and not handed to the subscription)."""
    rec = rec or {}
    return rec.get(K.BILLING) == API and rec.get(K.SDK_STATE) in (CALISIYOR, BEKLIYOR, GERI_DONUS, SORULDU)


# --- the run files ---

def folder(durum_dir, job_name):
    return os.path.join(durum_dir, FOLDER, jobs.stem(jobs.check_name(job_name)))


def _path(durum_dir, job_name, n, suffix):
    return os.path.join(folder(durum_dir, job_name), f"{int(n)}.{suffix}")


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write_new_json(path, data):
    """Writes the file only when it does not exist (O_EXCL). False when it already did."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    return True


def istek(durum_dir, job_name, n):
    return _read_json(_path(durum_dir, job_name, n, "istek.json"))


def sonuc(durum_dir, job_name, n):
    return _read_json(_path(durum_dir, job_name, n, "sonuc.json"))


def sonuc_yaz(durum_dir, job_name, n, result):
    records._write(_path(durum_dir, job_name, n, "sonuc.json"), result)


def _alive(pid):
    try:
        os.kill(int(pid), 0)
    except (OSError, ValueError, TypeError):
        return False
    return True


def _names_job(command, job_name):
    """True when the command line is a runner's of exactly this job: jobs added in the same second are called X and X-2,
    so a part of the name is not enough."""
    return re.search(rf"sdk_kosucu\.py calistir .* {re.escape(jobs.stem(job_name))}(?:\.md)? \d+$",
                     command.strip()) is not None


def runner_alive(pid, job_name):
    """The run's runner is still going (its pid alive and its command line names this job: a reused pid never
    counts)."""
    if not _alive(pid):
        return False
    try:
        out = subprocess.run(["ps", "-ww", "-o", "command=", "-p", str(int(pid))], capture_output=True, text=True,
                             timeout=10).stdout
    except (OSError, subprocess.SubprocessError, ValueError):
        return True  # cannot tell: never treat a live process as gone
    return _names_job(out, job_name)


def calisiyor_mu(durum_dir, job_name):
    """True while a run of the job is going (its runner alive)."""
    rec = records.load(durum_dir, job_name) or {}
    return rec.get(K.SDK_STATE) == CALISIYOR and runner_alive(rec.get(K.SDK_PID), job_name)


def _child_env():
    """The runner's environment: no subscription token, no inherited key (yasaklar.api_ortami); the tests' fakes and
    config pass through (the runner drops them before the SDK starts its claude child)."""
    env = yasaklar.api_ortami(None)
    for key in ("OFIS_CONFIG", "OFIS_TEST", "OFIS_JOBS_LOCK", "OFIS_SDK_SAHTE", "OFIS_SDK_ANAHTAR_KOMUTU"):
        if key in os.environ:
            env[key] = os.environ[key]
    return env


_CHILDREN = []  # the runners this process started: kept so that they are reaped (never left as zombies)


def reap():
    """Collects the runners of this process that have exited (the post office calls it on every check)."""
    for proc in list(_CHILDREN):
        if proc.poll() is not None:
            _CHILDREN.remove(proc)


SINIR_KREDI, SINIR_IS = "kredi", "is"  # the request's `sinir`: which cap bounds the run's max_budget_usd


def _cap(cfg, durum_dir, job_name, rec, now=None):
    """max_budget_usd of a run: what is left of the job's budget (budget − the job's metered spending), capped by the
    remaining credit estimate (running runs reserved, canli) and the per-job cap (cap − the job's credit spending)."""
    return _cap_sinir(cfg, durum_dir, job_name, rec, now)[0]


def _cap_sinir(cfg, durum_dir, job_name, rec, now=None):
    """(_cap, which cap binds): SINIR_KREDI when the remaining credit estimate is the lowest, else SINIR_IS (the job's
    own budget or the per-job cap). A run the CLI stops at max_budget_usd goes to the subscription only when the credit
    was binding; otherwise it is the job's own limit (the post office's limit stop)."""
    s = ayarlar(cfg)
    credit = kalan(cfg, durum_dir, now)["kalan_tahmini_usd"]
    own = []
    total, api_spent = olcum(rec, taze=True)  # the meter: this run's own remaining share
    budget = _float_or_none(rec.get(K.BUDGET_USD))
    if budget is not None and budget > 0:
        own.append(budget - total)
    if s["is_basi_sinir_usd"] is not None:
        booked = is_harcamasi(durum_dir, job_name)
        own.append(s["is_basi_sinir_usd"] - max(api_spent, booked))
    cap = min([credit] + own)
    binding = SINIR_KREDI if not own or credit < min(own) else SINIR_IS
    return round(cap, 4), binding


def baslat_calisma(cfg, durum_dir, job_name, mesaj, ilk=False, gorev="", now=None,
                    yeni_deneme=False):
    """Writes request n+1 and starts its detached runner. Returns n. Raises Hata (nothing started) when the run cannot
    start; while a run is still going it raises Hata(CALISIYOR)."""
    import launch  # lazy: launch imports this module lazily too
    s = ayarlar(cfg)
    if not s["acik"]:
        raise KrediYok("API kredisi kapalı")
    if s["bitis"] is not None and kalan(cfg, durum_dir, now)["suresi_doldu"]:
        raise KrediYok(f"API kredisinin süresi doldu ({s['bitis']:%Y-%m-%d %H:%M})")  # run n+1 too: the takeover path
    if not python_var(cfg):
        raise KrediYok("Agent SDK'nın python'ı bulunamadı")
    vault = _vault(cfg)
    with jobs.locked():
        rec = records.load(durum_dir, job_name) or {}
        if rec.get(K.BILLING) != API:
            raise Hata("iş API kredisinin değil")
        if rec.get(K.SDK_STATE) == CALISIYOR and runner_alive(rec.get(K.SDK_PID), job_name):
            raise Hata(CALISIYOR, ariza.BUSY)
        try:  # under the lock: a job cancelled / finished meanwhile never gets another run
            status = jobs.load(vault, job_name).meta.get(names.FM_KEYS.STATUS)
        except jobs.JobError as e:
            raise Reddedildi(str(e)) from e
        if status not in jobs.ACTIVE_STATUSES:
            raise Reddedildi(f"iş '{status}'; yeni bir API turu başlamaz")
        if kosucular(job_name):  # a runner the record does not name (an unconfirmed start, Belirsiz) still goes
            raise Hata(CALISIYOR, ariza.BUSY)
        cwd, session = rec.get(K.WORKDIR) or "", rec.get(K.SESSION) or ""
        if not os.path.isabs(cwd) or not os.path.isdir(cwd) or launch.is_forbidden_path(cwd):
            raise Hata("işin çalışma klasörü yok")
        n = int(rec.get(K.SDK_RUN) or 0) + 1
        if ilk:
            session_id, resume = str(uuid.uuid4()), ""
        else:
            session_id, resume = "", rec.get(K.SDK_SESSION) or ""
            if not SESSION_ID.fullmatch(resume):
                raise Hata("API oturumunun kimliği yok; devam ettirilemez")
        if not isinstance(mesaj, str) or not mesaj.strip():
            raise Hata("boş mesaj")
        try:
            job = records.trusted(durum_dir, jobs.load(vault, job_name))
            parts = launch.resume_parts(job, vault, durum_dir=durum_dir, now=now, cfg=cfg)
        except (launch.Refused, jobs.JobError) as e:
            raise Hata(str(e)) from e
        cap, binding = _cap_sinir(cfg, durum_dir, job_name, rec, now)
        if cap < MIN_RUN_USD:
            if binding == SINIR_KREDI:
                raise KrediYok(f"API kredisinden yeterli pay kalmadı (~${_money(max(cap, 0))})")
            raise Hata(f"işin kullanım sınırından yeterli pay kalmadı (~${_money(max(cap, 0))})")
        # a resumed session's total_cost_usd includes what the CLI restores from its transcript (tur_maliyeti)
        base_usd = son_maliyet(os.path.realpath(cwd), resume) if resume else 0.0
        # the runner reads only this trusted request (never ofis.json, never the note)
        records._write(_path(durum_dir, job_name, n, "istek.json"),
                       {"n": n, "is": job_name, "oturum": session, "cwd": os.path.realpath(cwd), "mesaj": mesaj,
                        "gorev": gorev if ilk else "", "ilk": bool(ilk), "oturum_kimligi": session_id,
                        "devam_kimligi": resume, "azami_usd": cap, "sinir": binding, "usd_once": base_usd,
                        "olusturuldu": f"{(now or datetime.now()):%Y-%m-%dT%H:%M:%S}",
                        **parts})
        # a run that sends the job back to work: reports written before it are late (postoffice._check_attempt)
        # written before the runner starts: a server that stops in between must not take this run's report for a late one
        before = {K.ATTEMPT_SINCE: str(rec.get(K.ATTEMPT_SINCE) or "")} if yeni_deneme else {}
        if yeni_deneme:
            records.update(durum_dir, job_name, {K.ATTEMPT_SINCE: f"{time.time_ns():019d}"}, create=False)
        try:
            with open(_path(durum_dir, job_name, n, "log"), "ab") as log:
                proc = subprocess.Popen([s["python"], "-I", RUNNER, "calistir", durum_dir, job_name, str(n)],
                                        cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                        start_new_session=True, env=_child_env())
        except OSError as e:
            if before:
                records.update(durum_dir, job_name, before, create=False)
            raise Hata(f"API kredisi koşucusu başlatılamadı: {type(e).__name__}") from e
        reap()
        _CHILDREN.append(proc)
        try:
            records.update(durum_dir, job_name, {K.SDK_STATE: CALISIYOR, K.SDK_PID: str(proc.pid),
                                                 K.SDK_RUN: str(n), K.SDK_ERROR: ""}, create=False)
            if session_id:  # the transcript's id is known before the run: the meter finds it at once
                records.add_session_ids(durum_dir, job_name, [session_id], current=session_id)
        except Exception as e:  # noqa: BLE001 — a runner the record does not name must never keep running
            geri_al(proc)
            if before:
                with contextlib.suppress(Exception):
                    records.update(durum_dir, job_name, before, create=False)
            raise Hata(f"API kredisi koşucusu kaydedilemedi ({type(e).__name__}); koşucu durduruldu") from e
    return n


class Belirsiz(Hata):
    """A runner was started but could not be stopped after its record failed: it may still run. The caller must not
    start another executor for the job (it stays `baslatiliyor`, like an unconfirmed launch)."""
    tur = ariza.UNCONFIRMED


def geri_al(proc, wait=5):
    """Kills a just-started runner's process group (SIGKILL) and waits for it. Raises Belirsiz when it is still
    alive afterwards."""
    with contextlib.suppress(OSError):
        os.killpg(proc.pid, signal.SIGKILL)
    try:
        proc.wait(timeout=wait)
    except subprocess.TimeoutExpired:
        raise Belirsiz("API kredisi koşucusu durdurulamadı; iş çalışıyor olabilir") from None
    with contextlib.suppress(ValueError):
        _CHILDREN.remove(proc)


def _ps_rows():
    """[(pid, pgid, command)] of every process, or None when ps cannot be read."""
    try:
        out = subprocess.run(["ps", "-ww", "-axo", "pid=,pgid=,command="], capture_output=True, text=True,
                             timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    rows = []
    for line in out.splitlines():
        parts = line.split(None, 2)
        if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
            rows.append((int(parts[0]), int(parts[1]), parts[2] if len(parts) == 3 else ""))
    return rows


def kosucular(job_name):
    """The pids of the live runners whose command line names this job (whatever the record says). [] when ps cannot
    be read (the record's own check stays)."""
    return [pid for pid, _, cmd in _ps_rows() or [] if _names_job(cmd, job_name) and pid != os.getpid()]


def yetimleri_durdur(pid):
    """A runner that is gone may leave members of its process group (its claude child, the tools it started) running:
    SIGKILL to each. Only when the leader's pid is free (a pid still in use may be a new, unrelated group's leader).
    Returns the number of processes signalled."""
    try:
        pgid = int(pid)
    except (TypeError, ValueError):
        return 0
    if pgid <= 1 or _alive(pgid):
        return 0
    killed = 0
    for member, group, _ in _ps_rows() or []:
        if group == pgid and member != os.getpid():
            with contextlib.suppress(OSError):
                os.kill(member, signal.SIGKILL)
                killed += 1
    return killed


def durdur(durum_dir, job_name, wait=STOP_WAIT_S):
    """Stops the job's running runner (SIGTERM to its process group: its handler interrupts the SDK and ends its
    claude child; then SIGKILL to the group). A runner already gone that left its group running (yetimleri_durdur)
    counts too. True when something was running. Never call it while holding the job lock: the runner books its
    result under it (uygula)."""
    rec = records.load(durum_dir, job_name) or {}
    pid = rec.get(K.SDK_PID)
    if rec.get(K.BILLING) != API or rec.get(K.SDK_STATE) != CALISIYOR:
        return False
    if not runner_alive(pid, job_name):
        return yetimleri_durdur(pid) > 0
    pid = int(pid)
    with contextlib.suppress(OSError):
        os.killpg(pid, signal.SIGTERM)
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline and runner_alive(pid, job_name):
        time.sleep(0.2)
    with contextlib.suppress(OSError):  # whatever is left of the group (its claude child, the tools it started)
        os.killpg(pid, signal.SIGKILL)
    return True


# --- a finished run ---

BUDGET_STOP = "error_max_budget_usd"  # the CLI's ResultMessage subtype when it stopped at max_budget_usd


def gecis_nedeni(result, req):
    """Why a finished run hands the job to the subscription ("" when it does not): the credit ran out ("credit balance
    too low"), the CLI stopped at a max_budget_usd that the remaining credit bound (the request's `sinir`), or the
    runner failed before the CLI sent anything (no key, the SDK or the CLI missing, a refused folder setting) and no
    tool ran — the job would otherwise wait for a message that never comes."""
    result, req = result or {}, req or {}
    if result.get("tur") == GERI_DONUS:
        return str(result.get("hata") or "kredi yetersiz")
    if result.get("alt_tur") == BUDGET_STOP and req.get("sinir") == SINIR_KREDI:
        return f"API kredisinin tahmini kalanı (~${_money(_number(req.get('azami_usd')) or 0.0)}) bu tura yetmedi"
    if result.get("tur") == "hata" and result.get("mesaj_sayisi") == 0 and result.get("arac") == 0:
        return f"API kredisi oturumu başlayamadı: {str(result.get('hata') or 'bilinmeyen hata')}"
    return ""


def uygula(durum_dir, job_name, result, now=None):
    """Applies a run's result (idempotent; the post office repeats it after a crash, kurtar): the ledger line, the
    record's session id, credit sum, error, the permission it denied and its state (bekliyor, or geri_donus — see
    gecis_nedeni). The ledger line is the larger of the meter's growth (the job's metered credit spending now minus
    what the ledger already holds for it; also for a run without a ResultMessage) and the run's own total_cost_usd
    (tur_maliyeti), once per (job, run); a meter with unpriced calls and no run cost books the reservation instead
    (module docstring). Returns True when it was this job's newest run."""
    before = records.load(durum_dir, job_name)
    if before is None or str(before.get(K.SDK_RUN) or "") != str(result.get("n")):
        return False
    session = result.get("oturum") if SESSION_ID.fullmatch(str(result.get("oturum") or "")) else ""
    meta = dict(before)
    if session:  # the run's own transcript, also when the record does not name it yet
        meta[records.SESSION_IDS] = records.session_ids(meta) + [session]
    _, api_spent, unpriced = olcum(meta, taze=True, ayrinti=True)  # outside the lock: the transcripts may be large
    req = istek(durum_dir, job_name, result.get("n")) or {}
    with jobs.locked():
        rec = records.load(durum_dir, job_name)
        if rec is None or str(rec.get(K.SDK_RUN) or "") != str(result.get("n")):
            return False  # a newer run (or no record): this result is history
        n = int(result["n"])
        _, recorded = olcum(rec)
        booked_before = is_harcamasi(durum_dir, job_name)
        usd = max(0.0, max(api_spent, recorded) - booked_before)
        own, basis = tur_maliyeti(result, req), MEASURED
        if unpriced is None or unpriced > 0:
            _log(f"{job_name} run {n}: the transcript meter is not trustworthy "
                 f"({'unreadable' if unpriced is None else f'{unpriced} unpriced model call(s)'})")
            if own is None:
                own, basis = _number(req.get("azami_usd")), RESERVED  # the conservative fallback: the run's whole cap
        if own is not None:
            usd = max(usd, own)
        defter_ekle(durum_dir, job_name, n, session, usd, now, basis, rec.get(K.PROJECT), req.get("model"))
        fields = {K.SDK_USD: f"{is_harcamasi(durum_dir, job_name):g}",
                  K.SDK_ERROR: str(result.get("hata") or "")[:300]}
        if session:
            fields[K.SDK_SESSION] = session
        denied = [str(t)[:60] for t in result.get("izinler") or [] if isinstance(t, str)]
        if denied:
            fields[K.SDK_PERMISSION] = f"{n}:{denied[0]}"
        if rec.get(K.SDK_STATE) in (CALISIYOR, BEKLIYOR):
            reason = gecis_nedeni(result, req)
            if reason:
                fields.update({K.SDK_STATE: GERI_DONUS, K.API_FALLBACK: reason[:300]})
            else:
                fields[K.SDK_STATE] = BEKLIYOR
        records.update(durum_dir, job_name, fields, create=False)
        if session:
            records.add_session_ids(durum_dir, job_name, [session], current=session)
    return True


def kurtar(durum_dir, job_name, grace_s=60):
    """The post office's check of a job whose run should be going: a result that was not applied (a crash between the
    steps) is applied; a run whose runner died without a result gets a `kesildi` result (the post office then stops the
    job `tikandi`, _api_died). Returns True when something was done."""
    rec = records.load(durum_dir, job_name) or {}
    if rec.get(K.SDK_STATE) != CALISIYOR:
        return False
    n = str(rec.get(K.SDK_RUN) or "")
    if not n.isdigit():
        return False
    done = sonuc(durum_dir, job_name, n)
    if done is not None:
        return uygula(durum_dir, job_name, done)
    if runner_alive(rec.get(K.SDK_PID), job_name):
        return False
    try:
        age = time.time() - os.path.getmtime(_path(durum_dir, job_name, n, "istek.json"))
    except OSError:
        age = grace_s + 1
    if age < grace_s:
        return False  # the runner may not have written anything yet
    yetimleri_durdur(rec.get(K.SDK_PID))  # its claude child must not go on spending after the run is settled
    req = istek(durum_dir, job_name, n) or {}
    result = {"n": int(n), "is": job_name, "tur": "kesildi", "kurtarma": True, "arac": None, "usd": None,
              "ariza": ariza.DIED,  # with its session: the owner can let the job go on where it stopped
              "oturum": req.get("oturum_kimligi") or req.get("devam_kimligi") or "",
              "hata": "API kredisi koşucusu yarıda kesildi (rapor gelmedi)", "durduruldu": False}
    with jobs.locked():
        if runner_alive(rec.get(K.SDK_PID), job_name) or \
                not _write_new_json(_path(durum_dir, job_name, n, "sonuc.json"), result):
            done = sonuc(durum_dir, job_name, n)
            return uygula(durum_dir, job_name, done) if done is not None else False
    return uygula(durum_dir, job_name, result)


def suresi_dolu_devret(durum_dir, job_name, neden):
    """After the credit's end stopped a run: an API job whose run is over (bekliyor) is marked geri_donus with the
    reason, so the post office hands it to the subscription (or asks the owner). True when it was marked."""
    with jobs.locked():
        rec = records.load(durum_dir, job_name) or {}
        if rec.get(K.BILLING) != API or rec.get(K.SDK_STATE) != BEKLIYOR:
            return False
        records.update(durum_dir, job_name, {K.SDK_STATE: GERI_DONUS, K.API_FALLBACK: str(neden)[:300]},
                       create=False)
    return True


def arac_kullandi(durum_dir, job_name):
    """True when any run of the job used a tool (or its result cannot be read): the folder may hold its work."""
    base = folder(durum_dir, job_name)
    try:
        files = [n for n in os.listdir(base) if n.endswith(".sonuc.json")]
    except OSError:
        return False
    for name in files:
        data = _read_json(os.path.join(base, name))
        if data is None or not isinstance(data.get("arac"), int) or data["arac"] > 0:
            return True
    return False


def devralma_metni(durum_dir, job_name):
    """(task, extra prompt section) for the subscription session that takes the job over: the original task from
    request 1 and why (the credit ran out), with `git status` first when an API run had worked in the folder."""
    rec = records.load(durum_dir, job_name) or {}
    first = istek(durum_dir, job_name, 1) or {}
    parts = ["\n\n## API kredisinden aboneliğe devralma\nBu iş önce ofisin API kredisiyle çalışan bir oturumda "
             f"başlamıştı; kredi bitti ya da yetmedi ({rec.get(K.API_FALLBACK) or 'neden bilinmiyor'}). İşi sen "
             "sürdürüyorsun."]
    if arac_kullandi(durum_dir, job_name):
        parts.append("Önceki oturum klasörde değişiklik yapmış olabilir: önce `git status` ve `git diff` ile bak, "
                     "doğru olanı koru, eksik olanı tamamla.")
    return first.get("gorev") or "", "\n".join(parts)


# --- the CEO and the one-shot calls (owner decision 2026-12-07: everything on the credit while it is usable) ---
#
# The CEO (bin/ceo.py): while the credit is usable (ceo_yetmez_nedeni == "") every message to the CEO is ONE SDK run of
# the runner (`sdk_kosucu.py ceo <durum> <n>`): cwd = this folder, the CEO's system text appended to Claude Code's own,
# the folder's own settings (the CLI loads them as for a background session), resume = the CEO's session id,
# max_budget_usd = ofis.json api_kredisi.ceo_mesaj_sinir_usd (default $2) capped by the remaining credit. Its files are
# durum/api_ceo/<n>.istek.json / .sonuc.json / .log; ceo.json keeps sdk_calisma / sdk_pid / sdk_durum. The runner books
# the run in the ledger ("is": "ceo"): the transcript meter's growth of the CEO session during the run.
#
# One-shot calls (`claude -p … --output-format json`: the managers, the review panel's referee / security reviewer /
# evidence call, the NPC chat): tek_argv() turns such an argv into the runner's (`sdk_kosucu.py tek <durum> <id>`) when
# the credit covers the call's --max-budget-usd; the runner prints the very same JSON line `claude -p` prints (result,
# total_cost_usd, is_error, subtype, usage, session_id), so the callers parse it unchanged. It books the call in the
# ledger ("is": "tek:<kaynak>"). Anything the translation does not know keeps the subscription argv.
CEO_FOLDER = names.STATE_DIRS.API_CEO  # durum/api_ceo/ (the same word in both languages)
CEO_IS = "ceo"
DEFAULT_CEO_CAP = 2.0
TEK_FOLDER = "tek"  # durum/api_kredisi/tek/<id>.istek.json (the runner deletes it once read)
KAYNAK = re.compile(r"[a-z0-9-]{1,40}")
CEO_RETRY_AFTER_CREDIT_S = 3600  # after "credit balance too low" the CEO stays on the subscription this long


def ceo_sinir(cfg):
    """The CEO's per-message cap in USD (ofis.json api_kredisi.ceo_mesaj_sinir_usd, default $2)."""
    raw = config_value(cfg, names.CONFIG.API_CREDIT)
    value = _number(raw.get(names.CONFIG.API_CREDIT.PER_CEO_MESSAGE_CAP_USD)) if isinstance(raw, dict) else None
    return value if value is not None and value > 0 else DEFAULT_CEO_CAP


def kullanilamaz_nedeni(cfg, durum_dir, need, now=None):
    """Why a CEO / one-shot run cannot go on the credit now ("" when it can): the switch, the end date, the estimate
    below `need`, the runner's python."""
    s = ayarlar(cfg)
    if not s["acik"]:
        return "API kredisi kapalı"
    state = kalan(cfg, durum_dir, now)
    if state["suresi_doldu"]:
        return "API kredisinin süresi doldu"
    if state["kalan_tahmini_usd"] < max(need, MIN_RUN_USD):
        return f"kalan API kredisi (tahmini ~${_money(state['kalan_tahmini_usd'])}) ~${_money(need)}'dan az"
    if not python_var(cfg):
        return "Agent SDK'nın python'ı bulunamadı"
    return ""


def ceo_yetmez_nedeni(cfg, durum_dir, now=None):
    return kullanilamaz_nedeni(cfg, durum_dir, ceo_sinir(cfg), now)


def ceo_folder(durum_dir):
    return os.path.join(durum_dir, CEO_FOLDER)


def ceo_dosya(durum_dir, n, suffix):
    return os.path.join(ceo_folder(durum_dir), f"{int(n)}.{suffix}")


def ceo_istek(durum_dir, n):
    return _read_json(ceo_dosya(durum_dir, n, "istek.json"))


def ceo_sonuc(durum_dir, n):
    return _read_json(ceo_dosya(durum_dir, n, "sonuc.json"))


def oturum_maliyeti(cwd, sids, projects_dir=None):
    """The transcript meter's cost (list prices) of the sessions `sids` in folder cwd, a model call counted once across
    them (budget.UsageMeter); 0.0 when none has a transcript yet, None when the meter cannot be read."""
    olc = _oturum_olcumu(cwd, sids, projects_dir)
    return None if olc is None else olc[0]


def _oturum_olcumu(cwd, sids, projects_dir=None):
    """(cost, unpriced calls) of oturum_maliyeti; (0.0, 0) without a transcript; None when the meter cannot be read."""
    sids = [s for s in sids or [] if isinstance(s, str) and SESSION_ID.fullmatch(s)]
    if not sids or not isinstance(cwd, str) or not os.path.isabs(cwd):
        return 0.0, 0
    try:
        import types
        import budget  # lazy: it imports launch
        meta = {K.WORKDIR: cwd, K.SESSION_IDS: ",".join(sids), K.SHORT_ID: ""}
        usage = budget.UsageMeter(projects_dir or projeler_dizini()).usage(types.SimpleNamespace(name="", meta=meta))
    except Exception:  # noqa: BLE001 — the caller falls back
        return None
    if usage is None:
        return 0.0, 0
    cost = float(usage.cost)
    return (cost, int(usage.unpriced or 0)) if cost == cost else None


def ceo_baslat(cfg, durum_dir, n, cwd, oturum, mesaj, ek_sistem, oturum_kimligi="", devam_kimligi="", now=None,
               projects_dir=None):
    """Writes the CEO's request n and starts its detached runner. Returns the Popen. Raises Hata when the credit
    cannot take it (nothing started). The credit check and the reservation happen under the job lock (as a job run's
    start), so two starts never promise the same credit; the runner itself starts outside the lock."""
    import launch  # imports this module
    s = ayarlar(cfg)
    if not isinstance(mesaj, str) or not mesaj.strip():
        raise Hata("boş mesaj")
    if bool(oturum_kimligi) == bool(devam_kimligi) or not SESSION_ID.fullmatch(oturum_kimligi or devam_kimligi):
        raise Hata("CEO oturumunun kimliği geçersiz")
    # read before the lock: the transcript may be large
    before = oturum_maliyeti(cwd, [devam_kimligi], projects_dir) if devam_kimligi else 0.0
    base_usd = son_maliyet(cwd, devam_kimligi, projects_dir) if devam_kimligi else 0.0
    rid = f"ceo-{int(n)}"
    with jobs.locked():
        why = ceo_yetmez_nedeni(cfg, durum_dir, now)
        if why:
            raise KrediYok(why)
        cap = round(min(ceo_sinir(cfg), kalan(cfg, durum_dir, now)["kalan_tahmini_usd"]), 4)
        request = {"n": int(n), "tur": "ceo", "oturum": oturum, "cwd": cwd, "mesaj": mesaj,
                   "ek_sistem": ek_sistem, "oturum_kimligi": oturum_kimligi, "devam_kimligi": devam_kimligi,
                   "hafif": True, "yasak_araclar": list(launch.CEO_DENY),
                   "azami_usd": cap, "olcum_once": before or 0.0, "usd_once": base_usd, "rezerv": rid,
                   "olusturuldu": f"{(now or datetime.now()):%Y-%m-%dT%H:%M:%S}"}
        if not _write_new_json(ceo_dosya(durum_dir, n, "istek.json"), request):
            raise Hata(f"CEO isteği {n} zaten var")
        rezerv_yaz(durum_dir, rid, cap)  # a dead runner is settled by ceo_kurtar (rezerv_kurtar)
    with open(ceo_dosya(durum_dir, n, "log"), "ab") as log:
        try:
            proc = subprocess.Popen([s["python"], "-I", RUNNER, "ceo", durum_dir, str(int(n))], cwd=ROOT,
                                    stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
                                    env=_child_env())
        except OSError as e:
            rezerv_sil(durum_dir, rid)
            raise Hata(f"API kredisi koşucusu başlatılamadı: {type(e).__name__}") from e
    reap()
    _CHILDREN.append(proc)
    rezerv_pid(durum_dir, rid, proc.pid)
    return proc


def ceo_runner_alive(pid, n):
    """The CEO's runner of run n is still going (its pid alive and its command line names run n)."""
    if not _alive(pid):
        return False
    try:
        out = subprocess.run(["ps", "-ww", "-o", "command=", "-p", str(int(pid))], capture_output=True, text=True,
                             timeout=10).stdout
    except (OSError, subprocess.SubprocessError, ValueError):
        return True  # cannot tell: never treat a live process as gone
    return "sdk_kosucu.py" in out and " ceo " in out and out.rstrip().endswith(f" {int(n)}")


def ceo_defter(durum_dir, req, result, projects_dir=None, now=None):
    """Books a CEO run once: the larger of the meter's growth of the CEO session(s) during the run (the resumed id and
    the result's) and the run's own total_cost_usd (tur_maliyeti: minus the cost the CLI restored on resume). A meter
    that cannot be read or holds unpriced calls is not trusted: without a run cost the reservation (azami_usd) is
    booked. Returns the USD it booked (None: already)."""
    sids = [i for i in (req.get("devam_kimligi"), req.get("oturum_kimligi"), result.get("oturum")) if i]
    olc = _oturum_olcumu(req.get("cwd"), list(dict.fromkeys(sids)), projects_dir)
    usd = 0.0 if olc is None else max(0.0, olc[0] - (_number(req.get("olcum_once")) or 0.0))
    own, basis = tur_maliyeti(result, req), MEASURED
    if olc is None or olc[1] > 0:
        _log(f"CEO run {req.get('n')}: the transcript meter is not trustworthy")
        if own is None:
            own, basis = _number(req.get("azami_usd")), RESERVED
    if own is not None:
        usd = max(usd, own)
    booked = defter_ekle(durum_dir, CEO_IS, req["n"], result.get("oturum") or "", usd, now, basis,
                         model=req.get("model"))
    rezerv_sil(durum_dir, req.get("rezerv") or f"ceo-{int(req['n'])}")
    return round(usd, 6) if booked else None


def ceo_kurtar(durum_dir, n, pid, grace_s=60, projects_dir=None):
    """The result of CEO run n: its own (booked here too, idempotently: the runner may have died between writing it
    and booking it), or — its runner gone without one — a `kesildi` result booked from the meter. None while the
    runner may still be going."""
    done = ceo_sonuc(durum_dir, n)
    if done is not None:
        req = ceo_istek(durum_dir, n)
        if req is not None and req.get("cwd"):
            ceo_defter(durum_dir, req, done, projects_dir)
        return done
    if pid is not None and ceo_runner_alive(pid, n):
        return None
    try:
        age = time.time() - os.path.getmtime(ceo_dosya(durum_dir, n, "istek.json"))
    except OSError:
        age = grace_s + 1
    if age < grace_s:
        return None
    if pid is not None:
        yetimleri_durdur(pid)
    req = ceo_istek(durum_dir, n) or {"n": int(n)}
    result = {"n": int(n), "tur": "kesildi", "oturum": "", "usd": None, "arac": None,
              "hata": "API kredisi koşucusu yarıda kesildi", "durduruldu": False, "hata_mi": True}
    if not _write_new_json(ceo_dosya(durum_dir, n, "sonuc.json"), result):
        return ceo_kurtar(durum_dir, n, None, grace_s, projects_dir)  # written meanwhile: book that one
    if req.get("cwd"):
        ceo_defter(durum_dir, req, result, projects_dir)
    else:
        rezerv_sil(durum_dir, f"ceo-{int(n)}")
    return result


# --- one-shot calls ---

_BOOL_FLAGS = {"--strict-mcp-config": "strict-mcp-config", "--safe-mode": "safe-mode",
               "--no-session-persistence": "no-session-persistence",
               "--disable-slash-commands": "disable-slash-commands"}
_VALUE_FLAGS = ("--model", "--max-budget-usd", "--permission-mode", "--permission-prompts", "--tools", "--effort",
                "--system-prompt", "--output-format")


def tek_ayristir(argv):
    """The fields of a `<claude> -p [options] <prompt>` argv with `--output-format json` ({model, butce, izin_modu,
    izin_sorulari, araclar, effort, sistem, bayraklar, istem}), or None when it holds anything else (then the call
    stays on the subscription)."""
    if not isinstance(argv, (list, tuple)) or len(argv) < 3 or argv[1] != "-p":
        return None
    args, out, prompt = list(argv[2:]), {"bayraklar": []}, None
    i = 0
    while i < len(args):
        a = args[i]
        if a in _BOOL_FLAGS:
            out["bayraklar"].append(_BOOL_FLAGS[a])
            i += 1
        elif a in _VALUE_FLAGS:
            if i + 1 >= len(args) or a in out:
                return None
            out[a] = args[i + 1]
            i += 2
        elif isinstance(a, str) and not a.startswith("-") and prompt is None:
            prompt = a
            i += 1
        else:
            return None
    budget = _float_or_none(out.get("--max-budget-usd"))
    if prompt is None or not prompt.strip() or out.get("--output-format") != "json" or budget is None or budget <= 0:
        return None
    return {"model": out.get("--model") or None, "butce": budget, "izin_modu": out.get("--permission-mode") or None,
            "izin_sorulari": out.get("--permission-prompts"), "araclar": out.get("--tools"),
            "effort": out.get("--effort") or None, "sistem": out.get("--system-prompt"),
            "bayraklar": out["bayraklar"], "istem": prompt}


def tek_argv(cfg, durum_dir, argv, kaynak, now=None):
    """`claude -p … --output-format json` → the runner's argv when the API credit covers the call's --max-budget-usd;
    else argv unchanged (the subscription). The runner prints the same JSON line. Never raises."""
    try:
        fields = tek_ayristir(argv)
        if fields is None or not KAYNAK.fullmatch(str(kaynak)) or not ayarlar(cfg)["acik"]:
            return list(argv)
        rid = f"tek-{uuid.uuid4().hex[:20]}"
        kaynak_is = f"tek:{kaynak}"
        # a pre-assigned session id: the post office can meter a runner that died (rezerv_kurtar)
        fields.update({"kaynak": kaynak, "rezerv": rid, "n": int(uuid.uuid4().hex[:12], 16),
                       "oturum_kimligi": str(uuid.uuid4()),
                       "olusturuldu": f"{(now or datetime.now()):%Y-%m-%dT%H:%M:%S}"})
        path = os.path.join(_ledger_dir(durum_dir), TEK_FOLDER, f"{rid}.istek.json")
        with jobs.locked():  # the check and the reservation together, as a job run's start (never a process inside)
            if kullanilamaz_nedeni(cfg, durum_dir, fields["butce"], now):
                return list(argv)
            if not _write_new_json(path, fields):
                return list(argv)
            rezerv_yaz(durum_dir, rid, fields["butce"], **{"is": kaynak_is, "n": fields["n"],
                                                           "oturum": fields["oturum_kimligi"]})
        return [ayarlar(cfg)["python"], "-I", RUNNER, "tek", durum_dir, rid]
    except Exception:  # noqa: BLE001 — a failure here must never stop the call: the subscription path stays
        return list(argv)


def kosucu_argv_mi(argv):
    """True for an argv tek_argv returned (denetci.run_capture gives it the runner's environment)."""
    return isinstance(argv, (list, tuple)) and len(argv) == 6 and argv[1] == "-I" and argv[2] == RUNNER and \
        argv[3] == "tek"


def kosucu_ortami():
    """The runner's environment (no subscription token, no inherited key)."""
    return _child_env()


def tek_istek_oku(durum_dir, rid):
    """Reads and deletes a one-shot request (it is used once)."""
    if not REZERV_ID.fullmatch(str(rid)) or not str(rid).startswith("tek-"):
        return None
    path = os.path.join(_ledger_dir(durum_dir), TEK_FOLDER, f"{rid}.istek.json")
    data = _read_json(path)
    with contextlib.suppress(OSError):
        os.unlink(path)
    return data


def tek_defter(durum_dir, req, result, cwd, projects_dir=None, now=None):
    """Books a one-shot call once: the larger of the meter of its own (fresh) session and its total_cost_usd; a meter
    that cannot be read or holds unpriced calls is not trusted: without a total_cost_usd the call's cap is booked."""
    olc = _oturum_olcumu(cwd, [result.get("oturum")], projects_dir) if result.get("oturum") else (0.0, 0)
    own, basis = _number(result.get("usd")), MEASURED
    if olc is None or olc[1] > 0:
        _log(f"one-shot call {req.get('rezerv')}: the transcript meter is not trustworthy")
        if own is None:
            own, basis = _number(req.get("butce")), RESERVED
    usd = max(0.0 if olc is None else olc[0], own or 0.0)
    defter_ekle(durum_dir, f"tek:{req.get('kaynak') or 'bilinmiyor'}", req["n"], result.get("oturum") or "", usd,
                now, basis, model=req.get("model"))
    rezerv_sil(durum_dir, req.get("rezerv") or "")
    return round(usd, 6)


# --- the page ---

def sayfa(cfg, durum_dir, now=None):
    """/api/state.api_kredisi: the estimate (kalan) — never anything about the key."""
    out = kalan(cfg, durum_dir, now)
    out["birim"] = "USD"
    return out


def kimlik_degistir(cfg, durum_dir, job_name, kimlik, now=None):
    """The page's per-job toggle: flips a `sirada` job's payer (record kimlik, note yurutucu). Raises Hata (409 when the
    job is no longer queued). Returns {is, kimlik}. Any spelling of the payer is understood (names.BILLING)."""
    kimlik = names.canon(names.BILLING, kimlik)
    if kimlik not in KIMLIKLER:
        raise Hata(f"kimlik must be {ABONELIK} or {API}")
    if kimlik == API and not ayarlar(cfg)["acik"]:
        raise Hata("API kredisi kapalı")
    vault = _vault(cfg)
    with jobs.locked(vault):
        try:
            job = jobs.load(vault, job_name)
        except jobs.JobError as e:
            raise Hata(str(e)) from e
        status = job.meta.get(names.FM_KEYS.STATUS)
        if status != names.STATUS.QUEUED:
            raise Hata(f"{job.name} '{status}'; yalnız sıradaki bir işin ödeme yolu değişir")
        rec = records.load(durum_dir, job.name)
        if rec is None:
            raise Hata(f"{job.name} işinin sunucu kaydı yok")
        if rec.get(K.EXTERNAL_CODER):
            raise Hata("dış kodlayıcının işi API kredisiyle çalışmaz")
        records.update(durum_dir, job.name, {K.BILLING: kimlik}, create=False)
        try:
            jobs.update(vault, job.name, fields={names.FM_KEYS.RUNNER: YURUTUCU_NOTU if kimlik == API else "claude"},
                        expect=(names.STATUS.QUEUED,))
        except jobs.JobError:
            pass  # the record is what the server acts on; the note is for reading
    return {"is": job.name, "kimlik": kimlik}


if __name__ == "__main__":
    print("bin/api_kredisi.py is a library; the runner is bin/sdk_kosucu.py", file=sys.stderr)
    sys.exit(2)
