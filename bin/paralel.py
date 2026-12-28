"""Parallel parts in git worktrees (paralel iş; the owner's decisions 2026-11-27): one big piece of work is split by a
`planlama` job into parts, the owner approves the split on a card, the parts that touch different files run at the
same time — each line of parts in its own git worktree of the project —, then the office merges them into one
integration worktree, runs the combined Kontrol there and opens an approval card. Deterministic code, no model call.

The owner's decisions (2026-11-27):
1. The 12 Nov "no background worktree" decision opens ONLY for this: parts the planlama job called independent AND the
   owner approved on the split card run in worktrees in parallel. Every other job stays as it was (one unfinished job
   per project folder; `ofis.py baslat --worktree` unchanged).
2. At most `paralel.max_parca` (default 2) parts of one project at once; the global `max_running` still applies.
3. The office prepares the merge (an integration branch/worktree, the combined Kontrol there) and the owner approves it
   on a card. The office never commits to the project's own branches, never pushes, never deletes; it commits only on
   its own branches `ofis/paralel/<grup>/…` (a part's changes must be a commit to be merged). Taking the result into the
   project's branch stays the owner's step. Removing the worktrees only on the owner's word (option B of the merge
   card, or `ofis.py paralel temizle <grup>`); branches are never deleted.
4. Pilot: only the projects in ofis.json `paralel.projeler` (alistirma).

    "paralel": {"acik": true, "projeler": ["alistirma"], "max_parca": 2}

Flow (the server-owned state durum/paralel/<grup>/durum.json; `grup` is also the jobs' group, so the group report
covers the planlama job and every part — one report, written once the state is closed):
- `ofis.py paralel iste --dosya durum/taslak/<f>.json` (CEO, after the owner's what-not-to-build answers): {proje, baslik,
  hedef, kontrol (the combined Kontrol, required, run after the merge), neden, kisitlar, kapsam_disi, baglam, butce (per
  part), dis_kodlayici, deneme}. Writes the state (durum `plan`) and ONE `planlama` job (grup, record `paralel`,
  `paralel_rol: plan`). Its prompt is built here from the state (plan_prompt): the brief, the combined Kontrol as
  information, and SPLIT_RULES — split into 2..MAX_PARTS parts and end the bitti report with one ```ofis-parcalar```
  JSON block. The planlama job changes no file and has no Kontrol; its done notice is withheld (rapor.quiet_done): the
  engine tells the CEO with the card.
- Engine.advance (post office thread, before and after every dispatcher pass) moves each open group on:
  `plan` → the job's report (kept by the post office, kontrol.load_report) is parsed (parse_split, never trusted to
  start anything): each part {kod P1.., baslik, hedef, kontrol (required, runnable: not a forbidden path, not a Kontrol
  that always passes), dosyalar (required, the paths the part creates or changes), sonra (optional: codes of parts it
  needs first)}. Parts whose `dosyalar` overlap (the same path, or one inside the other) or that are ordered by `sonra`
  are put on the same line (hat; union of both relations): a line's parts run one after another in the same worktree;
  different lines share no file and run in parallel. A valid split → `bolme-karti`: the pending card `tur:
  paralel-bolme` (parts, lines, why a part was serialised, the combined Kontrol, where the worktrees live, the main
  folder's uncommitted changes that the worktrees do NOT get, usage limits) and one CEO notice. An invalid one →
  `durdu` + one notice with the errors.
  `onaylandi` (the owner's plain yes / A, recorded by `ofis.py cevapla` → answer()) → taban = the project's HEAD now;
  one `kod` job per part (ofis.add_job without the queue limit: grup, the part's Kontrol and files, `bagimli` on the
  previous part of its line, record `paralel`, `paralel_rol: parca`, `paralel_parca`, `paralel_hat`, `paralel_klasor`,
  `paralel_dal`), idempotent (an existing part job is found by its record) → `parcalar`.
  `parcalar` → when every part is final: all bitti → `birlestiriliyor` (the merge worker); else `durdu` + one notice
  (the owner decides: `devam` a part, `ofis.py paralel karar <grup> birlestir` = merge only the finished parts, or
  `… iptal`). A part that goes on again (devam) brings `durdu` back to `parcalar` by itself.
- A part starts through ofis.start_job → start(): the gate (dispatcher.start_gate: the global limit and the per-project
  part cap; never the one-job-per-folder limit) first, then its line's worktree is made when missing
  (`git worktree add -b ofis/paralel/<grup>/<hat> <project>/.claude/worktrees/<grup>-<hat> <taban>`, the server's
  safe git argv), then launch.start_job(calisma=<worktree>): the session runs with that folder as its cwd (no claude
  `--worktree` flag), the record's calisma_dizini is the worktree, so the post office accepts reports only from there
  and the Kontrol runs there (inside the project folder: kontrol.working_folder; in a pilot project of the external
  coder inside its sandbox, bin/dis_kodlayici.py kontrol_kabugu with the worktree as the job's folder). The worktrees
  live inside the project folder so Claude's folder trust (granted to the project folder) covers them, as for Claude's
  own `--worktree` sessions. A part is never escalated (kontrol.py: a job that ran in a worktree).
- The merge worker (Birlestirici, its own thread, one merge at a time): commits each line's worktree changes on its own
  branch (`git add -A` without __pycache__ / *.pyc, author "Ofis", hooks and signing off), makes the integration
  worktree `<grup>-birlesik-<n>` on branch `ofis/paralel/<grup>/birlesik-<n>` from taban, merges every line branch
  (`--no-ff`; a conflict is recorded and that merge aborted), runs the combined Kontrol there (only when nothing
  conflicted; the trusted copy in the state, its sha256 checked; sandboxed in a pilot project of the external coder),
  takes `git diff --stat <taban>`, and opens the card `tur: paralel-birlestirme` with the evidence (each part: status
  and its last passing Kontrol; conflicts; the combined Kontrol's command, exit code, duration and output tail; the diff
  stat; usage; how to take it into the project — text the owner runs) + one notice. A git error → `durdu` + notice.
- The merge card: a plain yes / A → `bitti` (worktrees stay); B → `bitti` and the engine removes this group's worktrees
  (`git worktree remove --force` + prune; branches stay); anything else → `ceo` (the CEO handles the answer). The
  split card: yes / A → `onaylandi`; a plain no / B → `iptal`; anything else → `ceo`.
- Two guards against parts that merge cleanly and still do not fit (the owner left the choice to the developer,
  2026-12-24): the split may carry one shared contract (parse_contract; on the split card, word for word in every part's
  prompt), and the merge compares what each line changed with its approved lists (outside_files; a warning on the
  merge card and in the notice, never a stop).
Never: a model's text starting anything without the owner's card answer; a commit outside `ofis/paralel/…`; a push; a
branch deletion. Deployment: `paralel iste` is refused while the live server has not announced PARALEL support in
durum/sunucu.json (announce / server_ready, like workflows).
"""
import hashlib
import json
import os
import queue
import re
import subprocess
import sys
import threading
from datetime import datetime

import gitsafe
import jobs
import durable
import kontrol
import launch
import records
import sahip
import names
import dil  # noqa: E402 — the CEO notices follow ofis.json `dil` (default Turkish)

K = names.FM_KEYS  # note frontmatter and record keys (write form; jobs.parse / records.load give any spelling as these)
S = names.STATUS
C = names.CONFIG
CONFIG_KEY = C.PARALLEL  # ofis.json block (any spelling read: `parallel: {enabled, projects, max_parts}`)
KEY = K.PARALLEL  # the group id's key on a job note, a record and a card
SERVER_KEY = "paralel"  # the server file's key (internal, like akis.announce's)
FOLDER = names.STATE_DIRS.PARALLEL  # durum/paralel/<grup>/ (write form; readers look in every spelling)
STATE_FILE = "durum.json"
SERVER_VERSION = 1  # the server file's "paralel"
DEFAULT_MAX_PARCA = 2
MAX_MAX_PARCA = 4
MIN_PARTS, MAX_PARTS = 2, 6
MAX_FILES_PER_PART = 40
MAX_PART_GOAL = 1500
MAX_PART_TITLE = 80
TUR_BOLME = names.KIND.PARALLEL_SPLIT
TUR_BIRLESTIRME = names.KIND.PARALLEL_MERGE
DECISIONS = (TUR_BOLME, TUR_BIRLESTIRME)
# TODO(names): the group's own states (internal; not job statuses) have no registry area yet, apart from
# WORKFLOW_STATUS.CEO; they stay as written so a running group's durum.json reads on (bin/migrate_en.py leaves them)
FINAL = ("bitti", "iptal", names.WORKFLOW_STATUS.CEO)
OPEN = ("plan", "bolme-karti", "onaylandi", "parcalar", "birlestiriliyor", "birlestirme-karti", "durdu")
PLAN_ROLE, PART_ROLE = names.PARALLEL_ROLE.PLAN, names.PARALLEL_ROLE.PART  # records.load: any spelling
BRANCH_ROOT = names.BRANCH_ROOT  # new branches; every spelling is an office branch (BRANCH_ROOTS)
BRANCH_ROOTS = tuple(names.spellings(names.OFFICE, BRANCH_ROOT))
WORKTREE_PARENT = (".claude", "worktrees")
PART_CODE = re.compile(r"P[1-9]")
BLOCK = re.compile(r"```[ \t]*ofis-parcalar[ \t]*\r?\n(.*?)\r?\n[ \t]*```", re.S)
MAX_CONTRACT = 1500
MAX_OUTSIDE_SHOWN = 30
MAX_PLAIN_SHOWN = 10  # rows of a line on the merge card that touch no other line and no contract
ROOM_RESERVE = 200  # headings and separators of a part's prompt
MIN_ROOM = 500
PART_KEYS = {"kod", "baslik", "hedef", "kontrol", "dosyalar", "sonra"}
B = names.BRIEF_KEYS
# the request's keys (names.canon_brief reads every spelling: project, goal, check, …)
# the group state's own (internal) brief keys -> the write-form brief keys; Neden first (part_brief skips it)
_OPTIONAL_BRIEF = (("neden", B.WHY), ("kisitlar", B.CONSTRAINTS), ("kapsam_disi", B.OUT_OF_SCOPE), ("baglam", B.CONTEXT))
REQUEST_FIELDS = (B.PROJECT, B.TITLE, B.GOAL, B.CHECK, B.WHY, B.CONSTRAINTS, B.OUT_OF_SCOPE, B.CONTEXT, B.BUDGET,
                  B.EXTERNAL_CODER, B.SELFTEST, B.API_CREDIT)
OUTPUT_TAIL = 3000
ADD_EXCLUDES = (":(exclude,glob)**/__pycache__/**", ":(exclude,glob)**/*.py[co]", ":(exclude,glob)**/.env",
                ":(exclude,glob)**/.env.*", ":(exclude,glob)**/.DS_Store",
                # what the owner's own Claude Code hooks leave in a session's folder (seen in a trial, 2026-12-24)
                ":(exclude,glob)**/.claude/cache/**", ":(exclude,glob)**/.claude/tsc-cache/**")
COMMIT_CONFIG = ("user.name=Ofis", "user.email=ofis@localhost", "commit.gpgsign=false", "tag.gpgsign=false")
GIT_TIMEOUT = 120
SYSTEM_PREFIX = names.PREFIXES.SYSTEM  # it already ends with the newline

SPLIT_RULES = """## Bölme kuralları (Ofis)
This is a split job: change no file. Read the project and split the goal above into 2–{max_parts} parts that separate
sessions can build at the same time, each in its own copy of the project (a git worktree branched from the last
commit — uncommitted changes in the main folder are NOT in those copies). For every part give: kod (P1, P2, …),
baslik (one line, at most 80 characters), hedef (what is true when the part is done), kontrol (ONE shell command the
office runs in the part's copy; it must fail when the part is not done, e.g. the part's own tests), dosyalar (every
file the part will create or change, relative to the project root) and, only when needed, sonra (the codes of parts
that must be finished first, e.g. because it uses their code). Parts whose files overlap, or that come after another,
run one after another in the same copy; only parts with separate files and no order run in parallel, so keep the
files apart where you can. A part's copy does not hold what the other lines write: its kontrol must pass there without
their files. When parts on different lines rely on the same thing (a signature, a field name, a format), add "sozlesme":
metin (the exact names, types and units, at most {max_contract} characters; every part gets it word for word) and dosyalar
(the files that hold it; may be empty). Leave it out when they share nothing. A part's hedef, kontrol and dosyalar plus
the whole sozlesme: at most {room} characters together, or the split is refused. Different lines run their tests on this
Mac at the same time: no fixed port (take a free one, port 0), no file or database shared outside the copy (a build
tool's own download cache is fine); where that is not possible, order the parts with sonra. The combined Kontrol above
runs once, after all parts are merged. Keep the whole report under 6000 characters and end your bitti report with exactly one block in this form (JSON, no comments):
```ofis-parcalar
{{"parcalar": [{{"kod": "P1", "baslik": "…", "hedef": "…", "kontrol": "…", "dosyalar": ["a.py", "test_a.py"], "sonra": []}}], "sozlesme": {{"metin": "…", "dosyalar": ["a.py"]}}}}
```"""
PART_NOTE = ("Bu iş paralel bir işin parçası ({kod}, hat {hat}): {baslik}. Çalışma klasörün projenin ayrı bir çalışma "
             "kopyası (git worktree, dal {dal}); diğer parçalar başka kopyalarda aynı anda yapılıyor ve ofis hepsini "
             "sonunda birleştirir. Yalnız bu parçanın işini yap; listede olmayan dosyalara dokunma ihtiyacı doğarsa "
             "raporunda açıkla.")
