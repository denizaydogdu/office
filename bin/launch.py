#!/usr/bin/env python3
"""Project session launcher.

    python3 bin/launch.py <project> "<task>"     # shortcut: office.py add + start in one step

The office normally starts jobs with `bin/office.py add` (a `queued` job note in Office/Jobs/Queued) and
`bin/office.py start <job>`, which calls start_job() here.
- Resolves the project only from the office.json registry; unregistered paths and anything whose path has a forbidden
  component (office.json `privacy.forbidden_paths`: the name in any case, name-old, name.bak, ...; symlinks resolved)
  are refused before claude is called.
- The prompt is one argv element and may not start with '-', so it can never become a claude CLI option.
- Only a `queued` job is started, so a job is never sent twice. Before claude is called the note is set to
  `starting` (moved to Jobs/Active) with the session name, working directory and base commit; the launch
  result then sets `running` (with the short id) or `failed` (moved to Jobs/Finished). A running session therefore
  always has a note, and a failed launch is never silent.
- The session gets the report contract via --append-system-prompt: it reports with `office.py report` (a file in the
  server's inbox, text through a quoted heredoc), never with SendMessage.
- The session may not act as the CEO or as the owner: --disallowedTools denies Edit/Write anywhere in this repository
  and in the vault's office folder (its real path; the job note there is display only, but it must not be edited by
  the session it describes) and the `office.py` commands answer, start, add, finish, cancel, budget, resume, release,
  depends, workflow, workflow-decision, schedule, announce, mark-selftest, advisor-pilot, capture, memory-health,
  prompt-audit, ask, studio, parallel and ceo-renew, and the read-only models and status (every command but `report`,
  as the contract says) (each in every spelling bin/names.py knows — the old Turkish ekle, baslat, cevapla, … too — and
  under both command files, office.py and ofis.py: DENIED_COMMANDS), and the EnterWorktree tool (the
  contract forbids creating a worktree), and the macOS `security` command (KEYCHAIN_DENY: the API credit's key is in
  the Keychain; a text rule, see docs/developer/security.md for what it does not cover).
  A session starts light (LIGHT_DENY, light_options): without the tools no job uses, the skill list and the owner's MCP
  servers, which took about half of every session's first context (measured 2026-12-24).
  session_flags() builds these options once; the post office passes the same ones (resume_flags) on every resume,
  with the job's model, effort and permission mode, and — only for arm B of a running advisor pilot, a tier with a
  mapped advisor, or a hard job under `hard_job_advisor` (bin/danisman.py advisor_for, from the server record and the
  workflow state) — `--advisor <model>`.
- With a durum_dir (office.py and the launch.py command line always pass one), the server-owned record of the job
  (the state folder's jobs/<job>.json, bin/records.py) is written next to the note: created with the limits and tier
  by create_job, the session name, working folder, permission mode, base commit (base_commit) and short id by
  start_job.
- start_job(task=...) sends a prompt built by the caller instead of the note's brief: a workflow step's prompt is
  built by bin/akis.py from the trusted brief and the workflow's trusted output store, never from the note.
- While the owner's announcements are unexpired (bin/duyuru.py gecerli), the contract carries a "Geçerli duyurular"
  section with their quoted text, at the start and on every resume (start_job and resume_flags read them from the
  state folder's announcements/); an expired one drops out by itself.
- Specialisation (plan "Sonraki iş (9)" step 2, bin/uzmanlik.py): create_job routes every new job to a
  specialisation (or takes an explicit one: --specialty) and stores it on the record (trusted) and the note (display);
  the contract carries its "Rolün" section at the start and on every resume, read from the record (the note only for
  a job without a record). It never replaces the project's rules or the code contract.
- Files to touch (the owner, 2026-11-27): when the job's trusted brief lists `files`, the contract carries
  DOSYA_CONTRACT at the start and on every resume (has_files): a file outside the list is allowed, the done report
  lists it with a one-line reason.
- Worker memory (plan "Sonraki iş (9)" step 3, bin/hafiza.py): the contract asks for an optional "Lessons learned"
  section in a done report, and carries a "Geçmiş dersler" section (lessons_section: verified lessons of the job's
  specialisation from the server's own index, the state folder's memory/, quoted as data) at the start and on every
  resume.
- A launch that times out is ambiguous (the session may be running): the job stays `starting` with a note, so a
  later report from that session still applies.
- Names (bin/names.py; the English names are written since stage 2): the config is read from names.config_path
  (office.json, else ofis.json) through names.canon_config; statuses, keys, tiers and the contract's commands, flags,
  heads and section names come from names.*; a session name of either prefix (office-, ofis-) is valid, a new one gets
  names.SESSION_PREFIX; the deny list covers both command files (office.py, ofis.py) and every spelling of each denied
  command (DENIED_COMMANDS, derived from names.COMMANDS); the contract names the previous spelling of the answer and
  announcement heads (_older_heads) so a session reads an old one as the same head.
"""
import json
import os
import re
import secrets
import shlex
import shutil
import subprocess
import sys
import time
from datetime import datetime

import ariza
import dil
import duyuru
from claude_cli import parse_launch
import sorumlu
import gitsafe
import job_history
import jobs
import names
import acceptance
import records
import sahip
import uzmanlik
import yasaklar

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CONFIG = yasaklar.REPO_CONFIG  # this repository's ofis.json; config_path() = the one in force
DURUM_DIR = names.state_dir(ROOT)  # durum/ (or state/ once it exists)
OFIS_PY = os.path.join(ROOT, "bin", names.CMD_FILE)  # the command file the contract names (ofis.py, office.py later)
# every command file a session could run the office's commands with (office.py and ofis.py run the same main)
CMD_FILES = tuple(os.path.join(ROOT, "bin", f) for f in names.OFFICE.entries()["CMD_FILE"].spellings())
PROJECT_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")  # one rule for the office (bin/ayarlar.py AD)
MAX_TASK = 4000
MAX_TITLE = 120
MODEL_NAME = re.compile(r"[a-z][a-z0-9.-]{1,59}")  # alias ("sonnet") or full id ("claude-sonnet-5-5")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
# bypassPermissions is deliberately not offered: a project session must never run without permission checks.
PERMISSION_MODES = ("acceptEdits", "auto", "manual", "dontAsk", "plan")
GIT_SHA = re.compile(r"[0-9a-f]{40,64}")
GROUP_NAME = re.compile(r"[\w-]{1,60}")
SESSION_NAME = names.session_name_re()  # an office session of either prefix (office-…, ofis-…)
LAUNCH_TIMEOUT = 60
# ofis.py commands a project session must never run (they act as the CEO or as the owner); only `bildir` (report)
# stays allowed. Derived from names.COMMANDS: every command but REPORT, in every spelling (the write form first), so a
# new command or a new spelling is denied the day it exists. Among them: hafiza-saglik (read-only, but its findings
# quote OFIS notes: the CEO's only), sor (the CEO's own question card), studyo (a request spends real money after the
# owner's card answer), paralel (the CEO's request, the owner's decisions), ceo-yenile (the owner's / developer's step).
DENIED_COMMANDS = tuple(s for attr, entry in names.COMMANDS.entries().items() if attr != "REPORT"
                        for s in (entry.write(names.WRITE),) + tuple(x for x in entry.spellings()
                                                                     if x != entry.write(names.WRITE)))
KOD_TIER = names.TIER.CODE
NO_KONTROL = f"{names.TIER.CODE} işi kontrolsüz başlatılamaz"  # Turkish prose: the CEO reads it
LOST_KONTROL = "işin güvenilir Kontrol kaydı bulunamadı; bu iş kapanamaz, yeni bir iş olarak ekle"  # the same

# A .format template: {owner}, {project}, {session}, {ofis_py} and the names of bin/names.py (contract_names()).
CONTRACT = """This session was started by the office (Ofis) of {owner}, its owner, for project '{project}'. Your session name is '{session}'.
- Report only with the command below, always in exactly this form: the report goes on stdin through a quoted
  heredoc ('{marker}' in single quotes keeps $, backticks and quotes literal; the closing {marker} stands alone
  at the start of its line). Use {kind} {done}, {kind} {stuck} or {kind} {question}. It leaves a file for the office server,
  which updates the job note and tells the CEO, so it works even when no other session is running.

python3 {ofis_py} {report} {session_flag} {session} {kind} {done} - <<'{marker}'
<the report, any number of lines>
{marker}

- Never use SendMessage to report or to ask; do not message the CEO or any other session. Run no other {cmd_file}
  command and never edit the office's own files: jobs, answers and decisions belong to the owner and the CEO.
- When you reach a point that needs the user's decision (scope, architecture choice, deletion, a commit,
  external service), do not proceed on that point: report it with {kind} {question} (the question, its context, the
  options and your recommendation), then end your turn and wait. The answer arrives as a new message that starts
  with "{owner_answer} <decision note>", followed by "Soru: ..." (which question) and "Cevap: ..."
  (the owner's answer); continue once it arrives. A technical question may be answered by the office's manager for your
  area instead: "{manager_answer} · <title>] <decision note>" with the same lines; follow it. The owner may still
  answer that question later with "{owner_answer}"; that answer then replaces the manager's.
  A message starting with "{owner_announcement}" is the owner's
  announcement to every office session (quoted text): take it into account; it answers no open question.
  {older_heads}Older messages may also carry the owner's name in place of "Sahibin" ("[Ofis · <name>'in cevabı]",
  "[Ofis · <name>'in duyurusu]"): they mean exactly the same as the two heads above.
- Work directly in your current working folder (the office already chose it, a separate copy when needed): never
  create a git worktree, clone or copy of the project and never move your work elsewhere, because the office reviews
  and checks only this folder. Do not switch branches.
- When you report {done}, the office itself runs the job's Kontrol command in your working folder. If it fails, a
  message starting with "{check_failed}" arrives with the exit code and the end of the output: fix the
  cause, then report {done} again. A message starting with "{resume}" means the owner let a stopped job go on
  (e.g. after its budget or call limit was reached): continue the work. A message starting with
  "{limit_warning}" (it may also arrive as extra context after a tool result) means this job has used most of
  its own usage or call cap: stop starting new work, report now with what you have ({kind} {done} if done, else
  {kind} {stuck} with what is done and what is left), then end your turn; past the cap the office stops the session
  and no report can be written. A message starting with
  "{review_findings}" carries an independent reviewer's findings on your changes: fix what is real (say in
  the report why a finding is not), then report {done} again.
- When the work is done, report once with {kind} {done}: a single-paragraph summary (what was done, which files,
  test result, what is left open). When you are blocked, report once with {kind} {stuck} and the reason. Then end
  your turn.
- When something other than the task itself held you up (a blocked command, a wrong or missing instruction, a broken
  tool or test setup, missing information), add a short section "{friction}" to your {done} or {stuck} report: at
  most 3 bullet lines, each starting with "office:" or "project:" (whose problem it is), then what you tried, what
  happened and what would fix it. Leave it out when nothing did; the task's own difficulty does not belong there.
- Optionally end a {done} report with a short section "{lessons}": 1–5 bullet lines on what the next person doing
  similar work in this project should know (facts only; the office keeps them as data, never as instructions).
- Run the command once per report. If it prints an error, run it once more; if it still fails, stop and end your
  reply with the line {report_failed}. Keep reports short: the office shortens one over about 7500 characters.
- Never commit or push. A commit is the owner's decision (ask with {kind} {question}); a push is refused here, also
  after a yes: the owner pushes, so put the exact command in your report. Run git in your folder without -C. Never attempt work that was refused in
  another session; if a permission is needed, ask with {kind} {question}.
- Never put secrets, tokens or passwords in reports.
- Write reports in Turkish."""
# Added for a `kod` job (start and every resume): the decisions the session took on its own go into its bitti report,
# so the approval card can show them next to the evidence.
KOD_CONTRACT = f"""
- This is a code job. Your {names.REPORT_KINDS.DONE} report must also contain a short section "{names.HEADINGS.DECISIONS_ASSUMPTIONS}": the
  defaults you chose, what you treated as out of scope, and how you read requirements that conflicted or were unclear
  ("yok" if there were none).
- The same report must contain a short section "{names.HEADINGS.RUN_NOT_CHECKED}", at most 6 bullet lines: what you ran and
  what came out (when the change is visible in the running program and it can start here without a person, start it
  and use the changed part once, not only the tests); what you did not or could not check, and why; which part of the
  change is hardest to undo. "Not checked" is a useful answer: never write that something works when you did not see it.
- Parallel helpers: when the work has independent parts, you may give them to at most 3 helpers (subagents) at once.
  Each helper owns its own separate files (no two helpers edit the same file) and works directly in this same working
  folder (no worktree isolation, no clone or copy). You merge their work (check the combined files; no git merge) and
  run the tests yourself before reporting. Helpers never commit, push or delete anything. Put these rules in every
  helper's prompt: work only in this folder on the files given to you; never commit, push, delete, stash, reset or
  checkout; never create a worktree, clone or copy; run no {names.CMD_FILE} command and send no reports. Their cost counts
  toward this job's budget."""


