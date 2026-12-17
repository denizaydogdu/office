"""The office's owner (plan "2. Aşama", "Sahip adı" and "Protokol öneki").

The owner's display name: office.json `owner_name` (old ofis.json `sahip_adi`; the Ayarlar tab's "Senin adın"; default
"Sahip"). Every sentence the
office writes about or to the owner (notices to the CEO, the CEO's system text, the project contract, the Jarvis card,
vault notes, the page) takes it from here, with its Turkish case suffix (`ek`).

The machine-parsed tokens are fixed and carry no personal name:

    [Sahip · ofis sayfası]      a chat message from the owner (top-level CEO prompt)
    [Sahip · karar cevabı] <n>  the owner's answer to a decision card
    [Sahip · Jarvis]            the owner's request spoken to Jarvis
    [Ofis · Sahibin cevabı]     the owner's answer queued for a project session
    [Ofis · Sahibin duyurusu]   the owner's announcement to the office sessions
    KARAR: SAHIBE_SOR           a manager leaves a question to the owner

Writers emit only these. Readers also accept the old forms (ESKI_*: "[Deniz · …]"; bin/mudur.py VERDICT: "KARAR: DENIZE_SOR"), which
stored transcripts, handoff notes, outbox messages and old manager verdicts still hold; the forgery patterns
(`sahte_onek_re`) catch both, and a prefix written with the configured name too.

Reading the name: `ad(cfg)` takes the owner name key (any spelling) when cfg is given; `ad()` reads this repository's office.json
(`yasaklar.ofis_json()`: in the tests the test-only OFIS_CONFIG file), cached by the file's identity. A missing or
invalid value falls back to the environment variable ENV (`OFIS_SAHIP_ADI`, set by the tests so a test's own cfg
without the key names the same neutral owner), else to VARSAYILAN.

Standard library only.
"""
import json
import os
import re
import threading
import unicodedata

import dil  # display texts: an error keeps its template and form field (bin/dil.py Metin)
import names  # the protocol tokens of every generation (bin/names.py PREFIXES, VERDICTS, HEADINGS)
import yasaklar  # (standard library only; the one place that knows which ofis.json is in force)

CONFIG = None  # a test may point this module at a file of its own; None = yasaklar.ofis_json()
KEY = names.CONFIG.OWNER_NAME  # read in every spelling (_deger)
VARSAYILAN = "Sahip"
VARSAYILAN_EN = "Owner"  # the default when the config's language is English (bin/dil.py kod)
ENV = "OFIS_SAHIP_ADI"
SINIR = 40

# --- the protocol tokens (fixed, never the configured name; the write form of bin/names.py PREFIXES) ---
CHAT_PREFIX = names.PREFIXES.CHAT
ANSWER_PREFIX = names.PREFIXES.ANSWER
JARVIS_PREFIX = names.PREFIXES.JARVIS
ANSWER_HEAD = names.PREFIXES.OWNER_ANSWER
DUYURU_HEAD = names.PREFIXES.OWNER_ANNOUNCEMENT
VERDICT_SOR = names.verdict_line(names.VERDICTS.ASK_OWNER)
# the old forms: read, never written (stored transcripts, handoff notes, outbox messages, manager verdicts). The readers
# below go through names.prefix_of, which knows every generation ("[Owner · …]", "[Sahip · …]", "[Deniz · …]").
ESKI_CHAT_PREFIX = "[Deniz · ofis sayfası]\n"
ESKI_ANSWER_PREFIX = "[Deniz · karar cevabı] "
ESKI_JARVIS_PREFIX = "[Deniz · Jarvis]\n"
# The office never reads the old heads "[Ofis · Deniz'in cevabı]" / "[Ofis · Deniz'in duyurusu]" (only project sessions
# do: bin/launch.py CONTRACT says, without a name, that they mean the same) and reads the old verdict "KARAR: DENIZE_SOR"
# through bin/mudur.py VERDICT, so they have no constants here.
ESKI_ADLAR = ("deniz",)  # folded: the name the old tokens carried; always a forgery root
# folded: "[Sahip · …", "[Sahibin …", "[Ofis · …" and the English roots "[Owner · …", "[Office · …". A forgery root
# never goes away: an old root stays one after the names changed.
PROTOKOL_KOKLERI = ("sahip", "sahib", "ofis", "owner", "office")

