"""The morning summary (plan "Sonraki iş (7)" Ekler, owner decision 2026-11-12): every morning at ofis.json `sabah_ozeti`
(default "08:30", the office time zone ofis_sahnesi.saat_dilimi) the server writes OFIS/Ozetler/YYYY-MM-DD.md and sends
the CEO ONE "[Ofis · sistem]" notice "Sabah özeti hazır: [[YYYY-MM-DD]] …" with 3–5 key lines. Deterministic, no model
call. Contents: yesterday's finished jobs with their Kontrol proof and $ · tokens, the pending decisions, the stuck or
stopped jobs, today's queue and schedules, one line per project, yesterday's total spending of the jobs, the Sunucu
odası's open suggestions and domain problems, the questions the managers answered yesterday and, separately, the ones
a manager handed back to the owner yesterday with the short reason (bin/mudur.py: two sections, and " · dün müdür kararı:
N" / " · müdürün <sahip>'e bıraktığı: K" on the notice's decision line when there were any).
When the latest memory health report (bin/hafiza_saglik.py, today's or yesterday's) found problems, one line under the
short table names it ("Hafıza sağlığı: N sorun · [[Saglik-YYYY-MM-DD]]").
It also names yesterday's end-of-day review (bin/gunsonu.py dunku): the note's link [[GunSonu-YYYY-MM-DD]] with the
number of bad cases and the review job, or that the evening window was skipped.

Catch-up: only the latest slot counts (today's once its time has come, else yesterday's), so a summary missed while the
server was off is written once and only within 24 hours; an older one never. Never two for one day: the state file
durum/ozet/son.json (the days written) and the note itself are both checked. A note that cannot be written sends no
notice (tried again on the next pass)."""
import json
import os
import re
import threading
from datetime import datetime, timedelta

import budget
import dil
import jobs
import model_durum
import mudur
import names
import sahip
import sorumlu

S = names.STATUS
CR = names.CHECK_RESULT
FOLDER = names.VAULT_DIRS.SUMMARIES  # write form; a day's note in another spelling (Summaries) counts as written
DEFAULT_SAAT = (8, 30)
SAAT = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")
STATE_DIR = names.STATE_DIRS.SUMMARY  # write form; the other spelling's son.json is read too
STATE_FILE = "son.json"  # store-internal (phase 3)
KEEP_DAYS = 30
SYSTEM_PREFIX = names.PREFIXES.SYSTEM
AYLAR = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık")
AYLAR_EN = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
            "November", "December")
ACIK = (S.STARTING, S.RUNNING, S.CHECKING, S.AWAITING_DECISION, S.IN_REVIEW)
KONTROL = {CR.PASSED: dil.N_("Kontrol geçti"), CR.FAILED: dil.N_("Kontrol geçmedi"), CR.NONE: dil.N_("kontrol yok"),
           CR.NO_RECORD: dil.N_("güvenilir kontrol kaydı yok"), CR.NOT_RUN: dil.N_("Kontrol çalıştırılmadı")}
MAX_LIST = 25


def _cfg(cfg):
    """ofis.json with its keys in the write form (any spelling in)."""
    return names.canon_config(cfg) if isinstance(cfg, dict) else {}


def _kontrol_label(value, cfg="tr"):
    """KONTROL's label of a kontrol_sonuc of any spelling, in cfg's display language."""
    entry = CR.entry(value) if isinstance(value, str) else None
    if entry is not None:
        for key, text in KONTROL.items():
            if CR.entry(key) is entry:
                return dil.t(text, cfg)
    return dil.t(KONTROL.get(str(value or ""), "kontrol yok"), cfg)


def saat(cfg):
    """(hour, minute) of ofis.json `sabah_ozeti` ("HH:MM"), else DEFAULT_SAAT."""
    value = _cfg(cfg).get(names.CONFIG.MORNING_SUMMARY)
    m = SAAT.fullmatch(value) if isinstance(value, str) else None
    return (int(m.group(1)), int(m.group(2))) if m else DEFAULT_SAAT


