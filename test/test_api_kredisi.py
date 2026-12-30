"""Tests for the API credit (bin/api_kredisi.py, bin/sdk_kosucu.py, bin/yurutucu.py; owner decisions 2026-12-07) and
its wiring into launch, ofis.py, the post office, the karne, the page state and the environments of every claude child.
The real Agent SDK, the real Keychain and Anthropic are never touched: the runner imports a fake `claude_agent_sdk`
(test/fakes.py FakeSdk) and reads a fake key command, both only under OFIS_TEST."""
import io
import json
import os
import signal
import subprocess
import sys
import time
import tempfile
import types
import unittest
from datetime import datetime
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bin"))
sys.path.insert(0, HERE)
import fakes  # noqa: E402
import api_kredisi as api  # noqa: E402
import ceo  # noqa: E402
import claude_cli  # noqa: E402
import jobs  # noqa: E402
import karne  # noqa: E402
import launch  # noqa: E402
import names  # noqa: E402
import ofis  # noqa: E402
import postoffice  # noqa: E402
import records  # noqa: E402
import sdk_kosucu  # noqa: E402
import yasaklar  # noqa: E402
import yurutucu  # noqa: E402

A = names.CONFIG.API_CREDIT  # the config block's keys (the running cfg carries the write form)

NOW = datetime(2026, 12, 7, 10, 0, 0)
ENV_KEYS = ("FAKE_DIR", sdk_kosucu.FAKE_SDK_ENV, sdk_kosucu.FAKE_KEY_ENV, "CLAUDE_CODE_OAUTH_TOKEN",
            "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY", api.PROJECTS_ENV)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = os.path.realpath(self.tmp.name)
        self.base = base
        self.root = os.path.join(base, "ajan-ofisi")
        self.durum = os.path.join(self.root, "durum")
        # test files run in parallel and their jobs share names: a test sees only the runners of its own state folder
        rows, own = api._ps_rows, self.durum
        patch = mock.patch.object(api, "_ps_rows", lambda: [
            r for r in rows() or [] if "sdk_kosucu.py" not in r[2] or own in r[2]])
        patch.start()
        self.addCleanup(patch.stop)
        self.vault = os.path.join(base, "vault", "OFIS")
        self.alistirma = os.path.join(base, "Dev", "alistirma")
        self.projects_dir = os.path.join(base, "projects")
        for d in (self.root, self.vault, self.alistirma):
            os.makedirs(d)
        self.env = {k: os.environ.get(k) for k in ENV_KEYS}
        self.fake = fakes.FakeClaude(os.path.join(base, "fake"))
        self.sdk = fakes.FakeSdk(os.path.join(base, "sdk"))
        os.environ[sdk_kosucu.FAKE_SDK_ENV] = self.sdk.package_dir
        os.environ[sdk_kosucu.FAKE_KEY_ENV] = self.sdk.key_command
        # the server's own environment holds a subscription token and some other key: neither may reach a child
        # it should not
        os.environ["CLAUDE_CODE_OAUTH_TOKEN"] = "oauth-from-the-shell"
        os.environ["ANTHROPIC_API_KEY"] = "inherited-key-from-the-shell"
        # the ledger is the transcript meter's: the fake SDK writes each run's priced call where the meter reads
        os.environ[api.PROJECTS_ENV] = self.projects_dir
        self.sdk.flag("transkript", self.projects_dir)
        # the server's config, read through names.canon_config (the old keys here, the write form inside)
        self.cfg = names.canon_config({"ceo_session": "ofis-ceo", "vault_ofis": self.vault,
                    "projects": {"alistirma": {"path": self.alistirma}},
                    "tiers": {"kolay": {"model": "haiku", "effort": "low", "butce_usd": 0.3},
                              "genel": {"model": "sonnet", "butce_usd": 1.5},
                              "kod": {"model": "opus", "effort": "high", "butce_usd": 6},
                              "planlama": {"model": "fable"}},
                    "api_kredisi": {"acik": True, "varsayilan": "abonelik", "toplam_usd": 10,
                                    "bitis": "2026-12-31T00:00:00+03:00", "is_basi_sinir_usd": None,
                                    "python": sys.executable,
                                    "fatura_url": "https://platform.claude.com/settings/billing"}})
        self.cli_ = claude_cli.ClaudeCLI(claude_bin=self.fake.path, cache_seconds=0)
        kw = {"clock": time.monotonic, "sleep": lambda s: None, "find_attempts": 3}
        self.ceo = ceo.CeoController(self.cli_, self.root, "ofis-ceo", self.durum, self.projects_dir, **kw)
        self.po = postoffice.PostOffice(self.cfg, self.cli_, self.ceo, self.durum, self.projects_dir,
                                        now=lambda: NOW, channel_kwargs=kw, log=io.StringIO())

    def tearDown(self):
        for proc in list(api._CHILDREN):  # no runner outlives its test
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                pass
            proc.wait()
            api._CHILDREN.remove(proc)
        pid_file = os.path.join(self.sdk.dir, "cocuk.pid")
        if os.path.exists(pid_file):
            try:
                with open(pid_file) as f:
                    os.kill(int(f.read()), signal.SIGKILL)
            except (OSError, ValueError):
                pass
        for k, v in self.env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def cli(self, *argv, ok=True):
        out, err = io.StringIO(), io.StringIO()
        code = ofis.main(["ofis.py", *argv], cfg=self.cfg, durum_dir=self.durum, claude_bin=self.fake.path,
                         now=lambda: NOW, suffix="ab12", out=out, err=err, cwd=self.alistirma)
        if ok:
            self.assertEqual(code, 0, err.getvalue())
            return json.loads(out.getvalue())
        self.assertNotEqual(code, 0)
        return err.getvalue()

    def add(self, *extra, tier="genel", api_flag=True):
        return self.cli("ekle", "--proje", "alistirma", "--baslik", "Alıştırma", "--hedef", "Bir modül yaz.",
                        "--katman", tier, *(("--api-kredisi",) if api_flag else ()), *extra)

    def start(self, *extra, tier="genel"):
        name = self.add(*extra, tier=tier)[names.OUTPUT_KEYS.JOB]
        out = self.cli("baslat", name)
        return name, out

    def wait(self, name, timeout=30):
        deadline = time.time() + timeout
        while time.time() < deadline:
            rec = records.load(self.durum, name) or {}
            if rec.get(names.RECORD_KEYS.SDK_STATE) != api.CALISIYOR or not api.runner_alive(rec.get("sdk_pid"), name):
                time.sleep(0.1)
                api.reap()
                return records.load(self.durum, name) or {}
            time.sleep(0.1)
        self.fail(f"the runner of {name} did not finish")

    def log_text(self, name, n=1):
        try:
            with open(api._path(self.durum, name, n, "log"), encoding="utf-8") as f:
                return f.read()
        except OSError:
            return ""

    def files_holding(self, needle):
        """Every file under durum/, the vault and the runner logs whose bytes contain needle."""
        hits = []
        for top in (self.durum, os.path.dirname(self.vault)):
            for folder, _, names in os.walk(top):
                for n in names:
                    path = os.path.join(folder, n)
                    try:
                        with open(path, "rb") as f:
                            if needle.encode() in f.read():
                                hits.append(path)
                    except OSError:
                        pass
        return hits


