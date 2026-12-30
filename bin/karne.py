"""The office scorecard (karne): one row per finished job, written by the server — deterministic, no model call.

    OFIS/Karne/Kayitlar-YYYY-MM.md   one markdown table per month (month of the job's bitis); a row per job
    OFIS/Karne/Ozet.md               GENERATED from every Kayitlar file after each new row; never edited by hand
    OFIS/Karne/Degisiklikler.md      tier-mapping changes; created with its header when missing; a row is appended by
                                     bin/model_secimi.py after the owner approved a pilot's mapping change (phase 8)

A job is due when its note has `karne: bekliyor` (jobs.update sets it in the same write that first gives the note a
final status, whoever wrote it: post office, kontrol worker, ofis.py bitir/iptal, a failed launch). process_pending()
first records the final harcanan_usd / cagri on the note (and, through on_final, on the server record), then writes
the row and then sets `karne: yazildi`. The key of a row is the job's file name: a job that already has a row in any
Kayitlar file gets that row REPLACED in place (`ofis.py devam` empties `karne`, so a job that went on after a stop
is written again at its next final status, with the number of devam rounds in the Devam column); a crash between
the steps therefore never writes a second row. Notes finished before the scorecard existed have no `karne` field and
are never counted. Costs are written with four decimals. A month file from before the Devam column gets the column
(0 for its rows) the next time it is written.
Phase 4: the last two columns name the workflow (`Akış`, the workflow id) and the step kind (`Adım`) of a workflow
step's job (empty for a plain job). A month file from before them gets the columns (empty for its rows) the next time
it is written; older rows are read with empty cells until then.
Only the server's post office thread writes here (under the job lock).
Self-test jobs (owner decision 2026-11-12, B3 audit): the last column `Deneme` is "evet" for a job the office ran to test itself
(the server record's `deneme`, never the note's). Such rows stay in the month files but counted() leaves them out of
quality(), Ozet.md (which lists them by name), the model selection (bin/model_secimi.py) and the group-report totals
(bin/rapor.py). A month file from before the column gets it (empty cells) the next time it is written; mark_trial()
sets the cell of one existing row (`ofis.py deneme-isaretle`, the one-time marking of the jobs before the flag).
Specialisation (plan "Sonraki iş (9)" step 2, bin/uzmanlik.py): the last column `Uzmanlık` is the job's
specialisation from the server record (never the note; "" for a job without one). A month file from before it gets the
column (empty cells) the next time it is written. quality() (`uzmanliklar`) and Ozet.md ("Uzmanlığa göre") also report
the numbers per specialisation; the project × tier × model tables and the model selection's key stay as they were.
The external coder (bin/dis_kodlayici.py, owner decisions 2026-11-27): a job an OpenCode model did (server record
`dis_kodlayici`, not handed to Claude) gets the worker cell "Dış kodlayıcı (<model>)", so the project × tier × model
tables put it next to the Claude jobs of the same tier (first-pass ratio, rework, verified jobs). It has no Claude
usage: Maliyet, Doğrulanmış maliyet and Token stay empty (never 0), Çağrı is its opencode steps, and the last column
`Dış token` holds its opencode tokens (Go is a real-money subscription: never summed with Claude tokens). A month file
from before the column gets it (empty cells) the next time it is written.
The concrete model version (2026-12-30): `Model` holds the office's alias ("opus"), which Claude Code points at a newer
model without telling anyone; the last column `Sürüm` holds the ids that answered in the job's own sessions
("claude-opus-5-6"; several joined with " + " in order of last use), read from the transcripts. Empty for the external
coder and for older rows, never guessed. Scorecard-Summary compares the versions of one tier; current_versions() gives the prompt
audit (bin/talimat_denetimi.py) the newest version behind each alias.
Phase 7: quality() gives the Ozet numbers as data for the page's Kalite view (GET /api/kalite); it shares _measure()
with summary_text(), so the page and Ozet.md never disagree. Read-only.
"""
import os
import sys
import re
from datetime import datetime

import budget
import dil
import jobs
import names
import sahip

K = names.FM_KEYS  # note keys (write form): job.meta comes through jobs.parse (names.canon_meta)
R = names.RECORD_KEYS  # server record keys (write form): records.load gives them canonical
_V, _N = names.VAULT_DIRS, names.NOTE_PREFIXES
FOLDER = _V.SCORECARD  # write form; readers scan every spelling (names.dirs: Karne, Scorecard)
SUMMARY = _N.SCORECARD_SUMMARY + ".md"
CHANGES = _N.MAPPING_CHANGES + ".md"
# a month file of any spelling (Kayitlar-YYYY-MM, Records-YYYY-MM); new month files get the write form
RECORDS = re.compile("(?:" + "|".join(re.escape(p) for p in names.spellings(_N, _N.RECORDS)) +
                     r")(\d{4})-(\d{2})\.md")
COLUMNS = (dil.N_("Tarih"), dil.N_("Proje"), dil.N_("İş"), dil.N_("Katman"), dil.N_("Model"), dil.N_("Effort"),
           dil.N_("Kontrol ilk turda"), dil.N_("Kontrol denemesi"), dil.N_("Yükseltme"), dil.N_("Çağrı"),
           dil.N_("Maliyet ($)"), dil.N_("Doğrulanmış maliyet ($)"), dil.N_("Süre (dk)"), dil.N_("Sonuç"),
           dil.N_("Devam"), dil.N_("Akış"), dil.N_("Adım"), dil.N_("Token"), dil.N_("Deneme"), dil.N_("Uzmanlık"),
           dil.N_("Dış token"), dil.N_("Sürüm"))
OLD_COLUMNS = COLUMNS[:-8]  # before the Devam column (phase 2 review)
# the headers other modules read a row by (bin/uyarilar.py); the headers are prose and move with phase 2
COL_PROJECT, COL_TIER, COL_MODEL, COL_CALLS, COL_COST = (COLUMNS[i] for i in (1, 3, 4, 9, 10))
# before Devam; before Akış/Adım (phase 4); before Token; before Deneme; before Uzmanlık; before Dış token; before Sürüm
OLD_LAYOUTS = (OLD_COLUMNS, COLUMNS[:-7], COLUMNS[:-5], COLUMNS[:-4], COLUMNS[:-3], COLUMNS[:-2], COLUMNS[:-1])
# the values an older row gets for the columns it lacks (Devam, Akış, Adım, Token, Deneme, Uzmanlık, Dış token, Sürüm:
# "" = not recorded, never 0)
DEFAULT_CELLS = ("0", "", "", "", "", "", "", "")
VERSION = re.compile(r"claude-[a-z0-9][a-z0-9.-]{0,60}")
VERSION_JOIN = " + "
DIS_UNVAN = "Dış kodlayıcı"  # bin/dis_kodlayici.py UNVAN (not imported: the karne stays free of the launcher)
TRIAL_INDEX = COLUMNS.index("Deneme")
# The enum cells of a row and their names area: _rows() reads every spelling of them (names.canon), so a month file
# written in either language counts the same. The headers stay Turkish (phase 2).
ENUM_COLUMNS = {"Katman": names.TIER, "Kontrol ilk turda": names.YESNO, "Yükseltme": names.YESNO,
                "Sonuç": names.STATUS, "Adım": names.STEP, "Deneme": names.YESNO, "Uzmanlık": names.SPECIALTY}