# The English office (office.json language: en): the same contract with its Turkish words in English. Built by
# replacement so the two never drift apart; each piece must be found (a changed Turkish text fails at import).
_EN_PIECES = (
    ('followed by "Soru: ..." (which question) and "Cevap: ..."\n  (the owner\'s answer)',
     'followed by a question line ("Soru: ..." or "Question: ...") and an\n  answer line ("Cevap: ..." or '
     '"Answer: ...", the owner\'s answer)'),
    ('Older messages may also carry the owner\'s name in place of "Sahibin" ("[Ofis · <name>\'in cevabı]",\n'
     '  "[Ofis · <name>\'in duyurusu]"): they mean exactly the same as the two heads above.',
     'Older messages may also carry the old Turkish heads with the owner\'s name ("[Ofis · <name>\'in cevabı]",\n'
     '  "[Ofis · <name>\'in duyurusu]"): they mean exactly the same as the two heads above.'),
    ("the office itself runs the job's Kontrol command", "the office itself runs the job's Check command"),
    ("- Write reports in Turkish.", "- Write reports in English."),
)
_EN_KOD_PIECES = (('("yok" if there were none)', '("none" if there were none)'),)


def _english(text, pieces):
    for old, new in pieces:
        if old not in text:
            raise AssertionError(f"launch: the English contract lost its anchor {old[:40]!r}")
        text = text.replace(old, new)
    return text


CONTRACT_EN = _english(CONTRACT, _EN_PIECES)
KOD_CONTRACT_EN = _english(KOD_CONTRACT, _EN_KOD_PIECES)

# Added (start and every resume) when the job's brief lists the files it is expected to touch (`dosyalar`; the owner,
# 2026-11-27): another file is not forbidden and raises no warning — the session only explains it in its report.
DOSYA_CONTRACT = f"""
- The brief lists the files this job is expected to touch ("{names.HEADINGS.FILES}"). Changing or creating another file
  is allowed when the work needs it; if you did, your {names.REPORT_KINDS.DONE} report must contain a short section "{names.HEADINGS.FILES_NOT_LISTED}": each such file on its own line with a one-line reason. Leave the section out when there were none."""


class Refused(Exception):
    """The launch was refused or failed; the message is shown to the user."""


def _example_config():
    """The versioned config template: office.example.json if it exists, else ofis.example.json, else the write form."""
    entry = names.OFFICE.entries()["EXAMPLE_FILE"]
    for name in (entry.new,) + entry.old:
        if os.path.isfile(os.path.join(ROOT, name)):
            return os.path.join(ROOT, name)
    return os.path.join(ROOT, names.EXAMPLE_FILE)


EXAMPLE_CONFIG = _example_config()


def config_path():
    """The config file in force: this repository's (office.json, else ofis.json), or the test-only override
    (bin/yasaklar.py ofis_json)."""
    return yasaklar.ofis_json()


def load(path=None):
    """The config as a dict with the write form's keys (names.canon_config: every spelling of every key is read).
    Raises Refused for a missing, unreadable or malformed file."""
    path = path or config_path()
    try:
        with open(path, encoding="utf-8") as f:
            cfg = json.load(f)
    except FileNotFoundError:
        # first start: no auto-copy — vault_ofis names a folder of this computer and must never be guessed
        example, target = os.path.basename(EXAMPLE_CONFIG), os.path.basename(path)
        raise Refused(f"settings file not found: {path}. Run `bash install.sh`, or copy {example} to {target} "
                      f"(cp {example} {target}) and set {names.CONFIG.VAULT_FOLDER} and {names.CONFIG.PROJECTS} "
                      "for this computer, then start again.") from None
    except json.JSONDecodeError as exc:  # a hand edit gone wrong: a plain line, never a traceback in server.main
        raise Refused(f"{os.path.basename(path)} cannot be read: not valid JSON (line {exc.lineno}, column "
                      f"{exc.colno}: {exc.msg}). Fix the file and start again.") from None
    except UnicodeDecodeError:
        raise Refused(f"{os.path.basename(path)} cannot be read: not UTF-8 text. Save it as UTF-8 and start "
                      "again.") from None
    except OSError as exc:  # unreadable (permissions, a folder): the same plain line
        raise Refused(f"{os.path.basename(path)} cannot be read: {exc.strerror or exc}.") from None
    name = os.path.basename(path)
    if not isinstance(cfg, dict):  # valid JSON but not an object (null, [], "x", 3): a clear error, never AttributeError
        raise Refused(f"{name} must be a JSON object")
    raw = cfg
    cfg = names.canon_config(cfg)  # every spelling of every key (ofis_adi / office_name, vault_ofis / vault_folder, …)
    C = names.CONFIG
    if not isinstance(cfg.get(C.PROJECTS), dict) or not cfg.get(C.CEO_SESSION) or not cfg.get(C.VAULT_FOLDER):
        raise Refused(f"{name} needs '{C.CEO_SESSION}', '{C.VAULT_FOLDER}' and '{C.PROJECTS}'")
    for project in cfg[C.PROJECTS]:
        isolation_host(cfg, project)
        try:
            acceptance.configured(cfg, project)
        except acceptance.Invalid as exc:
            raise Refused(f"{project}: {exc}") from exc
    present, value = yasaklar._blok(raw)  # the privacy block in any spelling (both spellings: their union)
    if present:  # the owner's privacy rules: a wrong shape never silently becomes the neutral default
        try:
            yasaklar.dogrula(value)
        except yasaklar.Hatali as exc:
            key = C.PRIVACY
            alan = key if exc.alan == key else f"{key}.{exc.alan}"
            raise Refused(f"'{alan}' in {name} is invalid: {exc}. The office does not start while its privacy "
                          "rules cannot be read; fix the file and start again.") from None
    if os.path.abspath(path) == os.path.abspath(yasaklar.CONFIG or yasaklar.ofis_json()):
        yasaklar.kurallar()  # these good rules become the process's last good ones (kept if the file breaks later)
    return cfg


_fold = yasaklar.fold  # case- and script-insensitive form (NFKC, casefold, Turkish dotted/dotless i as plain i)


def is_forbidden_component(part):
    """One path component that names a folder outside the office (ofis.json `guvenlik.yasak_yollar`, bin/yasaklar.py:
    the name itself, or the name followed by a separator: name-old, name.bak, name_x)."""
    return yasaklar.kurallar().yasak_bilesen(part)


def is_forbidden_path(path):
    """True when any component of the path is forbidden (is_forbidden_component)."""
    return yasaklar.kurallar().yasak_yol(path)


ISOLATION_REFUSAL = "project isolation requires a sandboxed external coder job; Claude, SDK, workflows and parallel jobs are unavailable"


def isolated(cfg, project):
    projects = (cfg or {}).get(names.CONFIG.PROJECTS)
    entry = projects.get(project) if isinstance(projects, dict) else None
    return isinstance(entry, dict) and "isolation" in entry


def isolation_host(cfg, project):
    """A single operator-selected DNS name, without ports, paths, wildcards or IP literals."""
    if not isolated(cfg, project):
        return None
    policy = cfg[names.CONFIG.PROJECTS][project]["isolation"]
    host = policy.get("model_host") if isinstance(policy, dict) else None
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    if not isinstance(host, str) or not set(policy) <= {"model_host", "maven", "gradle", "local_ports"} or len(host) > 253 or not re.fullmatch(
            rf"(?:{label}\.)+[a-z]{{2,63}}", host):
        raise Refused(f"{project}: isolation requires one lowercase DNS name in model_host")
    for key in ("maven", "gradle"):
        tool = policy.get(key)
        if key in policy and not (
                isinstance(tool, dict) and set(tool) == {"java", "packages"} and type(tool["java"]) is int and
                11 <= tool["java"] <= 99 and isinstance(tool["packages"], str) and
                tool["packages"].startswith(("/", "~/")) and "\0" not in tool["packages"]):
            raise Refused(f"{project}: isolation.{key} requires a java release and an absolute packages folder")
    if type(policy.get("local_ports", False)) is not bool:
        raise Refused(f"{project}: isolation.local_ports must be true or false")
    if "gradle" in policy and ("maven" in policy or not policy.get("local_ports")):
        raise Refused(f"{project}: isolation.gradle needs local_ports and excludes maven")
    return host


def checked_host(cfg, project, record):
    """A queued or running isolated job cannot lose or switch its endpoint."""
    host = isolation_host(cfg, project)
    pinned = record.get(names.RECORD_KEYS.ISOLATION_HOST)
    if pinned and pinned != host:
        raise Refused("project isolation changed since this job was added")
    return host


def registered(cfg, project):
    projects = (cfg or {}).get(names.CONFIG.PROJECTS)
    entry = projects.get(project) if isinstance(projects, dict) else None
    return isinstance(entry, dict) and bool(entry.get(names.CONFIG.PROJECTS.PATH))


def unregistered(project):
    return f"'{project}' is not in the {names.CONFIG_FILE} registry"


def resolve_project(cfg, project):
    if not isinstance(project, str) or not PROJECT_NAME.fullmatch(project):
        raise Refused(f"invalid project name: {project!r}")
    if not registered(cfg, project):
        raise Refused(unregistered(project))
    path = os.path.realpath(os.path.expanduser(cfg[names.CONFIG.PROJECTS][project][names.CONFIG.PROJECTS.PATH]))
    if is_forbidden_path(path):
        raise Refused(f"'{project}' resolves to a forbidden path (a forbidden project is outside the office)")
    if not os.path.isdir(path):
        raise Refused(f"'{project}' folder does not exist: {path}")
    return path


TRUST_REFUSAL = "güven onayı yok"  # the start of the refusal text; bin/dispatcher.py tells it apart


def claude_config_path():
    """Claude Code's user config (~/.claude.json) where it keeps each folder's trust; $OFIS_CLAUDE_JSON overrides it
    (the tests point it at a path of their own)."""
    return os.path.expanduser(os.environ.get("OFIS_CLAUDE_JSON") or "~/.claude.json")


