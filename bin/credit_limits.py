"""The office's daily / weekly / monthly limits on the API credit, and the credit's totals (docs/developer/budgets.md;
owner decisions 2026-12-22). Real money only: Claude subscription usage has the plan's own windows (bin/limitler.py).

office.json `api_credit`: daily_limit_usd, weekly_limit_usd, monthly_limit_usd (each alone; missing = no limit) and
limits_since (set when the first limit is saved: earlier runs do not count against a limit). Periods follow the office time
zone, a week starts on Monday, and a run counts on the day it ended (its ledger line).

At 80 % the CEO gets one notice per period. At 100 % new API credit jobs stay queued (`hold`, called by
dispatcher.start_gate under the job lock) and one card asks the owner: A wait, B raise this period once more by the same
amount, C start the jobs queued now on the subscription. A job never moves to the subscription because of a limit without
that answer. Work that already runs goes on, with its Checks and corrections, and so does the CEO; both are counted.

`hold` adds what running work may still spend (api_kredisi.canli: the larger of the metered cost and the reservation) and
what a job between its gate and its first run will reserve, so two starts cannot both take the last share. The notices and
the card use only what was really metered: a reservation comes and goes.

State: state/api_credit/limits.json {told: {period: {key, warned, full}}, extra: {period: {key, base, since, usd}}, card: {note, keys,
offer: {period: {limit, raised}}, choice}} — written only here, under the job lock.
"""
import os
import re
from datetime import datetime, timedelta

import api_kredisi
import dil
import jobs
import model_durum
import names
import records

A = names.CONFIG.API_CREDIT
K = names.RECORD_KEYS
F = names.FM_KEYS
S = names.STATUS
PERIODS = ("day", "week", "month")
KEYS = {"day": A.DAILY_LIMIT_USD, "week": A.WEEKLY_LIMIT_USD, "month": A.MONTHLY_LIMIT_USD}
LABEL = {"day": dil.N_("günlük"), "week": dil.N_("haftalık"), "month": dil.N_("aylık")}
NEAR = 0.8
STATE_FILE = "limits.json"
READINGS_FILE = "console.json"  # the last two balances the owner read in the Console: [{at, balance, booked}]
WAIT, RAISE, SUBSCRIPTION = "A", "B", "C"
TOP = 5
OTHER = "@other"  # the project row of the managers', reviewers' and NPC chat's calls


def _path(durum_dir, name=STATE_FILE):
    return os.path.join(api_kredisi._ledger_dir(durum_dir), name)


def _load(durum_dir):
    data = api_kredisi._read_json(_path(durum_dir))
    data = data if isinstance(data, dict) else {}
    return {k: data[k] if isinstance(data.get(k), dict) else {} for k in ("told", "extra", "card")}


def _save(durum_dir, state):
    records._write(_path(durum_dir), state)


def usd(value):
    return f"${value:.2f}"


# --- limits and periods ---

def limits(cfg):
    """{period: usd} of the limits that are set."""
    raw = api_kredisi.config_value(cfg, A)
    raw = raw if isinstance(raw, dict) else {}
    out = {}
    for period, key in KEYS.items():
        value = api_kredisi._number(raw.get(key))
        if value is not None and value > 0:
            out[period] = float(value)
    return out


def _since(cfg):
    raw = api_kredisi.config_value(cfg, A)
    return api_kredisi._when(raw.get(A.LIMITS_SINCE)) if isinstance(raw, dict) else None


def _basis(cfg, period, key):
    """What a raise was given for: the period, the amount set then and when counting started. A limit that was changed, or
    removed and set again, is the owner's newer word and ends the raise."""
    since = _since(cfg)
    return {"key": key, "base": limits(cfg).get(period), "since": since.isoformat() if since else ""}


def _zone(cfg):
    return model_durum.office_tz(model_durum.saat_dilimi(cfg or {}))


def _local(cfg, now=None):
    return api_kredisi._now_aware(now).astimezone(_zone(cfg))


def _start(period, local):
    day = local.replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "week":
        return day - timedelta(days=day.weekday())
    return day.replace(day=1) if period == "month" else day