YES = names.YESNO.YES  # (functions read names.YESNO.YES at call time: the write mode may flip in tests)
UZMANLIK_COLUMNS = (dil.N_("Uzmanlık"), dil.N_("İş sayısı"), dil.N_("Bitti oranı"), dil.N_("Kontrol ilk turda geçme"),
                    dil.N_("Toplam API karşılığı ($)"), dil.N_("Yeniden iş oranı"),
                    dil.N_("Doğrulanmış iş başına API karşılığı ($)"), dil.N_("Toplam token"))
_U = names.SPECIALTY
UZMANLIK_TITLES = {_U.BACKEND: "Backend", _U.UI: "UI", _U.MOBILE: "Mobil", _U.DATABASE: "Veritabanı",
                   _U.DEVOPS: "DevOps", _U.TEST: "Tester", _U.ANALYSIS: "Analist", _U.DOCS: "Teknik yazar",
                   _U.SECURITY: "Güvenlik", _U.GENERAL: "Genel"}
UZMANLIK_SIRA = tuple(UZMANLIK_TITLES)


def uzmanlik_title(key):
    """The display title of a specialisation given in any spelling ("mobile" or "mobil" -> "Mobil"); an unknown one as
    it is."""
    entry = names.SPECIALTY.entry(key)
    return _TITLE_OF.get(entry, key) if entry is not None else key


_TITLE_OF = {names.SPECIALTY.entry(k): v for k, v in UZMANLIK_TITLES.items()}  # N -> title, for every spelling
TRIAL = names.YESNO.YES  # the Deneme cell of a self-test row
SUMMARY_COLUMNS = (dil.N_("Proje"), dil.N_("Katman"), dil.N_("Model"), dil.N_("İş sayısı"), dil.N_("Bitti oranı"),
                   dil.N_("Kontrol ilk turda geçme"), dil.N_("Ort. API karşılığı ($)"),
                   dil.N_("Ort. doğrulanmış API karşılığı ($)"), dil.N_("Toplam API karşılığı ($)"),
                   dil.N_("Yeniden iş oranı"), dil.N_("Doğrulanmış iş başına API karşılığı ($)"),
                   dil.N_("Ort. süre (dk)"), dil.N_("Toplam token"), dil.N_("Ort. token"),
                   dil.N_("Doğrulanmış iş başına token"))
VERSION_COLUMNS = (dil.N_("Katman"), dil.N_("Model"), dil.N_("Sürüm"), dil.N_("İş sayısı"), dil.N_("Bitti oranı"),
                   dil.N_("Kontrol ilk turda geçme"), dil.N_("Yeniden iş oranı"),
                   dil.N_("Doğrulanmış iş başına API karşılığı ($)"), dil.N_("Doğrulanmış iş başına token"))
DIS_COLUMNS = (dil.N_("Proje"), dil.N_("Katman"), dil.N_("Model"), dil.N_("İş sayısı"), dil.N_("Bitti oranı"),
               dil.N_("Kontrol ilk turda geçme"), dil.N_("Yeniden iş oranı"), dil.N_("Dış token"),
               dil.N_("Doğrulanmış iş başına dış token"))
# Phase 5: the correction log (ADR §7 "aynı düzeltme iki kez"), one file per project
CORRECTIONS = _N.CORRECTIONS + "{}.md"  # write form; readers take every spelling (Duzeltmeler-, Corrections-)
CORRECTION_KINDS = tuple(names.CORRECTION)
REWORK_KINDS = CORRECTION_KINDS[:4]  # an approval answer that was not plain is a correction, not rework


def _rework_kinds():
    """REWORK_KINDS in the current write form."""
    c = names.CORRECTION
    return (c.CHECK_FAILED, c.REVIEW_FIX, c.ESCALATION, c.RESUME)
CORRECTION_COLUMNS = (dil.N_("Tarih"), dil.N_("İş"), dil.N_("Tür"), dil.N_("Alıntı"), dil.N_("Kimlik"))
EXCERPT_MAX = 300
PROJECT = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
KEY = re.compile(r"[\w.-]{1,160}")


# Office vocabulary (the owner, 2026-11-11): the vault notes call a model by its office role. The column key stays "Model"
# (the code's name); the header shows "Çalışan" and the cell "Kıdemli (opus)". Files written before keep parsing: rows
# are read by their cell count, and a "Kıdemli (opus)" cell is read back as "opus" (model_of).
ROLES = {"haiku": "Stajyer", "sonnet": "Uzman", "opus": "Kıdemli", "fable": "Genel Müdür", "codex": "Dış denetçi"}
HEADER_SHOWN = {"Model": "Çalışan"}
WORKER_HEAD_EN = "Worker"  # "Çalışan" is "Running" elsewhere (a status): the column's English name is fixed here
WORKER_CELL = re.compile(r"^[^()|]+ \(([A-Za-z0-9][\w.:/-]{0,80})\)$")


def worker(model, api=False):
    """"opus" -> "Kıdemli (opus)" (a family contained in the id names the role); an OpenCode id ("provider/model": a
    Claude id never has a slash) -> "Dış kodlayıcı (<id>)"; an unknown id stays as it is. api: the job ran on the API
    credit (bin/api_kredisi.py) -> "Kıdemli · API kredisi (opus)" (model_of still reads the model back)."""
    model = str(model or "")
    if "/" in model and not WORKER_CELL.match(model):
        return f"{DIS_UNVAN} ({model})"
    low = model.lower()
    fam = next((f for f in ROLES if f in low), "")
    if not fam or WORKER_CELL.match(model):
        return model
    return f"{ROLES[fam]}{API_UNVAN if api else ''} ({model})"


API_UNVAN = " · API kredisi"


