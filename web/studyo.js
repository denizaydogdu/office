// The Video Studio (Stüdyo odası; bin/studyo.py, owner decisions 2026-11-25): the pure helpers of the page's Stüdyo
// panel, the studio card's money line and the Ayarlar tab's studio profiles. No DOM here (app.js draws; node tests
// these in test/test_studyo.py). The money of the studio is REAL (OpenAI / ElevenLabs), shown apart from Claude usage.
import { t as T, N_ } from './i18n.js';
import { KIND, canon } from './names.js'; // the card kind in any spelling (web/names.js)

// a request's state (bin/names.py STUDIO_STATUS): the server writes the English form; a record written before stage 2
// still holds the old Turkish one (DURUM_ESKI). web/names.js has no studio-state area yet: TODO(names).
export const STUDYO_DURUMLARI = {
  script: N_('senaryo yazılıyor'), 'awaiting-approval': N_('onayını bekliyor'), producing: N_('üretiliyor'),
  ready: N_('hazır'), failed: N_('üretilemedi'), refused: N_('reddedildi'),
};
const DURUM_ESKI = {
  senaryo: 'script', 'onay-bekliyor': 'awaiting-approval', uretiliyor: 'producing', hazir: 'ready', basarisiz: 'failed',
  reddedildi: 'refused',
};
export const studyoDurumu = (v) => (Object.prototype.hasOwnProperty.call(DURUM_ESKI, v) ? DURUM_ESKI[v] : v);
const TONLAR = { script: 'info', 'awaiting-approval': 'warn', producing: 'info', ready: 'ok', failed: 'bad', refused: 'muted' };
const ID = /^\d{8}-\d{6}-[0-9a-f]{6}$/; // bin/studyo.py ID
const TUR_AD = /^[a-z0-9][a-z0-9-]{0,39}$/; // bin/ayarlar.py STUDYO_TUR_AD
const DIL = /^[a-z]{2,3}(-[A-Za-z]{2,4})?$/; // bin/ayarlar.py STUDYO_DIL
const SES = /^[A-Za-z0-9_-]{1,64}$/; // bin/ayarlar.py STUDYO_SES
const KANAL = /^[^\s<>"'`|\\{}[\]]{1,200}$/; // bin/ayarlar.py STUDYO_KANAL
// the format (bin/names.py FORMAT): the write forms; the old 'uzun' is still accepted and saved as 'long'
export const BICIMLER = ['shorts', 'long'];
const BICIM_ESKI = { uzun: 'long' };

const sayi = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null);

// "$1.51" (two decimals, like the server's notes); "—" for an unknown amount
export function para(v) {
  const n = sayi(v);
  return n === null ? '—' : `$${n.toFixed(2)}`;
}

// the preview URL of a finished video (only a valid id), else null
export function videoAdresi(id) {
  return typeof id === 'string' && ID.test(id) ? `/api/studyo/video?id=${encodeURIComponent(id)}` : null;
}

// GET /api/studyo -> {acik, sahte, ust, oran, istekler: [{id, baslik, alt, durum, ton, para, sahte, video, neden, not,
// kart}]} — strings only, newest first (the server's order).
export function studyoOzeti(data) {
  const d = data && typeof data === 'object' ? data : {};
  const ay = sayi(d.ay_harcanan_usd) ?? 0;
  const aylik = sayi(d.aylik_usd);
  const ust = d.defter_hatasi === true
    ? T('Harcama defteri okunamadı: sınır dolmuş sayılır, yeni üretim yapılmaz.')
    : T('Bu ay gerçek para (OpenAI/ElevenLabs): {ay} / {aylik} · video başına sınır {video}',
      { ay: para(ay), aylik: para(aylik), video: para(sayi(d.video_usd)) });
  const liste = Array.isArray(d.istekler) ? d.istekler.filter((x) => x && typeof x === 'object' && typeof x.studyo === 'string') : [];
  return {
    acik: d.acik === true, sahte: d.sahte === true, ust,
    oran: aylik ? Math.max(0, Math.min(100, (100 * ay) / aylik)) : 0,
    istekler: liste.map((x) => {
      const kod = studyoDurumu(x.durum);
      const durum = STUDYO_DURUMLARI[kod] ? T(STUDYO_DURUMLARI[kod]) : String(x.durum || '');
      const parca = [x.proje, x.tur, x.bicim, String(x.zaman || '').replace('T', ' ').slice(0, 16)].filter(Boolean);
      const paraParca = [];
      if (sayi(x.tahmin_usd) !== null) paraParca.push(T('tahmin ~{usd}', { usd: para(x.tahmin_usd) }));
      paraParca.push(x.sahte ? T('deneme: para harcanmaz') : T('harcanan {usd}', { usd: para(sayi(x.harcanan_usd)) }));
      if (sayi(x.sure_s) !== null && x.video) paraParca.push(T('{sn} sn', { sn: x.sure_s }));
      return {
        id: x.studyo, baslik: String(x.baslik || x.konu || x.studyo), alt: parca.join(' · '), durum, ton: TONLAR[kod] || 'muted',
        para: paraParca.join(' · '), sahte: x.sahte === true, video: x.video === true ? videoAdresi(x.studyo) : null,
        neden: typeof x.neden === 'string' ? x.neden : '', not: typeof x.not === 'string' ? x.not : '',
        kart: typeof x.kart === 'string' && kod === 'awaiting-approval' ? x.kart : '',
      };
    }),
  };
}

