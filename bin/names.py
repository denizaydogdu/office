"""The office's names: one table for every name a user or a session sees or types, and the readers that accept every
spelling of it (phase 1 of the English infrastructure: the names table of its plan and the plan's `office`
addendum).

Standard library only and no office module: bin/guard.py (a fresh process per tool call) imports it too, so importing
it costs a few hundred small objects and nothing else.

How it works
- One entry per name: N(new, old=(...)). `new` is the English ASCII spelling. `old` holds every older spelling:
  old[0] is the one the office writes today, later ones are older generations ("[Deniz · …]" after "[Sahip · …]").
- WRITE is the one write switch. "tr" (stage 1): every exported constant equals today's spelling (old[0], or `new`
  when a name has no old one), so a caller that replaces a literal with names.* changes no behaviour. "en" (stage 2):
  every constant is the new spelling. set_write_mode() / write_mode() flip it at run time for tests only.
- Readers pass what they read through canon*(): any known spelling (new or any old one) becomes the write form of the
  current mode; an unknown value passes through unchanged. So a reader works in both modes and a rollback is safe.
  canon is always per area: the same word means different things in different areas ("kod" is a tier and a step,
  "durum" a key, a command and a Jarvis skill), so there is no global lookup.
- A read of an old spelling that is not the write form (every old one under "en"; the older generations under "tr")
  is a legacy hit: the first one of each (area, value) per day calls the hook set with set_legacy_hook(fn). This module
  itself writes nothing.

Exported areas (attribute = write form; `for v in AREA` = its write forms; AREA.entry(v) / AREA.spellings()):
  VAULT_DIRS        vault folders under the office folder (Isler, Kararlar, Karne, …; also Siradakiler, …)
  NOTE_PREFIXES     fixed note names and name prefixes/suffix (Kayitlar-, Ozet, Duzeltmeler-, -hafiza, …)
  NOTE_PARTS        fragments of new card names (-soru-, -claude-md-onerisi, -onay)
  STATUS            job status (sirada, calisiyor, bitti, …)
  CARD_STATUS       decision card status (bekliyor, cevaplandi, kapandi, mudur-cevapladi)
  NOTE_STATUS       status of the other server-written notes and the job note's `karne` field (aktif, yazildi, …;
                    an announcement note's iletiliyor / iletildi)
  STUDIO_STATUS     a Video Studio request's state (senaryo, onay-bekliyor, uretiliyor, hazir, basarisiz, reddedildi)
  MANAGER_STATUS    a manager record's own states (cevapladi, atlandi)
  WORKFLOW_STATUS   a workflow's / parallel job's "handed to the CEO" outcome (ceo)
  SCHEDULE_STATUS   schedule status (etkin, durduruldu, kaldirildi)
  KIND              card / note `tur` (ceo-sorusu, akis-onay, sabah-ozeti, …)
  TIER              tiers (planlama, kod, inceleme, genel, kolay; onay = the approval step's tier)
  STEP              workflow step kinds (plan, plan-inceleme, kod, kod-inceleme, onay)
  TEMPLATE          workflow template names (gelistir, kucuk-is)
  TEMPLATE_KEYS     keys of a workflow template and its steps (ad, aciklama, adimlar, tur, katman, yurutucu)
  SPECIALTY         specialisations (backend, mobil, veritabani, …)
  CORRECTION        correction kinds of the Karne (kontrol-basarisiz, inceleme-duzelt, …)
  RISK              review risk levels (dusuk, normal, yuksek)
  MODEL_SOURCE      where a job's model came from (elle, pilot, proje, katman, kota, dis)
  SPECIALTY_SOURCE  where a job's specialisation came from (kural, elle, adim, yukseltme)
  STOP_REASON       why the server stopped a job (butce, cagri)
  PARALLEL_ROLE     a parallel job's role (plan, parca)
  EXTERNAL_STATE    the external coder's run state (calisiyor, bekliyor, geri_donus, claude, devir_soruldu)
  SECURITY_STATE    the approval card's `guvenlik` value (acik-bulgu)
  DIRECTION         a model card's `yon` (asagi, yukari)
  GROUP_PREFIXES    prefixes of the group ids the office makes (akis-, paralel-)
  BILLING          who pays a job's session (abonelik, api)
  DAYS              schedule weekdays (pzt … paz)
  DURATION          announcement duration (simdi, bugun, hafta)
  FORMAT            studio video format (shorts, uzun)
  YESNO             the "evet" / "hayır" flag values (deneme, akis_ilk, codex_kota, sahte, basari, the Karne cells)
  CHECK_RESULT      kontrol_sonuc values (gecti, kaldi, calistirilmadi, yok, kayit-yok)
  ACTOR             the stored value that marks the owner (deniz: yurutucu, karar_veren, mudur_sonuc, …) and the
                    review panel (heyet)
  TAGS              fixed note tags (ofis, is, karar, karne, …)
  FM_KEYS           frontmatter keys of every note family (jobs, cards, server-written notes)
  RECORD_KEYS       keys of the server's job records durum/isler/<job>.json (a subset of FM_KEYS + is, guncellendi)
  BRIEF_KEYS        brief / sor / studyo iste / paralel iste / zamanla input fields and jobs.read_brief keys
  CONFIG            ofis.json keys, a path-aware tree: CONFIG.CEO_ROTATION.DAILY, CONFIG.PROJECTS.LEAD.NEVER,
                    CONFIG.TIERS.BUDGET_USD (keys inside every tier), CONFIG.REVIEWERS.NAME (keys of each list item)
  COMMANDS          ofis.py commands with their sub-actions and choices: COMMANDS.SCHEDULE.ADD,
                    COMMANDS.PARALLEL.DECIDE.MERGE, COMMANDS.WORKFLOW_DECISION.RESUME
  FLAGS             ofis.py flags, with the dashes (--brief-dosya, --kontrol, …)
  REPORT_KINDS      `bildir --tur` values (bitti, tikandi, soru)
  OUTPUT_KEYS       keys of ofis.py's JSON output that the CEO reads (uyarilar, hata, tekrar, onay, …)
  PREFIXES          message heads and prefixes of every generation ("[Sahip · ofis sayfası]\\n", "[Ofis · sistem]\\n",
                    "[Ofis · devir notu · {id}]\\n", …; OWNER / OFFICE = the bare roots; WARNING = "UYARI:")
  VERDICTS          review / manager verdict head and words (KARAR, ONAY, DÜZELT, CEVAP, SAHIBE_SOR)
  REVIEW_WORDS      the review referee's reply words (BULGU, GEÇERLİ, AYNI, ÖNCEKİ, KANITLADI, SORU / CEVAP, …)
  HEADINGS          headings the code parses (Görev, Hedef, …, Sonuç, Cevap, Kontrol (kanıt), …)
  NOTE_LABELS       labels inside server-written notes that the code reads back ("Çıkış kodu", "(henüz yok)", …);
                    written in the office's language (label), read in either (label_aliases)
  PLACEHOLDERS      brief placeholders ({{son_rapor}}, "{{projeler:")
  STATE_DIRS        folders and files under the repo's durum/ (durum itself = ROOT)
  REPO_DIRS         trusted repo folders (akislar, roller)
  ROLE_KEYS         keys of a role profile roles/<specialty>.json (its `en` block uses the same keys)
  JARVIS            Jarvis A2A skill ids, argument names, scopes and the office tag
  OFFICE            the technical root name (addendum): also exported one by one, see below
  AUTOSTART         the LaunchAgent: LABEL, MARKER, LOG_DIR ("~/…" unexpanded); also AUTOSTART_LABEL etc.
Single constants (from OFFICE): CMD_FILE (ofis.py), CONFIG_FILE (ofis.json), EXAMPLE_FILE (ofis.example.json),
  SESSION_PREFIX (ofis-), CEO_SESSION (ofis-ceo), REVIEWER_COPY_PREFIX (ofis-denetci-), BRANCH_ROOT (ofis/paralel),
  REPORT_MARKER (OFIS_RAPOR), OFFICE_PROJECT (ofis), VAULT_FOLDER (OFIS); SESSION_NAME_PATTERN (the write form's
  session name regex text, launch.SESSION_NAME).

Read helpers (any spelling in, write form out; unknown values unchanged):
  canon(area, value)          one value of one area (area = "status", "STATUS" or the area object)
  canon_meta(meta, kind=None) a note's frontmatter: keys (FM_KEYS) and enum values (status, tier, kind, specialty,
                              model source, risk, step kind, billing, yes flags, karne, check result, owner marks).
                              kind "job" | "card" | "note" | "schedule" | "studio" picks the status area; None tries
                              them in turn.
                              Tags and project names are left alone (a project may be called "arge" or "office").
  canon_record(rec)           a job record: keys (RECORD_KEYS, also inside kota_devam / kota_yedegi) and enum values
  canon_brief(d)              a brief / sor / studio / parallel / schedule input: keys and the tier, specialty, days,
                              format values; free text (Hedef, Kontrol, placeholders) is never touched
  canon_config(cfg)           ofis.json, recursively: keys, tier-keyed maps, tier / billing / format / scope values;
                              unknown keys stay where they were, key order is kept; ceo_session is never rewritten
  config_unknown(cfg)         the key paths CONFIG does not know (tests, the migration's report)
  canon_template(t)           a workflow template: keys, its name, the steps' kinds and tiers
  canon_role(r)               a role profile: keys and its `ad`
  canon_command(*words)       ("zamanla", "ekle") -> the write forms of a command path (sub-actions, choices)
  The canon_* dict helpers return a new dict. When two spellings of one key are present, the write-form spelling
  wins and the other one stays under its own key (nothing is dropped, nothing overwritten).
  spellings(area, value)      every spelling of a value, the write form first; (value,) when unknown
  dirs(value, area=None)      the same for folder names (VAULT_DIRS, then STATE_DIRS, then REPO_DIRS)
  note_aliases(stem)          the other spellings of a fixed note name ("Kayitlar-2026-12" <-> "Records-2026-12",
                              "mobil-hafiza" <-> "mobile-memory", "Ozet" <-> "Scorecard-Summary"), write form first
  prefix_of(text, kind)       the head `text` starts with, any generation, or None. kind = a PREFIXES attribute
                              name (any case: "chat", "system", "handoff_start", …); "owner" and "office" match the
                              bare roots ("[Owner · ", "[Sahip · ", "[Deniz · " / "[Office · ", "[Ofis · ")
  heading_aliases(h)          every spelling of a parsed heading, write form first (also "Cevap (<name>)" and
                              "Cevap (Müdür kararı · <title>)")
  verdict_re()                compiled regex of a verdict line, KARAR or VERDICT head with a known word of either
                              language; groups "head" and "word" (case-insensitive; matches folded text too)
  verdict_head_re()           the same head with any rest (group "rest"), for "the last verdict line is garbled"
  verdict_of(word)            a verdict word of any spelling -> the VERDICTS write form, or None
  verdict_line(word)          "<head>: <word>" in the write form
  is_office_session(name)     the name starts with "office-" or "ofis-"
  session_name_re()           compiled regex of an office session name of any generation
  config_path(root)           office.json if it exists, else ofis.json if it exists, else the write form's file
  state_dir(root)             the same rule for the state folder (state/, durum/)
  answer_heading(name)        "Cevap (<name>)" in the write form; manager_answer_heading(title) likewise
  label(attr, lang)           a NOTE_LABELS entry in the office language lang ("tr" Turkish, else English)
  label_aliases(attr)         every spelling of a NOTE_LABELS entry (English first)
  in_lang(value, lang)        a NOTE_LABELS value of any spelling in language lang (unknown values unchanged)
Legacy hits: set_legacy_hook(fn) -> the previous hook; fn(area, value, write_form), exceptions swallowed.
Web: `python3 -I bin/names.py --js` prints web/names.js (js_text()); test/test_names.py checks the committed file.
"""
import _thread  # a lock without the threading module: guard.py imports this module on every tool call
import os
import re
import sys
import time

# An external coder's model: <provider>/<model>; some providers put a maker or a path in between (openrouter/<maker>/<model>)
CODER_MODEL = re.compile(r"[a-z0-9][a-z0-9.-]{0,30}/([A-Za-z0-9@][A-Za-z0-9._:@-]{0,60}/){0,3}[A-Za-z0-9@][A-Za-z0-9._:@-]{0,80}")

WRITE = "en"  # the one write switch: "en" (the English names, since stage 2) or "tr" (the old Turkish names)
MODES = ("tr", "en")


class N:
    """One name. new: the English spelling. old: older spellings, old[0] = today's. Structure below a key (CONFIG,
    RECORD_KEYS, COMMANDS): sub = fixed children; each = the structure of every value of a map with dynamic keys
    (key_area canonicalises those keys, e.g. tier names); items = the structure of every list item; value_area = the
    area (or a tuple of areas tried in turn) of an enum value or of the strings in a list."""
    __slots__ = ("new", "old", "sub", "each", "key_area", "items", "value_area")

    def __init__(self, new, old=(), sub=None, each=None, key_area=None, items=None, value_area=None):
        self.new = new
        self.old = (old,) if isinstance(old, str) else tuple(old)
        self.sub = dict(sub or {})
        self.each = each
        self.key_area = key_area
        self.items = items
        self.value_area = value_area

    def write(self, mode):
        return self.old[0] if mode == "tr" and self.old else self.new

    def spellings(self):
        return (self.new,) + tuple(o for o in self.old if o != self.new)

    def children(self):
        if self.sub:
            return self.sub
        for inner in (self.each, self.items):
            if inner is not None and inner.sub:
                return inner.sub
        return {}


def _obj(**sub):
    """The structure of an object without a name of its own (a map's values, a list's items)."""
    return N(None, sub=sub)


class _Node(str):
    """A write-form name that also carries the names below it as attributes (CONFIG.CEO_ROTATION.DAILY)."""


def _resolve(entry, mode):
    value = entry.write(mode)
    children = entry.children()
    if not children:
        return value
    node = _Node(value)
    for attr, child in children.items():
        setattr(node, attr, _resolve(child, mode))
    return node