def son_slot(hm, now):
    """The latest summary time at or before `now` (an aware datetime in the office zone)."""
    slot = now.replace(hour=hm[0], minute=hm[1], second=0, microsecond=0)
    return slot if now >= slot else slot - timedelta(days=1)


def _tz(cfg):
    """The office zone (ofis.json ofis_sahnesi.saat_dilimi, else the system's local zone: bin/model_durum.py)."""
    return model_durum.office_tz(model_durum.saat_dilimi(_cfg(cfg)))


def tarih_metni(gun, cfg="tr"):
    """"17 Aralık 2026"; cfg in English (bin/dil.py kod: the CEO notices, an English office's notes): "17 December
    2026"."""
    d = datetime.strptime(gun, "%Y-%m-%d")
    return f"{d.day} {(AYLAR_EN if dil.kod(cfg) == 'en' else AYLAR)[d.month - 1]} {d.year}"


def _veri(text, limit=sorumlu.SATIR_SINIRI):
    """Model- or project-derived text (titles, the manager's short reason, suggestions, names) as one inert line of the
    note: sorumlu.tek_satir (control characters and newlines collapsed, cut to `limit`, "[" "]" "|" escaped, "](" broken —
    so no "[[x]]", "![](…)" or "[a](…)" link or embed survives) and, on top, "<" / ">" as HTML entities (no <img> or other
    tag that could load remote content in Obsidian) and no backticks (no code span breaking out)."""
    text = sorumlu.tek_satir(str(text or "").replace("`", "'"), limit)
    return text.replace("](", "] (").replace("<", "&lt;").replace(">", "&gt;")


def _link(note):
    stem = str(note or "")
    stem = stem[:-3] if stem.endswith(".md") else stem
    ok = jobs.NOTE_NAME.fullmatch(stem + ".md") and not re.search(r"[\[\]|#^]", stem)
    return f"[[{stem}]]" if ok else _veri(stem)


def _spend(t, cfg="tr"):
    try:
        usd = float(t.get("spent"))
    except (TypeError, ValueError):
        return ""
    return budget.spend_text(usd, t.get("tokens"), dil.kod(cfg))


def _kontrol(t, cfg="tr"):
    if not t.get("_kayit"):  # no server record: the note alone is never proof
        return dil.t("kontrol bilinmiyor", cfg)
    text = _kontrol_label(t.get("kontrol_sonuc"), cfg)
    n = t.get("kontrol_deneme")
    if names.canon(CR, t.get("kontrol_sonuc")) == CR.PASSED and isinstance(n, int) and n > 0:
        text += dil.t(" ({n}. deneme)", cfg, n=n)
    return text


def _is(t, *extra):
    bits = [f"{_link(t.get('note'))} — {_veri(t.get('title') or '', 100)}",
            *[e for e in extra if e]]
    return " · ".join(bits)


def _liste(items, bos, cfg="tr"):
    if not items:
        return bos
    more = len(items) - MAX_LIST
    return "\n".join(f"- {x}" for x in items[:MAX_LIST]) + \
        ("\n" + dil.t("- … ve {n} tane daha", cfg, n=more) if more > 0 else "")


def _kisaca(v, cfg="tr"):
    """The short summary table at the top of the note (the owner, 2026-11-13: the numbers first, then the sections)."""
    gecen = _gecen(v)
    h = v["harcama"]
    rows = [(dil.t("Dün biten", cfg), dil.t("{n} iş", cfg, n=len(v["biten"]))), (dil.t("Kontrol geçen", cfg), str(gecen)),
            (dil.t("Dünkü kullanım", cfg), (budget.spend_text(h.get("usd") or 0.0, h.get("token"), dil.kod(cfg)) + " · " +
                                   dil.t("{n} iş", cfg, n=int(h.get("is_sayisi") or 0))) if h else dil.t("kayıt yok", cfg)),
            (dil.t("Bekleyen karar", cfg), str(len(v["kararlar"]))), (dil.t("Takılan", cfg), str(len(v["takilan"]))),
            (dil.t("Bugün sırada", cfg), dil.t("{n} iş, {z} zamanlanmış iş", cfg, n=len(v["sirada"]), z=len(v["zamanlanmis"]))),
            (dil.t("Sunucu odası", cfg), dil.t("{n} öneri, {d} domain sorunu", cfg, n=len(v["oneriler"]), d=len(v["domain"])))]
    return "## " + dil.t("Kısaca", cfg) + "\n\n" + dil.t("| Konu | Durum |", cfg) + "\n|---|---|\n" + "\n".join(
        f"| {k} | {val.replace('|', '/')} |" for k, val in rows) + "\n"


