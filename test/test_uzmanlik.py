"""Tests for bin/uzmanlik.py: the role profiles (roles/*.json), the deterministic routing of a job to a specialisation,
the contract's "Rolün" section and the display notes OFIS/Calisanlar/<uzmanlik>.md (plan "Sonraki iş (9)", step 2,
owner decision 2026-11-13)."""
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bin"))
sys.path.insert(0, HERE)
import fakes  # noqa: E402,F401  (isolates the jobs lock)
import names  # noqa: E402
import uzmanlik  # noqa: E402

SP, SRC, RK, T = names.SPECIALTY, names.SPECIALTY_SOURCE, names.ROLE_KEYS, names.TIER  # write forms

ROLLER = os.path.join(HERE, "..", names.REPO_DIRS.ROLES)


def sec(baslik, hedef="", **kw):
    brief = {"hedef": hedef or baslik}
    for key in ("kisitlar",):
        if key in kw:
            brief[key] = kw.pop(key)
    return uzmanlik.sec(baslik, brief, **kw)


class ProfilesTest(unittest.TestCase):
    def test_every_profile_is_there_and_valid(self):
        p = uzmanlik.profiller()
        self.assertEqual(set(p), {"backend", "ui", SP.MOBILE, "test", SP.ANALYSIS, SP.GENERAL, SP.SECURITY, "devops", SP.DATABASE,
                                  SP.DOCS})
        self.assertEqual(set(p), set(uzmanlik.SIRA))
        for key, prof in p.items():
            self.assertEqual(prof[RK.NAME], key)
            for field in (RK.SKILLS, RK.KNOWLEDGE, RK.DELIVERY, RK.STOP_AND_ASK, RK.NEVER):
                self.assertTrue(prof[field], (key, field))
        self.assertEqual(p["test"][RK.TITLE], "Tester")
        self.assertEqual(p[SP.ANALYSIS][RK.FILE_PATTERNS], [])
        self.assertIn("*.dart", p[SP.MOBILE][RK.FILE_PATTERNS])
        self.assertEqual((p["devops"][RK.TITLE], p[SP.DATABASE][RK.TITLE], p[SP.DOCS][RK.TITLE]),
                         ("DevOps", "Veritabanı", "Teknik yazar"))
        # the owner, 2026-12-10: SQL and migrations moved from backend to veritabani
        self.assertNotIn("*.sql", p["backend"][RK.FILE_PATTERNS])
        self.assertIn("*.sql", p[SP.DATABASE][RK.FILE_PATTERNS])

    def test_a_bad_profile_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(ROLLER, "ui.json"), encoding="utf-8") as f:
                good = json.load(f)
            for broken in ({**good, RK.NAME: "baska"}, {k: v for k, v in good.items() if k != RK.DELIVERY},
                           {**good, "fazla": 1}, {**good, RK.FILE_PATTERNS: "*.css"}, {**good, RK.NEVER: [3]},
                           {**good, "ad": "baska"}):  # the last: an old key next to the new one
                with open(os.path.join(tmp, "ui.json"), "w", encoding="utf-8") as f:
                    json.dump(broken, f)
                with self.assertRaises(uzmanlik.ProfilHatasi):
                    uzmanlik.profiller(tmp, cache=False)

    def test_a_missing_folder_leaves_only_the_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(uzmanlik.ProfilHatasi):
                uzmanlik.profiller(os.path.join(tmp, "yok"), cache=False)

    def test_titles_and_role_text(self):
        self.assertEqual(uzmanlik.rol_metni("opus", "backend"), "Kıdemli Backend")
        self.assertEqual(uzmanlik.rol_metni("claude-haiku-4-5", SP.MOBILE), "Stajyer Mobil")
        self.assertEqual(uzmanlik.rol_metni("sonnet", "ui"), "Uzman UI")
        self.assertEqual(uzmanlik.rol_metni("opus", "test"), "Kıdemli Tester")
        self.assertEqual(uzmanlik.rol_metni("sonnet", SP.GENERAL), "Uzman")  # the fallback adds nothing
        self.assertEqual(uzmanlik.rol_metni("fable", SP.ANALYSIS), "Genel Müdür")  # the Genel Müdür has no specialty
        self.assertEqual(uzmanlik.rol_metni("opus", ""), "Kıdemli")
        self.assertEqual(uzmanlik.rol_metni("opus", "uydurma"), "Kıdemli")
        self.assertEqual(uzmanlik.rol_metni("opus", "devops"), "Kıdemli DevOps")
        self.assertEqual(uzmanlik.rol_metni("sonnet", SP.DATABASE), "Uzman Veritabanı")
        self.assertEqual(uzmanlik.rol_metni("haiku", SP.DOCS), "Stajyer Teknik yazar")

    def test_the_new_roles_carry_their_rules(self):
        # the owner, 2026-12-10: the rules each new role must state
        p = uzmanlik.profiller()
        devops = uzmanlik.katla(" ".join(p["devops"][RK.STOP_AND_ASK] + p["devops"][RK.NEVER]))
        for word in ("production", "silmeden", "yenilemeden", "gizli", "force-push"):
            self.assertIn(word, devops, word)
        db = uzmanlik.katla(" ".join(p[SP.DATABASE][RK.STOP_AND_ASK] + p[SP.DATABASE][RK.NEVER]))
        for word in ("geri alinamayan", "veri silen", "birlesmis bir goc", "rollback", "geriye uyumlu"):
            self.assertIn(word, db, word)
        doc = uzmanlik.katla(" ".join(p[SP.DOCS][RK.NEVER]))
        for word in ("kodda olmayan", "uydurmaz", "depoya karsi kontrol"):
            self.assertIn(word, doc, word)