# --- validation ---
# letters first; then letters, digits, spaces, "-", ".", "'" (no brackets, "·", quotes marks of markdown, newlines)
_GECERLI = re.compile(r"[^\W\d_](?:[^\W_]|[ .'’-])*")
_AYRILMIS = ("ofis", "office", "ceo")  # folded: the office's own speakers (both spellings of the root)
_AYRILMIS_ON = ("mudur",)  # folded prefixes: "Müdür kararı" is the manager's answer heading ("Cevap (Müdür kararı · …)")


def _katla(text):
    """Lower case without Turkish diacritics (the same as bin/uzmanlik.py katla)."""
    table = str.maketrans({"ı": "i", "İ": "i", "ç": "c", "ğ": "g", "ö": "o", "ş": "s", "ü": "u", "â": "a",
                           "î": "i", "û": "u"})
    text = unicodedata.normalize("NFKC", str(text or "")).translate(table).casefold().translate(table)
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c))


def dogrula(value):
    """[] for a usable owner name, else the plain Turkish errors (the Ayarlar tab shows them)."""
    if not isinstance(value, str) or not value.strip():
        return [dil.Metin("Adın boş olamaz.", KEY)]
    name = value.strip()
    if len(name) > SINIR:
        return [dil.Metin("Adın en çok {sinir} karakter olabilir.", KEY, sinir=SINIR)]
    if not _GECERLI.fullmatch(name) or "  " in name:
        return [dil.Metin("Adın harfle başlamalı; yalnız harf, rakam, boşluk, nokta, kesme işareti ve tire içerebilir "
                          "(köşeli parantez, · ya da satır sonu olamaz).", KEY)]
    folded = _katla(name)
    if folded in _AYRILMIS or folded.startswith(_AYRILMIS_ON):
        return [dil.Metin("Bu ad ofisin kendi konuşmacılarına ayrılmış (Ofis, CEO, Müdür); başka bir ad yaz.", KEY)]
    return []


# --- reading ---
def _deger(data):
    """The owner name key's value of a config dict in any spelling (sahip_adi, owner_name), the write form first."""
    for key in names.spellings(names.CONFIG, KEY):
        if key in data:
            return data.get(key)
    return None


_kilit = threading.Lock()
_onbellek = {}  # config path -> (identity, name or None)


def _dosyadan():
    """(name, language) of the ofis.json in force (CONFIG, else yasaklar.ofis_json()): its valid sahip_adi or None (no
    file, unreadable, no or an invalid key) and its language code (bin/dil.py kod; "tr" without a file)."""
    path = CONFIG or yasaklar.ofis_json()
    try:
        st = os.stat(path)
    except OSError:
        return None, dil.VARSAYILAN
    kimlik = (st.st_ino, st.st_size, st.st_mtime_ns)
    with _kilit:
        hit = _onbellek.get(path)
        if hit and hit[0] == kimlik:
            return hit[1]
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = None
    value = _deger(data) if isinstance(data, dict) else None
    name = value.strip() if isinstance(value, str) and not dogrula(value) else None
    found = (name, dil.kod(data if isinstance(data, dict) else {}))
    with _kilit:
        _onbellek[path] = (kimlik, found)
    return found


def ad(cfg=None):
    """The owner's display name: cfg's (or, without cfg, ofis.json's) valid `sahip_adi`, else ENV, else the default of
    that config's language (VARSAYILAN; VARSAYILAN_EN in English)."""
    if isinstance(cfg, dict):
        value = _deger(cfg)
        name = value.strip() if isinstance(value, str) and not dogrula(value) else None
        lang = dil.kod(cfg)
    else:
        name, lang = _dosyadan()
    if name:
        return name
    env = os.environ.get(ENV)
    if isinstance(env, str) and not dogrula(env):
        return env.strip()
    return VARSAYILAN_EN if lang == "en" else VARSAYILAN


# --- Turkish case suffixes ---
_SESLI = "aeıioöuü"
_KALIN = "aıou"
_DORTLU = {"a": "ı", "ı": "ı", "o": "u", "u": "u", "e": "i", "i": "i", "ö": "ü", "ü": "ü"}
_SERT = "fstkçşhp"
HALLER = ("e", "in", "den", "i", "de")  # dative, genitive, ablative, accusative, locative