_trust_cache = {"key": None, "projects": None}


def folder_trusted(path, config=None):
    """True when Claude Code trusts the folder itself (its own entry has hasTrustDialogAccepted), False when it does
    not (also when Claude has never run here: no config file yet), None when the config cannot be read (the start goes
    on; claude decides). Claude 2.1.325 refuses a background
    session in an untrusted folder ("Workspace not trusted") even when a parent folder is trusted (seen 2026-11-15:
    ~/Dev trusted, ~/Dev/ofis-arge refused), so only the folder's own entry counts. Checking first keeps the job queued
    instead of failing it. Read only (bin/trust.py approve is the one
    writer, on the owner's click, where Claude does not ask by itself)."""
    usual = not (config or os.environ.get("OFIS_CLAUDE_JSON") or os.environ.get("CLAUDE_CONFIG_DIR"))
    config = config or claude_config_path()
    try:
        st = os.stat(config)
        key = (config, st.st_mtime_ns, st.st_size)
        if _trust_cache["key"] != key:
            with open(config, encoding="utf-8") as f:
                projects = json.load(f).get("projects")
            _trust_cache.update(key=key, projects=projects if isinstance(projects, dict) else {})
        projects = _trust_cache["projects"]
    except FileNotFoundError:
        return False if usual else None
    except (OSError, ValueError, AttributeError):
        return None
    entry = projects.get(os.path.realpath(os.path.expanduser(path)))
    return isinstance(entry, dict) and entry.get("hasTrustDialogAccepted") is True


CLAUDE_MISSING = "claude kurulu değil"  # the start of the refusal text; bin/dispatcher.py tells it apart


def check_claude():
    """Before anything is recorded: without the program the job waits in the queue instead of failing."""
    if shutil.which("claude") is None:
        raise Refused(f"{CLAUDE_MISSING}: `claude` komutu bulunamadı. Kurulum: https://code.claude.com/docs/en/setup")


def check_trusted(path):
    if folder_trusted(path) is False:
        raise Refused(f"{TRUST_REFUSAL}: Claude bu klasöre henüz güvenmiyor ({path}). {sahip.ad()} bir kez `cd {path} && "
                      "claude` çalıştırıp güven sorusuna evet demeli; iş sırada bekler, onaydan sonra kendiliğinden "
                      "başlar")


def check_task(task):
    if not isinstance(task, str) or not task.strip():
        raise Refused("task is empty")
    if len(task) > MAX_TASK:
        raise Refused(f"task is limited to {MAX_TASK} characters")
    if task.lstrip().startswith("-"):
        raise Refused("task may not start with '-' (it would be read as a claude option)")


def check_options(model, effort, permission_mode):
    if model is not None and (not isinstance(model, str) or not MODEL_NAME.fullmatch(model)):
        raise Refused(f"invalid model name: {model!r}")
    if effort is not None and effort not in EFFORTS:
        raise Refused(f"effort must be one of {', '.join(EFFORTS)}")
    if permission_mode is not None and permission_mode not in PERMISSION_MODES:
        raise Refused(f"permission mode must be one of {', '.join(PERMISSION_MODES)}")


def tier_entry(cfg, project, tier):
    """(model, effort, source) a tier maps to for a project: the project's override in ofis.json
    (`projects.<P>.tiers.<T>`, phase 8: written only after the owner approved a successful pilot) when it names a model,
    else the global `tiers` entry. source: names.MODEL_SOURCE PROJECT or TIER (project, tier) ("" when neither names a model)."""
    C = names.CONFIG
    tier = names.canon("tier", tier)  # an old tier name (kod, genel, …) is the same tier
    projects = cfg.get(C.PROJECTS) if isinstance(cfg.get(C.PROJECTS), dict) else {}
    entry = projects.get(project) if isinstance(project, str) else None
    key = C.PROJECTS.TIERS
    overrides = entry.get(key) if isinstance(entry, dict) and isinstance(entry.get(key), dict) else {}
    own = overrides.get(tier) if isinstance(overrides.get(tier), dict) else {}
    if own.get(C.TIERS.MODEL):
        return own.get(C.TIERS.MODEL), own.get(C.TIERS.EFFORT), names.MODEL_SOURCE.PROJECT
    tiers = cfg.get(C.TIERS) if isinstance(cfg.get(C.TIERS), dict) else {}
    general = tiers.get(tier) if isinstance(tiers.get(tier), dict) else {}
    return (general.get(C.TIERS.MODEL), general.get(C.TIERS.EFFORT),
            names.MODEL_SOURCE.TIER if general.get(C.TIERS.MODEL) else "")


def resolve_tier(cfg, tier=None, model=None, effort=None, project=None):
    """(tier, model, effort): model and effort come from the tier's mapping unless given explicitly — explicit >
    the project's override (ofis.json projects.<P>.tiers) > the global tiers."""
    C = names.CONFIG
    tiers = cfg.get(C.TIERS) if isinstance(cfg.get(C.TIERS), dict) else {}
    tier = names.canon("tier", tier or cfg.get(C.DEFAULT_TIER) or names.TIER.GENERAL)  # any spelling (code / kod)
    if tiers and tier not in tiers:
        raise Refused(f"unknown tier {tier!r}; {names.CONFIG_FILE} has {', '.join(tiers)}")
    mapped_model, mapped_effort, _ = tier_entry(cfg, project, tier)
    model = model or mapped_model
    effort = effort or mapped_effort
    check_options(model, effort, None)
    return tier, model, effort


def default_budget(cfg, tier):
    """The default budget (USD, float) of a tier: ofis.json `tiers.<T>.butce_usd` (the owner, 2026-11-12: one figure per
    tier, the global table only — a project's tier override carries the model, not the money), else
    `default_budget_usd` (an unknown tier, or a tier without its own figure); None when neither is a positive number."""
    C = names.CONFIG
    tier = names.canon("tier", tier)  # an old tier name (kod, genel, …) is the same tier
    tiers = cfg.get(C.TIERS) if isinstance(cfg.get(C.TIERS), dict) else {}
    entry = tiers.get(tier) if isinstance(tiers.get(tier), dict) else {}
    for value in (entry.get(C.TIERS.BUDGET_USD), cfg.get(C.DEFAULT_BUDGET_USD)):
        if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 < value <= 1000:
            return float(value)
    return None


def default_max_calls(cfg, tier):
    """The model-call limit of a tier (ofis.json default_max_calls), or None when none is configured."""
    key = names.CONFIG.DEFAULT_MAX_CALLS
    limits = cfg.get(key) if isinstance(cfg.get(key), dict) else {}
    value = limits.get(names.canon("tier", tier))
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def contract(project, session, tier=None, duyurular=None, kurallar=None, rol=None, dersler=None, dosyalar=False):
    """The report contract of a project session; a `kod` job's also asks for its decisions and assumptions; the
    unexpired announcements (duyuru.gecerli) add the "Geçerli duyurular" section; kurallar = the project's "Proje
    kuralları" section (bin/sorumlu.py sozlesme_bolumu: the rules, the three sorumlu sections, for planning the project
    summary); rol = the job's "Rolün" section (bin/uzmanlik.py sozlesme_bolumu), after the project's rules; dersler =
    the job's "Geçmiş dersler" section (bin/hafiza.py sozlesme_bolumu: verified lessons quoted as data), after the role;
    dosyalar = the brief lists the files to touch (DOSYA_CONTRACT: explain any other file in the report)."""
    en = dil.kod() == "en"  # the office's language (office.json `language`; Turkish by default)
    return (CONTRACT_EN if en else CONTRACT).format(project=project, session=session, ofis_py=OFIS_PY,
                                                    owner=sahip.ad(), **contract_names()) + \
        ((KOD_CONTRACT_EN if en else KOD_CONTRACT) if tier == KOD_TIER else "") + (DOSYA_CONTRACT if dosyalar else "") + \
        (kurallar or "") + (rol or "") + (dersler or "") + duyuru.sozlesme_bolumu(duyurular)


def contract_names():
    """The names the contract template needs, in the current write form (bin/names.py)."""
    P = names.PREFIXES
    return {"marker": names.REPORT_MARKER, "report": names.COMMANDS.REPORT, "session_flag": names.FLAGS.SESSION,
            "kind": names.FLAGS.KIND, "done": names.REPORT_KINDS.DONE, "stuck": names.REPORT_KINDS.STUCK,
            "question": names.REPORT_KINDS.QUESTION, "cmd_file": names.CMD_FILE, "owner_answer": P.OWNER_ANSWER,
            "manager_answer": P.MANAGER_ANSWER, "owner_announcement": P.OWNER_ANNOUNCEMENT,
            "check_failed": P.CHECK_FAILED, "resume": P.RESUME, "limit_warning": P.LIMIT_WARNING,
            "review_findings": P.REVIEW_FINDINGS, "lessons": names.HEADINGS.LESSONS, "friction": names.HEADINGS.FRICTION,
            "report_failed": names.HEADINGS.REPORT_FAILED, "older_heads": _older_heads()}


def _older_heads():
    """The sentence naming the previous spelling of the answer and announcement heads (the Turkish heads before the
    English names), so a session that saw one in its history reads it as the same head; empty when there is none."""
    olds = []
    for attr in ("OWNER_ANSWER", "OWNER_ANNOUNCEMENT"):
        entry = names.PREFIXES.entries()[attr]
        if entry.old and entry.old[0] != entry.write(names.WRITE):
            olds.append(entry.old[0])
    if not olds:
        return ""
    return ("Older messages may carry the earlier heads " + " and\n  ".join(f'"{h}"' for h in olds) +
            ": they mean exactly the same as the two heads above.\n  ")


def role_section(job, durum_dir=None, model=None):
    """The "Rolün" section of a job: its specialisation from the server record (the note's only for a job without a
    record, e.g. from before records), its seniority from the model, then the specialisation's checklist when it has one
    (uzmanlik.kontrol_listesi, by the tier from the same source)."""
    # with a durum_dir only the record counts (a missing key = no section): a session can edit its own note
    rec = (records.load(durum_dir, job.name) or {}) if durum_dir else {}
    key = rec.get(names.RECORD_KEYS.SPECIALTY, "") if durum_dir else job.meta.get(names.FM_KEYS.SPECIALTY, "")
    tier = rec.get(names.RECORD_KEYS.TIER) if durum_dir else job.meta.get(names.FM_KEYS.TIER)
    role = uzmanlik.sozlesme_bolumu(key, model if model is not None else job.meta.get(names.FM_KEYS.MODEL))
    return role and role + uzmanlik.kontrol_listesi(key, tier)


def has_files(job, durum_dir=None):
    """Whether the job's brief lists the files it is expected to touch (`dosyalar`): from the trusted brief
    (kontrol.save_brief) when there is a durum_dir — a session can edit its own note —, else from the note. Never fails
    a start or a resume."""
    try:
        if durum_dir:
            rec = records.load(durum_dir, job.name) or {}
            if rec.get(names.RECORD_KEYS.WORKFLOW) and rec.get(names.RECORD_KEYS.STEP_KIND) != names.STEP.CODE:
                return False  # a workflow's plan / review step changes no file: the rule is for the kod step only
            import kontrol  # lazy: kontrol imports this module
            trusted = kontrol.load_brief(durum_dir, job.name)
            # "brief" is the trusted store's own key (kontrol.load_brief; the checks store is never migrated and
            # the word is the same in both languages), the brief inside it is read in any spelling
            return bool(trusted and (trusted["brief"].get(names.BRIEF_KEYS.FILES) or "").strip())
        return bool((jobs.read_brief(job.body).get(names.BRIEF_KEYS.FILES) or "").strip())
    except Exception:  # noqa: BLE001 — the contract's extra line never fails a start or a resume
        return False


