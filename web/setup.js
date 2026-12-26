// The first start's setup page (web/setup.html, bin/first_run.py): one step at a time, each checked by the server before
// the next one opens; the last step saves everything and the office starts in this page's place. The answers stay in
// this tab (sessionStorage) until then. The membership and choice parts are web/calisanlar.js, as on the Settings tab.
import { t as T, N_, aktifDil, ceviriUygula, dilAyarla } from './i18n.js';
import {
  CLAUDE, GIZLILIK_ALANLARI, SINIR_ALANLARI, YOK, alanHatalari, disCalisan, duzelt, gizliligiCiz, gizlilikDegerleri,
  isim, projesizUyarisi, secimiCiz, secimOzeti, sinirDegerleri, sinirlariCiz, uyelikleriCiz,
} from './calisanlar.js';

const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
};
const TASLAK = 'ofis-kurulum';
const ADLAR = { ad: N_('Dil ve adlar'), uyelik: N_('Üyelikler'), secim: N_('Kim çalışsın'), notlar: N_('Notlar'),
  projeler: N_('Projeler'), sinirlar: N_('Sınırlar ve gizlilik'), ozet: N_('Özet') };
const ONCEKI_ADLAR = { tr: ['Sahip', 'Ofis'], en: ['Owner', 'Office'] };
let bas = null;        // GET /api/setup
let adimlar = [];
let adim = 0;
let v = null;          // the answers (bin/first_run.py FIELDS); projeler rows also carry sec (ticked) and elle (typed)
let programlar = null; // GET /api/programlar
let uyelikDokunuldu = false;

function sakla() {
  try { sessionStorage.setItem(TASLAK, JSON.stringify({ v, adim, uyelikDokunuldu })); } catch { /* storage unavailable */ }
}

async function istek(yol, govde) {
  try {
    const r = await fetch(yol, govde === undefined ? { cache: 'no-store' } : { method: 'POST', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', 'X-Ofis-Token': document.querySelector('meta[name="ofis-token"]').content },
      body: JSON.stringify(govde) });
    return { status: r.status, data: await r.json() };
  } catch { return { status: 0, data: null }; }
}

function ilkDegerler() {
  const [sahip, ofis] = ONCEKI_ADLAR[aktifDil()];
  return { dil: aktifDil(), sahip_adi: '', ofis_adi: ofis, varsayilanSahip: sahip,
    uyelikler: { codex: false, opencode_go: false, openrouter: false }, birinci: CLAUDE, ikinci: YOK, kendiliginden: true,
    notlar: bas.notlar, arge: bas.arge,
    projeler: bas.adaylar.map((p) => ({ ...p, sec: false, dis: false, ucretsiz: false })),
    sinirlar: Object.fromEntries(Object.entries(bas.sinirlar).map(([k, x]) => [k, x.deger])),
    gizlilik: bas.gizlilik, otomatik: !!bas.giriste };
}

// What the server gets: only its own fields, only the ticked projects.
const secilenler = () => v.projeler.filter((p) => p.sec);
function govde() {
  const { dil, ofis_adi, sahip_adi, uyelikler, birinci, ikinci, kendiliginden, notlar, arge, sinirlar, gizlilik, otomatik } = v;
  const dis = !!disCalisan(v);
  return { dil, ofis_adi, sahip_adi: sahip_adi.trim() || v.varsayilanSahip, uyelikler, birinci, ikinci,
    kendiliginden: dis && kendiliginden, notlar, arge, sinirlar, gizlilik, otomatik,
    projeler: secilenler().map((p) => ({ ad: p.ad.trim(), path: p.path.trim(), description: p.description.trim(), dis: dis && !!p.dis, ucretsiz: !!p.ucretsiz })) };
}

// --- the steps ---

function oku() {
  for (const k of ['sahip_adi', 'ofis_adi', 'notlar', 'arge']) v[k] = $(`k-${k}`).value;
  if ($('k-sinirlar').childElementCount) {
    v.sinirlar = sinirDegerleri('k');
    v.gizlilik = gizlilikDegerleri('k');
  }
  v.otomatik = $('k-otomatik').checked;
}

function uyelikCiz() {
  uyelikleriCiz($('k-uyelikler'), { programlar, uyelikler: v.uyelikler, onek: 'k',
    degisti: () => { uyelikDokunuldu = true; Object.assign(v, duzelt(v)); sakla(); } });
}

