"""Tests for the API credit's CEO runs and one-shot calls (bin/ceo.py "API credit", bin/api_kredisi.py "the CEO and the
one-shot calls", bin/sdk_kosucu.py `ceo` / `tek`; owner decision 2026-12-07: every Claude call on the credit while it
is usable). The real Agent SDK, the real Keychain and Anthropic are never touched: the runner imports the fake
`claude_agent_sdk` (test/fakes.py FakeSdk) and the fake key command, both only under OFIS_TEST; `claude` is FakeClaude."""
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bin"))
sys.path.insert(0, HERE)
import fakes  # noqa: E402
import akis  # noqa: E402
import jobs  # noqa: E402
import records  # noqa: E402
import api_kredisi as api  # noqa: E402
import ceo  # noqa: E402
import launch  # noqa: E402
import claude_cli  # noqa: E402
import denetci  # noqa: E402
import devir  # noqa: E402
import mudur  # noqa: E402
import names  # noqa: E402
import npc_sohbet  # noqa: E402
import sdk_kosucu  # noqa: E402
import transcript  # noqa: E402

ENV_KEYS = ("FAKE_DIR", sdk_kosucu.FAKE_SDK_ENV, sdk_kosucu.FAKE_KEY_ENV, "CLAUDE_CODE_OAUTH_TOKEN",
            "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY", api.PROJECTS_ENV)
MSG = "[Sahip · ofis sayfası]\nMerhaba, durum nedir?"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = os.path.realpath(self.tmp.name)
        self.root = os.path.join(base, "ajan-ofisi")
        self.durum = os.path.join(self.root, "durum")
        self.projects = os.path.join(base, "projects")
        self.work = os.path.join(base, "is")
        self.vault = os.path.join(base, "vault", "OFIS")
        for d in (self.root, self.work, self.vault):
            os.makedirs(d)
        self.env = {k: os.environ.get(k) for k in ENV_KEYS}
        self.fake = fakes.FakeClaude(os.path.join(base, "fake"))
        self.sdk = fakes.FakeSdk(os.path.join(base, "sdk"))
        os.environ[sdk_kosucu.FAKE_SDK_ENV] = self.sdk.package_dir
        os.environ[sdk_kosucu.FAKE_KEY_ENV] = self.sdk.key_command
        os.environ["CLAUDE_CODE_OAUTH_TOKEN"] = "oauth-from-the-shell"
        os.environ["ANTHROPIC_API_KEY"] = "inherited-key-from-the-shell"
        os.environ[api.PROJECTS_ENV] = self.projects
        self.sdk.flag("transkript", self.projects)
        # the server's config, read through names.canon_config (the old keys here, the write form inside)
        self.cfg = names.canon_config({"ceo_session": "ofis-ceo", "vault_ofis": self.vault, "projects": {},
                                       "api_kredisi": {"acik": True, "varsayilan": "api", "toplam_usd": 10,
                                                       "bitis": "2099-12-31T00:00:00+03:00",
                                                       "python": sys.executable}})
        cli = claude_cli.ClaudeCLI(claude_bin=self.fake.path, cache_seconds=0)
        self.ctl = ceo.CeoController(cli, self.root, "ofis-ceo", self.durum, self.projects,
                                     sleep=lambda s: None, find_attempts=3, grace=0.01)
        self.ctl.ayarlar = lambda: self.cfg
        self.events = []
        self.ctl.olay = self.events.append

    def tearDown(self):
        for proc in list(api._CHILDREN):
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

    def wait_idle(self, timeout=30):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.ctl.status()["state"] != "busy":
                return self.ctl.status()
            time.sleep(0.1)
        self.fail("the CEO's SDK run did not finish")

    def record(self):
        with open(os.path.join(self.durum, "ceo.json")) as f:
            return json.load(f)

    def bg_calls(self):
        return [c for c in self.fake.calls() if "--bg" in c["args"]]

    def files_holding(self, needle):
        out = []
        for top in (self.durum, self.vault):
            for folder, _, names in os.walk(top):
                for name in names:
                    path = os.path.join(folder, name)
                    try:
                        with open(path, encoding="utf-8", errors="replace") as f:
                            if needle in f.read():
                                out.append(path)
                    except OSError:
                        pass
        return out


