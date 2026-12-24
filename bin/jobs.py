"""Job notes of the office: <office>/Jobs/{Queued,Active,Finished}/<name>.md (the old
Isler/{Siradakiler,Devam-Edenler,Bitenler} spellings are still read).

The folder follows the status (durum): a status change rewrites the note in place (temp file + os.replace) and then
moves it to its status folder with os.replace, keeping the file name and never overwriting another file. A crash
between the two steps leaves a misplaced note that settle() (called by every update) moves to the right folder.
Notes link to each other by bare file name ([[2026-11-10-183820-ornek-uygulama]]), so moves never break links.

Writers (bin/ofis.py, the server's post office, bin/launch.py) serialise every read-modify-write with an flock on
durum/jobs.lock under the repo root: one fixed file for the server and the CEO, whose TMPDIR is sandboxed (nothing
extra is written into the vault). The lock is re-entrant within a thread, so a caller can hold it around a whole
scan + update. Readers take no lock.
Names are plain file names: no separators, no dotfiles, no symlinks out of the job folders.
"""
import contextlib
import fcntl
import hashlib
import os
import re
import tempfile
import threading
from collections import namedtuple

import dil
import durable
import names

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOCK_ENV = "OFIS_JOBS_LOCK"  # overrides the lock file (tests: never the real durum/)
K = names.FM_KEYS  # frontmatter keys (write form); parse() accepts every spelling
B = names.BRIEF_KEYS
H = names.HEADINGS
S = names.STATUS
ISLER = names.VAULT_DIRS.JOBS
QUEUED, ACTIVE, DONE = names.VAULT_DIRS.QUEUED, names.VAULT_DIRS.ACTIVE, names.VAULT_DIRS.FINISHED
FOLDERS = (QUEUED, ACTIVE, DONE)
LEGACY = ""  # the flat OFIS/Isler folder of phase 0; read only, until bin/migrate_v2.py has moved its notes
# Each folder above is a logical name (the write form). Readers scan every spelling of it (names.dirs: the English
# Jobs/{Queued,Active,Finished} and the Turkish Isler/{Siradakiler,Devam-Edenler,Bitenler}); a write puts the note in
# the write-form folder, so an update of a note found under another spelling moves it there (lazy convergence).
STATUS_FOLDER = {
    S.QUEUED: QUEUED,
    S.STARTING: ACTIVE, S.RUNNING: ACTIVE, S.AWAITING_DECISION: ACTIVE, S.IN_REVIEW: ACTIVE,
    S.CHECKING: ACTIVE,  # the project reported bitti; the server is running the job's Kontrol (bin/kontrol.py)
    S.DONE: DONE, S.STUCK: DONE, S.CANCELLED: DONE, S.FAILED: DONE,
}
ACTIVE_STATUSES = tuple(s for s, f in STATUS_FOLDER.items() if f == ACTIVE)
FINAL_STATUSES = tuple(s for s, f in STATUS_FOLDER.items() if f == DONE)
NOTE_NAME = re.compile(r"[^/\\\x00]{1,200}\.md")
FIELD_NAME = re.compile(r"[a-z_]{1,40}")
FIELD_ORDER = (K.TAGS, K.PROJECT, K.TITLE, K.STATUS, K.TIER, K.RUNNER, K.MODEL, K.EFFORT, K.BUDGET_USD, K.MAX_CALLS,
               K.DEPENDS_ON, K.GROUP, K.CHECK, K.CHECK_DIGEST, K.SESSION, K.SHORT_ID, K.WORKDIR, K.BASE_COMMIT,
               K.CREATED, K.STARTED, K.FINISHED)
PLACEHOLDER = names.label("NOTHING_YET", "tr")  # the empty ## Result in a Turkish office ("(none yet)" in English)
OLD_PLACEHOLDERS = {*names.label_aliases("NOTHING_YET"), "(bitince CEO yazar)", "(oturum başlatılıyor)"}
MAX_MESSAGES = 20  # processed inbox message ids kept in a note (idempotency of the post office)
NEEDS_QUOTES = re.compile(r"(?:^[\s\[\]{}&*#?|<>=!%@`'\",-])|(?::\s)|(?:\s#)|(?:\s$)|(?::$)")

