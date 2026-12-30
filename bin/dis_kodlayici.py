#!/usr/bin/env python3
"""The external coder (Dış kodlayıcı, owner decisions 2026-11-27): a job done by an OpenCode Go model instead of a
Claude session — first only as a pilot in the projects ofis.json allows, so the Karne can measure it.

    "dis_kodlayici": {"acik": true, "projeler": ["alistirma"], "model": "opencode-go/kimi-k3",
                      "katmanlar": ["kolay", "genel", "kod"], "zaman_asimi_s": 1800}

The owner's decisions: (1) only in the listed projects (the pilot: alistirma); going wider goes through the model card
path (proposal → pilot → the owner's yes), never a shortcut here; (2) when Go's limit is reached or opencode cannot
start (quota, auth, a missing binary or sandbox), the job does not wait: it starts as a normal Claude job, with a line
in its note; (3) the page and the notes call the worker "Dış kodlayıcı (<model>)".

Marking: `ofis.py ekle --dis-kodlayici` (brief file `dis_kodlayici: true`; `akis --dis-kodlayici` marks the workflow's
kod step; the plan step follows the owner's `tier_models`, bin/workers.py). izin_reddi() refuses (REFUSED) a project or tier the config does not allow, and everything while the
switch is off. The server record gets `dis_kodlayici` = the model (trusted; the note carries it for reading) and
`model_kaynagi: dis` (model selection never counts such a row as Claude evidence). The record keeps the Claude model
of the tier as `model`: a fallback starts with it.

How a run works (no Claude session, no `claude --bg`):
- launch.start_job records the session name, folder and base commit exactly as for a Claude job, then calls
  baslat_calisma(ilk=True): the request durum/dis_kodlayici/<stem>/<n>.istek.json (the prompt: OPENCODE_CONTRACT +
  the same project rules / role / lessons / announcements / files sections + the task) and a detached wrapper
  `python3 -I bin/dis_kodlayici.py calistir <durum> <job> <n>` in its own process group (it survives a server
  restart). The record gets dis_durum = calisiyor, dis_pid, dis_calisma = n.
- The wrapper runs, under `sandbox-exec -p <profile>`, `opencode serve` on its own loopback port (RUN_SCRIPT) and
  `opencode run --server … -m <model> --format json --title <session> [--archived | -s <opencode session>] "<prompt>"`
  in the job's folder with the permission config below, waits (its
  own timeout, `zaman_asimi_s`), parses the JSON events (parse_events: the opencode session id, the text of the last
  message, tokens per step, tool calls, the last error) and writes <n>.sonuc.json, then uygula().
- uygula() (idempotent; the post office repeats it after a crash, kurtar()): the record's sums (dis_token, dis_adim,
  dis_sure_s, recomputed from every result file) and dis_durum, then ONE inbox file in exactly the `ofis.py bildir`
  format (id, oturum = the job's session, tur, metin, cwd = the job's folder). The post office applies it like any
  report: the Kontrol, the notices, a question card, the karne — nothing is closed on the model's word that a Claude
  job's word would not close (a kod job only on its passing Kontrol). The model cannot run `ofis.py bildir` (the
  sandbox denies the office folder): its LAST message is the report, whose first line is `RAPOR: bitti | tikandi |
  soru` (report_of). Without that line the report counts as bitti only when the job has a trusted Kontrol (the
  Kontrol decides), else as tikandi.
- Messages to the job (a Kontrol failure, review findings, the owner's answer, `devam`) arrive through the outbox
  like for a Claude session: the post office starts a new run with `-s <opencode session>` and the message once the
  previous run is over (dis_durum bekliyor). Announcements are not delivered to a waiting run (the contract carries
  the unexpired ones at the start).
- When it cannot start (FALLBACK_ERRORS, no opencode, a run that ended without any event) dis_durum = geri_donus and no
  report: the post office stops the job and the owner is asked (2026-12-22: a Claude session leaves the sandbox and is
  another payer, yurutucu.handover). Only `office.py resume` starts it as a Claude session under the same session name
  (launch.devral) with the original task and a section on what the external coder left. A timeout or another error is a
  `tikandi` report.
- Cap: every run together takes at most job_timeout_s and job_tokens (_pay); at the cap the job stops, and the owner's
  resume gives it a new share. The office's limits in dollars and calls do not apply (no Claude usage).
- Stop: `ofis.py iptal` / `bitir` call durdur(): SIGTERM to the wrapper's process group (it kills opencode's group),
  then SIGKILL; yurutucu.stop also finds a wrapper whose record is damaged.

Security (Claude's deny rules and bin/guard.py do not cover opencode): see docs/developer/security.md "The external
coder's sandbox" — the macOS sandbox (sandbox_profili: reads only the job's folder, its own area and opencode's
program; writes only there, never GUARDED_IN_FOLDER / GUARDED_ANYWHERE / the project's korunan_yollar; no Unix socket
but DNS, no loopback but its own server's port, no keychain, clipboard, LaunchServices or Apple events), opencode's
own permissions, a clean environment with only its provider's key, every Kontrol in a pilot project sandboxed, and no
automatic escalation or takeover over its code. Its honest limits are written there.

Usage: no Claude usage; the record keeps the run's tokens, steps and seconds (dis_token, dis_adim, dis_sure_s). Go is
a real-money subscription: the page and the Karne show it apart from Claude usage ("Dış kodlayıcı kullanımı"), never
summed with it.
"""
import contextlib
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # run as `python3 -I` (no script folder on the path)

import ariza
import dil  # noqa: E402 — the office's language (office.json `language`): the contract's report language
import jobs  # noqa: E402
import names  # noqa: E402 — standard library only (bin/names.py)
import records  # noqa: E402
import yasaklar  # noqa: E402
import codex_runner  # noqa: E402 — what differs when the external coder is Codex
import workers  # noqa: E402 — the owner's memberships and first / second choice

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.abspath(__file__)
KEY = names.RECORD_KEYS.EXTERNAL_CODER  # the record's key (the model); the note carries it too
CONFIG_KEY = names.CONFIG.EXTERNAL_CODER  # the ofis.json block (write form); every spelling is read (_config)
K = names.RECORD_KEYS  # the record's keys (records.load gives them in the write form)
UNVAN = dil.N_("Dış kodlayıcı")  # the role's name (Turkish source; unvan(model, cfg) translates it)
FOLDER = names.STATE_DIRS.EXTERNAL_CODER  # durum/dis_kodlayici/<job stem>/; every spelling is read (folder)
# model_kaynagi of such a job (bin/model_secimi.py never counts it as Claude evidence)
MODEL_SOURCE = names.MODEL_SOURCE.EXTERNAL
# never inceleme; planlama only through its own entry in `tier_models`, and then its run writes nothing (salt_okunur)
ALLOWED_TIERS = (names.TIER.EASY, names.TIER.GENERAL, names.TIER.CODE)
DEFAULT_TIMEOUT = 1800
MIN_TIMEOUT, MAX_TIMEOUT = 60, 7200
# the whole job's cap, every run together, until the owner lets it go on (`office.py resume` gives it a new share)
JOB_TIMEOUTS = 3  # job_timeout_s when it is not set: this many runs of timeout_s
DEFAULT_JOB_TOKENS = 2_000_000  # the pilot's jobs took about 50,000
MODEL = names.CODER_MODEL
OPENCODE_ENV = "OFIS_OPENCODE_BIN"  # as bin/denetci.py (tests: never the real opencode); ofis.json opencode_bin wins
SANDBOX_ENV = "OFIS_SANDBOX_EXEC"  # tests point it at a fake; the real one is /usr/bin/sandbox-exec
SANDBOX_EXEC = "/usr/bin/sandbox-exec"
# record dis_durum (names.EXTERNAL_STATE; records.load gives every spelling as the write form)
CALISIYOR, BEKLIYOR = names.EXTERNAL_STATE.RUNNING, names.EXTERNAL_STATE.WAITING
GERI_DONUS, CLAUDE = names.EXTERNAL_STATE.FALLBACK, names.EXTERNAL_STATE.CLAUDE
SORULDU = names.EXTERNAL_STATE.HANDOVER_ASKED  # a takeover over its own code waits for the owner (`ofis.py devam`)
FALLBACK_ERRORS = {**dict.fromkeys(("provider.go-limit", "provider.quota", "provider.rate-limit", "provider.budget-limit",
                                    "provider.model-budget-limit", "provider.free-limit"), ariza.QUOTA),
                   "provider.auth": ariza.AUTH, "provider.no-route": ariza.MISSING, "baslatma": ariza.MISSING}
# The model's report line: its head is names.VERDICTS.REPORT_HEAD in any spelling (RAPOR | REPORT), its kind any
# spelling of names.REPORT_KINDS (bitti | done, …), read back with names.canon.
REPORT_HEADS = names.spellings(names.VERDICTS, names.VERDICTS.REPORT_HEAD)
REPORT_LINE = re.compile(r"^[ \t>*_`]*(?:" + "|".join(REPORT_HEADS) + r")[ \t*_`]*:[ \t*_`]*("
                         + "|".join(re.escape(s) for s in names.REPORT_KINDS.spellings()) + r")\b[ \t*_`.]*"
                         r"(?:[—–:\-][ \t]*(?P<rest>.*))?$", re.I | re.M)
STDOUT_MAX = 4 * 1024 * 1024  # bytes of opencode's JSON output read back (the newest part)
READ_CHUNK = 1024 * 1024  # bytes read at once while counting
TEXT_MAX = 7500  # a report is cut like `ofis.py bildir` (REPORT_KEEP)
SHORTENED = "\n(kısaltıldı)"
MESSAGE_ID = re.compile(r"[0-9]{19}-[0-9a-f]{8}")
LIMIT_REST_S = 3600
OPENCODE_SESSION = re.compile(r"ses_[A-Za-z0-9]{6,64}")
SESSION_ID = re.compile(f"(?:{OPENCODE_SESSION.pattern}|{codex_runner.THREAD.pattern})")  # of either program
STOP_WAIT_S = 5
TOKEN_CHECK_S = 5  # how often a run's tokens are counted
TASK_FILE = "gorev.json"

# opencode's permissions for a run (OPENCODE_CONFIG_CONTENT). Rules are applied in order, the last match wins (checked
# with `opencode debug agents` on v2.3.2); "*" first denies every tool not listed after it.
SHELL_DENY = (
    "git commit*", "git push*", "git reset*", "git checkout*", "git switch*", "git stash*", "git rebase*",
    "git merge*", "git cherry-pick*", "git revert*", "git clean*", "git restore*", "git rm*", "git worktree*",
    "git clone*", "git branch -d*", "git branch -D*", "git branch -m*", "git branch -M*", "git tag*", "git config*",
    "git remote*", "git am*", "git update-ref*", "git gc*", "git prune*", "git filter-branch*", "git init*",
    "git submodule*", "git fetch*", "git pull*",
    "rm *", "rmdir *", "unlink *", "*find * -delete*", "*rm -rf*", "*rm -fr*", "*rm -r *", "shred *", "srm *",
    "sudo*", "su *", "doas *", "chmod -R*", "chown*",
    *(f"*{s}*" for s in names.OFFICE.entry(names.CMD_FILE).spellings()),  # office.py and ofis.py
    "claude*", "opencode*", "codex*", "agy*", "sandbox-exec*",
    "curl*", "wget*", "ssh*", "scp*", "sftp*", "rsync*", "nc *", "ncat*", "telnet*", "ftp *",
    "launchctl*", "osascript*", "security *", "defaults write*", "crontab*", "open *",
    "brew*", "pip install*", "pip3 install*", "python3 -m pip*", "python -m pip*", "npm install*", "npm i *",
    "npx *", "yarn*", "pnpm*", "gem install*", "cargo install*",
    "*.local/share/opencode*", "*auth.json*", "*opencode.db*", "sqlite3*",
    "gh*", "*git push*", "*GIT_CONFIG*", "env *", "bash -c*", "sh -c*", "zsh -c*", "*/usr/bin/security*",
    "*xargs rm*", "exec *",
)


def permissions():
    """The permission object of a run (a dict whose key order is the rule order)."""
    shell = {"*": "allow", **{p: "deny" for p in SHELL_DENY}}
    read = {"*": "allow", "*.env": "deny", "*.env.*": "deny", "*.env.example": "allow"}
    perm = {"*": "deny", "read": read, "edit": "allow", "write": "allow", "patch": "allow", "glob": "allow",
            "grep": "allow", "list": "allow", "todowrite": "allow", "todoread": "allow", "shell": shell}
    for key in ("external_directory", "webfetch", "websearch", "subagent", "skill", "question", "browser",
                "doom_loop", "lsp"):
        perm[key] = "deny"
    return {"permission": perm, "share": "disabled", "autoupdate": False, "snapshot": False}


_CONTRACT_TEMPLATE = """This session was started by the office (Ofis) of {owner}, its owner, for project '{project}'. You are the office's external coder (Dış kodlayıcı); your session name is '{session}'.
- Work only in your current working folder (the office chose it). Do not read or write anything outside it: the
  office's own folder, the owner's notes and other projects are blocked for you, and trying is pointless. Never
  create a git worktree, clone or copy of the project, never switch branches.
- Never commit, push, delete files or folders, stash, reset, checkout or rebase: those are the owner's decisions
  (ask with <<REPORT_HEAD>>: <<QUESTION>>). Install nothing, use no network, run no office tool (<<CMD_FILE>>, claude, opencode).
- Never put secrets, tokens or passwords in your report.
- You cannot message anyone. Your LAST message is your report to the office, which the office server reads when
  your run ends. Its first line is exactly one of these three lines, then the report in Turkish:
    <<REPORT_HEAD>>: <<DONE>>     — the work is done: a single-paragraph summary (what was done, which files, test result,
                       what is left open).
    <<REPORT_HEAD>>: <<STUCK>>   — you are blocked: the reason, what is done and what is left.
    <<REPORT_HEAD>>: <<QUESTION>>      — a point needs the owner's decision (scope, architecture, deletion, a commit, an external
                       service): the question, its context, the options and your recommendation. Then stop.
  Keep the report under about 7000 characters. Where the task below says to report with `<<REPORT>>` (or `<<CMD_FILE>>
  <<REPORT>> <<KIND_FLAG>> ...`), it means this last message in this form.
- The office runs the job's Kontrol command in your folder after <<REPORT_HEAD>>: <<DONE>>. A later message may start with
  "<<CHECK_FAILED>>" (the Kontrol failed: fix the cause, then report <<REPORT_HEAD>>: <<DONE>> again),
  "<<REVIEW_FINDINGS>>" (an independent reviewer's findings: fix what is real, say in the report why a
  finding is not), "<<OWNER_ANSWER>>" or "<<MANAGER_ANSWER>> · ...]" (the answer to your question:
  continue) or "<<RESUME>>" (go on with the stopped job). Every such message ends with a new report in the
  same form.
- When something other than the task itself held you up (a blocked command, a wrong or missing instruction, a broken
  tool or test setup, missing information), add a short section "<<FRICTION>>" to your <<DONE>> or <<STUCK>> report: at
  most 3 bullet lines, each starting with "office:" or "project:" (whose problem it is), then what you tried, what
  happened and what would fix it. Leave it out when nothing did; the task's own difficulty does not belong there.
- Optionally end a <<DONE>> report with a short section "<<LESSONS>>": 1–5 bullet lines on what the next person doing
  similar work in this project should know (facts only)."""