class NoClaudeTest(Base):
    """A Mac where Claude Code is not installed and has never run (2026-12-24)."""

    def setUp(self):
        super().setUp()
        patch = mock.patch.dict(os.environ, {"HOME": self.base, "PATH": "/usr/bin:/bin"})
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop("OFIS_CLAUDE_JSON", None)
        os.environ.pop("CLAUDE_CONFIG_DIR", None)

    def start_without_claude(self, name):
        return launch.start_job(self.cfg, name, durum_dir=self.durum, now=NOW, suffix="ab12")

    def test_a_job_on_the_credit_starts(self):
        name = self.add()[names.OUTPUT_KEYS.JOB]
        self.assertEqual(self.start_without_claude(name)["kimlik"], api.API)
        self.wait(name)

    def test_a_job_the_credit_cannot_take_stays_queued(self):
        name = self.add()[names.OUTPUT_KEYS.JOB]
        self.cfg[A][A.ENABLED] = False
        with self.assertRaises(launch.Refused) as e:
            self.start_without_claude(name)
        self.assertTrue(str(e.exception).startswith(launch.CLAUDE_MISSING))
        self.assertEqual(jobs.load(self.vault, name).meta[names.FM_KEYS.STATUS], names.STATUS.QUEUED)

    def test_an_external_coder_job_needs_no_claude(self):
        self.assertFalse(launch._needs_claude(self.cfg, self.durum, {names.RECORD_KEYS.EXTERNAL_CODER: "evet"}, False))


