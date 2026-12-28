// The memberships, the first and second choice and the projects of the external coder: the parts the Settings tab
// (web/app.js) and the first-run setup page (web/setup.js) share. The rules live in bin/workers.py; the server is the
// judge. The caller keeps the values and draws a part again when another part changed it.
import { t as T, N_, aktifDil } from './i18n.js';

export const CLAUDE = 'claude';
export const YOK = 'yok';
export const PROGRAMLAR = [
  { ad: CLAUDE, isim: 'Claude', zorunlu: true, kur: 'https://code.claude.com/docs/en/setup', komut: 'claude',
    aciklama: N_('Zorunlu. CEO, müdürler ve hakem Claude aboneliğinle çalışır.') },
  { ad: 'codex', isim: 'Codex', kur: 'https://learn.chatgpt.com/docs/cli', komut: 'codex login',
    aciklama: N_('ChatGPT planınla çalışır; ek ücreti yoktur. İşleri yapabilir ve kodu denetler.') },
  { ad: 'opencode_go', isim: 'OpenCode Go', kur: 'https://opencode.ai/docs/go/', komut: 'opencode auth login',
    aciklama: N_('Ayrı, ücretli bir abonelik (gerçek para). İşleri yapabilir.') },
  { ad: 'openrouter', isim: 'OpenRouter', kur: 'https://opencode.ai/docs/', komut: 'opencode auth login openrouter',
    aciklama: N_('Gemini gibi birçok modeli tek anahtarla, OpenCode programı üzerinden çalıştırır. Her token gerçek para harcar; anahtarına OpenRouter\'da bir harcama sınırı koy.') },
];
const PLANLAMA = 'planning'; // a tier's key in office.json (bin/names.py); the setup page serves no names.js
const ISIMLER = Object.fromEntries(PROGRAMLAR.map((p) => [p.ad, p.isim]));
export const isim = (ad) => ISIMLER[ad] || String(ad || '');
const bilinen = (ad) => PROGRAMLAR.some((p) => p.ad === ad);
// A provider without a row of its own ("deepseek"): found through its login in OpenCode (bin/workers.py other).
const DIGER = N_('Kendi anahtarınla, OpenCode programı üzerinden çalışır. Ücreti sağlayıcı alır (gerçek para); onun sitesinde bir harcama sınırı koy.');
// What bills every token, or may: never a plan the owner already pays for (bin/workers.py per_token).
export const tokenBasina = (ad) => !!ad && ad !== YOK && ad !== CLAUDE && ad !== 'codex' && ad !== 'opencode_go';

// The other providers to show: those with a login here, and those ticked before whose login is gone. Learns their names.
export function digerSaglayicilar(programlar, uyelikler) {
  const bulunan = (programlar && programlar.saglayicilar) || {};
  for (const [ad, s] of Object.entries(bulunan)) if (!bilinen(ad) && s && s.isim) ISIMLER[ad] = s.isim;
  return [...new Set([...Object.keys(bulunan), ...Object.keys(uyelikler || {}).filter((ad) => uyelikler[ad])])]
    .filter((ad) => !bilinen(ad)).sort()
    .map((ad) => ({ ad, isim: isim(ad), diger: true, komut: `opencode auth login ${ad}`, kur: 'https://opencode.ai/docs/', aciklama: DIGER }));
}