def _end(period, local):
    """The start of the next period."""
    start = _start(period, local)
    if period == "month":
        return (start + timedelta(days=32)).replace(day=1)
    return start + timedelta(days=7 if period == "week" else 1)


def period_key(period, local):
    return f"{_start(period, local):%Y-%m-%d}"


def _entry_time(entry, zone):
    """When the run ended, in the office zone (the ledger's stamp is this Mac's local time), or None."""
    try:
        return datetime.fromisoformat(str(entry.get("zaman"))).astimezone(zone)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def status(cfg, durum_dir, now=None):
    """[{period, key, limit, extra, used, full, near}] of the limits that are set; [] without one, or while the credit is
    off. used: the ledger's lines of the period since limits_since, plus what running work was metered at."""
    wanted = limits(cfg)
    if not wanted or not api_kredisi.ayarlar(cfg)["acik"]:
        return []
    local, zone, since = _local(cfg, now), _zone(cfg), _since(cfg)
    entries = [(_entry_time(e, zone), float(e["usd"])) for e in api_kredisi.defter(durum_dir)]
    live = api_kredisi.canli(durum_dir, yalniz_olculen=True)
    extra, out = _load(durum_dir)["extra"], []
    for period in PERIODS:
        if period not in wanted:
            continue
        start, key = _start(period, local), period_key(period, local)
        first = max(start, since) if since is not None else start
        end = _end(period, local)
        # rounded before it is compared: ten times $0.10 is $1.00
        used = round(sum(u for t, u in entries if t is not None and first <= t < end) + live, 6)
        raised = extra.get(period) if isinstance(extra.get(period), dict) else {}
        more = (api_kredisi._number(raised.get("usd")) or 0.0) \
            if {k: v for k, v in raised.items() if k != "usd"} == _basis(cfg, period, key) else 0.0
        limit = round(wanted[period] + more, 2)
        out.append({"period": period, "key": key, "limit": limit, "extra": round(more, 2),
                    "used": used, "full": used >= limit, "near": used >= round(NEAR * limit, 6)})
    return out


# --- the gate ---

def _pays(rec):
    """True when the credit pays the job's next run: not once the credit could not cover it and its next run is the
    subscription's (the record keeps `api` until that run starts)."""
    return rec.get(K.BILLING) == api_kredisi.API and \
        rec.get(K.SDK_STATE) not in (api_kredisi.GERI_DONUS, api_kredisi.SORULDU)


def on_credit(durum_dir, job):
    return _pays(records.load(durum_dir, job.name) or {})


def _messaged(durum_dir):
    """The jobs a message waits for in the outbox (a resume or an answer): each will start a run."""
    out = set()
    for folder in names.dirs(names.STATE_DIRS.OUTBOX, "state_dirs"):
        try:
            files = [n for n in os.listdir(os.path.join(durum_dir, folder)) if n.endswith(".json")]
        except OSError:
            continue
        for name in files:
            data = api_kredisi._read_json(os.path.join(durum_dir, folder, name))
            if isinstance(data, dict) and isinstance(data.get("is"), str):
                out.add(data["is"])
    return out


def _reserved(cfg, durum_dir):
    """What running work may still spend beyond its metered cost, with the jobs that passed the gate and have no run yet
    (starting, or resumed and its message not delivered)."""
    messaged = _messaged(durum_dir)
    total = api_kredisi.canli(durum_dir) - api_kredisi.canli(durum_dir, yalniz_olculen=True)
    for job in jobs.list_jobs(api_kredisi._vault(cfg), (jobs.ACTIVE,)):
        if job.meta.get(F.STATUS) != S.STARTING and \
                not (job.meta.get(F.STATUS) == S.RUNNING and job.name in messaged):
            continue
        rec = records.load(durum_dir, job.name) or {}
        if _pays(rec) and rec.get(K.SDK_STATE) != api_kredisi.CALISIYOR:
            spent = api_kredisi._float_or_none(rec.get(K.SPENT_USD)) or 0.0
            total += max(0.0, api_kredisi.gereken(cfg, rec.get(K.BUDGET_USD)) - spent)
    return max(0.0, total)


