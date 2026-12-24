"""Tests for bin/workers.py: the owner's memberships and first / second choice, and what follows from them when a job is
added, when a program cannot work and when Claude is on quota."""
import io
import json
import os
import sys
import time
import unittest
from datetime import timedelta
from unittest.mock import patch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bin"))
sys.path.insert(0, HERE)
import test_codex_runner as tc  # noqa: E402 — an office with a fake codex
import test_dis_kodlayici as td  # noqa: E402
import akis  # noqa: E402
import api_kredisi  # noqa: E402
import ayarlar  # noqa: E402
import denetci  # noqa: E402
import dis_kodlayici as dis  # noqa: E402
import dispatcher  # noqa: E402
import jobs  # noqa: E402
import launch  # noqa: E402
import names  # noqa: E402
import ofis  # noqa: E402
import postoffice  # noqa: E402
import records  # noqa: E402
import workers  # noqa: E402

R, S, F = names.RECORD_KEYS, names.STATUS, names.FM_KEYS


def body(**kw):
    return {"uyelikler": {"codex": True, "opencode_go": False, "openrouter": False}, "birinci": "claude", "ikinci": "codex",
            "kendiliginden": True, "projeler": ["alistirma"], "ucretsiz_projeler": [], **kw}


class ChoiceTest(unittest.TestCase):
    def setUp(self):
        self.cfg = {"projects": {"alistirma": {"path": "/x", "isolation": {"model_host": "opencode.ai"}},
                                 "blog": {"path": "/y"}},
                    "external_coder": {"enabled": True, "projects": ["alistirma"], "model": "opencode-go/kimi-k3",
                                       "tiers": ["code"], "protected_paths": {"alistirma": ["kabul"]}}}

    def test_without_the_new_keys_nothing_changes(self):
        c = workers.choice(self.cfg)
        self.assertEqual((c["birinci"], c["ikinci"], c["kendiliginden"]), ("claude", "opencode_go", False))
        self.assertEqual(c["uyelikler"], {"codex": True, "opencode_go": True, "openrouter": False})
        self.assertEqual((workers.choice({})["birinci"], workers.choice({})["ikinci"]), ("claude", "yok"))

    def test_what_the_page_sends_comes_back(self):
        for first, second in (("claude", "codex"), ("codex", "claude"), ("claude", "yok")):
            sent = body(birinci=first, ikinci=second, kendiliginden=second != "yok")
            self.assertEqual(workers.check(self.cfg, sent), [])
            workers.apply(self.cfg, sent)
            back = workers.choice(self.cfg)
            self.assertEqual({k: back[k] for k in ("birinci", "ikinci", "projeler", "uyelikler")},
                             {k: sent[k] for k in ("birinci", "ikinci", "projeler", "uyelikler")})

    def test_a_change_keeps_the_rest_of_the_block_and_moves_the_isolated_host(self):
        workers.apply(self.cfg, body())
        block = self.cfg["external_coder"]
        self.assertEqual((block["model"], block["tiers"], block["protected_paths"]),
                         ("codex/default", ["code"], {"alistirma": ["kabul"]}))
        self.assertEqual(self.cfg["projects"]["alistirma"]["isolation"], {"model_host": "chatgpt.com"})
        self.assertNotIn("isolation", self.cfg["projects"]["blog"])
        block["model"] = "codex/gpt-6.3-astra"
        workers.apply(self.cfg, body(birinci="codex", ikinci="claude"))
        self.assertEqual(self.cfg["external_coder"]["model"], "codex/gpt-6.3-astra")  # the same program: its model stays

    def test_the_page_chooses_the_model(self):
        have = {"codex": True, "opencode_go": True, "openrouter": True}
        chosen = body(ikinci="openrouter", uyelikler=have, model="openrouter/z-ai/glm-5.3:free")
        self.assertEqual(workers.check(self.cfg, chosen), [])
        workers.apply(self.cfg, chosen)
        self.assertEqual(workers.choice(self.cfg)["model"], "openrouter/z-ai/glm-5.3:free")
        workers.apply(self.cfg, body(ikinci="openrouter", uyelikler=have, model=""))  # empty: the default
        self.assertEqual(workers.choice(self.cfg)["model"], workers.MODELS["openrouter"])
        for coder, model in (("openrouter", "codex/default"), ("codex", "openrouter/a/b"), ("opencode_go", "opencode/x-free"),
                             ("openrouter", "openrouter/a b"), ("openrouter", 5)):
            with self.subTest(model):
                errors = workers.check(self.cfg, body(ikinci=coder, uyelikler=have, model=model))
                self.assertEqual([e.alan for e in errors], ["model"])

    def test_a_model_the_file_already_has_may_stay(self):
        self.cfg["external_coder"]["model"] = "opencode/x-free"
        have = {"codex": True, "opencode_go": True, "openrouter": False}
        sent = body(ikinci="opencode_go", uyelikler=have, model="opencode/x-free")
        self.assertEqual(workers.check(self.cfg, sent), [])
        workers.apply(self.cfg, body(ikinci="yok"))
        self.assertEqual((workers.choice(self.cfg)["model"], workers.choice(self.cfg)["kayitli_model"]), ("", "opencode/x-free"))

    def test_the_model_list(self):
        def item(name, tools=True, **price):
            return {"id": name, "supported_parameters": ["tools"] if tools else [], "pricing": price}
        answer = json.dumps({"data": [item("z/b", prompt="0.0000015", completion="0.000009"), item("a/free:free", prompt="0",
                             completion="0"), item("z/image", tools=False), item("z/b:batch"), item("~z/latest"),
                             item("router/auto", prompt="-1", completion="-1")]})
        asked, quiet = [], patch.object(workers, "_opencode_models", return_value=[])
        quiet.start()
        self.addCleanup(quiet.stop)
        got = workers.models({}, "openrouter", fetch=lambda url: asked.append(url) or answer)
        self.assertEqual(asked, ["https://openrouter.ai/api/v1/models"])
        self.assertEqual([(m["model"], m["girdi"], m["cikti"]) for m in got],
                         [("openrouter/a/free:free", 0, 0), ("openrouter/router/auto", None, None), ("openrouter/z/b", 1.5, 9)])

        with patch.object(workers, "_opencode_models", return_value=["openrouter/z/b", "opencode-go/kimi-k3"]):
            self.assertEqual([m["model"] for m in workers.models({}, "openrouter", fetch=lambda url: answer)],
                             ["openrouter/z/b"])  # one opencode does not know could not run
            self.assertEqual([m["model"] for m in workers.models({}, "opencode_go")], ["opencode-go/kimi-k3"])

        def broken(url):
            raise OSError("no network")
        self.assertIsNone(workers.models({}, "openrouter", fetch=broken))
        self.assertIsNone(workers.models({}, "openrouter", fetch=lambda url: "[]"))

    def test_bad_choices(self):
        both = {"codex": True, "opencode_go": True, "openrouter": False}
        for change, field in (({"birinci": "codex", "ikinci": "opencode_go", "uyelikler": both}, "ikinci"),
                              ({"birinci": "claude", "ikinci": "claude"}, "ikinci"),
                              ({"ikinci": "opencode_go"}, "ikinci"), ({"birinci": "gemini"}, "birinci"),
                              ({"birinci": "codex", "ikinci": "yok"}, "ikinci"),
                              ({"projeler": ["yok-boyle"]}, "projeler"), ({"kendiliginden": "evet"}, "kendiliginden"),
                              ({"uyelikler": {"codex": True}}, "uyelikler")):
            with self.subTest(change):
                errors = workers.check(self.cfg, body(**change))
                self.assertEqual([e.alan for e in errors], [field])

    def test_no_membership_means_no_reviewer_and_no_coder(self):
        self.cfg["reviewers"] = [{"name": "codex", "kind": "codex"},
                                 {"name": "glm", "kind": "opencode", "model": "opencode/glm-5.3-flash-free"}]
        self.assertEqual([r["ad"] for r in denetci.reviewers(self.cfg)], ["codex", "glm"])
        self.cfg["memberships"] = {"codex": False, "opencode_go": False}
        self.assertEqual([r["ad"] for r in denetci.reviewers(self.cfg)], ["glm"])
        self.assertIn("OpenCode Go", dis.izin_reddi(self.cfg, "alistirma", "code"))

    def test_found_never_tells_who_is_logged_in(self):
        done = type("Done", (), {"stdout": json.dumps({"loggedIn": True, "email": "x@example.com", "orgId": "o",
                                                       "subscriptionType": "max"}), "stderr": "", "returncode": 0})
        with patch.object(workers.subprocess, "run", return_value=done):
            self.assertEqual(workers._claude("/bin/claude"), {"giris": True, "plan": "max"})
        with patch.object(workers.subprocess, "run", side_effect=OSError):
            self.assertEqual(workers._claude("/bin/claude"), {"giris": None, "plan": ""})