// One other provider's state, as programDurumu gives it.
export function saglayiciDurumu(ad, programlar) {
  if (!programlar) return programDurumu(ad, null);
  if (!(programlar.opencode_go || {}).kurulu) return { ...programDurumu(ad, { kurulu: false }), kur: 'https://opencode.ai/docs/' };
  const s = (programlar.saglayicilar || {})[ad];
  if (s && s.eksik) return { ton: 'uyari', metin: T('Anahtardan başka bilgi de istiyor; ofis henüz çalıştıramıyor'), komut: '', kur: '' };
  if (s && s.anahtar) return { ton: 'ok', metin: T('Anahtar kayıtlı'), komut: '', kur: '' };
  return { ton: 'uyari', metin: s ? T('Hesapla giriş yapılmış; ofis yalnız anahtarla çalıştırabilir') : T('Anahtar yok'),
    komut: `opencode auth login ${ad}`, kur: '' };
}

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
  const diger = Object.keys(uyelikler || {}).filter((ad) => !bilinen(ad) && uyelikler[ad]).sort();
  return [...PROGRAMLAR.filter((p) => p.zorunlu || (uyelikler && uyelikler[p.ad])).map((p) => p.ad), ...diger]
    .map((ad) => ({ deger: ad, metin: isim(ad) }));
}

// The values after a membership or the first choice changed: a program without its membership leaves both places, and
// one of the two is always Claude. The rows of the table (katmanlar; the setup page has none) lose it too.
export function duzelt(v) {
  const var_ = (ad) => ad === CLAUDE || !!(v.uyelikler && v.uyelikler[ad]);
  const out = { ...v };
  if (!var_(out.birinci)) out.birinci = CLAUDE;
  if (out.birinci !== CLAUDE) out.ikinci = CLAUDE;
  else if (out.ikinci === CLAUDE || !var_(out.ikinci)) out.ikinci = YOK;
  if (v.katmanlar) {
    out.katmanlar = Object.fromEntries(Object.entries(v.katmanlar).map(([k, m]) => [k, !m || var_(satirCalisani(m)) ? m : '']));
  }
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

// Who does a row of the table: '' (follows the two choices), 'claude' or a program; the row holds a model id.
export const satirCalisani = (m) => (!m || m === CLAUDE ? m || '' : modelinCalisani(m));
// Every external program in use: of the two choices, then of the table.
export const disCalisanlar = (v) => [...new Set([disCalisan(v), ...Object.values(v.katmanlar || {}).map(satirCalisani)])]
  .filter((ad) => ad && ad !== CLAUDE);

// What the choice means, in one paragraph under the selects.
export function secimOzeti(v) {
  const ayri = Object.values(v.katmanlar || {}).some(Boolean) ? ` ${T('Aşağıdaki tabloda ayrı seçtiğin işler tabloya göre yapılır.')}` : '';
  return genelOzet(v) + ayri;
}
function genelOzet(v) {
  const dis = disCalisan(v);
  if (!dis) return disCalisanlar(v).length ? T('İşleri Claude yapar.') : T('Bütün işleri Claude yapar.');
  const ad = isim(dis);
  if (v.birinci === dis) {
    const plan = satirCalisani((v.katmanlar || {})[PLANLAMA]);
    return (plan && plan !== CLAUDE
      ? T('Seçtiğin projelerde okuma ve kod işlerini önce {ad} yapar. CEO, müdürler ve hakem yine Claude ile çalışır.', { ad })
      : T('Seçtiğin projelerde okuma ve kod işlerini önce {ad} yapar. CEO, planlama ve denetim yine Claude ile çalışır.', { ad }))
      + ' ' + (v.kendiliginden
        ? T('{ad} çalışamazsa ve klasöre bir şey yazmadıysa işi Claude devralır; yazdıysa önce sana sorulur.', { ad })
        : T('{ad} çalışamazsa iş durur ve sana sorulur.', { ad }));
  }
  return T('İşleri Claude yapar.') + ' ' + (v.kendiliginden
    ? tokenBasina(dis) ? T('{ad} her token için para aldığından kotada kendiliğinden devralmaz; yalnız sen istediğinde çalışır.', { ad })
      : T('Claude kotası ve yedeği dolunca, seçtiğin projelerde sıradaki işleri {ad} üstlenir.', { ad })
    : T('{ad} yalnız sen istediğinde çalışır.', { ad }));
}

// An external coder without a project never works: said wherever the choice and the projects are shown ('' = fine).
export function projesizUyarisi(v, secili) {
  const dis = disCalisanlar(v);
  return dis.length && !secili.length ? T('{ad} için hiç proje seçmedin; şimdilik hiçbir yerde çalışmaz.', { ad: dis.map(isim).join(', ') }) : '';
}

const el = (tag, cls, text) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
};

