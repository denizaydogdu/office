"""Tests for the first start (bin/first_run.py): the answers' checks, the office.json they make, the setup server's
doors, and server.py's choice between the setup page and the office. Nothing here touches the real home folder."""
import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import webkopya  # noqa: E402
import sahip_yasaklari  # noqa: E402,F401

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bin"))
import first_run  # noqa: E402
import launch  # noqa: E402
import names  # noqa: E402

C, P = names.CONFIG, names.CONFIG.PROJECTS
E = C.EXTERNAL_CODER
NODE = shutil.which("node")


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(os.path.realpath(tmp.name))
        env = mock.patch.dict(os.environ, {"HOME": str(self.home)})
        env.start()
        self.addCleanup(env.stop)
        for patch in (mock.patch.object(launch, "is_forbidden_path", lambda p: "gizli-is" in str(p)),
                      mock.patch.object(launch, "folder_trusted", lambda p, config=None: False)):
            patch.start()
            self.addCleanup(patch.stop)
        for name in ("ornek", "Blog_Yazilari", "gizli-is"):
            (self.home / "Dev" / name / ".git").mkdir(parents=True)
        (self.home / "Dev" / "belgeler").mkdir()  # not a git project
        self.target = self.home / "ofis" / "office.json"
        self.target.parent.mkdir()

    def answers(self, **over):
        return {"dil": "tr", "ofis_adi": "Atölye", "sahip_adi": "Ayşe", "uyelikler": {"codex": True, "opencode_go": False, "openrouter": False},
                "birinci": "claude", "ikinci": "codex", "kendiliginden": True,
                "notlar": "~/Notlar/Vault/Office", "arge": "~/ofis-arge",
                "projeler": [{"ad": "ornek", "path": "~/Dev/ornek", "description": "Örnek uygulama", "dis": True,
                              "ucretsiz": False}],
                "sinirlar": {"es_zamanli": 2, "proje_basina": 1, "sirada": 5, "onay": 2},
                "gizlilik": {"yasak_yollar": ["ozel-is"], "ozel_klasorler": [], "yasak_kelimeler": ["parola"]},
                "otomatik": False, **over}

    def fields(self, step, **over):
        return [e.alan for e in first_run.check(self.answers(**over), step)]


