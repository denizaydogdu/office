// The owner's Claude plan usage limits in the top bar (owner decision 2026-11-14; /api/state.limitler from bin/limitler.py).
// Pure helper, tested with node in test/test_limitler.py. The page writes its result with textContent only.
import { t as T, N_ } from './i18n.js';

export const LIMIT_UYARI = 80;   // amber from here
export const LIMIT_KRITIK = 95;  // red from here

function yuzde(p) {
  return p && !p.gecti && Number.isFinite(p.yuzde) ? Math.max(0, Math.min(100, Math.round(p.yuzde))) : null;
}

// The pill of every plan that tells its limits (diger: /api/state.limitler_diger, bin/plan_usage.py). It says what is
// measured, a subscription and which window (the owner, 2026-12-27: "API mi haftalık mı belli değil"): Claude alone
// "Abonelik: Claude haftalık %51 · 5 saatlik %12"; with a second plan each one its fullest window, the tooltip the rest.
export function limitPill(l, diger = []) {
  const planlar = [];
  for (const d of Array.isArray(diger) ? diger : []) {
    const ad = d && typeof d === 'object' ? metin(d.ad, 30) : '';
    const p = ad ? claudePill(d) : { gizli: true };
    if (!p.gizli) planlar.push({ ...p, ad, ipucu: T('{ad} kullanım sınırı: {metin}', { ad, metin: metin(d.metin, 300) }) });
  }
  const c = claudePill(l);
  if (!planlar.length) return c.gizli ? c : { ...c, metin: T('Abonelik: {metin}', { metin: `Claude ${c.metin}` }) };
  if (!c.gizli) planlar.unshift({ ...c, ad: 'Claude' });
  return {
    gizli: false,
    metin: T('Abonelik: {metin}', { metin: planlar.map((p) => (p.enYuksek === null ? T('{etiket} sıfırlandı', { etiket: p.ad })
      : `${p.ad} ${p.enDolu}`)).join(' · ') }),
    ton: ['kritik', 'uyari'].find((t) => planlar.some((p) => p.ton === t)) || '',
    ipucu: planlar.map((p) => p.ipucu).join('\n'),
  };
}

// {gizli, metin, ton ('' | 'uyari' | 'kritik'), ipucu} of one plan — hidden when there is no data at all.
function claudePill(l) {
  if (!l || typeof l !== 'object') return { gizli: true, metin: '', ton: '', ipucu: '' };
  const parts = [];
  let enYuksek = null;
  let enDolu = '';
  for (const [ad, kaynak] of [['haftalik', N_('haftalık')], ['bes_saat', N_('5 saatlik')]]) {
    const p = l[ad];
    if (!p || typeof p !== 'object') continue;
    const etiket = T(kaynak);
    const y = yuzde(p);
    if (y === null) { if (p.gecti) parts.push(T('{etiket} sıfırlandı', { etiket })); continue; }
    parts.push(T('{etiket} %{y}', { etiket, y }));
    if (enYuksek === null || y > enYuksek) { enYuksek = y; enDolu = parts[parts.length - 1]; }
  }
  if (!parts.length) return { gizli: true, metin: '', ton: '', ipucu: '' };
  const ton = enYuksek === null ? '' : enYuksek >= LIMIT_KRITIK ? 'kritik' : enYuksek >= LIMIT_UYARI ? 'uyari' : '';
  const ipucu = (typeof l.metin === 'string' && l.metin ? T('Claude kullanım sınırı: {metin}', { metin: l.metin })
    : T('Claude kullanım sınırı'))
    + (l.eski ? ' ' + T('(son ölçüm eski: değerler bir Claude oturumu açılınca yenilenir)') : '');
  return { gizli: false, metin: parts.join(' · '), ton, ipucu, enYuksek, enDolu };
}