// The membership rows. uyelikler is changed in place; degisti() after each change. programlar: null while asking.
export function uyelikleriCiz(kap, { programlar, uyelikler, degisti, onek }) {
  const satirlar_ = [...PROGRAMLAR, ...digerSaglayicilar(programlar, uyelikler)].map((p) => {
    const d = p.diger ? saglayiciDurumu(p.ad, programlar) : programDurumu(p.ad, programlar && programlar[p.ad]);
    const row = el('div', 'uyelik');
    const label = el('label', 'uyelik-ad');
    const box = el('input');
    box.type = 'checkbox';
    box.id = `${onek}-uyelik-${p.ad}`;
    box.checked = p.zorunlu || uyelikler[p.ad] === true;
    box.disabled = !!p.zorunlu || (!!p.diger && d.ton !== 'ok' && !box.checked); // without a key it could never run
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
  });
  if (((programlar || {}).opencode_go || {}).kurulu) {
    const p = el('p', 'ayar-ipucu', T('Başka bir sağlayıcının anahtarı mı var? Terminal\'de şunu çalıştır, sonra Yeniden bak\'a bas:') + ' ');
    p.append(el('code', 'uyelik-komut', 'opencode auth login'));
    satirlar_.push(p);
  }
  kap.replaceChildren(...satirlar_);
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
  if (disCalisanlar(deger).length) {
    const l = el('label', 'ayar-etiket ayar-secim');
    const box = el('input');
    box.type = 'checkbox';
    box.id = `${onek}-kendiliginden`;
    box.checked = deger.kendiliginden === true;
    box.addEventListener('change', () => uygula(box.id, { kendiliginden: box.checked }));
    l.append(box, el('span', '', disCalisan(deger) ? T('1. seçenek çalışamayınca 2. seçenek kendiliğinden devralsın')
      : T('Tabloda seçtiğin program çalışamayınca işi Claude kendiliğinden devralsın')));
    parcalar.push(l);
  }
  const ozet = el('p', 'secim-ozet', secimOzeti(deger));
  ozet.setAttribute('role', 'status');
  parcalar.push(ozet);
  kap.replaceChildren(...parcalar);
}

// The external coder a model id belongs to (bin/workers.py coder_of).
export const modelinCalisani = (model) => {
  if (!model) return '';
  const ad = /^([a-z0-9][a-z0-9.-]*)\//.exec(model);
  return !ad || ad[1] === 'opencode' || ad[1] === 'opencode-go' ? 'opencode_go' : ad[1];
};
// The chosen model when it is the chosen program's, else '' (its default).
export const secilenModel = (v) => (v.model && modelinCalisani(v.model) === disCalisan(v) ? v.model : '');

const dolar = (n) => n.toLocaleString(aktifDil(), { maximumFractionDigits: 3 });
const fiyatli = (m) => !!m && m.girdi != null && m.cikti != null;
const ucretsiz = (m) => fiyatli(m) && !m.girdi && !m.cikti;

// What a model costs, or why that is not known, in one line. liste: undefined = being read, null = not readable.
export function modelNotu(calisan, model, liste) {
  if (calisan === 'codex') return T('Boş bırakırsan Codex, hesabın için kendi seçtiği modeli kullanır.');
  const para = tokenBasina(calisan) ? ` ${T('Her token gerçek para harcar.')}` : '';
  if (liste === undefined) return T('Model listesi alınıyor…') + para;
  if (!liste) return T('Model listesi alınamadı; model adını elle yazabilirsin.') + para;
  if (!model) return T('Listeden bir model seç.') + para;
  const m = liste.find((x) => x.model === model);
  if (!m) return T('Bu model artık listede yok; işleri başlamayabilir.');
  if (ucretsiz(m)) return T('Ücretsiz model. Sağlayıcısı günlük kullanımı sınırlayabilir.');
  if (!fiyatli(m)) return tokenBasina(calisan) ? T('Fiyatı bilinmiyor.') + para : '';
  return T('1 milyon token için: okuma {girdi} $, yazma {cikti} $ (gerçek para).', { girdi: dolar(m.girdi), cikti: dolar(m.cikti) });
}

