// The memberships, the first and second choice and the projects of the external coder: the parts the Settings tab
// (web/app.js) and the first-run setup page (web/setup.js) share. The rules live in bin/workers.py; the server is the
// judge. The caller keeps the values and draws a part again when another part changed it.
import { t as T, N_, aktifDil } from './i18n.js';

export const CLAUDE = 'claude';
export const YOK = 'yok';
export const PROGRAMLAR = [
  { ad: CLAUDE, isim: 'Claude', zorunlu: true, kur: 'https://code.claude.com/docs/en/setup', komut: 'claude',
    aciklama: N_('Zorunlu. CEO, planlama ve denetim Claude aboneliğinle çalışır.') },
  { ad: 'codex', isim: 'Codex', kur: 'https://learn.chatgpt.com/docs/cli', komut: 'codex login',
    aciklama: N_('ChatGPT planınla çalışır; ek ücreti yoktur. İşleri yapabilir ve kodu denetler.') },
  { ad: 'opencode_go', isim: 'OpenCode Go', kur: 'https://opencode.ai/docs/go/', komut: 'opencode auth login',
    aciklama: N_('Ayrı, ücretli bir abonelik (gerçek para). İşleri yapabilir.') },
  { ad: 'openrouter', isim: 'OpenRouter', kur: 'https://opencode.ai/docs/', komut: 'opencode auth login openrouter',
    aciklama: N_('Gemini gibi birçok modeli tek anahtarla, OpenCode programı üzerinden çalıştırır. Her token gerçek para harcar; anahtarına OpenRouter\'da bir harcama sınırı koy.') },
];
const ISIMLER = Object.fromEntries(PROGRAMLAR.map((p) => [p.ad, p.isim]));
export const isim = (ad) => ISIMLER[ad] || String(ad || '');

// One program's row of GET /api/programlar -> {ton: 'ok' | 'uyari' | 'bilinmiyor', metin, komut, kur}.
export function programDurumu(ad, p) {
  const tanim = PROGRAMLAR.find((x) => x.ad === ad) || {};
  if (!p) return { ton: 'bilinmiyor', metin: T('Bakılıyor…'), komut: '', kur: '' };
  if (!p.kurulu) return { ton: 'uyari', metin: T('Bu bilgisayarda kurulu değil'), komut: '', kur: tanim.kur || '' };
  if (ad === 'codex' && p.plan === 'api') {
    return { ton: 'uyari', metin: T('API anahtarıyla giriş yapılmış: her iş gerçek para harcar'), komut: tanim.komut, kur: '' };
  }
  if (p.giris === true) {
    if (ad === 'opencode_go') return { ton: 'ok', metin: T('Go anahtarı kayıtlı'), komut: '', kur: '' };
    if (ad === 'openrouter') return { ton: 'ok', metin: T('Anahtar kayıtlı'), komut: '', kur: '' };
    if (ad === 'codex') return { ton: 'ok', metin: T('ChatGPT planıyla giriş yapılmış'), komut: '', kur: '' };
    const plan = String(p.plan || '');
    return { ton: 'ok', metin: plan ? T('Giriş yapılmış · {plan} planı', { plan: plan[0].toUpperCase() + plan.slice(1) }) : T('Giriş yapılmış'), komut: '', kur: '' };
  }
  if (p.giris === false) {
    return { ton: 'uyari', metin: ad === 'opencode_go' ? T('Go anahtarı yok') : ad === 'openrouter' ? T('Anahtar yok') : T('Kurulu, giriş yapılmamış'), komut: tanim.komut || '', kur: '' };
  }
  return { ton: 'bilinmiyor', metin: T('Kurulu; giriş durumu öğrenilemedi'), komut: '', kur: '' };
}

// The other programs the owner has: [{deger, metin}] for the two selects. Claude is always one of the two choices.
export function secenekler(uyelikler) {
  return PROGRAMLAR.filter((p) => p.zorunlu || (uyelikler && uyelikler[p.ad])).map((p) => ({ deger: p.ad, metin: p.isim }));
}

// The values after a membership or the first choice changed: a program without its membership leaves both places, and
// one of the two is always Claude.
export function duzelt(v) {
  const var_ = (ad) => ad === CLAUDE || !!(v.uyelikler && v.uyelikler[ad]);
  const out = { ...v };
  if (!var_(out.birinci)) out.birinci = CLAUDE;
  if (out.birinci !== CLAUDE) out.ikinci = CLAUDE;
  else if (out.ikinci === CLAUDE || !var_(out.ikinci)) out.ikinci = YOK;
  return out;
}