def worker_text(cell, cfg="tr"):
    """A worker cell (worker()) for a note in cfg's display language (bin/dil.py kod): unchanged in Turkish; in English
    the role, the external coder and the API credit mark translated ("Kıdemli (opus)" -> "Senior (opus)"). model_of
    reads either back."""
    text = str(cell or "")
    if dil.kod(cfg) != "en":
        return text
    text = text.replace(API_UNVAN, " · " + dil.t("API kredisi", cfg))
    for role in sorted(list(ROLES.values()) + [DIS_UNVAN], key=len, reverse=True):
        text = re.sub(rf"(^|/ ){re.escape(role)}(?= \(| ·)", lambda m: m.group(1) + dil.t(role, cfg), text)
    return text


def _record(record):
    """A server record with its keys and enum values in the write form (any spelling in), or None."""
    return names.canon_record(record) if isinstance(record, dict) else None


def api_job(record):
    """Did the job's Claude session run on the API credit to its end (not handed to the subscription)?"""
    record = _record(record)
    return record is not None and record.get(R.BILLING) == names.BILLING.API


def model_of(cell):
    """The model id of a worker cell ("Kıdemli (opus)" -> "opus"; an older plain "opus" as it is)."""
    m = WORKER_CELL.match(str(cell or "").strip())
    return m.group(1) if m else str(cell or "").strip()


def _table_head(columns, shown=True, cfg="tr"):
    """A table's header and rule; the column names in cfg's display language (the rows are read by position)."""
    en = dil.kod(cfg) == "en"
    names = [WORKER_HEAD_EN if en and shown and c in HEADER_SHOWN
             else dil.t(HEADER_SHOWN.get(c, c) if shown else c, cfg) for c in columns]
    return "| " + " | ".join(names) + " |\n|" + "---|" * len(names) + "\n"


def _cell(value):
    text = " ".join(str("" if value is None else value).split())
    return text.replace("|", "/")


def _int(value):
    try:
        return max(0, int(str(value).strip()))
    except (TypeError, ValueError):
        return 0


def _time(value):
    """A note time as a naive local datetime (an offset-bearing stamp is converted), or None."""
    try:
        t = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return t.astimezone().replace(tzinfo=None) if t.tzinfo else t


def first_round(meta):
    """evet / hayır / yok: did the server-run Kontrol pass on its first run? `meta` in any spelling (keys and the
    kontrol_sonuc value: names.canon_meta)."""
    meta = names.canon_meta(meta) if isinstance(meta, dict) else {}
    tries, outcome = _int(meta.get(K.CHECK_ATTEMPT)), meta.get(K.CHECK_RESULT)
    if tries == 0:
        return names.CHECK_RESULT.NONE  # "yok": the Kontrol never ran
    return names.YESNO.YES if tries == 1 and outcome == names.CHECK_RESULT.PASSED else names.YESNO.NO


# Phase 8 review: the fields a row takes from the server record when the record has them (the note only for a job
# from before); a project session can edit its own note, never the record.
TRUSTED_ROW_FIELDS = (K.TIER, K.MODEL, K.EFFORT, K.CHECK_ATTEMPT, K.CHECK_RESULT, K.ESCALATED_FROM)


def _trusted_fields():
    """TRUSTED_ROW_FIELDS in the current write form."""
    return (K.TIER, K.MODEL, K.EFFORT, K.CHECK_ATTEMPT, K.CHECK_RESULT, K.ESCALATED_FROM)


def _uzmanlik(record):
    """The specialisation of a row: the server record's only (a session can edit its note); any spelling in, the
    write form out."""
    record = _record(record)
    value = record.get(R.SPECIALTY) if record is not None else ""
    return value if isinstance(value, str) and re.fullmatch(r"[a-z]{2,20}", value) else ""


def trusted_meta(meta, record):
    """The note's meta with the record's value for every TRUSTED_ROW_FIELDS key the record has (both read in any
    spelling)."""
    meta = names.canon_meta(meta) if isinstance(meta, dict) else meta
    record = _record(record)
    if record is None:
        return meta
    return {**meta, **{k: record[k] for k in _trusted_fields() if k in record}}


def dis_model(record):
    """The external coder's model of a job it did (not handed to Claude), else ""."""
    record = _record(record)
    if record is None or record.get(R.EXTERNAL_STATE) in (names.EXTERNAL_STATE.FALLBACK, names.EXTERNAL_STATE.CLAUDE):
        return ""
    value = record.get(R.EXTERNAL_CODER)
    return value if isinstance(value, str) and names.CODER_MODEL.fullmatch(value) else ""


def _versions(usage):
    """The Sürüm cell of a Usage: its concrete Claude model ids, "" when none is known."""
    return VERSION_JOIN.join(v for v in ((usage.versions if usage else None) or ()) if VERSION.fullmatch(v))


def current_versions(vault):
    """{alias: the concrete model id behind it in the newest scorecard row that names one}. Only an id of the alias's
    own family counts (a job that went on with a backup model says nothing about its alias). Self-test rows count: they
    ran on the same model."""
    out = {}
    for r in sorted(_rows(vault), key=lambda r: r["Tarih"]):  # stable: a file's order is kept within a day
        found = [v for v in r["Sürüm"].split(VERSION_JOIN) if r["Model"] in ROLES and f"-{r['Model']}-" in v]
        if found:
            out[r["Model"]] = found[-1]
    return out


def row(job, usage, now, record=None):
    record = _record(record)
    meta = trusted_meta(job.meta, record)
    external = dis_model(record)
    if external:  # no Claude usage: never a dollar or token figure from the meter or the note
        usage = None
        steps = str(record.get(R.EXTERNAL_STEPS) or "")
        meta = {**meta, K.MODEL: external, K.EFFORT: "", K.SPENT_USD: "", K.SPENT_TOKENS: "",
                K.CALLS: str(_int(steps)) if steps.isdigit() else ""}
    finished, started = _time(meta.get(K.FINISHED)), _time(meta.get(K.STARTED))
    day = (finished or now).strftime("%Y-%m-%d")
    if usage is not None:
        cost, calls = f"{usage.cost:.4f}", str(usage.calls)
        tokens = str(int(usage.tokens or 0))
    else:
        known = budget.token_count(meta.get(K.SPENT_TOKENS))
        tokens = "" if known is None else str(known)
        cost = meta.get(K.SPENT_USD) or ""
        calls = meta.get(K.CALLS) or ""
        try:
            cost = f"{float(cost):.4f}" if cost else ""
        except ValueError:
            cost = ""
    passed = meta.get(K.STATUS) == names.STATUS.DONE and meta.get(K.CHECK_RESULT) == names.CHECK_RESULT.PASSED
    verified = cost if passed else ""
    minutes = ""
    if finished and started and finished >= started:
        minutes = str(round((finished - started).total_seconds() / 60))
    dis_tokens = str(record.get(R.EXTERNAL_TOKENS) or "") if external else ""
    values = (day, meta.get(K.PROJECT, ""), f"[[{jobs.stem(job.name)}]]", meta.get(K.TIER, ""),
              worker(meta.get(K.MODEL, ""), api=api_job(record) and not external),
              meta.get(K.EFFORT, ""), first_round(meta), _int(meta.get(K.CHECK_ATTEMPT)),
              names.YESNO.YES if meta.get(K.ESCALATED_FROM) else names.YESNO.NO, calls, cost,
              verified, minutes, meta.get(K.STATUS, ""), _int(meta.get(K.RESUME_COUNT)), meta.get(K.WORKFLOW, ""),
              meta.get(K.STEP_KIND, ""), tokens, names.YESNO.YES if is_trial(record) else "", _uzmanlik(record),
              str(_int(dis_tokens)) if dis_tokens.isdigit() else "", _versions(usage))
    return "| " + " | ".join(_cell(v) for v in values) + " |"