class CheckTest(Base):
    def test_good_answers_pass_every_step(self):
        for step in first_run.STEPS:
            self.assertEqual(first_run.check(self.answers(), step), [], step)

    def test_each_step_names_the_wrong_field(self):
        self.assertEqual(self.fields("ad", sahip_adi=""), ["sahip_adi"])
        self.assertEqual(self.fields("ad", ofis_adi=" "), ["ofis_adi"])
        self.assertEqual(self.fields("ad", dil="de"), ["dil"])
        self.assertEqual(self.fields("uyelik", uyelikler={"codex": True}), ["uyelikler"])
        self.assertEqual(self.fields("secim", uyelikler={"codex": False, "opencode_go": False, "openrouter": False}), ["ikinci"])
        self.assertEqual(self.fields("sinirlar", sinirlar={"es_zamanli": 99}), ["es_zamanli"])
        self.assertEqual(self.fields("sinirlar", sinirlar={"es_zamanli": None}), ["es_zamanli"])
        self.assertEqual(self.fields("ozet", otomatik="evet"), ["otomatik"])

    def test_the_membership_step_does_not_judge_the_later_choice(self):
        # Codex unticked after it was chosen: the choice step says so, not this one
        self.assertEqual(self.fields("uyelik", uyelikler={"codex": False, "opencode_go": False, "openrouter": False}), [])

    def test_the_notes_folder_must_lie_inside_a_vault(self):
        (self.home / "Library").mkdir()  # as on every Mac: told by the folder itself, not its name
        for bad in ("", "Notlar/Office", "~", "~/Office", "~/Documents", "~/Documents/Office", "/", "~/.ssh/Office",
                    str(ROOT / "notlar" / "Office"), "~/Library/Office"):
            self.assertEqual(self.fields("notlar", notlar=bad), ["notlar"], bad)
        icloud = "~/Library/Mobile Documents/iCloud~md~obsidian/Documents/Vault/Office"
        self.assertEqual(self.fields("notlar", notlar=icloud), [])
        (self.home / "Notlar").mkdir()
        (self.home / "Notlar" / "dosya").write_text("x")
        self.assertEqual(self.fields("notlar", notlar="~/Notlar/dosya"), ["notlar"])

    def test_the_research_folder_stays_out_of_the_vault(self):
        for bad in ("~/Notlar/Vault/arge", "~/Notlar", "~"):
            self.assertEqual(self.fields("notlar", arge=bad), ["arge"], bad)

    def test_a_project_error_names_its_row_and_field(self):
        good = self.answers()["projeler"][0]
        rows = [good, {**good, "ad": "yok", "path": "~/Dev/yok"}, {**good, "ad": "Büyük"}, {**good, "ad": "ornek"}]
        got = self.fields("projeler", projeler=rows)
        self.assertIn("1.path", got)
        self.assertIn("2.ad", got)
        self.assertIn("3.ad", got)  # the same name twice
        self.assertNotIn("0.ad", got)
        self.assertEqual(self.fields("projeler", projeler=[]), [])
        self.assertEqual(self.fields("projeler", projeler=[{**good, "kabuk": "x"}]), ["projeler"])
        self.assertEqual(self.fields("projeler", projeler=[good] * 41), ["projeler"])

    def test_a_forbidden_folder_is_refused_and_not_suggested(self):
        row = {"ad": "gizli", "path": "~/Dev/gizli-is", "description": "x"}
        self.assertEqual(self.fields("projeler", projeler=[row]), ["0.path"])
        self.assertEqual([p["ad"] for p in first_run.candidates()], ["blog-yazilari", "ornek"])

    def test_the_readme_title_becomes_the_description(self):
        (self.home / "Dev" / "ornek" / "README.md").write_text("<!-- x -->\n# My **shop** [app](http://x)\n\nText\n")
        self.assertEqual({p["ad"]: p["description"] for p in first_run.candidates()},
                         {"blog-yazilari": "Blog_Yazilari", "ornek": "My shop app"})

    def test_the_open_vault_is_suggested_first(self):
        self.assertEqual(first_run.vaults(), [])
        folder = self.home / "Library" / "Application Support" / "obsidian"
        folder.mkdir(parents=True)
        (folder / "obsidian.json").write_text(json.dumps({"vaults": {
            "a": {"path": str(self.home / "Eski"), "ts": 9}, "b": {"path": str(self.home / "Yeni"), "ts": 1, "open": True},
            "c": "bozuk"}}))
        self.assertEqual(first_run.vaults(), ["~/Yeni", "~/Eski"])
        self.assertEqual(first_run.start_values()["notlar"], "~/Yeni/" + names.VAULT_FOLDER)