# The job brief: ### subsections of ## Görev, in this order; only Hedef is required. Kontrol is also copied into the
# frontmatter (one line) for phase 2, where the server runs it. (brief key, heading) pairs, both in the write form;
# read_brief() accepts every spelling of a heading (names.heading_aliases).
BRIEF = ((B.GOAL, H.GOAL), (B.WHY, H.WHY), (B.CONSTRAINTS, H.CONSTRAINTS), (B.OUT_OF_SCOPE, H.OUT_OF_SCOPE),
         (B.CHECK, H.CHECK))
# Optional CEO fields (the owner, 2026-11-27, OFIS/Yapilacaklar/Brief-Baglam-Alani): where the relevant code lives
# (free text) and the files the job is expected to touch. read_brief() returns them only when the note has them, so an
# empty one is omitted everywhere. `dosyalar` is kept as one path per line (dosya_listesi / dosyalar_metni) and shown
# as a bullet list; touching another file is allowed — the session explains it in its report (launch.DOSYA_CONTRACT).
OPTIONAL_BRIEF = ((B.CONTEXT, H.CONTEXT), (B.FILES, H.FILES))
# The CEO's brief fields in display order (note, prompt, workflow steps, schedule note, manager prompt).
BRIEF_ORDER = (BRIEF[0], BRIEF[1], *OPTIONAL_BRIEF, BRIEF[2], BRIEF[3], BRIEF[4])
# Written only by the server (an escalated job, bin/kontrol.py): the earlier attempt, after the brief. read_brief()
# returns it only when the note has it.
EXTRA_BRIEF = ((B.PREVIOUS, H.PREVIOUS),)
ALL_BRIEF = BRIEF_ORDER + EXTRA_BRIEF
MAX_DOSYA = 100  # paths in a brief's `dosyalar`
MAX_DOSYA_YOLU = 300  # characters of one path
DOSYA_YASAK = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029`]")  # control characters and line breaks, the backtick

Job = namedtuple("Job", "name folder path meta body")


class JobError(Exception):
    """Invalid name, missing note, or a write that would overwrite another file."""


class StatusConflict(JobError):
    """The note's status is not one the caller expected (someone else changed it first)."""


# --- names and paths ---

def check_name(name):
    """The file name of a job note ('.md' added when missing). Raises JobError for unsafe names."""
    if not isinstance(name, str):
        raise JobError("job name must be a string")
    if not name.endswith(".md"):
        name += ".md"
    if not NOTE_NAME.fullmatch(name) or name.startswith(".") or ".." in name or len(name) > 200:
        raise JobError(f"invalid job name: {name!r}")
    return name


def kontrol_digest(command):
    """sha256 (hex) of a Kontrol command as the server stores it (stripped): `kontrol_ozet` on the note and on the
    server's record (bin/records.py); the Kontrol worker refuses a trusted command whose digest differs."""
    return hashlib.sha256(command.strip().encode("utf-8")).hexdigest()


def stem(name):
    return name[:-3] if name.endswith(".md") else name


def folder_for(status):
    """The folder of a status given in any spelling (names.STATUS)."""
    try:
        return STATUS_FOLDER[names.canon(S, status)]
    except (KeyError, TypeError):
        raise JobError(f"unknown job status: {status!r}") from None


def folder_path(vault_ofis, folder):
    """The write-form path of a logical job folder (where writes go)."""
    return os.path.join(vault_ofis, ISLER, folder) if folder else os.path.join(vault_ofis, ISLER)


def folder_dirs(vault_ofis, folder):
    """Every existing directory of a logical job folder, the write form first: each spelling of Isler/Jobs with each
    spelling of the sub-folder (names.dirs). A directory reached twice (one spelling a link to another) counts once."""
    tops = names.dirs(ISLER, "vault_dirs")
    subs = names.dirs(folder, "vault_dirs") if folder else ("",)
    out, seen = [], set()
    for top in tops:
        for sub in subs:
            path = os.path.join(vault_ofis, top, sub) if sub else os.path.join(vault_ofis, top)
            try:
                st = os.stat(path)
            except OSError:
                continue
            if not os.path.isdir(path) or (st.st_dev, st.st_ino) in seen:
                continue
            seen.add((st.st_dev, st.st_ino))
            out.append(path)
    return out


def _safe_path(folder_dir, name):
    """Path of a plain note `name` directly inside folder_dir, or None (missing, symlink, not a file, escapes)."""
    path = os.path.join(folder_dir, name)
    if os.path.islink(path) or not os.path.isfile(path):
        return None
    if os.path.dirname(os.path.realpath(path)) != os.path.realpath(folder_dir):
        return None
    return path


# --- parsing and rendering ---

def _unquote(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] == "'":
        return value[1:-1].replace("''", "'")  # YAML single quotes: '' is one '
    if len(value) >= 2 and value[0] == value[-1] == '"':
        return value[1:-1]
    return value


def parse(text):
    """(frontmatter lines, meta dict, body). Unknown frontmatter lines are kept verbatim. The meta dict is normalised
    (names.canon_meta): every spelling of a key and of its enum values (status, tier, kind, …) is read as the write
    form; the lines stay as written (a later _set_line rewrites the line it changes in the write form)."""
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        if end != -1:
            lines = text[4:end].splitlines()
            meta = {}
            for line in lines:
                key, sep, value = line.partition(":")
                if sep and key.strip() and not key.startswith(" "):
                    meta[key.strip()] = _unquote(value)
            rest = text[end + 4:]
            body = rest[1:] if rest.startswith("\n") else rest
            return lines, names.canon_meta(meta), body.lstrip("\n")
    return [], {}, text


def format_value(value):
    value = " ".join(str(value).split())  # always one line
    if value and (NEEDS_QUOTES.search(value) or (value[0] == value[-1] and value[0] in "\"'")):
        if '"' in value:  # YAML single quotes keep a double quote as it is (B3 audit: a Kontrol shown as it runs)
            return "'" + value.replace("'", "''") + "'"
        return '"' + value + '"'
    return value


def _set_line(lines, key, value):
    """Sets `key: value`. A known key (names.FM_KEYS) is written in the write form and replaces the line of any of its
    spellings, so a note written with other names converges; an unknown key is written as given."""
    if not FIELD_NAME.fullmatch(key):
        raise JobError(f"invalid field name: {key!r}")
    key = names.canon(K, key)
    spelled = set(names.spellings(K, key))
    new = f"{key}: {format_value(value)}"
    found = [i for i, line in enumerate(lines)
             if not line.startswith(" ") and line.partition(":")[0].strip() in spelled]
    if not found:
        lines.append(new)
        return
    exact = [i for i in found if lines[i].partition(":")[0].strip() == key]
    at = exact[0] if exact else found[0]
    lines[at] = new
    # the key's other spellings go (parse would read one of them instead); lines of the write-form key stay as before
    drop = {i for i in found if i != at and lines[i].partition(":")[0].strip() != key}
    if drop:
        lines[:] = [line for i, line in enumerate(lines) if i not in drop]


def render(lines, body):
    return "---\n" + "".join(line + "\n" for line in lines) + "---\n\n" + body.lstrip("\n")


def _is_heading(line, aliases):
    return line.startswith("## ") and line[3:].strip() in aliases


def section(body, heading):
    """The text of `## heading`, the heading in any spelling (names.heading_aliases)."""
    aliases = set(names.heading_aliases(heading))
    lines, inside = [], False
    for line in body.splitlines():
        if line.startswith("## "):
            if inside:
                break
            inside = line[3:].strip() in aliases
            continue
        if inside:
            lines.append(line)
    return "\n".join(lines).strip()