class SettingsTest(tc.Base):
    def setUp(self):
        super().setUp()
        self.path = os.path.join(self.base, "office.json")
        with open(self.path, "w") as f:
            json.dump(self.cfg, f)

    def change(self, **govde):
        ayarlar.islem(self.path, self.durum, govde)
        with open(self.path) as f:
            return json.load(f)

    def refused(self, **govde):
        with open(self.path) as f:
            before = f.read()
        with self.assertRaises(ayarlar.Hata) as e:
            ayarlar.islem(self.path, self.durum, govde)
        with open(self.path) as f:
            self.assertEqual(f.read(), before)
        return [getattr(x, "alan", "") for x in e.exception.hatalar]

    def test_workers_limits_and_privacy_are_written_and_go_live(self):
        self.change(islem="calisanlar", **body(birinci="codex", ikinci="claude"))
        self.change(islem="sinirlar", es_zamanli=2, onay=4)
        data = self.change(islem="gizlilik", yasak_yollar=["eski-is"], ozel_klasorler=[], yasak_kelimeler=["parola"])
        self.assertEqual((data["external_coder"]["role"], data["external_coder"]["takeover"]), ("first", "auto"))
        self.assertEqual((data["max_running"], data["max_pending_approvals"]), (2, 4))
        self.assertEqual(data["privacy"], {"forbidden_paths": ["eski-is"], "private_folders": [],
                                           "forbidden_words": ["parola"]})
        live = dict(self.cfg)
        ayarlar.Yenileyici(live, self.path, self.durum).yenile()
        self.assertEqual(workers.choice(live)["birinci"], "codex")
        self.assertEqual(dispatcher.limits(live)[0], 2)

    def test_the_program_of_an_isolated_project_stays_while_it_has_open_work(self):
        self.cfg["projects"]["alistirma"]["isolation"] = {"model_host": "opencode.ai"}
        with open(self.path, "w") as f:
            json.dump(self.cfg, f)
        with patch.object(ayarlar, "acik_is_engeli", lambda cfg, ad, d=None: ayarlar.M("open work", ad=ad)):
            self.refused(islem="calisanlar", **body())
        data = self.change(islem="calisanlar", **body())
        self.assertEqual(data["projects"]["alistirma"]["isolation"]["model_host"], "chatgpt.com")
        with patch.object(ayarlar, "acik_is_engeli", lambda cfg, ad, d=None: ayarlar.M("open work", ad=ad)):
            self.change(islem="calisanlar", **body(kendiliginden=False))  # the same program: nothing moves

    def test_what_is_refused(self):
        self.assertEqual(self.refused(islem="calisanlar", **body(projeler=["yok-boyle"])), ["projeler"])
        self.assertEqual(self.refused(islem="sinirlar", es_zamanli=0), ["es_zamanli"])
        self.assertEqual(self.refused(islem="sinirlar", es_zamanli=True), ["es_zamanli"])
        self.refused(islem="sinirlar")
        self.refused(islem="gizlilik", yasak_yollar=[])  # a missing list never falls back to the defaults
        self.assertEqual(self.refused(islem="gizlilik", yasak_yollar=["alistirma"], ozel_klasorler=[],
                                      yasak_kelimeler=[]), ["yasak_yollar"])  # a registered project's folder

    def test_a_removed_project_loses_its_permissions(self):
        data = self.change(islem="proje-sil", ad="alistirma")
        self.assertEqual(data["external_coder"]["projects"], [])