class FoldTest(unittest.TestCase):
    def test_turkish_letters_fold_with_and_without_diacritics(self):
        self.assertEqual(uzmanlik.katla("ARAYÜZ İÇİN GÜVENLİK AÇIĞI"), uzmanlik.katla("arayuz icin guvenlik acigi"))
        self.assertEqual(uzmanlik.katla("Işık ŞÇĞ"), "isik scg")


class PathRoutingTest(unittest.TestCase):
    def test_a_dart_file_routes_to_mobil_with_the_path_in_the_reason(self):
        s = sec("Giriş hatası", "lib/login.dart içinde giriş hatasını düzelt", katman="kod")
        self.assertEqual(s["uzmanlik"], SP.MOBILE)
        self.assertEqual(s["kaynak"], SRC.RULE)
        self.assertIn("lib/login.dart", s["neden"])
        self.assertTrue(s["neden"].endswith(f"→ {SP.MOBILE}"), s["neden"])

    def test_java_under_backend_is_backend(self):
        s = sec("Sipariş", "backend/src/main/java/com/x/OrderService.java dosyasında toplamı düzelt", katman="kod")
        self.assertEqual(s["uzmanlik"], "backend")

    def test_a_kotlin_file_under_android_is_mobil(self):
        s = sec("Bildirim", "android/app/src/main/kotlin/MainActivity.kt bildirimi açsın", katman="kod")
        self.assertEqual(s["uzmanlik"], SP.MOBILE)

    def test_test_files_are_test(self):
        self.assertEqual(sec("Test", "test/login_test.dart dosyasını tamamla", katman="kod")["uzmanlik"], "test")
        self.assertEqual(sec("Test", "tests/test_reset.py kırık, onar", katman="kod")["uzmanlik"], "test")
        self.assertEqual(sec("Test", "src/cart.spec.ts güncellensin", katman="kod")["uzmanlik"], "test")

    def test_web_files_are_ui(self):
        self.assertEqual(sec("Buton", "src/components/Button.tsx boyutu", katman="kod")["uzmanlik"], "ui")
        self.assertEqual(sec("Stil", "web/style.css içindeki rengi düzelt", katman="kod")["uzmanlik"], "ui")

    def test_the_listed_files_count_as_paths(self):
        # the owner, 2026-11-27: the brief's `dosyalar` (a list, or one path per line as stored) route like paths
        for files in (["lib/login.dart", "lib/cart.dart"], "lib/login.dart\nlib/cart.dart"):
            with self.subTest(files=files):
                s = uzmanlik.sec("Giriş", {"hedef": "Giriş hatasını düzelt.", "dosyalar": files}, katman="kod")
                self.assertEqual(s["uzmanlik"], SP.MOBILE)
                self.assertIn("lib/login.dart", s["neden"])
        self.assertEqual(uzmanlik.sec("Giriş", {"hedef": "Giriş hatasını düzelt."}, katman="kod")["uzmanlik"],
                         SP.GENERAL)

    def test_the_baglam_counts_too(self):
        s = uzmanlik.sec("Hata", {"hedef": "Hatayı düzelt.", "baglam": "Ekran lib/cart/cart_page.dart içinde."},
                         katman="kod")
        self.assertEqual(s["uzmanlik"], SP.MOBILE)

    def test_the_kisitlar_count_too(self):
        s = sec("Hata", "Uygulamadaki hatayı düzelt", kisitlar="Yalnız lib/cart/cart_page.dart değişsin", katman="kod")
        self.assertEqual(s["uzmanlik"], SP.MOBILE)

    def test_paths_beat_a_weak_test_word(self):
        s = sec("Giriş", "lib/login.dart düzelt; testler geçsin", katman="kod")
        self.assertEqual(s["uzmanlik"], SP.MOBILE)

    def test_a_reason_never_carries_raw_brief_text(self):
        s = sec("x", "lib/a<b>`$(rm)`.dart ve [[not]] lib/ok.dart", katman="kod")
        self.assertNotIn("<", s["neden"])
        self.assertNotIn("[[", s["neden"])
        self.assertNotIn("$", s["neden"])
        self.assertLessEqual(len(s["neden"]), uzmanlik.NEDEN_SINIRI)