// The popup under the pill (owner decision 2026-11-16; GET /api/kullanim from bin/kullanim.py): each window's percentage with a
// bar, its reset time and when it was measured, and "En çok kullananlar" of the chosen window (sekme: 'bes_saat' |
// 'haftalik'). The server writes every Turkish usage text (tokens first, "API karşılığı ~$x"); this only checks the
// shapes and picks what to show. durum: '' | 'yukleniyor' | 'hata'. The page writes the result with textContent only.
const SEKMELER = ['bes_saat', 'haftalik'];
const metin = (v, n = 200) => (typeof v === 'string' ? v.slice(0, n) : '');

function satirGorunumu(r) {
  if (!r || typeof r !== 'object') return null;
  const ad = metin(r.ad, 160);
  if (!ad) return null;
  return { ad, metin: metin(r.metin, 120), cikti: metin(r.cikti_metni, 60),
    fiyatEksik: r.fiyat_eksik === true, tur: metin(r.tur, 20) };
}

function pencereleriOku(lim) {
  const pencereler = [];
  for (const p of Array.isArray(lim && lim.pencereler) ? lim.pencereler : []) {
    if (!p || typeof p !== 'object') continue;
    const y = yuzde(p);
    pencereler.push({
      etiket: metin(p.etiket, 30) || T('Sınır'),
      yuzdeMetni: y !== null ? T('%{y}', { y }) : p.gecti ? T('sıfırlandı') : T('bilinmiyor'),
      genislik: y ?? 0,
      ton: y === null ? '' : y >= LIMIT_KRITIK ? 'kritik' : y >= LIMIT_UYARI ? 'uyari' : '',
      yenilenir: metin(p.yenilenir, 80),
      kalan: metin(p.kalan, 40),
    });
  }
  const olcum = lim ? [metin(lim.olculdu, 60), lim.eski ? metin(lim.eski_aciklama, 160) : ''].filter(Boolean).join(' · ') : '';
  return { pencereler, olcum };
}

export function kullanimGorunumu(data, sekme, durum = '') {
  const d = data && typeof data === 'object' ? data : {};
  const s = SEKMELER.includes(sekme) ? sekme : 'bes_saat';
  const lim = d.limitler && typeof d.limitler === 'object' ? d.limitler : null;
  const { pencereler, olcum } = pencereleriOku(lim);
  const liste = (v) => (Array.isArray(v) ? v : []).filter((p) => p && typeof p === 'object' && metin(p.ad, 40));
  // the plans besides Claude's, and the programs that only tell what was used (bin/plan_usage.py)
  const planlar = liste(d.planlar).map((p) => ({ ad: metin(p.ad, 40), ...pencereleriOku(p) })).filter((p) => p.pencereler.length);
  const programlar = liste(d.programlar).map((p) => ({ ad: metin(p.ad, 40), metin: metin(p.metin, 120) }));
  const dag = d.dagilim && typeof d.dagilim === 'object' ? d.dagilim[s] : null;
  const satirlar = (Array.isArray(dag && dag.satirlar) ? dag.satirlar : []).map(satirGorunumu).filter(Boolean);
  const toplam = dag ? satirGorunumu(dag.toplam) : null;
  let bos = '';
  if (durum === 'yukleniyor' && !dag) bos = T('Yükleniyor…');
  else if (durum === 'hata' && !dag) bos = T('Kullanım dökümü alınamadı.');
  else if (!satirlar.length) bos = T('Bu aralıkta kayıtlı kullanım yok.');
  return {
    pencereler,
    sinirYok: !pencereler.length && !(durum && !data) ? T('Sınır bilgisi yok: bir Claude oturumu açılınca gelir.') : '',
    olcum,
    planlar,
    programlar,
    sekme: s,
    aralik: dag ? metin(dag.aralik, 80) : '',
    satirlar,
    toplam: satirlar.length ? toplam : null,
    fiyatNotu: satirlar.some((r) => r.fiyatEksik) ? T('Bazı çağrıların fiyatı bilinmiyor; API karşılığı onlarsız hesaplandı.') : '',
    bos,
    not: metin(d.not, 300),
  };
}