def _folder(vault):
    """The scorecard folder writes go to (the write form)."""
    return os.path.join(vault, names.VAULT_DIRS.SCORECARD)


def _folders(vault):
    """Every existing scorecard folder, the write form first (Karne, Scorecard); a folder reached twice counts once."""
    out, seen = [], set()
    for d in names.dirs(names.VAULT_DIRS.SCORECARD, "vault_dirs"):
        path = os.path.join(vault, d)
        try:
            st = os.stat(path)
        except OSError:
            continue
        if os.path.isdir(path) and (st.st_dev, st.st_ino) not in seen:
            seen.add((st.st_dev, st.st_ino))
            out.append(path)
    return out


def _plain_files(folder, match):
    """The plain files (no link) directly in `folder` whose name `match` accepts."""
    try:
        listed = os.listdir(folder)
    except OSError:
        return []
    return [os.path.join(folder, n) for n in listed if match(n)
            and os.path.isfile(os.path.join(folder, n)) and not os.path.islink(os.path.join(folder, n))]


def _record_files(vault):
    """Every month file in every spelling of the folder and of the name, by month (Kayitlar-2026-11 and
    Records-2026-11 next to each other), then by name."""
    paths = [p for folder in _folders(vault) for p in _plain_files(folder, RECORDS.fullmatch)]
    return sorted(paths, key=lambda p: (RECORDS.fullmatch(os.path.basename(p)).groups(), os.path.basename(p), p))


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def has_row(vault, job_name):
    link = f"| [[{jobs.stem(job_name)}]] |"
    return any(link in _read(path) for path in _record_files(vault))


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    jobs._write_atomic(path, text)


def _pad(cells):
    """An older row's cells completed with the defaults of the columns it lacks."""
    missing = len(COLUMNS) - len(cells)
    return cells + list(DEFAULT_CELLS[len(DEFAULT_CELLS) - missing:]) if 0 < missing <= len(DEFAULT_CELLS) else cells


def _upgrade(text):
    """A month file from an older layout (before Devam, before Akış/Adım): its header gets the new columns and its
    rows the default cells."""
    # every older layout, with the old "Model" header or the new "Çalışan" one; the current columns under "Model"
    # only get the new header
    # (an English office's file has its headers in English and keeps them so)
    heads = [(c, False, None) for c in (COLUMNS,) + OLD_LAYOUTS] + [(c, True, None) for c in OLD_LAYOUTS] + \
        [(c, True, {"language": "en"}) for c in OLD_LAYOUTS]
    for old, shown, cfg in heads:
        old_head = _table_head(old, shown, cfg=cfg) if cfg else _table_head(old, shown)
        if old_head not in text:
            continue
        text = text.replace(old_head, _table_head(COLUMNS, cfg=cfg) if cfg else _table_head(COLUMNS))
        lines = []
        for line in text.split("\n"):
            cells = line.strip().strip("|").split("|")
            if re.match(r"\| \d{4}-\d{2}-\d{2} \|", line) and len(cells) == len(old):
                line = "| " + " | ".join(c.strip() for c in _pad([c.strip() for c in cells])) + " |"
            lines.append(line)
        text = "\n".join(lines)
    return text


def write_row(vault, job, usage, now, record=None, cfg="tr"):
    """Writes the job's row: replaces its existing row in place (any month file), else appends it to its month's
    file (created with its header in cfg's display language). Returns "replaced" or "added". The worker cell is
    written in that language too (model_of reads either)."""
    line = row(job, usage, now, record)
    if dil.kod(cfg) == "en":
        cells = line[2:-2].split(" | ")
        cells[4] = worker_text(cells[4], cfg)
        line = "| " + " | ".join(cells) + " |"
    link = f"| [[{jobs.stem(job.name)}]] |"
    for path in _record_files(vault):
        text = _read(path)
        if link not in text:
            continue
        lines = _upgrade(text).split("\n")
        lines = [line if link in old and re.match(r"\| \d{4}-\d{2}-\d{2} \|", old) else old for old in lines]
        _write(path, "\n".join(lines))
        return "replaced"
    month = line[2:9]
    path = os.path.join(_folder(vault), f"{names.NOTE_PREFIXES.RECORDS}{month}.md")
    if os.path.isfile(path):
        text = _upgrade(_read(path))
        text = text if text.endswith("\n") else text + "\n"
    else:
        text = (f"---\ntags: [{_tags()}]\nay: {month}\n---\n\n# " + dil.t("Karne kayıtları — {ay}", cfg, ay=month) +
                "\n\n" + dil.t("Bu dosyayı Ofis sunucusu yazar: her biten iş bir satır. Elle düzenleme; özet için "
                               "[[{ozet}]] notuna bak.", cfg, ozet=names.NOTE_PREFIXES.SCORECARD_SUMMARY) + "\n\n" +
                _table_head(COLUMNS, cfg=cfg))
    _write(path, text + line + "\n")
    return "added"


def _tags():
    """The tags of a scorecard note (write form)."""
    return f"{names.TAGS.OFFICE}, {names.TAGS.SCORECARD}"


def is_trial(record):
    """A self-test job: only the server record says so (`deneme: evet`), never the note — a record without the key (or
    no record) is a real job, so a session cannot hide its own failure by writing `deneme: evet` into its note."""
    record = _record(record)
    return record is not None and record.get(R.SELFTEST) == names.YESNO.YES


