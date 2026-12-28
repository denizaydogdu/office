// The guided tours: the office's first opening shows what is where, the Settings tab's first opening its sections. One
// place at a time is lit, with a card beside it. Both can be skipped and started again (the menu's "Ofis turu", the
// Settings tab's "Turu göster"). The page tells which places exist: a step whose place is hidden is left out.
import { t as T } from './i18n.js';

// {hedef: CSS selector ("" = the middle of the page), baslik, metin, liste: [[name, what]], menu: opens the left menu,
//  ornek: true shows a sample question card in the place's stead while the office asks nothing}
export function ofisTuru(ad) {
  return [
    { hedef: '', baslik: ad ? T('Ofisine hoş geldin, {ad}', { ad }) : T('Ofisine hoş geldin'),
      metin: T('Nerede ne olduğunu kısaca gösterelim. Bir dakika sürer; istersen sonra soldaki menüden "Ofis turu" ile de açabilirsin.') },
    { hedef: '#open-chat-top', baslik: T('Her şey buradan başlar: CEO ile sohbet'),
      metin: T('Ne istediğini kendi cümlelerinle yaz, ör. "blog projesinde giriş hatasını düzelt". CEO işi uygun çalışana verir, bitince sonucu yine burada anlatır.') },
    { hedef: '#side', ornek: true, baslik: T('Sana sorulan sorular'),
      metin: T('Ofis bir kararını beklediğinde sorusu burada, sağda bir kart olarak çıkar. Bir seçeneğe bas ya da cevabını yazıp Cevapla\'ya bas. O iş sen cevaplayana kadar bekler. Soru yokken bu bölüm görünmez.') },
    { hedef: '#live-pill', baslik: T('Şu an kim çalışıyor'),
      metin: T('Burada o an süren işleri görürsün. Basınca çalışanların listesi açılır.') },
    { hedef: '#limit-pill', baslik: T('Kullanımın'),
      metin: T('Üyeliklerinin ne kadarını kullandığını gösterir; Claude ve Codex için yüzde yazar. Basınca ayrıntısı ve OpenCode gibi diğer programlarda kullandığın miktar açılır. Claude dolarsa onun işleri sınır yenilenene kadar bekler. CEO her zaman Claude ile çalışır.') },
    { hedef: '#kredi-pill', baslik: T('API kredin'),
      metin: T('API kredisini açtığın için kalan bakiyen burada tahminî olarak görünür. Bu gerçek paradır, Claude aboneliğinden ayrıdır.') },
    { hedef: '#scene', baslik: T('Ofisin canlı görünümü'),
      metin: T('Yeşil etiketli çalışan o an gerçekten iş başındadır. Bir çalışana ya da odaya tıklarsan ne yaptığını görürsün. Sol alttaki düğmelerle yaklaşıp döndürebilirsin.') },
    { hedef: '#menu', menu: true, baslik: T('Bütün bölümler bu menüde'), metin: T('Sol üstteki ☰ düğmesiyle açılır.'), liste: [
      [T('Kararlar'), T('cevabını bekleyen sorular')],
      [T('İşler'), T('bütün işler ve durumları')],
      [T('Raporlar'), T('biten işlerin özetleri')],
      [T('Kalite'), T('hangi çalışan ne kadar iyi iş çıkarıyor')],
      [T('Zamanlanmış'), T('belirli saatte kendiliğinden başlayan işler')],
      [T('Stüdyo'), T('projelerin için hazırlanan videolar')],
      [T('Son olanlar'), T('ofiste az önce neler oldu')],
      [T('Ayarlar'), T('projeler, üyelikler, sınırlar, gizlilik')]] },
    { hedef: '#menu .tab-ayarlar', menu: true, baslik: T('Ayarlar'),
      metin: T('Proje eklemek ve ofisin giremeyeceği klasörleri seçmek için buraya gir. İlk açtığında orada da kısa bir tur göreceksin.') },
    { hedef: '#guven-cip', baslik: T('Son bir adım kaldı'),
      metin: T('Claude bazı klasörlerde çalışmak için senin onayını bekliyor. Tur bitince bu uyarıya, sonra klasörün yanındaki düğmeye bas.') },
  ];
}

