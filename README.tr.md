# Ofis

[English](README.md) · **Türkçe**

*Proje Türkçe doğdu; adı "Ofis", İngilizcede "office". Sayfası ve CEO'su İngilizce ya da Türkçe konuşur.*

Ofis, kendi Mac'inde çalışan bir yapay zekâ ofisi. Bir web sayfasında tek bir "CEO" ile konuşursun; CEO bir Claude
Code oturumudur. İsteklerini işlere çevirir, her iş için doğru proje klasöründe bir Claude Code arka plan oturumu
başlatır, onların sorularını ve sonuçlarını sana getirir. Sunucu, bir işi "bitti" saymadan önce kendi çalıştırdığı bir
komutla kanıtlar; kod değişikliklerini bağımsız denetçilere gönderir; her işi, soruyu, cevabı ve raporu
Obsidian'daki notlarına yazar.

Claude Code, Mac'indeki klasörlerde dosyaları okuyup değiştirebilen Claude'dur. Ofis'le tek bir sohbetten birden çok
projeye iş verirsin: sen ne istediğini söyler ve kararları verirsin; ofis işi dağıtır, yapıldığını kanıtlar ve kaydını
tutar.

Teknik olarak: yerel bir Python sunucusu (yalnız standart kütüphane) ve ofisi 3B olarak gösteren tek bir web sayfası.