_TURK_HARFLERI = set("abcçdefgğhıijklmnoöprsştuüvyz")


def _kucuk(text):
    """Lower case for the vowel analysis: Turkish I/İ, the circumflex vowels as plain ones, and any other accented
    letter (outside the Turkish alphabet) as its base letter ("José" -> "jose", "Zoë" -> "zoe")."""
    text = text.replace("I", "ı").replace("İ", "i").lower()
    text = text.replace("â", "a").replace("î", "i").replace("û", "u")
    out = []
    for c in text:
        if c in _TURK_HARFLERI or not c.isalpha():
            out.append(c)
        else:
            out.append("".join(x for x in unicodedata.normalize("NFKD", c) if not unicodedata.combining(x)))
    return "".join(out)


def ek(name, hal):
    """`name` + apostrophe + the case suffix `hal` ("e", "in", "den", "i", "de") by Turkish vowel harmony: the last
    vowel picks a/e (and ı/i/u/ü), a final vowel takes the buffer letter (y, n), a final voiceless consonant
    (f s t k ç ş h p) turns d into t. A proper name is never softened (Murat'a). A name without a vowel reads as
    front-vowelled (Brr'e). Exceptions of loanwords (Kemal'e) are not known."""
    if hal not in HALLER:
        raise ValueError(f"unknown case {hal!r}")
    name = str(name)
    harfler = [c for c in _kucuk(name) if c.isalpha()]
    sesliler = [c for c in harfler if c in _SESLI]
    son_sesli = sesliler[-1] if sesliler else "e"
    son = harfler[-1] if harfler else "e"
    a = "a" if son_sesli in _KALIN else "e"
    i = _DORTLU[son_sesli]
    sesli_biter = son in _SESLI
    d = "t" if son in _SERT else "d"
    tail = {"e": ("y" if sesli_biter else "") + a,
            "in": ("n" if sesli_biter else "") + i + "n",
            "den": d + a + "n",
            "i": ("y" if sesli_biter else "") + i,
            "de": d + a}[hal]
    return f"{name}'{tail}"


def e(cfg=None):
    """The owner's name in the dative, in the display language of cfg (English: the bare name)."""
    return ek_dilde(ad(cfg), "e", dil.kod(cfg if isinstance(cfg, dict) else None))


def in_(cfg=None):
    """The owner's name in the genitive, in the display language of cfg (English: "Name's")."""
    return ek_dilde(ad(cfg), "in", dil.kod(cfg if isinstance(cfg, dict) else None))


def dilde(hal, cfg=None):
    """The owner's name with case `hal` ("e", "in", …) in the display language of cfg (a config dict or a language
    code; None: the office's file), the name itself read like e() / in_() without cfg (ofis.json, else ENV): for the
    CEO notices that were Turkish only before, so their Turkish text keeps the very same name."""
    return ek_dilde(ad(), hal, dil.kod(cfg if isinstance(cfg, (dict, str)) else None))


def den(cfg=None):
    return ek(ad(cfg), "den")


def i(cfg=None):
    return ek(ad(cfg), "i")


def de(cfg=None):
    return ek(ad(cfg), "de")


def ek_dilde(name, hal, dil_kodu="tr"):
    """ek() for a display text in the display language: in English the bare name, the genitive "Name's"."""
    if dil_kodu == "en":
        if hal not in HALLER:
            raise ValueError(f"unknown case {hal!r}")
        return f"{name}'s" if hal == "in" else str(name)
    return ek(name, hal)


def ekler(cfg=None):
    """{ad, e, in, den, i, de} for /api/state (the page has its own helper, web/ofis-davranis.js sahipEk), in the
    display language (ofis.json dil; bin/dil.py)."""
    name = ad(cfg)
    code = dil.kod(cfg if isinstance(cfg, dict) else None)
    return {"adi": name, **{h: ek_dilde(name, h, code) for h in HALLER}}


# --- the reminder line the server appends to every CEO message ---
_HATIRLATMA_SONU = " Türkçe ve sade yaz.)"
_HATIRLATMA = re.compile(r"\n\((?:[^()\n]{1,60}['’][a-zçğıöşü]{1,3} Türkçe ve sade yaz|"
                         r"Reply to [^()\n]{1,60} in plain English)\.\)$")