def _gecen(v):
    """Yesterday's finished jobs whose server record says the Kontrol passed (any spelling)."""
    return sum(1 for t in v["biten"] if t.get("_kayit") and names.canon(CR, t.get("kontrol_sonuc")) == CR.PASSED)


def metin(gun, v, cfg="tr"):
    """The note's text for day `gun` from the gathered data `v` (SabahOzeti.veri), in cfg's display language (bin/dil.py
    kod; a Turkish note is unchanged)."""
    k = names.FM_KEYS
    en = dil.kod(cfg) == "en"

    def section(title, items, empty):  # title and empty: already in the display language
        return f"## {title}\n\n" + _liste(items, empty, cfg) + "\n"
    out = [f"---\n{k.KIND}: {names.KIND.MORNING_SUMMARY}\n{k.DATE}: {gun}\n{k.STATUS}: {names.NOTE_STATUS.WRITTEN}"
           "\n---\n",
           "# " + dil.t("Sabah özeti — {tarih}", cfg, tarih=tarih_metni(gun, cfg)) + "\n",
           dil.t("> Bu notu ofis sunucusu yazar (model çağrısı yok); elle düzenlenmez.", cfg) + "\n"]
    out.append(_kisaca(v, cfg))
    s = v.get("saglik")
    if isinstance(s, dict) and isinstance(s.get("sorun"), int) and s["sorun"] > 0:  # bin/hafiza_saglik.py
        out.append(dil.t("Hafıza sağlığı: {n} sorun · {not_}", cfg, n=s["sorun"], not_=_link(s.get("not"))) + "\n")
    limit = v.get("limitler_en") if en and v.get("limitler_en") else v.get("limitler")
    if limit:  # bin/limitler.py satir: the owner's Claude plan usage limits
        out.append(_veri(limit, 300) + "\n")
    out.append(section(dil.t("Dün biten işler", cfg), [_is(t_, t_.get("status"), _kontrol(t_, cfg), _spend(t_, cfg))
                                            for t_ in v["biten"]], dil.t("Dün biten iş yok.", cfg)))
    out.append(f"## {dil.t('Dünkü gün sonu değerlendirmesi', cfg)}\n\n" + _gun_sonu_satiri(v.get("gun_sonu"), cfg) + "\n")
    out.append(section(dil.t("Bekleyen kararlar", cfg), [
        f"{_link(d.get('note'))} — {_veri(d.get('title') or '', 100)}"
        + (f" · {_veri(d.get('project'), 30)}" if d.get("project") else "") for d in v["kararlar"]],
        dil.t("Bekleyen karar yok.", cfg)))
    out.append(section(dil.t("Dün müdürlerin cevapladığı sorular", cfg), [
        f"{_link(m.get('note'))} — {_veri(m.get('unvan') or '', 40)}"
        + (f" · {_veri(m.get('proje'), 30)}" if m.get("proje") else "")
        + (" · " + dil.t("{sahip} kendi cevabıyla değiştirdi", cfg, sahip=sahip.ad()) if m.get("degisti") else "")
        for m in v.get("mudur") or []], dil.t("Dün müdür kararı yok.", cfg)))
    out.append(f"## {dil.t('Dün müdürlerin {sahip_e} bıraktığı sorular', cfg, sahip_e=sahip.dilde('e', cfg))}\n\n" + _liste(
        [f"{_link(m.get('note'))} — {_veri(m.get('neden') or m.get('unvan') or '', 220)}"
         + (f" · {_veri(m.get('proje'), 30)}" if m.get("proje") else "")
         + (" · " + dil.t("hâlâ {sahip_in} cevabını bekliyor", cfg, sahip_in=sahip.dilde("in", cfg)) if m.get("acik") else "")
         for m in v.get("mudur_deniz") or []],
        dil.t("Dün müdürün {sahip_e} bıraktığı soru yok.", cfg, sahip_e=sahip.dilde("e", cfg)), cfg) + "\n")
    out.append(section(dil.t("Takılan ya da durdurulan işler", cfg), [
        _is(t_, t_.get("status"), str(t_.get("finished") or "")[:16].replace("T", " "))
        for t_ in v["takilan"]], dil.t("Takılan iş yok.", cfg)))
    sira = [_is(t_, _veri(t_.get("project"), 30), dil.t("bekletiliyor", cfg) if t_.get("held") else "",
                dil.t("engel var", cfg) if t_.get("blocked") else "") for t_ in v["sirada"]]
    zam = [dil.t("Zamanlanmış: {ad} · {proje} · {sonraki}", cfg, ad=_veri(z.get("ad"), 40), proje=_veri(z.get("proje"), 30),
             sonraki=_veri(z.get("sonraki"), 20)) for z in v["zamanlanmis"]]
    out.append(section(dil.t("Bugün sırada", cfg), sira + zam, dil.t("Sırada iş ve bugün zamanlanmış iş yok.", cfg)))
    out.append(section(dil.t("Projeler", cfg), [f"{p}: {line}" for p, line in v["projeler"]], dil.t("Kayıtlı proje yok.", cfg)))
    h = v["harcama"]
    out.append(f"## {dil.t('Dünkü toplam kullanım', cfg)}\n\n" + (
        budget.spend_text(h.get("usd") or 0.0, h.get("token"), dil.kod(cfg)) + " · " +
        dil.t("{n} iş (dolar işlerin API fiyatıyla karşılığıdır, abonelikte para ödenmez; CEO hariç)", cfg,
          n=int(h.get("is_sayisi") or 0)) if h else dil.t("Kayıtlı kullanım yok.", cfg)) + "\n")
    sunucu = [dil.t("Öneri: {metin}", cfg, metin=_veri(o, 200)) for o in v["oneriler"]] + \
        [dil.t("Domain: {metin}", cfg, metin=_veri(d, 200)) for d in v["domain"]]
    out.append(section(dil.t("Sunucu odası", cfg), sunucu, dil.t("Açık öneri ve domain sorunu yok.", cfg)))
    return "\n".join(out)


