"""The office's display language (ofis.json `dil`: "tr" | "en", default "tr"; the Ayarlar tab's Genel).

Only the texts the page shows are translated, at the place they are put into an API answer (bin/state.py, the stop
reasons of the progress line; bin/kullanim.py; bin/limitler.py `sayfa`; bin/sistem.py; the Ayarlar errors). Since
2026-11-19 the CEO notices of the job lifecycle follow `dil` too (bin/postoffice.py, bin/kontrol.py, bin/akis.py,
bin/mudur.py, bin/dispatcher.py — every notice of a job finishing, sticking, being stopped or escalated, of a
workflow stopping or waiting for approval, of a manager answering, of the dispatcher holding work back), each at
the place it is enqueued, with the owner's name through bin/sahip.py `e`/`in_` (English: the bare name / "Name's");
web/ofis-text.js `bildirimKarti` knows their English shapes for the chat cards. Codes stay codes; vault notes,
session contracts, the notes' own Turkish blocks and `ofis.py` output stay Turkish. The rest of the CEO notices
(morning summary, end-of-day, model cards, Ar-Ge, Yakala, domains, memory health, schedules, announcements) stay
Turkish for now. Strings are keyed by their Turkish source: t(text, cfg) returns it as is in Turkish and the
English entry of EN in English (the Turkish text when an entry is missing). `{name}` placeholders are filled from
keyword arguments in both languages; an English entry may be a tuple (one, other), chosen by n (1 = one).
test/test_dil.py checks the entries against the t("…") literals.

kod(cfg): cfg's valid `dil` when cfg is a dict, else this repository's ofis.json (cached by the file's identity), else
"tr". Standard library only.
"""
import json
import os
import re
import threading

import names
import yasaklar

KEY = names.CONFIG.LANGUAGE  # ofis.json `dil` (the write form; every spelling is read: _deger)
DILLER = ("tr", "en")
VARSAYILAN = "tr"
ADLAR = {"tr": "Türkçe", "en": "English"}
CONFIG = None  # a test may point this module at a file of its own; None = yasaklar.test_config() or the repo's file

_kilit = threading.Lock()
_onbellek = {}
_YER = re.compile(r"\{(\w+)\}")


def dogrula(value):
    """[] for a usable language code, else the (Turkish source) error."""
    if value not in DILLER:
        return [Metin("Dil şunlardan biri olmalı: {diller}.", "dil", diller=", ".join(DILLER))]
    return []


def _dosyadan():
    # the test-only override, else this repository's config file (office.json if it exists, else ofis.json)
    path = CONFIG or yasaklar.test_config() or names.config_path(yasaklar.ROOT)
    try:
        st = os.stat(path)
    except OSError:
        return None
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
    value = _deger(data)
    code = value if value in DILLER else None
    with _kilit:
        _onbellek[path] = (kimlik, code)
    return code


def _deger(cfg):
    """cfg's language value under any spelling of its key (dil, language; the write form first), or None."""
    if not isinstance(cfg, dict):
        return None
    for key in names.spellings(names.CONFIG, KEY):
        if key in cfg:
            return cfg[key]
    return None


def kod(cfg=None):
    """"tr" or "en". cfg may be the config dict, a language code, or None (the file in force)."""
    if isinstance(cfg, str):
        return cfg if cfg in DILLER else VARSAYILAN
    if isinstance(cfg, dict):
        value = _deger(cfg)
        return value if value in DILLER else VARSAYILAN
    return _dosyadan() or VARSAYILAN


def _doldur(text, values):
    if not values:
        return text
    return _YER.sub(lambda m: str(values[m.group(1)]) if m.group(1) in values else m.group(0), text)


def t(text, cfg=None, **values):
    """text in the display language of cfg (see kod), placeholders filled."""
    source = str(text)
    out = source
    if kod(cfg) == "en":
        e = EN.get(source)
        if isinstance(e, str):
            out = e
        elif isinstance(e, tuple) and len(e) == 2:
            out = e[0] if values.get("n") == 1 else e[1]
    return _doldur(out, values)


def N_(text):
    """Marks a Turkish module constant for translation without translating it (t() it where it is drawn)."""
    return text


def isim_ekleri(cfg=None):
    """{adi, e, in, den, i, de}: the owner's name with its Turkish case suffixes, in the display language (in
    English the bare name, the genitive "Name's") — for the CEO notices that follow ofis.json `dil`."""
    import sahip  # here, not at the top: bin/sahip.py imports this module
    return sahip.ekler(cfg if isinstance(cfg, dict) else None)


class Metin(str):
    """A Turkish display text built from a template (`sablon`) and its values, so it can be translated later: it is
    the filled Turkish string itself (comparisons and tests see that), plus `alan` (the form field it belongs to,
    "" = none)."""

    def __new__(cls, sablon, alan="", **values):
        self = super().__new__(cls, _doldur(sablon, values))
        self.sablon = sablon
        self.degerler = values
        self.alan = alan
        return self


def cevir(text, cfg=None):
    """A Metin (or a plain string) in the display language."""
    if isinstance(text, Metin):
        return t(text.sablon, cfg, **{k: cevir(v, cfg) if isinstance(v, Metin) else v for k, v in text.degerler.items()})
    return t(text, cfg)


