"""The one-way Notion copy (the owner, 2026-12-26): the server copies group reports, decisions and, when ticked, the
morning summary to one Notion page. The notes on this computer stay the real ones; nothing is ever read back into the
office, and Notion being down changes nothing here: the copy goes later.

    "notion": {"enabled": true, "page": "<page id>", "projects": {"blog": "<since>"}, "summaries_since": "<since>"}

What goes (_izinli): a note of Reports / Decisions whose frontmatter names only ticked projects and that was made after the
project was ticked, by its own date (_dogum: a file's time moves when an old card is answered or a folder is synced) as
well as its file's; a morning summary of a day from its box's tick on (it covers every project: its own box, refused while
a project is isolated). Never a job note, never an isolated project's note, never a note whose name or text meets one of
the owner's privacy rules (adimlar.forbidden): such a note stays here and is counted for the Settings tab. Not sent: the
frontmatter and a report's Corrections section (it quotes the output of failed Checks). What is left can still quote a
session's words, file names and review findings: the Settings tab says so. Off by default; written only by the Settings tab (kaydet: islem "notion" of bin/ayarlar.py), which first reads
the page with the key.

The key (a Notion connection's token) lives in the macOS Keychain only (account office, service office-notion), is read by
a fixed command right before a round and is sent only to api.notion.com (no redirect is followed). It is in no file, log,
answer or error the office makes; switching the copy off deletes it. The service's error texts are never shown or logged, only their code.

In Notion: under the chosen page one page per kind, under it one page per note, titled "<heading> · <note name>" (the
note's name makes it unique). A changed note replaces the content of its page. State: state/notion/pages.json (note -> page
id, digest) and state/notion/sent-YYYY-MM.jsonl (time, project, operation, note, page, result; never the text).

A create whose result is unknown (a timeout, a 5xx, a crash) is never simply repeated: the attempt is on disk before the
request, and the next round first looks for a page with that title under the same parent. A page the owner deleted in
Notion is not made again. 429 / 529 wait for Retry-After; 5xx and a dead network back off up to an hour; a refused key or
page waits an hour or for the next save on the Settings tab.
"""
import hashlib
import json
import os
import re
import stat
import subprocess
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from urllib.parse import quote, urlsplit

import adimlar
import dil
import jobs
import launch
import names
import notyolu
import yasaklar

API = "https://api.notion.com/v1/"
SURUM = "2026-12-01"
C = names.CONFIG
B = C.NOTION
M = dil.Metin
RAPOR, KARAR, OZET = names.VAULT_DIRS.REPORTS, names.VAULT_DIRS.DECISIONS, names.VAULT_DIRS.SUMMARIES
TURLER = {RAPOR: dil.N_("Raporlar"), KARAR: dil.N_("Kararlar"), OZET: dil.N_("Sabah özetleri")}
ANAHTAR_BICIMI = re.compile(r"[A-Za-z0-9_-]{20,200}")
SAYFA_NO = re.compile(r"(?<![0-9a-f])([0-9a-f]{32})(?![0-9a-f])")
MAX_NOT = 512 * 1024  # a larger note is not a report; read like bin/notyolu.py
MAX_SATIR, MAX_BAYT = 1500, 200_000  # Notion: 5,000 blocks and 500 KB a request
MAX_CEVAP = 4 * 1024 * 1024
TUR_BASINA = 30  # notes a round
ARA_S = 0.4  # between two requests: 180 a minute are allowed
SAKIN_S = 20  # a note still being written waits for the next round
YENIDEN_BAK_S = 60  # an unknown create is looked up after this long
SAAT = 3600

ANAHTAR_YOK = dil.N_("Notion anahtarı bulunamadı; Ayarlar'da yeniden yapıştır.")
ANAHTAR_RED = dil.N_("Notion anahtarı kabul etmedi; Ayarlar'da yenisini yapıştır.")
IZIN_YOK = dil.N_("Notion bağlantısının izni yetmiyor; içerik okuma, ekleme ve güncelleme izinlerini aç.")
SAYFA_YOK = dil.N_("Notion sayfası açılamadı: silinmiş ya da bağlantıya açık değil.")
ULASILAMADI = dil.N_("Notion'a ulaşılamadı; ofis kendiliğinden yeniden dener.")
OZET_KAPALI = dil.N_("Sabah özeti bütün projeleri anlatır; {ad} dışarıya kapalı olduğu için gönderilemez.")
BEKLET = dil.N_("Notion şu an istek kabul etmiyor; ofis kendiliğinden yeniden dener.")


class Red(Exception):
    """An answer that is not 2xx, or none at all (durum 0). belirsiz: a write may have been saved."""

    def __init__(self, durum, kod="", bekle=None, kayitli=None):
        self.durum, self.kod, self.bekle, self.kayitli = durum, kod, bekle, kayitli
        self.belirsiz = durum == 0 or (durum >= 500 and durum != 529)
        super().__init__(f"{durum} {kod}".strip())