class NewRolesRoutingTest(unittest.TestCase):
    """The owner, 2026-12-10: devops, veritabani and dokuman."""

    def test_sql_and_migration_paths_are_veritabani_not_backend(self):
        for text in ("db/V12__add_index.sql dosyasını yaz",
                     "src/main/resources/db/changelog/changes/012-add-col.xml ekle",
                     "alembic/versions/abc123_orders.py ekle", "app/migrations/0004_status.py yaz",
                     "db/migrate/20261210_add_status.rb ekle"):
            with self.subTest(text=text):
                s = sec("Kolon", text, katman="kod")
                self.assertEqual(s["uzmanlik"], SP.DATABASE, s)
                self.assertTrue(s["neden"].endswith(f"→ {SP.DATABASE}"), s["neden"])

    def test_database_words_are_veritabani(self):
        for text in ("Orders tablosuna yavaş sorgu için indeks ekle", "Liquibase changeset'ine rollback yaz",
                     "Veritabanı şemasına yeni bir kolon ekle", "Add a database migration for the status column"):
            self.assertEqual(sec("DB", text, katman="kod")["uzmanlik"], SP.DATABASE, text)
        # "sorgula" (to ask) is no query
        self.assertEqual(sec("Durum", "Durumu sorgula ve yaz", katman="kolay")["uzmanlik"], SP.GENERAL)

    def test_a_backend_path_with_a_migration_is_still_backend_when_it_leads(self):
        s = sec("Sipariş", "backend/src/OrderService.java ve backend/src/OrderController.java değişsin; "
                "db/changelog/013.xml eklensin", katman="kod")
        self.assertEqual(s["uzmanlik"], "backend")

    def test_deploy_files_are_devops(self):
        for title, text, files in (("Docker", "İmajı küçült", ["Dockerfile"]),
                                   ("CI", ".github/workflows/ci.yml içinde testleri koştur", None),
                                   ("Compose", "docker-compose.yml içine redis ekle", None),
                                   ("Systemd", "deploy/ofis.service dosyasında yeniden başlatmayı aç", None),
                                   ("Betik", "scripts/deploy-prod.sh betiğini düzelt", None)):
            with self.subTest(title=title):
                brief = {"hedef": text, **({"dosyalar": files} if files else {})}
                self.assertEqual(uzmanlik.sec(title, brief, katman="kod")["uzmanlik"], "devops")

    def test_deploy_words_are_devops(self):
        for text in ("Uygulamayı Dokploy ile deploy et", "nginx ayarında gzip aç", "GitHub Actions hattını onar",
                     "DigitalOcean droplet'ine systemd servisi kur"):
            self.assertEqual(sec("Altyapı", text, katman="kod")["uzmanlik"], "devops", text)
        # Jetpack Compose and a Flutter Container are no devops work
        self.assertNotEqual(sec("Ekran", "Jetpack Compose ekranını düzelt", katman="kod")["uzmanlik"], "devops")
        self.assertNotEqual(sec("Widget", "Container widget'ının rengini değiştir", katman="kod")["uzmanlik"], "devops")

    def test_docs_are_dokuman(self):
        for text in ("README.md kurulum bölümünü güncelle", "docs/kullanim.md yaz", "CHANGELOG.md'ye sürüm notu ekle",
                     "Kullanım kılavuzu yaz", "Update the API documentation"):
            with self.subTest(text=text):
                s = sec("Belge", text, katman="genel")
                self.assertEqual(s["uzmanlik"], SP.DOCS, s)
                self.assertTrue(s["neden"].endswith(f"→ {SP.DOCS}"), s["neden"])

    def test_a_doc_file_next_to_code_files_is_the_codes(self):
        s = sec("Uç", "bin/server.py ve docs/GELISTIRICI.md güncellensin", katman="kod")
        self.assertEqual(s["uzmanlik"], "backend")
        self.assertLessEqual(s["puanlar"].get(SP.DOCS, 0), uzmanlik.PUAN_KELIME)  # the «docs» word, no path
        s = uzmanlik.sec("Giriş", {"hedef": "Giriş hatasını düzelt.", "dosyalar": ["lib/login.dart", "README.md"]},
                         katman="kod")
        self.assertEqual(s["uzmanlik"], SP.MOBILE)

    def test_a_research_report_is_no_doc_work(self):
        s = sec("Rapor", "Salt okuma: logları araştır, bulguları rapor.md'ye yaz", katman="genel")
        self.assertEqual(s["uzmanlik"], SP.ANALYSIS, s)
        self.assertNotIn(SP.DOCS, s["puanlar"])
        s = sec("Ar-Ge", "Claude Code sürüm notlarını özetle, docs/ozet.md'ye yaz", proje="arge", katman="genel")
        self.assertEqual(s["uzmanlik"], SP.ANALYSIS, s)
        # the same doc work as a code-changing job stays dokuman
        self.assertEqual(sec("Belge", "docs/ozet.md yaz", katman="kod")["uzmanlik"], SP.DOCS)

    def test_the_new_roles_can_be_chosen_by_hand(self):
        for key in ("devops", SP.DATABASE, SP.DOCS):
            s = sec("Giriş", "lib/login.dart", secilen=key)
            self.assertEqual((s["uzmanlik"], s["kaynak"]), (key, SRC.MANUAL))