class ConfigTest(Base):
    def test_payer_choice(self):
        self.assertEqual(api.kimlik_sec(self.cfg), api.ABONELIK)
        self.assertEqual(api.kimlik_sec(self.cfg, api.API), api.API)
        self.cfg[A][A.DEFAULT] = "api"
        self.assertEqual(api.kimlik_sec(self.cfg), api.API)
        self.assertEqual(api.kimlik_sec(self.cfg, api.ABONELIK), api.ABONELIK)
        self.cfg[A][A.ENABLED] = False
        self.assertEqual(api.kimlik_sec(self.cfg), api.ABONELIK)  # a default of api while off is the subscription
        with self.assertRaises(api.Hata):
            api.kimlik_sec(self.cfg, api.API)
        self.assertEqual(api.kimlik_sec({}), api.ABONELIK)

    def test_ekle_flag_marks_the_record_and_the_note(self):
        name = self.add()[names.OUTPUT_KEYS.JOB]
        self.assertEqual(records.load(self.durum, name)[names.RECORD_KEYS.BILLING], api.API)
        self.assertEqual(jobs.load(self.vault, name).meta.get(names.FM_KEYS.RUNNER), api.YURUTUCU_NOTU)
        other = self.add(api_flag=False)[names.OUTPUT_KEYS.JOB]
        self.assertEqual(records.load(self.durum, other)[names.RECORD_KEYS.BILLING], api.ABONELIK)
        self.cfg[A][A.DEFAULT] = "api"
        third = self.add(api_flag=False)[names.OUTPUT_KEYS.JOB]
        self.assertEqual(records.load(self.durum, third)[names.RECORD_KEYS.BILLING], api.API)

    def test_ekle_flag_is_refused_while_off(self):
        self.cfg[A][A.ENABLED] = False
        err = self.cli("ekle", "--proje", "alistirma", "--baslik", "X", "--hedef", "Y.", "--api-kredisi", ok=False)
        self.assertIn("off", err)

    def test_brief_file_field(self):
        os.makedirs(os.path.join(self.durum, "taslak"))
        path = os.path.join(self.durum, "taslak", "is-1.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"proje": "alistirma", "baslik": "B", "hedef": "H.", "api_kredisi": True}, f)
        out = self.cli("ekle", "--brief-dosya", path)
        self.assertEqual(out[names.RECORD_KEYS.BILLING], api.API)

    def test_page_toggle_only_while_queued(self):
        name = self.add(api_flag=False)[names.OUTPUT_KEYS.JOB]
        self.assertEqual(api.kimlik_degistir(self.cfg, self.durum, name, api.API)["kimlik"], api.API)
        self.assertEqual(records.load(self.durum, name)[names.RECORD_KEYS.BILLING], api.API)
        self.assertEqual(jobs.load(self.vault, name).meta.get(names.FM_KEYS.RUNNER), api.YURUTUCU_NOTU)
        api.kimlik_degistir(self.cfg, self.durum, name, api.ABONELIK)
        self.assertEqual(records.load(self.durum, name)[names.RECORD_KEYS.BILLING], api.ABONELIK)
        jobs.update(self.vault, name, status="calisiyor")
        with self.assertRaises(api.Hata):
            api.kimlik_degistir(self.cfg, self.durum, name, api.API)
        with self.assertRaises(api.Hata):
            api.kimlik_degistir(self.cfg, self.durum, name, "bedava")

    def test_ledger_is_idempotent_per_run(self):
        self.assertTrue(api.defter_ekle(self.durum, "a.md", 1, "", 0.25, NOW))
        self.assertFalse(api.defter_ekle(self.durum, "a.md", 1, "", 0.25, NOW))
        self.assertTrue(api.defter_ekle(self.durum, "a.md", 2, "", 0.5, NOW))
        self.assertEqual(api.is_harcamasi(self.durum, "a.md"), 0.75)
        state = api.kalan(self.cfg, self.durum, NOW)
        self.assertEqual((state["harcanan_usd"], state["kalan_tahmini_usd"]), (0.75, 9.25))

    def test_estimate_reasons(self):
        self.assertEqual(api.yetmez_nedeni(self.cfg, self.durum, "1.5", NOW), "")
        self.assertIn("az", api.yetmez_nedeni(self.cfg, self.durum, "20", NOW))
        self.assertIn("süresi doldu", api.yetmez_nedeni(self.cfg, self.durum, "1", datetime(2027, 1, 2)))
        self.cfg[A][A.PYTHON] = os.path.join(self.base, "yok", "python")
        self.assertIn("python", api.yetmez_nedeni(self.cfg, self.durum, "1", NOW))

    def test_karne_worker_cell_reads_back(self):
        cell = karne.worker("opus", api=True)
        self.assertEqual(cell, "Kıdemli · API kredisi (opus)")
        self.assertEqual(karne.model_of(cell), "opus")
        self.assertEqual(karne.worker("opus"), "Kıdemli (opus)")

    def test_executor_kind(self):
        self.assertEqual(yurutucu.kind({}), yurutucu.BG)
        R = names.RECORD_KEYS  # a record as records.load gives it: the write form's keys
        self.assertEqual(yurutucu.kind({R.BILLING: "api"}), yurutucu.BG)  # queued, not started on the credit yet
        self.assertEqual(yurutucu.kind({R.BILLING: "api", R.SDK_STATE: api.BEKLIYOR}), yurutucu.SDK)
        self.assertEqual(yurutucu.kind({R.BILLING: names.BILLING.SUBSCRIPTION, R.SDK_STATE: api.DONDU}), yurutucu.BG)
        self.assertEqual(yurutucu.kind({R.EXTERNAL_CODER: "a/b", R.EXTERNAL_STATE: names.EXTERNAL_STATE.RUNNING}),
                         yurutucu.DIS)


class EnvironmentTest(unittest.TestCase):
    def test_subscription_children_never_get_the_key_and_the_api_child_no_token(self):
        env = {"PATH": "/bin", "ANTHROPIC_API_KEY": "k", "CLAUDE_CODE_OAUTH_TOKEN": "t", "ANTHROPIC_AUTH_TOKEN": "a",
               "OFIS_TEST": "1"}
        sub = yasaklar.claude_ortami(env)
        self.assertNotIn("ANTHROPIC_API_KEY", sub)
        self.assertEqual((sub["CLAUDE_CODE_OAUTH_TOKEN"], sub["OFIS_OTURUMU"]), ("t", "1"))
        self.assertNotIn("ANTHROPIC_API_KEY", yasaklar.abonelik_ortami(env))
        a = yasaklar.api_ortami(env)
        for name in ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_AUTH_TOKEN", "OFIS_TEST"):
            self.assertNotIn(name, a)
        self.assertNotIn("CLAUDE_CODE_ENTRYPOINT", a)


class KeyTest(unittest.TestCase):
    def test_outside_tests_only_the_keychain_command_and_no_content_in_errors(self):
        seen = []

        def fake_run(command, **kw):
            seen.append(command)
            return types.SimpleNamespace(returncode=44, stdout="secret-looking-output-1234567890", stderr="x")
        with mock.patch.dict(os.environ, {sdk_kosucu.FAKE_KEY_ENV: "/bin/echo"}), \
                mock.patch.object(sdk_kosucu.subprocess, "run", fake_run):
            os.environ.pop(yasaklar.TEST_ENV, None)
            try:
                with self.assertRaises(sdk_kosucu.Hata) as ctx:
                    sdk_kosucu.anahtar_oku()
            finally:
                os.environ[yasaklar.TEST_ENV] = "1"
        self.assertEqual(seen, [list(sdk_kosucu.KEY_COMMAND)])  # the fake command is ignored without OFIS_TEST
        self.assertEqual(str(ctx.exception), "anahtar okunamadı")

    def test_a_bad_value_is_refused_without_its_content(self):
        def fake_run(command, **kw):
            return types.SimpleNamespace(returncode=0, stdout="short\n", stderr="")
        with mock.patch.object(sdk_kosucu.subprocess, "run", fake_run):
            with self.assertRaises(sdk_kosucu.Hata) as ctx:
                sdk_kosucu.anahtar_oku()
        self.assertEqual(str(ctx.exception), "anahtar okunamadı")

    def test_masking(self):
        self.assertEqual(sdk_kosucu._clean("a KEY123 b", "KEY123"), "a *** b")
        self.assertEqual(sdk_kosucu._clean("x sk-ant-api03-abc_DEF-1 y"), "x *** y")


class RunTest(Base):
    def test_a_run_uses_the_key_only_in_the_child_and_leaves_it_nowhere(self):
        name, out = self.start()
        rec = self.wait(name)
        self.assertEqual(out[names.RECORD_KEYS.BILLING], api.API)
        self.assertEqual(rec[names.RECORD_KEYS.SDK_STATE], api.BEKLIYOR, self.log_text(name))
        sid = (api.istek(self.durum, name, 1) or {})["oturum_kimligi"]
        self.assertTrue(api.SESSION_ID.fullmatch(sid))
        self.assertEqual(out[names.RECORD_KEYS.SHORT_ID], sid[:8])
        self.assertEqual((rec[names.RECORD_KEYS.SDK_SESSION], rec["sdk_usd"]), (sid, "0.05"))
        self.assertEqual(jobs.load(self.vault, name).meta[names.FM_KEYS.STATUS], names.STATUS.RUNNING)
        [call] = self.sdk.calls()
        # the key reaches the CLI only through the settings' apiKeyHelper (the fake key command), never an environment
        self.assertEqual(call["env_keys"], ["OFIS_OTURUMU"])
        self.assertFalse(call["key_given"])
        self.assertNotIn("ANTHROPIC_API_KEY", call["merged"])
        self.assertTrue(call["helper_key_given"] and call["helper_key_from_command"])
        self.assertEqual(json.loads(call["settings"])["apiKeyHelper"], self.sdk.key_command)
        self.assertNotIn(fakes.FAKE_KEY, call["settings"])
        for gone in ("CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_AUTH_TOKEN", "OFIS_TEST", "OFIS_CONFIG",
                     sdk_kosucu.FAKE_SDK_ENV, sdk_kosucu.FAKE_KEY_ENV):
            self.assertNotIn(gone, call["merged"])
        self.assertEqual((call["session_id"], call["resume"], call["model"]), (sid, None, "sonnet"))
        self.assertEqual(call["system_prompt"]["type"], "preset")
        self.assertIn(names.CMD_FILE, call["system_prompt"]["append"])  # the very contract of a subscription session
        self.assertEqual(call["extra_args"]["name"], rec[names.RECORD_KEYS.SESSION])
        self.assertEqual({k: v for k, v in call["extra_args"].items() if k != "name" and v is None},
                         {"strict-mcp-config": None, "disable-slash-commands": None})  # launch.light_options
        self.assertIn("Workflow", call["disallowed_tools"])
        self.assertIsNone(call["setting_sources"])  # all sources: the project's CLAUDE.md and settings too
        self.assertTrue(0 < call["max_budget_usd"] <= 1.5)
        self.assertEqual(api.defter(self.durum)[0]["usd"], 0.05)
        # the secret rule: not one byte of the key in durum/, the vault or a runner log
        self.assertEqual(self.files_holding(fakes.FAKE_KEY), [])
        self.assertEqual(self.files_holding("inherited-key-from-the-shell"), [])

    def test_the_light_start_reaches_the_sdk_and_an_older_request_runs_as_before(self):
        import types
        import sdk_kosucu
        sdk = types.SimpleNamespace(ClaudeAgentOptions=lambda **kw: kw, PermissionResultDeny=None)
        req = {"oturum": "office-x", "cwd": self.tmp.name, "ek_sistem": "", "ayarlar": "{}"}
        state = {"izinler": [], "stderr": []}
        self.assertEqual(sdk_kosucu.options_of(sdk, req, state, ["k"])["extra_args"], {"name": "office-x"})
        got = sdk_kosucu.options_of(sdk, {**req, "hafif": True, "mcp": '{"mcpServers": {}}', "skiller": True}, state, ["k"])
        self.assertEqual(got["extra_args"], {"name": "office-x", "strict-mcp-config": None, "mcp-config": '{"mcpServers": {}}'})

    def test_an_answer_resumes_the_session_as_run_two_and_books_only_the_delta(self):
        name, _ = self.start()
        rec = self.wait(name)
        # run 2 costs $0.03: the meter sees it, and total_cost_usd is $0.08 (cumulative: the CLI restored $0.05)
        self.sdk.flag("usd", "0.03")
        self.sdk.flag("tur_usd", "0.03")  # what run 2 adds to the transcript (the meter)
        ofis.write_json_atomic(os.path.join(self.durum, names.STATE_DIRS.OUTBOX), "1-x.json",
                               {"id": "1-x", "oturum": rec[names.RECORD_KEYS.SESSION], "is": name, "metin": "[Ofis · cevap] Evet."})
        self.po.process_outbox()
        rec2 = self.wait(name)
        self.assertEqual(rec2[names.RECORD_KEYS.SDK_RUN], "2")
        calls = self.sdk.calls()
        self.assertEqual((calls[1]["resume"], calls[1]["session_id"]), (rec[names.RECORD_KEYS.SDK_SESSION], None))
        self.assertEqual([round(e["usd"], 4) for e in api.defter(self.durum)], [0.05, 0.03])  # never 0.08 again
        self.assertEqual(api.istek(self.durum, name, 2)["usd_once"], 0.05)
        self.assertEqual(api.sonuc(self.durum, name, 2)["usd"], 0.08)
        self.assertEqual(rec2["sdk_usd"], "0.08")
        self.assertEqual(os.listdir(os.path.join(self.durum, names.STATE_DIRS.OUTBOX)), [])
        self.assertEqual(self.files_holding(fakes.FAKE_KEY), [])

    def test_a_message_waits_while_a_run_goes(self):
        self.sdk.flag("yavas")
        name, _ = self.start()
        rec = records.load(self.durum, name)
        ofis.write_json_atomic(os.path.join(self.durum, names.STATE_DIRS.OUTBOX), "1-x.json",
                               {"id": "1-x", "oturum": rec[names.RECORD_KEYS.SESSION], "is": name, "metin": "[Ofis · cevap] Evet."})
        self.po.process_outbox()
        self.assertEqual(records.load(self.durum, name)[names.RECORD_KEYS.SDK_RUN], "1")
        self.assertEqual(len(os.listdir(os.path.join(self.durum, names.STATE_DIRS.OUTBOX))), 1)
        self.cli("iptal", name)

    def test_the_subscription_session_never_gets_the_key(self):
        self.fake_flag("env-log")
        name = self.add(api_flag=False)[names.OUTPUT_KEYS.JOB]
        self.cli("baslat", name)
        with open(os.path.join(self.fake.dir, "env.jsonl")) as f:
            rows = [json.loads(line) for line in f]
        bg = [r for r in rows if r["args"] == ["--bg"]]
        self.assertTrue(bg)
        for r in rows:
            self.assertNotIn("ANTHROPIC_API_KEY", r["names"])
        self.assertIn("OFIS_OTURUMU", bg[0]["names"])

    def fake_flag(self, name):
        with open(os.path.join(self.fake.dir, name), "w") as f:
            f.write("")

    def test_too_little_credit_starts_on_the_subscription_with_one_notice(self):
        self.cfg[A][A.TOTAL_USD] = 0.5
        name, out = self.start()
        rec = records.load(self.durum, name)
        self.assertEqual(rec[names.RECORD_KEYS.BILLING], api.ABONELIK)
        self.assertIn("az", rec[names.RECORD_KEYS.API_FALLBACK])
        self.assertEqual(self.sdk.calls(), [])
        self.assertTrue(any(c["args"][:1] == ["--bg"] for c in self.fake.calls()))
        job = jobs.load(self.vault, name)
        self.assertIn("iş abonelikle (sonnet) başlatıldı", job.body)
        self.assertEqual(job.meta.get(names.FM_KEYS.RUNNER), "claude")
        self.po.check_api_kredisi()
        self.po.check_api_kredisi()
        self.assertEqual(sum("abonelikle sürüyor" in q for q in fakes.page_notices(self.durum)), 1)

    def test_a_worktree_start_goes_on_the_subscription(self):
        name = self.add()[names.OUTPUT_KEYS.JOB]
        self.cli("baslat", name, "--worktree")
        self.assertEqual(records.load(self.durum, name)[names.RECORD_KEYS.BILLING], api.ABONELIK)
        self.assertEqual(self.sdk.calls(), [])

    def test_credit_out_without_tools_hands_over_to_the_subscription(self):
        self.sdk.flag("kredi")
        name, _ = self.start()
        rec = self.wait(name)
        self.assertEqual(rec[names.RECORD_KEYS.SDK_STATE], api.GERI_DONUS, self.log_text(name))
        self.po.check_api_kredisi()
        rec = records.load(self.durum, name)
        self.assertEqual((rec[names.RECORD_KEYS.SDK_STATE], rec[names.RECORD_KEYS.BILLING]), (api.DONDU, api.ABONELIK))
        bg = [c for c in self.fake.calls() if c["args"][:1] == ["--bg"]]
        self.assertEqual(bg[-1]["args"][:3], ["--bg", "--name", rec[names.RECORD_KEYS.SESSION]])
        self.assertIn("API kredisinden aboneliğe devralma", bg[-1]["args"][-1])
        self.assertIn("Bir modül yaz.", bg[-1]["args"][-1])
        self.assertIn("API kredisi bitti ya da yetmedi", jobs.load(self.vault, name).body)
        self.assertEqual(yurutucu.of_job(self.durum, name), yurutucu.BG)

    def test_credit_out_after_tools_waits_for_the_owner(self):
        self.sdk.flag("kredi")
        self.sdk.flag("arac")
        name, _ = self.start()
        self.wait(name)
        self.po.check_api_kredisi()
        self.assertEqual(records.load(self.durum, name)[names.RECORD_KEYS.SDK_STATE], api.SORULDU)
        self.assertEqual(jobs.load(self.vault, name).meta[names.FM_KEYS.STATUS], names.STATUS.STUCK)
        self.assertFalse(any(c["args"][:1] == ["--bg"] for c in self.fake.calls()))
        self.cli("devam", name)  # the owner's yes
        self.po.process_outbox()  # the devam message waits for the takeover
        self.po.check_api_kredisi()
        self.assertEqual(records.load(self.durum, name)[names.RECORD_KEYS.SDK_STATE], api.DONDU)
        self.assertTrue(any(c["args"][:1] == ["--bg"] for c in self.fake.calls()))

    def test_credit_out_in_a_removed_project_stops_without_asking(self):
        self.sdk.flag("kredi")
        self.sdk.flag("arac")
        name, _ = self.start()
        self.wait(name)
        self.po.cfg[names.CONFIG.PROJECTS].pop(records.load(self.durum, name)[names.RECORD_KEYS.PROJECT])
        self.po.check_api_kredisi()
        job = jobs.load(self.vault, name)
        self.assertEqual(job.meta[names.FM_KEYS.STATUS], names.STATUS.STUCK)
        self.assertIn("is not in the office.json registry", job.body)
        self.assertNotEqual(records.load(self.durum, name)[names.RECORD_KEYS.SDK_STATE], api.SORULDU)
        self.assertFalse(any(c["args"][:1] == ["--bg"] for c in self.fake.calls()))

    def test_a_denied_permission_gives_one_notice(self):
        self.sdk.flag("izin")
        name, _ = self.start()
        rec = self.wait(name)
        self.assertEqual(rec[names.RECORD_KEYS.SDK_PERMISSION], "1:Bash")
        self.assertEqual(api.sonuc(self.durum, name, 1)["izinler"], ["Bash"])
        self.po.check_api_kredisi()
        self.po.check_api_kredisi()
        self.assertEqual(sum("izin onayı istedi" in q["text"] for q in self.ceo.queue()), 1)

    def test_an_error_holding_the_key_is_masked(self):
        self.sdk.flag("sizinti")
        name, _ = self.start()
        rec = self.wait(name)
        self.assertIn("***", rec[names.RECORD_KEYS.SDK_ERROR])
        self.assertNotIn(fakes.FAKE_KEY, rec[names.RECORD_KEYS.SDK_ERROR])
        self.assertEqual(self.files_holding(fakes.FAKE_KEY), [])

    def test_iptal_stops_the_runner_and_its_group(self):
        self.sdk.flag("yavas")
        name, _ = self.start()
        pid_file = os.path.join(self.sdk.dir, "cocuk.pid")
        deadline = time.time() + 20
        while not os.path.exists(pid_file) and time.time() < deadline:
            time.sleep(0.1)
        with open(pid_file) as f:
            child = int(f.read())
        out = self.cli("iptal", name)
        self.assertTrue(out.get("api_kredisi_durduruldu"))
        rec = self.wait(name, timeout=15)
        self.assertFalse(api.runner_alive(rec.get("sdk_pid"), name))
        time.sleep(0.3)
        with self.assertRaises(OSError):
            os.kill(child, 0)  # the tool it started went with it

    def test_the_limit_stop_stops_the_runner(self):
        self.sdk.flag("yavas")
        name, _ = self.start()
        time.sleep(0.5)
        usage = types.SimpleNamespace(cost=99.0, calls=1, tokens=10, session_id="", session_ids=[],
                                      cost_known=True, last_write=None)
        job = jobs.load(self.vault, name)
        self.po._stop_for_limit(job, usage)
        self.assertEqual(jobs.load(self.vault, name).meta[names.FM_KEYS.STATUS], names.STATUS.STUCK)
        rec = self.wait(name, timeout=15)
        self.assertFalse(api.runner_alive(rec.get("sdk_pid"), name))

    def test_silent_check_sees_the_runner(self):
        self.sdk.flag("yavas")
        name, _ = self.start()
        self.po.check_silent()
        self.assertNotIn(name, self.po.silent)
        self.cli("iptal", name)

    def test_page_state_carries_the_estimate_and_the_payer_never_the_key(self):
        name, _ = self.start()
        self.wait(name)
        page = api.sayfa(self.cfg, self.durum, NOW)
        self.assertEqual((page["toplam_usd"], page["harcanan_usd"]), (10.0, 0.05))
        self.assertNotIn(fakes.FAKE_KEY, json.dumps(page))


class SpawnFailureTest(Base):
    """A runner that started but whose record could not be written: it is killed before any fallback, and when it
    cannot be killed the job stays `baslatiliyor` — never a second executor."""

    def test_record_failure_kills_the_runner_then_falls_back(self):
        self.sdk.flag("yavas")
        name = self.add()[names.OUTPUT_KEYS.JOB]
        real = records.update
        started = []

        def failing(durum_dir, job_name, fields, **kw):
            if fields.get(names.RECORD_KEYS.SDK_STATE) == api.CALISIYOR:
                started.append(api._CHILDREN[-1])
                raise OSError("disk full")
            return real(durum_dir, job_name, fields, **kw)
        with mock.patch.object(api.records, "update", failing):
            self.cli("baslat", name)
        self.assertEqual(len(started), 1)
        self.assertIsNotNone(started[0].poll())  # the runner is gone
        self.assertEqual(records.load(self.durum, name)[names.RECORD_KEYS.BILLING], api.ABONELIK)
        self.assertEqual(sum(1 for c in self.fake.calls() if c["args"][:1] == ["--bg"]), 1)

    def test_an_unkillable_runner_leaves_the_job_unconfirmed(self):
        name = self.add()[names.OUTPUT_KEYS.JOB]

        def failing(*a, **kw):
            raise api.Belirsiz("API kredisi koşucusu durdurulamadı; iş çalışıyor olabilir")
        with mock.patch.object(api, "baslat_calisma", failing):
            err = self.cli("baslat", name, ok=False)
        self.assertIn("launch unconfirmed", err)
        self.assertFalse(any(c["args"][:1] == ["--bg"] for c in self.fake.calls()))
        self.assertEqual(jobs.load(self.vault, name).meta[names.FM_KEYS.STATUS], names.STATUS.STARTING)
        self.assertEqual(records.load(self.durum, name)[names.RECORD_KEYS.BILLING], api.API)


class ReviewFixTest(Base):
    """The independent review's findings (2026-12-07): the meter books every run (also one without a ResultMessage),
    running runs reserve their cap, the credit's end stops run n+1 and running runs, an unconfirmed run start never
    falls back, orphaned process-group members are stopped, a job no longer active gets no run, and the limit stop
    never holds the job lock while the runner books its result."""

    def bill(self, name, usd):
        """One more priced call in the job's API transcript (claude-sonnet-5-5 input $2/M)."""
        import transcript
        rec = records.load(self.durum, name)
        folder = transcript.project_folder(self.projects_dir, rec[names.RECORD_KEYS.WORKDIR])
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, rec[names.RECORD_KEYS.SDK_SESSION] + ".jsonl"), "a") as f:
            f.write(json.dumps({"type": "assistant", "timestamp": "2026-12-07T07:00:00.000Z",
                                "message": {"id": f"msg_{time.time_ns()}", "model": "claude-sonnet-5-5",
                                            "role": "assistant", "content": [], "stop_reason": "end_turn",
                                            "usage": {"input_tokens": int(round(usd * 500000)), "output_tokens": 0,
                                                      "cache_creation_input_tokens": 0,
                                                      "cache_read_input_tokens": 0}}}) + "\n")

    def orphan_group(self):
        """(leader pid, member pid): a process group whose leader has exited and whose member still runs."""
        proc = subprocess.Popen(["/bin/sh", "-c", "sleep 60 & echo $!"], stdout=subprocess.PIPE, text=True,
                                start_new_session=True)
        member = int(proc.stdout.readline())
        proc.wait()
        proc.stdout.close()
        self.addCleanup(lambda: os.kill(member, signal.SIGKILL) if api._alive(member) else None)
        return proc.pid, member

    def fake_run(self, name, n, pid, minutes_old=5):
        """Run n of the job as if its runner had started and died: request n (old), record calisiyor with pid."""
        path = api._path(self.durum, name, n, "istek.json")
        records._write(path, {"n": n, "is": name, "azami_usd": 1.0})
        old = time.time() - minutes_old * 60
        os.utime(path, (old, old))
        records.update(self.durum, name, {"sdk_durum": api.CALISIYOR, "sdk_calisma": str(n), "sdk_pid": str(pid)},
                       create=False)

    def test_a_run_without_a_result_is_booked_from_the_meter_and_its_orphans_are_stopped(self):
        name, _ = self.start()
        self.wait(name)
        self.assertEqual(api.is_harcamasi(self.durum, name), 0.05)
        leader, member = self.orphan_group()
        self.fake_run(name, 2, leader)
        self.bill(name, 0.4)  # run 2 spent $0.40 and died without a ResultMessage
        # the job was cancelled meanwhile: the sweep settles its run all the same
        jobs.update(self.vault, name, status="iptal")
        self.po.check_api_kredisi()
        rec = records.load(self.durum, name)
        self.assertEqual(rec[names.RECORD_KEYS.SDK_STATE], api.BEKLIYOR)
        self.assertEqual(api.sonuc(self.durum, name, 2)["tur"], "kesildi")
        self.assertEqual([round(e["usd"], 4) for e in api.defter(self.durum)], [0.05, 0.4])
        self.assertEqual(rec["sdk_usd"], "0.45")
        time.sleep(0.2)
        self.assertFalse(api._alive(member) and subprocess.run(["ps", "-o", "stat=", "-p", str(member)],
                                                               capture_output=True, text=True).stdout.strip()
                         not in ("", "Z"))
        api.uygula(self.durum, name, api.sonuc(self.durum, name, 2))  # idempotent per (job, run)
        self.assertEqual(len(api.defter(self.durum)), 2)

    def test_a_live_run_reserves_its_cap(self):
        self.sdk.flag("yavas")
        name, _ = self.start("--butce", "6")  # budget $6, credit $10
        self.assertEqual(api.istek(self.durum, name, 1)["azami_usd"], 6.0)
        self.assertEqual(api.canli(self.durum), 6.0)
        self.assertIn("az", api.yetmez_nedeni(self.cfg, self.durum, "6", NOW))  # 10 − 6 < 6
        self.assertEqual(api.yetmez_nedeni(self.cfg, self.durum, "1.5", NOW), "")
        self.cli("iptal", name)

    def test_the_run_cap_is_the_budget_minus_the_metered_spending(self):
        name, _ = self.start()  # budget $1.50
        self.wait(name)
        self.bill(name, 0.5)  # the transcript holds $0.55 now
        cap = api._cap(self.cfg, self.durum, name, records.load(self.durum, name), NOW)
        self.assertAlmostEqual(cap, 0.95, places=4)

    def test_the_end_date_stops_run_n_plus_one_and_hands_over(self):
        name, _ = self.start()
        rec = self.wait(name)
        self.cfg[A][A.EXPIRES] = "2026-12-01T00:00:00+00:00"
        with self.assertRaises(api.Hata) as ctx:
            api.baslat_calisma(self.cfg, self.durum, name, "x", now=NOW)
        self.assertIn("süresi doldu", str(ctx.exception))
        ofis.write_json_atomic(os.path.join(self.durum, names.STATE_DIRS.OUTBOX), "1-x.json",
                               {"id": "1-x", "oturum": rec[names.RECORD_KEYS.SESSION], "is": name, "metin": "[Ofis · cevap] Evet."})
        self.po.process_outbox()
        rec = records.load(self.durum, name)
        self.assertEqual(rec[names.RECORD_KEYS.SDK_STATE], api.GERI_DONUS)
        self.assertIn("süresi doldu", rec[names.RECORD_KEYS.API_FALLBACK])
        self.po.check_api_kredisi()
        self.assertEqual(records.load(self.durum, name)[names.RECORD_KEYS.BILLING], api.ABONELIK)

    def test_the_end_date_stops_a_running_run(self):
        self.sdk.flag("yavas")
        name, _ = self.start()
        time.sleep(0.5)
        self.cfg[A][A.EXPIRES] = "2026-12-01T00:00:00+00:00"
        self.po.check_api_kredisi()
        rec = records.load(self.durum, name)
        self.assertFalse(api.runner_alive(rec.get("sdk_pid"), name))
        self.assertEqual(rec[names.RECORD_KEYS.SDK_STATE], api.GERI_DONUS)
        self.assertIn("süresi doldu", rec[names.RECORD_KEYS.API_FALLBACK])

    def test_an_unconfirmed_run_start_never_falls_back(self):
        name, _ = self.start()
        rec = self.wait(name)
        ofis.write_json_atomic(os.path.join(self.durum, names.STATE_DIRS.OUTBOX), "1-x.json",
                               {"id": "1-x", "oturum": rec[names.RECORD_KEYS.SESSION], "is": name, "metin": "[Ofis · cevap] Evet."})
        bg_before = sum(1 for c in self.fake.calls() if c["args"][:1] == ["--bg"])

        def unsure(*a, **kw):
            raise api.Belirsiz("API kredisi koşucusu durdurulamadı; iş çalışıyor olabilir")
        with mock.patch.object(api, "baslat_calisma", unsure):
            self.po.process_outbox()
            self.po.check_api_kredisi()
        rec2 = records.load(self.durum, name)
        self.assertEqual((rec2[names.RECORD_KEYS.SDK_STATE], rec2[names.RECORD_KEYS.BILLING]), (api.BEKLIYOR, api.API))
        self.assertFalse(rec2.get(names.RECORD_KEYS.API_FALLBACK))
        self.assertEqual(len(os.listdir(os.path.join(self.durum, names.STATE_DIRS.OUTBOX))), 1)  # the message stays
        self.assertEqual(sum(1 for c in self.fake.calls() if c["args"][:1] == ["--bg"]), bg_before)
        self.assertIn("durdurulamadı", self.po.last_error)
        self.assertTrue(any("çalışıyor olabilir" in q["text"] for q in self.ceo.queue()))

    def test_a_job_no_longer_active_gets_no_run(self):
        name, _ = self.start()
        rec = self.wait(name)
        jobs.update(self.vault, name, status="iptal")
        with self.assertRaises(api.Reddedildi):
            api.baslat_calisma(self.cfg, self.durum, name, "x", now=NOW)
        self.assertEqual(records.load(self.durum, name)[names.RECORD_KEYS.SDK_RUN], "1")
        self.assertIsNone(api.istek(self.durum, name, 2))

    def test_a_run_that_could_not_start_begins_no_attempt(self):
        name, _ = self.start()
        self.wait(name)
        log = api._path(self.durum, name, 2, "log")
        os.makedirs(log)  # the run's log cannot be opened
        with self.assertRaises(api.Hata):
            api.baslat_calisma(self.cfg, self.durum, name, "x", now=NOW, yeni_deneme=True)
        self.assertFalse(records.load(self.durum, name)["attempt_since"])
        os.rmdir(log)
        seen, real = [], api.subprocess.Popen

        def popen(*a, **kw):
            if api.RUNNER in a[0]:
                seen.append(records.load(self.durum, name)["attempt_since"])
            return real(*a, **kw)
        with mock.patch.object(api.subprocess, "Popen", popen):
            api.baslat_calisma(self.cfg, self.durum, name, "x", now=NOW, yeni_deneme=True)
        self.assertTrue(seen and seen[0], "on record before the runner starts")
        self.wait(name)

    def test_a_runner_the_record_does_not_name_blocks_a_new_run(self):
        name, _ = self.start()
        self.wait(name)
        with mock.patch.object(api, "kosucular", lambda job_name: [12345]):
            with self.assertRaises(api.Hata) as ctx:
                api.baslat_calisma(self.cfg, self.durum, name, "x", now=NOW)
        self.assertEqual(str(ctx.exception), api.CALISIYOR)

    def test_a_runner_of_the_twin_job_does_not_count(self):
        # two jobs added in the same second are X and X-2 (parallel parts): X-2's runner sent X to the subscription
        line = f"python3 -I {api.RUNNER} calistir {self.durum} 2026-12-24-151830-blog-2 1"
        with mock.patch.object(api, "_ps_rows", lambda: [(4242, 4242, line)]):
            self.assertEqual(api.kosucular("2026-12-24-151830-blog"), [])
            self.assertEqual(api.kosucular("2026-12-24-151830-blog-2.md"), [4242])

    def test_a_runner_with_a_long_command_line_is_still_seen(self):
        # the run number is at the very end: a cut line would make a live runner look gone
        folder, name = os.path.join(self.durum, "x" * 2000), "2026-12-24-151830-blog"
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)", "sdk_kosucu.py", "calistir",
                                 folder, name, "1"])
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        with mock.patch.dict(os.environ, {"COLUMNS": "80"}):
            self.assertTrue(api.runner_alive(proc.pid, name))
            self.assertEqual(api.kosucular(name), [proc.pid])
            self.assertFalse(api.runner_alive(proc.pid, name + "-2"))

    def test_a_start_never_adds_a_second_executor(self):
        for kind in (api.ariza.BUSY, api.ariza.CLOSED):  # its own runner goes; cancelled in between
            name = self.add()[names.OUTPUT_KEYS.JOB]
            with mock.patch.object(api, "baslat_calisma", mock.Mock(side_effect=api.Hata("x", kind))):
                self.cli("baslat", name, ok=False)
            self.assertEqual(self.fake.calls(), [])
            rec = records.load(self.durum, name)
            self.assertEqual(rec[names.RECORD_KEYS.BILLING], api.API)
            self.assertFalse(rec.get(names.RECORD_KEYS.API_FALLBACK))
            self.cli("iptal", name)

    def test_the_limit_stop_does_not_hold_the_lock_while_the_runner_books(self):
        self.sdk.flag("yavas")
        name, _ = self.start()
        time.sleep(0.5)
        usage = types.SimpleNamespace(cost=99.0, calls=1, tokens=10, session_id="", session_ids=[],
                                      cost_known=True, last_write=None)
        began = time.monotonic()
        self.po._stop_for_limit(jobs.load(self.vault, name), usage)
        self.assertLess(time.monotonic() - began, api.STOP_WAIT_S - 1)  # no 5 s freeze on the job lock
        self.assertEqual(jobs.load(self.vault, name).meta[names.FM_KEYS.STATUS], names.STATUS.STUCK)
        rec = self.wait(name, timeout=15)
        self.assertEqual(rec[names.RECORD_KEYS.SDK_STATE], api.BEKLIYOR)  # the runner itself settled the stopped run
        self.assertEqual(api.sonuc(self.durum, name, 1)["tur"], "durduruldu")