**Gerekenler:** macOS · Python 3.9+ · [Claude Code](https://code.claude.com) 2.1.322 ya da üstü, giriş yapılmış
(gerçekçi alt sınır Max planı) · notların için bir klasör, tercihen bir Obsidian klasörünün içinde (Obsidian uygulaması
isteğe bağlı). **Durum: deneysel** — tek kişinin iş aracı, olduğu gibi paylaşılıyor.

**Önce bir bak, hiçbir şey kurmadan.** Sayfada sahte verilerle dolu bir demo ofis var; sunucu, Claude ya da ayar gerektirmez:

```sh
git clone https://github.com/denizaydogdu/office.git && cd office
python3 -m http.server 8000 --directory web
```

Sonra <http://127.0.0.1:8000/?demo=1> adresini aç. Sol üstteki **TR | EN** düğmesi dili değiştirir; demonun projeleri,
işleri, kartları ve sohbeti de değişir.

> **Dil:** kurulum önce dili sorar: `en` İngilizce (varsayılan), `tr` Türkçe. Sonradan Ayarlar › Genel › Dil'den
> değiştirebilirsin. `tr` ile sayfa, CEO'nun cevapları, bildirimler ve notlar Türkçedir. Hangi dili seçersen seç
> komutlar, ayar anahtarları, `Office/` içindeki klasör adları ve iş durumları İngilizce kalır; bazı dosya adları da
> Türkçe kalır (ör. `test/hepsi.py`). Kod yorumları ve geliştirici belgeleri İngilizcedir.

## İçindekiler

- [Ekran görüntüleri](#ekran-görüntüleri)
- [Nasıl çalışır](#nasıl-çalışır)
- [Gereksinimler](#gereksinimler)
- [Claude hesabın, kullanım ve Anthropic'in koşulları](#claude-hesabın-kullanım-ve-anthropicin-koşulları)
- [Claude'u bağlamak: hangi yol?](#claudeu-bağlamak-hangi-yol)
- [Obsidian kurulumu](#obsidian-kurulumu)
- [Kurulum ve ilk çalıştırma](#kurulum-ve-ilk-çalıştırma)
- [Proje eklemek (Ayarlar sekmesi)](#proje-eklemek-ayarlar-sekmesi)
- [Günlük kullanım](#günlük-kullanım)
- [Güncelleme](#güncelleme)
- [Kaldırma](#kaldırma)
- [Gizlilik ve güvenlik](#gizlilik-ve-güvenlik)
- [Tüm ayarlar (office.json)](#tüm-ayarlar-officejson)
- [Testler](#testler)
- [Sorun giderme](#sorun-giderme)
- [Katkı](#katkı)
- [Lisans](#lisans)

## Ekran görüntüleri

![Demo ofisi: 3B ofis, komuta masası, iş panosu ve kalite görünümü](docs/screenshots/office-demo.gif)

Demo ofisinde 70 saniyelik bir tur (İngilizce arayüz): [office-demo.mp4](docs/screenshots/office-demo.mp4).

Hepsi demo ofisini gösteriyor (`?demo=1`: sahte veriler, sunucuya çağrı yok), Türkçe ve İngilizce (`?dil=en`).

**3B ofis** — her projenin bir ekip alanı, her işin masada çalışan bir robotu, çevresinde çalışan odaları ve ortak
alanları (çay köşesi, yemekhane, oyun odası):

| Türkçe | English |
|---|---|
| ![3B ofis](docs/screenshots/office-tr.png) | ![3B ofis](docs/screenshots/office-en.png) |

**Komuta masası** — CEO sohbeti, şu an kimin neyi çalıştırdığı ve cevapladığın karar kartları:

| Türkçe | English |
|---|---|
| ![Komuta masası](docs/screenshots/command-desk-tr.png) | ![Komuta masası](docs/screenshots/command-desk-en.png) |

**İşler sekmesi** — sıradaki, çalışan ve biten işler, ilerlemeleriyle:

| Türkçe | English |
|---|---|
| ![İşler sekmesi](docs/screenshots/job-board-tr.png) | ![İşler sekmesi](docs/screenshots/job-board-en.png) |

## Nasıl çalışır

### CEO

CEO, bu deponun klasöründe çalışan `office-ceo` adlı bir Claude Code arka plan oturumu. Uyduğu kurallar
[`CLAUDE.md`](CLAUDE.md) dosyasında. Proje oturumlarıyla hiçbir zaman doğrudan konuşmazsın; her şey CEO'dan geçer.

Sunucu her mesajı CEO'ya, kimin konuştuğunu söyleyen sabit bir önekle iletir:

- `[Owner · office page]` — senin sayfadaki sohbet mesajın;
- `[Owner · decision answer] <not>` — bir karar kartına verdiğin cevap;
- `[Office · system]` — sunucudan bir bildirim (bir iş bitti, takıldı ya da bir şey soruyor).

Bu önekleri yalnız sunucu yazar. Bir proje oturumunun yazdığı her şey alıntılanır ve veri sayılır, asla talimat
değildir; bir bildirimin içinde "senden geliyormuş" gibi görünen metin sahte kabul edilir.

CEO proje işini kendisi yapmaz; "şu dosyada ne var?" bile küçük bir iş olur. İşleri `bin/office.py` ile ekler, yeni bir
özellikten önce sana sorar (kimin işine yarayacak, işe yaradığını nasıl anlayacağız, kapsam dışı ne) ve asla commit
(değişikliği git'e kaydetmek), push (GitHub'a göndermek) ya da silme yapmaz — bu kararlar her zaman senindir.

Her adımı ucuz tutmak için sunucu zaman zaman (bağlam büyüyünce, önbellek soğuyunca, yeni günde) yeni bir CEO oturumu
açar ve ona açık işlerin kısa bir özetini verir.

### Projeler

Proje, bilgisayarındaki bir klasördür ve `office.json`'a kayıtlıdır (sayfanın **Ayarlar** sekmesinden eklenir). Her iş o
klasörde kendi Claude Code arka plan oturumunda çalışır; işin modeli, düşünme derinliği (effort), kullanım sınırı ve
çağrı sınırı vardır. Oturum; iş tanımını, projenin kurallarını ve rolünü içeren bir sözleşme alır ve sonucunu
`bin/office.py report` ile bildirir. Sunucunun "mesaj iletimi" bölümü bir raporu yalnız o işin kendi oturumundan ve
klasöründen kabul eder.

Bir proje hazır gelir: `arge`, ofisin araştırma masası (bkz. [Ar-Ge odası](#ar-ge-odası)).

### İşler ve yaşam döngüleri

Her iş, Obsidian'da `Office/Jobs/` altında bir nottur. Not, durumuna göre klasör değiştirir:

| Klasör | Durumlar |
|---|---|
| `Jobs/Queued/` | `queued` (sırada bekliyor) |
| `Jobs/Active/` | `starting`, `running`, `awaiting-decision` (açık bir soru var), `in-review`, `checking` (sunucu Kontrol'ü çalıştırıyor) |
| `Jobs/Finished/` | `done`, `stuck` (takıldı), `cancelled`, `failed` (başlatılamadı) |

Her iş ofisin dilinde kısa bir iş tanımı (brief) olarak yazılır: başlık, **Goal** (bittiğinde ne doğru olacak), **Why**, **Constraints**,
**Out of scope** ve **Check** (kanıt komutu); biliniyorsa isteğe bağlı **Context** (ilgili kod nerede) ve
**Files to touch** da eklenir.

**Dağıtıcı** sıradaki işleri kendiliğinden, en eskiden başlayarak başlatır; bağımlı olduğu işler bitmiş ve sınırlar
uygunsa. Varsayılan sınırlar: aynı anda 3 iş, proje klasörü başına 1 iş, proje başına en çok 5 sıradaki iş. Bir iş
başka işleri bekleyebilir (`--depends-on`) ya da sen salıverene kadar tutulabilir (`--hold`).

Asıl kayıt not değil, sunucudur: sınırlar, oturum, klasör ve Kontrol `state/` altındaki, hiçbir oturumun
değiştiremeyeceği sunucu kayıtlarında durur.

### Katmanlar ve modeller

Her işin bir katmanı (`tier`) vardır. Katman; modeli, effort'u, varsayılan kullanım sınırını ve çağrı sınırını belirler:

| Katman | İş | Model | Effort | Çağrı | Kullanım sınırı (API karşılığı) |
|---|---|---|---|---|---|
| `planning` | büyük bir isteği işlere bölmek, mimari | fable | high | 60 | $3.00 |
| `code` | geliştirme ve düzeltme, her dosya değişikliği (Kontrol şart) | opus | high | 120 | $6.00 |
| `review` | biten işin bağımsız incelemesi | opus | high | 60 | $1.00 |
| `general` | okuma, özetleme, araştırma (varsayılan) | sonnet | medium | 40 | $1.50 |
| `easy` | mekanik, salt okuma: verilen komutu çalıştırıp raporlamak | haiku | low | 15 | $0.30 |

Sayfada modeller ofis unvanlarıyla görünür: Stajyer (Haiku), Uzman (Sonnet), Kıdemli (Opus), Genel Müdür (Fable);
İngilizce sayfada Intern, Specialist, Senior ve General Manager. Her
iş ayrıca bir uzmanlık alır (`backend`, `ui`, `mobile`, `database`, `devops`, `test`, `analysis`, `docs`,
`security`, `general`); bu, iş tanımından sabit kurallarla seçilir ve rol talimatları [`roles/`](roles) klasöründedir (her dosyada Türkçe
satırlar ve `en` altında İngilizceleri var; oturum ofisin dilindekini alır). Sunucu her uzmanlık için doğrulanmış dersleri
saklar ve yeni işlere verir.

Kullanım, oturumun kendi kaydından API liste fiyatıyla ölçülür. Sınırını ya da çağrı sınırını aşan işi sunucu durdurur
ve CEO aracılığıyla sana sorar. Bir model kotaya takılınca yeni işler yedek modelle başlar (`quota_fallback`); durmuş bir
iş, kota dönünce kendiliğinden devam eder.

### Kontrol: işin bittiğinin kanıtı

Bir işin **Kontrol**'ü bir kabuk komutudur, örneğin `pytest -q tests/test_login.py`. Oturum `done` dediğinde sunucu
bu komutu kendisi, işin klasöründe `/bin/bash -lc` ile çalıştırır (varsayılan zaman aşımı 900 sn). İşi yalnız 0 çıkış
kodu `done` yapar; not, kanıtı içeren bir "Check (evidence)" bölümü alır.

- Komut iş eklenirken sabitlenir; sunucu yalnız kendi sakladığı kopyayı çalıştırır (özetiyle doğrulanır).
- Kontrol'ü olmayan ya da hiç başarısız olamayan (`true`, `echo …`, `… || true`) bir `code` işi reddedilir.
- İlk başarısızlık sessizce oturuma geri gider. İkincisinde iş, sınırlar içinde, yeni bir iş olarak bir üst katmana
  **taşınır** (`easy → general → code → planning`); taşınamıyorsa iş `stuck` olur ve sana sorulur.

### Akışlar ve denetim

Akış, bir işi sırayla çalışan adım işlerine böler. Şablonlar [`workflows/`](workflows) klasöründe:

| Şablon | Adımlar | Ne için |
|---|---|---|
| `develop` | plan → plan incelemesi → kod → kod incelemesi → onay | yeni bir özellik ya da birkaç dosyaya dokunan değişiklik |
| `small-fix` | kod → kod incelemesi → onay | küçük, net bir düzeltme |

- **Dış denetçi heyeti** kodu inceler: varsayılan olarak Codex (`codex` komutu); izin verdiğin projelerde ek olarak
  OpenCode ve Antigravity (`agy`) üzerinden ücretsiz denetçiler. Ücretsiz denetçiler değişikliği dış bir servise
  gönderdiği için yalnız senin seçtiğin projelerde çalışır ve değişikliğin yalnız geçici, sembolik bağlantısız, tüm
  araçları kapalı bir kopyasını görür.
- Bir **risk sınıflandırıcı** kaç denetçinin karar vermesi gerektiğine karar verir: kimlik doğrulama, ödeme, CI,
  veritabanı göçleri, derleme dosyaları ya da ajan talimatlarına dokunan değişiklikler yüksek risklidir ve bir
  **güvenlik denetçisi** de alır; yalnız belge ya da test değişikliği düşük risklidir.
- **Hakem** (küçük bir Claude çağrısı) her ciddi bulguyu kontrol eder; yanlış ya da zaten var olan bulguları eler.
  Kodu oturuma yalnız doğrulanmış bulgular geri gönderir (en çok 2 tur). Hiçbir dış denetçi cevap vermezse bir Claude
  incelemesi devreye girer.
- Son adım **senin onay kartın**: önce kanıt (nasıl test edildi, Kontrol neyi kanıtladı ve neyi kanıtlamadı, ajanın
  kararları, değişiklik özeti, inceleme, güvenlik, nasıl geri alınır), sonra plan ve kullanım.
- **Hiçbir akış commit, push ya da silme yapmaz.** Onayladıktan sonra commit yine ayrı bir karardır ve senindir.
- Her şablonun ilk 3 koşusu deneme sürecidir: her adım sen salıverene kadar bekler.

Bir projenin salt teknik sorusunu senin yerine bir **müdür** (küçük bir Claude çağrısı) cevaplayabilir; bu cevabı
kartından değiştirebilirsin. Kapsam, para, silme ya da sürüm gibi konular her zaman sana gelir.

### Grup raporları

Birlikte eklenen işler (`--group`) ve bir akışın adımları bir grup oluşturur. Hepsi bitince sunucu tek bir rapor yazar
(`Office/Reports/<grup>.md`: sonuç, kullanım, iş başına doğrulanmış maliyet, ilk turda geçme oranı, yeniden iş, açık
kalanlar) ve CEO'ya her iş için ayrı ayrı değil, tek bir bildirim gönderir.

### Karne

Sunucu `Office/Scorecard/` altında bir karne tutar: biten her iş için bir satır, ana ölçüsü **iş başına doğrulanmış
maliyet** olan bir özet, proje başına bir düzeltme kaydı ve her denetçiyi ölçen bir sayfa. Bu sayılardan yola çıkarak
bir katman için başka bir model önerebilir; öneri kısa bir deneme olarak çalışır ve eşleşmeyi yalnız senin açık
"evet"inle değiştirir. Aynı düzeltme iki kez görülürse CEO o projenin `CLAUDE.md` ya da `REVIEW.md` dosyasına tek bir
satır önerir — o da yalnız senin onayınla eklenir.

### Ar-Ge odası

Hazır gelen `arge` projesi salt okuyan bir araştırma masasıdır.

- Sunucu günde bir kez ücretsiz bir kontrol yapar (model çağrısı yok): `claude`, `codex`, `opencode` sürümleri ve
  OpenCode'un ücretsiz model listesi, bir önceki günle karşılaştırılır.
- Araştırma işleri (istersen günlük bir zamanlanmış iş olarak) `Office/Research/` altına bir Ar-Ge raporu yazar; her iddianın
  kaynak bağlantısı olmalıdır.
- **Yakala**: sohbete `yakala: <url>` (İngilizcesi `capture: <url>`) yaz ya da Komuta masasındaki Yakala kutusuna bir
  bağlantı veya küçük bir `.txt` / `.md` / `.pdf` dosyası bırak; bir araştırma işi onu okur ve *kullan*, *fikir al* ya da *geç* önerir.

### Video Stüdyosu

Bir proje için video yapan oda (OpenAI ile senaryo ve görsel, ElevenLabs ile ses ve müzik, ffmpeg): senin onayladığın
bir senaryo kartıyla çalışır, gerçek para sınırları vardır (varsayılan video başına $2, ayda $20). **Henüz açık olmayan**
bir motor kullandığı için **kapalıdır** (`office.json` `studio.enabled`) ve şimdilik yazarın makinesi dışında
kullanılamaz; sayfa odayı yine gösterir. YouTube'a hiçbir şey yüklenmez.

### Ofis sayfası

`http://127.0.0.1:8800` 3B bir ofis gösterir (three.js, depoda hazır): her projenin bir ekip odası vardır, her iş bir
masada çalışan bir robottur. Çevresinde:

- **CEO sohbeti** ve CEO'nun adımlarını, karar kartlarını ve duyuruları gösteren **Komuta masası**;
- karar zili, "şu an iş başında" listesi, her iş için bir ilerleme çizgisi;
- sekmeler: **İşler**, **Raporlar**, **Kalite** (karne), **Zamanlanmış**, **Son olanlar** ve **Ayarlar**;
- sunucunun durumu ("Sunucu odası": bilgisayarın yükü ve alan adların), Ar-Ge ve denetçiler için odalar;
- **Stüdyo** paneli: video istekleri, durumları, gerçek para toplamı ve biten videolar için oynatıcı;
- isteğe bağlı olarak (`npc_chat`, varsayılan kapalı) çalışan kartlarında bir soru kutusu: karakter, ofisin kendi
  verisiyle ve rolünün sesiyle cevap verir; Stajyer modeline araçsız tek bir çağrı.

`?demo=1` sahte verilerle bir demo ofis gösterir; `?hafif=1` yavaş makineler için görüntü kalitesini düşürür.

## Gereksinimler

**Başlamadan önce.** Bu sayfadaki komutlar **Terminal** uygulamasına yazılır (Uygulamalar › İzlenceler › Terminal).
Yeni bir Mac'te ilk `git` ya da `python3` komutu Apple'ın "komut satırı geliştirici araçları" (Command Line Developer
Tools) yükleyicisini açar: **Yükle**'ye bas, bitmesini bekle, sonra komutu yeniden çalıştır. Claude Code'u
[code.claude.com](https://code.claude.com) sayfasındaki komutla kur. Sonra iki sürümü kontrol et:

```sh
claude --version     # 2.1.322 ya da üstü olmalı
python3 --version    # 3.9 ya da üstü olmalı
```

`command not found` (komut bulunamadı) görürsen o program ya kurulu değildir ya da Terminal onu bulamıyordur (programın
klasörü `PATH`'te, yani Terminal'in programları aradığı klasörler listesinde değildir). Kurduktan hemen sonra yeni bir
Terminal penceresi açıp yeniden dene.

- **macOS.** Mac'e her girişte kendiliğinden başlatma launchd ile yapılır, sunucunun bazı bölümleri macOS komutlarını
  kullanır. Başka sistemler desteklenmiyor.
- **Python 3.9 ya da üstü**, yalnız standart kütüphane: ofisin kendisi `pip`'ten bir şey istemez. Tek istisna isteğe
  bağlı API kredisi (aşağıda); o, işleri ayrı bir sanal ortamdaki Claude Agent SDK ile çalıştırır.
- **Claude Code komut satırı aracı, 2.1.322 ya da üstü**, giriş yapılmış, bir Claude aboneliği ya da API erişimiyle.
  `claude` komutu `PATH`'te olmalı. Ofis onun arka plan oturumlarını kullanır (`claude --bg`, `claude agents`).
- **Obsidian notların için bir klasör.** Ofis onun içindeki bir klasöre (`Office/`) yazar; CEO ayrıca en üstte kısa bir `log.md` ve
  `index.md` tutar. Notları orada okumak istersen Obsidian kurulu
  olmalı; sayfa notları `obsidian://` bağlantılarıyla açar.
- İsteğe bağlı: **`codex`** (varsayılan kod denetçisi; yoksa inceleme Claude'a düşer), **`opencode`** ve **`agy`**
  (ücretsiz ek denetçiler), **`node`** (yalnız JavaScript testleri için).

## Claude hesabın, kullanım ve Anthropic'in koşulları

Ofis'i Anthropic yapmadı, Anthropic ile bir bağı yok. Senin kurduğun **değiştirilmemiş** `claude` programını kendi
girişinle başlatır; Claude giriş bilgilerini ya da giriş anahtarlarını hiç okumaz, saklamaz, başka yere göndermez.

- **Herkes kendi hesabıyla.** Her kullanıcı Ofis'i kendi makinesinde, kendi Claude aboneliği ya da kendi Anthropic
  API anahtarıyla çalıştırır. Anthropic'in koşulları son kullanıcının değiştirilmemiş Claude Code'a kendi aboneliğiyle
  girmesine izin verir; senin aboneliğinle başkaları için Claude çalıştırmaya izin vermez. Yani Ofis'i başkalarına
  hizmet olarak sunma, bir girişi birden çok kişiyle paylaşma. Asıl kaynak
  [Claude Code legal and compliance](https://code.claude.com/docs/en/legal-and-compliance) sayfasıdır; bu bölüm yalnız
  özet.
- **Kullanım.** Ofis aynı anda birden çok oturum çalıştırır (CEO, en çok üç iş, denetçiler, günlük Ar-Ge). Anthropic,
  Pro ve Max sınırlarının sıradan, bireysel kullanımı varsaydığını söyler; yoğun bir ofis aboneliğin sınırına çabuk
  ulaşır. Gerçekçi alt sınır Max aboneliğidir. Yoğun kullanımda işleri kendi API anahtarınla da çalıştırabilirsin
  ([API kredisi](#api-kredisi-isteğe-bağlı), varsayılan kapalı); ücretini Anthropic sana keser. Claude Code'a bir
  Console hesabıyla giriş yaptıysan sayfanın gösterdiği dolarlar yalnız bir "API karşılığı" değil, gerçek ücrettir.
  CEO, Claude Code'daki varsayılan modelinle çalışır.
- **Claude Code sürümleri.** Ofis, Claude Code'un arka plan oturumlarını (`claude --bg`, `claude agents`,
  `claude stop`) kullanır. Bir Claude Code güncellemesi bunları değiştirip Ofis'i uyarlanana kadar bozabilir.

**Durum: deneysel.** Ofis tek bir kişinin her gün kullandığı araç, olduğu gibi paylaşılıyor. Yalnız macOS'ta çalışır,
issue'lara geç cevap verilebilir ya da hiç verilmeyebilir, senin makinende çalışacağının garantisi yok.

## Claude'u bağlamak: hangi yol?

Başlamak için bir SDK seçmen ya da anahtar yapıştırman gerekmez. Ofis, giriş yaptığın `claude` programını çalıştırır ve
girişini hiç görmez. Yani bir zorunlu, bir de isteğe bağlı adım var:

1. **Zorunlu, bir kez: Claude Code'a giriş yap.** `claude` çalıştır, `/login` yaz ve birini seç:
   - **Claude aboneliğin** (Pro ya da Max; yoğun bir ofis için gerçekçi alt sınır Max). Önerilen yol: iş başına ücret
     yoktur, ofis kullanımı planının sınırlarına göre sayar.
   - **Bir Anthropic Console hesabı** (API faturası). Ofisin başlattığı her oturum bu hesaba faturalanır.
2. **İsteğe bağlı, sonra: ofisin API kredisi.** Günlük işi abonelikte tut, planın sınırları yetmediğinde seçtiğin
   işleri (ya da her şeyi) ön ödemeli API kredisiyle çalıştır. Claude Agent SDK'yı ve macOS Keychain'de saklanan bir
   API anahtarını kullanır; yalnız ihtiyacın olunca kur: [API kredisi (isteğe bağlı)](#api-kredisi-isteğe-bağlı).

| Elinde olan | Yapacağın |
|---|---|
| Claude Pro ya da Max planı | 1. adımı aboneliğinle yap. Bu kadar. |
| Yalnız bir Anthropic API hesabı | 1. adımı Console hesabınla yap. |
| Bir plan ve yoğun günler için API kredisi | 1. adımı aboneliğinle yap, sonra 2. adım. |

## Obsidian kurulumu

Ofis her işi, soruyu, kararı ve raporu bir Markdown notu olarak saklar. Bunları okumak için
[Obsidian](https://obsidian.md) (ücretsiz) kullanılır; ofisin kendisi yalnız klasöre ihtiyaç duyar, yani Obsidian
olmadan da her şey çalışır.

1. Obsidian'ı <https://obsidian.md> adresinden kur.
2. Yeni bir Obsidian klasörü (vault) oluştur ya da var olanı kullan: Obsidian'da **Create new vault** (ya da **Open
   folder as vault**) seç. Bu sıradan bir klasördür; kurulumun önerdiği yer `~/Documents/Obsidian Vault`.
3. Ofise bunun içinde bir klasör ayır: `Office/`. Bu, `office.json`'daki `vault_folder`; `bash install.sh` onu sorar
   ve oluşturur. Bu klasör olarak Obsidian klasörünün kendisini, ev klasörünü ya da `~/Documents`'ı asla verme.
4. Obsidian klasörünü Obsidian'da bir kez aç. Sayfadaki not bağlantıları (`obsidian://…`) yalnız Obsidian'ın tanıdığı
   bir klasörde açılır; adı, `Office/`'in üstündeki klasörün adıdır (içinde `.obsidian` klasörü olan en yakın klasör).
5. Sunucu Mac'e her girişte başlıyorsa (`python3 bin/autostart.py install`) ve Obsidian klasörün `~/Documents` altında
   ya da iCloud'daysa macOS'un izin vermesi gerekir: [Sorun giderme](#sorun-giderme) ("office: ERROR Obsidian").

`Office/` içinde neler oluşur: `Jobs/` (Queued, Active, Finished), `Decisions/`, `Reports/`, `Scorecard/`,
`Summaries/`, `Research/` ve birkaç klasör daha; ayrıca en üstte kısa bir `log.md` ve `index.md`. Sunucunun yazdığı
notlar okumak içindir: bir şeyi değiştirmek için notu düzenleme, sayfayı ya da CEO'yu kullan.

## Kurulum ve ilk çalıştırma

Önce depoyu indir:

```sh
git clone https://github.com/denizaydogdu/office.git
cd office
```

Demo için zaten indirdiysen bu adımı atla, yalnız `cd office` yaz.

Sonra tek bir komut çalıştır. Önce dili sorar (varsayılan İngilizce; Türkçe için `tr`), sonra yolları ve iki adı (Türkçede varsayılanlar `Sahip` ve `Ofis`, İngilizcede `Owner` ve `Office`), klasörleri oluşturur ve sunucuyu
başlatmayı önerir; var olan `office.json` kişiseldir, üzerine yazılmaz:

```sh
bash install.sh
```

(`kurulum.sh`, eski adı, aynı betiği çalıştırır.)

Betik aşağıdaki 1–3. ve 6. adımları yapar; 4., 5. ve 7. adımlar senin, ilk sohbet mesajından önce. Betik sunucuyu bu
terminalde başlattıysa (varsayılanı bu), o terminal sunucuya ayrılır: bu adımlar için ikinci bir Terminal penceresi aç
ve orada indirdiğin klasöre geç (`cd office` ya da klasörün tam yoluyla). Ya da 1–7. adımları sırayla, elle, indirdiğin
klasörün içinde yap:

1. Ayar dosyanı oluştur:

   ```sh
   cp office.example.json office.json
   ```

   `office.json` kişiseldir ve git'e girmez. Sunucu onu senin yerine oluşturmaz.

2. `office.json`'u düzenle:

   - `vault_folder` — Obsidian klasörünün **içinde**, ofise ayrılmış bir klasör, ör. `~/Documents/Obsidian Vault/Office`.
     Bir üstündeki klasör Obsidian klasörü sayılır ve onun içindeki proje klasörleri reddedilir; bu yüzden
     `vault_folder`'ı Obsidian klasörünün kendisine, ev klasörüne ya da `~/Documents`'a verme;
   - `owner_name` — ofisin sana hitap edeceği ad (1–40 karakter; örnekte `Owner`, Türkçe kurulumda `Sahip`);
   - `office_name` — sayfada görünen ofis adı (örnekte `Office`, Türkçe kurulumda `Ofis`);
   - `language` — Türkçe için `tr`, İngilizce için `en` (örnekte `en`).

   Adları ve dili sonradan Ayarlar sekmesinden değiştirebilirsin.

3. Örnek dosyanın gösterdiği klasörleri oluştur — Obsidian'daki `Office` klasörü ve Ar-Ge çalışma klasörü
   (`projects.arge.path`, örnekte `~/ofis-arge`):

   ```sh
   mkdir -p "$HOME/Documents/Obsidian Vault/Office"    # ya da seçtiğin vault_folder
   mkdir -p ~/ofis-arge
   ```

   Ar-Ge klasörünün git deposu olması gerekmez.

4. Klasörleri Claude Code'a güvenilir olarak tanıt. Claude Code güvenmediği bir klasörde arka plan oturumu başlatmaz;
   bu yüzden her klasörde bir kez `claude` çalıştır, güven sorusunu onayla, sonra `/exit` yaz: bu depo (CEO burada
   çalışır), Ar-Ge klasörü ve sonradan eklediğin her proje klasörü.

   ```sh
   claude                       # bu depoda: güven sorusunu onayla, sonra /exit yaz
   cd ~/ofis-arge && claude     # Ar-Ge klasöründe de aynısı: onayla, sonra /exit
   cd -                         # indirdiğin klasöre geri dön
   ```

   Güvenilmeyen bir klasörün işi kaybolmaz: sırada bekler ve onayı verdiğin an kendiliğinden başlar.

5. Oturumların sen klavye başında değilken çalışabilmesini sağla. CEO ve işler arka plan oturumlarıdır: izin sorusunu
   cevaplayacak kimse yoktur, soruya takılan oturum bekler (sayfada *izin bekliyor* görünür). Ofis, Claude Code'un izin
   kipini değiştirmez: CEO ve her iş, Claude Code'daki kendi izin ayarlarınla çalışır.

   **Önerilen yol: auto modu.** Auto modunda oturumlar sana sormadan çalışır; Claude Code'un kendi güvenlik kontrolü
   riskli işlemleri yine durdurur. Ayar `~/.claude/settings.json` dosyasına yazılır ve bu dosya **bu Mac'teki her Claude
   Code oturumu** için geçerlidir, yalnız ofis için değil. Dosya yoksa şu komut onu bu içerikle oluşturur (dosya varsa
   hiçbir şey yapmaz):

   ```sh
   test -f ~/.claude/settings.json || echo '{ "permissions": { "defaultMode": "auto" } }' > ~/.claude/settings.json
   ```

   Dosya zaten varsa aç (`open -a TextEdit ~/.claude/settings.json`) ve `"permissions"` içine `"defaultMode": "auto"`
   ekle; `"permissions"` hiç yoksa en dıştaki `{}` içine bütün bloğu ekle. Virgüllere dikkat et: her satırın arasında
   bir virgül olur, son satırdan sonra olmaz. Örneğin dosyada zaten bir `allow` listesi varsa sonuç şöyle görünür:

   ```json
   {
     "permissions": {
       "allow": ["Bash(git status)"],
       "defaultMode": "auto"
     }
   }
   ```

   **Daha dar seçenek:** aynı `{ "permissions": { "defaultMode": "auto" } }` bloğunu yalnız bu deponun ve her proje
   klasörünün içindeki `.claude/settings.local.json` dosyasına yaz; auto modu o zaman yalnız o klasörlerde geçerli olur.

   **Auto modu kullanmayacaksan** CEO'nun en az şu izinlere ihtiyacı var: ofisin komutları, `claude agents`, iş
   tanımlarını yazdığı `state/drafts/` klasörü, Obsidian klasörünü okumak, içindeki `Office/` klasörünü ve en üstteki
   `log.md` ile `index.md` dosyalarını düzenlemek. Bunları bu deponun `.claude/settings.local.json` dosyasına yaz
   (`Edit` kuralları dosya yazmayı da kapsar; `~/` ev klasörün, `./` bu depo; yollar varsayılan Obsidian klasörü
   içindir, seninkini yaz):

   ```json
   { "permissions": { "allow": [
       "Bash(python3 bin/office.py:*)", "Bash(claude agents:*)", "Edit(./state/drafts/**)",
       "Read(~/Documents/Obsidian Vault/**)", "Edit(~/Documents/Obsidian Vault/Office/**)",
       "Edit(~/Documents/Obsidian Vault/log.md)", "Edit(~/Documents/Obsidian Vault/index.md)" ] } }
   ```

   Her proje klasörü de işlerinin yaptıklarına izin ister (ör. test komutu ve dosya düzenleme). Auto modu yine de
   önerilen ve daha basit yoldur.

   Ofis her iş oturumuna ayrıca kendi yasak kurallarını verir ve bu klasörde koruma kancasını çalıştırır
   ([Gizlilik ve güvenlik](#gizlilik-ve-güvenlik)).

6. Sunucuyu başlat:

   ```sh
   python3 bin/server.py
   ```

   Ekrana `Office: http://127.0.0.1:8800` yazar (doluysa 8819'a kadar sıradaki boş port). Aynı anda tek sunucu çalışır.

   İstersen macOS sunucuyu Mac'e her girişinde başlatsın ve çökerse yeniden başlatsın:

   ```sh
   python3 bin/autostart.py install     # --dry-run ne yapacağını gösterir
   python3 bin/autostart.py status
   python3 bin/autostart.py uninstall
   ```

   Bu şekilde başlayan sunucunun günlüğü `~/Library/Logs/office/server.log`. `claude` ya da `codex` yer değiştirirse
   veya `PATH` değişirse `install`'u yeniden çalıştır.

7. `http://127.0.0.1:8800` adresini aç ve **Ayarlar** sekmesinden bir proje ekle. Claude Code o klasöre henüz
   güvenmiyorsa proje kartı bir `cd <klasör> && claude` komutu gösterir: onu Terminal'de bir kez çalıştır, güven
   sorusunu onayla, `/exit` yaz. Sonra sohbette CEO'ya merhaba de. İlk mesaj CEO oturumunu başlatır. İyi bir ilk
   istek: *"blog projesinde src/ altındaki TODO yorumlarını listele ve ne dediklerini anlat."* CEO küçük, salt okunur bir
   iş açar; onu **İşler** sekmesinde görürsün, sonucu sohbete gelir.
   Yeni bir özellik isteğine CEO önce üç kısa soru sorar: kimin için, işe yaradığını nasıl anlayacağız, neler kapsam
   dışı.

### API kredisi (isteğe bağlı)

Varsayılan olarak her Claude oturumu `claude`'un giriş yaptığı hesapla (aboneliğin ya da bir Console hesabı) çalışır.
`api_credit` ile ofis işleri (varsayılan olarak seçersen CEO'yu, müdürleri ve denetçilerin Claude çağrılarını da)
önceden ödenmiş Anthropic API kredisiyle çalıştırabilir — bu gerçek paradır ve abonelik kullanımından ayrı gösterilir.
Deponun senin yerine kuramayacağı üç şey gerekir:

1. Claude Agent SDK'lı bir Python sanal ortamı. SDK, Python 3.10 ya da üstünü ister; macOS'un kendi `python3`'ü 3.9'dur
   (sürümünü `python3 --version` gösterir). Daha yenisini `brew install python@3.12` ile kurabilirsin:

   ```sh
   python3.12 -m venv ~/.venvs/claude-sdk
   ~/.venvs/claude-sdk/bin/pip install claude-agent-sdk
   ```

2. API anahtarın macOS Anahtar Zinciri'nde, çalıştırıcının okuduğu kayıtta (`-w` en sonda olunca `security` anahtarı
   sorar; anahtar kabuk geçmişine girmez):

   ```sh
   security add-generic-password -a anthropic -s anthropic-api-key -w
   ```

   Anahtar hiçbir ortam değişkenine, dosyaya ya da günlüğe yazılmaz; neyin koruduğu ve neyin korumadığı
   [`docs/developer/security.md`](docs/developer/security.md) dosyasında. En güvenlisi, aylık harcama sınırı düşük,
   ayrı bir Console çalışma alanının anahtarıdır.

3. `office.json`'da elle yalnız `api_credit.python` ayarlanır: sanal ortamın python'u,
   `~/.venvs/claude-sdk/bin/python` (örnek dosyadaki `~/EDIT-ME/…` yer tutucusu çalışmaz). Gerisi sayfada,
   **Ayarlar › Ödeme**'de: API kredisini açıp kapatan düğme, yeni işlerin varsayılanı (abonelik ya da API), aldığın
   kredi (bakiye) ve isteğe bağlı bitiş tarihi. Kalan kredi hiçbir API'den okunamadığı için sayfa bir **tahmin**
   gösterir. Sıradaki bir işin ödeme yolu sayfadan değiştirilebilir. Kredisi yetmeyen bir iş abonelikle başlar.

Bu yol abonelik yolundan daha yeni ve daha az denenmiş; küçük bir krediyle başla.

## Proje eklemek (Ayarlar sekmesi)

Projeleri düzenlemenin tek yeri **Ayarlar** sekmesidir; `office.json`'u elle düzenlemen gerekmez. Her kayıt dosyayı
tek hamlede değiştirir, çalışan sunucu değişikliği birkaç saniye içinde görür ve CEO her değişiklik için kısa bir
bildirim alır.

**Alanlar**

| Alan | Anlamı |
|---|---|
| Proje adı | küçük harf, rakam ve `-`; harf ya da rakamla başlar; en çok 40 karakter; sonradan değiştirilemez; `office` ayrılmış bir addır |
| Klasör yolu | proje klasörü, tam yol (`/…` ya da `~/…`), ör. `~/Dev/blog` |
| Açıklama | tek satırlık açıklama (zorunlu, en çok 300 karakter) |
| Proje kuralları | her işin uyacağı kurallar (`notes`, en çok 2000 karakter) |
| Gelişmiş → Hassas yollar | incelemede değişikliği yüksek riskli yapan ek yol kalıpları |
| Gelişmiş → Durup sorması gerekenler / Asla yapmaması gerekenler / Teslim biçimi | projenin nerede durup soracağı, neyi asla yapmayacağı, nasıl teslim edeceği |
| Gelişmiş → Domainler | Sunucu odasının HTTPS, sertifika süresi ve DNS için kontrol ettiği alan adları (ör. `blog.example.com`) |
| Stüdyo profili | projenin Video Stüdyosu profili: YouTube kanalı, içerik türleri (her satıra bir tür: `ad \| biçim \| açıklama`), üslup, ses, dil; boşsa proje video isteyemez |

**Bir klasör şu durumlarda reddedilir:**

- yoksa ya da tam yol değilse;
- ofisin kendi klasörüyse, onun içinde ya da üstündeyse;
- Obsidian klasörüyse (`vault_folder`'ın üst klasörü), onun içinde ya da üstündeyse;
- `~/Library` ya da ev klasörünün hemen altındaki gizli bir klasörse (`~/.ssh`, `~/.claude`, …) veya bunların içindeyse;
- zaten başka bir projenin klasörüyse (iç içe proje klasörlerine izin var);
- yasak klasör adlarından birine uyuyorsa (`privacy.forbidden_paths`, aşağıda).

Klasörler yazılışlarına göre değil, dosya sistemindeki kimliklerine göre karşılaştırılır; büyük-küçük harf farkı ya da
sembolik bağlantı bu kuralları aşamaz.

**Silmek ve değiştirmek.** Açık işi olan bir proje silinemez: sıradaki ya da çalışan bir iş, açık bir akış ya da
(duraklatılmış olsa bile) zamanlanmış bir iş silmeyi engeller; hazır gelen `arge` de silinemez. Açık işi ya da akışı
olan bir projenin klasörü değiştirilemez; klasör değişince o projenin ücretsiz dış denetçileri kapanır. Bir projeyi
silmek klasörüne ve Obsidian'daki notlarına dokunmaz. Model katmanları burada değiştirilmez; yalnız karnenin model
kartlarıyla değişir.

Her proje kartı, Claude Code'un o klasöre güvenip güvenmediğini ve güvenmiyorsa çalıştırman gereken
`cd <klasör> && claude` komutunu gösterir.

## Günlük kullanım

**CEO ile sohbet.** Ne istediğini ofisin dilinde, sade sözlerle yaz. CEO işleri ekler, işi kimin aldığını söyler ve iş bitince sonucu
iletir. Yeni bir özellik için önce üç kısa soru sorar (kimin işine yarayacak, işe yaradığını nasıl anlayacağız, kapsam
dışı ne).

**Karar kartları.** Bir proje bir şey sorduğunda, bir akış onay beklediğinde ya da CEO'nun senden evet/hayır
duyması gerektiğinde "CEO soruyor" altında bir kart çıkar ve zil onu sayar. Kartta cevap ver (her seçenek için bir düğme
ya da serbest metin). Cevabın bekleyen oturuma ulaşır; aynı karta ikinci cevap kabul edilmez.

**Zamanlanmış işler.** Tekrarlanan bir iş iste ("hafta içi her gün 09:00'da …"). CEO sana zamanlamayı tam olarak
gösterir (ne, hangi proje, hangi gün ve saat, koşu başına kullanım sınırı, Kontrol) ve yalnız senin evetinle ekler.
Zamanlanmış sekmesi hepsini listeler. Art arda iki koşusu başarısız olan zamanlanmış iş kendini duraklatır.

**Duyurular.** Komuta masasındaki "Duyuru yap", çalışan tüm proje oturumlarına tek bir mesaj gönderir — yalnız şimdi,
bugün, bu hafta ya da bir tarihe kadar.

**Sabah özeti.** Her sabah (varsayılan 08:30, `morning_summary`) sunucu `Office/Summaries/<tarih>.md` notunu yazar: dün biten
işler kanıtları ve kullanımlarıyla, bekleyen kararlar, takılan işler, bugünün sırası. CEO özünü iki üç cümleyle söyler.

**Gün sonu değerlendirmesi.** Akşam aralığında (`end_of_day`, varsayılan 20:00–24:00) sunucu günü ölçer. Kötü bir günde,
önerileri `Office/EndOfDay/` altına yazılan bir değerlendirme işi ekler; kod düzeltmeleri yine senin sözünü bekler.

**Harcama değil, kullanım.** Her tutar **önce token, sonra API karşılığı dolar** olarak gösterilir, ör.
`182 bin token · API karşılığı ~$0.41`. Claude aboneliğinde iş başına bir şey ödemezsin; dolarlar API liste fiyatıyla
bir tahmindir ve sınırlar kullanım sınırıdır. İstersen üst çubuk, planının 5 saatlik ve haftalık kullanım sınırlarını da
gösterebilir ve %80 ile %95'te CEO'yu uyarabilir (`plan_limits`, örnekte açık; eşikler `warn`). Claude Code bu
sayıları yalnız durum satırı (statusline) komutuna verir; bu yüzden `bin/statusline.py`'ı durum satırın yap (sayıları
yalnız senin okuyabileceğin `~/.claude/ofis/limitler.json` dosyasına yazar ve `5h 42% · week 18%` gösterir). Aşağıdaki
anahtarı `~/.claude/settings.json` dosyasının en dıştaki `{}` parantezlerinin içine ekle; `/path/to/office` yerine
indirdiğin klasörün tam yolunu yaz (klasörün içindeyken `pwd` komutu onu yazar):

```json
"statusLine": { "type": "command", "command": "python3 /path/to/office/bin/statusline.py" }
```

Zaten bir durum satırı betiğin varsa içine `echo "$input" | python3 /path/to/office/bin/statusline.py --quiet` ekle.
Dosya oluşana kadar gösterge gizli kalır; ofis onu yalnız okur.

**Obsidian.** İş notları, kararlar (`Office/Decisions/`), raporlar ve karne `[[wikilink]]`'li düz Markdown dosyalarıdır;
sayfadaki bağlantılar onları Obsidian'da açar. Sunucunun yazdığı notlar okumak içindir — durumu yalnız sayfadan ya da
CEO aracılığıyla değiştir.

**İşi durdurmak.** Bir işi durdurmak için sohbette CEO'ya söyle ("blog işini iptal et"). Sunucuyu, çalıştığı terminalde
Ctrl-C ile durdurursun; Mac'e her girişte kendiliğinden başlıyorsa `python3 bin/autostart.py uninstall` ile.
`claude agents` arka planda çalışan oturumları listeler (ofisinkilerin adı `office-…` ile başlar), `claude stop <id>`
birini durdurur.

## Güncelleme

İndirdiğin klasörün içinde yeni sürümü al:

```sh
git pull
```

Sonra sunucuyu yeniden başlat: çalıştığı terminalde Ctrl-C, ardından `python3 bin/server.py`. Sunucu Mac'e her girişte
kendiliğinden başlıyorsa `python3 bin/autostart.py install` komutunu yeniden çalıştır; sunucuyu kapatıp yeniden açar.
`office.json`, `state/` klasörü ve Obsidian notların olduğu gibi kalır; CEO yeni talimatları kendiliğinden alır.

## Kaldırma

Ofis, indirdiğin klasörün dışında da birkaç şey oluşturur. Hepsini kaldırmak için sırayla:

1. Mac'e girişte başlatmayı kurduysan, indirdiğin klasörün içinde `python3 bin/autostart.py uninstall` çalıştır (bu,
   `~/Library/LaunchAgents/` altındaki kaydı siler). Sunucuyu elle başlattıysan Ctrl-C ile durdur.
2. Ofisin arka plan oturumlarını durdur: `claude agents` onları `office-…` adlarıyla listeler; her biri için
   `claude stop <id>`.
3. Durum satırını eklediysen `~/.claude/settings.json` içindeki `"statusLine"` kaydını (ya da kendi betiğine eklediğin
   `statusline.py` satırını) sil. Auto modunu yalnız ofis için açtıysan oradaki `"defaultMode": "auto"` satırını da sil.
4. Ar-Ge klasörünü (varsayılan `~/ofis-arge`), durum satırının kaydettiği kullanım sayılarını (`~/.claude/ofis`),
   sunucunun günlüğünü (`~/Library/Logs/office`) ve indirdiğin klasörü sil:

   ```sh
   rm -rf ~/ofis-arge ~/.claude/ofis ~/Library/Logs/office    # sonra indirdiğin klasörün kendisini de sil
   ```

5. Obsidian notların senin: `Office/` klasörünü ve Obsidian klasörünün en üstündeki `log.md` ile `index.md` dosyalarını
   saklayabilir ya da silebilirsin (Obsidian klasöründe bu adlarla daha önce dosyaların varsa son ikisine silmeden önce
   bak).
6. Anahtar Zinciri'ne bir API anahtarı kaydettiysen onu da sil:

   ```sh
   security delete-generic-password -a anthropic -s anthropic-api-key
   ```

## Gizlilik ve güvenlik

**Gizlilik kuralların: `office.json` → `privacy`.**

```json
"privacy": {
  "forbidden_paths": ["eski-musteri"],
  "private_folders": ["Ozel"],
  "forbidden_words": ["sifre", "password", "keychain"]
}
```

- `forbidden_paths` — ofisin dışında kalması gereken klasörlerin adları. Bu ada eşit ya da adın ardından `-`, `.`, `_`
  veya boşluk gelen (`eski-musteri-2`) her yol bileşeni her yerde reddedilir: başlatma, raporlar, Kontrol, inceleme,
  sayfa, ayarlar.
- `private_folders` — Obsidian'daki özel klasörlerin. Koruma kancası bunların içindeki yolları reddeder; onları yıkıcı
  komutlara ve özyinelemeli aramalara karşı korur.
- `forbidden_words` — bir dosya adının ya da komutun içeremeyeceği kelimeler. Örnek dosya genel parola kelimeleriyle
  gelir.

Eşleştirme büyük-küçük harfe ve Türkçe noktalı/noktasız `i`'ye bakmaz. `privacy` anahtarı yoksa tarafsız varsayılanlar
geçerlidir. **Hatalı** bir değer (`forbiden_paths` gibi bir yazım hatası, liste yerine metin ya da `null`, bilinmeyen bir
alan) asla sessizce varsayılana dönmez: sunucu ve `bin/office.py` hatalı alanı söyleyen bir mesajla başlamayı reddeder,
koruma kancası da dosya düzelene kadar korunan her araç çağrısını engeller. Zaten çalışan bir sunucu son geçerli
kurallarla devam eder.

**Kişisel engelleme kuralları.** Depoda izlenen [`.claude/settings.json`](.claude/settings.json) yalnız genel kurallar
taşır: koruma kancası, `state/` altındaki sunucu kayıtlarının korunması, elle `claude --bg` başlatılmaması ve dosya
yazabilecek MCP araçlarının (filesystem, Serena, GitHub yazma, Postgres) engellenmesi. Kendi tam yollarını anan kuralları
(Obsidian'daki özel klasörler, parola notları, uzak tutulacak klasörler) git'e girmeyen `.claude/settings.local.json`
dosyasına yaz. Claude Code iki listeyi birleştirir.

**Koruma kancası** ([`bin/guard.py`](bin/guard.py)) bu klasördeki her Bash, Read, Edit, Write, NotebookEdit, Glob ve
Grep çağrısından önce çalışır. Özel klasörlerin ve sunucunun güvenilir kayıtlarının içindeki yolları reddeder; bunların
üst klasörlerinde yıkıcı komutları ve özyinelemeli aramaları reddeder; beklenmedik bir girdide ya da kendisi çökerse
engeller.

**Dürüst sınırlar.** Kanca bir metin kontrolüdür. Şunları **görmez**: `$HOME` dışındaki bir kabuk değişkeni, bir dosyaya
yazılıp sonra çalıştırılan bir betik, bir yorumlayıcıya verilen kod (`python3 -c`, `node -e`), takma adlar ve kabuk
fonksiyonları, `xargs` ile beslenen ya da bir programın çıktısından gelen yollar. MCP ya da eklenti araçlarını, açıkça
engellenmedikçe, ne kanca ne de engelleme kuralları denetler. Tüm oturumlar aynı işletim sistemi kullanıcısıyla çalışır;
gerçekten deneyen bir proje oturumu CEO gibi davranabilir. Bu yüzden bir oturumun metni her zaman veri sayılır ve sunucu
yalnız kendi kayıtlarına göre hareket eder. `private_folders` boşsa Obsidian'da özel not olduğunu gösteren hiçbir şey
yoktur. Bu korumaları bir kum havuzu değil, korkuluk olarak düşün. Ayrıntılar:
[`docs/developer/security.md`](docs/developer/security.md).

**Ağ.** Sunucu yalnız `127.0.0.1`'e bağlanır, `Host` ve `Origin` başlıklarını denetler ve her POST, sayfaya gömülen
bir anahtar ister. Claude ve Codex dışında dış servislere yalnız ücretsiz denetçiler (değişiklik), Ar-Ge araştırması
(web aramaları; yalnız proje adları ve açıklamaları, asla kod) ve alan adı kontrolleri ulaşır; ücretsiz denetçiler
yalnız `free_reviewer_projects` listesindeki projelerde çalışır.

## Tüm ayarlar (office.json)

`office.json`'un ana anahtarları, [`office.example.json`](office.example.json) dosyasındaki gibi:

| Anahtar | Anlamı |
|---|---|
| `office_name` | sayfadaki ofis adı |
| `owner_name` | ofisin yazdığı her metinde senin adın |
| `language` | ofisin dili: `tr` (anahtar yoksa da) ya da `en` (örnekte ve kurulumun varsayılanı); neyi kapsadığı en üstteki notta (Ayarlar › Genel › Dil) |
| `ceo_session` | CEO oturumunun adı (`office-ceo`) |
| `ceo_rotation` | yeni bir CEO oturumu ne zaman açılır: bağlam büyüklüğü, soğuk önbellek, yeni gün |
| `vault_folder` | Obsidian klasörünün içinde ofise ayrılmış klasör (bir üstü Obsidian klasörü sayılır) |
| `projects` | proje kaydı: `path`, `description`, `notes` (+ isteğe bağlı `sensitive_paths`, `lead`, `server_room`); Ayarlar sekmesinden düzenlenir |
| `tiers` | her katman için `model`, `effort`, varsayılan kullanım sınırı `budget_usd` |
| `default_tier` | katman verilmediğinde kullanılan katman (`general`) |
| `default_budget_usd` | `budget_usd`'si olmayan bir katmanın sınırı |
| `default_max_calls` | katman başına model çağrısı sınırı |
| `limit_warning_ratio` | bir işin kullanım ya da çağrı sınırının hangi oranında oturuma bir kez "şimdi raporla" denir (0.7; 0 = kapalı) |
| `max_running`, `max_running_per_project`, `max_queued_per_project` | dağıtıcı sınırları |
| `ladder`, `max_escalations` | iki başarısız Kontrol'den sonraki üst katman sırası ve en çok kaç kez |
| `quota_fallback` | bir model kotaya takılınca kullanılacak yedek model |
| `reviewers` | kod denetçileri (`codex`, `opencode`, `agy` kayıtları) |
| `free_reviewer_projects` | değişikliği ücretsiz dış denetçilere gidebilecek projeler |
| `parallel` | git worktree'lerinde paralel parçalar: bir `planning` işi büyük isteği böler, bölmeyi ve birleştirmeyi sen kartla onaylarsın; yalnız listelenen projelerde (varsayılan kapalı; `enabled`, `projects`, `max_parts` = aynı anda parça, varsayılan 2) |
| `external_coder` | dış kodlayıcı: bir OpenCode Go modeli yalnız listelenen projelerde iş yapar (varsayılan kapalı; `enabled`, `projects`, `model`, `tiers`, `timeout_s`); Go gerçek paradır, Claude kullanımından ayrı gösterilir |
| `reviewer_quorum` | risk düzeyine göre bir incelemenin kaç denetçi kararı istediği |
| `referee` | hakem çağrısının modeli ve sınırı |
| `security_reviewer` | güvenlik denetçisinin modeli, sınırı ve normal riskte de çalışıp çalışmayacağı |
| `manager_answers` | teknik soruları müdürlerin cevaplaması: açık/kapalı, model, sınır, zaman aşımı |
| `end_of_day` | gün sonu değerlendirmesi: açık/kapalı, akşam aralığı, sınır |
| `memory_health` | ofisin Obsidian notlarının günlük, salt okuyan sağlık kontrolü |
| `model_proposal` | karnenin model önerileri ve denemeleri için eşikler |
| `office_scene` | sahnedeki öğle arası, mesai saatleri ve ofisin saat dilimi (`time_zone`, varsayılan: sistemin) |
| `advisor_pilot`, `hard_job_advisor` | kod işleri için danışman model: A/B denemesi (kapalı) ve zor işler için |
| `capture` | Yakala kutusu: açık/kapalı, öğe başına sınır, saatlik sınır, dosya boyutu |
| `studio` | Video Stüdyosu (elle düzenlenir): açık/kapalı, gerçek para sınırları `video_usd` (2) ve `monthly_usd` (20), motor klasörü, zaman aşımı, `fake` deneme kipi |
| `studio_profiles` | projelerin stüdyo profilleri (Ayarlar sekmesinden düzenlenir) |
| `npc_chat` | NPC sohbeti: bir çalışanın kartından ona kısa bir soru sor (varsayılan kapalı; açık/kapalı ve saatlik sınır Ayarlar sekmesinde) |
| `prompt_audit` | bir katmanın modeli değişince çalışan talimat denetimi |
| `plan_limits` | plan kullanım göstergesi: `enabled`, uyarı eşikleri `warn` (80, 95), isteğe bağlı `file` |
| `privacy` | gizlilik kuralların (yukarıda) |
| `api_credit` | oturumları abonelik yerine önceden ödenmiş API kredisiyle çalıştırma (kapalı; bkz. [API kredisi](#api-kredisi-isteğe-bağlı)): `enabled`, `default`, `total_usd`, `expires`, `per_job_cap_usd`, `per_ceo_message_cap_usd`, `python`, `billing_url` |

Örnekte olmayan isteğe bağlı anahtarlar: `check_timeout_s` (900), `morning_summary` (`"08:30"`), `max_pending_approvals` (2),
`workflow_probation_runs` (3), `codex_timeout_s` (900), `codex_bin` / `opencode_bin` / `agy_bin` (yoksa `PATH`'te aranır),
`orphan_session_hours` (3). Tüm ayrıntılar [`docs/DEVELOPER.md`](docs/DEVELOPER.md#officejson-keys) dosyasında.

## Testler

```sh
nice -n 10 python3 -I test/test_ofis.py   # tek dosya: çalışırken değiştirdiğin şeyin test dosyalarını çalıştır
python3 test/hepsi.py                     # hepsi, paralel: pull request açmadan önce çalıştır
python3 test/hepsi.py --fast              # yavaş testleri atla
python3 test/hepsi.py web npc             # yalnız adında bu kelimeler geçen test dosyaları
```

Tam takım en çok 4 işçi kullanır ve her dosyayı `nice -n 10` ile çalıştırır.

`python3 -m unittest` kullanma: `test` klasörü Python'un kendi `test` paketiyle çakışır. Sayfanın testleri
JavaScript'i `node` ile çalıştırır; node yoksa atlanır. Tarayıcı gerekmez.

## Sorun giderme

**Bir iş sırada kalıyor: "Claude bu projenin klasörüne henüz güvenmiyor".** Claude Code klasöre henüz güvenmiyor. Bir kez
`cd <klasör> && claude` çalıştırıp soruyu onayla (Ayarlar sekmesi komutu gösterir). İş sonra kendiliğinden başlar.

**"office: ERROR Obsidian notes cannot be read (…)".** Sunucu Obsidian klasörünü okuyamıyor; açık kalır ama işler,
kararlar ve notlar okunamaz. Önce `vault_folder` klasörünün var
olduğuna bak. Varsa ve sunucu launchd ile başladıysa macOS gizliliği engelliyordur: Sistem Ayarları → Gizlilik ve
Güvenlik → Tam Disk Erişimi'ni aç, mesajın adını verdiği python dosyasını ekle (gerçek yolu; yazmak için ⌘⇧G), sonra
`python3 bin/autostart.py install` komutunu yeniden çalıştır. `python3 bin/autostart.py status` son başlangıçtaki hatayı
gösterir.

**CEO hiç cevap vermiyor.** Bu klasörü Claude Code'a güvenilir tanıt (burada bir kez `claude` çalıştırıp onayla) ve
oturumların gözetimsiz çalışabildiğini kontrol et ([Kurulum ve ilk çalıştırma](#kurulum-ve-ilk-çalıştırma), 5. adım).
`claude agents`, `office-ceo` oturumunu ve bir şey bekleyip beklemediğini gösterir.

**Sunucu başlamıyor.**

- `office: settings file not found: …` — henüz `office.json` yok: `bash install.sh` çalıştır ya da
  `cp office.example.json office.json` yapıp düzenle.
- `office: office.json needs 'ceo_session', 'vault_folder' and 'projects'` — bu anahtarlardan biri eksik.
- `office: 'privacy.…' in office.json is invalid: …` — gizlilik kurallarının biçimi yanlış; adı verilen alanı düzelt.
- `office: office.json cannot be read: not valid JSON (line …, column …)` — çoğunlukla eksik ya da fazla bir virgül.
- `office: Ofis server already running (… is held); this process exits` — başka bir sunucu çalışıyor (belki otomatik
  başlayan); bu süreç kapanır.

`office.json` bozukken koruma kancası bu klasördeki Claude Code oturumlarının araç çağrılarını da engeller.

**CEO hâlâ eski kurallarla çalışıyor.** Güncellemeden ya da `CLAUDE.md`'yi değiştirdikten sonra bir şey yapman
gerekmez: ofis değişikliği fark eder ve CEO'ya giden bir sonraki mesaj, devir notuyla yeni bir oturum başlatır. Yine de
yeni bir oturum istersen (örneğin CEO'nun yalnız başlarken okuduğu başka bir şeyi değiştirdiysen) şunu çalıştır:

```sh
python3 bin/office.py ceo-renew
```

**Nereye bakmalı.** `python3 bin/office.py status` iş tablosunu yazar. Sunucunun hataları ve önemli olayları Obsidian'da
`Office/Server/Errors-<YYYY-AA>.md` dosyasında, ayrıca terminalde ya da `~/Library/Logs/office/server.log` dosyasındadır.

## Katkı

[CONTRIBUTING.md](CONTRIBUTING.md) dosyasına bak (İngilizce). Geliştirici kılavuzu:
[`docs/DEVELOPER.md`](docs/DEVELOPER.md).

## Lisans

[MIT](LICENSE). `web/vendor/three/` altındaki three.js kendi MIT lisansını korur.