class CeoSdkTest(Base):
    def test_a_message_starts_an_sdk_session_with_the_key_only_behind_the_helper(self):
        self.assertEqual(self.ctl.kredi_nedeni(), "")
        self.assertEqual(self.ctl.deliver(MSG), "delivered")
        st = self.wait_idle()
        rec = self.record()
        self.assertEqual(st["state"], "dormant")
        self.assertEqual(rec["sdk_durum"], ceo.SDK_BITTI)
        self.assertEqual(self.bg_calls(), [])  # never `claude --bg`
        [call] = self.sdk.calls()
        self.assertEqual((call["session_id"], call["resume"]), (rec["session_id"], None))
        self.assertEqual(call["cwd"], self.root)
        self.assertEqual(call["extra_args"], {"name": "ofis-ceo", "strict-mcp-config": None, "disable-slash-commands": None})
        self.assertEqual(call["disallowed_tools"], launch.CEO_DENY)
        self.assertEqual(call["system_prompt"]["type"], "preset")
        self.assertIn("Ofis CEO", call["system_prompt"]["append"])
        self.assertIsNone(call["setting_sources"])  # the folder's own CLAUDE.md and settings, as for `claude --bg`
        self.assertEqual(json.loads(call["settings"])["apiKeyHelper"], self.sdk.key_command)
        self.assertEqual(call["env_keys"], ["OFIS_OTURUMU"])
        self.assertTrue(call["helper_key_from_command"])
        self.assertFalse(call["key_given"])
        for gone in ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "OFIS_TEST"):
            self.assertNotIn(gone, call["merged"])
        self.assertEqual(call["max_budget_usd"], 2.0)  # the per-message cap (default $2)
        [entry] = api.defter(self.durum)
        self.assertEqual((entry["is"], entry["usd"], entry["oturum"]), ("ceo", 0.05, rec["session_id"]))
        self.assertIn(rec["session_id"], rec["session_ids"])
        self.assertTrue(any("API kredisiyle" in e for e in self.events))
        self.assertEqual(api.rezervler(self.durum), 0.0)  # the reservation is released once booked
        self.assertEqual(self.files_holding(fakes.FAKE_KEY), [])

    def test_the_next_message_resumes_the_session_and_books_only_the_delta(self):
        self.ctl.deliver(MSG)
        self.wait_idle()
        sid = self.record()["session_id"]
        self.sdk.flag("tur_usd", "0.03")
        self.sdk.flag("usd", "0.03")  # total_cost_usd 0.08: cumulative, the CLI restored the session's $0.05
        self.assertEqual(self.ctl.deliver("[Sahip · ofis sayfası]\nBir şey daha"), "delivered")
        self.wait_idle()
        calls = self.sdk.calls()
        self.assertEqual((calls[1]["resume"], calls[1]["session_id"]), (sid, None))
        for key in ("extra_args", "disallowed_tools"):  # a resume is as light as the start
            self.assertEqual(calls[1][key], calls[0][key])
        self.assertEqual([round(e["usd"], 4) for e in api.defter(self.durum)], [0.05, 0.03])
        self.assertEqual(self.record()["session_id"], sid)

    def test_a_message_waits_while_a_run_goes(self):
        self.sdk.flag("yavas")
        self.assertEqual(self.ctl.deliver(MSG), "delivered")
        self.assertEqual(self.ctl.status()["state"], "busy")
        self.assertEqual(self.ctl.deliver("[Sahip · ofis sayfası]\nİkinci"), "queued")
        self.assertFalse(self.ctl.drain_once())
        end = time.monotonic() + 20
        while not self.sdk.calls() and time.monotonic() < end:
            time.sleep(0.1)
        self.assertFalse(self.ctl.drain_once())
        self.assertEqual(len(self.sdk.calls()), 1)
        # the running run holds its cap of the credit
        self.assertGreaterEqual(api.kalan(self.cfg, self.durum)["canli_usd"], 2.0)

    def test_an_idle_background_session_is_stopped_then_resumed_on_the_credit(self):
        sid = "abcdef12-3456-7890-abcd-ef1234567890"
        fakes.write_transcript(self.projects, self.root, sid, [{"type": "system", "subtype": "turn_duration"}])
        self.ctl._write_record({"session_id": sid, "name": "ofis-ceo", "cwd": self.root})
        self.fake.set_agents([fakes.agent("ofis-ceo", self.root, sid)])
        self.assertEqual(self.ctl.deliver(MSG), "delivered")
        self.wait_idle()
        self.assertTrue(any(c["args"][:1] == ["stop"] for c in self.fake.calls()))
        self.assertEqual(self.bg_calls(), [])
        self.assertEqual(self.sdk.calls()[0]["resume"], sid)

    def test_credit_off_expired_or_short_keeps_the_subscription_path(self):
        for change in ({"acik": False}, {"bitis": "2020-01-01T00:00:00+03:00"}, {"toplam_usd": 1.5}):
            with self.subTest(change=change):
                A = names.CONFIG.API_CREDIT
                self.cfg[A] = dict(self.cfg[A], **{A.ENABLED: True, A.TOTAL_USD: 10,
                                                   A.EXPIRES: "2099-12-31T00:00:00+03:00"})
                self.cfg[A].update(names.canon_config({"api_kredisi": change})[A])
                self.assertNotEqual(self.ctl.kredi_nedeni(), "")
        self.assertEqual(self.ctl.deliver(MSG), "delivered")
        self.assertEqual(len(self.bg_calls()), 1)
        self.assertEqual(self.sdk.calls(), [])

    def test_a_credit_error_records_it_and_the_next_message_goes_on_the_subscription(self):
        self.sdk.flag("kredi")
        self.ctl.deliver(MSG)
        self.wait_idle()
        self.assertIn("tamamlanamadı", self.ctl.last_error or "")
        self.assertNotEqual(self.ctl.kredi_nedeni(), "")
        self.ctl.deliver("[Sahip · ofis sayfası]\nTekrar")
        self.assertEqual(len(self.bg_calls()), 1)

    def test_a_rotation_starts_a_fresh_sdk_session_with_the_handoff(self):
        self.ctl.deliver(MSG)
        self.wait_idle()
        old = self.record()["session_id"]
        self.ctl.devir_notu = lambda neden, kuyruk, kimlik: (f"[Ofis · devir notu · {kimlik}]\nAçık iş yok.\n"
                                                              f"[Ofis · devir notu sonu · {kimlik}]")
        open(os.path.join(self.durum, ceo.YENILE_DOSYASI), "w").close()
        self.assertEqual(self.ctl.deliver("[Sahip · ofis sayfası]\nYeni gün"), "delivered")
        self.wait_idle()
        rec = self.record()
        self.assertNotEqual(rec["session_id"], old)
        self.assertEqual(rec["yenilemeler"][-1]["eski"], old)
        self.assertEqual(rec["yenilemeler"][-1]["yeni"], rec["session_id"])
        calls = self.sdk.calls()
        self.assertEqual((calls[1]["session_id"], calls[1]["resume"]), (rec["session_id"], None))
        req = api.ceo_istek(self.durum, rec["sdk_calisma"])
        self.assertTrue(req["mesaj"].startswith("[Ofis · devir notu · "))
        self.assertIn("Yeni gün", req["mesaj"])
        self.assertFalse(os.path.exists(os.path.join(self.durum, ceo.YENILE_DOSYASI)))
        self.assertEqual(self.bg_calls(), [])

    def test_a_dead_runner_is_settled_and_booked_from_the_meter(self):
        self.sdk.flag("yavas")
        self.ctl.deliver(MSG)
        rec = self.record()
        os.killpg(int(rec["sdk_pid"]), signal.SIGKILL)
        for proc in list(api._CHILDREN):
            proc.wait()
        past = time.time() - 120
        os.utime(api.ceo_dosya(self.durum, rec["sdk_calisma"], "istek.json"), (past, past))
        st = self.wait_idle()
        self.assertNotEqual(st["state"], "busy")
        self.assertEqual(api.ceo_sonuc(self.durum, rec["sdk_calisma"])["tur"], "kesildi")
        self.assertEqual([e["is"] for e in api.defter(self.durum)], ["ceo"])
        self.assertIn("tamamlanamadı", self.ctl.last_error or "")

    def test_agents_failing_does_not_block_the_credit_path(self):
        self.ctl.cli.claude_bin = os.path.join(self.root, "yok")  # `claude agents` cannot run
        self.assertEqual(self.ctl.deliver(MSG), "delivered")
        self.wait_idle()
        self.assertEqual(len(self.sdk.calls()), 1)