// Changes v in place. Another program: the file's model when it is that program's, else its default ('').
export function secimiUygula(v, yeni) {
  const once = disCalisan(v);
  Object.assign(v, duzelt({ ...v, ...yeni }));
  const simdi = disCalisan(v);
  if (simdi !== once) v.model = simdi && modelinCalisani(v.kayitli_model) === simdi ? v.kayitli_model : '';
  return v;
}

// The external coder of the two choices ('' = Claude alone).
export const disCalisan = (v) => [v.birinci, v.ikinci].find((x) => x !== CLAUDE && x !== YOK) || '';

// What the choice means, in one paragraph under the selects.
export function secimOzeti(v) {
  const dis = disCalisan(v);
  if (!dis) return T('Bütün işleri Claude yapar.');
  const ad = isim(dis);
  if (v.birinci === dis) {
    return T('Seçtiğin projelerde okuma ve kod işlerini önce {ad} yapar. CEO, planlama ve denetim yine Claude ile çalışır.', { ad })
      + ' ' + (v.kendiliginden
        ? T('{ad} çalışamazsa ve klasöre bir şey yazmadıysa işi Claude devralır; yazdıysa önce sana sorulur.', { ad })
        : T('{ad} çalışamazsa iş durur ve sana sorulur.', { ad }));
  }
  return T('İşleri Claude yapar.') + ' ' + (v.kendiliginden
    ? dis === 'openrouter' ? T('{ad} her token için para aldığından kotada kendiliğinden devralmaz; yalnız sen istediğinde çalışır.', { ad })
      : T('Claude kotası ve yedeği dolunca, seçtiğin projelerde sıradaki işleri {ad} üstlenir.', { ad })
    : T('{ad} yalnız sen istediğinde çalışır.', { ad }));
}

// An external coder without a project never works: said wherever the choice and the projects are shown ('' = fine).
export function projesizUyarisi(v, secili) {
  const dis = disCalisan(v);
  return dis && !secili.length ? T('{ad} için hiç proje seçmedin; şimdilik hiçbir yerde çalışmaz.', { ad: isim(dis) }) : '';
}

const el = (tag, cls, text) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
};

// The membership rows. uyelikler is changed in place; degisti() after each change. programlar: null while asking.
export function uyelikleriCiz(kap, { programlar, uyelikler, degisti, onek }) {
  kap.replaceChildren(...PROGRAMLAR.map((p) => {
    const d = programDurumu(p.ad, programlar && programlar[p.ad]);
    const row = el('div', 'uyelik');
    const label = el('label', 'uyelik-ad');
    const box = el('input');
    box.type = 'checkbox';
    box.id = `${onek}-uyelik-${p.ad}`;
    box.checked = p.zorunlu || uyelikler[p.ad] === true;
    box.disabled = !!p.zorunlu;
    box.addEventListener('change', () => { uyelikler[p.ad] = box.checked; degisti(); });
    const not = el('p', 'ayar-ipucu', T(p.aciklama));
    not.id = `${box.id}-ipucu`;
    box.setAttribute('aria-describedby', not.id);
    label.append(box, el('strong', '', p.isim));
    const bas = el('div', 'uyelik-bas');
    bas.append(label, el('span', `badge ayar-rozet guven-${d.ton}`, d.metin));
    row.append(bas, not);
    if (d.kur) {
      const a = el('a', 'uyelik-baglanti', T('Nasıl kurulur?'));
      Object.assign(a, { href: d.kur, target: '_blank', rel: 'noopener noreferrer' });
      row.append(a);
    } else if (d.komut) {
      const c = el('p', 'ayar-ipucu', T('Terminal\'de çalıştır:') + ' ');
      c.append(el('code', 'uyelik-komut', d.komut));
      row.append(c);
    }
    return row;
  }));
}

function secim(id, etiket, liste, deger, degisti) {
  const alan = el('div', 'ayar-alan');
  const l = el('label', 'ayar-etiket', etiket);
  l.htmlFor = id;
  const s = el('select', 'input');
  s.id = id;
  for (const o of liste) {
    const op = el('option', '', o.metin);
    op.value = o.deger;
    s.append(op);
  }
  s.value = deger;
  s.addEventListener('change', () => degisti(s.value));
  alan.append(l, s);
  return alan;
}