class Area:
    """A namespace of names. Attribute ATTR = the write form; iterating gives the write forms in order."""

    def __init__(self, key, entries):
        self._key = key
        self._entries = entries
        self._root = N(None, sub=entries)
        self._alias = {}

    def _build(self, mode):
        alias = {}
        for attr, entry in self._entries.items():
            setattr(self, attr, _resolve(entry, mode))
            canonical = entry.write(mode)
            for s in entry.spellings():
                prev = alias.get(s)
                if prev is not None and prev[0] is not entry:
                    raise ValueError(f"names: area {self._key}: {s!r} names two entries")
                alias[s] = (entry, canonical)
        self._alias = alias

    @property
    def key(self):
        return self._key

    def __iter__(self):
        return iter([getattr(self, attr) for attr in self._entries])

    def __len__(self):
        return len(self._entries)

    def __repr__(self):
        return f"<names area {self._key}: {len(self._entries)} names>"

    def attrs(self):
        """{ATTR: write form} in order."""
        return {attr: getattr(self, attr) for attr in self._entries}

    def entries(self):
        """{ATTR: N} in order (the table itself; tests and generators)."""
        return dict(self._entries)

    def entry(self, value):
        """The N a spelling belongs to, or None."""
        hit = self._alias.get(value) if isinstance(value, str) else None
        return hit[0] if hit else None

    def spellings(self):
        """Every known spelling of every name of the area (new and old)."""
        return tuple(self._alias)


# ======================================================================================================================
# The tables. Values come from the plans' sections 1.1-1.8 and the addendum; where a table was incomplete, from the
# defining files (jobs.py, records.py, ofis.py, sahip.py, transcript.py, karne.py, …). Comments mark names the plans
# did not list.
# ======================================================================================================================

_SPECS = {}  # area key -> (export name, {ATTR: N})


def _area(export, key, entries):
    _SPECS[key] = (export, entries)


def _flat(*rows):
    """{ATTR: N(new, old)} from (ATTR, new, old) rows; old may be "", a string or a tuple."""
    return {attr: N(new, old or ()) for attr, new, old in rows}


_area("VAULT_DIRS", "vault_dirs", _flat(
    ("JOBS", "Jobs", "Isler"),
    ("QUEUED", "Queued", "Siradakiler"),
    ("ACTIVE", "Active", "Devam-Edenler"),
    ("FINISHED", "Finished", "Bitenler"),
    ("DECISIONS", "Decisions", "Kararlar"),
    ("REPORTS", "Reports", "Raporlar"),
    ("SCORECARD", "Scorecard", "Karne"),
    ("SCHEDULES", "Schedules", "Zamanlanmis"),
    ("STAFF", "Staff", "Calisanlar"),
    ("PROJECTS", "Projects", "Projeler"),
    ("SUMMARIES", "Summaries", "Ozetler"),
    ("RESEARCH", "Research", "ArGe"),
    ("END_OF_DAY", "EndOfDay", "GunSonu"),
    ("DEVELOPER", "Developer", "Gelistirici"),
    ("HEALTH", "Health", "Saglik"),
    ("STUDIO", "Studio", "Studyo"),
    ("SERVER", "Server", "Sunucu"),
    ("ANNOUNCEMENTS", "Announcements", "Duyurular"),
    ("TODO", "Todo", "Yapilacaklar"),
    ("ACTIVE_STATUS", "04-Active-Status", "04-Aktif-Durum"),
    ("DECISIONS_ADR", "07-Decisions-ADR", "07-Kararlar-ADR"),
))

# Fixed note names (no dash at either end), name prefixes (ending in "-") and the one suffix (starting with "-").
_area("NOTE_PREFIXES", "note_prefixes", _flat(
    ("RECORDS", "Records-", "Kayitlar-"),
    ("SCORECARD_SUMMARY", "Scorecard-Summary", "Ozet"),
    ("MAPPING_CHANGES", "Mapping-Changes", "Degisiklikler"),
    ("CORRECTIONS", "Corrections-", "Duzeltmeler-"),
    ("REVIEWERS", "Reviewers", "Denetciler"),
    ("ERRORS", "Errors-", "Hatalar-"),
    ("RESEARCH", "Research-", "ArGe-"),
    ("PROMPT_AUDIT", "PromptAudit-", "TalimatDenetimi-"),
    ("CAPTURE", "Capture-", "Yakala-"),
    ("END_OF_DAY", "EndOfDay-", "GunSonu-"),
    ("HEALTH", "Health-", "Saglik-"),
    ("STUDIO", "Studio-", "Studyo-"),
    ("DEVELOPER", "Developer-", "Gelistirici-"),  # not in the plan's table: gunsonu.py's developer inbox notes
    ("FRICTION", "Worker-Friction", ""),  # bin/surtunme.py: one note in the developer inbox
    ("MEMORY", "-memory", "-hafiza"),  # <specialty>-hafiza
))

# Fragments of NEW card names (old cards keep their names; nothing reads these back).
_area("NOTE_PARTS", "note_parts", _flat(
    ("QUESTION", "-question-", "-soru-"),
    ("CLAUDE_MD_PROPOSAL", "-claude-md-proposal", "-claude-md-onerisi"),
    ("REVIEW_MD_PROPOSAL", "-review-md-proposal", "-review-md-onerisi"),
    ("APPROVAL", "-approval", "-onay"),
))

_area("STATUS", "status", _flat(
    ("QUEUED", "queued", "sirada"),
    ("STARTING", "starting", "baslatiliyor"),
    ("RUNNING", "running", "calisiyor"),
    ("AWAITING_DECISION", "awaiting-decision", "karar-bekliyor"),
    ("IN_REVIEW", "in-review", "incelemede"),
    ("CHECKING", "checking", "kontrolde"),
    ("DONE", "done", "bitti"),
    ("STUCK", "stuck", "tikandi"),
    ("CANCELLED", "cancelled", "iptal"),
    ("FAILED", "failed", "basarisiz"),
))

_area("CARD_STATUS", "card_status", _flat(
    ("PENDING", "pending", "bekliyor"),
    ("ANSWERED", "answered", "cevaplandi"),
    ("CLOSED", "closed", "kapandi"),
    ("MANAGER_ANSWERED", "manager-answered", "mudur-cevapladi"),
))

# Not in the plan's tables: the `durum` of the other server-written notes (role profiles, memory and project lead
# notes: aktif; reports and summaries: yazildi; group reports: tamam; skipped end-of-day days: atlandi) and the job
# note's `karne` field (bekliyor -> yazildi).
_area("NOTE_STATUS", "note_status", _flat(
    ("ACTIVE", "active", "aktif"),
    ("WRITTEN", "written", "yazildi"),
    ("COMPLETE", "complete", "tamam"),
    ("SKIPPED", "skipped", "atlandi"),
    ("PENDING", "pending", "bekliyor"),
    # an announcement note (bin/duyuru.py write_note): still on its way / delivered
    ("DELIVERING", "delivering", "iletiliyor"),
    ("DELIVERED", "delivered", "iletildi"),
    # the job note's `karne` field of a job the Karne leaves out (a cancelled workflow step: bin/akis.py)
    ("NONE", "none", "yok"),
))

# The Video Studio request's state (bin/studyo.py DURUMLAR): the studio note's `durum` and `ofis.py cevapla`'s output.
# Its own store (istek.json) keeps the old spelling until phase 3; studyo.py maps it at those boundaries.
_area("STUDIO_STATUS", "studio_status", _flat(
    ("SCRIPT", "script", "senaryo"),
    ("AWAITING_APPROVAL", "awaiting-approval", "onay-bekliyor"),
    ("PRODUCING", "producing", "uretiliyor"),
    ("READY", "ready", "hazir"),
    ("FAILED", "failed", "basarisiz"),
    ("REFUSED", "refused", "reddedildi"),
))

# A manager record's own states (bin/mudur.py; its other states are STATUS.QUEUED / RUNNING and ACTOR.OWNER).
_area("MANAGER_STATUS", "manager_status", _flat(
    ("ANSWERED", "answered", "cevapladi"),
    ("SKIPPED", "skipped", "atlandi"),
))

# A workflow's / parallel job's closing outcome besides STATUS.DONE / CANCELLED: the owner's answer was not a plain
# approval, so the CEO handles it (bin/akis.py, bin/paralel.py, bin/rapor.py).
_area("WORKFLOW_STATUS", "workflow_status", _flat(
    ("CEO", "ceo", ""),
))

# Not in the plan's tables: zamanla.py ACTIVE / PAUSED / REMOVED.
_area("SCHEDULE_STATUS", "schedule_status", _flat(
    ("ACTIVE", "active", "etkin"),
    ("PAUSED", "paused", "durduruldu"),
    ("REMOVED", "removed", "kaldirildi"),
))

_area("KIND", "kind", _flat(
    ("CEO_QUESTION", "ceo-question", "ceo-sorusu"),
    ("MODEL_PROPOSAL", "model-proposal", "model-onerisi"),
    ("MODEL_PILOT_RESULT", "model-pilot-result", "model-pilot-sonucu"),
    ("WORKFLOW_APPROVAL", "workflow-approval", "akis-onay"),
    ("PROMPT_AUDIT", "prompt-audit", "talimat-denetimi"),
    ("ADVISOR_PROPOSAL", "advisor-proposal", "danisman-onerisi"),
    ("ADVISOR_PILOT_RESULT", "advisor-pilot-result", "danisman-pilot-sonucu"),
    ("STUDIO_SCRIPT", "studio-script", "studyo-senaryo"),
    ("PARALLEL_SPLIT", "parallel-split", "paralel-bolme"),
    ("PARALLEL_MERGE", "parallel-merge", "paralel-birlestirme"),
    ("CLAUDE_MD_PROPOSAL", "claude-md-proposal", "claude-md-onerisi"),
    ("REVIEW_MD_PROPOSAL", "review-md-proposal", "review-md-onerisi"),
    ("REVIEWER_PROPOSAL", "reviewer-proposal", "denetci-onerisi"),
    ("MORNING_SUMMARY", "morning-summary", "sabah-ozeti"),
    ("END_OF_DAY", "end-of-day", "gun-sonu"),
    ("MEMORY_HEALTH", "memory-health", "hafiza-saglik"),
    ("RESEARCH_REPORT", "research-report", "arge-raporu"),
    ("CAPTURE", "capture", "yakala"),
    ("STUDIO", "studio", "studyo"),
    ("ROLE_PROFILE", "role-profile", "rol-profili"),
    ("STAFF_MEMORY", "staff-memory", "calisan-hafizasi"),
    ("PROJECT_LEAD", "project-lead", "proje-sorumlusu"),
    ("DEVELOPER", "developer", "gelistirici"),
    # not in the plan's table: the group report's `tur` (rapor.py) and Jarvis's card kinds (jarvis.py kararlar)
    ("WORKFLOW", "workflow", "akis"),
    ("PARALLEL", "parallel", "paralel"),
    ("GROUP", "group", "grup"),
    ("PROJECT_QUESTION", "project-question", "proje-sorusu"),
    ("MANAGER_DECISION", "manager-decision", "mudur-karari"),
))

_area("TIER", "tier", _flat(
    ("PLANNING", "planning", "planlama"),
    ("CODE", "code", "kod"),
    ("REVIEW", "review", "inceleme"),
    ("GENERAL", "general", "genel"),
    ("EASY", "easy", "kolay"),
    ("APPROVAL", "approval", "onay"),  # the workflow approval step's tier (akis.ONAY_TIER)
))

_area("STEP", "step", _flat(
    ("PLAN", "plan", ""),
    ("PLAN_REVIEW", "plan-review", "plan-inceleme"),
    ("CODE", "code", "kod"),
    ("CODE_REVIEW", "code-review", "kod-inceleme"),
    ("APPROVAL", "approval", "onay"),
))

_area("TEMPLATE", "template", _flat(
    ("DEVELOP", "develop", "gelistir"),
    ("SMALL_FIX", "small-fix", "kucuk-is"),
))

_area("TEMPLATE_KEYS", "template_keys", _flat(
    ("NAME", "name", "ad"),
    ("DESCRIPTION", "description", "aciklama"),
    ("STEPS", "steps", "adimlar"),
    ("KIND", "kind", "tur"),
    ("TIER", "tier", "katman"),
    ("RUNNER", "runner", "yurutucu"),
))

_area("SPECIALTY", "specialty", _flat(
    ("BACKEND", "backend", ""),
    ("UI", "ui", ""),
    ("MOBILE", "mobile", "mobil"),
    ("DATABASE", "database", "veritabani"),
    ("DEVOPS", "devops", ""),
    ("TEST", "test", ""),
    ("ANALYSIS", "analysis", "analiz"),
    ("DOCS", "docs", "dokuman"),
    ("SECURITY", "security", "guvenlik"),
    ("GENERAL", "general", "genel"),
))

_area("CORRECTION", "correction", _flat(
    ("CHECK_FAILED", "check-failed", "kontrol-basarisiz"),
    ("REVIEW_FIX", "review-fix", "inceleme-duzelt"),
    ("ESCALATION", "escalation", "yukseltme"),
    ("RESUME", "resume", "devam"),
    ("NOT_APPROVAL", "not-approval", "onay-degil"),
))

_area("RISK", "risk", _flat(
    ("LOW", "low", "dusuk"),
    ("NORMAL", "normal", ""),
    ("HIGH", "high", "yuksek"),
))

_area("MODEL_SOURCE", "model_source", _flat(
    ("MANUAL", "manual", "elle"),
    ("PILOT", "pilot", ""),
    ("PROJECT", "project", "proje"),
    ("TIER", "tier", "katman"),
    ("QUOTA", "quota", "kota"),
    ("EXTERNAL", "external", "dis"),  # the external coder (bin/dis_kodlayici.py): never Claude evidence
))

# Where a job's specialisation came from (uzmanlik_kaynagi; bin/uzmanlik.py sec).
_area("SPECIALTY_SOURCE", "specialty_source", _flat(
    ("RULE", "rule", "kural"),
    ("MANUAL", "manual", "elle"),
    ("STEP", "step", "adim"),
    ("ESCALATION", "escalation", "yukseltme"),
))

# Why the server stopped a job (durdurma_nedeni; bin/budget.py exceeded / warning).
_area("STOP_REASON", "stop_reason", _flat(
    ("BUDGET", "budget", "butce"),
    ("CALLS", "calls", "cagri"),
))

# A parallel job's role (paralel_rol; bin/paralel.py): its planlama job or one of its parts.
_area("PARALLEL_ROLE", "parallel_role", _flat(
    ("PLAN", "plan", ""),
    ("PART", "part", "parca"),
))

