#!/usr/bin/env python3
"""Job commands of the office, for the CEO and (only `report`) for project sessions. bin/office.py runs this same main.

    office.py add --brief-file state/drafts/<f>.json      (or the flags below; flags win over the file)
    office.py add --project P --title "…" --goal "…" [--why …] [--constraints …] [--out-of-scope …] [--check …]
                 [--context "…"] [--files a,b] [--tier T] [--model M] [--effort E] [--budget USD] [--calls N]
                 [--depends-on a,b] [--group G] [--hold] [--selftest] [--specialty U] [--external-coder] [--api-credit]
    office.py start <job> [--worktree] [--permission-mode M]
    office.py report --session <session name> --kind done|stuck|question - <<'OFFICE_REPORT' … OFFICE_REPORT   (stdin)
    office.py report --session <session name> --kind … "<text>" | --file state/drafts/<f>.txt
    office.py answer <decision note> "<answer>" | --file state/drafts/<f>.txt
    office.py finish <job> [--result "…"]
    office.py cancel <job>
    office.py budget <job> [<usd>] [--calls N]
    office.py resume <job> ["<text>" | --file state/drafts/<f>.txt]
    office.py release <job>                    (a held queued job may start)
    office.py depends <job> --remove <dependency>   (drop a dependency of a queued job)
    office.py workflow <template> --project P --title "…" (--goal "…" | --brief-file f) --check "<cmd>" [--budget USD]
                 [--why …] [--constraints …] [--out-of-scope …] [--context …] [--files a,b] [--specialty U]
                 [--external-coder] [--api-credit] (a workflow: one job per step)
    office.py workflow-decision <group> resume|cancel   (the owner's decision on a stopped workflow)
    office.py schedule add --name <name> --project P --title "…" --goal "…" --time HH:MM [--days mon,tue,…,sun]
                 [--why …] [--constraints …] [--out-of-scope …] [--check …] [--context …] [--files a,b]
                 [--tier T] [--model M] [--effort E] [--budget USD] [--specialty U]
                 (or --brief-file state/drafts/<f>.json; a scheduled job, bin/zamanla.py)
    office.py schedule list | pause <name> | resume <name> | remove <name>
    office.py announce "<text>" | --file state/drafts/<f>.txt [--until now|today|week|YYYY-MM-DD]
                                               (the owner's announcement to every office session; CEO only, on his word)
    office.py capture --url <http(s) link> [--note "…" | --note-file state/drafts/<f>.txt]
                                               (the owner's captured link -> one research job; CEO only, bin/yakala.py)
    office.py models                           (read-only: effective model mapping, pilots, open model cards)
    office.py prompt-audit                     (the prompt audit of the instructions now -> one research job; CEO only,
                                               on the owner's word; bin/talimat_denetimi.py)
    office.py memory-health                    (read-only: the memory health check of the office notes, printed;
                                               bin/hafiza_saglik.py)
    office.py mark-selftest <job>...           (one-time, idempotent: mark finished jobs as office self-tests)
    office.py advisor-pilot propose | status   (the advisor pilot's proposal card — CEO only, on the owner's word — or
                                               its read-only state; bin/danisman.py)
    office.py ask --file state/drafts/<f>.json   (the CEO's own question to the owner -> one pending Decisions card,
                                               kind: ceo-question; CEO only)
    office.py studio request --file state/drafts/<f>.json   (a video request of a project with a studio profile:
                                               {project, kind, topic, format?, note?, selftest?}; the server plans it
                                               and opens the script card; CEO only; bin/studyo.py)
    office.py studio status                    (read-only: the studio requests and this month's real spending)
    office.py studio cancel <id>               (closes an open request and stops its engine; only on the owner's word)
    office.py parallel request --file state/drafts/<f>.json   (a parallel job: {project, title, goal, check, why?,
                                               constraints?, out_of_scope?, context?, budget?, external_coder?,
                                               selftest?} -> one planning job that splits it; the owner approves the
                                               split on a card; CEO only; bin/paralel.py)
    office.py parallel status                  (read-only: the parallel jobs and their parts)
    office.py parallel decide <group> merge|retry|cancel     (the owner's decision on a stopped parallel job)
    office.py parallel clean <group>           (removes a closed parallel job's worktrees; only on the owner's word)
    office.py ceo-renew                        (asks for one fresh CEO session at the next delivery, with the handoff
                                               note: after CLAUDE.md or the message protocol changed; bin/ceo.py)
    office.py status [job]                     (no job: table, one job: history JSON)

The sub-actions and choices above are the English spellings of bin/names.py; `python3 bin/office.py <command> --help`
prints the exact ones. Every command, sub-action, choice and flag also takes its old Turkish spelling (`ekle`,
`--proje`, `--hedef`, …), and so do the fields of the brief, question, studio and parallel files (`hedef`, `baslik`,
`soru`, `secenekler: [{kod, metin}]`, …) and the values of tier, specialty, days, duration and report kind; a field
given in two spellings is refused. Input files may sit in state/drafts/ or the old durum/taslak/. Output is written in
the write form of bin/names.py (English since stage 2).

Results are one line of JSON (status without a job prints a table). A validation error prints "REFUSED: ..." and exits 1.
`report` only writes one JSON file into state/inbox/ (temp file + os.replace): no network, no vault writes. It records
the caller's working folder; the office server's post office accepts a report only from the job's own workdir, then
updates the vault and tells the CEO. A report over MAX_REPORT characters is shortened.
Input files (--brief-file, --file) exist because the CEO's guard hook checks command lines but not the content of files
it writes: they must be plain files directly in the drafts folder and are deleted once the command succeeded (kept when
it refuses, so they can be fixed).
`answer` queues the answer as state/outbox/<time_ns>-cevap-<note>.json (name order = answer order).
`finish` / `cancel` also drop the session's undelivered answers and close its open questions (status: closed).
`add` also keeps the job's Kontrol in state/checks/<job>.json: the copy the server trusts and runs (bin/kontrol.py);
a `code` job without a Kontrol is refused. `add` / `start` also write the job's server record state/jobs/<job>.json
(bin/records.py), which the server enforces; the note shows the same values. `budget` changes a job's budget / call
limit on the record and the note; `resume` puts a `stuck` job (e.g. stopped by the server for its budget or call limit)
back to `running` — checking the limits and spending of the record — and queues "[Office · resume]" + the text
(default "Devam et.") for its session in state/outbox/, the answers' path; it empties `scorecard` and counts the round
(`resume_count`), so the job's scorecard row is replaced at its next final status.
Phase 3 (bin/dispatcher.py): a queued job starts by itself when its dependencies are done, it is not held
(`add --hold`, released by `release`) and the WIP limits allow it; `start` starts at once but respects the limits
(start_job, shared with the dispatcher); `add` refuses beyond max_queued_per_project ("Sıradakiler dolu");
`depends --remove` drops a dependency (e.g. one that got stuck, after the owner decided).
Phase 3 review: `add` also keeps the trusted brief (state/checks/briefs/<job>.json, kontrol.save_brief); an
escalation is built only from it. `resume` refuses an escalated job (`escalated_to`: it goes on as its replacement) and
checks the WIP limits like a start (dispatcher.start_gate with resume=True; a worktree job is not held by its project's
folder limit).
Phase 4 (bin/akis.py): `workflow` starts a workflow from a trusted template (workflows/<name>.json): one `queued` job per
step, chained with dependencies, one group; start_job routes a workflow step to akis.start_step (the step gate, the
prompt from the trusted store, Codex or the approval card). `answer` on a workflow's approval card (kind:
workflow-approval) closes the workflow on a plain approval and hands anything else to the CEO; it never writes an outbox
message. `workflow-decision` lets a stopped workflow go on (the stopped step counts as passed) or cancels its open steps.
Phase 6 (bin/zamanla.py): `schedule add` stores a trusted schedule definition (state/schedules/<name>.json, validated
like `add`); the server adds one normal `queued` job per due slot (add_job, the path of `add`). `schedule pause` /
`resume` pause and resume it, `remove` marks it removed (its history stays), `list` prints a table.
Phase 8 (bin/model_secimi.py): `add` (and scheduled adds) take a running pilot's model for its project × tier unless
--model is given; `answer` on a model card (kind: model-proposal / model-pilot-result) starts the pilot or closes the
proposal, and — only a plain yes on a successful pilot result — writes the project's tier override into office.json and
a row into the Scorecard's changes note; `models` prints the effective mapping, the pilots and the open model cards.
The advisor pilot (bin/danisman.py): `advisor-pilot propose` writes its one proposal card (the CEO, only on the owner's
word); `answer` on its cards (kind: advisor-proposal / advisor-pilot-result) starts the pilot (and turns its
office.json switch on) or closes it, and — only a plain yes on a successful result — writes the tier's advisor into
office.json and a changes row; `add` gives a code job its arm (A without, B with `--advisor`) while the pilot runs.
`announce` (bin/duyuru.py): the owner's announcement — the trusted record state/announcements/<id>.json, one outbox
message per active session (delivered like an answer), the vault note in the office's Announcements folder; the CEO runs
it only on the owner's explicit word, project sessions are denied it (launch.DENIED_COMMANDS). `finish` / `cancel` mark
the session's undelivered announcement as not delivered.
Guard-rails (B3 audit, owner decision 2026-11-12; bin/uyarilar.py): `add`, `workflow` and `schedule add` print
`WARNING: …` lines (stderr) and return them as `warnings` in their JSON — a change brief outside code, an open-ended easy
goal or an easy job without Kontrol, an explicit --model, a budget far from the tier's observed spend, a Kontrol that
cannot fail, a --calls far above the tier's or beyond what the budget pays, a workflow review share below one Claude
review. They never block, except a `code` job (or a workflow's code step, or a code schedule) whose Kontrol always
passes: REFUSED.
`--selftest` (brief field `selftest: true`) marks an office self-test: the record's `selftest`, the scorecard row's
self-test column; such rows stay out of the quality numbers, model selection and group-report totals. `mark-selftest`
marks jobs that finished before the flag existed (record from the note when missing, the note, the scorecard row;
idempotent).
Specialisation (plan "Sonraki iş (9)" step 2, bin/uzmanlik.py): every new job is routed to a specialisation (backend,
ui, mobile, database, devops, test, analysis, docs, security, general) unless `--specialty U` (brief field `specialty`)
names one; `add` / `workflow` / `schedule add` print it with its short reason (`specialty`, `specialty_reason`). Advice
for the session's role, never a gate. `--external-coder` (brief field `external_coder: true`; owner decisions
2026-11-27, bin/dis_kodlayici.py): the job (for `workflow`: its code step) is done by the external coder, Codex or
an OpenCode model, instead of a Claude session — REFUSED unless office.json `external_coder` is on and lists the project
and the tier. Without the flag the owner's choice decides (`external_coder.tier_models`, `role`); `external_coder: false` in the
brief keeps the job with Claude. `cancel` / `finish` stop its running process. `--api-credit` (brief field
`api_credit: true`; owner decisions 2026-12-07, bin/api_kredisi.py) on `add`, `workflow`, `schedule add` (and
`api_credit: true` in a `parallel request` file): the job's Claude session is paid from the API credit through the Agent
SDK (bin/sdk_kosucu.py) instead of the subscription; without it the job takes office.json `api_credit.default`; REFUSED
while `api_credit.enabled` is not true and together with `--external-coder`. `cancel` / `finish` stop its running
runner too. `ask` (the owner, 2026-11-14: a question the CEO asked only in the chat was invisible): the CEO's own
question becomes a pending Decisions card `YYYY-MM-DD-<project|office>-ceo-question[-n].md` (kind: ceo-question; the
question quoted with "> ", the options as "- A) …" lines, related pages) that the page shows like any decision;
`answer` closes it (CEO_DECISIONS) and returns the answer (`answer`, `approved`, and `choice` when it names one of the
options). `add --calls N` sets the job's call limit (else the tier's). The default budget is the tier's
(`tiers.<T>.budget_usd`, else default_budget_usd); --budget wins.
"""
import argparse
import json
import math
import os
import re
import secrets
import sys
import tempfile
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import budget  # noqa: E402
import dispatcher  # noqa: E402
import durable  # noqa: E402
import dil  # noqa: E402
import akis  # noqa: E402
import duyuru  # noqa: E402
import studyo  # noqa: E402
import paralel  # noqa: E402
import yakala  # noqa: E402
import talimat_denetimi  # noqa: E402
import job_history  # noqa: E402
import jobs  # noqa: E402
import karne  # noqa: E402
import names  # noqa: E402
import kontrol  # noqa: E402
import launch  # noqa: E402
import model_secimi  # noqa: E402
import danisman  # noqa: E402
import api_kredisi  # noqa: E402
import claude_cli  # noqa: E402
import dis_kodlayici  # noqa: E402
import mudur  # noqa: E402
import records  # noqa: E402
import sahip  # noqa: E402
import uyarilar  # noqa: E402
import yasaklar  # noqa: E402
import yurutucu  # noqa: E402
import zamanla  # noqa: E402

ROOT = launch.ROOT
OFIS_PY = os.path.abspath(__file__)
DURUM_DIR = names.state_dir(ROOT)  # durum/ (or state/ once it exists)
SESSION_NAME = names.session_name_re()  # an office session of either prefix (office-…, ofis-…)
REPORT_TYPES = tuple(names.REPORT_KINDS)  # bitti, tikandi, soru (write forms; --tur takes every spelling)
MAX_REPORT = 8000
REPORT_KEEP = 7500  # a longer report keeps this much + SHORTENED (a refused report would be lost)
SHORTENED = "\n(kısaltıldı)"
MAX_ANSWER = 8000
CEO_YENILE = names.STATE_DIRS.CEO_RENEW  # bin/ceo.py YENILE_DOSYASI (not imported: ceo pulls the channel and the CLI wrapper)
ANSWER_HEAD = sahip.ANSWER_HEAD  # "[Ofis · Sahibin cevabı]" (the old "[Ofis · Deniz'in cevabı]" is never written)
MUDUR_HEAD = names.PREFIXES.MANAGER_ANSWER  # + " · <Unvan>]" (bin/mudur.py: a manager answered a technical question)
MUDUR_DURUM = names.CARD_STATUS.MANAGER_ANSWERED  # a Kararlar note a manager answered; the owner may still answer it (bin/mudur.py DURUM)
DEVAM_HEAD = names.PREFIXES.RESUME
DEFAULT_DEVAM = "Devam et."
MAX_CALL_LIMIT = 100000
SCRATCH = names.STATE_DIRS.DRAFTS  # durum/taslak/: input files the CEO writes with the Write tool
MAX_INPUT_FILE = 64 * 1024
BRIEF_FILE_FIELDS = ("proje", "baslik", "hedef", "neden", "kisitlar", "kapsam_disi", "baglam", "dosyalar", "kontrol",
                     "katman", "model", "effort", "butce", "cagri", "bagimli", "grup", "beklet", "deneme", "uzmanlik",
                     "dis_kodlayici", "api_kredisi")
