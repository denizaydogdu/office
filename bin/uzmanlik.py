"""Specialisation (uzmanlık) of a job: the trusted role profiles, the deterministic routing, the contract's "Rolün"
section and the display notes (plan "Sonraki iş (9)", step 2, the owner, 2026-11-13: roles and rules, no extra model call).

The seniority stays with the model (Stajyer = haiku, Uzman = sonnet, Kıdemli = opus, Genel Müdür = fable); the
specialisation is the role instruction the same model gets. A job shows "<kıdem> <uzmanlık>" ("Kıdemli Backend",
"Stajyer Mobil", "Kıdemli Tester"); the fallback `genel` and the Genel Müdür add no word.

- Profiles: roles/<uzmanlik>.json in this repository (old: roller/; trusted files like workflows/; profiller() validates them):
  ad, baslik, yetkinlik, bilgi, teslim, dur_sor, asla, dosya_desenleri (globs used for routing),
  anahtar_kelimeler / zayif_anahtar_kelimeler (routing words; "x*" = a word starting with x, else the whole word;
  a phrase is several words). Matching folds case and Turkish letters (katla: "ARAYÜZ" = "arayuz").
  Optional `en`: the English texts of an English office ({title, skills, knowledge, delivery, stop_and_ask, never},
  each list as long as its Turkish one, line for line); the routing fields have no English copy (they match both
  languages already). Without it an English office quotes the Turkish lines.
- sec(): the routing. Inputs: the job's title, its brief's Hedef, Kısıtlar and Bağlam, the paths listed in its
  `dosyalar` (each one counted as a file path, like a path in the text), the tier, for a workflow's kod step the
  plan text, and the project's layout (proje_duzeni: names of the top two folder levels only, never contents, never
  through a symlink, never a forbidden path). Scores, highest first: file paths mentioned in the text (PUAN_YOL each,
  the most specific glob of a path wins), keywords (PUAN_KELIME, weak ones PUAN_ZAYIF), the layout for kod work
  (PUAN_DUZEN), the tier (inceleme -> test, planlama -> analiz), and for a reading tier (genel, kolay) the research
  project (arge, PUAN_ARASTIRMA_PROJE) and a research marker in the text ("salt okuma", "araştır…", "read-only";
  PUAN_ARASTIRMA once). A workflow's review steps follow their step
  (kod-inceleme -> test, plan-inceleme -> analiz); documentation paths (dokuman) count only when no other
  specialisation has a path, and a reading job with a research signal drops the dokuman signals (its report is no
  documentation work); an explicit choice (--uzmanlik) wins over everything. A choice that
  is not clear (best < ESIK or not ahead by FARK, or backed only by weak keywords: "sunucu", "servis" alone never
  make a backend job) falls back to `genel` with the reason "belirsiz".
  Output: {uzmanlik, neden (short Turkish, built only from profile words and sanitised paths), kaynak (kural | elle |
  adim | yukseltme), puanlar}.
- sozlesme_bolumu(): the contract's "Rolün" section (yetkinlik, bilgi, teslim, dur_sor, asla; at most SOZLESME_SINIRI
  characters), on the session's start and every resume (bin/launch.py). It never replaces the project's rules. In an
  English office its labels, the title and the lines come from the profile's `en` block.
- yaz_notlar(): the server mirrors each profile into OFIS/Calisanlar/<uzmanlik>.md (display only; written when its
  text changed; never through a link).
"""
import fnmatch
import json
import os
import re
import unicodedata

import dil
import names

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
U = names.SPECIALTY
T = names.TIER
RK = names.ROLE_KEYS  # a profile's keys (write form); profiller() reads every spelling (names.canon_role)
# the role folder: every spelling of it, the new one (roles/) first, then the old (roller/); the first that exists wins
ROLE_DIRS = tuple(os.path.join(ROOT, d) for d in names.REPO_DIRS.entry(names.REPO_DIRS.ROLES).spellings())


def role_dir():
    """The role folder to read: the first existing spelling (roles/, roller/), else the write form's."""
    return next((d for d in ROLE_DIRS if os.path.isdir(d)), os.path.join(ROOT, names.REPO_DIRS.ROLES))


ROLLER = role_dir()
GENEL = U.GENERAL
SIRA = tuple(U)  # display order (devops, veritabani, dokuman: the owner, 2026-12-10): backend, ui, mobil, …, genel
ALANLAR = (RK.NAME, RK.TITLE, RK.SKILLS, RK.KNOWLEDGE, RK.DELIVERY, RK.STOP_AND_ASK, RK.NEVER, RK.FILE_PATTERNS,
           RK.KEYWORDS, RK.WEAK_KEYWORDS)