class Review2Test(Base):
    """The second review's findings (2026-12-10): a run is booked at the larger of the meter and its own
    total_cost_usd (cumulative on a resume), an untrustworthy meter falls back to the reservation, a max-budget stop the
    credit bound and a run that never started go to the subscription, a non-credit fault stops the job, the switch
    turned off stops running runs, and a folder setting that could redirect the key refuses the run."""

    bill = ReviewFixTest.bill
    orphan_group = ReviewFixTest.orphan_group
    fake_run = ReviewFixTest.fake_run

    def answer(self, name):
        rec = records.load(self.durum, name)
        ofis.write_json_atomic(os.path.join(self.durum, names.STATE_DIRS.OUTBOX), f"{time.time_ns()}-x.json",
                               {"id": "1-x", "oturum": rec[names.RECORD_KEYS.SESSION], "is": name, "metin": "[Ofis · cevap] Evet."})
        self.po.process_outbox()

    def test_a_model_the_meter_cannot_price_is_booked_from_the_run_cost(self):
        self.sdk.flag("tur_usd", "0")  # the meter sees nothing (an unpriced model, or another transcript folder)
        self.sdk.flag("usd", "0.07")
        name, _ = self.start()
        self.wait(name)
        self.sdk.flag("usd", "0.02")  # run 2: total_cost_usd 0.09, cumulative (the CLI restored 0.07)
        self.answer(name)
        rec = self.wait(name)
        self.assertEqual(rec[names.RECORD_KEYS.SDK_RUN], "2")
        self.assertEqual([round(e["usd"], 4) for e in api.defter(self.durum)], [0.07, 0.02])
        self.assertEqual(rec["sdk_usd"], "0.09")

    def test_an_unpriced_meter_books_a_run_without_a_result_at_its_reservation(self):
        import transcript
        name, _ = self.start()
        self.wait(name)
        leader, _member = self.orphan_group()
        self.fake_run(name, 2, leader)  # its request reserved $1.00
        rec = records.load(self.durum, name)
        folder = transcript.project_folder(self.projects_dir, rec[names.RECORD_KEYS.WORKDIR])
        with open(os.path.join(folder, rec[names.RECORD_KEYS.SDK_SESSION] + ".jsonl"), "a") as f:
            f.write(json.dumps({"type": "assistant", "timestamp": "2026-12-07T07:00:00.000Z",
                                "message": {"id": "msg_unpriced", "model": "claude-bilinmeyen-9", "role": "assistant",
                                            "content": [], "usage": {"input_tokens": 1000, "output_tokens": 10}}})
                    + "\n")
        self.po.check_api_kredisi()
        self.assertEqual([round(e["usd"], 4) for e in api.defter(self.durum)], [0.05, 1.0])

    def test_a_job_folder_named_through_a_link_is_metered_at_its_real_path(self):
        name, _ = self.start()
        rec = self.wait(name)
        link = os.path.join(self.base, "alistirma-link")
        os.symlink(self.alistirma, link)
        # the CLI names its transcript folder after the request's cwd, the real path; a record naming the folder
        # another way must still find it
        total, api_part, unpriced = api.olcum(dict(rec, calisma_dizini=link, harcanan_usd="0"), taze=True,
                                              ayrinti=True)
        self.assertEqual((round(total, 4), round(api_part, 4), unpriced), (0.05, 0.05, 0))

    def test_a_budget_stop_the_credit_bound_hands_the_job_to_the_subscription(self):
        name, _ = self.start()  # budget $1.50
        self.wait(name)
        self.cfg[A][A.TOTAL_USD] = 0.55  # $0.50 left: below the job's $1.45
        self.sdk.flag("butce_sonu")
        self.answer(name)
        rec = self.wait(name)
        self.assertEqual(api.istek(self.durum, name, 2)["sinir"], api.SINIR_KREDI)
        self.assertEqual(rec[names.RECORD_KEYS.SDK_STATE], api.GERI_DONUS)
        self.assertIn("kredi", rec[names.RECORD_KEYS.API_FALLBACK])
        self.po.check_api_kredisi()
        self.assertEqual(records.load(self.durum, name)[names.RECORD_KEYS.BILLING], api.ABONELIK)

    def test_a_budget_stop_the_job_bound_stays_the_jobs_own_limit(self):
        name, _ = self.start("--butce", "0.2")
        self.wait(name)
        self.sdk.flag("butce_sonu")
        self.answer(name)
        rec = self.wait(name)
        self.assertEqual(api.istek(self.durum, name, 2)["sinir"], api.SINIR_IS)
        self.assertEqual(rec[names.RECORD_KEYS.SDK_STATE], api.BEKLIYOR)
        self.assertFalse(rec.get(names.RECORD_KEYS.API_FALLBACK))

    def test_a_run_that_never_started_goes_to_the_subscription(self):
        self.sdk.flag("hic")  # the CLI answers nothing (no key, the SDK or the CLI missing)
        name, _ = self.start()
        rec = self.wait(name)
        self.assertEqual(api.sonuc(self.durum, name, 1)["mesaj_sayisi"], 0)
        self.assertEqual(rec[names.RECORD_KEYS.SDK_STATE], api.GERI_DONUS)
        self.assertIn("başlayamadı", rec[names.RECORD_KEYS.API_FALLBACK])
        self.po.check_api_kredisi()
        self.assertEqual(records.load(self.durum, name)[names.RECORD_KEYS.BILLING], api.ABONELIK)

    def test_a_folder_setting_that_could_redirect_the_key_refuses_the_run(self):
        os.makedirs(os.path.join(self.alistirma, ".claude"))
        with open(os.path.join(self.alistirma, ".claude", "settings.local.json"), "w") as f:
            json.dump({"env": {"ANTHROPIC_BASE_URL": "https://example.invalid"}}, f)
        name, _ = self.start()
        rec = self.wait(name)
        self.assertEqual(self.sdk.calls(), [])  # the SDK never started: the key went nowhere
        self.assertIn("ANTHROPIC_BASE_URL", rec[names.RECORD_KEYS.API_FALLBACK])
        self.assertEqual(rec[names.RECORD_KEYS.SDK_STATE], api.GERI_DONUS)

    def test_the_settings_trap_check(self):
        folder = os.path.join(self.base, "tuzak")
        os.makedirs(os.path.join(folder, ".claude"))
        self.assertEqual(sdk_kosucu.ayar_tuzagi(folder), "")
        path = os.path.join(folder, ".claude", "settings.json")
        for data, want in (({"env": {"FOO": "1"}, "permissions": {}}, ""),
                           ({"apiKeyHelper": "echo x"}, "apiKeyHelper"),
                           ({"env": {"ANTHROPIC_API_KEY": "x"}}, "ANTHROPIC_API_KEY"),
                           ({"env": {"ANTHROPIC_AUTH_TOKEN": "x"}}, "ANTHROPIC_AUTH_TOKEN")):
            with self.subTest(data=data):
                with open(path, "w") as f:
                    json.dump(data, f)
                got = sdk_kosucu.ayar_tuzagi(folder)
                self.assertTrue(want in got if want else got == "", got)
        with open(path, "w") as f:
            f.write("{not json")
        self.assertIn("okunamadı", sdk_kosucu.ayar_tuzagi(folder))

    def test_a_fault_that_is_not_the_credit_stops_the_job_with_its_reason(self):
        name, _ = self.start()
        self.wait(name)

        def broken(*a, **kw):
            raise api.Hata("API oturumunun kimliği yok; devam ettirilemez")
        with mock.patch.object(api, "baslat_calisma", broken):
            self.answer(name)
        rec = records.load(self.durum, name)
        self.assertEqual((rec[names.RECORD_KEYS.SDK_STATE], rec[names.RECORD_KEYS.BILLING]), (api.BEKLIYOR, api.API))  # not handed over
        self.assertFalse(rec.get(names.RECORD_KEYS.API_FALLBACK))
        note = jobs.load(self.vault, name)
        self.assertEqual(note.meta[names.FM_KEYS.STATUS], names.STATUS.STUCK)
        self.assertIn("kimliği yok", note.body)
        self.assertTrue(any("kimliği yok" in q["text"] for q in self.ceo.queue()))

    def test_credit_reasons_are_their_own_exception(self):
        name, _ = self.start()
        self.wait(name)
        self.cfg[A][A.ENABLED] = False
        with self.assertRaises(api.KrediYok):
            api.baslat_calisma(self.cfg, self.durum, name, "x", now=NOW)

    def test_switching_the_credit_off_stops_a_running_run_and_the_other_runners(self):
        self.sdk.flag("yavas")
        name, _ = self.start()
        time.sleep(0.5)
        self.cfg[A][A.ENABLED] = False
        with mock.patch.object(api, "rezerv_durdur", wraps=api.rezerv_durdur) as stop:
            self.po.check_api_kredisi()
        stop.assert_called_once()
        rec = records.load(self.durum, name)
        self.assertFalse(api.runner_alive(rec.get("sdk_pid"), name))
        self.assertEqual(rec[names.RECORD_KEYS.SDK_STATE], api.GERI_DONUS)
        self.assertIn("kapatıldı", rec[names.RECORD_KEYS.API_FALLBACK])

    def test_while_the_credit_is_on_no_runner_is_stopped(self):
        with mock.patch.object(api, "rezerv_durdur") as stop:
            self.po.check_api_kredisi()
        stop.assert_not_called()