class Kapandi(Exception):
    """The copy was switched off or changed during a round: nothing more is sent in it."""


class Dur(Exception):
    """Stops the round: nothing more is sent for sure_s seconds (None: the growing backoff)."""

    def __init__(self, metin, sure_s=None):
        self.metin, self.sure_s = metin, sure_s
        super().__init__(metin)


# --- the key ---

def _kasa_komutu(args, girdi=None):
    """/usr/bin/security with args; (exit code, output). The tests replace it; under OFIS_TEST the real one never runs."""
    if os.environ.get(yasaklar.TEST_ENV):
        return 1, ""
    try:
        p = subprocess.run(["/usr/bin/security", *args], input=girdi, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return 1, ""
    return p.returncode, p.stdout


def anahtar_oku():
    kod, cikti = _kasa_komutu(["find-generic-password", "-a", "office", "-s", "office-notion", "-w"])
    deger = (cikti or "").strip()
    return deger if kod == 0 and ANAHTAR_BICIMI.fullmatch(deger) else None


def anahtar_yaz(deger):
    """True when the key is stored. It goes through stdin, never through an argument every process can list."""
    if not ANAHTAR_BICIMI.fullmatch(deger):
        return False
    _kasa_komutu(["-i"], f"add-generic-password -U -a office -s office-notion -w {deger}\n")
    return anahtar_oku() == deger  # the interactive mode's exit code says nothing about the command


def anahtar_sil():
    """True when no key is left (44: there was none)."""
    return _kasa_komutu(["delete-generic-password", "-a", "office", "-s", "office-notion"])[0] in (0, 44)


# --- the service ---

class _Yonlendirmesiz(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **kw):  # noqa: ARG002 — a redirect would carry the key to another address
        return None


_acici = urllib.request.build_opener(_Yonlendirmesiz)


def istek(anahtar, yontem, yol, govde=None, taban=API, sure=30):
    """One request; the answer's JSON object. Raises Red."""
    veri = None if govde is None else json.dumps(govde, ensure_ascii=False).encode()
    r = urllib.request.Request(taban + yol, data=veri, method=yontem, headers={
        "Authorization": f"Bearer {anahtar}", "Notion-Version": SURUM, "Content-Type": "application/json",
        "User-Agent": "office"})
    try:
        with _acici.open(r, timeout=sure) as cevap:
            data = json.loads(cevap.read(MAX_CEVAP) or b"{}")
    except urllib.error.HTTPError as e:
        with e:
            try:
                data = json.loads(e.read(MAX_CEVAP) or b"{}")
            except (OSError, ValueError):
                data = {}
            data = data if isinstance(data, dict) else {}
            ek = data.get("additional_data") if isinstance(data.get("additional_data"), dict) else {}
            kod = data.get("code") if isinstance(data.get("code"), str) else ""
            engel = "public_api_request_blocked" in json.dumps(ek)
            try:
                bekle = min(max(int(e.headers.get("Retry-After", "")), 1), SAAT)
            except ValueError:
                bekle = None
            raise Red(e.code, "public_api_request_blocked" if engel else re.sub(r"[^a-z_]", "", kod)[:60], bekle,
                      _kimlik(ek.get("committed_resource_id"))) from None
    except (OSError, ValueError, urllib.error.URLError):  # no answer, or one that is no JSON
        raise Red(0) from None
    if not isinstance(data, dict):
        raise Red(0)
    return data


def _kimlik(value):
    """A page id as 32 hex digits, or None."""
    text = value.replace("-", "").lower() if isinstance(value, str) else ""
    return text if re.fullmatch(r"[0-9a-f]{32}", text) else None


def sayfa_no(metin):
    """The page id in a Notion page link (or a bare id), or None."""
    metin = metin.strip() if isinstance(metin, str) else ""
    if _kimlik(metin):
        return _kimlik(metin)
    try:
        u = urlsplit(metin)
        host = (u.hostname or "").lower()
    except ValueError:
        return None
    if u.scheme != "https" or not any(host == h or host.endswith("." + h) for h in ("notion.so", "notion.com", "notion.site")):
        return None
    son = u.path.rstrip("/").rsplit("/", 1)[-1].lower()
    bulunan = SAYFA_NO.findall(son) or ([_kimlik(son[-36:])] if _kimlik(son[-36:]) else [])
    return bulunan[-1] if bulunan else None


def _copte(sayfa):
    return sayfa.get("in_trash") is True or sayfa.get("archived") is True


# --- the settings ---

def _an(value):
    """An ISO time as a timestamp, or None."""
    try:
        return datetime.fromisoformat(value).timestamp()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def ayar(cfg):
    """{sayfa, projeler: {name: since}, ozet: since | None}, or None while the copy is off or its block is broken. Only
    registered, not isolated projects count."""
    b = (cfg or {}).get(B)
    if not isinstance(b, dict) or b.get(B.ENABLED) is not True or not _kimlik(b.get(B.PAGE)):
        return None
    kayitli = cfg.get(C.PROJECTS) if isinstance(cfg.get(C.PROJECTS), dict) else {}
    secili = b.get(B.PROJECTS) if isinstance(b.get(B.PROJECTS), dict) else {}
    projeler = {ad: _an(an) for ad, an in secili.items()
                if ad in kayitli and not launch.isolated(cfg, ad) and _an(an) is not None}
    # the summary tells about every project, so an isolated one keeps it here
    ozet_an = None if any(launch.isolated(cfg, ad) for ad in kayitli) else _an(b.get(B.SUMMARIES_SINCE))
    return {"sayfa": _kimlik(b[B.PAGE]), "projeler": projeler, "ozet": ozet_an} if projeler or ozet_an else None


def _dogum(rel, meta):
    """When the note was made, by its own date: a decision's asked, a summary's day (its name), a report's first writing
    (a rewritten report counts from its first job's start). "" when it has none: such a note stays here."""
    F = names.FM_KEYS
    klasor, ad = rel.rsplit("/", 1)
    if klasor in names.dirs(OZET, "vault_dirs"):
        return ad[:10]
    if klasor in names.dirs(KARAR, "vault_dirs"):
        return str(meta.get(F.ASKED) or "")
    return str(meta.get(F.WRITTEN if str(meta.get(F.VERSION) or "1") == "1" else F.STARTED) or "")


def _sonra(dogum, an):
    """Is the note's own date at or after the moment `an`? A date without a time counts by its day."""
    if re.fullmatch(r"\d{4}-\d\d-\d\d", dogum):
        return dogum >= datetime.fromtimestamp(an).strftime("%Y-%m-%d")
    return (_an(dogum) or 0) >= int(an)


ALANLAR = ("acik", "sayfa", "anahtar", "projeler", "ozetler")


def kaydet(config_path, durum_dir, govde, taban=API):
    """The Settings tab's save: {acik, sayfa, anahtar, projeler, ozetler}. Switching on reads the page with the key
    first; switching off stops the next request and deletes the key. Returns whether the key is in order (stored, or gone
    after switching off). Raises ayarlar.Hata (nothing written)."""
    import ayarlar  # here, not at the top: bin/ayarlar.py imports this module
    if govde.get("acik") is False:
        def kapat(data):
            if isinstance(data.get(B), dict):
                data[B][B.ENABLED] = False
        ayarlar.yaz(config_path, kapat)
        return anahtar_sil()
    projeler, anahtar = govde.get("projeler"), govde.get("anahtar")
    hatalar = []
    if govde.get("acik") is not True or not isinstance(govde.get("ozetler"), bool) or not isinstance(anahtar, str) \
            or not isinstance(projeler, list) or not all(isinstance(p, str) for p in projeler):
        raise ayarlar.Hata(400, [M("Notion ayarları okunamadı; sayfayı yenileyip tekrar dene.")])
    sayfa, anahtar = sayfa_no(govde.get("sayfa")), anahtar.strip()
    if not sayfa:
        hatalar.append(M("Notion'daki sayfanın bağlantısını yapıştır (https://www.notion.so/… ile başlar).", "sayfa"))
    if anahtar and not ANAHTAR_BICIMI.fullmatch(anahtar):
        hatalar.append(M("Bu bir Notion anahtarına benzemiyor; baştan sona kopyalayıp yapıştır.", "anahtar"))
    if not projeler and not govde["ozetler"]:
        hatalar.append(M("En az bir proje ya da sabah özetini işaretle.", "projeler"))
    kullanilan = anahtar or anahtar_oku()
    if not kullanilan:
        hatalar.append(M("Notion bağlantısının anahtarını yapıştır.", "anahtar"))
    if hatalar:
        raise ayarlar.Hata(400, hatalar)
    try:
        bilgi = istek(kullanilan, "GET", f"pages/{sayfa}", taban=taban, sure=15)
    except Red as e:
        if e.durum == 401:
            raise ayarlar.Hata(400, [M("Notion bu anahtarı kabul etmedi.", "anahtar")]) from None
        if e.durum == 403:
            raise ayarlar.Hata(400, [M(IZIN_YOK, "anahtar")]) from None
        if e.durum in (400, 404):
            raise ayarlar.Hata(400, [M("Bu sayfa açılamadı. Notion'da sayfanın ••• menüsünden Bağlantılar'a girip "
                                       "bağlantını ekle, sonra yeniden kaydet.", "sayfa")]) from None
        raise ayarlar.Hata(409, [M("Notion'a ulaşılamadı; ayar kaydedilmedi. Biraz sonra yeniden dene.")]) from None
    if _copte(bilgi):
        raise ayarlar.Hata(400, [M("Bu sayfa Notion'da çöp kutusunda; başka bir sayfa seç.", "sayfa")])
    simdi = datetime.now().astimezone().isoformat(timespec="seconds")

    def ac(data):
        kayitli = data.get(C.PROJECTS) if isinstance(data.get(C.PROJECTS), dict) else {}
        kapali = [ad for ad in kayitli if launch.isolated(data, ad)]
        if govde["ozetler"] and kapali:
            raise ayarlar.Hata(400, [M(OZET_KAPALI, "ozetler", ad=", ".join(kapali))])
        for ad in projeler:
            if ad not in kayitli:
                raise ayarlar.Hata(400, [M("'{ad}' adında bir proje yok.", "projeler", ad=ad)])
            if launch.isolated(data, ad):
                raise ayarlar.Hata(400, [M("{ad} dışarıya kapalı bir proje; notları Notion'a gönderilemez.",
                                           "projeler", ad=ad)])
        eski = data.get(B) if isinstance(data.get(B), dict) and data[B].get(B.ENABLED) is True else {}
        once = eski.get(B.PROJECTS) if isinstance(eski.get(B.PROJECTS), dict) else {}
        # a project counts from the moment it was ticked: the notes written before stay here
        yeni = {B.ENABLED: True, B.PAGE: sayfa,
                B.PROJECTS: {ad: once[ad] if _an(once.get(ad)) else simdi for ad in dict.fromkeys(projeler)}}
        if govde["ozetler"]:
            yeni[B.SUMMARIES_SINCE] = eski[B.SUMMARIES_SINCE] if _an(eski.get(B.SUMMARIES_SINCE)) else simdi
        data[B] = yeni
    with open(config_path, encoding="utf-8") as f:
        ac(names.canon_config(json.load(f)))  # a refused choice stores no key
    # the key first and outside the job lock: a locked Keychain may take long, and the whole office waits for that lock
    onceki = anahtar_oku() if anahtar else None
    if anahtar and not anahtar_yaz(anahtar):
        raise ayarlar.Hata(409, [M("Anahtar bu bilgisayarın Anahtar Zinciri'ne yazılamadı; ayar kaydedilmedi.")])
    try:
        ayarlar.yaz(config_path, ac)
    except BaseException:
        if anahtar:
            _ = anahtar_yaz(onceki) if onceki else anahtar_sil()
        raise
    return True


def ozet(cfg, durum_dir):
    """The Settings tab's block: the settings (never the key) and how the copy is doing."""
    b = (cfg or {}).get(B) if isinstance((cfg or {}).get(B), dict) else {}
    acik, sayfa = b.get(B.ENABLED) is True, _kimlik(b.get(B.PAGE))
    secili = b.get(B.PROJECTS) if isinstance(b.get(B.PROJECTS), dict) else {}
    kayitli = (cfg or {}).get(C.PROJECTS) if isinstance((cfg or {}).get(C.PROJECTS), dict) else {}
    d = _durum_oku(durum_dir) if durum_dir else {}
    notlar = (d.get("hedefler", {}).get(sayfa) or {}).get("notlar") or {}
    yalitilmis = [ad for ad in kayitli if launch.isolated(cfg, ad)]
    hata = dil.t(d["hata"], cfg) if acik and isinstance(d.get("hata"), str) else ""
    if acik and not hata and yalitilmis and b.get(B.SUMMARIES_SINCE):  # isolated after the box was ticked
        hata = dil.t(OZET_KAPALI, cfg, ad=", ".join(yalitilmis))
    return {"acik": acik, "sayfa": f"https://www.notion.so/{sayfa}" if sayfa else "",
            "projeler": [ad for ad in secili if ad in kayitli], "ozetler": bool(b.get(B.SUMMARIES_SINCE)),
            "yalitilmis": yalitilmis,
            "gonderilen": sum(1 for k in notlar.values() if k.get("id") and k.get("ozet")),
            "son": d.get("son") or "", "bekleyen": d.get("bekleyen") or 0, "gizli": d.get("gizli") or 0,
            "reddedilen": sum(1 for k in notlar.values() if k.get("red")),
            "hata": hata}


# --- the state ---

def _klasor(durum_dir):
    return os.path.join(durum_dir, names.STATE_DIRS.NOTION)


def _durum_oku(durum_dir):
    """The state file; {} when there is none. A damaged one stops the copy: starting over would send every note twice."""
    try:
        with open(os.path.join(_klasor(durum_dir), "pages.json"), encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return {"hata": BOZUK}
    return data if isinstance(data, dict) and isinstance(data.get("hedefler", {}), dict) else {"hata": BOZUK}


BOZUK = dil.N_("Notion kopyasının kaydı okunamıyor; aynı notlar iki kez gitmesin diye gönderme durdu.")


# --- a note as Notion-flavored Markdown (markdown_version v2) ---

CIT = re.compile(r"^((?:\s*>)*\s*)(`{3,}|~{3,})")
KOD = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")
DUZELTMELER = re.compile(r"^## (?:%s)[ \t]*\n.*?(?=^## |\Z)" % "|".join(
    map(re.escape, names.label_aliases("CORRECTIONS"))), re.M | re.S)  # bin/rapor.py report_text
BAG = re.compile(r"!?\[\[([^\]|#\\]*)(#[^\]|\\]*)?(?:\\?\|([^\]]*))?\]\]")
LISTE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s")
CIZGI = re.compile(r"^\s*([-*_])(?:\s*\1){2,}\s*$")


def _duz(parca):
    """A piece of a line outside inline code: note links as their names, no local link or picture, tags and formulas
    literal."""
    parca = BAG.sub(lambda m: m.group(3) or m.group(1) or (m.group(2) or "")[1:], parca)
    parca = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", parca)
    parca = re.sub(r"\[([^\]]+)\]\((?!https?://)[^)]*\)", r"\1", parca)
    return re.sub(r"(?<!\\)(<|\$|\[(?=\^))", r"\\\1", parca)


def _satir(line):
    out, i = [], 0
    for m in KOD.finditer(line):
        out += [_duz(line[i:m.start()]), m.group(0)]
        i = m.end()
    return "".join(out) + _duz(line[i:])


def _tur(line):
    if not line.strip():
        return "bos"
    if re.match(r"^\s*>", line):
        return "alinti"
    if re.match(r"^#{1,6}\s", line):
        return "baslik"
    if CIZGI.match(line):
        return "cizgi"
    if LISTE.match(line):
        return "liste"
    return "tablo" if re.match(r"^\s*\|", line) else "metin"


def cevir(metin):
    """The note's body in Notion's Markdown: a blank line between blocks, a kept line break inside a paragraph."""
    out, onceki, cit, yorum = [], "bos", None, False

    def ekle(tur, line):
        nonlocal onceki
        ayni = tur == onceki and tur in ("liste", "tablo", "alinti", "metin")
        if tur != "bos" and onceki != "bos" and not ayni:
            out.append("")
        if tur != "bos" or onceki != "bos":
            out.append(line)
        onceki = tur

    satirlar = metin.replace("\r\n", "\n").split("\n")

    def kapanir(i, alintida):
        """Does a comment left open on line i end later (inside a quote: within that quote)?"""
        for sonraki in satirlar[i + 1:]:
            if alintida and not sonraki.lstrip().startswith(">"):
                return False
            if "-->" in sonraki:
                return True
        return False

    for i, line in enumerate(satirlar):
        line = line.rstrip()
        if cit:
            on, isaret = cit
            ic = re.sub(r"^(\s*>)+\s?", "", line) if ">" in on else line
            if ">" not in on or line.lstrip().startswith(">"):
                out.append(line)
                if re.fullmatch(re.escape(isaret[0]) + "{%d,}" % len(isaret), ic.strip()):
                    cit = None
                continue
            out.append(on.rstrip() + " " + isaret)  # the quote ended with its code block open
            cit = None
        dolu = bool(line.strip())
        if yorum:  # inside a comment that began on an earlier line: hidden here as in Obsidian
            if "-->" not in line:
                continue
            line, yorum = line.split("-->", 1)[1], False
        if "<!--" in KOD.sub("", line):
            line = re.sub(r"<!--.*?-->", "", line)
            if "<!--" in KOD.sub("", line) and kapanir(i, line.lstrip().startswith(">")):
                line, yorum = line[:line.rindex("<!--")].rstrip(), True
        if dolu and not line.strip():
            continue
        m = CIT.match(line)
        if m:
            cit = (m.group(1), m.group(2))
            ekle("alinti" if ">" in m.group(1) else "kod", line)
            continue
        tur = _tur(line)
        if tur == "metin" and onceki == "liste" and line[:1].isspace():
            tur = "liste"  # the item goes on
        elif tur == "metin":
            line = line.lstrip()
        if tur == "baslik":
            line = re.sub(r"^#{5,6}", "####", line)
        kirik = tur == onceki and tur in ("metin", "alinti") and not CIT.match(out[-1]) and (tur == "metin" or all(
            _tur(re.sub(r"^\s*>\s?", "", x)) == "metin" for x in (out[-1], line)))
        if kirik and not out[-1].endswith("\\"):
            out[-1] += "\\"
        ekle(tur, _satir(line))
    if cit:
        out.append((cit[0] if ">" in cit[0] else "") + cit[1])
    return "\n".join(out).strip("\n")


def sayfa_metni(ad, govde, projeler, cfg):
    """(title, Markdown) of a note's page; ad: the note's name without ".md"."""
    m = re.match(r"\s*# +(.+)\n?", govde)
    baslik = _satir(m.group(1)).replace("`", "").replace("\\", "").strip()[:150] if m else ""
    govde = govde[m.end():] if m else govde
    satirlar = govde.split("\n")
    kisa = "\n".join(satirlar[:MAX_SATIR]).encode()[:MAX_BAYT].decode("utf-8", "ignore")
    parcalar = ["> " + dil.t("Ofisin notunun kopyası. Burada yaptığın değişiklik ofise gitmez ve not değişince silinir.",
                             cfg)]
    if projeler:
        parcalar.append(_satir(dil.t("Proje: {ad}", cfg, ad=", ".join(projeler))))
    parcalar.append(cevir(kisa))
    if len(kisa) < len(govde):
        parcalar.append(dil.t("Not uzun olduğu için burada kesildi; tamamı ofisin not klasöründe.", cfg))
    return (baslik if ad in baslik else f"{baslik} · {ad}" if baslik else ad), "\n\n".join(p for p in parcalar if p)


# --- the worker ---

class NotionKopya:
    """The server's pass: tur() sends what is new or changed, at most TUR_BASINA notes."""

    def __init__(self, cfg, durum_dir, log=None, taban=API, saat=time.time, uyu=time.sleep):
        self.cfg = cfg  # a callable: office.json as it is now
        self.durum_dir = durum_dir
        self.log = log or (lambda line: None)
        self.taban, self.saat, self.uyu = taban, saat, uyu
        self.bekle_son = 0.0  # nothing is sent before this time
        self.ust_uste = 0  # rounds in a row that ended in an outage
        self._bilgiler = {}  # note -> (stat, privacy rules, projects, private?): not read again while unchanged
        self._lock = threading.Lock()
        self.d, self.a = {}, None  # the state and the settings of the running round

    def hemen(self):
        """The settings were saved: the next round does not wait."""
        self.bekle_son, self.ust_uste = 0.0, 0

    def run(self, stop_event, interval=60):
        while not stop_event.is_set():
            try:
                self.tur()
            except Exception as e:  # noqa: BLE001 — never stops the server
                self.log(f"ofis: Notion kopyası hatası: {type(e).__name__}")
            stop_event.wait(interval)

    def tur(self):
        """One round; how many notes are up to date in Notion after it."""
        with self._lock:
            cfg = self.cfg()
            a = ayar(cfg)
            if a is None or self.saat() < self.bekle_son:
                return 0
            self.d, self.a = _durum_oku(self.durum_dir), a
            if self.d.get("hata") == BOZUK:
                return 0
            hedef = self.d.setdefault("hedefler", {}).setdefault(a["sayfa"], {"klasorler": {}, "notlar": {}})
            adaylar, gizli = self._adaylar(cfg, a, hedef["notlar"])
            giden, hata = 0, None
            try:
                if adaylar:
                    anahtar = anahtar_oku()
                    if not anahtar:
                        raise Dur(ANAHTAR_YOK, SAAT)
                    for aday in adaylar[:TUR_BASINA]:
                        giden += self._gonder(cfg, a, anahtar, hedef, aday)
                self.ust_uste = 0
            except Kapandi:
                pass
            except Dur as e:
                hata = e.metin
                self.ust_uste += 1
                self.bekle_son = self.saat() + (e.sure_s or min(60 * 2 ** (self.ust_uste - 1), SAAT))
                self.log(f"ofis: Notion kopyası bekliyor: {hata}")
            yeni = {"bekleyen": max(len(adaylar) - giden, 0), "gizli": gizli, "hata": hata}
            if any(self.d.get(k) != v for k, v in yeni.items()):
                self.d.update(yeni)
                self._yaz()
            return giden

    # what to send

    def _adaylar(self, cfg, a, notlar):
        """([(rel, folder kind, stat)] oldest first, how many were kept back by the privacy rules)."""
        vault = os.path.expanduser(cfg.get(C.VAULT_FOLDER) or "")
        if not vault or not os.path.isdir(vault):
            return [], 0
        kurallar = yasaklar.kurallar()
        out, gizli, gorulen = [], 0, set()
        for tur in TURLER:
            if tur == OZET and a["ozet"] is None or tur != OZET and not a["projeler"]:
                continue
            for klasor in names.dirs(tur, "vault_dirs"):
                yol = os.path.join(vault, klasor)
                if os.path.islink(yol) or not os.path.isdir(yol):
                    continue
                for dosya in os.listdir(yol):
                    if not dosya.endswith(".md") or dosya.startswith("."):
                        continue
                    rel = f"{klasor}/{dosya}"
                    try:
                        s = os.lstat(os.path.join(yol, dosya))
                    except OSError:
                        continue
                    if not stat.S_ISREG(s.st_mode) or self.saat() - s.st_mtime < SAKIN_S:
                        continue
                    if s.st_mtime < min([*a["projeler"].values()] if tur != OZET else [a["ozet"]]):
                        continue
                    iz = [s.st_mtime_ns, s.st_size]
                    gorulen.add(rel)
                    bilgi = self._bilgiler.get(rel)
                    if not bilgi or bilgi[0] != iz or bilgi[1] is not kurallar:
                        okunan = self._oku(vault, rel)
                        if okunan is None:
                            continue
                        bilgi = self._bilgiler[rel] = (iz, kurallar, *okunan[:3])
                    kayit = notlar.get(rel) or {}
                    if not self._izinli(tur, bilgi[2], s.st_mtime, bilgi[4], a, bool(kayit.get("id"))):
                        continue
                    if bilgi[3]:
                        gizli += 1
                        continue
                    if kayit.get("silindi") or kayit.get("iz") == iz:
                        continue
                    out.append((rel, tur, iz))
        self._bilgiler = {k: v for k, v in self._bilgiler.items() if k in gorulen}
        return sorted(out, key=lambda x: x[2][0]), gizli

    @staticmethod
    def _izinli(tur, projeler, mtime, dogum, a, gitti):
        """gitti: a copy is in Notion already, so a change may follow whatever the note's own date is."""
        anlar = [a["ozet"]] if tur == OZET else [a["projeler"].get(p) for p in projeler]
        return bool(anlar) and all(an is not None and mtime >= an and (gitti or _sonra(dogum, an)) for an in anlar)

    @staticmethod
    def _oku(vault, rel):
        """(projects, private?, its own date, body) of a note, or None when it cannot be read whole."""
        try:
            with os.fdopen(notyolu._ac(os.path.realpath(vault), rel.replace("/", os.sep)), "rb") as f:
                if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                    return None
                ham = f.read(MAX_NOT + 1)
        except OSError:
            return None
        if len(ham) > MAX_NOT:
            return None
        metin = ham.decode("utf-8", "replace")
        _, meta, govde = jobs.parse(metin.replace("\r\n", "\n"))
        projeler = [p.strip() for p in str(meta.get(names.FM_KEYS.PROJECT) or "").split(",") if p.strip()]
        return projeler, adimlar.forbidden(rel) or adimlar.forbidden(metin), _dogum(rel, meta), govde

    # sending

    def _gonder(self, cfg, a, anahtar, hedef, aday):
        """Sends one note; 1 when it is up to date in Notion. Raises Dur."""
        rel, tur, iz = aday
        okunan = self._oku(os.path.expanduser(cfg[C.VAULT_FOLDER]), rel)
        # read again right before it leaves: it may have changed since the list was made
        kayit = hedef["notlar"].get(rel) or {}
        if okunan is None or okunan[1] or not self._izinli(tur, okunan[0], iz[0] / 1e9, okunan[2], a, bool(kayit.get("id"))):
            return 0
        hedef["notlar"][rel] = kayit
        ad = rel.rsplit("/", 1)[-1][:-3]
        govde = DUZELTMELER.sub("", okunan[3]) if tur == RAPOR else okunan[3]
        baslik, metin = sayfa_metni(ad, govde, okunan[0] if tur != OZET else [], cfg)
        parmak = hashlib.sha256(f"{baslik}\n{metin}".encode()).hexdigest()
        if parmak in (kayit.get("ozet"), kayit.get("red")):  # the text is the same, or Notion refused this very text
            kayit["iz"] = iz
            self._yaz()
            return 1
        yeni = not kayit.get("id")
        try:
            if yeni:
                ust = self._klasor_sayfasi(cfg, a, anahtar, hedef, tur)
                if not ust:
                    return 0
                bulunan = self._ac(anahtar, ust, baslik, metin, kayit)
                if bulunan is None:
                    return 0
                yeni = bulunan == "acildi"
            if not yeni:
                self._cagir(anahtar, "PATCH", f"pages/{kayit['id']}/markdown", {
                    "markdown_version": "v2", "type": "replace_content", "replace_content": {"new_str": metin}})
        except Red as e:
            self._red(a, anahtar, hedef, tur, kayit, parmak, iz, e)
            self._kaydet(rel, okunan[0], "create" if yeni else "replace", kayit.get("id"), str(e))
            return 0
        kayit.pop("red", None)
        kayit.update(ozet=parmak, iz=iz)
        self.d["son"] = datetime.now().astimezone().isoformat(timespec="seconds")
        self._yaz()
        self._kaydet(rel, okunan[0], "create" if yeni else "replace", kayit["id"], "ok")
        return 1

    def _red(self, a, anahtar, hedef, tur, kayit, parmak, iz, e):
        """A refused note (400, 404, 413 …): is it the note, its page, or the page above it?"""
        if kayit.get("id"):
            if self._var_mi(anahtar, kayit["id"]):
                kayit.update(red=parmak, iz=iz)
            elif self._var_mi(anahtar, a["sayfa"]):
                kayit["silindi"] = True  # the owner deleted the copy: it stays deleted
            else:
                raise Dur(SAYFA_YOK, SAAT)
        elif self._var_mi(anahtar, hedef["klasorler"].get(tur, {}).get("id")):
            kayit.update(red=parmak, iz=iz)
        else:
            hedef["klasorler"].pop(tur, None)  # the kind's page is gone: made again in the next round
        self._yaz()

    def _var_mi(self, anahtar, sayfa):
        if not sayfa:
            return False
        try:
            return not _copte(self._cagir(anahtar, "GET", f"pages/{sayfa}"))
        except Red:
            return False

    def _klasor_sayfasi(self, cfg, a, anahtar, hedef, tur):
        """The page that holds this kind's notes, made on first use."""
        kayit = hedef["klasorler"].setdefault(tur, {})
        if not kayit.get("id"):
            # its first title is kept: a changed display language must not make a second page
            baslik = kayit.setdefault("baslik", dil.t(TURLER[tur], cfg))
            try:
                self._ac(anahtar, a["sayfa"], baslik, None, kayit)
            except Red:
                raise Dur(SAYFA_YOK, SAAT) from None
        return kayit.get("id")

    def _ac(self, anahtar, ust, baslik, metin, kayit):
        """Makes a page and puts its id into kayit: "acildi", or "bulundu" for a page an earlier attempt with an unknown
        result had made; None: too early to look."""
        if kayit.get("denendi"):
            if self.saat() - kayit["denendi"] < YENIDEN_BAK_S:
                return None
            bulunan = self._cocuk(anahtar, ust, kayit.get("denenen") or baslik)  # the title that was sent then
            if bulunan:
                kayit["id"] = bulunan
                kayit.pop("denendi")
                kayit.pop("denenen", None)
                self._yaz()
                return "bulundu"
        kayit.update(denendi=self.saat(), denenen=baslik)
        self._yaz()  # on disk before the request: a crash in between is an unknown result too
        govde = {"parent": {"page_id": ust},
                 "properties": {"title": {"title": [{"type": "text", "text": {"content": baslik}}]}}}
        if metin is not None:
            govde.update(markdown_version="v2", markdown=metin)
        try:
            kimlik = _kimlik(self._cagir(anahtar, "POST", "pages", govde, belirsiz_kalir=True).get("id"))
        except Red as e:
            if not e.belirsiz:
                kayit.pop("denendi", None)
                kayit.pop("denenen", None)
                self._yaz()
                self._genel(e)
                raise
            kimlik = e.kayitli
            if not kimlik:
                self._genel(e)
        if not kimlik:
            raise Dur(ULASILAMADI)
        kayit["id"] = kimlik
        kayit.pop("denendi", None)
        kayit.pop("denenen", None)
        self._yaz()
        return "acildi"

    def _cocuk(self, anahtar, ust, baslik):
        """The id of the page titled baslik right under ust, or None."""
        imlec = ""
        for _ in range(100):
            d = self._cagir(anahtar, "GET", f"blocks/{ust}/children?page_size=100"
                            + (f"&start_cursor={quote(imlec, safe='')}" if imlec else ""))
            for b in d.get("results") or []:
                if isinstance(b, dict) and b.get("type") == "child_page" and not _copte(b) \
                        and str((b.get("child_page") or {}).get("title") or "").strip() == baslik.strip():
                    return _kimlik(b.get("id"))
            imlec = d.get("next_cursor") if d.get("has_more") else None
            if not isinstance(imlec, str) or not imlec:
                return None
        raise Dur(ULASILAMADI, SAAT)  # not seen to the end: never guess that the page is missing

    def _cagir(self, anahtar, yontem, yol, govde=None, belirsiz_kalir=False):
        """One paced request. Raises Dur for what concerns every note, Red for what concerns this one, Kapandi when the
        owner switched the copy off or changed it since the round began."""
        self.uyu(ARA_S)
        if ayar(self.cfg()) != self.a:
            raise Kapandi
        try:
            return istek(anahtar, yontem, yol, govde, self.taban)
        except Red as e:
            if not belirsiz_kalir:
                self._genel(e)
            raise

    @staticmethod
    def _genel(e):
        if e.durum == 401:
            raise Dur(ANAHTAR_RED, SAAT) from None
        if e.durum == 403:
            raise Dur(IZIN_YOK, SAAT) from None
        if e.kod == "public_api_request_blocked":
            raise Dur(BEKLET, 24 * SAAT) from None
        if e.durum in (429, 529):
            raise Dur(BEKLET, e.bekle or 60) from None
        if e.durum == 0 or e.durum >= 500 or e.durum in (408, 409):
            raise Dur(ULASILAMADI, e.bekle) from None

    # records

    def _yaz(self):
        klasor = _klasor(self.durum_dir)
        os.makedirs(klasor, exist_ok=True)
        jobs._write_atomic(os.path.join(klasor, "pages.json"), json.dumps(self.d, ensure_ascii=False, indent=1) + "\n")

    def _kaydet(self, rel, projeler, islem, sayfa, sonuc):
        simdi = datetime.now().astimezone()
        satir = {"at": simdi.isoformat(timespec="seconds"), "project": ", ".join(projeler), "operation": islem,
                 "note": rel, "page": sayfa or "", "result": sonuc}
        with open(os.path.join(_klasor(self.durum_dir), f"sent-{simdi:%Y-%m}.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(satir, ensure_ascii=False) + "\n")