LISTELER = ALANLAR[2:]
METIN_ALANLARI = (RK.SKILLS, RK.KNOWLEDGE, RK.DELIVERY, RK.STOP_AND_ASK, RK.NEVER)  # the instruction lists
EN_ALANLARI = (RK.TITLE,) + METIN_ALANLARI  # the keys of a profile's optional `en` block
AD = re.compile(r"[a-z]{2,20}")
KIDEM = {"haiku": "Stajyer", "sonnet": "Uzman", "opus": "Kıdemli", "fable": "Genel Müdür"}
# the same seniority words in an English office (the page's English names, web/i18n-en.js)
KIDEM_EN = {"haiku": "Intern", "sonnet": "Specialist", "opus": "Senior", "fable": "General Manager"}
EKSIZ = ("fable",)  # the Genel Müdür is no specialist: its title stands alone
# uzmanlik_kaynagi values (names.SPECIALTY_SOURCE; the record gives them in the write form)
KAYNAK = names.SPECIALTY_SOURCE
KAYNAKLAR = tuple(KAYNAK)

PUAN_YOL = 6        # a file path in the brief / plan
YOL_EN_COK = 3      # paths counted per specialisation
PUAN_KELIME = 3     # a keyword
PUAN_ZAYIF = 1      # a weak keyword
KELIME_EN_COK = 3   # keywords counted per specialisation
PUAN_DUZEN = 2      # the project's layout (kod work only)
KATMAN = {T.REVIEW: (U.TEST, 3), T.PLANNING: (U.ANALYSIS, 2)}
# read-only work (owner decision 2026-11-25, Gelistirici-2026-11-25 item 3): a reading / research job goes to analiz
OKUMA_KATMANLARI = (T.GENERAL, T.EASY)  # the tiers that change no code
ARASTIRMA_PROJELERI = ("arge",)  # the Ar-Ge desk (bin/arge.py PROJE): only research, never product code
PUAN_ARASTIRMA_PROJE = 4  # a reading job of a research project
PUAN_ARASTIRMA = 3  # a research marker in the brief of a reading job (counted once)
ARASTIRMA_ISARETLERI = ("salt oku*", "yalniz okuyan", "read only", "arastir*",  # "read-only" folds to "read only"
                        "research*")
# documentation (the owner, 2026-12-10): a doc file named next to code files is that code's docs, so the dokuman
# paths count only when no other specialisation has a path in the brief; and a research job's markdown report and the
# release notes it reads are no documentation work, so a reading job with a research signal drops the dokuman signals
DOKUMAN = U.DOCS
ADIM = {names.STEP.CODE_REVIEW: U.TEST, names.STEP.PLAN_REVIEW: U.ANALYSIS}
DUZEN_KATMANLARI = (T.CODE,)  # the layout leans only for code work: a summary in a Flutter project is no mobile job
ESIK = 2            # the least score of a choice
FARK = 1            # how far ahead of the next one
NEDEN_SINIRI = 160
SOZLESME_SINIRI = 1200
SOZLESME_SINIRI_EN = 1400  # the English lines run a little longer than the Turkish ones; no shipped role is cut
METIN_SINIRI = 20000  # characters of brief + plan text looked at

# the layout scan: names only, the top two folder levels, never through a link
DUZEN_DERINLIK = 2
DUZEN_GIRDI = 400     # entries read per folder
DUZEN_KLASOR = 60     # folders listed per scan
ATLA = {"node_modules", "build", "dist", "target", "vendor", "pods", "__pycache__", "venv", "android", "ios"}
# (android/ios are markers themselves; their own Gradle files are not a backend)
MOBIL_DOSYA = {"pubspec.yaml"}
BACKEND_DOSYA = {"pom.xml", "build.gradle", "build.gradle.kts", "go.mod", "pyproject.toml", "requirements.txt",
                 "gemfile", "composer.json", "manage.py"}
UI_DOSYA = {"package.json"}
UI_KLASOR = {"web", "frontend", "site"}
EGILIM_SIRASI = (U.MOBILE, U.BACKEND, U.UI)

YOL = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./-]{0,200}")
GUVENLI_YOL = re.compile(r"[A-Za-z0-9_./-]{1,200}")
KELIME = re.compile(r"[a-z0-9]+")


class ProfilHatasi(Exception):
    """A role profile in roles/ (or the old roller/) is missing or malformed."""