def hold_reason(cfg, durum_dir, now=None):
    """Why no new API credit job may start now ({period, limit, used, reserved}), or None."""
    rows = status(cfg, durum_dir, now)
    if not rows:
        return None
    reserved = _reserved(cfg, durum_dir)
    for row in rows:
        if round(row["used"] + reserved, 6) >= row["limit"]:
            return {**row, "reserved": round(reserved, 6)}
    return None


def hold(cfg, durum_dir, job, now=None):
    """hold_reason for this job: None for a job the credit does not pay."""
    if not limits(cfg) or not on_credit(durum_dir, job):
        return None
    return hold_reason(cfg, durum_dir, now)


def reason_text(reason, cfg="tr"):
    """A short line for a waiting job."""
    if not reason:
        return ""
    if reason["full"]:
        return dil.t("API kredisinin {donem} sınırı doldu ({kullanilan} / {sinir})", cfg,
                     donem=dil.t(LABEL[reason["period"]], cfg), kullanilan=usd(reason["used"]),
                     sinir=usd(reason["limit"]))
    return dil.t("API kredisinin {donem} sınırında kalan payı çalışan işler tutuyor ({kullanilan} / {sinir})", cfg,
                 donem=dil.t(LABEL[reason["period"]], cfg), kullanilan=usd(reason["used"]), sinir=usd(reason["limit"]))


# --- the owner's answer (ofis.py cevapla) ---

def is_card(durum_dir, note):
    return bool(note) and _load(durum_dir)["card"].get("note") == note


def _waiting(cfg, durum_dir):
    import dispatcher  # lazy: it calls this module
    return [j for j in dispatcher.queued(api_kredisi._vault(cfg)) if on_credit(durum_dir, j)]


def choice_of(text, options):
    """The option an answer names, only when it is exactly the letter ("B", "B)", "B şıkkı") or the whole option line
    ("B) <text>", "B — <text>"): a letter with a condition behind it never moves real money. Else ""."""
    said = " ".join(str(text or "").split()).casefold()
    for o in options:
        code, line = o["kod"].casefold(), " ".join(o["metin"].split()).casefold()
        if said in (code, code + ")", code + ".", code + " şıkkı") or \
                said in (f"{code}{sep}{line}" for sep in (") ", ". ", " — ", " - ", ": ")):
            return o["kod"]
    return ""


def answer(cfg, durum_dir, choice, now=None):
    """Applies the card's option (choice_of) once. Returns what happened, for the CEO. A raise goes to
    the amount the card showed, whatever the Settings tab says meanwhile; a repeated answer (the office stopped before
    the card was marked answered) applies nothing again."""
    with jobs.locked():
        state = _load(durum_dir)
        if state["card"].get("choice"):
            return {"choice": state["card"]["choice"], "moved": [], "already": True}
        if choice not in (WAIT, RAISE, SUBSCRIPTION):
            return {"choice": "", "moved": []}  # the card keeps waiting
        offer = state["card"].get("offer") if isinstance(state["card"].get("offer"), dict) else {}
        keys = state["card"].get("keys") if isinstance(state["card"].get("keys"), dict) else {}
        out = {"choice": choice, "moved": []}
        if choice == RAISE:
            raised = {}
            base = limits(cfg)
            for row in status(cfg, durum_dir, now):
                period = row["period"]
                shown = offer.get(period, {}).get("raised")
                # a period that ended meanwhile needs no raise, nor a limit that is already higher
                if keys.get(period) == row["key"] and shown and shown > row["limit"]:
                    state["extra"][period] = {**_basis(cfg, period, row["key"]), "usd": round(shown - base[period], 2)}
                    raised[period] = shown
            out["raised"] = raised
        elif choice == SUBSCRIPTION and not any(r["full"] and keys.get(r["period"]) == r["key"]
                                                for r in status(cfg, durum_dir, now)):
            out["expired"] = True  # the period ended or the limit was raised: the jobs start on the credit by themselves
        elif choice == SUBSCRIPTION:
            for job in _waiting(cfg, durum_dir):
                try:
                    api_kredisi.kimlik_degistir(cfg, durum_dir, job.name, api_kredisi.ABONELIK)
                    out["moved"].append(jobs.stem(job.name))
                except (api_kredisi.Hata, OSError):
                    continue  # it left the queue meanwhile, or has no record
        state["card"]["choice"] = choice
        _save(durum_dir, state)
    return out