AKIS_FILE_FIELDS = ("proje", "baslik", "hedef", "neden", "kisitlar", "kapsam_disi", "baglam", "dosyalar", "kontrol",
                    "butce", "deneme", "uzmanlik", "dis_kodlayici", "api_kredisi")
ZAMANLA_FILE_FIELDS = ("ad", "proje", "baslik", "hedef", "neden", "kisitlar", "kapsam_disi", "baglam", "dosyalar",
                       "kontrol", "katman", "model", "effort", "butce", "saat", "gunler", "deneme", "uzmanlik",
                       "api_kredisi")
FLAGS = ("beklet", "deneme", "dis_kodlayici", "api_kredisi")  # brief file fields that are true / false
# The *_FIELDS tuples and FLAGS name the argparse dests (the Turkish spellings, stable in every write mode); a brief
# file's keys in any spelling are mapped onto them (names.canon_brief + _brief_dest).
NOTE_NAME = re.compile(r"[^/\\\x00]{1,200}\.md")
# The names the code writes (bin/names.py; the English ones since stage 2). Readers take every spelling.
C_ = names.CONFIG
K = names.FM_KEYS
S = names.STATUS
CS = names.CARD_STATUS
O = names.OUTPUT_KEYS
YES = names.YESNO.YES
MESSAGE_ID = re.compile(r"[0-9]{19}-[0-9a-f]{8}")


class Refused(Exception):
    pass


class _HelpFormatter(argparse.HelpFormatter):
    """Shows a flag under its write form only (the first option string); the old spellings still parse."""

    def _format_action_invocation(self, action):
        if not action.option_strings or isinstance(action, argparse._HelpAction):
            return super()._format_action_invocation(action)
        first = action.option_strings[0]
        if action.nargs == 0:
            return first
        return f"{first} {self._format_args(action, self._get_default_metavar_for_optional(action))}"


_HIDDEN = set()  # the old spellings of commands, sub-actions and choices (build_parser): parsed, never shown
_LISTED = re.compile(r"\((?:choose from|choices:) ([^)]*)\)")


class _Parser(argparse.ArgumentParser):
    def __init__(self, *args, **kw):
        kw.setdefault("formatter_class", _HelpFormatter)
        super().__init__(*args, **kw)

    def error(self, message):
        # argparse lists every accepted choice in "invalid choice" errors: only the write forms are named
        def shown(m):
            items = [x for x in m.group(1).split(", ") if x.strip("'") not in _HIDDEN]
            return m.group(0).replace(m.group(1), ", ".join(items))
        raise Refused(_LISTED.sub(shown, message))


def _spellings(entry):
    """Every spelling of a names entry, the write form first."""
    first = entry.write(names.WRITE)
    return [first] + [x for x in entry.spellings() if x != first]


def _dest(entry):
    """The stable argparse dest of a flag or brief key: its Turkish spelling (old[0]) when it has one."""
    base = entry.old[0] if entry.old else entry.new
    return base.lstrip("-").replace("-", "_")


def _brief_dest(key):
    entry = names.BRIEF_KEYS.entry(key) if isinstance(key, str) else None
    return _dest(entry) if entry is not None else key


def _drafts():
    """durum/taslak/ in the write form, for help and refusal texts."""
    return f"{names.STATE_DIRS.ROOT}/{names.STATE_DIRS.DRAFTS}/"


def _stamp(now):
    return f"{now:%Y-%m-%dT%H:%M:%S}"