# The external coder's run state in the job record (dis_durum; bin/dis_kodlayici.py).
_area("EXTERNAL_STATE", "external_state", _flat(
    ("RUNNING", "running", "calisiyor"),
    ("WAITING", "waiting", "bekliyor"),
    ("FALLBACK", "fallback", "geri_donus"),
    ("CLAUDE", "claude", ""),
    ("HANDOVER_ASKED", "handover-asked", "devir_soruldu"),
))

# The workflow approval card's `guvenlik` value (bin/akis.py): an open security finding.
_area("SECURITY_STATE", "security_state", _flat(
    ("OPEN_FINDING", "open-finding", "acik-bulgu"),
))

# A model card's `yon` (bin/model_secimi.py): towards a cheaper or a stronger model.
_area("DIRECTION", "direction", _flat(
    ("DOWN", "down", "asagi"),
    ("UP", "up", "yukari"),
))

# Prefixes of the group ids the office makes (bin/akis.py, bin/paralel.py); readers accept every spelling.
_area("GROUP_PREFIXES", "group_prefixes", _flat(
    ("WORKFLOW", "workflow-", "akis-"),
    ("PARALLEL", "parallel-", "paralel-"),
))

_area("BILLING", "billing", _flat(
    ("SUBSCRIPTION", "subscription", "abonelik"),
    ("API", "api", ""),
))

_area("DAYS", "days", _flat(
    ("MON", "mon", "pzt"),
    ("TUE", "tue", "sal"),
    ("WED", "wed", "car"),
    ("THU", "thu", "per"),
    ("FRI", "fri", "cum"),
    ("SAT", "sat", "cmt"),
    ("SUN", "sun", "paz"),
))

_area("DURATION", "duration", _flat(
    ("NOW", "now", "simdi"),
    ("TODAY", "today", "bugun"),
    ("WEEK", "week", "hafta"),
))

_area("FORMAT", "format", _flat(
    ("SHORTS", "shorts", ""),
    ("LONG", "long", "uzun"),
))

_area("YESNO", "yesno", _flat(
    ("YES", "yes", "evet"),
    ("NO", "no", ("hayır", "hayir")),  # the Karne's cells, the cards' basari and sahte
))

# Not in the plan's tables: kontrol.py's kontrol_sonuc values (the page reads 'kaldi').
_area("CHECK_RESULT", "check_result", _flat(
    ("PASSED", "passed", "gecti"),
    ("FAILED", "failed", ("kaldi", "gecmedi")),  # gecmedi: the parallel merge card's word before R0
    ("NOT_RUN", "not-run", "calistirilmadi"),
    ("NONE", "none", "yok"),  # a job without a Kontrol (the project's word only); the Karne's first-round cell too
    ("NO_RECORD", "no-record", "kayit-yok"),  # a Kontrol without its trusted record (bin/kontrol.py)
))

# Not in the plan's tables: stored values that still carry the first owner's name (akis.ONAY_MODEL and the approval
# job's yurutucu, mudur.py's record durum and the cards' karar_veren / mudur_sonuc).
_area("ACTOR", "actor", _flat(
    ("OWNER", "owner", "deniz"),
    ("PANEL", "panel", "heyet"),  # the external review panel's mark (a review step's model; bin/akis.py)
))

_area("TAGS", "tags", _flat(
    ("OFFICE", "office", "ofis"),
    ("JOB", "job", "is"),
    ("DECISION", "decision", "karar"),
    ("SCORECARD", "scorecard", "karne"),
    ("RESEARCH", "research", "arge"),
    ("ANNOUNCEMENT", "announcement", "duyuru"),
    ("SERVER", "server", "sunucu"),
    ("HEALTH", "health", "saglik"),
    ("SCHEDULE", "schedule", "zamanlanmis"),
    ("END_OF_DAY", "end-of-day", "gun-sonu"),
    ("STUDIO", "studio", "studyo"),
    ("DEVELOPER", "developer", "gelistirici"),
    ("CAPTURE", "capture", "yakala"),
    ("ADVISOR", "advisor", "danisman"),
    ("REPORT", "report", "rapor"),  # not in the plan's table: group reports
    ("PROMPT_AUDIT", "prompt-audit", "talimat-denetimi"),  # not in the plan's table: the audit note
))

# --- keys of notes and records -----------------------------------------------------------------------------------
# One table for both: a key means the same in a note and in a record. FM_KEYS = all of them; RECORD_KEYS = the ones a
# record holds (records.FIELDS + is, olusturuldu, guncellendi).
_KEY_ROWS = (
    # jobs.FIELD_ORDER
    ("TAGS", "tags", ""),
    ("PROJECT", "project", "proje"),
    ("TITLE", "title", "baslik"),
    ("STATUS", "status", "durum"),
    ("TIER", "tier", "katman"),
    ("RUNNER", "runner", "yurutucu"),
    ("MODEL", "model", ""),
    ("EFFORT", "effort", ""),
    ("BUDGET_USD", "budget_usd", "butce_usd"),
    ("MAX_CALLS", "max_calls", "max_cagri"),
    ("DEPENDS_ON", "depends_on", "bagimli"),
    ("GROUP", "group", "grup"),
    ("CHECK", "check", "kontrol"),
    ("CHECK_DIGEST", "check_digest", "kontrol_ozet"),
    ("SESSION", "session", "oturum"),
    ("SHORT_ID", "short_id", "kisa_id"),
    ("WORKDIR", "workdir", "calisma_dizini"),
    ("BASE_COMMIT", "base_commit", "taban_commit"),
    ("CREATED", "created", "olusturuldu"),
    ("STARTED", "started", "baslangic"),
    ("FINISHED", "finished", "bitis"),
    # records.py (TRUSTED, DISPATCH, SERVER_ONLY, WORKFLOW, MODEL_CHOICE, KONTROL, QUOTA, ROLE, TRIAL)
    ("CHECK_RESULT", "check_result", "kontrol_sonuc"),
    ("CHECK_ATTEMPT", "check_attempt", "kontrol_deneme"),
    ("SESSION_IDS", "session_ids", "oturum_kimlikleri"),
    ("SPENT_USD", "spent_usd", "harcanan_usd"),
    ("SPENT_TOKENS", "spent_tokens", "harcanan_token"),
    ("CALLS", "calls", "cagri"),
    ("PRE_SPENT_USD", "pre_spent_usd", "on_harcama_usd"),
    ("MANAGER_USD", "manager_usd", "mudur_usd"),
    ("MANAGER_TOKENS", "manager_tokens", "mudur_token"),
    ("PERMISSION_MODE", "permission_mode", "izin_modu"),
    ("HOLD", "hold", "beklet"),
    ("BLOCKED_BY", "blocked_by", "engel"),
    ("ESCALATED_FROM", "escalated_from", "yukseltme_kaynagi"),
    ("ESCALATION_COUNT", "escalation_count", "yukseltme_sayisi"),
    ("ESCALATED_TO", "escalated_to", "yukseltildi"),
    ("WORKFLOW", "workflow", "akis"),
    ("STEP", "step", "adim"),
    ("STEP_KIND", "step_kind", "adim_turu"),
    ("REVIEW_RUNNER", "review_runner", "inceleme_yurutucu"),
    ("REVIEW_ROUNDS", "review_rounds", "inceleme_turu"),
    ("WORKFLOW_FIRST", "workflow_first", "akis_ilk"),
    ("MODEL_SOURCE", "model_source", "model_kaynagi"),
    ("PILOT", "pilot", ""),
    ("QUOTA_WAIT", "quota_wait", "kota_bekliyor"),
    ("RESUME_COUNT", "resume_count", "devam_sayisi"),
    ("PROCESSED_MESSAGES", "processed_messages", "islenen_mesajlar"),
    ("SPECIALTY", "specialty", "uzmanlik"),
    ("SELFTEST", "selftest", "deneme"),
    ("START_ERROR", "start_error", "baslatma_hatasi"),
    ("NOTIFIED", "notified", "bildirilen"),
    # records.py, not in the plan's table
    ("FIRST_MINUTE", "first_minute", "ilk_dakika"),
    ("START_FINGERPRINT", "start_fingerprint", "baslatma_izi"),
    ("ATTEMPT_SINCE", "attempt_since", ""),
    ("CODEX_TIME", "codex_time", "codex_zamani"),
    ("CODEX_QUOTA", "codex_quota", "codex_kota"),
    ("CODEX_BACK", "codex_back", "codex_donus"),
    ("CODEX_RESULT", "codex_result", "codex_sonuc"),
    ("RISK", "risk", ""),
    ("RISK_REASONS", "risk_reasons", "risk_nedenleri"),
    ("BASE_DIRTY", "base_dirty", "taban_kirli"),
    ("BASE_DIRTY_STATE", "base_dirty_state", "taban_kirli_durum"),
    ("BASE_GIT_DIGEST", "base_git_digest", "taban_git_ozet"),
    ("SPECIALTY_REASON", "specialty_reason", "uzmanlik_nedeni"),
    ("SPECIALTY_SOURCE", "specialty_source", "uzmanlik_kaynagi"),
    ("END_OF_DAY", "end_of_day", "gun_sonu"),
    ("ADVISOR", "advisor", "danisman"),
    ("ADVISOR_PILOT", "advisor_pilot", "danisman_pilotu"),
    ("ADVISOR_ARM", "advisor_arm", "danisman_kolu"),
    ("ADVISOR_CALLS", "advisor_calls", "danisman_cagri"),
    ("ADVISOR_ERRORS", "advisor_errors", "danisman_hata"),
    ("ADVISOR_ITERATIONS", "advisor_iterations", "danisman_iterasyon"),
    ("ADVISOR_REASON", "advisor_reason", "danisman_nedeni"),
    ("CAPTURE", "capture", "yakala"),
    ("PROMPT_AUDIT", "prompt_audit", "talimat_denetimi"),
    ("LIMIT_BASE_USD", "limit_base_usd", "sinir_tabani_usd"),
    ("LIMIT_BASE_CALLS", "limit_base_calls", "sinir_tabani_cagri"),
    ("ACCEPTANCE_PIN", "acceptance_pin", "kabul_surumu"),
    ("ISOLATION_HOST", "isolation_host", "izolasyon_hedefi"),
    ("EXTERNAL_CODER", "external_coder", "dis_kodlayici"),
    ("EXTERNAL_STATE", "external_state", "dis_durum"),
    ("EXTERNAL_PID", "external_pid", "dis_pid"),
    ("EXTERNAL_RUN", "external_run", "dis_calisma"),
    ("EXTERNAL_SESSION", "external_session", "dis_oturum"),
    ("EXTERNAL_TOKENS", "external_tokens", "dis_token"),
    ("EXTERNAL_STEPS", "external_steps", "dis_adim"),
    ("EXTERNAL_SECONDS", "external_seconds", "dis_sure_s"),
    ("EXTERNAL_FALLBACK", "external_fallback", "dis_geri_donus"),
    ("QUOTA_SECOND", "quota_second", ""),  # {model_source, billing, runner} before the second choice took it
    ("CLAUDE_ONLY", "claude_only", ""),  # the brief said external_coder: false
    ("PARALLEL", "parallel", "paralel"),
    ("PARALLEL_ROLE", "parallel_role", "paralel_rol"),
    ("PARALLEL_PART", "parallel_part", "paralel_parca"),
    ("PARALLEL_LINE", "parallel_line", "paralel_hat"),
    ("PARALLEL_FOLDER", "parallel_folder", "paralel_klasor"),
    ("PARALLEL_BRANCH", "parallel_branch", "paralel_dal"),
    ("BILLING", "billing", "kimlik"),
    ("API_FALLBACK", "api_fallback", "api_geri_donus"),
    ("SDK_STATE", "sdk_state", "sdk_durum"),
    ("SDK_PID", "sdk_pid", ""),
    ("SDK_RUN", "sdk_run", "sdk_calisma"),
    ("SDK_SESSION", "sdk_session", "sdk_oturum"),
    ("SDK_USD", "sdk_usd", ""),
    ("SDK_ERROR", "sdk_error", "sdk_hata"),
    ("SDK_PERMISSION", "sdk_permission", "sdk_izin"),
    ("JOB", "job", "is"),  # the record's own job name; a card's job
    ("UPDATED", "updated", "guncellendi"),
    # job notes only
    ("SCORECARD", "scorecard", "karne"),
    ("STOP_REASON", "stop_reason", "durdurma_nedeni"),
    # decision cards (the plan's "Card keys" and the card writers)
    ("KIND", "kind", "tur"),
    ("ASKED", "asked", "soruldu"),
    ("ANSWERED", "answered", "cevaplandi"),
    ("SOURCE_SESSION", "source_session", "kaynak_oturum"),
    ("SOURCE_JOB", "source_job", "kaynak_is"),
    ("MESSAGE", "message", "mesaj"),
    ("MANAGER", "manager", "mudur"),
    ("MANAGER_ANSWERED", "manager_answered", "mudur_cevapladi"),
    ("MANAGER_LOOKING", "manager_looking", "mudur_bakiyor"),
    ("MANAGER_RESULT", "manager_result", "mudur_sonuc"),
    ("DECIDED_BY", "decided_by", "karar_veren"),
    ("UNDELIVERABLE", "undeliverable", "iletilmeyecek"),
    ("RELATED", "related", "ilgili"),
    ("ANSWER_CHANNEL", "answer_channel", "cevap_kanali"),
    ("CHOICE", "choice", "secim"),
    ("SECURITY", "security", "guvenlik"),
    ("FAKE", "fake", "sahte"),
    ("ESTIMATE_USD", "estimate_usd", "tahmin_usd"),
    ("MONTH_SPENT_USD", "month_spent_usd", "ay_harcanan_usd"),
    ("MONTHLY_CAP_USD", "monthly_cap_usd", "aylik_sinir_usd"),
    ("VIDEO_CAP_USD", "video_cap_usd", "video_sinir_usd"),
    ("STUDIO", "studio", "studyo"),
    # the other server-written notes (reports, summaries, health, schedules, role and memory notes)
    ("DATE", "date", "tarih"),
    ("SCHEDULE", "schedule", "zamanlama"),
    ("PROBLEMS", "problems", "sorun"),
    ("RECOMMENDATION", "recommendation", "oneri"),
    ("VERSION", "version", "surum"),
    ("TOTAL_USD", "total_usd", "toplam_usd"),
    ("TOTAL_TOKENS", "total_tokens", "toplam_token"),
    ("TOKENS_MISSING", "tokens_missing", "token_eksik"),
    ("SELFTEST_JOBS", "selftest_jobs", "deneme_is"),
    ("SELFTEST_USD", "selftest_usd", "deneme_usd"),  # group reports (bin/rapor.py)
    ("WRITTEN", "written", "yazildi"),  # group reports: when the report was written
    ("MONTH", "month", "ay"),  # the server error notes (bin/olaylar.py)
    ("PLAN_ROUND", "plan_round", "plan_turu"),  # the studio card (bin/studyo.py)
    ("SPEND_USD", "spend_usd", "harcama_usd"),  # the studio note (real money)
    ("OPTIONS", "options", "secenekler"),  # cards with lettered options (ofis.py sor, bin/paralel.py)
    ("SUCCESS", "success", "basari"),  # pilot result cards (bin/model_secimi.py, bin/danisman.py)
    ("CURRENT_MODEL", "current_model", "mevcut_model"),  # model cards
    ("PROPOSED_MODEL", "proposed_model", "onerilen_model"),
    ("DIRECTION", "direction", "yon"),
)
_KEYS = _flat(*_KEY_ROWS)
# the two nested record values (records.py QUOTA_PAIR, QUOTA_RESUME)
_KEYS["QUOTA_FALLBACK"] = N("quota_fallback", "kota_yedegi", sub=_flat(
    ("PRIMARY", "primary", "asil"),
    ("BACKUP", "backup", "yedek"),
))
_KEYS["QUOTA_RESUME"] = N("quota_resume", "kota_devam", sub=_flat(
    ("COUNT", "count", "sayi"),
    ("MANUAL", "manual", "elle"),
    ("TIMES", "times", "zamanlar"),
    ("KEYS", "keys", "anahtarlar"),
    ("ASKED", "asked", "soruldu"),
))
_STATUS_AREAS = ("status", "card_status", "note_status", "schedule_status", "studio_status")
for _attr, _va in (("STATUS", _STATUS_AREAS), ("TIER", "tier"), ("KIND", "kind"), ("SPECIALTY", "specialty"),
                   ("MODEL_SOURCE", "model_source"), ("RISK", "risk"), ("STEP_KIND", "step"), ("BILLING", "billing"),
                   ("SELFTEST", "yesno"), ("WORKFLOW_FIRST", "yesno"), ("CODEX_QUOTA", "yesno"), ("FAKE", "yesno"),
                   ("SCORECARD", "note_status"), ("CHECK_RESULT", "check_result"), ("DECIDED_BY", "actor"),
                   ("MANAGER_RESULT", "actor"), ("RUNNER", "actor"), ("SPECIALTY_SOURCE", "specialty_source"),
                   ("STOP_REASON", "stop_reason"), ("PARALLEL_ROLE", "parallel_role"),
                   ("EXTERNAL_STATE", "external_state"), ("SECURITY", "security_state"), ("SUCCESS", "yesno"),
                   ("DIRECTION", "direction"), ("HOLD", "yesno")):
    _KEYS[_attr].value_area = _va