class Gecersiz(ValueError):
    """An explicit specialisation that no profile has."""


# --- folding ---

_HARF = str.maketrans({"ı": "i", "İ": "i", "ç": "c", "ğ": "g", "ö": "o", "ş": "s", "ü": "u", "â": "a", "î": "i",
                       "û": "u"})


def katla(text):
    """Lower case without Turkish diacritics: "ARAYÜZ İÇİN" -> "arayuz icin" (also "I" -> "i")."""
    text = unicodedata.normalize("NFKC", str(text or "")).translate(_HARF).casefold().translate(_HARF)
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c))


# --- profiles ---

_cache = {"key": None, "data": None}


def _satirlar(value):
    return isinstance(value, list) and all(isinstance(x, str) and x.strip() and len(x) <= 400 and "\n" not in x
                                           for x in value)


def _kisa_satir(value):
    return isinstance(value, str) and 1 <= len(value) <= 30 and "\n" not in value


def _dogrula_en(block, data, name):
    """The `en` block in the write form: exactly EN_ALANLARI, a short title and every list as long as its Turkish
    one (the same rules, line for line)."""
    if not isinstance(block, dict):
        raise ProfilHatasi(f"{name}: '{RK.EN}' must be a JSON object")
    block = names.canon_role(block)
    extra = sorted(set(block) - set(EN_ALANLARI))
    missing = sorted(set(EN_ALANLARI) - set(block))
    if extra or missing:
        raise ProfilHatasi(f"{name}: '{RK.EN}' has unknown fields {extra}, missing fields {missing}")
    if not _kisa_satir(block[RK.TITLE]):
        raise ProfilHatasi(f"{name}: '{RK.EN}.{RK.TITLE}' must be a short line")
    for key in METIN_ALANLARI:
        if not _satirlar(block[key]) or len(block[key]) != len(data[key]):
            raise ProfilHatasi(f"{name}: '{RK.EN}.{key}' must be one-line texts, as many as '{key}'")
    return block


def _dogrula(data, name):
    """The profile in the write form (names.canon_role: keys and `ad` in any spelling); name: its file's specialty, in
    the write form. The `en` block is optional; when present it is checked too (_dogrula_en)."""
    if not isinstance(data, dict):
        raise ProfilHatasi(f"{name}: not a JSON object")
    data = names.canon_role(data)
    extra = sorted(set(data) - set(ALANLAR) - {RK.EN})
    missing = sorted(set(ALANLAR) - set(data))
    if extra or missing:
        raise ProfilHatasi(f"{name}: unknown fields {extra}, missing fields {missing}")
    if not isinstance(data[RK.NAME], str) or not AD.fullmatch(data[RK.NAME]) or data[RK.NAME] != name:
        raise ProfilHatasi(f"{name}: '{RK.NAME}' must be the file name")
    if not _kisa_satir(data[RK.TITLE]):
        raise ProfilHatasi(f"{name}: '{RK.TITLE}' must be a short line")
    for key in LISTELER:
        if not _satirlar(data[key]):
            raise ProfilHatasi(f"{name}: '{key}' must be a list of one-line texts")
    for key in METIN_ALANLARI:
        if not data[key]:
            raise ProfilHatasi(f"{name}: '{key}' is empty")
    if RK.EN in data:
        data[RK.EN] = _dogrula_en(data[RK.EN], data, name)
    return data


def metin(prof, field, en=False):
    """A profile's title or instruction list in the office's language: en and an `en` block -> its English copy,
    else the Turkish field as written."""
    block = prof.get(RK.EN) if en else None
    return block[field] if isinstance(block, dict) and field in block else prof[field]


def profiller(folder=None, cache=True):
    """{ad: profile} of every roles/*.json, validated (ProfilHatasi on any bad file; `genel` is required). Cached by
    the files' mtimes and sizes. folder None: role_dir() (roles/ first, then roller/). A file's name and its `ad` may
    use any spelling of the specialty (mobil.json / mobile.json): the key is the write form (names.SPECIALTY)."""
    folder = folder or role_dir()
    try:
        files = sorted(n for n in os.listdir(folder) if n.endswith(".json") and not n.startswith("."))
    except OSError as e:
        raise ProfilHatasi(f"no role profiles in {folder} ({type(e).__name__})") from None
    key = []
    for n in files:
        p = os.path.join(folder, n)
        if os.path.islink(p) or not os.path.isfile(p):
            raise ProfilHatasi(f"{n}: not a plain file")
        st = os.stat(p)
        key.append((n, st.st_mtime_ns, st.st_size))
    key = (folder, tuple(key))
    if cache and _cache["key"] == key:
        return _cache["data"]
    out = {}
    for n in files:
        try:
            with open(os.path.join(folder, n), encoding="utf-8") as f:
                data = json.loads(f.read(64 * 1024))
        except (OSError, ValueError, UnicodeDecodeError) as e:
            raise ProfilHatasi(f"{n}: unreadable ({type(e).__name__})") from None
        key_ = names.canon(U, n[:-5])
        if key_ in out:
            raise ProfilHatasi(f"{n}: a second profile of {key_}")
        out[key_] = _dogrula(data, key_)
    if GENEL not in out:
        raise ProfilHatasi("the fallback profile genel.json is missing")
    if cache:
        _cache.update(key=key, data=out)
    return out