def _raised(cfg, row):
    """The limit the card offers: once more the amount set on the Settings tab."""
    return round(row["limit"] + limits(cfg)[row["period"]], 2)


# --- the server's pass ---

class CreditLimits:
    """The notices and the card (see the module doc)."""

    def __init__(self, cfg, durum_dir, ceo, now=None, log=None):
        self.cfg, self.durum_dir, self.ceo, self.now = cfg, durum_dir, ceo, now  # cfg, now: callables
        self.log = log or (lambda line: None)

    def _tell(self, row, full, cfg):
        kind = "100" if full else "80"
        fields = {"donem": dil.t(LABEL[row["period"]], cfg), "kullanilan": usd(row["used"]), "sinir": usd(row["limit"])}
        import sahip
        text = dil.t("API kredisinin {donem} sınırı doldu ({kullanilan} / {sinir}, gerçek para). Yeni kredi işleri "
                     "sırada bekliyor; çalışan işler sürüyor. {sahip_e} tek satırla söyle: karar kartı bekliyor.", cfg,
                     sahip_e=sahip.e(cfg), **fields) if full else \
            dil.t("API kredisinin {donem} sınırının %80'i geçildi ({kullanilan} / {sinir}, gerçek para). {sahip_e} tek "
                  "satırla söyle; bir şey durdurulmadı.", cfg, sahip_e=sahip.e(cfg), **fields)
        self.ceo.enqueue(names.PREFIXES.SYSTEM + text,
                         f"credit-limit-{row['period']}-{row['key']}-{kind}-{int(row['limit'] * 100)}")

    def _open_card(self, cfg, rows, now):
        import model_secimi
        import ofis
        vault = api_kredisi._vault(cfg)
        base = f"{now:%Y-%m-%d}-{names.OFFICE_PROJECT}-credit-limit"
        note = next(n for n in (f"{base}{x}.md" for x in [""] + [f"-{i}" for i in range(2, 1000)])
                    if not os.path.lexists(model_secimi.decision_path(vault, n)))
        lines = [dil.t("- {donem}: {kullanilan} / {sinir}", cfg, donem=dil.t(LABEL[r["period"]], cfg),
                       kullanilan=usd(r["used"]), sinir=usd(r["limit"])) for r in rows]
        raised = ", ".join(f"{dil.t(LABEL[r['period']], cfg)} {usd(_raised(cfg, r))}" for r in rows)
        question = dil.t("API kredisi (gerçek para) sınırı doldu:", cfg) + "\n" + "\n".join(lines) + "\n" + \
            dil.t("Yeni kredi işleri sırada bekliyor. Çalışan işler ve CEO sürüyor. Ne yapalım?", cfg)
        options = [{"kod": WAIT, "metin": dil.t("Bekle: dönem bitince işler kendiliğinden başlar", cfg)},
                   {"kod": RAISE, "metin": dil.t("Yalnız bu dönem için artır: {yeni}", cfg, yeni=raised)},
                   {"kod": SUBSCRIPTION, "metin": dil.t("Şu an sırada bekleyen kredi işlerini abonelikle başlat", cfg)}]
        model_secimi._write_note(vault, note, ofis.question_card(
            dil.t("API kredisi sınırı doldu", cfg), question, names.OFFICE_PROJECT, options, [], now, cfg))
        return note

    def _close_card(self, cfg, note):
        import paralel
        paralel._close_card(api_kredisi._vault(cfg), note)

    def check(self):
        """One pass; returns [(period, "80" | "100")] of the notices sent."""
        cfg = self.cfg()
        now = self.now() if self.now else datetime.now()
        sent = []
        with jobs.locked():
            before = _load(self.durum_dir)
            state = _load(self.durum_dir)
            if not limits(cfg) and not state["card"].get("note"):
                return []
            rows = status(cfg, self.durum_dir, now)
            for row in rows:
                told = state["told"].get(row["period"])
                # a raised limit starts its warnings again
                if not isinstance(told, dict) or (told.get("key"), told.get("limit")) != (row["key"], row["limit"]):
                    told = {"key": row["key"], "limit": row["limit"], "warned": False, "full": False}
                if row["full"] and not told["full"]:
                    self._tell(row, True, cfg)
                    told.update(full=True, warned=True)
                    sent.append((row["period"], "100"))
                elif row["near"] and not told["warned"]:
                    self._tell(row, False, cfg)
                    told["warned"] = True
                    sent.append((row["period"], "80"))
                state["told"][row["period"]] = told
            self._card(cfg, state, [r for r in rows if r["full"]], now)
            if state != before:
                _save(self.durum_dir, state)
        return sent

    def _card(self, cfg, state, full, now):
        """Opens the card a full limit needs, and closes an open one that nothing needs any more."""
        card = state["card"]
        keys = card.get("keys") if isinstance(card.get("keys"), dict) else {}
        offer = card.get("offer") if isinstance(card.get("offer"), dict) else {}
        covered = [r for r in full if keys.get(r["period"]) == r["key"]
                   and offer.get(r["period"], {}).get("limit") == r["limit"]]
        if card.get("note") and not card.get("choice"):  # not answered yet
            if full and len(covered) == len(full):
                return
            # the period ended, the limit was changed on the Settings tab, or another limit is full too: its text is old
            self._close_card(cfg, card["note"])
            state["card"] = card = {}
            covered = []
        if not full:
            return
        new = [r for r in full if r not in covered]
        # after a raise that is used up, or after C when more credit jobs wait, the owner is asked again; after A never
        again = card.get("choice") == RAISE or \
            (card.get("choice") == SUBSCRIPTION and bool(_waiting(cfg, self.durum_dir)))
        if new or again:
            state["card"] = {"note": self._open_card(cfg, full, now), "keys": {r["period"]: r["key"] for r in full},
                             "offer": {r["period"]: {"limit": r["limit"], "raised": _raised(cfg, r)} for r in full}}

    def run(self, stop_event, interval=20):
        while not stop_event.is_set():
            try:
                self.check()
            except Exception as e:  # noqa: BLE001 — never stops the server
                self.log(f"office: API credit limit check failed: {type(e).__name__}: {e}")
            stop_event.wait(interval)