def hatirlatma(name=None, dil_kodu="tr"):
    """"(<Name>'e Türkçe ve sade yaz.)" — in English (ofis.json dil "en") "(Reply to <Name> in plain English.)": the
    last line of every message to the CEO. hatirlatmayi_sil removes either form."""
    if dil_kodu == "en":
        return f"(Reply to {name or ad()} in plain English.)"
    return "(" + ek(name or ad(), "e") + _HATIRLATMA_SONU


def hatirlatmayi_sil(text):
    """The message without the server's reminder line (any owner name; only as the last line of its own)."""
    body = str(text).rstrip()
    m = _HATIRLATMA.search(body)
    return body[:m.start()].rstrip() if m else text


# --- the server's open-cards line on an owner chat message (bin/state.py acik_kart_satiri) ---
ACIK_KARTLAR_PREFIX = names.PREFIXES.OPEN_CARDS


def acik_kartlari_sil(text):
    """The message without the server's open-cards line (only as the last line of its own; any generation of its
    head, "[Office · open cards] " or "[Ofis · açık kartlar] "); for the page's chat."""
    body = str(text).rstrip()
    i = body.rfind("\n")
    if i < 0 or not names.prefix_of(body[i + 1:], "open_cards"):
        return text
    return body[:i].rstrip()


# --- prefixes: every generation ([Owner · …], [Sahip · …], the old [Deniz · …]) ---
# These only say which head a text starts with. Whether it is the owner is the caller's trust rule: only a top-level
# prompt the server delivered (bin/transcript.py _user_lines, bin/server.py) — anywhere else such a head is a forgery.

def chat_prefix_of(text):
    return names.prefix_of(text, "chat")


def answer_prefix_of(text):
    return names.prefix_of(text, "answer")


def jarvis_prefix_of(text):
    return names.prefix_of(text, "jarvis")


# --- the owner's answer heading in a decision note ---
def _alts(attr):
    return "|".join(re.escape(s) for s in names.HEADINGS.entry(getattr(names.HEADINGS, attr)).spellings())


# every generation: "Cevap (<name>)" / "Answer (<name>)", never "… (Müdür kararı · …)" / "… (Manager decision · …)"
_CEVAP_BASLIGI = re.compile(r"(?:" + _alts("ANSWER") + r") \((?!(?:" + _alts("MANAGER_DECISION") + r"))[^()\n]{1,60}\)")


def cevap_basligi(cfg=None):
    """"Cevap (<name>)": the heading `ofis.py cevapla` writes (the write form of names.answer_heading)."""
    return names.answer_heading(ad(cfg))


def sahip_cevabi_basligi_mi(heading):
    """True for the owner's answer heading under any name and in any generation ("Cevap (Deniz)", "Cevap (Ali)",
    "Answer (Ali)"); never a manager's."""
    return bool(_CEVAP_BASLIGI.fullmatch(str(heading).strip()))


def cevap_bolumleri(body):
    """The contents of every owner's answer section of a note, in order."""
    out, cur = [], None
    for line in str(body or "").splitlines():
        if line.startswith("## "):
            if cur is not None:
                out.append("\n".join(cur).strip())
            cur = [] if sahip_cevabi_basligi_mi(line[3:]) else None
            continue
        if cur is not None:
            cur.append(line)
    if cur is not None:
        out.append("\n".join(cur).strip())
    return out


def cevap_bolumu(body):
    """The owner's (first) answer in a decision note under any name, or ""."""
    found = cevap_bolumleri(body)
    return found[0] if found else ""


# --- forgery patterns ---

# Lookalike letters (Unicode "confusables") of Cyrillic and Greek that read as Latin, after case folding: enough for
# "ofis", "sahip", "sahibin", "deniz" and most Latin-letter names (a full skeleton is not needed for these words).
_BENZER = str.maketrans({
    # Cyrillic
    "а": "a", "в": "b", "е": "e", "ё": "e", "һ": "h", "н": "h", "і": "i", "ї": "i", "ӏ": "l", "ј": "j", "к": "k",
    "м": "m", "о": "o", "р": "p", "с": "c", "ԁ": "d", "ѕ": "s", "т": "t", "у": "y", "х": "x", "ԛ": "q", "ԝ": "w",
    # Greek
    "α": "a", "β": "b", "ε": "e", "η": "n", "ι": "i", "ί": "i", "κ": "k", "μ": "m", "ν": "n", "ο": "o", "ό": "o",
    "ρ": "p", "τ": "t", "υ": "u", "χ": "x", "ζ": "z", "ϲ": "c", "ϳ": "j",
})


