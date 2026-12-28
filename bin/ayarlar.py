"""The office's settings (plan "Ayarlar sayfası", phase 1.1–1.4): the one writer of ofis.json, the project validation,
the delete guard, the live refresh of the running server's cfg and the data of GET / POST /api/ayarlar.

- yaz(config_path, degistir): reads the config file the office loaded (names.config_path: office.json, or ofis.json
  before the migration), applies degistir(data) and replaces that same file atomically (temp file 0600 in the same
  folder + os.replace; key order, indentation and the trailing newline kept). The file is always written whole in the
  write form's keys (names.canon_config; English under names.WRITE "en"): a file still in the old Turkish keys is
  rewritten in the English keys at its first write and keeps its file name (the migration renames it). A key found in
  two spellings keeps only the write form's, the value every reader already uses (_tek_yazim): never two spellings
  that disagree. A protection (the privacy block, the external coder's protected paths) is merged instead, as its
  readers merge it: a save never drops a rule. Unknown keys stay where they were. It runs under the job lock
  (jobs.locked: one flock per office, re-entrant within a thread), so the server and `ofis.py cevapla` never write
  over each other. degistir may raise Hata: nothing is written then. danisman._write_config and
  model_secimi.set_override are thin callers of it.
- proje_dogrula(cfg, ad, alanlar, mevcut): the plain-Turkish error list of a project entry (empty = valid). Name: one
  regex for the whole office (AD, = launch.PROJECT_NAME), `ofis` is reserved, unique. Folder: expanded and resolved,
  an existing folder, not a forbidden path (`guvenlik.yasak_yollar`), not inside / above the office's own folder or the vault (the parent
  of vault_ofis), not ~/Library or a hidden folder right under home (or inside one), not another project's same
  folder (nested ones are allowed). Folders are compared by file identity (st_dev, st_ino), never by their spelling:
  macOS folders are case-insensitive. The stored path is in the file system's own case (fcntl F_GETPATH). Fields: description (required, one line, ≤ 300), notes, hassas_yollar,
  sorumlu {dur_sor, asla, teslim}, sistem {domainler (host names only), eposta_domaini, cloudflare}; anything else
  (also `tiers`: the model cards' path only) is refused.
- proje_sil_engeli(cfg, ad, durum_dir): why a project cannot be removed (a queued / running job, a schedule that is
  not removed, a workflow not in akis.FINAL_STATES, a built-in project), else None. acik_is_engeli: the job and
  workflow part alone, which also blocks a folder change.
- islem(config_path, durum_dir, govde): one POST /api/ayarlar body applied to the file (proje-ekle, proje-guncelle,
  proje-sil, genel: ofis_adi, sahip_adi, npc_sohbet, dil); a refusal raises Hata(status, errors) and writes nothing.
  Errors are bin/dil.py Metin values: the Turkish text, its form field (`alan`) and its template, so the answer
  carries the field with each error and the text in the display language (server.py). Deleting never touches the vault notes.
  A folder change is refused (409) under open work and drops the project from ucretsiz_denetci_projeler in the same
  write (ucretsiz_denetci_kaldirildi in the result).
- Video Studio (bin/studyo.py; owner decision 2026-11-25): studyo_ayari_dogrula checks ofis.json `studyo` (edited by
  hand: acik, video_usd, aylik_usd, motor_klasoru, zaman_asimi_s, sahte, java_bin); studyo_profili_dogrula checks one
  project's studio profile `studyo_profilleri.<proje>` = {youtube_kanali, icerik_turleri: [{ad, aciklama, bicim}], stil,
  ses, dil} (edited on the Ayarlar tab: islem `studyo-profili` {proje, profil | null}); studyo_profili(cfg, proje) =
  the cleaned profile or None (missing or invalid: that project cannot ask for a video). `youtube_kanali` is stored
  only (the upload is v2). Deleting a project drops its profile in the same write.
- Yenileyici: takes the file's projects, ucretsiz_denetci_projeler, ofis_adi, sahip_adi, npc_sohbet and dil (and the advisor keys, bin/danisman.py
  refresh) into the running cfg — the one dict every server thread shares. cfg["projects"] is replaced by a new dict
  (one assignment), so a reader iterating the old one keeps a consistent view. A project removed from the file while
  it still has open work (proje_sil_engeli) is kept and logged once. mtime-gated; the post office calls it every
  tick, the server after its own write (zorla=True); while a project is held, the unchanged file is read again every
  TUTULAN_TEKRAR_TIK ticks (~60 s), so the project leaves once its work ends.
"""
import json
import os
import re
import shlex
import tempfile
import threading
from datetime import datetime

import jobs
import launch
import ceo_yedegi
import dil
import names
import notion
import npc_sohbet
import sahip
import workers
import yasaklar

M = dil.Metin  # a display error: Turkish template + values + its form field (translated at the answer)

C = names.CONFIG  # ofis.json keys: the write form (Turkish in stage 1); the file is read through names.canon_config
P = C.PROJECTS  # the keys of one project entry


def _proje_yazimlari(key):
    """Every spelling of a project entry's key (`key` is its write form): clearing a field removes all of them, so a
    stale second spelling never comes back on the next read."""
    attr = next((a for a, v in vars(P).items() if v == key), None)
    if attr is None:
        return (key,)
    out = []
    for mode in names.MODES:
        with names.write_mode(mode):
            out.append(getattr(names.CONFIG.PROJECTS, attr))
    return tuple(dict.fromkeys(out))


def _ust_anahtari_sil(data, key):
    """Remove every spelling of the top-level config key `key` from `data`."""
    for spelled in names.spellings(names.CONFIG, key):
        data.pop(spelled, None)

ROOT = launch.ROOT
AD = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
# the office's own pseudo-project (bin/ofis.py, bin/gunsonu.py OFIS_PROJE), reserved in every spelling (ofis, office)
AYRILMIS = names.spellings(names.OFFICE, names.OFFICE_PROJECT)
YERLESIK = ("arge",)  # built in: the Ar-Ge room's workspace (bin/arge.py PROJE); its folder may change, never removed
VARSAYILAN_OFIS_ADI = "Ofis"
VARSAYILAN_OFIS_ADI_EN = "Office"  # the default when the config's language is English (bin/dil.py kod)
OFIS_ADI_SINIRI = 40
ACIKLAMA_SINIRI = 300
NOTLAR_SINIRI = 2000
YOL_SINIRI = 1024
HASSAS_SAYISI = 20
HASSAS_SINIRI = 200
SORUMLU_SAYISI = 12
SORUMLU_SINIRI = 400
DOMAIN_SAYISI = 20
# The /api/ayarlar body's field names (the page's; unchanged in stage 1) and the ofis.json keys they are stored under
# (names.CONFIG: equal to them under names.WRITE "tr").
ALANLAR = ("path", "description", "notes", "hassas_yollar", "sorumlu", "sistem")
SORUMLU_ALANLARI = ("dur_sor", "asla", "teslim")
SISTEM_ALANLARI = ("domainler", "eposta_domaini", "cloudflare")
ALAN_ANAHTARI = {"path": P.PATH, "description": P.DESCRIPTION, "notes": P.NOTES, "hassas_yollar": P.SENSITIVE_PATHS,
                 "sorumlu": P.LEAD, "sistem": P.SERVER_ROOM}
SORUMLU_ANAHTARI = {"dur_sor": P.LEAD.STOP_AND_ASK, "asla": P.LEAD.NEVER, "teslim": P.LEAD.DELIVERY}
SISTEM_ANAHTARI = {"domainler": P.SERVER_ROOM.DOMAINS, "eposta_domaini": P.SERVER_ROOM.EMAIL_DOMAIN,
                   "cloudflare": P.SERVER_ROOM.CLOUDFLARE}
ISLEMLER = ("proje-ekle", "proje-guncelle", "proje-sil", "genel", "studyo-profili", "calisanlar", "sinirlar",
            "gizlilik", "notion")
GENEL_ALANLARI = ("ofis_adi", "sahip_adi", "npc_sohbet", "ceo_yedegi", "dil", "api_kredisi_varsayilan", "api_kredisi_acik",
                  "api_kredisi_bakiye_usd", "api_kredisi_bitis", "api_kredisi_sinirlar")
API_SINIRLARI = {"day": C.API_CREDIT.DAILY_LIMIT_USD, "week": C.API_CREDIT.WEEKLY_LIMIT_USD,
                 "month": C.API_CREDIT.MONTHLY_LIMIT_USD}  # the body's api_kredisi_sinirlar -> its office.json key
API_BAKIYE_EN_COK = 100000  # the Ayarlar tab's credit balance field: a typo guard, not a business limit
ACIK_DURUMLAR = (names.STATUS.QUEUED,) + tuple(jobs.ACTIVE_STATUSES)
TUTULAN_TEKRAR_TIK = 20  # post-office ticks (3 s each, ~60 s) between re-reads of an unchanged file while one is held
CANLI_ANAHTARLAR = (C.FREE_REVIEWER_PROJECTS, C.OFFICE_NAME, C.OWNER_NAME, C.NPC_CHAT, C.CEO_BACKUP, C.LANGUAGE, C.STUDIO,
                    C.STUDIO_PROFILES, C.API_CREDIT, C.EXTERNAL_CODER, C.MEMBERSHIPS, C.NOTION, C.MAX_RUNNING,
                    C.MAX_RUNNING_PER_PROJECT, C.MAX_QUEUED_PER_PROJECT,
                    C.MAX_PENDING_APPROVALS)  # top-level keys the refresh takes along