const bolum = (id) => `section[aria-labelledby="${id}"]`;
export function ayarlarTuru() {
  return [
    { hedef: '', baslik: T('Ayarlar\'da ne nerede?'),
      metin: T('Bölümler alt alta durur. Her bölümün kendi Kaydet düğmesi vardır: bir şeyi değiştirince o bölümdeki Kaydet\'e bas.') },
    { hedef: bolum('ayar-genel-baslik'), baslik: T('Genel'), metin: T('Ofisin adı, senin adın ve sayfanın dili.') },
    { hedef: bolum('ayar-w-baslik'), baslik: T('Üyelikler ve çalışanlar'),
      metin: T('Hangi üyeliklerin var, işleri önce kim yapsın, o çalışamazsa kim devralsın: burada seçersin. Bıraktığın bir üyeliğin işaretini de buradan kaldır.') },
    { hedef: bolum('ayar-api-baslik'), baslik: T('Ödeme'),
      metin: T('Claude\'un yaptığı işler normalde Claude aboneliğinden gider. API kredisi ise gerçek paradır; açarsan burada harcama sınırı da koyabilirsin. Kullanmıyorsan bu bölüme dokunma.') },
    { hedef: bolum('ayar-projeler-baslik'), baslik: T('Projeler'),
      metin: T('Ofisin çalışacağı projeler. Yeni proje eklemek, klasörünü ya da kurallarını değiştirmek için burayı kullan.') },
    { hedef: bolum('ayar-sinir-baslik'), baslik: T('Sınırlar'),
      metin: T('Aynı anda kaç iş çalışsın, kaçı sırada beklesin. Emin değilsen önerilen sayıları bırak.') },
    { hedef: bolum('ayar-gizli-baslik'), baslik: T('Gizlilik'),
      metin: T('Ofisin hiç girmeyeceği klasörler, okumayacağı özel notlar ve kapalı kelimeler. İşyerinin kodu ya da özel notların varsa önce burayı doldur.') },
    { hedef: bolum('ayar-notion-baslik'), baslik: T('Notion\'a kopya'),
      metin: T('İstersen raporların ve kararların bir kopyası Notion sayfana gider. Kullanmıyorsan kapalı bırak.') },
    { hedef: bolum('ayar-studyo-baslik'), baslik: T('Video stüdyosu profilleri'),
      metin: T('Bir projen için video hazırlatmak istersen önce burada profilini doldur. Videolar gerçek parayla üretilir.') },
  ];
}

const BOSLUK = 12;
// Where the card goes: below, above, right or left of the lit place, the first that fits; else the bottom right corner.
export function kartYeri(isik, kart, ekran) {
  const sinirla = (x, en) => Math.max(BOSLUK, Math.min(x, en - BOSLUK));
  const sol = sinirla(isik.left + isik.width / 2 - kart.width / 2, ekran.width - kart.width);
  const ust = sinirla(isik.top, ekran.height - kart.height);
  const alt = isik.top + isik.height;
  const sag = isik.left + isik.width;
  if (alt + BOSLUK + kart.height + BOSLUK <= ekran.height) return { left: sol, top: alt + BOSLUK };
  if (isik.top - BOSLUK - kart.height >= BOSLUK) return { left: sol, top: isik.top - BOSLUK - kart.height };
  if (sag + BOSLUK + kart.width + BOSLUK <= ekran.width) return { left: sag + BOSLUK, top: ust };
  if (isik.left - BOSLUK - kart.width >= BOSLUK) return { left: isik.left - BOSLUK - kart.width, top: ust };
  return { left: Math.max(BOSLUK, ekran.width - kart.width - 2 * BOSLUK), top: Math.max(BOSLUK, ekran.height - kart.height - 2 * BOSLUK) };
}

const el = (tag, cls, text) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
};
const gorunur = (e) => !!e && e.getClientRects().length > 0;

// What a question looks like, drawn with the real card's classes (app.js buildAsk) where the real one appears.
function ornekSoru() {
  const kap = el('div', 'tur-ornek');
  kap.inert = true;
  const ust = el('h2', 'section-title', `${T('CEO soruyor')} `);
  ust.append(el('span', 'count', '1'));
  const kart = el('article', 'ask');
  const satir = el('div', 'ask-meta');
  satir.append(el('span', 'avatar-dot'), el('span', '', 'blog · 10:30'), el('span', 'ask-risk is-mudur-bakiyor', T('Örnek')));
  const secenekler = el('div', 'ask-secenekler');
  secenekler.append(...[['A', T('Mavi')], ['B', T('Yeşil')]].map(([kod, metin]) => {
    const b = el('button', 'btn btn-soft btn-sm ask-secenek');
    b.append(el('b', '', kod), ` ${metin}`);
    return b;
  }));
  const yazi = el('textarea', 'input');
  yazi.rows = 2;
  yazi.placeholder = T('Cevabın…');
  const alt = el('div', 'ask-actions');
  alt.append(el('button', 'btn btn-primary btn-sm', T('Cevapla')));
  kart.append(satir, el('div', 'ask-title', T('Giriş düğmesi hangi renk olsun?')), secenekler, yazi, alt);
  kap.append(ust, kart);
  return kap;
}