# lines run at the same time on one Mac; left out where it would push a prompt over launch.MAX_TASK (a split that was
# approved before this note existed must still start)
SHARED_MAC_NOTE = (" Testler aynı Mac'te aynı anda çalışabilir: sabit port kullanma (boş port al, port 0), kopyanın dışında "
                   "ortak dosya ya da veritabanı kullanma (derleme aracının indirme önbelleği olur).")
CONTRACT_NOTE = ("## Ortak sözleşme (sahibin onayladığı bölmeden)\n{metin}\n\nDiğer parçalar da aynı anda buna göre "
                 "yazılıyor: adları, türleri ve biçimleri aynen kullan, değiştirme. Uymuyorsa işi bitirmeden sor.{dosyalar}")
CONTRACT_FILES = " Bunu tutan dosyalar: {dosyalar}. Biri bu parçanın listesinde değilse ona dokunma."


class Refused(Exception):
    """A request, a decision or a command was refused (Turkish: the CEO reads it)."""


# --- config ---

def is_office_branch(branch):
    """True for a branch under one of the office's roots (ofis/paralel/…, office/parallel/…)."""
    return isinstance(branch, str) and any(branch.startswith(root + "/") for root in BRANCH_ROOTS)


def ayarlar(cfg):
    """{acik, projeler, max_parca} of ofis.json `paralel` (off and empty when missing or malformed; keys in any
    spelling). The returned dict keeps its internal keys."""
    raw = names.canon_config(cfg).get(CONFIG_KEY) if isinstance(cfg, dict) else None
    raw = raw if isinstance(raw, dict) else {}
    projects = raw.get(CONFIG_KEY.PROJECTS)
    projects = [p for p in projects if isinstance(p, str) and launch.PROJECT_NAME.fullmatch(p)] \
        if isinstance(projects, list) else []
    cap = raw.get(CONFIG_KEY.MAX_PARTS)
    cap = cap if isinstance(cap, int) and not isinstance(cap, bool) and 1 <= cap <= MAX_MAX_PARCA \
        else DEFAULT_MAX_PARCA
    return {"acik": raw.get(CONFIG_KEY.ENABLED) is True, "projeler": projects, "max_parca": cap}


def max_parca(cfg):
    return ayarlar(cfg)["max_parca"]


def izin_reddi(cfg, project):
    """Why a project may not get a parallel job now (Turkish), else None."""
    if launch.isolated(cfg, project):
        return launch.ISOLATION_REFUSAL
    a = ayarlar(cfg)
    if not a["acik"]:
        return f"paralel iş kapalı ({names.CONFIG_FILE} {CONFIG_KEY}.{CONFIG_KEY.ENABLED})"
    if project not in a["projeler"]:
        return (f"{project} projesinde paralel iş açık değil ({names.CONFIG_FILE} {CONFIG_KEY}.{CONFIG_KEY.PROJECTS}: "
                f"{', '.join(a['projeler']) or 'boş'})")
    return None


# --- the store ---

def _state_dirs(durum_dir):
    """Every spelling of the state folder (paralel, parallel), the write form first."""
    return [os.path.join(durum_dir, d) for d in names.dirs(FOLDER, "state_dirs")]


def _dir(durum_dir, grup):
    """The write-form folder of a group."""
    if not isinstance(grup, str) or not launch.GROUP_NAME.fullmatch(grup) or grup.startswith("."):
        raise Refused(f"geçersiz paralel iş kimliği: {grup!r}")
    return os.path.join(durum_dir, FOLDER, grup)


def load_state(durum_dir, grup):
    """The state of a parallel job, or None (missing, a link, unreadable, or written for another group). Read from
    the first spelling of the state folder that has the group."""
    try:
        _dir(durum_dir, grup)
    except Refused:
        return None
    for folder in _state_dirs(durum_dir):
        path = os.path.join(folder, grup, STATE_FILE)
        if os.path.lexists(path):
            data = kontrol._read_json(path)
            return data if isinstance(data, dict) and data.get("grup") == grup else None
    return None


def _state_path(durum_dir, grup):
    """The state file load_state() reads, or None."""
    try:
        _dir(durum_dir, grup)
    except Refused:
        return None
    paths = (os.path.join(f, grup, STATE_FILE) for f in _state_dirs(durum_dir))
    return next((p for p in paths if os.path.lexists(p)), None)


def unusable(durum_dir, grup):
    """True when the parallel job has a state file that load_state() cannot use, for whatever reason."""
    return _state_path(durum_dir, grup) is not None and load_state(durum_dir, grup) is None


def damaged(durum_dir, grup):
    """True when the parallel job's state will stay unusable (see records.damaged)."""
    return unusable(durum_dir, grup) and not durable.refused(_state_path(durum_dir, grup)) and \
        unusable(durum_dir, grup)


def damaged_groups(durum_dir):
    """{group: its damaged state file}"""
    return {n: _state_path(durum_dir, n) for n in groups(durum_dir) if damaged(durum_dir, n)}


def save_state(durum_dir, state):
    kontrol._write_json(os.path.join(_dir(durum_dir, state["grup"]), STATE_FILE), state, overwrite=True)


def groups(durum_dir):
    """The groups in every spelling of the state folder, sorted, each once."""
    group_names = set()
    for folder in _state_dirs(durum_dir):
        try:
            group_names.update(n for n in os.listdir(folder) if not n.startswith("."))
        except OSError:
            continue
    return [n for n in sorted(group_names) if launch.GROUP_NAME.fullmatch(n)]


def state_of_job(durum_dir, job_name):
    grup = records.server_value(durum_dir, job_name, K.PARALLEL)
    return load_state(durum_dir, grup) if grup else None


def role(durum_dir, job_name):
    """`plan`, `parca` or "" — from the server record only."""
    return records.server_value(durum_dir, job_name, K.PARALLEL_ROLE)


def is_part(durum_dir, job_name):
    return role(durum_dir, job_name) == PART_ROLE


def _stamp(now):
    return f"{now:%Y-%m-%dT%H:%M:%S}"


# --- deployment (like bin/akis.py announce / server_ready) ---

def announce(durum_dir):
    """The server, right after akis.announce: this process runs parallel jobs (durum/sunucu.json gets `paralel`)."""
    path = os.path.join(durum_dir, names.STATE_DIRS.SERVER_FILE)
    data = kontrol._read_json(path) or {}
    data.update({"pid": os.getpid(), SERVER_KEY: SERVER_VERSION})
    kontrol._write_json(path, data, overwrite=True)


def _server_file(durum_dir):
    """The server file to read: the first spelling that exists."""
    for name in names.dirs(names.STATE_DIRS.SERVER_FILE, "state_dirs"):
        path = os.path.join(durum_dir, name)
        if os.path.exists(path):
            return path
    return os.path.join(durum_dir, names.STATE_DIRS.SERVER_FILE)


def server_ready(durum_dir):
    """None when a parallel job may be asked for (no server runs, or the running one announced it); else a refusal."""
    try:
        with open(os.path.join(durum_dir, "server.lock"), encoding="utf-8") as f:
            pid = int(f.read(64).strip() or 0)
    except (OSError, ValueError):
        return None
    if pid <= 0:
        return None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return None
    except (PermissionError, OverflowError, ValueError):
        pass
    data = kontrol._read_json(_server_file(durum_dir)) or {}
    value = data.get(SERVER_KEY)
    if data.get("pid") == pid and isinstance(value, int) and value >= SERVER_VERSION:
        return None
    return ("çalışan Ofis sunucusu paralel işi bilmiyor (bu sürümden önce başlatıldı); sunucu yeniden başlatılmadan "
            f"paralel iş eklenmez — {sahip.e()} söyle, sunucuyu yeniden başlatsın")


# --- the request (`ofis.py paralel iste`) ---

def _text(data, key, limit, required=False):
    value = data.get(key)
    if value in (None, ""):
        if required:
            raise Refused(f"{key} gerekli")
        return ""
    if not isinstance(value, str):
        raise Refused(f"{key} metin olmalı")
    value = value.strip()
    if required and not value:
        raise Refused(f"{key} gerekli")
    if len(value) > limit:
        raise Refused(f"{key} en çok {limit} karakter olabilir")
    return value


def _check_kontrol(command, what):
    """Refused for a Kontrol that names a forbidden path or always passes (the `ekle` rules of a kod job)."""
    import uyarilar  # lazy: uyarilar imports launch only, but keep the import cost off the server's start
    if kontrol.forbidden_command(command):
        raise Refused(f"{what}: Kontrol yasak bir yolu (ofisin dışındaki bir projeyi) içeriyor")
    if len(command) > kontrol.MAX_COMMAND:
        raise Refused(f"{what}: Kontrol {kontrol.MAX_COMMAND} karakterden uzun")
    refusal = uyarilar.kontrol_reddi(launch.KOD_TIER, command)
    if refusal:
        raise Refused(f"{what}: {refusal}")


def plan_prompt(state):
    """The planlama job's prompt: the request (from the server state, never from the note), the combined Kontrol as
    information, and SPLIT_RULES."""
    brief = {B.GOAL: state["hedef"]}  # only for the prompt (jobs.render_brief reads any spelling)
    for key, field in _OPTIONAL_BRIEF:
        if state.get(key):
            brief[field] = state[key]
    text = kontrol._brief_prompt(brief)
    return (f"{text}\n\n## Birleşik Kontrol (bilgi için; parçalar birleşince ofis çalıştırır)\n`{state['kontrol']}`"
            f"\n\n{_rules(state)}")


def part_room(state):
    """The characters a part's goal, Check and files and the contract may take together, so that every part's prompt
    stays within launch.MAX_TASK (the brief and the notes are repeated in each)."""
    grup = state.get("grup") or "x" * 40
    empty = {"kod": "P1", "hedef": "x", "kontrol": "x", "dosyalar": ["x"]}
    fixed = len(part_prompt({**state, "sozlesme": None}, empty, "h1", f"{BRANCH_ROOT}/{grup}/h1"))
    return launch.MAX_TASK - fixed - len(CONTRACT_NOTE) - len(CONTRACT_FILES) - ROOM_RESERVE


