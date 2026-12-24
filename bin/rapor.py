"""Group reports (phase 5, ADR-002 "Birleşik rapor"): when every job of a group is final the server writes ONE report
and sends ONE CEO notice. Deterministic code, no model call; runs in the post office thread.

A group (`grup`) is the set of jobs whose server record (durum/isler/<job>.json, bin/records.py) names it: jobs added
with `ofis.py ekle --grup G`, the steps of a workflow (their grup is the workflow id) and jobs escalated from them
(same grup). The record is trusted; the vault note is not read for membership.
A group is complete when every member's note has a final status (bitti, tikandi, iptal, basarisiz), none still waits
for its scorecard row (`karne: bekliyor`: its final spending is not recorded yet) and, for a workflow, its state
(durum/akislar/<grup>/akis.json) is closed (bitti, iptal or ceo).
Then check() writes OFIS/Raporlar/<grup>.md (temp file + os.replace: a half-written report is never read) and queues
the notice "<proje> grubu bitti: … Rapor: [[<grup>]]" under the key rapor-<grup>-v<version>. The state of each group
is durum/raporlar/<grup>.json {grup, surum, iz, bildirilen}: `iz` is the fingerprint of the members' final states
(name, status, end time, devam rounds, and the workflow's state). Unchanged fingerprint → nothing happens; a member
that went on with `ofis.py devam` (or a new member) and finished again changes it → the report is rewritten in place
as the next version and one new notice is sent for it. Every step is idempotent: a crash after the report repeats the
same version, a notice key is queued at most once (the CEO channel's sent log).
A one-job group (no workflow) gets its report without a notice: its job's own done notice told the CEO.
Deployment: the first check creates durum/raporlar/.baslangic.json with the current time; a group whose last job
finished before that gets its report but no notice (no burst of old news).
To keep the group to one message the per-job "işi bitti" notices of a job whose group has more than one job, and every
"akış adımı bitti" notice of a workflow step, are not sent (quiet_done(); logged only) — except while another member
waits for the owner (held or blocked): then the done notice is the CEO's cue to ask him. Notices that need a decision
(soru, takıldı, durduruldu, yükseltme, engel, ilerlemiyor, izin, onay bekliyor, akış durdu) are unchanged.
Correction events (OFIS/Karne/Duzeltmeler-<proje>.md, bin/karne.py) of the group's jobs are listed in the report and
counted as rework.
Self-test jobs (server record `deneme: evet`, owner decision 2026-11-12) stay in the jobs table marked "(deneme)" but are left
out of every total (cost, tokens, verified cost, first pass, rework); the Toplamlar section and the notice say how many
were left out and what they cost (frontmatter `deneme_is`, `deneme_usd`).
"""
import hashlib
import json
import os
import re
from datetime import datetime

import budget
import dil
import jobs
import karne
import launch
import names
import records
import sahip

K = names.FM_KEYS  # note keys (write form); jobs.parse gives the meta canonical
R = names.RECORD_KEYS  # record keys (write form); records.load gives them canonical
S = names.STATUS
C = names.CORRECTION
FOLDER = names.VAULT_DIRS.REPORTS  # in the vault's OFIS folder (write form; readers scan every spelling)
STATE_DIR = names.STATE_DIRS.REPORTS  # durum/raporlar/ (write form; a state of the other spelling is read too)
BASELINE = ".baslangic.json"
SYSTEM_PREFIX = names.PREFIXES.SYSTEM
CEO_HANDLES = names.WORKFLOW_STATUS.CEO  # the workflow / parallel state's "handed to the CEO" outcome
WORKFLOW_CLOSED = (S.DONE, S.CANCELLED, CEO_HANDLES)
QUOTE_MAX = 1200
STATUS_TR = {S.DONE: dil.N_("bitti"), S.STUCK: dil.N_("takıldı"), S.CANCELLED: dil.N_("iptal"),
             S.FAILED: dil.N_("başlatılamadı")}  # the report's words; dil.t in the group notice
KIND_TR = {C.CHECK_FAILED: dil.N_("Kontrol geçmedi"), C.REVIEW_FIX: dil.N_("inceleme düzeltme istedi"),
           C.ESCALATION: dil.N_("bir üst katmana taşındı"), C.RESUME: dil.N_("devam ettirildi"),
           C.NOT_APPROVAL: dil.N_("onay dışı cevap")}
WORKFLOW_RESULT = {S.DONE: dil.N_("{sahip} onayladı"),
                   CEO_HANDLES: dil.N_("onay kartına düz onay dışında bir cevap verildi; CEO ele alıyor"),
                   S.CANCELLED: dil.N_("iptal edildi")}


def _label(table, area, value):
    """A label of a table keyed by write forms (taken at import), for a value of any spelling."""
    entry = area.entry(value)
    if entry is not None:
        for key, text in table.items():
            if area.entry(key) is entry:
                return text
    return table.get(value, value)


def status_label(status, cfg="tr"):
    """"tikandi" / "stuck" -> "takıldı" (cfg in English: "stuck"; bin/dil.py kod)."""
    return dil.t(_label(STATUS_TR, S, status), cfg)


def kind_label(kind, cfg="tr"):
    """A correction kind of any spelling -> its label in cfg's display language (Turkish by default)."""
    return dil.t(_label(KIND_TR, C, kind), cfg)


def _state_status(state):
    """The `durum` of a workflow / parallel state, read in any spelling (bin/migrate_en.py rewrites its value)."""
    return names.canon(S, (state or {}).get("durum"))


def _stable(area, value):
    """A value's spelling that never changes with the write mode or the migration (the fingerprint's: a switch must
    not make every finished group look new)."""
    entry = area.entry(value) if isinstance(value, str) else None
    return entry.write("tr") if entry is not None else value


def _int(value):
    try:
        return max(0, int(str(value).strip()))
    except (TypeError, ValueError):
        return 0


def _float(value):
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        return 0.0


def _time(value):
    try:
        return datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def _quote(text, limit=QUOTE_MAX):
    text = str(text or "").strip()
    if len(text) > limit:
        text = text[:limit].rstrip() + " …"
    return "\n".join("> " + line for line in text.splitlines()) if text else ""