class ChatTest(unittest.TestCase):
    def test_an_sdk_prompt_is_the_owner_line_and_tool_results_are_not(self):
        rec = {"type": "user", "entrypoint": "sdk-py", "promptSource": "sdk", "turnOrigin": "sdk",
               "timestamp": "2026-12-07T10:00:00.000Z",
               "message": {"role": "user", "content": "[Sahip · ofis sayfası]\nMerhaba\n(Deniz'e Türkçe ve sade yaz.)"}}
        [line] = transcript.chat_lines(rec)
        self.assertEqual(line["role"], transcript.ROLE)
        self.assertIn("Merhaba", line["text"])
        self.assertEqual(transcript.prompt_kind(rec), "human")
        meta = dict(rec, isMeta=True)
        self.assertNotEqual(transcript.prompt_kind(meta), "human")
        cli_typed = dict(rec, entrypoint="cli")
        self.assertNotEqual(transcript.prompt_kind(cli_typed), "human")


class OneShotTest(Base):
    def hakem(self, budget=1.0):
        return denetci.hakem_argv(self.fake.path, {"model": "opus", "butce_usd": budget}, "Bulguları değerlendir.")

    def test_the_argv_is_translated_only_while_the_credit_covers_the_call(self):
        out = api.tek_argv(self.cfg, self.durum, self.hakem(), "hakem")
        self.assertTrue(api.kosucu_argv_mi(out))
        self.assertGreaterEqual(api.rezervler(self.durum), 1.0)
        self.assertEqual(api.tek_argv(self.cfg, self.durum, self.hakem(20), "hakem"), self.hakem(20))
        self.assertEqual(api.tek_argv(self.cfg, self.durum, [self.fake.path, "-p", "--weird", "x"], "hakem"),
                         [self.fake.path, "-p", "--weird", "x"])
        self.cfg[names.CONFIG.API_CREDIT][names.CONFIG.API_CREDIT.ENABLED] = False
        self.assertEqual(api.tek_argv(self.cfg, self.durum, self.hakem(), "hakem"), self.hakem())

    def test_the_runner_prints_the_claude_p_line_and_books_the_call(self):
        argv = api.tek_argv(self.cfg, self.durum, self.hakem(), "hakem")
        cap = denetci.run_capture(argv, self.work, 60)
        text, cost, failed = denetci.parse_claude_json(cap.stdout)
        self.assertEqual((cap.exit_code, text, failed), (0, "tamam", False), cap.stderr)
        self.assertAlmostEqual(cost, 0.05)
        [call] = self.sdk.calls()
        self.assertEqual((call["model"], call["permission_mode"], call["max_budget_usd"]), ("opus", "plan", 1.0))
        self.assertEqual(call["extra_args"]["tools"], "Read,Grep,Glob")
        self.assertIn("strict-mcp-config", call["extra_args"])
        self.assertIn("safe-mode", call["extra_args"])
        self.assertEqual(call["extra_args"]["permission-prompts"], "none")
        self.assertEqual(call["system_prompt"], {"type": "preset", "preset": "claude_code"})
        self.assertEqual(call["cwd"], self.work)
        self.assertTrue(call["helper_key_from_command"])
        self.assertNotIn("ANTHROPIC_API_KEY", call["merged"])
        self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", call["merged"])
        [entry] = api.defter(self.durum)
        self.assertEqual((entry["is"], entry["usd"]), ("tek:hakem", 0.05))
        self.assertEqual(api.rezervler(self.durum), 0.0)
        self.assertEqual(os.listdir(os.path.join(self.durum, names.STATE_DIRS.API_CREDIT, "tek")), [])  # the request is used once
        self.assertEqual(self.fake.calls(), [])  # no `claude -p`
        self.assertEqual(self.files_holding(fakes.FAKE_KEY), [])

    def test_a_credit_error_comes_back_as_an_error_line(self):
        self.sdk.flag("kredi")
        cap = denetci.run_capture(api.tek_argv(self.cfg, self.durum, self.hakem(), "hakem"), self.work, 60)
        _, _, failed = denetci.parse_claude_json(cap.stdout)
        self.assertTrue(failed)
        self.assertNotEqual(cap.exit_code, 0)

    def test_the_manager_goes_on_the_credit(self):
        seen = []

        def capture(argv, cwd, timeout, **kw):
            seen.append(list(argv))
            return denetci.run_capture(argv, cwd, timeout, **kw)
        self.cfg[names.CONFIG.MANAGER_ANSWERS] = {names.CONFIG.MANAGER_ANSWERS.ENABLED: True}
        worker = mudur.MudurWorker(self.cfg, self.durum, self.ctl, capture=capture, claude_bin=self.fake.path)
        out = worker._call({"is": "2026-12-07-100000-x.md", "mudur": "yazilim", "proje": "alistirma",
                            "metin": "Hangi kütüphane?"}, self.work)
        self.assertTrue(api.kosucu_argv_mi(seen[0]), seen)
        self.assertAlmostEqual(out["usd"], 0.05)
        self.assertEqual(api.defter(self.durum)[0]["is"], "tek:mudur")

    def test_the_review_panel_calls_go_on_the_credit(self):
        seen = []

        def capture(argv, cwd, timeout, **kw):
            seen.append(list(argv))
            return denetci.Capture(0, 0.1, json.dumps({"result": "KANITLADI: x", "total_cost_usd": 0.01}), "",
                                   False)
        heyet = akis.DenetciHeyeti(self.cfg, self.durum, capture=capture, claude_bin=self.fake.path)
        heyet._kanit_pass(self.work, None, "", "", "pytest -q", True, False)
        self.assertTrue(api.kosucu_argv_mi(seen[0]), seen)
        req = api.tek_istek_oku(self.durum, seen[0][-1])
        self.assertEqual((req["kaynak"], req["model"]), ("kanit", denetci.hakem_settings(self.cfg)["model"]))
        api.rezerv_sil(self.durum, req["rezerv"])

    def test_the_npc_chat_goes_on_the_credit(self):
        cli = claude_cli.ClaudeCLI(claude_bin=self.fake.path, cache_seconds=0)
        sohbet = npc_sohbet.Sohbet(self.durum, cli, lambda: self.cfg, lambda: {})
        text, cost, _ = sohbet.cagir("haiku", "Kısa cevap ver.", "Nasılsın?")
        self.assertEqual(text, "tamam")
        self.assertAlmostEqual(cost, 0.05)
        [call] = self.sdk.calls()
        self.assertEqual(call["system_prompt"], "Kısa cevap ver.")
        self.assertEqual(call["extra_args"]["tools"], "")
        self.assertIn("no-session-persistence", call["extra_args"])
        self.assertEqual(self.fake.calls(), [])
        self.assertEqual(api.defter(self.durum)[0]["is"], "tek:npc")