_RECORD_ATTRS = (
    "PROJECT", "TIER", "MODEL", "EFFORT", "PERMISSION_MODE", "BUDGET_USD", "MAX_CALLS", "SESSION", "SHORT_ID",
    "WORKDIR", "SPENT_USD", "CALLS", "SESSION_IDS", "SPENT_TOKENS", "PRE_SPENT_USD", "MANAGER_USD", "MANAGER_TOKENS",
    "CHECK_DIGEST", "DEPENDS_ON", "HOLD", "BLOCKED_BY", "ESCALATED_FROM", "ESCALATION_COUNT", "FIRST_MINUTE", "GROUP",
    "ESCALATED_TO", "START_ERROR", "START_FINGERPRINT", "ATTEMPT_SINCE", "NOTIFIED", "WORKFLOW", "STEP", "STEP_KIND", "BASE_COMMIT",
    "REVIEW_RUNNER", "REVIEW_ROUNDS", "WORKFLOW_FIRST", "MODEL_SOURCE", "PILOT", "CHECK_ATTEMPT", "CHECK_RESULT",
    "CODEX_TIME", "CODEX_QUOTA", "CODEX_BACK", "CODEX_RESULT", "RISK", "RISK_REASONS", "BASE_DIRTY",
    "BASE_DIRTY_STATE", "BASE_GIT_DIGEST", "SELFTEST", "QUOTA_FALLBACK", "QUOTA_WAIT", "QUOTA_RESUME", "SPECIALTY",
    "SPECIALTY_REASON", "SPECIALTY_SOURCE", "END_OF_DAY", "ADVISOR", "ADVISOR_PILOT", "ADVISOR_ARM", "ADVISOR_CALLS",
    "ADVISOR_ERRORS", "ADVISOR_ITERATIONS", "ADVISOR_REASON", "CAPTURE", "PROMPT_AUDIT", "LIMIT_BASE_USD",
    "LIMIT_BASE_CALLS", "ACCEPTANCE_PIN", "ISOLATION_HOST", "EXTERNAL_CODER", "EXTERNAL_STATE", "EXTERNAL_PID", "EXTERNAL_RUN", "EXTERNAL_SESSION",
    "EXTERNAL_TOKENS", "EXTERNAL_STEPS", "EXTERNAL_SECONDS", "EXTERNAL_FALLBACK", "QUOTA_SECOND", "CLAUDE_ONLY", "PARALLEL", "PARALLEL_ROLE",
    "PARALLEL_PART", "PARALLEL_LINE", "PARALLEL_FOLDER", "PARALLEL_BRANCH", "BILLING", "API_FALLBACK", "SDK_STATE",
    "SDK_PID", "SDK_RUN", "SDK_SESSION", "SDK_USD", "SDK_ERROR", "SDK_PERMISSION", "JOB", "CREATED", "UPDATED")
_area("FM_KEYS", "fm_keys", _KEYS)
_area("RECORD_KEYS", "record_keys", {attr: _KEYS[attr] for attr in _RECORD_ATTRS})

# --- inputs: brief files (ekle / akis / zamanla ekle), sor, studyo iste, paralel iste; jobs.read_brief keys ---------
_BRIEF = _flat(
    ("PROJECT", "project", "proje"),
    ("TITLE", "title", "baslik"),
    ("GOAL", "goal", "hedef"),
    ("WHY", "why", "neden"),
    ("CONSTRAINTS", "constraints", "kisitlar"),
    ("OUT_OF_SCOPE", "out_of_scope", "kapsam_disi"),
    ("CONTEXT", "context", "baglam"),
    ("FILES", "files", "dosyalar"),
    ("CHECK", "check", "kontrol"),
    ("TIER", "tier", "katman"),
    ("MODEL", "model", ""),
    ("EFFORT", "effort", ""),
    ("BUDGET", "budget", "butce"),
    ("CALLS", "calls", "cagri"),
    ("DEPENDS_ON", "depends_on", "bagimli"),
    ("GROUP", "group", "grup"),
    ("HOLD", "hold", "beklet"),
    ("SELFTEST", "selftest", "deneme"),
    ("SPECIALTY", "specialty", "uzmanlik"),
    ("EXTERNAL_CODER", "external_coder", "dis_kodlayici"),
    ("API_CREDIT", "api_credit", "api_kredisi"),
    ("NAME", "name", "ad"),  # zamanla
    ("TIME", "time", "saat"),
    ("DAYS", "days", "gunler"),
    ("PREVIOUS", "previous", "onceki"),  # jobs.EXTRA_BRIEF (server-written)
    ("QUESTION", "question", "soru"),  # sor
    ("RELATED", "related", "ilgili"),
    ("KIND", "kind", "tur"),  # studyo iste: a content type of the project's profile (a name, not KIND)
    ("TOPIC", "topic", "konu"),
    ("FORMAT", "format", "bicim"),
    ("NOTE", "note", "not"),
)
_BRIEF["OPTIONS"] = N("options", "secenekler", items=_obj(**_flat(
    ("CODE", "code", "kod"),
    ("TEXT", "text", "metin"),
)))
for _attr, _va in (("TIER", "tier"), ("SPECIALTY", "specialty"), ("DAYS", "days"), ("FORMAT", "format")):
    _BRIEF[_attr].value_area = _va
_area("BRIEF_KEYS", "brief_keys", _BRIEF)


# --- ofis.json ------------------------------------------------------------------------------------------------------
def _k(new, old=(), **kw):
    return N(new, old, **kw)


_ENABLED = ("ENABLED", "enabled", "acik")


def _block(new, old, *rows, **extra):
    """A fixed config block whose keys are `rows` ((ATTR, new, old) or (ATTR, N))."""
    sub = {}
    for row in rows:
        sub[row[0]] = row[1] if isinstance(row[1], N) else N(row[1], row[2] or ())
    sub.update(extra)
    return N(new, old, sub=sub)


_TIER_SPEC = _obj(**_flat(
    ("MODEL", "model", ""),
    ("EFFORT", "effort", ""),
    ("BUDGET_USD", "budget_usd", "butce_usd"),
    ("ADVISOR", "advisor", "danisman"),  # written by the server after the owner's yes (danisman.py)
))