# --- the totals (GET /api/muhasebe `credit`) ---

def note_reading(durum_dir, balance, now=None):
    """Keeps the balance the owner read in the Console, next to what the office had booked then (the last two)."""
    path = _path(durum_dir, READINGS_FILE)
    booked = sum(float(e["usd"]) for e in api_kredisi.defter(durum_dir)) + \
        api_kredisi.canli(durum_dir, yalniz_olculen=True)
    with jobs.locked():
        data = api_kredisi._read_json(path)
        old = data.get("readings") if isinstance(data, dict) and isinstance(data.get("readings"), list) else []
        records._write(path, {"readings": (old + [{"at": f"{(now or datetime.now()):%Y-%m-%dT%H:%M:%S}",
                                                   "balance": round(float(balance), 2), "booked": round(booked, 6)}])[-2:]})


def _charged(durum_dir):
    """{from, to, charged, booked} between the last two Console readings: charged is how far the balance fell, right only
    when no credit was added in between (the page says so). None without two readings, or when the balance rose."""
    data = api_kredisi._read_json(_path(durum_dir, READINGS_FILE))
    rows = data.get("readings") if isinstance(data, dict) else None
    if not isinstance(rows, list) or len(rows) != 2 or not all(isinstance(r, dict) for r in rows):
        return None
    values = [(api_kredisi._number(r.get("balance")), api_kredisi._number(r.get("booked"))) for r in rows]
    if any(v is None for pair in values for v in pair) or values[1][0] > values[0][0]:
        return None
    return {"from": str(rows[0].get("at") or "")[:10], "to": str(rows[1].get("at") or "")[:10],
            "charged": round(values[0][0] - values[1][0], 2), "booked": round(values[1][1] - values[0][1], 2)}