# the page's "Sınırlar" section: field -> (office.json key, least, most)
SINIRLAR = {"es_zamanli": (C.MAX_RUNNING, 1, 10), "proje_basina": (C.MAX_RUNNING_PER_PROJECT, 1, 5),
            "sirada": (C.MAX_QUEUED_PER_PROJECT, 1, 50), "onay": (C.MAX_PENDING_APPROVALS, 1, 20)}
GIZLILIK = {"yasak_yollar": C.PRIVACY.FORBIDDEN_PATHS, "ozel_klasorler": C.PRIVACY.PRIVATE_FOLDERS,
            "yasak_kelimeler": C.PRIVACY.FORBIDDEN_WORDS}  # field (bin/yasaklar.py ALANLAR) -> its office.json key
# bin/sistem.py DOMAIN: a lower-case host name
HOST = re.compile(r"(?=.{1,253}$)(?:(?!-)[a-z0-9-]{1,63}(?<!-)\.)+[a-z]{2,63}")
KONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f  ‪-‮⁦-⁩]")
SATIR = re.compile(r"[\r\n]")
# Video Studio (bin/studyo.py): the studio block (hand-edited) and the per-project studio profiles (the Ayarlar tab)
S = C.STUDIO  # the studio block's keys (hand-edited ofis.json)
STUDYO_AYAR_ALANLARI = (S.ENABLED, S.VIDEO_USD, S.MONTHLY_USD, S.ENGINE_FOLDER, S.TIMEOUT_S, S.FAKE, S.JAVA_BIN)
# a studio profile: the page's field names (the API, unchanged in stage 1) and the ofis.json keys they are stored under
STUDYO_PROFIL_ALANLARI = ("youtube_kanali", "icerik_turleri", "stil", "ses", "dil")
STUDYO_TUR_ALANLARI = ("ad", "aciklama", "bicim")
_SP = C.STUDIO_PROFILES
PROFIL_ANAHTARI = {"youtube_kanali": _SP.YOUTUBE_CHANNEL, "icerik_turleri": _SP.CONTENT_TYPES, "stil": _SP.STYLE,
                   "ses": _SP.VOICE, "dil": _SP.LANGUAGE}
TUR_ANAHTARI = {"ad": _SP.CONTENT_TYPES.NAME, "aciklama": _SP.CONTENT_TYPES.DESCRIPTION,
                "bicim": _SP.CONTENT_TYPES.FORMAT}
STUDYO_BICIMLER = tuple(names.FORMAT)  # the write forms (shorts, uzun); every spelling is accepted (names.canon)
STUDYO_VARSAYILAN_VIDEO_USD = 2.0  # the caps when ofis.json studyo leaves them out (bin/studyo.py VARSAYILAN)
STUDYO_VARSAYILAN_AYLIK_USD = 20.0
STUDYO_TUR_SAYISI = 12
STUDYO_ACIKLAMA_SINIRI = 500
STUDYO_STIL_SINIRI = 300
STUDYO_KANAL_SINIRI = 200
STUDYO_TUR_AD = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
STUDYO_SES = re.compile(r"[A-Za-z0-9_-]{1,64}")  # an ElevenLabs voice id
STUDYO_DIL = re.compile(r"[a-z]{2,3}(?:-[A-Za-z]{2,4})?")  # tr, en, en-US
STUDYO_KANAL = re.compile(r"[^\s<>\"'`|\\{}\[\]]{1,200}")  # a channel URL or @handle: one token, no markup


class Hata(Exception):
    """A refused settings change: an HTTP status (400 invalid, 404 unknown project, 409 not now) and the plain
    Turkish error list."""

    def __init__(self, durum, hatalar):
        self.durum = durum
        self.hatalar = list(hatalar) if isinstance(hatalar, (list, tuple)) else [str(hatalar)]
        super().__init__("; ".join(self.hatalar))


# --- the one writer ---

def yaz(config_path, degistir):
    """Reads the config file at config_path (the one that was loaded: launch.config_path / names.config_path),
    applies degistir(data) to its write-form keys (names.canon_config) and replaces that same file atomically under
    the job lock. Returns data."""
    with jobs.locked():
        with open(config_path, encoding="utf-8") as f:
            raw = f.read()
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise Hata(409, [M("office.json bir JSON nesnesi değil; ayarlar yazılmadı")])
        # every spelling of every key is read; the file is written back in the write form (key order and unknown keys
        # kept). A key found in two spellings: the write form's value is the one every reader uses
        # (names.canon_config), so the other spelling is dropped — the file never keeps two spellings that disagree.
        data = _tek_yazim(names.canon_config(data))
        degistir(data)
        text = json.dumps(data, ensure_ascii=False, indent=2) + ("\n" if raw.endswith("\n") else "")
        folder = os.path.dirname(os.path.abspath(config_path))
        fd, tmp = tempfile.mkstemp(prefix=".ofis.", suffix=".tmp", dir=folder)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(tmp, config_path)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise
    return data


def _korur(entry):
    """A protection: the readers merge every spelling of it (yasaklar._blok for the privacy block,
    dis_kodlayici.korunan_yollar for the external coder's protected paths), so its rules are only ever added."""
    top = names.CONFIG.entries()
    return entry is top["PRIVACY"] or entry is top["EXTERNAL_CODER"].sub.get("PROTECTED_PATHS")


def _birlestir(a, b):
    """b's rules joined to a's (a protection in two spellings): lists keep a's order, then b's new items; dicts merge key
    by key. Anything else must be equal: the save is refused otherwise (the readers refuse that file too: fail closed)."""
    if isinstance(a, dict) and isinstance(b, dict):
        out = dict(a)
        for k, v in b.items():
            out[k] = _birlestir(out[k], v) if k in out else v
        return out
    if isinstance(a, list) and isinstance(b, list):
        return a + [x for x in b if x not in a]
    if a == b:
        return a
    raise Hata(409, [M("Ayarlarda bir koruma iki ayrı yazımla duruyor ve birleştirilemiyor; ayarlar yazılmadı")])


def _korumalari_tasi(d, parent, koru):
    """d with every protection found in two spellings merged into its write form (the old spelling removed), and the
    protections inside an old-spelling block (dis_kodlayici next to external_coder) carried into the write form's
    block before that block is dropped."""
    alias = names._alias_of(parent)
    d = dict(d)
    for k in list(d):
        hit = alias.get(k) if isinstance(k, str) else None
        if hit is None or k not in d:
            continue
        child, ck = hit
        if k == ck or ck not in d:
            continue
        if koru or _korur(child):
            merged = _birlestir(d[ck], d.pop(k))
            # the old block's own keys into the write form too (names.canon_config left them as they were)
            d[ck] = names.canon_config({ck: merged})[ck] if parent is names.CONFIG._root else merged
        elif child.sub and isinstance(d[k], dict) and isinstance(d[ck], dict):
            inner = names._alias_of(child)
            block = dict(d[ck])
            for s, x in d[k].items():
                hit2 = inner.get(s) if isinstance(s, str) else None
                if hit2 is not None and _korur(hit2[0]):
                    block[hit2[1]] = _birlestir(block[hit2[1]], x) if hit2[1] in block else x
            d[ck] = block
    return d


def _tek_yazim(d, parent=None, koru=False):
    """A canonical config (names.canon_config) without the old spellings it kept next to their write form, at every
    level. The readers take the write form's value, so dropping the other changes nothing they see, except for a
    protection (_korur): its spellings are merged into the write form, as the readers merge them (security review
    2026-12-16: dropping one lost a forbidden project or a protected path).
    TODO(names): names has no public helper for this; it walks the same alias table as names.canon_config."""
    parent = parent if parent is not None else names.CONFIG._root
    if not isinstance(d, dict):
        return d
    alias = names._alias_of(parent)
    d = _korumalari_tasi(d, parent, koru)
    out = {}
    for k, v in d.items():
        hit = alias.get(k) if isinstance(k, str) else None
        if hit is None:
            out[k] = v
            continue
        child, ck = hit
        if k != ck and ck in d:
            continue  # an old spelling next to its write form: the write form wins
        out[k] = _tek_deger(v, child, koru or _korur(child))
    return out


def _tek_deger(v, entry, koru=False):
    if isinstance(v, dict):
        if entry.sub:
            return _tek_yazim(v, entry, koru)
        if entry.each is not None:
            out = {}
            for k, x in v.items():
                nk = names.canon(entry.key_area, k) if entry.key_area and isinstance(k, str) else k
                if nk != k and nk in v:
                    continue  # a tier (or risk) key in an old spelling next to its write form
                out[k] = _tek_deger(x, entry.each, koru)
            return out
        return v
    if isinstance(v, list) and entry.items is not None:
        return [_tek_deger(x, entry.items, koru) for x in v]
    return v


# --- validation ---

def ofis_adi(cfg):
    cfg = cfg if isinstance(cfg, dict) else {}
    value = cfg.get(C.OFFICE_NAME)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return VARSAYILAN_OFIS_ADI_EN if dil.kod(cfg) == "en" else VARSAYILAN_OFIS_ADI