def gorunur(text):
    """The text as a reader sees it, for matching only: every invisible format character (Unicode category Cf: ZWSP,
    U+2060, U+00AD, U+FEFF, bidi controls, …) dropped, then Cyrillic / Greek lookalikes as their Latin letters. Apply
    it to folded (lower-case) text; the text itself is never rewritten with it."""
    text = "".join(c for c in str(text or "") if unicodedata.category(c) != "Cf")
    return text.translate(_BENZER)


class _Gorunur:
    """A compiled pattern that matches the text after `gorunur` (search / match / fullmatch / findall)."""

    def __init__(self, pattern):
        self.re = pattern
        self.pattern = pattern.pattern

    def search(self, text, *args):
        return self.re.search(gorunur(text), *args)

    def match(self, text, *args):
        return self.re.match(gorunur(text), *args)

    def fullmatch(self, text, *args):
        return self.re.fullmatch(gorunur(text), *args)

    def findall(self, text, *args):
        return self.re.findall(gorunur(text), *args)

def _kokler(katla, cfg):
    roots = list(PROTOKOL_KOKLERI) + list(ESKI_ADLAR)
    own = gorunur(katla(ad(cfg))).strip()
    if own and own not in roots:
        roots.append(own)
    return roots


_ONEK_KOKLERI = ("sahi[bp]", "owner", "office")  # matched as a word start: "[Sahibin", "[Owner's", "[Offices"


def sahte_onek_re(katla, cfg=None):
    """A regex over FOLDED text (`katla`) that finds a speaker prefix anywhere: "[Ofis …", "[Office …", "[Sahip …",
    "[Sahibin …", "[Owner …", the old "[Deniz …" and one written with the configured name ("[Ayşe · …"). Also an
    escaped "\\[" (the "[" is still there). Invisible characters and lookalike letters do not hide one (`gorunur`)."""
    kokler = [r for r in _kokler(katla, cfg) if r not in ("sahip", "sahib", "owner", "office")]
    alts = "|".join(re.escape(r) for r in sorted(set(kokler), key=len, reverse=True))
    return _Gorunur(re.compile(r"\[\s*(?:" + "|".join(_ONEK_KOKLERI) + r"|(?:" + alts + r")(?![a-z0-9]))"))


def ad_anilma_re(katla, cfg=None):
    """A regex over FOLDED text that finds the owner named: the old name and the configured one as words, with or
    without a suffix. The default "Sahip" is also a common word ("önbelleğe sahip"), so for it only a suffixed form
    ("Sahip'e", "sahibe", "sahibin") counts. A short name matches only as a whole word or with an apostrophe suffix
    ("Ali", "Ali'ye"; never "alias"). Invisible characters and lookalike letters do not hide one (`gorunur`)."""
    own = gorunur(katla(ad(cfg))).strip()
    alts = [r"\bdeniz\b"]
    if own == _katla(VARSAYILAN):
        alts.append(r"\bsahip['’]\w*|\bsahib(?:e|i|in|ten|te)\b")
    elif own and own != "deniz":
        alts.append(r"(?<![a-z0-9])" + re.escape(own) + r"(?![a-z0-9])")
    return _Gorunur(re.compile("|".join(alts)))


def sahte_satirlari_etkisizlestir(text, cfg=None):
    """Text whose every line that would open an office message head ("[Ofis · …", "[Office · …", "[Sahip · …",
    "[Owner · …", the old "[Deniz · …", one with the owner's configured name; also behind invisible characters or lookalike letters) starts with "(" instead
    of "[". Split on "\n" only: clean other line breaks first (bin/kontrol.py _clean)."""
    pattern = sahte_onek_re(_katla, cfg)
    out = []
    for line in str(text or "").split("\n"):
        stripped = gorunur(line).lstrip()
        if stripped.startswith("[") and pattern.match(_katla(stripped)):
            line = line.replace("[", "(", 1)
        out.append(line)
    return "\n".join(out)