def set_section(body, heading, content, before=None):
    """Replaces the content of `## heading` (adds the section, before `## before` when given, if missing). Both
    headings are found in any spelling; the section is written with `heading` as given."""
    lines = body.splitlines()
    aliases = set(names.heading_aliases(heading))
    start = next((i for i, line in enumerate(lines) if _is_heading(line, aliases)), None)
    block = [f"## {heading}", ""] + (content.strip("\n").splitlines() if content.strip() else []) + [""]
    if start is None:
        before_aliases = set(names.heading_aliases(before)) if before else set()
        at = next((i for i, line in enumerate(lines) if before and _is_heading(line, before_aliases)), len(lines))
        if at == len(lines) and lines and lines[-1].strip():
            lines.append("")
        lines[at:at] = block
    else:
        end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
        lines[start:end] = block
    return "\n".join(lines).rstrip("\n") + "\n"


def _append_list_item(body, heading, item, before=None):
    current = section(body, heading)
    if item in current.splitlines():
        return body
    lines = body.splitlines()
    aliases = set(names.heading_aliases(heading))
    start = next((i for i, line in enumerate(lines) if _is_heading(line, aliases)), None)
    if start is None:
        return set_section(body, heading, item, before=before)
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    last = max((i for i in range(start + 1, end) if lines[i].strip()), default=start)
    lines.insert(last + 1, item)
    return "\n".join(lines).rstrip("\n") + "\n"