def ofis_adi_dogrula(value):
    if not isinstance(value, str) or not value.strip():
        return [M("Ofis adı boş olamaz.", "ofis_adi")]
    if KONTROL.search(value) or SATIR.search(value):
        return [M("Ofis adı tek satırlık düz metin olmalı.", "ofis_adi")]
    if len(value.strip()) > OFIS_ADI_SINIRI:
        return [M("Ofis adı en çok {sinir} karakter olabilir.", "ofis_adi", sinir=OFIS_ADI_SINIRI)]
    return []


def _gercek(path):
    return os.path.realpath(os.path.expanduser(path))


def _kimlik(path):
    """The folder's file identity (st_dev, st_ino), or None when it does not exist. macOS folders are case-insensitive
    and may be reached through links, so the office compares folders by identity, never by their spelling."""
    try:
        st = os.stat(path)
    except (OSError, ValueError, TypeError):
        return None
    return st.st_dev, st.st_ino


def _zincir(real):
    """[(path, identity)] of real and of every folder above it, up to /."""
    out, path = [], real
    while True:
        out.append((path, _kimlik(path)))
        parent = os.path.dirname(path)
        if parent == path:
            return out
        path = parent


def _icinde(real, folder):
    """True when real is folder or inside it (by identity, walking up from real)."""
    k = _kimlik(folder)
    return k is not None and any(x == k for _, x in _zincir(real))


def _kanonik(real):
    """The folder as the file system spells it (its real case; macOS fcntl F_GETPATH), else real unchanged."""
    try:
        import fcntl
    except ImportError:
        return real
    if not hasattr(fcntl, "F_GETPATH"):
        return real
    try:
        fd = os.open(real, os.O_RDONLY)
    except (OSError, ValueError, TypeError):
        return real
    try:
        raw = fcntl.fcntl(fd, fcntl.F_GETPATH, b"\0" * 1024)
    except OSError:
        return real
    finally:
        os.close(fd)
    path = os.fsdecode(raw.split(b"\0", 1)[0])
    return path if os.path.isabs(path) and _kimlik(path) is not None and _kimlik(path) == _kimlik(real) else real


def _vault_koku(cfg):
    v = (cfg or {}).get(C.VAULT_FOLDER)
    if not isinstance(v, str) or not v.strip():
        return None
    return os.path.dirname(_gercek(v.strip()).rstrip(os.sep)) or None


KISISEL = ("Library",)  # besides every hidden folder right under the home folder (~/.claude, ~/.ssh, ~/.config, …)


def _kisisel_klasor(real):
    """True when real is a per-user folder the office keeps out (or inside one): ~/Library or a hidden folder right
    under the home folder."""
    home = os.path.realpath(os.path.expanduser("~"))
    home_k = _kimlik(home)
    if home_k is None or os.path.dirname(home) == home:
        return False
    named = {_kimlik(os.path.join(home, n)) for n in KISISEL} - {None}
    chain = _zincir(real)
    for (path, k), (_, parent_k) in zip(chain, chain[1:]):
        if parent_k == home_k:
            return os.path.basename(path).startswith(".") or k in named
    return False


def _yol_hatalari(cfg, path, mevcut):
    if not isinstance(path, str) or not path.strip():
        return [M("Klasör yolu boş olamaz.", "path")]
    if len(path) > YOL_SINIRI or KONTROL.search(path) or SATIR.search(path):
        return [M("Klasör yolu geçersiz.", "path")]
    expanded = os.path.expanduser(path.strip())
    if not os.path.isabs(expanded):
        return [M("Klasör yolu tam yol olmalı (/ ya da ~ ile başlamalı).", "path")]
    real = os.path.realpath(expanded)
    if launch.is_forbidden_path(real) or launch.is_forbidden_path(expanded) or \
            launch.is_forbidden_path(_kanonik(real)):
        return [M("Bu klasör ofisin dışında tutulan bir yolda; proje olarak eklenemez.", "path")]
    if not os.path.isdir(real):
        return [M("Klasör bulunamadı: {yol}", "path", yol=real)]
    # by identity, both ways: the candidate inside the folder, and the folder inside the candidate
    root = os.path.realpath(ROOT)
    if _icinde(real, root) or _icinde(root, real):
        return [M("Proje klasörü Ofis'in kendi klasörü olamaz, onun içinde ya da üstünde olamaz.", "path")]
    vault = _vault_koku(cfg)
    if vault and (_icinde(real, vault) or _icinde(vault, real)):
        return [M("Proje klasörü notlarının durduğu klasör olamaz, onun içinde ya da üstünde olamaz.", "path")]
    if _kisisel_klasor(real):
        return [M("Bu klasör bilgisayarın kişisel ayar klasörlerinden biri (Library ya da ev klasöründeki gizli "
                  "klasörler, ör. .ssh, .claude); proje olarak eklenemez.", "path")]
    k = _kimlik(real)
    for name, entry in list(((cfg or {}).get(C.PROJECTS) or {}).items()):
        if name == mevcut or not isinstance(entry, dict) or not isinstance(entry.get(P.PATH), str):
            continue
        if _kimlik(_gercek(entry[P.PATH])) == k:  # the same folder (nested ones stay allowed, as before)
            return [M("Bu klasör zaten '{ad}' projesinin klasörü.", "path", ad=name)]
    return []


def _metin_listesi(value, sayi, sinir, ad, alan=""):
    """A list of one-line strings (or one string where allowed by the caller) -> errors."""
    if not isinstance(value, list):
        return [M("{ad} bir liste olmalı.", alan, ad=ad)]
    if len(value) > sayi:
        return [M("{ad} en çok {sayi} satır olabilir.", alan, ad=ad, sayi=sayi)]
    for item in value:
        if not isinstance(item, str):
            return [M("{ad} yalnız metin satırlarından oluşmalı.", alan, ad=ad)]
        if len(item) > sinir or KONTROL.search(item) or SATIR.search(item):
            return [M("{ad}: her satır en çok {sinir} karakterlik tek bir satır olmalı.", alan, ad=ad, sinir=sinir)]
    return []


def _alan_hatalari(alanlar, ekleniyor):
    errors = []
    unknown = sorted(k for k in alanlar if k not in ALANLAR)
    if unknown:
        errors.append(M("Bilinmeyen alan: {alanlar} (model katmanları Ayarlar'dan değiştirilmez)" if "tiers" in unknown
                        else "Bilinmeyen alan: {alanlar}", alanlar=", ".join(map(str, unknown))))
    if ekleniyor or "description" in alanlar:
        d = alanlar.get("description")
        if not isinstance(d, str) or not d.strip():
            errors.append(M("Açıklama zorunlu.", "description"))
        elif SATIR.search(d.strip()) or KONTROL.search(d):
            errors.append(M("Açıklama tek satır olmalı.", "description"))
        elif len(d.strip()) > ACIKLAMA_SINIRI:
            errors.append(M("Açıklama en çok {sinir} karakter olabilir.", "description", sinir=ACIKLAMA_SINIRI))
    if "notes" in alanlar:
        n = alanlar["notes"]
        if not isinstance(n, str):
            errors.append(M("Proje kuralları metin olmalı.", "notes"))
        elif len(n) > NOTLAR_SINIRI or KONTROL.search(n.replace("\t", " ")):
            errors.append(M("Proje kuralları en çok {sinir} karakterlik düz metin olabilir.", "notes", sinir=NOTLAR_SINIRI))
    if "hassas_yollar" in alanlar:
        errors += _metin_listesi(alanlar["hassas_yollar"], HASSAS_SAYISI, HASSAS_SINIRI, M("Hassas yollar"), "hassas_yollar")
    if "sorumlu" in alanlar:
        s = alanlar["sorumlu"]
        if not isinstance(s, dict):
            errors.append(M("Sorumlu bölümü bir nesne olmalı (dur_sor, asla, teslim)."))
        else:
            extra = sorted(k for k in s if k not in SORUMLU_ALANLARI)
            if extra:
                errors.append(M("Sorumlu bölümünde bilinmeyen alan: {alanlar}", alanlar=", ".join(map(str, extra))))
            for key in SORUMLU_ALANLARI:
                if key in s:
                    value = [s[key]] if isinstance(s[key], str) else s[key]
                    errors += _metin_listesi(value, SORUMLU_SAYISI, SORUMLU_SINIRI, M("Sorumlu · {ad}", ad=key), key)
    if "sistem" in alanlar:
        s = alanlar["sistem"]
        if not isinstance(s, dict):
            errors.append(M("Sistem bölümü bir nesne olmalı (domainler, eposta_domaini, cloudflare)."))
        else:
            extra = sorted(k for k in s if k not in SISTEM_ALANLARI)
            if extra:
                errors.append(M("Sistem bölümünde bilinmeyen alan: {alanlar}", alanlar=", ".join(map(str, extra))))
            if "domainler" in s:
                d = s["domainler"]
                if not isinstance(d, list) or len(d) > DOMAIN_SAYISI:
                    errors.append(M("Domainler en çok {sayi} host adından oluşan bir liste olmalı.", "domainler", sayi=DOMAIN_SAYISI))
                else:
                    bad = [x for x in d if not isinstance(x, str) or not HOST.fullmatch(x.strip().lower())]
                    if bad:
                        errors.append(M("Domainler yalnız host adı olmalı (ornek.com gibi; https:// ya da yol yok): {liste}",
                                        "domainler", liste=", ".join(str(x)[:60] for x in bad[:3])))
            e = s.get("eposta_domaini")
            if e not in (None, "") and (not isinstance(e, str) or not HOST.fullmatch(e.strip().lower())):
                errors.append(M("E-posta domaini yalnız host adı olmalı (ornek.com gibi).", "domainler"))
            if "cloudflare" in s and not isinstance(s["cloudflare"], bool):
                errors.append(M("cloudflare true ya da false olmalı."))
    return errors


