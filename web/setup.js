// The first start's setup page (web/setup.html, bin/first_run.py): one step at a time, each checked by the server before
// the next one opens; the last step saves everything and the office starts in this page's place. The answers stay in
// this tab (sessionStorage) until then. The membership and choice parts are web/calisanlar.js, as on the Settings tab.
import { t as T, N_, aktifDil, ceviriUygula, dilAyarla } from './i18n.js';
import {
  CLAUDE, GIZLILIK_ALANLARI, SINIR_ALANLARI, YOK, alanHatalari, disCalisan, duzelt, gizliligiCiz, gizlilikDegerleri,
  isim, modeliCiz, projesizUyarisi, secilenModel, secimiCiz, secimiUygula, secimOzeti, sinirDegerleri, sinirlariCiz,
  uyelikleriCiz,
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
    model: '', varsayilan_modeller: bas.modeller,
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
    kendiliginden: dis && kendiliginden, model: dis ? v.model || '' : '', notlar, arge, sinirlar, gizlilik, otomatik,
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
    degisti: () => { uyelikDokunuldu = true; secimiUygula(v, {}); sakla(); } });
}

// The chosen external coder's model, as on the Settings tab: its list is read once, only when it is chosen here.
const modeller = {}; // program -> {liste}: undefined = being read, null = not readable
function modelCiz() {
  const dis = disCalisan(v);
  const ciz = () => modeliCiz($('k-model-kap'), { deger: v, liste: (modeller[dis] || {}).liste, onek: 'k', degisti: sakla });
  if (dis && dis !== 'codex' && (!modeller[dis] || modeller[dis].liste === null)) {
    modeller[dis] = { liste: undefined };
    istek(`/api/modeller?calisan=${encodeURIComponent(dis)}`).then((r) => {
      modeller[dis] = { liste: r.status === 200 && r.data && Array.isArray(r.data.modeller) ? r.data.modeller : null };
      if (disCalisan(v) === dis) ciz();
    });
  }
  ciz();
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
  for (const [k, etiket, sinir, ipucu] of [
    ['ad', T('Proje adı'), 40, T('Ofiste ve notlarda bu adla görünür. Küçük harf, rakam ve tire kullan.')],
    ['path', T('Klasör yolu'), 1024, T('Projenin bu bilgisayardaki klasörü, ör. ~/Dev/projem.')],
    ['description', T('Tek cümle: proje ne yapıyor?'), 300, T('CEO, bir isteğin hangi projeye ait olduğunu bundan anlar.')]]) {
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
    const n = el('p', 'ayar-ipucu', ipucu);
    n.id = `${g.id}-ipucu`;
    g.setAttribute('aria-describedby', `${n.id} ${h.id}`);
    a.append(e, g, n, h);
    alanlar.append(a);
  }
  const izin = (k, metin, ipucu) => {
    const e = el('label', 'ayar-etiket ayar-secim');
    const b = el('input');
    b.type = 'checkbox';
    b.checked = !!p[k];
    b.addEventListener('change', () => { p[k] = b.checked; sakla(); });
    e.append(b, el('span', '', metin));
    const n = el('p', 'ayar-ipucu', ipucu);
    n.id = `k-p${i}-${k}-ipucu`;
    b.setAttribute('aria-describedby', n.id);
    const a = el('div', 'ayar-alan');
    a.append(e, n);
    alanlar.append(a);
  };
  const dis = disCalisan(v);
  if (dis) izin('dis', T('{ad} bu projede iş yapabilir', { ad: isim(dis) }), dis === 'codex'
    ? T("İşaretlersen Codex burada iş de alır. İşaretlemesen de bitmiş kodu denetler; ikisinde de okuduğu kod OpenAI'a gider.")
    : T('İşaretlersen burada iş alır ve okuduğu kod bu sağlayıcıya gider. İşaretlemezsen bu projede iş almaz.'));
  izin('ucretsiz', T('Ücretsiz dış denetçiler (DeepSeek, GLM, Gemini) koda bakabilir; değişiklikler onlara gönderilir'),
    T('Kod değişikliklerine ek bir göz. Ücretsiz servisler gönderileni eğitimde kullanabilir; özel ya da müşteri projelerinde boş bırak.'));
  row.append(alanlar);
  return row;
}