async function programlaraBak() {
  $('k-yeniden-bak').disabled = true;
  programlar = null;
  uyelikCiz();
  const r = await istek('/api/programlar');
  programlar = r.status === 200 ? r.data : {};
  if (!uyelikDokunuldu) { // the first guess: what is installed and logged in
    for (const k of Object.keys(v.uyelikler)) v.uyelikler[k] = !!(programlar[k] && programlar[k].giris === true && programlar[k].plan !== 'api');
    Object.assign(v, duzelt({ ...v, ikinci: v.uyelikler.codex ? 'codex' : v.uyelikler.opencode_go ? 'opencode_go' : YOK }));
  }
  uyelikCiz();
  $('k-yeniden-bak').disabled = false;
  sakla();
}

function projeSatiri(p, i) {
  const row = el('div', 'kurulum-proje');
  const l = el('label', 'uyelik-ad');
  const box = el('input');
  box.type = 'checkbox';
  box.id = `k-p${i}`;
  box.checked = p.sec;
  box.addEventListener('change', () => { p.sec = box.checked; projeCiz(); $(box.id).focus(); sakla(); });
  l.append(box, el('strong', '', p.ad || T('Yeni proje')), el('span', 'ayar-kart-klasor', p.path));
  row.append(l);
  if (!p.sec) return row;
  const alanlar = el('div', 'kurulum-proje-alanlar');
  for (const [k, etiket, sinir] of [['ad', T('Proje adı'), 40], ['path', T('Klasör yolu'), 1024], ['description', T('Tek cümle: proje ne yapıyor?'), 300]]) {
    if (k === 'path' && !p.elle) continue;
    const a = el('div', 'ayar-alan');
    const e = el('label', 'ayar-etiket', etiket);
    const g = el('input', 'input');
    Object.assign(g, { id: `k-p${i}-${k}`, type: 'text', maxLength: sinir, value: p[k], spellcheck: k === 'description' });
    e.htmlFor = g.id;
    g.addEventListener('input', () => { p[k] = g.value; sakla(); });
    const h = el('p', 'ayar-hata');
    h.id = `${g.id}-hata`;
    h.hidden = true;
    g.setAttribute('aria-describedby', h.id);
    a.append(e, g, h);
    alanlar.append(a);
  }
  const izin = (k, metin) => {
    const e = el('label', 'ayar-etiket ayar-secim');
    const b = el('input');
    b.type = 'checkbox';
    b.checked = !!p[k];
    b.addEventListener('change', () => { p[k] = b.checked; sakla(); });
    e.append(b, el('span', '', metin));
    alanlar.append(e);
  };
  const dis = disCalisan(v);
  if (dis) izin('dis', T('{ad} bu projede çalışabilir', { ad: isim(dis) }));
  izin('ucretsiz', T('Ücretsiz dış denetçiler koda bakabilir (değişiklikler bu bilgisayardan çıkar)'));
  row.append(alanlar);
  return row;
}

function projeCiz() {
  $('k-projeler-giris').textContent = bas.adaylar.length
    ? T('Bilgisayarında bulduğum projeler. İstediklerini işaretle; sonradan da ekleyebilirsin.')
    : T('Bilinen klasörlerde proje bulamadım. Klasörünü elle ekleyebilir ya da bu adımı boş geçebilirsin.');
  $('k-projeler').replaceChildren(...v.projeler.map(projeSatiri));
}

function ozetCiz() {
  const g = govde();
  const satir = [
    [T('Ofis'), `${g.ofis_adi} · ${g.sahip_adi}`],
    [T('Üyelikler'), [CLAUDE, ...Object.keys(g.uyelikler).filter((k) => g.uyelikler[k])].map(isim).join(', ')],
    [T('1. seçenek'), isim(g.birinci)],
    [T('2. seçenek'), g.ikinci === YOK ? T('Yok') : isim(g.ikinci)],
    ['', [secimOzeti(g), projesizUyarisi(g, g.projeler.filter((p) => p.dis))].filter(Boolean).join(' ')],
    [T('Notlar'), g.notlar],
    [T('Projeler'), g.projeler.map((p) => p.ad + (p.dis ? ` (${isim(disCalisan(g))})` : '')).join(', ') || T('Şimdilik yok')],
    [T('Aynı anda çalışan iş'), String(g.sinirlar.es_zamanli)],
  ];
  $('k-ozet').replaceChildren(...satir.flatMap(([a, b]) => [el('dt', '', a), el('dd', '', b)]));
}

