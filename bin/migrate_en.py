#!/usr/bin/env python3
"""One-time migration of a live office to the English names (phase 1 of the English infrastructure, section C of
~/.claude/plans/ofis-ingilizce-altyapi-asama-1.md and the "Migration additions" of its `office` addendum).

    python3 bin/migrate_en.py --dry-run                     # print the full plan, change nothing
    python3 bin/migrate_en.py [--vault <office folder>] [--repo <repo>] [--config <ofis.json>] [--backup-dir D]
                              [--allow-active] [--skip-sessions]

Run it only at go-live, with the server stopped and Obsidian closed. It always writes the English (stage 2) names,
whatever bin/names.py's WRITE is: every old -> new spelling comes from bin/names.py under names.write_mode("en").

Refuses (exit 2, nothing changed) while: the server lock (<state>/server.lock) or the job lock (<state>/jobs.lock) is
held; a job note is in the Active folder (unless --allow-active); a session queue, the inbox or the outbox holds a
message; the vault path is not an office folder (no Jobs folder); the config is missing or its privacy rules are
malformed; both ofis.json and office.json exist; the office folder would be renamed to a folder that exists; the backup
folder lies inside the vault or the repository.

Steps (each idempotent; a second run finds nothing to do and makes no backup):
 1. Config: ofis.json -> office.json with the English keys (names.canon_config; unknown keys and key order kept), the
    file mode kept, written atomically and never over an existing file, then ofis.json is removed. ceo_session
    "ofis-ceo" becomes "office-ceo".
 2. State: durum/ -> state/, its folders and files (names.STATE_DIRS; a folder whose target exists is merged file by
    file), model_selection/<p>__<tier>.json and memory/<specialty>.json renamed; contents: job records
    (names.canon_record), schedule definitions and drafts (names.canon_brief), workflow states, model selection,
    memory and reviewer stores (enum values only). checks/ (the trusted Kontrol texts and their digests) is never
    changed; neither is any Kontrol text or digest anywhere else.
 3. Vault, inside the office folder: frontmatter keys and enum values, tags, the parsed headings and the Karne enum
    cells of the server-written families; in every office note [[links]] to renamed notes (heading and alias kept) and
    "OFIS/<folder>/…" path text; then the folder and fixed-note renames (names.VAULT_DIRS, names.note_aliases), file
    by file, never over an existing file.
 4. The vault root's log.md and index.md: the same link and path-text rewrite ("OFIS/…" -> "Office/…").
 5. LAST: the office folder itself, <vault>/OFIS -> <vault>/Office, as one rename; then office.json's vault_folder.
 6. state/ad-degisimi.json = {date, backup} for the CEO handoff (kept when it exists).
Report: counts, conflicts (the source is kept, exit 1), values and config keys it did not know (left as they are),
possible bare-name collisions, the vault root CLAUDE.md lines that name the old folders (printed only: fix them by
hand), and the old `ofis-*` Claude sessions (listed only; nothing is stopped).

Backup first (not in a dry run): one tar.gz of the office folder, the vault root log.md and index.md, the state folder
and the config, in a folder outside the vault and the repository (default ~/office-backup-<timestamp>/), mode 0600.
Privacy: the vault is read only inside the office folder, plus log.md, index.md and CLAUDE.md at its root. Entries the
privacy rules name (bin/yasaklar.py: private folders, forbidden names, credential words) are never read, rewritten,
moved one by one or put into the backup; they are reported. Symlinks are never followed, moved or rewritten.
"""
import argparse
import contextlib
import fcntl
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import names  # noqa: E402
import yasaklar  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MARKER = "ad-degisimi.json"  # state/<MARKER>: the CEO handoff's one-time section (plan D)
BACKUP_PREFIX = "office-backup-"
MAX_LISTED = 50  # lines per report list
SERVER_LOCK, JOBS_LOCK = "server.lock", "jobs.lock"
WORKFLOW_STATE = "akis.json"  # bin/akis.py STATE_FILE (store-internal, phase 3)
MEMORY_TRACES = "izler.json"  # bin/hafiza.py IZLER (store-internal)
REVIEW_ROUNDS = "turlar"  # bin/denetci.py ROUNDS (store-internal)

# Which fixed notes live in which vault folder (VAULT_DIRS attr -> NOTE_PREFIXES attrs). Only the names belong to
# names.py; this says where each family is renamed, so a human note called "Ozet" elsewhere is never touched.
NOTE_FAMILIES = {
    "SCORECARD": ("RECORDS", "SCORECARD_SUMMARY", "MAPPING_CHANGES", "CORRECTIONS", "REVIEWERS"),
    "SERVER": ("ERRORS",),
    "RESEARCH": ("RESEARCH", "PROMPT_AUDIT", "CAPTURE"),
    "END_OF_DAY": ("END_OF_DAY",),
    "HEALTH": ("HEALTH",),
    "STUDIO": ("STUDIO",),
    "DEVELOPER": ("DEVELOPER",),
    "STAFF": ("MEMORY",),  # and the role notes Staff/<specialty>.md
}
# Server-written families (plan C step 5): frontmatter, tags, headings, Karne cells. Value = the status area's kind.
SERVER_FAMILIES = {"JOBS": "job", "DECISIONS": "card", "REPORTS": "note", "SCORECARD": "note", "SCHEDULES": "schedule",
                   "STAFF": "note", "PROJECTS": "note", "SUMMARIES": "note", "RESEARCH": "note", "END_OF_DAY": "note",
                   "HEALTH": "note", "STUDIO": "studio", "SERVER": "note", "ANNOUNCEMENTS": "note"}
JOB_SUBDIRS = ("QUEUED", "ACTIVE", "FINISHED")
# Karne table columns whose cells are enum values (the headers themselves stay: they move in phase 2).
KARNE_COLUMNS = {"Katman": "tier", "Sonuç": "status", "Deneme": "yesno", "Uzmanlık": "specialty", "Tür": "correction",
                 "Adım": "step", "Yükseltme": "yesno",
                 "Kontrol ilk turda": ("yesno", "check_result")}  # evet / hayır / yok (no Kontrol): areas tried in turn
_STATUS_KIND_AREA = {"job": "status", "card": "card_status", "note": "note_status", "schedule": "schedule_status",
                     "studio": "studio_status"}