# English entries, keyed by the Turkish source. Grouped by the module that uses them.
EN = {
    # bin/dil.py
    "Dil şunlardan biri olmalı: {diller}.": "Language must be one of: {diller}.",

    # bin/postoffice.py — the CEO notices of the job lifecycle (the display language, default Turkish)
    "{proje} akış adımı bitti ({adim}/{toplam} · {turu})":
        "{proje} workflow step finished ({adim}/{toplam} · {turu})",
    "{step_head}: {what}. Akış kendiliğinden ilerler (sonraki adım, inceleme kararı ya da en sonda {sahip_in} onay "
    "kartı); {sahip_e} ayrıca bildirmen gerekmez. Rapor:":
        "{step_head}: {what}. The workflow goes on by itself (the next step, the review verdict, or at the very end "
        "{sahip_in}'s approval card); {sahip_e} does not have to be told separately. Report:",
    "{proje} işi takıldı: {what}. {nok} {sahip_e} bildir. Projenin raporu:":
        "{proje} job stuck: {what}. {nok} Tell {sahip_e} in a sentence. The project's report:",
    "{proje} işi bitti: {what}. Kontrol yok (yalnız projenin kendi raporu). Özet:":
        "{proje} job finished: {what}. No Check (only the project's own report). Summary:",
    "{proje} işi takıldı: {what}. Neden:": "{proje} job stuck: {what}. Why:",
    "Güvenilir kontrol kaydı bulunamadı; iş kanıtsız kapatılmadı.":
        "No trusted Check record was found; the job was not closed without proof.",
    "İşin kullanım sınırı aşıldı: API karşılığı ~${harcanan} / ~${sinir}; {token}":
        "This job's usage cap was exceeded: API equivalent ~${harcanan} / ~${sinir}; {token}",
    "İşin kullanım sınırı aşıldı: API karşılığı ~${harcanan} / ~${sinir}":
        "This job's usage cap was exceeded: API equivalent ~${harcanan} / ~${sinir}",
    "İşin çağrı sınırı aşıldı: {kullanilan} / {sinir} model çağrısı ({harcama})":
        "This job's call cap was exceeded: {kullanilan} / {sinir} model calls ({harcama})",
    "İşin çağrı sınırı aşıldı: {kullanilan} / {sinir} model çağrısı":
        "This job's call cap was exceeded: {kullanilan} / {sinir} model calls",
    "Bu iş kendi kullanım sınırının ~%{yuzde}'ini kullandı (API karşılığı ~${harcanan} / ~${sinir}).":
        "This job has used ~{yuzde}% of its own usage cap (API equivalent ~${harcanan} / ~${sinir}).",
    "Bu iş kendi çağrı sınırının ~%{yuzde}'ini kullandı ({kullanilan} / {sinir} model çağrısı).":
        "This job has used ~{yuzde}% of its own call cap ({kullanilan} / {sinir} model calls).",
    "Şimdi toparla ve elindekiyle raporla (bildiğin report komutuyla): iş bittiyse --kind done, bitmediyse "
    "--kind stuck ile neyin yapıldığını ve neyin kaldığını yaz. Sınır aşılırsa ofis oturumu durdurur; o "
    "zaman rapor yazılamaz.":
        "Wrap up now and report with what you have (with the report command you know): --kind done if the work is "
        "done, otherwise --kind stuck with what was done and what is left. If the cap is exceeded, the office stops "
        "the session and no report can be written any more.",
    "{proje} işi durduruldu: {what}. {reason}. {stop} İş takıldı olarak işaretlendi. {sahip_e} sor: daha yüksek "
    "kullanım sınırıyla devam edilsin mi? Evet derse önce {raise_it}, sonra `office.py resume {stem}`.":
        "{proje} job stopped: {what}. {reason}. {stop} The job was marked stuck. Ask {sahip_e}: should it go on with a "
        "higher usage cap? If yes, first {raise_it}, then `office.py resume {stem}`.",
    "Oturum durduruldu.": "The session was stopped.",
    "Oturum durdurulamadı, tekrar denenecek (claude stop hata verdi; oturum boşta görünüyor).":
        "The session could not be stopped; it will be tried again (claude stop failed; the session looks idle).",
    "Oturum çalışmıyordu (claude agents listesinde yok); durdurulacak bir şey yoktu.":
        "The session was not running (not in claude agents); there was nothing to stop.",
    "{proje} işi: {stem} üçüncü kez kotaya takıldı; devam etsin mi? {what}: kota döndükten sonra iki kez "
    "kendiliğinden devam ettirildi, yine kotada durdu. {sahip_e} sor; yalnız onun sözüyle `office.py resume {stem}`.":
        "{proje} job: {stem} hit its quota a third time; should it go on? {what}: it was resumed twice on its own "
        "after the quota returned and stopped on the quota again. Ask {sahip_e}; only with their word "
        "`office.py resume {stem}`.",
    "{proje} işi: {stem} kota döndüğü için kaldığı yerden devam ediyor ({what}). {sahip_e} tek satırla söyle.":
        "{proje} job: {stem} is resuming where it left off because the quota returned ({what}). "
        "Tell {sahip_e} in one line.",
    "{proje} işi izin onayı bekliyor: {baslik} ({stem}). Oturum {dk} dakikadır bir izin sorusunda duruyor; arka "
    "planda onu onaylayacak kimse yok, iş kendiliğinden ilerlemez. Ofis onu durdurmaz: {sahip_e} sade bir dille "
    "söyle ve ne yapılacağını sor (oturuma kendisi bakabilir ya da iş iptal edilip yeniden açılabilir); iptal ancak "
    "onun kararıyla.":
        "{proje} job is waiting for a permission approval: {baslik} ({stem}). The session has been sitting on a "
        "permission prompt for {dk} minutes; nobody in the background will approve it and the job cannot move on by "
        "itself. The office does not stop it: tell {sahip_e} in plain words and ask what to do (they can look at the "
        "session themselves, or the job can be cancelled and reopened); cancelling is only their decision.",
    "{proje} işi ilerlemiyor: {baslik} ({stem}). Oturum {dk} dakika önce başladı ama henüz hiçbir araç kullanmadı "
    "ve bir şey yazmadı. Ofis onu durdurmaz: oturuma bak (`claude agents`), {sahip_e} sor; iptal ancak onun "
    "kararıyla.":
        "{proje} job is not making progress: {baslik} ({stem}). The session started {dk} minutes ago but has used "
        "no tool and written nothing yet. The office does not stop it: look at the session (`claude agents`) and "
        "ask {sahip_e}; cancelling is only their decision.",
    "işi dış kodlayıcı yaptı; klasördeki değişiklikleri onun. Yeni bir Claude oturumu o kodu tam yetkiyle "
    "çalıştırırdı, bu yüzden yükseltme kendiliğinden yapılmadı":
        "the external coder did this job and the changes in the folder are its own. A new Claude session would run "
        "that code with full rights, so it was not escalated automatically",
    "{proje} işi Claude ile sürüyor: {baslik} ({stem}). {unvan} başlayamadı ya da durdu ({neden}); iş beklemeden "
    "Claude oturumuna geçti. {sahip_e} tek satırla söyle.":
        "{proje} job goes on with Claude: {baslik} ({stem}). {unvan} could not start or stopped ({neden}); the job "
        "did not wait and went to a Claude session. Tell {sahip_e} in one line.",
    "{proje} işi abonelikle sürüyor: {baslik} ({stem}). API kredisi yetmedi ya da kullanılamadı ({neden}); iş "
    "beklemeden abonelikle çalışan oturuma geçti. {sahip_e} tek satırla söyle.":
        "{proje} job goes on on the subscription: {baslik} ({stem}). The API credit was not enough or could not be "
        "used ({neden}); the job did not wait and went to a subscription session. Tell {sahip_e} in one line.",
    "{proje} işi izin onayı istedi: {baslik} ({stem}). API kredisiyle çalışan oturum bir araç için izin istedi "
    "({arac}); başında kimse olmadığından ofis reddetti ve oturuma bunu soru olarak bildirmesini söyledi. Soru "
    "gelirse {sahip_e} sor; iptal ancak onun kararıyla.":
        "{proje} job asked for a permission: {baslik} ({stem}). The session running on the API credit asked to use a "
        "tool ({arac}); with nobody at it the office refused and told the session to report it as a question. If the "
        "question comes, ask {sahip_e}; cancelling is only their decision.",
    "{proje} işi takıldı: {baslik} ({stem}). {metin} {sahip_e} sor.":
        "{proje} job is stuck: {baslik} ({stem}). {metin} Ask {sahip_e}.",
    "{proje} işi takıldı: {what}. {nok} {sahip_e} bildir.":
        "{proje} job stuck: {what}. {nok} Tell {sahip_e} in a sentence.",

    # bin/kontrol.py — the Kontrol worker's CEO notices
    "{proje} işi takıldı: {what}. Kontrol çalıştırılmadı: {neden}. {sahip_e} bildir.":
        "{proje} job stuck: {what}. The Check was not run: {neden}. Tell {sahip_e} in a sentence.",
    "{proje} işi bitti: {what}. Kontrol yok. Özet:\n{rapor}":
        "{proje} job finished: {what}. No Check. Summary:\n{rapor}",
    "{proje} işi bitti: {what}. Kontrol geçti (deneme {n}; kanıt iş notunda). Özet:\n{rapor}":
        "{proje} job finished: {what}. The Check passed (attempt {n}; the evidence is on the job's note). "
        "Summary:\n{rapor}",
    "{proje} işi bir üst katmana taşındı: {what}. Kontrol {n}. denemede de geçmedi (çıkış kodu: {cikis}); iş {eski} "
    "yerine {yeni_katman} katmanında, temiz bir oturumda yeniden açıldı: {yeni}. Sırası gelince kendiliğinden "
    "başlar; {sahip_e} kısaca bildir. Çıktının sonu:\n{son}":
        "{proje} job moved up a tier: {what}. The Check did not pass on attempt {n} either (exit code: {cikis}); "
        "the job was reopened in the {yeni_katman} tier instead of {eski}, in a clean session: {yeni}. It starts by "
        "itself when its turn comes; tell {sahip_e} briefly. End of the output:\n{son}",
    "{proje} işi takıldı: {what}. Kontrol {n}. denemede de geçmedi (çıkış kodu: {cikis}); iş durduruldu{why}. "
    "{sahip_e} sor: nasıl devam edilsin? Çıktının sonu:\n{son}":
        "{proje} job stuck: {what}. The Check did not pass on attempt {n} either (exit code: {cikis}); the job was "
        "stopped{why}. Ask {sahip_e}: how should it go on? End of the output:\n{son}",
    "iş en üst katmanda ({katman}); yükseltilecek katman yok":
        "the job is on the top tier ({katman}); there is no tier to escalate to",
    "iş yükseltme sınırına ulaştı ({done}/{cap})": "the job reached the escalation cap ({done}/{cap})",
    "proje çözülemedi ({hata})": "the project could not be resolved ({hata})",
    "iş ayrı bir çalışma kopyasında çalıştı; değişiklikler orada duruyor: {dizin}. Ana klasörde açılacak yeni bir "
    "iş onları görmez, yükseltme yapılmadı":
        "the job ran in a separate working copy; its changes are there: {dizin}. A new job opened in the main "
        "folder would not see them; it was not escalated",
    "işin güvenilir brif kaydı bulunamadı; yükseltme yapılmadı":
        "the job's trusted brief record was not found; it was not escalated",
    "yükseltme kullanım sınırını aşar: merdiven şimdiye kadar API karşılığı ~${harcanan} kullandı, yeni iş ~${sinir} "
    "kullanım sınırıyla açılınca toplam asıl sınırın (~${sinir}) {katsayi} katını geçer; yükseltme yapılmadı":
        "the escalation would exceed the budget: the ladder has used API-equivalent ~${harcanan} so far; a new job "
        "with a ~${sinir} budget would take the total past {katsayi}× the original (~${sinir}); it was not escalated",
    "bir üst katmanda yeni iş açılamadı ({hata})": "a job could not be opened one tier up ({hata})",

    # bin/akis.py — the workflow engine's CEO notices
    "{proje} akışı durdu: {baslik} ({grup}), adım {adim} ({turu}). {neden}. Kalan adımlar kendiliğinden başlamaz. "
    "{sahip_e} sor: devam mı (`{devam}` — bu adım geçmiş sayılır), iptal mi "
    "(`{iptal}`)? Son inceleme:\n{son}":
        "{proje} workflow stopped: {baslik} ({grup}), step {adim} ({turu}). {neden}. The remaining steps do not "
        "start by themselves. Ask {sahip_e}: go on (`{devam}` — this step counts as passed) "
        "or cancel (`{iptal}`)? Last review:\n{son}",
    "{proje} akışı onay bekliyor: {baslik} ({grup}). Kararlar notu yazıldı: {kart}. Kartta kanıt var (plan özeti, "
    "Kontrol, değişiklik özeti, inceleme, kullanım). Hiçbir şey commit edilmedi. {sahip_e} sor; cevabını kelimesi "
    "kelimesine `{cevapla} {kart}` ile ilet (\"Onaylıyorum\" akışı kapatır; başka bir cevabı sen ele alırsın).":
        "{proje} workflow is waiting for approval: {baslik} ({grup}). The decision note was written: {kart}. The "
        "card carries the evidence (plan summary, Check, change summary, review, usage). Nothing was committed. "
        "Ask {sahip_e}; pass the answer word for word with `{cevapla} {kart}` (\"Onaylıyorum\" closes the "
        "workflow; any other answer is yours to handle).",

    # bin/mudur.py — the manager notices (step 4)
    "{proje} soruyor (karar: {karar}): {what}. Kararlar notu yazıldı{middle}; {sahip_e} sor, cevabı "
    "`{cevapla}` ile ilet. Soru:\n{quote_metin}":
        "{proje} is asking (decision: {karar}): {what}. The decision note was written{middle}; ask {sahip_e} and pass "
        "the answer with `{cevapla}`. Question:\n{quote_metin}",
    "{proje} sorusunu {unvan} cevapladı: {what}. Karar notu: [[{stem}]]. Cevap oturuma iletildi, iş sürüyor. "
    "{sahip_e} tek satırla kimin neyi cevapladığını söyle; isterse karttan kendi cevabını yazar, o geçerli "
    "olur.\nSoru:\n{soru}\nMüdürün cevabı:\n{cevap_metni}":
        "{proje}'s question was answered by {unvan}: {what}. Decision note: [[{stem}]]. The answer was delivered to "
        "the session and the job goes on. Tell {sahip_e} in one line who answered what; they can write their own "
        "answer from the card, and that one counts.\nQuestion:\n{soru}\nThe manager's answer:\n{cevap_metni}",
    "{unvan} baktı ve bu soruyu {sahip_e} bıraktı": "{unvan} looked at it and left this question to {sahip_e}",
    "{unvan} cevap veremedi ({neden}), soru {sahip_in}":
        "{unvan} could not answer ({neden}); the question goes to {sahip_in}",

    # bin/dispatcher.py — the dispatcher's CEO notices
    "{proje} işi bekliyor: {what}. Bağımlı olduğu {dep} işi {durum}; bu iş kendiliğinden başlamaz. {sahip_e} sor: "
    "bağımlılık kaldırılsın mı (`office.py depends {stem} --remove {dep}`), yoksa iş iptal mi edilsin "
    "(`office.py cancel {stem}`)?":
        "{proje} job is waiting: {what}. The job it depends on, {dep}: {durum}; this job does not start by itself. "
        "Ask {sahip_e}: drop the dependency (`office.py depends {stem} --remove {dep}`) or cancel the job "
        "(`office.py cancel {stem}`)?",
    # the dependency's state after "The job it depends on, <job>:" (bin/state.py shares "takıldı" and "başlatılamadı")
    "takıldı": "stuck",
    "iptal edildi": "cancelled",
    "başlatılamadı": "could not start",
    "bulunamadı": "not found",
    "Onay bekleyen {n} kart var (sınır {sinir}, office.json max_pending_approvals): dağıtıcı yeni kod işlerini ve yeni "
    "akışları başlatmıyor; okuma ve araştırma işleri sürüyor. {sahip_e} tek satırla söyle: kartlara cevap verince "
    "kod işleri kendiliğinden başlar.":
        "{n} approval cards are waiting (limit {sinir}, office.json max_pending_approvals): the dispatcher is not "
        "starting new code jobs or new workflows; reading and research jobs go on. Tell {sahip_e} in one line: once "
        "the cards are answered, code jobs start by themselves.",
    "{unvan} kotada; yeni işler {yedek} ile başlıyor, {saat} dönüyor. {sahip_e} tek satırla söyle. Çalışan işler "
    "başka modele geçmez; kotaya takılan bir iş kota bitince kendiliğinden sürmez (sayfada sessiz görünür).":
        "{unvan} is on quota; new jobs start with {yedek}, returning {saat}. Tell {sahip_e} in one line. Running jobs "
        "do not move to another model; a job stopped on its quota does not resume by itself when the quota ends "
        "(it shows as silent on the page).",
    "{proje} işinin başlatılması doğrulanamadı: {what}. claude zamanında yanıt vermedi; oturum çalışıyor olabilir "
    "(`claude agents`). İşi yeniden başlatma; {sahip_e} bildir.":
        "{proje} job's start could not be confirmed: {what}. claude did not answer in time; the session may be "
        "running (`claude agents`). Do not start the job again; tell {sahip_e}.",
    "{proje} işi sırada bekliyor: {what}. Claude bu projenin klasörüne henüz güvenmiyor ({neden}); iş başarısız "
    "sayılmadı. {sahip_e} bir `sor` kartıyla söyle: o klasörde bir kez `claude` çalıştırıp güven sorusuna evet "
    "desin; iş ondan sonra kendiliğinden başlar.":
        "{proje} job is waiting in the queue: {what}. Claude does not trust this project's folder yet ({neden}); "
        "the job was not counted as failed. Tell {sahip_e} with an `ask` card: run `claude` once in that folder and "
        "answer the trust prompt yes; the job then starts by itself.",
    "{proje} işi başlatılamadı: {what}. Dağıtıcı işi kendiliğinden başlatmayı denedi; neden: {neden}. "
    "{sahip_e} bildir.":
        "{proje} job could not start: {what}. The dispatcher tried to start it by itself; why: {neden}. "
        "Tell {sahip_e}.",

    # bin/ayarlar.py (the Ayarlar tab's errors)
    "'{ad}' adı ayrılmış; başka bir ad seçin.": "The name '{ad}' is reserved; pick another one.",
    "'{ad}' adında bir proje yok.": "There is no project called '{ad}'.",
    "'{ad}' adında bir proje zaten var.": "A project called '{ad}' already exists.",
    "'{ad}' projesinin açık bir akışı var ({grup}); önce kapanmalı.":
        "Project '{ad}' has an open workflow ({grup}); it has to close first.",
    "'{ad}' projesinin zamanlanmış işi var ({ad_zaman}); önce zamanlanmış iş kaldırılmalı (duraklatılmış olsa da).":
        "Project '{ad}' has a scheduled job ({ad_zaman}); remove the schedule first (even a paused one).",
    "'{ad}' projesinin {n} açık işi var (sırada ya da çalışıyor); önce bitmeli ya da iptal edilmeli.":
        ("Project '{ad}' has {n} open job (queued or running); it has to finish or be cancelled first.",
         "Project '{ad}' has {n} open jobs (queued or running); they have to finish or be cancelled first."),
    "'{ad}' yerleşik bir proje; silinemez (klasörü değiştirilebilir).":
        "'{ad}' is a built-in project; it cannot be removed (its folder can change).",
    "Açıklama en çok {sinir} karakter olabilir.": "The description can be at most {sinir} characters.",
    "Açıklama tek satır olmalı.": "The description must be a single line.",
    "Açıklama zorunlu.": "A description is required.",
    "Bilinmeyen alan: {alanlar}": "Unknown field: {alanlar}",
    "Bilinmeyen alan: {alanlar} (model katmanları Ayarlar'dan değiştirilmez)":
        "Unknown field: {alanlar} (model tiers are not changed from Settings)",
    "Bu klasör bilgisayarın kişisel ayar klasörlerinden biri (Library ya da ev klasöründeki gizli klasörler, ör. .ssh, "
    ".claude); proje olarak eklenemez.":
        "This folder is one of the computer's personal settings folders (Library or a hidden folder in your home "
        "folder, e.g. .ssh, .claude); it cannot be a project.",
    "Bu klasör ofisin dışında tutulan bir yolda; proje olarak eklenemez.":
        "This folder is on a path kept outside the office; it cannot be a project.",
    "Bu klasör zaten '{ad}' projesinin klasörü.": "This folder already belongs to project '{ad}'.",
    "Domainler en çok {sayi} host adından oluşan bir liste olmalı.": "Domains must be a list of at most {sayi} host names.",
    "Domainler yalnız host adı olmalı (ornek.com gibi; https:// ya da yol yok): {liste}":
        "Domains must be host names only (like example.com; no https:// and no path): {liste}",
    "E-posta domaini yalnız host adı olmalı (ornek.com gibi).": "The mail domain must be a host name only (like example.com).",
    "Hassas yollar": "Sensitive paths",
    "Klasör bulunamadı: {yol}": "Folder not found: {yol}",
    "Klasör yolu boş olamaz.": "The folder path cannot be empty.",
    "Klasör yolu geçersiz.": "The folder path is not valid.",
    "Klasör yolu tam yol olmalı (/ ya da ~ ile başlamalı).": "The folder path must be a full path (starting with / or ~).",
    "Klasör yolu ve açıklama boş bırakılamaz.": "The folder path and the description cannot be empty.",
    "Klasör şu an değiştirilemez: {neden}": "The folder cannot change right now: {neden}",
    "Ofis adı boş olamaz.": "The office name cannot be empty.",
    "Ofis adı en çok {sinir} karakter olabilir.": "The office name can be at most {sinir} characters.",
    "Ofis adı tek satırlık düz metin olmalı.": "The office name must be one line of plain text.",
    "Ofis adı ya da senin adın gönderilmeli.": "Send the office name or your name.",
    "Varsayılan ödeme yolu abonelik ya da api olmalı.": "The default payer must be abonelik or api.",
    "API kredisi kapalı; yeni işler API kredisiyle çalışamaz.": "The API credit is off; new jobs cannot run on it.",
    "API kredisi açık ya da kapalı olmalı.": "The API credit must be on or off.",
    "Kalan bakiye 0 ile {en_cok} dolar arasında bir sayı olmalı.":
        "The remaining balance must be a number between 0 and {en_cok} dollars.",
    "Bitiş tarihi YYYY-AA-GG biçiminde olmalı (boş = bitiş yok).":
        "The end date must be YYYY-MM-DD (empty = no end date).",
    "Proje adı küçük harf, rakam ve tireden oluşmalı, harf ya da rakamla başlamalı (en çok 40).":
        "The project name must use lower-case letters, digits and dashes, and start with a letter or digit (at most 40).",
    "Proje alanları bir nesne olmalı.": "The project fields must be an object.",
    "Proje klasörü Obsidian kasası olamaz, onun içinde ya da üstünde olamaz.":
        "The project folder cannot be the Obsidian vault, inside it or above it.",
    "Proje klasörü Ofis'in kendi klasörü olamaz, onun içinde ya da üstünde olamaz.":
        "The project folder cannot be the Office's own folder, inside it or above it.",
    "Proje kuralları en çok {sinir} karakterlik düz metin olabilir.": "Project rules can be at most {sinir} characters of plain text.",
    "Proje kuralları metin olmalı.": "Project rules must be text.",
    "Sistem bölümü bir nesne olmalı (domainler, eposta_domaini, cloudflare).":
        "The system section must be an object (domainler, eposta_domaini, cloudflare).",
    "Sistem bölümünde bilinmeyen alan: {alanlar}": "Unknown field in the system section: {alanlar}",
    "Sorumlu bölümü bir nesne olmalı (dur_sor, asla, teslim).": "The lead section must be an object (dur_sor, asla, teslim).",
    "Sorumlu bölümünde bilinmeyen alan: {alanlar}": "Unknown field in the lead section: {alanlar}",
    "Sorumlu · {ad}": "Lead · {ad}",
    "cloudflare true ya da false olmalı.": "cloudflare must be true or false.",
    "islem şunlardan biri olmalı: {liste}": "islem must be one of: {liste}",
    "ofis.json bir JSON nesnesi değil; ayarlar yazılmadı": "ofis.json is not a JSON object; settings were not written",
    "Ayarlarda bir koruma iki ayrı yazımla duruyor ve birleştirilemiyor; ayarlar yazılmadı":
        "A protection is in the settings in two spellings that cannot be merged; settings were not written",
    "ofis.json'da projects bölümü yok; ayarlar yazılmadı.": "ofis.json has no projects section; settings were not written.",
    "proje bir nesne olmalı (ad, path, description, …).": "proje must be an object (ad, path, description, …).",
    "{ad} bir liste olmalı.": "{ad} must be a list.",
    "{ad} en çok {sayi} satır olabilir.": "{ad} can have at most {sayi} lines.",
    "{ad} yalnız metin satırlarından oluşmalı.": "{ad} must contain text lines only.",
    "{ad}: her satır en çok {sinir} karakterlik tek bir satır olmalı.": "{ad}: each line must be one line of at most {sinir} characters.",

    # bin/sahip.py (the owner's name)
    "Adın boş olamaz.": "Your name cannot be empty.",
    "Adın en çok {sinir} karakter olabilir.": "Your name can be at most {sinir} characters.",
    "Adın harfle başlamalı; yalnız harf, rakam, boşluk, nokta, kesme işareti ve tire içerebilir (köşeli parantez, · ya "
    "da satır sonu olamaz).":
        "Your name must start with a letter and may contain only letters, digits, spaces, dots, apostrophes and "
        "dashes (no brackets, · or line breaks).",
    "Bu ad ofisin kendi konuşmacılarına ayrılmış (Ofis, CEO, Müdür); başka bir ad yaz.":
        "This name is reserved for the office's own speakers (Ofis, CEO, Müdür); pick another one.",

    # bin/server.py
    "Ayar dosyası bilinmiyor; ayarlar bu sunucudan değiştirilemez.":
        "The settings file is unknown; settings cannot be changed from this server.",
    "ayarlar yazılamadı: {tur}": "settings could not be written: {tur}",
    "geçersiz istek": "invalid request",

    # bin/npc_sohbet.py (NPC chat)
    "NPC sohbeti ayarı bir nesne olmalı (acik, saatlik_sinir).": "The NPC chat setting must be an object (acik, saatlik_sinir).",
    "NPC sohbeti · açık/kapalı seçimi true ya da false olmalı.": "NPC chat · on/off must be true or false.",
    "NPC sohbeti · bilinmeyen alan: {alanlar}": "NPC chat · unknown field: {alanlar}",
    "NPC sohbeti · saatlik sınır 1 ile {sinir} arasında bir tam sayı olmalı.":
        "NPC chat · the hourly limit must be a whole number from 1 to {sinir}.",
    "NPC sohbeti kapalı; Ayarlar'daki Genel bölümünden açılabilir.":
        "NPC chat is off; you can turn it on under Settings › General.",
    "Bu karakterle sohbet edilemez.": "You can't chat with this character.",
    "Biraz bekle: şu an başka bir soruyu cevaplıyorum.": "One moment: I'm answering another question right now.",
    "Soru boş olamaz.": "The question cannot be empty.",
    "Soru en çok {sinir} karakter olabilir.": "The question can be at most {sinir} characters.",
    "Saatte en çok {saatlik} soru sorulabilir; yaklaşık {dakika} dakika sonra yeniden dene.":
        "At most {saatlik} questions an hour; try again in about {dakika} minutes.",
    "Şu an cevap veremiyorum ({neden}); biraz sonra yeniden dene.": "I can't answer right now ({neden}); try again a bit later.",
    "boş cevap": "empty answer",
    "claude cevap vermedi, çıkış {kod}": "claude did not answer, exit {kod}",
    "claude çalıştırılamadı": "claude could not be run",
    "istem geçersiz": "invalid prompt",
    "zaman aşımı": "timed out",
    "Sekreter": "Secretary",
    "Muhasebeci": "Accountant",
    "İdari işler sorumlusu": "Office manager",
    "İK sorumlusu": "HR lead",
    "Ofis psikoloğu": "Office psychologist",
    "Ofis doktoru": "Office doctor",
    "IT sorumlusu": "IT lead",
    "Ar-Ge uzmanı": "R&D specialist",
    "Güvenlik görevlisi": "Security guard",
    "Yazılım Müdürü": "Software Manager",
    "QA Müdürü": "QA Manager",
    "Analist Müdürü": "Analyst Manager",
    "IT Müdürü": "IT Manager",
    "{proje} proje sorumlusu": "{proje} project lead",

    # bin/state.py (the progress line's reason words)
    "iptal": "cancelled",
    "kullanım sınırı doldu": "usage limit reached",
    "çağrı sınırı": "call limit",
    "üst katmana taşındı": "moved up a tier",

    # bin/limitler.py (the usage pill on the page) and bin/kullanim.py (its popup)
    "Haftalık": "Weekly",
    "5 saatlik": "5-hour",
    "5 saat": "5 h",
    "{etiket} %{yuzde}": "{etiket} {yuzde}%",
    "{etiket} sıfırlandı": "{etiket} reset",
    "{etiket} sınır %{yuzde}": "{etiket} limit {yuzde}%",
    "{etiket} sınır sıfırlandı (yeni değer henüz ölçülmedi)": "{etiket} limit reset (no new reading yet)",
    "{head} · {zaman}": "{head} · {zaman}",
    "{head} · {zaman} sıfırlanır": "{head} · resets {zaman}",
    "{zaman} ölçüldü": "measured {zaman}",
    "{zaman} yenilenir": "resets {zaman}",
    "ölçüm zamanı bilinmiyor": "reading time unknown",
    "sıfırlandı (yeni değer henüz ölçülmedi)": "reset (no new reading yet)",
    "1 dakikadan az kaldı": "less than a minute left",
    "{dk} dk sonra": "in {dk} min",
    "{sa} sa sonra": "in {sa} h",
    "{sa} sa {dk} dk sonra": "in {sa} h {dk} min",
    "{gun} gün sonra": ("in {gun} day", "in {gun} days"),
    "{gun} gün {sa} sa sonra": "in {gun} d {sa} h",
    "Bu pencere: {beri}": "This window: {beri}",
    "Son 5 saat": "Last 5 hours",
    "Son 7 gün": "Last 7 days",
    "Son ölçüm eski: değerler bir Claude oturumu açılınca yenilenir.":
        "The last reading is old: the values refresh when a Claude session is opened.",
    "Plan yüzdesi tokenlarla birebir orantılı değildir (önbellekten okunan tokenlar daha hafif sayılır); bu liste "
    "kimin en çok kullandığını gösterir, kesin payını değil.":
        "The plan percentage is not exactly proportional to tokens (tokens read from cache count less); this list "
        "shows who used the most, not their exact share.",
    "Müdür ve hakem çağrıları": "Manager and referee calls",
    "Geliştirici oturumu": "Developer session",
    "Ofis dışı diğer oturumlar": "Other sessions outside the office",
    "Ofis işi": "Office job",
    "{proje} işi": "{proje} job",
    "Daha küçük {n} kullanım": ("{n} smaller use", "{n} smaller uses"),
    "Toplam": "Total",
    "{token} · API karşılığı bilinmiyor": "{token} · API equivalent unknown",
    "çıktı {token}": "output {token}",

    # bin/sistem.py (the Sunucu odası: /api/sistem)
    "Tarayıcılar": "Browsers",
    "Claude oturumları": "Claude sessions",
    "Ofis sunucusu": "Office server",
    "Diğer": "Other",
    "şarj oluyor": "charging",
    "pilde": "on battery",
    "dolu": "full",
    "adaptörde": "on power adapter",
    "adaptör": "power adapter",
    "pil": "battery",
    "bilinmiyor": "unknown",
    "hiç konteyner çalışmıyor": "no container is running",
    "{n} konteyner boşta": ("{n} container is idle", "{n} containers are idle"),
    "Docker {gb} bellek tutuyor ama {what}. Kullanmıyorsan Docker Desktop'ı kapatmak belleği rahatlatır (karar {sahip}).":
        "Docker holds {gb} of memory but {what}. If you're not using it, quitting Docker Desktop frees memory "
        "({sahip} call).",
    "{n} Claude oturumu boşta duruyor ({gb} bellek). İşi biten oturumları kapatmayı düşünebilirsin (karar {sahip}).":
        ("{n} Claude session is idle ({gb} of memory). You could close sessions whose work is done ({sahip} call).",
         "{n} Claude sessions are idle ({gb} of memory). You could close sessions whose work is done ({sahip} call)."),
    "Disk %{yuzde} dolu ({gb} boş). Gereksiz büyük dosyaları temizlemeyi düşünebilirsin (karar {sahip}).":
        "The disk is {yuzde}% full ({gb} free). You could clean up large files you don't need ({sahip} call).",
    "Bellek sıkışık (macOS bellek baskısı {baski}). En çok bellek tutan grubu kapatmak bilgisayarı rahatlatır "
    "(karar {sahip}).":
        "Memory is tight (macOS memory pressure {baski}). Closing the group that holds the most memory helps "
        "({sahip} call).",
    "kritik": "critical",
    "yüksek": "high",
    "{ad} bir süredir %{cpu} işlemci kullanıyor. Gerekmiyorsa kapatmayı düşünebilirsin (karar {sahip}).":
        "{ad} has been using {cpu}% CPU for a while. If you don't need it, you could close it ({sahip} call).",
    "Tarayıcılar %{cpu} işlemci kullanıyor ve ofis sayfası açık. Sayfayı ?hafif=1 ile açmak bilgisayarı serinletir.":
        "Browsers are using {cpu}% CPU and the office page is open. Opening the page with ?hafif=1 keeps the "
        "computer cooler.",
    "adres çözülemedi": "address not resolved",
    "sertifika doğrulanamadı": "certificate not verified",
    "bağlanılamadı": "could not connect",
    "açılmıyor": "not opening",
    "sertifikası bitiyor": "certificate expiring",
    "DNS değişti": "DNS changed",
    "Domain listesi henüz yok — Ar-Ge ilk çalışmasında soracak": "No domain list yet — R&D will ask on its first run",
    # bin/danisman.py: why a job gets the advisor (the job card's "Danışman: … — <reason>", via bin/state.py)
    "zor iş: geliştirme akışının kod adımı": "hard job: the code step of a development workflow",
    "zor iş: bir üst katmana taşınan iş": "hard job: moved up a tier",
    "zor iş: kod incelemesi değişikliği yüksek riskli buldu": "hard job: the code review rated the change high risk",
    "zor iş: kod incelemesi düzeltme istedi": "hard job: the code review asked for fixes",
    "zor iş: Kontrol geçmedi, yeniden çalışıyor": "hard job: the check failed, working on it again",
    "danışman denemesi (B kolu)": "advisor trial (arm B)",
    "kalıcı eşleme": "permanent mapping",

    # bin/studyo.py and the studio parts of bin/ayarlar.py — the Video Studio (real money, never Claude usage)
    "Bu bir deneme (sahte): hiçbir şey harcanmadı.":
        "This is a dry run (sahte): nothing was spent.",
    "Bu bir deneme (sahte): hiçbir şey harcanmaz.":
        "This is a dry run (sahte): nothing is spent.",
    "En az bir içerik türü gerekli.":
        "At least one content type is required.",
    "En çok {sayi} içerik türü olabilir.":
        "At most {sayi} content types.",
    "Görsel stil":
        "Image style",
    "Her içerik türü {ad, aciklama, bicim} olmalı.":
        "Each content type must be {ad, aciklama, bicim}.",
    "Ses kimliği yalnız harf, rakam, - ve _ olabilir (en çok 64).":
        "The voice id may only hold letters, digits, - and _ (at most 64).",
    "Stüdyo profili bir nesne olmalı (youtube_kanali, icerik_turleri, stil, ses, dil).":
        "The studio profile must be an object (youtube_kanali, icerik_turleri, stil, ses, dil).",
    "Stüdyo profilinde bilinmeyen alan: {alanlar}":
        "Unknown field in the studio profile: {alanlar}",
    "Video dili bir dil kodu olmalı (tr, en, en-US gibi).":
        "The video language must be a language code (like tr, en, en-US).",
    "YouTube kanalı boşluksuz tek bir bağlantı ya da @ad olmalı (en çok {sinir} karakter).":
        "The YouTube channel must be one link or @handle without spaces (at most {sinir} characters).",
    "senaryo":
        "script",
    "studyo bir nesne olmalı.":
        "studyo must be an object.",
    "studyo bölümünde bilinmeyen alan: {alanlar}":
        "Unknown field in the studyo section: {alanlar}",
    "studyo.video_usd aylık sınırdan büyük olamaz.":
        "studyo.video_usd cannot be larger than the monthly cap.",
    "studyo.{ad} / ya da ~ ile başlayan bir yol olmalı.":
        "studyo.{ad} must be a path starting with / or ~.",
    "studyo.{ad} true ya da false olmalı.":
        "studyo.{ad} must be true or false.",
    "studyo.{ad} {alt} ile {ust} arasında bir sayı olmalı.":
        "studyo.{ad} must be a number between {alt} and {ust}.",
    "{ad} en çok {sinir} karakterlik tek bir satır olmalı.":
        "{ad} must be one line of at most {sinir} characters.",
    "{ad} metin olmalı.":
        "{ad} must be text.",
    "profil gönderilmeli (silmek için profil: null).":
        "profil must be sent (profil: null to delete).",
    "{ad} zorunlu.":
        "{ad} is required.",
    "{proje} için video senaryosu hazır ({tur}, {bicim}). Tahmini gerçek para harcaması ~{tahmin} (video sınırı {video}; bu ay {ay} / {aylik}). Karar kartı: [[{kart}]].":
        "The video script for {proje} is ready ({tur}, {bicim}). Estimated real-money spend ~{tahmin} (per-video cap {video}; this month {ay} / {aylik}). Decision card: [[{kart}]].",
    "{proje} video isteği sınır yüzünden reddedildi; üretim yapılmadı. Not: [[{not_}]].":
        "The {proje} video request was refused by the cap; nothing was produced. Note: [[{not_}]].",
    "{proje} videosu hazır ({bicim}, {sure} sn). Gerçek para harcaması {usd} (bu ay {ay} / {aylik}). Not: [[{not_}]].":
        "The {proje} video is ready ({bicim}, {sure} s). Real-money spend {usd} (this month {ay} / {aylik}). Note: [[{not_}]].",
    "{proje} videosu üretilemedi ({asama}). Harcanan gerçek para {usd}. Not: [[{not_}]].":
        "The {proje} video could not be made ({asama}). Real money spent {usd}. Note: [[{not_}]].",
    "{sahip_e} bildir ve nasıl devam edileceğini sor; yeniden denemek yeni bir istek ister. Neden:":
        "Tell {sahip_e} and ask how to go on; trying again needs a new request. Reason:",
    "{sahip_e} bildir; sınırı değiştirmek {sahip_in} kararı (ofis.json studyo), sen değiştirmezsin. Neden:":
        "Tell {sahip_e}; changing the cap is {sahip_in} decision (ofis.json studyo), never yours. Reason:",
    "{sahip_e} iki cümleyle söyle; video ofis sayfasının Stüdyo panelinde izlenir. YouTube'a yükleme yok (v2). Başlık:":
        "Tell {sahip_e} in two sentences; the video plays in the page's Studio panel. No YouTube upload (v2). Title:",
    "{sahip_e} kartın beklediğini tek satırla söyle. Üretim yalnızca {sahip_in} kartta onayıyla başlar; onu sen veremezsin. Başlık:":
        "Tell {sahip_e} in one line that the card waits. Production starts only with {sahip_in} approval on the card; you can never give it. Title:",
    "üretim":
        "production",
    "İçerik türü adı küçük harf, rakam ve tireden oluşmalı (en çok 40): {ad}":
        "A content type name must be lower-case letters, digits and dashes (at most 40): {ad}",
    "İçerik türü açıklaması ({ad})":
        "Content type description ({ad})",
    "İçerik türü iki kez yazılmış: {ad}":
        "Content type listed twice: {ad}",
    "İçerik türünün biçimi shorts ya da uzun olmalı: {ad}":
        "A content type's format must be shorts or uzun: {ad}",

    # bin/paralel.py — a parallel job's parts in worktrees (the split card, the merge card)
    "{proje} paralel iş bölmesi hazır: {baslik}. {n} parça, {h} hat (aynı anda en çok {sinir} parça). {sahip_e} "
    "kartın beklediğini tek satırla söyle; cevabı sen verme. Parçalar ancak {sahip_in} kartta onayıyla başlar. Karar "
    "kartı: [[{kart}]]":
        "{proje} parallel split is ready: {baslik}. {n} parts, {h} lines (at most {sinir} parts at once). Tell "
        "{sahip_e} in one line that the card waits; do not answer it yourself. The parts start only on {sahip_in} "
        "yes on the card. Decision card: [[{kart}]]",
    "{proje} paralel işi durdu: {baslik}. Her parça bitmedi ({parcalar}); birleştirme yapılmadı. {sahip_e} sor: "
    "takılan parça devam mı etsin (`{devam} <iş>`), yalnız biten parçalar mı birleştirilsin (`{birlestir}`), yoksa iş kapansın mı (`{iptal}`)?":
        "{proje} parallel job stopped: {baslik}. Not every part finished ({parcalar}); nothing was merged. Ask "
        "{sahip_e}: should the stuck part go on (`{devam} <iş>`), should only the finished parts be merged "
        "(`{birlestir}`), or should the job close (`{iptal}`)?",
    "{proje} paralel işinin çalışma kopyaları kaldırıldı: {n} klasör{hata}. Dallar duruyor. {sahip_e} tek satırla "
    "söyle.":
        "{proje} parallel job's worktrees were removed: {n} folders{hata}. The branches stay. Tell {sahip_e} in one "
        "line.",
    "{proje} paralel işinin bölmesi okunamadı: {baslik}. Hatalar: {hatalar}. {sahip_e} sor: yeni bir istekle mi "
    "yeniden denensin, yoksa kapatılsın mı (`{iptal}`)? Bölme işi: [[{is_}]]":
        "{proje} parallel split could not be read: {baslik}. Errors: {hatalar}. Ask {sahip_e}: try again with a new "
        "request, or close it (`{iptal}`)? Split job: [[{is_}]]",
    "{proje} paralel işinin birleştirmesi yapılamadı: {baslik}. Neden: {neden}. Çalışma kopyaları duruyor. "
    "{sahip_e} bildir; kapatmak için `{iptal}`.":
        "{proje} parallel merge failed: {baslik}. Reason: {neden}. The worktrees stay. Tell {sahip_e}; to close it, "
        "`{iptal}`.",
    "çakışma var ({n} hat)": "conflicts ({n} lines)",
    "{proje} paralel işi birleştirildi, onay bekliyor: {baslik} — {sonuc}. {sahip_e} kartın beklediğini tek "
    "satırla söyle; cevabı sen verme. Ofis projenin dalına hiçbir şey işlemedi, push yok. Karar kartı: [[{kart}]]":
        "{proje} parallel job merged, waiting for approval: {baslik} — {sonuc}. Tell {sahip_e} in one line that the "
        "card waits; do not answer it yourself. The office committed nothing to the project's branch, no push. "
        "Decision card: [[{kart}]]",
    "{proje} paralel işi durdu: {baslik}. Projenin son commit'i okunamadı; parçalar başlatılmadı. {sahip_e} bildir.":
        "{proje} parallel job stopped: {baslik}. The project's last commit could not be read; no part was started. "
        "Tell {sahip_e}.",
    "birleşik Kontrol geçti": "the combined Check passed",
    "birleşik Kontrol geçmedi": "the combined Check failed",
    "birleşik Kontrol çalıştırılmadı": "the combined Check did not run",
    "{proje} paralel işi durdu: {baslik}. {kod} parçası eklenemedi: {neden}. {sahip_e} bildir; kapatmak için "
    "`{iptal}`.":
        "{proje} parallel job stopped: {baslik}. Part {kod} could not be added: {neden}. Tell {sahip_e}; to close "
        "it, `{iptal}`.",
}