class KeywordRoutingTest(unittest.TestCase):
    def test_turkish_keywords_with_and_without_diacritics(self):
        for text in ("Arayüzde butonun rengini değiştir", "Arayuzde butonun rengini degistir",
                     "ARAYÜZDE BUTONUN RENGİNİ DEĞİŞTİR"):
            self.assertEqual(sec("Renk", text)["uzmanlik"], "ui", text)
        for text in ("Gereksinimleri ve kabul kriterlerini çıkar", "gereksinimleri ve kabul kriterlerini cikar"):
            s = sec("Analiz", text)
            self.assertEqual(s["uzmanlik"], SP.ANALYSIS, text)
            self.assertIn("gereksinim", uzmanlik.katla(s["neden"]))

    def test_english_keywords(self):
        self.assertEqual(sec("Endpoint", "Add a REST endpoint for orders")["uzmanlik"], "backend")
        self.assertEqual(sec("Story", "Write user stories and acceptance criteria")["uzmanlik"], SP.ANALYSIS)

    def test_api_with_a_turkish_suffix(self):
        self.assertEqual(sec("API", "API'ye yeni bir sipariş ucu ekle")["uzmanlik"], "backend")

    def test_security_words_route_to_guvenlik(self):
        self.assertEqual(sec("Açık", "GÜVENLİK AÇIĞINI kapat: XSS")["uzmanlik"], SP.SECURITY)

    def test_testflight_is_mobil_not_test(self):
        self.assertEqual(sec("Yayın", "TestFlight yüklemesi için sürüm numarasını artır")["uzmanlik"], SP.MOBILE)

    def test_a_short_keyword_never_matches_inside_a_longer_word(self):
        # "rest" must not match "restoran", "ui" not "uint"
        self.assertEqual(sec("Sıralama", "restoran listesini sırala")["uzmanlik"], SP.GENERAL)


