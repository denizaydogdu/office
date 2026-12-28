"""Tests for bin/notion.py: the one-way Notion copy, against a small fake of Notion's API on this computer."""
import json
import os
import sys
import tempfile
import threading
import unittest
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bin"))
sys.path.insert(0, HERE)
import sahip_yasaklari  # noqa: E402,F401 — neutral privacy rules
import ayarlar  # noqa: E402
import names  # noqa: E402
import notion  # noqa: E402

ANAHTAR = "ntn_" + "a1B2" * 10
UST = "0" * 31 + "1"
NOW = 1_800_000_000.0


class Sahte:
    """Pages in memory; ariza: a list of (status, body, headers, save the write?) answered before the normal ones."""

    def __init__(self):
        self.sayfalar = {UST: {"ust": None, "baslik": "Ofis", "metin": "", "cop": False}}
        self.istekler, self.ariza = [], []
        dis = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def cevap(self, kod, data, basliklar=None):
                ham = json.dumps(data).encode()
                self.send_response(kod)
                for k, v in {"Content-Length": str(len(ham)), **(basliklar or {})}.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(ham)

            def islet(self):
                n = int(self.headers.get("Content-Length") or 0)
                govde = json.loads(self.rfile.read(n)) if n else None
                yol = urlsplit(self.path)
                dis.istekler.append((self.command, yol.path, govde, dict(self.headers)))
                if dis.ariza:
                    kod, data, basliklar, kaydet = dis.ariza.pop(0)
                    if kaydet:
                        dis.yanit(self.command, yol, govde)
                    if kod is None:
                        self.close_connection = True
                        return self.connection.close()
                    return self.cevap(kod, data, basliklar)
                if self.headers.get("Authorization") != f"Bearer {ANAHTAR}":
                    return self.cevap(401, {"code": "unauthorized", "message": "SECRET TEXT"})
                self.cevap(*dis.yanit(self.command, yol, govde))

            do_GET = do_POST = do_PATCH = islet
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.taban = f"http://127.0.0.1:{self.httpd.server_port}/v1/"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def yanit(self, yontem, yol, govde):
        parca = yol.path.split("/")[2:]
        yok = 404, {"code": "object_not_found"}
        if yontem == "POST":
            ust = govde["parent"]["page_id"]
            if ust not in self.sayfalar or self.sayfalar[ust]["cop"]:
                return yok
            no = f"{len(self.sayfalar) + 1:032x}"
            self.sayfalar[no] = {"ust": ust, "baslik": govde["properties"]["title"]["title"][0]["text"]["content"],
                                 "metin": govde.get("markdown", ""), "cop": False}
            return 200, {"object": "page", "id": f"{no[:8]}-{no[8:12]}-{no[12:16]}-{no[16:20]}-{no[20:]}"}
        s = self.sayfalar.get(parca[1])
        if s is None:
            return yok
        if parca[0] == "blocks":
            hepsi = [k for k, v in self.sayfalar.items() if v["ust"] == parca[1] and not v["cop"]]
            bas = int((parse_qs(yol.query).get("start_cursor") or ["0"])[0])
            return 200, {"results": [{"type": "child_page", "id": k, "child_page": {"title": self.sayfalar[k]["baslik"]}}
                                     for k in hepsi[bas:bas + 1]],
                         "has_more": bas + 1 < len(hepsi), "next_cursor": str(bas + 1)}
        if yontem == "PATCH":
            if s["cop"]:
                return 400, {"code": "validation_error"}
            s["metin"] = govde["replace_content"]["new_str"]
            return 200, {"object": "page_markdown"}
        return 200, {"object": "page", "id": parca[1], "in_trash": s["cop"]}

    def alt(self, baslik_parcasi):
        return [v for v in self.sayfalar.values() if baslik_parcasi in v["baslik"]]

    def yazilan(self):
        return [i for i in self.istekler if i[0] != "GET"]