def _gun_sonu_satiri(g, cfg="tr"):
    """Yesterday's end-of-day review (bin/gunsonu.py dunku): its note's link, or that it was skipped."""
    if not isinstance(g, dict):
        return dil.t("Dün gün sonu değerlendirmesi yapılmadı (kapalı ya da kaydı yok).", cfg)
    if g.get("atlandi"):
        return dil.t("Dünkü gün sonu değerlendirmesi atlandı (akşam penceresinde bilgisayar ya da sunucu kapalıydı).",
                     cfg)
    line = dil.t("{not_} — kötü giden {n} durum", cfg, not_=_link(g.get("not")), n=int(g.get("kotu") or 0))
    return line + (dil.t(" · değerlendirme işi {is_}", cfg, is_=_link(g.get("is"))) if g.get("is") else "")


def _mudur_ozeti(items, deniz=(), cfg=None):
    """" · dün müdür kararı: N (<sahip>'in değiştirdiği M) · müdürün <sahip>'e bıraktığı: K" for the notice's decision
    line; each part only when there were any (step 4). cfg: the display language (bin/dil.py)."""
    out = ""
    if items:
        changed = sum(1 for m in items if m.get("degisti"))
        out += dil.t(" · dün müdür kararı: {n}", cfg, n=len(items)) + (
            dil.t(" ({sahip_in} değiştirdiği {n})", cfg, sahip_in=sahip.dilde("in", cfg), n=changed) if changed else "")
    if deniz:
        out += dil.t(" · müdürün {sahip_e} bıraktığı: {n}", cfg, sahip_e=sahip.dilde("e", cfg), n=len(deniz))
    return out