def mark_trial(vault, job_name):
    """Sets the Deneme cell of the job's existing row to evet (its file upgraded to the current layout first).
    Returns "isaretlendi", "zaten" (already evet) or "satir-yok" (the job has no row). Call it under the job lock."""
    link = f"| [[{jobs.stem(job_name)}]] |"
    for path in _record_files(vault):
        text = _read(path)
        if link not in text:
            continue
        lines = _upgrade(text).split("\n")
        for i, line in enumerate(lines):
            if link not in line or not re.match(r"\| \d{4}-\d{2}-\d{2} \|", line):
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) != len(COLUMNS):
                continue
            if names.canon(names.YESNO, cells[TRIAL_INDEX]) == names.YESNO.YES:
                return "zaten"
            cells[TRIAL_INDEX] = names.YESNO.YES
            lines[i] = "| " + " | ".join(cells) + " |"
            _write(path, "\n".join(lines))
            return "isaretlendi"
    return "satir-yok"


def is_external_row(row):
    """A row of the external coder (an OpenCode model id, "provider/model")."""
    return "/" in str(row.get("Model") or "")


def counted(rows):
    """The rows that count in the numbers: every row but the self-test ones (Deneme = evet)."""
    return [r for r in rows if r.get("Deneme") != names.YESNO.YES]


def trials(rows):
    """The job stems of the self-test rows, in row order."""
    out = []
    for r in rows:
        link = re.fullmatch(r"\[\[(.+)\]\]", r.get("İş", ""))
        if r.get("Deneme") == names.YESNO.YES and link:
            out.append(link.group(1))
    return out


def _rows(vault):
    out = []
    for path in _record_files(vault):
        for line in _read(path).splitlines():
            if not line.startswith("| ") or not re.match(r"\| \d{4}-\d{2}-\d{2} \|", line):
                continue
            cells = _pad([c.strip() for c in line.strip().strip("|").split("|")])
            if len(cells) == len(COLUMNS):
                row = dict(zip(COLUMNS, cells))
                row["Model"] = model_of(row["Model"])  # "Kıdemli (opus)" or an older "opus"
                for column, area in ENUM_COLUMNS.items():  # every spelling of an enum cell -> its write form
                    row[column] = names.canon(area, row[column])
                # the first-round cell's third value: "yok" (the Kontrol never ran) is names.CHECK_RESULT.NONE
                row["Kontrol ilk turda"] = names.canon(names.CHECK_RESULT, row["Kontrol ilk turda"])
                out.append(row)
    return out


def _money(values):
    numbers = []
    for v in values:
        try:
            numbers.append(float(v))
        except ValueError:
            continue
    return numbers


def _rate(hits, total, cfg="tr"):
    if not total:
        return "—"
    pct = round(100 * hits / total)
    return (f"{pct}% ({hits}/{total})" if dil.kod(cfg) == "en" else f"%{pct} ({hits}/{total})")


def _four(value):
    return "—" if value is None else f"{value:.4f}"


def excerpt(text, limit=EXCERPT_MAX):
    """Project / review / owner text as one safe table cell: whitespace (newlines too) collapsed, cut to `limit`
    characters, `|` escaped, no HTML and no wikilinks; quoted with “ ” (it is data)."""
    text = " ".join(str(text or "").split())
    if len(text) > limit:
        text = text[:limit - 1].rstrip() + "…"
    text = text.replace("\\", "/").replace("|", "\\|").replace("<", "‹").replace(">", "›")
    text = text.replace("[", "［").replace("]", "］").replace("`", "'")  # never a wikilink, however nested
    return f"“{text}”" if text else ""


def _corrections_path(vault, project):
    """The write-form path of a project's correction log."""
    if not isinstance(project, str) or not PROJECT.fullmatch(project):
        raise ValueError(f"invalid project name: {project!r}")
    return os.path.join(_folder(vault), f"{names.NOTE_PREFIXES.CORRECTIONS}{project}.md")


def _correction_prefixes():
    return names.spellings(names.NOTE_PREFIXES, names.NOTE_PREFIXES.CORRECTIONS)


def correction_paths(vault, project):
    """Every existing correction log of a project: each spelling of the folder (Karne, Scorecard) with each spelling
    of the name (Duzeltmeler-<p>, Corrections-<p>), the write form first. Links and non-files are skipped."""
    _corrections_path(vault, project)  # validates the name
    out = []
    for folder in _folders(vault):
        for prefix in _correction_prefixes():
            path = os.path.join(folder, f"{prefix}{project}.md")
            if os.path.isfile(path) and not os.path.islink(path) and path not in out:
                out.append(path)
    return out


def correction_projects(vault):
    """The projects that have a correction log in any spelling, sorted."""
    found = set()
    for folder in _folders(vault):
        try:
            listed = os.listdir(folder)
        except OSError:
            continue
        for n in listed:
            prefix = next((p for p in _correction_prefixes() if n.startswith(p) and n.endswith(".md")), None)
            if prefix is not None and PROJECT.fullmatch(n[len(prefix):-3]):
                found.add(n[len(prefix):-3])
    return sorted(found)


def record_correction(vault, project, job_name, kind, text, key, now, cfg="tr"):
    """Appends one correction event to OFIS/Karne/Duzeltmeler-<project>.md (created with its header): date, job
    link, kind, a short quoted excerpt and the event key. A key already in the file is not written again (a retry
    after a crash). Returns True when a row was added. Under the job lock (writers: the server's threads and
    `ofis.py devam` / `cevapla`)."""
    kind = names.canon(names.CORRECTION, kind)
    if names.CORRECTION.entry(kind) is None:
        raise ValueError(f"unknown correction kind: {kind!r}")
    if not isinstance(key, str) or not KEY.fullmatch(key):
        raise ValueError(f"invalid correction key: {key!r}")
    path = _corrections_path(vault, project)
    stem = jobs.stem(jobs.check_name(job_name))
    with jobs.locked(vault):
        if os.path.islink(path) or (os.path.lexists(path) and not os.path.isfile(path)):
            raise ValueError(f"{path} is not a plain file")
        # a retry after a crash: the key may sit in the log of another spelling (written before a switch)
        if any(f"| {key} |" in _read(other) for other in correction_paths(vault, project) if other != path):
            return False
        if os.path.isfile(path):
            current = _read(path)
            if f"| {key} |" in current:
                return False
            current = current if current.endswith("\n") else current + "\n"
        else:
            current = (f"---\ntags: [{_tags()}]\n{K.PROJECT}: {project}\n---\n\n# "
                       + dil.t("Düzeltmeler — {proje}", cfg, proje=project) + "\n\n"
                       + dil.t("Bu dosyayı Ofis sunucusu yazar: bir işte gereken her düzeltme bir satır (kontrol "
                               "geçmedi, inceleme düzeltme istedi, iş bir üst katmana taşındı, iş devam ettirildi, onay "
                               "kartına düz onay dışında bir cevap verildi). Alıntılar veri olarak okunur. Elle "
                               "düzenleme; aynı düzeltme iki kez geçiyorsa CEO projenin CLAUDE.md'si için bir satır "
                               "önerir, onay {sahip_de}.", cfg, sahip_de=sahip.de() if dil.kod(cfg) != "en"
                               else sahip.dilde("in", cfg)) + "\n\n"
                       + _table_head(CORRECTION_COLUMNS, cfg=cfg))
        values = (f"{now:%Y-%m-%d %H:%M}", f"[[{stem}]]", kind, excerpt(text), key)
        _write(path, current + "| " + " | ".join(values) + " |\n")
    return True