function projeCiz() {
  // names only what this owner chose: without the Codex membership the note does not speak of Codex
  $('k-projeler-gizlilik').textContent = [
    T("İşaretlemediğin projelerde çalışmaz. İşaretlediklerinde iş yapılırken okunan kod Claude'a, yani Anthropic'e gider."),
    v.uyelikler.codex ? T("Codex üyeliğini işaretledin: kodu her projede o da denetler, bu yüzden okuduğu kod OpenAI'a gider.") : '',
    T('Başka bir servis kodu yalnız projede izin verirsen görür.')].filter(Boolean).join(' ');
  $('k-projeler-giris').textContent = bas.adaylar.length
    ? T('Bilgisayarında bulduğum projeler. İstediklerini işaretle; sonradan da ekleyebilirsin.')
    : T('Bilinen klasörlerde proje bulamadım. Klasörünü elle ekleyebilir ya da bu adımı boş geçebilirsin.');
  $('k-projeler').replaceChildren(...v.projeler.map(projeSatiri));
}

let ozetten = false; // a step opened from the summary: "Devam" goes back there
// The summary table: one block a step, with a button back to it.
function ozetCiz() {
  const g = govde();
  const yok = T('Yok');
  const liste = (x) => x.join(', ') || yok;
  const not = [secimOzeti(g), projesizUyarisi(g, g.projeler.filter((p) => p.dis))].filter(Boolean).join(' ');
  const bolumler = [
    ['ad', [[T('Ofis adı'), g.ofis_adi], [T('Senin adın'), g.sahip_adi]]],
    ['uyelik', [[T('Üyelikler'), [CLAUDE, ...Object.keys(g.uyelikler).filter((k) => g.uyelikler[k])].map(isim).join(', ')]]],
    ['secim', [[T('1. seçenek'), isim(g.birinci)], [T('2. seçenek'), g.ikinci === YOK ? yok : isim(g.ikinci), not],
      ...(secilenModel(g) ? [[T('Model'), secilenModel(g)]] : [])]],
    ['notlar', [[T('Ofisin not klasörü'), g.notlar], [T('Araştırma klasörü'), g.arge]]],
    ['projeler', [[T('Projeler'), g.projeler.map((p) => p.ad + (p.dis ? ` (${isim(disCalisan(g))})` : '')).join(', ') || T('Şimdilik yok')]]],
    ['sinirlar', [...SINIR_ALANLARI.map((a) => [T(a.etiket), String(g.sinirlar[a.alan] ?? '')]),
      ...GIZLILIK_ALANLARI.map((a) => [T(a.etiket), liste(g.gizlilik[a.alan] || [])])]],
  ];
  $('k-ozet').replaceChildren(...bolumler.map(([ad, satirlar]) => {
    const bolum = el('section', 'ozet-bolum');
    const bas_ = el('div', 'ozet-bas');
    const b = el('button', 'btn btn-ghost btn-sm', T('Değiştir'));
    b.type = 'button';
    b.setAttribute('aria-label', `${T('Değiştir')}: ${T(ADLAR[ad])}`);
    b.addEventListener('click', () => { oku(); ozetten = true; adim = adimlar.indexOf(ad); goster(true); });
    bas_.append(el('h2', '', T(ADLAR[ad])), b);
    const dl = el('dl');
    dl.append(...satirlar.map(([etiket, deger, aciklama]) => {
      const satir = el('div', 'ozet-satir');
      const dd = el('dd', '', deger);
      if (aciklama) dd.append(el('p', 'ayar-ipucu', aciklama));
      satir.append(el('dt', '', etiket), dd);
      return satir;
    }));
    bolum.append(bas_, dl);
    return bolum;
  }));
}