// The list as groups by maker: [{ad, modeller: [{model, metin}]}]; secili is added when the list does not have it.
export function modelGruplari(liste, secili) {
  const hepsi = !secili || liste.some((m) => m.model === secili) ? liste : [{ model: secili, girdi: null, cikti: null }, ...liste];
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

// The model field of the chosen external coder. deger is changed in place.
export function modeliCiz(kap, { deger, liste, onek, degisti }) {
  const dis = disCalisan(deger);
  kap.hidden = !dis;
  if (!dis) { kap.replaceChildren(); return; }
  const varsayilan = (deger.varsayilan_modeller || {})[dis] || '';
  const alan = modelAlani({ dis, liste, id: `${onek}-model`, varsayilan, yazili: deger.model || '',
    simdi: () => secilenModel(deger) || varsayilan, sec: (m) => { deger.model = m; degisti(); } });
  alan.append(el('p', 'ayar-ipucu', T('Sıradaki işler eklendikleri modelle çalışır; değişiklik yeni işler içindir.')));
  kap.replaceChildren(alan);
}

// One program's model field: a list to choose from, or a text field when there is none (Codex, or the list could not be
// read). yazili: the text as typed, also a wrong name; simdi(): the model that counts now; sec(text) stores a choice.
function modelAlani({ dis, liste, id, varsayilan, yazili, simdi, sec }) {
  const elle = dis === 'codex' || liste === null;
  const g = el(elle ? 'input' : 'select', 'input');
  g.id = id;
  if (elle) {
    Object.assign(g, { type: 'text', placeholder: varsayilan, spellcheck: false, value: yazili });
    g.setAttribute('autocapitalize', 'off');
  } else {
    if (!simdi()) { const o = el('option', '', T('Model seç…')); o.value = ''; g.append(o); } // no default for this provider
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
  g.addEventListener(elle ? 'input' : 'change', () => { sec(g.value.trim()); yaz(); });
  yaz();
  const alan = el('div', 'ayar-alan');
  alan.append(l, g, not, h);
  return alan;
}

// The table "Hangi işi kim yapsın?": one row per kind of task (bin/workers.py TIERS).
export const KATMANLAR = [
  { ad: PLANLAMA, isim: N_('Planlama'), aciklama: N_('Büyük bir işi adımlara ve parçalara böler. Yalnız okur ve planı yazar; dosyalara dokunmaz.') },
  { ad: 'code', isim: N_('Kod'), aciklama: N_('Kod yazar, hata düzeltir, dosyaları değiştirir.') },
  { ad: 'general', isim: N_('Araştırma ve özet'), aciklama: N_('Okur, araştırır, karşılaştırır ve sonucu özetler.') },
  { ad: 'easy', isim: N_('Basit işler'), aciklama: N_('Bir testi çalıştırmak ya da bir durumu bildirmek gibi kısa işleri yapar.') },
];
// Who does a kind of task while its row chooses nobody: planning is Claude's, the rest follows the first choice.
export const varsayilanCalisan = (v, katman) => (katman !== PLANLAMA && v.birinci !== CLAUDE
  && (v.genel_katmanlar || []).includes(katman) ? v.birinci : CLAUDE);
// A model as typed into a row -> what is stored: the row's program is known only from the model's name, so it always
// carries that program's prefix. Empty: the program's default, or just "<program>/" (the server asks for a model).
export function satirModeli(dis, yazilan, varsayilan) {
  const on = dis === 'opencode_go' ? 'opencode-go/' : `${dis}/`;
  if (!yazilan) return varsayilan || on;
  return yazilan.includes('/') && modelinCalisani(yazilan) === dis ? yazilan : on + yazilan;
}

// deger.katmanlar is changed in place; listeler(program) gives its model list as modeliCiz takes it. yalniz: only the
// rows of this program are drawn again (its list has arrived).
export function katmanlariCiz(kap, { deger, listeler, onek, degisti, yalniz }) {
  if (kap.children.length !== KATMANLAR.length) kap.replaceChildren(...KATMANLAR.map(() => el('div', 'katman')));
  KATMANLAR.forEach((k, i) => {
    const satir = kap.children[i];
    const id = `${onek}-katman-${k.ad}`;
    const varsayilanlar = deger.varsayilan_modeller || {};
    const ciz = () => {
      const model = deger.katmanlar[k.ad] || '';
      const kim = satirCalisani(model);
      const ad_ = { ad: isim(varsayilanCalisan(deger, k.ad)) };
      const secenek = [{ deger: '', metin: k.ad === PLANLAMA ? T('Varsayılan ({ad})', ad_) : T('Yukarıdaki seçime göre ({ad})', ad_) },
        ...secenekler(deger.uyelikler)];
      const alan = secim(id, T(k.isim), secenek, kim, (ad) => {
        deger.katmanlar[k.ad] = !ad || ad === CLAUDE ? ad : satirModeli(ad, '', varsayilanlar[ad]);
        degisti(); // may read a model list first
        ciz();
        document.getElementById(id).focus();
      });
      const not = el('p', 'ayar-ipucu', T(k.aciklama));
      not.id = `${id}-ipucu`;
      const h = el('p', 'ayar-hata');
      h.id = `${id}-hata`;
      h.hidden = true;
      alan.querySelector('select').setAttribute('aria-describedby', `${not.id} ${h.id}`);
      alan.append(not, h);
      satir.replaceChildren(alan);
      if (!kim || kim === CLAUDE) return;
      satir.append(modelAlani({ dis: kim, liste: listeler(kim), id: `${id}-model`, varsayilan: varsayilanlar[kim] || '',
        yazili: model.endsWith('/') ? '' : model, simdi: () => (deger.katmanlar[k.ad].endsWith('/') ? '' : deger.katmanlar[k.ad]),
        sec: (m) => { deger.katmanlar[k.ad] = satirModeli(kim, m, varsayilanlar[kim]); degisti(); } }));
    };
    if (!yalniz || satirCalisani(deger.katmanlar[k.ad]) === yalniz) ciz();
  });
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
  { alan: 'es_zamanli', etiket: N_('Aynı anda çalışan iş'), ipucu: N_("Ofiste aynı anda en çok kaç iş yürüsün, bütün projeler toplam. Fazlası sırada bekler, yer açılınca kendiliğinden başlar. Artırırsan işler daha çabuk biter ama Claude kullanım sınırın da daha çabuk dolar ve bilgisayar yorulur.") },
  { alan: 'proje_basina', etiket: N_('Bir projede aynı anda'), ipucu: N_("Aynı projede kaç iş yan yana çalışsın. 1 ise işler sırayla yapılır: biri bitmeden öbürü başlamaz. 2 ya da fazlasında iki iş aynı dosyayı aynı anda değiştirip birbirinin yaptığını bozabilir; emin değilsen 1 bırak. Senden cevap bekleyen iş de sayılır.") },
  { alan: 'sirada', etiket: N_('Bir projede sırada bekleyen'), ipucu: N_("Bir projede başlamayı bekleyen en çok kaç iş birikebilir. Dolunca ofis o projeye yeni iş almaz; sıradakilerden biri başlayınca yer açılır. Çok sayıda işin farkında olmadan birikmesini önler.") },
  { alan: 'onay', etiket: N_('Onayını bekleyen kart'), ipucu: N_("Bir kod işi bitince ofis sana bir onay kartı açar: ne değişti, nasıl denendi. Bu kadar kart cevabını beklerken yeni kod işi başlamaz; araştırma gibi öbür işler sürer. Sen bakmadan üst üste kod değişikliği yığılmasını önler.") },
];
export const GIZLILIK_ALANLARI = [
  { alan: 'yasak_yollar', etiket: N_('Ofisin hiç girmeyeceği klasörler'), ipucu: N_("Ofisin görmesini istemediğin projeler ya da klasörler, ör. işyerinin kodu. Seçtiğin klasör içindekilerle birlikte kapanır; bu yüzden projelerinin hepsini tutan klasörü (ör. Dev) ya da ofisin çalışacağı bir projeyi ekleme. Listeye klasörün yalnız adı girer: isyeri eklersen bilgisayarın neresinde olursa olsun isyeri ve isyeri-eski gibi klasörler kapanır. Büyük küçük harf fark etmez. Yoksa boş bırak.") },
  { alan: 'ozel_klasorler', etiket: N_('Notlarının içindeki özel klasörler'), ipucu: N_("Yalnız not klasörlerin için, ör. Aile ya da Sağlık: ofis bunların içindeki notları okumaz. Kod ve proje klasörlerini buraya değil, üstteki listeye ekle. Ofisin kendi not klasörünü ekleme; ofis oraya yazar. Yoksa boş bırak.") },
  { alan: 'yasak_kelimeler', etiket: N_('Dosya adında geçerse kapalı olan kelimeler'), ipucu: N_("Ofis, adında işaretli kelimelerden biri geçen dosya ve klasörleri açmaz; ör. Parola işaretliyse parolalar.txt kapalıdır. Her kutunun altında hangi yazılışları kapattığı görünür. Dosyanın içindeki yazıya değil adına bakılır. İlk dördü şifre dosyalarını korur, işaretli kalsın. Kelime adın bir parçası olsa da yeter: projende geçen bir kelimeyi işaretlersen ofis o dosyalarda çalışamaz, ör. cüzdan uygulaması yazıyorsan Cüzdan'ı işaretleme.") },
];

// The words offered as boxes: one box = every spelling of the word. The first four are the defaults (office.example.json);
// what the owner types goes into the field below them.
export const KELIME_KUTULARI = [
  { ad: N_('Şifre'), kelimeler: ['sifre', 'şifre'] },
  { ad: N_('Parola'), kelimeler: ['parola'] },
  { ad: N_('Password'), kelimeler: ['password', 'passwd'] },
  { ad: N_('Keychain (Anahtar Zinciri)'), kelimeler: ['keychain'] },
  { ad: N_('Credential (giriş bilgisi)'), kelimeler: ['credential'] },
  { ad: N_('Secret (gizli anahtar)'), kelimeler: ['secret'] },
  { ad: N_('API anahtarı'), kelimeler: ['api_key', 'api-key', 'apikey'] },
  { ad: N_('SSH anahtarı'), kelimeler: ['id_rsa', 'id_ed25519'] },
  { ad: N_('Cüzdan'), kelimeler: ['cüzdan', 'cuzdan', 'wallet'] },
  { ad: N_('Banka'), kelimeler: ['banka'] },
  { ad: N_('Maaş ve bordro'), kelimeler: ['maaş', 'maas', 'bordro', 'payroll'] },
  { ad: N_('Pasaport'), kelimeler: ['pasaport', 'passport'] },
];
// The list's words as {kutular: [ticked?], kendi: [the words no ticked box holds]}, and back.
export function kelimeleriAyir(liste) {
  const kutular = KELIME_KUTULARI.map((k) => k.kelimeler.every((x) => liste.includes(x)));
  const kutuda = new Set(KELIME_KUTULARI.flatMap((k, i) => (kutular[i] ? k.kelimeler : [])));
  return { kutular, kendi: liste.filter((x) => !kutuda.has(x)) };
}
export const kelimeleriBirlestir = (kutular, kendi) =>
  [...new Set([...KELIME_KUTULARI.flatMap((k, i) => (kutular[i] ? k.kelimeler : [])), ...kendi])];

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
    const aralik = s.en_cok ? ` ${T('{en_az} ile {en_cok} arasında olabilir.', { en_az: s.en_az, en_cok: s.en_cok })}` : '';
    const i = el('p', 'ayar-ipucu', T(a.ipucu) + aralik);
    i.id = `${g.id}-ipucu`;
    const h = el('p', 'ayar-hata');
    h.id = `${g.id}-hata`;
    h.hidden = true;
    g.setAttribute('aria-describedby', `${i.id} ${h.id}`);
    alan.append(l, g, i, h);
    return alan;
  }));
}