FENCE = re.compile(r"^\s*(```|~~~)")
HEADING = re.compile(r"^(#{1,6} )(.*?)(\s*)$")
FM_LINE = re.compile(r"^([A-Za-z_][\w-]*)(\s*:[ \t]*)(.*?)([ \t]*)$")
FM_ITEM = re.compile(r"^(\s+-[ \t]+)(.*?)([ \t]*)$")
WIKILINK = re.compile(r"\[\[([^\]\[|#\n]+)(#[^\]|\n]*)?(\|[^\]\n]*)?\]\]")
TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
CELL_SPLIT = re.compile(r"(?<!\\)\|")


class Refused(Exception):
    """A precondition failed: nothing was changed."""


# ======================================================================================================================
# small helpers
# ======================================================================================================================

def _entry(area, attr):
    return area.entries()[attr]


def _forms(area, attr):
    """Every spelling of one name, the English one first."""
    return _entry(area, attr).spellings()


def _attr_of(area, value):
    """The attribute name of the entry a spelling belongs to, or None."""
    e = area.entry(value)
    if e is None:
        return None
    return next(a for a, x in area.entries().items() if x is e)


def _existing(base, area, attr):
    """The existing paths of a folder/file under base, in any spelling, English first."""
    return [os.path.join(base, s) for s in _forms(area, attr) if os.path.lexists(os.path.join(base, s))]


def _is_dir(path):
    return os.path.isdir(path) and not os.path.islink(path)


def _is_file(path):
    return os.path.isfile(path) and not os.path.islink(path)


def _area(key):
    return getattr(names, key.upper())


def _known(area_key, value):
    return isinstance(value, str) and _area(area_key).entry(value) is not None