def _split_row(line):
    """The cells of a table row; an escaped pipe (\\|) stays inside its cell."""
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]


def corrections(vault, project=None):
    """The correction events, oldest first: [{tarih, is (stem), tur, alinti, kimlik, proje}] of one project (or of
    every project)."""
    projects = correction_projects(vault) if project is None else [project]
    out = []
    for name in projects:
        events = []
        for path in correction_paths(vault, name):  # both spellings of a log are one log (merged by date)
            for line in _read(path).splitlines():
                if not re.match(r"\| \d{4}-\d{2}-\d{2}", line):
                    continue
                cells = _split_row(line)
                if len(cells) != len(CORRECTION_COLUMNS):
                    continue
                link = re.fullmatch(r"\[\[(.+)\]\]", cells[1])
                kind = names.canon(names.CORRECTION, cells[2])  # the Tür cell in any spelling
                if not link or names.CORRECTION.entry(kind) is None:
                    continue
                events.append({"tarih": cells[0], "is": link.group(1), "tur": kind, "alinti": cells[3],
                               "kimlik": cells[4], "proje": name})
        out += sorted(events, key=lambda e: e["tarih"])  # stable: one file's order is kept within a minute
    return out


def _rework(row, events):
    """Rework of one scorecard row: the job's correction events (kontrol failures, review DÜZELT rounds,
    escalations, devam rounds), or — for a job from before the log — what its row shows."""
    link = re.fullmatch(r"\[\[(.+)\]\]", row["İş"])
    logged = events.get(link.group(1), 0) if link else 0
    shown = (1 if row["Kontrol ilk turda"] == names.YESNO.NO else 0) + (1 if row["Yükseltme"] == names.YESNO.YES else 0) + \
        _int(row["Devam"])
    return max(logged, shown)


def _rework_events(vault):
    """{job stem: number of rework corrections} from every project's correction log."""
    events = {}
    for e in corrections(vault):
        if e["tur"] in _rework_kinds():
            events[e["is"]] = events.get(e["is"], 0) + 1
    return events


def _measure(items, events):
    """The numbers of a set of scorecard rows as data: Ozet.md (summary_text) and the page's Kalite panel (quality)
    share them. Averages are None when nothing is known — a missing value is never 0."""
    yes, done = names.YESNO.YES, names.STATUS.DONE
    first = [r["Kontrol ilk turda"] for r in items if r["Kontrol ilk turda"] in (yes, names.YESNO.NO)]
    costs = _money(r["Maliyet ($)"] for r in items)
    verified = _money(r["Doğrulanmış maliyet ($)"] for r in items)
    minutes = [_int(r["Süre (dk)"]) for r in items if r["Süre (dk)"].strip().isascii() and r["Süre (dk)"].strip().isdigit()]
    counted = [r for r in items if r.get("Token", "").strip().isascii() and r.get("Token", "").strip().isdigit()]
    tokens = [int(r["Token"]) for r in counted]
    verified_counted = len(_money(r["Doğrulanmış maliyet ($)"] for r in counted))
    # the external coder's own tokens (Dış token): kept apart from Claude's; verified = bitti after a passed Kontrol
    # (a bitti row with a Kontrol attempt passed it), so a row without dollars still counts as verified
    dis = [r for r in items if r.get("Dış token", "").strip().isascii() and r.get("Dış token", "").strip().isdigit()]
    dis_tokens = [int(r["Dış token"]) for r in dis]
    dis_verified = sum(1 for r in dis if r["Sonuç"] == done and _int(r.get("Kontrol denemesi")) > 0)
    out = {"is_sayisi": len(items), "bitti": sum(1 for r in items if r["Sonuç"] == done),
            "ilk_tur_gecen": first.count(yes), "ilk_tur_olculen": len(first),
            "yeniden_is": sum(1 for r in items if _rework(r, events) > 0), "dogrulanan": len(verified),
            "toplam_usd": sum(costs), "ort_usd": sum(costs) / len(costs) if costs else None,
            "ort_dogrulanmis_usd": sum(verified) / len(verified) if verified else None,
            "dogrulanmis_is_basina_usd": sum(costs) / len(verified) if verified else None,
            "ort_sure_dk": round(sum(minutes) / len(minutes)) if minutes else None,
            # rows from before the Token column have none: the sum of the known ones, None when none is known (never
            # 0); token_bilinmeyen = the rows without a count. The token twins of the dollar metrics: the average over
            # the known counts, and verified tokens per job = all known tokens / the jobs bitti with a passed Kontrol
            # among the rows that have a count (the owner, 2026-11-12: a row without a count must not pull it down)
            "toplam_token": sum(tokens) if tokens else None, "token_bilinen": len(tokens),
            "token_bilinmeyen": len(items) - len(tokens),
            "ort_token": round(sum(tokens) / len(tokens)) if tokens else None,
            "dogrulanmis_is_basina_token": round(sum(tokens) / verified_counted) if tokens and verified_counted else None}
    if dis:  # only where the external coder worked: the Claude-only numbers keep their shape
        out.update({"dis_is": len(dis), "dis_dogrulanan": dis_verified,
                    "dis_toplam_token": sum(dis_tokens) if dis_tokens else None,
                    "dis_dogrulanmis_is_basina_token": round(sum(dis_tokens) / dis_verified)
                    if dis_tokens and dis_verified else None})
    return out


def _rounded(measure):
    """Amounts for the page rounded to 6 places (the rows carry 4 decimals: this only drops float noise, a small
    amount such as 0.0111 keeps its digits)."""
    return {k: round(v, 6) if isinstance(v, float) else v for k, v in measure.items()}


def _grouped(rows, key):
    groups = {}
    for r in rows:
        groups.setdefault(key(r), []).append(r)
    return sorted(groups.items())