// "Klasörleri seç…": the computer's own window, several folders at once; their names join the list, what is there stays.
async function klasorleriSec(alan, { g, ekle, b }) {
  const dugmeler = [...document.querySelectorAll('[data-klasorler]')];
  for (const d of dugmeler) d.disabled = true;
  b.textContent = T('Pencere açılıyor…');
  const h = $(`${g.id}-hata`);
  h.hidden = true;
  const r = await istek('/api/setup/folder', { alan, simdi: v.notlar, dil: aktifDil() });
  for (const d of dugmeler) d.disabled = false;
  b.textContent = T('Klasörleri seç…');
  if (r.status !== 200) {
    h.textContent = T('Klasör penceresi açılamadı; adları elle yazabilirsin.');
    h.hidden = false;
  } else if (r.data.adlar.length) ekle(r.data.adlar);
  b.focus();
}

const CIZ = {
  ad: () => { $('k-sahip_adi').placeholder = v.varsayilanSahip; },
  uyelik: () => { if (programlar) uyelikCiz(); else programlaraBak(); },
  secim: () => { secimiCiz($('k-secim'), { deger: v, onek: 'k', degisti: () => { modelCiz(); sakla(); } }); modelCiz(); },
  notlar: () => $('k-obsidian').replaceChildren(...bas.obsidian.map((p) => { const o = el('option'); o.value = `${p}/Office`; return o; })),
  projeler: projeCiz,
  sinirlar: () => {
    const s = Object.fromEntries(Object.entries(bas.sinirlar).map(([k, x]) => [k, { ...x, deger: v.sinirlar[k] }]));
    sinirlariCiz($('k-sinirlar'), { sinirlar: s, onek: 'k', degisti: () => { oku(); sakla(); } });
    gizliligiCiz($('k-gizlilik'), { gizlilik: v.gizlilik, onek: 'k', degisti: () => { oku(); sakla(); }, sec: bas.secilebilir ? klasorleriSec : null });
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
  const alanlar = ['model', 'sahip_adi', 'ofis_adi', 'notlar', 'arge', ...SINIR_ALANLARI.map((x) => x.alan), ...GIZLILIK_ALANLARI.map((x) => x.alan),
    ...v.projeler.flatMap((_, i) => ['ad', 'path', 'description'].map((k) => `p${i}-${k}`))];
  const kalan = alanHatalari('k', alanlar, duz);
  $('k-hatalar').replaceChildren(...kalan.map((m) => el('li', '', m)));
  $('k-hatalar').hidden = !kalan.length;
  if (duz.length) uyar(duz);
}

// The errors again in a window over the page: on a long step the line under a field is easily missed.
function uyar(liste) {
  const pencere = $('k-uyari');
  $('k-uyari-liste').replaceChildren(...liste.map((h) => {
    const li = el('li');
    const g = h.alan && $(`k-${h.alan}-hata`) ? $(`k-${h.alan}`) : null;
    const etiket = g && document.querySelector(`label[for="${g.id}"]`);
    const proje = /^p(\d+)-/.exec(h.alan || '');
    const yer = [proje && v.projeler[Number(proje[1])].ad, etiket && etiket.textContent].filter(Boolean).join(' · ');
    if (yer) li.append(el('strong', '', yer));
    li.append(el('p', '', h.metin));
    if (g) {
      const b = el('button', 'btn btn-primary btn-sm', T('Oraya git'));
      b.type = 'button';
      b.addEventListener('click', () => {
        pencere.close();
        (g.closest('.ayar-alan') || g).scrollIntoView({ block: 'center' });
        g.focus({ preventScroll: true });
      });
      li.append(b);
    }
    return li;
  }));
  if (!pencere.open) pencere.showModal();
}
$('k-uyari-kapat').addEventListener('click', () => $('k-uyari').close());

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
    adim = ozetten ? adimlar.indexOf('ozet') : adim + 1;
    ozetten = false;
    goster(true);
    return;
  }
  const yer = adimlar.indexOf(r.data && r.data.adim);
  if (yer >= 0 && yer !== adim) { adim = yer; goster(false); }
  hatalar(cevapHatalari(r));
}

// --- after the last step ---