// One list as removable labels (`<field id>-liste`), with the field g below them that adds a name (Enter or "Ekle").
function etiketAlani(g, adlar, degisti) {
  const liste = el('ul', 'etiketler');
  liste.id = `${g.id}-liste`;
  const ciz = (ad) => {
    const li = el('li', 'etiket');
    li.dataset.ad = ad;
    const x = el('button', 'etiket-sil', '×');
    x.type = 'button';
    x.title = T('Kaldır');
    x.setAttribute('aria-label', `${ad}: ${T('Kaldır')}`);
    x.addEventListener('click', () => {
      li.remove();
      if (g.value.trim() === ad) g.value = ''; // the same name still typed below would come back on save
      g.focus();
      degisti();
    });
    li.append(el('span', '', ad), x);
    return li;
  };
  const ekle = (yeni) => {
    const var_ = new Set([...liste.children].map((li) => li.dataset.ad));
    liste.append(...[...new Set(yeni)].filter((ad) => !var_.has(ad)).map(ciz));
    g.removeAttribute('aria-invalid');
    degisti();
  };
  const yazilani = () => { const yeni = satirlar(g.value); g.value = ''; if (yeni.length) ekle(yeni); g.focus(); };
  g.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); yazilani(); } });
  g.addEventListener('paste', (e) => { // a pasted list: every line is its own label
    const yeni = satirlar(e.clipboardData && e.clipboardData.getData('text'));
    if (yeni.length > 1) { e.preventDefault(); ekle(yeni); }
  });
  const b = el('button', 'btn btn-soft', T('Ekle'));
  b.type = 'button';
  b.addEventListener('click', yazilani);
  const satir = el('div', 'etiket-ekle');
  satir.append(g, b);
  liste.append(...adlar.map(ciz));
  return { liste, satir, ekle };
}
// sec(alan, {g, ekle, b}): the setup page's "Klasörleri seç…" button beside the two folder lists (none without it).
export function gizliligiCiz(kap, { gizlilik, onek, degisti, sec }) {
  kap.replaceChildren(...GIZLILIK_ALANLARI.map((a) => {
    const kelime = a.alan === 'yasak_kelimeler';
    const alan = el(kelime ? 'fieldset' : 'div', kelime ? 'ayar-alan secim-projeler' : 'ayar-alan');
    const ayri = kelime ? kelimeleriAyir(gizlilik[a.alan] || []) : null;
    const l = el('label', 'ayar-etiket', kelime ? T('Kendi kelimelerin') : T(a.etiket));
    const g = el('input', 'input'); // no maxLength: a cut name would be a wrong rule; the server refuses a long one
    Object.assign(g, { id: `${onek}-${a.alan}`, type: 'text', spellcheck: false, autocomplete: 'off',
      placeholder: kelime ? T('Kelime yaz') : T('Klasör adı yaz') });
    l.htmlFor = g.id;
    g.addEventListener('input', degisti);
    const { liste: etiketler, satir, ekle } = etiketAlani(g, ayri ? ayri.kendi : gizlilik[a.alan] || [], degisti);
    const i = el('p', 'ayar-ipucu', T(a.ipucu));
    i.id = `${g.id}-ipucu`;
    const h = el('p', 'ayar-hata');
    h.id = `${g.id}-hata`;
    h.hidden = true;
    g.setAttribute('aria-describedby', `${i.id} ${h.id}`);
    if (kelime) {
      const liste = el('div', 'secim-liste kelime-kutulari');
      liste.append(...KELIME_KUTULARI.map((k, n) => {
        const kutu = el('label', 'ayar-etiket ayar-secim');
        const b = el('input');
        Object.assign(b, { type: 'checkbox', id: `${onek}-kelime-${n}`, checked: ayri.kutular[n] });
        b.addEventListener('change', degisti);
        const ad = el('span', '', T(k.ad));
        ad.append(el('span', 'kelime-yazimlari', k.kelimeler.join(', ')));
        kutu.append(b, ad);
        return kutu;
      }));
      const n = el('p', 'ayar-ipucu', T("Yukarıdaki kutularda olmayan bir kelimeyi buraya ekle, ör. bir müşterinin ya da gizli bir işin adı. acme eklersen ofis, adında acme geçen dosya ve klasörleri açmaz (acme-teklif.pdf gibi). Kelimeyi yaz, Ekle'ye bas; silmek için yanındaki çarpıya bas. Kısa ve sık geçen kelimeler ekleme: not yazarsan notlar.md de kapanır. Zorunlu değil, boş kalabilir."));
      n.id = `${g.id}-kendi-ipucu`;
      g.setAttribute('aria-describedby', `${n.id} ${h.id}`);
      alan.setAttribute('aria-describedby', i.id);
      alan.append(el('legend', 'ayar-etiket', T(a.etiket)), i, liste, l, etiketler, satir, n, h);
      return alan;
    }
    alan.append(l, etiketler, satir);
    if (sec) {
      const b = el('button', 'btn btn-soft', T('Klasörleri seç…'));
      b.type = 'button';
      b.dataset.klasorler = a.alan;
      b.setAttribute('aria-label', `${T(a.etiket)}: ${T('Klasörleri seç…')}`);
      b.addEventListener('click', () => sec(a.alan, { g, ekle, b }));
      satir.append(b);
    }
    const n = el('p', 'ayar-ipucu', sec
      ? T("Klasörleri seç…'e basınca bilgisayarının klasör penceresi açılır; birden fazla klasör için ⌘ tuşunu basılı tutarak tıkla. Adı kendin yazıp Ekle'ye de basabilirsin. Silmek için adın yanındaki çarpıya bas.")
      : T("Klasörün adını yazıp Ekle'ye bas. Silmek için adın yanındaki çarpıya bas."));
    alan.append(i, n, h);
    return alan;
  }));
}

const satirlar = (v) => String(v || '').split(/\r?\n/).map((x) => x.trim()).filter(Boolean);
// What the drawn fields hold, as the server takes them (a number field left empty is sent as null: refused there).
export const sinirDegerleri = (onek) => Object.fromEntries(SINIR_ALANLARI.map(({ alan }) => {
  const v = document.getElementById(`${onek}-${alan}`).value.trim();
  return [alan, /^\d+$/.test(v) ? Number(v) : null];
}));
export const gizlilikDegerleri = (onek) => Object.fromEntries(GIZLILIK_ALANLARI.map(({ alan }) => {
  const g = document.getElementById(`${onek}-${alan}`); // a name typed but not added yet counts too
  const yazilan = [...new Set([...[...document.getElementById(`${g.id}-liste`).children].map((li) => li.dataset.ad), ...satirlar(g.value)])];
  return [alan, alan === 'yasak_kelimeler'
    ? kelimeleriBirlestir(KELIME_KUTULARI.map((_, n) => document.getElementById(`${onek}-kelime-${n}`).checked), yazilan) : yazilan];
}));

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