# the 2026-11-25 Ar-Ge brief (job 2026-11-25-090002-arge), routed to backend on «sunucu», «servis» before the fix
ARGE_HEDEF_2026_11_25 = (
    "Salt okuma, dosya değiştirme. Bugünün Ar-Ge raporu `bildir bitti` ile gelsin; her bilgi kaynak linkiyle yazılsın "
    "ve rapor şu bölümleri içersin:\n1. Yeni modeller ve ücretsiz katmanlar: son rapordan beri duyurulan modeller ve "
    "ücretsiz kullanım katmanları; her biri için kullanım şartları (ticari kullanım, verinin saklanması ve eğitimde "
    "kullanılması, kota), lisans ve kaynak linki. Sunucunun ücretsiz günlük kontrolü (`opencode models` farkı ve araç "
    "sürümleri) Obsidian'daki Ar-Ge notuna kendiliğinden eklenir; onu tekrarlama.\n2. Claude Code, Codex ve "
    "OpenCode'daki yeni özellikler: resmî sürüm notlarından, kaynak linkleriyle; ofisin işleyişini etkileyebilecekleri "
    "(bayraklar, izinler, arka plan oturumları, inceleme komutları, kota) ayrıca işaretle.\n3. Ofis projeleri için "
    "öneriler: benzer ürünlerle karşılaştır.\n4. Takip listesi — karar modelleri.\n5. ÖNERİ-DENETÇİ satırları.")
ARGE_KISITLAR_2026_11_25 = (
    "Yalnız okuyan araştırma. Makineden dışarı (web araması, dış servisler) yalnız ofis projelerinin adları ve "
    "açıklamaları çıkar; kod, dosya içeriği, klasör yolu ya da gizli bilgi asla. Her bilgi kaynak linkiyle yazılır; "
    "uydurmak yasaktır — bilinmeyene \"bilinmiyor\" yazılır. Rapor kısa tutulur (en çok yaklaşık 150 satır).")


class ResearchAndWeakWordTest(unittest.TestCase):
    """Gelistirici-2026-11-25 item 3: generic words never pick backend alone; reading / research jobs are analiz."""

    def arge(self, **kw):
        return sec("Günlük Ar-Ge taraması", ARGE_HEDEF_2026_11_25, kisitlar=ARGE_KISITLAR_2026_11_25, **kw)

    def test_the_2026_11_25_arge_brief_is_analiz_not_backend(self):
        s = self.arge(proje="arge", katman="genel")
        self.assertEqual(s["uzmanlik"], SP.ANALYSIS, s)
        self.assertIn("arge projesi", s["neden"])
        self.assertTrue(s["neden"].endswith(f"→ {SP.ANALYSIS}"), s["neden"])

    def test_the_same_brief_in_another_project_is_analiz_on_its_research_words(self):
        s = self.arge(katman="genel")
        self.assertEqual(s["uzmanlik"], SP.ANALYSIS, s)
        self.assertIn("salt oku", uzmanlik.katla(s["neden"]))

    def test_sunucu_and_servis_alone_never_pick_backend(self):
        for text in ("Sunucunun loglarını özetle", "Servis listesini çıkar", "Sunucu ve servis durumunu yaz",
                     "server and service names"):
            s = sec("Özet", text, katman="genel")
            self.assertEqual(s["uzmanlik"], SP.GENERAL, (text, s))
            self.assertNotIn("backend", s["neden"], text)

    def test_weak_words_still_add_to_a_strong_signal(self):
        s = sec("Uç", "Sunucuya yeni bir sipariş endpoint'i ekle", katman="kod")
        self.assertEqual(s["uzmanlik"], "backend")
        self.assertEqual(s["puanlar"]["backend"], uzmanlik.PUAN_KELIME + uzmanlik.PUAN_ZAYIF)

    def test_a_backend_path_still_wins_with_a_generic_word(self):
        s = sec("Servis", "backend/src/main/java/OrderService.java servisini düzelt", katman="kod")
        self.assertEqual(s["uzmanlik"], "backend")

    def test_research_markers_route_only_reading_tiers(self):
        self.assertEqual(sec("Araştır", "Rakip uygulamaları araştır ve karşılaştır", katman="genel")["uzmanlik"],
                         SP.ANALYSIS)
        self.assertEqual(sec("Durum", "Salt okuma: son commit'leri listele", katman="kolay")["uzmanlik"], SP.ANALYSIS)
        # code work is never pulled to analiz by a research word or by the arge project
        self.assertEqual(sec("Araştır", "lib/login.dart hatasını araştır ve düzelt", katman="kod")["uzmanlik"],
                         SP.MOBILE)
        # (before 2026-12-10 this was genel; a README is now the Teknik yazar's — still never analiz)
        self.assertEqual(sec("Not", "README'yi düzelt", proje="arge", katman="kod")["uzmanlik"], SP.DOCS)

    def test_an_explicit_choice_still_wins_over_the_research_rule(self):
        s = self.arge(proje="arge", katman="genel", secilen="backend")
        self.assertEqual((s["uzmanlik"], s["kaynak"]), ("backend", SRC.MANUAL))


class LayoutTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def folder(self, *parts):
        p = os.path.join(self.root, *parts)
        os.makedirs(p, exist_ok=True)
        return p

    def touch(self, *parts):
        os.makedirs(os.path.join(self.root, *parts[:-1]), exist_ok=True)
        open(os.path.join(self.root, *parts), "w").close()

    def test_a_flutter_project_leans_to_mobil_for_kod_work(self):
        self.touch("kasa", "pubspec.yaml")
        self.folder("kasa", "lib")
        duzen = uzmanlik.proje_duzeni(os.path.join(self.root, "kasa"))
        self.assertEqual(duzen["egilim"], SP.MOBILE)
        s = sec("Çökme", "Bölüm 3'te oyun çöküyor, düzelt", katman="kod", duzen=duzen)
        self.assertEqual(s["uzmanlik"], SP.MOBILE)
        self.assertIn("pubspec.yaml", s["neden"])

    def test_the_layout_never_decides_a_reading_job(self):
        self.touch("kasa", "pubspec.yaml")
        duzen = uzmanlik.proje_duzeni(os.path.join(self.root, "kasa"))
        s = sec("Özet", "Yapılacaklar listesini özetle", katman="genel", duzen=duzen)
        self.assertEqual(s["uzmanlik"], SP.GENERAL)
        self.assertIn("belirsiz", s["neden"])

    def test_a_nested_flutter_app_is_found_two_levels_down(self):
        self.touch("harita", "apps", "mobile", "pubspec.yaml")
        self.touch("harita", "apps", "server", "build.gradle.kts")
        duzen = uzmanlik.proje_duzeni(os.path.join(self.root, "harita"))
        self.assertEqual(duzen["egilim"], SP.MOBILE)
        self.assertIn("backend", duzen["turler"])

    def test_a_maven_project_leans_to_backend(self):
        self.touch("atolye", "atolyeApi", "pom.xml")
        self.touch("atolye", "atolyeUI", "pom.xml")
        self.assertEqual(uzmanlik.proje_duzeni(os.path.join(self.root, "atolye"))["egilim"], "backend")

    def test_keywords_beat_the_layout(self):
        self.touch("blog", "mobile", "pubspec.yaml")
        self.touch("blog", "backend", "pom.xml")
        duzen = uzmanlik.proje_duzeni(os.path.join(self.root, "blog"))
        s = sec("Uç", "Sunucuya yeni bir API endpoint'i ekle", katman="kod", duzen=duzen)
        self.assertEqual(s["uzmanlik"], "backend")

    def test_the_scan_never_follows_a_symlink(self):
        other = self.folder("baska")
        open(os.path.join(other, "pubspec.yaml"), "w").close()
        proj = self.folder("proje")
        os.symlink(other, os.path.join(proj, "mobile"))
        os.symlink(os.path.join(other, "pubspec.yaml"), os.path.join(proj, "pubspec.yaml"))
        self.assertEqual(uzmanlik.proje_duzeni(proj)["egilim"], "")
        self.assertEqual(uzmanlik.proje_duzeni(os.path.join(proj, "mobile"))["egilim"], "")  # the folder itself

    def test_a_zim_path_is_never_scanned(self):
        self.touch("zim", "pubspec.yaml")
        self.assertEqual(uzmanlik.proje_duzeni(os.path.join(self.root, "zim"))["egilim"], "")
        self.touch("proje2", "zim", "pubspec.yaml")
        self.assertEqual(uzmanlik.proje_duzeni(os.path.join(self.root, "proje2"))["egilim"], "")

    def test_a_missing_folder_has_no_layout(self):
        self.assertEqual(uzmanlik.proje_duzeni(os.path.join(self.root, "yok"))["egilim"], "")
        self.assertEqual(uzmanlik.proje_duzeni(None)["egilim"], "")

    def test_only_names_are_read(self):
        self.touch("p", "pubspec.yaml")
        with open(os.path.join(self.root, "p", "pubspec.yaml"), "w") as f:
            f.write("backend api server")
        self.assertEqual(uzmanlik.proje_duzeni(os.path.join(self.root, "p"))["egilim"], SP.MOBILE)