class FirstTest(tc.Base):
    """Codex is the first choice."""

    def setUp(self):
        super().setUp()
        workers.apply(self.cfg, body(birinci="codex", ikinci="claude", kendiliginden=True))
        kw = {"clock": time.monotonic, "sleep": lambda s: None, "find_attempts": 3}
        cli = td.claude_cli.ClaudeCLI(claude_bin=self.fake.path, cache_seconds=0)
        self.ceo = td.ceo.CeoController(cli, self.root, "ofis-ceo", self.durum, self.projects_dir, **kw)
        self.po = postoffice.PostOffice(self.cfg, cli, self.ceo, self.durum, self.projects_dir, now=lambda: td.NOW,
                                        channel_kwargs=kw, log=io.StringIO())

    def plain(self, *extra, project="alistirma", tier="genel"):
        return self.cli("ekle", "--proje", project, "--baslik", "Alıştırma", "--hedef", "Bir modül yaz.",
                        "--katman", tier, *extra)

    def coder(self, out):
        td.NOW += timedelta(minutes=1)
        return records.load(self.durum, out["job"]).get(R.EXTERNAL_CODER) or ""

    def test_a_plain_job_goes_to_codex_and_the_exceptions_stay_with_claude(self):
        self.assertEqual(self.coder(self.plain()), "codex/default")
        self.assertEqual(self.coder(self.plain(project="blog")), "")  # not one of its projects
        self.assertEqual(self.coder(self.plain(tier="planlama")), "")
        self.assertEqual(self.coder(self.plain("--model", "opus")), "")
        drafts = os.path.join(self.durum, names.STATE_DIRS.DRAFTS)
        os.makedirs(drafts, exist_ok=True)
        path = os.path.join(drafts, "is.json")
        with open(path, "w") as f:
            json.dump({"project": "alistirma", "title": "t", "goal": "g", "tier": "general", "external_coder": False}, f)
        self.assertEqual(self.coder(self.cli("add", "--brief-file", path)), "")

    def test_a_workflows_code_step_goes_to_codex(self):
        self.cfg["tiers"]["review"] = {"model": "opus"}
        out = akis.create(self.cfg, self.durum, "small-fix", "alistirma", "t", {"goal": "g", "check": "test -s x.py"},
                          now=td.NOW)
        first, second = out["jobs"][:2]
        self.assertEqual(records.load(self.durum, first)[R.EXTERNAL_CODER], "codex/default")
        self.assertFalse(records.load(self.durum, second).get(R.EXTERNAL_CODER))

    def handed(self, *flags):
        for flag in flags:
            self.flag(flag)
        name = self.plain()["job"]
        self.cli("baslat", name)
        self.wait(name)
        self.po.check_dis_kodlayici()
        self.po.check_dis_kodlayici()
        return jobs.load(self.vault, name), records.load(self.durum, name)[R.EXTERNAL_STATE]

    def test_the_second_choice_takes_over_when_nothing_was_written(self):
        job, state = self.handed("limit")
        self.assertEqual((job.meta[F.STATUS], state), (S.RUNNING, dis.CLAUDE))
        told = [q for q in self.ceo.queue() if "ikinci seçenek devraldı" in q["text"]]
        self.assertEqual(len(told), 1)

    def test_the_owner_is_asked_when_they_chose_that(self):
        self.cfg["external_coder"]["takeover"] = "ask"
        job, state = self.handed("limit")
        self.assertEqual((job.meta[F.STATUS], state), (S.STUCK, dis.SORULDU))
        self.assertEqual([c for c in self.fake.calls() if c["args"][:1] == ["--bg"]], [])

    def test_a_folder_it_wrote_in_is_never_handed_over_alone(self):
        self.flag("worked")
        job, state = self.handed("limit")
        self.assertEqual((job.meta[F.STATUS], state), (S.STUCK, dis.SORULDU))