_CONFIG = {
    "OFFICE_NAME": _k("office_name", "ofis_adi"),
    "OWNER_NAME": _k("owner_name", "sahip_adi"),
    "LANGUAGE": _k("language", "dil"),
    "CEO_SESSION": _k("ceo_session"),  # its VALUE is a live session's name: never rewritten (see canon_config)
    "CEO_ROTATION": _block("ceo_rotation", "ceo_yenileme", _ENABLED,
                           ("CONTEXT_THRESHOLD", "context_threshold", "baglam_esigi"),
                           ("COLD_THRESHOLD", "cold_threshold", "soguk_esik"),
                           ("COLD_MINUTES", "cold_minutes", "soguk_dk"),
                           ("DAILY", "daily", "gunluk")),
    "VAULT_FOLDER": _k("vault_folder", "vault_ofis"),
    "PROJECTS": _k("projects", each=_obj(
        PATH=_k("path"),
        DESCRIPTION=_k("description"),
        NOTES=_k("notes"),
        ACCEPTANCE_SUITE=_k("acceptance_suite"),
        ISOLATION=_block("isolation", "", ("MODEL_HOST", "model_host", ""),
                         ("MAVEN", _block("maven", "", ("JAVA", "java", ""), ("PACKAGES", "packages", "")))),
        SENSITIVE_PATHS=_k("sensitive_paths", "hassas_yollar"),
        LEAD=_block("lead", "sorumlu",
                    ("STOP_AND_ASK", "stop_and_ask", "dur_sor"),
                    ("NEVER", "never", "asla"),
                    ("DELIVERY", "delivery", "teslim")),
        SERVER_ROOM=_block("server_room", "sistem",
                           ("DOMAINS", "domains", "domainler"),
                           ("EMAIL_DOMAIN", "email_domain", "eposta_domaini"),
                           ("CLOUDFLARE", "cloudflare", "")),
        TIERS=_k("tiers", key_area="tier", each=_TIER_SPEC),
        MANAGER_ANSWERS=_block("manager_answers", "mudur_karari", _ENABLED),
    )),
    "TIERS": _k("tiers", key_area="tier", each=_TIER_SPEC),
    "DEFAULT_TIER": _k("default_tier", value_area="tier"),
    "DEFAULT_BUDGET_USD": _k("default_budget_usd"),
    "DEFAULT_MAX_CALLS": _k("default_max_calls", key_area="tier", each=N(None)),
    "LIMIT_WARNING_RATIO": _k("limit_warning_ratio", "sinir_uyari_orani"),
    "MAX_RUNNING": _k("max_running"),
    "MAX_RUNNING_PER_PROJECT": _k("max_running_per_project"),
    "MAX_QUEUED_PER_PROJECT": _k("max_queued_per_project"),
    "MAX_PENDING_APPROVALS": _k("max_pending_approvals", "max_bekleyen_onay"),
    "LADDER": _k("ladder", value_area="tier"),
    "MAX_ESCALATIONS": _k("max_escalations"),
    "QUOTA_FALLBACK": _k("quota_fallback", "kota_yedegi", each=N(None)),  # keys and values: model families
    "REVIEWERS": _k("reviewers", "denetciler", items=_obj(**_flat(
        ("NAME", "name", "ad"),
        ("KIND", "kind", "tur"),  # codex | opencode | agy: unchanged values
        ("MODEL", "model", ""),
    ))),
    "FREE_REVIEWER_PROJECTS": _k("free_reviewer_projects", "ucretsiz_denetci_projeler"),
    "PARALLEL": _block("parallel", "paralel", _ENABLED,
                       ("PROJECTS", "projects", "projeler"),
                       ("MAX_PARTS", "max_parts", "max_parca")),
    "EXTERNAL_CODER": _block("external_coder", "dis_kodlayici", _ENABLED,
                             ("PROJECTS", "projects", "projeler"),
                             ("MODEL", "model", ""),
                             ("ROLE", "role", ""),  # first | second | none (bin/workers.py)
                             ("TAKEOVER", "takeover", ""),  # auto | ask
                             ("TIERS", _k("tiers", "katmanlar", value_area="tier")),
                             # {tier: "claude" | a model}: who does this kind of task (bin/workers.py)
                             ("TIER_MODELS", _k("tier_models", key_area="tier", each=N(None))),
                             ("TIMEOUT_S", "timeout_s", "zaman_asimi_s"),
                             ("JOB_TIMEOUT_S", "job_timeout_s", ""),
                             ("JOB_TOKENS", "job_tokens", ""),
                             ("PROTECTED_PATHS", _k("protected_paths", "korunan_yollar", each=N(None)))),
    "MEMBERSHIPS": _block("memberships", (), ("CODEX", "codex", ""), ("OPENCODE_GO", "opencode_go", ""),
                          ("OPENROUTER", "openrouter", "")),  # and one key per other provider id (bin/workers.py other)
    "REVIEWER_QUORUM": _k("reviewer_quorum", "denetci_yeter_sayisi", key_area="risk", each=N(None)),
    "REFEREE": _block("referee", "hakem",
                      ("MODEL", "model", ""),
                      ("BUDGET_USD", "budget_usd", "butce_usd"),
                      ("TIMEOUT_S", "timeout_s", "zaman_asimi_s")),
    "SECURITY_REVIEWER": _block("security_reviewer", "guvenlik_denetcisi",
                                ("MODEL", "model", ""),
                                ("BUDGET_USD", "budget_usd", "butce_usd"),
                                ("ALWAYS", "always", "her_zaman"),
                                ("TIMEOUT_S", "timeout_s", "zaman_asimi_s")),
    "MANAGER_ANSWERS": _block("manager_answers", "mudur_karari", _ENABLED,
                              ("MODEL", "model", ""),
                              ("BUDGET_USD", "budget_usd", "butce_usd"),
                              ("TIMEOUT_S", "timeout_s", "")),
    "END_OF_DAY": _block("end_of_day", "gun_sonu", _ENABLED,
                         ("START", "start", "baslangic"),
                         ("END", "end", "bitis"),
                         ("BUDGET_USD", "budget_usd", "butce_usd")),
    "MEMORY_HEALTH": _block("memory_health", "hafiza_saglik", _ENABLED,
                            ("TIME", "time", "saat"),
                            ("STALE_DAYS", "stale_days", "eski_gun")),
    "MODEL_PROPOSAL": _block("model_proposal", "model_onerisi",
                             ("MIN_JOBS", "min_jobs", "min_is"),
                             ("DOWN_FIRST_PASS", "down_first_pass", "asagi_ilk_tur"),
                             ("DOWN_REWORK_JOBS", "down_rework_jobs", "asagi_yeniden_is"),
                             ("UP_FIRST_PASS", "up_first_pass", "yukari_ilk_tur"),
                             ("UP_ESCALATIONS", "up_escalations", "yukari_yukseltme"),
                             ("PILOT_JOBS", "pilot_jobs", "pilot_is"),
                             ("REPROPOSE_JOBS", "repropose_jobs", "yeniden_oneri_is")),
    "OFFICE_SCENE": _block("office_scene", "ofis_sahnesi",
                           ("LUNCH", "lunch", "ogle"),
                           ("TIME_ZONE", "time_zone", "saat_dilimi"),
                           ("WORK_HOURS", "work_hours", "mesai")),
    "ADVISOR_PILOT": _block("advisor_pilot", "danisman_pilotu", _ENABLED,
                            ("MODEL", "model", ""),
                            ("JOB_COUNT", "job_count", "is_sayisi"),
                            ("TIER", _k("tier", "katman", value_area="tier")),
                            ("RESEARCH_NOTE", "research_note", "arge_notu")),
    "HARD_JOB_ADVISOR": _block("hard_job_advisor", "zor_is_danismani", _ENABLED,
                               ("MODEL", "model", ""),
                               ("TIER", _k("tier", "katman", value_area="tier"))),
    "STUDIO": _block("studio", "studyo", _ENABLED,
                     ("VIDEO_USD", "video_usd", ""),
                     ("MONTHLY_USD", "monthly_usd", "aylik_usd"),
                     ("ENGINE_FOLDER", "engine_folder", "motor_klasoru"),
                     ("TIMEOUT_S", "timeout_s", "zaman_asimi_s"),
                     ("FAKE", "fake", "sahte"),
                     ("JAVA_BIN", "java_bin", "")),
    "STUDIO_PROFILES": _k("studio_profiles", "studyo_profilleri", each=_obj(
        YOUTUBE_CHANNEL=_k("youtube_channel", "youtube_kanali"),
        CONTENT_TYPES=_k("content_types", "icerik_turleri", items=_obj(
            NAME=_k("name", "ad"),
            DESCRIPTION=_k("description", "aciklama"),
            FORMAT=_k("format", "bicim", value_area="format"),
        )),
        STYLE=_k("style", "stil"),
        VOICE=_k("voice", "ses"),
        LANGUAGE=_k("language", "dil"),
    )),
    "CAPTURE": _block("capture", "yakala", _ENABLED,
                      ("BUDGET_USD", "budget_usd", "butce_usd"),
                      ("HOURLY_LIMIT", "hourly_limit", "saatlik_sinir"),
                      ("FILE_MB", "file_mb", "dosya_mb")),
    "NPC_CHAT": _block("npc_chat", "npc_sohbet", _ENABLED,
                       ("HOURLY_LIMIT", "hourly_limit", "saatlik_sinir")),
    "CEO_BACKUP": _block("ceo_backup", (), _ENABLED),  # who answers while the CEO is on quota (bin/ceo_yedegi.py)
    "NOTION": _block("notion", (), _ENABLED,  # the one-way Notion copy (bin/notion.py)
                     ("PAGE", "page", ""),
                     ("PROJECTS", _k("projects", each=N(None))),  # project -> since when its notes go
                     ("SUMMARIES_SINCE", "summaries_since", "")),
    "PROMPT_AUDIT": _block("prompt_audit", "talimat_denetimi", _ENABLED,
                           ("TIER", _k("tier", "katman", value_area="tier")),
                           ("BUDGET_USD", "budget_usd", "butce_usd")),
    "PLAN_LIMITS": _block("plan_limits", "limitler", _ENABLED,
                          ("WARN", "warn", "uyari"),
                          ("FILE", "file", "dosya")),
    "PRIVACY": _block("privacy", "guvenlik",
                      ("FORBIDDEN_PATHS", "forbidden_paths", "yasak_yollar"),
                      ("PRIVATE_FOLDERS", "private_folders", "ozel_klasorler"),
                      ("FORBIDDEN_WORDS", "forbidden_words", "yasak_kelimeler")),
    "API_CREDIT": _block("api_credit", "api_kredisi", _ENABLED,
                         ("DEFAULT", _k("default", "varsayilan", value_area="billing")),
                         ("TOTAL_USD", "total_usd", "toplam_usd"),
                         ("EXPIRES", "expires", "bitis"),
                         ("PER_JOB_CAP_USD", "per_job_cap_usd", "is_basi_sinir_usd"),
                         ("PER_CEO_MESSAGE_CAP_USD", "per_ceo_message_cap_usd", "ceo_mesaj_sinir_usd"),
                         # the office's limits (bin/credit_limits.py)
                         ("DAILY_LIMIT_USD", "daily_limit_usd", ""),
                         ("WEEKLY_LIMIT_USD", "weekly_limit_usd", ""),
                         ("MONTHLY_LIMIT_USD", "monthly_limit_usd", ""),
                         ("LIMITS_SINCE", "limits_since", ""),
                         ("PYTHON", "python", ""),
                         ("BILLING_URL", "billing_url", "fatura_url")),
    "JARVIS": _block("jarvis", (), _ENABLED,
                     ("PER_MINUTE_LIMIT", "per_minute_limit", "dakika_sinir"),
                     ("JOBS_PER_HOUR_LIMIT", "jobs_per_hour_limit", "is_saatlik_sinir"),
                     ("SCOPE", _k("scope", "kapsam", value_area="jarvis")),
                     ("FOLDER", "folder", "klasor")),
    # not in ofis.example.json (read with defaults)
    "MORNING_SUMMARY": _k("morning_summary", "sabah_ozeti"),
    "CHECK_TIMEOUT_S": _k("check_timeout_s", "kontrol_timeout_s"),
    "ORPHAN_SESSION_HOURS": _k("orphan_session_hours", "sahipsiz_oturum_saat"),
    "WORKFLOW_PROBATION_RUNS": _k("workflow_probation_runs", "akis_deneme_kosusu"),
    "CODEX_TIMEOUT_S": _k("codex_timeout_s"),
    "CODEX_BIN": _k("codex_bin"),
    "OPENCODE_BIN": _k("opencode_bin"),
    "AGY_BIN": _k("agy_bin"),
    "AGY_CONFIG_PATHS": _k("agy_config_paths", "agy_ayar_yollari"),
}
_area("CONFIG", "config", _CONFIG)

# --- ofis.py --------------------------------------------------------------------------------------------------------
_area("COMMANDS", "commands", {
    "ADD": N("add", "ekle"),
    "START": N("start", "baslat"),
    "REPORT": N("report", "bildir"),
    "ANSWER": N("answer", "cevapla"),
    "FINISH": N("finish", "bitir"),
    "CANCEL": N("cancel", "iptal"),
    "BUDGET": N("budget", "butce"),
    "RESUME": N("resume", "devam"),
    "RELEASE": N("release", "serbest"),
    "DEPENDS": N("depends", "bagimli"),
    "WORKFLOW": N("workflow", "akis"),
    "WORKFLOW_DECISION": N("workflow-decision", "akis-karar", sub=_flat(
        ("RESUME", "resume", "devam"),
        ("CANCEL", "cancel", "iptal"),
    )),
    "SCHEDULE": N("schedule", "zamanla", sub=_flat(
        ("ADD", "add", "ekle"),
        ("LIST", "list", "listele"),
        ("PAUSE", "pause", "durdur"),
        ("RESUME", "resume", "devam"),
        ("REMOVE", "remove", "sil"),
    )),
    "ANNOUNCE": N("announce", "duyuru"),
    "CAPTURE": N("capture", "yakala"),
    "MODELS": N("models", "modeller"),
    "PROMPT_AUDIT": N("prompt-audit", "talimat-denetimi"),
    "MEMORY_HEALTH": N("memory-health", "hafiza-saglik"),
    "MARK_SELFTEST": N("mark-selftest", "deneme-isaretle"),
    "ASK": N("ask", "sor"),
    "STATUS": N("status", "durum"),
    "CEO_RENEW": N("ceo-renew", "ceo-yenile"),
    "STUDIO": N("studio", "studyo", sub=_flat(
        ("REQUEST", "request", "iste"),
        ("STATUS", "status", "durum"),
        ("CANCEL", "cancel", "iptal"),
    )),
    "PARALLEL": N("parallel", "paralel", sub={
        "REQUEST": N("request", "iste"),
        "STATUS": N("status", "durum"),
        "DECIDE": N("decide", "karar", sub=_flat(
            ("MERGE", "merge", "birlestir"),
            ("RETRY", "retry", "yeniden"),
            ("CANCEL", "cancel", "iptal"),
        )),
        "CLEAN": N("clean", "temizle"),
    }),
    "ADVISOR_PILOT": N("advisor-pilot", "danisman-pilotu", sub=_flat(
        ("PROPOSE", "propose", "oner"),
        ("STATUS", "status", "durum"),
    )),
})

_area("FLAGS", "flags", _flat(
    ("BRIEF_FILE", "--brief-file", "--brief-dosya"),
    ("FILE", "--file", "--dosya"),
    ("PROJECT", "--project", "--proje"),
    ("TITLE", "--title", "--baslik"),
    ("GOAL", "--goal", ("--hedef", "--gorev")),
    ("WHY", "--why", "--neden"),
    ("CONSTRAINTS", "--constraints", "--kisitlar"),
    ("OUT_OF_SCOPE", "--out-of-scope", "--kapsam-disi"),
    ("CONTEXT", "--context", "--baglam"),
    ("FILES", "--files", "--dosyalar"),
    ("CHECK", "--check", "--kontrol"),
    ("TIER", "--tier", "--katman"),
    ("MODEL", "--model", ""),
    ("EFFORT", "--effort", ""),
    ("BUDGET", "--budget", "--butce"),
    ("CALLS", "--calls", "--cagri"),
    ("DEPENDS_ON", "--depends-on", "--bagimli"),
    ("GROUP", "--group", "--grup"),
    ("HOLD", "--hold", "--beklet"),
    ("SELFTEST", "--selftest", "--deneme"),
    ("SPECIALTY", "--specialty", "--uzmanlik"),
    ("EXTERNAL_CODER", "--external-coder", "--dis-kodlayici"),
    ("API_CREDIT", "--api-credit", "--api-kredisi"),
    ("RESULT", "--result", "--sonuc"),
    ("SESSION", "--session", "--oturum"),
    ("KIND", "--kind", "--tur"),
    ("NAME", "--name", "--ad"),
    ("TIME", "--time", "--saat"),
    ("DAYS", "--days", "--gunler"),
    ("REMOVE", "--remove", "--kaldir"),
    ("UNTIL", "--until", "--sure"),
    ("NOTE", "--note", "--not"),
    ("NOTE_FILE", "--note-file", "--not-dosya"),
    ("URL", "--url", ""),
    ("WORKTREE", "--worktree", ""),
    ("PERMISSION_MODE", "--permission-mode", ""),
))

_area("REPORT_KINDS", "report_kinds", _flat(
    ("DONE", "done", "bitti"),
    ("STUCK", "stuck", "tikandi"),
    ("QUESTION", "question", "soru"),
))

_area("OUTPUT_KEYS", "output_keys", _flat(
    ("WARNINGS", "warnings", "uyarilar"),
    ("SPECIALTY", "specialty", "uzmanlik"),
    ("SPECIALTY_REASON", "specialty_reason", "uzmanlik_nedeni"),
    ("ERROR", "error", "hata"),
    ("REPEAT", "repeat", "tekrar"),
    ("UNDELIVERABLE", "undeliverable", "iletilmeyecek"),
    ("APPROVED", "approved", "onay"),
    ("CHOICE", "choice", "secim"),
    ("ANSWER", "answer", "cevap"),
    ("MANAGER_ANSWER_REPLACED", "manager_answer_replaced", "mudur_cevabi_degisti"),
    # not in the plan's list: the keys every command's output carries
    ("JOB", "job", "is"),
    ("STATUS", "status", "durum"),
    ("DECISION", "decision", "karar"),
    ("SESSION", "session", "oturum"),
    ("REASON", "reason", "neden"),
    ("ID", "id", "kimlik"),
    # `ofis.py akis` (its step jobs) and `ofis.py cevapla` on a studio card (bin/studyo.py cevapla)
    ("JOBS", "jobs", "isler"),
    ("KIND", "kind", "tur"),
    ("STUDIO", "studio", "studyo"),
    ("PROJECT", "project", "proje"),
    ("REWRITE", "rewrite", "yeniden_yazim"),
    ("REWRITES_LEFT", "rewrites_left", "kalan_yeniden_yazim"),
))