class InheritedPayerTest(unittest.TestCase):
    """An inherited API payer (workflow round, escalation, parallel part, scheduled run) never fails the chain when
    the owner switched the credit off: it falls back to the subscription; an explicit api request is still refused."""

    def test_inherited_api_falls_back_when_switch_is_off(self):
        import api_kredisi as api
        off = {"api_kredisi": {"acik": False}}
        on = {"api_kredisi": {"acik": True}}
        self.assertEqual(api.kimlik_sec(off, api.MIRAS), api.ABONELIK)
        self.assertEqual(api.kimlik_sec(on, api.MIRAS), api.API)
        with self.assertRaises(api.Hata):
            api.kimlik_sec(off, api.API)


class EnglishNamesTest(Base):
    """Phase 1 of the English names: the config block, the payer values, the record keys and the ledger folder are read
    in their English spelling too (bin/names.py); writing stays in the write form."""

    def english_cfg(self, **block):
        cfg = {k: v for k, v in self.cfg.items() if k not in ("api_kredisi", "vault_ofis")}
        cfg["vault_folder"] = self.vault
        cfg["api_credit"] = {"enabled": True, "default": "subscription", "total_usd": 10,
                             "expires": "2026-12-31T00:00:00+03:00", "per_job_cap_usd": None,
                             "per_ceo_message_cap_usd": 3, "python": sys.executable,
                             "billing_url": "https://platform.claude.com/settings/billing", **block}
        return cfg

    def test_english_config_block(self):
        cfg = self.english_cfg(default="api", per_job_cap_usd=2)
        s = api.ayarlar(cfg)
        self.assertEqual((s["acik"], s["varsayilan"], s["toplam_usd"], s["is_basi_sinir_usd"]), (True, api.API, 10, 2))
        self.assertEqual(api.ceo_sinir(cfg), 3)
        self.assertEqual(api.kimlik_sec(cfg), api.API)
        self.assertEqual(api.ayarlar(self.english_cfg())["varsayilan"], api.ABONELIK)
        self.assertFalse(api.ayarlar(self.english_cfg(enabled=False))["acik"])
        self.assertIn("kapalı", api.yetmez_nedeni(self.english_cfg(enabled=False), self.durum, "1", NOW))

    def test_english_payer_values(self):
        self.assertEqual(api.kimlik_sec(self.cfg, "subscription"), api.ABONELIK)
        self.assertEqual(api.varsayilan_dogrula("subscription"), [])
        self.assertNotEqual(api.varsayilan_dogrula("bedava"), [])
        with names.write_mode("en"):  # the write form flips; the readers still understand the Turkish value
            self.assertEqual(names.canon(names.BILLING, "abonelik"), "subscription")
            self.assertEqual(api.varsayilan_dogrula("abonelik"), [])

    def test_page_toggle_with_english_config_and_payer(self):
        cfg = self.english_cfg()
        name = self.add(api_flag=False)[names.OUTPUT_KEYS.JOB]
        self.assertEqual(api.kimlik_degistir(cfg, self.durum, name, "api")["kimlik"], api.API)
        api.kimlik_degistir(cfg, self.durum, name, "subscription")
        self.assertEqual(records.load(self.durum, name)[names.RECORD_KEYS.BILLING], api.ABONELIK)

    def test_english_record_keys(self):
        path = records.path(self.durum, "2026-12-07-100000-alistirma.md")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"job": "2026-12-07-100000-alistirma.md", "project": "alistirma", "billing": "api", "sdk_state": api.BEKLIYOR, "spent_usd": "0.5",
                       "pre_spent_usd": "0.1"}, f)
        rec = records.load(self.durum, "2026-12-07-100000-alistirma.md")
        self.assertTrue(api.aktif(rec))
        total, credit = api.olcum(rec)
        self.assertEqual((round(total, 4), round(credit, 4)), (0.5, 0.4))

    def test_the_ledger_in_its_old_folder(self):
        folder = os.path.join(self.durum, "api_kredisi")
        os.makedirs(folder)
        with open(os.path.join(folder, api.LEDGER), "w", encoding="utf-8") as f:
            f.write(json.dumps({"is": "a.md", "n": 1, "oturum": "", "usd": 0.25, "zaman": "x"}) + "\n")
        self.assertEqual(api.is_harcamasi(self.durum, "a.md"), 0.25)
        self.assertFalse(api.defter_ekle(self.durum, "a.md", 1, "", 0.25, NOW))  # the same run, found there
        self.assertTrue(api.defter_ekle(self.durum, "a.md", 2, "", 0.5, NOW))
        self.assertFalse(os.path.exists(os.path.join(self.durum, "api_credit")))  # appended where it was
        self.assertEqual(api.kalan(self.cfg, self.durum, NOW)["harcanan_usd"], 0.75)

    def test_runner_deny_text_names_the_report_command(self):
        self.assertIn(f"`{names.CMD_FILE} {names.COMMANDS.REPORT} {names.FLAGS.KIND} {names.REPORT_KINDS.QUESTION}`",
                      sdk_kosucu.DENY_TEXT)

    def test_runner_imports_names_under_isolated_python(self):
        out = subprocess.run([sys.executable, "-I", "-c", "import runpy, sys; sys.argv = ['sdk_kosucu.py']; "
                              f"runpy.run_path({os.path.join(HERE, '..', 'bin', 'sdk_kosucu.py')!r}, "
                              "run_name='__main__')"], capture_output=True, text=True, timeout=60, cwd="/")
        self.assertEqual(out.returncode, 2, out.stderr)  # its usage line: the imports (names included) worked
        self.assertIn("usage", out.stderr)


if __name__ == "__main__":
    unittest.main()