// The two selects, the "takes over by itself" box and what they mean. deger is changed in place; degisti() after it.
export function secimiCiz(kap, { deger, degisti, onek }) {
  const uygula = (odak, yeni) => {
    secimiUygula(deger, yeni);
    secimiCiz(kap, { deger, degisti, onek });
    const f = document.getElementById(odak);
    if (f) f.focus();
    degisti();
  };
  const hepsi = secenekler(deger.uyelikler);
  const ikinciler = deger.birinci === CLAUDE
    ? [{ deger: YOK, metin: T('Yok') }, ...hepsi.filter((o) => o.deger !== CLAUDE)] : hepsi.filter((o) => o.deger === CLAUDE);
  const cift = el('div', 'secim-cift');
  cift.append(
    secim(`${onek}-birinci`, T('1. seçenek'), hepsi, deger.birinci, (v) => uygula(`${onek}-birinci`, { birinci: v, ikinci: v === CLAUDE ? disCalisan(deger) || YOK : CLAUDE })),
    secim(`${onek}-ikinci`, T('2. seçenek'), ikinciler, deger.ikinci, (v) => uygula(`${onek}-ikinci`, { ikinci: v })));
  const parcalar = [cift];
  if (disCalisan(deger)) {
    const l = el('label', 'ayar-etiket ayar-secim');
    const box = el('input');
    box.type = 'checkbox';
    box.id = `${onek}-kendiliginden`;
    box.checked = deger.kendiliginden === true;
    box.addEventListener('change', () => uygula(box.id, { kendiliginden: box.checked }));
    l.append(box, el('span', '', T('1. seçenek çalışamayınca 2. seçenek kendiliğinden devralsın')));
    parcalar.push(l);
  }
  const ozet = el('p', 'secim-ozet', secimOzeti(deger));
  ozet.setAttribute('role', 'status');
  parcalar.push(ozet);
  kap.replaceChildren(...parcalar);
}

// The external coder a model id belongs to (bin/workers.py coder_of).
export const modelinCalisani = (model) => (/^codex\//.test(model) ? 'codex' : /^openrouter\//.test(model) ? 'openrouter'
  : model ? 'opencode_go' : '');
// The chosen model when it is the chosen program's, else '' (its default).
export const secilenModel = (v) => (v.model && modelinCalisani(v.model) === disCalisan(v) ? v.model : '');

const dolar = (n) => n.toLocaleString(aktifDil(), { maximumFractionDigits: 3 });
const fiyatli = (m) => !!m && m.girdi != null && m.cikti != null;
const ucretsiz = (m) => fiyatli(m) && !m.girdi && !m.cikti;

// What a model costs, or why that is not known, in one line. liste: undefined = being read, null = not readable.
export function modelNotu(calisan, model, liste) {
  if (calisan === 'codex') return T('Boş bırakırsan Codex, hesabın için kendi seçtiği modeli kullanır.');
  const para = calisan === 'openrouter' ? ` ${T('Her token gerçek para harcar.')}` : '';
  if (liste === undefined) return T('Model listesi alınıyor…') + para;
  if (!liste) return T('Model listesi alınamadı; model adını elle yazabilirsin.') + para;
  const m = liste.find((x) => x.model === model);
  if (!m) return T('Bu model artık listede yok; işleri başlamayabilir.');
  if (ucretsiz(m)) return T('Ücretsiz model. Sağlayıcısı günlük kullanımı sınırlayabilir.');
  if (!fiyatli(m)) return calisan === 'openrouter' ? T('Fiyatı bilinmiyor.') + para : '';
  return T('1 milyon token için: okuma {girdi} $, yazma {cikti} $ (gerçek para).', { girdi: dolar(m.girdi), cikti: dolar(m.cikti) });
}

// The list as groups by maker: [{ad, modeller: [{model, metin}]}]; secili is added when the list does not have it.
export function modelGruplari(liste, secili) {
  const hepsi = liste.some((m) => m.model === secili) ? liste : [{ model: secili, girdi: null, cikti: null }, ...liste];
  const gruplar = new Map();
  for (const m of hepsi) {
    const parca = m.model.split('/').slice(1);
    const ad = parca.length > 1 ? parca[0] : '';
    const metin = parca[parca.length - 1] + (ucretsiz(m) ? ` · ${T('ücretsiz')}` : fiyatli(m) ? ` · ${dolar(m.girdi)} $ / ${dolar(m.cikti)} $` : '');
    if (!gruplar.has(ad)) gruplar.set(ad, []);
    gruplar.get(ad).push({ model: m.model, metin });
  }
  return [...gruplar].map(([ad, modeller]) => ({ ad, modeller }));
}

