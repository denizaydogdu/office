// The job window (the owner, 2026-12-27: readable for a non-technical reader): what the job note holds as facts, a table of
// the request and folds for the details. Pure: gorevBolumleri, maddeler, ilkCumle, raporBolumleri, kullanimOrani; the
// rest builds DOM nodes with textContent / createElement only.
import { STATUS } from './names.js';
import { t as T, N_ } from './i18n.js';

// The brief's headings, new and old spelling (bin/names.py HEADINGS) -> its row; the order of the window.
const BOLUMLER = [
  { ad: 'hedef', baslik: N_('İstenen'), yazim: ['goal', 'hedef'] },
  { ad: 'neden', baslik: N_('Neden'), yazim: ['why', 'neden'] },
  { ad: 'kural', baslik: N_('Uyacağı kurallar'), yazim: ['constraints', 'kısıtlar'] },
  { ad: 'kapsam', baslik: N_('Yapmayacakları'), yazim: ['out of scope', 'kapsam dışı'] },
  { ad: 'baglam', baslik: N_('Ön bilgi'), yazim: ['context', 'bağlam'] },
  { ad: 'dosya', baslik: N_('Değişmesi beklenen dosyalar'), yazim: ['files to touch', 'dokunulacak dosyalar'] },
  { ad: 'kontrol', baslik: N_('Bitince ofisin çalıştıracağı kontrol'), yazim: ['check', 'kontrol'] },
  { ad: 'onceki', baslik: N_('Önceki deneme'), yazim: ['previous attempt', 'önceki deneme'] },
];
const TABLO = ['neden', 'kural', 'kapsam']; // always open; every other one is in the fold
const VARSAYIM = /^[#*\s]*(?:decisions and assumptions|verdiğim kararlar ve varsayımlar)[*:\s]*$/i;

// "### Goal\n\n…" -> [{ad, baslik, metin}] in the window's order; a heading it does not know keeps its own text and
// stays even with nothing under it (it may be the request); a text without headings is the request itself.
export function gorevBolumleri(gorev) {
  const out = [];
  let son = { ad: 'hedef', baslik: T('İstenen'), satirlar: [] };
  let kod = false; // inside a ``` block a "### " line is text
  for (const satir of String(gorev || '').split('\n')) {
    if (/^\s*```/.test(satir)) kod = !kod;
    const m = kod ? null : /^###\s+(.+?)\s*$/.exec(satir);
    if (!m) { son.satirlar.push(satir); continue; }
    out.push(son);
    const b = BOLUMLER.find((x) => x.yazim.includes(m[1].toLocaleLowerCase('tr-TR')) || x.yazim.includes(m[1].toLowerCase()));
    son = { ad: b ? b.ad : '', baslik: b ? T(b.baslik) : m[1], satirlar: [] };
  }
  out.push(son);
  const sira = (x) => { const i = BOLUMLER.findIndex((b) => b.ad === x.ad); return i < 0 ? BOLUMLER.length : i; };
  return out.map(({ ad, baslik, satirlar }) => ({ ad, baslik, metin: satirlar.join('\n').trim() }))
    .filter((x) => x.metin || !x.ad).sort((a, b) => sira(a) - sira(b));
}

// One paragraph as a list: "giriş: (1) …; (2) …" (numbered) or, with cumle, its sentences. null = leave it as it is.
export function maddeler(metin, cumle = false) {
  const s = String(metin || '').trim();
  if (!s || s.includes('\n')) return null;
  const parca = s.split(/\s*\((\d{1,2})\)\s+/);
  const no = parca.filter((_, i) => i % 2);
  if (no.length > 1 && no.every((n, i) => Number(n) === i + 1)) {
    return { giris: parca[0], sirali: true, liste: parca.filter((_, i) => i && !(i % 2)).map((x) => x.replace(/[;,]\s*$/, '')) };
  }
  const liste = cumle ? s.split(/(?<=[.;!?])\s+(?=[A-ZÇĞİÖŞÜ])/).map((x) => x.replace(/;$/, '')) : [];
  return liste.length > 1 ? { giris: '', sirali: false, liste } : null;
}

// [first sentence, the rest]: the first one is what the reader needs.
export function ilkCumle(metin) {
  const s = String(metin || '').trim();
  if (/^(?:[-*•]|\d{1,3}[.)])\s/.test(s)) return [s, '']; // a list stays whole
  const m = /^([^\n]+?[.!?])\s+(?=[A-ZÇĞİÖŞÜ])/.exec(s) || /^([^\n]+)\n/.exec(s);
  return m ? [m[1].trim(), s.slice(m[0].length).trim()] : [s, ''];
}

// The report's text and its "Decisions and assumptions" part (a code job's contract).
export function raporBolumleri(sonuc) {
  const satirlar = String(sonuc || '').split('\n');
  let kod = false; // inside a ``` block the heading is text
  const i = satirlar.findIndex((x) => {
    if (/^\s*```/.test(x)) kod = !kod;
    return !kod && VARSAYIM.test(x);
  });
  return i < 0 ? { metin: satirlar.join('\n').trim(), varsayim: '' }
    : { metin: satirlar.slice(0, i).join('\n').trim(), varsayim: satirlar.slice(i + 1).join('\n').trim() };
}

// How full the job's own cap is, in percent: the nearer of its usage and call limits; null without a limit.
export function kullanimOrani(t) {
  const oran = [[t.spent, t.budget], [t.calls, t.max_calls]].filter(([, sinir]) => Number(sinir) > 0)
    .map(([v, sinir]) => (Number(v) || 0) / Number(sinir) * 100);
  return oran.length ? Math.floor(Math.max(...oran)) : null;
}

function el(tag, cls, ...cocuk) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  e.append(...cocuk);
  return e;
}

// md(text) = the page's safe Markdown block.
function govde(metin, md, cumle) {
  const m = maddeler(metin, cumle);
  if (!m) return [md(metin)];
  const liste = el(m.sirali ? 'ol' : 'ul', 'is-liste', ...m.liste.map((x) => el('li', '', md(x))));
  return m.giris ? [md(m.giris), liste] : [liste];
}

function tablo(bolumler, md, cumle) {
  return el('dl', 'is-tablo', ...bolumler.map((b) => el('div', 'is-satir', el('dt', '', b.baslik),
    el('dd', '', ...(b.ad === 'kontrol' ? [el('pre', 'proof-text', b.metin)] : govde(b.metin, md, cumle && b.ad !== 'neden'))))));
}

export function katla(baslik, ...icerik) {
  return el('details', 'is-katla', el('summary', '', baslik), ...icerik);
}

function vurgulu(metin, md) {
  const [ilk, kalan] = ilkCumle(metin);
  const bas = md(ilk);
  bas.classList.add('is-ilk');
  return kalan ? [bas, ...govde(kalan, md)] : [bas];
}

// The three facts at the top. kim: who does it ('' = not known); sure / zaman: duration and its times; kullanim: tokens.
export function kutular({ kim, sure, zaman, kullanim, oran, bitti }) {
  const kutu = (baslik, deger, ...alt) => el('div', 'is-kutu', el('span', 'is-kutu-ad', baslik), el('strong', '', deger), ...alt);
  const out = [];
  if (kim) out.push(kutu(bitti ? T('Kim yaptı') : T('Kim yapıyor'), kim));
  out.push(kutu(T('Süre'), sure || '—', el('small', '', zaman)));
  if (kullanim || oran !== null) {
    const alt = [];
    if (oran !== null) {
      const dolu = el('div', 'usage-fill');
      dolu.style.width = `${Math.min(100, Math.max(oran, oran > 0 ? 2 : 0))}%`;
      alt.push(el('div', 'usage-track', dolu), el('small', '', T('Sınırın %{n} kadarı doldu', { n: oran })));
    }
    const k = kutu(T('Kullanım'), kullanim || '—', ...alt);
    if (oran !== null && oran >= 100) k.classList.add('is-dolu');
    out.push(k);
  }
  return el('div', 'is-kutular', ...out);
}

// The request: its first sentence large, the table, the rest of the brief folded.
export function istek(gorev, md) {
  const bolumler = gorevBolumleri(gorev);
  if (!bolumler.length) return [];
  const hedef = bolumler.filter((b) => b.ad === 'hedef');
  const acik = bolumler.filter((b) => TABLO.includes(b.ad));
  const diger = bolumler.filter((b) => b.ad !== 'hedef' && !TABLO.includes(b.ad));
  const out = [el('h3', '', T('Ne istendi?')), ...hedef.flatMap((b) => vurgulu(b.metin, md))];
  if (acik.length) out.push(tablo(acik, md, true));
  // with no request of its own the rest is the request: in sight, not in the fold
  if (diger.length) out.push(hedef.length ? katla(T('Çalışana verilen ek bilgiler'), tablo(diger, md)) : tablo(diger, md));
  return out;
}

const BEKLEYEN = { [STATUS.QUEUED]: N_('İş henüz başlamadı; sırasını bekliyor.'), [STATUS.CANCELLED]: N_('İş iptal edildi; sonuç yok.') };

// The result: the report, or why there is none yet. acik = the job is still open.
export function sonuc(t, acik, md) {
  const { metin, varsayim } = raporBolumleri(t.result);
  if (!metin && !varsayim) {
    const neden = BEKLEYEN[t.status] || (acik ? N_('İş sürüyor. Sonuç gelince burada göreceksin.') : N_('Sonuç yazılmamış.'));
    return el('section', 'is-sonuc is-bos', el('h3', '', T('Sonuç')), el('p', '', T(neden)));
  }
  const s = el('section', 'is-sonuc', el('h3', '', T('Sonuç')), ...(metin ? vurgulu(metin, md) : []));
  if (varsayim) s.append(katla(T('Çalışanın kendi verdiği kararlar'), md(varsayim)));
  return s;
}

// The server's title ends with its verdict ("… — deneme 1: geçti"); without a title the exit code tells.
export function kontrolGecti(k) {
  return k.title ? /:\s*(?:geçti|passed)\s*$/i.test(k.title) : String(k.exit_code) === '0';
}

// One run of the server's own Check: the outcome in a sentence, the command and its output folded.
export function kontrolKutusu(k) {
  const gecti = kontrolGecti(k);
  return el('div', `proof is-kontrol ${gecti ? 'is-gecti' : 'is-kaldi'}`,
    el('h3', '', gecti ? T('Ofis sonucu kendisi denedi: geçti') : T('Ofis sonucu kendisi denedi: geçmedi')),
    katla(T('Kontrolün ayrıntıları'), el('p', 'empty-note', k.title || T('Kontrol (kanıt)')),
      el('p', 'empty-note', T('Komut')), el('pre', 'proof-text', k.command || '—'),
      el('dl', 'meta-grid', el('dt', '', T('Çıkış kodu')), el('dd', '', k.exit_code || '—'),
        el('dt', '', T('Süre')), el('dd', '', k.duration || '—')),
      el('p', 'empty-note', T('Çıktının sonu')), el('pre', 'proof-text', k.output || T('(çıktı yok)'))));
}