let acik = false;
export const turAcik = () => acik;
// menu(true|false) opens / closes the left menu; bitti() runs once, however the tour ends.
export function turAc(adimlar, { menu, bitti }) {
  if (acik) return;
  acik = true;
  // a place in the menu can only be seen once the menu is open, so those steps always count
  const liste = adimlar.filter((a) => !a.hedef || a.menu || a.ornek || gorunur(document.querySelector(a.hedef)));
  const pencere = el('dialog', 'tur');
  pencere.setAttribute('aria-labelledby', 'tur-baslik');
  pencere.setAttribute('aria-describedby', 'tur-metin');
  const isik = el('div', 'tur-isik');
  const kart = el('div', 'tur-kart');
  const sayi = el('p', 'tur-sayi');
  const baslik = el('h2', '');
  baslik.id = 'tur-baslik';
  const metin = el('div', 'tur-metin');
  metin.id = 'tur-metin';
  metin.setAttribute('aria-live', 'polite');
  const alt = el('div', 'tur-alt');
  const dugme = (cls, is) => { const b = el('button', cls); b.type = 'button'; b.addEventListener('click', is); return b; };
  const kapat = dugme('btn btn-ghost btn-sm', () => pencere.close());
  const geri = dugme('btn btn-soft btn-sm', () => git(-1));
  const ileri = dugme('btn btn-primary btn-sm', () => git(1));
  alt.append(kapat, geri, ileri);
  kart.append(sayi, baslik, metin, alt);
  pencere.append(isik, kart);
  let i = 0;
  let ornek = null;
  // The lit place of a step. The sample comes and goes with the real panel, also while the step is open.
  const yer = (a) => {
    const hedef = a.hedef ? document.querySelector(a.hedef) : null;
    const gerek = !!a.ornek && !gorunur(hedef);
    if (gerek && !ornek) {
      ornek = ornekSoru();
      pencere.prepend(ornek); // under the light: its shadow must not cover the card
    } else if (!gerek && ornek) {
      ornek.remove();
      ornek = null;
    }
    return ornek || hedef;
  };

  function yerles() {
    const hedef = yer(liste[i]);
    const ekran = { width: innerWidth, height: innerHeight };
    pencere.classList.toggle('is-orta', !gorunur(hedef));
    if (!gorunur(hedef)) {
      kart.style.left = `${Math.max(BOSLUK, (ekran.width - kart.offsetWidth) / 2)}px`;
      kart.style.top = `${Math.max(BOSLUK, (ekran.height - kart.offsetHeight) / 2)}px`;
      return;
    }
    const r = hedef.getBoundingClientRect();
    const sol = Math.max(4, r.left - 10);
    const ust = Math.max(4, r.top - 10);
    const kutu = { left: sol, top: ust, width: Math.min(ekran.width - 4, r.right + 10) - sol, height: Math.min(ekran.height - 4, r.bottom + 10) - ust };
    for (const [k, v] of Object.entries(kutu)) isik.style[k] = `${v}px`;
    const { left, top } = kartYeri(kutu, { width: kart.offsetWidth, height: kart.offsetHeight }, ekran);
    kart.style.left = `${left}px`;
    kart.style.top = `${top}px`;
  }
  function goster() {
    const a = liste[i];
    menu(!!a.menu);
    sayi.textContent = T('{n} / {toplam}', { n: i + 1, toplam: liste.length });
    baslik.textContent = a.baslik;
    metin.replaceChildren(el('p', '', a.metin));
    if (a.liste) {
      const dl = el('dl');
      dl.append(...a.liste.flatMap(([ad, ne]) => [el('dt', '', ad), el('dd', '', ne)]));
      metin.append(dl);
    }
    const son = i === liste.length - 1;
    kapat.textContent = i === 0 ? T('Şimdi değil') : T('Turu kapat');
    kapat.hidden = son;
    geri.textContent = T('Geri');
    geri.hidden = i === 0;
    ileri.textContent = son ? T('Bitti') : i === 0 ? T('Turu başlat') : T('İleri');
    const hedef = yer(a);
    if (gorunur(hedef)) hedef.scrollIntoView({ block: hedef.offsetHeight > innerHeight * 0.6 ? 'start' : 'center' });
    yerles();
    ileri.focus();
  }
  function git(yon) {
    if (i + yon >= liste.length) { pencere.close(); return; }
    i = Math.max(0, i + yon);
    goster();
  }
  // the page under the tour hears nothing: a click would close the open panel or menu, a key would move the scene
  pencere.addEventListener('click', (e) => e.stopPropagation());
  pencere.addEventListener('keydown', (e) => {
    e.stopPropagation();
    if (e.key === 'ArrowRight') git(1);
    if (e.key === 'ArrowLeft') git(-1);
  });
  // what loads late (the Settings lists, the menu) moves the place: follow it while the tour is open
  const izle = setInterval(yerles, 250);
  addEventListener('resize', yerles);
  pencere.addEventListener('close', () => {
    clearInterval(izle);
    removeEventListener('resize', yerles);
    pencere.remove();
    menu(false);
    acik = false;
    bitti();
  });
  document.body.append(pencere);
  pencere.showModal();
  goster();
}