// The model field of the chosen external coder: a list to choose from, or a text field when there is none (Codex, or
// the list could not be read). deger is changed in place.
export function modeliCiz(kap, { deger, liste, onek, degisti }) {
  const dis = disCalisan(deger);
  kap.hidden = !dis;
  if (!dis) { kap.replaceChildren(); return; }
  const varsayilan = (deger.varsayilan_modeller || {})[dis] || '';
  const simdi = () => secilenModel(deger) || varsayilan;
  const elle = dis === 'codex' || liste === null;
  const g = el(elle ? 'input' : 'select', 'input');
  g.id = `${onek}-model`;
  if (elle) {
    Object.assign(g, { type: 'text', placeholder: varsayilan, spellcheck: false, value: deger.model || '' }); // as typed, also a wrong name
    g.setAttribute('autocapitalize', 'off');
  } else {
    for (const grup of modelGruplari(liste || [], simdi())) {
      const ops = grup.modeller.map((m) => { const o = el('option', '', m.metin); o.value = m.model; return o; });
      if (!grup.ad) { g.append(...ops); continue; }
      const og = el('optgroup');
      og.label = grup.ad;
      og.append(...ops);
      g.append(og);
    }
    g.value = simdi();
    g.disabled = !liste; // while the list is being read
  }
  const l = el('label', 'ayar-etiket', T('{ad} modeli', { ad: isim(dis) }));
  l.htmlFor = g.id;
  const not = el('p', 'ayar-ipucu');
  not.id = `${g.id}-ipucu`;
  not.setAttribute('role', 'status');
  const h = el('p', 'ayar-hata');
  h.id = `${g.id}-hata`;
  h.hidden = true;
  g.setAttribute('aria-describedby', `${not.id} ${h.id}`);
  const yaz = () => { not.textContent = modelNotu(dis, simdi(), liste); };
  g.addEventListener(elle ? 'input' : 'change', () => { deger.model = g.value.trim(); yaz(); degisti(); });
  yaz();
  const alan = el('div', 'ayar-alan');
  alan.append(l, g, not, h, el('p', 'ayar-ipucu', T('Sıradaki işler eklendikleri modelle çalışır; değişiklik yeni işler içindir.')));
  kap.replaceChildren(alan);
}

// One check box per project. secili (an array) is changed in place.
export function projeleriCiz(kap, { projeler, secili, onek, degisti }) {
  if (!projeler.length) { kap.replaceChildren(el('p', 'ayar-ipucu', T('Önce bir proje ekle.'))); return; }
  kap.replaceChildren(...projeler.map((ad) => {
    const l = el('label', 'ayar-etiket ayar-secim');
    const box = el('input');
    box.type = 'checkbox';
    box.id = `${onek}-${ad}`;
    box.checked = secili.includes(ad);
    box.addEventListener('change', () => {
      const i = secili.indexOf(ad);
      if (box.checked && i < 0) secili.push(ad);
      if (!box.checked && i >= 0) secili.splice(i, 1);
      degisti();
    });
    l.append(box, el('span', '', ad));
    return l;
  }));
}

// The limits' fields: [{alan, etiket, ipucu}] (bin/ayarlar.py SINIRLAR) and the privacy lists (GIZLILIK).
export const SINIR_ALANLARI = [
  { alan: 'es_zamanli', etiket: N_('Aynı anda çalışan iş'), ipucu: N_('Bütün projelerde toplam.') },
  { alan: 'proje_basina', etiket: N_('Bir projede aynı anda'), ipucu: N_('1 önerilir: iki iş aynı dosyaları bozmaz.') },
  { alan: 'sirada', etiket: N_('Bir projede sırada bekleyen'), ipucu: N_('Dolunca yeni iş eklenmez.') },
  { alan: 'onay', etiket: N_('Onayını bekleyen kart'), ipucu: N_('Bu sayıya ulaşınca yeni kod işi başlamaz.') },
];
export const GIZLILIK_ALANLARI = [
  { alan: 'yasak_yollar', etiket: N_('Ofisin hiç girmeyeceği klasörler'), ipucu: N_('Her satıra bir klasör adı. Adı geçen her klasör, nerede olursa olsun kapalıdır.') },
  { alan: 'ozel_klasorler', etiket: N_('Obsidian\'daki özel klasörlerin'), ipucu: N_('Notların içinde ofisin okumayacağı klasörler.') },
  { alan: 'yasak_kelimeler', etiket: N_('Dosya adında geçerse kapalı olan kelimeler'), ipucu: N_('Ör. parola: adında bu kelime geçen dosyalar açılmaz.') },
];