def _cell(text):
    return " ".join(str(text if text is not None else "").split()).replace("|", "\\|")


# --- membership ---

def members(durum_dir, vault=None):
    """{grup: [job names]} from the server records (sorted). With vault a job whose record cannot be used counts by its
    note's group, so the report never leaves it out."""
    folder = os.path.join(durum_dir, records.FOLDER)
    try:
        names = sorted(n for n in os.listdir(folder) if n.endswith(".json") and not n.startswith("."))
    except OSError:
        return {}
    out = {}
    for n in names:
        try:
            name = jobs.check_name(n[:-5])
        except jobs.JobError:
            continue
        rec = records.load(durum_dir, name)
        group = (rec or {}).get(R.GROUP)
        if rec is None and vault and records.unusable(durum_dir, name):
            note = jobs.find(vault, name)
            group = note.meta.get(K.GROUP) if note is not None else None
        if isinstance(group, str) and launch.GROUP_NAME.fullmatch(group):
            out.setdefault(group, []).append(name)
    return out


def _waits_for_deniz(durum_dir, vault, name):
    """A queued member that never starts by itself: held (`beklet`, e.g. a workflow on probation) or blocked
    (`engel`). Read like the dispatcher: the record when it has the key, else the note."""
    job = jobs.find(vault, name)
    if job is None or job.meta.get(K.STATUS) != S.QUEUED:
        return False
    yes = names.YESNO.YES
    return names.canon(names.YESNO, records.get(durum_dir, job, K.HOLD)) == yes or \
        names.canon(names.YESNO, job.meta.get(K.HOLD)) == yes or bool(records.get(durum_dir, job, K.BLOCKED_BY))


def quiet_done(durum_dir, job_name, vault=None):
    """True when a job's own "işi bitti" notice is not sent because the group report will tell: a workflow step, or
    a job whose group has more than one job — unless another member waits for the owner (held or blocked): then the done
    notice is the CEO's cue to ask him, and it is sent."""
    rec = records.load(durum_dir, job_name) or {}
    if rec.get(R.PARALLEL_ROLE) == names.PARALLEL_ROLE.PLAN:  # records.load: the role in the write form
        return True  # a parallel job's planlama job: bin/paralel.py tells the CEO with the split card
    group = rec.get(R.WORKFLOW) or rec.get(R.GROUP)
    if not isinstance(group, str) or not group:
        return False
    others = [n for n in members(durum_dir, vault).get(group, []) if n != jobs.check_name(job_name)]
    if not rec.get(R.WORKFLOW) and not others:
        return False
    if vault and any(_waits_for_deniz(durum_dir, vault, n) for n in others):
        return False
    return True


# --- the report ---

def _workflow(durum_dir, group):
    import akis  # lazy: akis imports this module's neighbours (kontrol), never at import time
    return akis.load_state(durum_dir, group)


def _unusable(durum_dir, group):
    import akis  # lazy
    import paralel
    return akis.unusable(durum_dir, group) or paralel.unusable(durum_dir, group)


def _parallel(durum_dir, group):
    """The state of a parallel job (bin/paralel.py) whose grup this is, or None."""
    import paralel  # lazy
    return paralel.load_state(durum_dir, group)


PARALLEL_RESULT = {S.DONE: dil.N_("birleştirme onaylandı"), S.CANCELLED: dil.N_("kapandı"),
                   CEO_HANDLES: dil.N_("karta düz onay dışında bir cevap verildi; CEO ele alıyor")}


def _parallel_lines(state, cfg="tr"):
    lines = [dil.t("- Sonuç: {sonuc}", cfg, sonuc=dil.t(_label(PARALLEL_RESULT, S, _state_status(state)), cfg))
             + (f" ({_cell(state.get('neden_kapandi'))})" if state.get("neden_kapandi") else ""),
             dil.t("- Parçalar: {n} · hatlar: {hat}", cfg, n=len(state.get("parcalar") or []),
                   hat=len(state.get("hatlar") or []))]
    m = state.get("birlestirme") or {}
    if m:
        k = m.get("kontrol") or {}
        check = (dil.t("çalışmadı (çakışma)", cfg) if m.get("cakismalar") else
                 (dil.t("geçti", cfg) if k.get("cikis") == 0 else
                  dil.t("geçmedi (çıkış {cikis})", cfg, cikis=k.get("cikis"))) if k else dil.t("çalışmadı", cfg))
        lines.append(dil.t("- Birleşik dal: `{dal}` · birleşik Kontrol: {kontrol}", cfg, dal=_cell(m.get("dal")),
                           kontrol=check))
    for key in ("bolme_karti", "birlestirme_karti"):
        if state.get(key):
            lines.append(dil.t("- Kart: [[{kart}]]", cfg, kart=state[key][:-3]))
    return lines


def _codex_review(durum_dir, job):
    """A kod-inceleme done by the review panel (bin/denetci.py): Codex's (and the free models') price is unknown."""
    rec = records.load(durum_dir, job.name) or {}
    return _is_codex_review(rec)


def _is_codex_review(rec):
    return rec.get(R.STEP_KIND) == names.STEP.CODE_REVIEW and rec.get(R.REVIEW_RUNNER) == "codex"


def _cost(durum_dir, job):
    rec = records.load(durum_dir, job.name) or {}
    if _codex_review(durum_dir, job):
        # only the hakem's recorded cost is known (None without a hakem call: the price is wholly unknown)
        spent = _float(rec.get(R.SPENT_USD))
        return spent if spent else None
    return _float(rec.get(R.SPENT_USD) if rec.get(R.SPENT_USD) not in (None, "") else job.meta.get(K.SPENT_USD))


def _tokens(durum_dir, job):
    """The job's recorded tokens (harcanan_token: record first, else note), None when unknown (an older job, Codex)."""
    rec = records.load(durum_dir, job.name) or {}
    if _is_codex_review(rec):
        return None
    value = rec.get(R.SPENT_TOKENS)
    return budget.token_count(value if value not in (None, "") else job.meta.get(K.SPENT_TOKENS))