class Review2Test(Base):
    """The second review's findings (2026-12-10) for the CEO's runs and the one-shot calls: a runner killed by its
    caller is booked by the post office's sweep, a one-shot run notes its pid first and has its session id in advance,
    the NPC call's timeout kills the whole group, a CEO record write failure stops the runner, an existing result is
    booked on recovery, the credit check and the reservation happen under the job lock, and switching the credit off
    stops these runners."""

    def hakem(self, budget=1.0):
        return denetci.hakem_argv(self.fake.path, {"model": "opus", "butce_usd": budget}, "Bulguları değerlendir.")

    def until(self, check, timeout=20):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if check():
                return
            time.sleep(0.1)
        self.fail("timed out")

    def rezerv(self, rid):
        with open(os.path.join(self.durum, names.STATE_DIRS.API_CREDIT, "canli", f"{rid}.json")) as f:
            return json.load(f)

    def test_a_killed_one_shot_runner_is_booked_by_the_post_office_sweep(self):
        self.sdk.flag("yavas")
        argv = api.tek_argv(self.cfg, self.durum, self.hakem(), "hakem")
        rid = argv[-1]
        proc = subprocess.Popen(argv, cwd=self.work, env=api.kosucu_ortami(), start_new_session=True,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: proc.poll() is None and os.killpg(proc.pid, signal.SIGKILL))
        self.until(lambda: self.sdk.calls())
        data = self.rezerv(rid)
        self.assertEqual((data["pid"], data["cwd"], data["is"]), (proc.pid, self.work, "tek:hakem"))
        [call] = self.sdk.calls()
        self.assertEqual(call["session_id"], data["oturum"])  # the session id was known in advance
        # the call had spent $0.30 when its caller's timeout killed it (no ResultMessage, no booking by the runner)
        folder = transcript.project_folder(self.projects, self.work)
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, data["oturum"] + ".jsonl"), "a") as f:
            f.write(json.dumps({"type": "assistant", "timestamp": "2026-12-07T07:00:00.000Z",
                                "message": {"id": "msg_1", "model": "claude-sonnet-5-5", "role": "assistant",
                                            "content": [], "usage": {"input_tokens": 150000, "output_tokens": 0}}})
                    + "\n")
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()
        self.assertGreaterEqual(api.rezervler(self.durum), 1.0)  # still held until it is booked
        self.assertEqual(api.rezerv_kurtar(self.durum, projects_dir=self.projects), 1)
        self.assertEqual([(e["is"], round(e["usd"], 4)) for e in api.defter(self.durum)], [("tek:hakem", 0.3)])
        self.assertEqual(api.rezervler(self.durum), 0.0)
        self.assertEqual(api.rezerv_kurtar(self.durum, projects_dir=self.projects), 0)  # idempotent
        self.assertEqual(len(api.defter(self.durum)), 1)

    def test_a_one_shot_reservation_whose_runner_never_started_is_dropped_unbooked(self):
        api.tek_argv(self.cfg, self.durum, self.hakem(), "hakem")
        self.assertEqual(api.rezerv_kurtar(self.durum), 0)  # within REZERV_TTL_S it may still start
        self.assertEqual(api.rezerv_kurtar(self.durum, now=time.time() + api.REZERV_TTL_S + 1), 1)
        self.assertEqual(api.defter(self.durum), [])
        self.assertEqual(api.rezervler(self.durum), 0.0)
        self.assertEqual(os.listdir(os.path.join(self.durum, names.STATE_DIRS.API_CREDIT, "tek")), [])

    def test_the_credit_check_and_the_reservation_happen_under_the_job_lock(self):
        seen = []
        real_tek, real_ceo = api.kullanilamaz_nedeni, api.ceo_yetmez_nedeni

        def spy_tek(*a, **kw):
            seen.append(("tek", jobs.lock_held()))
            return real_tek(*a, **kw)

        def spy_ceo(*a, **kw):
            seen.append(("ceo", jobs.lock_held()))
            return real_ceo(*a, **kw)
        with mock.patch.object(api, "kullanilamaz_nedeni", spy_tek):
            self.assertTrue(api.kosucu_argv_mi(api.tek_argv(self.cfg, self.durum, self.hakem(), "hakem")))
        with mock.patch.object(api, "ceo_yetmez_nedeni", spy_ceo):
            api.ceo_baslat(self.cfg, self.durum, 7, self.root, "ofis-ceo", MSG, "sistem",
                           oturum_kimligi=str(uuid.uuid4()), projects_dir=self.projects)
        self.assertEqual(seen, [("tek", True), ("ceo", True)])

    def test_the_npc_timeout_kills_the_runner_and_its_claude_child(self):
        self.sdk.flag("yavas")
        cli = claude_cli.ClaudeCLI(claude_bin=self.fake.path, cache_seconds=0)
        sohbet = npc_sohbet.Sohbet(self.durum, cli, lambda: self.cfg, lambda: {})
        with mock.patch.object(npc_sohbet, "ZAMAN_ASIMI", 5):
            with self.assertRaises(npc_sohbet.CagriHatasi):
                sohbet.cagir("haiku", "Kısa cevap ver.", "Nasılsın?")
        with open(os.path.join(self.sdk.dir, "cocuk.pid")) as f:
            child = int(f.read())

        def gone():
            stat = subprocess.run(["ps", "-o", "stat=", "-p", str(child)], capture_output=True, text=True).stdout
            return stat.strip() in ("", "Z")
        self.until(gone, timeout=5)
        self.assertEqual(api.rezerv_kurtar(self.durum, projects_dir=self.projects), 1)  # then the sweep books it
        self.assertEqual([e["is"] for e in api.defter(self.durum)], ["tek:npc"])

    def test_a_ceo_record_write_failure_stops_the_runner(self):
        self.sdk.flag("yavas")
        real = self.ctl._write_record

        def failing(record):
            if record.get("sdk_durum") == ceo.SDK_CALISIYOR:
                raise OSError("disk full")
            return real(record)
        with mock.patch.object(self.ctl, "_write_record", failing):
            with self.assertRaises(api.Hata) as ctx:
                self.ctl._sdk_run(MSG, oturum_kimligi=str(uuid.uuid4()))
        self.assertIn("kaydedilemedi", str(ctx.exception))
        self.assertEqual(api._CHILDREN, [])  # killed and reaped
        self.assertFalse(os.path.exists(os.path.join(self.durum, "ceo.json")))  # nothing claims a running run

    def test_an_unstoppable_ceo_runner_is_a_timeout_never_a_second_executor(self):
        self.sdk.flag("yavas")
        real = self.ctl._write_record

        def failing(record):
            if record.get("sdk_durum") == ceo.SDK_CALISIYOR:
                raise OSError("disk full")
            return real(record)

        def unsure(proc, wait=5):
            raise api.Belirsiz("API kredisi koşucusu durdurulamadı; iş çalışıyor olabilir")
        with mock.patch.object(self.ctl, "_write_record", failing), mock.patch.object(api, "geri_al", unsure):
            with self.assertRaises(claude_cli.ClaudeTimeout):
                self.ctl._launch(MSG)
        self.assertEqual(self.bg_calls(), [])

    def test_recovery_books_a_result_the_runner_wrote_but_did_not_book(self):
        sid = str(uuid.uuid4())
        records._write(api.ceo_dosya(self.durum, 5, "istek.json"),
                       {"n": 5, "tur": "ceo", "cwd": self.root, "oturum_kimligi": sid, "devam_kimligi": "",
                        "olcum_once": 0.0, "usd_once": 0.0, "azami_usd": 2.0, "rezerv": "ceo-5"})
        api.rezerv_yaz(self.durum, "ceo-5", 2.0)
        records._write(api.ceo_dosya(self.durum, 5, "sonuc.json"),
                       {"n": 5, "tur": "tur_bitti", "oturum": sid, "usd": 0.04, "hata_mi": False})
        self.assertEqual(api.ceo_kurtar(self.durum, 5, None, projects_dir=self.projects)["tur"], "tur_bitti")
        self.assertEqual([(e["is"], e["usd"]) for e in api.defter(self.durum)], [("ceo", 0.04)])
        self.assertEqual(api.rezervler(self.durum), 0.0)
        api.ceo_kurtar(self.durum, 5, None, projects_dir=self.projects)
        self.assertEqual(len(api.defter(self.durum)), 1)

    def test_stopping_the_reserved_runners_ends_and_books_a_ceo_run(self):
        self.sdk.flag("yavas")
        self.ctl.deliver(MSG)
        rec = self.record()
        self.until(lambda: self.sdk.calls())
        self.assertEqual(api.rezerv_durdur(self.durum), [int(rec["sdk_pid"])])
        for proc in list(api._CHILDREN):
            proc.wait()
        self.assertFalse(api.ceo_runner_alive(rec["sdk_pid"], rec["sdk_calisma"]))
        self.assertEqual(api.ceo_sonuc(self.durum, rec["sdk_calisma"])["tur"], "durduruldu")
        self.assertEqual([e["is"] for e in api.defter(self.durum)], ["ceo"])
        self.assertEqual(api.rezervler(self.durum), 0.0)


if __name__ == "__main__":
    unittest.main()