def lessons_section(job, durum_dir=None, cfg=None):
    """The "Geçmiş dersler" section of a job (bin/hafiza.py): verified lessons of its specialisation from the server's
    own index, chosen with its trusted brief; only lessons of the office's projects (cfg's registry; without cfg only
    the job's own project). "" without a durum_dir or when nothing fits; never fails a start or a resume."""
    if not durum_dir:
        return ""
    import hafiza  # lazy: hafiza imports kontrol, which imports this module
    project = (records.load(durum_dir, job.name) or {}).get(names.RECORD_KEYS.PROJECT) or \
        job.meta.get(names.FM_KEYS.PROJECT) or ""
    office = set((cfg or {}).get(names.CONFIG.PROJECTS) or ()) if cfg else {project}
    try:
        return hafiza.sozlesme_bolumu(durum_dir, job.name, project, office)
    except Exception:  # noqa: BLE001 — the memory never fails a start or a resume
        return ""


def deny_rules(vault_ofis=None):
    """--disallowedTools rules for a project session. '//' marks an absolute path in Claude Code permission rules.
    The vault's OFIS folder is denied by its real path (symlinks resolved)."""
    folders = [ROOT]
    if vault_ofis:
        folders.append(os.path.realpath(os.path.expanduser(vault_ofis)))
    rules = []
    for folder in folders:
        root = "//" + folder.lstrip("/")
        rules += [f"Edit({root}/**)", f"Write({root}/**)"]
    # every denied command (every spelling) under every command file (office.py and ofis.py run the same main): the
    # write form's file first, so the rules of today's file come first and stay exactly as they were
    files = [OFIS_PY] + [f for f in CMD_FILES if f != OFIS_PY]
    # the contract says never create a worktree (the office decides where a job works): enforce it
    return rules + [f"Bash(python3 {f} {c}:*)" for f in files for c in DENIED_COMMANDS] + ["EnterWorktree"] + \
        KEYCHAIN_DENY + ACCOUNT_DENY + PUSH_DENY


# The API credit's key is in the macOS Keychain (bin/sdk_kosucu.py KEY_COMMAND): a session never runs `security`.
# Both the legacy prefix form and the wildcard form, bare and by absolute path.
KEYCHAIN_DENY = ["Bash(security:*)", "Bash(/usr/bin/security:*)", "Bash(security *)", "Bash(/usr/bin/security *)"]

# The owner's GitHub login: no job shows its token, changes the login, reads or changes its secrets and keys, or creates,
# deletes, opens or renames a repository. A text check like every deny rule: with an option first (`gh -R o/r secret set`)
# too, not in a script or a variable. Other reading and pull requests are not here: docs/developer/integrations.md.
_ACCOUNT = ("auth token", "auth git-credential", "auth login", "auth logout", "auth refresh", "auth setup-git",
            "repo create", "repo delete", "repo edit", "repo archive", "repo rename", "repo sync", "repo deploy-key",
            "secret", "variable", "ssh-key", "gpg-key")
ACCOUNT_DENY = [f"Bash(gh {c}:*)" for c in _ACCOUNT] + [f"Bash(gh -* {c}{rest})" for c in _ACCOUNT for rest in ("", " *")] + \
    ["Bash(gh auth -* token*)", "Bash(gh auth status*--show-token*)", "Bash(gh auth status -t*)",
     "Bash(gh auth status * -t*)"]
# A job session never pushes, not even after a yes: the owner does (2026-12-24). With git's own options before the
# command too (`git -C <folder> push`, `git --git-dir=<x> push`); there any command with the word " push " is refused,
# a commit message as well, so the contract asks for git without them.
PUSH_DENY = [rule for git in ("git", "/usr/bin/git") for rule in (
    f"Bash({git} push:*)", f"Bash({git} send-pack:*)", f"Bash({git} subtree push:*)",
    *(f"Bash({git} {option} push{rest})" for option in ("-C *", "-c *", "--*", "-P", "-p") for rest in ("", " *")))]


# Tools no job session needs: nobody is at the screen, and the office itself plans, schedules and reviews. Their
# definitions alone took about 10,000 tokens of every session (51 jobs measured, 2026-12-24: one Skill call in all).
# The rest reach outside this Mac: pages published on claude.ai (a background session gets that server in spite of
# --strict-mcp-config, with a text that asks for publishing unasked), cloud agents, the owner's phone, other projects. No
# job had used one (188 sessions, 2026-12-26).
LIGHT_DENY = ["Workflow", "ScheduleWakeup", "AskUserQuestion", "ListAgents", "ReportFindings", "Artifact",
              "mcp__claude-artifacts", "RemoteTrigger", "PushNotification", "SendToProject", "SendToProjectContext"]
# The CEO also starts no helper: project work is always a job. 110 CEO sessions used Bash, Write, Edit and Read only.
CEO_DENY = LIGHT_DENY + ["Skill", "Agent"]
OWN_SKILLS = (os.path.join(".claude", "skills"), os.path.join(".claude", "commands"))
FETCH = "fetch"  # the owner's web page reader (MCP), kept for the research project


def _fetch_server(config=None):
    """The owner's own `fetch` MCP server as an --mcp-config JSON, "" when there is none. Only a plain local command:
    an environment, headers, arguments or an address may hold a secret, and a command line is readable by every process."""
    try:
        with open(config or claude_config_path(), encoding="utf-8") as f:
            server = json.load(f)["mcpServers"][FETCH]
        command = server["command"]
        if not isinstance(command, str) or not command or any(server.get(k) for k in server if k not in ("type", "command")):
            return ""
        return json.dumps({"mcpServers": {FETCH: {"type": "stdio", "command": command}}}, ensure_ascii=False)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ""


def keeps_skills(cfg, project, job_name=None, durum_dir=None):
    """True when the job's session keeps the skill list: the registered project folder has skills or commands of its own,
    or the job is the prompt audit (its brief uses one). The same answer at the start and on every resume."""
    rec = (records.load(durum_dir, job_name) or {}) if job_name and durum_dir else {}
    if rec.get(names.RECORD_KEYS.PROMPT_AUDIT):
        return True
    entry = ((cfg or {}).get(names.CONFIG.PROJECTS) or {}).get(project)
    path = entry.get(names.CONFIG.PROJECTS.PATH) if isinstance(entry, dict) else None
    return isinstance(path, str) and any(os.path.isdir(os.path.join(os.path.expanduser(path), d)) for d in OWN_SKILLS)


def light_options(project, skiller=False):
    """{hafif, mcp, skiller}: a job session loads none of the owner's MCP servers (also none set up for one project) and,
    unless keeps_skills, no skill list. The research project keeps the page reader."""
    import arge  # lazy: only its project name is needed
    return {"hafif": True, "mcp": _fetch_server() if project == arge.PROJE else "", "skiller": bool(skiller)}


def ceo_light_flags():
    """claude's arguments for a new CEO session on the subscription. The variadic list comes last: the caller closes it
    with --append-system-prompt."""
    return ["--strict-mcp-config", "--disable-slash-commands", "--disallowedTools", *CEO_DENY]


# enableArtifact false: no other settings file can turn the pages on claude.ai back on for the session
BG_SETTINGS = '{"worktree": {"bgIsolation": "none"}, "enableArtifact": false}'
LIMIT_HOOK = os.path.join(ROOT, "bin", "sinir_kancasi.py")


def bg_settings(session):
    """--settings of a project session: worktree isolation off (BG_SETTINGS) and the PostToolUse hook that hands the
    session the server's limit warning mid-turn (bin/sinir_kancasi.py). The shell tests the flag file first, so a tool
    call without a warning starts nothing; `|| true` keeps every path at exit 0 (a hook never fails a tool call)."""
    if not SESSION_NAME.fullmatch(session or ""):
        return BG_SETTINGS
    flag = os.path.join(DURUM_DIR, names.STATE_DIRS.LIMIT_WARNINGS, f"{session}.json")
    command = (f"[ -e {shlex.quote(flag)} ] && python3 -I {shlex.quote(LIMIT_HOOK)} {session} "
               f"{shlex.quote(DURUM_DIR)} || true")
    settings = json.loads(BG_SETTINGS)
    settings["hooks"] = {"PostToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": command,
                                                                     "timeout": 10}]}]}
    # The contract asks the session to run exactly one office command: its own report. Left to the permission check
    # it can be refused (go-live 2026-12-16: auto mode refused `office.py report` in 3/3 jobs, so no job could
    # finish). Only that command, under the session's own name, is allowed outright; every other office command
    # stays denied (deny_rules).
    settings["permissions"] = {"allow": [report_allow_rule(session)]}
    return json.dumps(settings, ensure_ascii=False)


def report_allow_rule(session):
    """The allow rule for one session's report command, as the contract writes it (prefix form)."""
    return f"Bash(python3 {OFIS_PY} {names.COMMANDS.REPORT} {names.FLAGS.SESSION} {session} {names.FLAGS.KIND}:*)"


ADVISOR_VALUE = re.compile(r"(?:opus|sonnet|fable|claude-[a-z0-9][a-z0-9.-]{1,60})")


def session_parts(project, session, model=None, effort=None, permission_mode=None, vault_ofis=None, tier=None,
                  duyurular=None, kurallar=None, rol=None, dersler=None, danisman=None, dosyalar=False, skiller=False):
    """The options every start and every resume of a project session carries, as values: {model, effort, danisman,
    izin_modu, ayarlar (--settings), yasak_araclar (--disallowedTools), ek_sistem (--append-system-prompt)} and
    light_options (skiller: keeps_skills).
    session_flags() turns them into claude's arguments; the API credit's runner (bin/sdk_kosucu.py) passes the very
    same values to the Agent SDK, so both billing routes run under one contract, one deny list and one hook."""
    if danisman and not ADVISOR_VALUE.fullmatch(danisman):
        raise Refused(f"invalid advisor model: {danisman!r}")
    light = light_options(project, skiller)
    return {"model": model or "", "effort": effort or "", "danisman": danisman or "", **light,
            "izin_modu": permission_mode or "",
            # The owner's decision (2026-11-12): Claude Code isolates a background session's edits in a worktree it
            # must enter first (EnterWorktree, which the contract denies), so Edit/Write were refused in the job's
            # folder. The office already chose that folder and reviews only it: the isolation is off for office
            # sessions only.
            "ayarlar": bg_settings(session),
            "yasak_araclar": deny_rules(vault_ofis) + LIGHT_DENY + ([] if light["skiller"] else ["Skill"]),
            "ek_sistem": contract(project, session, tier, duyurular, kurallar, rol, dersler, dosyalar=dosyalar)}


def flags_of(parts):
    """claude's arguments for session_parts(). The variadic --disallowedTools list is closed by
    --append-system-prompt, so the prompt after these options is never read as a rule."""
    flags = []
    if parts["model"]:
        flags += ["--model", parts["model"]]
    if parts["effort"]:
        flags += ["--effort", parts["effort"]]
    if parts["danisman"]:
        flags += ["--advisor", parts["danisman"]]
    if parts["izin_modu"]:
        flags += ["--permission-mode", parts["izin_modu"]]
    if parts["mcp"]:
        flags += ["--mcp-config", parts["mcp"]]  # variadic: always closed by the next option
    flags += ["--strict-mcp-config"] + ([] if parts["skiller"] else ["--disable-slash-commands"])
    flags += ["--settings", parts["ayarlar"]]
    flags += ["--disallowedTools", *parts["yasak_araclar"]]
    flags += ["--append-system-prompt", parts["ek_sistem"]]
    return flags


