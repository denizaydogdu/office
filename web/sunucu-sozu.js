// The server's own Turkish sentences on an English page: a notice or an event is written once, in the language the office
// had then, and stays in the record as it is; the page shows its fixed words in English. Only for text the server
// itself wrote (figures, reasons, events), never for a title, a report or a message: those stay as their writer wrote
// them. Pure; on a Turkish page the text passes unchanged.
import { aktifDil } from './i18n.js';

const AYLAR = { Ocak: 'January', Şubat: 'February', Mart: 'March', Nisan: 'April', Mayıs: 'May', Haziran: 'June', Temmuz: 'July',
  Ağustos: 'August', Eylül: 'September', Ekim: 'October', Kasım: 'November', Aralık: 'December' };
const adet = (bir, cok) => (_, n) => `${n} ${n === '1' ? bir : cok}`;

// [Turkish, English]; in order: a longer sentence before the words inside it. JS's \b knows only ASCII letters, so a
// word that ends in one of ş, ı, ü… is closed by SON.
const SON = '(?![0-9A-Za-zÇĞİÖŞÜçğıöşü])';
const BAS = '(?<![0-9A-Za-zÇĞİÖŞÜçğıöşü])'; // nor does a word start inside another ("yepyeni gün")
const CUMLELER = [
  [/^CEO yeni oturumla devam ediyor · devir notu verildi$/, 'The CEO goes on in a fresh session · handoff note given'],
  [/^CEO yeni oturumla devam ediyor \((.+)\); devir notu verildi$/,
    (_, n) => `The CEO goes on in a fresh session (${Object.hasOwn(NEDENLER, n) ? NEDENLER[n] : n}); handoff note given`],
  [/^CEO mesajları API kredisiyle çalışıyor$/, 'CEO messages run on the API credit'],
  [/^CEO mesajları abonelikle çalışıyor$/, 'CEO messages run on the subscription'],
  [/^CEO oturumu yenilenemedi \((.*)\); mesaj eski oturuma iletiliyor$/, 'The CEO session could not be renewed ($1); the message goes to the old session'],
  [/^CEO oturumu yenilenemedi: devir notu yazılamadı \((.*)\); eski oturum devam ediyor$/,
    'The CEO session could not be renewed: the handoff note could not be written ($1); the old session goes on'],
  [/^CEO oturumu yenilenirken claude zaman aşımına uğradı; mesaj tekrar gönderilmedi, eski oturum durdurulmadı$/,
    'claude timed out while the CEO session was renewed; the message was not sent again, the old session was not stopped'],
  [/^CEO yeni oturumu doğrulanamadı; eski oturum durdurulmadı, kayıt değişmedi$/,
    'The new CEO session could not be confirmed; the old one was not stopped, the record did not change'],
  [/^CEO'nun API kredisi turu tamamlanamadı/, "The CEO's API credit turn could not finish"],
  [/^CEO'nun API kredisi turu başlatılamadı \((.*)\); mesaj abonelikle iletiliyor$/, "The CEO's API credit turn could not start ($1); the message goes on the subscription"],
  [/^devir notu teslim kaydı yazılamadı/, 'the handoff delivery record could not be written'],
  [/^eski CEO oturumu boşta değil; durdurulmadı$/, 'the old CEO session is not idle; it was not stopped'],
  [/^eski CEO oturumu durdurulamadı/, 'the old CEO session could not be stopped'],
  [/^ofis: gün sonu ölçümü (\S+): (\d+) iş, (\d+) kötü durum$/, 'office: end-of-day measurement $1: jobs $2, went wrong $3'],
];
const NEDENLER = { 'ofisin talimatları (CLAUDE.md) değişti': "the office's instructions (CLAUDE.md) changed",
  'bağlam eşiği aşıldı': 'context limit passed', 'önbellek soğumuştu': 'the cache had gone cold', 'yeni gün': 'a new day',
  'elle istendi': 'asked for by hand' };
const SOZLER = [
  ['değerlendirme işi (\\S+) eklendi \\(Uzman, kullanım sınırı', 'review job $1 added (Specialist, usage cap'],
  ['önerileri gelince ayrıca bildirilecek', 'its suggestions will be told separately when they come'],
  ['değerlendirme işi eklenemedi', 'the review job could not be added'], ['sunucu yeniden deniyor', 'the server is trying again'],
  ['Kontrol ilk denemede', 'Check on the first attempt'], ['API karşılığı', 'API equivalent'], ['kullanım', 'usage'],
  ['(\\d+) zamanlanmış iş', adet('scheduled job', 'scheduled jobs')], ['(\\d+) domain sorunu', adet('domain problem', 'domain problems')],
  ['(\\d+) öneri', adet('suggestion', 'suggestions')], ['(\\d+) iş', adet('job', 'jobs')],
  ['dün müdür kararı: ', 'manager decisions yesterday: '], ["\\((\\S+)['’]n?[iıuü]n değiştirdiği (\\d+)", "($1's changes: $2"],
  ["müdürün (\\S+)['’]y?[eaEA] bıraktığı: ", 'left to $1 by a manager: '],
  ['(\\d+) bitti', '$1 done'], ['(\\d+) takıldı', '$1 stuck'], ['(\\d+) başlatılamadı', '$1 could not start'], ['(\\d+) iptal', '$1 cancelled'],
  ['(\\d+(?:,\\d+)?) bin token', (_, n) => `${n.replace(',', '.')}k tokens`], ['(\\d+(?:,\\d+)?) mn token', (_, n) => `${n.replace(',', '.')}M tokens`],
  ['bozuk bağlantılar', 'broken links'], ['eskimiş kayıtlar', 'stale records'],
  ['çelişkiler', 'contradictions'], ['biçim sorunları', 'format problems'],
  [`(\\d{1,2}) (${Object.keys(AYLAR).join('|')}) (\\d{4})`, (_, g, ay, y) => `${g} ${AYLAR[ay]} ${y}`],
].map(([tr, en]) => [new RegExp(BAS + tr + (/\s$/.test(tr) ? '' : SON), 'g'), en]);

// An event of the server's record or a system line of the chat: a sentence it knows, whole; anything else (an error's
// own text above all) stays as it is.
export function olaySozu(metin) {
  if (aktifDil() !== 'en' || typeof metin !== 'string') return metin;
  const c = CUMLELER.find(([tr]) => tr.test(metin));
  return c ? metin.replace(c[0], c[1]) : metin;
}

// A figure line of a notice card ("3 iş · kullanım 122 bin token"). What the server quotes in it — the titles after
// "(başlatılamayan", the error after "eklenemedi (" — is somebody else's text and is never touched.
const ALINTI = / \(başlatılamayan \d+: [^]*$|(?<=değerlendirme işi eklenemedi) \([^]*\)(?=, sunucu yeniden deniyor)/;
export function sunucuSozu(metin) {
  if (aktifDil() !== 'en' || typeof metin !== 'string') return metin;
  const cevir = (s) => SOZLER.reduce((x, [tr, en]) => x.replace(tr, en), s);
  const m = ALINTI.exec(metin);
  if (!m) return cevir(metin);
  return cevir(metin.slice(0, m.index)) + m[0].replace(/^ \(başlatılamayan /, ' (could not start ') + cevir(metin.slice(m.index + m[0].length));
}