class BuildTest(Base):
    def test_a_write_that_fails_leaves_nothing_and_an_existing_file_stays(self):
        cfg = first_run.build(self.answers())
        with mock.patch.object(first_run.json, "dump", side_effect=OSError(28, "No space left on device")):
            with self.assertRaises(OSError):
                first_run.write(str(self.target), cfg)
        self.assertEqual(os.listdir(self.target.parent), [])
        self.target.write_text("mine")
        with self.assertRaises(FileExistsError):
            first_run.write(str(self.target), cfg)
        self.assertEqual((self.target.read_text(), os.listdir(self.target.parent)), ("mine", ["office.json"]))

    def test_the_answers_become_a_loadable_config(self):
        cfg = first_run.build(self.answers())
        first_run.write(str(self.target), cfg)
        self.assertEqual(os.stat(self.target).st_mode & 0o777, 0o600)
        self.assertTrue((self.home / "Notlar" / "Vault" / "Office").is_dir())
        self.assertTrue((self.home / "ofis-arge").is_dir())
        saved = names.canon_config(launch.load(str(self.target)))
        self.assertEqual((saved[C.OFFICE_NAME], saved[C.OWNER_NAME], saved[C.LANGUAGE]), ("Atölye", "Ayşe", "tr"))
        self.assertEqual(saved[C.VAULT_FOLDER], "~/Notlar/Vault/Office")
        self.assertEqual(sorted(saved[C.PROJECTS]), ["arge", "ornek"])
        self.assertEqual(saved[C.PROJECTS]["ornek"][P.PATH], "~/Dev/ornek")
        self.assertEqual(saved[C.MAX_RUNNING], 2)
        self.assertEqual(saved[C.PRIVACY][C.PRIVACY.FORBIDDEN_PATHS], ["ozel-is"])
        block = saved[E]
        self.assertEqual((block[E.ENABLED], block[E.PROJECTS], block[E.ROLE], block[E.TAKEOVER]),
                         (True, ["ornek"], "second", "auto"))
        self.assertEqual(saved[C.MEMBERSHIPS], {"codex": True, "opencode_go": False, "openrouter": False})

    def test_claude_alone_leaves_the_external_coder_off(self):
        cfg = first_run.build(self.answers(uyelikler={"codex": False, "opencode_go": False, "openrouter": False}, ikinci="yok",
                                           kendiliginden=False))
        self.assertIs(cfg[E][E.ENABLED], False)

    def test_an_existing_settings_file_is_never_overwritten(self):
        self.target.write_text("{}")
        page = first_run.Setup(str(self.target))
        status, body = page.post("/api/setup/finish", {"veri": self.answers()})
        self.assertEqual((status, body["adim"], page.finished), (409, "ozet", None))
        self.assertEqual(self.target.read_text(), "{}")

    def test_finish_checks_every_step_again(self):
        page = first_run.Setup(str(self.target))
        status, body = page.post("/api/setup/finish", {"veri": self.answers(notlar="~")})
        self.assertEqual((status, body["adim"], body["alanlar"]), (400, "notlar", ["notlar"]))
        self.assertFalse(self.target.exists())
        self.assertEqual(page.post("/api/setup/finish", {"veri": self.answers(kabuk=1)})[0], 400)

    def test_finish_writes_once_and_lists_the_untrusted_folders(self):
        page = first_run.Setup(str(self.target))
        status, body = page.post("/api/setup/finish", {"veri": self.answers()})
        self.assertEqual((status, body["onizleme"], page.finished), (200, False, first_run.STARTED))
        self.assertEqual([x["ad"] for x in body["klasorler"]], ["", "arge", "ornek"])
        self.assertTrue(body["klasorler"][2]["komut"].endswith("/Dev/ornek && claude"))
        self.assertEqual(page.post("/api/setup/finish", {"veri": self.answers()})[0], 409)

    def test_the_last_page_names_python_when_macos_guards_the_notes(self):
        def answer(**over):
            return first_run.Setup("", preview=True).post("/api/setup/finish", {"veri": self.answers(**over)})[1]["tam_disk"]
        python = os.path.realpath(sys.executable)
        for notes in ("~/Documents/Vault/Office", "~/Desktop/Vault/Office", "~/Library/Mobile Documents/iCloud~md~obsidian/V/Office"):
            self.assertEqual(answer(notlar=notes, otomatik=True), python, notes)
            self.assertEqual(answer(notlar=notes), "", notes)  # started in the Terminal: its rights are enough
        self.assertEqual(answer(otomatik=True), "")

    def test_a_preview_writes_nothing(self):
        page = first_run.Setup("", preview=True)
        before = sorted(p.name for p in self.home.iterdir())
        status, body = page.post("/api/setup/finish", {"veri": self.answers(otomatik=True)})
        self.assertEqual((status, body["onizleme"], page.finished), (200, True, None))
        self.assertEqual(sorted(p.name for p in self.home.iterdir()), before)