export function sinirlariCiz(kap, { sinirlar, onek, degisti }) {
  kap.replaceChildren(...SINIR_ALANLARI.map((a) => {
    const s = sinirlar[a.alan] || {};
    const alan = el('div', 'ayar-alan');
    const l = el('label', 'ayar-etiket', T(a.etiket));
    const g = el('input', 'input ayar-sayi');
    Object.assign(g, { id: `${onek}-${a.alan}`, type: 'number', min: s.en_az, max: s.en_cok, step: 1, value: String(s.deger ?? '') });
    g.setAttribute('inputmode', 'numeric');
    l.htmlFor = g.id;
    g.addEventListener('input', degisti);
    const i = el('p', 'ayar-ipucu', T(a.ipucu));
    i.id = `${g.id}-ipucu`;
    const h = el('p', 'ayar-hata');
    h.id = `${g.id}-hata`;
    h.hidden = true;
    g.setAttribute('aria-describedby', `${i.id} ${h.id}`);
    alan.append(l, g, i, h);
    return alan;
  }));
}

export function gizliligiCiz(kap, { gizlilik, onek, degisti }) {
  kap.replaceChildren(...GIZLILIK_ALANLARI.map((a) => {
    const alan = el('div', 'ayar-alan');
    const l = el('label', 'ayar-etiket', T(a.etiket));
    const g = el('textarea', 'input');
    Object.assign(g, { id: `${onek}-${a.alan}`, rows: 3, spellcheck: false, value: (gizlilik[a.alan] || []).join('\n') });
    l.htmlFor = g.id;
    g.addEventListener('input', degisti);
    const i = el('p', 'ayar-ipucu', T(a.ipucu));
    i.id = `${g.id}-ipucu`;
    const h = el('p', 'ayar-hata');
    h.id = `${g.id}-hata`;
    h.hidden = true;
    g.setAttribute('aria-describedby', `${i.id} ${h.id}`);
    alan.append(l, g, i, h);
    return alan;
  }));
}

const satirlar = (v) => String(v || '').split(/\r?\n/).map((x) => x.trim()).filter(Boolean);
// What the drawn fields hold, as the server takes them (a number field left empty is sent as null: refused there).
export const sinirDegerleri = (onek) => Object.fromEntries(SINIR_ALANLARI.map(({ alan }) => {
  const v = document.getElementById(`${onek}-${alan}`).value.trim();
  return [alan, /^\d+$/.test(v) ? Number(v) : null];
}));
export const gizlilikDegerleri = (onek) => Object.fromEntries(GIZLILIK_ALANLARI.map(({ alan }) =>
  [alan, satirlar(document.getElementById(`${onek}-${alan}`).value)]));

// Shows the server's errors under their fields (`<onek>-<alan>-hata`); the ones without a field are returned.
export function alanHatalari(onek, alanlar, hatalar) {
  for (const alan of alanlar) {
    const p = document.getElementById(`${onek}-${alan}-hata`);
    const g = document.getElementById(`${onek}-${alan}`);
    if (p) { p.hidden = true; p.textContent = ''; }
    if (g) g.removeAttribute('aria-invalid');
  }
  let ilk = null;
  const kalan = [];
  for (const h of hatalar) {
    const p = document.getElementById(`${onek}-${h.alan}-hata`);
    const g = document.getElementById(`${onek}-${h.alan}`);
    if (!h.alan || !p) { kalan.push(h.metin); continue; }
    p.textContent = p.textContent ? `${p.textContent} ${h.metin}` : h.metin;
    p.hidden = false;
    if (g) { g.setAttribute('aria-invalid', 'true'); ilk = ilk || g; }
  }
  if (ilk) ilk.focus();
  return kalan;
}