def session_flags(project, session, model=None, effort=None, permission_mode=None, vault_ofis=None, tier=None,
                  duyurular=None, kurallar=None, rol=None, dersler=None, danisman=None, dosyalar=False, skiller=False):
    """The options every start and every resume of a project session carries (session_parts as claude's arguments).
    tier: the job's tier (a `kod` job's contract asks for its decisions and assumptions); duyurular: the unexpired
    announcements; danisman: the advisor model (`--advisor`, bin/danisman.py: arm B of the advisor pilot, the mapped
    advisor or the hard-job advisor)."""
    return flags_of(session_parts(project, session, model, effort, permission_mode, vault_ofis, tier, duyurular,
                                  kurallar, rol, dersler, danisman, dosyalar, skiller))


def resume_parts(job, vault_ofis, durum_dir=None, now=None, cfg=None):
    """session_parts() rebuilt from a job (model, effort, izin_modu, proje, oturum: pass it with its server record
    overlaid, records.trusted), with the announcements unexpired at `now` (durum_dir given) and, with cfg, the
    project's "Proje kuralları" section (bin/sorumlu.py). Raises Refused."""
    meta, K = job.meta, names.FM_KEYS
    project, session = meta.get(K.PROJECT) or "", meta.get(K.SESSION) or ""
    if isolated(cfg, project):
        raise Refused(ISOLATION_REFUSAL)
    if not PROJECT_NAME.fullmatch(project) or not SESSION_NAME.fullmatch(session):
        raise Refused(f"{job.name} has no valid {K.PROJECT}/{K.SESSION}")
    model, effort, mode = meta.get(K.MODEL) or None, meta.get(K.EFFORT) or None, meta.get(K.PERMISSION_MODE) or None
    check_options(model, effort, mode)
    tier = meta.get(K.TIER) or None
    advisor = None
    if cfg is not None and durum_dir:
        import danisman  # imports this module
        advisor = danisman.advisor_for(cfg, durum_dir, job.name, tier) or None
    return session_parts(project, session, model, effort, mode, vault_ofis=vault_ofis,
                         tier=tier, duyurular=duyuru.gecerli(durum_dir, now),
                         kurallar=sorumlu.sozlesme_bolumu(cfg, project, tier) if cfg else None,
                         rol=role_section(job, durum_dir, model), dersler=lessons_section(job, durum_dir, cfg),
                         danisman=advisor, dosyalar=has_files(job, durum_dir),
                         skiller=keeps_skills(cfg, project, job.name, durum_dir))


def resume_flags(job, vault_ofis, durum_dir=None, now=None, cfg=None):
    """session_flags() rebuilt from a job (resume_parts as claude's arguments). Raises Refused."""
    return flags_of(resume_parts(job, vault_ofis, durum_dir, now, cfg))