// A command or path in its own box, with a button that copies it.
function kopyaKutusu(metin, ad) {
  const kutu = el('div', 'son-komut');
  const kod = el('code', 'uyelik-komut', metin);
  const b = el('button', 'btn btn-soft btn-sm', T('Kopyala'));
  b.type = 'button';
  b.setAttribute('aria-label', `${T('Kopyala')}: ${ad}`);
  b.addEventListener('click', async () => {
    try { await navigator.clipboard.writeText(metin); b.textContent = T('Kopyalandı'); } catch {
      getSelection().selectAllChildren(kod);
      b.textContent = T('Seçildi, ⌘C\'ye bas');
    }
    setTimeout(() => { b.textContent = T('Kopyala'); }, 2500);
  });
  kutu.append(kod, b);
  return kutu;
}

let ofisDurumu = 'aciliyor'; // then acik or acilmadi
let sonVeri = null; // the finish answer: drawn again when the language changes
function sonCiz() {
  const { onizleme, tam_disk: disk } = sonVeri;
  const klasorler = sonVeri.klasorler || [];
  $('k-son-baslik').textContent = onizleme ? T('Önizleme bitti') : T('Ofisin kuruldu');
  $('k-son-giris').textContent = onizleme ? T('Bu bir önizlemeydi; hiçbir şey kaydedilmedi.')
    : klasorler.length ? T('Ayarların kaydedildi. İşlerin başlayabilmesi için aşağıdaki ilk adımı tamamla.') : T('Ayarların kaydedildi. Hemen girebilirsin.');
  const kartlar = [];
  const kart = (etiket, baslik, ...govde) => {
    const k = el('section', 'son-kart');
    const ic = el('div', 'son-kart-ic');
    const ust = el('div', 'son-kart-ust');
    ust.append(el('h3', '', baslik), el('span', `son-etiket${etiket === 'gerekli' ? ' is-gerekli' : ''}`, etiket === 'gerekli' ? T('Gerekli') : T('Gerekirse')));
    ic.append(ust, ...govde);
    k.append(el('span', 'son-no', String(kartlar.length + 1)), ic);
    kartlar.push(k);
  };
  if (klasorler.length) {
    const adimListesi = el('ol', 'son-adimlar');
    adimListesi.append(...[T('Aşağıdaki düğmeyle ofise gir.'), T('Üstteki "klasör onayını bekliyor" uyarısına, sonra klasörün yanındaki düğmeye bas.'),
      T('Terminal açılırsa Claude\'un sorusunda Yes (evet) seçeneğini seç, sonra /exit yaz.')].map((m) => el('li', '', m)));
    kart('gerekli', T('Klasörleri Claude\'a tanıt'),
      el('p', '', T('Claude, ilk kez gördüğü bir klasörde çalışmadan önce sana sorar. Bunu yapana kadar o klasörde iş başlamaz.')),
      adimListesi, el('p', 'son-klasor', T('Onay bekleyen: {klasorler}', { klasorler: klasorler.map((k) =>
        (k.ad === 'arge' ? T('Araştırma klasörü') : k.ad || T('Ofisin kendi klasörü'))).join(', ') })));
  }
  if (disk) {
    kart('', T('Ofis notlarını okuyamazsa izin ver'),
      el('p', '', T('Notların macOS\'un koruduğu bir klasörde. Ofis bilgisayarla birlikte başladığında onları açamazsa Sistem Ayarları > Gizlilik ve Güvenlik > Tam Disk Erişimi\'ni aç, + düğmesine bas ve bu dosyayı ekle. Pencerede ⌘⇧G ile yolu yapıştırabilirsin.')),
      kopyaKutusu(disk, T('Tam Disk Erişimi')));
  }
  kart('', T('Sen başında değilken de çalışsın'),
    el('p', '', T('İşler arka planda yürür. Claude bir komut için izin isterse iş, sen cevaplayana kadar bekler ve ofiste "izin bekliyor" görünür. Bunun olmaması için README\'deki "Oturumların sen klavye başında değilken çalışabilmesini sağla" adımını uygula.')));
  $('k-son-kartlar').replaceChildren(...kartlar);
  ofisDugmesi();
}
// Apart from the cards: the office opening must not redraw the one the owner is copying from.
function ofisDugmesi() {
  const git = $('k-ofise');
  git.hidden = !!sonVeri.onizleme;
  git.textContent = { aciliyor: T('Ofis açılıyor…'), acik: T('Ofise gir'), acilmadi: T('Ofis açılmadı') }[ofisDurumu];
  if (ofisDurumu === 'acik') git.removeAttribute('aria-disabled');
  $('k-izin').hidden = ofisDurumu !== 'acilmadi';
  $('k-izin').textContent = ofisDurumu === 'acilmadi' ? T('Terminal\'deki satırlara bak; elle başlatmak için: python3 bin/server.py') : '';
}