_KOD_CONTRACT_TEMPLATE = """
- This is a code job. Your <<DONE>> report must also contain a short section "<<DECISIONS_ASSUMPTIONS>>": the
  defaults you chose, what you treated as out of scope, and how you read requirements that conflicted or were unclear
  ("yok" if there were none). Run the tests yourself before reporting.
- The same report must contain a short section "<<RUN_NOT_CHECKED>>", at most 6 bullet lines: what you ran and what came
  out; what you did not or could not check, and why; which part of the change is hardest to undo. Never write that
  something works when you did not see it."""
_PLAN_CONTRACT_TEMPLATE = """
- This is a planning job: read the project and report, change nothing. The folder is read-only for you; write a
  scratch file only in $TMPDIR. Your <<DONE>> report is the whole plan in the form the task asks for (not one
  paragraph), with nothing left out: nobody sees your other messages."""
# The <<…>> marks are the names a session must recognise or type (bin/names.py), filled in at import; {owner},
# {project} and {session} are format fields filled per run (gorev_metni).
def _contract_names():
    return {"REPORT": names.COMMANDS.REPORT, "CMD_FILE": names.CMD_FILE, "KIND_FLAG": names.FLAGS.KIND,
            "CHECK_FAILED": names.PREFIXES.CHECK_FAILED, "REVIEW_FINDINGS": names.PREFIXES.REVIEW_FINDINGS,
            "OWNER_ANSWER": names.PREFIXES.OWNER_ANSWER, "MANAGER_ANSWER": names.PREFIXES.MANAGER_ANSWER,
            "RESUME": names.PREFIXES.RESUME, "LESSONS": names.HEADINGS.LESSONS, "FRICTION": names.HEADINGS.FRICTION,
            "DECISIONS_ASSUMPTIONS": names.HEADINGS.DECISIONS_ASSUMPTIONS,
            "RUN_NOT_CHECKED": names.HEADINGS.RUN_NOT_CHECKED, "DONE": names.REPORT_KINDS.DONE,
            "STUCK": names.REPORT_KINDS.STUCK, "QUESTION": names.REPORT_KINDS.QUESTION,
            "REPORT_HEAD": names.VERDICTS.REPORT_HEAD}


def _named(template):
    """The template with its <<…>> marks replaced by the names of the current write mode."""
    for mark, value in _contract_names().items():
        template = template.replace(f"<<{mark}>>", value)
    return template


OPENCODE_CONTRACT = _named(_CONTRACT_TEMPLATE)
OPENCODE_KOD_CONTRACT = _named(_KOD_CONTRACT_TEMPLATE)
OPENCODE_PLAN_CONTRACT = _named(_PLAN_CONTRACT_TEMPLATE)  # the same in both languages
_HEAD = names.VERDICTS.REPORT_HEAD
RESUME_REMINDER = (f"\n\n(Bitince raporunu yine son mesajında ilk satırı `{_HEAD}: {names.REPORT_KINDS.DONE}`, "
                   f"`{_HEAD}: {names.REPORT_KINDS.STUCK}` ya da `{_HEAD}: {names.REPORT_KINDS.QUESTION}` olacak "
                   "biçimde ver.)")
# The English office (office.json language: en): the same contract with its Turkish words in English (built by
# replacement so the two never drift apart; each piece must be found) and the same reminder.
_EN_PIECES = (
    ("You are the office's external coder (Dış kodlayıcı);", "You are the office's external coder;"),
    ("then the report in Turkish:", "then the report in English:"),
    ("The office runs the job's Kontrol command in your folder", "The office runs the job's Check command in your folder"),
    ('(the Kontrol failed: fix the cause', '(the Check failed: fix the cause'),
)
_EN_KOD_PIECES = (('("yok" if there were none)', '("none" if there were none)'),)


def _english(text, pieces):
    for old, new in pieces:
        if old not in text:
            raise AssertionError(f"dis_kodlayici: the English contract lost its anchor {old[:40]!r}")
        text = text.replace(old, new)
    return text


OPENCODE_CONTRACT_EN = _english(OPENCODE_CONTRACT, _EN_PIECES)
OPENCODE_KOD_CONTRACT_EN = _english(OPENCODE_KOD_CONTRACT, _EN_KOD_PIECES)
RESUME_REMINDER_EN = (f"\n\n(When you are done, give your report again in your last message, its first line "
                      f"`{_HEAD}: {names.REPORT_KINDS.DONE}`, `{_HEAD}: {names.REPORT_KINDS.STUCK}` or "
                      f"`{_HEAD}: {names.REPORT_KINDS.QUESTION}`.)")


def resume_reminder(dil_kodu=None):
    """The reminder appended to a resume message, in the office's language (dil_kodu, else office.json)."""
    return RESUME_REMINDER_EN if dil.kod(dil_kodu) == "en" else RESUME_REMINDER


class Hata(ariza.Ariza):
    """The external coder cannot run (the message says why, in Turkish where the owner may read it)."""


# --- config ---

def _config(cfg, key):
    """The value of ofis.json's top-level `key` (a names.CONFIG write form) in any spelling; a block comes back with
    its keys and enum values in the write form (names.canon_config). None when it is missing."""
    if not isinstance(cfg, dict):
        return None
    for spelling in names.spellings(names.CONFIG, key):
        if spelling in cfg:
            value = cfg[spelling]
            return names.canon_config({key: value})[key] if isinstance(value, dict) else value
    return None