// The studio card's money line (state.decisions[].studyo, bin/state.py): '' for any other card.
export function studyoKartSatiri(d) {
  const s = d && canon('kind', d.kind) === KIND.STUDIO_SCRIPT && d.studyo && typeof d.studyo === 'object' ? d.studyo : null;
  if (!s) return '';
  const ay = sayi(s.ay_harcanan_usd) ?? 0;
  const tahmin = sayi(s.tahmin_usd);
  if (s.sahte === true) return T('Deneme (sahte): para harcanmaz · tahmin ~{tahmin}', { tahmin: para(tahmin) });
  return T('Gerçek para: tahmini ~{tahmin} · bu ay {ay} / {aylik} (bu video ile ~{sonra})', {
    tahmin: para(tahmin), ay: para(ay), aylik: para(sayi(s.aylik_sinir_usd)),
    sonra: para(ay + (tahmin ?? 0)),
  });
}

// --- the studio profiles (the Ayarlar tab; bin/ayarlar.py studyo_profili_dogrula is the authority) ---

// a stored profile -> the form's strings; the content types as one line each: "ad | bicim | açıklama"
export function profilFormDegerleri(profil) {
  const p = profil && typeof profil === 'object' ? profil : {};
  const s = (v) => (typeof v === 'string' ? v : '');
  const turler = Array.isArray(p.icerik_turleri) ? p.icerik_turleri : [];
  return {
    youtube_kanali: s(p.youtube_kanali), dil: s(p.dil) || 'tr', ses: s(p.ses), stil: s(p.stil),
    turler: turler.filter((x) => x && typeof x === 'object').map((x) => `${s(x.ad)} | ${s(x.bicim)} | ${s(x.aciklama)}`).join('\n'),
  };
}

// the form's strings -> {govde} for POST /api/ayarlar, or {hata, alan} (the first problem; the server checks again)
export function profilGovdesi(proje, degerler) {
  const v = degerler && typeof degerler === 'object' ? degerler : {};
  const s = (x) => (typeof x === 'string' ? x.trim() : '');
  const kanal = s(v.youtube_kanali);
  if (kanal && !KANAL.test(kanal)) return { hata: T('YouTube kanalı boşluksuz tek bir bağlantı ya da @ad olmalı.'), alan: 'youtube_kanali' };
  const dil = s(v.dil);
  if (!DIL.test(dil)) return { hata: T('Video dili bir dil kodu olmalı (tr, en, en-US gibi).'), alan: 'dil' };
  const ses = s(v.ses);
  if (ses && !SES.test(ses)) return { hata: T('Ses kimliği yalnız harf, rakam, - ve _ olabilir.'), alan: 'ses' };
  const stil = s(v.stil);
  if (stil.length > 300 || /[\r\n]/.test(stil)) return { hata: T('Görsel stil en çok 300 karakterlik tek bir satır olmalı.'), alan: 'stil' };
  const satirlar = String(v.turler || '').split('\n').map((x) => x.trim()).filter(Boolean);
  if (!satirlar.length) return { hata: T('En az bir içerik türü gerekli.'), alan: 'turler' };
  if (satirlar.length > 12) return { hata: T('En çok 12 içerik türü olabilir.'), alan: 'turler' };
  const turler = [];
  for (const satir of satirlar) {
    const parca = satir.split('|');
    if (parca.length < 3) return { hata: T('Her satır “ad | biçim | açıklama” olmalı: {satir}', { satir: satir.slice(0, 60) }), alan: 'turler' };
    const ad = parca[0].trim();
    const bicim = BICIM_ESKI[parca[1].trim()] || parca[1].trim();
    const aciklama = parca.slice(2).join('|').trim();
    if (!TUR_AD.test(ad)) return { hata: T('İçerik türü adı küçük harf, rakam ve tireden oluşmalı: {ad}', { ad: ad.slice(0, 40) }), alan: 'turler' };
    if (turler.some((x) => x.ad === ad)) return { hata: T('İçerik türü iki kez yazılmış: {ad}', { ad }), alan: 'turler' };
    if (!BICIMLER.includes(bicim)) return { hata: T('Biçim shorts ya da uzun olmalı: {ad}', { ad }), alan: 'turler' };
    if (!aciklama || aciklama.length > 500) return { hata: T('Açıklama boş olamaz, en çok 500 karakter: {ad}', { ad }), alan: 'turler' };
    turler.push({ ad, aciklama, bicim });
  }
  const profil = { icerik_turleri: turler, dil };
  if (kanal) profil.youtube_kanali = kanal;
  if (ses) profil.ses = ses;
  if (stil) profil.stil = stil;
  return { govde: { islem: 'studyo-profili', proje, profil } };
}

// one project's profile in one line for its row ("—" when it has none)
export function profilOzeti(profil) {
  if (!profil || typeof profil !== 'object' || !Array.isArray(profil.icerik_turleri)) return T('Stüdyo profili yok: bu proje video isteyemez.');
  const turler = profil.icerik_turleri.filter((x) => x && typeof x.ad === 'string').map((x) => `${x.ad} (${x.bicim})`);
  const kanal = typeof profil.youtube_kanali === 'string' && profil.youtube_kanali ? profil.youtube_kanali : T('kanal yok');
  return T('{turler} · dil {dil} · {kanal}', { turler: turler.join(', '), dil: profil.dil || '—', kanal });
}