class Temel(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.vault = os.path.join(os.path.realpath(self.tmp.name), "Notlar")
        self.durum = os.path.join(self.tmp.name, "state")
        self.config = os.path.join(self.tmp.name, "office.json")
        os.makedirs(self.vault)
        self.n = Sahte()
        self.addCleanup(self.n.httpd.server_close)
        self.addCleanup(self.n.httpd.shutdown)
        self.kayitli = ANAHTAR
        self.komutlar, self.silme = [], 0

        def kasa(args, girdi=None):
            self.komutlar.append(args)
            if args[0] == "-i":
                self.kayitli = girdi.split()[-1]
            if args[0].startswith("delete"):
                self.kayitli = None
                return self.silme, ""
            return (0, self.kayitli + "\n") if args[0].startswith("find") and self.kayitli else (1, "")
        p = patch.object(notion, "_kasa_komutu", kasa)
        p.start()
        self.addCleanup(p.stop)
        once = datetime.fromtimestamp(NOW - 1000).astimezone().isoformat()
        self.cfg = {"language": "tr", "vault_folder": self.vault,
                    "projects": {"blog": {"path": "/x"}, "shop": {"path": "/y"},
                                 "kapali": {"path": "/z", "isolation": {"model_host": "opencode.ai"}}},
                    "notion": {"enabled": True, "page": UST, "projects": {"blog": once}}}
        self.once = once
        self.simdi = NOW
        self.k = notion.NotionKopya(lambda: self.cfg, self.durum, taban=self.n.taban, saat=lambda: self.simdi,
                                    uyu=lambda s: None)

    def yaz(self, klasor, ad, metin, proje="blog", an=NOW - 100, dogum=NOW - 200, **ek):
        yol = os.path.join(self.vault, klasor)
        os.makedirs(yol, exist_ok=True)
        yol = os.path.join(yol, ad + ".md")
        with open(yol, "w", encoding="utf-8") as f:
            tarih = datetime.fromtimestamp(dogum).strftime("%Y-%m-%dT%H:%M:%S") if dogum else ""
            ek = {"asked": tarih} if klasor == "Decisions" else {"written": tarih, **ek}
            f.write(f"---\nproject: {proje}\nsession: gizli-oturum\n" + "".join(f"{k}: {v}\n" for k, v in ek.items())
                    + f"---\n{metin}")
        os.utime(yol, (an, an))
        return yol

    def kayit(self):
        with open(os.path.join(self.durum, "notion", "pages.json"), encoding="utf-8") as f:
            return json.load(f)


class KopyaTest(Temel):
    def test_a_report_and_a_decision_go_under_their_own_pages_and_a_change_replaces_the_page(self):
        self.yaz("Reports", "g1", "# blog — Giriş\n\nBitti.\n")
        self.yaz("Decisions", "2026-12-26-soru", "# Soru\n\nHangisi?\n")
        self.assertEqual(self.k.tur(), 2)
        rapor, = self.n.alt("g1")
        self.assertEqual(rapor["baslik"], "blog — Giriş · g1")
        self.assertEqual(self.n.sayfalar[rapor["ust"]]["baslik"], "Raporlar")
        self.assertEqual(self.n.sayfalar[self.n.alt("2026-12-26-soru")[0]["ust"]]["baslik"], "Kararlar")
        self.assertIn("Bitti.", rapor["metin"])
        self.assertNotIn("gizli-oturum", rapor["metin"])
        yazi = len(self.n.yazilan())
        self.assertEqual(self.k.tur(), 0)  # nothing changed: nothing goes
        self.yaz("Decisions", "2026-12-26-soru", "# Soru\n\nHangisi?\n\n## Answer\n\nA\n", an=NOW - 50)
        self.assertEqual(self.k.tur(), 1)
        self.assertEqual([i[0] for i in self.n.yazilan()[yazi:]], ["PATCH"])
        self.assertIn("## Answer", self.n.alt("2026-12-26-soru")[0]["metin"])
        o = notion.ozet(self.cfg, self.durum)
        self.assertEqual((o["gonderilen"], o["bekleyen"], o["hata"]), (2, 0, ""))
        self.assertEqual(self.n.istekler[0][3]["Notion-Version"], "2026-12-01")

    def test_only_what_the_owner_ticked_leaves(self):
        self.yaz("Reports", "baska", "# x\n", proje="shop")
        self.yaz("Reports", "ikisi", "# x\n", proje="blog, shop")
        self.yaz("Reports", "projesiz", "# x\n", proje="")
        self.yaz("Reports", "eski", "# x\n", an=NOW - 5000)
        self.yaz("Reports", "yeni-yaziliyor", "# x\n", an=NOW - 1)
        self.yaz("Reports", "ozel", "# x\n\nparola burada\n")
        self.yaz("Jobs", "is", "# x\n")
        gun = datetime.fromtimestamp(NOW).strftime("%Y-%m-%d")
        self.yaz("Summaries", gun, "# Özet\n")
        self.yaz("Summaries", "2026-12-26", "# Eski özet, bugün dokunuldu\n")
        self.yaz("Decisions", "eski-kart", "# Eski soru, bugün cevaplandı\n", dogum=NOW - 5000)
        self.yaz("Decisions", "tarihsiz", "# x\n", dogum=None)
        self.yaz("Reports", "eski-grup", "# x\n", version=2, started="2020-01-01T10:00:00")
        self.cfg["notion"]["projects"]["kapali"] = self.once
        self.yaz("Reports", "yalitilmis", "# x\n", proje="kapali")
        os.symlink(self.yaz("Jobs", "hedef", "# x\n"), os.path.join(self.vault, "Reports", "bag.md"))
        with patch.object(notion.adimlar, "forbidden", lambda t: "parola" in t):
            self.assertEqual(self.k.tur(), 0)
        self.assertEqual(self.n.istekler, [])
        self.assertEqual(notion.ozet(self.cfg, self.durum)["gizli"], 1)
        self.cfg["notion"]["summaries_since"] = self.once
        self.assertEqual(self.k.tur(), 0)  # the summary would tell about the isolated project
        self.assertIn("kapali", notion.ozet(self.cfg, self.durum)["hata"])
        del self.cfg["projects"]["kapali"]
        with patch.object(notion.adimlar, "forbidden", lambda t: "parola" in t):
            self.assertEqual(self.k.tur(), 1)
        self.assertEqual(len(self.n.alt(gun)), 1)
        self.assertEqual(self.n.alt("2026-12-26"), [])

    def test_a_report_leaves_without_its_quotes_of_command_output(self):
        for ad, baslik in (("g1", "Corrections"), ("g2", "Düzeltmeler")):
            self.yaz("Reports", ad, f"# x\n\n## Totals\n\nbir\n\n## {baslik}\n\n| a | db://gizli |\n\n## Son\n\niki\n")
        self.assertEqual(self.k.tur(), 2)
        for ad in ("g1", "g2"):
            metin = self.n.alt(ad)[0]["metin"]
            self.assertNotIn("gizli", metin)
            self.assertIn("## Son\n\niki", metin)

    def test_a_rewritten_report_follows_its_copy(self):
        self.yaz("Reports", "g1", "# x\n")
        self.k.tur()
        self.yaz("Reports", "g1", "# x\n\nyeni\n", an=NOW - 50, version=2, started="2020-01-01T10:00:00")
        self.assertEqual(self.k.tur(), 1)
        self.assertIn("yeni", self.n.alt("g1")[0]["metin"])

    def test_off_or_broken_settings_send_nothing(self):
        self.yaz("Reports", "g1", "# x\n")
        for degisen in ({"enabled": False}, {"enabled": "true"}, {"page": "x"}, {"projects": {"blog": "dün"}}, {"projects": ["blog"]}):
            with patch.dict(self.cfg["notion"], degisen):
                self.assertEqual(self.k.tur(), 0, degisen)
        self.assertEqual(self.n.istekler, [])

    def test_switching_off_stops_a_running_round(self):
        self.yaz("Reports", "g1", "# x\n", an=NOW - 200)
        self.yaz("Reports", "g2", "# x\n")
        asil = self.k._gonder

        def gonder(*a):
            out = asil(*a)
            self.cfg = {**self.cfg, "notion": {**self.cfg["notion"], "enabled": False}}
            return out
        self.k._gonder = gonder
        self.assertEqual(self.k.tur(), 1)
        self.assertEqual(self.n.alt("g2"), [])

    def test_switching_off_stops_the_next_request_of_a_note(self):
        self.yaz("Reports", "g1", "# x\n")
        asil = notion.istek

        def istek(*a, **kw):
            out = asil(*a, **kw)
            self.cfg = {**self.cfg, "notion": {**self.cfg["notion"], "enabled": False}}
            return out
        with patch.object(notion, "istek", istek):
            self.assertEqual(self.k.tur(), 0)
        self.assertEqual(len(self.n.istekler), 1)  # the kind's page; the note itself stayed

    def test_an_unknown_create_is_found_by_the_title_it_was_sent_with(self):
        self.yaz("Reports", "g0", "# a\n", an=NOW - 300)
        self.k.tur()
        self.yaz("Reports", "g1", "# Eski ad\n")
        self.n.ariza = [(504, {}, None, True)]
        self.k.tur()
        self.yaz("Reports", "g1", "# Yeni ad\n", an=NOW - 50)
        self.simdi += 4000
        self.assertEqual(self.k.tur(), 1)
        self.assertEqual(len(self.n.alt("g1")), 1)

    def test_an_unknown_create_is_looked_up_and_never_made_twice(self):
        self.yaz("Reports", "g1", "# x\n")
        for ariza in ((503, {"code": "service_unavailable"}, None, True), (None, None, None, True)):
            self.n.ariza = [ariza]  # the page of the kind: saved, but its answer is lost
            self.assertEqual(self.k.tur(), 0)
            self.assertIn("ulaşılamadı", notion.ozet(self.cfg, self.durum)["hata"])
            self.assertEqual(self.k.tur(), 0)  # still waiting
            self.simdi += 4000
            self.assertEqual(self.k.tur(), 1)
            self.assertEqual((len(self.n.alt("Raporlar")), len(self.n.alt("g1"))), (1, 1))
            self.n.sayfalar = {UST: self.n.sayfalar[UST]}
            os.remove(os.path.join(self.durum, "notion", "pages.json"))
        # the note itself, among several pages (the listing is paged), after a restart
        self.k.tur()
        self.yaz("Reports", "g2", "# y\n")
        self.n.ariza = [(504, {}, None, True)]
        self.k.tur()
        self.simdi += 4000
        k2 = notion.NotionKopya(lambda: self.cfg, self.durum, taban=self.n.taban, saat=lambda: self.simdi, uyu=lambda s: None)
        self.assertEqual(k2.tur(), 1)
        self.assertEqual(len(self.n.alt("g2")), 1)
        self.assertNotIn("denendi", json.dumps(self.kayit()))

    def test_a_503_that_names_the_saved_page_needs_no_search(self):
        self.yaz("Reports", "g1", "# x\n")
        self.n.ariza = [(503, {"additional_data": {"committed_resource_id": f"{2:032x}"}}, None, True)]
        self.assertEqual(self.k.tur(), 1)
        self.assertEqual(len(self.n.alt("Raporlar")), 1)

    def test_limits_and_a_refused_key_wait(self):
        self.yaz("Reports", "g1", "# x\n")
        self.n.ariza = [(429, {"code": "rate_limited"}, {"Retry-After": "7"}, False)]
        self.k.tur()
        self.assertEqual(self.k.bekle_son, self.simdi + 7)
        self.simdi += 6
        self.k.tur()
        self.assertEqual(len(self.n.istekler), 1)
        self.simdi += 2
        self.assertEqual(self.k.tur(), 1)
        self.yaz("Reports", "g1", "# x2\n", an=NOW - 60)
        self.kayitli = "ntn_" + "z" * 40
        satirlar = []
        self.k.log = satirlar.append
        self.k.tur()
        self.assertEqual(self.k.bekle_son, self.simdi + 3600)
        self.assertNotIn("SECRET", " ".join(satirlar))
        self.assertIn("anahtarı kabul etmedi", notion.ozet(self.cfg, self.durum)["hata"])
        self.kayitli = ANAHTAR
        self.k.hemen()  # a save on the Settings tab
        self.assertEqual(self.k.tur(), 1)
        self.assertEqual(notion.ozet(self.cfg, self.durum)["hata"], "")

    def test_a_blocked_connection_is_not_tried_again_soon(self):
        self.yaz("Reports", "g1", "# x\n")
        self.n.ariza = [(429, {"additional_data": {"reason": "public_api_request_blocked"}}, None, False)]
        self.k.tur()
        self.assertEqual(self.k.bekle_son, self.simdi + 24 * 3600)

    def test_a_copy_deleted_in_notion_stays_deleted_and_a_deleted_kind_page_comes_back(self):
        self.yaz("Reports", "g1", "# x\n")
        self.k.tur()
        self.n.alt("g1")[0]["cop"] = True
        self.yaz("Reports", "g1", "# x2\n", an=NOW - 60)
        self.k.tur()
        self.yaz("Reports", "g1", "# x3\n", an=NOW - 50)
        self.assertEqual(self.k.tur(), 0)
        self.assertEqual(len(self.n.alt("g1")), 1)
        self.n.alt("Raporlar")[0]["cop"] = True
        self.yaz("Reports", "g2", "# y\n")
        self.k.tur()
        self.assertEqual(self.k.tur(), 1)
        self.assertEqual([s["cop"] for s in self.n.alt("Raporlar")], [True, False])

    def test_a_refused_text_waits_for_a_new_one(self):
        self.yaz("Reports", "g1", "# x\n")
        self.k.tur()
        self.yaz("Reports", "g1", "# x2\n", an=NOW - 60)
        self.n.ariza = [(400, {"code": "validation_error"}, None, False)]
        self.k.tur()
        n = len(self.n.istekler)
        self.k.tur()
        self.assertEqual(len(self.n.istekler), n)
        self.assertEqual(notion.ozet(self.cfg, self.durum)["reddedilen"], 1)
        self.yaz("Reports", "g1", "# x3\n", an=NOW - 50)
        self.assertEqual(self.k.tur(), 1)
        self.assertEqual(notion.ozet(self.cfg, self.durum)["reddedilen"], 0)

    def test_a_damaged_record_stops_the_copy(self):
        self.yaz("Reports", "g1", "# x\n")
        os.makedirs(os.path.join(self.durum, "notion"))
        with open(os.path.join(self.durum, "notion", "pages.json"), "w") as f:
            f.write("{")
        self.assertEqual(self.k.tur(), 0)
        self.assertEqual(self.n.istekler, [])
        self.assertIn("iki kez", notion.ozet(self.cfg, self.durum)["hata"])

    def test_the_record_names_the_note_and_holds_neither_text_nor_key(self):
        self.yaz("Reports", "g1", "# x\n\nmetin-burada\n")
        self.k.tur()
        hepsi = ""
        for ad in os.listdir(os.path.join(self.durum, "notion")):
            with open(os.path.join(self.durum, "notion", ad), encoding="utf-8") as f:
                hepsi += f.read()
        self.assertIn('"operation": "create"', hepsi)
        self.assertNotIn("metin-burada", hepsi)
        self.assertNotIn(ANAHTAR, hepsi)

    def test_a_redirect_is_not_followed(self):
        self.n.ariza = [(302, {}, {"Location": self.n.taban + "pages/" + UST}, False)]
        with self.assertRaises(notion.Red):
            notion.istek(ANAHTAR, "GET", f"pages/{UST}", taban=self.n.taban)
        self.assertEqual(len(self.n.istekler), 1)


class MetinTest(unittest.TestCase):
    def test_blocks_and_literal_text(self):
        self.assertEqual(notion.cevir("Bir\niki\n## Baslik\n- a\n  devam\n- b\nson\n| a | b |\n|---|---|\n| [[x\\|y]] | <1 |"),
                         "Bir\\\niki\n\n## Baslik\n\n- a\n  devam\n- b\n\nson\n\n| a | b |\n|---|---|\n| y | \\<1 |")
        self.assertEqual(notion.cevir("~$0.4 / $6, <b>, [[Not#B|ad]], [[Not]], `<x> $1` [y](/tmp/a) ![r](r.png) [w](https://a.b)"),
                         "~\\$0.4 / \\$6, \\<b>, ad, Not, `<x> $1` y r [w](https://a.b)")

    def test_code_stays_as_it_is_and_is_always_closed(self):
        self.assertEqual(notion.cevir("a\n```sh\necho <x> $1\n\n\n# yorum\n```\nb"),
                         "a\n\n```sh\necho <x> $1\n\n\n# yorum\n```\n\nb")
        self.assertEqual(notion.cevir("```\n<x>"), "```\n<x>\n```")
        self.assertEqual(notion.cevir("> ```\n> <x>\nson"), "> ```\n> <x>\n> ```\n\nson")
        self.assertEqual(notion.cevir("> ```\n> <x>\n> ```\n> son <y>"), "> ```\n> <x>\n> ```\n> son \\<y>")
        self.assertEqual(notion.cevir("> a\n> b"), "> a\\\n> b")

    def test_comments_stay_hidden(self):
        self.assertEqual(notion.cevir("a <!-- x --> b\n<!-- c\nd\n--> e\n`<!-- kod`\nf"), "a  b\\\ne\\\n`<!-- kod`\\\nf")

    def test_an_unclosed_comment_hides_nothing(self):
        self.assertEqual(notion.cevir("> - eksik <!-- isaret\n\n## Security\n\nBULGU --> var"),
                         "> - eksik \\<!-- isaret\n\n## Security\n\nBULGU --> var")
        self.assertEqual(notion.cevir("a <!-- b\nc"), "a \\<!-- b\\\nc")

    def test_a_long_note_is_cut_with_a_line_that_says_so(self):
        baslik, metin = notion.sayfa_metni("n", "# B\n" + "x\n" * 5000, ["blog"], {"language": "tr"})
        self.assertEqual(baslik, "B · n")
        self.assertLess(metin.count("\n"), 3 * notion.MAX_SATIR)
        self.assertTrue(metin.endswith("not klasöründe."))

    def test_page_links(self):
        no = "1a2b3c4d5e6f708192a3b4c5d6e7f809"
        for link in (f"https://www.notion.so/ekip/Ofis-{no}?pvs=4", f"https://notion.so/{no}", no,
                     f"https://app.notion.com/p/{no}", "https://www.notion.so/1a2b3c4d-5e6f-7081-92a3-b4c5d6e7f809"):
            self.assertEqual(notion.sayfa_no(link), no, link)
        for link in ("", None, "https://www.notion.so/", f"https://evil.example/{no}", f"http://www.notion.so/{no}",
                     f"https://notion.so.evil.example/{no}", "https://www.notion.so/deadbeef"):
            self.assertIsNone(notion.sayfa_no(link), link)


class AyarTest(Temel):
    def setUp(self):
        super().setUp()
        self.kayitli = None
        self.cfg.pop("notion")
        with open(self.config, "w") as f:
            json.dump(self.cfg, f)
        p = patch.object(notion, "API", self.n.taban)
        p.start()
        self.addCleanup(p.stop)
        asil = notion.kaydet
        p = patch.object(notion, "kaydet", lambda c, d, g: asil(c, d, g, taban=self.n.taban))
        p.start()
        self.addCleanup(p.stop)

    def dosya(self):
        with open(self.config) as f:
            return json.load(f)

    def kaydet(self, **kw):
        ayarlar.islem(self.config, self.durum, {"islem": "notion", **kw})
        return self.dosya().get("notion")

    def ac(self, **kw):
        return self.kaydet(**{"acik": True, "sayfa": f"https://www.notion.so/Ofis-{UST}", "anahtar": ANAHTAR,
                              "projeler": ["blog"], "ozetler": False, **kw})

    def red(self, **kw):
        once = self.dosya()
        with self.assertRaises(ayarlar.Hata) as e:
            self.ac(**kw)
        self.assertEqual(self.dosya(), once)
        self.assertNotIn("SECRET", str(e.exception))
        return [getattr(x, "alan", "") for x in e.exception.hatalar]

    def test_switching_on_checks_the_page_and_keeps_the_key_out_of_the_file(self):
        b = self.ac()
        self.assertEqual((b["enabled"], b["page"], list(b["projects"])), (True, UST, ["blog"]))
        self.assertEqual(self.kayitli, ANAHTAR)
        del self.cfg["projects"]["kapali"]
        self.assertNotIn(ANAHTAR, json.dumps(self.dosya()) + json.dumps(self.komutlar))
        self.assertNotIn(ANAHTAR, json.dumps(ayarlar.ozet(self.dosya(), self.durum), default=str))
        ilk = b["projects"]["blog"]
        with open(self.config, "w") as f:
            json.dump({**self.cfg, "notion": {**b, "projects": {"blog": self.once}}}, f)
        b = self.ac(anahtar="", projeler=["blog", "shop"], ozetler=True)
        self.assertEqual(b["projects"]["blog"], self.once)  # an already ticked project keeps its start
        self.assertGreaterEqual(b["projects"]["shop"], ilk)
        self.assertIn("summaries_since", b)

    def test_switching_off_deletes_the_key_and_on_again_starts_anew(self):
        self.ac()
        with open(self.config, "w") as f:
            json.dump({**self.cfg, "notion": {"enabled": True, "page": UST, "projects": {"blog": self.once}}}, f)
        self.assertFalse(self.kaydet(acik=False)["enabled"])
        self.assertIsNone(self.kayitli)
        self.silme = 51
        self.assertFalse(ayarlar.islem(self.config, self.durum, {"islem": "notion", "acik": False})["anahtar_tamam"])
        self.silme = 44
        self.assertTrue(ayarlar.islem(self.config, self.durum, {"islem": "notion", "acik": False})["anahtar_tamam"])
        self.assertEqual(self.red(anahtar=""), ["anahtar"])
        self.assertNotEqual(self.ac()["projects"]["blog"], self.once)

    def test_what_is_refused(self):
        self.assertEqual(self.red(sayfa="https://example.com"), ["sayfa"])
        self.assertEqual(self.red(sayfa="f" * 32), ["sayfa"])  # not shared with the connection
        self.assertEqual(self.red(anahtar="ntn_" + "b" * 40), ["anahtar"])
        self.assertEqual(self.red(anahtar="kisa"), ["anahtar"])
        self.assertEqual(self.red(anahtar=ANAHTAR + "\n-w x"), ["anahtar"])
        self.assertEqual(self.red(projeler=[]), ["projeler"])
        self.assertEqual(self.red(projeler=["yok"]), ["projeler"])
        self.assertEqual(self.red(projeler=["kapali"]), ["projeler"])
        self.assertEqual(self.red(ozetler=True), ["ozetler"])
        with patch.object(ayarlar, "yaz", side_effect=OSError), self.assertRaises(OSError):
            self.ac()  # the settings could not be written: the new key does not stay either
        self.assertIsNone(self.kayitli)
        self.red(projeler="blog")
        self.red(baska=1)
        self.n.sayfalar[UST]["cop"] = True
        self.assertEqual(self.red(), ["sayfa"])
        self.assertIsNone(self.kayitli)

    def test_a_deleted_project_leaves_the_block(self):
        self.ac(projeler=["blog", "shop"])
        ayarlar.islem(self.config, self.durum, {"islem": "proje-sil", "ad": "shop"})
        self.assertEqual(list(self.dosya()["notion"]["projects"]), ["blog"])

    def test_the_real_keychain_is_never_used_by_a_test(self):
        patch.stopall()
        with patch.dict(os.environ, {"OFIS_TEST": "1"}), patch.object(notion.subprocess, "run") as run:
            self.assertIsNone(notion.anahtar_oku())
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