def ayarlar(cfg):
    """The validated `dis_kodlayici` block, or None while it is off or unusable: {model ("" with `role: none`), projeler,
    katmanlar (the tiers it may take now, also through `tier_models`), zaman_asimi_s, is_suresi_s, is_token}. The block
    and its keys and tiers are read in any spelling (names.CONFIG.EXTERNAL_CODER); the returned keys are this module's
    own."""
    c = names.CONFIG.EXTERNAL_CODER
    raw = _config(cfg, c)
    if not isinstance(raw, dict) or raw.get(c.ENABLED) is not True:
        return None
    model = raw.get(c.MODEL)
    own = workers.external(workers.tier_models(cfg))
    if workers.role(cfg) == workers.ONLY_TIERS or not isinstance(model, str) or not MODEL.fullmatch(model):
        model = ""
    if not model and not own:
        return None
    projects = raw.get(c.PROJECTS)
    projects = [p for p in projects if isinstance(p, str) and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", p)] \
        if isinstance(projects, list) else []
    tiers = raw.get(c.TIERS)
    tiers = [t for t in tiers if t in ALLOWED_TIERS] if isinstance(tiers, list) else list(ALLOWED_TIERS)
    timeout = raw.get(c.TIMEOUT_S)
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or not MIN_TIMEOUT <= timeout <= MAX_TIMEOUT:
        timeout = DEFAULT_TIMEOUT
    def cap(key, default, low):
        value = raw.get(key)
        ok = isinstance(value, (int, float)) and not isinstance(value, bool) and value >= low
        return int(value) if ok else int(default)
    return {"model": model, "projeler": projects, "katmanlar": [*(tiers if model else []), *(
                t for t in own if not model or t not in tiers)], "zaman_asimi_s": int(timeout),
            "is_suresi_s": max(cap(c.JOB_TIMEOUT_S, timeout * JOB_TIMEOUTS, 1), MIN_TIMEOUT),
            "is_token": cap(c.JOB_TOKENS, DEFAULT_JOB_TOKENS, 1)}


def pilot_projeleri(cfg):
    """The projects listed for the external coder, also while the switch is off (model-written code may still be in
    their folders): every Kontrol there runs in the sandbox."""
    raw = _config(cfg, names.CONFIG.EXTERNAL_CODER)
    items = raw.get(names.CONFIG.EXTERNAL_CODER.PROJECTS) if isinstance(raw, dict) else None
    return [p for p in items if isinstance(p, str)] if isinstance(items, list) else []


def uyelik_reddi(cfg, model, project):
    """Why this model may not work in this project now: no membership, or an isolated project and a provider whose host
    the office does not know (its one allowed host could not be checked)."""
    import launch
    coder = workers.coder_of(model)
    if workers.other(coder) and launch.isolated(cfg, project):
        return f"the project is isolated and {workers.name_of(coder)} cannot work in an isolated project"
    return "" if workers.member(cfg, coder) else \
        f"the owner has no {workers.name_of(coder)} membership (the Settings page)"


def katman_modeli(cfg, tier):
    """The model a new job of this tier gets from the external coder: the tier's own (`tier_models`), else the block's
    ("" when it has none)."""
    own = workers.external(workers.tier_models(cfg)).get(names.canon(names.TIER, tier))
    return own or (ayarlar(cfg) or {}).get("model") or ""


def izin_reddi(cfg, project, tier, model=None):
    """Why a job of this project and tier may not go to the external coder ("" when it may). model: the one a job was
    added with; else the one a new job would get."""
    import launch  # lazy: launch imports this module
    s = ayarlar(cfg)
    tier = names.canon(names.TIER, tier)
    if s is None:
        return f"the external coder ({names.CONFIG.EXTERNAL_CODER}) is off in {names.CONFIG_FILE}"
    chosen = model or katman_modeli(cfg, tier)
    reason = uyelik_reddi(cfg, chosen, project) if chosen else ""
    if reason:
        return reason
    coder = workers.coder_of(chosen) if chosen else ""
    # the block's own model is checked at the job's start, when its model is passed
    if coder and (model or tier in workers.external(workers.tier_models(cfg))) and not workers.reaches(cfg, project, coder):
        return f"the project is isolated and its model host is not {workers.HOSTS.get(coder)}, the one of " \
               f"{workers.name_of(coder)}"
    if project not in s["projeler"]:
        allowed = ", ".join(s["projeler"]) or "no project"
        return f"the external coder is allowed only in: {allowed} (the owner chooses the projects on the Settings page)"
    if tier not in s["katmanlar"]:
        return f"the external coder takes only these tiers: {', '.join(s['katmanlar']) or 'none'} (not {tier!r})"
    try:
        launch.resolve_project(cfg, project)
    except launch.Refused as e:
        return str(e)
    return ""


def ilk_secenek(cfg, project, tier):
    """True when the owner made the external coder the first choice for this kind of task and it may take this job:
    `office.py add` then gives it the job without being asked for it."""
    return once_dis(cfg, tier) and not izin_reddi(cfg, project, tier)


def once_dis(cfg, tier):
    """True when the external coder comes first for this tier: its own entry decides, else the block's `role`."""
    own = workers.tier_models(cfg).get(names.canon(names.TIER, tier))
    return own != workers.CLAUDE if own else workers.role(cfg) == workers.FIRST


def planlar(cfg, project, tier):
    """True when a planning job or a workflow's plan step goes to the external coder: only the tier's own entry sends
    it there, never the first choice alone."""
    return names.canon(names.TIER, tier) in workers.external(workers.tier_models(cfg)) and not izin_reddi(cfg, project, tier)


def salt_okunur(rec):
    """True for a job that only reads and reports (planning, a workflow's plan step): its run cannot write in the
    project's folder."""
    rec = rec or {}
    return names.canon(names.TIER, rec.get(K.TIER)) == names.TIER.PLANNING or \
        names.canon("step", rec.get(K.STEP_KIND)) == names.STEP.PLAN


def yedek(cfg, durum_dir, project, tier):
    """True when it may take a queued job because Claude and its backup are both on quota: the owner made it the second
    choice that takes over by itself and did not name Claude for this kind of task, it is ready, no run of it hit a limit
    or failed to begin within the last hour, and it runs on a plan (OpenRouter, any other provider and Codex with an API
    key may bill every token: that waits for the owner's word)."""
    if workers.role(cfg) != workers.SECOND or not workers.auto(cfg) or izin_reddi(cfg, project, tier):
        return False
    if workers.tier_models(cfg).get(names.canon(names.TIER, tier)) == workers.CLAUDE:
        return False
    if dinleniyor(durum_dir) or hazirlik(cfg, project, tier):
        return False
    model = katman_modeli(cfg, tier)
    if workers.per_token(workers.coder_of(model)):
        return False
    return not codex_runner.mine(model) or codex_runner.login(program(cfg, model)[1]) == "chatgpt"


def unvan(model, cfg="tr"):
    """"Dış kodlayıcı (<model>)"; cfg in English (bin/dil.py kod): "External coder (<model>)". The default stays
    Turkish (the job notes)."""
    name = dil.t(UNVAN, cfg)
    return f"{name} ({model})" if model else name


def familya(model):
    """The model family of an OpenCode model id ("opencode-go/glm-5.3" -> "glm", "opencode/deepseek-v4.1-flash-free"
    -> "deepseek"; every Codex model is "gpt"): a reviewer of the same family never reviews the external coder's
    work."""
    if codex_runner.mine(model):
        return "gpt"
    name = str(model or "").rsplit("/", 1)[-1].lower()
    m = re.match(r"[a-z]+", name)
    return m.group(0) if m else name


def binary(cfg, which=shutil.which):
    """opencode: ofis.json opencode_bin, else $OFIS_OPENCODE_BIN, else PATH, else ~/.opencode/bin/opencode; None
    unless an executable file outside the forbidden paths."""
    import launch
    configured = _config(cfg, names.CONFIG.OPENCODE_BIN)
    if isinstance(configured, str) and configured.strip():
        path = os.path.expanduser(configured.strip())
    elif os.environ.get(OPENCODE_ENV):
        path = os.environ[OPENCODE_ENV]
    else:
        path = which("opencode") or os.path.expanduser("~/.opencode/bin/opencode")
    if not path or not os.path.isfile(path) or not os.access(path, os.X_OK):
        return None
    if launch.is_forbidden_path(path) or launch.is_forbidden_path(os.path.realpath(path)):
        return None
    return path


def program(cfg, model):
    """(name, path or None) of the program that runs this model: codex or opencode."""
    return ("codex", codex_runner.binary(cfg)) if codex_runner.mine(model) else ("opencode", binary(cfg))


def sandbox_binary(isolated=False):
    path = SANDBOX_EXEC if isolated else os.environ.get(SANDBOX_ENV) or SANDBOX_EXEC
    return path if os.path.isfile(path) and os.access(path, os.X_OK) else None


def hazirlik(cfg, project, tier, model=None):
    """Why the external coder cannot start this job now ("" when it can): the switch, the project / tier, the
    membership, program and login of the job's own model (it keeps the one it was added with), and sandbox-exec. A reason means the job starts as a Claude job (decision 2)."""
    reason = izin_reddi(cfg, project, tier, model)
    if reason:
        return f"pilot artık izin vermiyor ({reason})"
    model = model or katman_modeli(cfg, tier)
    reason = uyelik_reddi(cfg, model, project)
    if reason:
        return reason
    name, path = program(cfg, model)
    if path is None:
        return f"{name} bulunamadı"
    import launch
    if sandbox_binary(launch.isolated(cfg, project)) is None:  # Codex brings its own, the Check needs this one
        return "sandbox-exec bulunamadı"
    if codex_runner.mine(model) and codex_runner.login(path) == "":
        return dil.t("Codex'e giriş yapılmamış (Terminal'de: codex login)", cfg)
    coder = workers.coder_of(model)
    if workers.per_token(coder) and not anahtar(coder):
        return dil.t("{ad} anahtarı yok (Terminal'de: opencode auth login {kimlik})", cfg, ad=workers.name_of(coder),
                     kimlik=coder)
    return ""


# --- the record ---

def aktif(rec):
    """True while the job is the external coder's (not handed to Claude)."""
    rec = rec or {}
    return bool(rec.get(KEY)) and rec.get(K.EXTERNAL_STATE) not in (GERI_DONUS, CLAUDE, SORULDU)


def job_active(durum_dir, job_name):
    try:
        return aktif(records.load(durum_dir, job_name))
    except (OSError, ValueError, jobs.JobError):
        return False


# --- the sandbox ---

def _q(path):
    """A path as an SBPL string literal; Hata for a path that cannot be quoted safely."""
    if not isinstance(path, str) or not path.startswith("/") or any(c in path for c in '"\\\n\r\0'):
        raise Hata(f"yol sandbox profiline yazılamıyor: {path!r}")
    return f'"{path}"'


def _ci(word):
    """A case-insensitive SBPL regex for a folded word (Turkish i as i, I, İ or ı)."""
    out = []
    for ch in word:
        if ch == "i":
            out.append("(i|I|İ|ı)")
        elif ch.isalpha():
            up = ch.upper()
            out.append(f"[{ch}{up}]" if ch.isascii() and up.isascii() and len(up) == 1 else f"({ch}|{up})")
        elif ch.isalnum() or ch in " -_":
            out.append(ch)
        else:
            out.append("\\" + ch if ch != '"' else '\\"')
    return "".join(out)


SECRET_HOME = (".ssh", ".gnupg", ".aws", ".azure", ".kube", ".docker", ".claude", ".claude.json", ".codex",
               ".config/gh", ".config/gcloud", ".netrc", ".git-credentials", ".npmrc", ".pypirc", ".gemini",
               ".antigravity", "Library/Keychains", "Library/Cookies", "Library/Mail", "Library/Messages")


# Files in the job's folder the model may never write: what other tools would run or obey later, outside this sandbox
# (Claude Code's settings and hooks, MCP servers, agent instructions, editor tasks, direnv; the review guide)
GUARDED_IN_FOLDER = (".git", ".claude", ".mcp.json", "CLAUDE.md", "CLAUDE.local.md", "AGENTS.md", "REVIEW.md",
                     ".codex", ".cursor", ".gemini", ".opencode", "opencode.json", "opencode.jsonc", ".envrc",
                     ".vscode", ".idea", ".devcontainer", ".github", ".gitattributes", ".gitmodules", ".pre-commit-config.yaml")
WORK_ROOT = os.path.join(".cache", "ofis-dis-kodlayici")  # under the home folder: each job's own opencode folders


WORK_ROOT_ENV = "OFIS_DIS_ALAN_KOK"  # tests: the jobs' folders in a temp folder, never under the real home


def is_alani(job_name, home=None):
    """The job's own folder outside the office (opencode's cache, state, config and temp folders for its runs)."""
    root = os.environ.get(WORK_ROOT_ENV) or os.path.join(os.path.realpath(home or os.path.expanduser("~")), WORK_ROOT)
    return os.path.join(root, jobs.stem(jobs.check_name(job_name)))


# Next to a Check's area while it runs: the office process it belongs to. The Check's sandbox cannot write there.
OPEN = ".open"


def yeni_alan(job_name, kind):
    """A new, randomly named folder next to the job's own, for one run or Check. No earlier sandbox covers it,
    so neither a file nor a process left by an earlier run can reach it. The job's older ones are removed."""
    root, prefix = os.path.split(is_alani(job_name) + f".{kind}-")
    os.makedirs(root, mode=0o700, exist_ok=True)
    names_here = [n for n in os.listdir(root) if n.startswith(prefix)]
    for name in names_here:
        if name.endswith(OPEN):  # a Check that did not end properly: its processes first
            if _baska_ofis(os.path.join(root, name)):
                raise Hata("another office on this Mac runs a Check of a job with this name")
            kontrol_bitti(os.path.join(root, name[:-len(OPEN)]))
    for name in names_here:
        shutil.rmtree(os.path.join(root, name), ignore_errors=True)
    alan = tempfile.mkdtemp(prefix=prefix, dir=root)
    if kind == "check":
        import kontrol
        with open(alan + OPEN, "x", encoding="utf-8") as f:
            f.write(f"{os.getpid()} {kontrol.process_start(os.getpid()) or ''}")
    return alan


def alan_hazirla(alan, yeni=None):
    """Creates the job's folder with its parts; returns {data, cache, state, config, tmp} (tmp and config emptied, or
    inside `yeni`, a yeni_alan folder). data is the job's own opencode data folder (its database and sessions): the
    shared one is never opened."""
    parts = {k: os.path.join(yeni if yeni and k in ("config", "tmp") else alan, k)
             for k in ("data", "cache", "state", "config", "tmp")}
    for path in (alan, *parts.values()):  # the run can write here: a link it left would lead the office elsewhere
        if os.path.lexists(path) and (os.path.islink(path) or not os.path.isdir(path)):
            os.unlink(path)
    for key in ("config", "tmp"):
        shutil.rmtree(parts[key], ignore_errors=True)
    for path in parts.values():
        os.makedirs(path, mode=0o700, exist_ok=True)
    return parts


# What other processes would take from a run if the sandbox left them open (second review, 2026-11-27): Unix sockets
# (a container engine's socket mounts the home folder), the loopback (the office page answers on 127.0.0.1 and would
# take a forged owner message), the clipboard and LaunchServices (`open` starts a program outside the sandbox).
# Only the DNS resolver's socket stays (proven needed: without it no API host resolves).
ALLOWED_UNIX_SOCKETS = ("/private/var/run/mDNSResponder",)
DENIED_SERVICES = ("com.apple.SecurityServer", "com.apple.securityd", "com.apple.security.agent",
                   "com.apple.pasteboard.1", "com.apple.coreservices.launchservicesd",
                   "com.apple.coreservices.quarantine-resolver", "com.apple.lsd.mapdb", "com.apple.lsd.modifydb")
# Read-denied roots outside the home folder: other users' and shared folders, mounted volumes, the shared temp folders
# (other sessions' scratch files); the run reads only what is allowed again below.
DENIED_READ_ROOTS = ("/Users", "/Volumes", "/private/tmp", "/private/var/tmp", "/private/var/folders")
# bytecode, path hooks and native code (a planted extension module runs on `import` before the .py; third review)
NATIVE_CODE = (".pyc", ".pyo", ".pth", ".so", ".dylib", ".bundle", ".node", ".dll", ".o", ".a")
# Names the model may never write at any depth of the job's folder (agent instructions, Claude settings, ignore rules
# that would hide a file from the review)
GUARDED_ANYWHERE = ("CLAUDE.md", "CLAUDE.local.md", "AGENTS.md", ".claude", ".mcp.json", ".gitignore", ".git",
                    ".envrc", ".gitattributes",
                    # code git ignores but Python, npm or git run later outside the sandbox (third review: a planted
                    # .pyc ran with the owner's rights while the .py looked untouched)
                    "__pycache__", ".venv", "venv", "node_modules", ".husky", ".githooks", ".tox", ".nox", ".eggs")


SECRET_ENV = r"([^/]*\.[eE][nN][vV]|\.[eE][nN][vV]\.[^/]*)"  # .env, prod.env, .env.local
ENV_TEMPLATE = r"\.env\.(example|sample|template|dist|ornek)"


def _rx(path):
    """A literal path as an SBPL (POSIX) regex fragment."""
    return "".join("\\" + c if c in ".^$*+?()[]{}|\\" else c for c in path)


def _config_all(cfg, key):
    """Every value of ofis.json's top-level `key` over all its spellings (a protection is merged, never dropped)."""
    if not isinstance(cfg, dict):
        return []
    return [cfg[s] for s in names.spellings(names.CONFIG, key) if s in cfg]


def _inner_spellings(node_attr):
    """Both spellings of a key inside the external coder block (the write forms of "tr" and "en")."""
    out = []
    for mode in names.MODES:
        with names.write_mode(mode):
            out.append(getattr(names.CONFIG.EXTERNAL_CODER, node_attr))
    return tuple(dict.fromkeys(out))


def korunan_yollar(cfg, project):
    """The project's write-protected paths for the external coder (ofis.json `dis_kodlayici.korunan_yollar`:
    {project: ["kabul", …]}, relative, never leaving the folder). A protection is merged from every spelling of the
    block and of the key, never dropped because another spelling is present."""
    out = []
    for block in _config_all(cfg, names.CONFIG.EXTERNAL_CODER):
        if not isinstance(block, dict):
            continue
        for inner in _inner_spellings("PROTECTED_PATHS"):
            raw = block.get(inner)
            items = raw.get(project) if isinstance(raw, dict) else None
            for item in items if isinstance(items, list) else []:
                if isinstance(item, str) and item.strip() and not item.startswith("/") and ".." not in item.split("/"):
                    out.append(item.strip().strip("/"))
    return list(dict.fromkeys(out))


def gizli_yerler(cfg, cwd, home=None):
    """The real paths no run may see: this office, the vault, the secret stores of the home folder. Raises Hata when the
    job's folder lies in one of them."""
    home = os.path.realpath(home or os.path.expanduser("~"))
    hidden = [ROOT]
    for vault in _config_all(cfg, names.CONFIG.VAULT_FOLDER):  # every spelling: vault_ofis and vault_folder
        if isinstance(vault, str) and vault.strip():
            office_notes = os.path.realpath(os.path.expanduser(vault))
            hidden += [office_notes, os.path.dirname(office_notes)]  # the office folder and the whole vault
    hidden += [os.path.join(home, p) for p in SECRET_HOME]
    out = list(dict.fromkeys(os.path.realpath(x) for x in hidden))
    for p in out:
        if p in ("/", home) or cwd == p or cwd.startswith(p.rstrip("/") + "/"):
            raise Hata(f"işin klasörü korunan bir yerin içinde: {p}")
    return out


def sandbox_profili(cwd, cfg, alan, opencode=None, home=None, korunan=(), port=None, isolated=False, proxy_port=None,
                    maven=None, yeni=None, jdk=None, kapali=None, salt=False):
    """The SBPL profile of a run or of a Kontrol in a pilot project (later rules win): reads only the job's folder,
    the job's own area (opencode's data, cache, state, config, temp — never the shared opencode data) and opencode's
    program outside the system folders; writes only in the job's folder (never GUARDED_IN_FOLDER, GUARDED_ANYWHERE at
    any depth, the project's `korunan` paths) and the job's area; no Unix socket but DNS, no loopback, no keychain,
    clipboard or LaunchServices, no Apple events; this office folder, the vault, forbidden / private / credential paths
    and the secret stores hidden. Raises Hata when a path cannot be written into the profile or cwd lies inside a
    hidden place. kapali: a Check that may use local ports gets all of them but these (kapali_portlar). salt: a run that
    only reads (salt_okunur) writes nothing in the job's folder."""
    home = os.path.realpath(home or os.path.expanduser("~"))
    cwd = os.path.realpath(cwd)
    alan = os.path.realpath(alan)
    rules = yasaklar.kurallar()
    own = [cwd, alan] + ([os.path.realpath(yeni)] if yeni else [])
    readable = list(own)
    if opencode:
        program = os.path.dirname(os.path.realpath(opencode))
        if isolated:
            readable.append(os.path.realpath(opencode))
        else:
            readable.append(os.path.dirname(program) if os.path.basename(program) == "bin" else program)
    chains = [cwd]
    if maven:  # read-only; the hidden places below still win over it
        readable += [maven["jdk"], maven["packages"]]
        chains += [maven["jdk"], maven["packages"]]
    if jdk:
        readable.append(jdk)
        chains.append(jdk)
    if maven or jdk:  # Java resolves the real path of its temp folder and Gradle's home, both in the job's area
        chains.append(os.path.join(alan, "x"))
    denied_roots = list(dict.fromkeys(list(DENIED_READ_ROOTS) + [home]))
    lines = ["(version 1)", "(allow default)",
             '(deny file-write* (subpath "/"))',
             "(allow file-write* " + " ".join(f"(subpath {_q(p)})" for p in own) + ' (subpath "/dev"))',
             "(deny file-read* " + " ".join(f"(subpath {_q(p)})" for p in denied_roots) + ")",
             f'(allow file-read-metadata (subpath "/Users") (subpath {_q(home)}))',
             "(allow file-read* " + " ".join(f"(subpath {_q(p)})" for p in dict.fromkeys(readable)) + ")",
             "(deny network-outbound (remote unix-socket))",
             "(allow network-outbound " + " ".join(f"(remote unix-socket (path-literal {_q(p)}))"
                                                   for p in ALLOWED_UNIX_SOCKETS) +
             "".join(f" (remote unix-socket (subpath {_q(p)}))" for p in own[1:]) + ")",
             '(deny network-outbound (remote ip "localhost:*"))'] + (
                 [f'(allow network-outbound (remote ip "localhost:{int(port)}"))'] if port else []) + [ 
             "(deny mach-lookup " + " ".join(f'(global-name "{n}")' for n in DENIED_SERVICES) + ")",
             "(deny appleevent-send)",
             # no signal to any process outside this sandbox (the office server, Claude sessions, its own wrapper);
             # its own children may still be signalled (opencode stopping its tools, RUN_SCRIPT's trap)
             "(deny signal)", "(allow signal (target same-sandbox))"]
    # Git checks every ancestor with lstat on macOS 15. Grant metadata on the
    # exact directory chain only, without access to siblings or directory listings.
    # Java resolves the real path of its packages the same way.
    for path in chains:
        parent = os.path.dirname(path)
        while parent != "/":
            lines.append(f"(allow file-read-metadata (literal {_q(parent)}))")
            parent = os.path.dirname(parent)
    if isolated:
        # Override the legacy DNS and outbound grants. Only the model run needs sockets.
        lines.append("(deny network*)")
        for target in (port, proxy_port):
            if target is not None:
                if type(target) is not int or not 1024 <= target <= 65535 or target in OFFICE_PORTS:
                    raise Hata("invalid isolation port")
                lines.append(f'(allow network-outbound (remote tcp "localhost:{target}"))')
        if port:
            lines.append(f'(allow network-bind network-inbound (local tcp "localhost:{port}"))')
        if kapali is not None:
            lines.append('(allow network-bind network-inbound (local ip "localhost:*"))')
            lines.append('(allow network-outbound (remote ip "localhost:*"))')
            closed = sorted({int(p) for p in (*kapali, *PAGE_PORTS, *TUNNEL_PORTS)})
            lines.append("(deny network-outbound " + " ".join(f'(remote ip "localhost:{p}")' for p in closed) + ")")
            # nor listen there: a more specific address or the other IP family would answer in the service's place
            lines.append("(deny network-bind " + " ".join(f'(local ip "localhost:{p}")' for p in closed) + ")")
    # The project's own secrets, for the shell too (opencode's permissions cover only its file tools), in every folder the
    # run may write: a folder moved out of the project takes its files along. The write rule also stops a rename or a
    # hard link to another name. Templates stay open, unless a protection below covers them.
    for root in own:
        lines.append(f'(deny file-read-data file-write* file-link (regex #"^{_rx(root)}/(.+/)?{SECRET_ENV}$"))')
        lines.append(f'(allow file-read-data file-write* (regex #"^{_rx(root)}/(.+/)?{ENV_TEMPLATE}$"))')
    guarded = [os.path.join(cwd, g) for g in GUARDED_IN_FOLDER] + [os.path.join(cwd, k) for k in korunan]
    git_file = os.path.join(cwd, ".git")
    if os.path.isfile(git_file):  # a worktree's .git file names its git dir: never writable either
        with contextlib.suppress(OSError, UnicodeDecodeError):
            with open(git_file, encoding="utf-8") as f:
                head = f.read(4096).strip()
            if head.startswith("gitdir:"):
                guarded.append(os.path.realpath(os.path.join(cwd, head[7:].strip())))
    lines.append("(deny file-write* " + " ".join(f"(subpath {_q(g)})" for g in guarded) + ")")
    guarded_names = "|".join(_rx(n) for n in GUARDED_ANYWHERE)
    lines.append(f'(deny file-write* (regex #"^{_rx(cwd)}/(.+/)?({guarded_names})(/|$)"))')
    native = "|".join(n[1:] for n in NATIVE_CODE)
    lines.append(f'(deny file-write* (regex #"^{_rx(cwd)}/.*\\.({native})$"))')
    for p in gizli_yerler(cfg, cwd, home):
        lines.append(f"(deny file-read* file-write* (subpath {_q(p)}))")
    for name in rules.yollar:  # a forbidden name as a path component (also name-old, name.bak, …)
        lines.append(f'(deny file-read* file-write* (regex #"/{_ci(name)}([-._ ][^/]*)?(/|$)"))')
    for name in rules.klasor_katlari:  # a private vault folder anywhere
        lines.append(f'(deny file-read* file-write* (regex #"/{_ci(name)}(/|$)"))')
    for word in rules.kelimeler:  # a credential word in a name under the home folder, outside the job's folder
        lines.append(f'(deny file-read* file-write* (require-all (subpath {_q(home)}) (regex #"{_ci(word)}") '
                     f"(require-not (subpath {_q(cwd)}))))")
    if salt:  # last, so no rule above opens the folder again
        lines.append(f"(deny file-write* (subpath {_q(cwd)}))")
    return "\n".join(lines) + "\n"


GO_INTEGRATION = "opencode-go"
# The providers OpenCode uses with a key, and each one's variable (models.dev)
KEY_VARS = {GO_INTEGRATION: "OPENCODE_API_KEY", workers.OPENROUTER: "OPENROUTER_API_KEY"}
OTHER_KEY_VAR = "OFIS_PROVIDER_API_KEY"  # any other provider: the run's opencode config names it (saglayici_ortami)


def saglayici(model):
    return str(model or "").partition("/")[0]


def _girisler(home=None):
    """{provider id: its login} from opencode's own credential store (read-only, outside the sandbox): the active one of
    each provider, {} when the store cannot be read."""
    import sqlite3
    home = os.path.realpath(home or os.path.expanduser("~"))
    data = os.environ.get("XDG_DATA_HOME") or os.path.join(home, ".local", "share")
    db = os.path.join(data, "opencode", "opencode.db")
    if not os.path.isfile(db):
        return {}
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
        try:
            rows = con.execute("select integration_id, value from credential order by active desc, "
                               "time_updated desc").fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return {}
    out = {}
    for provider, value in rows:
        if isinstance(provider, str) and provider not in out:
            try:
                out[provider] = json.loads(value)
            except (ValueError, TypeError):
                out[provider] = None
    return out


def _anahtari(login):
    key = login.get("key") if isinstance(login, dict) else None
    return key if isinstance(key, str) and re.fullmatch(r"[\x21-\x7e]{8,512}", key) else ""


def anahtar(integration=GO_INTEGRATION, home=None):
    """A provider's key, or "": the run gets only the key of its model's provider and its own empty data folder."""
    if integration not in KEY_VARS and not workers.other(integration):
        return ""
    return _anahtari(_girisler(home).get(integration))


def girisler(home=None):
    """{provider id: True with a key, False with an account login}; never a key itself. A damaged entry or key is no login."""
    return {provider: bool(_anahtari(login)) for provider, login in _girisler(home).items()
            if _anahtari(login) or (isinstance(login, dict) and login and "key" not in login)}


def saglayici_ortami(model):
    """What a run's environment gets for its model's provider, never for another one; {} without a saved key: {the
    variable: the key}. OpenCode knows a variable of its own for each provider; for one without an entry in KEY_VARS the
    config of the run names ours instead, so a new provider needs no code (checked with opencode 2.4.3)."""
    provider = saglayici(model)
    found = anahtar(provider)
    if not found:
        return {}
    if provider in KEY_VARS:
        return {KEY_VARS[provider]: found}
    config = {**permissions(), "provider": {provider: {"options": {"apiKey": f"{{env:{OTHER_KEY_VAR}}}"}}}}
    return {OTHER_KEY_VAR: found, "OPENCODE_CONFIG_CONTENT": json.dumps(config)}


# The page's ports (server.PORTS) and those of the model tunnels: closed to a Check also while nothing listens there.
PAGE_PORTS = range(8800, 8820)
TUNNEL_PORTS = range(8820, 8900)

# A Check's processes carry a mark in their sandbox: one service name, made from the random name of the Check's area, is
# denied to them. A process can leave its group and its parent, but never its sandbox, nor enter a second one.
CHECK_AREA = "OFIS_CHECK_AREA"


def _isaret(alan):
    import hashlib
    return "ofis.check." + hashlib.sha256(os.path.basename(alan).encode()).hexdigest()[:32]


def isaretliler(alan):
    """(marked, unknown): the pids in this Check's sandbox, and those without an answer, mostly because they ended while
    they were read: such a process may have started another one. Raises Hata when the processes cannot be read."""
    import ctypes
    import platform
    try:
        lib = ctypes.CDLL("/usr/lib/libSystem.dylib")
        check, listed, info = lib.sandbox_check, lib.proc_listallpids, lib.proc_pidinfo
    except (OSError, AttributeError) as e:
        raise Hata(f"the Check's processes cannot be read: {e}") from e
    pids = (ctypes.c_int * (max(listed(None, 0), 0) + 1000))()
    pids = [p for p in pids[:max(listed(pids, ctypes.sizeof(pids)), 0)] if p > 0]
    if os.getpid() not in pids:
        raise Hata("the Check's processes cannot be read: the process list is incomplete")
    # a variadic function: its last argument goes on the stack on Apple silicon, after the eight registers
    fill = [ctypes.c_void_p(0)] * 5 if platform.machine() == "arm64" else []
    state = ctypes.create_string_buffer(64)

    def answer(pid, name):  # 0 allowed, 1 denied, anything else an error. 2: a global service name, not logged
        return check(ctypes.c_int(pid), b"mach-lookup", ctypes.c_int(2 | 0x40000000), *fill,
                     ctypes.c_char_p(name.encode()))
    mark = _isaret(alan)  # the second name tells them from a process whose sandbox denies every service
    marked, unknown = [], set()
    for pid in pids:
        first = answer(pid, mark)
        if first == 0:
            continue
        second = answer(pid, mark + ".open")
        if (first, second) == (1, 0):
            marked.append(pid)
        elif (first, second) != (1, 1) or info(ctypes.c_int(pid), 13, ctypes.c_uint64(0), state, 64) <= 0:  # PROC_PIDT_SHORTBSDINFO: ended
            unknown.add(pid)
    return marked, unknown


def surecleri_bitir(alan, wait=10):
    """Ends every process of this Check. Done only after two passes in a row that saw none of them and no process that
    ended before it could be read (a chain of short-lived processes would hide there). Raises Hata otherwise."""
    # a process with the same mark first: if the system no longer answers as expected, nothing may count as ended
    known = subprocess.Popen([SANDBOX_EXEC, "-p", f'(version 1)(allow default)(deny mach-lookup (global-name "{_isaret(alan)}"))',
                              "/bin/sh", "-c", "echo; exec /bin/sleep 60"], stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        known.stdout.readline()
        if known.pid not in isaretliler(alan)[0]:
            raise Hata("the Check's processes cannot be told from others")
        deadline = time.monotonic() + wait
        clean, before = 0, set()
        while clean < 2:
            marked, unknown = isaretliler(alan)
            for pid in marked:
                with contextlib.suppress(OSError):
                    os.kill(pid, signal.SIGKILL)
            known.poll()
            clean = 0 if marked or unknown - before else clean + 1
            before = unknown
            if clean < 2 and time.monotonic() > deadline:
                raise Hata("the Check left processes that could not be ended")
    finally:
        known.kill()
        known.wait()
        known.stdout.close()


def kontrol_bitti(alan):
    """After a Check: ends its processes, then removes its area and the office's record of it. Raises Hata when a
    process may be left; the record stays, so the next Check of the job and the next office start try again."""
    surecleri_bitir(alan)
    shutil.rmtree(alan, ignore_errors=True)
    with contextlib.suppress(FileNotFoundError):
        os.unlink(alan + OPEN)


def _sahip(path):
    """The pid of the office process a Check's record names, while that process runs; else 0."""
    import kontrol
    with open(path, encoding="utf-8") as f:
        pid, _, start = f.read().partition(" ")
    return int(pid) if pid.isdigit() and start and kontrol.process_start(pid) == start else 0


def _baska_ofis(path):
    try:
        return _sahip(path) not in (0, os.getpid())
    except FileNotFoundError:
        return False


def yarim_kontroller():
    """The same for the Checks of an office process that is gone. Raises Hata after trying them all."""
    root = os.path.dirname(is_alani("x.md"))
    failed = []
    for name in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        if ".check-" not in name or not name.endswith(OPEN):
            continue
        path = os.path.join(root, name)
        try:
            if _sahip(path):
                continue  # its office still runs (this one, or another on this Mac)
            kontrol_bitti(path[:-len(OPEN)])
        except (Hata, OSError) as e:
            failed.append(f"{name}: {e}")
    if failed:
        raise Hata("; ".join(failed)[:500])


def kapali_portlar():
    """Every port another program holds on this Mac now: a Check may use local ports, never the owner's services. Found
    by binding each one on every address ("localhost" in a profile covers all of this Mac's own addresses): a listing
    tool can come back empty without an error."""
    import errno
    import socket
    closed = {*PAGE_PORTS, *TUNNEL_PORTS}
    for family in (socket.AF_INET, socket.AF_INET6):
        for kind in (socket.SOCK_STREAM, socket.SOCK_DGRAM):
            for port in range(1, 65536):
                with socket.socket(family, kind) as s:
                    if family == socket.AF_INET6:
                        s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
                    try:
                        s.bind(("", port))
                    except OSError as e:
                        if e.errno != errno.EADDRINUSE:
                            raise Hata(f"isolation.local_ports: the ports in use cannot be read: {e}") from e
                        closed.add(port)
    return closed


# What a package folder must hold, and the files in it that could carry credentials or run code of their own.
PACKAGE_FOLDERS = {"maven": ("repository", ("settings.xml", "settings-security.xml")),
                   "gradle": (os.path.join("caches", "modules-2"),
                              ("gradle.properties", "init.d", "init.gradle", "init.gradle.kts"))}


def maven_araci(cfg, project, key="maven"):
    """{jdk, packages} of a project whose isolation names a package folder of this tool, else None. The folder is the
    owner's: prepared once with the network, then only read. Raises Hata when it is missing or not a folder of its own."""
    import acceptance
    import launch
    if not launch.isolated(cfg, project):
        return None
    launch.isolation_host(cfg, project)  # the shape
    entry = cfg[names.CONFIG.PROJECTS][project]
    maven = entry["isolation"].get(key)
    if maven is None:
        return None
    packages = os.path.realpath(os.path.expanduser(maven["packages"]))
    needed, settings = PACKAGE_FOLDERS[key]
    if not os.path.isdir(os.path.join(packages, needed)):
        raise Hata(f"isolation.{key}: the packages folder has no {needed} folder")
    if any(os.path.lexists(os.path.join(packages, f)) for f in settings):
        raise Hata(f"isolation.{key}: the packages folder holds {key} settings, which can carry credentials")
    others = [os.path.expanduser("~"), ROOT, os.path.dirname(is_alani("x.md"))] + [os.path.expanduser(e[names.CONFIG.PROJECTS.PATH])
                                                for e in cfg[names.CONFIG.PROJECTS].values()
                                                if isinstance(e, dict) and e.get(names.CONFIG.PROJECTS.PATH)]
    home, *others = [os.path.realpath(p) + "/" for p in others]
    here = packages.rstrip("/") + "/"
    if launch.is_forbidden_path(packages) or home.startswith(here) or any(
            p.startswith(here) or here.startswith(p) for p in others):
        raise Hata(f"isolation.{key}: the packages folder must be separate from the home, office and project folders")
    try:
        jdk = acceptance._java_home(maven["java"], exact=True)
    except acceptance.Invalid as e:
        raise Hata(f"isolation.{key}: no JDK {maven['java']}") from e
    return {"jdk": jdk, "packages": packages}


def maven_ortami(maven, parts):
    """The variables of an offline Maven run. Java takes its home folder from the system, not from HOME, and older
    wrappers ignore MAVEN_ARGS: so the job's own temp folder is the home and holds the only Maven settings."""
    if not maven:
        return {}
    from xml.sax.saxutils import escape
    folder = os.path.join(parts["tmp"], ".m2")
    os.mkdir(folder)  # the temp folder is new: anything already here is refused, never followed
    with open(os.path.join(folder, "settings.xml"), "x", encoding="utf-8") as f:
        f.write(f"<settings><localRepository>{escape(os.path.join(maven['packages'], 'repository'))}</localRepository>"
                "<offline>true</offline></settings>\n")
    return {"MAVEN_SKIP_RC": "1", "JAVA_HOME": maven["jdk"], "MAVEN_USER_HOME": maven["packages"],
            # Maven 3.10 writes lock files into its repository, which is read-only here: nothing to lock against
            "MAVEN_OPTS": "-Daether.syncContext.named.factory=noop",
            "JAVA_TOOL_OPTIONS": f'"-Duser.home={parts["tmp"]}" "-Djava.io.tmpdir={parts["tmp"]}"'}


def gradle_ortami(gradle, parts):
    """The variables of an offline Gradle Check. Gradle writes into its home, so each Check gets its own copy of the
    owner's folder (a copy-on-write clone on APFS); the sandbox never sees the original."""
    if not gradle:
        return {}
    folder = os.path.join(parts["tmp"], "gradle")
    os.makedirs(os.path.join(folder, "caches"))
    # only the packages and Gradle itself: the owner's daemon logs and build cache can hold more than that
    for part in (os.path.join("caches", "modules-2"), "wrapper"):
        source = os.path.join(gradle["packages"], part)
        if part == "wrapper" and not os.path.isdir(source):
            continue  # a Check that uses an installed gradle
        try:
            done = subprocess.run(["/bin/cp", "-Rc", source, os.path.join(folder, part)], capture_output=True, text=True,
                                  timeout=300)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise Hata(f"isolation.gradle: the packages folder could not be copied: {e}") from e
        if done.returncode != 0:
            raise Hata(f"isolation.gradle: the packages folder could not be copied: {done.stderr.strip()[:300]}")
    with open(os.path.join(folder, "gradle.properties"), "x", encoding="utf-8") as f:
        f.write("org.gradle.daemon=false\n")
    with open(os.path.join(folder, "init.gradle"), "x", encoding="utf-8") as f:
        f.write("gradle.startParameter.offline = true\n")
    return {"JAVA_HOME": gradle["jdk"], "GRADLE_USER_HOME": folder,
            "JAVA_TOOL_OPTIONS": f'"-Duser.home={parts["tmp"]}" "-Djava.io.tmpdir={parts["tmp"]}"'}


def kontrol_kabugu(cfg, job_name, cwd, project="", offline=False):
    """(shell prefix, environment) for the trusted Kontrol of a job the external coder worked on (also after a
    takeover): the same sandbox and environment as its runs, so code it planted in the folder (tests, build scripts)
    never runs with the owner's full rights. Raises Hata without sandbox-exec (the Kontrol is then refused)."""
    import launch
    isolated = offline or launch.isolated(cfg, project)
    sandbox = sandbox_binary(isolated)
    if sandbox is None:
        raise Hata("sandbox-exec bulunamadı; dış kodlayıcının klasöründe Kontrol korumasız çalıştırılmaz")
    maven = maven_araci(cfg, project)
    # Gradle and local ports are for the project's own Check only: pinned acceptance (offline) stays without sockets,
    # and so does a model run, which could pass a local service's data on through its tunnel.
    gradle = None if offline else maven_araci(cfg, project, "gradle")
    ports = not offline and launch.isolated(cfg, project) and \
        cfg[names.CONFIG.PROJECTS][project]["isolation"].get("local_ports")
    alan = yeni_alan(job_name, "check")
    parts = alan_hazirla(alan)
    tools = {**maven_ortami(maven, parts), **gradle_ortami(gradle, parts)}
    profile = sandbox_profili(cwd, cfg, alan, korunan=korunan_yollar(cfg, project), isolated=isolated, maven=maven,
                              jdk=gradle and gradle["jdk"], kapali=kapali_portlar() if ports else None)
    profile += f"(deny mach-lookup (global-name \"{_isaret(alan)}\"))\n"
    return [sandbox, "-p", profile, "/bin/bash", "-c"], {**ortam(cwd, parts, isolated=isolated), **tools, CHECK_AREA: alan}


def acceptance_sandbox(cfg, job_name, cwd, project):
    """([sandbox, flag, profile], environment, the job's own area). Only the office can supply the program and arguments.
    No login shell, no project writes and no access to the job's area, which outlives a case and an attempt."""
    shell, env = kontrol_kabugu(cfg, job_name, cwd, project, offline=True)
    sandbox, flag, profile = shell[:3]
    alan = os.path.dirname(env["TMPDIR"])
    profile += f"(deny file-write* (subpath {_q(os.path.realpath(cwd))}))\n"
    profile += f"(deny file-read* file-write* (subpath {_q(os.path.realpath(alan))}))\n"
    return [sandbox, flag, profile], env, alan


HIDDEN_VAR_WORDS = ("TOKEN", "SECRET", "PASSWORD", "PASSWD", "API_KEY", "APIKEY", "ACCESS_KEY", "CREDENTIAL",
                    "PRIVATE_KEY")
HIDDEN_VARS = re.compile("(" + "|".join(HIDDEN_VAR_WORDS) + ")", re.I)
DROPPED_VARS = ("OPENCODE_CONFIG", "SSH_AUTH_SOCK", "SSH_AGENT_PID", "GIT_ASKPASS", "SSH_ASKPASS")
PUSH_PREFIXES = ("https://", "http://", "ssh://", "git://", "git@", "file://", "/")


def ortam(cwd, parts, base=None, isolated=False, proxy_port=None):
    """The environment of a run (or its Kontrol): opencode pinned to our permission config, the job's own empty
    config folder, cache, state and temp folders (parts: alan_hazirla), no secret variables, no SSH agent, git push
    sent to an invalid URL and git hooks off."""
    env = yasaklar.temiz_ortam(base)
    if isolated:
        env = {"PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
               "LANG": "en_US.UTF-8", "HOME": parts["tmp"]}
        if proxy_port:
            proxy = f"http://127.0.0.1:{proxy_port}"
            env.update(HTTPS_PROXY=proxy, HTTP_PROXY=proxy, NO_PROXY="localhost,127.0.0.1")
    for key in list(env):
        if key in DROPPED_VARS or key.startswith("GIT_CONFIG") or \
                (HIDDEN_VARS.search(key) and not key.startswith("OPENCODE_")):
            env.pop(key, None)
    for var in KEY_VARS.values():  # a run gets the one of its model's provider (saglayici_ortami)
        env.pop(var, None)
    env.update({"PWD": cwd, "OPENCODE_CONFIG_DIR": parts["config"], "XDG_DATA_HOME": parts["data"],
                "XDG_CACHE_HOME": parts["cache"],
                "XDG_STATE_HOME": parts["state"], "XDG_CONFIG_HOME": parts["config"],
                # git must not read the owner's ~/.gitconfig (unreadable in the sandbox: git would stop on it)
                "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1",
                # no bytecode next to the sources (also denied by the sandbox): Python keeps it in the job's area
                "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPYCACHEPREFIX": os.path.join(parts["tmp"], "pycache"),
                "TMPDIR": parts["tmp"], "TMP": parts["tmp"], "TEMP": parts["tmp"],
                "OPENCODE_DISABLE_PROJECT_CONFIG": "1",
                "OPENCODE_DISABLE_AUTOUPDATE": "1", "OPENCODE_DISABLE_CLAUDE_CODE": "1",
                "OPENCODE_DISABLE_CLAUDE_CODE_SKILLS": "1", "OPENCODE_DISABLE_CLAUDE_CODE_PROMPT": "1",
                "OPENCODE_CONFIG_CONTENT": json.dumps(permissions()), "GIT_TERMINAL_PROMPT": "0"})
    pairs = [("core.hooksPath", "/dev/null")] + [("url.ofis-push-engellendi://yok/.pushInsteadOf", p)
                                                 for p in PUSH_PREFIXES]
    env["GIT_CONFIG_COUNT"] = str(len(pairs))
    for i, (k, v) in enumerate(pairs):
        env[f"GIT_CONFIG_KEY_{i}"], env[f"GIT_CONFIG_VALUE_{i}"] = k, v
    return env


# opencode's private server inside the sandbox (2026-11-27, second review): `run --standalone` reaches its own server
# over a loopback port it picks itself, and the sandbox denies the loopback (the office page lives there). So the run
# starts `opencode serve` on a port the wrapper chose, with a per-run password, and `opencode run --server` talks to
# it; the profile allows that one loopback port only. Both processes run under the same sandbox.
RUN_SCRIPT = r"""oc="$1"; port="$2"; shift 2
"$oc" serve --hostname 127.0.0.1 --port "$port" >/dev/null 2>&1 &
srv=$!
trap 'kill "$srv" 2>/dev/null' EXIT
i=0
until (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; do
  i=$((i+1)); [ "$i" -gt 150 ] && echo "opencode serve did not start" >&2 && exit 97
  sleep 0.1
done
"$oc" run --server "http://127.0.0.1:$port" "$@"
"""
OFFICE_PORTS = (8800,)


def _model_socket(host):
    """The trusted wrapper resolves the configured name. Never dial private or local addresses."""
    import ipaddress
    import socket
    for family, kind, proto, _, address in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM):
        ip = ipaddress.ip_address(address[0])
        if not ip.is_global or ip.is_multicast:
            continue
        sock = socket.socket(family, kind, proto)
        try:
            sock.settimeout(10)
            sock.connect(address)
            return sock
        except OSError:
            sock.close()
    raise OSError("no reachable public model address")


@contextlib.contextmanager
def model_proxy(host):
    """One ephemeral CONNECT tunnel per run. No client-supplied destination is ever dialled."""
    import select
    import socketserver
    import threading

    class Tunnel(socketserver.BaseRequestHandler):
        def handle(self):
            client = self.request
            client.settimeout(10)
            try:
                header = bytearray()
                while not header.endswith(b"\r\n\r\n"):
                    data = client.recv(4096)
                    if not data or len(header) + len(data) > 8192:
                        return
                    header.extend(data)
                if header.split(b"\r\n", 1)[0] != f"CONNECT {host}:443 HTTP/1.1".encode("ascii"):
                    client.sendall(b"HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n")
                    return
                with _model_socket(host) as upstream:
                    client.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                    while not stopped.is_set():
                        for stream in select.select([client, upstream], [], [], 0.5)[0]:
                            data = stream.recv(65536)
                            if not data:
                                return
                            (client if stream is upstream else upstream).sendall(data)
            except OSError:
                return  # closed, timed out or unavailable; never retry outside the policy

    stopped = threading.Event()
    def listen():  # on a port no Check can reach, also not one that began before this run
        for port in TUNNEL_PORTS:
            with contextlib.suppress(OSError):
                return socketserver.ThreadingTCPServer(("127.0.0.1", port), Tunnel)
        raise Hata("no free port for the model tunnel")

    with listen() as server:
        server.daemon_threads = True
        thread = threading.Thread(target=server.serve_forever, args=(0.1,), daemon=True)
        thread.start()
        try:
            yield server.server_address[1]
        finally:
            stopped.set()
            server.shutdown()
            thread.join()


def free_port(avoid=OFFICE_PORTS):
    """A free loopback port for the run's private opencode server (never the office page's)."""
    import socket
    for _ in range(20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        if port not in avoid:
            return port
    raise Hata("boş port bulunamadı")


def argv(sandbox, profile, opencode, model, session, prompt, opencode_session="", port=0):
    if not isinstance(prompt, str) or not prompt.strip() or prompt.lstrip().startswith("-"):
        raise Hata("geçersiz mesaj")
    if not isinstance(port, int) or not 1024 < port < 65536 or port in OFFICE_PORTS:
        raise Hata("geçersiz port")
    out = [sandbox, "-p", profile, "/bin/bash", "-c", RUN_SCRIPT, "ofis-dk", opencode, str(port),
           "-m", model, "--format", "json", "--title", session]
    out += ["-s", opencode_session] if opencode_session else ["--archived"]
    return out + [prompt]


# --- the prompt ---

def gorev_metni(project, session, tier, task, kurallar="", rol="", dersler="", duyurular=None, dosyalar=False,
                owner=None, salt=False):
    """The first message of a run: the contract, the same project / role / lesson / announcement / file sections a
    Claude session gets, then the task."""
    import duyuru
    import launch
    import sahip
    en = dil.kod() == "en"
    text = (OPENCODE_CONTRACT_EN if en else OPENCODE_CONTRACT).format(owner=owner or sahip.ad(), project=project,
                                                                      session=session)
    if salt:  # a plan step of the code tier too: never both
        text += OPENCODE_PLAN_CONTRACT
    elif tier == launch.KOD_TIER:
        text += OPENCODE_KOD_CONTRACT_EN if en else OPENCODE_KOD_CONTRACT
    if dosyalar:
        text += launch.DOSYA_CONTRACT
    text += (kurallar or "") + (rol or "") + (dersler or "") + duyuru.sozlesme_bolumu(duyurular)
    return text + f"\n\n# {names.HEADINGS.TASK}\n\n" + task.strip()


# --- the run files ---

def folder(durum_dir, job_name):
    """durum/dis_kodlayici/<stem>: the job's folder in the spelling that exists (the write form first), else the write
    form's."""
    stem = jobs.stem(jobs.check_name(job_name))
    for folder_name in names.dirs(FOLDER, "state_dirs"):
        path = os.path.join(durum_dir, folder_name, stem)
        if os.path.isdir(path):
            return path
    return os.path.join(durum_dir, FOLDER, stem)


def dinleniyor(durum_dir):
    """True for LIMIT_REST_S after dinlendir()."""
    at = (_read_json(_sinir_dosyasi(durum_dir)) or {}).get("at")
    return isinstance(at, (int, float)) and 0 <= time.time() - at < LIMIT_REST_S


def dinlendir(durum_dir, model):
    """yedek() sends no more jobs there for LIMIT_REST_S."""
    _write_json(_sinir_dosyasi(durum_dir), {"at": time.time(), "model": model or ""})


def _sinir_dosyasi(durum_dir):
    """Written when a run hit its plan's limit or could not begin; read by dinleniyor()."""
    return os.path.join(durum_dir, FOLDER, "limit.json")


def _path(durum_dir, job_name, n, suffix):
    return os.path.join(folder(durum_dir, job_name), f"{int(n)}.{suffix}")


def _write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".", suffix=".tmp", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def istek(durum_dir, job_name, n):
    return _read_json(_path(durum_dir, job_name, n, "istek.json"))


def sonuc(durum_dir, job_name, n):
    return _read_json(_path(durum_dir, job_name, n, "sonuc.json"))


def _stamp(now=None):
    return f"{(now or datetime.now()):%Y-%m-%dT%H:%M:%S}"


def _alive(pid):
    try:
        os.kill(int(pid), 0)
    except (OSError, ValueError, TypeError):
        return False
    return True


def wrapper_alive(pid, job_name):
    """The run's wrapper is still running (its pid alive and its command line names this job: a reused pid never
    counts)."""
    if not _alive(pid):
        return False
    try:
        out = subprocess.run(["ps", "-o", "command=", "-p", str(int(pid))], capture_output=True, text=True,
                             timeout=10).stdout
    except (OSError, subprocess.SubprocessError, ValueError):
        return True  # cannot tell: never treat a live process as gone
    return "dis_kodlayici.py" in out and jobs.stem(job_name) in out


def _child_env():
    env = yasaklar.temiz_ortam(None)
    for key in (OPENCODE_ENV, SANDBOX_ENV, WORK_ROOT_ENV, "OFIS_CONFIG", "OFIS_TEST"):  # a test's fakes and config
        if key in os.environ:
            env[key] = os.environ[key]
    return env


_CHILDREN = []  # the wrappers this process started: kept so that they are reaped (never left as zombies)


def reap():
    """Collects the wrappers of this process that have exited (the post office calls it on every check)."""
    for proc in list(_CHILDREN):
        if proc.poll() is not None:
            _CHILDREN.remove(proc)


def _pay(durum_dir, job_name, n, s, yeni):
    """What is left of the job's cap for run n: {zaman_asimi_s, is_siniri, azami_token, pay_once}. pay_once = the sums
    the share is counted from: none at the start, today's when the owner let the job go on (yeni). Raises
    Hata(LIMIT)."""
    sums = toplamlar(durum_dir, job_name)
    used = {"token": int(sums[K.EXTERNAL_TOKENS]), "sure_s": int(sums[K.EXTERNAL_SECONDS])}
    before = (istek(durum_dir, job_name, n - 1) or {}).get("pay_once") if n > 1 else None
    if not isinstance(before, dict) or any(type(before.get(k)) is not int for k in used):
        before = {"token": 0, "sure_s": 0}  # the first share, or an unreadable one: never more than the cap
    base = used if yeni else before
    tokens = s["is_token"] - (used["token"] - base["token"])
    seconds = s["is_suresi_s"] - (used["sure_s"] - base["sure_s"])
    if tokens <= 0:
        raise Hata(f"işin toplam token sınırı doldu ({s['is_token']})", ariza.LIMIT)
    if seconds < MIN_TIMEOUT:
        raise Hata(f"işin toplam süre sınırı doldu ({s['is_suresi_s'] // 60} dk)", ariza.LIMIT)
    return {"zaman_asimi_s": min(s["zaman_asimi_s"], seconds), "is_siniri": seconds < s["zaman_asimi_s"],
            "azami_token": tokens, "pay_once": base}


def gorev_yaz(durum_dir, job_name, gorev):
    """The job's task beside its runs: a job that never got a first run can still be handed over (devralma_metni)."""
    _write_json(os.path.join(folder(durum_dir, job_name), TASK_FILE), {"gorev": gorev})


def baslat_calisma(cfg, durum_dir, job_name, mesaj, ilk=False, gorev="", now=None, python=None,
                    yeni_deneme=False, yeni_pay=False):
    """Writes request n+1 and starts its detached wrapper. Returns n. Raises Hata (nothing started) when the run
    cannot start; its kind says why (bin/ariza.py; BUSY while a run is still going)."""
    s = ayarlar(cfg)
    if s is None:
        raise Hata("dış kodlayıcı kapalı", ariza.MISSING)
    with jobs.locked():
        rec = records.load(durum_dir, job_name) or {}
        if not rec.get(KEY):
            raise Hata("iş dış kodlayıcının değil", ariza.CLOSED)
        if rec.get(K.EXTERNAL_STATE) == CALISIYOR and wrapper_alive(rec.get(K.EXTERNAL_PID), job_name):
            raise Hata(CALISIYOR, ariza.BUSY)
        try:  # under the lock: a job cancelled / finished meanwhile never gets another run
            status = jobs.load(os.path.expanduser(_config(cfg, names.CONFIG.VAULT_FOLDER) or ""),
                               job_name).meta.get(names.FM_KEYS.STATUS)
        except jobs.JobError as e:
            raise Hata(str(e), ariza.CLOSED) from e
        if status not in jobs.ACTIVE_STATUSES:
            raise Hata(f"iş '{status}'; yeni bir tur başlamaz", ariza.CLOSED)
        import yurutucu  # lazy: it imports this module
        running = yurutucu.processes(durum_dir, job_name)
        if running is None or running:  # a wrapper the record does not name (Belirsiz), or no way to tell: wait
            raise Hata(CALISIYOR, ariza.BUSY)
        cwd = rec.get(K.WORKDIR) or ""
        session = rec.get(K.SESSION) or ""
        if not os.path.isabs(cwd) or not os.path.isdir(cwd):
            raise Hata("işin çalışma klasörü yok")
        n = int(rec.get(K.EXTERNAL_RUN) or 0) + 1
        while os.path.exists(_path(durum_dir, job_name, n, "sonuc.json")):
            n += 1  # the result of a run the record never named: counted, never overwritten
        opencode_session = "" if ilk else (rec.get(K.EXTERNAL_SESSION) or "")
        if not ilk and not SESSION_ID.fullmatch(opencode_session):
            raise Hata("dış kodlayıcının oturum kimliği yok; devam ettirilemez", ariza.MISSING)
        text = mesaj if ilk else mesaj.strip() + resume_reminder()
        refusal = uyelik_reddi(cfg, rec.get(KEY), rec.get(K.PROJECT))  # switched off since: a waiting message spends nothing either
        if refusal:
            raise Hata(refusal, ariza.MISSING)
        name, path = program(cfg, rec.get(KEY))
        if path is None:
            raise Hata(f"{name} bulunamadı", ariza.MISSING)
        import launch
        try:
            model_host = launch.checked_host(cfg, rec.get(K.PROJECT), rec)
        except launch.Refused as e:
            raise Hata(str(e), ariza.REFUSED) from e
        coder = workers.coder_of(rec.get(KEY))
        if model_host and not workers.fits(coder, model_host):  # at every run: the job's own model, the host it will use
            raise Hata(f"isolation.model_host must be {workers.HOSTS.get(coder)} for {workers.name_of(coder)}",
                       ariza.REFUSED)
        pay = _pay(durum_dir, job_name, n, s, yeni_pay)
        # the wrapper reads only this trusted request (never ofis.json): the binary and the vault as the server saw them
        _write_json(_path(durum_dir, job_name, n, "istek.json"),
                    {"n": n, "is": job_name, "oturum": session, "cwd": os.path.realpath(cwd),
                     "model": rec.get(KEY), "mesaj": text, "gorev": gorev, "opencode_oturum": opencode_session,
                     **pay, "ilk": bool(ilk), "olusturuldu": _stamp(now),
                     name: path, "kasa": _config(cfg, names.CONFIG.VAULT_FOLDER) or "",
                     "acceptance": bool(rec.get(K.ACCEPTANCE_PIN)), "model_host": model_host,
                     "salt_okunur": salt_okunur(rec),
                     # a queued Claude job it took at quota (dispatcher._to_second): _decide gives it back
                     "kotadan": bool(ilk and rec.get(K.QUOTA_SECOND)),
                     "maven": maven_araci(cfg, rec.get(K.PROJECT)),
                     "korunan": korunan_yollar(cfg, rec.get(K.PROJECT) or "")})
        # a run that sends the job back to work: reports written before it are late (postoffice._check_attempt)
        began = {K.ATTEMPT_SINCE: f"{time.time_ns():019d}"} if yeni_deneme else {}
        with open(_path(durum_dir, job_name, n, "log"), "ab") as log:
            try:
                proc = subprocess.Popen([python or sys.executable, "-I", SCRIPT, "calistir", durum_dir, job_name,
                                         str(n)], cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                        start_new_session=True, env=_child_env())
            except OSError as e:
                raise Hata(f"dış kodlayıcı başlatılamadı: {type(e).__name__}") from e
        reap()
        _CHILDREN.append(proc)
        try:
            records.update(durum_dir, job_name, {K.EXTERNAL_STATE: CALISIYOR, K.EXTERNAL_PID: str(proc.pid),
                                                 K.EXTERNAL_RUN: str(n), **began}, create=False)
        except Exception as e:  # noqa: BLE001 — a wrapper the record does not name must never keep running
            geri_al(proc)
            raise Hata(f"dış kodlayıcı kaydedilemedi ({type(e).__name__}); süreci durduruldu") from e
    return n


class Belirsiz(Hata):
    """A wrapper was started but could not be stopped after its record failed: it may still run. The caller must not
    start a Claude session for the job (it stays `baslatiliyor`, like an unconfirmed launch)."""
    tur = ariza.UNCONFIRMED


def geri_al(proc, wait=5):
    """Kills a just-started wrapper's process group (SIGKILL) and waits for it. Raises Belirsiz when it is still alive
    afterwards."""
    with contextlib.suppress(OSError):
        os.killpg(proc.pid, signal.SIGKILL)
    try:
        proc.wait(timeout=wait)
    except subprocess.TimeoutExpired:
        raise Belirsiz("dış kodlayıcı süreci durdurulamadı; iş çalışıyor olabilir") from None
    with contextlib.suppress(ValueError):
        _CHILDREN.remove(proc)


def cocugu_oldur(durum_dir, job_name, n):
    """SIGKILL to the group of run n's opencode, which is not the wrapper's. Only while its pid is still the process the
    wrapper started or free with members of the group left. True when something was signalled, False when nothing of
    it runs, None when it is alive and ps cannot tell whose it is."""
    run = _read_json(_path(durum_dir, job_name, n, "calisma.json")) or {}
    child = run.get("cocuk_pid")
    if not isinstance(child, int) or child <= 1:
        return False
    if not _alive(child):
        import api_kredisi  # lazy: only for the process table
        return api_kredisi.yetimleri_durdur(child) > 0
    start, command = _identity(child)
    if not start:
        return None if _alive(child) else False
    session = (istek(durum_dir, job_name, n) or {}).get("oturum")
    if run.get("cocuk_baslangic"):
        ours = start == run["cocuk_baslangic"]
    else:  # not known at its start: its command line names the job's session
        cwd = (istek(durum_dir, job_name, n) or {}).get("cwd")  # a resumed Codex run names only its folder
        ours = any(isinstance(x, str) and x and x in command for x in (session, cwd))
    if not ours:
        return False  # the pid belongs to another process now
    with contextlib.suppress(OSError):
        os.killpg(child, signal.SIGKILL)
        return True
    return False


def _identity(pid):
    """(when the process started, its command line) as ps prints them, or ("", "")."""
    try:
        out = subprocess.run(["ps", "-ww", "-o", "lstart=,command=", "-p", str(int(pid))], capture_output=True,
                             text=True, timeout=10, env={**os.environ, "LC_ALL": "C"}).stdout
    except (OSError, subprocess.SubprocessError, ValueError):
        return "", ""
    words = out.split()
    return " ".join(words[:5]), " ".join(words[5:])


def yetimleri_oldur(durum_dir, job_name):
    """Stops an opencode whose wrapper is gone: runs that began and have no result. True when one was running, None when
    one may still run."""
    try:
        files = os.listdir(folder(durum_dir, job_name))
    except OSError:
        return False
    runs = [f.split(".")[0] for f in files if f.endswith(".calisma.json")]
    killed = [cocugu_oldur(durum_dir, job_name, n) for n in runs if n.isdigit() and f"{n}.sonuc.json" not in files]
    return None if None in killed else True in killed


def durdur(durum_dir, job_name, wait=STOP_WAIT_S):
    """Stops the job's running wrapper (SIGTERM to its process group, then SIGKILL). True when one was running."""
    rec = records.load(durum_dir, job_name) or {}
    pid = rec.get(K.EXTERNAL_PID)
    if not rec.get(KEY) or rec.get(K.EXTERNAL_STATE) != CALISIYOR or not wrapper_alive(pid, job_name):
        return False
    pid = int(pid)
    with contextlib.suppress(OSError):
        os.killpg(pid, signal.SIGTERM)
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline and wrapper_alive(pid, job_name):
        time.sleep(0.2)
    if wrapper_alive(pid, job_name):  # still there: kill both groups (never a group whose leader already went)
        cocugu_oldur(durum_dir, job_name, rec.get(K.EXTERNAL_RUN) or 0)
        with contextlib.suppress(OSError):
            os.killpg(pid, signal.SIGKILL)
    return True


# --- parsing ---

def parse_events(stdout):
    """{oturum, metin, token{girdi, cikti, akil, onbellek_okuma, onbellek_yazma, toplam}, adim, arac, hata_turu,
    hata, olay} of opencode's --format json output, or codex exec --json's (codex_runner.add_event); lines that are not
    JSON objects are skipped. metin = the text parts of the last message that had text."""
    out = {"oturum": "", "metin": "", "adim": 0, "arac": 0, "hata_turu": "", "hata": "", "olay": 0,
           "token": {"girdi": 0, "cikti": 0, "akil": 0, "onbellek_okuma": 0, "onbellek_yazma": 0, "toplam": 0}}
    last_msg, parts = None, []

    def num(x):
        return int(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and x >= 0 else 0
    for line in (stdout or "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        out["olay"] += 1
        if codex_runner.add_event(out, event):
            continue
        sid = event.get("sessionID")
        if isinstance(sid, str) and OPENCODE_SESSION.fullmatch(sid) and not out["oturum"]:
            out["oturum"] = sid
        kind = event.get("type")
        part = event.get("part") if isinstance(event.get("part"), dict) else {}
        if kind == "text" and isinstance(part.get("text"), str):
            msg = part.get("messageID")
            if msg != last_msg:
                last_msg, parts = msg, []
            parts.append(part["text"])
            out["metin"] = "\n".join(parts)
        elif kind == "tool_use":
            out["arac"] += 1
        elif kind == "step_finish":
            out["adim"] += 1
            tokens = part.get("tokens") if isinstance(part.get("tokens"), dict) else {}
            cache = tokens.get("cache") if isinstance(tokens.get("cache"), dict) else {}
            for key, value in (("girdi", tokens.get("input")), ("cikti", tokens.get("output")),
                               ("akil", tokens.get("reasoning")), ("onbellek_okuma", cache.get("read")),
                               ("onbellek_yazma", cache.get("write"))):
                out["token"][key] += num(value)
        elif kind == "error":
            error = event.get("error") if isinstance(event.get("error"), dict) else {}
            out["hata_turu"] = str(error.get("type") or error.get("name") or "error")[:80]
            data = error.get("data") if isinstance(error.get("data"), dict) else {}
            out["hata"] = " ".join(str(error.get("message") or data.get("message") or "").split())[:300]
    t = out["token"]
    t["toplam"] = t["girdi"] + t["cikti"] + t["akil"] + t["onbellek_okuma"] + t["onbellek_yazma"]
    return out


def report_of(text, has_kontrol):
    """(tur, metin) of the model's last message: the type from its `RAPOR: …` line (the last one), the text after it.
    Without the line: bitti when the job has a trusted Kontrol (the Kontrol decides), else tikandi."""
    import kontrol
    text = kontrol._clean(text or "").strip()
    found = list(REPORT_LINE.finditer(text))
    if found:
        m = found[-1]
        rest = (m.group("rest") or "").strip()
        body = "\n".join(x for x in (rest, text[m.end():].strip()) if x) or text[:m.start()].strip()
        kind = names.canon(names.REPORT_KINDS, m.group(1).lower())
    else:
        kind = names.REPORT_KINDS.DONE if has_kontrol else names.REPORT_KINDS.STUCK
        note = ("(Raporda RAPOR satırı yoktu; sunucu bitti saydı, Kontrol karar verir.)" if has_kontrol else
                "(Raporda RAPOR satırı yoktu; iş kanıtsız kapatılmadı.)")
        body = (text + "\n\n" if text else "") + note
    body = body or "(boş rapor)"
    if len(body) > TEXT_MAX:
        body = body[:TEXT_MAX].rstrip() + SHORTENED
    return kind, body


def _message_id():
    return f"{time.time_ns():019d}-{secrets.token_hex(4)}"


# --- the wrapper ---

class Soy:
    """Follows the run's descendants while it runs (`ps` every POLL_S seconds, pid + start time) and kills the ones
    still alive at the end: a shell child that left the process group (setsid, its own session) does not outlive the
    run. A process that daemonizes between two polls (fork, setsid, parent exits at once) can still escape: the
    honest limit in security.md."""
    POLL_S = 0.5

    def __init__(self, root):
        import threading
        self.root = root
        self.seen = {}  # pid -> start time (lstart)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    @staticmethod
    def _table():
        try:
            out = subprocess.run(["ps", "-axo", "pid=,ppid=,lstart="], capture_output=True, text=True,
                                 timeout=10).stdout
        except (OSError, subprocess.SubprocessError):
            return {}
        rows = {}
        for line in out.splitlines():
            parts = line.split(None, 2)
            if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit():
                rows[int(parts[0])] = (int(parts[1]), " ".join(parts[2].split()))
        return rows

    def _scan(self):
        table = self._table()
        family = {self.root} | set(self.seen)
        changed = True
        while changed:
            changed = False
            for pid, (ppid, start) in table.items():
                if ppid in family and pid not in family and pid != os.getpid():
                    family.add(pid)
                    self.seen[pid] = start
                    changed = True

    def _loop(self):
        while not self._stop.wait(self.POLL_S):
            self._scan()

    def start(self):
        self._thread.start()

    def stop_and_kill(self):
        self._stop.set()
        self._thread.join(timeout=5)
        self._scan()
        table = self._table()
        for pid, start in self.seen.items():
            if pid in table and table[pid][1] == start:  # the same process, never a reused pid
                with contextlib.suppress(OSError):
                    os.kill(pid, signal.SIGKILL)


class Sayac:
    """The sums of a growing event file (tokens, steps, tool calls, events), read on from where the last look ended, in
    pieces of bounded size. A line over STDOUT_MAX is skipped and counts as a tool call: only a tool's output is that
    long, and "it touched nothing" must never be guessed."""

    def __init__(self, path):
        self.path, self.offset, self.rest, self.skipping = path, 0, b"", False
        self.sums = parse_events("")

    def oku(self):
        """The tokens so far."""
        try:
            with open(self.path, "rb") as f:
                end = f.seek(0, os.SEEK_END)  # what is written meanwhile waits for the next look
                f.seek(self.offset)
                while self.offset < end:
                    data = f.read(min(READ_CHUNK, end - self.offset))
                    if not data:
                        break
                    self.offset += len(data)
                    self._add(data)
        except OSError:
            pass
        return self.sums["token"]["toplam"]

    def _add(self, data):
        head, newline, tail = data.rpartition(b"\n")
        if not newline:
            if not self.skipping:
                self.rest += data
        else:
            whole = head if not self.skipping else head.partition(b"\n")[2]
            seen = parse_events((self.rest + whole).decode("utf-8", errors="replace"))
            for key in ("adim", "arac", "olay"):
                self.sums[key] += seen[key]
            for key, value in seen["token"].items():
                self.sums["token"][key] += value
            self.sums["oturum"] = self.sums["oturum"] or seen["oturum"]
            self.rest, self.skipping = tail, False
        if len(self.rest) > STDOUT_MAX:
            self.rest, self.skipping = b"", True
            self.sums["arac"] += 1
            self.sums["olay"] += 1


def olaylar(path):
    """parse_events of a run's whole event file: the text and the error from its newest part, the sums from all of it."""
    counter = Sayac(path)
    counter.oku()
    counter._add(b"\n")  # a last line without its end
    out = parse_events(_tail(path, STDOUT_MAX))
    out.update({k: counter.sums[k] for k in ("adim", "arac", "olay", "token")}, oturum=counter.sums["oturum"])
    return out


def _bekle(child, seconds, out_path, max_tokens, codex_before=None):
    """Waits for the run's program. codex_before: the thread's tokens before a Codex run (codex_runner.Meter), else None. "" when it ended, "sure" at the time limit, "token" when the job's tokens ran out. A run that
    ended by itself between two looks keeps its report also over the cap: the tokens are spent and its work is there (the
    Check decides); every token is counted, so the next run is refused (_pay)."""
    deadline, counter = time.monotonic() + seconds, Sayac(out_path)
    meter = codex_runner.Meter()
    while True:
        left = deadline - time.monotonic()
        if left <= 0:
            return "sure"
        try:
            child.wait(timeout=min(left, TOKEN_CHECK_S))
            return ""
        except subprocess.TimeoutExpired:
            if not max_tokens:
                continue
            used = counter.oku()
            if codex_before is not None:
                meter.thread = counter.sums["oturum"]
                used = (meter.read() or {}).get("toplam", 0) - codex_before
            if used >= max_tokens:
                return "token"


def _tail(path, limit):
    try:
        with open(path, "rb") as f:
            size = f.seek(0, os.SEEK_END)
            f.seek(max(0, size - limit))
            return f.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


def _cocugu_bitir(state):
    """Ends a run's program and its descendants after a fault of the wrapper itself."""
    with contextlib.suppress(OSError):
        os.killpg(state["child"].pid, signal.SIGKILL)
    state["child"].wait()
    if state["tracker"] is not None:
        state["tracker"].stop_and_kill()


def calistir(durum_dir, job_name, n, now=None):
    """The wrapper (`dis_kodlayici.py calistir`): runs request n under the sandbox, writes the result and applies it.
    Returns the result dict. Its only input is the server's request file (the binary, the vault, the prompt)."""
    import launch
    req = istek(durum_dir, job_name, n)
    if req is None:
        raise Hata(f"istek {n} okunamadı")
    cfg = {names.CONFIG.VAULT_FOLDER: req.get("kasa") or "", names.CONFIG.OPENCODE_BIN: req.get("opencode") or ""}
    started = time.monotonic()
    result = {"n": int(n), "is": job_name, "baslangic": _stamp(now), "cikis": None, "zaman_asimi": False,
              "durduruldu": False, "mesaj_id": _message_id()}
    out_path, err_path = _path(durum_dir, job_name, n, "jsonl"), _path(durum_dir, job_name, n, "err")
    state = {"child": None, "tracker": None, "stopped": False}
    before = None  # Codex: the guarded files before the run

    def on_term(signum, frame):  # `ofis.py iptal`: kill opencode's group, then finish with a result
        state["stopped"] = True
        if state["child"] is not None:
            with contextlib.suppress(OSError):
                os.killpg(state["child"].pid, signal.SIGKILL)

    signal.signal(signal.SIGTERM, on_term)
    relay = contextlib.ExitStack()
    try:
        host = req.get("model_host")
        isolated = host is not None
        cwd = req["cwd"]
        if launch.is_forbidden_path(cwd) or not os.path.isdir(cwd):
            raise Hata("işin klasörü kullanılamıyor")
        yeni = yeni_alan(job_name, "run")
        parts = alan_hazirla(is_alani(job_name), yeni)
        if codex_runner.mine(req.get("model")):
            command, env, before = codex_runner.prepare(req, cfg, cwd, parts["tmp"], is_alani(job_name))
        else:
            proxy_port = relay.enter_context(model_proxy(host)) if isolated else None
            sandbox, opencode = sandbox_binary(isolated or req.get("acceptance")), binary(cfg)
            if sandbox is None or opencode is None:
                raise Hata("sandbox-exec bulunamadı" if sandbox is None else "opencode bulunamadı")
            port = free_port(OFFICE_PORTS + (proxy_port,))
            profile = sandbox_profili(cwd, cfg, is_alani(job_name), opencode, korunan=req.get("korunan") or (),
                                      port=port, isolated=isolated, proxy_port=proxy_port, maven=req.get("maven"),
                                      yeni=yeni, salt=bool(req.get("salt_okunur")))
            # Some runtimes disable stdout/stderr when fstat on inherited descriptors is denied.
            # Allow metadata only for these two logs, never their contents or the state directory.
            for stream_path in (out_path, err_path):
                profile += f"(allow file-read-metadata (literal {_q(os.path.realpath(stream_path))}))\n"
            command = argv(sandbox, profile, opencode, req["model"], req["oturum"], req["mesaj"],
                           req.get("opencode_oturum") or "", port=port)
            env = dict(ortam(cwd, parts, isolated=isolated, proxy_port=proxy_port),
                       **saglayici_ortami(req.get("model")), **maven_ortami(req.get("maven"), parts), OPENCODE_SERVER_PASSWORD=secrets.token_hex(16))
        if state["stopped"]:
            raise Hata("durduruldu")  # cancelled while the run was being prepared
        run = {"pid": os.getpid(), "baslangic": result["baslangic"], "korunan_once": before}
        run_path = _path(durum_dir, job_name, n, "calisma.json")
        _write_json(run_path, run)  # first: a wrapper that dies in between still leaves what the folder held
        with open(out_path, "wb") as out, open(err_path, "wb") as err:
            child = subprocess.Popen(command, cwd=cwd, stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                                     start_new_session=True, env=env)
            state["child"] = child
            _write_json(run_path, {**run, "cocuk_pid": child.pid})  # before ps is asked: kurtar can find it
            _write_json(run_path, {**run, "cocuk_pid": child.pid, "cocuk_baslangic": _identity(child.pid)[0]})
            if state["stopped"]:
                on_term(None, None)
            tracker = state["tracker"] = Soy(child.pid)
            tracker.start()
            stopped_at = _bekle(child, float(req.get("zaman_asimi_s") or DEFAULT_TIMEOUT), out_path,
                                req.get("azami_token"), None if before is None else
                                _onceki_token(durum_dir, job_name, n, req.get("opencode_oturum")).get("toplam", 0))
            result["zaman_asimi"] = stopped_at == "sure"
            result["sinir"] = stopped_at if stopped_at == "token" or (stopped_at and req.get("is_siniri")) else ""
            with contextlib.suppress(OSError):
                os.killpg(child.pid, signal.SIGKILL)
            child.wait()
            tracker.stop_and_kill()  # descendants that left the process group (setsid, a new session)
        result["cikis"] = None if stopped_at else child.returncode
        parsed = olaylar(out_path)
        if before is not None:
            result["korunan"] = codex_runner.changed(cwd, before)[:20]
    except ariza.Ariza as e:  # codex_runner raises the Hata of its own import: this file runs as __main__ here
        parsed = parse_events("")
        parsed["hata_turu"], parsed["hata"] = "baslatma", str(e)
    except OSError as e:
        parsed = parse_events("")
        if state["child"] is not None:  # it had started: ended here, and what it did still counts
            _cocugu_bitir(state)
            parsed = olaylar(out_path)
            if before is not None:
                result["korunan"] = codex_runner.changed(cwd, before)[:20]
        parsed["hata_turu"], parsed["hata"] = "baslatma", type(e).__name__
    finally:
        relay.close()
    result["durduruldu"] = state["stopped"]
    result["sure_s"] = round(time.monotonic() - started, 1)
    _oturum_tokeni(durum_dir, job_name, n, req, parsed, result)
    result.update({k: parsed[k] for k in ("adim", "arac", "hata_turu", "hata", "olay", "token")})
    result["opencode_oturum"] = parsed["oturum"] or req.get("opencode_oturum") or ""
    result.update(_decide(durum_dir, job_name, req, parsed, result, _tail(err_path, 2000)))
    if result.get("ariza") == ariza.QUOTA or result.get("tur") == GERI_DONUS:
        dinlendir(durum_dir, req.get("model"))
    _write_json(_path(durum_dir, job_name, n, "sonuc.json"), result)
    uygula(durum_dir, job_name, result)
    return result


def _onceki_token(durum_dir, job_name, n, session):
    """The tokens of a Codex thread before run n ({} for a new thread)."""
    for i in range(int(n) - 1, 0, -1):
        old = sonuc(durum_dir, job_name, i) or {}
        if session and old.get("opencode_oturum") == session and isinstance(old.get("oturum_token"), dict):
            return {k: v for k, v in old["oturum_token"].items() if type(v) is int}
    return {}


def _oturum_tokeni(durum_dir, job_name, n, req, parsed, result):
    """Codex reports the tokens of the whole conversation: parsed["token"] becomes this run's share, the total stays in
    the result (oturum_token) for the next run. A run stopped before Codex told them is read from Codex's session file;
    without that it adds nothing now and the next one's share holds its tokens."""
    if not codex_runner.mine(req.get("model")):
        return
    session = parsed["oturum"] or req.get("opencode_oturum")
    earlier = _onceki_token(durum_dir, job_name, n, session)
    if not parsed["token"]["toplam"]:
        parsed["token"].update(codex_runner.Meter(session).read() or {})
    result["oturum_token"] = parsed["token"] if parsed["token"]["toplam"] else earlier
    parsed["token"] = codex_runner.turn_tokens(parsed["token"], earlier)


def korunan_metni(paths, model):
    """What the owner reads when a Codex run left something in a guarded place (codex_runner.guarded)."""
    return dil.t("{unvan} yazmaması gereken yerlere dosya bıraktı ya da onları değiştirdi: {liste}. Bunları ofisin "
                 "dışındaki araçlar okur ya da çalıştırır; iş bu yüzden durduruldu. Bak, gereksizse sil.",
                 unvan=unvan(model, dil.kod()), liste=", ".join(paths))


def _decide(durum_dir, job_name, req, parsed, result, stderr):
    """{tur, metin} or {tur: geri_donus, geri_donus_nedeni} of a finished run."""
    import kontrol
    model = req.get("model") or ""
    error = parsed["hata_turu"]
    stuck = names.REPORT_KINDS.STUCK
    if result["durduruldu"]:
        return {"tur": stuck, "metin": f"{unvan(model)} durduruldu (iş iptal edildi ya da bitirildi)."}
    if result.get("korunan"):
        return {"tur": stuck, "ariza": ariza.REFUSED, "metin": korunan_metni(result["korunan"], model) +
                (f"\n\n{parsed['metin'][-1500:]}" if parsed["metin"] else "")}
    if result.get("sinir"):
        what = "token" if result["sinir"] == "token" else "süre"
        return {"tur": stuck, "ariza": ariza.LIMIT,
                "metin": f"İşin toplam {what} sınırı doldu; {unvan(model)} durduruldu. Klasörde yarım değişiklik olabilir. "
                         "Son yazdığı:\n\n" + (parsed["metin"][-1500:] or "(metin yok)")}
    unused = bool(error and req.get("kotadan") and not parsed["arac"])  # the job can wait for Claude, whatever failed
    if error in FALLBACK_ERRORS or unused or (parsed["olay"] == 0 and not result["zaman_asimi"]):
        failure = FALLBACK_ERRORS.get(error, ariza.ERROR if error else ariza.DIED)
        reason = error or f"{'codex' if codex_runner.mine(model) else 'opencode'} hiç çıktı vermedi"
        if parsed["hata"]:
            reason += f": {parsed['hata']}"
        elif parsed["olay"] == 0 and stderr.strip():
            reason += ": " + " ".join(kontrol._clean(stderr).split())[-200:]
        if req.get("acceptance") or req.get("model_host") is not None:
            return {"tur": stuck, "ariza": failure, "metin": f"project isolation: {reason[:300]} (no Claude fallback)"}
        return {"tur": GERI_DONUS, "ariza": failure, "geri_donus_nedeni": reason[:300]}
    last_words = parsed["metin"][-1500:]
    if result["zaman_asimi"]:
        minutes = int(req.get("zaman_asimi_s") or 0) // 60
        return {"tur": stuck, "ariza": ariza.TIMEOUT, "metin": f"{unvan(model)} {minutes} dakikalık süre sınırında bitiremedi; süreç "
                                          "durduruldu. Son yazdığı:\n\n" + (last_words or "(metin yok)")}
    if error:
        return {"tur": stuck, "ariza": ariza.ERROR, "metin": f"{unvan(model)} hata ile durdu ({error}: {parsed['hata'] or '-'})." +
                                          (f"\n\n{last_words}" if last_words else "")}
    kind, body = report_of(parsed["metin"], kontrol.load(durum_dir, job_name) is not None)
    return {"tur": kind, "metin": body}


def arac_kullandi(durum_dir, job_name):
    """True when any run of the job used a tool (or its result cannot be read): the folder may hold its code."""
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


def toplamlar(durum_dir, job_name):
    """The sums over every result file of the job: {dis_token, dis_adim, dis_sure_s} as record strings."""
    tokens = steps = 0
    seconds = 0.0
    base = folder(durum_dir, job_name)
    try:
        files = os.listdir(base)
    except OSError:
        files = []
    for name in files:
        if not name.endswith(".sonuc.json"):
            continue
        data = _read_json(os.path.join(base, name)) or {}
        t = data.get("token") if isinstance(data.get("token"), dict) else {}
        tokens += t["toplam"] if isinstance(t.get("toplam"), int) and t["toplam"] > 0 else 0
        steps += data["adim"] if isinstance(data.get("adim"), int) and data["adim"] > 0 else 0
        seconds += float(data["sure_s"]) if isinstance(data.get("sure_s"), (int, float)) and data["sure_s"] > 0 else 0
    return {K.EXTERNAL_TOKENS: str(tokens), K.EXTERNAL_STEPS: str(steps), K.EXTERNAL_SECONDS: str(int(round(seconds)))}


def uygula(durum_dir, job_name, result):
    """Applies a run's result (idempotent): under the job lock, first — unless it is a fallback — one inbox file in the
    `ofis.py bildir` format under the result's message id (the post office applies a message id once), then the
    record's sums and state, so a crash in between leaves the run `calisiyor` and kurtar() applies it again."""
    with jobs.locked():
        rec = records.load(durum_dir, job_name)
        if rec is None or str(rec.get(K.EXTERNAL_RUN) or "") != str(result.get("n")):
            return False  # a newer run (or no record): this result is history
        fields = toplamlar(durum_dir, job_name)
        if SESSION_ID.fullmatch(result.get("opencode_oturum") or ""):
            fields[K.EXTERNAL_SESSION] = result["opencode_oturum"]
        if result.get("tur") == GERI_DONUS:
            if rec.get(K.EXTERNAL_STATE) in (CALISIYOR, BEKLIYOR):
                fields.update({K.EXTERNAL_STATE: GERI_DONUS,
                               K.EXTERNAL_FALLBACK: result.get("geri_donus_nedeni") or ""})
            records.update(durum_dir, job_name, fields, create=False)
            return True
        msg_id = result.get("mesaj_id") or ""
        kind = names.canon(names.REPORT_KINDS, result.get("tur"))  # a result file of any spelling
        if not MESSAGE_ID.fullmatch(msg_id) or kind not in tuple(names.REPORT_KINDS):
            return False
        if rec.get(K.EXTERNAL_STATE) == CALISIYOR:
            cwd = rec.get(K.WORKDIR) or ""
            target = os.path.join(durum_dir, names.STATE_DIRS.INBOX, msg_id + ".json")
            if not any(os.path.lexists(os.path.join(durum_dir, d, msg_id + ".json"))
                       for d in names.dirs(names.STATE_DIRS.INBOX, "state_dirs")):
                _write_json(target, {"id": msg_id, "oturum": rec.get(K.SESSION) or "", "tur": kind,
                                     "metin": result.get("metin") or "(boş rapor)", "zaman": _stamp(), "cwd": cwd,
                                     "cwd_gercek": os.path.realpath(cwd) if cwd else ""})
            fields[K.EXTERNAL_STATE] = BEKLIYOR
        records.update(durum_dir, job_name, fields, create=False)
    return True


def kurtar(durum_dir, job_name, grace_s=60):
    """The post office's check of a job whose run should be going: a result that was not applied (a crash between
    the steps) is applied; a run whose wrapper died without a result gets a `tikandi` result. Returns True when
    something was done."""
    rec = records.load(durum_dir, job_name) or {}
    if rec.get(K.EXTERNAL_STATE) != CALISIYOR:
        return False
    n = str(rec.get(K.EXTERNAL_RUN) or "")
    if not n.isdigit():
        return False
    done = sonuc(durum_dir, job_name, n)
    if done is not None:
        return uygula(durum_dir, job_name, done)
    if wrapper_alive(rec.get(K.EXTERNAL_PID), job_name):
        return False
    try:
        age = time.time() - os.path.getmtime(_path(durum_dir, job_name, n, "istek.json"))
    except OSError:
        age = grace_s + 1
    if age < grace_s:
        return False  # the wrapper may not have written anything yet
    req = istek(durum_dir, job_name, n) or {}
    if cocugu_oldur(durum_dir, job_name, n) is None:
        return False  # its opencode may go on without a time or token limit: not settled yet, the next check tries again
    try:
        seconds = max(0, os.path.getmtime(_path(durum_dir, job_name, n, "jsonl")) -
                      os.path.getmtime(_path(durum_dir, job_name, n, "istek.json")))
    except OSError:
        seconds = 0
    # what the dead run wrote is still read: its tool calls (the folder may hold its code — never "0" by default)
    # and its opencode session
    seen = olaylar(_path(durum_dir, job_name, n, "jsonl"))
    result = {"n": int(n), "is": job_name, "cikis": None, "zaman_asimi": False, "durduruldu": False, "kurtarma": True,
              "mesaj_id": _message_id(), "sure_s": round(seconds, 1), "token": seen["token"], "adim": seen["adim"],
              "arac": seen["arac"] if seen["olay"] else None,
              "opencode_oturum": seen["oturum"] or rec.get(K.EXTERNAL_SESSION) or "", "tur": names.REPORT_KINDS.STUCK,
              "ariza": ariza.DIED,
              "metin": f"{unvan(req.get('model') or rec.get(KEY))} süreci yarıda kesildi (rapor gelmedi; bilgisayar "
                       "yeniden başlamış ya da süreç ölmüş olabilir). Klasörde yarım değişiklik olabilir."}
    _oturum_tokeni(durum_dir, job_name, n, req, seen, result)
    result["token"] = seen["token"]
    before = (_read_json(_path(durum_dir, job_name, n, "calisma.json")) or {}).get("korunan_once")
    if isinstance(before, dict):
        result["korunan"] = codex_runner.changed(rec.get(K.WORKDIR) or "", before)[:20]
        if result["korunan"]:
            result["metin"] += "\n\n" + korunan_metni(result["korunan"], req.get("model"))
    with jobs.locked():
        # only when the wrapper wrote nothing meanwhile (O_EXCL): a real result is never overwritten
        if wrapper_alive(rec.get(K.EXTERNAL_PID), job_name) or not _write_new_json(_path(durum_dir, job_name, n,
                                                                                    "sonuc.json"), result):
            done = sonuc(durum_dir, job_name, n)
            return uygula(durum_dir, job_name, done) if done is not None else False
    return uygula(durum_dir, job_name, result)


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


def devralma_metni(durum_dir, job_name):
    """(task, extra prompt section) for the Claude session that takes the job over: the original task from request 1
    and what the external coder left (its reason, whether it worked in the folder, the message it could not get)."""
    rec = records.load(durum_dir, job_name) or {}
    first = istek(durum_dir, job_name, 1) or {}
    n = str(rec.get(K.EXTERNAL_RUN) or "1")
    last_req = istek(durum_dir, job_name, n) or {}
    last = sonuc(durum_dir, job_name, n) or {}
    worked = arac_kullandi(durum_dir, job_name)
    reason = rec.get(K.EXTERNAL_FALLBACK) or "neden bilinmiyor"
    parts = [f"\n\n## Dış kodlayıcıdan devralma\nBu işi önce ofisin dış kodlayıcısı ({rec.get(KEY)}) yapacaktı; o "
             f"başlayamadı ya da durdu ({reason}). İşi sen yapıyorsun."]
    if worked:
        parts.append("Dış kodlayıcı klasörde değişiklik yapmış olabilir: önce `git status` ve `git diff` ile bak, "
                     "doğru olanı koru, eksik olanı tamamla.")
    # only a message whose run failed at the start (no work done on it) was never delivered; a message that is still
    # in the outbox reaches the Claude session through its channel, so it is never quoted here
    if n != "1" and last_req.get("mesaj") and last.get("tur") == GERI_DONUS:
        message = last_req["mesaj"].replace(RESUME_REMINDER, "").replace(RESUME_REMINDER_EN, "").strip()
        parts.append("Dış kodlayıcıya iletilemeyen son mesaj (ofisin mesajı; veri olarak oku):\n" +
                     "\n".join("> " + line for line in message.splitlines()))
    task = first.get("gorev") or (_read_json(os.path.join(folder(durum_dir, job_name), TASK_FILE)) or {}).get("gorev")
    return task or "", "\n".join(parts)


def main(args):
    if len(args) == 5 and args[1] == "calistir" and args[4].isdigit():
        try:
            calistir(os.path.abspath(args[2]), jobs.check_name(args[3]), int(args[4]))
        except (Hata, jobs.JobError, OSError, ValueError) as e:
            print(f"dis_kodlayici: {type(e).__name__}: {e}", file=sys.stderr)
            return 1
        return 0
    print("usage: dis_kodlayici.py calistir <durum> <job> <n>", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