OPTION_LINE = re.compile(r"^- ([A-E])\) (.+)$")


def question_options(body):
    """[{kod, metin}] of a CEO question card's ## Seçenekler (`ofis.py sor`: "- A) …" lines; anything else is
    ignored). The dict keys are the page's /api/state fields (phase 3), not the `sor` file's."""
    out = []
    for line in section(body, H.OPTIONS).splitlines():
        m = OPTION_LINE.match(line.strip())
        if m and m.group(1) not in {o["kod"] for o in out}:
            out.append({"kod": m.group(1), "metin": m.group(2).strip()})
    return out


def dosya_listesi(value, not_bicimi=False):
    """The paths of a brief's `dosyalar`: from a list, or from its stored text (one path per line, taken as is: a path
    may itself start with "- "). `not_bicimi=True` reads the note's rendering instead (read_brief): a "- " / "* "
    bullet and surrounding backticks are dropped. Empty entries and repeats are left out. Raises JobError for a wrong
    type, a path with a control character or a backtick, a too long path or too many paths."""
    if value is None:
        return []
    if isinstance(value, str):
        items = []
        for line in value.splitlines():
            line = line.strip()
            if not_bicimi:
                if line.startswith(("- ", "* ")):
                    line = line[2:].strip()
                if len(line) >= 2 and line.startswith("`") and line.endswith("`"):
                    line = line[1:-1].strip()
            items.append(line)
    elif isinstance(value, (list, tuple)):
        if not all(isinstance(v, str) for v in value):
            raise JobError(f"{B.FILES} must be a list of text")
        items = [v.strip() for v in value]
    else:
        raise JobError(f"{B.FILES} must be a list of text")
    out = []
    for item in items:
        if not item or item in out:
            continue
        if DOSYA_YASAK.search(item):
            raise JobError(f"invalid path in {B.FILES} (no control characters or backticks): {item[:60]!r}")
        if len(item) > MAX_DOSYA_YOLU:
            raise JobError(f"a path in {B.FILES} is limited to {MAX_DOSYA_YOLU} characters")
        out.append(item)
    if len(out) > MAX_DOSYA:
        raise JobError(f"{B.FILES} is limited to {MAX_DOSYA} paths")
    return out


def dosyalar_metni(value, not_bicimi=False):
    """The stored form of `dosyalar`: one path per line ("" for none). Raises JobError (dosya_listesi)."""
    return "\n".join(dosya_listesi(value, not_bicimi=not_bicimi))


def brief_metni(key, value):
    """A brief field's text as the note, the prompt, a workflow step and the schedule note show it: `dosyalar` as a
    bullet list of `paths` (its text unchanged when it cannot be read as paths, e.g. a hand-edited note), the others
    stripped. The key in any spelling (names.BRIEF_KEYS). Never raises."""
    if names.canon(B, key) == B.FILES:
        try:
            return "\n".join(f"- `{p}`" for p in dosya_listesi(value))
        except JobError:
            pass
    return value.strip() if isinstance(value, str) else ""


def render_brief(brief):
    """The ## Görev content for a brief: one ### section per non-empty field, in ALL_BRIEF order. The brief's keys may
    be in any spelling (names.canon_brief)."""
    brief = names.canon_brief(brief or {})
    if not isinstance(brief.get(B.GOAL), str) or not brief[B.GOAL].strip():
        raise JobError(f"the brief needs a {H.GOAL}")
    unknown = set(brief) - {k for k, _ in ALL_BRIEF}
    if unknown:
        raise JobError(f"unknown brief fields: {', '.join(sorted(unknown))}")
    parts = []
    for key, heading in ALL_BRIEF:
        value = brief.get(key)
        if key == B.FILES and isinstance(value, (list, tuple)):
            value = dosyalar_metni(value)
        if isinstance(value, str) and value.strip():
            parts.append(f"### {heading}\n\n{brief_metni(key, value)}")
    return "\n\n".join(parts)