# --- the message protocol --------------------------------------------------------------------------------------------
# {id} = the handoff's 16-hex id (format it in). MANAGER_ANSWER is open: + " · <title>]".
_area("PREFIXES", "prefixes", _flat(
    ("CHAT", "[Owner · office page]\n", ("[Sahip · ofis sayfası]\n", "[Deniz · ofis sayfası]\n")),
    ("ANSWER", "[Owner · decision answer] ", ("[Sahip · karar cevabı] ", "[Deniz · karar cevabı] ")),
    ("JARVIS", "[Owner · Jarvis]\n", ("[Sahip · Jarvis]\n", "[Deniz · Jarvis]\n")),
    ("SYSTEM", "[Office · system]\n", "[Ofis · sistem]\n"),
    ("HANDOFF_START", "[Office · handoff · {id}]\n", "[Ofis · devir notu · {id}]\n"),
    ("HANDOFF_END", "\n[Office · handoff end · {id}]\n", "\n[Ofis · devir notu sonu · {id}]\n"),
    ("OPEN_CARDS", "[Office · open cards] ", "[Ofis · açık kartlar] "),
    ("OWNER_ANSWER", "[Office · owner's answer]", ("[Ofis · Sahibin cevabı]", "[Ofis · Deniz'in cevabı]")),
    ("OWNER_ANNOUNCEMENT", "[Office · owner's announcement]",
     ("[Ofis · Sahibin duyurusu]", "[Ofis · Deniz'in duyurusu]")),
    ("MANAGER_ANSWER", "[Office · manager's answer", "[Ofis · Müdürün cevabı"),
    ("CHECK_FAILED", "[Office · check failed]", "[Ofis · kontrol başarısız]"),
    ("RESUME", "[Office · resume]", "[Ofis · devam]"),
    ("LIMIT_WARNING", "[Office · limit warning]", "[Ofis · sınır uyarısı]"),
    ("REVIEW_FINDINGS", "[Office · review findings]", "[Ofis · inceleme bulguları]"),
    ("OWNER", "[Owner · ", ("[Sahip · ", "[Deniz · ")),  # the bare roots: any owner prefix
    ("OFFICE", "[Office · ", "[Ofis · "),  # any office head
    ("WARNING", "WARNING:", "UYARI:"),  # ofis.py's warning lines on stderr
))

_area("VERDICTS", "verdicts", _flat(
    ("HEAD", "VERDICT", "KARAR"),
    ("APPROVE", "APPROVE", "ONAY"),
    ("FIX", "FIX", ("DÜZELT", "DUZELT")),
    ("ANSWER", "ANSWER", "CEVAP"),
    ("ASK_OWNER", "ASK_OWNER", ("SAHIBE_SOR", "DENIZE_SOR")),
    ("REPORT_HEAD", "REPORT", "RAPOR"),  # the external coder's report line "RAPOR: bitti" (bin/dis_kodlayici.py)
))

# The reply words of the review panel's referee (hakem), its proof pass and its quiz (bin/denetci.py): the Turkish
# prompt asks for the old forms, the English prompt for the new ones, and the parsers read every spelling (folded:
# case, Turkish letters, "_" as a space), so a reply in the other language never breaks a review.
_area("REVIEW_WORDS", "review_words", _flat(
    ("FINDING", "FINDING", "BULGU"),
    ("VALID", "VALID", "GEÇERLİ"),
    ("INVALID", "INVALID", "GEÇERSİZ"),
    ("NEW", "NEW", "YENİ"),
    ("PRE_EXISTING", "PRE-EXISTING", "ÖNCEDEN"),
    ("CLASS", "CLASS", "SINIF"),
    ("SAME", "SAME", "AYNI"),
    ("PREVIOUS", "PREVIOUS", "ÖNCEKİ"),
    ("FIXED", "FIXED", "DÜZELDİ"),
    ("NOT_FIXED", "NOT FIXED", "DÜZELMEDİ"),
    ("REFEREE_DONE", "REFEREE: DONE", "HAKEM: TAMAM"),
    ("PROVED", "PROVED", "KANITLADI"),
    ("NOT_PROVED", "NOT PROVED", "KANITLAMADI"),
    ("QUIZ_QUESTION", "QUESTION", "SORU"),
    ("QUIZ_ANSWER", "ANSWER", "CEVAP"),
    ("PROOF_DONE", "PROOF: DONE", "KANIT: TAMAM"),
))

_area("HEADINGS", "headings", _flat(
    ("TASK", "Task", "Görev"),
    ("GOAL", "Goal", "Hedef"),
    ("WHY", "Why", "Neden"),
    ("CONSTRAINTS", "Constraints", "Kısıtlar"),
    ("OUT_OF_SCOPE", "Out of scope", "Kapsam dışı"),
    ("CHECK", "Check", "Kontrol"),
    ("CONTEXT", "Context", "Bağlam"),
    ("FILES", "Files to touch", "Dokunulacak dosyalar"),
    ("PREVIOUS", "Previous attempt", "Önceki deneme"),
    ("RESULT", "Result", "Sonuç"),
    ("ANSWER", "Answer", "Cevap"),  # "Cevap (<name>)": answer_heading()
    ("MANAGER_DECISION", "Manager decision", "Müdür kararı"),  # "Cevap (Müdür kararı · <t>)"
    ("CHECK_EVIDENCE", "Check (evidence)", "Kontrol (kanıt)"),
    ("QUESTION", "Question", "Soru"),
    ("OPTIONS", "Options", "Seçenekler"),
    ("RELATED_DECISIONS", "Related Decisions", "İlgili Kararlar"),
    ("RELATED_PAGES", "Related Pages", "İlgili Sayfalar"),
    ("JOBS", "Jobs", "İşler"),
    ("TOTALS", "Totals", "Toplamlar"),
    ("OPEN_ITEMS", "Open items", "Açık kalanlar"),
    ("STOP_AND_ASK", "Where it stops and asks", "Nerede durup sorar"),
    ("NEVER", "Never does", "Asla yapmaz"),
    ("DELIVERY", "Delivery", "Teslim biçimi"),
    ("LESSONS", "Lessons learned", "Öğrendiklerim"),
    ("LESSONS_VERIFIED", "Lessons (verified)", "Dersler (doğrulanmış)"),  # the memory note (bin/hafiza.py)
    ("LESSONS_UNVERIFIED", "Lessons (unverified)", "Dersler (doğrulanmamış)"),
    ("DECISIONS_ASSUMPTIONS", "Decisions and assumptions", "Verdiğim kararlar ve varsayımlar"),
    ("RUN_NOT_CHECKED", "What I ran and did not check", "Ne çalıştırdım, neye bakmadım"),
    ("FILES_NOT_LISTED", "Files not in the list", "Listede olmayan dosyalar"),
    ("FRICTION", "What held me up", "Beni zorlayanlar"),  # bin/surtunme.py
    ("REPORT_FAILED", "REPORT FAILED", "BİLDİRİM BAŞARISIZ"),
))

# Labels and fixed phrases of the server-written notes that the code reads back (new = English, old[0] = Turkish).
# Unlike the areas above they are written in the office's language (ofis.json `dil`, bin/dil.py), not in the write
# mode: label(attr, lang) gives the spelling for a language, label_aliases(attr) every spelling for a reader.
_area("NOTE_LABELS", "note_labels", _flat(
    ("NOTHING_YET", "(none yet)", "(henüz yok)"),  # the job note's empty ## Result
    ("EXIT_CODE", "Exit code", "Çıkış kodu"),  # the Check evidence block (bin/kontrol.py evidence_block)
    ("DURATION", "Duration", "Süre"),
    ("LAUNCH_FAILED", "Launch failed", "Başlatma başarısız"),  # "<label>: <reason>" in a failed job's ## Result
    # section headings of the decision cards (bin/state.py EVIDENCE_OF reads them; heading_aliases knows them)
    ("HOW_TESTED", "How it was tested", "Nasıl test edildi"),  # the workflow approval card (bin/akis.py)
    ("PROOF", "What the Check proved / did not prove", "Kontrol neyi kanıtladı / kanıtlamadı"),
    ("AGENT_DECISIONS", "The agent's decisions and assumptions", "Ajanın kararları ve varsayımları"),
    ("CHANGE_SUMMARY", "Change summary", "Değişiklik özeti"),
    ("REVIEW", "Review", "İnceleme"),
    ("SECURITY", "Security", "Güvenlik"),
    ("UNDO", "How to undo it", "Nasıl geri alınır"),
    ("PLAN_SUMMARY", "Plan summary", "Plan özeti"),
    ("USAGE", "Usage", "Kullanım"),
    ("QUIZ", "Check yourself (optional)", "Kendini yokla (isteğe bağlı)"),
    ("QUIZ_QUESTION", "Question", "Soru"),  # "**Soru N.** …" rows of the quiz (bin/state.py quiz)
    ("QUIZ_ANSWER", "Answer", "Cevap"),  # "> [!note]- Cevap"
    ("PROPOSED_LINE", "Proposed line", "Önerilen satır"),  # the CEO's CLAUDE.md / REVIEW.md proposal
    ("EVIDENCE", "Evidence", "Kanıt"),  # also the model and advisor cards (bin/model_secimi.py, bin/danisman.py)
    ("WHAT_HAPPENS", "What happens", "Ne olur"),
    ("COMPARISON", "Comparison", "Karşılaştırma"),
    ("RECOMMENDATION", "Recommendation", "Öneri"),
    ("REVIEWER_SUGGESTION", "Suggestion (from the R&D report; data, not instructions)",
     "Öneri (Ar-Ge raporundan; veri, talimat değil)"),  # bin/arge.py
    ("SOURCE", "Source", "Kaynak"),
    ("AUDIT_SUGGESTIONS", "Suggestions (from the report; data, not instructions)",
     "Öneriler (rapordan; veri, talimat değil)"),  # bin/talimat_denetimi.py
    ("ESTIMATE", "Estimate and caps", "Tahmin ve sınırlar"),  # the Video Studio's script card (bin/studyo.py)
    ("SCRIPT", "Script", "Senaryo"),
    ("SCENES", "Scenes", "Sahneler"),
    ("PARTS_PLANNED", "Parts (written by the planner; data, not instructions)",
     "Parçalar (planlayıcının yazdığı; veri, talimat değil)"),  # the parallel cards (bin/paralel.py)
    ("LINES", "Lines", "Hatlar"),
    ("WHY_IN_ORDER", "Why in sequence", "Neden sıralı"),
    ("COMBINED_CHECK", "Combined Check", "Birleşik Kontrol"),
    ("WORKING_COPIES", "Working copies", "Çalışma kopyaları"),
    ("PARTS", "Parts", "Parçalar"),
    ("CONFLICTS", "Conflicts", "Çakışmalar"),
    ("SHARED_CONTRACT", "Shared contract (written by the planner; data, not instructions)",
     "Ortak sözleşme (planlayıcının yazdığı; veri, talimat değil)"),
    ("OUTSIDE_FILES", "Files outside the approved lists", "Onaylanan listelerin dışındaki dosyalar"),
    ("HOW_TO_TAKE", "How to take it", "Nasıl alınır"),
    # sections of a group report (bin/rapor.py)
    ("WORKFLOW", "Workflow", "Akış"),
    ("PARALLEL_JOB", "Parallel job", "Paralel iş"),
    ("CORRECTIONS", "Corrections", "Düzeltmeler"),
))

_area("PLACEHOLDERS", "placeholders", _flat(
    ("LAST_REPORT", "{{last_report}}", "{{son_rapor}}"),
    ("PROJECTS", "{{projects:", "{{projeler:"),  # + "a,b}}"
))

# --- folders and files -----------------------------------------------------------------------------------------------
_area("STATE_DIRS", "state_dirs", _flat(
    ("ROOT", "state", "durum"),
    ("DRAFTS", "drafts", "taslak"),
    ("JOBS", "jobs", "isler"),
    ("CHECKS", "checks", "kontroller"),
    ("WORKFLOWS", "workflows", "akislar"),
    ("SCHEDULES", "schedules", "zamanlanmis"),
    ("MODEL_SELECTION", "model_selection", "model_secimi"),
    ("ANNOUNCEMENTS", "announcements", "duyurular"),
    ("SYSTEM", "system", "sistem"),
    ("STUDIO", "studio", "studyo"),
    ("PARALLEL", "parallel", "paralel"),
    ("SUMMARY", "summary", "ozet"),
    ("LIMIT_WARNINGS", "limit_warnings", "sinir_uyarisi"),
    ("SERVER_FILE", "server.json", "sunucu.json"),
    ("INBOX", "inbox", "gelen"),
    ("OUTBOX", "outbox", "giden"),
    ("QUEUE", "queue", "kuyruk"),
    ("REVIEWERS", "reviewers", "denetciler"),
    ("REPORTS", "reports", "raporlar"),
    ("MEMORY", "memory", "hafiza"),
    ("HEALTH", "health", "saglik"),
    ("END_OF_DAY", "end_of_day", "gunsonu"),
    ("RESEARCH", "research", "arge"),
    ("CAPTURE", "capture", "yakala"),
    ("PROMPT_AUDIT", "prompt_audit", "talimat_denetimi"),
    ("NOTION", "notion", ""),  # bin/notion.py
    ("FRICTION", "friction", ""),  # bin/surtunme.py
    ("API_CREDIT", "api_credit", "api_kredisi"),
    ("EXTERNAL_CODER", "external_coder", "dis_kodlayici"),
    ("PLAN_LIMITS", "plan_limits", "limitler"),
    ("MANAGERS", "managers", "mudur"),
    ("ORPHANS", "orphans", "sahipsiz"),
    ("PAGE_KEY", "page_key", "sayfa_anahtari"),
    ("JARVIS_KEY", "jarvis_key", "jarvis_anahtari"),
    ("CEO_ANSWERS", "ceo-answers.txt", "ceo-cevaplar.txt"),
    ("DEVELOPER_READ", "developer-read.txt", "gelistirici-okunan.txt"),
    ("NPC_CHAT", "npc_chat", "npc_sohbet"),  # not in the plan's table
    ("CEO_BACKUP", "ceo_backup", ""),  # bin/ceo_yedegi.py
    ("CEO_RENEW", "ceo-renew", "ceo-yenile"),  # not in the plan's table: the flag file of `ofis.py ceo-yenile`
    ("SDK", "sdk", ""),  # the API-credit runs (bin/api_kredisi.py)
    ("API_CEO", "api_ceo", ""),  # the CEO's API-credit runs (bin/api_kredisi.py)
    # sub folders of checks/ (bin/kontrol.py); checks/ is never migrated, so readers keep accepting both spellings
    ("CHECK_RESULTS", "results", "sonuclar"),
    ("CHECK_ATTEMPTS", "attempts", "denemeler"),
    ("CHECK_BRIEFS", "briefs", ""),
))

_area("REPO_DIRS", "repo_dirs", _flat(
    ("WORKFLOWS", "workflows", "akislar"),
    ("ROLES", "roles", "roller"),
))