class TierAndStepTest(unittest.TestCase):
    def test_a_review_job_is_test(self):
        s = sec("İnceleme", "Son değişikliği incele", katman="inceleme")
        self.assertEqual(s["uzmanlik"], "test")
        self.assertIn(T.REVIEW, s["neden"])

    def test_a_planning_job_without_signals_is_analiz(self):
        self.assertEqual(sec("Plan", "Bildirimler özelliğini işlere böl", katman="planlama")["uzmanlik"], SP.ANALYSIS)

    def test_workflow_review_steps_follow_the_step(self):
        s = sec("Kod incelemesi: x", "lib/a.dart", katman="inceleme", adim="kod-inceleme")
        self.assertEqual((s["uzmanlik"], s["kaynak"]), ("test", SRC.STEP))
        s = sec("Plan incelemesi: x", "backend/x.java", katman="inceleme", adim="plan-inceleme")
        self.assertEqual((s["uzmanlik"], s["kaynak"]), (SP.ANALYSIS, SRC.STEP))

    def test_the_plan_text_routes_a_kod_step(self):
        s = sec("Bildirim", "Bildirim ayarı eklensin", katman="kod",
                plan="1. backend/src/main/java/NotificationController.java ekle\n2. NotificationService.java")
        self.assertEqual(s["uzmanlik"], "backend")


class OverrideAndAmbiguityTest(unittest.TestCase):
    def test_an_explicit_choice_wins(self):
        s = sec("Giriş", "lib/login.dart düzelt", katman="kod", secilen="ui")
        self.assertEqual((s["uzmanlik"], s["kaynak"]), ("ui", SRC.MANUAL))
        self.assertIn("elle", s["neden"])  # prose

    def test_an_unknown_choice_is_refused(self):
        with self.assertRaises(uzmanlik.Gecersiz):
            sec("Giriş", "lib/login.dart", secilen="sre")  # devops is a role since 2026-12-10
        with self.assertRaises(uzmanlik.Gecersiz):
            uzmanlik.dogrula("Backend ")

    def test_a_tie_falls_back_to_genel(self):
        s = sec("Karışık", "lib/a.dart ve backend/src/B.java birlikte değişsin", katman="kod")
        self.assertEqual(s["uzmanlik"], SP.GENERAL)
        self.assertIn("belirsiz", s["neden"])

    def test_nothing_at_all_is_genel(self):
        s = sec("Durum", "Projenin durumunu yaz", katman="kolay")
        self.assertEqual((s["uzmanlik"], s["kaynak"]), (SP.GENERAL, SRC.RULE))
        self.assertEqual(s["neden"], f"belirsiz → {SP.GENERAL}")


class ContractTest(unittest.TestCase):
    def test_the_section_names_the_role_and_its_rules(self):
        text = uzmanlik.sozlesme_bolumu("backend", "opus")
        self.assertIn("Rolün: Kıdemli Backend", text)
        for word in ("Yetkinlik", "Önce oku", "Teslim", "Dur ve sor", "Asla"):
            self.assertIn(word, text)
        self.assertLessEqual(len(text), uzmanlik.SOZLESME_SINIRI)
        self.assertTrue(text.startswith("\n- "))

    def test_no_shipped_profile_is_cut_and_the_never_rules_come_first(self):
        for key in uzmanlik.profiller():
            for model in ("haiku", "sonnet", "opus", "fable"):
                text = uzmanlik.sozlesme_bolumu(key, model)
                self.assertFalse(text.endswith("…"), (key, model, len(text)))
        text = uzmanlik.sozlesme_bolumu(SP.MOBILE, "opus")
        self.assertLess(text.index("Asla:"), text.index("Yetkinlik:"))
        self.assertIn("AndroidManifest.xml", text)

    def test_no_section_without_a_known_specialisation(self):
        self.assertEqual(uzmanlik.sozlesme_bolumu("", "opus"), "")
        self.assertEqual(uzmanlik.sozlesme_bolumu("uydurma", "opus"), "")

    def test_a_long_profile_is_cut(self):
        prof = dict(uzmanlik.profiller()["ui"])
        prof[RK.SKILLS] = ["x" * 400] * 6
        text = uzmanlik.sozlesme_bolumu("ui", "sonnet", profiller={"ui": prof})
        self.assertLessEqual(len(text), uzmanlik.SOZLESME_SINIRI)
        self.assertIn("Rolün: Uzman UI", text)