def read_brief(body):
    """{field: text} of the ### sections under ## Görev (missing ones are ""). A Görev without ### Hedef (older
    notes) is read as one Hedef. Headings in any spelling (names.HEADINGS); the keys are the write-form brief keys."""
    gorev = section(body, H.TASK)
    found, current = {}, None
    for line in gorev.splitlines():
        if line.startswith("### "):
            current = names.canon(H, line[4:].strip())
            found.setdefault(current, [])
            continue
        if current is not None:
            found[current].append(line)
    if H.GOAL not in found:
        return dict({k: "" for k, _ in BRIEF}, **{B.GOAL: gorev})
    out = {key: "\n".join(found.get(heading, [])).strip() for key, heading in BRIEF}
    for key, heading in OPTIONAL_BRIEF + EXTRA_BRIEF:
        if heading in found:
            text = "\n".join(found[heading]).strip()
            if key == B.FILES:
                try:
                    text = dosyalar_metni(text, not_bicimi=True)
                except JobError:  # a hand-edited note: keep its text rather than lose the section
                    pass
            if text:
                out[key] = text
    return out


def prompt(job):
    """The prompt for the project session: the brief with Turkish ## headings, empty sections omitted; just the
    Hedef text when it is the only section; the whole Görev text for a note without a brief."""
    brief = read_brief(job.body)
    goal_lines = {f"### {h}" for h in names.heading_aliases(H.GOAL)}
    if not goal_lines.intersection(section(job.body, H.TASK).splitlines()) or not any(
            value for key, value in brief.items() if key != B.GOAL):
        return brief[B.GOAL].strip()  # a Hedef alone needs no heading
    return "\n\n".join(f"## {heading}\n{brief_metni(key, brief[key]) if key == B.FILES else brief[key]}"
                       for key, heading in ALL_BRIEF if brief.get(key))


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read(512 * 1024)


def _write_atomic(path, text):
    folder, base = os.path.split(path)
    fd, tmp = tempfile.mkstemp(prefix=f".{base}.", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            durable.sync(f)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


# --- lock ---

_held = threading.local()


def lock_path():
    """durum/jobs.lock under the repo root ($OFIS_JOBS_LOCK when set); the state folder as names.state_dir finds it."""
    return os.environ.get(LOCK_ENV) or os.path.join(names.state_dir(ROOT), "jobs.lock")


def lock_held():
    """True while this thread holds the job lock."""
    return getattr(_held, "depth", 0) > 0


@contextlib.contextmanager
def locked(vault_ofis=None):
    """Serialises job-note writers (flock on lock_path()). Re-entrant within one thread; other threads and
    processes wait. vault_ofis is accepted for the callers' readability; there is one lock per office."""
    if lock_held():
        _held.depth += 1
        try:
            yield
        finally:
            _held.depth -= 1
        return
    path = lock_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a") as f:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        _held.depth = 1
        try:
            yield
        finally:
            _held.depth = 0
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)


# --- lookup ---

def _load_at(folder, path, name):
    lines, meta, body = parse(_read(path))
    return Job(name, folder, path, meta, body)


def find(vault_ofis, name, legacy=False):
    """The Job called `name` in the job folders (Devam-Edenler first; every spelling of each folder, the write form
    first), or None. Raises JobError for bad names. Job.folder is the logical folder (QUEUED, ACTIVE, DONE, LEGACY)."""
    name = check_name(name)
    if sum(os.path.lexists(os.path.join(d, name)) for f in FOLDERS for d in folder_dirs(vault_ofis, f)) > 1:
        raise JobError(f"{name} exists in more than one job folder; fix it by hand")
    folders = (ACTIVE, QUEUED, DONE) + ((LEGACY,) if legacy else ())
    for folder in folders:
        for folder_dir in folder_dirs(vault_ofis, folder):
            path = _safe_path(folder_dir, name)
            if path:
                try:
                    return _load_at(folder, path, name)
                except (OSError, UnicodeDecodeError):
                    continue
    return None


def load(vault_ofis, name, legacy=False):
    job = find(vault_ofis, name, legacy=legacy)
    if job is None:
        raise JobError(f"no such job: {check_name(name)}")
    return job