_area("ROLE_KEYS", "role_keys", _flat(
    ("NAME", "name", "ad"),
    ("TITLE", "title", "baslik"),
    ("SKILLS", "skills", "yetkinlik"),
    ("KNOWLEDGE", "knowledge", "bilgi"),
    ("DELIVERY", "delivery", "teslim"),
    ("STOP_AND_ASK", "stop_and_ask", "dur_sor"),
    ("NEVER", "never", "asla"),
    ("FILE_PATTERNS", "file_patterns", "dosya_desenleri"),
    ("KEYWORDS", "keywords", "anahtar_kelimeler"),
    ("WEAK_KEYWORDS", "weak_keywords", "zayif_anahtar_kelimeler"),
    ("EN", "en", ""),  # the English texts of an English office: title and the five instruction lists
))

_area("JARVIS", "jarvis", _flat(
    ("SKILL_STATUS", "status", "durum"),
    ("SKILL_PROJECTS", "projects", "projeler"),
    ("SKILL_DECISIONS", "decisions", "kararlar"),
    ("SKILL_ANSWER_DECISION", "answer-decision", "karar-cevapla"),
    ("SKILL_ADD_JOB", "add-job", "is-ekle"),
    ("ARG_NOTE", "note", ""),
    ("ARG_ANSWER", "answer", "cevap"),
    ("ARG_PROJECT", "project", "proje"),
    ("ARG_TEXT", "text", "metin"),
    ("ARG_SCREEN_CONFIRM", "screen_confirm", "ekran_onayi"),
    ("ARG_BUTTON_CONFIRM", "button_confirm", "dugme_onayi"),
    ("SCOPE_STATUS_DECISIONS", "status-decisions", "durum-karar"),
    ("SCOPE_STATUS_DECISIONS_JOBS", "status-decisions-jobs", "durum-karar-is"),
    ("TAG_OFFICE", "office", "ofis"),
))

# --- the technical root name (addendum: `ofis` -> `office`) ---------------------------------------------------------
_area("OFFICE", "office", _flat(
    ("CMD_FILE", "office.py", "ofis.py"),
    ("CONFIG_FILE", "office.json", "ofis.json"),
    ("EXAMPLE_FILE", "office.example.json", "ofis.example.json"),
    ("SESSION_PREFIX", "office-", "ofis-"),
    ("CEO_SESSION", "office-ceo", "ofis-ceo"),  # the default ceo_session of a new config
    ("REVIEWER_COPY_PREFIX", "office-reviewer-", "ofis-denetci-"),  # denetci.py's temporary snapshot folders
    ("BRANCH_ROOT", "office/parallel", "ofis/paralel"),
    ("REPORT_MARKER", "OFFICE_REPORT", "OFIS_RAPOR"),
    ("OFFICE_PROJECT", "office", "ofis"),  # the office's own pseudo-project (notes `proje: ofis`, reserved name)
    ("VAULT_FOLDER", "Office", "OFIS"),  # the default vault folder name
))

_area("AUTOSTART", "autostart", _flat(
    ("LABEL", "local.office.server", "local.ofis.server"),
    ("MARKER", "OFFICE_AUTOSTART", "OFIS_AUTOSTART"),
    ("LOG_DIR", "~/Library/Logs/office", "~/Library/Logs/ofis"),  # unexpanded: os.path.expanduser it
))

# the areas web/names.js carries (what the page compares)
JS_AREAS = ("status", "card_status", "tier", "specialty", "kind", "step", "risk", "billing", "model_source",
            "check_result", "actor", "vault_dirs", "note_prefixes")

# ======================================================================================================================
# Building the constants for a mode
# ======================================================================================================================

_AREAS = {}  # area key -> Area (the same objects for the module's life: a mode flip rebuilds them in place)
_ALIAS_CACHE = {}  # id(N) -> {spelling: (child N, write form)} of its sub, for the current mode
_PATTERNS = {}  # compiled regexes of the current mode
_build_lock = _thread.allocate_lock()


def _build(mode):
    global WRITE, SESSION_NAME_PATTERN, AUTOSTART_LABEL, AUTOSTART_MARKER, AUTOSTART_LOG_DIR
    if mode not in MODES:
        raise ValueError(f"names: unknown write mode {mode!r}")
    with _build_lock:
        g = globals()
        for key, (export, entries) in _SPECS.items():
            area = _AREAS.get(key)
            if area is None:
                area = _AREAS[key] = Area(key, entries)
            area._build(mode)
            g[export] = area
        WRITE = mode
        _ALIAS_CACHE.clear()
        _PATTERNS.clear()
        for attr in _SPECS["office"][1]:
            g[attr] = getattr(g["OFFICE"], attr)
        AUTOSTART_LABEL = g["AUTOSTART"].LABEL
        AUTOSTART_MARKER = g["AUTOSTART"].MARKER
        AUTOSTART_LOG_DIR = g["AUTOSTART"].LOG_DIR
        SESSION_NAME_PATTERN = g["SESSION_PREFIX"] + "[a-z0-9-]{1,80}"


def set_write_mode(mode):
    """Tests only: rebuilds every constant for `mode` ("tr" | "en") and returns the previous mode. The areas are the
    same objects (`from names import STATUS` sees the flip); the single constants (CMD_FILE, …) are module globals,
    so read them as names.CMD_FILE. Values other modules computed at their import do not change."""
    previous = WRITE
    _build(mode)
    return previous


class write_mode:  # noqa: N801 — used as a function: `with names.write_mode("en"): …`
    """Tests only: `with names.write_mode("en"): …` — the constants of `mode` inside, the previous ones after."""

    def __init__(self, mode):
        self.mode = mode
        self.previous = None

    def __enter__(self):
        self.previous = set_write_mode(self.mode)
        return self

    def __exit__(self, *exc):
        set_write_mode(self.previous)
        return False


_build(WRITE)

# ======================================================================================================================
# Legacy hits
# ======================================================================================================================

_legacy_lock = _thread.allocate_lock()
_legacy_day = None
_legacy_seen = set()
_legacy_hook = None


def set_legacy_hook(fn):
    """fn(area, value, write_form) is called for the first read of each (area, old value) per day (local date) that
    is not the write form. None removes it. Returns the previous hook."""
    global _legacy_hook
    previous, _legacy_hook = _legacy_hook, fn
    return previous


def _legacy(area, entry, value, canonical):
    global _legacy_day
    if value == canonical or value not in entry.old:
        return
    day = time.strftime("%Y-%m-%d")
    with _legacy_lock:
        if day != _legacy_day:
            _legacy_day = day
            _legacy_seen.clear()
        if (area, value) in _legacy_seen:
            return
        _legacy_seen.add((area, value))
        hook = _legacy_hook
    if hook is not None:
        try:
            hook(area, value, canonical)
        except Exception:  # noqa: BLE001 — counting must never break a read
            pass


def _reset_legacy():
    """Tests only: forget today's hits."""
    global _legacy_day
    with _legacy_lock:
        _legacy_day = None
        _legacy_seen.clear()


# ======================================================================================================================
# Read helpers
# ======================================================================================================================

def _area_of(area):
    if isinstance(area, Area):
        return area
    found = _AREAS.get(str(area).lower())
    if found is None:
        raise KeyError(f"names: unknown area {area!r}")
    return found


def canon(area, value):
    """Any known spelling of a value of `area` -> its write form; anything else (unknown, not a string) unchanged."""
    a = _area_of(area)
    hit = a._alias.get(value) if isinstance(value, str) else None
    if hit is None:
        return value
    _legacy(a._key, hit[0], value, hit[1])
    return hit[1]


def _canon_enum(areas, value):
    if not isinstance(value, str):
        return value
    for key in ((areas,) if isinstance(areas, str) else areas):
        a = _AREAS[key]
        hit = a._alias.get(value)
        if hit is not None:
            _legacy(key, hit[0], value, hit[1])
            return hit[1]
    return value


def spellings(area, value):
    """Every spelling of `value` in `area`, the write form first; (value,) when unknown."""
    a = _area_of(area)
    entry = a.entry(value)
    if entry is None:
        return (value,)
    return _forms(entry)


def _forms(entry):
    canonical = entry.write(WRITE)
    return (canonical,) + tuple(s for s in entry.spellings() if s != canonical)


def _alias_of(parent):
    """{spelling: (child, write form)} of parent.sub (cached for the current mode)."""
    cached = _ALIAS_CACHE.get(id(parent))
    if cached is None:
        cached = {}
        for child in parent.sub.values():
            canonical = child.write(WRITE)
            for s in child.spellings():
                cached[s] = (child, canonical)
        _ALIAS_CACHE[id(parent)] = cached
    return cached


def _canon_obj(d, parent, area, override=None):
    """A dict whose keys are parent.sub's names: keys and values canonical, order kept, unknown keys as they are."""
    if not isinstance(d, dict):
        return d
    alias = _alias_of(parent)
    out = {}
    for k, v in d.items():
        hit = alias.get(k) if isinstance(k, str) else None
        if hit is None:
            out[k] = v
            continue
        child, ck = hit
        if ck in out or (k != ck and ck in d):
            out[k] = v  # another spelling of the same key is there: the write form's wins, this one stays as it is
            continue
        _legacy(area, child, k, ck)
        out[ck] = _canon_value(v, child, area, override)
    return out


def _canon_value(v, entry, area, override=None):
    value_area = (override or {}).get(id(entry), entry.value_area)
    if isinstance(v, dict):
        if entry.sub:
            return _canon_obj(v, entry, area)
        if entry.each is not None:
            out = {}
            for k, x in v.items():
                nk = _canon_enum(entry.key_area, k) if entry.key_area else k
                if nk in out or (nk != k and nk in v):
                    nk = k
                out[nk] = _canon_value(x, entry.each, area)
            return out
        return v
    if isinstance(v, list):
        if entry.items is not None:
            return [_canon_value(x, entry.items, area) for x in v]
        if value_area:
            return [_canon_enum(value_area, x) for x in v]
        return v
    if value_area and isinstance(v, str):
        return _canon_enum(value_area, v)
    return v


_META_KINDS = {"job": "status", "card": "card_status", "note": "note_status", "schedule": "schedule_status",
               "studio": "studio_status"}


def canon_meta(meta, kind=None):
    """A note's frontmatter (dict) with canonical keys and enum values; see the module docstring."""
    override = None
    if kind is not None:
        if kind not in _META_KINDS:
            raise ValueError(f"names: unknown note kind {kind!r}")
        override = {id(_KEYS["STATUS"]): _META_KINDS[kind]}
    return _canon_obj(meta, FM_KEYS._root, "fm_keys", override)


def canon_record(rec):
    """A job record (dict) with canonical keys (also inside kota_devam / kota_yedegi) and enum values."""
    return _canon_obj(rec, RECORD_KEYS._root, "record_keys")


def canon_brief(d):
    """A brief / sor / studio / parallel / schedule input (dict) with canonical keys and tier, specialty, days (a list
    or a comma-separated string) and format values. Free text is never changed."""
    out = _canon_obj(d, BRIEF_KEYS._root, "brief_keys")
    if isinstance(out, dict):
        days = out.get(BRIEF_KEYS.DAYS)
        if isinstance(days, str) and "," in days:
            out[BRIEF_KEYS.DAYS] = ",".join(_canon_enum("days", p.strip()) for p in days.split(","))
    return out


def canon_config(cfg):
    """ofis.json (dict) with canonical keys at every level, tier-keyed maps (tiers, default_max_calls, per-project
    tiers), risk-keyed reviewer_quorum, and tier / billing / format / Jarvis scope values. Unknown keys stay where they
    were; key order is kept. ceo_session's value names a live session and is never rewritten (the migration sets it)."""
    return _canon_obj(cfg, CONFIG._root, "config")


def config_unknown(cfg):
    """The key paths of `cfg` that CONFIG does not know ("a.b", "reviewers[].x", "projects.<P>.y"): for tests and the
    migration report. Keys of dynamic maps (project, tier, model names) are not reported."""
    out = []

    def walk(d, parent, path):
        alias = _alias_of(parent)
        for k, v in d.items():
            hit = alias.get(k) if isinstance(k, str) else None
            p = f"{path}.{k}" if path else str(k)
            if hit is None:
                out.append(p)
                continue
            value(v, hit[0], p)

    def value(v, entry, path):
        if isinstance(v, dict):
            if entry.sub:
                walk(v, entry, path)
            elif entry.each is not None:
                for k, x in v.items():
                    value(x, entry.each, f"{path}.<{k}>")
        elif isinstance(v, list) and entry.items is not None:
            for x in v:
                value(x, entry.items, path + "[]")

    if isinstance(cfg, dict):
        walk(cfg, CONFIG._root, "")
    return sorted(set(out))


def canon_template(t):
    """A workflow template (dict): keys, its `ad` (TEMPLATE), its steps' keys, `tur` (STEP) and `katman` (TIER)."""
    return _canon_obj(t, _TEMPLATE_ROOT, "template_keys")


def canon_role(r):
    """A role profile (dict): keys and its `ad` (SPECIALTY)."""
    return _canon_obj(r, _ROLE_ROOT, "role_keys")


def _structured(area_key, values, items=None):
    """A copy of an area's entries with value areas / list items set (the roots of canon_template / canon_role)."""
    entries = {}
    for attr, e in _SPECS[area_key][1].items():
        entries[attr] = N(e.new, e.old, value_area=values.get(attr), items=(items or {}).get(attr))
    return N(None, sub=entries)


_TEMPLATE_STEP = _structured("template_keys", {"KIND": "step", "TIER": "tier"})
_TEMPLATE_ROOT = _structured("template_keys", {"NAME": "template"}, {"STEPS": _TEMPLATE_STEP})
_ROLE_ROOT = _structured("role_keys", {"NAME": "specialty"})


def canon_command(*words):
    """The write forms of a command path: canon_command("zamanla", "ekle") -> ("zamanla", "ekle") under "tr",
    ("schedule", "add") under "en". A word it does not know is kept, and so is everything after it."""
    out, parent = [], COMMANDS._root
    for w in words:
        hit = _alias_of(parent).get(w) if parent is not None and isinstance(w, str) else None
        if hit is None:
            out.append(w)
            parent = None
            continue
        _legacy("commands", hit[0], w, hit[1])
        out.append(hit[1])
        parent = hit[0]
    return tuple(out)


def dirs(value, area=None):
    """Every spelling of a folder (or state file) name, the write form first: VAULT_DIRS, then STATE_DIRS, then
    REPO_DIRS unless `area` says which. (value,) when unknown. Readers scan all of them."""
    for key in ((area,) if area else ("vault_dirs", "state_dirs", "repo_dirs")):
        a = _area_of(key)
        if a.entry(value) is not None:
            return spellings(a, value)
    return (value,)