async function bitti(data) {
  try { sessionStorage.removeItem(TASLAK); } catch { /* storage unavailable */ }
  $('k-form').hidden = true;
  $('k-ilerleme-kap').hidden = true;
  $('k-son').hidden = false;
  sonVeri = data;
  sonCiz();
  $('k-son-baslik').focus();
  if (data.onizleme) return;
  $('k-ofise').addEventListener('click', (e) => { if (ofisDurumu !== 'acik') e.preventDefault(); });
  for (let i = 0; i < 120; i += 1) {
    await new Promise((ok) => { setTimeout(ok, 1000); });
    const r = await istek('/api/ayarlar');
    if (r.status === 200) { ofisDurumu = 'acik'; ofisDugmesi(); return; }
  }
  ofisDurumu = 'acilmadi';
  ofisDugmesi();
}

// The last step saves only after its own question: a double click on "Devam" lands on "Kaydet ve ofisi başlat", which
// takes its place. The question's first button, the one with the focus, is "Henüz değil".
$('k-form').addEventListener('submit', (e) => {
  e.preventDefault();
  if ($('k-devam').disabled) return;
  if (adimlar[adim] === 'ozet') $('k-kur').showModal(); else devam();
});
$('k-kur-hayir').addEventListener('click', () => $('k-kur').close());
$('k-kur-evet').addEventListener('click', () => { $('k-kur').close(); devam(); });
$('k-geri').addEventListener('click', () => { oku(); ozetten = false; adim -= 1; goster(true); });
$('k-yeniden-bak').addEventListener('click', programlaraBak);
// "Seç…": the computer's own folder window, opened by the server; the field can still be typed in.
for (const b of document.querySelectorAll('[data-klasor]')) {
  b.addEventListener('click', async () => {
    const alan = b.dataset.klasor;
    const dugmeler = [...document.querySelectorAll('[data-klasor]')];
    for (const d of dugmeler) d.disabled = true;
    $(`k-${alan}`).readOnly = true; // the window's answer never overwrites something typed meanwhile
    const h = $(`k-${alan}-hata`);
    h.hidden = true;
    const ipucu = $(`k-${alan}-ipucu`);
    ipucu.textContent = T('Açılan pencerede klasörü seç…');
    const r = await istek('/api/setup/folder', { alan, simdi: $(`k-${alan}`).value, dil: aktifDil() });
    for (const d of dugmeler) d.disabled = false;
    $(`k-${alan}`).readOnly = false;
    ipucu.textContent = T(ipucu.dataset.t);
    if (r.status !== 200) {
      h.textContent = T('Klasör penceresi açılamadı; yolu elle yazabilirsin.');
      h.hidden = false;
    } else if (r.data.yol) {
      $(`k-${alan}`).value = r.data.yol;
      $(`k-${alan}`).removeAttribute('aria-invalid');
      oku();
      sakla();
    }
    b.focus();
  });
}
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
    else if (sonVeri) {
      ceviriUygula();
      for (const d of document.querySelectorAll('[data-dil]')) d.setAttribute('aria-pressed', String(d.dataset.dil === aktifDil()));
      sonCiz();
    }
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
  for (const b of document.querySelectorAll('[data-klasor]')) b.hidden = !bas.secilebilir;
  goster(false);
}
basla();