def _by_uzmanlik(rows):
    """[(uzmanlik, rows)] in the display order (known ones first, then others, rows without one — "" — last)."""
    groups = {}
    for r in rows:
        groups.setdefault(r.get("Uzmanlık", ""), []).append(r)
    order = {u: i for i, u in enumerate(UZMANLIK_SIRA)}
    return sorted(groups.items(), key=lambda x: (x[0] == "", order.get(x[0], 99), x[0]))


def quality(vault):
    """The page's Kalite panel (GET /api/kalite): the Ozet numbers per project × tier × model (`satirlar`), per model
    (`modeller`) and over every row (`toplam`, None without rows), computed from the Kayitlar rows and the correction
    logs — the same source and code as Ozet.md, never parsed back from it. Self-test rows (Deneme = evet) are left
    out; deneme_sayisi / deneme_isler name them."""
    every, events = _rows(vault), _rework_events(vault)
    rows = counted(every)
    claude = [r for r in rows if not is_external_row(r)]  # Claude-wide totals never include the external coder
    lines = [{"proje": p, "katman": t, "model": m, **_rounded(_measure(items, events))}
             for (p, t, m), items in _grouped(rows, lambda r: (r["Proje"], r["Katman"], r["Model"]))]
    models = [{"model": m, **_rounded(_measure(items, events))} for m, items in _grouped(rows, lambda r: r["Model"])]
    roles = [{"uzmanlik": u, **_rounded(_measure(items, events))} for u, items in _by_uzmanlik(claude)]
    return {"satirlar": lines, "modeller": models, "uzmanliklar": roles,
            "toplam": _rounded(_measure(claude, events)) if claude else None,
            "is_sayisi": len(rows), "deneme_sayisi": len(every) - len(rows), "deneme_isler": trials(every)}


def summary_text(vault, cfg="tr"):
    """The Scorecard-Summary note, in cfg's display language (bin/dil.py kod; a Turkish note is unchanged)."""
    every = _rows(vault)
    rows = counted(every)
    events = _rework_events(vault)
    left_out = trials(every)
    groups = {}
    for r in rows:
        groups.setdefault((r["Proje"], r["Katman"], r["Model"]), []).append(r)
    sources = " · ".join(f"[[{os.path.basename(p)[:-3]}]]" for p in _record_files(vault)) or \
        dil.t("(henüz kayıt yok)", cfg)
    rate = lambda hits, total: _rate(hits, total, cfg)  # noqa: E731
    who = lambda model: worker_text(worker(model), cfg)  # noqa: E731
    lines = ["---", f"tags: [{_tags()}]", "---", "", "# " + dil.t("Karne — özet", cfg), "",
             dil.t("> Bu dosya Ofis sunucusu tarafından `Kayitlar-*.md` dosyalarından üretilir; elle düzenlemeyin "
                   "(her yeni kayıtta baştan yazılır).", cfg), "",
             dil.t("Kaynak: {kaynak} · toplam {n} iş.", cfg, kaynak=sources, n=len(rows)), ""]
    if left_out:
        lines += [dil.t("Deneme işleri (sayılmadı): {n} — {liste}. Ofisin kendini sınadığı işler; kayıtlarda Deneme "
                        "sütununda «evet» yazar, buradaki sayılara katılmaz.", cfg, n=len(left_out),
                        liste=", ".join(f"[[{s}]]" for s in left_out)), ""]
    lines += [
             dil.t("Kontrol ilk turda geçme: sunucunun çalıştırdığı kontrolün ilk denemede geçtiği işlerin, kontrolü "
                   "çalışan işlere oranı. Doğrulanmış maliyet: kontrolü geçerek biten işlerin kullanımı (API fiyatıyla "
                   "karşılığı, USD; abonelikte para ödenmez). Yeniden iş oranı: en az bir düzeltme gereken işlerin "
                   "oranı (kontrol geçmedi, inceleme düzeltme istedi, bir üst katmana taşındı ya da devam ettirildi; "
                   "Duzeltmeler-<proje> notlarından). **Doğrulanmış iş başına kullanım** (ana ölçüt; dolar sütunları "
                   "API karşılığıdır): o satırdaki işlerin bütün kullanımı / kontrolü geçerek biten iş sayısı. Token "
                   "sütunları aynı ölçütlerin token karşılığıdır (yalnız token sayısı kayıtlı işler; kayıtsız iş sayısı "
                   "Toplam token hücresinde yazar, bilinmeyen değer — olarak gösterilir).", cfg), "",
             _table_head(SUMMARY_COLUMNS, cfg=cfg).rstrip("\n")]
    for (project, tier, model), items in sorted(groups.items()):
        m = _measure(items, events)
        values = (project, tier, who(model), m["is_sayisi"], rate(m["bitti"], m["is_sayisi"]),
                  rate(m["ilk_tur_gecen"], m["ilk_tur_olculen"]), _four(m["ort_usd"]), _four(m["ort_dogrulanmis_usd"]),
                  f"{m['toplam_usd']:.4f}", rate(m["yeniden_is"], m["is_sayisi"]),
                  _four(m["dogrulanmis_is_basina_usd"]), "—" if m["ort_sure_dk"] is None else str(m["ort_sure_dk"]),
                  _token_total(m, cfg), "—" if m["ort_token"] is None else str(m["ort_token"]),
                  "—" if m["dogrulanmis_is_basina_token"] is None else str(m["dogrulanmis_is_basina_token"]))
        lines.append("| " + " | ".join(_cell(v) for v in values) + " |")
    lines += ["", "## " + dil.t("Uzmanlığa göre", cfg), "",
              dil.t("Aynı ölçütler işin uzmanlığına göre (iş eklenirken yönlendirmenin seçtiği uzmanlık; kayıtlı değil "
                    "= uzmanlıktan önceki işler).", cfg), "", _table_head(UZMANLIK_COLUMNS, cfg=cfg).rstrip("\n")]
    for key, items in _by_uzmanlik([r for r in rows if not is_external_row(r)]):
        m = _measure(items, events)
        values = (_uzmanlik_text(key, cfg) if key else dil.t("— (kayıtlı değil)", cfg), m["is_sayisi"],
                  rate(m["bitti"], m["is_sayisi"]), rate(m["ilk_tur_gecen"], m["ilk_tur_olculen"]),
                  f"{m['toplam_usd']:.4f}", rate(m["yeniden_is"], m["is_sayisi"]),
                  _four(m["dogrulanmis_is_basina_usd"]), _token_total(m, cfg))
        lines.append("| " + " | ".join(_cell(v) for v in values) + " |")
    known = [r for r in rows if r["Sürüm"]]
    if known:
        lines += ["", "## " + dil.t("Model sürümüne göre", cfg), "",
                  dil.t("Çalışan adının arkasındaki gerçek model sürümü; aynı ad zamanla yeni bir sürüme geçer. Yalnız "
                        "sürümü kayıtlı işler; iki sürümle çalışan iş ikisini de yazar.", cfg), "",
                  _table_head(VERSION_COLUMNS, cfg=cfg).rstrip("\n")]
        for (tier, model, version), items in _grouped(known, lambda r: (r["Katman"], r["Model"], r["Sürüm"])):
            m = _measure(items, events)
            values = (tier, who(model), version, m["is_sayisi"], rate(m["bitti"], m["is_sayisi"]),
                      rate(m["ilk_tur_gecen"], m["ilk_tur_olculen"]), rate(m["yeniden_is"], m["is_sayisi"]),
                      _four(m["dogrulanmis_is_basina_usd"]),
                      "—" if m["dogrulanmis_is_basina_token"] is None else str(m["dogrulanmis_is_basina_token"]))
            lines.append("| " + " | ".join(_cell(v) for v in values) + " |")
    external = sorted((k, v) for k, v in groups.items() if "/" in k[2])
    if external:
        lines += ["", "## " + dil.t("Dış kodlayıcı", cfg), "",
                  dil.t("Dış kodlayıcının (Codex ya da OpenCode üzerinden bir model) yaptığı işler; yalnız seçilen projelerde. Claude "
                        "kullanımı yoktur; Dış token, onun kendi hesabının token sayısıdır ve Claude "
                        "tokenlarıyla toplanmaz. Aynı proje ve katmandaki Claude satırlarıyla yukarıdaki tabloda "
                        "karşılaştırılır.", cfg), "",
                  _table_head(DIS_COLUMNS, cfg=cfg).rstrip("\n")]
        for (project, tier, model), items in external:
            m = _measure(items, events)
            values = (project, tier, who(model), m["is_sayisi"], rate(m["bitti"], m["is_sayisi"]),
                      rate(m["ilk_tur_gecen"], m["ilk_tur_olculen"]), rate(m["yeniden_is"], m["is_sayisi"]),
                      "—" if m.get("dis_toplam_token") is None else str(m["dis_toplam_token"]),
                      "—" if m.get("dis_dogrulanmis_is_basina_token") is None
                      else str(m["dis_dogrulanmis_is_basina_token"]))
            lines.append("| " + " | ".join(_cell(v) for v in values) + " |")
    return "\n".join(lines) + "\n"