def _minutes(start, end):
    if start and end and end >= start:
        return round((end - start).total_seconds() / 60)
    return None


def _duration_text(minutes, cfg="tr"):
    if minutes is None:
        return "—"
    if minutes < 120:
        return dil.t("{n} dk", cfg, n=minutes)
    return dil.t("{sa} sa {dk} dk", cfg, sa=minutes // 60, dk=minutes % 60)


def fingerprint(group_jobs, state):
    """The members' final states. Status values are hashed in one fixed spelling (_stable), so the switch to the
    English names (or the migration) does not make a finished group look changed."""
    parts = [[j.name, _stable(S, j.meta.get(K.STATUS, "")), j.meta.get(K.FINISHED, ""), j.meta.get(K.RESUME_COUNT, "")]
             for j in group_jobs]
    if state is not None:
        parts.append(["akis", _stable(S, state.get("durum", "")), state.get("sonuc", "")])
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


def summarise(durum_dir, vault, group, group_jobs, state):
    """Numbers and rows of a complete group (used by the report and the notice)."""
    stems = {jobs.stem(j.name) for j in group_jobs}
    projects = sorted({j.meta.get(K.PROJECT, "") for j in group_jobs if j.meta.get(K.PROJECT)})
    events = [e for p in projects for e in karne.corrections(vault, p) if e["is"] in stems]
    trial_stems = {jobs.stem(j.name) for j in group_jobs if karne.is_trial(records.load(durum_dir, j.name))}
    rows, total, unknown = [], 0.0, False
    dis_jobs, dis_tokens = 0, 0  # the external coder's jobs (bin/dis_kodlayici.py): no Claude usage, own tokens
    trial_total, trial_count = 0.0, 0
    tokens, tokens_known, tokens_missing = 0, 0, 0
    first = []
    starts, ends = [], []
    for job in group_jobs:
        meta = job.meta
        rec = records.load(durum_dir, job.name) or {}
        cost = _cost(durum_dir, job)
        codex = _codex_review(durum_dir, job)
        trial = jobs.stem(job.name) in trial_stems
        if trial:  # listed, never counted
            trial_count += 1
            trial_total += cost or 0.0
            start, end = _time(meta.get(K.STARTED)), _time(meta.get(K.FINISHED))
            external = bool(karne.dis_model(rec))  # an external coder's trial still shows as one, never as Claude
            rows.append(_row(job, meta, rec, None if external else cost, codex,
                             None if external else _tokens(durum_dir, job), karne.first_round(meta), start, end,
                             trial=True, external=external))
            continue
        external = karne.dis_model(rec)
        if external:  # never a verified $0 job: its Go usage is real money and is reported apart
            cost = None
            dis_jobs += 1
            dis_tokens += _int(rec.get(R.EXTERNAL_TOKENS))
        elif cost is None or codex:
            unknown = True
        if cost is not None:
            total += cost
        job_tokens = None if external else _tokens(durum_dir, job)
        if external:
            pass
        elif job_tokens is None:
            tokens_missing += 1
        else:
            tokens += job_tokens
            tokens_known += 1
        fr = karne.first_round(meta)
        if fr in (names.YESNO.YES, names.YESNO.NO):
            first.append(fr)
        start, end = _time(meta.get(K.STARTED)), _time(meta.get(K.FINISHED))
        if start:
            starts.append(start)
        if end:
            ends.append(end)
        rows.append(_row(job, meta, rec, cost, codex, job_tokens, fr, start, end, external=bool(external)))
    verified = [r for r in rows if not r["trial"] and not r.get("external") and r["status"] == S.DONE
                and r["job"].meta.get(K.CHECK_RESULT) == names.CHECK_RESULT.PASSED]
    rework = {k: sum(1 for e in events if e["tur"] == k and e["is"] not in trial_stems) for k in karne._rework_kinds()}
    statuses = {}
    for r in rows:
        statuses[r["status"]] = statuses.get(r["status"], 0) + 1
    # only a Duzeltmeler note that exists may be linked (a project with no correction yet has none); the link names the
    # note as it is spelled on disk (Duzeltmeler-<p> or Corrections-<p>)
    notes = [p for p in projects if karne.correction_paths(vault, p)]
    note_stems = {p: os.path.basename(karne.correction_paths(vault, p)[0])[:-3] for p in notes}
    return {"group": group, "projects": projects, "correction_notes": notes, "correction_stems": note_stems, "rows": rows, "events": events, "total": total,
            "unknown": unknown, "verified": len(verified),
            # tokens: the sum of the jobs whose tokens were recorded (None when none was); tokens_missing = the rest
            "tokens": tokens if tokens_known else None, "tokens_missing": tokens_missing,
            "per_verified": (total / len(verified)) if verified else None,
            # the token twin of per_verified: all known tokens / the same verified jobs (None when either is missing)
            "tokens_per_verified": round(tokens / len(verified)) if verified and tokens_known else None,
            "first": first, "rework": rework, "statuses": statuses,
            "trial_count": trial_count, "trial_total": trial_total,
            "start": min(starts) if starts else None, "end": max(ends) if ends else None,
            "state": state, "dis_jobs": dis_jobs, "dis_tokens": dis_tokens}


def _row(job, meta, rec, cost, codex, job_tokens, fr, start, end, trial=False, external=False):
    moved = rec.get(R.ESCALATED_TO) or ""
    source = rec.get(R.ESCALATED_FROM) or meta.get(K.ESCALATED_FROM) or ""
    escalation = (f"↑ [[{jobs.stem(moved)}]]" if moved else f"← [[{jobs.stem(source)}]]" if source else "—")
    model = karne.dis_model(rec) if external else meta.get(K.MODEL, "")
    tier = " / ".join(x for x in (meta.get(K.TIER, ""), karne.worker(model)) if x) or "—"
    return {"job": job, "tier": tier, "status": meta.get(K.STATUS, ""), "first": fr,
            "tries": _int(meta.get(K.CHECK_ATTEMPT)), "devam": _int(meta.get(K.RESUME_COUNT)),
            "escalation": escalation, "cost": cost, "codex": codex, "tokens": job_tokens,
            "minutes": _minutes(start, end), "moved": moved, "step": rec.get(R.STEP_KIND) or "", "trial": trial,
            "external": external}


def _title(s, cfg="tr"):
    state = s["state"] if s["state"] is not None else s.get("paralel")
    if state is not None:
        return state.get("baslik") or s["group"]
    titles = [r["job"].meta.get(K.TITLE) for r in s["rows"] if r["job"].meta.get(K.TITLE)]
    return titles[0] if len(titles) == 1 else dil.t("{grup} grubu", cfg, grup=s["group"])


def _money(value, cfg="tr"):
    return dil.t("API karşılığı ~${usd}", cfg, usd=budget.usd(value))


def _open_items(s, cfg="tr"):
    out = []
    for r in s["rows"]:
        if r["status"] in (S.STUCK, S.FAILED) and not r["moved"] and r["step"] != names.STEP.APPROVAL:
            tail = jobs.section(r["job"].body, names.HEADINGS.RESULT).strip()
            tail = re.sub(r"^> ?", "", tail.splitlines()[-1]) if tail else ""
            reason = karne.excerpt(tail) if tail else dil.t("(sonuç yok)", cfg)
            out.append(dil.t("- [[{is_}]] {durum}. Sonucun son satırı: {neden}", cfg, is_=jobs.stem(r["job"].name),
                             durum=status_label(r["status"], cfg), neden=reason))
    for e in s["events"]:
        if e["tur"] == C.NOT_APPROVAL:
            out.append(dil.t("- Onay kartına düz bir onay dışında cevap verildi ([[{is_}]]): {alinti} — CEO ele "
                             "alacak.", cfg, is_=e["is"], alinti=e["alinti"]))
    state = s["state"]
    if state is not None and _state_status(state) == S.CANCELLED:
        out.append(dil.t("- Akış iptal edildi.", cfg))
    return out


def _workflow_lines(durum_dir, state, cfg="tr"):
    import akis
    result = dil.t(_label(WORKFLOW_RESULT, S, _state_status(state)), cfg).replace("{sahip}", sahip.ad())
    lines = [dil.t("- Şablon: {sablon} · sonuç: {sonuc}", cfg, sablon=state.get("sablon", ""), sonuc=result),
             dil.t("- Plan turu: {plan} · kod incelemesi turu: {inceleme}", cfg, plan=_int(state.get("plan_turu")),
                   inceleme=_int(state.get("inceleme_turu")))]
    for step in state.get("adimlar") or []:
        kind = names.canon(names.STEP, step.get("tur"))  # a step kind of any spelling (bin/migrate_en.py rewrites it)
        if kind not in akis.REVIEWS:
            continue
        for name in step.get("isler") or []:
            verdict = (state.get("kararlar") or {}).get(name)
            if not verdict:
                continue
            executor = records.server_value(durum_dir, name, R.REVIEW_RUNNER) or "claude"
            word = {akis.OUTCOME_APPROVE: names.VERDICTS.APPROVE, akis.OUTCOME_FIX: names.VERDICTS.FIX,
                    akis.OUTCOME_MISSING: dil.t("karar satırı yok", cfg)}.get(verdict.get("karar"), "—")
            lines.append(dil.t("- {adim} [[{is_}]]: {karar} (yürütücü: {kim})", cfg, adim=akis.kind_label(kind, cfg),
                               is_=jobs.stem(name), karar=word, kim=_cell(executor)))
            found = [f for f in verdict.get("bulgular") or [] if isinstance(f, str)]
            if found:
                lines.append(_quote("\n".join(found)))
    for d in state.get("deniz_kararlari") or []:
        if isinstance(d, dict):
            lines.append(dil.t("- {sahip_in} kararı ({zaman}): {karar}", cfg, sahip_in=sahip.dilde("in", cfg),
                               zaman=_cell(d.get("zaman")), karar=_cell(d.get("karar"))))
    return lines


def report_text(durum_dir, s, version, now, cfg="tr"):
    """The group report note, in cfg's display language (bin/dil.py kod); parse_report reads either language."""
    rows = s["rows"]
    notes = s.get("correction_notes") or []
    project = ", ".join(s["projects"]) or "—"
    first = s["first"]
    passed = first.count(names.YESNO.YES)
    rework = {names.canon(C, k): v for k, v in s["rework"].items()}
    rework_total = sum(s["rework"].values())
    cycle = _minutes(s["start"], s["end"])
    kind = names.KIND.WORKFLOW if s["state"] is not None else \
        names.KIND.PARALLEL if s.get("paralel") is not None else names.KIND.GROUP
    meta = [(K.TAGS, f"[{names.TAGS.OFFICE}, {names.TAGS.REPORT}]"), (K.PROJECT, project), (K.GROUP, s["group"]),
            (K.STATUS, names.NOTE_STATUS.COMPLETE), (K.KIND, kind), (K.VERSION, str(version)),
            (K.STARTED, f"{s['start']:%Y-%m-%dT%H:%M:%S}" if s["start"] else ""),
            (K.FINISHED, f"{s['end']:%Y-%m-%dT%H:%M:%S}" if s["end"] else ""),
            (K.WRITTEN, f"{now:%Y-%m-%dT%H:%M:%S}"), (K.TOTAL_USD, f"{s['total']:.4f}")]
    if s.get("tokens") is not None:
        meta.append((K.TOTAL_TOKENS, str(s["tokens"])))
        if s.get("tokens_missing"):
            meta.append((K.TOKENS_MISSING, str(s["tokens_missing"])))
    if s.get("trial_count"):
        meta += [(K.SELFTEST_JOBS, str(s["trial_count"])), (K.SELFTEST_USD, f"{s['trial_total']:.4f}")]
    head = ["---"] + [f"{k}: {v}" if k == K.TAGS else f"{k}: {jobs.format_value(v)}" for k, v in meta] + ["---", ""]
    lang = "en" if dil.kod(cfg) == "en" else "tr"
    out = head + [f"# {project} — {_cell(_title(s, cfg))} ({s['group']})", "",
                  dil.t("> Bu raporu Ofis sunucusu grup bitince yazar (elle düzenleme). Bir iş devam ettirilip yeniden "
                        "biterse aynı dosya yeni sürümle baştan yazılır. Dolar tutarları API fiyatıyla karşılığıdır "
                        "(abonelikte para ödenmez).", cfg), "",
                  f"## {names.HEADINGS.JOBS}", "",
                  dil.t("| İş | Katman / çalışan | Sonuç | Kontrol ilk turda | Kontrol denemesi | Devam | Yükseltme | "
                        "API karşılığı ($) | Süre (dk) | Token |", cfg), "|" + "---|" * 10]
    tokens_of = budget.token_text_en if lang == "en" else budget.token_text
    for r in rows:
        cost = dil.t("— (dış kodlayıcı)", cfg) if r.get("external") else dil.t(CODEX_COST, cfg) if r["cost"] is None \
            else f"{r['cost']:.4f}" + (dil.t(" (Codex hariç)", cfg) if r.get("codex") else "")
        link = f"[[{jobs.stem(r['job'].name)}]]" + (dil.t(" (deneme)", cfg) if r.get("trial") else "")
        values = (link, karne.worker_text(r["tier"], cfg), status_label(r["status"], cfg), r["first"],
                  r["tries"], r["devam"], r["escalation"], cost, "—" if r["minutes"] is None else r["minutes"],
                  tokens_of(r.get("tokens")) or "—")
        out.append("| " + " | ".join(_cell(v) for v in values) + " |")
    per = (dil.t("{kullanim} ({n} iş kontrolü geçerek bitti)", cfg, kullanim=_money(s["per_verified"], cfg),
                 n=s["verified"]) if s["per_verified"] is not None
           else dil.t("— (kontrolü geçerek biten iş yok)", cfg))
    if first:
        pct = round(100 * passed / len(first))
        first_text = (f"{pct}% " if lang == "en" else f"%{pct} ") + f"({passed}/{len(first)})"
    else:
        first_text = dil.t("— (kontrol çalışmadı)", cfg)
    out += ["", f"## {names.HEADINGS.TOTALS}", "",
            dil.t("- Toplam kullanım: {kullanim}", cfg, kullanim=_money(s["total"], cfg))
            + (dil.t("; {codex} (toplam Codex hariç)", cfg, codex=dil.t(CODEX_TOTAL, cfg)) if s["unknown"] else ""),
            dil.t("- Doğrulanmış iş başına kullanım: {kullanim}", cfg, kullanim=per),
            dil.t("- Toplam token: {token}", cfg, token=_tokens_line(s, cfg)),
            dil.t("- Doğrulanmış iş başına token: {token}", cfg, token=_verified_tokens_line(s, cfg)),
            *([dil.t("- Dış kodlayıcı: {n} iş, {token} (kendi aboneliğinden; Claude kullanımına ve doğrulanmış iş "
                     "sayısına katılmadı)", cfg, n=s["dis_jobs"],
                     token=tokens_of(s["dis_tokens"]) or ("0 tokens" if lang == "en" else "0 token"))]
              if s.get("dis_jobs") else []),
            dil.t("- Kontrol ilk turda geçme: {oran}", cfg, oran=first_text),
            dil.t("- Yeniden iş: {n} (Kontrol geçmedi: {kontrol}, inceleme düzeltme istedi: {inceleme}, bir üst "
                  "katmana taşındı: {yukseltme}, devam ettirildi: {devam})", cfg, n=rework_total,
                  kontrol=rework.get(C.CHECK_FAILED, 0), inceleme=rework.get(C.REVIEW_FIX, 0),
                  yukseltme=rework.get(C.ESCALATION, 0), devam=rework.get(C.RESUME, 0)),
            dil.t("- Döngü süresi (ilk başlangıç → son bitiş): {sure}", cfg, sure=_duration_text(cycle, cfg))]
    if s.get("trial_count"):
        out.append(dil.t("- Deneme işleri (toplamlara katılmadı): {n} iş, {kullanim} — ofisin kendini sınadığı işler; "
                         "yukarıdaki sayılara girmez.", cfg, n=s["trial_count"],
                         kullanim=_money(s["trial_total"], cfg)))
    out += ["", f"## {names.HEADINGS.OPEN_ITEMS}", ""]
    out += _open_items(s, cfg) or [dil.t(NOTHING_OPEN, cfg)]
    if s["state"] is not None:
        out += ["", f"## {names.label('WORKFLOW', lang)}", ""] + _workflow_lines(durum_dir, s["state"], cfg)
    if s.get("paralel") is not None:
        out += ["", f"## {names.label('PARALLEL_JOB', lang)}", ""] + _parallel_lines(s["paralel"], cfg)
    out += ["", f"## {names.label('CORRECTIONS', lang)}", ""]
    if s["events"]:
        out += [dil.t("| Tarih | İş | Tür | Alıntı |", cfg), "|---|---|---|---|"]
        for e in s["events"]:
            out.append(f"| {_cell(e['tarih'])} | [[{e['is']}]] | {kind_label(e['tur'], cfg)} | "
                       f"{_cell(e['alinti'])} |")
        out.append("")
        if notes:
            out.append(dil.t("Kaynak: ", cfg) + " · ".join(f"[[{_correction_stem(s, p)}]]" for p in notes))
    else:
        out.append(dil.t("- Bu grupta düzeltme gerekmedi.", cfg))
    out += ["", f"## {names.HEADINGS.RELATED_PAGES}", "", "- [[OFIS/README]]"] + \
        [f"- [[{_correction_stem(s, p)}]]" for p in notes]
    if not notes:
        out.append(dil.t("- Düzeltme kaydı yok (henüz Duzeltmeler notu açılmamış).", cfg))
    return "\n".join(out) + "\n"


def _correction_stem(s, project):
    """The link target of a project's correction log: the note as spelled on disk (summarise), else the write form."""
    return (s.get("correction_stems") or {}).get(project) or f"{names.NOTE_PREFIXES.CORRECTIONS}{project}"


def _token_text(value, cfg):
    return (budget.token_text_en if dil.kod(cfg) == "en" else budget.token_text)(value)


def _tokens_line(s, cfg="tr"):
    """"182 bin token", with how many jobs have no recorded count; "—" when none has one (older jobs)."""
    if s.get("tokens") is None:
        return dil.t("— (token sayısı kaydedilmemiş)", cfg)
    missing = s.get("tokens_missing") or 0
    return _token_text(s["tokens"], cfg) + (dil.t(" ({n} işte kayıtlı değil)", cfg, n=missing) if missing else "")


def _verified_tokens_line(s, cfg="tr"):
    """"182 bin token (1 iş kontrolü geçerek bitti; 1 işte token kayıtlı değil)"; "—" when unknown (never 0)."""
    value = s.get("tokens_per_verified")
    if value is None:
        return "—" + (dil.t(" (kontrolü geçerek biten iş yok)", cfg) if not s.get("verified") else
                      dil.t(" (token sayısı kaydedilmemiş)", cfg))
    missing = s.get("tokens_missing") or 0
    return (_token_text(value, cfg) + dil.t(" ({n} iş kontrolü geçerek bitti", cfg, n=s["verified"])
            + (dil.t("; {n} işte token kayıtlı değil)", cfg, n=missing) if missing else ")"))


def notice_text(s, version, cfg=None):
    """The group report's one CEO notice in the display language of cfg (bin/dil.py; None: the office's file)."""
    code = dil.kod(cfg)
    project = ", ".join(s["projects"]) or "—"
    counts = ", ".join(f"{n} {dil.t(status_label(k), code)}" for k, n in sorted(s["statuses"].items()))
    per = (budget.spend_text(s["per_verified"], s.get("tokens_per_verified"), code) if s["per_verified"] is not None
           else dil.t("— (kontrolü geçerek biten iş yok)", code))
    opened = len(_open_items(s))
    again = " " + dil.t("Rapor yeniden yazıldı (sürüm {n}): gruptan bir iş yeniden bitti.", code, n=version) \
        if version > 1 else ""
    trial = (" " + dil.t("{n} deneme işi toplamlara katılmadı ({kullanim}).", code, n=s["trial_count"],
                         kullanim=_money(s["trial_total"], code)) if s.get("trial_count") else "")
    files = ", ".join(f"{names.VAULT_DIRS.SCORECARD}/{_correction_stem(s, p)}" for p in s["projects"])
    tokens = ((budget.token_text_en(s["tokens"]) if code == "en" else budget.token_text(s["tokens"])) + " · "
              if s.get("tokens") else "")
    return SYSTEM_PREFIX + dil.t(
        "{proje} grubu bitti: {baslik} ({grup}).{again} {n} iş: {sayilar}. Toplam kullanım {token}{kullanim}; "
        "doğrulanmış iş başına {per}; yeniden iş {yeniden}; açık kalan {acik}.{deneme} Rapor: [[{grup}]] (Obsidian'da "
        "OFIS/{klasor}). {sahip_e} kısaca bildir; log.md'ye bu grup için tek kayıt yaz. Sonra {dosyalar} dosyasının son "
        "satırlarına bak: aynı türden düzeltme iki kez geçiyorsa projenin CLAUDE.md'si için bir satır öner ({kararlar} "
        "notu, {tur}: {claude_onerisi}); aynı inceleme bulgusu sınıfı ({inceleme}) iki kez geçiyorsa projenin "
        "REVIEW.md'si için bir satır öner ({tur}: {review_onerisi}).", code,
        proje=project, baslik=_title(s, code), grup=s["group"], again=again, n=len(s["rows"]), sayilar=counts,
        token=tokens, kullanim=_money(s["total"], code), per=per, yeniden=sum(s["rework"].values()), acik=opened,
        deneme=trial, klasor=names.VAULT_DIRS.REPORTS, sahip_e=sahip.dilde("e", code), dosyalar=files,
        kararlar=names.VAULT_DIRS.DECISIONS, tur=K.KIND, claude_onerisi=names.KIND.CLAUDE_MD_PROPOSAL,
        inceleme=C.REVIEW_FIX, review_onerisi=names.KIND.REVIEW_MD_PROPOSAL)


# --- reading reports back for the page (phase 7) ---
# The page lists the reports (GET /api/raporlar) and shows one (GET /api/rapor?grup=…). The parser lives next to
# report_text() on purpose: the report is the only place the group's numbers are kept, and a format change here must
# change both (test_postoffice.GroupReportTest reads a written report back).

MAX_REPORT_BYTES = 256 * 1024
MAX_LISTED = 100
STATUS_OF = {**{v: k for k, v in STATUS_TR.items()},  # "takıldı" -> "tikandi"
             **{dil.EN[v]: k for k, v in STATUS_TR.items() if v in dil.EN}}  # an English report: "stuck"
CODEX_COST = dil.N_("Codex (fiyat bilinmiyor)")  # the jobs table cell and the Toplamlar remark written by report_text
CODEX_TOTAL = dil.N_("Codex'in fiyatı bilinmiyor")  # (either language: parse_report reads both)
NOTHING_OPEN = dil.N_("- Açık kalan yok.")


def valid_group(group):
    """A group id the page may ask for: the same rule as `--grup` (launch.GROUP_NAME), so it can only name a file
    directly in OFIS/Raporlar (no dot, slash or NUL)."""
    return isinstance(group, str) and bool(launch.GROUP_NAME.fullmatch(group))


def _report_text(folder, group):
    """The report file's text, or None: only a plain file (no symlink, no directory) directly in the folder, at most
    MAX_REPORT_BYTES."""
    path = os.path.join(folder, f"{group}.md")
    try:
        if os.path.islink(path) or not os.path.isfile(path) or os.path.getsize(path) > MAX_REPORT_BYTES:
            return None
        if os.path.dirname(os.path.realpath(path)) != os.path.realpath(folder):
            return None
        with open(path, encoding="utf-8") as f:
            return f.read(MAX_REPORT_BYTES + 1)
    except (OSError, UnicodeDecodeError):
        return None


def _number(pattern, text, kind=float):
    m = re.search(pattern, text)
    try:
        return kind(m.group(1)) if m else None
    except ValueError:
        return None


def parse_report(group, text):
    """The summary of one report as data: what report_text() wrote in its frontmatter, its jobs table (outcomes) and
    its totals. A number the report does not give (no job verified, Kontrol never ran) is None or 0, never guessed."""
    _, meta, body = jobs.parse(text)
    project = meta.get(K.PROJECT, "")
    heading = next((line[2:].strip() for line in body.splitlines() if line.startswith("# ")), "")
    if project and heading.startswith(f"{project} — "):
        heading = heading[len(project) + 3:]
    if heading.endswith(f" ({group})"):
        heading = heading[:-len(group) - 3]
    outcomes = {}
    jobs_table = jobs.section(body, names.HEADINGS.JOBS)
    for line in jobs_table.splitlines():
        if not line.startswith("| [["):
            continue
        cells = karne._split_row(line)
        if len(cells) >= 3:
            status = STATUS_OF.get(cells[2]) or names.canon(S, cells[2])
            outcomes[status] = outcomes.get(status, 0) + 1
    totals = jobs.section(body, names.HEADINGS.TOTALS)
    # either language (report_text writes the office's): "Kontrol ilk turda geçme: %50 (1/2)" /
    # "Check passed on the first attempt: 50% (1/2)"
    first = re.search(r"(?:Kontrol ilk turda geçme|Check passed on the first attempt): (?:%\d+|\d+%) \((\d+)/(\d+)\)",
                      totals)
    per_verified = re.search(r"(?:Doğrulanmış iş başına (?:kullanım|maliyet)|Usage per verified job): "
                             r"(?:API (?:karşılığı|equivalent) ~)?\$([0-9.]+) \((\d+) (?:iş|jobs?)", totals)
    nothing = (NOTHING_OPEN, dil.EN.get(NOTHING_OPEN, NOTHING_OPEN))
    opened = [line for line in jobs.section(body, names.HEADINGS.OPEN_ITEMS).splitlines()
              if line.startswith("- ") and line.strip() not in nothing]
    total = _number(r"^([0-9.]+)$", meta.get(K.TOTAL_USD, ""))
    verified = int(per_verified.group(2)) if per_verified else 0
    # the Toplamlar line is rounded for people ($0.89); the frontmatter total keeps four decimals, so the cost per
    # verified job is recomputed from it (report_text divides the same total by the same count)
    tokens = budget.token_count(meta.get(K.TOTAL_TOKENS))
    per_job = (round(total / verified, 6) if total is not None else float(per_verified.group(1))) if verified else None
    written = meta.get(K.WRITTEN, "")
    return {"grup": group, "baslik": heading or group, "proje": project, "tur": meta.get(K.KIND, ""),
            "surum": _int(meta.get(K.VERSION)), "baslangic": meta.get(K.STARTED, ""), "bitis": meta.get(K.FINISHED, ""),
            "yazildi": written, "toplam_usd": total,
            "toplam_token": tokens,  # None for a report from before tokens
            # the token twin of dogrulanmis_is_basina_usd (all known tokens / verified jobs); token_eksik = the jobs
            # without a recorded count (the page says how many)
            "dogrulanmis_is_basina_token": round(tokens / verified) if tokens is not None and verified else None,
            "token_eksik": _int(meta.get(K.TOKENS_MISSING)),
            "deneme_is": _int(meta.get(K.SELFTEST_JOBS)),  # self-test jobs left out of the totals
            "is_sayisi": sum(outcomes.values()), "sonuclar": outcomes,
            "dogrulanmis_is_basina_usd": per_job, "dogrulanan": verified,
            # a Codex review has no known price: the total leaves it out (report_text writes both markers)
            "fiyat_bilinmiyor": any(m in jobs_table for m in (CODEX_COST, dil.EN.get(CODEX_COST, CODEX_COST))) or
            any(m in totals for m in (CODEX_TOTAL, dil.EN.get(CODEX_TOTAL, CODEX_TOTAL))),
            "ilk_tur_gecen": int(first.group(1)) if first else 0,
            "ilk_tur_olculen": int(first.group(2)) if first else 0,
            "yeniden_is": _number(r"(?:Yeniden iş|Rework): (\d+)", totals, int) or 0, "acik": len(opened)}


def report_folders(vault):
    """Every existing reports folder, the write form first (Raporlar, Reports); a folder reached twice counts once."""
    out, seen = [], set()
    for d in names.dirs(names.VAULT_DIRS.REPORTS, "vault_dirs"):
        path = os.path.join(vault, d)
        try:
            st = os.stat(path)
        except OSError:
            continue
        if os.path.isdir(path) and (st.st_dev, st.st_ino) not in seen:
            seen.add((st.st_dev, st.st_ino))
            out.append(path)
    return out


def list_reports(vault, limit=MAX_LISTED, cache=None):
    """Summaries of the reports in OFIS/Raporlar (every spelling of the folder; a group found in two of them is listed
    once, from the first), newest first (by the group's end, else the time it was written).
    cache: a dict kept by the caller (bin/state.py builds every 1.5 s): a report whose file did not change (lstat:
    mtime, size, inode, mode) is not read and parsed again."""
    listed = []
    for folder in report_folders(vault):
        try:
            listed += [(folder, n) for n in os.listdir(folder)]
        except OSError:
            continue
    out = []
    groups_seen = set()
    for folder, name in listed:
        group = name[:-3] if name.endswith(".md") else ""
        if not valid_group(group) or group in groups_seen:
            continue
        groups_seen.add(group)
        path = os.path.join(folder, name)
        key = None
        if cache is not None:
            try:
                st = os.lstat(path)
                key = (st.st_mtime_ns, st.st_size, st.st_ino, st.st_mode)
            except OSError:
                cache.pop(path, None)
                continue
            hit = cache.get(path)
            if hit is not None and hit[0] == key:
                if hit[1] is not None:
                    out.append(dict(hit[1]))
                continue
        text = _report_text(folder, group)
        summary = parse_report(group, text) if text is not None else None
        if cache is not None:
            cache[path] = (key, summary)
        if summary is not None:
            out.append(summary if cache is None else dict(summary))
    out.sort(key=lambda r: (r["bitis"] or r["yazildi"], r["grup"]), reverse=True)
    return out[:limit]


def read_report(vault, group):
    """One report for the page: its summary plus `metin`, the markdown body without the frontmatter (the page shows it
    as text, never as HTML). None for an invalid group id or a missing / unreadable report."""
    if not valid_group(group):
        return None
    text = next((t for t in (_report_text(folder, group) for folder in report_folders(vault)) if t is not None), None)
    if text is None:
        return None
    return {**parse_report(group, text), "metin": jobs.parse(text)[2]}


# --- the checker ---

class Reporter:
    def __init__(self, cfg, durum_dir, ceo, now=datetime.now, log=None):
        self.cfg = cfg
        self.vault = os.path.expanduser(names.canon_config(cfg)[names.CONFIG.VAULT_FOLDER])
        self.durum_dir = durum_dir
        self.ceo = ceo
        self.now = now
        self.log = log or (lambda text: None)
        self.state_dir = os.path.join(durum_dir, names.STATE_DIRS.REPORTS)

    def _state_path(self, group):
        return os.path.join(self.state_dir, f"{group}.json")

    def _read_path(self, name):
        """Where a state file is read: the write-form folder's, else the same file in another spelling of the folder
        (durum/raporlar, state/reports) when only that one exists."""
        path = os.path.join(self.state_dir, name)
        if os.path.lexists(path):
            return path
        for d in names.dirs(names.STATE_DIRS.REPORTS, "state_dirs")[1:]:
            other = os.path.join(self.durum_dir, d, name)
            if os.path.lexists(other):
                return other
        return path

    def _load(self, path):
        if os.path.islink(path) or not os.path.isfile(path):
            return {}
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError, UnicodeDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def _save(self, path, data):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        jobs._write_atomic(path, json.dumps(data, ensure_ascii=False, indent=1) + "\n")

    def baseline(self):
        """The time from which finished groups are told (created at the first check)."""
        path = os.path.join(self.state_dir, BASELINE)
        data = self._load(self._read_path(BASELINE))
        start = _time(data.get("baslangic"))
        if start is None:
            start = self.now().replace(microsecond=0)
            self._save(path, {"baslangic": f"{start:%Y-%m-%dT%H:%M:%S}"})
        return start

    def _complete(self, member_names):
        """(the members' notes, the workflow state) when the group is complete, else None."""
        found = []
        for name in member_names:
            job = jobs.find(self.vault, name)
            if job is None:
                return None
            if job.meta.get(K.STATUS) not in jobs.FINAL_STATUSES or \
                    job.meta.get(K.SCORECARD) == names.NOTE_STATUS.PENDING:
                return None
            found.append(job)
        return sorted(found, key=lambda j: (j.meta.get(K.CREATED) or "", jobs.stem(j.name)))

    def check(self):
        """One pass over the groups. Returns the groups whose report was written in this pass."""
        start = self.baseline()
        written = []
        for group, member_names in sorted(members(self.durum_dir, self.vault).items()):
            try:
                if self._check_one(group, member_names, start):
                    written.append(group)
            except (OSError, jobs.JobError, ValueError) as e:
                self.log(f"report of {group}: {type(e).__name__}: {e}")
        return written

    def _check_one(self, group, member_names, start):
        group_jobs = self._complete(member_names)
        if group_jobs is None:
            return False
        if _unusable(self.durum_dir, group):
            return False  # whether it is closed cannot be told (bin/bozuk.py asks the owner)
        closed = (S.DONE, S.CANCELLED, CEO_HANDLES)
        state = _workflow(self.durum_dir, group)
        if state is not None and _state_status(state) not in closed:
            return False
        parallel = _parallel(self.durum_dir, group)
        if parallel is not None and _state_status(parallel) not in closed:
            return False  # a parallel job: one report once its state is closed (bin/paralel.py)
        iz = fingerprint(group_jobs, state)
        if parallel is not None:
            iz = hashlib.sha256(f"{iz}|paralel|{_stable(S, parallel.get('durum'))}".encode()).hexdigest()
        path = self._state_path(group)
        saved = self._load(self._read_path(f"{group}.json"))
        version, told = _int(saved.get("surum")), _int(saved.get("bildirilen"))
        if saved.get("iz") == iz and told == version and version:
            return False
        s = summarise(self.durum_dir, self.vault, group, group_jobs, state)
        s["paralel"] = parallel
        wrote = False
        if saved.get("iz") != iz or not version:
            version += 1
            folder = os.path.join(self.vault, names.VAULT_DIRS.REPORTS)
            os.makedirs(folder, exist_ok=True)
            target = os.path.join(folder, f"{group}.md")
            if os.path.islink(target) or (os.path.lexists(target) and not os.path.isfile(target)):
                raise ValueError(f"{names.VAULT_DIRS.REPORTS}/{group}.md is not a plain file")
            jobs._write_atomic(target, report_text(self.durum_dir, s, version, self.now(), self.cfg))
            old = s["end"] is not None and s["end"] < start
            # its job's own done notice already told the CEO (never for a parallel job: its planlama job's is withheld)
            single = state is None and parallel is None and len(group_jobs) < 2
            if old or single:
                told = version  # the report only, no notice
            self._save(path, {"grup": group, "surum": version, "iz": iz, "bildirilen": told,
                              "yazildi": f"{self.now():%Y-%m-%dT%H:%M:%S}"})
            self.log(f"report of {group} written (version {version})" + (" without a notice (old)" if old else ""))
            wrote = True
        if told != version:
            self.ceo.enqueue(notice_text(s, version, self.cfg), f"rapor-{group}-v{version}")
            self._save(path, {"grup": group, "surum": version, "iz": iz, "bildirilen": version,
                              "yazildi": saved.get("yazildi") if not wrote else f"{self.now():%Y-%m-%dT%H:%M:%S}"})
        return wrote