def write_json_atomic(folder, name, data):
    """Writes data as folder/name via a temp file + os.replace; refuses to overwrite an existing file."""
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name)
    if os.path.lexists(path):
        raise FileExistsError(path)
    fd, tmp = tempfile.mkstemp(prefix=".", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
            durable.sync(f)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return path


# --- commands ---

def apply_brief_file(args, durum_dir, cwd, allowed=BRIEF_FILE_FIELDS):
    """Fills the ekle (or akis) arguments that were not given on the command line from a JSON brief file. Returns
    its path."""
    text, path = read_input_file(durum_dir, args.brief_dosya, cwd)
    try:
        data = json.loads(text)
    except ValueError:
        raise Refused("the brief file is not valid JSON") from None
    if not isinstance(data, dict):
        raise Refused("the brief file must hold one JSON object")
    data = names.canon_brief(data)  # every spelling (goal / hedef, check / kontrol, …) and tier / days values
    by_dest = {}
    for key in data:
        by_dest.setdefault(_brief_dest(key), []).append(key)
    twice = sorted(", ".join(keys) for keys in by_dest.values() if len(keys) > 1)
    if twice:
        raise Refused(f"brief file field given twice: {'; '.join(twice)}")
    unknown = sorted(k for k in data if _brief_dest(k) not in allowed)
    if unknown:
        shown = ", ".join(names.canon("brief_keys", f) for f in allowed)
        raise Refused(f"unknown brief file fields: {', '.join(unknown)} (allowed: {shown})")
    for given, value in data.items():
        key = _brief_dest(given)
        if value is None:
            continue
        if key in ("butce", "cagri") and isinstance(value, (int, float)) and not isinstance(value, bool):
            value = str(value)
        if key in ("bagimli", "gunler") and isinstance(value, list) and all(isinstance(v, str) for v in value):
            value = ",".join(value)
        if key == "dosyalar":  # a list of paths (the owner, 2026-11-27); the flag (--dosyalar a,b) wins
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                raise Refused(f"brief file field '{given}' must be a list of text")
            if getattr(args, key) is None:
                setattr(args, key, value)
            continue
        if key in FLAGS:
            if not isinstance(value, bool):
                raise Refused(f"brief file field '{given}' must be true or false")
            setattr(args, key, getattr(args, key, False) or value)
            continue
        if not isinstance(value, str):
            raise Refused(f"brief file field '{given}' must be text")
        if getattr(args, key) is None:
            setattr(args, key, value)
    return path


def brief_of(args, hedef=None):
    """The brief of `ekle` / `akis` / `zamanla ekle` from their arguments: the optional `baglam` and `dosyalar`
    (the owner, 2026-11-27) only when given and not empty; `dosyalar` stored as one path per line (a list from the
    brief file, comma-separated from --dosyalar). Raises Refused for a bad path."""
    B = names.BRIEF_KEYS
    brief = {B.GOAL: args.hedef if hedef is None else hedef, B.WHY: args.neden, B.CONSTRAINTS: args.kisitlar,
             B.OUT_OF_SCOPE: args.kapsam_disi, B.CHECK: args.kontrol}
    baglam = getattr(args, "baglam", None)
    if isinstance(baglam, str) and baglam.strip():
        brief[B.CONTEXT] = baglam
    value = getattr(args, "dosyalar", None)
    if isinstance(value, str):
        value = value.split(",")
    try:
        files = jobs.dosyalar_metni(value)
    except jobs.JobError as e:
        raise Refused(str(e)) from None
    if files:
        brief[B.FILES] = files
    return brief


def _dis_ilk(cfg, project, tier):
    return dis_kodlayici.ilk_secenek(cfg, project, tier)


def add_job(cfg, durum_dir, project, title, brief, now, tier=None, model=None, effort=None, budget=None,
            depends=None, group=None, beklet=False, extra=None, deneme=False, call_limit=None, uyari=None,
            uzmanlik=None, uzmanlik_secimi=None, dis_kodlayici=False, kuyruk=True, kayit=None, api_kredisi=False,
            kimlik=None):
    """The path of `ekle`, shared with the scheduler (bin/zamanla.py): the queue limit and the new note under one lock,
    the server record, the trusted Kontrol (a `kod` job without one is refused, and one whose Kontrol always passes) and
    the trusted brief. Returns (job, warning or None). Raises Refused / launch.Refused.
    deneme: an office self-test (record `deneme: evet`). call_limit: the job's max_cagri instead of the tier's.
    uyari: a list that gets the guard-rail warnings (bin/uyarilar.py; plain Turkish, no prefix).
    uzmanlik: an explicit specialisation (--uzmanlik; Refused when unknown), else the routing decides
    (bin/uzmanlik.py, launch.create_job). uzmanlik_secimi: a routing the caller already made ({uzmanlik, neden,
    kaynak}; the scheduler routes a run on its definition's unfilled brief). dis_kodlayici: the external coder does
    the job (launch.create_job refuses a project or tier its config does not allow), False = Claude keeps it, also at
    quota; None = the owner's first choice
    (bin/workers.py), unless a Claude model or a payer was named. kuyruk=False: no queue limit (the
    parts of a parallel job the owner approved on its card, bin/paralel.py: refusing them then would strand the card).
    kayit: server-only record fields written with the job's first record (a parallel job's role: never a moment when
    the job exists without them). api_kredisi: the job's Claude session is paid from the API credit (bin/api_kredisi.py;
    REFUSED while it is off); kimlik: the payer given explicitly (abonelik | api), else ofis.json's default.
    `brief` may spell its keys either way (hedef / goal, kontrol / check, …): it is taken in the write form."""
    brief = names.canon_brief(dict(brief or {}))  # callers in other modules (bin/paralel.py, zamanla) may pass old keys
    check = (brief.get(names.BRIEF_KEYS.CHECK) or "").strip()
    if check and kontrol.forbidden_command(check):
        raise Refused("the Kontrol names a forbidden path (a forbidden project is outside the office)")
    vault = os.path.expanduser(cfg[C_.VAULT_FOLDER])
    kademe = launch.resolve_tier(cfg, tier, model, effort, project=project)[0]
    if dis_kodlayici is False:  # said so: the second choice does not take it at quota either (dispatcher._second_ready)
        kayit = {names.RECORD_KEYS.CLAUDE_ONLY: YES, **(kayit or {})}  # a parallel part brings its own answer
    if dis_kodlayici is None:
        dis_kodlayici = not (model or api_kredisi or kimlik) and _dis_ilk(cfg, project, kademe)
    refusal = uyarilar.kontrol_reddi(kademe, check, cfg)
    if refusal:
        raise Refused(refusal)
    fields = dict(extra or {})
    if beklet:
        fields[K.HOLD] = YES
    if deneme:
        fields[K.SELFTEST] = YES
    if call_limit is not None:
        fields[K.MAX_CALLS] = call_limit
    with jobs.locked(vault):  # the queue count and the new note together: two `ekle` cannot both take the last slot
        full = dispatcher.queue_full(cfg, vault, project) if kuyruk else None
        if full:
            raise Refused(f"Sıradakiler dolu: {project} projesinde {full[0]} iş sırada (sınır {full[1]}); yenisini "
                          "eklemeden önce biri başlasın ya da iptal edilsin")
        job = launch.create_job(cfg, project, title, brief, tier=tier, model=model, effort=effort, budget=budget,
                                depends=depends, group=group, now=now, durum_dir=durum_dir, extra=fields or None,
                                pilot=True, uzmanlik=uzmanlik, uzmanlik_secimi=uzmanlik_secimi,
                                dis_kodlayici=dis_kodlayici, kayit=kayit,
                                kimlik=names.BILLING.API if api_kredisi else kimlik)
    if uyari is not None:
        uyari.extend(guard_warnings(cfg, durum_dir, job, brief, explicit_model=bool(model), call_limit=call_limit))
    if check:
        try:
            kontrol.save(durum_dir, job.name, check, now)
        except OSError as e:  # never leave a job whose Kontrol the server cannot find
            jobs.update(vault, job.name, status=S.CANCELLED,
                        append_result=dil.t("Kontrol sunucuya kaydedilemedi; iş iptal edildi, yeniden ekleyin.", cfg),
                        fields={K.FINISHED: _stamp(now), K.SCORECARD: "yok"})
            raise Refused(f"cannot store the Kontrol in {names.STATE_DIRS.ROOT}/{names.STATE_DIRS.CHECKS} "
                          f"({type(e).__name__}); the job was cancelled")
    warning = None
    try:  # the trusted brief: an escalation is built only from it (never from the vault note)
        kontrol.save_brief(durum_dir, job.name, title, brief, group, now)
    except OSError as e:
        warning = f"the trusted brief was not stored ({type(e).__name__}); the job cannot be escalated"
    return job, warning


def _karne_rows(cfg):
    """The Karne rows for the guard-rails (an unreadable scorecard gives no evidence, never an error)."""
    try:
        return karne._rows(os.path.expanduser(cfg[C_.VAULT_FOLDER]))
    except (OSError, UnicodeDecodeError):
        return []


def guard_warnings(cfg, durum_dir, job, brief, explicit_model=False, call_limit=None):
    """The guard-rail warnings of a job just added, from its server record (the tier, model and budget it really
    got)."""
    rec = records.load(durum_dir, job.name) or {}
    return uyarilar.ekle_uyarilari(cfg, job.meta.get(K.PROJECT, ""), rec.get(K.TIER) or job.meta.get(K.TIER, ""),
                                   rec.get(K.MODEL) or job.meta.get(K.MODEL, ""), explicit_model,
                                   rec.get(K.BUDGET_USD) or job.meta.get(K.BUDGET_USD), brief, _karne_rows(cfg),
                                   call_limit=call_limit)


def cmd_ekle(cfg, args, now, durum_dir):
    if not args.proje or not args.baslik:
        raise Refused(f"{names.FLAGS.PROJECT} and {names.FLAGS.TITLE} are required (on the command line or in the "
                      "brief file)")
    brief = brief_of(args, args.hedef if args.hedef is not None else args.gorev)
    depends = [d for d in (args.bagimli or "").split(",") if d.strip()]
    calls = _call_limit(args.cagri) if args.cagri is not None else None
    warnings = []
    job, warning = add_job(cfg, durum_dir, args.proje, args.baslik, brief, now, tier=args.katman, model=args.model,
                           effort=args.effort, budget=args.butce, depends=depends, group=args.grup,
                           beklet=args.beklet, deneme=args.deneme, call_limit=calls, uyari=warnings,
                           uzmanlik=args.uzmanlik, dis_kodlayici=getattr(args, "dis_kodlayici", None),
                           api_kredisi=bool(getattr(args, "api_kredisi", False)))
    rec = records.load(durum_dir, job.name) or {}
    out = {O.JOB: job.name, O.STATUS: job.meta.get(K.STATUS), K.TIER: job.meta.get(K.TIER),
           K.MODEL: job.meta.get(K.MODEL, ""), K.EFFORT: job.meta.get(K.EFFORT, ""),
           O.SPECIALTY: rec.get(K.SPECIALTY, ""), O.SPECIALTY_REASON: rec.get(K.SPECIALTY_REASON, "")}
    if warning:  # a single warning of add_job (the trusted brief): one more line of the list
        warnings.append(warning)
    if args.beklet:
        out[K.HOLD] = YES
    if args.deneme:
        out[K.SELFTEST] = YES
    if rec.get(K.EXTERNAL_CODER):
        out[K.EXTERNAL_CODER] = rec[K.EXTERNAL_CODER]
    # who pays for its Claude session (bin/api_kredisi.py)
    out[K.BILLING] = rec.get(K.BILLING) or names.BILLING.SUBSCRIPTION
    if warnings:
        out[O.WARNINGS] = warnings
    return out


def _check_kept(durum_dir, job):
    """Refuses a job added with a Check (check_digest on its server record) whose trusted copy is gone: it could work
    but never close."""
    if records.server_value(durum_dir, job.name, K.CHECK_DIGEST) and kontrol.load(durum_dir, job.name) is None:
        raise launch.Refused(launch.LOST_KONTROL)


def start_job(cfg, name, durum_dir, claude_bin=None, now=None, suffix=None, worktree=False, permission_mode=None):
    """Starts a queued job: `ofis.py baslat` and the dispatcher take this one path. A `kod` job needs its trusted
    Kontrol; the WIP limits are checked under the job lock right before the start (dispatcher.start_gate). Raises
    launch.Refused (dispatcher.LimitReached for a limit)."""
    try:
        job = jobs.load(os.path.expanduser(cfg[C_.VAULT_FOLDER]), name)
    except jobs.JobError as e:
        raise launch.Refused(str(e)) from e
    tier = (records.load(durum_dir, job.name) or {}).get(K.TIER) or job.meta.get(K.TIER)
    if tier == launch.KOD_TIER and kontrol.load(durum_dir, job.name) is None:
        raise launch.Refused(launch.NO_KONTROL)
    _check_kept(durum_dir, job)
    if job.meta.get(K.PARALLEL) and not records.server_value(durum_dir, job.name, K.PARALLEL):
        # its record is being written (bin/paralel.py): never start it as a plain job meanwhile
        raise dispatcher.LimitReached(f"{job.name}: paralel iş kaydı henüz yazılmadı; iş sırada kalır")
    if records.server_value(durum_dir, job.name, K.PARALLEL):  # a parallel job's planlama job or part (bin/paralel.py)
        return paralel.start(cfg, durum_dir, job.name, claude_bin=claude_bin, now=now, suffix=suffix,
                             worktree=worktree, permission_mode=permission_mode)
    if records.server_value(durum_dir, job.name, K.WORKFLOW):  # a workflow step (phase 4): its gate, prompt, executor
        return akis.start_step(cfg, durum_dir, job.name, claude_bin=claude_bin, now=now, suffix=suffix,
                               worktree=worktree, permission_mode=permission_mode)
    return launch.start_job(cfg, job.name, claude_bin=claude_bin, now=now, suffix=suffix, worktree=worktree,
                            permission_mode=permission_mode, durum_dir=durum_dir,
                            gate=dispatcher.start_gate(cfg, durum_dir, worktree=worktree))


def cmd_baslat(cfg, args, now, claude_bin, suffix, durum_dir):
    _job(cfg, args.is_)
    result = start_job(cfg, args.is_, durum_dir, claude_bin=claude_bin, now=now, suffix=suffix,
                       worktree=args.worktree, permission_mode=args.permission_mode)
    # launch.start_job / akis.start_step / paralel.start: {"is", "name", "short_id", durum?, kimlik?} (internal keys)
    out = {O.JOB: result["is"], O.SESSION: result.get("name", ""), K.SHORT_ID: result.get("short_id", ""),
           O.STATUS: names.canon(S, result.get("durum") or S.RUNNING)}
    if result.get("kimlik"):  # started on the API credit (bin/api_kredisi.py)
        out[K.BILLING] = names.canon(names.BILLING, result["kimlik"])
    if result.get("bekliyor"):  # the external coder cannot start: the owner is asked (bin/yurutucu.py handover)
        out["waits_for_owner"] = result["bekliyor"]
    return out


def cmd_akis(cfg, args, now, durum_dir):
    """A workflow from a trusted template (bin/akis.py)."""
    if not args.proje or not args.baslik:
        raise Refused(f"{names.FLAGS.PROJECT} and {names.FLAGS.TITLE} are required (on the command line or in the "
                      "brief file)")
    total = None
    if args.butce is not None:
        try:
            total = float(args.butce)
        except ValueError:
            raise Refused(f"invalid budget: {args.butce!r}") from None
        if not math.isfinite(total):
            raise Refused(f"invalid budget: {args.butce!r}")
    brief = brief_of(args)
    check = (args.kontrol or "").strip()
    result = akis.create(cfg, durum_dir, args.sablon, args.proje, args.baslik, brief, total=total, now=now,
                         deneme=args.deneme, uzmanlik_=args.uzmanlik,
                         dis_kodlayici=getattr(args, "dis_kodlayici", None),
                         api_kredisi=bool(getattr(args, "api_kredisi", False)))
    warnings = uyarilar.akis_uyarilari(args.proje, result.get("paylar"), _karne_rows(cfg), cfg)
    weak = uyarilar.kontrol_uyarisi(check, cfg) if check else None
    if weak:
        warnings.append(weak)
    if warnings:
        result[O.WARNINGS] = warnings
    return result



def cmd_zamanla(cfg, args, now, durum_dir):
    """Scheduled jobs (bin/zamanla.py). Returns a dict (one JSON line) or, for listele, the table text."""
    vault = os.path.expanduser(cfg[C_.VAULT_FOLDER])
    Z, F = names.COMMANDS.SCHEDULE, names.FLAGS
    ZB = names.BRIEF_KEYS  # the definition's brief fields (bin/zamanla.py); butce_usd and durum are store-internal
    if args.zamanla_komut == Z.LIST:
        return zamanla.table(durum_dir, now)
    if args.zamanla_komut == Z.ADD:
        if not args.ad or not args.proje or not args.baslik or not args.saat:
            raise Refused(f"{F.NAME}, {F.PROJECT}, {F.TITLE} and {F.TIME} are required (on the command line or in "
                          "the brief file)")
        brief = brief_of(args)
        if args.butce is not None:
            try:
                if not math.isfinite(float(args.butce)):
                    raise ValueError
            except ValueError:
                raise Refused(f"invalid budget: {args.butce!r}") from None
        data = zamanla.create(cfg, durum_dir, now, args.ad, args.proje, args.baslik, brief, katman=args.katman,
                              model=args.model, effort=args.effort, butce=args.butce, saat=args.saat,
                              gunler=args.gunler, deneme=args.deneme, uzmanlik=args.uzmanlik,
                              api_kredisi=bool(getattr(args, "api_kredisi", False)))
        model = data[ZB.MODEL] or launch.tier_entry(cfg, data[ZB.PROJECT], data[ZB.TIER])[0]
        warnings = uyarilar.ekle_uyarilari(cfg, data[ZB.PROJECT], data[ZB.TIER], model, bool(args.model),
                                           data["butce_usd"],
                                           {**data["brief"], ZB.CHECK: data[ZB.CHECK]},
                                           _karne_rows(cfg))
    elif args.zamanla_komut == Z.PAUSE:
        data = zamanla.pause(durum_dir, args.ad, now)
    elif args.zamanla_komut == Z.RESUME:
        data = zamanla.resume(durum_dir, args.ad, now)
    else:
        data = zamanla.remove(durum_dir, args.ad, now)
    nxt = zamanla.upcoming(data, now)
    out = {ZB.NAME: data[ZB.NAME], O.PROJECT: data[ZB.PROJECT],
           O.STATUS: names.canon(names.SCHEDULE_STATUS, data["durum"]), "zaman": zamanla.when_text(data),
           "sonraki": f"{nxt:%Y-%m-%d %H:%M}" if nxt else ""}  # TODO(names): zaman, sonraki have no names entry
    if args.zamanla_komut == Z.ADD:
        if data.get(ZB.SELFTEST):
            out[K.SELFTEST] = YES
        # each run is routed when it is added (the same inputs give the same choice); this is that choice now
        choice = launch.route(cfg, data[ZB.PROJECT], data[ZB.TITLE], data["brief"], data[ZB.TIER],
                              data.get(ZB.SPECIALTY) or None)
        out[O.SPECIALTY], out[O.SPECIALTY_REASON] = choice["uzmanlik"], choice["neden"]
        if warnings:
            out[O.WARNINGS] = warnings
    try:
        zamanla.write_note(vault, data, now)
    except OSError as e:
        out.setdefault(O.WARNINGS, []).append(
            f"the display note was not written ({type(e).__name__}); the server writes it on its next pass")
    return out


def cmd_akis_karar(cfg, args, now, durum_dir):
    """The owner's decision on a stopped workflow: devam (the stopped step counts as passed) or iptal (open steps
    cancelled; their undelivered answers dropped and open questions closed — stop running sessions separately)."""
    result = akis.decide(cfg, durum_dir, args.grup, args.karar, now)
    if args.karar == names.COMMANDS.WORKFLOW_DECISION.CANCEL:
        vault = os.path.expanduser(cfg[C_.VAULT_FOLDER])
        for name in result.get("iptal_edilen", []):
            drop_session_mail(durum_dir, records.server_value(durum_dir, name, K.SESSION))
            close_open_questions(vault, name, now, "akış iptal edildi")
    return result


def _set_queued(cfg, durum_dir, name, fields, log=None):
    """Sets fields on a `sirada` job's record (created from the note for a job from before records) and note."""
    vault = os.path.expanduser(cfg[C_.VAULT_FOLDER])
    with jobs.locked(vault):
        job = _job(cfg, name)
        if job.meta.get(K.STATUS) != S.QUEUED:
            raise Refused(f"{job.name} is '{job.meta.get(K.STATUS)}'; only a '{S.QUEUED}' job can be changed")
        if records.load(durum_dir, job.name) is None:
            records.update(durum_dir, job.name, records.from_note(job))
        records.update(durum_dir, job.name, fields)
        try:
            return jobs.update(vault, job.name, fields=fields, expect=(S.QUEUED,))
        except jobs.JobError as e:
            raise Refused(str(e)) from e


def cmd_serbest(cfg, args, durum_dir):
    """Releases a held job (beklet); the dispatcher starts it when its turn comes."""
    job = _job(cfg, args.is_)
    if job.meta.get(K.STATUS) == S.QUEUED and not dispatcher.is_held(durum_dir, job):
        raise Refused(f"{job.name} is not held (no {K.HOLD})")
    job = _set_queued(cfg, durum_dir, job.name, {K.HOLD: ""})
    return {O.JOB: job.name, K.HOLD: ""}


def cmd_bagimli(cfg, args, durum_dir):
    """Drops a dependency of a queued job (after the owner decided); engel is recomputed by the dispatcher."""
    job = _job(cfg, args.is_)
    deps = dispatcher.dependencies(durum_dir, job)
    try:
        drop = jobs.check_name(args.kaldir.strip())
    except jobs.JobError as e:
        raise Refused(str(e)) from e
    if job.meta.get(K.STATUS) == S.QUEUED and drop not in deps:
        raise Refused(f"{jobs.stem(drop)} is not a dependency of {job.name}")
    rest = ",".join(d for d in deps if d != drop)
    job = _set_queued(cfg, durum_dir, job.name, {K.DEPENDS_ON: rest, K.BLOCKED_BY: ""})
    return {O.JOB: job.name, K.DEPENDS_ON: rest}


def read_input_file(durum_dir, path, cwd):
    """(text, path) of an input file: a plain file (no symlink) directly in durum/taslak/, UTF-8, at most 64 KB.
    A relative path is taken from the caller's working folder."""
    if not isinstance(path, str) or not path.strip():
        raise Refused("input file path is empty")
    full = os.path.abspath(os.path.join(cwd, path))
    # the drafts folder in every spelling (durum/taslak/, durum/drafts/ — and state/… when durum_dir is state/)
    folders = {os.path.realpath(os.path.join(durum_dir, d)) for d in names.dirs(SCRATCH, "state_dirs")}
    if os.path.islink(full) or not os.path.isfile(full):
        raise Refused(f"no such input file (a plain file, not a link): {path}")
    if os.path.dirname(os.path.realpath(full)) not in folders:
        raise Refused(f"input files must be directly in {os.path.basename(durum_dir)}/{SCRATCH}/: {path}")
    with open(full, "rb") as f:
        raw = f.read(MAX_INPUT_FILE + 1)
    if len(raw) > MAX_INPUT_FILE:
        raise Refused(f"input file is larger than {MAX_INPUT_FILE // 1024} KB")
    try:
        return raw.decode("utf-8"), full
    except UnicodeDecodeError:
        raise Refused("input file is not UTF-8") from None


def _remove_input(path):
    if path:
        try:
            os.unlink(path)
        except OSError:
            pass


def _text_arg(value, file_path, durum_dir, cwd, stdin=None, what="text"):
    """The text of a command: the argument ("-" = stdin when stdin is given) or the --dosya file, exactly one."""
    if (value is None) == (file_path is None):
        raise Refused(f"give the {what} either as an argument or with {names.FLAGS.FILE} (exactly one)")
    if file_path is not None:
        return read_input_file(durum_dir, file_path, cwd)
    return (stdin.read() if stdin is not None and value == "-" else value), None


def cmd_yakala(cfg, url, note, durum_dir, now, log):
    """`ofis.py yakala`: the CEO's path of the Yakala box (bin/yakala.py) — the same checks, limits and job as the page."""
    def add(project, title, brief, now, **kw):
        return add_job(cfg, durum_dir, project, title, brief, now, **kw)
    try:
        return yakala.olustur(cfg, durum_dir, url=url, not_=note, kaynak="ceo", now=now, add=add, log=log)
    except yakala.Refused as e:
        raise Refused(str(e)) from None


def cmd_talimat_denetimi(cfg, durum_dir, now, log):
    """`ofis.py talimat-denetimi`: one prompt audit of the current mapping now (bin/talimat_denetimi.py)."""
    def add(project, title, brief, now, **kw):
        return add_job(cfg, durum_dir, project, title, brief, now, **kw)
    try:
        return talimat_denetimi.olustur(cfg, durum_dir, "elle", now, add, log=log)
    except talimat_denetimi.Refused as e:
        raise Refused(str(e)) from None


def cmd_studyo(cfg, args, durum_dir, now, cwd, log):
    """`ofis.py studyo iste --dosya …`: one video request (bin/studyo.py iste; the server thread plans it)."""
    text, source_file = read_input_file(durum_dir, args.dosya, cwd)
    try:
        data = json.loads(text)
    except ValueError:
        raise Refused("the request file is not valid JSON") from None
    data = names.canon_brief(data)  # topic / konu, format / bicim, … in any spelling (studyo.dogrula reads the same)
    try:
        result = studyo.iste(cfg, durum_dir, data, now, log=log)
    except studyo.Refused as e:
        raise Refused(str(e)) from None
    _remove_input(source_file)
    return result


def cmd_ceo_yenile(durum_dir, now):
    """Writes the flag durum/ceo-yenile (bin/ceo.py YENILE_DOSYASI): the server's next delivery to an idle or dormant CEO
    starts a fresh CEO session with the handoff note (reason "elle"), which reads the current CLAUDE.md and system text.
    Idempotent; the server removes the flag once a CEO session was started. Nothing else changes."""
    zaten = os.path.lexists(os.path.join(durum_dir, CEO_YENILE))
    if not zaten:
        write_json_atomic(durum_dir, CEO_YENILE, {"istendi": _stamp(now)})
    return {"ceo_yenile": True, "zaten_istenmis": zaten,
            "dosya": os.path.join(os.path.basename(durum_dir), CEO_YENILE)}


def cmd_bildir(args, durum_dir, now, stdin, cwd):
    if not SESSION_NAME.fullmatch(args.oturum or ""):
        raise Refused(f"invalid session name (expected {names.SESSION_PREFIX}<lowercase letters, digits, dashes>)")
    args.tur = names.canon("report_kinds", args.tur)  # done / bitti, stuck / tikandi, question / soru
    kinds = tuple(names.REPORT_KINDS)  # REPORT_TYPES in the current write form
    if args.tur not in kinds:
        raise Refused(f"type must be one of {', '.join(kinds)}")
    text, source = _text_arg(args.metin, args.dosya, durum_dir, cwd, stdin)
    text = (text or "").strip()
    if not text:
        raise Refused("text is empty")
    if len(text) > MAX_REPORT:
        text = text[:REPORT_KEEP].rstrip() + SHORTENED
    folder = os.path.join(durum_dir, names.STATE_DIRS.INBOX)
    for _ in range(5):
        message_id = f"{time.time_ns():019d}-{secrets.token_hex(4)}"  # name order = arrival order
        try:
            write_json_atomic(folder, message_id + ".json",
                              {"id": message_id, "oturum": args.oturum, "tur": args.tur, "metin": text,
                               "zaman": _stamp(now), "cwd": cwd, "cwd_gercek": os.path.realpath(cwd)})
            _remove_input(source)
            return {"bildirildi": message_id}
        except FileExistsError:
            continue
    raise Refused("no free inbox file name")


def _decision_path(vault, note):
    if not isinstance(note, str) or not note.endswith(".md"):
        note = f"{note}.md" if isinstance(note, str) else note
    if not isinstance(note, str) or not NOTE_NAME.fullmatch(note) or note.startswith(".") or ".." in note:
        raise Refused(f"invalid decision note name: {note!r}")
    for name in names.dirs(names.VAULT_DIRS.DECISIONS, "vault_dirs"):  # Kararlar/ (or Decisions/), the write form first
        folder = os.path.join(vault, name)
        path = os.path.join(folder, note)
        if not os.path.islink(path) and os.path.isfile(path) and \
                os.path.dirname(os.path.realpath(path)) == os.path.realpath(folder):
            return note, path
    raise Refused(f"no such decision note: {note}")


def _pending_for_job(vault, job_name, except_note):
    out = []
    for name in names.dirs(names.VAULT_DIRS.DECISIONS, "vault_dirs"):
        out += _pending_in(os.path.join(vault, name), job_name, except_note)
    return out


def _pending_in(folder, job_name, except_note):
    try:
        found = os.listdir(folder)
    except OSError:
        return []
    out = []
    for n in found:
        if n == except_note or not n.endswith(".md") or n.startswith("."):
            continue
        p = os.path.join(folder, n)
        if os.path.islink(p) or not os.path.isfile(p):
            continue
        try:
            with open(p, encoding="utf-8") as f:
                _, meta, _ = jobs.parse(f.read(64 * 1024))
        except (OSError, UnicodeDecodeError):
            continue
        if names.canon("card_status", meta.get(K.STATUS)) == CS.PENDING and meta.get(K.JOB) == job_name:
            out.append(n)
    return out


def question_line(body):
    """The first line of a decision's ## Soru (without the "> " quote), for the answer's "Soru:" line."""
    for line in jobs.section(body, names.HEADINGS.QUESTION).splitlines():
        line = line.strip()
        if line.startswith(">"):
            line = line[1:].strip()
        if line:
            line = " ".join(line.split())
            return line if len(line) <= 300 else line[:300].rstrip() + " …"
    return "(soru metni yok)"


def _outbox_exists(folder, msg_id):
    try:
        found = os.listdir(folder)
    except OSError:
        return False
    return any(n == f"{msg_id}.json" or n.endswith(f"-{msg_id}.json") for n in found)


# Kararlar notes no project session waits for: a line for the project's CLAUDE.md or REVIEW.md (the CEO writes them),
# the Ar-Ge's reviewer suggestion (bin/arge.py DENETCI_ONERISI, written by the server) and the CEO's own question
# (`ofis.py sor`); the answer goes to the CEO only
CEO_QUESTION = names.KIND.CEO_QUESTION
CEO_DECISIONS = (names.KIND.CLAUDE_MD_PROPOSAL, names.KIND.REVIEW_MD_PROPOSAL, names.KIND.REVIEWER_PROPOSAL,
                 talimat_denetimi.TUR,  # the prompt audit's card (bin/talimat_denetimi.py)
                 CEO_QUESTION)
MODEL_DECISIONS = (model_secimi.PROPOSAL, model_secimi.RESULT)  # phase 8: written by the server, no session either
ADVISOR_DECISIONS = danisman.DECISIONS  # the advisor pilot's cards (bin/danisman.py): no session either


def _answered(lines, now):
    """A decision card's frontmatter once the owner answered it: its status and the time."""
    jobs._set_line(lines, K.STATUS, CS.ANSWERED)
    jobs._set_line(lines, K.ANSWERED, _stamp(now))


def cmd_cevapla(cfg, args, durum_dir, now, cwd, config_path=None):
    vault = os.path.expanduser(cfg[C_.VAULT_FOLDER])
    note, path = _decision_path(vault, args.karar)
    answer, source_file = _text_arg(args.cevap, args.dosya, durum_dir, cwd, what="answer")
    answer = (answer or "").strip()
    if not answer:
        raise Refused("answer is empty")
    if len(answer) > MAX_ANSWER:
        raise Refused(f"answer is limited to {MAX_ANSWER} characters")
    # One lock for the whole answer: a question the post office writes meanwhile is either seen by the scan below
    # or written after the job is back to calisiyor (and then sets it to karar-bekliyor again).
    with jobs.locked(vault):
        with open(path, encoding="utf-8") as f:
            lines, meta, body = jobs.parse(f.read())
        if meta.get(K.STATUS) != CS.PENDING and not (meta.get(K.STATUS) == MUDUR_DURUM and not meta.get(K.KIND)):
            raise Refused(f"{note} is '{meta.get(K.STATUS)}', not '{CS.PENDING}' (already answered?)")
        if meta.get(K.KIND) == names.KIND.WORKFLOW_APPROVAL:  # a workflow's approval card: no session to answer
            result = akis.answer_approval(cfg, durum_dir, note, meta, answer, now)  # checks the card first
            _answered(lines, now)
            body = jobs.set_section(body, sahip.cevap_basligi(cfg), answer, before=names.HEADINGS.RELATED_PAGES)
            jobs._write_atomic(path, jobs.render(lines, body))
            _remove_input(source_file)
            return {O.DECISION: note, **result}
        if meta.get(K.KIND) in MODEL_DECISIONS:
            # phase 8: the server's model card; the server state decides (it checks the card first, then the pilot
            # starts, the proposal closes, or — a plain yes on a successful pilot — the mapping changes)
            try:
                result = model_secimi.answer(cfg, durum_dir, note, meta, answer, now, akis.is_approval(answer),
                                             config_path=config_path)
            except model_secimi.Refused as e:
                raise Refused(str(e)) from None
            _answered(lines, now)
            body = jobs.set_section(body, sahip.cevap_basligi(cfg), answer, before=names.HEADINGS.RELATED_PAGES)
            jobs._write_atomic(path, jobs.render(lines, body))
            _remove_input(source_file)
            return {O.DECISION: note, **result}
        if meta.get(K.KIND) in ADVISOR_DECISIONS:
            # the advisor pilot's card: a plain yes on the proposal starts the pilot (state + the switch), on a
            # successful result it writes the tier's advisor; anything else closes the card
            try:
                result = danisman.answer(cfg, durum_dir, note, meta, answer, now, akis.is_approval(answer),
                                         config_path=config_path)
            except (danisman.Refused, model_secimi.Refused) as e:
                raise Refused(str(e)) from None
            _answered(lines, now)
            body = jobs.set_section(body, sahip.cevap_basligi(cfg), answer, before=names.HEADINGS.RELATED_PAGES)
            jobs._write_atomic(path, jobs.render(lines, body))
            _remove_input(source_file)
            return {O.DECISION: note, **result}
        if meta.get(K.KIND) in paralel.DECISIONS:
            # a parallel job's split or merge card (bin/paralel.py): the state decides — the split card's yes adds the
            # parts (the server's engine), the merge card's yes closes it (B: its worktrees are removed); anything
            # else is the CEO's to handle
            try:
                result = paralel.answer(cfg, durum_dir, note, meta, answer, now, akis.is_approval(answer))
            except paralel.Refused as e:
                raise Refused(str(e)) from None
            _answered(lines, now)
            body = jobs.set_section(body, sahip.cevap_basligi(cfg), answer, before=names.HEADINGS.RELATED_PAGES)
            jobs._write_atomic(path, jobs.render(lines, body))
            _remove_input(source_file)
            return {O.DECISION: note, **result}
        if meta.get(K.KIND) == studyo.TUR:
            # the Video Studio's script card (bin/studyo.py): the record decides — a plain yes starts the production
            # (after the caps), a plain no closes it, anything else re-plans with the answer as a note (at most twice)
            try:
                result = studyo.answer(cfg, durum_dir, note, meta, answer, now, akis.is_approval(answer))
            except studyo.Refused as e:
                raise Refused(str(e)) from None
            _answered(lines, now)
            body = jobs.set_section(body, sahip.cevap_basligi(cfg), answer, before=names.HEADINGS.RELATED_PAGES)
            jobs._write_atomic(path, jobs.render(lines, body))
            _remove_input(source_file)
            return {O.DECISION: note, **result}
        if meta.get(K.KIND) in CEO_DECISIONS:
            # a decision the CEO itself asked (phase 5: a CLAUDE.md proposal): no session waits for it; the answer is
            # recorded and handed back to the CEO (onay: a plain approval), which acts on it with normal jobs
            limit_result = None
            if meta[K.KIND] == CEO_QUESTION:
                import credit_limits  # lazy: the server's own card (an API credit limit is full) acts on the option
                if credit_limits.is_card(durum_dir, note):  # before the card is marked answered: a stop never loses it
                    picked = credit_limits.choice_of(answer, jobs.question_options(body))
                    if not picked:
                        raise Refused(f"{note} needs one option: exactly A, B or C, or the whole option line. Nothing was "
                                      "changed and the card still waits; ask which option is meant")
                    limit_result = credit_limits.answer(cfg, durum_dir, picked, now)
            _answered(lines, now)
            body = jobs.set_section(body, sahip.cevap_basligi(cfg), answer, before=names.HEADINGS.RELATED_PAGES)
            jobs._write_atomic(path, jobs.render(lines, body))
            _remove_input(source_file)
            result = {O.DECISION: note, O.KIND: meta[K.KIND], O.APPROVED: akis.is_approval(answer), O.ANSWER: answer}
            if meta[K.KIND] == CEO_QUESTION:
                choice = answer_choice(answer, [o["kod"] for o in jobs.question_options(body)])
                if choice:
                    result[O.CHOICE] = choice
                if limit_result is not None:
                    result["credit_limit"] = limit_result
            return result
        override = meta.get(K.STATUS) == MUDUR_DURUM
        unvan = mudur.ID_UNVAN.get(meta.get(K.DECIDED_BY) or "", "") if override else ""
        line = (f"Not: Bu cevap {sahip.in_(cfg)}; {unvan + chr(39) + 'nün' if unvan else 'müdürün'} önceki cevabının yerine "
                "geçer, bunu uygula." if override else None)
        if override:
            jobs._set_line(lines, K.DECIDED_BY, names.ACTOR.OWNER)
            jobs._set_line(lines, "deniz_degistirdi", _stamp(now))  # TODO(names): no names entry for this key
        result = answer_session(vault, durum_dir, note, path, lines, body, answer, now, note_line=line, meta=meta)
        if override:
            result[O.MANAGER_ANSWER_REPLACED] = True
    _remove_input(source_file)
    return {O.DECISION: note, **result}


def cmd_paralel(cfg, args, durum_dir, now, cwd):
    """`ofis.py paralel …` (bin/paralel.py): iste (a request from a file), durum (read-only), karar, temizle."""
    P = names.COMMANDS.PARALLEL
    try:
        if args.paralel_komut == P.STATUS:
            return paralel.durum_metni(cfg, durum_dir)
        if args.paralel_komut == P.DECIDE:
            return paralel.karar(cfg, durum_dir, args.grup, args.eylem, now)
        if args.paralel_komut == P.CLEAN:
            with jobs.locked(os.path.expanduser(cfg[C_.VAULT_FOLDER])):
                return paralel.temizle(cfg, durum_dir, args.grup, now)
        reason = paralel.server_ready(durum_dir)
        if reason:
            raise Refused(reason)
        text, source_file = read_input_file(durum_dir, args.dosya, cwd)
        try:
            data = json.loads(text)
        except ValueError:
            raise Refused("the request file is not valid JSON") from None
        # every spelling of its fields (paralel.iste canonicalises them again before checking REQUEST_FIELDS)
        result = paralel.iste(cfg, durum_dir, names.canon_brief(data), now)
    except paralel.Refused as e:
        raise Refused(str(e)) from None
    _remove_input(source_file)
    return result


# --- `sor`: the CEO's own question to the owner (owner decision 2026-11-14) ---
SOR_FIELDS = ("baslik", "soru", "secenekler", "proje", "ilgili")
MAX_SOR_TITLE = 120
MAX_SOR_QUESTION = 3000
MAX_OPTIONS = 5
MAX_OPTION_TEXT = 300
MAX_RELATED = 10
OPTION_CODES = "ABCDE"
RELATED_NAME = re.compile(r"[\w.-]{1,150}")  # a job note's file name: no brackets, pipes, hashes or slashes
NO_OPTIONS = dil.N_("Seçenek yok; cevabını serbestçe yaz.")  # dil.t(…, cfg) where the card is written


def _one_line(value):
    return " ".join(str(value).split())


def answer_choice(answer, codes):
    """The option an answer names ("A", "A)", "A) …", "a — …", "B şıkkı"), else ""."""
    m = re.match(r"\s*([A-Ea-e])(?:\s*$|\s*[).:\-—–]|\s+şıkkı)", answer or "")
    code = m.group(1).upper() if m else ""
    return code if code in codes else ""


def _sor_input(cfg, data):
    if not isinstance(data, dict):
        raise Refused("the question file must hold one JSON object")
    B = names.BRIEF_KEYS
    data = names.canon_brief(data)  # title / baslik, question / soru, options: [{code, text}] / secenekler: [{kod, metin}]
    allowed = [names.canon("brief_keys", f) for f in SOR_FIELDS]
    unknown = sorted(set(data) - set(allowed))  # a field in two spellings keeps the second as unknown: refused
    if unknown:
        raise Refused(f"unknown question file fields: {', '.join(unknown)} (allowed: {', '.join(allowed)})")
    title, question = data.get(B.TITLE), data.get(B.QUESTION)
    if not isinstance(title, str) or not _one_line(title):
        raise Refused(f"{B.TITLE} is required (one line)")
    title = _one_line(title)
    if len(title) > MAX_SOR_TITLE:
        raise Refused(f"{B.TITLE} is limited to {MAX_SOR_TITLE} characters")
    if not isinstance(question, str) or not question.strip():
        raise Refused(f"{B.QUESTION} is required")
    question = question.strip()
    if len(question) > MAX_SOR_QUESTION:
        raise Refused(f"{B.QUESTION} is limited to {MAX_SOR_QUESTION} characters")
    office = names.OFFICE_PROJECT
    project = data.get(B.PROJECT)
    if project in (None, ""):
        project = office
    if not isinstance(project, str) or (project != office and project not in (cfg.get(names.CONFIG.PROJECTS) or {})):
        raise Refused(f"unknown project: {project!r} (a project of {names.CONFIG_FILE}, or {office})")
    if not launch.PROJECT_NAME.fullmatch(project):  # it becomes part of the note's file name (Codex, 2026-11-14)
        raise Refused(f"invalid project name: {project!r}")
    O = B.OPTIONS
    shape = f"{{{O.CODE}, {O.TEXT}}}"
    options = data.get(B.OPTIONS)
    options = [] if options is None else options
    if not isinstance(options, list):
        raise Refused(f"{B.OPTIONS} must be a list of {shape}")
    if len(options) > MAX_OPTIONS:
        raise Refused(f"at most {MAX_OPTIONS} options")
    clean = []  # internal: {"kod", "metin"} (question_card)
    for o in options:
        if not isinstance(o, dict) or set(o) - {O.CODE, O.TEXT}:
            raise Refused(f"each option is {shape}")
        code, text = o.get(O.CODE), o.get(O.TEXT)
        if not isinstance(code, str) or code.strip().upper() not in OPTION_CODES or len(code.strip()) != 1:
            raise Refused(f"option {O.CODE} must be one of {', '.join(OPTION_CODES)}: {code!r}")
        code = code.strip().upper()
        if code in {c["kod"] for c in clean}:
            raise Refused(f"option {code} appears twice")
        if not isinstance(text, str) or not _one_line(text):
            raise Refused(f"option {code} has no {O.TEXT}")
        text = _one_line(text)
        if len(text) > MAX_OPTION_TEXT:
            raise Refused(f"option text is limited to {MAX_OPTION_TEXT} characters")
        clean.append({"kod": code, "metin": text})
    related = data.get(B.RELATED)
    related = [] if related is None else related
    if not isinstance(related, list) or len(related) > MAX_RELATED:
        raise Refused(f"{B.RELATED} must be a list of at most {MAX_RELATED} note names")
    links = []
    for r in related:
        name = r[:-3] if isinstance(r, str) and r.endswith(".md") else r
        if not isinstance(name, str) or not RELATED_NAME.fullmatch(name) or name.startswith(".") or ".." in name:
            raise Refused(f"invalid note name in {B.RELATED}: {r!r}")
        if name not in links:
            links.append(name)
    return title, question, project, clean, links


def question_card(title, question, project, options, links, now, cfg="tr"):
    """The text of a ceo-sorusu card. The CEO's words are kept as data: the question quoted with "> " (it cannot open
    a section), the title and each option one line. The card's own words are in cfg's display language."""
    K = names.FM_KEYS
    lines = [f"{K.TAGS}: [{names.TAGS.OFFICE}, {names.TAGS.DECISION}, {CEO_QUESTION}]"]
    for key, value in ((K.PROJECT, project), (K.STATUS, names.CARD_STATUS.PENDING), (K.KIND, CEO_QUESTION),
                       (K.ASKED, _stamp(now)),
                       (K.OPTIONS, ",".join(o["kod"] for o in options))):
        jobs._set_line(lines, key, value)
    quoted = "\n".join("> " + line if line.strip() else ">" for line in question.splitlines())
    choices = "\n".join(f"- {o['kod']}) {o['metin']}" for o in options) or dil.t(NO_OPTIONS, cfg)
    related = "\n".join(f"- [[{n}]]" for n in links) or f"- [[{names.VAULT_FOLDER}/README]]"
    H = names.HEADINGS
    body = (f"# {title.lstrip('#').strip() or dil.t('CEO sorusu', cfg)}\n\n## {H.QUESTION}\n{quoted}\n\n## {H.OPTIONS}\n"
            f"{choices}\n\n## {H.RELATED_PAGES}\n{related}\n")
    return jobs.render(lines, body)


def recovery_card(cfg, job, episode, reason, now):
    """One ordinary CEO question per uncertain operation. Answers never run a command."""
    vault = os.path.expanduser(cfg[C_.VAULT_FOLDER])
    stem = jobs.stem(job.name)
    key = records.digest(f"{job.name}/{episode}")[:24]
    note = f"recovery-{key}.md"
    with jobs.locked(vault):
        path = model_secimi.decision_path(vault, note)
        if os.path.lexists(path):
            if os.path.islink(path) or not os.path.isfile(path):
                raise OSError("invalid recovery card path")
            return note
        options = [{"kod": "A", "metin": dil.t("Kayıtları incele ve sonucu bildir", cfg)},
                   {"kod": "B", "metin": dil.t("İşlem yapmadan bekle", cfg)}]
        title = dil.t("Kesintiden sonra doğrulama", cfg)
        text = question_card(title, f"{stem} — {reason}", job.meta.get(K.PROJECT) or "",
                             options, [stem], now, cfg)
        model_secimi._write_note(vault, note, text)
    return note


def cmd_sor(cfg, args, durum_dir, now, cwd):
    """`ofis.py sor --dosya durum/taslak/<f>.json` (`office.py ask --file state/drafts/<f>.json`): the CEO's question
    to the owner as a pending Kararlar card."""
    text, source_file = read_input_file(durum_dir, args.dosya, cwd)
    try:
        data = json.loads(text)
    except ValueError:
        raise Refused("the question file is not valid JSON") from None
    title, question, project, options, links = _sor_input(cfg, data)
    vault = os.path.expanduser(cfg[C_.VAULT_FOLDER])
    folders = [os.path.join(vault, d) for d in names.dirs(names.VAULT_DIRS.DECISIONS, "vault_dirs")]
    with jobs.locked(vault):
        base = f"{now:%Y-%m-%d}-{project}-{CEO_QUESTION}"
        note = next((f"{base}{s}.md" for s in [""] + [f"-{i}" for i in range(2, 100)]
                     if not any(os.path.lexists(os.path.join(f, f"{base}{s}.md")) for f in folders)), None)
        if note is None:
            raise Refused("no free decision note name")
        try:
            model_secimi._write_note(vault, note, question_card(title, question, project, options, links, now, cfg))
        except model_secimi.Refused as e:
            raise Refused(str(e)) from None
    _remove_input(source_file)
    return {O.DECISION: note, O.KIND: CEO_QUESTION, O.PROJECT: project,
            names.FM_KEYS.OPTIONS: [o["kod"] for o in options]}


def answer_session(vault, durum_dir, note, path, lines, body, answer, now, head=ANSWER_HEAD, msg_prefix="cevap",
                   section=None, section_text=None, status=CS.ANSWERED, stamp_key=K.ANSWERED,
                   note_line=None, tail=None, meta=None):
    """The answer path of `cevapla` for a question a session waits for, shared with the managers' answers
    (bin/mudur.py). The caller holds the job lock and has read the note (lines, meta, body). 1. the outbox message
    (id <msg_prefix>-<note>, so a re-run never sends twice): "<head> <note>", an optional note line, "Soru: …",
    "Cevap: …", an optional tail; 2. the note: durum, the time under stamp_key, `## <section>` before İlgili Sayfalar;
    3. the job back to calisiyor when it waits for this answer and no other question of it is open. Returns {oturum,
    is, is_durumu, giden, iletilmeyecek}; iletilmeyecek = the job is no longer running (the server never delivers to
    it; the answer is only recorded)."""
    meta = meta if meta is not None else jobs.parse(jobs.render(lines, body))[1]
    source = meta.get(K.SOURCE_SESSION, "")
    if not SESSION_NAME.fullmatch(source):
        raise Refused(f"{note} has no valid {K.SOURCE_SESSION}; relay the answer by hand")
    job_name = meta.get(K.JOB) or None
    # 1. outbox first, under an id derived from the note: a re-run after a failure below never sends twice.
    msg_id = f"{msg_prefix}-{note[:-3]}"
    text = f"{head} {note[:-3]}\n" + (f"{note_line}\n" if note_line else "") + \
        f"Soru: {question_line(body)}\nCevap: {answer}" + (f"\n{tail}" if tail else "")
    outbox_dir = os.path.join(durum_dir, names.STATE_DIRS.OUTBOX)
    if not _outbox_exists(outbox_dir, msg_id):
        write_json_atomic(outbox_dir, f"{time.time_ns():019d}-{msg_id}.json",
                          {"id": msg_id, "oturum": source, "metin": text, "karar": note, "is": job_name,
                           "zaman": _stamp(now)})
    # 2. the decision note
    jobs._set_line(lines, K.STATUS, status)
    jobs._set_line(lines, stamp_key, _stamp(now))
    body = jobs.set_section(body, section or sahip.cevap_basligi(), section_text if section_text is not None else answer,
                            before=names.HEADINGS.RELATED_PAGES)
    jobs._write_atomic(path, jobs.render(lines, body))
    # 3. the job goes back to work unless another question of it is still open
    job_status = None
    if job_name:
        try:
            job = jobs.find(vault, job_name)
            if job and job.meta.get(K.STATUS) == S.AWAITING_DECISION and not _pending_for_job(vault, job.name, note):
                job = jobs.update(vault, job.name, status=S.RUNNING, expect=(S.AWAITING_DECISION,))
            job_status = job.meta.get(K.STATUS) if job else None
        except jobs.JobError:
            job_status = None
    # TODO(names): is_durumu and giden have no names entry
    return {O.SESSION: source, O.JOB: job_name, "is_durumu": job_status, "giden": msg_id,
            O.UNDELIVERABLE: job_status not in jobs.ACTIVE_STATUSES}


def _job(cfg, name):
    try:
        return jobs.load(os.path.expanduser(cfg[C_.VAULT_FOLDER]), name)
    except jobs.JobError as e:
        raise Refused(str(e)) from e


def _move_unique(path, folder):
    os.makedirs(folder, exist_ok=True)
    base = os.path.basename(path)
    target, n = os.path.join(folder, base), 2
    while os.path.lexists(target):
        target = os.path.join(folder, f"{base[:-5]}-{n}.json")
        n += 1
    os.replace(path, target)


def drop_session_mail(durum_dir, session):
    """Moves the session's undelivered answers to giden/reddedilen and empties its delivery queue (durum/kuyruk).
    The server also refuses to deliver to a job that is not running; this keeps nothing waiting. Returns the count
    of answers moved."""
    if not SESSION_NAME.fullmatch(session or ""):
        return 0
    outbox = os.path.join(durum_dir, names.STATE_DIRS.OUTBOX)
    moved = 0
    try:
        entries = sorted(os.scandir(outbox), key=lambda e: e.name)
    except OSError:
        entries = []
    for e in entries:
        if not e.name.endswith(".json") or e.name.startswith(".") or not e.is_file(follow_symlinks=False):
            continue
        try:
            with open(e.path, encoding="utf-8") as f:
                msg = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(msg, dict) and msg.get("oturum") == session:
            _move_unique(e.path, os.path.join(outbox, "reddedilen"))  # TODO(names): no names entry for this folder
            moved += 1
            if isinstance(msg.get("duyuru"), str) and duyuru.ID.fullmatch(msg["duyuru"]):
                try:  # an announcement for this session is not delivered any more: its record says so
                    duyuru.mark(durum_dir, msg["duyuru"], session, duyuru.ILETILEMEDI, neden="iş kapandı")
                except (OSError, ValueError):
                    pass
    queue = os.path.join(durum_dir, names.STATE_DIRS.QUEUE, f"{session}.jsonl")
    if os.path.isfile(queue) and not os.path.islink(queue):
        tmp = f"{queue}.{os.getpid()}.tmp"
        open(tmp, "w").close()
        os.replace(tmp, queue)
    return moved


def close_open_questions(vault, job_name, now, reason):
    """Sets every `bekliyor` Kararlar note of the job to `kapandi` (the page card disappears). Returns their names."""
    closed = []
    with jobs.locked(vault):
        for note in sorted(_pending_for_job(vault, job_name, None)):
            path = _decision_path(vault, note)[1]  # Decisions/ or Kararlar/: wherever the card is
            with open(path, encoding="utf-8") as f:
                lines, meta, body = jobs.parse(f.read())
            if meta.get(K.STATUS) != CS.PENDING:
                continue
            jobs._set_line(lines, K.STATUS, CS.CLOSED)
            jobs._set_line(lines, "kapandi", _stamp(now))  # TODO(names): no names entry for the closing time key
            jobs._set_line(lines, "kapanis_nedeni", reason)
            jobs._write_atomic(path, jobs.render(lines, body))
            closed.append(note)
    return closed


def _wind_down(cfg, job, durum_dir, now, reason, claude_bin=None):
    vault = os.path.expanduser(cfg[C_.VAULT_FOLDER])
    dropped = drop_session_mail(durum_dir, job.meta.get(K.SESSION, ""))
    closed = close_open_questions(vault, job.name, now, reason)
    out = {"dusen_cevaplar": dropped, "kapanan_kararlar": closed}
    try:  # a running process of the external coder or the API credit
        if dis_kodlayici.durdur(durum_dir, job.name):
            out["dis_kodlayici_durduruldu"] = True
        if api_kredisi.durdur(durum_dir, job.name):
            out["api_kredisi_durduruldu"] = True
    except (OSError, ValueError, jobs.JobError):
        pass
    # what the record does not name, and a subscription job's background session (a test names its fake claude)
    cli = claude_cli.ClaudeCLI(claude_bin=claude_bin) if claude_bin or not os.environ.get(yasaklar.TEST_ENV) else None
    rec = records.load(durum_dir, job.name) or {}
    outcome = yurutucu.stop(durum_dir, job.name, cli if yurutucu.kind(rec) == yurutucu.BG else None,
                            rec.get(names.RECORD_KEYS.SESSION) or job.meta.get(K.SESSION) or "",
                            [*records.session_ids(rec), rec.get(names.RECORD_KEYS.SHORT_ID) or job.meta.get(K.SHORT_ID)])
    if outcome != yurutucu.NOT_RUNNING:
        out["oturum_durdu"] = outcome == yurutucu.STOPPED
    return out


def cmd_bitir(cfg, args, now, durum_dir, claude_bin=None):
    job = _job(cfg, args.is_)
    if job.meta.get(K.STATUS) not in jobs.ACTIVE_STATUSES:
        raise Refused(f"{job.name} is '{job.meta.get(K.STATUS)}'; only a started job can be finished")
    try:
        job = jobs.update(os.path.expanduser(cfg[C_.VAULT_FOLDER]), job.name, status=S.DONE,
                          fields={K.FINISHED: _stamp(now)}, append_result=args.sonuc, expect=jobs.ACTIVE_STATUSES)
    except jobs.JobError as e:
        raise Refused(str(e)) from e
    job_history.record(durum_dir, job.name, "done")
    return {O.JOB: job.name, O.STATUS: S.DONE, O.SESSION: job.meta.get(K.SESSION, ""),
            **_wind_down(cfg, job, durum_dir, now, "iş bitirildi", claude_bin)}


def cmd_iptal(cfg, args, now, durum_dir, claude_bin=None):
    job = _job(cfg, args.is_)
    allowed = (S.QUEUED,) + jobs.ACTIVE_STATUSES
    if job.meta.get(K.STATUS) not in allowed:
        raise Refused(f"{job.name} is '{job.meta.get(K.STATUS)}'; it cannot be cancelled")
    try:
        job = jobs.update(os.path.expanduser(cfg[C_.VAULT_FOLDER]), job.name, status=S.CANCELLED,
                          fields={K.FINISHED: _stamp(now)}, expect=allowed)
    except jobs.JobError as e:
        raise Refused(str(e)) from e
    job_history.record(durum_dir, job.name, "cancelled")
    return {O.JOB: job.name, O.STATUS: S.CANCELLED, O.SESSION: job.meta.get(K.SESSION, ""),
            **_wind_down(cfg, job, durum_dir, now, "iş iptal edildi", claude_bin)}


def _budget_value(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise Refused(f"invalid budget: {value!r}") from None
    if not 0 < number <= 1000:  # also refuses nan
        raise Refused("budget must be between 0 and 1000 USD")
    return f"{number:g}"


def _call_limit(value):
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise Refused(f"invalid call limit: {value!r}") from None
    if not 0 < number <= MAX_CALL_LIMIT:
        raise Refused(f"call limit must be between 1 and {MAX_CALL_LIMIT}")
    return number


def cmd_butce(cfg, args, durum_dir, log):
    """Changes the limits on the server record (what the server enforces) and on the note (display)."""
    if args.usd is None and args.cagri is None:
        raise Refused(f"give a budget in USD and/or {names.FLAGS.CALLS} N")
    fields = {}
    if args.usd is not None:
        fields[K.BUDGET_USD] = _budget_value(args.usd)
    if args.cagri is not None:
        fields[K.MAX_CALLS] = _call_limit(args.cagri)
    vault = os.path.expanduser(cfg[C_.VAULT_FOLDER])
    allowed = (S.QUEUED, S.STUCK) + jobs.ACTIVE_STATUSES
    with jobs.locked(vault):
        job = _job(cfg, args.is_)
        if job.meta.get(K.STATUS) not in allowed:
            raise Refused(f"{job.name} is '{job.meta.get(K.STATUS)}', expected one of {', '.join(allowed)}")
        if records.load(durum_dir, job.name) is None:
            records.ensure(durum_dir, job, log)
            if records.load(durum_dir, job.name) is None:  # a queued job from before records
                records.update(durum_dir, job.name, records.from_note(job))
        current = records.load(durum_dir, job.name) or {}
        base = {K.LIMIT_BASE_USD: current.get(K.SPENT_USD) or "", K.LIMIT_BASE_CALLS: current.get(K.CALLS) or ""}
        # the limit warning measures from here (bin/budget.py warning): a raise never warns at once
        rec = records.update(durum_dir, job.name, {**fields, **base})
        try:
            job = jobs.update(vault, job.name, fields=fields, expect=allowed)
        except jobs.JobError as e:
            raise Refused(str(e)) from e
    return {O.JOB: job.name, K.BUDGET_USD: rec.get(K.BUDGET_USD, ""), K.MAX_CALLS: rec.get(K.MAX_CALLS, "")}


class _NoCorrection(Exception):
    """A quota devam (Step 5) records no correction event."""


def cmd_devam(cfg, args, durum_dir, now, cwd, log=None):
    vault = os.path.expanduser(cfg[C_.VAULT_FOLDER])
    if args.metin is None and args.dosya is None:
        text, source_file = DEFAULT_DEVAM, None
    else:
        text, source_file = _text_arg(args.metin, args.dosya, durum_dir, cwd, what="text")
    text = (text or "").strip()
    if not text:
        raise Refused("text is empty")
    if len(text) > MAX_ANSWER:
        raise Refused(f"text is limited to {MAX_ANSWER} characters")
    with jobs.locked(vault):
        note = _job(cfg, args.is_)
        if records.unusable(durum_dir, note.name):
            raise Refused(f"the server record of {note.name} is damaged or cannot be read; if it stays so, add a new "
                          "job instead")
        # Step 5: a `calisiyor` job idle on a quota goes on too, but only after the server asked the CEO about it (it
        # stopped on a quota again after its automatic resumes: kota_devam.soruldu on the server record)
        QR = K.QUOTA_RESUME
        asked = str(((records.load(durum_dir, note.name) or {}).get(records.QUOTA_RESUME) or {}).get(QR.ASKED) or "")
        on_quota = note.meta.get(K.STATUS) == S.RUNNING and bool(asked)
        if note.meta.get(K.STATUS) != S.STUCK and not on_quota:
            raise Refused(f"{note.name} is '{note.meta.get(K.STATUS)}'; only a '{S.STUCK}' job can go on")
        job = records.trusted(durum_dir, note, log)  # limits, spending, session and folder of the server record
        # an escalated job goes on as its replacement (record, or the note: refusing more is always safe)
        moved = records.server_value(durum_dir, job.name, K.ESCALATED_TO) or note.meta.get(K.ESCALATED_TO) or ""
        if moved:
            raise Refused(f"iş bir üst katmana taşındı: [[{jobs.stem(moved)}]]; {names.COMMANDS.RESUME} "
                          f"{jobs.stem(moved)} üzerinden")
        _check_kept(durum_dir, job)
        session = job.meta.get(K.SESSION) or ""
        if not SESSION_NAME.fullmatch(session) or not os.path.isabs(job.meta.get(K.WORKDIR) or ""):
            raise Refused(f"{job.name} has no session to continue; add a new job instead")
        spend, calls = budget.limits(cfg, job)
        try:
            spent = float(job.meta.get(K.SPENT_USD) or 0)
            used = int(job.meta.get(K.CALLS) or 0)
        except ValueError:
            spent, used = 0.0, 0
        if spend is not None and spent > spend:
            raise Refused(f"the job is still over its budget (${budget.usd(spent)} / ${budget.usd(spend)}); raise it "
                          f"first with "
                          f"`{names.CMD_FILE} {names.COMMANDS.BUDGET} {jobs.stem(job.name)} <usd>`")
        if calls is not None and used > calls:
            raise Refused(f"the job is still over its call limit ({used} / {calls}); raise it first with "
                          f"`{names.CMD_FILE} {names.COMMANDS.BUDGET} {jobs.stem(job.name)} {names.FLAGS.CALLS} N`")
        # the WIP limits, like a start: a resumed session works in its folder again (a running job already holds its
        # place)
        if not on_quota:
            try:
                dispatcher.start_gate(cfg, durum_dir, worktree=not dispatcher.in_project_folder(cfg, durum_dir, job),
                                      resume=True)(job)
            except dispatcher.LimitReached as e:
                raise Refused(str(e)) from None
        # outbox first (like cevapla): a failure after it leaves a message for a stuck job, which is never delivered
        msg_id = f"devam-{jobs.stem(job.name)}-{time.time_ns():019d}"
        write_json_atomic(os.path.join(durum_dir, names.STATE_DIRS.OUTBOX), f"{time.time_ns():019d}-{msg_id}.json",
                          {"id": msg_id, "oturum": session, "metin": f"{DEVAM_HEAD} {jobs.stem(job.name)}\n{text}",
                           "is": job.name, "zaman": _stamp(now)})
        # the job's scorecard row is written again (replaced in place) at its next final status
        try:
            rounds = int(note.meta.get(K.RESUME_COUNT) or 0) + 1
        except ValueError:
            rounds = 1
        try:
            if on_quota:
                # a usage limit says nothing about the work: no devam round, no correction (kota_devam.elle counts it)
                job = jobs.update(vault, job.name, expect=(S.RUNNING,), fields={})
                rec = (records.load(durum_dir, job.name) or {}).get(records.QUOTA_RESUME) or {}
                records.update(durum_dir, job.name,
                               {records.QUOTA_RESUME: {**rec, QR.ASKED: "", QR.MANUAL: int(rec.get(QR.MANUAL) or 0) + 1}},
                               create=False)
            else:
                job = jobs.update(vault, job.name, status=S.RUNNING, expect=(S.STUCK,),
                                  fields={K.FINISHED: "", K.SCORECARD: "", K.RESUME_COUNT: rounds})
                if asked:  # an open quota ask never outlives a devam of another kind
                    rec = (records.load(durum_dir, job.name) or {}).get(records.QUOTA_RESUME) or {}
                    records.update(durum_dir, job.name, {records.QUOTA_RESUME: {**rec, QR.ASKED: ""}}, create=False)
        except jobs.JobError as e:
            raise Refused(str(e)) from e
        # phase 5: a devam round is a correction event (OFIS/Karne/Duzeltmeler-<proje>.md); never blocks the devam
        try:
            if on_quota:
                raise _NoCorrection
            karne.record_correction(vault, job.meta.get(K.PROJECT, ""), job.name, names.CORRECTION.RESUME, text, msg_id,
                                    now, cfg=cfg)
        except _NoCorrection:
            pass
        except (OSError, ValueError, jobs.JobError) as e:
            if log:
                log(f"correction event of {job.name} not written: {e}")
    _remove_input(source_file)
    job_history.record(durum_dir, job.name, "resumed")
    return {O.JOB: job.name, O.STATUS: S.RUNNING, O.SESSION: session, "giden": msg_id}


def cmd_deneme_isaretle(cfg, args, durum_dir):
    """One-time, idempotent: marks finished jobs as office self-tests (owner decision 2026-11-12, B3 audit: every job so far
    was a probe of the office itself). Per job: the server record gets `deneme: evet` (a job without a record gets one
    from its note first, so the trusted overlay never empties its values), the note shows it, its Karne row's Deneme
    cell becomes evet (karne.mark_trial); then Ozet.md is written again. Only jobs in Bitenler: a new job takes
    --deneme at ekle. Everything is checked before anything is written."""
    vault = os.path.expanduser(cfg[C_.VAULT_FOLDER])
    done = []
    with jobs.locked(vault):
        found = []
        for name in args.isler:
            job = _job(cfg, name)
            if job.meta.get(K.STATUS) not in jobs.FINAL_STATUSES:
                raise Refused(f"{job.name} is '{job.meta.get(K.STATUS)}'; only a finished job can be marked (a new job "
                              f"takes {names.FLAGS.SELFTEST} at {names.COMMANDS.ADD})")
            pilot = records.server_value(durum_dir, job.name, K.PILOT)
            if pilot:  # its pilot would be measured without it (review 2026-11-12)
                raise Refused(f"{job.name} is a job of the model pilot {pilot}; a pilot job is never marked as a "
                              "self-test (its pilot is measured from it)")
            pilot = records.server_value(durum_dir, job.name, K.ADVISOR_PILOT)
            if pilot:
                raise Refused(f"{job.name} is a job of the advisor pilot {pilot}; a pilot job is never marked as a "
                              "self-test (its pilot is measured from it)")
            found.append(job)
        for job in found:
            rec = records.load(durum_dir, job.name)
            if rec is None:
                records.update(durum_dir, job.name, {**records.from_note(job), K.SELFTEST: YES})
                kayit = "nottan"
            elif rec.get(K.SELFTEST) == YES:
                kayit = "zaten"
            else:
                records.update(durum_dir, job.name, {K.SELFTEST: YES})
                kayit = "vardi"
            if job.meta.get(K.SELFTEST) != YES:
                jobs.update(vault, job.name, fields={K.SELFTEST: YES})
            done.append({O.JOB: job.name, "kayit": kayit, "karne": karne.mark_trial(vault, job.name)})
        if any(d["karne"] == "isaretlendi" for d in done):
            karne.regenerate_summary(vault, cfg)
    return {"isaretlenen": done}


def cmd_durum(cfg, durum_dir=None):
    vault = os.path.expanduser(cfg[C_.VAULT_FOLDER])
    rows = []
    order = {jobs.QUEUED: 0, jobs.ACTIVE: 1}
    open_jobs = [j for j in jobs.list_jobs(vault, (jobs.QUEUED, jobs.ACTIVE))]
    open_jobs.sort(key=lambda j: (order[j.folder], j.meta.get(K.CREATED) or j.meta.get(K.STARTED) or "", j.name))
    done = sorted(jobs.list_jobs(vault, (jobs.DONE,)), key=lambda j: (j.meta.get(K.FINISHED) or "", j.name),
                  reverse=True)[:5]
    for j in open_jobs + done:
        m = j.meta
        waiting = dispatcher.waiting_text(durum_dir, j, cfg) if m.get(K.STATUS) == S.QUEUED else ""
        rows.append((m.get(K.STATUS, ""), jobs.stem(j.name), m.get(K.PROJECT, ""),
                     "/".join(x for x in (m.get(K.TIER, ""), m.get(K.MODEL, "")) if x),
                     (m.get(K.TITLE) or "")[:60], waiting))
    english = dil.kod(cfg) == "en"  # the table head follows the office language (office.json `language`)
    header = ("STATUS", "JOB", "PROJECT", "TIER/MODEL", "TITLE", "WAITING") if english else \
        ("DURUM", "İŞ", "PROJE", "KATMAN/MODEL", "BAŞLIK", "BEKLEME")
    widths = [max(len(r[i]) for r in rows + [header]) for i in range(len(header))]
    lines = ["  ".join(c.ljust(w) for c, w in zip(r, widths)).rstrip() for r in [header] + rows]
    if not rows:
        lines.append("(no jobs)" if english else "(iş yok)")
    return "\n".join(lines) + "\n"


def build_parser():
    """The parser of ofis.py / office.py. Every command, sub-action, positional choice and flag is registered in every
    spelling bin/names.py knows (the write form first, the others as aliases, hidden from the help and from the choices
    an error lists: _HelpFormatter, _HIDDEN); dests stay the Turkish names so the
    command code reads the same attributes in every write mode. args.command and the sub-actions hold the spelling the
    user typed: main() turns them into the write form (names.canon_command)."""
    C, F = names.COMMANDS, names.FLAGS
    entries = C.entries()
    drafts = _drafts()
    cmd_file = names.CMD_FILE

    def command(parent, entry, **kw):
        first, *rest = _spellings(entry)
        _HIDDEN.update(rest)
        sub = parent.add_parser(first, aliases=rest, **kw)
        if parent._choices_actions:  # the help line of the command: its write form, without the aliases
            parent._choices_actions[-1].metavar = first
        if parent not in subparsers:
            subparsers.append(parent)
        return sub

    def flag(parser, entry, skip=(), **kw):
        kw.setdefault("dest", _dest(entry))
        if "help" not in kw:
            kw["help"] = flag_help.get(id(entry))
        spellings = [x for x in _spellings(entry) if x not in skip]
        if kw.get("action") not in ("store_true", "store_false", "count"):  # the help shows the write form, not the dest
            kw.setdefault("metavar", spellings[0].lstrip("-").upper().replace("-", "_"))
        return parser.add_argument(*spellings, **kw)

    def choices(parent_entry, *attrs):
        for a in attrs:
            _HIDDEN.update(_spellings(parent_entry.sub[a])[1:])
        return [x for a in attrs for x in _spellings(parent_entry.sub[a])]

    def shown(parent_entry, *attrs):
        """The metavar of a positional choice: only the write forms."""
        return "{" + ",".join(_spellings(parent_entry.sub[a])[0] for a in attrs) + "}"

    def brief_flags(parser, files_help):
        flag(parser, F.entries()["PROJECT"])
        flag(parser, F.entries()["TITLE"])
        flag(parser, F.entries()["GOAL"], skip=("--gorev",))
        flag(parser, F.entries()["WHY"])
        flag(parser, F.entries()["CONSTRAINTS"])
        flag(parser, F.entries()["OUT_OF_SCOPE"])
        flag(parser, F.entries()["CONTEXT"], help="where the relevant code lives (free text; only when known)")
        flag(parser, F.entries()["FILES"], help=files_help)
        flag(parser, F.entries()["CHECK"])

    fe = F.entries()
    subparsers = []
    flag_help = {id(fe[attr]): text for attr, text in (
        ("PROJECT", "the project's name (office.json projects)"),
        ("TITLE", "the job's title (at most 80 characters)"),
        ("GOAL", "what is true when the job is done (required unless the brief file gives it)"),
        ("WHY", "why the work is needed"),
        ("CONSTRAINTS", "what the work must keep or respect"),
        ("OUT_OF_SCOPE", "what the work must not do"),
        ("CHECK", "a shell command the server runs on done; only exit 0 proves the job done"),
        ("TIER", f"the job's tier: {', '.join(t for t in names.TIER if t != names.TIER.APPROVAL)} "
                 "(default: office.json's)"),
        ("MODEL", "the model, overriding the tier's (only when the job really needs it)"),
        ("EFFORT", "the thinking effort, overriding the tier's (e.g. low, medium, high)"),
        ("BUDGET", "the usage cap in USD (API equivalent; default: the tier's)"),
        ("DEPENDS_ON", "jobs that must be done first, comma-separated"),
        ("GROUP", "a group name: one report when every job of the group is final"),
        ("CALLS", "the job's model-call limit (default: the tier's)"),
        ("WORKTREE", "start the job in its own git worktree"),
        ("PERMISSION_MODE", "the Claude permission mode of the session"),
        ("SESSION", "your session's name (the office gave it in your contract)"),
        ("KIND", f"the report's kind: {', '.join(names.REPORT_KINDS)}"),
        ("RESULT", "the result line written to the job note"),
        ("NAME", "the schedule's short name (lowercase letters, digits, dashes; never reused)"),
        ("TIME", "the local time of each run, HH:MM"),
        ("DAYS", f"the weekdays, comma-separated: {','.join(names.DAYS)} (default: every day)"),
        ("URL", "the http(s) link to read"),
    )}
    p = _Parser(prog=cmd_file, description="Job commands of the office.")
    sub = p.add_subparsers(dest="command", required=True, parser_class=_Parser)
    e = command(sub, entries["ADD"], help="add a queued job")
    flag(e, fe["BRIEF_FILE"], help=f"JSON brief in {drafts} (deleted on success)")
    brief_flags(e, "files the job is expected to touch, comma-separated (only when known)")
    e.add_argument("--gorev", dest="gorev", help=argparse.SUPPRESS)  # an old alias of the goal flag
    flag(e, fe["TIER"])
    flag(e, fe["MODEL"])
    flag(e, fe["EFFORT"])
    flag(e, fe["BUDGET"])
    flag(e, fe["CALLS"], help="the job's model-call limit (default: the tier's)")
    flag(e, fe["DEPENDS_ON"])
    flag(e, fe["GROUP"])
    flag(e, fe["HOLD"], action="store_true", help=f"queued but held until `{cmd_file} {C.RELEASE}`")
    flag(e, fe["SELFTEST"], action="store_true", help="an office self-test: left out of the quality numbers")
    flag(e, fe["SPECIALTY"], help=f"the job's specialisation ({names.REPO_DIRS.ROLES}/*.json); default: the routing decides")
    flag(e, fe["API_CREDIT"], action="store_true",
         help=f"the job's Claude session is paid from the API credit ({names.CONFIG_FILE} {names.CONFIG.API_CREDIT}), not the "
              "subscription")
    flag(e, fe["EXTERNAL_CODER"], action="store_true", default=None,
         help=f"the external coder (Codex, or a model through OpenCode, {names.CONFIG_FILE} {names.CONFIG.EXTERNAL_CODER}) does the job; "
              "only in the projects the owner chose. Without it the owner's first choice does the job; "
              f'"{names.BRIEF_KEYS.EXTERNAL_CODER}": false in the brief file keeps it on Claude')
    b = command(sub, entries["START"], help="start a queued job")
    b.add_argument("is_", metavar="job")
    flag(b, fe["WORKTREE"], action="store_true")
    flag(b, fe["PERMISSION_MODE"], choices=launch.PERMISSION_MODES)
    r = command(sub, entries["REPORT"], help="report to the office (project sessions)")
    flag(r, fe["SESSION"], required=True)
    flag(r, fe["KIND"], required=True)
    r.add_argument("metin", nargs="?", help='the text, or "-" to read it from stdin')
    flag(r, fe["FILE"], help=f"text file in {drafts} (deleted on success)")
    c = command(sub, entries["ANSWER"], help="record the owner's answer and send it to the asking session")
    c.add_argument("karar", metavar="note")
    c.add_argument("cevap", nargs="?", metavar="answer")
    flag(c, fe["FILE"], help=f"answer file in {drafts} (deleted on success)")
    f = command(sub, entries["FINISH"], help="finish a started job")
    f.add_argument("is_", metavar="job")
    flag(f, fe["RESULT"])
    i = command(sub, entries["CANCEL"], help="cancel a queued or started job")
    i.add_argument("is_", metavar="job")
    u = command(sub, entries["BUDGET"], help="change a job's budget (USD) and/or call limit")
    u.add_argument("is_", metavar="job")
    u.add_argument("usd", nargs="?")
    flag(u, fe["CALLS"])
    d = command(sub, entries["RESUME"], help="let a stuck job go on in its session")
    d.add_argument("is_", metavar="job")
    d.add_argument("metin", nargs="?", help="what the session is told (default: go on)")
    flag(d, fe["FILE"], help=f"text file in {drafts} (deleted on success)")
    sv = command(sub, entries["RELEASE"], help=f"release a held queued job ({F.HOLD})")
    sv.add_argument("is_", metavar="job")
    bg = command(sub, entries["DEPENDS"], help="drop a dependency of a queued job")
    bg.add_argument("is_", metavar="job")
    flag(bg, fe["REMOVE"], required=True, help="the dependency to drop")
    a = command(sub, entries["WORKFLOW"], help=f"start a workflow from a template ({names.REPO_DIRS.WORKFLOWS}/<template>.json)")
    a.add_argument("sablon", metavar="template")
    flag(a, fe["BRIEF_FILE"], help=f"JSON brief in {drafts} (deleted on success)")
    brief_flags(a, "files the work is expected to touch, comma-separated (only when known)")
    flag(a, fe["BUDGET"], help="the whole workflow's budget in USD (split over its steps)")
    flag(a, fe["SELFTEST"], action="store_true", help="an office self-test: left out of the quality numbers")
    flag(a, fe["SPECIALTY"], help=f"the {names.TIER.CODE} step's specialisation ({names.REPO_DIRS.ROLES}/*.json); default: the routing decides")
    flag(a, fe["API_CREDIT"], action="store_true",
         help=f"every step's Claude session is paid from the API credit ({names.CONFIG_FILE} {names.CONFIG.API_CREDIT})")
    flag(a, fe["EXTERNAL_CODER"], action="store_true", default=None,
         help=f"the external coder (Codex, or a model through OpenCode) does the {names.TIER.CODE} step; only in the projects the "
              "owner chose (without it: the owner's first choice)")
    wd = entries["WORKFLOW_DECISION"]
    ak = command(sub, wd, help="the owner's decision on a stopped workflow")
    ak.add_argument("grup", metavar="group")
    ak.add_argument("karar", metavar=shown(wd, "RESUME", "CANCEL"), choices=choices(wd, "RESUME", "CANCEL"))
    se = entries["SCHEDULE"]
    z = command(sub, se, help="scheduled jobs (bin/zamanla.py)")
    zs = z.add_subparsers(dest="zamanla_komut", required=True, parser_class=_Parser)
    ze = command(zs, se.sub["ADD"], help="add a schedule (the server adds a job at each due time)")
    flag(ze, fe["BRIEF_FILE"], help=f"JSON brief in {drafts} (deleted on success)")
    flag(ze, fe["NAME"])
    brief_flags(ze, "files each run is expected to touch, comma-separated (only when known)")
    for attr in ("TIER", "MODEL", "EFFORT", "BUDGET", "TIME", "DAYS"):
        flag(ze, fe[attr])
    flag(ze, fe["SELFTEST"], action="store_true", help="every run is an office self-test")
    flag(ze, fe["API_CREDIT"], action="store_true",
         help=f"every run's Claude session is paid from the API credit ({names.CONFIG_FILE} {names.CONFIG.API_CREDIT})")
    flag(ze, fe["SPECIALTY"], help=f"every run's specialisation ({names.REPO_DIRS.ROLES}/*.json); default: routed at each add")
    command(zs, se.sub["LIST"], help="table of the schedules")
    for attr, text in (("PAUSE", "pause a schedule"), ("RESUME", "resume a paused schedule"),
                       ("REMOVE", "mark a schedule removed (its history stays)")):
        command(zs, se.sub[attr], help=text).add_argument("ad", metavar="name")
    du = command(sub, entries["ANNOUNCE"],
                 help="the owner's announcement to every office session (CEO, on the owner's explicit word)")
    du.add_argument("metin", nargs="?")
    flag(du, fe["FILE"], help=f"text file in {drafts} (deleted on success)")
    D = names.DURATION
    flag(du, fe["UNTIL"], default=D.NOW, help=f"{D.NOW} (default), {D.TODAY}, {D.WEEK} or a date YYYY-MM-DD")
    ya = command(sub, entries["CAPTURE"], help="the owner's captured link -> one Ar-Ge research job (the CEO runs it "
                 "when the owner writes 'capture: <url>' or 'yakala: <url>' in the chat)")
    flag(ya, fe["URL"], required=True)
    flag(ya, fe["NOTE"], dest="not_", help="the owner's one-line note (data)")
    flag(ya, fe["NOTE_FILE"], help=f"the note as a text file in {drafts} (deleted on success)")
    command(sub, entries["MODELS"], help="effective model mapping per project, running pilots, open model cards")
    command(sub, entries["PROMPT_AUDIT"], help="the prompt audit of the office's and projects' instructions now -> "
            "one Ar-Ge job (CEO, on the owner's word)")
    command(sub, entries["MEMORY_HEALTH"], help=f"read-only: the memory health check of the {names.VAULT_FOLDER} notes, printed now")
    dn = command(sub, entries["MARK_SELFTEST"], help="one-time: mark finished jobs as office self-tests (idempotent)")
    dn.add_argument("isler", nargs="+", metavar="job")
    B = names.BRIEF_KEYS
    so = command(sub, entries["ASK"], help=f"the CEO's own question to the owner -> one pending {names.VAULT_DIRS.DECISIONS} card "
                 f"({names.FM_KEYS.KIND}: {CEO_QUESTION})")
    flag(so, fe["FILE"], required=True,
         help=f"JSON {{{B.TITLE}, {B.QUESTION}, {B.OPTIONS}, {B.PROJECT}, {B.RELATED}}} in {drafts} "
              "(deleted on success)")
    status = command(sub, entries["STATUS"], help="job table or JSON history of one job and its workflow")
    status.add_argument("history_job", metavar="job", nargs="?", help="job note name with or without .md")
    command(sub, entries["CEO_RENEW"], help="the next delivery to the CEO starts a fresh CEO session with the handoff "
            "note (after CLAUDE.md or the message protocol changed); writes only the flag "
            f"{names.STATE_DIRS.ROOT}/{CEO_YENILE}")
    sto = entries["STUDIO"]
    st = command(sub, sto, help=f"the Video Studio (bin/studyo.py): {C.STUDIO.REQUEST} = one video request (CEO), "
                 f"{C.STUDIO.STATUS} = read-only list")
    sts = st.add_subparsers(dest="studyo_komut", required=True, parser_class=_Parser)
    si = command(sts, sto.sub["REQUEST"], help="a video request -> the server writes the script and opens the card")
    flag(si, fe["FILE"], required=True,
         help=f"JSON {{{B.PROJECT}, {B.KIND}, {B.TOPIC}, {B.FORMAT}, {B.NOTE}, {B.SELFTEST}}} in {drafts} "
              "(deleted on success)")
    command(sts, sto.sub["STATUS"], help="read-only: the requests and this month's real spending")
    sti = command(sts, sto.sub["CANCEL"],
                  help="close an open request and stop its running engine (only on the owner's word)")
    sti.add_argument("kimlik", metavar="id", help=f"the request id ({C.STUDIO} {C.STUDIO.STATUS})")
    pe = entries["PARALLEL"]
    pa = command(sub, pe, help=f"parallel parts in worktrees (bin/paralel.py): {C.PARALLEL.REQUEST} = a request (CEO), "
                 f"{C.PARALLEL.STATUS} = read-only list, {C.PARALLEL.DECIDE} / {C.PARALLEL.CLEAN} = the owner's word")
    pas = pa.add_subparsers(dest="paralel_komut", required=True, parser_class=_Parser)
    pai = command(pas, pe.sub["REQUEST"], help=f"a parallel job -> one {names.TIER.PLANNING} job splits it; the owner approves the "
                  "split")
    flag(pai, fe["FILE"], required=True,
         help=f"JSON {{{B.PROJECT}, {B.TITLE}, {B.GOAL}, {B.CHECK}, {B.WHY}, {B.CONSTRAINTS}, {B.OUT_OF_SCOPE}, "
              f"{B.CONTEXT}, {B.BUDGET}, {B.EXTERNAL_CODER}, {B.SELFTEST}}} in {drafts} (deleted on success)")
    command(pas, pe.sub["STATUS"], help="read-only: the parallel jobs and their parts")
    decide = pe.sub["DECIDE"]
    pak = command(pas, decide, help="the owner's decision on a stopped parallel job")
    pak.add_argument("grup", metavar="group")
    pak.add_argument("eylem", metavar=shown(decide, "MERGE", "RETRY", "CANCEL"),
                     choices=choices(decide, "MERGE", "RETRY", "CANCEL"))
    pat = command(pas, pe.sub["CLEAN"], help="remove a closed parallel job's worktrees (branches stay)")
    pat.add_argument("grup", metavar="group")
    ap = entries["ADVISOR_PILOT"]
    dp = command(sub, ap, help=f"the advisor pilot: {C.ADVISOR_PILOT.PROPOSE} = its one proposal card (on the owner's "
                 f"word); {C.ADVISOR_PILOT.STATUS} = read-only state")
    dp.add_argument("eylem", metavar=shown(ap, "PROPOSE", "STATUS"), choices=choices(ap, "PROPOSE", "STATUS"))
    for action in subparsers:  # the {add,start,…} list in usage lines: the write forms only
        action.metavar = "{" + ",".join(a.metavar for a in action._choices_actions) + "}"
    return p


def _canon_args(args):
    """The parsed arguments in the write form: the command path (any spelling -> names.canon_command), and the values
    of tier, specialty, days and duration. Free text and names of jobs, notes and groups are never changed."""
    path = [args.command]
    for key in ("zamanla_komut", "studyo_komut", "paralel_komut"):
        if getattr(args, key, None) is not None:
            path.append(getattr(args, key))
            break
    canon = names.canon_command(*path)
    args.command = canon[0]
    if len(path) > 1:
        setattr(args, key, canon[1])
    if args.command == names.COMMANDS.WORKFLOW_DECISION:
        args.karar = names.canon_command(args.command, args.karar)[1]
    elif args.command == names.COMMANDS.ADVISOR_PILOT:
        args.eylem = names.canon_command(args.command, args.eylem)[1]
    elif args.command == names.COMMANDS.PARALLEL and args.paralel_komut == names.COMMANDS.PARALLEL.DECIDE:
        args.eylem = names.canon_command(args.command, args.paralel_komut, args.eylem)[2]
    for key, area in (("katman", "tier"), ("uzmanlik", "specialty"), ("sure", "duration")):
        if isinstance(getattr(args, key, None), str):
            setattr(args, key, names.canon(area, getattr(args, key)))
    if isinstance(getattr(args, "gunler", None), str):
        args.gunler = ",".join(names.canon("days", d.strip()) for d in args.gunler.split(","))
    return args


def main(argv, cfg=None, durum_dir=DURUM_DIR, claude_bin=None, now=None, suffix=None, stdin=None, out=None,
         err=None, cwd=None, config_path=None):
    """config_path: the ofis.json that `cevapla` may change (phase 8 mapping change); launch.config_path() when the
    config is loaded here, else only what the caller passes (a test's cfg never writes the real file).
    bin/office.py runs this same function; every spelling of every command and flag is taken (build_parser)."""
    out, err, stdin = out or sys.stdout, err or sys.stderr, stdin or sys.stdin
    clock = now or datetime.now
    cwd = cwd or os.getcwd()
    C = names.COMMANDS

    def log(text):
        err.write(f"{names.OFFICE_PROJECT}: {text}\n")
    try:
        args = _canon_args(build_parser().parse_args(argv[1:]))
        command = args.command
        if command == C.REPORT:  # no config, no vault: only the inbox file
            result = cmd_bildir(args, durum_dir, clock(), stdin, cwd)
        elif command == C.CEO_RENEW:  # no config, no vault: only the flag file the server's CEO channel reads
            result = cmd_ceo_yenile(durum_dir, clock())
        else:
            if cfg is None:
                cfg = launch.load()
                config_path = config_path or launch.config_path()
            if command == C.ADD:
                brief_file = apply_brief_file(args, durum_dir, cwd) if args.brief_dosya else None
                _canon_args(args)  # the brief file's tier / specialty in any spelling
                if args.butce is not None:
                    try:
                        if not math.isfinite(float(args.butce)):
                            raise ValueError
                    except ValueError:
                        raise Refused(f"invalid budget: {args.butce!r}") from None
                result = cmd_ekle(cfg, args, clock(), durum_dir)
                _remove_input(brief_file)
            elif command == C.START:
                result = cmd_baslat(cfg, args, clock(), claude_bin, suffix, durum_dir)
            elif command == C.ANSWER:
                result = cmd_cevapla(cfg, args, durum_dir, clock(), cwd, config_path)
            elif command == C.FINISH:
                result = cmd_bitir(cfg, args, clock(), durum_dir, claude_bin)
            elif command == C.CANCEL:
                result = cmd_iptal(cfg, args, clock(), durum_dir, claude_bin)
            elif command == C.BUDGET:
                result = cmd_butce(cfg, args, durum_dir, log)
            elif command == C.RESUME:
                result = cmd_devam(cfg, args, durum_dir, clock(), cwd, log)
            elif command == C.RELEASE:
                result = cmd_serbest(cfg, args, durum_dir)
            elif command == C.DEPENDS:
                result = cmd_bagimli(cfg, args, durum_dir)
            elif command == C.WORKFLOW:
                brief_file = apply_brief_file(args, durum_dir, cwd, AKIS_FILE_FIELDS) if args.brief_dosya else None
                _canon_args(args)
                result = cmd_akis(cfg, args, clock(), durum_dir)
                _remove_input(brief_file)
            elif command == C.WORKFLOW_DECISION:
                result = cmd_akis_karar(cfg, args, clock(), durum_dir)
            elif command == C.SCHEDULE:
                brief_file = None
                if args.zamanla_komut == C.SCHEDULE.ADD and args.brief_dosya:
                    brief_file = apply_brief_file(args, durum_dir, cwd, ZAMANLA_FILE_FIELDS)
                    _canon_args(args)
                result = cmd_zamanla(cfg, args, clock(), durum_dir)
                _remove_input(brief_file)
                if isinstance(result, str):
                    out.write(result)
                    return 0
            elif command == C.ANNOUNCE:
                text, source_file = _text_arg(args.metin, args.dosya, durum_dir, cwd, what="text")
                try:
                    result = duyuru.create(cfg, durum_dir, text, args.sure, clock(), kaynak="ceo", log=log)
                except duyuru.Refused as e:
                    raise Refused(str(e)) from None
                _remove_input(source_file)
            elif command == C.CAPTURE:
                note, source_file = (None, None) if args.not_ is None and args.not_dosya is None else \
                    _text_arg(args.not_, args.not_dosya, durum_dir, cwd, what="note")
                result = cmd_yakala(cfg, args.url, note, durum_dir, clock(), log)
                _remove_input(source_file)
            elif command == C.PROMPT_AUDIT:
                result = cmd_talimat_denetimi(cfg, durum_dir, clock(), log)
            elif command == C.MODELS:
                out.write(model_secimi.table(cfg, durum_dir))
                return 0
            elif command == C.MEMORY_HEALTH:  # read-only: prints the report, writes nothing
                import hafiza_saglik
                out.write(hafiza_saglik.rapor_metni(cfg))
                return 0
            elif command == C.STUDIO:
                if args.studyo_komut == C.STUDIO.STATUS:
                    out.write(studyo.durum_metni(cfg, durum_dir))
                    return 0
                if args.studyo_komut == C.STUDIO.CANCEL:
                    try:
                        with jobs.locked(os.path.expanduser(cfg[C_.VAULT_FOLDER])):  # the same order as cevapla
                            result = studyo.iptal(cfg, durum_dir, args.kimlik, clock(), log=log)
                    except studyo.Refused as e:
                        raise Refused(str(e)) from None
                else:
                    result = cmd_studyo(cfg, args, durum_dir, clock(), cwd, log)
            elif command == C.PARALLEL:
                result = cmd_paralel(cfg, args, durum_dir, clock(), cwd)
                if isinstance(result, str):
                    out.write(result)
                    return 0
            elif command == C.ASK:
                result = cmd_sor(cfg, args, durum_dir, clock(), cwd)
            elif command == C.MARK_SELFTEST:
                result = cmd_deneme_isaretle(cfg, args, durum_dir)
            elif command == C.ADVISOR_PILOT:
                if args.eylem == C.ADVISOR_PILOT.STATUS:
                    out.write(danisman.table(cfg, durum_dir))
                    return 0
                try:
                    result = danisman.propose(cfg, durum_dir, clock())
                except danisman.Refused as e:
                    raise Refused(str(e)) from None
            elif command == C.STATUS and args.history_job:
                result = job_history.timeline(durum_dir, args.history_job)
            else:
                out.write(cmd_durum(cfg, durum_dir))
                return 0
    except (Refused, launch.Refused) as e:
        err.write(f"REFUSED: {e}\n")
        return 1
    except (jobs.JobError, OSError) as e:
        err.write(f"REFUSED: {type(e).__name__}: {e}\n")
        return 1
    if isinstance(result, dict):
        for text in result.get(names.OUTPUT_KEYS.WARNINGS) or []:
            err.write(f"{names.PREFIXES.WARNING} {text}\n")
    out.write(json.dumps(result, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    import autostart
    autostart.local_programs()
    sys.exit(main(sys.argv))