class NotesTest(unittest.TestCase):
    def test_the_notes_are_written_once_and_only_when_changed(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault = os.path.join(tmp, "OFIS")
            os.makedirs(vault)
            written = uzmanlik.yaz_notlar(vault)
            self.assertEqual(sorted(written), sorted(uzmanlik.profiller()))
            with open(os.path.join(vault, names.VAULT_DIRS.STAFF, SP.MOBILE + ".md"), encoding="utf-8") as f:
                text = f.read()
            self.assertIn(f"{names.FM_KEYS.KIND}: {names.KIND.ROLE_PROFILE}", text)
            self.assertIn("# Mobil", text)
            self.assertIn("*.dart", text)
            self.assertIn(f"{names.REPO_DIRS.ROLES}/{SP.MOBILE}.json", text)
            self.assertEqual(uzmanlik.yaz_notlar(vault), [])

    def test_never_through_a_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            vault = os.path.join(tmp, "OFIS")
            os.makedirs(vault)
            other = os.path.join(tmp, "baska")
            os.makedirs(other)
            os.symlink(other, os.path.join(vault, names.VAULT_DIRS.STAFF))
            self.assertEqual(uzmanlik.yaz_notlar(vault), [])
            self.assertEqual(os.listdir(other), [])


class EnglishSpellingTest(unittest.TestCase):
    """names boundary (S4): role files with new file names and keys, and briefs / tiers in the new spellings."""

    def test_old_turkish_role_files_read_like_the_english_ones(self):
        # the shipped files carry the English names since stage 2; a folder of the old files reads the same
        source = uzmanlik.role_dir()
        self.assertEqual(sorted(os.listdir(source)), sorted(f"{s}.json" for s in names.SPECIALTY))
        with tempfile.TemporaryDirectory() as tmp:
            for n in os.listdir(source):
                if not n.endswith(".json"):
                    continue
                with open(os.path.join(source, n), encoding="utf-8") as f:
                    data = json.load(f)
                self.assertEqual(data[RK.NAME] + ".json", n)
                old = {(names.ROLE_KEYS.entry(k).old or (k,))[0]: v for k, v in data.items()}
                old["ad"] = (names.SPECIALTY.entry(data[RK.NAME]).old or (data[RK.NAME],))[0]
                with open(os.path.join(tmp, old["ad"] + ".json"), "w", encoding="utf-8") as f:
                    json.dump(old, f)
            self.assertIn("mobil.json", os.listdir(tmp))
            self.assertEqual(uzmanlik.profiller(folder=tmp, cache=False),
                             uzmanlik.profiller(folder=source, cache=False))
        self.assertEqual(uzmanlik.ROLE_DIRS[0], os.path.join(uzmanlik.ROOT, "roles"))  # the new folder first

    def test_an_english_brief_and_tier_route_like_the_turkish_ones(self):
        tr = uzmanlik.sec("Giriş ekranı", {"hedef": "Giriş ekranındaki butonu düzelt", "dosyalar": ["web/src/Login.tsx"]},
                          katman="kod")
        en = uzmanlik.sec("Giriş ekranı", {"goal": "Giriş ekranındaki butonu düzelt", "files": ["web/src/Login.tsx"]},
                          katman="code")
        self.assertEqual(en["uzmanlik"], tr["uzmanlik"])
        self.assertEqual(uzmanlik.dogrula("mobile"), uzmanlik.dogrula(SP.MOBILE))


if __name__ == "__main__":
    unittest.main()