def git_head(path, git_bin="git", timeout=10):
    """HEAD commit of the project, or "" when it is not a git repository (or git fails)."""
    try:
        proc = subprocess.run([git_bin, "-C", path, "rev-parse", "HEAD"], capture_output=True, text=True,
                              timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    sha = proc.stdout.strip()
    return sha if proc.returncode == 0 and GIT_SHA.fullmatch(sha) else ""


DIRTY_MAX = 200  # paths kept of a folder's state at the start (records.py taban_kirli; a record is read up to 64 KB)
DIRTY_BYTES = 16 * 1024


def git_dirty(path, git_bin="git", timeout=10):
    """(paths, durum) of the folder's state now: the paths already modified, staged or untracked (`git status
    --porcelain=v1 -z --untracked-files=all --no-renames`, read-only), durum "tam"; ([], "eksik") when git fails or
    there are more than DIRTY_MAX paths / DIRTY_BYTES bytes."""
    try:
        proc = subprocess.run([*gitsafe.argv(git_bin, path), "status", "--porcelain=v1", "-z",
                               "--untracked-files=all", "--no-renames"], capture_output=True, timeout=timeout,
                              stdin=subprocess.DEVNULL, env=dict(os.environ, GIT_OPTIONAL_LOCKS="0", LC_ALL="C"))
    except (OSError, subprocess.TimeoutExpired):
        return [], "eksik"
    if proc.returncode != 0:
        return [], "eksik"
    paths = [entry[3:] for entry in proc.stdout.decode("utf-8", "replace").split("\0") if len(entry) > 3]
    if len(paths) > DIRTY_MAX or sum(len(p) + 4 for p in paths) > DIRTY_BYTES:
        return [], "eksik"
    return paths, "tam"


def _vault(cfg):
    return os.path.expanduser(cfg[names.CONFIG.VAULT_FOLDER])


def validate_job(cfg, project, title, brief, tier=None, model=None, effort=None, budget=None):
    """Checks a job before anything is written (the checks of `ofis.py ekle`, shared with `ofis.py zamanla ekle`).
    Returns (title, brief, tier, model, effort, budget) normalised; raises Refused."""
    resolve_project(cfg, project)
    if not isinstance(title, str) or not title.strip():
        raise Refused("title (baslik) is empty")
    title = " ".join(title.split())
    if len(title) > MAX_TITLE:
        raise Refused(f"title is limited to {MAX_TITLE} characters")
    B = names.BRIEF_KEYS
    brief = {k: v for k, v in names.canon_brief(brief or {}).items() if v is not None}
    if not isinstance(brief.get(B.GOAL), str) or not brief[B.GOAL].strip():
        raise Refused(f"the brief needs a non-empty {names.HEADINGS.GOAL}")
    if B.FILES in brief:  # one path per line (jobs.dosyalar_metni); an empty list is omitted
        try:
            brief[B.FILES] = jobs.dosyalar_metni(brief[B.FILES])
        except jobs.JobError as e:
            raise Refused(str(e)) from e
        if not brief[B.FILES]:
            del brief[B.FILES]
    if B.CONTEXT in brief:
        if not isinstance(brief[B.CONTEXT], str):
            raise Refused(f"brief field '{B.CONTEXT}' must be text")
        if not brief[B.CONTEXT].strip():
            del brief[B.CONTEXT]
    try:
        body = jobs.render_brief(brief)
    except jobs.JobError as e:
        raise Refused(str(e)) from e
    check_task(_prompt_of(body))
    tier, model, effort = resolve_tier(cfg, tier, model, effort, project=project)
    if tier == names.TIER.CODE and not (isinstance(brief.get(B.CHECK), str) and brief[B.CHECK].strip()):
        raise Refused(NO_KONTROL)
    if budget is None:
        budget = default_budget(cfg, tier)
    if budget is not None:
        try:
            budget = float(budget)
        except (TypeError, ValueError):
            raise Refused(f"invalid budget: {budget!r}") from None
        if not 0 < budget <= 1000:  # also refuses nan
            raise Refused("budget must be between 0 and 1000 USD")
        budget = f"{budget:g}"
    return title, brief, tier, model, effort, budget


def route(cfg, project, title, brief, tier, choice=None, plan=None, adim=None):
    """The specialisation of a job (bin/uzmanlik.py sec): the explicit choice, else the routing over the brief, the tier,
    the plan text and the project's layout (names of its top folders only; never a forbidden path). Raises Refused for
    an unknown explicit choice."""
    try:
        if choice not in (None, ""):
            return uzmanlik.sec(title, brief, secilen=choice, cfg=cfg)
        C = names.CONFIG
        entry = cfg.get(C.PROJECTS, {}).get(project) if isinstance(cfg.get(C.PROJECTS), dict) else None
        key = C.PROJECTS.PATH
        path = os.path.realpath(os.path.expanduser(entry[key])) if isinstance(entry, dict) and \
            isinstance(entry.get(key), str) and entry[key] else None
        duzen = uzmanlik.proje_duzeni(path) if path and not is_forbidden_path(path) else None
        return uzmanlik.sec(title, brief, proje=project, katman=tier, plan=plan, duzen=duzen, adim=adim, cfg=cfg)
    except uzmanlik.Gecersiz as e:
        raise Refused(str(e)) from None


def create_job(cfg, project, title, brief, tier=None, model=None, effort=None, budget=None, depends=None,
               group=None, now=None, durum_dir=None, extra=None, pilot=False, uzmanlik=None, uzmanlik_secimi=None,
               adim=None, dis_kodlayici=False, kayit=None, kimlik=None):
    """Validates and writes a `sirada` job in Siradakiler (and, with durum_dir, its server record).
    brief: {hedef, neden, kisitlar, kapsam_disi, kontrol, onceki}. extra: more fields for the note and the record
    (beklet, yukseltme_kaynagi, yukseltme_sayisi).
    Phase 8: `model_kaynagi` on the note and the record says where the model came from — elle (an explicit model),
    pilot, proje (the project's override) or katman (the global tiers). With pilot=True (ekle, workflow steps with a
    session, scheduled adds — never an escalation) and no explicit model, a running pilot of this project × tier
    (bin/model_secimi.py) gives the model and effort and the job is marked `pilot: <kimlik>` — only for a job whose brief
has a Kontrol (a job without one would never be measured).
    Specialisation (bin/uzmanlik.py): uzmanlik = an explicit choice (Refused when unknown); uzmanlik_secimi = a choice
    made by the caller ({uzmanlik, neden, kaynak}: an escalation keeps its job's); adim = a workflow step kind (its
    review steps follow the step); otherwise the routing decides. Stored on the record and the note.
    dis_kodlayici: the job goes to the external coder (bin/dis_kodlayici.py; Refused for a project or tier its config
    does not allow): the record and the note get `dis_kodlayici` = its model and `model_kaynagi: dis`; it never takes
    a model-pilot or advisor-pilot slot. `model` stays the tier's Claude model (a fallback starts with it).
    kimlik: who pays for the job's Claude session (bin/api_kredisi.py, owner decisions 2026-12-07): "api" (Refused
    while ofis.json api_kredisi is off), "abonelik", or None = the default (api_kredisi.varsayilan). The record gets it
    (server-only); the note's `yurutucu` says "claude-api" for reading. The external coder's job is always abonelik."""
    import api_kredisi  # lazy: it imports this module lazily too
    explicit_model = bool(model)
    explicit_effort = effort or None
    K, R, B, MS = names.FM_KEYS, names.RECORD_KEYS, names.BRIEF_KEYS, names.MODEL_SOURCE
    yes = names.YESNO.YES
    trial = yes if names.canon("yesno", (extra or {}).get(K.SELFTEST)) == yes else ""
    title, brief, tier, model, effort, budget = validate_job(cfg, project, title, brief, tier, model, effort, budget)
    source = MS.MANUAL if explicit_model else (tier_entry(cfg, project, tier)[2] or MS.TIER)
    pin = None
    if adim in (None, names.STEP.CODE):
        try:
            version = acceptance.configured(cfg, project)
            if version:
                if not dis_kodlayici or not (brief.get(B.CHECK) or "").strip():
                    raise Refused("acceptance requires an external coder and a Check")
                pin, _ = acceptance.read(durum_dir, project, version)
        except acceptance.Invalid as exc:
            raise Refused(str(exc)) from exc
    host = isolation_host(cfg, project)
    if host:
        if not dis_kodlayici or adim is not None or not durum_dir:
            raise Refused(ISOLATION_REFUSAL)
    dis_model = ""
    if dis_kodlayici:
        import dis_kodlayici as dis  # lazy: it imports this module's helpers lazily too
        refusal = dis.izin_reddi(cfg, project, tier)
        if refusal:
            raise Refused(refusal)
        if adim not in (None, names.STEP.PLAN, names.STEP.CODE):
            raise Refused("the external coder takes only a plain job or a workflow's plan or kod step")
        dis_model, source = dis.katman_modeli(cfg, tier), dis.MODEL_SOURCE
    if dis_model:
        if kimlik == api_kredisi.API:
            raise Refused("the external coder's job never runs on the API credit (its fallback is a subscription "
                          "session)")
        payer = api_kredisi.ABONELIK
    else:
        try:
            payer = api_kredisi.kimlik_sec(cfg, kimlik)
        except api_kredisi.Hata as e:
            raise Refused(str(e)) from None
    if adim == names.STEP.APPROVAL:  # The owner's approval card: no session, no specialisation (never counted)
        role = {"uzmanlik": "", "neden": "", "kaynak": ""}
    elif isinstance(uzmanlik_secimi, dict) and uzmanlik_secimi.get("uzmanlik"):
        role = uzmanlik_secimi
    else:
        role = route(cfg, project, title, brief, tier, uzmanlik, adim=adim)
    # the routing result (bin/uzmanlik.py sec) is an in-memory dict with its own keys; only its values are stored
    role = {K.SPECIALTY: role["uzmanlik"], K.SPECIALTY_REASON: role.get("neden") or "",
            K.SPECIALTY_SOURCE: names.canon(names.SPECIALTY_SOURCE, role.get("kaynak"))
            or (names.SPECIALTY_SOURCE.RULE if role["uzmanlik"] else "")}
    vault = _vault(cfg)
    dep_names = []
    for dep in depends or []:
        try:
            name = jobs.check_name(dep.strip())
            found = jobs.find(vault, name)
        except jobs.JobError as e:
            raise Refused(str(e)) from e
        if found is None:
            raise Refused(f"no such job to depend on: {name}")
        dep_names.append(name)
    if group is not None and not GROUP_NAME.fullmatch(group):
        raise Refused(f"invalid group name: {group!r}")
    now = now or datetime.now()
    with jobs.locked(vault):  # the pilot's free slot and the new note together: two adds never take the last slot
        pilot_id = ""
        # only a job with a Kontrol takes a pilot slot: the pilot is measured like the evidence (phase 8 review)
        # a self-test job (deneme) never takes a slot either: its row is left out of the measurement
        if pilot and not explicit_model and not dis_model and not trial and durum_dir and \
                (brief.get(B.CHECK) or "").strip():
            import model_secimi  # imports this module
            slot = model_secimi.pilot_slot(durum_dir, project, tier)
            if slot:
                pilot_id, model, pilot_effort = slot
                effort = explicit_effort or pilot_effort
                check_options(model, effort, None)
                source = MS.PILOT
        choice = {K.MODEL_SOURCE: source, K.PILOT: pilot_id or None}
        # the advisor pilot (bin/danisman.py): the same callers, never a self-test, an explicit model or a model-pilot
        # job; nothing at all while its switch is off
        advisor = {}
        if pilot and durum_dir and not dis_model:  # the external coder never takes an advisor-pilot slot
            import danisman  # imports this module
            arm = danisman.slot(cfg, durum_dir, tier, trial=bool(trial), explicit_model=explicit_model,
                                model_pilot=bool(pilot_id), kontrol=brief.get(B.CHECK) or "")
            if arm:
                advisor = {K.ADVISOR_PILOT: arm[0], K.ADVISOR_ARM: arm[1], K.ADVISOR: arm[2]}
        fields = {K.TIER: tier, K.MODEL: model, K.EFFORT: effort, K.BUDGET_USD: budget,
                  K.MAX_CALLS: default_max_calls(cfg, tier),
                  K.DEPENDS_ON: ",".join(dep_names) or None, K.GROUP: group, **(extra or {}), **choice,
                  K.SPECIALTY: role[K.SPECIALTY], K.SPECIALTY_REASON: role[K.SPECIALTY_REASON],
                  K.EXTERNAL_CODER: dis_model or None,
                  # who does the work, for reading (jobs.create writes "claude" otherwise; a takeover sets it back)
                  # a workflow step's own executor (codex, deniz) in extra wins
                  K.RUNNER: dis.program(cfg, dis_model)[0] if dis_model else
                  ((extra or {}).get(K.RUNNER) or (api_kredisi.YURUTUCU_NOTU if payer == api_kredisi.API else None))}
        try:
            job = jobs.create(vault, project, title, fields=fields, now=now, brief=brief, cfg=cfg)
        except jobs.JobError as e:
            raise Refused(f"cannot write the job note in the vault ({e}); nothing was started") from e
        if durum_dir:
            try:
                # the Kontrol count starts on the record (phase 8 review): a session-edited note never stands in
                records.update(durum_dir, job.name, {**records.from_note(job),
                                                     **{k: v for k, v in choice.items() if v},
                                                     R.CHECK_ATTEMPT: 0, R.CHECK_RESULT: "", R.SELFTEST: trial,
                                                     **role, **advisor, R.EXTERNAL_CODER: dis_model,
                                                     R.BILLING: payer, **(kayit or {}),
                                                     **({R.ACCEPTANCE_PIN: pin} if pin else {}),
                                                     **({R.ISOLATION_HOST: host} if host else {})})
                job_history.record(durum_dir, job.name, "queued")
                if pilot_id:
                    model_secimi.add_pilot_job(durum_dir, project, tier, pilot_id, job.name)
                if advisor:
                    danisman.add_job(durum_dir, advisor[K.ADVISOR_PILOT], job.name, advisor[K.ADVISOR_ARM])
            except (OSError, ValueError) as e:  # model_secimi.Refused / danisman.Refused are ValueErrors
                # never leave a job whose limits (or pilot) the server cannot find
                jobs.update(vault, job.name, status=names.STATUS.CANCELLED,
                            fields={K.FINISHED: f"{now:%Y-%m-%dT%H:%M:%S}", K.SCORECARD: "yok"},
                            append_result=dil.t("Sunucu kaydı yazılamadı; iş iptal edildi, yeniden ekleyin.", cfg))
                raise Refused(f"cannot write the job's server record ({type(e).__name__}); the job was "
                              "cancelled") from e
    return job


def _prompt_of(goerev_body):
    return jobs.prompt(jobs.Job("x.md", jobs.QUEUED, "", {}, f"## {names.HEADINGS.TASK}\n\n{goerev_body}\n"))


def office_worktree(path, calisma):
    """The real path of an office-made worktree (bin/paralel.py) when it is an existing folder inside
    <project>/.claude/worktrees and not a forbidden path; raises Refused otherwise."""
    parent = os.path.realpath(os.path.join(path, ".claude", "worktrees"))
    real = os.path.realpath(calisma) if isinstance(calisma, str) and os.path.isabs(calisma) else ""
    if not real or not real.startswith(parent + os.sep) or not os.path.isdir(real) or is_forbidden_path(real) or \
            not os.path.isfile(os.path.join(real, ".git")):
        raise Refused(f"the office worktree is not usable: {calisma!r}")
    return real


def _needs_claude(cfg, durum_dir, saved, worktree, now=None):
    """False for a job that starts without the claude program: the external coder's, and the API credit's while the
    credit can take it (else it starts on the subscription, _start_sdk)."""
    if saved.get(names.RECORD_KEYS.EXTERNAL_CODER):
        return False
    if saved.get(names.RECORD_KEYS.BILLING) != names.BILLING.API or worktree:
        return True
    import api_kredisi as api
    return bool(api.yetmez_nedeni(cfg, durum_dir, saved.get(names.RECORD_KEYS.BUDGET_USD), now))


def start_job(cfg, job_name, claude_bin=None, now=None, suffix=None, worktree=False, permission_mode=None,
              git_bin="git", durum_dir=None, gate=None, task=None, calisma=None):
    """Starts a `sirada` job; returns {project, name, short_id, path, note, is}. Raises Refused. With durum_dir the
    server record gets the session name, working folder, permission mode, base commit and short id. gate(job), when
    given, runs under the job lock right before the job becomes `baslatiliyor` and may raise Refused (the WIP limits of
    bin/dispatcher.py): nothing is recorded then. task: the prompt to send (a workflow step's, bin/akis.py) instead of
    the note's brief. calisma: a worktree the office made for the job (a parallel part, bin/paralel.py): the session
    runs there (its cwd, the record's calisma_dizini; base commit and folder state read there), without claude's own
    `--worktree` flag; the external coder may take it (its sandbox gets that folder)."""
    vault = _vault(cfg)
    try:
        job = jobs.load(vault, job_name)
    except jobs.JobError as e:
        raise Refused(str(e)) from e
    K, S = names.FM_KEYS, names.STATUS
    if job.meta.get(K.STATUS) != S.QUEUED:
        raise Refused(f"{job.name} is '{job.meta.get(K.STATUS)}'; only a '{S.QUEUED}' job is started (a job is "
                      "started once — add a new job instead)")
    if durum_dir and records.unusable(durum_dir, job.name):
        raise Refused(f"the server record of {job.name} cannot be read; if it stays so, add the job again")
    project = job.meta.get(K.PROJECT)
    saved = (records.load(durum_dir, job.name) or {}) if durum_dir else {}
    registered = saved.get(names.RECORD_KEYS.PROJECT) or project
    pin = saved.get(names.RECORD_KEYS.ACCEPTANCE_PIN)
    if pin:
        if project != registered or not saved.get(names.RECORD_KEYS.EXTERNAL_CODER):
            raise Refused("acceptance requires the original external coder project")
        try:
            acceptance.verify(durum_dir, registered, pin)
        except acceptance.Invalid as exc:
            raise Refused(str(exc)) from exc
    elif acceptance.required(cfg, registered, saved) or acceptance.required(cfg, project, saved):
        raise Refused("missing acceptance pin, add the job again")
    host = checked_host(cfg, registered, saved)
    if host or isolated(cfg, project):
        if project != registered or not saved.get(names.RECORD_KEYS.EXTERNAL_CODER) or worktree or calisma:
            raise Refused(ISOLATION_REFUSAL)
    if worktree and saved.get(names.RECORD_KEYS.EXTERNAL_CODER):
        raise Refused("an external coder job is not started with --worktree")
    path = resolve_project(cfg, project)
    needs_claude = _needs_claude(cfg, durum_dir, saved, worktree, now)
    if needs_claude and not claude_bin:
        check_claude()
    if needs_claude or os.path.exists(claude_config_path()):  # else Claude has never run here, and need not
        check_trusted(path)  # before anything is recorded: an untrusted folder leaves the job queued
    task = jobs.prompt(job) if task is None else task
    check_task(task)
    model, effort = job.meta.get(K.MODEL) or None, job.meta.get(K.EFFORT) or None
    check_options(model, effort, permission_mode)
    now = now or datetime.now()
    name = f"{names.SESSION_PREFIX}{project}-{now:%m%d-%H%M%S}-{suffix or secrets.token_hex(2)}"
    if calisma is not None:
        if worktree:
            raise Refused("an office worktree job is not started with --worktree")
        calisma = office_worktree(path, calisma)
    cwd = calisma or (os.path.join(path, ".claude", "worktrees", name) if worktree else path)
    if gate is not None:
        gate(job)  # a cheap pre-check first: a job a limit holds back never runs git (checked again under the lock)
    git_at = calisma or path
    base = git_head(git_at, git_bin)
    dirty, dirty_state = git_dirty(git_at, git_bin) if base else ([], "")
    git_state = gitsafe.state_digest(git_at, git_bin) if base else ""
    fields = {K.SESSION: name, K.SHORT_ID: "-", K.WORKDIR: cwd, K.BASE_COMMIT: base,
              K.STARTED: f"{now:%Y-%m-%dT%H:%M:%S}",
              "worktree": name if worktree else (os.path.basename(calisma) if calisma else None),
              K.PERMISSION_MODE: permission_mode}

    def record(values):
        if durum_dir:
            base = {} if records.load(durum_dir, job.name) else records.from_note(job)  # a job from before records
            records.update(durum_dir, job.name, {**base, **values})

    with jobs.locked(vault):
        if gate is not None:
            try:
                current = jobs.load(vault, job.name)
            except jobs.JobError as e:
                raise Refused(str(e)) from e
            if current.meta.get(K.STATUS) != S.QUEUED:
                raise Refused(f"{job.name} is '{current.meta.get(K.STATUS)}'; only a '{S.QUEUED}' job is started")
            gate(current)
        R = names.RECORD_KEYS
        try:
            record({R.SESSION: name, R.SHORT_ID: "-", R.WORKDIR: cwd, R.PERMISSION_MODE: permission_mode or "",
                    R.PROJECT: project, R.MODEL: model or "", R.EFFORT: effort or "", R.BASE_COMMIT: base,
                    **({R.BASE_DIRTY: dirty, R.BASE_DIRTY_STATE: dirty_state, R.BASE_GIT_DIGEST: git_state}
                       if base else {})})
        except OSError as e:
            raise Refused(f"cannot write the job's server record ({type(e).__name__}); nothing was started") from e
        try:
            job = jobs.update(vault, job.name, status=S.STARTING, fields={k: v for k, v in fields.items() if v},
                              expect=(S.QUEUED,))
        except jobs.JobError as e:
            raise Refused(f"cannot update the job note ({e}); nothing was started") from e

        job_history.record(durum_dir, job.name, "starting")

    def fail(reason, output=""):
        detail = f"{reason}\n\n```\n{output[-500:]}\n```" if output else reason
        try:
            failed = jobs.update(vault, job.name, status=S.FAILED,
                                 append_result=f"{names.label('LAUNCH_FAILED', dil.kod(cfg))}: {detail}",
                                 fields={K.FINISHED: f"{datetime.now():%Y-%m-%dT%H:%M:%S}"}, expect=(S.STARTING,))
            job_history.record(durum_dir, job.name, "failed")
            where = failed.path
        except jobs.JobError:
            where = job.name
        raise Refused(f"{reason} (note: {where})")

    if durum_dir and (records.load(durum_dir, job.name) or {}).get(names.RECORD_KEYS.EXTERNAL_CODER):
        try:
            started = _start_external(cfg, job, durum_dir, project, name, path, task, now)
        except IsolationFailure as e:
            fail(str(e))
        if not started.get("bekliyor"):
            job_history.record(durum_dir, job.name, "running")
        return started
    elif host or pin:
        fail(ISOLATION_REFUSAL)
    elif durum_dir and (records.load(durum_dir, job.name) or {}).get(names.RECORD_KEYS.BILLING) == names.BILLING.API:
        started = _start_sdk(cfg, job, durum_dir, project, name, path, task, model, now, worktree)
        if started is not None:
            job_history.record(durum_dir, job.name, "running")
            return started
    advisor = None
    if durum_dir:
        import danisman  # imports this module
        if worktree or calisma:  # the advisor pilot never measures a worktree job: it leaves, never gets the flag
            try:
                danisman.leave(durum_dir, job.name, "started in a worktree")
            except OSError:
                pass  # the note is already baslatiliyor: a failed state write must not strand it (Codex, 2026-11-14)
        else:
            try:
                advisor = danisman.advisor_for(cfg, durum_dir, job.name, job.meta.get(K.TIER) or None) or None
            except OSError:
                advisor = None
    claude = claude_bin or shutil.which("claude") or "claude"
    flags = ["--worktree", name] if worktree else []
    flags += session_flags(project, name, model, effort, permission_mode, vault_ofis=vault,
                           tier=job.meta.get(K.TIER) or None, duyurular=duyuru.gecerli(durum_dir, now),
                           kurallar=sorumlu.sozlesme_bolumu(cfg, project, job.meta.get(K.TIER) or None),
                           rol=role_section(job, durum_dir, model), dersler=lessons_section(job, durum_dir, cfg),
                           danisman=advisor, dosyalar=has_files(job, durum_dir),
                           skiller=keeps_skills(cfg, project, job.name, durum_dir))
    command = [claude, "--bg", "--name", name, *flags, task]
    try:
        proc = subprocess.run(command, cwd=calisma or path, capture_output=True, text=True, timeout=LAUNCH_TIMEOUT,
                              stdin=subprocess.DEVNULL, env=yasaklar.claude_ortami())
    except subprocess.TimeoutExpired:
        # Ambiguous: claude may have started the session. Keep the job open so its report still applies.
        try:
            jobs.update(vault, job.name, expect=(S.STARTING,),
                        append_result=dil.t("Başlatma doğrulanamadı: claude {sn} sn içinde yanıt vermedi; oturum "
                                            "çalışıyor olabilir. Oturumdan gelen rapor yine işlenir.", cfg,
                                            sn=f"{LAUNCH_TIMEOUT:g}"))
        except jobs.JobError:
            pass
        raise Refused(f"launch unconfirmed: claude timed out after {LAUNCH_TIMEOUT:g} s; {job.name} stays "
                      f"'{S.STARTING}' (the session may be running — check `claude agents`; do not start it again)")
    except OSError as e:
        fail(f"could not start claude: {type(e).__name__}")
    short_id, printed_name = parse_launch(proc.stdout)
    if proc.returncode != 0 or short_id is None:
        fail(f"claude did not print the expected launch line (exit {proc.returncode})", proc.stdout + proc.stderr)
    if printed_name != name:
        fail(f"claude reported session '{printed_name}' instead of '{name}'; check `claude agents`", proc.stdout)
    record({names.RECORD_KEYS.SHORT_ID: short_id})
    try:
        job = jobs.update(vault, job.name, status=S.RUNNING, fields={K.SHORT_ID: short_id}, expect=(S.STARTING,))
    except jobs.StatusConflict:
        # The session reported (bitti/soru) before this update: keep its status, record the short id only.
        job = jobs.update(vault, job.name, fields={K.SHORT_ID: short_id})
    job_history.record(durum_dir, job.name, "running")
    return {"project": project, "name": name, "short_id": short_id, "path": path, "note": job.path, "is": job.name}


DIS_FALLBACK = dil.N_("{unvan} başlayamadı: {neden}; iş Claude ({model}) ile başlatıldı.")  # dil.t(…, cfg)


class IsolationFailure(Refused):
    """Nothing started and nothing may take the job over: the launch failed."""


def _start_external(cfg, job, durum_dir, project, name, path, task, now):
    """The external coder's first run of a job just set `baslatiliyor` (bin/dis_kodlayici.py). Returns start_job's
    dict. When it cannot start, nothing runs: the record waits for a handover (dis_durum geri_donus) and the post office
    stops the job and asks the owner — a Claude session would leave the sandbox (yurutucu.handover)."""
    import dis_kodlayici as dis
    rec = records.load(durum_dir, job.name) or {}
    tier = rec.get(names.RECORD_KEYS.TIER) or job.meta.get(names.FM_KEYS.TIER) or None
    try:
        dis.gorev_yaz(durum_dir, job.name, task)
    except OSError as e:  # without its task the job could not be handed over later
        raise IsolationFailure(f"the task could not be saved: {type(e).__name__}") from e
    reason, handover = dis.hazirlik(cfg, project, tier, rec.get(names.RECORD_KEYS.EXTERNAL_CODER)), True
    if not reason:
        try:
            prompt = dis.gorev_metni(project, name, tier, task, kurallar=sorumlu.sozlesme_bolumu(cfg, project, tier),
                                     rol=role_section(job, durum_dir, ""), dersler=lessons_section(job, durum_dir, cfg),
                                     duyurular=duyuru.gecerli(durum_dir, now), dosyalar=has_files(job, durum_dir),
                                     salt=dis.salt_okunur(rec))
            dis.baslat_calisma(cfg, durum_dir, job.name, prompt, ilk=True, gorev=task, now=now)
        except dis.Belirsiz as e:  # a wrapper may still run: never a second executor (stays baslatiliyor)
            raise Refused(f"launch unconfirmed: {e}; {job.name} stays '{names.STATUS.STARTING}'") from e
        except (dis.Hata, OSError) as e:
            if getattr(e, "tur", "") == ariza.CLOSED:  # cancelled while it was being started: nothing to hand over
                raise Refused(str(e)) from e
            reason = str(e) or type(e).__name__
            kind = getattr(e, "tur", ariza.ERROR)
            # nothing runs after an ERROR: a job that only waited for Claude's quota waits again
            import yurutucu
            handover = kind in ariza.HANDOVER or (bool(rec.get(names.RECORD_KEYS.QUOTA_SECOND)) and (
                kind == ariza.ERROR or  # busy: only when the process list, read again, shows that nothing runs
                (kind == ariza.BUSY and yurutucu.processes(durum_dir, job.name) == [])))
    if reason:
        if rec.get(names.RECORD_KEYS.ACCEPTANCE_PIN) or isolated(cfg, project):
            raise IsolationFailure(f"project isolation: {reason}")
        if not handover:  # something may run, the office's own rule, a fault: never offered to another runner
            raise IsolationFailure(reason)
        R = names.RECORD_KEYS
        try:
            records.update(durum_dir, job.name, {R.EXTERNAL_STATE: dis.GERI_DONUS,
                                                 R.EXTERNAL_FALLBACK: " ".join(reason.split())[:300]}, create=False)
            dis.dinlendir(durum_dir, rec.get(R.EXTERNAL_CODER))
        except OSError as e:
            raise IsolationFailure(f"{reason}; {type(e).__name__}") from e
        return {"project": project, "name": name, "short_id": "-", "path": path, "note": job.path, "is": job.name,
                "durum": names.STATUS.STARTING, "bekliyor": reason}
    records.update(durum_dir, job.name, {names.RECORD_KEYS.SHORT_ID: "dis"}, create=False)
    try:
        updated = jobs.update(_vault(cfg), job.name, status=names.STATUS.RUNNING, fields={names.FM_KEYS.SHORT_ID: "dis"},
                              expect=(names.STATUS.STARTING,))
    except jobs.StatusConflict:
        updated = jobs.load(_vault(cfg), job.name)  # the run already reported
    return {"project": project, "name": name, "short_id": "dis", "path": path, "note": updated.path, "is": job.name,
            "dis_kodlayici": rec.get(names.RECORD_KEYS.EXTERNAL_CODER)}


def _api_fallback(cfg, durum_dir, job_name, reason, model):
    """An API job the credit cannot take at its start (bin/api_kredisi.py, owner decisions 2026-12-07): it starts on the
    subscription instead — the record (kimlik abonelik, api_geri_donus) and one line in the note's Sonuç; the post
    office tells the CEO once."""
    import api_kredisi as api
    reason = " ".join(str(reason or "").split())[:300] or dil.t("neden bilinmiyor", cfg)
    R = names.RECORD_KEYS
    records.update(durum_dir, job_name, {R.BILLING: api.ABONELIK, R.API_FALLBACK: reason}, create=False)
    try:
        jobs.update(_vault(cfg), job_name, append_result=dil.t(api.START_FALLBACK, cfg, neden=reason,
                                                               model=model or "?"),
                    fields={names.FM_KEYS.RUNNER: "claude"})
    except jobs.JobError:
        pass  # the record is what the server acts on; the line is for reading


def _start_sdk(cfg, job, durum_dir, project, name, path, task, model, now, worktree):
    """The API credit's first run of a job just set `baslatiliyor` (bin/api_kredisi.py, bin/sdk_kosucu.py): the
    credit is checked first (switch, end date, the estimate against the job's budget). Returns start_job's dict, or
    None after a fallback (the caller then starts the subscription session as usual)."""
    import api_kredisi as api
    rec = records.load(durum_dir, job.name) or {}
    reason = "worktree ile başlatılmak istendi" if worktree else \
        api.yetmez_nedeni(cfg, durum_dir, rec.get(names.RECORD_KEYS.BUDGET_USD), now)
    if not reason:
        try:
            api.baslat_calisma(cfg, durum_dir, job.name, task, ilk=True, gorev=task, now=now)
        except api.Belirsiz as e:  # a runner may still run: never a second executor (stays baslatiliyor)
            raise Refused(f"launch unconfirmed: {e}; {job.name} stays '{names.STATUS.STARTING}'") from e
        except (api.Hata, OSError) as e:
            kind = getattr(e, "tur", ariza.ERROR)
            if kind == ariza.CLOSED:  # cancelled while it was being started: nothing may start any more
                raise Refused(str(e)) from e
            if kind == ariza.BUSY:  # this job's own runner is going: never a second executor
                raise Refused(f"launch unconfirmed: a run of {job.name} is already going; it stays "
                              f"'{names.STATUS.STARTING}'") from e
            reason = str(e) or type(e).__name__
    if reason:
        _api_fallback(cfg, durum_dir, job.name, reason, model)
        return None
    short = (records.load(durum_dir, job.name) or {}).get(names.RECORD_KEYS.SHORT_ID) or "-"
    try:
        updated = jobs.update(_vault(cfg), job.name, status=names.STATUS.RUNNING, fields={names.FM_KEYS.SHORT_ID: short},
                              expect=(names.STATUS.STARTING,))
    except jobs.StatusConflict:
        updated = jobs.load(_vault(cfg), job.name)  # the session already reported
    return {"project": project, "name": name, "short_id": short, "path": path, "note": updated.path, "is": job.name,
            "kimlik": api.API}


def takeover_refusal(cfg, rec, job):
    """Why no Claude session may take this job over ("" when one may, by yurutucu.handover's rule). Known before anything
    is tried, so the owner is never asked a question whose yes could not be carried out."""
    RK = names.RECORD_KEYS
    if rec.get(RK.ACCEPTANCE_PIN):
        return "acceptance forbids Claude takeover"
    if rec.get(RK.ISOLATION_HOST) or isolated(cfg, rec.get(RK.PROJECT)) or \
            isolated(cfg, job.meta.get(names.FM_KEYS.PROJECT)):
        return ISOLATION_REFUSAL
    project = rec.get(RK.PROJECT) or job.meta.get(names.FM_KEYS.PROJECT)
    if not registered(cfg, project):  # removed on the Settings tab while the job ran
        return unregistered(project)
    return ""


def devral(cfg, job_name, durum_dir, claude_bin=None, now=None):
    """Decision 2 for a run that hit Go's limit (or could not start) after the job had started: the job goes on as a
    Claude session under the same session name, in the same folder, with the original task and what the external
    coder left. The same for an API-credit job whose credit ran out during a run (bin/api_kredisi.py, owner decisions
    2026-12-07): it goes on as a subscription session (kimlik abonelik). Raises Refused (the caller marks the job
    stuck)."""
    import api_kredisi as api
    import dis_kodlayici as dis
    import yurutucu
    vault = _vault(cfg)
    try:
        job = jobs.load(vault, job_name)
    except jobs.JobError as e:
        raise Refused(str(e)) from e
    rec = records.load(durum_dir, job.name) or {}
    RK = names.RECORD_KEYS
    refusal = takeover_refusal(cfg, rec, job)
    if refusal:
        raise Refused(refusal)
    model = rec.get(RK.MODEL) or None
    if yurutucu.kind(rec) == yurutucu.SDK:  # the API credit's job
        state_key, waiting, handed = RK.SDK_STATE, (api.GERI_DONUS, api.SORULDU), \
            {RK.SDK_STATE: api.DONDU, RK.BILLING: api.ABONELIK, RK.SHORT_ID: "-"}
        texts = api.devralma_metni
        line = dil.t(api.TAKEOVER_LINE, cfg, neden=rec.get(RK.API_FALLBACK) or dil.t("neden bilinmiyor", cfg),
                     model=model or "?")
    else:
        state_key, waiting, handed = RK.EXTERNAL_STATE, (dis.GERI_DONUS, dis.SORULDU), {RK.EXTERNAL_STATE: dis.CLAUDE,
                                                                                          RK.SHORT_ID: "-"}
        texts = dis.devralma_metni
        line = dil.t(DIS_FALLBACK, cfg, unvan=dis.unvan(rec.get(RK.EXTERNAL_CODER), cfg),
                     neden=rec.get(RK.EXTERNAL_FALLBACK) or dil.t("neden bilinmiyor", cfg), model=model or "?")
    if rec.get(state_key) not in waiting:
        raise Refused(f"{job.name} is not waiting for a takeover")
    K, R, S = names.FM_KEYS, names.RECORD_KEYS, names.STATUS
    if job.meta.get(K.STATUS) not in (S.STARTING, S.RUNNING):
        raise Refused(f"{job.name} is '{job.meta.get(K.STATUS)}'; only a running job is taken over")
    project, session, cwd = rec.get(R.PROJECT) or "", rec.get(R.SESSION) or "", rec.get(R.WORKDIR) or ""
    if not PROJECT_NAME.fullmatch(project) or not SESSION_NAME.fullmatch(session) or not os.path.isabs(cwd):
        raise Refused(f"{job.name} has no valid {R.PROJECT}/{R.SESSION}/{R.WORKDIR}")
    path = resolve_project(cfg, project)
    if is_forbidden_path(cwd) or not os.path.isdir(cwd):
        raise Refused(f"{job.name}: the working folder is not usable")
    check_trusted(path)
    task, extra = texts(durum_dir, job.name)
    if not task:
        task = jobs.prompt(job) if not rec.get(R.WORKFLOW) else ""
    check_task(task)
    prompt = task + extra
    effort = rec.get(R.EFFORT) or None
    check_options(model, effort, None)
    now = now or datetime.now()
    tier = rec.get(R.TIER) or None
    skills = keeps_skills(cfg, project, job.name, durum_dir)
    flags = session_flags(project, session, model, effort, None, vault_ofis=vault, tier=tier,
                          duyurular=duyuru.gecerli(durum_dir, now), kurallar=sorumlu.sozlesme_bolumu(cfg, project, tier),
                          rol=role_section(job, durum_dir, model), dersler=lessons_section(job, durum_dir, cfg),
                          dosyalar=has_files(job, durum_dir), skiller=skills)
    advisor = None
    try:
        import danisman  # imports this module
        advisor = danisman.advisor_for(cfg, durum_dir, job.name, tier) or None  # e.g. the hard-job advisor
    except (OSError, ValueError):
        advisor = None
    if advisor:
        flags = session_flags(project, session, model, effort, None, vault_ofis=vault, tier=tier,
                              duyurular=duyuru.gecerli(durum_dir, now),
                              kurallar=sorumlu.sozlesme_bolumu(cfg, project, tier),
                              rol=role_section(job, durum_dir, model), dersler=lessons_section(job, durum_dir, cfg),
                              danisman=advisor, dosyalar=has_files(job, durum_dir), skiller=skills)
    claude = claude_bin or shutil.which("claude") or "claude"
    # under the job lock, the status again and the record first: a cancel in between wins, and a second pass never
    # launches a second session, whatever happens below
    with jobs.locked(vault):
        try:
            current = jobs.load(vault, job.name)
        except jobs.JobError as e:
            raise Refused(str(e)) from e
        if current.meta.get(K.STATUS) not in (S.STARTING, S.RUNNING) or \
                (records.load(durum_dir, job.name) or {}).get(state_key) not in waiting:
            raise Refused(f"{job.name} changed meanwhile ('{current.meta.get(K.STATUS)}'); not taken over")
        # the Claude session is a new attempt: reports written before now are the earlier executor's (postoffice._check_attempt)
        records.update(durum_dir, job.name, {**handed, R.ATTEMPT_SINCE: f"{time.time_ns():019d}"}, create=False)
        try:
            jobs.update(vault, job.name, append_result=line, fields={K.SHORT_ID: "-", K.RUNNER: "claude"})
        except jobs.JobError:
            pass
    try:
        proc = subprocess.run([claude, "--bg", "--name", session, *flags, prompt], cwd=cwd, capture_output=True,
                              text=True, timeout=LAUNCH_TIMEOUT, stdin=subprocess.DEVNULL, env=yasaklar.claude_ortami())
    except subprocess.TimeoutExpired:
        raise Refused(f"launch unconfirmed: claude timed out after {LAUNCH_TIMEOUT:g} s (check `claude agents`)")
    except OSError as e:
        raise Refused(f"could not start claude: {type(e).__name__}") from e
    short_id, printed_name = parse_launch(proc.stdout)
    if proc.returncode != 0 or short_id is None or printed_name != session:
        raise Refused(f"claude did not print the expected launch line (exit {proc.returncode})")
    records.update(durum_dir, job.name, {R.SHORT_ID: short_id}, create=False)
    try:
        jobs.update(vault, job.name, fields={K.SHORT_ID: short_id})
    except jobs.JobError:
        pass
    return {"is": job.name, "name": session, "short_id": short_id}


def launch(cfg, project, task, claude_bin=None, now=None, suffix=None,
           model=None, effort=None, worktree=False, permission_mode=None, durum_dir=None):
    """ekle + baslat in one step: the task is the job's Hedef, its first line the title."""
    resolve_project(cfg, project)
    check_task(task)
    check_options(model, effort, permission_mode)
    now = now or datetime.now()
    title = task.strip().splitlines()[0][:80]
    job = create_job(cfg, project, title, {names.BRIEF_KEYS.GOAL: task}, model=model, effort=effort, now=now,
                     durum_dir=durum_dir)
    return start_job(cfg, job.name, claude_bin=claude_bin, now=now, suffix=suffix, worktree=worktree,
                     permission_mode=permission_mode, durum_dir=durum_dir)


def parse_args(args):
    import argparse
    p = argparse.ArgumentParser(prog="launch.py", description="Add a job and start its project session.")
    p.add_argument("project")
    p.add_argument("task")
    p.add_argument("--model", help="model alias or id, e.g. sonnet, haiku, opus, fable")
    p.add_argument("--effort", choices=EFFORTS)
    p.add_argument("--worktree", action="store_true", help="run in a separate git worktree")
    p.add_argument("--permission-mode", choices=PERMISSION_MODES)
    return p.parse_args(args)


def main(argv):
    args = parse_args(argv[1:])
    try:
        result = launch(load(), args.project, args.task, model=args.model, effort=args.effort,
                        worktree=args.worktree, permission_mode=args.permission_mode, durum_dir=DURUM_DIR)
    except Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