class ServerTest(Base):
    def setUp(self):
        super().setUp()
        self.page = first_run.bind(first_run.Setup(str(self.target)), [0])
        self.thread = threading.Thread(target=self.page.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.page.httpd.server_close)
        self.addCleanup(self.page.httpd.shutdown)

    def ask(self, method, path, body=None, **headers):
        conn = http.client.HTTPConnection("127.0.0.1", self.page.port, timeout=10)
        self.addCleanup(conn.close)
        head = {"Host": f"127.0.0.1:{self.page.port}"}
        if method == "POST":
            head.update({"Origin": f"http://127.0.0.1:{self.page.port}", "X-Ofis-Token": self.page.token,
                         "Content-Type": "application/json"})
        head.update({k.replace("_", "-"): v for k, v in headers.items()})
        conn.request(method, path, None if body is None else json.dumps(body), head)
        r = conn.getresponse()
        return r.status, r.read(), r

    def test_the_page_carries_its_token_and_a_policy(self):
        status, body, r = self.ask("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(self.page.token.encode(), body)
        self.assertIn("frame-ancestors 'none'", r.getheader("Content-Security-Policy"))

    def test_only_the_pages_own_files_are_served(self):
        for name in first_run.FILES:
            self.assertEqual(self.ask("GET", "/" + name)[0], 200, name)
        for path in ("/app.js", "/index.htm", "/../office.json", "/%2e%2e/bin/server.py", "/api/ayarlar", "/api/state"):
            self.assertEqual(self.ask("GET", path)[0], 404, path)

    def test_foreign_requests_are_refused(self):
        body = {"adim": "ad", "veri": self.answers()}
        self.assertEqual(self.ask("GET", "/api/setup", Host="evil.example")[0], 403)
        self.assertEqual(self.ask("POST", "/api/setup/check", body, Host="evil.example")[0], 403)
        self.assertEqual(self.ask("POST", "/api/setup/check", body, Origin="http://evil.example")[0], 403)
        self.assertEqual(self.ask("POST", "/api/setup/check", body, X_Ofis_Token="x")[0], 403)
        self.assertEqual(self.ask("POST", "/api/setup/check", body, Content_Type="text/plain")[0], 415)
        self.assertEqual(self.ask("POST", "/api/setup/check", {"x": "a" * first_run.MAX_BODY})[0], 413)
        self.assertFalse(self.target.exists())

    def test_a_step_is_checked_in_the_chosen_language(self):
        ask = lambda lang: json.loads(self.ask("POST", "/api/setup/check", {
            "adim": "ad", "veri": self.answers(sahip_adi="", dil=lang)})[1])["hatalar"][0]
        self.assertEqual(ask("tr"), "Adın boş olamaz.")
        self.assertNotEqual(ask("en"), ask("tr"))

    def test_finishing_ends_the_setup_server(self):
        status, body, _ = self.ask("POST", "/api/setup/finish", {"veri": self.answers()})
        self.assertEqual((status, json.loads(body)["tamam"]), (200, True))
        self.thread.join(10)
        self.assertFalse(self.thread.is_alive())
        self.assertTrue(self.target.exists())


class StartTest(Base):
    def test_what_follows_the_page(self):
        lock = mock.Mock()
        with mock.patch.object(first_run.os, "execv") as execv, \
                mock.patch.object(first_run.autostart, "main", return_value=0) as install, \
                mock.patch.dict(os.environ, {"XPC_SERVICE_NAME": "0"}):
            self.assertEqual(first_run.start_office(first_run.STOPPED, lock), 0)
            lock.close.assert_not_called()
            self.assertEqual(first_run.start_office(first_run.AUTOSTARTED, lock), 0)
            install.assert_called_once()
            execv.assert_not_called()
            first_run.start_office(first_run.STARTED, lock)
            self.assertEqual(execv.call_args[0][1][1:], [str(ROOT / "bin" / "server.py")])

    def test_a_failed_autostart_still_starts_the_office(self):
        with mock.patch.object(first_run.os, "execv") as execv, \
                mock.patch.object(first_run.autostart, "main", return_value=1), \
                mock.patch.dict(os.environ, {"XPC_SERVICE_NAME": "0"}):
            first_run.start_office(first_run.AUTOSTARTED)
            execv.assert_called_once()

    def test_under_launchd_the_entry_is_not_installed_again(self):
        with mock.patch.object(first_run.os, "execv") as execv, \
                mock.patch.object(first_run.autostart, "main") as install, \
                mock.patch.dict(os.environ, {"XPC_SERVICE_NAME": first_run.autostart.LABEL}):
            first_run.start_office(first_run.AUTOSTARTED)
            install.assert_not_called()
            execv.assert_called_once()


@unittest.skipUnless(NODE, "node is not installed")
class ChoiceTextTest(unittest.TestCase):
    """The pure helpers of web/calisanlar.js, which the Settings tab uses too."""

    def run_js(self, expr):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "package.json").write_text('{"type": "module"}')
            shutil.copyfile(ROOT / "web" / "calisanlar.js", Path(tmp) / "calisanlar.js")
            webkopya.i18n_ekle(tmp)
            code = (f"import * as c from {json.dumps((Path(tmp) / 'calisanlar.js').as_uri())};\n"
                    f"process.stdout.write(JSON.stringify({expr}));")
            done = subprocess.run([NODE, "--input-type=module", "-e", code], capture_output=True, text=True, timeout=30,
                                  cwd=tmp, env=dict(os.environ, OFIS_DIL="tr"))
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def fix(self, first, second, codex=True):
        return self.run_js("(({birinci, ikinci}) => [birinci, ikinci])(c.duzelt(" + json.dumps(
            {"uyelikler": {"codex": codex, "opencode_go": False, "openrouter": False}, "birinci": first, "ikinci": second}) + "))")

    def test_one_of_the_two_is_always_claude(self):
        self.assertEqual(self.fix("codex", "yok"), ["codex", "claude"])
        self.assertEqual(self.fix("claude", "claude"), ["claude", "yok"])
        self.assertEqual(self.fix("claude", "codex"), ["claude", "codex"])

    def test_an_unticked_membership_leaves_both_places(self):
        self.assertEqual(self.fix("codex", "claude", codex=False), ["claude", "yok"])
        self.assertEqual(self.fix("claude", "codex", codex=False), ["claude", "yok"])

    def test_a_coder_without_a_project_is_said(self):
        self.assertIn("Codex", self.run_js("c.projesizUyarisi({birinci: 'claude', ikinci: 'codex'}, [])"))
        self.assertEqual(self.run_js("[c.projesizUyarisi({birinci: 'claude', ikinci: 'codex'}, ['a']), "
                                     "c.projesizUyarisi({birinci: 'claude', ikinci: 'yok'}, [])]"), ["", ""])

    def test_the_models_are_grouped_by_maker_with_their_prices(self):
        liste = [{"model": "openrouter/google/g", "girdi": 0.825, "cikti": 4.125}, {"model": "openrouter/z/f:free", "girdi": 0, "cikti": 0}]
        got = self.run_js(f"[c.modelGruplari({json.dumps(liste)}, 'openrouter/google/eski'), "
                          f"c.modelNotu('openrouter', 'openrouter/google/g', {json.dumps(liste)}), "
                          f"c.modelNotu('openrouter', 'openrouter/google/eski', {json.dumps(liste)})]")
        self.assertEqual([(g["ad"], [m["metin"] for m in g["modeller"]]) for g in got[0]],
                         [("google", ["eski", "g · 0,825 $ / 4,125 $"]), ("z", ["f:free · ücretsiz"])])
        self.assertIn("4,125", got[1])
        self.assertIn("listede yok", got[2])

    def test_another_program_drops_the_model(self):
        have = {"codex": True, "opencode_go": False, "openrouter": True}
        v = {"uyelikler": have, "birinci": "claude", "ikinci": "openrouter", "model": "openrouter/a/b",
             "kayitli_model": "openrouter/k/k"}
        for change, model in (({"ikinci": "codex"}, ""), ({"kendiliginden": True}, "openrouter/a/b")):
            self.assertEqual(self.run_js(f"c.secimiUygula({json.dumps(v)}, {json.dumps(change)}).model"), model)
        typed = {**v, "ikinci": "codex", "model": "gpt-6.3-astra"}  # without its prefix: kept, the server says what is wrong
        self.assertEqual(self.run_js(f"c.secimiUygula({json.dumps(typed)}, {{kendiliginden: true}}).model"), "gpt-6.3-astra")
        off = {**v, "ikinci": "yok", "model": ""}  # off and on again: the file's model, not the paid default
        self.assertEqual(self.run_js(f"c.secimiUygula({json.dumps(off)}, {{ikinci: 'openrouter'}}).model"), "openrouter/k/k")

    def test_the_price_is_never_left_unsaid(self):
        for liste in ("undefined", "null"):
            self.assertIn("gerçek para", self.run_js(f"c.modelNotu('openrouter', 'openrouter/a/b', {liste})"))

    def test_an_api_key_login_is_a_warning(self):
        got = self.run_js("[c.programDurumu('codex', {kurulu: true, giris: true, plan: 'api'}), "
                          "c.programDurumu('codex', {kurulu: true, giris: true, plan: 'chatgpt'}), "
                          "c.programDurumu('codex', {kurulu: false})].map((d) => [d.ton, !!d.komut, !!d.kur])")
        self.assertEqual(got, [["uyari", True, False], ["ok", False, False], ["uyari", False, True]])


if __name__ == "__main__":
    unittest.main()