def _guvenli_profiller():
    try:
        return profiller()
    except ProfilHatasi:
        return {}


def dogrula(value, profs=None):
    """An explicit specialisation (any spelling): returns the key (write form), raises Gecersiz when no profile has
    it."""
    profs = profs if profs is not None else profiller()
    value = names.canon(U, value)
    if not isinstance(value, str) or value not in profs:
        raise Gecersiz(f"bilinmeyen uzmanlık: {value!r} (geçerli: {', '.join(k for k in SIRA if k in profs)})")
    return value


def baslik(key, profs=None, en=False):
    """The specialisation's title ("Veritabanı"; en: its English title, "Database"); "" for an unknown key."""
    profs = profs if profs is not None else _guvenli_profiller()
    prof = profs.get(names.canon(U, key)) if isinstance(key, str) else None
    return metin(prof, RK.TITLE, en) if prof else ""


def aile(model):
    low = str(model or "").lower()
    return next((f for f in KIDEM if f in low), "")


def rol_metni(model, key, profs=None, en=False):
    """"Kıdemli Backend": the seniority of the model and the specialisation's title (none for genel, an unknown key
    or the Genel Müdür). en: both in English ("Senior Database"; the profile's `en` title, else its Turkish one)."""
    fam = aile(model)
    kidem = (KIDEM_EN if en else KIDEM).get(fam, "")
    key = names.canon(U, key)
    ek = "" if key == GENEL or fam in EKSIZ else baslik(key, profs, en=en)
    return " ".join(x for x in (kidem, ek) if x)


# --- routing ---

def _yollar(text):
    out = []
    for m in YOL.finditer(text):
        parca = m.group(0).rstrip(".-/")
        if not parca or parca.startswith(("http", "www.")) or ("/" not in parca and "." not in parca):
            continue
        if parca not in out:
            out.append(parca)
    return out


def _glob_eslesir(pattern, path):
    """A glob without "/" matches the base name; with "/" the whole path, "**/" also at the start."""
    path, pattern = path.lower(), pattern.lower()
    if "/" not in pattern:
        return fnmatch.fnmatchcase(path.rsplit("/", 1)[-1], pattern)
    rx = re.escape(pattern).replace(r"\*\*/", "(?:.*/)?").replace(r"\*\*", ".*").replace(r"\*", "[^/]*")
    return re.fullmatch(rx, path) is not None or re.fullmatch(rx, path + "/") is not None


def _ozgulluk(pattern):
    return len(pattern.replace("*", "").replace("/", "")) + (3 if "/" in pattern else 0)


def _yol_puanlari(paths, profs):
    """{uzmanlik: [paths]}: each path goes to the specialisation(s) whose most specific glob matches it best."""
    out = {}
    for path in paths:
        best, who = 0, []
        for key, prof in profs.items():
            score = max((_ozgulluk(g) for g in prof[RK.FILE_PATTERNS] if _glob_eslesir(g, path)), default=0)
            if score > best:
                best, who = score, [key]
            elif score and score == best:
                who.append(key)
        for key in who:
            out.setdefault(key, []).append(path)
    return out


def _kelime_parcalari(keyword):
    return [(w.rstrip("*"), w.endswith("*")) for w in katla(keyword).split()]


def _parca_eslesir(word, part):
    stem, prefix = part
    return word.startswith(stem) if prefix else word == stem