class Mailbox:
    def __init__(self):
        self.texts = []

    def enqueue(self, text, key=None):
        self.texts.append(text)


class SecondTest(tc.Base):
    """Claude is the first choice, Codex the second."""

    def setUp(self):
        super().setUp()
        workers.apply(self.cfg, body())
        self.ceo, self.started = Mailbox(), []
        self.quota = {}
        self.d = dispatcher.Dispatcher(self.cfg, self.durum, self.ceo, self.started.append, now=lambda: td.NOW,
                                       log=open(os.devnull, "w"), kota=lambda: self.quota)
        self.addCleanup(self.d.log_file.close)

    def queue(self, *extra):
        out = self.cli("ekle", "--proje", "alistirma", "--baslik", "Alıştırma", "--hedef", "Bir modül yaz.",
                       "--katman", "genel", *extra)
        td.NOW += timedelta(minutes=1)
        return out["job"]

    def on_quota(self, *families):
        back = (td.NOW + timedelta(hours=2)).astimezone()
        self.quota = {f: back for f in families}

    def rec(self, name):
        return records.load(self.durum, name)

    def test_codex_takes_a_job_only_when_both_claude_models_are_on_quota(self):
        name = self.queue()
        self.assertFalse(self.rec(name).get(R.EXTERNAL_CODER))
        self.on_quota("sonnet")
        self.d.run_once()  # its backup still works
        self.assertFalse(self.rec(name).get(R.EXTERNAL_CODER))
        other = self.queue()
        self.on_quota("sonnet", "opus", "haiku", "fable")
        self.started.clear()
        self.cli("iptal", name)
        self.d.run_once()
        rec = self.rec(other)
        self.assertEqual((self.started, rec[R.EXTERNAL_CODER], rec[R.MODEL_SOURCE], rec[R.BILLING]),
                         ([other], "codex/default", dis.MODEL_SOURCE, api_kredisi.ABONELIK))
        self.assertEqual(jobs.load(self.vault, other).meta[F.RUNNER], "codex")
        self.assertIn("codex/default", self.ceo.texts[-1])

    def test_openrouter_never_takes_over_by_itself(self):
        workers.apply(self.cfg, body(ikinci="openrouter", uyelikler={"codex": True, "opencode_go": False, "openrouter": True}))
        self.assertEqual(self.cfg["external_coder"]["model"], workers.MODELS["openrouter"])
        with patch.object(dis, "anahtar", return_value="k"):
            self.assertEqual(dis.hazirlik(self.cfg, "alistirma", "general"), "")
            self.waits(self.queue())
        with patch.object(dis, "anahtar", return_value=""):
            self.assertIn("OpenRouter", dis.hazirlik(self.cfg, "alistirma", "general"))
        self.cfg["memberships"].pop("openrouter")  # never said yes
        self.assertIn("OpenRouter", dis.izin_reddi(self.cfg, "alistirma", "general"))

    def test_a_job_keeps_its_model_but_not_a_membership_that_is_gone(self):
        have = {"codex": True, "opencode_go": False, "openrouter": True}
        workers.apply(self.cfg, body(ikinci="openrouter", uyelikler=have))
        with patch.object(dis, "anahtar", return_value="k"):
            name = self.queue("--dis-kodlayici")
            workers.apply(self.cfg, body())  # Codex now, OpenRouter unticked
            model = self.rec(name)[R.EXTERNAL_CODER]
            self.assertIn("OpenRouter", dis.hazirlik(self.cfg, "alistirma", "general", model))
            self.assertEqual(dis.hazirlik(self.cfg, "alistirma", "general"), "")
            self.cli("baslat", name)
        self.assertEqual(self.rec(name)[R.EXTERNAL_STATE], dis.GERI_DONUS)
        self.assertIsNone(dis.istek(self.durum, name, 1))  # nothing ran

    def test_a_new_choice_counts_at_once(self):
        name = self.queue()
        self.on_quota("sonnet", "opus", "haiku", "fable")
        job = jobs.load(self.vault, name)
        self.assertTrue(self.d._second_ready(job, self.rec(name)))
        workers.apply(self.cfg, body(ikinci="openrouter", uyelikler={"codex": True, "opencode_go": False, "openrouter": True}))
        with patch.object(dis, "anahtar", return_value="k"):
            self.assertFalse(self.d._second_ready(job, self.rec(name)))

    def waits(self, name):
        self.on_quota("sonnet", "opus", "haiku", "fable")
        self.d.run_once()
        rec = self.rec(name)
        self.assertEqual((self.started, rec.get(R.EXTERNAL_CODER) or ""), ([], ""))
        self.assertTrue(rec[R.QUOTA_WAIT])

    def test_it_waits_when_the_owner_wants_to_be_asked(self):
        self.cfg["external_coder"]["takeover"] = "ask"
        self.waits(self.queue())

    def test_it_waits_when_codex_is_not_logged_in(self):
        self.flag("nologin")
        self.waits(self.queue())

    def test_it_waits_when_codex_hit_its_own_limit_lately(self):
        dis._write_json(dis._sinir_dosyasi(self.durum), {"at": time.time() - 60})
        self.waits(self.queue())

    def test_a_job_with_a_named_model_waits_for_it(self):
        self.waits(self.queue("--model", "opus"))

    def test_a_job_kept_on_claude_waits_for_it(self):
        drafts = os.path.join(self.durum, names.STATE_DIRS.DRAFTS)
        os.makedirs(drafts, exist_ok=True)
        path = os.path.join(drafts, "is.json")
        with open(path, "w") as f:
            json.dump({"project": "alistirma", "title": "t", "goal": "g", "tier": "general", "external_coder": False}, f)
        self.waits(self.cli("add", "--brief-file", path)["job"])

    def test_a_job_on_the_api_credit_never_changes_its_payer(self):
        name = self.queue()
        records.update(self.durum, name, {R.BILLING: names.BILLING.API})
        self.waits(name)
        self.assertEqual(self.rec(name)[R.BILLING], names.BILLING.API)

    def test_it_waits_when_codex_would_bill_an_api_key(self):
        with patch.object(dis.codex_runner, "login", lambda path: "api"):
            self.waits(self.queue())

    def taken(self, name, *flags):
        """Codex takes `name` at quota, its run fails; the post office reads the result. Returns the CEO's queue."""
        kw = {"clock": time.monotonic, "sleep": lambda s: None, "find_attempts": 3}
        cli = td.claude_cli.ClaudeCLI(claude_bin=self.fake.path, cache_seconds=0)
        ceo = td.ceo.CeoController(cli, self.root, "ofis-ceo", self.durum, self.projects_dir, **kw)
        po = postoffice.PostOffice(self.cfg, cli, ceo, self.durum, self.projects_dir, now=lambda: td.NOW,
                                   channel_kwargs=kw, log=io.StringIO())
        for flag in flags:
            self.flag(flag)
        self.on_quota("sonnet", "opus", "haiku", "fable")
        self.d.run_once()
        self.cli("baslat", name)
        self.wait(name)
        po.check_dis_kodlayici()
        po.check_dis_kodlayici()
        return ceo.queue()

    def test_a_job_codex_could_not_begin_goes_back_to_the_queue_and_the_others_wait(self):
        name, other = self.queue(), self.queue()
        told = self.taken(name, "limit")
        job, rec = jobs.load(self.vault, name), self.rec(name)
        self.assertEqual((job.meta[F.STATUS], job.meta[F.RUNNER], job.meta.get(F.EXTERNAL_CODER) or ""),
                         (S.QUEUED, "claude", ""))
        self.assertEqual((rec[R.EXTERNAL_CODER], rec[R.SESSION], dis.aktif(rec)), ("", "", False))
        self.assertNotEqual(names.canon(names.MODEL_SOURCE, rec[R.MODEL_SOURCE]), dis.MODEL_SOURCE)
        self.assertEqual(len([q for q in told if "yeniden sırada" in q["text"]]), 1)
        self.started.clear()
        self.d.run_once()  # it had its chance, and Codex rests for an hour
        self.assertEqual((self.started, self.rec(name)[R.EXTERNAL_CODER], self.rec(other).get(R.EXTERNAL_CODER) or ""),
                         ([], "", ""))
        self.quota = {}
        self.d.run_once()
        self.assertEqual(self.started, [name])

    def test_any_error_before_work_gives_the_job_back_and_after_work_it_stops(self):
        name = self.queue()
        self.taken(name, "down")
        self.assertEqual(jobs.load(self.vault, name).meta[F.STATUS], S.QUEUED)
        self.assertTrue(dis.dinleniyor(self.durum))
        os.unlink(dis._sinir_dosyasi(self.durum))
        self.cli("iptal", name)
        other = self.queue()
        self.taken(other, "down", "worked")
        self.assertEqual(dis.sonuc(self.durum, other, 1)["tur"], names.REPORT_KINDS.STUCK)
        self.assertEqual(self.rec(other)[R.EXTERNAL_CODER], "codex/default")

    def test_of_a_workflow_only_the_code_step_goes_to_codex(self):
        self.cfg["tiers"]["review"] = {"model": "opus"}
        for said, coder in ((None, "codex/default"), (False, "")):
            code, review = akis.create(self.cfg, self.durum, "small-fix", "alistirma", "t",
                                       {"goal": "g", "check": "test -s x.py"}, now=td.NOW, dis_kodlayici=said)["jobs"][:2]
            self.on_quota("sonnet", "opus", "haiku", "fable")
            for name in (code, review):
                self.d._quota_choice(jobs.load(self.vault, name), self.quota)
            self.assertEqual((self.rec(code).get(R.EXTERNAL_CODER) or "", self.rec(review).get(R.EXTERNAL_CODER) or ""),
                             (coder, ""))
            td.NOW += timedelta(minutes=1)

    def test_a_process_list_that_could_not_be_read_puts_the_job_back(self):
        name = self.queue()
        self.on_quota("sonnet", "opus", "haiku", "fable")
        self.d._quota_choice(jobs.load(self.vault, name), self.quota)
        with patch("yurutucu.processes", side_effect=[None, []]):
            self.cli("baslat", name)
        self.assertEqual(self.rec(name)[R.EXTERNAL_STATE], dis.GERI_DONUS)

    def test_a_parallel_part_goes_to_codex_unless_claude_was_asked_for(self):
        for said, coder in (("", "codex/default"), (names.YESNO.YES, "")):
            job, _ = ofis.add_job(self.cfg, self.durum, "alistirma", "t", {"goal": "g", "check": "test -s x.py"}, td.NOW,
                                  tier="code", dis_kodlayici=False,
                                  kayit={R.PARALLEL_ROLE: names.PARALLEL_ROLE.PART, R.CLAUDE_ONLY: said})
            self.on_quota("sonnet", "opus", "haiku", "fable")
            self.d._quota_choice(job, self.quota)
            self.assertEqual(self.rec(job.name).get(R.EXTERNAL_CODER) or "", coder)
            td.NOW += timedelta(minutes=1)

    def test_a_pilots_job_waits_for_its_model(self):
        for key in (R.PILOT, R.ADVISOR_PILOT):
            name = self.queue()
            records.update(self.durum, name, {key: "p1"})
            self.waits(name)
            self.cli("iptal", name)

    def test_a_start_that_fails_also_gives_codex_an_hour_of_rest(self):
        name = self.queue()
        self.on_quota("sonnet", "opus", "haiku", "fable")
        self.d.run_once()
        popen = dis.subprocess.Popen

        def full(args, *a, **kw):
            if dis.SCRIPT in args:
                raise BlockingIOError(35, "no more processes")
            return popen(args, *a, **kw)
        with patch.object(dis.subprocess, "Popen", full):
            self.cli("baslat", name)
        self.assertEqual(self.rec(name)[R.EXTERNAL_STATE], dis.GERI_DONUS)
        self.assertFalse(dis.yedek(self.cfg, self.durum, "alistirma", "general"))
        self.assertTrue(dispatcher.back_to_claude(self.cfg, self.durum, name, self.rec(name)))
        self.assertEqual(jobs.load(self.vault, name).meta[F.STATUS], S.QUEUED)

    def test_a_job_codex_worked_on_is_not_put_back(self):
        name = self.queue()
        rec = {R.QUOTA_SECOND: {"runner": "claude"}, R.EXTERNAL_CODER: "codex/default", R.EXTERNAL_STATE: dis.GERI_DONUS}
        records.update(self.durum, name, {**rec, R.EXTERNAL_RUN: "2"})
        self.assertFalse(dispatcher.back_to_claude(self.cfg, self.durum, name, self.rec(name)))
        records.update(self.durum, name, {R.EXTERNAL_RUN: "1"})
        with patch.object(dis, "arac_kullandi", lambda d, n: True):
            self.assertFalse(dispatcher.back_to_claude(self.cfg, self.durum, name, self.rec(name)))
        self.assertTrue(dispatcher.back_to_claude(self.cfg, self.durum, name, self.rec(name)))

    def test_a_refused_start_gives_the_job_back(self):
        name = self.queue()
        self.on_quota("sonnet", "opus", "haiku", "fable")

        def refuse(_):
            raise launch.Refused("no")
        self.d.start = refuse
        self.d.run_once()
        self.assertFalse(self.rec(name).get(R.EXTERNAL_CODER))
        self.assertEqual(jobs.load(self.vault, name).meta[F.RUNNER], "claude")

    def test_claudes_quota_does_not_hold_codexs_own_job(self):
        name = self.queue("--dis-kodlayici")
        self.on_quota("sonnet", "opus", "haiku", "fable")
        self.d.run_once()
        self.assertEqual(self.started, [name])


if __name__ == "__main__":
    unittest.main()