def _uzmanlik_text(key, cfg="tr"):
    """A specialisation's title for a note: its profile's English title in an English office."""
    if dil.kod(cfg) == "en":
        import uzmanlik  # lazy: uzmanlik reads the role profiles
        return uzmanlik.baslik(key, en=True) or uzmanlik_title(key)
    return uzmanlik_title(key)


def _token_total(m, cfg="tr"):
    """Ozet's Toplam token cell: the known sum, with how many rows have no count; "—" when none is known (never 0)."""
    if m["toplam_token"] is None:
        return "—"
    missing = m.get("token_bilinmeyen") or 0
    return str(m["toplam_token"]) + (dil.t(" ({n} işte kayıtlı değil)", cfg, n=missing) if missing else "")


def regenerate_summary(vault, cfg="tr"):
    _write(os.path.join(_folder(vault), names.NOTE_PREFIXES.SCORECARD_SUMMARY + ".md"), summary_text(vault, cfg))


def ensure_changes_file(vault, cfg="tr"):
    """Creates the write-form changes note (bin/model_secimi.py appends to exactly that path) when it is missing."""
    path = os.path.join(_folder(vault), names.NOTE_PREFIXES.MAPPING_CHANGES + ".md")
    if os.path.lexists(path):
        return
    _write(path, f"---\ntags: [{_tags()}]\n---\n\n# " + dil.t("Karne — katman değişiklikleri", cfg) + "\n\n"
           + dil.t("Katman eşlemesindeki (`office.json` → `tiers`, projeye özel `projects.<proje>.tiers`) her değişiklik "
                   "buraya bir satır olarak eklenir: tarih, eski → yeni, gerekçe (pilotun ve karnenin kanıtı) ve karar "
                   "notunun linki. Değişikliği {sahip} onaylar; onayından sonra satırı Ofis sunucusu ekler (eski "
                   "satırlar hiç değiştirilmez).", cfg, sahip=sahip.ad()) + "\n\n"
           + _table_head((dil.N_("Tarih"), dil.N_("Değişiklik (eski → yeni)"), dil.N_("Gerekçe"), dil.N_("Karar")),
                         cfg=cfg))


_FAILED = set()  # job names whose row failed (logged once)


def process_pending(vault, usage_of, now=datetime.now, on_final=None, record_of=None, cfg="tr"):
    """Writes the row of every finished job marked `karne: bekliyor`. usage_of(job) -> budget.Usage or None;
    on_final(job name, {harcanan_usd, cagri}) records the final spending elsewhere too (the server record);
    record_of(job) -> the server record (or None): its tier, model and Kontrol fields win over the note's.
    Returns the names written (or completed after an interrupted run)."""
    done = []
    with jobs.locked(vault):
        for job in sorted(jobs.list_jobs(vault, (jobs.DONE,)), key=lambda j: j.name):
            if job.meta.get(K.SCORECARD) != names.NOTE_STATUS.PENDING or \
                    job.meta.get(K.STATUS) not in jobs.FINAL_STATUSES:
                continue
            try:
                usage = usage_of(job)
                final = budget.record_fields(job.meta, usage, force=True) if usage is not None else None
                if final:
                    # the final spending first (note, then the record): the row below and the note always agree
                    job = jobs.update(vault, job.name, fields=final)
                    if on_final:
                        on_final(job.name, final)
                write_row(vault, job, usage, now(), record=record_of(job) if record_of else None, cfg=cfg)
                jobs.update(vault, job.name, fields={K.SCORECARD: names.NOTE_STATUS.WRITTEN})  # a crash before this leaves the job due
            except Exception as e:  # one bad note never blocks the others; it stays due and is logged once
                if job.name not in _FAILED:
                    _FAILED.add(job.name)
                    print(f"ofis: karne satırı yazılamadı ({job.name}): {type(e).__name__}: {e}", file=sys.stderr)
                continue
            done.append(job.name)
        if done:
            ensure_changes_file(vault, cfg)
            regenerate_summary(vault, cfg)
    return done