def _kelime_eslesmeleri(words, profs):
    """{uzmanlik: {"guclu": [keywords], "zayif": [keywords]}}. A single word matched by several one-word keywords
    counts only for the longest (TestFlight is mobil, not test)."""
    hits = []  # (start, single, stem length, key, kind, keyword)
    for key, prof in profs.items():
        for kind, field in (("guclu", RK.KEYWORDS), ("zayif", RK.WEAK_KEYWORDS)):
            for kw in prof[field]:
                parts = _kelime_parcalari(kw)
                if not parts:
                    continue
                for i in range(len(words) - len(parts) + 1):
                    if all(_parca_eslesir(words[i + j], parts[j]) for j in range(len(parts))):
                        hits.append((i, len(parts) == 1, len(parts[0][0]), key, kind, kw))
    longest = {}
    for i, single, size, *_ in hits:
        if single:
            longest[i] = max(longest.get(i, 0), size)
    out = {}
    for i, single, size, key, kind, kw in hits:
        if single and size < longest[i]:
            continue
        found = out.setdefault(key, {"guclu": [], "zayif": []})[kind]
        if kw not in found:
            found.append(kw)
    return out


def _dosyalar(value):
    """The paths of a brief's `dosyalar` (a list or one path per line), "./" dropped; [] for anything else. Taken as
    they are: a listed file needs no "/" or "." to count (e.g. Makefile, Dockerfile)."""
    if isinstance(value, str):
        items = value.splitlines()
    elif isinstance(value, (list, tuple)):
        items = [v for v in value if isinstance(v, str)]
    else:
        return []
    out = []
    for item in items:
        item = item.strip()
        if item.startswith(("- ", "* ")):
            item = item[2:].strip()
        item = item.strip("`").strip()
        while item.startswith("./"):
            item = item[2:]
        if item and item not in out:
            out.append(item)
    return out[:METIN_SINIRI // 20]


def _temiz_yol(path):
    path = path if GUVENLI_YOL.fullmatch(path) else ""
    return path if len(path) <= 60 else "…" + path[-59:]


def _kelime_metni(kw):
    return "«" + kw.replace("*", "") + "»"


def _kes(text, limit):
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def sec(title, brief, proje=None, katman=None, plan=None, duzen=None, adim=None, secilen=None, profiller_=None,
        cfg="tr"):
    """The specialisation of a job (see the module doc). brief: {hedef, kisitlar, …}; duzen: proje_duzeni()'s result;
    adim: a workflow step kind; secilen: an explicit choice (Gecersiz when unknown). Never raises otherwise: without
    profiles every job is `genel`. The brief's keys, the tier, the step kind and the choice may use any spelling
    (names.canon_brief / canon); the result's values are write forms. The reason (`neden`, the job note's
    uzmanlik_nedeni) is in cfg's display language (bin/dil.py kod; the default stays Turkish)."""
    profs = profiller_ if profiller_ is not None else _guvenli_profiller()
    katman, adim = names.canon(T, katman), names.canon(names.STEP, adim)
    if secilen not in (None, ""):
        return {"uzmanlik": dogrula(secilen, profs), "neden": dil.t("elle seçildi", cfg), "kaynak": KAYNAK.MANUAL,
                "puanlar": {}}
    if adim in ADIM and ADIM[adim] in profs:
        return {"uzmanlik": ADIM[adim], "neden": dil.t("akış adımı {adim} → {uzmanlik}", cfg, adim=adim,
                                                                 uzmanlik=ADIM[adim]), "kaynak": KAYNAK.STEP,
                "puanlar": {}}
    brief = names.canon_brief(brief) if isinstance(brief, dict) else {}
    B = names.BRIEF_KEYS
    text = "\n".join(str(x) for x in (title, brief.get(B.GOAL), brief.get(B.CONSTRAINTS), brief.get(B.CONTEXT), plan)
                     if x)[:METIN_SINIRI]
    scores, evidence, strong = {}, {}, set()

    def add(key, points, why, weak=False):
        if key not in profs or not points:
            return
        scores[key] = scores.get(key, 0) + points
        evidence.setdefault(key, []).append((points, why))
        if not weak:
            strong.add(key)
    words_ = KELIME.findall(katla(text))
    okuma = katman in OKUMA_KATMANLARI
    isaret = _kelime_eslesmeleri(words_, {U.ANALYSIS: {RK.KEYWORDS: ARASTIRMA_ISARETLERI,
                                                       RK.WEAK_KEYWORDS: ()}}) if okuma else {}
    isaret = (isaret.get(U.ANALYSIS) or {}).get("guclu") or []
    arastirma = okuma and (proje in ARASTIRMA_PROJELERI or bool(isaret))
    paths_ = _yollar(text)
    for path in _dosyalar(brief.get(B.FILES)):  # the files the brief names (the owner, 2026-11-27)
        if path not in paths_:
            paths_.append(path)
    yol = _yol_puanlari(paths_, profs)
    if DOKUMAN in yol and (arastirma or len(yol) > 1):
        del yol[DOKUMAN]
    for key, paths in yol.items():
        shown = [p for p in (_temiz_yol(x) for x in paths[:2]) if p]
        add(key, PUAN_YOL * min(len(paths), YOL_EN_COK),
            dil.t("brief'te {neler} geçiyor", cfg, neler=", ".join(shown)) if shown
            else dil.t("brief'te bu alanın dosyaları geçiyor", cfg))
    for key, found in _kelime_eslesmeleri(words_, profs).items():
        if key == DOKUMAN and arastirma:
            continue
        guclu, zayif = found["guclu"][:KELIME_EN_COK], found["zayif"][:KELIME_EN_COK]
        words = [_kelime_metni(k) for k in (guclu + zayif)[:3]]
        add(key, PUAN_KELIME * len(guclu) + PUAN_ZAYIF * len(zayif),
            dil.t("brief'te {neler} geçiyor", cfg, neler=", ".join(words)),
            weak=not guclu)
    lean = duzen.get("egilim") if isinstance(duzen, dict) else ""
    if lean and katman in DUZEN_KATMANLARI:
        marker = (duzen.get("isaretler") or {}).get(lean) or lean
        add(lean, PUAN_DUZEN, dil.t("proje düzeni: {isaret}", cfg, isaret=_temiz_yol(marker) or lean))
    if katman in KATMAN:
        key, points = KATMAN[katman]
        add(key, points, dil.t("katman {katman}", cfg, katman=katman))
    if okuma:
        if proje in ARASTIRMA_PROJELERI:
            add(U.ANALYSIS, PUAN_ARASTIRMA_PROJE, dil.t("{proje} projesi: salt okuma araştırması", cfg, proje=proje))
        if isaret:
            add(U.ANALYSIS, PUAN_ARASTIRMA, dil.t("okuma işi, brief'te {neler} geçiyor", cfg,
                                                  neler=_kelime_metni(isaret[0])))
    # weak keywords alone never decide (e.g. "sunucu", "servis"): they only add to a choice with a strong signal
    ranked = sorted(((v, k) for k, v in scores.items() if k in strong),
                    key=lambda x: (-x[0], SIRA.index(x[1]) if x[1] in SIRA else 99))
    if not ranked or ranked[0][0] < ESIK or (len(ranked) > 1 and ranked[0][0] - ranked[1][0] < FARK):
        close = [f"{k} {v}" for v, k in ranked[:2] if v]
        why = dil.t("belirsiz ({adaylar})", cfg, adaylar=" · ".join(close)) if len(close) > 1 and \
            ranked[0][0] >= ESIK else dil.t("belirsiz", cfg)
        return {"uzmanlik": GENEL, "neden": _kes(f"{why} → {GENEL}", NEDEN_SINIRI), "kaynak": KAYNAK.RULE,
                "puanlar": scores}
    winner = ranked[0][1]
    items = [why for _, why in sorted(evidence[winner], key=lambda x: -x[0])[:2]]
    tail = f" → {winner}"
    return {"uzmanlik": winner, "neden": _kes("; ".join(items), NEDEN_SINIRI - len(tail)) + tail, "kaynak": KAYNAK.RULE,
            "puanlar": scores}


# --- the project's layout ---

def _girdiler(folder):
    """(dirs, files) base names of one folder; links and hidden entries are skipped, never followed."""
    dirs, files = [], []
    try:
        with os.scandir(folder) as it:
            for n, entry in enumerate(it):
                if n >= DUZEN_GIRDI:
                    break
                if entry.name.startswith(".") or entry.is_symlink():
                    continue
                if entry.is_dir(follow_symlinks=False):
                    dirs.append(entry.name)
                elif entry.is_file(follow_symlinks=False):
                    files.append(entry.name)
    except OSError:
        pass
    return sorted(dirs), sorted(files)


def proje_duzeni(path):
    """{egilim: "mobil" | "backend" | "ui" | "", turler: [...], isaretler: {tur: "relative/marker"}} from the names of
    the project folder's top two levels (pubspec.yaml or android/ + ios/ -> mobil; pom.xml, build.gradle, go.mod,
    pyproject.toml … -> backend; package.json, web/, frontend/, site/ -> ui). Never reads a file, never follows a link,
    never scans a forbidden path."""
    empty = {"egilim": "", "turler": [], "isaretler": {}}
    if not isinstance(path, str) or not path:
        return empty
    import launch  # lazy: launch imports this module
    if launch.is_forbidden_path(path) or os.path.islink(path) or not os.path.isdir(path):
        return empty
    marks = {}

    def mark(kind, rel):
        marks.setdefault(kind, rel)
    queue, listed = [("", 0)], 0
    while queue and listed < DUZEN_KLASOR:
        rel, depth = queue.pop(0)
        listed += 1
        dirs, files = _girdiler(os.path.join(path, rel) if rel else path)
        low = {d.lower() for d in dirs}
        for f in files:
            name = f.lower()
            where = f"{rel}/{f}" if rel else f
            if name in MOBIL_DOSYA:
                mark(U.MOBILE, where)
            elif name in BACKEND_DOSYA:
                mark(U.BACKEND, where)
            elif name in UI_DOSYA:
                mark(U.UI, where)
        if "android" in low and "ios" in low:
            mark(U.MOBILE, f"{rel}/android" if rel else "android")
        for d in dirs:
            if d.lower() in UI_KLASOR:
                mark(U.UI, f"{rel}/{d}" if rel else d)
        if depth < DUZEN_DERINLIK:
            for d in dirs:
                if d.lower() in ATLA or launch.is_forbidden_component(d):
                    continue
                queue.append((f"{rel}/{d}" if rel else d, depth + 1))
    kinds = [k for k in EGILIM_SIRASI if k in marks]
    return {"egilim": kinds[0] if kinds else "", "turler": kinds, "isaretler": marks}


# --- the contract ---

# the section's labels (Turkish, English): the never-do and stop-and-ask rules first, so a cut never drops them
_ETIKETLER = ((RK.NEVER, "Asla", "Never"), (RK.STOP_AND_ASK, "Dur ve sor", "Stop and ask"),
              (RK.SKILLS, "Yetkinlik", "Skills"), (RK.KNOWLEDGE, "Önce oku", "Read first"),
              (RK.DELIVERY, "Teslim", "Delivery"))


def sozlesme_bolumu(key, model, profiller=None, dil_kodu=None):
    """The contract's "Rolün" section ("" for an unknown or missing specialisation), at most SOZLESME_SINIRI
    characters (SOZLESME_SINIRI_EN in English). Its labels and the seniority word follow the office's language (dil_kodu, else office.json
    `language`); so do the role's own lines: the Turkish lines of roles/*.json, or in English the profile's `en`
    block (the Turkish lines when a profile has none)."""
    profs = profiller if profiller is not None else _guvenli_profiller()
    key = names.canon(U, key)
    prof = profs.get(key) if isinstance(key, str) else None
    if not prof:
        return ""
    en = dil.kod(dil_kodu) == "en"
    role = rol_metni(model, key, profs, en=en) or metin(prof, RK.TITLE, en)
    head = (f"\n- {'Your role' if en else 'Rolün'}: {role} (the office's routing chose this specialisation for the "
            "job; it describes how to work, never grants a permission, and the rules and project rules above always "
            "win).")
    parts = [head]
    for field, tr_name, en_name in _ETIKETLER:
        name = en_name if en else tr_name
        parts.append(f"  {name}:" + "".join(f"\n  - {line}" for line in metin(prof, field, en)))
    text = "\n".join(parts)
    limit = SOZLESME_SINIRI_EN if en else SOZLESME_SINIRI
    if len(text) <= limit:
        return text
    cut = text[:limit - 4]
    cut = cut[:cut.rfind("\n")] if cut.rfind("\n") > len(head) else cut
    return cut + "\n  …"


# The checklist of a specialisation (the owner, 2026-12-28): roles/checklists/<specialty>.md, short lines adapted from the MIT
# project addyosmani/agent-skills (SOURCES.txt there). A job gets only its own specialisation's list, in place of a skill
# list that every session would load. Only a list that did better in a blind comparison is shipped (docs/developer/jobs.md):
# backend. English in every office, like the contract around it.
LISTE_KLASORU = "checklists"
LISTE_KATMANLARI = (T.CODE, T.REVIEW, T.PLANNING)  # a small reading job stays light
LISTE_SINIRI = 1600


def kontrol_listesi(key, tier, folder=None):
    """The contract's checklist section of a job; "" for another tier and for a missing, linked, too long or unreadable file
    (a job never fails to start for it)."""
    key = names.canon(U, key)
    if names.canon(T, tier) not in LISTE_KATMANLARI or key not in SIRA:
        return ""
    path = os.path.join(folder or os.path.join(role_dir(), LISTE_KLASORU), f"{key}.md")
    if os.path.islink(path):
        return ""
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read(LISTE_SINIRI + 1)
    except (OSError, UnicodeDecodeError):
        return ""
    if len(text) > LISTE_SINIRI or not text.strip():  # the length before the strip: a cut file is never quoted
        return ""
    text = text.strip()
    return ("\n- Checklist for this kind of work. Use the lines that fit the job, before you report; it never widens the job, "
            "and the rules and project rules above win. Name in the report a fitting line you could not check.\n"
            + "\n".join(f"  {line}" for line in text.splitlines()))


# --- the display notes OFIS/Calisanlar/<uzmanlik>.md ---

FOLDER = names.VAULT_DIRS.STAFF


def _madde(items, bos="—"):
    return "\n".join(f"- {x}" for x in items) if items else bos


def not_metni(prof, cfg="tr"):
    """The note of one profile (deterministic, no clock), in cfg's display language (bin/dil.py kod): an English
    office uses the profile's `en` block (else its Turkish fields as written); a Turkish note is unchanged."""
    prof = names.canon_role(prof)
    key = prof[RK.NAME]
    en = dil.kod(cfg) == "en"
    title = metin(prof, RK.TITLE, en)
    kidem = " · ".join(f"{k} {title}" if key != GENEL else k for f, k in (KIDEM_EN if en else KIDEM).items()
                       if f not in EKSIZ)
    words = [w.replace("*", "…") for w in prof[RK.KEYWORDS]]
    weak = [w.replace("*", "…") for w in prof[RK.WEAK_KEYWORDS]]
    K, H = names.FM_KEYS, names.HEADINGS
    return (f"---\n{K.KIND}: {names.KIND.ROLE_PROFILE}\n{K.SPECIALTY}: {key}\n{K.STATUS}: {names.NOTE_STATUS.ACTIVE}"
            f"\n---\n\n# {title}\n\n"
            + dil.t("> Bu notu Ofis sunucusu `{yol}` dosyasından yazar; yalnız okumak içindir, elle düzenleme. Profil "
                    "değişince not da değişir.", cfg, yol=f"{names.REPO_DIRS.ROLES}/{key}.json") + "\n\n"
            + dil.t("Kıdemler: {kidem} (kıdemi model belirler: Stajyer = Haiku, Uzman = Sonnet, Kıdemli = Opus).", cfg,
                    kidem=kidem) + "\n\n"
            f"## {dil.t('Yetkinlik', cfg)}\n\n{_madde(metin(prof, RK.SKILLS, en))}\n\n"
            f"## {dil.t('Önce okuduğu', cfg)}\n\n{_madde(metin(prof, RK.KNOWLEDGE, en))}\n\n"
            f"## {H.DELIVERY}\n\n{_madde(metin(prof, RK.DELIVERY, en))}\n\n"
            f"## {H.STOP_AND_ASK}\n\n{_madde(metin(prof, RK.STOP_AND_ASK, en))}\n\n"
            f"## {H.NEVER}\n\n{_madde(metin(prof, RK.NEVER, en))}\n\n"
            f"## {dil.t('Yönlendirme', cfg)}\n\n"
            + dil.t("- Dosya desenleri: {liste}", cfg, liste=", ".join(f"`{g}`" for g in prof[RK.FILE_PATTERNS]) or "—")
            + "\n" + dil.t("- Anahtar kelimeler: {liste}", cfg, liste=", ".join(words) or "—") + "\n"
            + (dil.t("- Zayıf anahtar kelimeler: {liste}", cfg, liste=", ".join(weak)) + "\n" if weak else ""))


def yaz_notlar(vault, profs=None, cfg="tr"):
    """Writes OFIS/Calisanlar/<uzmanlik>.md for every profile whose text changed. Returns the keys written. Never
    through a link (the folder or a note); unreadable profiles write nothing."""
    import jobs  # lazy: keeps this module light for the routing tests
    profs = profs if profs is not None else _guvenli_profiller()
    if not vault or not profs:
        return []
    folder = os.path.join(vault, FOLDER)
    if os.path.islink(folder) or (os.path.lexists(folder) and not os.path.isdir(folder)):
        return []
    written = []
    for key in sorted(profs):
        target = os.path.join(folder, f"{key}.md")
        text = not_metni(profs[key], cfg)
        if os.path.islink(target):
            continue
        try:
            with open(target, encoding="utf-8") as f:
                if f.read(256 * 1024) == text:
                    continue
        except (OSError, UnicodeDecodeError):
            pass
        os.makedirs(folder, exist_ok=True)
        jobs._write_atomic(target, text)
        written.append(key)
    return written