def _baslamayan(takilan, cfg=None):
    """" (başlatılamayan N: …)" for the jobs that never started (basarisiz), titles first: the office's own jobs
    (gün sonu, Ar-Ge) failing to start must not hide in one count (owner decision 2026-11-15)."""
    items = [t for t in takilan if names.canon(S, t.get("status")) == S.FAILED]
    if not items:
        return ""
    titles = ", ".join(str(t.get("title") or t.get("note") or "")[:60] for t in items[:3])
    return dil.t(" (başlatılamayan {n}: {basliklar}", cfg, n=len(items), basliklar=titles) + (
        " …" if len(items) > 3 else "") + ")"


def bildirim(gun, v, cfg=None):
    """The CEO notice: the title line and 3–5 key lines, in the display language of cfg (bin/dil.py; None: the
    office's file)."""
    gecen = _gecen(v)
    h = v["harcama"]
    en = dil.kod(cfg) == "en"
    lines = [dil.t("- Dün biten: {n} iş (Kontrol geçen {gecen})", cfg, n=len(v["biten"]), gecen=gecen)
             + (dil.t(" · dünkü kullanım {kullanim}", cfg, kullanim=budget.spend_text(
                 h.get("usd") or 0.0, h.get("token"), "en" if en else "tr")) if h else ""),
             dil.t("- Bekleyen karar: {n}", cfg, n=len(v["kararlar"]))
             + _mudur_ozeti(v.get("mudur") or [], v.get("mudur_deniz") or [], cfg),
             dil.t("- Takılan ya da durdurulan: {n}", cfg, n=len(v["takilan"])) + _baslamayan(v["takilan"], cfg),
             dil.t("- Bugün sırada: {n} iş, {z} zamanlanmış iş", cfg, n=len(v["sirada"]), z=len(v["zamanlanmis"]))]
    if v["oneriler"] or v["domain"]:
        lines.append(dil.t("- Sunucu odası: {n} öneri, {d} domain sorunu", cfg, n=len(v["oneriler"]),
                           d=len(v["domain"])))
    limit = v.get("limitler_en") if en else v.get("limitler")
    if limit:
        lines.append(f"- {limit}")
    return (names.PREFIXES.SYSTEM + dil.t("Sabah özeti hazır: [[{gun}]] — {tarih} özeti Obsidian'da.", cfg, gun=gun,
                                          tarih=tarih_metni(gun, cfg)) + "\n"
            + "\n".join(lines))