const CIZ = {
  ad: () => { $('k-sahip_adi').placeholder = v.varsayilanSahip; },
  uyelik: () => { if (programlar) uyelikCiz(); else programlaraBak(); },
  secim: () => secimiCiz($('k-secim'), { deger: v, onek: 'k', degisti: sakla }),
  notlar: () => $('k-obsidian').replaceChildren(...bas.obsidian.map((p) => { const o = el('option'); o.value = `${p}/Office`; return o; })),
  projeler: projeCiz,
  sinirlar: () => {
    const s = Object.fromEntries(Object.entries(bas.sinirlar).map(([k, x]) => [k, { ...x, deger: v.sinirlar[k] }]));
    sinirlariCiz($('k-sinirlar'), { sinirlar: s, onek: 'k', degisti: () => { oku(); sakla(); } });
    gizliligiCiz($('k-gizlilik'), { gizlilik: v.gizlilik, onek: 'k', degisti: () => { oku(); sakla(); } });
  },
  ozet: ozetCiz,
};

function goster(odak) {
  const ad = adimlar[adim];
  ceviriUygula();
  document.title = T('Ofis kurulumu');
  for (const s of document.querySelectorAll('[data-adim]')) s.hidden = s.dataset.adim !== ad;
  $('k-adim').textContent = T('Adım {n} / {toplam} · {ad}', { n: adim + 1, toplam: adimlar.length, ad: T(ADLAR[ad]) });
  $('k-ilerleme').max = adimlar.length;
  $('k-ilerleme').value = adim + 1;
  $('k-geri').hidden = adim === 0;
  $('k-devam').textContent = ad === 'ozet' ? T('Kaydet ve ofisi başlat') : T('Devam');
  $('k-otomatik-kap').hidden = !bas.giriste;
  for (const b of document.querySelectorAll('[data-dil]')) b.setAttribute('aria-pressed', String(b.dataset.dil === aktifDil()));
  hatalar([]);
  CIZ[ad]();
  if (odak) document.querySelector(`[data-adim="${ad}"] h1`).focus();
  sakla();
}

function hatalar(liste) {
  const sirali = secilenler().map((p) => v.projeler.indexOf(p)); // the server's row n -> this page's row
  const duz = liste.map((h) => {
    const m = /^(\d+)\.(\w+)$/.exec(h.alan || '');
    return m ? { alan: `p${sirali[Number(m[1])]}-${m[2]}`, metin: h.metin } : h;
  });
  const alanlar = ['sahip_adi', 'ofis_adi', 'notlar', 'arge', ...SINIR_ALANLARI.map((x) => x.alan), ...GIZLILIK_ALANLARI.map((x) => x.alan),
    ...v.projeler.flatMap((_, i) => ['ad', 'path', 'description'].map((k) => `p${i}-${k}`))];
  const kalan = alanHatalari('k', alanlar, duz);
  $('k-hatalar').replaceChildren(...kalan.map((m) => el('li', '', m)));
  $('k-hatalar').hidden = !kalan.length;
}

const cevapHatalari = (r) => (r.data && Array.isArray(r.data.hatalar)
  ? r.data.hatalar.map((metin, i) => ({ metin, alan: (r.data.alanlar || [])[i] || '' }))
  : [{ alan: '', metin: r.status === 0 ? T('Sunucuya ulaşılamadı.') : T('Kaydedilemedi (hata {status}).', { status: r.status }) }]);

async function devam() {
  oku();
  sakla();
  const ad = adimlar[adim];
  const son = ad === 'ozet';
  $('k-devam').disabled = true;
  const r = await istek(son ? '/api/setup/finish' : '/api/setup/check', son ? { veri: govde() } : { adim: ad, veri: govde() });
  $('k-devam').disabled = false;
  if (r.status === 200) {
    if (son) { bitti(r.data); return; }
    adim += 1;
    goster(true);
    return;
  }
  const yer = adimlar.indexOf(r.data && r.data.adim);
  if (yer >= 0 && yer !== adim) { adim = yer; goster(false); }
  hatalar(cevapHatalari(r));
}

// --- after the last step ---