def _rules(state):
    room = max(0, part_room(state))
    return SPLIT_RULES.format(max_parts=MAX_PARTS, max_contract=min(MAX_CONTRACT, room // 2), room=room)


def _new_group(durum_dir, project, now):
    base = f"{names.GROUP_PREFIXES.PARALLEL}{project}-{now:%m%d-%H%M%S}"[:56]
    for suffix in [""] + [f"-{i}" for i in range(2, 50)]:
        grup = base + suffix
        if not os.path.lexists(_dir(durum_dir, grup)):
            return grup
    raise Refused("boş bir paralel iş kimliği bulunamadı")


def iste(cfg, durum_dir, data, now):
    """`ofis.py paralel iste`: validates the request, writes the state and the planlama job. Returns a dict."""
    if not isinstance(data, dict):
        raise Refused("istek dosyası tek bir JSON nesnesi olmalı")
    data = names.canon_brief(data)  # every key spelling (project, goal, check, …) read as the write form
    unknown = sorted(set(data) - set(REQUEST_FIELDS))
    if unknown:
        raise Refused(f"bilinmeyen alanlar: {', '.join(unknown)} (izinli: {', '.join(REQUEST_FIELDS)})")
    project = data.get(B.PROJECT)
    if not isinstance(project, str) or not launch.PROJECT_NAME.fullmatch(project):
        raise Refused(f"geçersiz proje: {project!r}")
    refusal = izin_reddi(cfg, project)
    if refusal:
        raise Refused(refusal)
    root = launch.resolve_project(cfg, project)
    if not launch.git_head(root):
        raise Refused(f"{project} klasörü commit'i olan bir git deposu değil; paralel parçalar git worktree ister")
    title = " ".join(_text(data, B.TITLE, 100, required=True).split())
    # the state keeps its internal keys (hedef, kontrol, …); the request is read in the write form
    state = {"grup": "", "proje": project, "baslik": title, "hedef": _text(data, B.GOAL, 2000, required=True),
             "kontrol": _text(data, B.CHECK, kontrol.MAX_COMMAND, required=True)}
    for key, field, limit in (("neden", B.WHY, 1000), ("kisitlar", B.CONSTRAINTS, 1000),
                              ("kapsam_disi", B.OUT_OF_SCOPE, 1000), ("baglam", B.CONTEXT, 1500)):
        state[key] = _text(data, field, limit)
    _check_kontrol(state["kontrol"], "birleşik Kontrol")
    budget = data.get(B.BUDGET)
    if budget not in (None, ""):
        try:
            budget = float(budget)
        except (TypeError, ValueError):
            raise Refused(f"geçersiz kullanım sınırı: {budget!r}") from None
        if not 0 < budget <= 1000:
            raise Refused("kullanım sınırı 0 ile 1000 USD arasında olmalı")
        budget = f"{budget:g}"
    else:
        budget = ""
    for flag in (B.EXTERNAL_CODER, B.SELFTEST, B.API_CREDIT):
        if data.get(flag) not in (None, True, False):
            raise Refused(f"{flag} true ya da false olmalı")
    if data.get(B.API_CREDIT):  # the parts' Claude sessions are paid from the API credit (bin/api_kredisi.py)
        import api_kredisi as api
        if data.get(B.EXTERNAL_CODER):
            raise Refused(f"{B.API_CREDIT} ve {B.EXTERNAL_CODER} birlikte seçilemez")
        try:
            api.kimlik_sec(cfg, api.API)
        except api.Hata as e:
            raise Refused(str(e)) from None
    import dis_kodlayici as dis
    coder = data.get(B.EXTERNAL_CODER)
    if coder is None and not data.get(B.API_CREDIT):  # the owner's first choice (bin/workers.py)
        coder = dis.ilk_secenek(cfg, project, launch.KOD_TIER)
    if coder:
        refusal = dis.izin_reddi(cfg, project, launch.KOD_TIER)
        if refusal:
            raise Refused(refusal)
    state.update({"butce_parca": budget, "dis_kodlayici": bool(coder),
                  "yalniz_claude": data.get(B.EXTERNAL_CODER) is False,  # said so: also at Claude's quota
                  "api_kredisi": bool(data.get(B.API_CREDIT)), "deneme": bool(data.get(B.SELFTEST)),
                  "kontrol_ozet": records.digest(state["kontrol"])})
    if len(plan_prompt(state)) > launch.MAX_TASK or part_room(state) < MIN_ROOM:
        raise Refused(f"istek çok uzun: bölme işinin metni {launch.MAX_TASK} karakteri geçiyor; hedefi ve bağlamı "
                      "kısalt")
    import ofis  # lazy: ofis imports this module
    vault = os.path.expanduser(cfg[C.VAULT_FOLDER])
    with jobs.locked(vault):
        grup = _new_group(durum_dir, project, now)
        state.update({"grup": grup, "durum": "plan", "plan_isi": "", "olusturuldu": _stamp(now), "parcalar": [],
                      "hatlar": [], "bildirilen": []})
        save_state(durum_dir, state)
        # TODO(names): the old Turkish brief keys stay while ofis.add_job reads brief["kontrol"] and hands the brief
        # to kontrol.save_brief uncanonicalised (group A); switch to B.* once add_job takes any spelling
        brief = {k: state[k] for k in ("hedef", "neden", "kisitlar", "kapsam_disi", "baglam") if state.get(k)}
        try:
            job, _ = ofis.add_job(cfg, durum_dir, project, f"Bölme: {title}"[:launch.MAX_TITLE], brief, now,
                                  tier=names.TIER.PLANNING, group=grup, extra={KEY: grup}, deneme=state["deneme"],
                                  # the program the owner chose for planning, unless the request keeps Claude
                                  dis_kodlayici=not state["yalniz_claude"] and not state["api_kredisi"] and
                                  dis.planlar(cfg, project, names.TIER.PLANNING),
                                  kayit={KEY: grup, K.PARALLEL_ROLE: PLAN_ROLE})
        except (ofis.Refused, launch.Refused) as e:
            state["durum"] = "iptal"
            state["neden_kapandi"] = f"bölme işi eklenemedi: {e}"
            save_state(durum_dir, state)
            raise Refused(str(e)) from None
        records.update(durum_dir, job.name, {KEY: grup, K.PARALLEL_ROLE: PLAN_ROLE}, create=False)
        state["plan_isi"] = job.name
        save_state(durum_dir, state)
    return {"grup": grup, "plan_isi": job.name, "proje": project, "max_parca": max_parca(cfg)}


# --- the split (the planlama job's block) ---

def _overlap(a, b):
    a, b = a.strip("/"), b.strip("/")
    return a == b or a.startswith(b + "/") or b.startswith(a + "/") or a in ("", ".") or b in ("", ".")


def _clean_path(path):
    path = path.strip()
    while path.startswith("./"):
        path = path[2:]
    return path


def _paths_error(files):
    """True when a planner's path is not one inside the project."""
    return any(os.path.isabs(p) or p.startswith("~") or ".." in p.split("/") or p.startswith(".git/") or p == ".git"
               for p in files)


def parse_contract(text):
    """(contract or None, errors) of the last block's optional `sozlesme`: {metin, dosyalar: [paths]}. A broken block is
    parse_split's to report."""
    found = BLOCK.findall(text or "")
    try:
        data = json.loads(found[-1]) if found else None
    except ValueError:
        data = None
    raw = data.get("sozlesme") if isinstance(data, dict) else None
    if raw is None:
        return None, []
    if not isinstance(raw, dict) or not set(raw) <= {"metin", "dosyalar"}:
        return None, ["sozlesme {\"metin\": \"…\", \"dosyalar\": [...]} biçiminde değil"]
    metin, files = raw.get("metin"), raw.get("dosyalar")
    if not isinstance(metin, str) or not metin.strip() or len(metin.strip()) > MAX_CONTRACT:
        return None, [f"sozlesme: metin boş olamaz ve en çok {MAX_CONTRACT} karakter olabilir"]
    try:
        if files is not None and not isinstance(files, list):
            raise jobs.JobError("liste değil")
        files = [_clean_path(p) for p in jobs.dosya_listesi(files)] if files else []
    except jobs.JobError as e:
        return None, [f"sozlesme: dosyalar okunamadı ({e})"]
    if len(files) > MAX_FILES_PER_PART or _paths_error(files):
        return None, [f"sozlesme: dosyalar proje köküne göre en çok {MAX_FILES_PER_PART} yol olmalı (mutlak yol, .. ve "
                      ".git yok)"]
    return {"metin": metin.strip(), "dosyalar": files}, []


def contract_note(state):
    """The approved contract as every part's prompt carries it, "" without one."""
    c = state.get("sozlesme") or {}
    if not c.get("metin"):
        return ""
    files = CONTRACT_FILES.format(dosyalar=", ".join(c["dosyalar"])) if c.get("dosyalar") else ""
    return "\n\n" + CONTRACT_NOTE.format(metin=c["metin"], dosyalar=files)


def outside_files(state, changed):
    """The files each line changed outside its parts' approved lists: [{hat, parcalar, n, dosyalar: [{yol, hatlar: the
    other lines that list or changed it, sozlesme: it holds the shared contract}]}]; {hat, parcalar, hata: True} for a
    line whose changes could not be read. changed: {line: [paths] or None}. A warning only (the owner's decision
    2026-12-24): nothing is stopped or taken back. A line's parts share one copy, so the line is the smallest unit."""
    listed = {ln["ad"]: [f for p in state["parcalar"] if p["kod"] in ln["parcalar"] for f in p["dosyalar"]]
              for ln in state["hatlar"]}
    contract = (state.get("sozlesme") or {}).get("dosyalar") or []

    def holds(allowed, path):  # the listed file itself or a file below a listed folder; never the other way round
        return any(a.strip("/") in ("", ".") or path == a.strip("/") or path.startswith(a.strip("/") + "/")
                   for a in allowed)
    out = []
    for ln in state["hatlar"]:
        name = ln["ad"]
        if name not in changed:
            continue
        if changed[name] is None:
            out.append({"hat": name, "parcalar": list(ln["parcalar"]), "hata": True})
            continue
        rows = [{"yol": path, "sozlesme": holds(contract, path),
                 "hatlar": [o for o in listed if o != name and (path in (changed.get(o) or []) or holds(listed[o], path))]}
                for path in changed[name] if not holds(listed[name], path)]
        if rows:
            rows.sort(key=lambda r: (not (r["hatlar"] or r["sozlesme"]), r["yol"]))  # the risky ones are never cut off
            out.append({"hat": name, "parcalar": list(ln["parcalar"]), "n": len(rows), "dosyalar": rows[:MAX_OUTSIDE_SHOWN]})
    return out


def parse_split(text, state=None):
    """(parts, errors) of the last ```ofis-parcalar``` block in the report. parts: [{kod, baslik, hedef, kontrol,
    dosyalar: [paths], sonra: [codes]}] in their order. The text is a model's output: everything is checked, nothing in
    it starts anything."""
    found = BLOCK.findall(text or "")
    if not found:
        return [], ["raporda ```ofis-parcalar``` bloğu yok"]
    try:
        data = json.loads(found[-1])
    except ValueError as e:
        return [], [f"blok geçerli JSON değil ({e})"]
    if not isinstance(data, dict) or set(data) - {"sozlesme"} != {"parcalar"} or not isinstance(data["parcalar"], list):
        return [], ["blok {\"parcalar\": [...]} biçiminde değil"]
    raw = data["parcalar"]
    errors = []
    if not MIN_PARTS <= len(raw) <= MAX_PARTS:
        errors.append(f"parça sayısı {MIN_PARTS}–{MAX_PARTS} olmalı (bulunan: {len(raw)})")
    parts = []
    for i, item in enumerate(raw[:MAX_PARTS], 1):
        where = f"{i}. parça"
        if not isinstance(item, dict):
            errors.append(f"{where}: nesne değil")
            continue
        extra = sorted(set(item) - PART_KEYS)
        if extra:
            errors.append(f"{where}: bilinmeyen alanlar ({', '.join(extra)})")
        code = item.get("kod")
        if not isinstance(code, str) or not PART_CODE.fullmatch(code.strip()):
            errors.append(f"{where}: kod P1–P9 olmalı")
            continue
        code = code.strip()
        where = code
        if code in {p["kod"] for p in parts}:
            errors.append(f"{code}: kod iki kez geçiyor")
            continue
        title, goal, check = item.get("baslik"), item.get("hedef"), item.get("kontrol")
        part = {"kod": code}
        if not isinstance(title, str) or not " ".join(title.split()) or len(" ".join(title.split())) > MAX_PART_TITLE:
            errors.append(f"{where}: baslik tek satır ve en çok {MAX_PART_TITLE} karakter olmalı")
        else:
            part["baslik"] = " ".join(title.split()).lstrip("#").strip() or code
        if not isinstance(goal, str) or not goal.strip() or len(goal.strip()) > MAX_PART_GOAL:
            errors.append(f"{where}: hedef boş olamaz ve en çok {MAX_PART_GOAL} karakter olabilir")
        else:
            part["hedef"] = goal.strip()
        if not isinstance(check, str) or not check.strip() or "\n" in check.strip():
            errors.append(f"{where}: kontrol tek satırlık, çalıştırılabilir bir komut olmalı")
        else:
            try:
                _check_kontrol(check.strip(), where)
                part["kontrol"] = check.strip()
            except Refused as e:
                errors.append(str(e))
        files = item.get("dosyalar")
        try:
            files = [_clean_path(p) for p in jobs.dosya_listesi(files)] if isinstance(files, list) else None
        except jobs.JobError as e:
            errors.append(f"{where}: dosyalar okunamadı ({e})")
            files = []
        if files is None or not files:
            errors.append(f"{where}: dosyalar listesi gerekli (parçanın oluşturacağı ya da değiştireceği dosyalar)")
        elif len(files) > MAX_FILES_PER_PART:
            errors.append(f"{where}: en çok {MAX_FILES_PER_PART} dosya")
        elif _paths_error(files):
            errors.append(f"{where}: dosya yolları proje köküne göre olmalı (mutlak yol, .. ve .git yok)")
        else:
            part["dosyalar"] = files
        after = item.get("sonra", [])
        if after is None:
            after = []
        if not isinstance(after, list) or not all(isinstance(a, str) and PART_CODE.fullmatch(a.strip())
                                                  for a in after):
            errors.append(f"{where}: sonra P kodlarının listesi olmalı")
            after = []
        part["sonra"] = list(dict.fromkeys(a.strip() for a in after))
        parts.append(part)
    codes = {p["kod"] for p in parts}
    for p in parts:
        for a in p["sonra"]:
            if a == p["kod"]:
                errors.append(f"{p['kod']}: kendinden sonra gelemez")
            elif a not in codes:
                errors.append(f"{p['kod']}: sonra listesindeki {a} parçası yok")
    if not errors and _has_cycle(parts):
        errors.append("sonra ilişkileri bir döngü oluşturuyor")
    if not errors and state is not None:
        for p in parts:
            prompt = part_prompt(state, p, "h1", f"{BRANCH_ROOT}/{state['grup']}/h1")
            if len(prompt) > launch.MAX_TASK:
                errors.append(f"{p['kod']}: parçanın iş metni {launch.MAX_TASK} karakteri geçiyor")
    if errors:
        return [], errors
    return parts, []


def _has_cycle(parts):
    after = {p["kod"]: set(p["sonra"]) for p in parts}
    state = {}

    def visit(code):
        if state.get(code) == 1:
            return True
        if state.get(code) == 2:
            return False
        state[code] = 1
        if any(visit(a) for a in after.get(code, ())):
            return True
        state[code] = 2
        return False
    return any(visit(c) for c in after)


def lines_of(parts):
    """([{ad: h1.., parcalar: [codes in run order]}], [reasons a part was serialised]) — the union of overlapping files
    and `sonra`; within a line the order follows `sonra`, then the listed order."""
    index = {p["kod"]: i for i, p in enumerate(parts)}
    parent = list(range(len(parts)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        a, b = find(i), find(j)
        if a != b:
            parent[max(a, b)] = min(a, b)
    reasons = []
    for i, a in enumerate(parts):
        for j in range(i + 1, len(parts)):
            b = parts[j]
            shared = sorted({x for x in a["dosyalar"] for y in b["dosyalar"] if _overlap(x, y)})
            if shared:
                union(i, j)
                shared_names = ", ".join(shared[:5]) + (" …" if len(shared) > 5 else "")
                reasons.append(f"{a['kod']} ile {b['kod']} aynı dosyalara dokunuyor ({shared_names}): sırayla, aynı "
                               "çalışma kopyasında")
    for p in parts:
        for a in p["sonra"]:
            union(index[p["kod"]], index[a])
            reasons.append(f"{p['kod']}, {a} bittikten sonra başlar (planlayıcının sırası): aynı çalışma kopyasında")
    comps = {}
    for i in range(len(parts)):
        comps.setdefault(find(i), []).append(i)
    out = []
    for n, root in enumerate(sorted(comps), 1):
        members = comps[root]
        done, order = set(), []
        while len(order) < len(members):
            for i in members:
                if i in done:
                    continue
                if all(index[a] in done or index[a] not in members for a in parts[i]["sonra"]):
                    done.add(i)
                    order.append(parts[i]["kod"])
                    break
            else:  # a cycle (parse_split refuses it): keep the listed order
                order += [parts[i]["kod"] for i in members if i not in done]
                break
        out.append({"ad": f"h{n}", "parcalar": order})
    return out, reasons


def _commands(grup):
    """The command lines the stop notices name, in the write form ({iptal}, {birlestir}, {devam} placeholders)."""
    cmd, decide = names.COMMANDS.PARALLEL, names.COMMANDS.PARALLEL.DECIDE
    base = f"{names.CMD_FILE} {cmd} {decide} {grup}"
    return {"iptal": f"{base} {decide.CANCEL}", "birlestir": f"{base} {decide.MERGE}",
            "yeniden": f"{base} {decide.RETRY}",
            "devam": f"{names.CMD_FILE} {names.COMMANDS.RESUME}"}


def worktree_path(root, grup, name):
    return os.path.join(root, *WORKTREE_PARENT, f"{grup}-{name}")


def branch_name(grup, name):
    return f"{BRANCH_ROOT}/{grup}/{name}"


def part_prompt(state, part, line, branch):
    """The prompt of a part job: its brief (kontrol._brief_prompt of the trusted brief) plus PART_NOTE."""
    return _part_text(part_brief(state, part), state, part, line, branch)


def _part_text(brief, state, part, line, branch):
    text = kontrol._brief_prompt(brief) + contract_note(state) + "\n\n" + PART_NOTE.format(
        kod=part["kod"], hat=line, baslik=state["baslik"], dal=branch)
    return text + SHARED_MAC_NOTE if len(text) + len(SHARED_MAC_NOTE) <= launch.MAX_TASK else text


def part_brief(state, part):
    # TODO(names): old Turkish brief keys, for the same reason as in iste() (ofis.add_job reads "kontrol")
    brief = {"hedef": part["hedef"], "kontrol": part["kontrol"], "dosyalar": "\n".join(part["dosyalar"]),
             "neden": f"Paralel iş: {state['baslik']}. Ana hedef: {state['hedef'][:600]}"}
    for key in ("kisitlar", "kapsam_disi", "baglam"):
        if state.get(key):
            brief[key] = state[key]
    return brief


# --- the cards ---

def _quote(text, limit=None):
    text = str(text or "").strip()
    if limit and len(text) > limit:
        text = text[:limit].rstrip() + " …"
    return "\n".join("> " + kontrol.no_callout(line) if line.strip() else ">" for line in text.splitlines()) or "> —"


def _code(text):
    """One line in a Markdown code span, its text unchanged (a span with backticks gets a longer fence)."""
    text = " ".join(str(text or "").split())
    if "`" not in text:
        return f"`{text}`"
    fence = "`" * (max(len(m) for m in re.findall(r"`+", text)) + 1)
    return f"{fence} {text} {fence}"


def _note_name(vault, project, kind, now):
    import model_secimi  # lazy: the decision folder in every spelling
    folders = model_secimi.decision_dirs(vault)
    base = f"{now:%Y-%m-%d}-{project}-{kind}"
    for suffix in [""] + [f"-{i}" for i in range(2, 100)]:
        name = f"{base}{suffix}.md"
        if not any(os.path.lexists(os.path.join(folder, name)) for folder in folders):
            return name
    raise Refused("boş bir karar notu adı bulunamadı")


def card_name(vault, durum_dir, state, key, kind, now):
    """The name of the group's card, saved before the card is written: a server stopped in between writes the same card
    again instead of a second one."""
    if not state.get(key):
        state[key] = _note_name(vault, state["proje"], kind, now)
        save_state(durum_dir, state)
    return state[key]


def _write_card(vault, name, text):
    import model_secimi  # lazy: its note writer (a plain file in Kararlar, atomic)
    try:
        model_secimi._write_note(vault, name, text)
    except model_secimi.Refused as e:
        raise Refused(str(e)) from None


def _front(kind, state, now, extra=()):
    lines = [f"{K.TAGS}: [{names.TAGS.OFFICE}, {names.TAGS.DECISION}, {kind}]"]
    for key, value in ((K.PROJECT, state["proje"]), (K.STATUS, names.CARD_STATUS.PENDING), (K.KIND, kind),
                       (KEY, state["grup"]), (K.ASKED, _stamp(now)), (K.OPTIONS, "A,B"), *extra):
        jobs._set_line(lines, key, value)
    return lines


def _options_heading(lang):
    """The cards' options heading: "Seçenekler" in a Turkish office (unchanged), names.HEADINGS.OPTIONS otherwise;
    jobs.question_options reads either."""
    return "Seçenekler" if lang == "tr" else names.HEADINGS.OPTIONS


def _option_lines(kind, cfg):
    return [f"- {c}) {dil.t(t, cfg)}" for c, t in OPTIONS[kind].items()]


def split_card(cfg, durum_dir, state, now):
    """The text of the split card (tur paralel-bolme), in the office's display language (bin/dil.py). The planner's
    words are data: quoted, one line, or in code."""
    cap = max_parca(cfg)
    lang = dil.kod(cfg)
    by_code = {p["kod"]: p for p in state["parcalar"]}
    try:
        root = launch.resolve_project(cfg, state["proje"])
        dirty, dirty_state = launch.git_dirty(root)
    except launch.Refused:
        root, dirty, dirty_state = "", [], "eksik"
    question = dil.t("{proje} için paralel iş bölmesi hazır: {n} parça, {hat} hat. Farklı hatlar ayrı çalışma "
                     "kopyalarında aynı anda çalışır (aynı anda en çok {sinir} parça); bir hattaki parçalar sırayla, "
                     "aynı kopyada. Bu bölme onaylansın mı? Onaydan sonra parçalar kendiliğinden başlar; sonunda ofis "
                     "birleştirir ve ayrıca birleştirme onay kartı açar. Ana dala hiçbir şey işlenmez.", cfg,
                     proje=state["proje"], n=len(state["parcalar"]), hat=len(state["hatlar"]), sinir=cap)
    parts = []
    for p in state["parcalar"]:
        parts += [f"### {p['kod']} — {p['baslik']}", "", _quote(p["hedef"]), "",
                  dil.t("- Kontrol: {komut}", cfg, komut=_code(p["kontrol"])),
                  dil.t("- Dosyalar: {dosyalar}", cfg, dosyalar=", ".join(_code(f) for f in p["dosyalar"])),
                  *([dil.t("- Önce bitmesi gereken: {parcalar}", cfg, parcalar=", ".join(p["sonra"]))]
                    if p["sonra"] else []), ""]
    contract = state.get("sozlesme") or {}
    if contract.get("metin"):
        contract_lines = [_quote(contract["metin"]), "", dil.t("- Her parçaya aynen verilir.", cfg)]
        if contract.get("dosyalar"):
            contract_lines.append(dil.t("- Tutan dosyalar: {dosyalar}", cfg,
                                        dosyalar=", ".join(_code(f) for f in contract["dosyalar"])))
    else:
        contract_lines = [dil.t("- Yok: planlayıcı, parçaların ortak bir şeye dayanmadığını söylüyor.", cfg)]
    lines_text = []
    for ln in state["hatlar"]:
        part_names = " → ".join(f"{c} ({by_code[c]['baslik']})" for c in ln["parcalar"])
        lines_text.append(dil.t("- Hat {ad}: {parcalar} · çalışma kopyası `{klasor}` · dal `{dal}`", cfg, ad=ln["ad"],
                                parcalar=part_names, klasor=ln["klasor"], dal=ln["dal"]))
    if len(state["hatlar"]) < 2:
        lines_text.append(dil.t("- Tek hat çıktı: parçalar paralel çalışmaz, sırayla yapılır (dosyaları kesişiyor ya da "
                                "sıralı).", cfg))
    reasons = ([f"- {r}" for r in state.get("sira_nedenleri") or []] or
               [dil.t("- Yok: her parça ayrı dosyalara dokunuyor.", cfg)])
    budget = state.get("butce_parca") or (f"{launch.default_budget(cfg, launch.KOD_TIER):g}"
                                          if launch.default_budget(cfg, launch.KOD_TIER) else "?")
    usage = [dil.t("- Her parça bir Kıdemli kod işi; kullanım sınırı parça başına ~${butce} (API karşılığı); {n} parça.",
                   cfg, butce=budget, n=len(state["parcalar"])),
             dil.t("- Birleştirme ve birleşik Kontrol ofisin kendisinde çalışır (model kullanımı yok).", cfg)]
    if state.get("dis_kodlayici"):
        usage.append(dil.t("- Parçaları dış kodlayıcı yapar (Claude'dan değil, kendi aboneliğinden).", cfg))
    if dirty_state == "tam":
        dirty_text = dil.t("şu an {n} dosya", cfg, n=len(dirty))
    else:
        dirty_text = dil.t("sayılamadı (çok fazla ya da git okunamadı)", cfg)
    copies = [dil.t("- Çalışma kopyaları proje klasörünün içinde: `{yol}/…`; her biri son commit'ten (taban) açılır.", cfg,
                    yol=os.path.join(root, *WORKTREE_PARENT)),
              dil.t("- Ana klasördeki commit edilmemiş değişiklikler kopyalarda YOKTUR: ", cfg) + dirty_text
              + (dil.t(" (parçalar bunlara dayanıyorsa önce commit etmek gerekir).", cfg)
                 if dirty or dirty_state != "tam" else "."),
              dil.t("- Kopyalar ancak senin sözünle kaldırılır; dallar hiç silinmez.", cfg)]
    body = ["# " + dil.t("{proje} — Paralel bölme: {baslik}", cfg, proje=state["proje"], baslik=state["baslik"]), "",
            f"## {names.HEADINGS.QUESTION}", question, "",
            f"## {names.label('PARTS_PLANNED', lang)}", "", *parts,
            f"## {names.label('SHARED_CONTRACT', lang)}", "", *contract_lines, "",
            f"## {names.label('LINES', lang)}", "", *lines_text, "", f"## {names.label('WHY_IN_ORDER', lang)}", "",
            *reasons, "",
            f"## {names.label('COMBINED_CHECK', lang)}", "",
            dil.t("- {komut} (bütün parçalar birleşince bir kez)", cfg, komut=_code(state["kontrol"])), "",
            f"## {names.label('WORKING_COPIES', lang)}", "", *copies, "", f"## {names.label('USAGE', lang)}", "",
            *usage, "",
            f"## {_options_heading(lang)}", "", *_option_lines(TUR_BOLME, cfg), "",
            f"## {names.HEADINGS.RELATED_PAGES}", "", f"- [[{jobs.stem(state['plan_isi'])}]]",
            f"- [[{names.VAULT_FOLDER}/README]]", ""]
    return jobs.render(_front(TUR_BOLME, state, now), "\n".join(body))


def merge_card(cfg, durum_dir, state, now):
    """The text of the merge approval card (tur paralel-birlestirme), evidence first, in the office's display
    language."""
    lang = dil.kod(cfg)
    m = state.get("birlestirme") or {}
    rows = []
    total, unknown = 0.0, False
    for p in state["parcalar"]:
        name = p.get("is") or ""
        job = jobs.find(os.path.expanduser(cfg[C.VAULT_FOLDER]), name) if name else None
        status = job.meta.get(K.STATUS) if job is not None else dil.t("yok", cfg)
        res = kontrol.load_result(durum_dir, name) if name else None
        proof = (dil.t("Kontrol geçti (çıkış {cikis}, {sure} sn)", cfg, cikis=res.get("cikis") or "0",
                       sure=res.get("sure") or "?") if res else dil.t("Kontrol kanıtı yok", cfg))
        merged = (dil.t("birleştirildi", cfg) if p.get("hat") in (m.get("birlesen") or []) else
                  dil.t("birleştirilmedi", cfg))
        rows.append(dil.t("- {kod} [[{is_}]] — {durum} · {kanit} · hat {hat} ({birlesme})", cfg, kod=p["kod"],
                          is_=jobs.stem(name) if name else "—", durum=status, kanit=proof, hat=p.get("hat"),
                          birlesme=merged))
        try:
            total += max(0.0, float(records.server_value(durum_dir, name, K.SPENT_USD) or 0)) if name else 0.0
        except ValueError:
            unknown = True
    plan = state.get("plan_isi") or ""
    try:
        total += max(0.0, float(records.server_value(durum_dir, plan, K.SPENT_USD) or 0)) if plan else 0.0
    except ValueError:
        unknown = True
    conflicts = m.get("cakismalar") or []
    k = m.get("kontrol") or {}
    if conflicts:
        check = [dil.t("- Kontrol çalıştırılmadı: birleştirmede çakışma var.", cfg)]
    elif k:
        check = [dil.t("- Komut: {komut}", cfg, komut=_code(state["kontrol"])),
                 dil.t("- Sonuç: {sonuc} (çıkış {cikis}{zaman}, {sure} sn)", cfg,
                       sonuc=dil.t("GEÇTİ", cfg) if k.get("cikis") == 0 else dil.t("GEÇMEDİ", cfg),
                       cikis=k.get("cikis"), zaman=dil.t(", zaman aşımı", cfg) if k.get("zaman_asimi") else "",
                       sure=k.get("sure_sn")),
                 "", dil.t("Çıktının sonu:", cfg), "", "```",
                 (k.get("cikti") or dil.t("(çıktı yok)", cfg)).replace("```", "'''"), "```"]
    else:
        check = [dil.t("- Kontrol çalıştırılmadı: {neden}.", cfg,
                       neden=m.get("kontrol_red") or dil.t("neden bilinmiyor", cfg))]
    passed = not conflicts and k.get("cikis") == 0
    left = [p["kod"] for p in state["parcalar"] if p.get("hat") not in (m.get("birlesen") or [])]
    outside = m.get("liste_disi")
    outside_n = sum(o.get("n") or 0 for o in outside or [])
    unread = any(o.get("hata") for o in outside or [])
    risky, outside_lines = [], []  # what touches another line or the contract comes first: the page cuts a long section
    for o in outside or []:
        who = dil.t("Hat {hat} ({parcalar})", cfg, hat=o["hat"], parcalar=", ".join(o["parcalar"]))
        if o.get("hata"):
            outside_lines.append(f"- {who}: " + dil.t("değişen dosyalar okunamadı.", cfg))
            continue
        plain = 0
        for f in o["dosyalar"]:
            notes = ([dil.t("başka hat da dokunuyor ya da listesinde: {hatlar}", cfg, hatlar=", ".join(f["hatlar"]))]
                     if f["hatlar"] else []) + ([dil.t("ortak sözleşme dosyası", cfg)] if f["sozlesme"] else [])
            if notes:
                risky.append(f"- {who}: {_code(f['yol'])} — **{'; '.join(notes)}**")
            elif plain < MAX_PLAIN_SHOWN:
                plain += 1
                outside_lines.append(f"- {who}: {_code(f['yol'])}")
        rest = o["n"] - plain - sum(1 for f in o["dosyalar"] if f["hatlar"] or f["sozlesme"])
        if rest:
            outside_lines.append(f"- {who}: " + dil.t("{n} dosya daha.", cfg, n=rest))
    outside_lines = risky + outside_lines
    if outside is None:  # a merge made before the comparison existed
        outside_lines = [dil.t("- Karşılaştırılmadı.", cfg)]
    elif not outside:
        outside_lines = [dil.t("- Yok: her hat yalnız listesindeki dosyaları değiştirdi.", cfg)]
    question = (dil.t("{proje} paralel işi birleştirildi: {baslik}. ", cfg, proje=state["proje"], baslik=state["baslik"])
                + (dil.t("Birleşik Kontrol geçti. ", cfg) if passed else
                   dil.t("Dikkat: birleşik Kontrol geçmedi ya da çalışmadı. ", cfg))
                + (dil.t("Çakışma: {n} hat birleşmedi. ", cfg, n=len(conflicts)) if conflicts else "")
                + (dil.t("Birleşmeyen parçalar: {parcalar}. ", cfg, parcalar=", ".join(left)) if left else "")
                + (dil.t("Onayladığın listelerin dışında {n} dosya değişti. ", cfg, n=outside_n) if outside_n else "")
                + (dil.t("Bazı hatlarda değişen dosyalar okunamadı, liste karşılaştırması eksik. ", cfg) if unread else "")
                + dil.t("Birleşik sonuç onaylansın mı? Ofis hiçbir şeyi projenin kendi dalına işlemedi ve push etmedi; "
                        "sonucu almak senin ayrı adımın.", cfg))
    take = [dil.t("- Birleşik dal: `{dal}` · çalışma kopyası `{klasor}` · taban `{taban}`", cfg, dal=m.get("dal", "—"),
                  klasor=m.get("klasor", "—"), taban=(state.get("taban") or "")[:12]),
            dil.t("- Almak için (yalnız sen çalıştırırsın; ofis çalıştırmaz):", cfg),
            dil.t("  - `git merge --no-ff {dal}` (proje klasöründe, kendi dalında)", cfg,
                  dal=m.get("dal", dil.t("<dal>", cfg))),
            dil.t("  - ya da yalnız değişiklikleri: `git merge --squash {dal}`", cfg,
                  dal=m.get("dal", dil.t("<dal>", cfg))),
            dil.t("- Ofis yalnız kendi dallarına (`{kok}/…`) kayıt aldı; dallar silinmez.", cfg, kok=BRANCH_ROOT)]
    conflict_lines = [dil.t("- Hat {hat}: ", cfg, hat=c.get("hat")) + ", ".join(_code(f) for f in c.get("dosyalar") or [])
                      or "?" for c in conflicts] or [dil.t("- Yok.", cfg)]
    stat = (m.get("diff_stat") or dil.t("(değişiklik özeti yok)", cfg)).replace("```", "'''")
    copies = [dil.t("- `{klasor}` (dal `{dal}`)", cfg, klasor=ln["klasor"], dal=ln["dal"]) for ln in state["hatlar"]]
    if m.get("klasor"):
        copies.append(dil.t("- `{klasor}` (birleşik dal `{dal}`)", cfg, klasor=m["klasor"], dal=m.get("dal")))
    body = ["# " + dil.t("{proje} — Paralel birleştirme: {baslik}", cfg, proje=state["proje"], baslik=state["baslik"]),
            "", f"## {names.HEADINGS.QUESTION}", question, "",
            f"## {names.label('PARTS', lang)}", "", *rows, "", f"## {names.label('COMBINED_CHECK', lang)}", "", *check,
            "", f"## {names.label('CONFLICTS', lang)}", "", *conflict_lines,
            "", f"## {names.label('OUTSIDE_FILES', lang)}", "", *outside_lines,
            "", f"## {names.label('CHANGE_SUMMARY', lang)}", "", "```", stat, "```", "",
            f"## {names.label('HOW_TO_TAKE', lang)}", "", *take, "",
            f"## {names.label('WORKING_COPIES', lang)}", "", *copies,
            "", dil.t("B seçilirse bu kopyalar kaldırılır (dallar kalır).", cfg), "",
            f"## {names.label('USAGE', lang)}", "",
            dil.t("- Bölme + parçalar: API karşılığı ~${usd}", cfg, usd=f"{total:.2f}")
            + (dil.t(" (bir kısmı okunamadı)", cfg) if unknown else "")
            + dil.t("; birleştirme ofisin kendisinde (model yok).", cfg), "",
            f"## {_options_heading(lang)}", "", *_option_lines(TUR_BIRLESTIRME, cfg), "",
            f"## {names.HEADINGS.RELATED_PAGES}", "",
            *[f"- [[{jobs.stem(p['is'])}]]" for p in state["parcalar"] if p.get("is")],
            f"- [[{jobs.stem(plan)}]]" if plan else f"- [[{names.VAULT_FOLDER}/README]]", ""]
    extra = ((K.CHECK, names.CHECK_RESULT.PASSED if passed else names.CHECK_RESULT.FAILED),)
    return jobs.render(_front(TUR_BIRLESTIRME, state, now, extra), "\n".join(body))


# --- answers (`ofis.py cevapla`) and the owner's commands ---

# the cards' option lines: written in the office's language (dil.t), read back in either (_choice)
OPTIONS = {TUR_BOLME: {"A": dil.N_("Onaylıyorum — parçalar başlasın"), "B": dil.N_("Hayır — paralel iş kapansın")},
           TUR_BIRLESTIRME: {"A": dil.N_("Onaylıyorum — çalışma kopyaları kalsın"),
                             "B": dil.N_("Onaylıyorum — çalışma kopyalarını kaldır (dallar kalır)")}}


def _fold(text):
    return " ".join(re.sub(r"[^\w\s]", " ", launch._fold(text or "")).split())


def _choice(answer, kind):
    """"A" / "B" only when the answer is exactly the letter ("A", "A)", "a.") or the whole option line ("A) <text>",
    the page's button); an answer that adds anything (a condition) is no choice: it goes to the CEO."""
    text = (answer or "").strip()
    m = re.fullmatch(r"([ABab])\s*[).:]?", text)
    if m:
        return m.group(1).upper()
    for code, label in OPTIONS.get(kind, {}).items():
        for shown in (label, dil.EN.get(label, label)):  # the Turkish and the English card's line
            if _fold(text) in (_fold(f"{code}) {shown}"), _fold(shown)):
                return code
    return ""


def answer(cfg, durum_dir, note, meta, text, now, approval):
    """The owner's answer to a split or merge card (called by `ofis.py cevapla` under the job lock, before the card is
    marked answered). Checks the card against the state first. Returns {tur, grup, durum, onay, secim, cevap}."""
    import studyo  # lazy: its plain-no reader
    grup = meta.get(KEY) or ""
    state = load_state(durum_dir, grup)
    kind = names.canon(names.KIND, meta.get(K.KIND))
    if state is None:
        raise Refused(f"{note}: paralel iş kaydı bulunamadı")
    expected = {TUR_BOLME: ("bolme_karti", "bolme-karti"), TUR_BIRLESTIRME: ("birlestirme_karti",
                                                                              "birlestirme-karti")}[kind]
    if state.get(expected[0]) != note or state.get("durum") != expected[1]:
        raise Refused(f"{note} bu paralel işin bekleyen kartı değil (durum: {state.get('durum')})")
    choice = _choice(text, kind)
    yes = approval or choice == "A"
    out = {"tur": kind, "grup": grup, names.OUTPUT_KEYS.APPROVED: bool(yes), "cevap": text}
    if choice:
        out["secim"] = choice
    decision = {"zaman": _stamp(now), "kart": note, "cevap": text[:300]}
    if kind == TUR_BOLME:
        if yes:
            state["durum"] = "onaylandi"
        elif choice == "B" or studyo.red_mi(text):
            state.update(durum="iptal", neden_kapandi=f"{sahip.ad(cfg)} bölmeyi reddetti")
        else:
            state.update(durum=names.WORKFLOW_STATUS.CEO, neden_kapandi="bölme kartına düz onay dışında bir cevap verildi; CEO ele alıyor")
    else:
        if yes or choice == "B":
            state["durum"] = "bitti"
            if choice == "B":
                state["temizlik"] = "istendi"
        else:
            state.update(durum=names.WORKFLOW_STATUS.CEO, neden_kapandi="birleştirme kartına düz onay dışında bir cevap verildi; CEO ele "
                                                   "alıyor")
    state.setdefault("kararlar", []).append(decision)
    save_state(durum_dir, state)
    out["durum"] = state["durum"]
    if state.get("temizlik") == "istendi":
        out["temizlik"] = "istendi"
    return out


def _close_card(vault, note):
    if not note:
        return
    import model_secimi  # lazy: the decision folder in every spelling
    path = model_secimi.decision_path(vault, note)
    try:
        with open(path, encoding="utf-8") as f:
            lines, meta, body = jobs.parse(f.read())
    except (OSError, UnicodeDecodeError):
        return
    if meta.get(K.STATUS) == names.CARD_STATUS.PENDING:
        jobs._set_line(lines, K.STATUS, names.CARD_STATUS.CLOSED)
        jobs._write_atomic(path, jobs.render(lines, body))


def karar(cfg, durum_dir, grup, action, now):
    """`ofis.py paralel karar <grup> birlestir|yeniden|iptal` — only on the owner's word. birlestir: a stopped group (a
    part did not finish) merges only its finished lines; yeniden: a merge that stopped on an error runs again; iptal: closes the group, cancels its queued parts and closes its pending
    card (running parts are listed: the CEO stops them with `ofis.py iptal`). The action in any spelling
    (merge / retry / cancel too)."""
    D = names.COMMANDS.PARALLEL.DECIDE
    action = names.canon_command(names.COMMANDS.PARALLEL, D, action)[-1]
    vault = os.path.expanduser(cfg[C.VAULT_FOLDER])
    with jobs.locked(vault):
        state = load_state(durum_dir, grup)
        if state is None:
            raise Refused(f"paralel iş bulunamadı: {grup}")
        if state.get("durum") in FINAL:
            raise Refused(f"{grup} zaten kapalı ({state['durum']})")
        if action == D.MERGE:
            if state.get("durum") != "durdu" or state.get("durdu_nedeni") != "parca":
                raise Refused(f"{grup} parça yüzünden durmuş değil (durum: {state.get('durum')}); birleştirme yalnız "
                              "o durumda elle istenir")
            statuses = _part_statuses(vault, state)
            if any(s not in jobs.FINAL_STATUSES for s in statuses.values()):
                raise Refused("parçalardan biri hâlâ açık; önce bitsin ya da iptal edilsin")
            if not complete_lines(vault, state):
                raise Refused("bütün parçaları biten hat yok; birleştirilecek bir şey yok (bir hattın yarım kalan "
                              "parçası varsa o hat birleştirilmez)")
            state.update(durum="birlestiriliyor", yalniz_bitenler=True)
            state.setdefault("kararlar", []).append({"zaman": _stamp(now), "karar": "birlestir"})
            save_state(durum_dir, state)
            return {"grup": grup, "durum": state["durum"]}
        if action == D.RETRY:
            if state.get("durum") != "durdu" or state.get("durdu_nedeni") != "birlestirme":
                raise Refused(f"{grup} birleştirme hatasıyla durmuş değil (durum: {state.get('durum')})")
            state["durum"] = "birlestiriliyor"
            for key in ("birlestirme", "kontrol_basladi"):  # the owner's word: a new attempt, its Kontrol included
                state.pop(key, None)
            state.setdefault("kararlar", []).append({"zaman": _stamp(now), "karar": "yeniden"})
            save_state(durum_dir, state)
            return {"grup": grup, "durum": state["durum"]}
        if action != D.CANCEL:
            raise Refused(f"karar {D.MERGE}, {D.RETRY} ya da {D.CANCEL} olmalı")
        running = []
        for p in state.get("parcalar") or []:
            job = jobs.find(vault, p["is"]) if p.get("is") else None
            if job is None:
                continue
            if job.meta.get(K.STATUS) == S.QUEUED:
                jobs.update(vault, job.name, status=S.CANCELLED, fields={K.FINISHED: _stamp(now)},
                            append_result=dil.t("Paralel iş iptal edildi; parça başlamadan kapandı.", cfg),
                            expect=(S.QUEUED,))
            elif job.meta.get(K.STATUS) in jobs.ACTIVE_STATUSES:
                running.append(job.name)
        plan = state.get("plan_isi")
        plan_job = jobs.find(vault, plan) if plan else None
        if plan_job is not None and plan_job.meta.get(K.STATUS) == S.QUEUED:
            jobs.update(vault, plan_job.name, status=S.CANCELLED, fields={K.FINISHED: _stamp(now)},
                        append_result=dil.t("Paralel iş iptal edildi.", cfg), expect=(S.QUEUED,))
        elif plan_job is not None and plan_job.meta.get(K.STATUS) in jobs.ACTIVE_STATUSES:
            running.append(plan_job.name)
        for key in ("bolme_karti", "birlestirme_karti"):
            if state.get("durum") in ("bolme-karti", "birlestirme-karti"):
                _close_card(vault, state.get(key))
        state.update(durum="iptal", neden_kapandi="paralel iş iptal edildi")
        state.setdefault("kararlar", []).append({"zaman": _stamp(now), "karar": "iptal"})
        save_state(durum_dir, state)
    return {"grup": grup, "durum": "iptal", "calisan_isler": running}


def complete_lines(vault, state):
    """The lines whose every part is bitti (only these are merged: a line with an unfinished part may hold that part's
    half-done changes in its worktree)."""
    statuses = _part_statuses(vault, state)
    return [ln for ln in state.get("hatlar") or [] if all(statuses.get(c) == S.DONE for c in ln["parcalar"])]


def _part_statuses(vault, state):
    out = {}
    for p in state.get("parcalar") or []:
        job = jobs.find(vault, p["is"]) if p.get("is") else None
        out[p["kod"]] = job.meta.get(K.STATUS) if job is not None else "yok"
    return out


# --- git ---

def _git(folder, args, extra_config=(), timeout=GIT_TIMEOUT, git_bin="git"):
    """(exit code, stdout, stderr) of a server git call in folder (gitsafe.argv: no hooks, filters neutralised)."""
    try:
        proc = subprocess.run([*gitsafe.argv(git_bin, folder, *extra_config), *args], capture_output=True, text=True,
                              timeout=timeout, env=dict(gitsafe._env(), GIT_OPTIONAL_LOCKS="1"),
                              stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return 124, "", "git zaman aşımı"
    except OSError as e:
        return 127, "", f"git çalışmadı: {type(e).__name__}"
    return proc.returncode, proc.stdout, proc.stderr


class GitError(Exception):
    pass


def _must(folder, args, extra_config=(), what="git"):
    code, out, err = _git(folder, args, extra_config)
    if code != 0:
        raise GitError(f"{what}: {(err or out).strip()[:300] or f'çıkış {code}'}")
    return out


MERGE_DRIVER = re.compile(r"^merge\.(.+)\.driver$", re.I)


def _changed_files(folder, base, branch):
    """The paths that differ between base and branch (a rename shows both names), or None when git could not tell. A name
    that is not UTF-8 is shown with replacement characters: this feeds a warning and never stops a merge."""
    args = ["diff", "--name-only", "-z", "--no-renames", "--no-ext-diff", "--no-textconv", base, branch, "--"]
    try:
        proc = subprocess.run([*gitsafe.argv("git", folder), *args], capture_output=True, timeout=GIT_TIMEOUT,
                              env=gitsafe._env(), stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode != 0:
        return None
    return [f for f in proc.stdout.decode("utf-8", "replace").split("\0") if f]


def merge_overrides(folder):
    """-c items that turn every configured merge driver into `false` (a conflict) for the server's own `git merge`: a
    part's committed .gitattributes could name a driver from the shared .git/config, which would run unsandboxed."""
    code, out, _ = _git(folder, ["config", "--get-regexp", r"^merge\..*\.driver$"])
    driver_names = []
    for line in (out or "").splitlines() if code == 0 else []:
        m = MERGE_DRIVER.match(line.split(" ", 1)[0])
        if m and m.group(1) not in driver_names and "\n" not in m.group(1):
            driver_names.append(m.group(1))
    return tuple(f"merge.{n}.driver=false" for n in driver_names)


def _inside_worktrees(root, path):
    """True when path is inside <root>/.claude/worktrees, neither of those two folders is a symlink (a session could
    point them anywhere, e.g. into a forbidden project) and neither the path nor its real path is forbidden."""
    claude_dir = os.path.join(root, WORKTREE_PARENT[0])
    parent_dir = os.path.join(root, *WORKTREE_PARENT)
    if os.path.islink(claude_dir) or os.path.islink(parent_dir):
        return False
    parent = os.path.realpath(parent_dir)
    real = os.path.realpath(path)
    if launch.is_forbidden_path(path) or launch.is_forbidden_path(real):
        return False
    return real.startswith(parent + os.sep) and os.path.dirname(real) == parent


def ensure_worktree(root, path, branch, base):
    """Makes (or finds) the office worktree `path` on `branch` (an office branch: is_office_branch) from `base`. Raises
    GitError."""
    if not is_office_branch(branch):
        raise GitError(f"dal ofisin dalı değil: {branch}")
    if not _inside_worktrees(root, path):
        raise GitError(f"çalışma kopyası yolu kabul edilmedi: {path}")
    if os.path.lexists(path):
        if os.path.islink(path) or not os.path.isfile(os.path.join(path, ".git")):
            raise GitError(f"{path} var ama ofisin çalışma kopyası değil")
        head = _must(path, ["rev-parse", "--abbrev-ref", "HEAD"], what="çalışma kopyasının dalı okunamadı").strip()
        if head != branch:
            raise GitError(f"{path} başka bir dalda ({head}), beklenen {branch}")
        return path
    os.makedirs(os.path.dirname(path), exist_ok=True)
    exists = _git(root, ["rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"])[0] == 0
    args = ["worktree", "add", "--quiet", path, branch] if exists else \
        ["worktree", "add", "--quiet", "-b", branch, path, base]
    _must(root, args, what="git worktree add")
    return path


def _user_excludes():
    """The owner's global ignore file (core.excludesFile, else git's default ~/.config/git/ignore), for `git add`:
    gitsafe's argv turns it off for reads, but a commit must not take what the owner keeps out everywhere."""
    try:
        proc = subprocess.run(["git", "config", "--global", "--path", "--get", "core.excludesFile"], capture_output=True,
                              text=True, timeout=10, stdin=subprocess.DEVNULL)
        path = proc.stdout.strip() if proc.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        path = ""
    if not path:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
        path = os.path.join(base, "git", "ignore")
    path = os.path.expanduser(path)
    return (f"core.excludesFile={path}",) if os.path.isfile(path) else ()


def commit_all(folder, message):
    """Commits every change of an office worktree on its own branch (without bytecode, .env files, .DS_Store and what
    the owner's global ignore file keeps out). True when it committed."""
    _must(folder, ["add", "-u", "--", "."], what="git add -u")  # tracked files always (e.g. a tracked .env.example)
    _must(folder, ["add", "-A", "--", ".", *ADD_EXCLUDES], _user_excludes(), what="git add")
    if _git(folder, ["diff", "--cached", "--quiet", "--no-ext-diff"])[0] == 0:
        return False
    _must(folder, ["commit", "--quiet", "--no-verify", "-m", message], COMMIT_CONFIG, what="git commit")
    return True


def remove_worktree(root, path):
    """`git worktree remove --force` of an office worktree (only inside <project>/.claude/worktrees). Returns ""
    or the error."""
    if not _inside_worktrees(root, path):
        return "çalışma kopyası yolu kabul edilmedi"
    if not os.path.lexists(path):
        return ""
    code, out, err = _git(root, ["worktree", "remove", "--force", path])
    return "" if code == 0 else (err or out).strip()[:200] or f"çıkış {code}"


def temizle(cfg, durum_dir, grup, now=None):
    """Removes the office worktrees of a closed group (`ofis.py paralel temizle`, only on the owner's word, or option
    B of the merge card). Branches stay. Returns {grup, kaldirilan, hatalar}."""
    vault = os.path.expanduser(cfg[C.VAULT_FOLDER])
    state = load_state(durum_dir, grup)
    if state is None:
        raise Refused(f"paralel iş bulunamadı: {grup}")
    if state.get("durum") not in FINAL:
        raise Refused(f"{grup} henüz kapanmadı ({state.get('durum')}); çalışma kopyaları kapanınca kaldırılır")
    if any(s in jobs.ACTIVE_STATUSES for s in _part_statuses(vault, state).values()):
        raise Refused("bir parça hâlâ çalışıyor; önce bitsin ya da iptal edilsin")
    root = launch.resolve_project(cfg, state["proje"])
    folders = [ln.get("klasor") for ln in state.get("hatlar") or []]
    folders += [m.get("klasor") for m in state.get("birlestirmeler") or []]
    removed, errors = [], []
    lines = {ln.get("klasor"): ln for ln in state.get("hatlar") or []}
    for folder in dict.fromkeys(f for f in folders if f):
        if not os.path.lexists(folder):
            continue
        if folder in lines and os.path.isdir(folder):
            # a line that was never merged (iptal, ceo, a partial merge) holds its parts' only copy: commit it on the
            # line's own branch first, so "the branches stay" keeps the work
            try:
                commit_all(folder, f"ofis paralel {grup} {lines[folder]['ad']}: temizlikten önce kayıt")
            except GitError as e:
                errors.append(f"{folder}: kaldırılmadı, değişiklikler kaydedilemedi ({e})")
                continue
        error = remove_worktree(root, folder)
        if error:
            errors.append(f"{folder}: {error}")
        else:
            removed.append(folder)
    _git(root, ["worktree", "prune"])
    state["temizlik"] = "yapildi" if not errors else "eksik"
    state["temizlik_zamani"] = _stamp(now or datetime.now())
    state["temizlik_hatalari"] = errors
    save_state(durum_dir, state)
    return {"grup": grup, "kaldirilan": removed, "hatalar": errors}


# --- the start of a planlama or part job (ofis.start_job) ---

def start(cfg, durum_dir, job_name, claude_bin=None, now=None, suffix=None, worktree=False, permission_mode=None):
    """Starts the planlama job (its prompt from the state) or a part (its line's worktree, then the session there).
    Raises launch.Refused (dispatcher.LimitReached for a limit)."""
    import dispatcher  # lazy: dispatcher imports this module lazily too
    if worktree:
        raise launch.Refused("paralel işin işleri --worktree ile başlatılmaz; ofis kendi çalışma kopyasını açar")
    state = state_of_job(durum_dir, job_name)
    if state is None or state.get("durum") in FINAL:
        raise launch.Refused(f"{job_name}: paralel iş kaydı yok ya da kapanmış")
    gate = dispatcher.start_gate(cfg, durum_dir)
    if role(durum_dir, job_name) == PLAN_ROLE:
        return launch.start_job(cfg, job_name, claude_bin=claude_bin, now=now, suffix=suffix,
                                permission_mode=permission_mode, durum_dir=durum_dir, gate=gate,
                                task=plan_prompt(state))
    if role(durum_dir, job_name) != PART_ROLE:
        raise launch.Refused(f"{job_name}: paralel işte rolü yok")
    rec = records.load(durum_dir, job_name) or {}
    code = rec.get(K.PARALLEL_PART)
    part = next((p for p in state.get("parcalar") or [] if p.get("kod") == code and p.get("is") == job_name), None)
    line = next((ln for ln in state.get("hatlar") or [] if part and ln["ad"] == part.get("hat")), None)
    if part is None or line is None:
        raise launch.Refused(f"{job_name}: parça paralel iş kaydında bulunamadı")
    if state.get("durum") not in ("onaylandi", "parcalar") and not (state.get("durum") == "durdu" and
                                                                   state.get("durdu_nedeni") == "parca"):
        raise launch.Refused(f"{job_name}: paralel iş {state.get('durum')} ({state.get('durdu_nedeni') or '—'}); "
                             "parça başlatılmaz")
    import dispatcher as _d
    vault = os.path.expanduser(cfg[C.VAULT_FOLDER])
    wip = gate

    def gate(current):  # also under the job lock in launch.start_job: never two parts of one line in its worktree
        for other in state.get("parcalar") or []:
            if other.get("hat") == line["ad"] and other.get("is") and other["is"] != job_name:
                found = jobs.find(vault, other["is"])
                if found is not None and found.meta.get(K.STATUS) in _d.OCCUPYING:
                    raise _d.LimitReached(f"aynı hattın {other['kod']} parçası aynı çalışma kopyasında hâlâ açık; "
                                          "parça sırada kalır")
        wip(current)
    try:
        job = jobs.load(os.path.expanduser(cfg[C.VAULT_FOLDER]), job_name)
    except jobs.JobError as e:
        raise launch.Refused(str(e)) from e
    gate(job)  # a limit holds the part back before any git runs (checked again under the lock in start_job)
    root = launch.resolve_project(cfg, state["proje"])
    try:
        folder = ensure_worktree(root, line["klasor"], line["dal"], state["taban"])
    except GitError as e:
        raise launch.Refused(f"çalışma kopyası açılamadı: {e}") from None
    brief = kontrol.load_brief(durum_dir, job_name)
    if brief is None:
        raise launch.Refused(f"{job_name}: güvenilir brif kaydı yok")
    task = _part_text(brief["brief"], state, part, line["ad"], line["dal"])
    return launch.start_job(cfg, job_name, claude_bin=claude_bin, now=now, suffix=suffix,
                            permission_mode=permission_mode, durum_dir=durum_dir, gate=gate, task=task,
                            calisma=folder)


def part_count(cfg, vault, durum_dir, project):
    """The parts of a project that occupy a slot now (running, waiting for a decision or in review)."""
    import dispatcher
    return sum(1 for j in jobs.list_jobs(vault, (jobs.ACTIVE,))
               if j.meta.get(K.PROJECT) == project and j.meta.get(K.STATUS) in dispatcher.OCCUPYING
               and is_part(durum_dir, j.name))


# --- the engine (post office thread) ---

class Engine:
    def __init__(self, cfg, durum_dir, ceo, now=datetime.now, log=None, worker=None):
        self.cfg = cfg
        self.durum_dir = durum_dir
        self.ceo = ceo
        self.now = now
        self.log_file = log or sys.stderr
        self.worker = worker
        self.last_error = None

    @property
    def vault(self):
        return os.path.expanduser(self.cfg[C.VAULT_FOLDER])

    def log(self, text):
        try:
            self.log_file.write(f"ofis paralel: {text}\n")
            self.log_file.flush()
        except (OSError, ValueError):
            pass

    def _notify(self, state, key, text):
        """One CEO notice per key (also kept in the state: a trimmed sent log never repeats it)."""
        sent = state.setdefault("bildirilen", [])
        if key in sent:
            return
        self.ceo.enqueue(SYSTEM_PREFIX + text, key)
        sent.append(key)
        del sent[:-50]

    def advance(self):
        self.last_error = None
        for grup in groups(self.durum_dir):
            state = load_state(self.durum_dir, grup)
            if state is None or state.get("durum") in FINAL and state.get("temizlik") != "istendi":
                continue
            try:
                with jobs.locked(self.vault):
                    self._advance_one(grup)
            except (OSError, ValueError, jobs.JobError, Refused, launch.Refused) as e:
                self.last_error = f"paralel {grup}: {type(e).__name__}: {e}"
                self.log(self.last_error)

    def _advance_one(self, grup):
        state = load_state(self.durum_dir, grup)  # again, under the lock
        if state is None:
            return
        handler = getattr(self, "_" + state.get("durum", "").replace("-", "_"), None)
        if state.get("durum") == "bitti" and state.get("temizlik") == "istendi":
            self._cleanup(state)
            return
        if handler is not None and state.get("durum") not in FINAL:
            handler(state)

    # each step

    def _plan(self, state):
        name = state.get("plan_isi") or ""
        job = jobs.find(self.vault, name) if name else None
        status = job.meta.get(K.STATUS) if job is not None else "yok"
        if status in (S.CANCELLED, S.FAILED, "yok"):
            state.update(durum="iptal", neden_kapandi=f"bölme işi {status}")
            save_state(self.durum_dir, state)
            return
        if status != S.DONE:
            return
        text = kontrol.load_report(self.durum_dir, name) or ""
        contract, errors = parse_contract(text)
        parts, split_errors = parse_split(text, {**state, "sozlesme": contract})
        errors = split_errors + errors
        if errors:
            state.update(durum="durdu", durdu_nedeni="bolme", hatalar=errors[:20])
            self._notify(state, f"paralel-{state['grup']}-bolme-gecersiz", dil.t(
                "{proje} paralel işinin bölmesi okunamadı: {baslik}. Hatalar: {hatalar}. {sahip_e} sor: yeni bir "
                "istekle mi yeniden denensin, yoksa kapatılsın mı (`{iptal}`)? Bölme işi: "
                "[[{is_}]]", self.cfg, proje=state["proje"], baslik=state["baslik"], hatalar="; ".join(errors[:6]),
                sahip_e=sahip.e(self.cfg), grup=state["grup"], is_=jobs.stem(name), **_commands(state["grup"])))
            save_state(self.durum_dir, state)
            return
        lines, reasons = lines_of(parts)
        root = launch.resolve_project(self.cfg, state["proje"])
        for ln in lines:
            ln["klasor"] = worktree_path(root, state["grup"], ln["ad"])
            ln["dal"] = branch_name(state["grup"], ln["ad"])
            for code in ln["parcalar"]:
                next(p for p in parts if p["kod"] == code)["hat"] = ln["ad"]
        state.update(parcalar=parts, hatlar=lines, sira_nedenleri=reasons, sozlesme=contract)
        now = self.now()
        note = card_name(self.vault, self.durum_dir, state, "bolme_karti", TUR_BOLME, now)
        _write_card(self.vault, note, split_card(self.cfg, self.durum_dir, state, now))
        state.update(durum="bolme-karti", bolme_karti=note)
        self._notify(state, f"paralel-{state['grup']}-bolme", dil.t(
            "{proje} paralel iş bölmesi hazır: {baslik}. {n} parça, {h} hat (aynı anda en çok {sinir} parça). "
            "{sahip_e} kartın beklediğini tek satırla söyle; cevabı sen verme. Parçalar ancak {sahip_in} kartta "
            "onayıyla başlar. Karar kartı: [[{kart}]]", self.cfg, proje=state["proje"], baslik=state["baslik"],
            n=len(parts), h=len(lines), sinir=max_parca(self.cfg), sahip_e=sahip.e(self.cfg),
            sahip_in=sahip.in_(self.cfg), kart=note[:-3]))
        save_state(self.durum_dir, state)

    def _onaylandi(self, state):
        import ofis  # lazy: ofis imports this module
        root = launch.resolve_project(self.cfg, state["proje"])
        if not state.get("taban"):
            base = launch.git_head(root)
            if not base:
                state.update(durum="durdu", durdu_nedeni="git", hatalar=["projenin HEAD commit'i okunamadı"])
                self._notify(state, f"paralel-{state['grup']}-git", dil.t(
                    "{proje} paralel işi durdu: {baslik}. Projenin son commit'i okunamadı; parçalar başlatılmadı. "
                    "{sahip_e} bildir.", self.cfg, proje=state["proje"], baslik=state["baslik"],
                    sahip_e=sahip.e(self.cfg)))
                save_state(self.durum_dir, state)
                return
            state["taban"] = base
            save_state(self.durum_dir, state)
        existing = self._existing_parts(state["grup"])
        now = self.now()
        for ln in state["hatlar"]:
            previous = None
            for code in ln["parcalar"]:
                part = next(p for p in state["parcalar"] if p["kod"] == code)
                name = part.get("is") or existing.get(code)
                if not name:
                    try:
                        job, _ = ofis.add_job(
                            self.cfg, self.durum_dir, state["proje"], f"{code}: {part['baslik']}"[:launch.MAX_TITLE],
                            part_brief(state, part), now, tier=launch.KOD_TIER, depends=[previous] if previous else None,
                            group=state["grup"], extra={KEY: state["grup"]}, deneme=state.get("deneme", False),
                            budget=state.get("butce_parca") or None, kuyruk=False,
                            dis_kodlayici=bool(state.get("dis_kodlayici")),
                            kimlik="api-miras" if state.get("api_kredisi") else None,
                            kayit={KEY: state["grup"], K.PARALLEL_ROLE: PART_ROLE, K.PARALLEL_PART: code,
                                   K.CLAUDE_ONLY: names.YESNO.YES if state.get("yalniz_claude") else "",
                                   K.PARALLEL_LINE: ln["ad"], K.PARALLEL_FOLDER: ln["klasor"],
                                   K.PARALLEL_BRANCH: ln["dal"]})
                    except (ofis.Refused, launch.Refused) as e:
                        state.update(durum="durdu", durdu_nedeni="ekleme", hatalar=[f"{code}: {e}"])
                        self._notify(state, f"paralel-{state['grup']}-ekleme-{code}", dil.t(
                            "{proje} paralel işi durdu: {baslik}. {kod} parçası eklenemedi: {neden}. {sahip_e} "
                            "bildir; kapatmak için `{iptal}`.", self.cfg,
                            proje=state["proje"], baslik=state["baslik"], kod=code, neden=e,
                            sahip_e=sahip.e(self.cfg), grup=state["grup"], **_commands(state["grup"])))
                        save_state(self.durum_dir, state)
                        return
                    name = job.name
                    records.update(self.durum_dir, name, {KEY: state["grup"], K.PARALLEL_ROLE: PART_ROLE,
                                                          K.PARALLEL_PART: code, K.PARALLEL_LINE: ln["ad"],
                                                          K.PARALLEL_FOLDER: ln["klasor"],
                                                          K.PARALLEL_BRANCH: ln["dal"]},
                                   create=False)
                part["is"] = name
                save_state(self.durum_dir, state)
                previous = name
        state["durum"] = "parcalar"
        save_state(self.durum_dir, state)
        self.log(f"{state['grup']}: {len(state['parcalar'])} parts added")

    def _existing_parts(self, grup):
        """{code: job name} of the part jobs already written for this group (a crash between add and save)."""
        out = {}
        folder = os.path.join(self.durum_dir, records.FOLDER)
        try:
            rec_names = sorted(n[:-5] for n in os.listdir(folder) if n.endswith(".json"))
        except OSError:
            return out
        for n in rec_names:
            try:
                rec = records.load(self.durum_dir, n)
            except jobs.JobError:
                continue
            if rec and rec.get(KEY) == grup and rec.get(K.PARALLEL_ROLE) == PART_ROLE and rec.get(K.PARALLEL_PART):
                out.setdefault(rec[K.PARALLEL_PART], rec.get(K.JOB) or n)
        return out

    def _parcalar(self, state):
        statuses = _part_statuses(self.vault, state)
        if any(s not in jobs.FINAL_STATUSES for s in statuses.values()):
            return
        if all(s == S.DONE for s in statuses.values()):
            state["durum"] = "birlestiriliyor"
            save_state(self.durum_dir, state)
            self._submit(state)
            return
        open_parts = ", ".join(f"{c} {s}" for c, s in statuses.items() if s != S.DONE)
        state.update(durum="durdu", durdu_nedeni="parca", hatalar=[open_parts])
        key = "paralel-{}-parca-{}".format(state["grup"], hashlib.sha256(json.dumps(statuses, sort_keys=True)
                                                                         .encode()).hexdigest()[:10])
        self._notify(state, key, dil.t(
            "{proje} paralel işi durdu: {baslik}. Her parça bitmedi ({parcalar}); birleştirme yapılmadı. {sahip_e} "
            "sor: takılan parça devam mı etsin (`{devam} <iş>`), yalnız biten parçalar mı birleştirilsin "
            "(`{birlestir}`), yoksa iş kapansın mı (`{iptal}`)?",
            self.cfg, proje=state["proje"], baslik=state["baslik"], parcalar=open_parts, sahip_e=sahip.e(self.cfg),
            grup=state["grup"], **_commands(state["grup"])))
        save_state(self.durum_dir, state)

    def _durdu(self, state):
        if state.get("durdu_nedeni") != "parca":
            return
        statuses = _part_statuses(self.vault, state)
        if any(s not in jobs.FINAL_STATUSES for s in statuses.values()) or all(s == S.DONE for s in statuses.values()):
            state["durum"] = "parcalar"  # a part went on (devam): wait again; all finished: merge
            save_state(self.durum_dir, state)
            self._parcalar(state)

    def _birlestiriliyor(self, state):
        self._submit(state)

    def _submit(self, state):
        if self.worker is not None:
            self.worker.submit(state["grup"])

    def _cleanup(self, state):
        try:
            result = temizle(self.cfg, self.durum_dir, state["grup"], self.now())
        except (Refused, launch.Refused) as e:
            state = load_state(self.durum_dir, state["grup"]) or state
            state["temizlik"] = "eksik"
            state["temizlik_hatalari"] = [str(e)]
            save_state(self.durum_dir, state)
            result = {"kaldirilan": [], "hatalar": [str(e)]}
        state = load_state(self.durum_dir, state["grup"]) or state
        self._notify(state, f"paralel-{state['grup']}-temizlik", dil.t(
            "{proje} paralel işinin çalışma kopyaları kaldırıldı: {n} klasör{hata}. Dallar duruyor. {sahip_e} tek "
            "satırla söyle.", self.cfg, proje=state["proje"], n=len(result["kaldirilan"]),
            hata=("; kaldırılamayan: " + "; ".join(result["hatalar"])) if result["hatalar"] else "",
            sahip_e=sahip.e(self.cfg)))
        save_state(self.durum_dir, state)


# --- the merge worker (its own thread) ---

class Birlestirici:
    """Merges one group at a time (commits on the office's line branches, the integration worktree, the combined
    Kontrol, the card). runner(command, cwd, timeout, **kw) is kontrol.run_command (tests pass a fake)."""

    def __init__(self, cfg, durum_dir, ceo, now=datetime.now, log=None, runner=None):
        self.cfg = cfg
        self.durum_dir = durum_dir
        self.ceo = ceo
        self.now = now
        self.log_file = log or sys.stderr
        self.runner = runner or kontrol.run_command
        self._queue = queue.Queue()
        self._lock = threading.Lock()
        self._queued = []
        self.running = None
        self.last_error = None
        timeout = cfg.get("kontrol_timeout_s")
        self.timeout = timeout if isinstance(timeout, (int, float)) and not isinstance(timeout, bool) \
            and timeout > 0 else kontrol.DEFAULT_TIMEOUT

    @property
    def vault(self):
        return os.path.expanduser(self.cfg[C.VAULT_FOLDER])

    def log(self, text):
        try:
            self.log_file.write(f"ofis paralel birleştirme: {text}\n")
            self.log_file.flush()
        except (OSError, ValueError):
            pass

    def submit(self, grup):
        with self._lock:
            if grup in self._queued or grup == self.running:
                return False
            self._queued.append(grup)
        self._queue.put(grup)
        return True

    def _next(self, timeout):
        try:
            grup = self._queue.get(timeout=timeout) if timeout else self._queue.get_nowait()
        except queue.Empty:
            return None
        with self._lock:
            if grup in self._queued:
                self._queued.remove(grup)
            self.running = grup
        return grup

    def _done(self):
        with self._lock:
            self.running = None

    def run_pending(self):
        while True:
            grup = self._next(None)
            if grup is None:
                return
            try:
                self.merge(grup)
            finally:
                self._done()

    def run(self, stop_event, interval=1.0):
        while not stop_event.is_set():
            grup = self._next(interval)
            if grup is None:
                continue
            try:
                self.merge(grup)
            except Exception as e:  # keep the thread alive; the state stays birlestiriliyor and is submitted again
                self.last_error = f"paralel birleştirme {grup}: {type(e).__name__}: {e}"
                self.log(self.last_error)
            finally:
                self._done()

    def _notify(self, state, key, text):
        sent = state.setdefault("bildirilen", [])
        if key in sent:
            return
        self.ceo.enqueue(SYSTEM_PREFIX + text, key)
        sent.append(key)
        del sent[:-50]

    def _stop(self, grup, error):
        with jobs.locked(self.vault):
            state = load_state(self.durum_dir, grup)
            if state is None or state.get("durum") != "birlestiriliyor":
                return
            n = int(state.get("birlestirme_turu") or 0)
            state.update(durum="durdu", durdu_nedeni="birlestirme", hatalar=[str(error)[:500]])
            self._notify(state, f"paralel-{grup}-birlestirme-hatasi-{n}", dil.t(
                "{proje} paralel işinin birleştirmesi yapılamadı: {baslik}. Neden: {neden}. Çalışma kopyaları duruyor. "
                "{sahip_e} bildir; yeniden denemek için `{yeniden}`, kapatmak için `{iptal}`.", self.cfg,
                proje=state["proje"], baslik=state["baslik"], neden=str(error)[:300], sahip_e=sahip.e(self.cfg),
                grup=grup, **_commands(grup)))
            save_state(self.durum_dir, state)
        self.log(f"{grup}: merge stopped: {type(error).__name__}: {error}")

    def merge(self, grup):
        with jobs.locked(self.vault):
            state = load_state(self.durum_dir, grup)
            if state is None or state.get("durum") != "birlestiriliyor":
                return
            n = int(state.get("birlestirme_turu") or 0)
            result = state.get("birlestirme") if n and (state.get("birlestirme") or {}).get("tur") == n else None
            unknown = result is None and n and state.get("kontrol_basladi") == n
            if result is None and not unknown:
                n += 1
                state["birlestirme_turu"] = n  # a crash before the Kontrol starts the next attempt under a new name
                save_state(self.durum_dir, state)
        try:
            if unknown:  # its outcome was lost: a command is never repeated without the owner's word
                raise GitError(dil.t("birleşik Kontrol çalışırken ofis kapandı; sonucu bilinmiyor, komut yeniden "
                                     "çalıştırılmadı", self.cfg))
            if result is None:
                result = self._merge(state, n)
            self._card(grup, n, result)
        except Exception as e:  # noqa: BLE001 — never an endless retry that makes a new worktree each time
            self._stop(grup, e)

    def _card(self, grup, n, result):
        with jobs.locked(self.vault):
            current = load_state(self.durum_dir, grup)
            if current is None or current.get("durum") != "birlestiriliyor":
                return  # cancelled meanwhile
            current["birlestirme"] = result
            now = self.now()
            save_state(self.durum_dir, current)  # the outcome first: a restart writes the card, it runs nothing again
            note = card_name(self.vault, self.durum_dir, current, "birlestirme_karti", TUR_BIRLESTIRME, now)
            _write_card(self.vault, note, merge_card(self.cfg, self.durum_dir, current, now))
            current.update(durum="birlestirme-karti", birlestirme_karti=note)
            k = result.get("kontrol") or {}
            outcome = (dil.t("çakışma var ({n} hat)", self.cfg, n=len(result["cakismalar"])) if result["cakismalar"]
                       else dil.t("birleşik Kontrol geçti", self.cfg) if k.get("cikis") == 0
                       else dil.t("birleşik Kontrol geçmedi", self.cfg) if k
                       else dil.t("birleşik Kontrol çalıştırılmadı", self.cfg))
            extra = sum(o.get("n") or 0 for o in result.get("liste_disi") or [])
            if extra:
                outcome += dil.t(", listede olmayan {n} dosya değişmiş", self.cfg, n=extra)
            if any(o.get("hata") for o in result.get("liste_disi") or []):
                outcome += dil.t(", bazı hatlarda değişen dosyalar okunamadı", self.cfg)
            self._notify(current, f"paralel-{grup}-birlestirme-{n}", dil.t(
                "{proje} paralel işi birleştirildi, onay bekliyor: {baslik} — {sonuc}. {sahip_e} kartın beklediğini "
                "tek satırla söyle; cevabı sen verme. Ofis projenin dalına hiçbir şey işlemedi, push yok. Karar "
                "kartı: [[{kart}]]", self.cfg, proje=current["proje"], baslik=current["baslik"], sonuc=outcome,
                sahip_e=sahip.e(self.cfg), kart=note[:-3]))
            save_state(self.durum_dir, current)
        self.log(f"{grup}: merged (attempt {n})")

    def _merge(self, state, n):
        root = launch.resolve_project(self.cfg, state["proje"])
        base = state.get("taban") or ""
        if not launch.GIT_SHA.fullmatch(base):
            raise GitError("taban commit yok")
        lines = complete_lines(self.vault, state)
        if not state.get("yalniz_bitenler") and len(lines) < len(state["hatlar"]):
            raise GitError("her hattın her parçası bitmedi")
        if not lines:
            raise GitError("bütün parçaları biten hat yok")
        merged_lines, conflicts = [], []
        for ln in lines:
            if not is_office_branch(ln.get("dal")):
                raise GitError(f"hat {ln['ad']}: dal ofisin dalı değil ({ln.get('dal')})")
            if not os.path.isdir(ln["klasor"]):
                raise GitError(f"hat {ln['ad']}: çalışma kopyası yok ({ln['klasor']})")
            commit_all(ln["klasor"], f"ofis paralel {state['grup']} {ln['ad']}: {', '.join(ln['parcalar'])}")
        outside = outside_files(state, {ln["ad"]: _changed_files(ln["klasor"], base, ln["dal"]) for ln in lines})
        name = f"birlesik-{n}"
        folder = worktree_path(root, state["grup"], name)
        branch = branch_name(state["grup"], name)
        with jobs.locked(self.vault):  # recorded before it exists: a crash or a failure can still be cleaned up
            current = load_state(self.durum_dir, state["grup"])
            if current is None or current.get("durum") != "birlestiriliyor":
                raise GitError("paralel iş bu arada değişti")
            current.setdefault("birlestirmeler", []).append({"klasor": folder, "dal": branch})
            save_state(self.durum_dir, current)
        ensure_worktree(root, folder, branch, base)
        for ln in lines:
            code, out, err = _git(folder, ["merge", "--no-ff", "--no-edit", "-m",
                                           f"ofis paralel {state['grup']}: {ln['ad']} birleşti", ln["dal"]],
                                  COMMIT_CONFIG + merge_overrides(folder))
            if code == 0:
                merged_lines.append(ln["ad"])
                continue
            files = [f for f in _git(folder, ["diff", "--name-only", "--diff-filter=U"])[1].splitlines() if f]
            _git(folder, ["merge", "--abort"])
            conflicts.append({"hat": ln["ad"], "dosyalar": files[:30] or [(err or out).strip()[:200]]})
        code, stat, err = _git(folder, ["diff", "--stat", "--no-color", "--no-ext-diff", "--no-textconv", base,
                                        "HEAD", "--"])
        stat = (stat.strip() or "(değişiklik yok)") if code == 0 else f"(git diff çalışmadı: {err.strip()[:200]})"
        if len(stat) > 3000:
            stat = stat[:3000].rstrip() + "\n…"
        result = {"tur": n, "klasor": folder, "dal": branch, "birlesen": merged_lines, "cakismalar": conflicts,
                  "liste_disi": outside, "diff_stat": stat, "zaman": _stamp(self.now())}
        if conflicts:
            return result
        command = state.get("kontrol") or ""
        if not command or records.digest(command) != state.get("kontrol_ozet"):
            result["kontrol_red"] = "güvenilir birleşik Kontrol kaydı bozuk"
            return result
        if kontrol.forbidden_command(command):
            result["kontrol_red"] = "komut yasak bir yolu içeriyor"
            return result
        extra = {}
        import dis_kodlayici
        taken = any(records.server_value(self.durum_dir, p["is"], K.EXTERNAL_CODER)  # also a part it took at quota
                    for p in state["parcalar"] if p.get("is"))
        if (state.get("dis_kodlayici") or taken or state["proje"] in dis_kodlayici.pilot_projeleri(self.cfg)
                or launch.isolated(self.cfg, state["proje"])):
            # model-written code may be in the merged copy: the external coder's sandbox, as for a part's Kontrol
            try:
                shell, env = dis_kodlayici.kontrol_kabugu(self.cfg, state["plan_isi"], folder, state["proje"])
            except (dis_kodlayici.Hata, OSError) as e:
                result["kontrol_red"] = str(e)
                return result
            extra = {"shell": shell, "env": env}
        with jobs.locked(self.vault):  # on disk before the command starts (see merge)
            current = load_state(self.durum_dir, state["grup"])
            if current is None or current.get("durum") != "birlestiriliyor":
                raise GitError("paralel iş bu arada değişti")
            current["kontrol_basladi"] = n
            save_state(self.durum_dir, current)
            durable.sync_folder(_dir(self.durum_dir, state["grup"]))
        self.log(f"{state['grup']}: running the combined kontrol")
        run = self.runner(command, folder, timeout=self.timeout, **extra)
        result["kontrol"] = {"cikis": run.exit_code, "sure_sn": round(run.seconds, 1), "zaman_asimi": run.timed_out,
                             "cikti": kontrol._tail(run.output or "", OUTPUT_TAIL)}
        return result


# --- read-only listing (`ofis.py paralel durum`) ---

def durum_metni(cfg, durum_dir):
    vault = os.path.expanduser(cfg[C.VAULT_FOLDER])
    rows = []
    for grup in groups(durum_dir):
        state = load_state(durum_dir, grup)
        if state is None:
            continue
        statuses = _part_statuses(vault, state)
        parts = ", ".join(f"{c} {s}" for c, s in statuses.items()) or "—"
        rows.append(f"{grup} · {state.get('proje')} · {state.get('durum')} · {state.get('baslik')} · parçalar: {parts}")
    a = ayarlar(cfg)
    head = (f"Paralel iş: {'açık' if a['acik'] else 'kapalı'} · projeler: {', '.join(a['projeler']) or '—'} · aynı "
            f"anda en çok {a['max_parca']} parça\n")
    return head + ("\n".join(rows) if rows else "(paralel iş yok)") + "\n"