def _write_atomic(path, text):
    """Replaces an existing file atomically, keeping its mode."""
    mode = os.stat(path).st_mode & 0o7777
    fd, tmp = tempfile.mkstemp(prefix=".migrate.", suffix=".tmp", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _write_new(path, text, mode):
    """Writes a new file atomically; FileExistsError when the path exists (never overwritten)."""
    fd, tmp = tempfile.mkstemp(prefix=".migrate.", suffix=".tmp", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, mode)
        os.link(tmp, path)  # fails if the target exists
    finally:
        with contextlib.suppress(OSError):
            os.unlink(tmp)


def _read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _expand(path):
    return os.path.realpath(os.path.expanduser(path))


def _inside(path, folder):
    path, folder = os.path.realpath(path), os.path.realpath(folder)
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


# ======================================================================================================================
# privacy
# ======================================================================================================================

class Privacy:
    """The privacy rules of the config (either spelling) + yasaklar's generic credential words."""

    def __init__(self, cfg):
        block = cfg.get(names.CONFIG.PRIVACY) if isinstance(cfg, dict) else None
        raw = {}
        if isinstance(block, dict):
            attrs = ("FORBIDDEN_PATHS", "PRIVATE_FOLDERS", "FORBIDDEN_WORDS")
            for field, attr in zip(yasaklar.ALANLAR, attrs):
                key = getattr(names.CONFIG.PRIVACY, attr)
                if key in block:
                    raw[field] = block[key]
            unknown = set(block) - {getattr(names.CONFIG.PRIVACY, a) for a in attrs}
            if unknown:
                raise Refused("the config's privacy block has unknown fields: " + ", ".join(sorted(map(str, unknown))))
        elif block is not None:
            raise Refused("the config's privacy block is not an object")
        try:
            rules = yasaklar.dogrula(raw)
        except yasaklar.Hatali as e:
            raise Refused(f"the config's privacy rules are malformed ({e})") from None
        words = rules["yasak_kelimeler"] + yasaklar.VARSAYILAN["yasak_kelimeler"]  # the generic ones always count
        rules["yasak_kelimeler"] = list(dict.fromkeys(words))
        self.rules = yasaklar.Kurallar(rules)

    def blocked(self, rel):
        """True when a path relative to the office folder (or a single name) must not be touched."""
        parts = [p for p in rel.replace(os.sep, "/").split("/") if p]
        r = self.rules
        for p in parts:
            folded = yasaklar.fold(p)
            if r.yasak_bilesen(p) or r.kelime.search(folded) or r.klasor_kelimesi.fullmatch(folded):
                return True
        return bool(r.klasor_yolu.search(yasaklar.fold("/" + "/".join(parts) + "/")))

    def session_hidden(self, agent):
        name, cwd = agent.get("name"), agent.get("cwd")
        if isinstance(cwd, str) and self.rules.yasak_yol(cwd):
            return True
        return isinstance(name, str) and bool(self.rules.yol_kelimesi.search(yasaklar.fold(name)))


# ======================================================================================================================
# vault names
# ======================================================================================================================

class VaultNames:
    """Old -> new names inside the office folder, all from bin/names.py (call under write_mode("en"))."""

    def __init__(self):
        self.job_sub_ids = {id(_entry(names.VAULT_DIRS, a)) for a in JOB_SUBDIRS}

    def top_attr(self, seg):
        attr = _attr_of(names.VAULT_DIRS, seg)
        return None if attr in JOB_SUBDIRS else attr

    def map_top(self, seg):
        return seg if self.top_attr(seg) is None else names.canon(names.VAULT_DIRS, seg)

    def map_job_sub(self, seg):
        e = names.VAULT_DIRS.entry(seg)
        return names.canon(names.VAULT_DIRS, seg) if e is not None and id(e) in self.job_sub_ids else seg

    @staticmethod
    def is_write_form(stem):
        """True when a fixed note's stem is already spelled the English way (a prefix, suffix or name of
        NOTE_PREFIXES, or a specialty's write form)."""
        for e in names.NOTE_PREFIXES.entries().values():
            w = e.new
            if (w.endswith("-") and stem.startswith(w)) or (w.startswith("-") and stem.endswith(w)) or stem == w:
                return True
        return names.SPECIALTY.entry(stem) is not None and names.canon(names.SPECIALTY, stem) == stem

    def map_note(self, top_attr, stem):
        """The new stem of a fixed note directly inside its family folder, else stem."""
        family = NOTE_FAMILIES.get(top_attr)
        if not family or self.is_write_form(stem):
            return stem
        cands = names.note_aliases(stem)
        if not cands:
            return stem
        cand = cands[0]  # the write form first (write mode "en")
        for attr in family:
            new = _entry(names.NOTE_PREFIXES, attr).new
            if (new.endswith("-") and cand.startswith(new)) or (new.startswith("-") and cand.endswith(new)) \
                    or cand == new:
                return cand
        if top_attr == "STAFF" and names.SPECIALTY.entry(cand) is not None:
            return cand
        return stem

    def map_rel(self, parts):
        """New segments of a path relative to the office folder (a note may be given with or without .md)."""
        out = list(parts)
        if not out:
            return out
        attr = self.top_attr(parts[0])
        out[0] = self.map_top(parts[0])
        if attr == "JOBS" and len(parts) > 1:
            out[1] = self.map_job_sub(parts[1])
        if len(parts) == 2 and attr in NOTE_FAMILIES:
            stem, ext = (parts[1][:-3], ".md") if parts[1].endswith(".md") else (parts[1], "")
            out[1] = self.map_note(attr, stem) + ext
        return out


# ======================================================================================================================
# text rewrites
# ======================================================================================================================

def _unquote(raw):
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "'\"":
        return raw[1:-1], raw[0]
    return raw, ""


def _list_items(raw):
    if raw.startswith("[") and raw.endswith("]"):
        inner = raw[1:-1].strip()
        return [] if not inner else [x.strip() for x in inner.split(",")]
    return None


class TextRewriter:
    def __init__(self, vn, root_old, root_new, bare_map, unknown):
        self.vn = vn
        self.root_new = root_new
        self.roots = tuple(dict.fromkeys((root_old, root_new)))
        self.bare_map = bare_map
        self.unknown = unknown  # list of "rel: key=value" lines
        alts = "|".join(re.escape(r) for r in self.roots)
        self.path_re = re.compile(r"(?<![\w.-])(" + alts + r")/([^\s\]\[|#)(\"'`<>,;]*)")
        # keys whose unknown values are worth reporting (others, such as yurutucu, hold free kinds too)
        self.reported_keys = {names.FM_KEYS.STATUS, names.FM_KEYS.TIER, names.FM_KEYS.KIND, names.FM_KEYS.SPECIALTY}

    # --- links and path text (every office note, log.md, index.md) ---
    def _map_path_tail(self, tail):
        trail = ""
        while tail and tail[-1] in ".:!?":
            trail = tail[-1] + trail
            tail = tail[:-1]
        segs = tail.split("/")
        body = [s for s in segs if s]
        mapped = self.vn.map_rel(body)
        it = iter(mapped)
        return "/".join(next(it) if s else s for s in segs) + trail

    def _link(self, m):
        target, head, alias = m.group(1), m.group(2) or "", m.group(3) or ""
        t = target.strip()
        new = t
        if "/" in t:
            segs = t.split("/")
            if segs[0] in self.roots:
                new = self.root_new + "/" + self._map_path_tail("/".join(segs[1:]))
            elif self.vn.top_attr(segs[0]) is not None:
                new = self._map_path_tail(t)
        else:
            stem, ext = (t[:-3], ".md") if t.endswith(".md") else (t, "")
            if stem in self.bare_map:
                new = self.bare_map[stem] + ext
        if head:  # an anchor to a renamed parsed heading follows it ([[x#Sonuç]] -> [[x#Result]])
            head = "#" + names.heading_aliases(head[1:])[0]
        if new == t and head == (m.group(2) or ""):
            return m.group(0)
        return f"[[{new}{head}{alias}]]"

    def _path(self, m):
        return self.root_new + "/" + self._map_path_tail(m.group(2))

    def links_and_paths(self, text):
        out = WIKILINK.sub(self._link, text)
        return self.path_re.sub(self._path, out)

    # --- frontmatter, headings, Karne cells (server-written families) ---
    def frontmatter(self, lines, kind, rel):
        meta_project = None
        for line in lines:
            m = FM_LINE.match(line)
            if m and names.canon(names.FM_KEYS, m.group(1)) == names.FM_KEYS.PROJECT:
                meta_project = _unquote(m.group(3))[0]
        office_old = _entry(names.OFFICE, "OFFICE_PROJECT").old
        out, current = [], None
        for line in lines:
            m = FM_LINE.match(line)
            if m and not line.startswith((" ", "\t")):
                key, sep, raw, trail = m.groups()
                new_key = names.canon(names.FM_KEYS, key)
                current = new_key
                out.append(new_key + sep + self._value(new_key, key, raw, kind, rel, meta_project, office_old) + trail)
                continue
            item = FM_ITEM.match(line)
            if item and current == names.FM_KEYS.TAGS:
                value, q = _unquote(item.group(2))
                new = self._tag(value, meta_project, office_old)
                out.append(item.group(1) + q + new + q + item.group(3))
                continue
            out.append(line)
        return out

    def _tag(self, value, project, office_old):
        if value == project and value not in office_old:
            return value  # the project's own tag (a project may be called "arge")
        return names.canon(names.TAGS, value)

    def _value(self, new_key, key, raw, kind, rel, project, office_old):
        items = _list_items(raw)
        if new_key == names.FM_KEYS.TAGS:
            if items is None:
                return raw
            return "[" + ", ".join(self._requote(x, lambda v: self._tag(v, project, office_old)) for x in items) + "]"
        if new_key == names.FM_KEYS.PROJECT:
            return self._requote(raw, lambda v: names.canon(names.OFFICE, v) if v in office_old else v)
        entry = names.FM_KEYS.entry(new_key)
        if entry is None or not entry.value_area:
            return raw
        area = entry.value_area
        if new_key == names.FM_KEYS.STATUS:
            area = _STATUS_KIND_AREA[kind]

        def one(v):
            new = names.canon_meta({new_key: v}, kind)[new_key]
            if new == v and v and new_key in self.reported_keys:
                areas = (area,) if isinstance(area, str) else area
                if not any(_known(a, v) for a in areas):
                    self.unknown.append(f"{rel}: {key}={v}")
            return new
        if items is not None:
            return "[" + ", ".join(self._requote(x, one) for x in items) + "]"
        return self._requote(raw, one)

    @staticmethod
    def _requote(raw, fn):
        value, q = _unquote(raw)
        new = fn(value)
        return raw if new == value else q + new + q

    def headings(self, text):
        out, fence = [], None
        for line in text.split("\n"):
            f = FENCE.match(line)
            if f:
                fence = None if fence == f.group(1) else (fence or f.group(1))
                out.append(line)
                continue
            m = HEADING.match(line) if fence is None else None
            if m:
                new = names.heading_aliases(m.group(2))[0]
                if new != m.group(2):
                    line = m.group(1) + new + m.group(3)
            out.append(line)
        return "\n".join(out)

    def karne_tables(self, text):
        lines = text.split("\n")
        i = 0
        while i < len(lines) - 1:
            if lines[i].lstrip().startswith("|") and TABLE_SEP.match(lines[i + 1]):
                header = [c.strip() for c in CELL_SPLIT.split(lines[i])]
                cols = {idx: KARNE_COLUMNS[h] for idx, h in enumerate(header) if h in KARNE_COLUMNS}
                j = i + 2
                while j < len(lines) and lines[j].lstrip().startswith("|"):
                    if cols:
                        cells = CELL_SPLIT.split(lines[j])
                        for idx, area in cols.items():
                            if idx < len(cells):
                                v = cells[idx].strip()
                                new = v
                                for a in ((area,) if isinstance(area, str) else area) if v else ():
                                    new = names.canon(a, new)
                                if new != v:
                                    cells[idx] = cells[idx].replace(v, new, 1)
                        lines[j] = "|".join(cells)
                    j += 1
                i = j
                continue
            i += 1
        return "\n".join(lines)

    def server_note(self, text, kind, rel, karne):
        if text.startswith("---\n"):
            end = text.find("\n---", 4)
            if end != -1:
                fm = self.frontmatter(text[4:end].split("\n"), kind, rel)
                text = "---\n" + "\n".join(fm) + text[end:]
        text = self.headings(text)
        if karne:
            text = self.karne_tables(text)
        return text


# ======================================================================================================================
# the run
# ======================================================================================================================

class Run:
    """One pass over everything. dry=True records what it would do and changes nothing."""

    def __init__(self, ctx, dry):
        self.ctx = ctx
        self.dry = dry
        self.lines = []
        self.changes = 0
        self.conflicts = []
        self.skipped = []
        self.unknown = []
        self.collisions = []

    # --- output ---
    def act(self, text):
        self.lines.append(("would " if self.dry else "") + text)
        self.changes += 1

    def conflict(self, text):
        self.conflicts.append(text)
        self.lines.append("CONFLICT: " + text)

    # --- filesystem primitives ---
    def rename(self, src, dst, label):
        if os.path.lexists(dst):
            self.conflict(f"{label}: target exists, not overwritten (source kept)")
            return False
        self.act(f"rename {label}")
        if not self.dry:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            os.rename(src, dst)
        return True

    def rewrite(self, path, old, new, label):
        if old == new:
            return
        self.act(f"rewrite {label}")
        if not self.dry:
            _write_atomic(path, new)

    # ------------------------------------------------------------------------------------------------------------------
    # 1. config
    # ------------------------------------------------------------------------------------------------------------------
    def config(self):
        c = self.ctx
        data = c.config_data
        new = names.canon_config(data)
        ceo_key = names.CONFIG.CEO_SESSION
        if new.get(ceo_key) in _entry(names.OFFICE, "CEO_SESSION").old:
            new[ceo_key] = names.CEO_SESSION
        elif ceo_key in new and new[ceo_key] != names.CEO_SESSION:
            c.notes.append(f"ceo_session is {new[ceo_key]!r} (not the default): left as it is")
        text = json.dumps(new, ensure_ascii=False, indent=2) + ("\n" if c.config_raw.endswith("\n") else "")
        src, dst = c.config_path, c.config_target
        if src != dst:
            self.act(f"write {os.path.basename(dst)} (English keys, mode {c.config_mode:o}) and remove "
                     f"{os.path.basename(src)}")
            if not self.dry:
                _write_new(dst, text, c.config_mode)
                os.unlink(src)
        elif new != data:
            self.rewrite(src, c.config_raw, text, f"{os.path.basename(src)} (English keys)")
        c.unknown_config = names.config_unknown(new)

    def config_vault_folder(self, new_office):
        c = self.ctx
        key = names.CONFIG.VAULT_FOLDER
        path = c.config_target
        if self.dry:
            data = names.canon_config(c.config_data)
        else:
            data = json.loads(_read_text(path))
        value = data.get(key)
        # the folder it names: the office folder now, or its old name next to it (an earlier run renamed it)
        here = {c.office_before, new_office} | {os.path.join(c.vault_root, o)
                                                for o in _entry(names.OFFICE, "VAULT_FOLDER").old}
        if not isinstance(value, str) or _expand(value) not in here:
            c.notes.append(f"{key} is {value!r}: not the migrated folder, left as it is")
            return
        new_value = os.path.join(os.path.dirname(value.rstrip("/")), os.path.basename(new_office))
        if new_value == value:
            return
        data[key] = new_value
        self.act(f"set {key} in {os.path.basename(path)} to {new_value}")
        if not self.dry:
            raw = _read_text(path)
            _write_atomic(path, json.dumps(data, ensure_ascii=False, indent=2) + ("\n" if raw.endswith("\n") else ""))

    # ------------------------------------------------------------------------------------------------------------------
    # 2. state
    # ------------------------------------------------------------------------------------------------------------------
    def state(self):
        c = self.ctx
        root_new, *root_old = _forms(names.STATE_DIRS, "ROOT")
        new_path = os.path.join(c.repo, root_new)
        sdir = None
        for old in root_old:
            old_path = os.path.join(c.repo, old)
            if _is_dir(old_path):
                if os.path.lexists(new_path):
                    self.conflict(f"{old}/ and {root_new}/ both exist: {old}/ left as it is")
                    sdir = new_path if _is_dir(new_path) else None
                elif self.rename(old_path, new_path, f"{old}/ -> {root_new}/"):
                    sdir = old_path if self.dry else new_path
        if sdir is None and _is_dir(new_path):
            sdir = new_path
        if sdir is None:
            c.notes.append("no state folder found: state steps skipped")
            return
        self._state_entries(sdir, root_new)
        self._state_files(sdir, root_new)
        self._state_contents(sdir, root_new)

    def _state_entries(self, sdir, shown):
        root_entry = _entry(names.STATE_DIRS, "ROOT")
        for name in sorted(os.listdir(sdir)):
            e = names.STATE_DIRS.entry(name)
            if e is None or e is root_entry:
                continue
            new = names.canon(names.STATE_DIRS, name)
            if new == name:
                continue
            src, dst = os.path.join(sdir, name), os.path.join(sdir, new)
            if os.path.islink(src):
                self.skipped.append(f"{shown}/{name} (symlink)")
                continue
            if _is_dir(src) and _is_dir(dst):
                self._merge(src, dst, f"{shown}/{name}", f"{shown}/{new}")
            else:
                self.rename(src, dst, f"{shown}/{name} -> {shown}/{new}")

    def _merge(self, src, dst, label_src, label_dst):
        """Moves src's entries into the existing dst, never over an existing one."""
        for name in sorted(os.listdir(src)):
            s, d = os.path.join(src, name), os.path.join(dst, name)
            if os.path.islink(s):
                self.skipped.append(f"{label_src}/{name} (symlink)")
            elif _is_dir(s) and _is_dir(d):
                self._merge(s, d, f"{label_src}/{name}", f"{label_dst}/{name}")
            else:
                self.rename(s, d, f"{label_src}/{name} -> {label_dst}/{name}")
        if not self.dry:
            with contextlib.suppress(OSError):
                os.rmdir(src)

    def _store_dirs(self, sdir, attr):
        return [p for p in _existing(sdir, names.STATE_DIRS, attr) if _is_dir(p)]

    def _state_files(self, sdir, shown):
        for folder in self._store_dirs(sdir, "MODEL_SELECTION"):
            for name in sorted(os.listdir(folder)):
                if not name.endswith(".json") or "__" not in name or name.startswith("."):
                    continue
                project, _, tier = name[:-5].partition("__")
                new = f"{project}__{names.canon(names.TIER, tier)}.json"
                if new != name and _is_file(os.path.join(folder, name)):
                    self.rename(os.path.join(folder, name), os.path.join(folder, new),
                                f"{shown}/{names.STATE_DIRS.MODEL_SELECTION}/{name} -> {new}")
        for folder in self._store_dirs(sdir, "MEMORY"):
            for name in sorted(os.listdir(folder)):
                if not name.endswith(".json") or name == MEMORY_TRACES or name.startswith("."):
                    continue
                new = names.canon(names.SPECIALTY, name[:-5]) + ".json"
                if new != name and _is_file(os.path.join(folder, name)):
                    self.rename(os.path.join(folder, name), os.path.join(folder, new),
                                f"{shown}/{names.STATE_DIRS.MEMORY}/{name} -> {new}")

    def _json_files(self, folder, recursive=False):
        out = []
        for base, dirs, files in os.walk(folder):
            dirs[:] = sorted(d for d in dirs if recursive and not d.startswith(".")
                             and not os.path.islink(os.path.join(base, d)))
            out += [os.path.join(base, f) for f in sorted(files)
                    if f.endswith(".json") and not f.startswith(".") and _is_file(os.path.join(base, f))]
        return out

    def _rewrite_json(self, path, fn, label):
        try:
            raw = _read_text(path)
            data = json.loads(raw)
        except (OSError, ValueError) as e:
            self.skipped.append(f"{label} (unreadable: {type(e).__name__})")
            return
        new = fn(data)
        if new == data:
            return
        self.rewrite(path, raw, json.dumps(new, ensure_ascii=False, indent=1) + ("\n" if raw.endswith("\n") else ""),
                     label)

    def _state_contents(self, sdir, shown):
        def rel(p):
            parts = os.path.relpath(p, sdir).split(os.sep)
            parts[0] = names.canon(names.STATE_DIRS, parts[0])
            return f"{shown}/" + "/".join(parts)
        for folder in self._store_dirs(sdir, "JOBS"):
            for p in self._json_files(folder):
                self._rewrite_json(p, names.canon_record, rel(p))
        for folder in self._store_dirs(sdir, "SCHEDULES"):
            for p in self._json_files(folder):
                self._rewrite_json(p, _schedule, rel(p))
        for folder in self._store_dirs(sdir, "DRAFTS"):
            for p in self._json_files(folder):
                self._rewrite_json(p, names.canon_brief, rel(p))
        for folder in self._store_dirs(sdir, "WORKFLOWS"):
            for p in self._json_files(folder, recursive=True):
                if os.path.basename(p) == WORKFLOW_STATE:
                    self._rewrite_json(p, _workflow_state, rel(p))
        for folder in self._store_dirs(sdir, "MODEL_SELECTION"):
            for p in self._json_files(folder):
                self._rewrite_json(p, lambda d: _enum_walk(d, {"katman": "tier"}), rel(p))
        for folder in self._store_dirs(sdir, "MEMORY"):
            for p in self._json_files(folder):
                self._rewrite_json(p, lambda d: _enum_walk(d, {"uzmanlik": "specialty"}), rel(p))
        for folder in self._store_dirs(sdir, "REVIEWERS"):
            rounds = os.path.join(folder, REVIEW_ROUNDS)
            if _is_dir(rounds):
                for p in self._json_files(rounds):
                    self._rewrite_json(p, lambda d: _enum_walk(d, {"risk": "risk"}), rel(p))

    # ------------------------------------------------------------------------------------------------------------------
    # 3. vault (inside the office folder)
    # ------------------------------------------------------------------------------------------------------------------
    def _walk_office(self):
        """(rel path, abs path) of every plain file the migration may touch; private, symlinked and dot entries are
        recorded and left alone (dot FILES are moved with their folder, never read)."""
        c = self.ctx
        office = c.office_before
        files = []
        self.folders = []  # rel paths of the folders walked (an empty one is renamed too)
        for base, dirs, names_ in os.walk(office):
            keep = []
            for d in sorted(dirs):
                p = os.path.join(base, d)
                rel = os.path.relpath(p, office)
                if os.path.islink(p):
                    self.skipped.append(f"{rel}/ (symlink)")
                elif c.privacy.blocked(rel):
                    self.skipped.append(f"{rel}/ (private: left in place, not read)")
                elif d.startswith("."):
                    self.skipped.append(f"{rel}/ (hidden folder)")
                else:
                    keep.append(d)
                    self.folders.append(rel)
            dirs[:] = keep
            for n in sorted(names_):
                p = os.path.join(base, n)
                rel = os.path.relpath(p, office)
                if os.path.islink(p):
                    self.skipped.append(f"{rel} (symlink)")
                elif c.privacy.blocked(rel):
                    self.skipped.append(f"{rel} (private: left in place, not read)")
                elif n.startswith(".migrate."):
                    continue
                elif os.path.isfile(p):
                    files.append((rel, p))
        return files

    def _bare_map(self, files, vn):
        """{old stem: new stem} for the fixed notes of the family folders, in any state of the migration."""
        stems = {}
        for rel, _ in files:
            parts = rel.split(os.sep)
            if parts[-1].endswith(".md"):
                stems.setdefault(parts[-1][:-3], []).append(rel)
        out = {}
        for rel, _ in files:
            parts = rel.split(os.sep)
            if len(parts) != 2 or not parts[1].endswith(".md"):
                continue
            attr = vn.top_attr(parts[0])
            if attr not in NOTE_FAMILIES:
                continue
            stem = parts[1][:-3]
            new = vn.map_note(attr, stem)
            pairs = [(stem, new)] if new != stem else \
                [(a, stem) for a in names.note_aliases(stem) if vn.map_note(attr, a) == stem]
            for old, target in pairs:
                elsewhere = [r for r in stems.get(old, []) if r != rel]
                if elsewhere:
                    self.collisions.append(f"[[{old}]] also names {elsewhere[0]}: links to it left as they are")
                    continue
                out[old] = target
            if new != stem:
                clash = stems.get(new, [])
                if clash:
                    self.collisions.append(f"{rel} -> {new}.md: the bare name {new} already names {clash[0]}")
        return out

    def vault(self):
        c = self.ctx
        vn = VaultNames()
        files = self._walk_office()
        bare = self._bare_map(files, vn)
        c.rewriter = TextRewriter(vn, c.root_old, c.root_new, bare, self.unknown)
        rw = c.rewriter
        # content first, at the current paths
        for rel, path in files:
            if not rel.endswith(".md"):
                continue
            parts = rel.split(os.sep)
            try:
                text = _read_text(path)
            except (OSError, UnicodeDecodeError) as e:
                self.skipped.append(f"{rel} (unreadable: {type(e).__name__})")
                continue
            new = text
            attr = vn.top_attr(parts[0]) if len(parts) > 1 else None
            if attr in SERVER_FAMILIES:
                new = rw.server_note(new, SERVER_FAMILIES[attr], rel, karne=(attr == "SCORECARD"))
            new = rw.links_and_paths(new)
            self.rewrite(path, text, new, rel)
        # then the moves, file by file, never over an existing file
        moved_dirs = {}
        sources = set()
        for rel, path in files:
            parts = rel.split(os.sep)
            new_parts = vn.map_rel(parts)
            if new_parts == parts:
                continue
            dst = os.path.join(c.office_before, *new_parts)
            new_rel = os.path.join(*new_parts)
            if os.path.lexists(dst):
                self.conflict(f"{rel} -> {new_rel}: target exists, not overwritten (source kept)")
                continue
            if parts[-1] != new_parts[-1]:
                self.act(f"rename note {rel} -> {new_rel}")
            else:
                key = (os.path.dirname(rel), os.path.dirname(new_rel))
                moved_dirs[key] = moved_dirs.get(key, 0) + 1
                self.changes += 1
            sources.add(os.path.dirname(path))
            if not self.dry:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                os.rename(path, dst)
        for (src, dst), n in sorted(moved_dirs.items()):
            self.lines.append(("would " if self.dry else "") + f"move {n} file(s) {src}/ -> {dst}/")
        # folders without files to move (an empty Active folder): the new one is created, the old one removed
        holding = {os.path.dirname(rel) for rel, _ in files}
        holding |= {os.path.dirname(h) for h in list(holding)}
        for rel in self.folders:
            parts = rel.split(os.sep)
            new_parts = vn.map_rel(parts)
            if new_parts == parts:
                continue
            new_rel = os.path.join(*new_parts)
            dst = os.path.join(c.office_before, new_rel)
            if not any(h == rel or h.startswith(rel + os.sep) for h in holding) and not os.path.lexists(dst):
                self.act(f"create folder {new_rel}/ (for the empty {rel}/)")
                if not self.dry:
                    os.makedirs(dst)
            sources.add(os.path.join(c.office_before, rel))
        if not self.dry:
            for d in sorted(sources, key=lambda p: -p.count(os.sep)):
                while _inside(d, c.office_before) and d != c.office_before:
                    try:
                        os.rmdir(d)
                    except OSError:
                        break
                    d = os.path.dirname(d)

    # ------------------------------------------------------------------------------------------------------------------
    # 4. vault root log.md / index.md, 5. the office folder itself
    # ------------------------------------------------------------------------------------------------------------------
    def vault_root(self):
        c = self.ctx
        for name in ("log.md", "index.md"):
            path = os.path.join(c.vault_root, name)
            if os.path.islink(path):
                self.skipped.append(f"{name} at the vault root (symlink)")
                continue
            if not os.path.isfile(path):
                continue
            try:
                text = _read_text(path)
            except (OSError, UnicodeDecodeError) as e:
                self.skipped.append(f"{name} at the vault root (unreadable: {type(e).__name__})")
                continue
            self.rewrite(path, text, c.rewriter.links_and_paths(text), f"{name} at the vault root")

    def office_folder(self):
        c = self.ctx
        if c.office_after == c.office_before:
            return c.office_before
        if self.rename(c.office_before, c.office_after,
                       f"office folder {c.root_old}/ -> {c.root_new}/ (one rename, last)"):
            return c.office_after
        return c.office_before

    def execute(self):
        self.config()
        self.state()
        self.vault()
        self.vault_root()
        office = self.office_folder()
        self.config_vault_folder(office)
        return self


def _schedule(d):
    if not isinstance(d, dict):
        return d
    out = names.canon_brief(d)
    if isinstance(out.get("brief"), dict):  # zamanla.py's nested brief (store-internal key)
        out["brief"] = names.canon_brief(out["brief"])
    for k in names.spellings(names.FM_KEYS, names.FM_KEYS.STATUS):
        if isinstance(out.get(k), str):
            out[k] = names.canon(names.SCHEDULE_STATUS, out[k])
    return out


def _enum_walk(obj, spec):
    """A copy of obj with the values under spec's keys (any depth) put through names.canon(area)."""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k in spec and isinstance(v, str):
                out[k] = names.canon(spec[k], v)
            else:
                out[k] = _enum_walk(v, spec)
        return out
    if isinstance(obj, list):
        return [_enum_walk(x, spec) for x in obj]
    return obj


def _workflow_state(d):
    if not isinstance(d, dict):
        return d
    out = dict(d)
    for key, area in (("sablon", "template"), ("durum", "status"), ("uzmanlik", "specialty")):
        if isinstance(out.get(key), str):
            out[key] = names.canon(area, out[key])
    if isinstance(out.get("brief"), dict):
        out["brief"] = names.canon_brief(out["brief"])
    if isinstance(out.get("paylar"), dict):
        out["paylar"] = {names.canon(names.STEP, k): v for k, v in out["paylar"].items()}
    if isinstance(out.get("adimlar"), list):
        out["adimlar"] = [_enum_walk(s, {"tur": "step", "katman": "tier", "yurutucu": "actor"})
                          if isinstance(s, dict) else s for s in out["adimlar"]]
    return out


# ======================================================================================================================
# preconditions, backup, report
# ======================================================================================================================

class Context:
    pass


def _lock_held(path, held):
    """True when another process holds an flock on path. A free lock is kept in `held` (released at the end), so no
    server or job writer can start during the run. A missing file is free and is not created."""
    if not _is_file(path):
        return False
    fd = os.open(path, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        return True
    held.append(fd)
    return False


def _pending_messages(sdir):
    """Files under the state folder that still hold a message (queues, inbox, outbox)."""
    out = []
    for folder in _existing(sdir, names.STATE_DIRS, "QUEUE"):
        if not _is_dir(folder):
            continue
        for n in sorted(os.listdir(folder)):
            p = os.path.join(folder, n)
            if n.endswith(".jsonl") and not n.endswith("-unconfirmed.jsonl") and _is_file(p):
                with open(p, encoding="utf-8", errors="replace") as f:
                    if any(line.strip() for line in f):
                        out.append(os.path.relpath(p, sdir))
    for attr in ("INBOX", "OUTBOX"):
        for folder in _existing(sdir, names.STATE_DIRS, attr):
            if _is_dir(folder):
                out += [os.path.relpath(os.path.join(folder, n), sdir) for n in sorted(os.listdir(folder))
                        if n.endswith(".json") and not n.startswith(".") and _is_file(os.path.join(folder, n))]
    for n in sorted(os.listdir(sdir)):
        p = os.path.join(sdir, n)
        if n.endswith("queue.jsonl") and _is_file(p):
            with open(p, encoding="utf-8", errors="replace") as f:
                if any(line.strip() for line in f):
                    out.append(n)
    return out


def _office_folder(path):
    return _is_dir(path) and any(_is_dir(p) for p in _existing(path, names.VAULT_DIRS, "JOBS"))


def _resolve_office(given):
    """The office folder: the given one, or its English sibling after an earlier run renamed it."""
    if _office_folder(given):
        return given
    name = os.path.basename(given)
    if name in _entry(names.OFFICE, "VAULT_FOLDER").old:
        sibling = os.path.join(os.path.dirname(given), names.VAULT_FOLDER)
        if _office_folder(sibling):
            return sibling
    return None


def prepare(args, held):
    """Checks every precondition (Refused when one fails). Free locks are kept in `held`: the caller releases them."""
    c = Context()
    c.notes = []
    c.held = held
    c.repo = _expand(args.repo)
    # config
    if args.config:
        c.config_path = _expand(args.config)
        cfg_dir = os.path.dirname(c.config_path)
    else:
        cfg_dir = c.repo
        try:
            c.config_path = names.config_path(c.repo)
        except names.NameConflict:
            c.config_path = None  # both spellings hold data: refused just below, with the file names
    new_name = names.CONFIG_FILE
    old_names = _entry(names.OFFICE, "CONFIG_FILE").old
    present = [n for n in (new_name,) + old_names if os.path.lexists(os.path.join(cfg_dir, n))]
    if len(present) > 1:
        raise Refused(f"both {' and '.join(present)} exist in {cfg_dir}: keep one of them, then run again")
    if not _is_file(c.config_path):
        raise Refused(f"no config file at {c.config_path}")
    c.config_target = os.path.join(cfg_dir, new_name) \
        if os.path.basename(c.config_path) in old_names + (new_name,) else c.config_path
    c.config_raw = _read_text(c.config_path)
    try:
        c.config_data = json.loads(c.config_raw)
    except ValueError as e:
        raise Refused(f"the config is not valid JSON ({e})") from None
    if not isinstance(c.config_data, dict):
        raise Refused("the config is not a JSON object")
    c.config_mode = os.stat(c.config_path).st_mode & 0o7777
    cfg = names.canon_config(c.config_data)
    c.privacy = Privacy(cfg)
    # vault
    given = args.vault or cfg.get(names.CONFIG.VAULT_FOLDER)
    if not isinstance(given, str) or not given.strip():
        raise Refused("no office folder: pass --vault or set vault_folder in the config")
    office = _resolve_office(_expand(given))
    if office is None:
        raise Refused(f"{_expand(given)} is not an office folder (it has no Jobs folder)")
    c.office_before = office
    c.vault_root = os.path.dirname(office)
    c.root_old = os.path.basename(office)
    c.root_new = names.VAULT_FOLDER if c.root_old in _entry(names.OFFICE, "VAULT_FOLDER").old else c.root_old
    c.office_after = os.path.join(c.vault_root, c.root_new)
    if c.office_after != c.office_before and os.path.lexists(c.office_after):
        raise Refused(f"{c.office_after} already exists: the office folder cannot be renamed to it")
    if _inside(c.repo, c.office_before) or _inside(c.office_before, c.repo):
        raise Refused("the office folder and the repository overlap")
    # locks, active jobs, messages
    sdirs = [p for p in _existing(c.repo, names.STATE_DIRS, "ROOT") if _is_dir(p)]
    for sdir in sdirs:
        for lock, what in ((SERVER_LOCK, "the office server is running"), (JOBS_LOCK, "a job writer is at work")):
            if _lock_held(os.path.join(sdir, lock), c.held):
                raise Refused(f"{what} ({os.path.basename(sdir)}/{lock} is held): stop it first")
    if not args.allow_active:
        active = []
        for jobs_dir in _existing(office, names.VAULT_DIRS, "JOBS"):
            for d in _existing(jobs_dir, names.VAULT_DIRS, "ACTIVE"):
                if _is_dir(d):
                    active += [n for n in sorted(os.listdir(d)) if n.endswith(".md") and not n.startswith(".")]
        if active:
            raise Refused(f"{len(active)} job(s) are active ({', '.join(active[:5])}): let them finish, or pass "
                          "--allow-active")
    for sdir in sdirs:
        pending = _pending_messages(sdir)
        if pending:
            raise Refused(f"messages are waiting ({', '.join(pending[:5])}): start the server to drain them, stop it, "
                          "then run again")
    # backup folder
    if args.backup_dir:
        c.backup_dir = _expand(args.backup_dir)
    else:
        c.backup_dir = _expand(f"~/{BACKUP_PREFIX}{datetime.now():%Y%m%d-%H%M%S}")
    for place, label in ((c.vault_root, "the vault"), (c.repo, "the repository")):
        if _inside(c.backup_dir, place):
            raise Refused(f"the backup folder {c.backup_dir} is inside {label}: choose another one")
    return c


def backup(c):
    """One tar.gz of the office folder, log.md / index.md at the vault root, the state folder(s) and the config."""
    os.makedirs(c.backup_dir, mode=0o700, exist_ok=True)
    path = os.path.join(c.backup_dir, f"{BACKUP_PREFIX}{datetime.now():%Y%m%d-%H%M%S}.tar.gz")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    prefix = f"vault/{c.root_old}"
    left_out = []

    def vault_filter(info):
        rel = info.name[len(prefix):].lstrip("/")
        if rel and c.privacy.blocked(rel):
            left_out.append(rel)
            return None
        return info
    with os.fdopen(fd, "wb") as raw, tarfile.open(fileobj=raw, mode="w:gz") as tar:
        tar.add(c.office_before, arcname=prefix, filter=vault_filter)
        for name in ("log.md", "index.md"):
            p = os.path.join(c.vault_root, name)
            if _is_file(p):
                tar.add(p, arcname=f"vault/{name}")
        for sdir in _existing(c.repo, names.STATE_DIRS, "ROOT"):
            if _is_dir(sdir):
                tar.add(sdir, arcname=f"repo/{os.path.basename(sdir)}")
        tar.add(c.config_path, arcname=f"repo/{os.path.basename(c.config_path)}")
    return path, left_out


def claude_md_lines(c):
    """Lines of the vault root CLAUDE.md that name the old office folder or its old folders (printed only)."""
    path = os.path.join(c.vault_root, "CLAUDE.md")
    if not _is_file(path):
        return []
    try:
        text = _read_text(path)
    except (OSError, UnicodeDecodeError):
        return ["(CLAUDE.md at the vault root could not be read)"]
    roots = tuple(dict.fromkeys((c.root_old,) + _entry(names.OFFICE, "VAULT_FOLDER").old))
    pat = re.compile(r"(?<![\w.-])(?:" + "|".join(re.escape(r) for r in roots) + r")/")
    out = []
    for n, line in enumerate(text.split("\n"), start=1):
        if pat.search(line):
            out.append(f"CLAUDE.md:{n}: {line.strip()[:200]}")
    return out


def claude_sessions():
    """`claude agents --json` (a list of dicts). Raises on any failure."""
    proc = subprocess.run(["claude", "agents", "--json"], capture_output=True, text=True, timeout=20, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"claude agents exited with {proc.returncode}")
    data = json.loads(proc.stdout)
    if not isinstance(data, list):
        raise RuntimeError("claude agents returned a non-list")
    return [a for a in data if isinstance(a, dict)]


def old_sessions(c, sessions):
    old = _entry(names.OFFICE, "SESSION_PREFIX").old
    try:
        agents = sessions()
    except Exception as e:  # noqa: BLE001 — listing is a courtesy; it never blocks the migration
        return [f"(could not list the Claude sessions: {type(e).__name__})"]
    out = []
    for a in agents:
        name = a.get("name")
        if isinstance(name, str) and name.startswith(old) and not c.privacy.session_hidden(a):
            out.append(name)
    return sorted(set(out))


def _section(out, title, items):
    if not items:
        return
    out.write(f"\n{title} ({len(items)}):\n")
    for line in items[:MAX_LISTED]:
        out.write(f"  {line}\n")
    if len(items) > MAX_LISTED:
        out.write(f"  … and {len(items) - MAX_LISTED} more\n")


def report(out, run, c, extra):
    for line in run.lines:
        out.write(line + "\n")
    if not run.changes and not run.conflicts:
        out.write("nothing to do\n")
    _section(out, "Conflicts (source kept)", run.conflicts)
    _section(out, "Left alone", run.skipped)
    _section(out, "Values it did not know (left as they are)", run.unknown)
    _section(out, "Config keys it did not know (kept)", getattr(c, "unknown_config", []))
    _section(out, "Possible bare-name collisions", run.collisions)
    _section(out, "Notes", c.notes)
    for title, items in extra:
        _section(out, title, items)


def main(argv, out=None, sessions=None):
    out = out or sys.stdout
    p = argparse.ArgumentParser(prog="migrate_en.py", description="Move a live office to the English names.")
    p.add_argument("--vault", help="the office folder of the vault (default: the config's vault folder)")
    p.add_argument("--repo", default=ROOT, help="the office repository (default: this one)")
    p.add_argument("--config", help="the config file (default: office.json or ofis.json in the repository)")
    p.add_argument("--dry-run", action="store_true", help="print the full plan and change nothing")
    p.add_argument("--backup-dir", help="where the backup goes (default: ~/office-backup-<timestamp>/)")
    p.add_argument("--allow-active", action="store_true", help="run even while a job is in the Active folder")
    p.add_argument("--skip-sessions", action="store_true", help="do not list the old Claude sessions")
    args = p.parse_args(argv[1:])
    held = []
    with names.write_mode("en"):
        try:
            c = prepare(args, held)
            return _run(args, c, out, sessions or claude_sessions)
        except Refused as e:
            out.write(f"REFUSED: {e}\n")
            return 2
        finally:
            for fd in held:
                with contextlib.suppress(OSError):
                    os.close(fd)


def _run(args, c, out, sessions):
    out.write("Obsidian must be closed while this runs: renames made outside it do not update its links.\n")
    plan = Run(c, dry=True).execute()
    extra = [("Vault root CLAUDE.md lines naming the old folders (fix them by hand)", claude_md_lines(c))]
    if not args.skip_sessions:
        extra.append(("Old Claude sessions (listed only; nothing is stopped)", old_sessions(c, sessions)))
    if args.dry_run or not plan.changes:
        report(out, plan, c, extra)
        return 1 if plan.conflicts else 0
    try:
        path, left_out = backup(c)
    except (OSError, tarfile.TarError) as e:
        out.write(f"REFUSED: the backup failed ({type(e).__name__}: {e}); nothing was changed\n")
        return 2
    out.write(f"backup: {path}\n")
    if left_out:
        extra.append(("Left out of the backup (private)", left_out))
    c.notes = []
    run = Run(c, dry=False).execute()
    sdir = names.state_dir(c.repo)
    marker = os.path.join(sdir, MARKER)
    if _is_dir(sdir):
        if os.path.lexists(marker):
            c.notes.append(f"{os.path.basename(sdir)}/{MARKER} exists: kept (it names the first backup)")
        else:
            _write_new(marker, json.dumps({"date": datetime.now().isoformat(timespec="seconds"), "backup": path},
                                          ensure_ascii=False, indent=1) + "\n", 0o600)
            c.notes.append(f"wrote {os.path.basename(sdir)}/{MARKER} for the CEO handoff (backup: {path})")
    report(out, run, c, extra)
    return 1 if run.conflicts else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