async function bitti(data) {
  try { sessionStorage.removeItem(TASLAK); } catch { /* storage unavailable */ }
  $('k-form').hidden = true;
  $('k-ilerleme-kap').hidden = true;
  const klasorler = data.klasorler || [];
  $('k-son').hidden = false;
  $('k-son-baslik').textContent = data.onizleme ? T('Önizleme bitti') : T('Ofisin kuruldu');
  $('k-son-giris').textContent = (data.onizleme ? T('Bu bir önizlemeydi; hiçbir şey kaydedilmedi.') + ' ' : '') + (klasorler.length
    ? T('Son bir şey: Claude bu klasörlere henüz güvenmiyor. Her satırı Terminal\'de bir kez çalıştır, çıkan soruyu onayla ve /exit yaz. O zamana kadar bu klasörlerde iş başlamaz.')
    : T('Claude bütün klasörlere güveniyor; hazırsın.'));
  $('k-komutlar').replaceChildren(...klasorler.map((k) => {
    const li = el('li');
    li.append(el('span', '', k.ad || T('Ofisin kendi klasörü')), el('code', 'uyelik-komut', k.komut));
    return li;
  }));
  $('k-disk').hidden = !data.tam_disk;
  $('k-disk').textContent = data.tam_disk ? T('Notların macOS\'un koruduğu bir klasörde. Ofis girişte başlayınca onları okuyamazsa Sistem Ayarları > Gizlilik ve Güvenlik > Tam Disk Erişimi\'ne şunu ekle: {python}', { python: data.tam_disk }) : '';
  const git = $('k-ofise');
  $('k-son-baslik').focus();
  if (data.onizleme) { git.hidden = true; return; }
  git.textContent = T('Ofis açılıyor…');
  git.addEventListener('click', (e) => { if (git.getAttribute('aria-disabled') === 'true') e.preventDefault(); });
  for (let i = 0; i < 120; i += 1) {
    await new Promise((ok) => { setTimeout(ok, 1000); });
    const r = await istek('/api/ayarlar');
    if (r.status === 200) {
      git.textContent = T('Ofise gir');
      git.removeAttribute('aria-disabled');
      return;
    }
  }
  git.textContent = T('Ofis açılmadı');
  $('k-izin').textContent = T('Terminal\'deki satırlara bak; elle başlatmak için: python3 bin/server.py');
}

$('k-form').addEventListener('submit', (e) => { e.preventDefault(); if (!$('k-devam').disabled) devam(); });
$('k-geri').addEventListener('click', () => { oku(); adim -= 1; goster(true); });
$('k-yeniden-bak').addEventListener('click', programlaraBak);
$('k-proje-ekle').addEventListener('click', () => {
  v.projeler.push({ ad: '', path: '', description: '', sec: true, dis: false, ucretsiz: false, elle: true });
  projeCiz();
  $(`k-p${v.projeler.length - 1}-ad`).focus();
  sakla();
});
for (const b of document.querySelectorAll('[data-dil]')) {
  b.addEventListener('click', () => {
    oku();
    const [, eski] = ONCEKI_ADLAR[aktifDil()];
    dilAyarla(b.dataset.dil);
    const [sahip, ofis] = ONCEKI_ADLAR[aktifDil()];
    v.dil = aktifDil();
    v.varsayilanSahip = sahip;
    if (v.ofis_adi.trim() === eski) $('k-ofis_adi').value = v.ofis_adi = ofis;
    if (!$('k-form').hidden) goster(false);
  });
}

async function basla() {
  let kayitli = null;
  try { kayitli = JSON.parse(sessionStorage.getItem(TASLAK)); } catch { /* none */ }
  if (!kayitli) dilAyarla(/^tr/i.test(navigator.language || '') ? 'tr' : 'en');
  ceviriUygula();
  const r = await istek('/api/setup');
  if (r.status !== 200) { $('k-adim').textContent = T('Sunucuya ulaşılamadı.'); $('k-form').hidden = true; return; }
  bas = r.data;
  adimlar = bas.adimlar;
  v = ilkDegerler();
  if (kayitli && kayitli.v) {
    v = { ...v, ...kayitli.v, uyelikler: { ...v.uyelikler, ...kayitli.v.uyelikler }, dil: aktifDil() };
    adim = Math.min(Math.max(0, Number(kayitli.adim) || 0), adimlar.length - 1);
    uyelikDokunuldu = kayitli.uyelikDokunuldu === true;
  }
  for (const k of ['sahip_adi', 'ofis_adi', 'notlar', 'arge']) $(`k-${k}`).value = v[k];
  $('k-otomatik').checked = v.otomatik;
  goster(false);
}
basla();