def list_jobs(vault_ofis, folders=FOLDERS, legacy=False):
    """Every readable job note in `folders` (plus the flat legacy folder when asked; every spelling of each folder),
    with no order."""
    out = []
    for folder in tuple(folders) + ((LEGACY,) if legacy else ()):
        for e in _entries(vault_ofis, folder):
            try:
                out.append(_load_at(folder, e.path, e.name))
            except (OSError, UnicodeDecodeError):
                continue
    return out


def _entries(vault_ofis, folder):
    """The plain note files directly in every directory of a logical folder."""
    out = []
    for folder_dir in folder_dirs(vault_ofis, folder):
        try:
            entries = list(os.scandir(folder_dir))
        except OSError:
            continue
        out += [e for e in entries if not e.name.startswith(".") and NOTE_NAME.fullmatch(e.name)
                and e.is_file(follow_symlinks=False)]
    return out


def find_by_session(vault_ofis, session):
    """The job whose `oturum` is `session` (Devam-Edenler first), or None."""
    if not isinstance(session, str) or not session:
        return None
    order = {ACTIVE: 0, QUEUED: 1, DONE: 2}
    matches = [j for j in list_jobs(vault_ofis) if j.meta.get(K.SESSION) == session]
    matches.sort(key=lambda j: order[j.folder])
    return matches[0] if matches else None


def has_message(job, message_id):
    return message_id in (job.meta.get(K.PROCESSED_MESSAGES) or "").split(",")


# --- writes ---

def _exists_anywhere(vault_ofis, name):
    return any(os.path.lexists(os.path.join(d, name)) for f in FOLDERS + (LEGACY,) for d in folder_dirs(vault_ofis, f))


def create(vault_ofis, project, title, task=None, fields=None, now=None, brief=None, cfg=None):
    """Writes a new `sirada` job in Siradakiler; never overwrites. Returns the Job. Its prose (the empty Result's
    placeholder) is in cfg's display language (bin/dil.py kod; None = the office's file).

    The ## Görev content is the brief (render_brief) when given, else the plain task text. Field and brief keys may be
    in any spelling; the note is written in the write form."""
    fields = names.canon_meta(dict(fields or {}), kind="job")  # keys and enum values (tier, …) in the write form
    if brief is not None:
        brief = names.canon_brief(brief)
        task = render_brief(brief)
        if isinstance(brief.get(B.CHECK), str) and brief[B.CHECK].strip():
            fields[K.CHECK] = brief[B.CHECK]
            fields[K.CHECK_DIGEST] = kontrol_digest(brief[B.CHECK])
    if not isinstance(task, str) or not task.strip():
        raise JobError("the job has no task")
    lines = [f"{K.TAGS}: [{names.TAGS.OFFICE}, {names.TAGS.JOB}, " + project + "]"]
    _set_line(lines, K.PROJECT, project)
    _set_line(lines, K.TITLE, title)
    _set_line(lines, K.STATUS, S.QUEUED)
    _set_line(lines, K.RUNNER, "claude")
    for key in FIELD_ORDER:
        if key in fields and fields[key] not in (None, ""):
            _set_line(lines, key, fields[key])
    for key, value in fields.items():
        if key not in FIELD_ORDER and value not in (None, ""):
            _set_line(lines, key, value)
    _set_line(lines, K.CREATED, f"{now:%Y-%m-%dT%H:%M:%S}")
    body = (f"# {project} — {' '.join(title.split())}\n\n"
            f"## {H.TASK}\n\n{task.strip()}\n\n"
            f"## {H.RESULT}\n\n{names.label('NOTHING_YET', dil.kod(cfg))}\n\n"
            f"## {H.RELATED_DECISIONS}\n\n"
            f"## {H.RELATED_PAGES}\n- [[{names.VAULT_FOLDER}/README]]\n")
    text = render(lines, body)
    folder_dir = folder_path(vault_ofis, QUEUED)
    with locked(vault_ofis):
        try:
            os.makedirs(folder_dir, exist_ok=True)
        except OSError as e:
            raise JobError(f"cannot create the job folder ({type(e).__name__})") from e
        base = f"{now:%Y-%m-%d-%H%M%S}-{project}"
        for suffix in [""] + [f"-{i}" for i in range(2, 100)]:
            name = f"{base}{suffix}.md"
            if _exists_anywhere(vault_ofis, name):
                continue
            path = os.path.join(folder_dir, name)
            try:
                with open(path, "x", encoding="utf-8") as f:
                    f.write(text)
            except FileExistsError:
                continue
            except OSError as e:
                raise JobError(f"cannot write the job note ({type(e).__name__})") from e
            return _load_at(QUEUED, path, name)
    raise JobError("no free file name for the job note")