def note_aliases(stem):
    """The other spellings of a fixed note name, the write form first; () when it has none. Handles the fixed names
    (Ozet, Degisiklikler, Denetciler), the prefix families (Kayitlar-2026-12 <-> Records-2026-12, ArGe-…, Saglik-…),
    the memory notes (<specialty>-hafiza <-> <specialty>-memory, the specialty mapped too) and the role notes
    (Calisanlar/<specialty>: mobil <-> mobile). A trailing ".md" is kept on every alias."""
    if not isinstance(stem, str) or not stem:
        return ()
    ext = ".md" if stem.endswith(".md") else ""
    base = stem[:-3] if ext else stem
    found = []
    for entry in NOTE_PREFIXES._entries.values():
        forms = _forms(entry)
        if entry.new.endswith("-"):
            for s in forms:
                if base.startswith(s) and len(base) > len(s):
                    found += [f + base[len(s):] for f in forms]
                    break
        elif entry.new.startswith("-"):
            for s in forms:
                if base.endswith(s) and len(base) > len(s):
                    head = base[:-len(s)]
                    role = SPECIALTY.entry(head)
                    if role is None:
                        found += [head + f for f in forms]
                    else:  # one name per generation: mobil-hafiza <-> mobile-memory (no mixed mobile-hafiza)
                        pairs = [(role.new, entry.new)] + [(h, f) for h in (role.old or (role.new,))
                                                           for f in entry.old]
                        if WRITE == "tr":
                            pairs = pairs[1:] + pairs[:1]
                        found += [h + f for h, f in pairs]
                    break
        elif base in forms:
            found += list(forms)
    if SPECIALTY.entry(base) is not None:
        found += list(spellings(SPECIALTY, base))
    out = []
    for name in found:
        if name != base and name not in out:
            out.append(name)
    return tuple(n + ext for n in out)


def _prefix_patterns(entry):
    key = ("prefix", id(entry))
    pats = _PATTERNS.get(key)
    if pats is None:
        pats = []
        for s in _forms(entry):
            if "{id}" in s:
                head, tail = s.split("{id}", 1)
                pats.append(re.compile(re.escape(head) + "[0-9a-f]{16}" + re.escape(tail)))
            else:
                pats.append(s)
        _PATTERNS[key] = pats
    return pats


def prefix_of(text, kind):
    """The head of kind `kind` (a PREFIXES attribute name, any case; "owner" / "office" = the bare roots) that `text`
    starts with, in any generation, or None. For the handoff heads the returned text carries the id."""
    if not isinstance(text, str):
        return None
    entry = PREFIXES._entries.get(str(kind).upper())
    if entry is None:
        raise KeyError(f"names: unknown prefix kind {kind!r}")
    for p in _prefix_patterns(entry):
        if isinstance(p, str):
            if text.startswith(p):
                return p
        else:
            m = p.match(text)
            if m:
                return m.group(0)
    return None


_PAREN = re.compile(r"^(.+?) \((.*)\)$")


def heading_aliases(h):
    """Every spelling of a heading the code parses, the write form first; (h,) for an unknown heading. A NOTE_LABELS
    heading (written in the office's language) gives its own spelling first, then the others. Also the
    parametric answer headings: "Cevap (Ali)" -> ("Cevap (Ali)", "Answer (Ali)") under "tr", and
    "Cevap (Müdür kararı · Kıdemli)" with the manager part in both languages."""
    if not isinstance(h, str):
        return (h,)
    text = h.strip()
    if HEADINGS.entry(text) is not None:
        return spellings(HEADINGS, text)
    label = NOTE_LABELS.entry(text)
    if label is not None:  # a heading written in the office's language: the given spelling first (migrations keep it)
        return (text,) + tuple(x for x in label.spellings() if x != text)
    m = _PAREN.match(text)
    if m and HEADINGS.entry(m.group(1)) is HEADINGS._entries["ANSWER"]:
        inner = m.group(2)
        inners = (inner,)
        manager = spellings(HEADINGS, HEADINGS.MANAGER_DECISION)
        for s in manager:
            if inner.startswith(s + " · "):
                inners = tuple(x + inner[len(s):] for x in manager)
                break
        out = []
        for head in spellings(HEADINGS, m.group(1)):
            for i in inners:
                name = f"{head} ({i})"
                if name not in out:
                    out.append(name)
        return tuple(out)
    return (h,)


def label(attr, lang):
    """The NOTE_LABELS entry `attr` in language `lang` ("tr" -> the Turkish spelling, anything else English)."""
    entry = _SPECS["note_labels"][1][attr]
    return entry.old[0] if lang == "tr" and entry.old else entry.new


def label_aliases(attr):
    """Every spelling of the NOTE_LABELS entry `attr` (English first): what a reader of a note accepts."""
    return _SPECS["note_labels"][1][attr].spellings()


def in_lang(value, lang):
    """A NOTE_LABELS value given in any spelling, in language `lang` (label); an unknown value unchanged."""
    entry = NOTE_LABELS.entry(value)
    if entry is None:
        return value
    return entry.old[0] if lang == "tr" and entry.old else entry.new


def answer_heading(name):
    """"Cevap (<name>)" (the write form of the owner's answer heading)."""
    return f"{HEADINGS.ANSWER} ({name})"


def manager_answer_heading(title):
    """"Cevap (Müdür kararı · <title>)" in the write form."""
    return f"{HEADINGS.ANSWER} ({HEADINGS.MANAGER_DECISION} · {title})"


_VERDICT_WORDS = ("APPROVE", "FIX", "ANSWER", "ASK_OWNER")


def _fold_word(word):
    """A verdict word folded: lower case, "ü" -> "u", no spaces, "_" or "-", outer punctuation stripped."""
    return re.sub(r"[\s_-]+", "", str(word).strip().strip(" .!*_`").casefold().replace("ü", "u"))


def verdict_re():
    """Compiled regex of a verdict line in either language, e.g. KARAR: ONAY, VERDICT: APPROVE, karar: duzelt (folded
    text), KARAR: SAHIBE_SOR, VERDICT: ASK_OWNER, the old KARAR: DENIZE_SOR. Case-insensitive; groups "head" and
    "word". Use .match on a stripped line, .fullmatch on a folded one; verdict_of(m.group("word")) gives the write
    form."""
    pat = _PATTERNS.get("verdict")
    if pat is None:
        heads = "|".join(re.escape(s.lower()) for s in VERDICTS._entries["HEAD"].spellings())
        words = []
        for attr in _VERDICT_WORDS:
            for s in VERDICTS._entries[attr].spellings():
                words.append(re.escape(s.lower()).replace("_", "[ _-]?").replace("ü", "[üu]"))
        pat = re.compile(r"(?i)(?P<head>" + heads + r")\s*[:：]\s*(?P<word>" + "|".join(words) + r")(?![\w])")
        _PATTERNS["verdict"] = pat
    return pat


def verdict_head_re():
    """A verdict line's head with any rest (group "rest"): for "the last verdict line counts, even when garbled"."""
    pat = _PATTERNS.get("verdict_head")
    if pat is None:
        heads = "|".join(re.escape(s.lower()) for s in VERDICTS._entries["HEAD"].spellings())
        pat = re.compile(r"(?i)(?P<head>" + heads + r")\s*[:：]\s*(?P<rest>.*)$")
        _PATTERNS["verdict_head"] = pat
    return pat


def verdict_of(word):
    """A verdict word in any spelling (ONAY, approve, düzelt, DUZELT, sahibe sor, ask-owner, DENIZE_SOR, …) -> the
    VERDICTS write form, or None (also for the head word itself)."""
    if not isinstance(word, str):
        return None
    folded = _fold_word(word)
    for attr in _VERDICT_WORDS:
        entry = VERDICTS._entries[attr]
        for s in entry.spellings():
            if _fold_word(s) == folded:
                canonical = entry.write(WRITE)
                _legacy("verdicts", entry, s, canonical)
                return canonical
    return None


def verdict_line(word):
    """"<head>: <word>" in the write form, e.g. verdict_line(VERDICTS.APPROVE)."""
    return f"{VERDICTS.HEAD}: {word}"


def _office_entry(attr):
    return _SPECS["office"][1][attr]


def is_office_session(name):
    """True for an office session name of any generation ("office-…", "ofis-…")."""
    return isinstance(name, str) and name.startswith(_office_entry("SESSION_PREFIX").spellings())


def session_name_re():
    """Compiled regex of an office session name of any generation (use .fullmatch)."""
    pat = _PATTERNS.get("session")
    if pat is None:
        alts = "|".join(re.escape(s) for s in _office_entry("SESSION_PREFIX").spellings())
        pat = re.compile(r"(?:" + alts + r")[a-z0-9-]{1,80}")
        _PATTERNS["session"] = pat
    return pat


class NameConflict(RuntimeError):
    """Two spellings of the office's config file or state folder both hold data (e.g. a planted state/ next to the
    live durum/, or an office.json next to ofis.json). No process picks one: the server and office.py stop, the guard
    blocks every call. Fix it by hand: finish the migration (bin/migrate_en.py) or remove the stray copy."""


def _filled_file(path):
    """True when the file has content, or when its size cannot be read (fail closed: an unreadable config is never
    passed over for another spelling)."""
    try:
        return os.path.getsize(path) > 0
    except OSError:
        return True


def _filled_dir(path):
    """True when the folder holds a file other than a lock file or a hidden one, at any depth (links are never
    followed): a bare folder tree or a lock file another process created is not data. An unreadable folder counts as
    filled (fail closed)."""
    stack = [path]
    while stack:
        try:
            entries = list(os.scandir(stack.pop()))
        except OSError:
            return True
        for e in entries:
            if e.name.startswith(".") or e.name.endswith(".lock"):
                continue
            try:
                if e.is_dir(follow_symlinks=False):
                    stack.append(e.path)
                else:
                    return True  # a file, or a link: data (never followed)
            except OSError:
                return True
    return False


def _existing(root, entry, test, filled):
    # Every spelling that exists is looked at (security review 2026-12-16): one found is used; with several, an empty
    # one is ignored, so a stray empty state/ or office.json never takes over the live durum/ / ofis.json (or the
    # other way round after the migration), and two that both hold data raise NameConflict: no process may pick one
    # silently, since the picked one carries the privacy rules and the trusted records. Neither found: the write form.
    write = entry.write(WRITE)
    order = list(dict.fromkeys((write, entry.new) + entry.old))
    found = [os.path.join(root, n) for n in order if test(os.path.join(root, n))]
    if not found:
        return os.path.join(root, write)
    if len(found) == 1:
        return found[0]
    full = [p for p in found if filled(p)]
    if len(full) > 1:
        raise NameConflict(f"names: both {' and '.join(full)} hold data; refusing to choose one. Finish the "
                           f"migration (bin/migrate_en.py) or move the stray copy away.")
    return full[0] if full else found[0]


def config_path(root):
    """The config file to read in `root`: the one spelling that exists (office.json / ofis.json); several: the one that
    is not empty (NameConflict when more than one holds data); none: the write form's name."""
    return _existing(root, _office_entry("CONFIG_FILE"), os.path.isfile, _filled_file)


def state_dir(root):
    """The state folder in `root`: the one spelling that exists (state/ / durum/); several: the one holding data (a
    folder tree with only empty subfolders or lock files is empty; NameConflict when more than one holds data); none: the
    write form's name. A stray state/ never takes over a live durum/, nor a planted durum/ a migrated state/."""
    return _existing(root, _SPECS["state_dirs"][1]["ROOT"], os.path.isdir, _filled_dir)


# ======================================================================================================================
# web/names.js
# ======================================================================================================================

def js_text(mode=None):
    """The text of web/names.js for `mode` (default: the current WRITE)."""
    import json
    mode = mode or WRITE
    if mode not in MODES:
        raise ValueError(f"names: unknown write mode {mode!r}")

    def q(s):
        return json.dumps(s, ensure_ascii=False)

    lines = ["// Generated by `python3 -I bin/names.py --js` from bin/names.py: do not edit by hand.",
             "// test/test_names.py checks that this file equals that output. The page compares codes only through",
             "// these constants and canon(): any known spelling (old or new) -> the write form.",
             "",
             f"export const WRITE = {q(mode)};",
             ""]
    aliases = {}
    for key in JS_AREAS:
        export, entries = _SPECS[key]
        lines.append(f"export const {export} = Object.freeze({{")
        alias = {}
        for attr, entry in entries.items():
            canonical = entry.write(mode)
            lines.append(f"  {attr}: {q(canonical)},")
            for s in entry.spellings():
                alias[s] = canonical
        lines.append("});")
        lines.append("")
        aliases[key] = alias
    lines.append("export const ALIASES = Object.freeze({")
    for key, alias in aliases.items():
        lines.append(f"  {key}: Object.freeze({{")
        for s, c in alias.items():
            lines.append(f"    {q(s)}: {q(c)},")
        lines.append("  }),")
    lines.append("});")
    folder = _SPECS["office"][1]["VAULT_FOLDER"]
    lines += ["",
              "// the office's vault folder: the write form, then every other spelling (readers look in each)",
              f"export const VAULT_FOLDER = {q(folder.write(mode))};",
              "export const VAULT_FOLDER_SPELLINGS = Object.freeze(["
              + ", ".join(q(s) for s in (folder.write(mode),) + tuple(x for x in folder.spellings()
                                                                     if x != folder.write(mode))) + "]);"]
    lines += ["",
              "export function canon(area, value) {",
              "  const map = ALIASES[area];",
              "  return map && typeof value === 'string' && Object.prototype.hasOwnProperty.call(map, value) "
              "? map[value] : value;",
              "}",
              "",
              "// every spelling of a value of an area, the write form first; [value] when the area does not know it",
              "export function spellings(area, value) {",
              "  const map = ALIASES[area];",
              "  const w = canon(area, value);",
              "  if (!map || !Object.prototype.hasOwnProperty.call(map, w)) return [value];",
              "  return [w, ...Object.keys(map).filter((s) => s !== w && map[s] === w)];",
              "}",
              ""]
    return "\n".join(lines)


def main(argv):
    if argv[1:] == ["--js"]:
        sys.stdout.write(js_text())
        return 0
    sys.stderr.write("usage: python3 -I bin/names.py --js\n")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