class SabahOzeti:
    """The server's pass: kontrol() writes the latest due summary once (see the module doc)."""

    def __init__(self, cfg, durum_dir, ceo, now=None, oneriler=None, log=None):
        self.cfg = cfg  # a callable: ofis.json as it is now
        self.durum_dir = durum_dir
        self.ceo = ceo
        self.now = now
        self.oneriler = oneriler or (lambda: [])  # the Sunucu odası's open suggestions (texts)
        self.log = log or (lambda line: None)
        self._lock = threading.Lock()

    def _state_path(self):
        return os.path.join(self.durum_dir, names.STATE_DIRS.SUMMARY, STATE_FILE)

    def _done(self):
        """The days written, from the state file of every spelling of the folder (durum/ozet, state/summary)."""
        days = set()
        for d in names.dirs(names.STATE_DIRS.SUMMARY, "state_dirs"):
            try:
                with open(os.path.join(self.durum_dir, d, STATE_FILE), encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError):
                continue
            listed = data.get("gunler") if isinstance(data, dict) else None
            days |= {x for x in listed if isinstance(x, str)} if isinstance(listed, list) else set()
        return sorted(days)

    def _mark(self, gun):
        days = sorted(set(self._done()) | {gun})[-KEEP_DAYS:]
        os.makedirs(os.path.dirname(self._state_path()), exist_ok=True)
        jobs._write_atomic(self._state_path(), json.dumps({"gunler": days}, ensure_ascii=False, indent=1) + "\n")

    def veri(self, cfg, gun):
        import sistem  # lazy: the state modules are heavy
        import state
        import zamanla
        import muhasebe
        cfg = _cfg(cfg)
        vault = os.path.expanduser(cfg[names.CONFIG.VAULT_FOLDER])
        dun = (datetime.strptime(gun, "%Y-%m-%d") - timedelta(days=1)).strftime("%Y-%m-%d")
        tasks = state.recent_tasks(vault, limit=0, cfg=cfg, durum_dir=self.durum_dir)
        for t in tasks:  # the Kontrol proof comes from the server record (a session can edit its note), like karne
            rec = state.cached_record(self.durum_dir, t.get("note")) if self.durum_dir else None
            t["_kayit"] = isinstance(rec, dict)
            if t["_kayit"]:
                rec = names.canon_record(rec)
                t["kontrol_sonuc"] = str(rec.get(names.RECORD_KEYS.CHECK_RESULT) or "")
                n = rec.get(names.RECORD_KEYS.CHECK_ATTEMPT)
                t["kontrol_deneme"] = n if isinstance(n, int) else 0
            t["status"] = names.canon(S, t.get("status"))  # the page's task rows: any spelling of the status
        by_note = lambda t: str(t.get("note"))  # noqa: E731
        bad = (S.STUCK, S.FAILED)
        biten = sorted((t for t in tasks if t.get("status") in jobs.FINAL_STATUSES and t.get("status") not in bad
                        and str(t.get("finished") or "")[:10] == dun), key=by_note)
        takilan = sorted((t for t in tasks if t.get("status") in bad
                          and dun <= str(t.get("finished") or "")[:10] <= gun), key=by_note)
        # a stuck job finished yesterday also counts as yesterday's finished job (its proof says it did not pass)
        biten = sorted(biten + [t for t in takilan if str(t.get("finished") or "")[:10] == dun], key=by_note)
        sirada = sorted((t for t in tasks if t.get("status") == S.QUEUED), key=by_note)
        tz = _tz(cfg)
        sonu = datetime.strptime(dun, "%Y-%m-%d").replace(hour=23, minute=59, second=59, tzinfo=tz)
        try:
            harcama = muhasebe.ozet(vault, tasks, now=sonu, tz=str(tz.key), durum_dir=self.durum_dir)["bugun"]
        except Exception:  # noqa: BLE001 — the spending line only
            harcama = {}
        zamanli = []
        try:
            for z in zamanla.summaries(self.durum_dir, datetime.strptime(gun, "%Y-%m-%d")):
                if not z.get("duraklatildi") and str(z.get("sonraki") or "").startswith(gun):
                    zamanli.append(z)
        except Exception:  # noqa: BLE001
            zamanli = []
        projeler = []
        for p in sorted((cfg.get(names.CONFIG.PROJECTS) or {})):
            mine = [t for t in tasks if t.get("project") == p]
            calisan = sum(1 for t in mine if t.get("status") in ACIK)
            sira = sum(1 for t in mine if t.get("status") == S.QUEUED)
            dun_biten = sum(1 for t in biten if t.get("project") == p)
            projeler.append((p, dil.t("{calisan} çalışan · {sira} sırada · dün {biten} bitti", cfg, calisan=calisan,
                                      sira=sira, biten=dun_biten)))
        try:
            oneriler = [o for o in self.oneriler() if isinstance(o, str)]
        except Exception:  # noqa: BLE001 — the computer could not be read: no suggestions this morning
            oneriler = []
        domain = []
        try:
            d = sistem.domain_ozeti(self.durum_dir, cfg)
            for row in d.get("domainler") or []:
                for s in row.get("sorunlar") or []:
                    domain.append(f"{row.get('proje')}: {row.get('domain')} — {s.get('metin')}")
        except Exception:  # noqa: BLE001
            domain = []
        try:  # step 4: the questions the managers answered yesterday (bin/mudur.py)
            mudur_kararlari = mudur.dunku(self.durum_dir, vault, dun, cfg=cfg)
        except Exception:  # noqa: BLE001 — that section only
            mudur_kararlari = []
        try:  # the questions a manager handed back to the owner yesterday, with the short reason
            mudur_deniz = mudur.dunku_deniz(self.durum_dir, vault, dun, cfg=cfg)
        except Exception:  # noqa: BLE001 — that section only
            mudur_deniz = []
        try:  # yesterday's end-of-day review note (bin/gunsonu.py; lazy: it imports this module)
            import gunsonu
            gun_sonu = gunsonu.dunku(self.durum_dir, dun)
        except Exception:  # noqa: BLE001 — that line only
            gun_sonu = None
        try:  # the latest memory health report (bin/hafiza_saglik.py; lazy: it imports this module)
            import hafiza_saglik
            saglik = hafiza_saglik.ozet_icin(self.durum_dir, gun)
        except Exception:  # noqa: BLE001 — that line only
            saglik = None
        try:  # The owner's Claude plan usage limits (bin/limitler.py; None when off or without data)
            import limitler
            limit_satiri = limitler.satir(cfg)
            limit_satiri_en = limitler.satir(cfg, dil_kodu="en")  # the notice's line in an English office
        except Exception:  # noqa: BLE001 — that line only
            limit_satiri = limit_satiri_en = None
        return {"biten": biten, "kararlar": state.pending_decisions(vault), "mudur": mudur_kararlari,
                "gun_sonu": gun_sonu, "saglik": saglik, "limitler": limit_satiri,
                "limitler_en": limit_satiri_en,
                "mudur_deniz": mudur_deniz,
                "takilan": takilan, "sirada": sirada,
                "zamanlanmis": zamanli, "projeler": projeler, "harcama": harcama, "oneriler": oneriler,
                "domain": domain}

    def kontrol(self):
        """Writes the latest due summary when it is not written yet; returns its day, else None."""
        with self._lock:
            cfg = _cfg(self.cfg())
            tz = _tz(cfg)
            now = self.now() if self.now else datetime.now(tz)
            now = now.astimezone(tz) if now.tzinfo else now.replace(tzinfo=tz)
            slot = son_slot(saat(cfg), now)
            if now - slot >= timedelta(hours=24):
                return None
            gun = slot.strftime("%Y-%m-%d")
            vault = os.path.expanduser(str(cfg.get(names.CONFIG.VAULT_FOLDER) or ""))
            folder = os.path.join(vault, names.VAULT_DIRS.SUMMARIES)
            target = os.path.join(folder, f"{gun}.md")
            if gun in self._done():
                return None
            # written (in any spelling of the folder), but the notice / mark did not follow (enqueue is idempotent)
            if any(os.path.lexists(os.path.join(vault, d, f"{gun}.md"))
                   for d in names.dirs(names.VAULT_DIRS.SUMMARIES, "vault_dirs")):
                self.ceo.enqueue(bildirim(gun, self.veri(cfg, gun), cfg), f"sabah-ozeti-{gun}")
                self._mark(gun)
                return None
            v = self.veri(cfg, gun)
            text = metin(gun, v, cfg)
            try:
                if os.path.islink(folder):
                    raise OSError(f"the {names.VAULT_DIRS.SUMMARIES} folder is a link")
                os.makedirs(folder, exist_ok=True)
                jobs._write_atomic(target, text)
            except OSError as e:
                self.log(f"ofis: sabah özeti yazılamadı: {type(e).__name__}")
                return None
            self.ceo.enqueue(bildirim(gun, v, cfg), f"sabah-ozeti-{gun}")
            self._mark(gun)
            return gun

    def run(self, stop_event, interval=30):
        while not stop_event.is_set():
            try:
                self.kontrol()
            except Exception as e:  # noqa: BLE001 — never stops the server
                self.log(f"ofis: sabah özeti hatası: {type(e).__name__}: {e}")
            stop_event.wait(interval)