def _move(vault_ofis, job):
    """Moves the note to the folder of its status (its write-form directory); never overwrites. Returns the Job at its
    new place. A note in another spelling of the right folder (names.dirs) moves to the write form's too."""
    target = folder_for(job.meta.get(K.STATUS))
    target_dir = folder_path(vault_ofis, target)
    if target == job.folder and _same_dir(os.path.dirname(job.path), target_dir):
        return job
    os.makedirs(target_dir, exist_ok=True)
    dst = os.path.join(target_dir, job.name)
    if os.path.lexists(dst):
        raise JobError(f"refusing to overwrite {target}/{job.name}")
    os.replace(job.path, dst)
    return job._replace(folder=target, path=dst)


def _same_dir(a, b):
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def settle(vault_ofis, name):
    """Moves a note whose status does not match its folder (e.g. after a crash mid-update), or that lies in another
    spelling of its folder."""
    with locked(vault_ofis):
        job = load(vault_ofis, name)
        if job.meta.get(K.STATUS) in STATUS_FOLDER:
            job = _move(vault_ofis, job)
        return job


def update(vault_ofis, name, status=None, fields=None, append_result=None, add_decision=None, add_message=None,
           expect=None):
    """Changes one note atomically and moves it when its status changes. Returns the updated Job.

    expect: statuses the note must have now, else StatusConflict (nothing is written).
    add_message: an inbox message id recorded in `islenen_mesajlar` in the same write as the change.
    A note that reaches a final status (Bitenler) for the first time gets `karne: bekliyor` in the same write: the
    server's scorecard (bin/karne.py) writes one row per job and then sets `karne: yazildi`, so every writer of a
    final status (post office, ofis.py bitir/iptal, a failed launch) is covered and a job is counted once."""
    if status is not None:
        folder_for(status)
        status = names.canon(S, status)
    if expect is not None:
        expect = tuple(names.canon(S, e) for e in expect)
    fields = names.canon_meta(dict(fields or {}), kind="job")  # keys and enum values in the write form
    with locked(vault_ofis):
        job = load(vault_ofis, name)
        if job.meta.get(K.STATUS) in STATUS_FOLDER:
            job = _move(vault_ofis, job)  # finish an earlier interrupted move first
        if expect is not None and job.meta.get(K.STATUS) not in expect:
            raise StatusConflict(f"{job.name} is '{job.meta.get(K.STATUS)}', expected one of {', '.join(expect)}")
        lines, _, body = parse(_read(job.path))
        if status is not None:
            _set_line(lines, K.STATUS, status)
            if status in FINAL_STATUSES and not job.meta.get(K.SCORECARD) and K.SCORECARD not in fields:
                _set_line(lines, K.SCORECARD, names.NOTE_STATUS.PENDING)
        for key, value in fields.items():
            _set_line(lines, key, "" if value is None else value)
        if add_message:
            done = [m for m in (job.meta.get(K.PROCESSED_MESSAGES) or "").split(",") if m]
            if add_message not in done:
                done.append(add_message)
            _set_line(lines, K.PROCESSED_MESSAGES, ",".join(done[-MAX_MESSAGES:]))
        if append_result:
            current = section(body, H.RESULT)
            text = append_result.strip()
            new = text if not current or current in OLD_PLACEHOLDERS else f"{current}\n\n{text}"
            body = set_section(body, H.RESULT, new, before=H.RELATED_DECISIONS)
        if add_decision:
            body = _append_list_item(body, H.RELATED_DECISIONS, f"- [[{stem(check_name(add_decision))}]]",
                                     before=H.RELATED_PAGES)
        _write_atomic(job.path, render(lines, body))
        _, meta, body = parse(_read(job.path))
        job = job._replace(meta=meta, body=body)
        return _move(vault_ofis, job)