def proje_dogrula(cfg, ad, alanlar, mevcut=None):
    """The errors of a project entry (plain Turkish; [] = valid). mevcut: the project being updated (its own name and
    folder are not duplicates); alanlar then holds only the fields that change."""
    errors = []
    projects = (cfg or {}).get(C.PROJECTS) if isinstance((cfg or {}).get(C.PROJECTS), dict) else {}
    if not isinstance(ad, str) or not AD.fullmatch(ad):
        errors.append(M("Proje adı küçük harf, rakam ve tireden oluşmalı, harf ya da rakamla başlamalı (en çok 40).", "ad"))
    elif mevcut is None and ad in AYRILMIS:  # an existing project keeps working; only a new one is refused
        errors.append(M("'{ad}' adı ayrılmış; başka bir ad seçin.", "ad", ad=ad))
    elif mevcut is None and ad in projects:
        errors.append(M("'{ad}' adında bir proje zaten var.", "ad", ad=ad))
    if not isinstance(alanlar, dict):
        return errors + [M("Proje alanları bir nesne olmalı.")]
    errors += _alan_hatalari(alanlar, ekleniyor=mevcut is None)
    if mevcut is None or "path" in alanlar:
        errors += _yol_hatalari(cfg, alanlar.get("path"), mevcut)
    return errors


def yol_yazimi(path):
    """The folder as it is written into ofis.json: resolved, in the file system's own case, the home folder as ~."""
    real = _kanonik(_gercek(path.strip()))
    home = _kanonik(os.path.realpath(os.path.expanduser("~")))
    if real.startswith(home.rstrip(os.sep) + os.sep):
        return "~" + real[len(home.rstrip(os.sep)):]
    return real


def _temiz_alanlar(alanlar):
    """The validated fields (the page's names) as stored, under their ofis.json keys (ALAN_ANAHTARI): strings
    stripped; an empty value means "remove the key" (None)."""
    out = {}
    for key, value in alanlar.items():
        if key == "path":
            out[P.PATH] = yol_yazimi(value)
        elif key in ("description", "notes"):
            out[ALAN_ANAHTARI[key]] = value.strip() or None
        elif key == "hassas_yollar":
            out[P.SENSITIVE_PATHS] = [x.strip() for x in value if x.strip()] or None
        elif key == "sorumlu":
            s = {}
            for k in SORUMLU_ALANLARI:
                v = value.get(k)
                lines = [x.strip() for x in ([v] if isinstance(v, str) else v or []) if x.strip()]
                if lines:
                    s[SORUMLU_ANAHTARI[k]] = lines[0] if isinstance(v, str) else lines
            out[P.LEAD] = s or None
        elif key == "sistem":
            s = {}
            doms = [x.strip().lower() for x in value.get("domainler") or []]
            if doms:
                s[P.SERVER_ROOM.DOMAINS] = list(dict.fromkeys(doms))
            if isinstance(value.get("eposta_domaini"), str) and value["eposta_domaini"].strip():
                s[P.SERVER_ROOM.EMAIL_DOMAIN] = value["eposta_domaini"].strip().lower()
            if isinstance(value.get("cloudflare"), bool):
                s[P.SERVER_ROOM.CLOUDFLARE] = value["cloudflare"]
            out[P.SERVER_ROOM] = s or None
    return out


def _sayfa_alanlari(blok, anahtarlar):
    """A stored sub-block ({ofis.json key: value}) with the page's field names (anahtarlar: page name -> key); keys
    the page does not know stay as they are."""
    geri = {v: k for k, v in anahtarlar.items()}
    return {geri.get(k, k): v for k, v in blok.items()}


# --- Video Studio settings and profiles (bin/studyo.py) ---

def _tek_satir_hatasi(value, sinir, ad, alan, zorunlu=False):
    if value is None or (isinstance(value, str) and not value.strip() and not zorunlu):
        return [] if not zorunlu else [M("{ad} zorunlu.", alan, ad=ad)]
    if not isinstance(value, str) or not value.strip():
        return [M("{ad} zorunlu.", alan, ad=ad)] if zorunlu else [M("{ad} metin olmalı.", alan, ad=ad)]
    if KONTROL.search(value) or SATIR.search(value) or len(value.strip()) > sinir:
        return [M("{ad} en çok {sinir} karakterlik tek bir satır olmalı.", alan, ad=ad, sinir=sinir)]
    return []


def studyo_profili_dogrula(profil):
    """The errors of one project's studio profile (plain Turkish; [] = valid)."""
    if not isinstance(profil, dict):
        return [M("Stüdyo profili bir nesne olmalı (youtube_kanali, icerik_turleri, stil, ses, dil).")]
    errors = []
    extra = sorted(str(k) for k in profil if k not in STUDYO_PROFIL_ALANLARI)
    if extra:
        errors.append(M("Stüdyo profilinde bilinmeyen alan: {alanlar}", alanlar=", ".join(extra)))
    kanal = profil.get("youtube_kanali")
    if kanal not in (None, "") and (not isinstance(kanal, str) or not STUDYO_KANAL.fullmatch(kanal.strip())):
        errors.append(M("YouTube kanalı boşluksuz tek bir bağlantı ya da @ad olmalı (en çok {sinir} karakter).",
                        "youtube_kanali", sinir=STUDYO_KANAL_SINIRI))
    errors += _tek_satir_hatasi(profil.get("stil"), STUDYO_STIL_SINIRI, M("Görsel stil"), "stil")
    ses = profil.get("ses")
    if ses not in (None, "") and (not isinstance(ses, str) or not STUDYO_SES.fullmatch(ses.strip())):
        errors.append(M("Ses kimliği yalnız harf, rakam, - ve _ olabilir (en çok 64).", "ses"))
    d = profil.get("dil")
    if not isinstance(d, str) or not STUDYO_DIL.fullmatch(d.strip()):
        errors.append(M("Video dili bir dil kodu olmalı (tr, en, en-US gibi).", "dil"))
    turler = profil.get("icerik_turleri")
    if not isinstance(turler, list) or not turler:
        errors.append(M("En az bir içerik türü gerekli.", "icerik_turleri"))
    elif len(turler) > STUDYO_TUR_SAYISI:
        errors.append(M("En çok {sayi} içerik türü olabilir.", "icerik_turleri", sayi=STUDYO_TUR_SAYISI))
    else:
        adlar = set()
        for tur in turler:
            if not isinstance(tur, dict) or set(tur) - set(STUDYO_TUR_ALANLARI):
                errors.append(M("Her içerik türü {ad, aciklama, bicim} olmalı.", "icerik_turleri"))
                break
            ad = tur.get("ad")
            if not isinstance(ad, str) or not STUDYO_TUR_AD.fullmatch(ad.strip()):
                errors.append(M("İçerik türü adı küçük harf, rakam ve tireden oluşmalı (en çok 40): {ad}",
                                "icerik_turleri", ad=str(ad)[:40]))
                break
            if ad.strip() in adlar:
                errors.append(M("İçerik türü iki kez yazılmış: {ad}", "icerik_turleri", ad=ad.strip()))
                break
            adlar.add(ad.strip())
            hata = _tek_satir_hatasi(tur.get("aciklama"), STUDYO_ACIKLAMA_SINIRI,
                                     M("İçerik türü açıklaması ({ad})", ad=ad.strip()), "icerik_turleri", zorunlu=True)
            if hata:
                errors += hata
                break
            if names.canon(names.FORMAT, tur.get("bicim")) not in STUDYO_BICIMLER:
                errors.append(M("İçerik türünün biçimi shorts ya da uzun olmalı: {ad}", "icerik_turleri",
                                ad=ad.strip()))
                break
    return errors


def studyo_profili_temiz(profil):
    """A valid profile as stored: strings stripped, empty optional fields left out, the keys in a fixed order."""
    out = {}
    for key in ("youtube_kanali", "stil", "ses", "dil"):
        value = profil.get(key)
        if isinstance(value, str) and value.strip():
            out[key] = value.strip()
    out["icerik_turleri"] = [{"ad": t["ad"].strip(), "aciklama": t["aciklama"].strip(),
                              "bicim": names.canon(names.FORMAT, t["bicim"])}
                             for t in profil["icerik_turleri"]]
    return {k: out[k] for k in STUDYO_PROFIL_ALANLARI if k in out}


def profil_kaydi(temiz):
    """A cleaned profile (the page's field names) under its ofis.json keys (names.CONFIG.STUDIO_PROFILES)."""
    out = {PROFIL_ANAHTARI.get(k, k): v for k, v in temiz.items()}
    turler = out.get(_SP.CONTENT_TYPES)
    if isinstance(turler, list):
        out[_SP.CONTENT_TYPES] = [{TUR_ANAHTARI.get(k, k): v for k, v in t.items()} if isinstance(t, dict) else t
                                  for t in turler]
    return out