def _who(entry):
    return "ceo" if entry["is"] == api_kredisi.CEO_IS else "other" if entry["is"].startswith("tek:") else "job"


def _family(model):
    m = re.search(r"fable|opus|sonnet|haiku", str(model or "").lower())
    return m.group(0) if m else str(model or "")


def totals(cfg, durum_dir, now=None):
    """The credit's totals: per period {period, usd, unknown (booked at a reservation), job, ceo, other, live, limit, full},
    this month per project (OTHER: one-shot calls) and per model (family; CEO its own row, "" = not known), this week's TOP jobs, the last two
    Console readings' difference and unreadable ledger lines. All amounts but `charged` are
    list-price estimates. None while the credit was never used and is off."""
    broken = []
    entries = api_kredisi.defter(durum_dir, broken)
    if not entries and not api_kredisi.ayarlar(cfg)["acik"]:
        return None
    zone, local = _zone(cfg), _local(cfg, now)
    dated = [(_entry_time(e, zone), e) for e in entries]
    live = api_kredisi.canli(durum_dir, yalniz_olculen=True)
    rows = {r["period"]: r for r in status(cfg, durum_dir, now)}
    recs = {}

    def rec(entry):
        name = entry["is"]
        if name not in recs:
            try:
                recs[name] = records.load(durum_dir, name) or {}
            except (OSError, ValueError, jobs.JobError):
                recs[name] = {}
        return recs[name]

    periods, chosen = [], {}
    for period in PERIODS:
        start, end = _start(period, local), _end(period, local)
        chosen[period] = [e for t, e in dated if t is not None and start <= t < end]
        sums = {"job": 0.0, "ceo": 0.0, "other": 0.0, "unknown": 0.0}
        for e in chosen[period]:
            sums[_who(e)] += float(e["usd"])
            if e.get("basis") == api_kredisi.RESERVED:
                sums["unknown"] += float(e["usd"])
        row = rows.get(period)
        periods.append({"period": period, **{k: round(v, 6) for k, v in sums.items()}, "live": round(live, 6),
                        "usd": round(sums["job"] + sums["ceo"] + sums["other"] + live, 6),
                        # a limit counts from the day it was set: its own used amount can be below the period's total
                        "limit": row["limit"] if row else None, "limit_used": row["used"] if row else None,
                        "full": bool(row and row["full"])})
    projects, models = {}, {}
    for e in chosen["month"]:
        who = _who(e)
        project = "CEO" if who == "ceo" else OTHER if who == "other" else e.get("project") or rec(e).get(K.PROJECT) or ""
        model = "CEO" if who == "ceo" else _family(e.get("model") or (rec(e).get(K.MODEL) if who == "job" else ""))
        projects[project] = projects.get(project, 0.0) + float(e["usd"])
        models[model] = models.get(model, 0.0) + float(e["usd"])
    top = {}
    for e in chosen["week"]:
        if _who(e) != "job":
            continue
        item = top.setdefault(e["is"], {"note": e["is"], "project": e.get("project") or rec(e).get(K.PROJECT) or "",
                                        "usd": 0.0, "unknown": False})
        item["usd"] = round(item["usd"] + float(e["usd"]), 6)
        item["unknown"] = item["unknown"] or e.get("basis") == api_kredisi.RESERVED

    def listed(groups):
        return [{"name": n, "usd": round(v, 6)} for n, v in sorted(groups.items(), key=lambda x: (-x[1], x[0]))]
    return {"periods": periods, "projects": listed(projects), "models": listed(models),
            "top": sorted(top.values(), key=lambda i: (-i["usd"], i["note"]))[:TOP], "console": _charged(durum_dir),
            "broken_lines": len(broken)}
