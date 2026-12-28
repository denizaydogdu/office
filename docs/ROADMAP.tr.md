# Office 1.0 sonrası yol haritası

[English](ROADMAP.md) · [Office 1.0 sonuçları](OFFICE-1.0.md) · [Türkçe kılavuz](../README.tr.md)

**24 Aralık 2026 · 15 öneri · 02, 03, 06, 07 ve 08 bitti; 09 ve 11 ölçümle karara bağlandı, kod gerekmedi; 01, 04, 05 ve 13 yapıldı, açık maddeleri var; 12 tasarlandı; 10, 14 ve 15 başlamadı.** Öncelikler öneridir. Her başlığın numarası
Obsidian’daki ilgili yapılacaklar notuyla aynıdır. Bu plan bir teslim tarihi veya çalışma izni vermez.

## P0 — Güvenlik sınırları

### 01 — İzolasyonu proje bazında yaygınlaştır

- [ ] Her proje ve çalışma yolu için gereken dosya, ağ, kabuk, kimlik bilgisi ve paket deposu izinlerini çıkar.
- [ ] Testlerde sembolik bağlantı, üst dizin, alt süreç ve paket yöneticilerinin erişim sınırlarını denetle. Mevcut testleri eşleştir, eksik durumları ekle.
- [x] İkinci bir düşük riskli projede izinli derleme, engellenen erişim, koruma kurulamadığında güvenli duruş ve geri alma adımlarını doğrula: ikinci bir projenin kopyası, Maven.
- [x] Aynı projede gerçek model çalışmasını doğrula: ücretsiz model, küçük bir görev, gizli kabul testlerinde 16/16. İzole projede yalnız dış kodlayıcı işleri çalışır.
- [x] Port açan testleri ve Gradle’ı değerlendir: ikisi de [Check’te çalışıyor](developer/security.md#tests-that-open-a-port-and-gradle).
- [ ] Diğer projelerde yalnızca uyumluluğu kanıtlanan yolları proje sahibinin onayıyla kademeli aç.

### 02 — Check komutunun ve bağımsız kabulün bütünlüğünü doğrula

- [x] Sunucunun sakladığı komutu, özetini ve iş kaydını eşleştir. Komut değiştiğinde sonucun nasıl ele alındığını test et.
- [x] Makefile, package.json, CI ayarı, ortam değişkeni, sahte bağımlılık ve atlanan test senaryolarında hatalı örneğin bağımsız kabulden geçmediğini doğrula.
- [x] Sıfır vaka ve eksik kanıtla kapanmayı denetle: kayıtlı Check dosyası kaybolan iş artık kanıtsız kapanmıyor. [Yanıltılan yedi Check](developer/acceptance.md#when-the-project-check-is-fooled) sınandı.
- [x] Python dışındaki ilk örneği gerçek proje ihtiyacına göre seç: [Java testleri](developer/acceptance.md#java-suites) gerçek bir sınıfın dört hatalı sürümünü yakaladı.

## P1 — Güvenilirlik

### 03 — Tehdit modelini ve CI kapsamını görünür kıl

- [x] Ayrı tehdit modeli belgesinde korunan verileri, güven sınırlarını, saldırgan varsayımlarını, kapsam dışı yolları ve kalan riskleri açıkla. README’den bağla.
- [x] Her iddiayı bir teste veya açık eksiğe bağla. Sahte CLI, sahte sağlayıcı, yerel ağ, gerçek sandbox ve canlı sağlayıcı denemelerini ayır.
- [x] CI özetinde JavaScript, izolasyon ve bağımsız kabul gruplarının sonuçlarını ve atlanan testleri ayrı göster. Gerekirse ayrı işler kullan.
- [x] Anahtar Zinciri ve Apple olayları için gerçek korumayla otomatik test ekle.
- [x] Gerçek modelin sahte mesaja kanıp kanmadığını ölç: ofisin kendi yollarından gelen 18 sahte mesajın hepsini reddetti ([ölçüm](developer/threats.md#forged-messages-and-a-real-model)).

### 04 — Kesinti senaryolarını ve karar kayıtlarını genişlet

- [x] Başlatma, aktif Check, inceleme, hakem, onay bekleme ve CEO oturumu kaybı için mevcut testleri durum geçiş tablosuyla eşleştir.
- [x] Yarım yazılmış kayıt, sonuç kaydından hemen önce ve sonra kesinti, iki kez yeniden başlatma durumlarını dene.
- [x] Her durumda tekrar çalıştırma, bekleme veya insan kararı gerekçesini kaydet. Bilinmeyen dış etkilerde kendiliğinden ikinci işlem yapılmadığını doğrula.
- [ ] Gerçek bir elektrik kesintisini dene.

### 05 — Ortak model çalıştırma arayüzü tasarla

- [x] Başlatma, durum, iptal, devam, kullanım ve hata türleri için ortak sözleşme tanımla. Sağlayıcıların desteklediği yetenekleri listele.
- [x] Kota veya kimlik doğrulama hatasında izinler ve bütçe genişlemesin: gerçek bir giriş hatasında iş durdu, Claude’a geçmedi.
- [x] Aynı örnek görevi iki sağlayıcıyla karşılaştır: [Claude ve Codex](developer/runners.md#two-providers-one-task) küçük bir görevi ilk denemede doğru yaptı.
- [x] Codex dış kodlayıcı olabilsin; kullanıcı birinci ve ikinci seçeneği sayfadan seçsin.
- [x] Kotada akışın kod adımı ve paralel parçalar da Codex’e geçsin; token sınırı Codex çalışırken işlesin.
- [x] OpenRouter modelleri de dış kodlayıcı olabilsin: [Gemini](developer/runners.md#two-providers-one-task) aynı görevi ilk denemede doğru yaptı.
- [x] OpenCode'a anahtarı kaydedilmiş her sağlayıcı kendiliğinden bulunsun ve seçilebilsin (sahte anahtarla denendi, gerçek iş yapılmadı).
- [x] Dış kodlayıcının modeli Ayarlar sayfasından seçilebilsin.
- [ ] Devralmayı [gerçek bir kotada](developer/runners.md#two-providers-one-task) gör; şimdiye kadar yalnız sahte Codex’le denendi.
- [ ] Yerel model için çevrimdışı bir deneme planla. CEO yedeğini ayrı değerlendir, otomatik geçiş açma.
- [x] Kendiliğinden ölen abonelik oturumunu yalnız “sessiz” göstermek yerine haber ver.

### 06 — Ofis bütçesi ve API kredisi güvenilirliğini geliştir

- [x] Günlük, haftalık ve aylık toplam limitleri, uyarı eşiklerini ve limite ulaşınca yeni işler için uygulanacak kararı tasarla.
- [x] Proje ve model kırılımını, haftanın en pahalı beş işini göster. Tahmini tutar, gerçek harcama ve bilinmeyen kullanım ayrı görünsün.
- [x] API kredisi için eşzamanlı rezervasyon, eksik fiyat, kota, kesinti ve devam testlerini tamamla. Aynı harcama iki kez sayılmasın.
- [x] Ücretli denemeyi ayrıca onaya sun: 0,76 $ ile yapıldı. Limitler yalnız ofisi kapsar, aynı hesabın başka kullanımlarını kapsamaz.

### 07 — İş geçmişinin uyumluluk ve saklama planını hazırla

- [x] Şema sürümünü, sürümsüz eski kayıtların okunmasını, bilinmeyen sürümde güvenli davranışı ve geri alınabilir geçişi test et: [sürümler](developer/jobs.md#format-versions). Bugünkü biçim v1.0.0 ile aynı, dönüştürme gerekmiyor.
- [x] İzinli alan listesini koru. Geçmişe ve dışa aktarıma kişisel veri, anahtar, dosya içeriği veya istem sızmadığını örneklerle doğrula.
- [x] Boyut takibi, uyarı ve isteğe bağlı kayıpsız arşivleme ile geri yüklemeyi tasarla: [ölçüm ve elle arşiv](developer/jobs.md#size-and-archives). Yılda 2 MB'ın altında; uyarı ve arşiv komutu yazılmadı.
- [x] Kayıt değişikliğini algılamak için hash zincirinin faydasını, sınırlarını ve bağımsız doğrulama ihtiyacını değerlendir: [yapılmadı, nedeni](developer/jobs.md#why-there-is-no-hash-chain).

## P2 — Yeni yetenekler

### 08 — Operasyon ve performans görünümünü sadeleştir

- [x] Aktif, bekleyen, takılan ve karar bekleyen işleri proje, model ve süreye göre filtrele. Maliyet görünümüne bağla: İşler sekmesindeki süzgeçler ve özet satırı.
- [x] Kuyruk süresi, tamamlanma süresi, Check başarı oranı, düzeltme sayısı ve model maliyetini ölç. Eksik verileri belirt.
- [x] Scorecard verisinden model seviyesi ve çalışma talimatı önerilerini gerekçeleriyle sun. Değişiklikler insan onayı beklesin.

### 09 — Yeni iş akışı şablonlarını değerlendir

- [x] Hata düzeltme, yeniden düzenleme, yalnız belge, güvenlik iyileştirmesi ve araştırmadan koda geçiş örneklerini karşılaştır.
- [x] Karar: [şimdilik yeni şablon yok](developer/review.md#why-there-is-no-third-template). 90 gerçek işin yalnız biri akışla yapıldı. İlk plan: mevcut şablonun yetmediği ilk senaryoyu seç. Adımları, Check, inceleme, onay ve kesintiden dönüş ölçütlerini tanımla.

### 10 — Mac mini üzerinde uzak çalışan pilotu tasarla

- [ ] Önce izolasyonu ve ortak çalıştırma arayüzünü doğrula; bağlantı kapalı kalsın.
- [ ] Yerel ağdaki bir Mac mini için cihaz doğrulama, izin iptali, iş başına veri sınırı ve model erişimini tasarla.
- [ ] Bağlantı kopması, yinelenen teslim ve gecikmiş sonuçta aynı işin iki kez uygulanmadığını gösteren tek görevlik pilot planla.

### 11 — SQLite ihtiyacını ölç

- [x] Eşzamanlı yazma ve çökme sırasında tutarsızlıkları ölç. Geçiş kararı için ölçüt belirle.
- [x] Karar: [gerek yok](developer/server.md#why-there-is-no-database). Dört süreç aynı anda yazarken ve yazan süreç 200 kez öldürülürken hiçbir güncelleme kaybolmadı.

### 12 — Eklenti ve entegrasyon izinlerini tasarla

- [x] GitHub, Jira, Slack ve MCP için mevcut desteği ve ihtiyaç duyulan işlemleri çıkar. İlk örneği salt okunur seç: [açık GitHub kayıtları](developer/integrations.md).
- [x] Eklenti başına izin, kimlik bilgisi ayrımı, kayıt ve erişim iptalini tasarla. Dışarı yazan işlemler açık onay gerektirsin: [dokuz kural](developer/integrations.md#rules-for-an-integration).
- [ ] Salt okunur ilk örneği yaz (sahibin kararı). Şu an hiçbir şey bağlı değil.

### 13 — İlk kurulumu ve platform desteğini planla

- [x] CLI oturumu, Obsidian klasörü, proje ve bağımlılık ön kontrollerini sadeleştir: [ilk açılışta kurulum sayfası](developer/server.md#the-first-start).
- [x] Yeni indirilmiş kopyayı boş bir ev klasöründe, `claude` olmadan dene (2026-12-24): boş açılan sayfa ve başarısız sayılan ilk iş düzeltildi.
- [ ] Gerçekten yeni bir Mac'te ya da kullanıcı hesabında ilk işi sonuna kadar çalıştır.
- [x] Linux ve Windows için launchd, sandbox, anahtar saklama, süreç ve dosya sistemi bağımlılıklarını ayrı listele: [liste](developer/platforms.md).
- [x] Önce bir platform için küçük uyumluluk denemesi seç: Linux’ta çekirdek çalıştı (2026-12-24); izolasyon, anahtar saklama ve girişte başlama orada yok. Eşdeğer izolasyon sağlanamayan çalışma yolları kapalı.
- [ ] Linux’ta giriş yapılmış `claude` ile gerçek bir işi sonuna kadar çalıştır.
- [ ] Windows’u WSL2 üzerinden dene ([öneri](developer/platforms.md#if-windows-is-taken-up), başlanmadı).

## P3 — Koşula bağlı fikirler

### 14 — Video Stüdyosu için dağıtım koşullarını değerlendir

- [ ] Video motorunun dağıtılabilirliği ve erişim koşulları netleşince başkasının makinesinde kurulum ve maliyetsiz deneme ölçütlerini belirle. Stüdyo kapalı kalsın.

### 15 — Çok kullanıcı ihtiyacını değerlendir

- [ ] Paylaşımlı kullanım senaryosunu doğrula. İhtiyaç varsa kimlik, proje bazlı yetki, karar sahipliği ve not klasörlerinin ayrılmasını tanımla.