def profil_sayfasi(kayit):
    """A stored profile (its ofis.json keys, any spelling once canon_config ran) with the page's field names."""
    if not isinstance(kayit, dict):
        return kayit
    out = _sayfa_alanlari(kayit, PROFIL_ANAHTARI)
    turler = out.get("icerik_turleri")
    if isinstance(turler, list):
        out["icerik_turleri"] = [_sayfa_alanlari(t, TUR_ANAHTARI) if isinstance(t, dict) else t for t in turler]
    return out


def studyo_profili(cfg, proje):
    """The cleaned studio profile of a registered project (the page's field names), or None (none, invalid, or not a
    project)."""
    projects = (cfg or {}).get(C.PROJECTS)
    profiles = (cfg or {}).get(C.STUDIO_PROFILES)
    if not isinstance(projects, dict) or proje not in projects or not isinstance(profiles, dict):
        return None
    profil = profil_sayfasi(profiles.get(proje))
    if not isinstance(profil, dict) or studyo_profili_dogrula(profil):
        return None
    return studyo_profili_temiz(profil)


def _sayi_mi(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value


def studyo_ayari_dogrula(blok):
    """The errors of ofis.json `studyo` (plain Turkish; [] = valid). Missing keys take bin/studyo.py's defaults."""
    if not isinstance(blok, dict):
        return [M("studyo bir nesne olmalı.")]
    blok = names.canon_config({C.STUDIO: blok})[C.STUDIO]  # every spelling of its keys (a hand edit)
    errors = []
    extra = sorted(str(k) for k in blok if k not in STUDYO_AYAR_ALANLARI)
    if extra:
        errors.append(M("studyo bölümünde bilinmeyen alan: {alanlar}", alanlar=", ".join(extra)))
    for key in (S.ENABLED, S.FAKE):
        if key in blok and not isinstance(blok[key], bool):
            errors.append(M("studyo.{ad} true ya da false olmalı.", ad=key))
    for key, low, high in ((S.VIDEO_USD, 0.01, 50), (S.MONTHLY_USD, 0.01, 500), (S.TIMEOUT_S, 60, 7200)):
        if key in blok and (not _sayi_mi(blok[key]) or not low <= blok[key] <= high):
            errors.append(M("studyo.{ad} {alt} ile {ust} arasında bir sayı olmalı.", ad=key, alt=low, ust=high))
    video = blok.get(S.VIDEO_USD, STUDYO_VARSAYILAN_VIDEO_USD)  # the effective values: defaults for missing keys
    aylik = blok.get(S.MONTHLY_USD, STUDYO_VARSAYILAN_AYLIK_USD)
    if _sayi_mi(video) and _sayi_mi(aylik) and video > aylik:
        errors.append(M("studyo.video_usd aylık sınırdan büyük olamaz."))
    for key in (S.ENGINE_FOLDER, S.JAVA_BIN):
        value = blok.get(key)
        if key in blok and (not isinstance(value, str) or not value.strip() or KONTROL.search(value) or
                            SATIR.search(value) or len(value) > YOL_SINIRI or
                            not value.strip().startswith(("/", "~"))):
            errors.append(M("studyo.{ad} / ya da ~ ile başlayan bir yol olmalı.", ad=key))
    return errors


# --- what blocks a delete ---

def acik_is_sayilari(vault):
    """{project: number of queued / running jobs} from the job notes."""
    out = {}
    try:
        notes = jobs.list_jobs(vault, (jobs.QUEUED, jobs.ACTIVE))
    except (OSError, jobs.JobError):
        return out
    for job in notes:
        p = job.meta.get(names.FM_KEYS.PROJECT)  # jobs.parse: the write form's keys and statuses
        if job.meta.get(names.FM_KEYS.STATUS) in ACIK_DURUMLAR and isinstance(p, str) and p:
            out[p] = out.get(p, 0) + 1
    return out


def acik_is_engeli(cfg, ad, durum_dir=None):
    """Open work of project `ad` (plain Turkish), or None: a queued / running job, or a workflow not final. It blocks
    both a delete and a folder change (a running job's Kontrol and a workflow's diffs use the project's folder)."""
    vault = (cfg or {}).get(C.VAULT_FOLDER)
    if isinstance(vault, str) and vault.strip():
        n = acik_is_sayilari(os.path.expanduser(vault)).get(ad, 0)
        if n:
            return M("'{ad}' projesinin {n} açık işi var (sırada ya da çalışıyor); önce bitmeli ya da iptal edilmeli.", ad=ad, n=n)
    if durum_dir:
        import akis  # lazy: akis imports danisman, which imports this module
        for state in akis.list_states(durum_dir):
            # a workflow state's keys are store-internal (phase 3); its status value may be any spelling
            if state.get("proje") == ad and names.canon(names.STATUS, state.get("durum")) not in \
                    {names.canon(names.STATUS, x) for x in akis.FINAL_STATES}:
                return M("'{ad}' projesinin açık bir akışı var ({grup}); önce kapanmalı.", ad=ad, grup=state.get("grup"))
    return None


def proje_sil_engeli(cfg, ad, durum_dir=None):
    """Why project `ad` cannot be removed now (plain Turkish), or None."""
    if ad in YERLESIK:
        return M("'{ad}' yerleşik bir proje; silinemez (klasörü değiştirilebilir).", ad=ad)
    reason = acik_is_engeli(cfg, ad, durum_dir)
    if reason:
        return reason
    if durum_dir:
        import zamanla  # lazy: zamanla imports kontrol and launch
        for name in zamanla.names(durum_dir):
            defn = zamanla.load(durum_dir, name)
            # a schedule definition in any spelling (bin/migrate_en.py rewrites its keys and its status value)
            defn = names.canon_brief(defn) if isinstance(defn, dict) else defn
            if defn and defn.get(names.BRIEF_KEYS.PROJECT) == ad and \
                    names.canon(names.SCHEDULE_STATUS, defn.get("durum")) != \
                    names.canon(names.SCHEDULE_STATUS, zamanla.REMOVED):
                return M("'{ad}' projesinin zamanlanmış işi var ({ad_zaman}); önce zamanlanmış iş kaldırılmalı "
                         "(duraklatılmış olsa da).", ad=ad, ad_zaman=name)
    return None


# --- one POST body ---

def _anahtarlar(govde, izinli):
    extra = sorted(str(k) for k in govde if k not in izinli)
    if extra:
        raise Hata(400, [M("Bilinmeyen alan: {alanlar}", alanlar=", ".join(extra))])


def _alanda(errors, alan):
    """The errors under the page's form field `alan` (the /api/ayarlar body's field names wait for phase 3; a
    validator may name its config key instead, e.g. bin/sahip.py's owner_name)."""
    for e in errors:
        if isinstance(e, dil.Metin):
            e.alan = alan
    return errors


def islem(config_path, durum_dir, govde):
    """Applies one POST /api/ayarlar body to ofis.json. Returns {islem, ad} (ad: the project, "" for genel).
    Raises Hata (nothing written)."""
    if not isinstance(govde, dict) or govde.get("islem") not in ISLEMLER:
        raise Hata(400, [M("islem şunlardan biri olmalı: {liste}", liste=", ".join(ISLEMLER))])
    kind = govde["islem"]
    if kind == "genel":
        # the office's name, the owner's name (bin/sahip.py) and the NPC chat switch (bin/npc_sohbet.py); at least
        # one, each validated, written together
        _anahtarlar(govde, ("islem",) + GENEL_ALANLARI)
        if not any(k in govde for k in GENEL_ALANLARI):
            raise Hata(400, [M("Ofis adı ya da senin adın gönderilmeli.")])
        errors = (ofis_adi_dogrula(govde["ofis_adi"]) if "ofis_adi" in govde else []) + \
            (_alanda(sahip.dogrula(govde["sahip_adi"]), "sahip_adi") if "sahip_adi" in govde else []) + \
            (npc_sohbet.dogrula(govde["npc_sohbet"]) if "npc_sohbet" in govde else []) + \
            (dil.dogrula(govde["dil"]) if "dil" in govde else []) + \
            (api_varsayilan_dogrula(config_path, govde["api_kredisi_varsayilan"], govde.get("api_kredisi_acik"))
             if "api_kredisi_varsayilan" in govde else []) + api_kredisi_dogrula(govde)
        if errors:
            raise Hata(400, errors)
        # the page's field -> its ofis.json key
        values = {key: govde[k].strip() for k, key in (("ofis_adi", C.OFFICE_NAME), ("sahip_adi", C.OWNER_NAME))
                  if k in govde}
        if "dil" in govde:
            values[C.LANGUAGE] = govde["dil"]
        onceki_dil = []
        # the credit's balance as the owner reads it in the Console: stored as toplam_usd = balance + what the office's
        # ledger already booked (+ live runs), so api_kredisi.kalan() shows exactly the typed balance from now on
        api_toplam = None
        if "api_kredisi_bakiye_usd" in govde:
            import api_kredisi
            # only what the Console has already deducted (the ledger + the running runs' metered cost), never the
            # reservations: those are not spent yet, and adding them would promise credit that is not there
            harcanan = sum(float(e["usd"]) for e in api_kredisi.defter(durum_dir))
            api_toplam = round(float(govde["api_kredisi_bakiye_usd"]) + harcanan
                               + api_kredisi.canli(durum_dir, yalniz_olculen=True), 6)

        def degistir(data):
            errors = ceo_yedegi.dogrula(govde["ceo_yedegi"], data) if "ceo_yedegi" in govde else []
            if errors:
                raise Hata(400, errors)
            onceki_dil.append(dil.kod(data))
            data.update(values)
            if "ceo_yedegi" in govde:
                data[C.CEO_BACKUP] = {C.CEO_BACKUP.ENABLED: govde["ceo_yedegi"]}
            api_alanlari = [k for k in GENEL_ALANLARI if k.startswith("api_kredisi_") and k in govde]
            if api_alanlari:
                A = C.API_CREDIT
                blok = dict(data[A]) if isinstance(data.get(A), dict) else {}
                if "api_kredisi_acik" in govde:
                    blok[A.ENABLED] = govde["api_kredisi_acik"]
                if "api_kredisi_varsayilan" in govde:
                    blok[A.DEFAULT] = names.canon(names.BILLING, govde["api_kredisi_varsayilan"])
                if blok.get(A.ENABLED) is not True:
                    blok[A.DEFAULT] = names.BILLING.SUBSCRIPTION  # the credit off: new jobs run on the subscription
                if api_toplam is not None:
                    blok[A.TOTAL_USD] = api_toplam
                if "api_kredisi_sinirlar" in govde:
                    had = any(blok.get(k) for k in API_SINIRLARI.values())
                    for alan, key in API_SINIRLARI.items():
                        if govde["api_kredisi_sinirlar"].get(alan):
                            blok[key] = round(float(govde["api_kredisi_sinirlar"][alan]), 2)
                        else:
                            blok.pop(key, None)
                    if not any(blok.get(k) for k in API_SINIRLARI.values()):
                        blok.pop(A.LIMITS_SINCE, None)
                    elif not had or not blok.get(A.LIMITS_SINCE):  # counting starts with the first limit
                        blok[A.LIMITS_SINCE] = datetime.now().astimezone().isoformat(timespec="seconds")
                if "api_kredisi_bitis" in govde:
                    blok[A.EXPIRES] = _gun_sonu(govde["api_kredisi_bitis"])
                data[A] = blok
            if "npc_sohbet" in govde:  # a missing limit keeps the file's (or the default)
                yeni = govde["npc_sohbet"]
                data[C.NPC_CHAT] = {C.NPC_CHAT.ENABLED: yeni["acik"], C.NPC_CHAT.HOURLY_LIMIT: yeni.get(
                    "saatlik_sinir", npc_sohbet.ayar(data)["saatlik_sinir"])}
        yaz(config_path, degistir)
        if api_toplam is not None:
            import credit_limits
            credit_limits.note_reading(durum_dir, govde["api_kredisi_bakiye_usd"])
        out = {"islem": kind, "ad": "", "alanlar": [k for k in GENEL_ALANLARI if k in govde]}
        if "dil" in govde:
            # a new language: the server asks for a fresh CEO session (its system text and reminder line change)
            out["dil_degisti"] = bool(onceki_dil) and onceki_dil[0] != govde["dil"]
        return out
    if kind == "studyo-profili":
        # one project's studio profile (bin/studyo.py): set, or removed with profil null
        _anahtarlar(govde, ("islem", "proje", "profil"))
        ad = govde.get("proje")
        if "profil" not in govde:
            # deleting needs the explicit `profil: null` the page sends; a body without the key is incomplete
            raise Hata(400, [M("profil gönderilmeli (silmek için profil: null).")])
        profil = govde["profil"]
        if profil is not None:
            errors = studyo_profili_dogrula(profil)
            if errors:
                raise Hata(400, errors)

        def profil_yaz(data):
            projects = data.get(C.PROJECTS) if isinstance(data.get(C.PROJECTS), dict) else {}
            if not isinstance(ad, str) or ad not in projects:
                raise Hata(404, [M("'{ad}' adında bir proje yok.", ad=ad)])
            profiles = data.get(C.STUDIO_PROFILES)
            profiles = dict(profiles) if isinstance(profiles, dict) else {}
            if profil is None:
                profiles.pop(ad, None)
            else:
                profiles[ad] = profil_kaydi(studyo_profili_temiz(profil))
            if profiles:
                data[C.STUDIO_PROFILES] = profiles
            else:
                _ust_anahtari_sil(data, C.STUDIO_PROFILES)
        yaz(config_path, profil_yaz)
        return {"islem": kind, "ad": ad, "silindi": profil is None}
    if kind == "calisanlar":  # memberships, first / second choice, their projects (bin/workers.py)
        _anahtarlar(govde, ("islem",) + workers.FIELDS)

        def calisanlari_yaz(data):
            errors = workers.check(data, govde)
            if errors:
                raise Hata(400, errors)
            for ad in workers.new_hosts(data, govde):  # its open jobs were added for the other program's host
                reason = acik_is_engeli(data, ad, durum_dir)
                if reason:
                    raise Hata(409, [reason])
            workers.apply(data, govde)
        yaz(config_path, calisanlari_yaz)
        return {"islem": kind, "ad": ""}
    if kind == "sinirlar":
        _anahtarlar(govde, ("islem",) + tuple(SINIRLAR))
        errors = sinirlar_dogrula(govde)
        if errors:
            raise Hata(400, errors)
        yaz(config_path, lambda data: data.update({SINIRLAR[k][0]: govde[k] for k in SINIRLAR if k in govde}))
        return {"islem": kind, "ad": ""}
    if kind == "gizlilik":
        _anahtarlar(govde, ("islem",) + tuple(GIZLILIK))

        def gizliligi_yaz(data):
            errors = gizlilik_dogrula(data, govde)
            if errors:
                raise Hata(400, errors)
            data[C.PRIVACY] = gizlilik_blogu(govde)
        yaz(config_path, gizliligi_yaz)
        return {"islem": kind, "ad": ""}
    if kind == "notion":  # the one-way copy of reports and decisions (bin/notion.py)
        _anahtarlar(govde, ("islem",) + notion.ALANLAR)
        tamam = notion.kaydet(config_path, durum_dir, govde)
        return {"islem": kind, "ad": "", "acik": govde["acik"], "anahtar_tamam": tamam}
    if kind == "proje-sil":
        _anahtarlar(govde, ("islem", "ad"))
        ad = govde.get("ad")

        def sil(data):
            projects = data.get(C.PROJECTS) if isinstance(data.get(C.PROJECTS), dict) else {}
            if not isinstance(ad, str) or ad not in projects:
                raise Hata(404, [M("'{ad}' adında bir proje yok.", ad=ad)])
            reason = proje_sil_engeli(data, ad, durum_dir)
            if reason:
                raise Hata(409, [reason])
            del projects[ad]
            free = data.get(C.FREE_REVIEWER_PROJECTS)
            if isinstance(free, list) and ad in free:
                data[C.FREE_REVIEWER_PROJECTS] = [p for p in free if p != ad]
            for key in (C.EXTERNAL_CODER, C.PARALLEL):  # a later project of the same name starts without permissions
                blok = data.get(key)
                if isinstance(blok, dict) and isinstance(blok.get(key.PROJECTS), list) and ad in blok[key.PROJECTS]:
                    blok[key.PROJECTS] = [p for p in blok[key.PROJECTS] if p != ad]
            kopya = data.get(C.NOTION)
            if isinstance(kopya, dict) and isinstance(kopya.get(C.NOTION.PROJECTS), dict):
                kopya[C.NOTION.PROJECTS].pop(ad, None)
            profiles = data.get(C.STUDIO_PROFILES)
            if isinstance(profiles, dict) and ad in profiles:  # the studio profile goes with the project
                del profiles[ad]
                if not profiles:
                    _ust_anahtari_sil(data, C.STUDIO_PROFILES)
        yaz(config_path, sil)
        return {"islem": kind, "ad": ad}
    _anahtarlar(govde, ("islem", "proje"))
    proje = govde.get("proje")
    if not isinstance(proje, dict):
        raise Hata(400, [M("proje bir nesne olmalı (ad, path, description, …).")])
    ad = proje.get("ad")
    alanlar = {k: v for k, v in proje.items() if k != "ad"}
    ucretsiz_kaldirildi = []

    def ekle_ya_da_guncelle(data):
        projects = data.get(C.PROJECTS)
        if not isinstance(projects, dict):
            raise Hata(409, [M("office.json'da projects bölümü yok; ayarlar yazılmadı.")])
        if kind == "proje-guncelle":
            if not isinstance(ad, str) or ad not in projects or not isinstance(projects[ad], dict):
                raise Hata(404, [M("'{ad}' adında bir proje yok.", ad=ad)])
            errors = proje_dogrula(data, ad, alanlar, mevcut=ad)
            if errors:
                raise Hata(400, errors)
            entry = projects[ad]
            old_path = entry.get(P.PATH) if isinstance(entry.get(P.PATH), str) else ""
            if "path" in alanlar and (not old_path or
                                      _kimlik(_gercek(alanlar["path"].strip())) != _kimlik(_gercek(old_path))):
                # a new folder: never under open work (Kontrol and the workflow diffs use the folder)
                reason = acik_is_engeli(data, ad, durum_dir)
                if reason:
                    raise Hata(409, [M("Klasör şu an değiştirilemez: {neden}", "path", neden=reason)])
                # the free outside reviewers were the owner's decision for the old folder: off for the new one
                free = data.get(C.FREE_REVIEWER_PROJECTS)
                if isinstance(free, list) and ad in free:
                    data[C.FREE_REVIEWER_PROJECTS] = [p for p in free if p != ad]
                    ucretsiz_kaldirildi.append(ad)
        else:
            errors = proje_dogrula(data, ad, alanlar)
            if errors:
                raise Hata(400, errors)
            entry = projects[ad] = {}
        for key, value in _temiz_alanlar(alanlar).items():
            if value is None:
                for spelled in _proje_yazimlari(key):
                    entry.pop(spelled, None)
            else:
                entry[key] = value
        if not entry.get(P.PATH) or not entry.get(P.DESCRIPTION):  # path and description stay required
            raise Hata(400, [M("Klasör yolu ve açıklama boş bırakılamaz.")])
        # the order of a new entry: path first, then the rest as written
        if kind == "proje-ekle":
            projects[ad] = {k: entry[k] for k in (ALAN_ANAHTARI[a] for a in ALANLAR) if k in entry}
    yaz(config_path, ekle_ya_da_guncelle)
    out = {"islem": kind, "ad": ad}
    if kind == "proje-guncelle":
        out["ucretsiz_denetci_kaldirildi"] = bool(ucretsiz_kaldirildi)
    return out


# --- GET /api/ayarlar ---

def guven(path):
    """Claude Code's trust of a project folder (launch.folder_trusted: True / False / None unknown) and the command
    hint for an untrusted one ("" otherwise)."""
    try:
        real = _gercek(path)
    except (TypeError, ValueError):
        return None, ""
    trusted = launch.folder_trusted(real)
    return trusted, (f"cd {shlex.quote(real)} && claude" if trusted is False else "")


def _api_ayar(cfg):
    import api_kredisi
    return api_kredisi.ayarlar(cfg or {})


def api_varsayilan_dogrula(config_path, value, acik=None):
    """The default payer of the API credit (bin/api_kredisi.py): abonelik | api; api only while the credit is on
    (`acik`: the switch sent in the same body, else the file's)."""
    import api_kredisi
    value = names.canon(names.BILLING, value)
    if value not in api_kredisi.KIMLIKLER:
        return [M("Varsayılan ödeme yolu abonelik ya da api olmalı.", "api_kredisi_varsayilan")]
    if value != api_kredisi.API:
        return []
    if acik is None:
        try:
            data = launch.load(config_path) if config_path else {}
        except (OSError, ValueError, launch.Refused):
            data = {}
        acik = api_kredisi.ayarlar(data)["acik"]
    if acik is not True:
        return [M("API kredisi kapalı; yeni işler API kredisiyle çalışamaz.", "api_kredisi_varsayilan")]
    return []


def api_kredisi_dogrula(govde):
    """The credit's switch (bool), balance (USD, 0 … API_BAKIYE_EN_COK) and end date ("" or YYYY-MM-DD)."""
    errors = []
    if "api_kredisi_acik" in govde and not isinstance(govde["api_kredisi_acik"], bool):
        errors.append(M("API kredisi açık ya da kapalı olmalı.", "api_kredisi_acik"))
    if "api_kredisi_bakiye_usd" in govde:
        v = govde["api_kredisi_bakiye_usd"]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or not 0 <= v <= API_BAKIYE_EN_COK:
            errors.append(M("Kalan bakiye 0 ile {en_cok} dolar arasında bir sayı olmalı.", "api_kredisi_bakiye_usd",
                            en_cok=API_BAKIYE_EN_COK))
    if "api_kredisi_sinirlar" in govde:
        v = govde["api_kredisi_sinirlar"]
        if not isinstance(v, dict) or set(v) - set(API_SINIRLARI) or any(
                x is not None and (isinstance(x, bool) or not isinstance(x, (int, float)) or
                                   not 0.01 <= x <= API_BAKIYE_EN_COK) for x in v.values()):
            errors.append(M("Sınırlar 0,01 ile {en_cok} dolar arasında olmalı (boş = sınır yok).",
                            "api_kredisi_sinirlar", en_cok=API_BAKIYE_EN_COK))
    if "api_kredisi_bitis" in govde:
        v = govde["api_kredisi_bitis"]
        if not isinstance(v, str) or (v and _gun_sonu(v) is None):
            errors.append(M("Bitiş tarihi YYYY-AA-GG biçiminde olmalı (boş = bitiş yok).", "api_kredisi_bitis"))
    return errors


def _gun_sonu(text):
    """"YYYY-MM-DD" → that day's 23:59 local time as ISO with its offset; "" → "" (no end); anything else → None."""
    if text == "":
        return ""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return None
    try:
        gun = datetime.strptime(text, "%Y-%m-%d")
        if not 2000 <= gun.year <= 2100:
            return None
        return gun.replace(hour=23, minute=59).astimezone().isoformat(timespec="seconds")
    except (ValueError, OverflowError, OSError):
        return None


def sinirlar_dogrula(govde):
    if not any(k in govde for k in SINIRLAR):
        return [M("Değiştirilecek bir sınır gönderilmeli.")]
    errors = []
    for alan, (_, en_az, en_cok) in SINIRLAR.items():
        v = govde.get(alan, en_az)
        if not isinstance(v, int) or isinstance(v, bool) or not en_az <= v <= en_cok:
            errors.append(M("{en_az} ile {en_cok} arasında bir tam sayı yaz.", alan, en_az=en_az, en_cok=en_cok))
    return errors


def sinirlar_ozet(cfg):
    import dispatcher  # lazy: it imports launch, which this module's callers may still be loading
    degerler = (*dispatcher.limits(cfg or {}), dispatcher.onay_siniri(cfg or {}))
    return {alan: {"deger": deger, "en_az": SINIRLAR[alan][1], "en_cok": SINIRLAR[alan][2]}
            for alan, deger in zip(SINIRLAR, degerler)}


def gizlilik_blogu(govde):
    return {key: yasaklar._girdiler(govde[alan], alan) for alan, key in GIZLILIK.items()}


def gizlilik_dogrula(cfg, govde):
    """The page's three privacy lists: every one must be sent (a missing one would silently go back to the defaults),
    and no rule may close the office's own folder, its notes or a registered project."""
    errors = []
    for alan in GIZLILIK:
        try:
            for x in yasaklar._girdiler(govde.get(alan), alan):
                if KONTROL.search(x) or SATIR.search(x):
                    errors.append(M("Her ad tek satır olmalı.", alan))
                    break
        except yasaklar.Hatali:
            errors.append(M("En fazla {sayi} ad eklenebilir, her biri en çok {uzunluk} karakter.", alan,
                            sayi=yasaklar.MAX_GIRDI, uzunluk=yasaklar.MAX_UZUNLUK))
    if errors:
        return errors
    girdiler = yasaklar._girdiler(govde["yasak_yollar"], "yasak_yollar")
    kurallar = {x: yasaklar.Kurallar({**{alan: [] for alan in GIZLILIK}, "yasak_yollar": [x]}) for x in girdiler}
    projects = cfg.get(C.PROJECTS) if isinstance(cfg.get(C.PROJECTS), dict) else {}
    yerler = [(ad, e.get(P.PATH)) for ad, e in projects.items() if isinstance(e, dict)] + \
        [(M("ofisin klasörü"), launch.ROOT), (M("notlar klasörü"), cfg.get(C.VAULT_FOLDER))]
    for x, kural in kurallar.items():  # one error a name, with the first place it closes
        for ad, yol in yerler:
            if isinstance(yol, str) and yol and any(kural.yasak_yol(p) for p in (os.path.expanduser(yol), _gercek(yol))):
                errors.append(M("\"{girdi}\" adını listeden çıkar; ofisin kullandığı bir yeri kapatıyor: {ad}.",
                                "yasak_yollar", girdi=x, ad=ad))
                break
    return errors


def api_kredisi_ozet(cfg, durum_dir):
    """The Ayarlar tab's credit block: {tanimli, acik, varsayilan, bakiye_usd (the estimate), bitis_tarih
    (YYYY-MM-DD local or ""), suresi_doldu, fatura_url, sinirlar ({day|week|month: usd})}. Never anything about the
    key."""
    import api_kredisi
    import credit_limits
    k = api_kredisi.kalan(cfg or {}, durum_dir) if durum_dir else dict(_api_ayar(cfg), kalan_tahmini_usd=0.0,
                                                                     bitis="", suresi_doldu=False)
    son = api_kredisi.ayarlar(cfg or {})["bitis"]
    return {"tanimli": isinstance((cfg or {}).get(C.API_CREDIT), dict), "acik": k["acik"],
            "varsayilan": k["varsayilan"], "bakiye_usd": round(float(k["kalan_tahmini_usd"]), 2),
            "bitis_tarih": son.astimezone().strftime("%Y-%m-%d") if son else "", "suresi_doldu": k["suresi_doldu"],
            "fatura_url": k.get("fatura_url") or "", "sinirlar": credit_limits.limits(cfg or {})}


def ozet(cfg, durum_dir=None):
    """The GET /api/ayarlar body from the running cfg."""
    projects = (cfg or {}).get(C.PROJECTS) if isinstance((cfg or {}).get(C.PROJECTS), dict) else {}
    vault = (cfg or {}).get(C.VAULT_FOLDER)
    counts = acik_is_sayilari(os.path.expanduser(vault)) if isinstance(vault, str) and vault.strip() else {}
    rows = []
    for ad, entry in list(projects.items()):
        if not isinstance(entry, dict):
            continue
        # the page's field names (unchanged in stage 1) from the entry's ofis.json keys
        path = entry.get(P.PATH) if isinstance(entry.get(P.PATH), str) else ""
        trusted, hint = guven(path) if path else (None, "")
        rows.append({
            "ad": ad, "path": path, "tam_yol": _gercek(path) if path else "",
            "description": entry.get(P.DESCRIPTION) if isinstance(entry.get(P.DESCRIPTION), str) else "",
            "notes": entry.get(P.NOTES) if isinstance(entry.get(P.NOTES), str) else "",
            "hassas_yollar": [x for x in entry.get(P.SENSITIVE_PATHS) or [] if isinstance(x, str)]
            if isinstance(entry.get(P.SENSITIVE_PATHS), list) else [],
            "sorumlu": _sayfa_alanlari(entry[P.LEAD], SORUMLU_ANAHTARI) if isinstance(entry.get(P.LEAD), dict)
            else {},
            "sistem": _sayfa_alanlari(entry[P.SERVER_ROOM], SISTEM_ANAHTARI)
            if isinstance(entry.get(P.SERVER_ROOM), dict) else {},
            "yerlesik": ad in YERLESIK, "acik_is_sayisi": counts.get(ad, 0), "guven": trusted, "ipucu": hint})
    profiles = (cfg or {}).get(C.STUDIO_PROFILES) if isinstance((cfg or {}).get(C.STUDIO_PROFILES), dict) else {}
    return {"ofis_adi": ofis_adi(cfg), "sahip_adi": sahip.ad(cfg), "npc_sohbet": npc_sohbet.ayar(cfg),
            "ceo_yedegi": ceo_yedegi.acik(cfg), "dil": dil.kod(cfg), "projeler": rows,
            "calisanlar": workers.choice(cfg or {}), "sinirlar": sinirlar_ozet(cfg),
            "gizlilik": {alan: list(v) for alan, v in yasaklar.kurallar().ayar.items()},
            "notion": notion.ozet(cfg, durum_dir),
            "notlar_klasoru": vault if isinstance(vault, str) else "",
            # the API credit (bin/api_kredisi.py): switch, default payer, balance estimate, end date
            "api_kredisi": api_kredisi_ozet(cfg, durum_dir),
            # the studio profiles (bin/studyo.py): as stored, for the Ayarlar tab's form (only registered projects)
            "studyo_profilleri": {p: profil_sayfasi(v) for p, v in profiles.items()
                                  if p in projects and isinstance(v, dict)},
            "kurallar": {
        "diller": list(dil.DILLER),
        "ad_regex": AD.pattern, "ayrilmis": list(AYRILMIS), "yerlesik": list(YERLESIK),
        "aciklama_siniri": ACIKLAMA_SINIRI, "notlar_siniri": NOTLAR_SINIRI, "ofis_adi_siniri": OFIS_ADI_SINIRI,
        "sahip_adi_siniri": sahip.SINIR, "npc_saatlik_en_cok": npc_sohbet.EN_COK_SAATLIK,
        "npc_saatlik_varsayilan": npc_sohbet.VARSAYILAN_SAATLIK,
        "hassas_sayisi": HASSAS_SAYISI, "sorumlu_alanlari": list(SORUMLU_ALANLARI),
        "sistem_alanlari": list(SISTEM_ALANLARI), "alanlar": list(ALANLAR), "islemler": list(ISLEMLER),
        "studyo_bicimler": list(STUDYO_BICIMLER), "studyo_tur_sayisi": STUDYO_TUR_SAYISI,
        "studyo_aciklama_siniri": STUDYO_ACIKLAMA_SINIRI, "studyo_stil_siniri": STUDYO_STIL_SINIRI}}


ISLEM_METNI = {"proje-ekle": dil.N_("Ayarlar sayfasından proje eklendi: {ad}."),
               "proje-guncelle": dil.N_("Ayarlar sayfasından proje güncellendi: {ad}."),
               "proje-sil": dil.N_("Ayarlar sayfasından proje silindi: {ad}.")}


def bildirim(sonuc, cfg=None):
    """The CEO's one notice after a project change on the page, or None (genel). It carries no text typed on the
    page (the description stays in ofis.json and OFIS/Projeler/<P>.md): only the server's own words and the
    validated project name."""
    what = ISLEM_METNI.get(sonuc.get("islem"))
    if not what:
        return None
    ad = sonuc.get("ad")
    e = sahip.dilde("e", cfg)
    text = names.PREFIXES.SYSTEM + dil.t(what, cfg, ad=ad)
    if sonuc["islem"] == "proje-sil":
        return text + " " + dil.t("Bu projeye artık iş eklenemez; Obsidian'daki notları olduğu gibi duruyor. {sahip_e} "
                                  "tek satırla söyle.", cfg, sahip_e=e)
    if sonuc.get("ucretsiz_denetci_kaldirildi"):
        text += " " + dil.t("Klasörü değiştiği için bu projede ücretsiz dış denetçiler kapatıldı; yeniden açmak "
                            "{sahip_in} kararı.", cfg, sahip_in=sahip.dilde("in", cfg))
    vault = (cfg or {}).get(C.VAULT_FOLDER)
    folder = os.path.basename(os.path.normpath(vault.strip())) if isinstance(vault, str) and vault.strip() else ""
    folder = folder or names.VAULT_FOLDER  # the office folder's real name (addendum: never a hard-coded OFIS)
    return text + " " + dil.t("Bu projeye iş eklemeden önce {dosya}'daki kaydını ve {not_} notunu oku. {sahip_e} tek "
                              "satırla söyle.", cfg, dosya=names.CONFIG_FILE,
                              not_=f"{folder}/{names.VAULT_DIRS.PROJECTS}/{ad}.md", sahip_e=e)


# --- the live refresh ---

class Yenileyici:
    """Takes ofis.json's live keys into the running cfg (see the module doc). One per server (the post office's)."""

    def __init__(self, cfg, config_path, durum_dir=None, log=None):
        self.cfg = cfg
        self.config_path = config_path
        self.durum_dir = durum_dir
        self.log = log or (lambda line: None)
        self.seen = None
        self.uyarilan = set()  # projects whose kept-on-removal line was logged
        self.tutulan = set()  # projects removed from the file but kept for their open work
        self._tik = 0  # unchanged-file calls since the last read, while something is held
        self._lock = threading.Lock()

    def yenile(self, zorla=False):
        """Returns {eklenen, guncellenen, silinen, tutulan} (project names; all empty when nothing was read)."""
        empty = {"eklenen": [], "guncellenen": [], "silinen": [], "tutulan": []}
        if not self.config_path:
            return empty
        with self._lock:
            try:
                mtime = os.stat(self.config_path).st_mtime_ns
            except OSError:
                return empty
            if mtime == self.seen and not zorla:
                # a held project leaves once its work ends: read the unchanged file again every ~minute meanwhile
                if not self.tutulan:
                    return empty
                self._tik += 1
                if self._tik < TUTULAN_TEKRAR_TIK:
                    return empty
            self._tik = 0
            try:
                with open(self.config_path, encoding="utf-8") as f:
                    fresh = json.load(f)
            except (OSError, ValueError):
                return empty  # mid-edit or broken: tried again on the next change
            fresh = names.canon_config(fresh)  # every spelling of every key; a non-dict passes through
            if not isinstance(fresh, dict) or not isinstance(fresh.get(C.PROJECTS), dict):
                self.seen = mtime
                self.log(f"{os.path.basename(self.config_path)}: {C.PROJECTS} bölümü okunamadı; çalışan ayarlar "
                         "değişmedi")
                return empty
            self.seen = mtime
            changes = tazele(self.cfg, fresh, self.durum_dir, self.uyarilan, self.log)
            self.tutulan = set(changes["tutulan"])
            return changes


def tazele(cfg, fresh, durum_dir=None, uyarilan=None, log=None):
    """Applies a freshly read ofis.json to the running cfg (projects, the live top-level keys, the advisor keys)."""
    import danisman  # lazy: danisman imports this module
    fresh = names.canon_config(fresh)  # idempotent: the caller may pass the file as read
    danisman.refresh(cfg, fresh)
    old = cfg.get(C.PROJECTS) if isinstance(cfg.get(C.PROJECTS), dict) else {}
    new = {name: entry for name, entry in fresh[C.PROJECTS].items() if isinstance(entry, dict)}
    changes = {"eklenen": [n for n in new if n not in old],
               "guncellenen": [n for n in new if n in old and old[n] != new[n]], "silinen": [], "tutulan": []}
    for name in [n for n in old if n not in new]:
        reason = proje_sil_engeli(cfg, name, durum_dir) if name not in YERLESIK else None
        if reason:
            new[name] = old[name]
            changes["tutulan"].append(name)
            if uyarilan is not None and name not in uyarilan:
                uyarilan.add(name)
                if log:
                    log(f"{names.CONFIG_FILE}: '{name}' dosyadan çıkarıldı ama açık işi var; çalışan ofiste tutuluyor ({reason})")
        else:
            changes["silinen"].append(name)
    if uyarilan is not None:
        uyarilan.intersection_update(changes["tutulan"])
    cfg[C.PROJECTS] = new  # one assignment: a reader holding the old dict keeps a consistent view
    for key in CANLI_ANAHTARLAR:
        if key in fresh:
            cfg[key] = fresh[key]
        else:
            cfg.pop(key, None)
    return changes
