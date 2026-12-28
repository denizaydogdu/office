"""Tests for bin/codex_runner.py: Codex as the external coder (owner decision 2026-12-23). A fake codex answers the
office; the canary runs the real `codex sandbox` (no model, no login) under a run's own profile when Codex is installed."""
import json
import os
import shutil
import subprocess
import sys
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bin"))
sys.path.insert(0, HERE)
import test_dis_kodlayici as td  # noqa: E402 — its office (Base)
import akis  # noqa: E402
import ariza  # noqa: E402
import codex_runner as cx  # noqa: E402
import dis_kodlayici as dis  # noqa: E402
import jobs  # noqa: E402
import names  # noqa: E402
import records  # noqa: E402

R = names.RECORD_KEYS
THREAD = "01a2a37a-326f-7b13-9a6d-8be8396a8edd"
REAL_CODEX = shutil.which("codex")
NOW = td.NOW

# Switches (files in $FAKE_DK_DIR): nologin, hole (the sandbox probe reaches the login), nosandbox, limit (the plan's
# live (Codex's session file tells 610000 tokens during the turn); limit; before any work, or with worked after it), down (another error, before or after work), plant (writes a nested CLAUDE.md), slow; rapor.txt = the last message. Every turn adds 1000
# input (400 cached) and 100 output tokens to the thread's sum, as Codex 0.167 counts them.
FAKE_CODEX = r"""#!{python} -I
import json, os, sys, time
d = os.environ["FAKE_DK_DIR"]
args = sys.argv[1:]
def on(flag):
    return os.path.exists(os.path.join(d, flag))
def event(kind, **kw):
    print(json.dumps(dict(type=kind, **kw)), flush=True)
if args == ["login", "status"]:
    print("Not logged in" if on("nologin") else "Logged in using ChatGPT", file=sys.stderr)
    sys.exit(1 if on("nologin") else 0)
if args == ["features", "list"]:
    print("apps    stable  true\nhooks   stable  true\nshell_tool stable true"); sys.exit(0)
with open(os.path.join(d, "codex.jsonl"), "a") as f:
    f.write(json.dumps({"args": args, "env": dict(os.environ)}) + "\n")
if args[0] == "sandbox":
    if on("nosandbox"):
        print("Error: unknown field", file=sys.stderr); sys.exit(1)
    print(("OPEN login\n" if on("hole") else "") + "WRITES\nEND"); sys.exit(0)
event("thread.started", thread_id="THREAD")
event("turn.started")
if on("limit") or on("down"):
    why = "You've hit your usage limit. Try again at 9:15 PM." if on("limit") else "503 Service Unavailable"
    if on("worked"):
        event("item.started", item={"id": "item_0", "type": "file_change", "status": "in_progress"})
    event("error", message=why)
    event("turn.failed", error={"message": why}); sys.exit(1)
event("item.started", item={"id": "item_1", "type": "command_execution", "command": "ls", "status": "in_progress"})
if on("live"):  # Codex's own session file, a sum after each model call; the last line is still being written
    folder = os.path.join(os.environ["CODEX_HOME"], "sessions", "2026", "12", "24"); os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "rollout-2026-12-24T10-00-00-THREAD.jsonl"), "a") as f:
        f.write('{"type": "response_item", "payload": {"output": "\\"token_count\\""}}\n')
        for k in (1, 2):
            f.write(json.dumps({"type": "event_msg", "payload": {"type": "token_count", "info": {"total_token_usage": {
                "input_tokens": 300000 * k, "cached_input_tokens": 100000 * k, "output_tokens": 5000 * k,
                "reasoning_output_tokens": 1000 * k}}}}) + "\n")
        f.write('{"type": "event_msg", "payload": {"type": "token_co')
if on("slow"):
    time.sleep(30)
if on("plant"):
    os.makedirs("alt", exist_ok=True); open("alt/CLAUDE.md", "w").write("x")
event("item.completed", item={"id": "item_1", "type": "command_execution", "command": "ls", "exit_code": 0})
path = os.path.join(d, "rapor.txt")
text = open(path, encoding="utf-8").read() if os.path.exists(path) else "REPORT: done\nyeni.py yazıldı."
event("item.completed", item={"id": "item_2", "type": "agent_message", "text": text})
turns = 1 + (int(open(os.path.join(d, "turns")).read()) if on("turns") else 0)
open(os.path.join(d, "turns"), "w").write(str(turns))
event("turn.completed", usage={"input_tokens": 1000 * turns, "cached_input_tokens": 400 * turns,
                               "output_tokens": 100 * turns, "reasoning_output_tokens": 0})
""".replace("THREAD", THREAD)


class Base(td.Base):
    def setUp(self):
        super().setUp()
        self.codex = td._script(os.path.join(self.fdir, "codex"), FAKE_CODEX.replace("{python}", sys.executable))
        self.cfg["codex_bin"] = self.codex
        self.cfg["external_coder"]["model"] = cx.DEFAULT_MODEL

    def codex_calls(self, kind):
        path = os.path.join(self.fdir, "codex.jsonl")
        if not os.path.exists(path):
            return []
        with open(path) as f:
            return [c for c in map(json.loads, f) if c["args"][0] == kind]

    def tearDown(self):
        td.NOW = NOW
        super().tearDown()

    def start(self, tier="genel"):
        name = self.add(tier=tier)["job"]
        self.cli("baslat", name)
        return name, self.wait(name)

    def result(self, name, n=1):
        return dis.sonuc(self.durum, name, n)


class RunTest(Base):
    def test_a_run_reports_like_any_worker(self):
        name, rec = self.start()
        self.assertEqual((rec[R.EXTERNAL_STATE], rec[R.EXTERNAL_CODER]), (dis.BEKLIYOR, "codex/default"))
        self.assertEqual(rec[R.EXTERNAL_SESSION], THREAD)
        self.assertEqual(rec[R.EXTERNAL_TOKENS], "1100")
        self.assertEqual(len(self.inbox()), 1)
        note = jobs.find(self.vault, name)
        self.assertEqual(note.meta[names.FM_KEYS.RUNNER], "codex")
        run, = self.codex_calls("exec")
        args = run["args"]
        for flag in ("--json", "--ignore-user-config", "--ignore-rules"):
            self.assertIn(flag, args)
        for never in ("-s", "--sandbox", "--dangerously-bypass-approvals-and-sandbox", "-m"):
            self.assertNotIn(never, args)
        off = [b for a, b in zip(args, args[1:]) if a == "--disable"]
        self.assertEqual(off, ["apps", "hooks"])  # only what this Codex knows
        self.assertIn("Bir modül yaz.", args[-1])
        self.assertEqual(self.calls(serve=True), [])  # OpenCode never starts

    def test_the_probe_uses_the_runs_own_options_and_an_empty_home(self):
        self.start()
        probe, run = self.codex_calls("sandbox")[0], self.codex_calls("exec")[0]
        options = [b for a, b in zip(run["args"], run["args"][1:]) if a == "-c"]
        before = probe["args"][:probe["args"].index("--")]
        self.assertEqual([b for a, b in zip(before, before[1:]) if a == "-c"], options)
        self.assertFalse(os.path.exists(probe["env"]["CODEX_HOME"]))  # removed after it
        self.assertNotIn("CODEX_HOME", run["env"])

    def test_no_secret_variable_reaches_codex(self):
        os.environ["OPENAI_API_KEY"] = "sk-not-a-real-one"
        self.addCleanup(os.environ.pop, "OPENAI_API_KEY", None)
        self.start()
        for call in self.codex_calls("exec") + self.codex_calls("sandbox"):
            self.assertNotIn("OPENAI_API_KEY", call["env"])

    def test_a_message_goes_on_in_the_same_thread_and_its_tokens_count_once(self):
        name, _ = self.start()
        dis.baslat_calisma(self.cfg, self.durum, name, "Devam et.")
        rec = self.wait(name)
        args = self.codex_calls("exec")[1]["args"]
        self.assertEqual(args[-3:-1], ["resume", THREAD])
        self.assertEqual(self.result(name, 2)["token"]["toplam"], 1100)
        self.assertEqual(rec[R.EXTERNAL_TOKENS], "2200")  # Codex says 2200 for the thread, not 1100 + 2200

    def test_a_named_model_is_passed_on(self):
        self.cfg["external_coder"]["model"] = "codex/gpt-6.3-astra"
        self.start()
        args = self.codex_calls("exec")[0]["args"]
        self.assertEqual(args[args.index("-m") + 1], "gpt-6.3-astra")

    def test_a_hole_in_the_sandbox_stops_the_run_before_the_model(self):
        for flag, word in (("hole", "Codex girişi"), ("nosandbox", "unknown field")):
            with self.subTest(flag):
                self.flag(flag)
                name, rec = self.start()
                self.assertEqual(rec[R.EXTERNAL_STATE], dis.GERI_DONUS)
                self.assertIn(word, rec[R.EXTERNAL_FALLBACK])
                self.assertEqual(self.codex_calls("exec"), [])
                self.cli("iptal", name)
                os.unlink(os.path.join(self.fdir, flag))
                td.NOW = td.NOW.replace(minute=td.NOW.minute + 1)

    def test_without_a_login_nothing_starts_and_the_owner_is_asked(self):
        self.flag("nologin")
        name = self.add()["job"]
        self.assertIn("codex login", json.dumps(self.cli("baslat", name)))
        self.assertEqual((records.load(self.durum, name) or {})[R.EXTERNAL_STATE], dis.GERI_DONUS)
        self.assertEqual(self.codex_calls("sandbox"), [])

    def test_the_plans_limit_waits_for_the_owner(self):
        self.flag("limit")
        name, rec = self.start()
        self.assertEqual(rec[R.EXTERNAL_STATE], dis.GERI_DONUS)
        self.assertIn("usage limit", rec[R.EXTERNAL_FALLBACK])
        self.assertEqual(self.result(name)["ariza"], ariza.QUOTA)
        self.assertFalse(dis.arac_kullandi(self.durum, name))

    def test_a_guarded_file_it_leaves_stops_the_job(self):
        self.flag("plant")
        name, _ = self.start()
        result = self.result(name)
        self.assertEqual((result["tur"], result["korunan"]), (names.REPORT_KINDS.STUCK, ["alt/CLAUDE.md"]))
        self.assertIn("alt/CLAUDE.md", result["metin"])

    def test_a_dead_run_still_tells_what_it_left(self):
        self.flag("plant")
        self.flag("slow")
        name = self.add()["job"]
        self.cli("baslat", name)
        deadline = time.time() + 20
        while time.time() < deadline and not (self.codex_calls("exec") and "cocuk_pid" in (
                dis._read_json(dis._path(self.durum, name, 1, "calisma.json")) or {})):
            time.sleep(0.1)
        rec = records.load(self.durum, name)
        os.killpg(int(rec[R.EXTERNAL_PID]), 9)
        for proc in dis._CHILDREN:
            proc.wait()
        os.makedirs(os.path.join(self.alistirma, "alt"), exist_ok=True)
        with open(os.path.join(self.alistirma, "alt", "CLAUDE.md"), "w") as f:
            f.write("x")
        self.assertTrue(dis.kurtar(self.durum, name, grace_s=0))
        result = self.result(name)
        self.assertEqual(result["korunan"], ["alt/CLAUDE.md"])
        self.assertIn("alt/CLAUDE.md", result["metin"])
        self.assertTrue(dis.arac_kullandi(self.durum, name))

    def test_a_fault_of_the_wrapper_ends_the_run_it_started(self):
        self.flag("slow")
        name = self.add()["job"]
        with mock.patch.object(dis, "_child_env", side_effect=OSError("no wrapper here")):
            self.cli("baslat", name, ok=False)  # the request is written, nothing runs
        started, real = [], subprocess.Popen

        def popen(*args, **kw):
            started.append(real(*args, **kw))
            return started[-1]
        with mock.patch.object(dis, "_identity", side_effect=OSError("disk")), \
                mock.patch.object(dis.subprocess, "Popen", popen), mock.patch.object(dis.signal, "signal"):
            result = dis.calistir(self.durum, name, 1)
        self.assertIsNotNone(started[-1].returncode)  # killed and waited for, not left behind
        self.assertEqual(result["hata"], "OSError")

    def test_an_isolated_project_must_name_codexs_host(self):
        project = self.cfg["projects"]["alistirma"]
        project["isolation"] = {"model_host": "opencode.ai"}
        name = self.add()["job"]
        self.assertIn("chatgpt.com", self.cli("baslat", name, ok=False))
        self.assertEqual(self.codex_calls("exec"), [])
        project["isolation"] = {"model_host": cx.HOST}
        td.NOW = td.NOW.replace(minute=td.NOW.minute + 1)
        self.assertEqual(self.start()[1][R.EXTERNAL_STATE], dis.BEKLIYOR)

    def live(self):
        home = os.path.join(self.base, "codex-home")
        with mock.patch.dict(os.environ, {"CODEX_HOME": home}):
            self.flag("live")
            self.flag("slow")
            name = self.add()["job"]
            self.cli("baslat", name)
            deadline = time.time() + 20
            while time.time() < deadline and not os.path.isdir(home):
                time.sleep(0.1)
            yield name

    def test_the_token_cap_stops_a_run_while_it_works(self):
        self.cfg["external_coder"]["job_tokens"] = 500000
        for name in self.live():
            began = time.time()
            rec = self.wait(name)
            self.assertLess(time.time() - began, 20)
            result = self.result(name)
            self.assertEqual((result["sinir"], result["ariza"], rec[R.EXTERNAL_TOKENS]), ("token", ariza.LIMIT, "610000"))
            self.assertEqual(result["token"]["onbellek_okuma"], 200000)
            with self.assertRaises(dis.Hata):  # the share is used up
                dis.baslat_calisma(self.cfg, self.durum, name, "Devam et.")

    def test_a_stopped_run_still_counts_its_tokens(self):
        for name in self.live():
            time.sleep(0.5)
            dis.durdur(self.durum, name)
            self.assertEqual(self.wait(name)[R.EXTERNAL_TOKENS], "610000")

    def test_the_meter_reads_on_from_where_it_was(self):
        folder = os.path.join(self.base, "h", "sessions", "2026", "12", "24")
        os.makedirs(folder)
        line = json.dumps({"payload": {"type": "token_count", "info": {"total_token_usage": {"input_tokens": 7}}}})
        with mock.patch.dict(os.environ, {"CODEX_HOME": os.path.join(self.base, "h")}):
            meter = cx.Meter(THREAD)
            self.assertIsNone(meter.read())
            with open(os.path.join(folder, f"rollout-x-{THREAD}.jsonl"), "w") as f:
                f.write(line[:30])
                f.flush()
                self.assertIsNone(meter.read())
                f.write(line[30:] + "\n" + '{"payload": {"type": "token_count", "info": null}}\n')
                f.flush()
                self.assertEqual(meter.read()["toplam"], 7)
            self.assertIsNone(cx.Meter("../x").read())

    def test_the_run_can_be_stopped(self):
        self.flag("slow")
        name = self.add()["job"]
        self.cli("baslat", name)
        deadline = time.time() + 20
        while time.time() < deadline and not self.codex_calls("exec"):
            time.sleep(0.1)
        self.assertTrue(dis.durdur(self.durum, name))
        self.wait(name)
        self.assertTrue(self.result(name)["durduruldu"])


class EventTest(unittest.TestCase):
    def parse(self, *events):
        return dis.parse_events("\n".join(json.dumps(e) for e in events))

    def test_kinds_of_failure(self):
        for text, kind in (("You've hit your usage limit.", "provider.quota"),
                           ("401 Unauthorized: please log in again", "provider.auth"),
                           ("exceeded retry limit, last status: 429 Too Many Requests", "provider.rate-limit"),
                           ("stream disconnected", "codex")):
            self.assertEqual(self.parse({"type": "turn.failed", "error": {"message": text}})["hata_turu"], kind)

    def test_an_error_codex_got_over_is_none(self):
        out = self.parse({"type": "error", "message": "Reconnecting... 1/5"}, {"type": "turn.completed", "usage": {}})
        self.assertEqual((out["hata_turu"], out["hata"]), ("", ""))

    def test_a_tool_that_only_began_counts_as_work(self):
        self.assertEqual(self.parse({"type": "item.started", "item": {"type": "file_change"}})["arac"], 1)
        self.assertEqual(self.parse({"type": "item.completed", "item": {"type": "something_new"}})["arac"], 1)
        edit = {"id": "item_3", "type": "file_change"}  # an edit whose start was never told, and one that was
        self.assertEqual(self.parse({"type": "item.completed", "item": edit})["arac"], 1)
        self.assertEqual(self.parse({"type": "item.started", "item": edit}, {"type": "item.completed", "item": edit})["arac"], 1)
        self.assertEqual(self.parse({"type": "item.completed", "item": {"type": "reasoning"}})["arac"], 0)

    def test_turn_tokens(self):
        total = {"girdi": 10, "cikti": 5, "akil": 0, "onbellek_okuma": 100, "onbellek_yazma": 0, "toplam": 115}
        self.assertEqual(cx.turn_tokens(total, {}), total)
        self.assertEqual(cx.turn_tokens(total, {"girdi": 4, "onbellek_okuma": 60, "toplam": 64})["toplam"], 51)
        self.assertEqual(cx.turn_tokens(total, dict.fromkeys(total, 999))["toplam"], 0)

    def test_codex_never_reviews_codex(self):
        panel = [{"ad": "codex", "tur": "codex"}, {"ad": "glm", "tur": "opencode", "model": "opencode/glm-5.3-flash-free"}]
        state = {"adimlar": [{"tur": names.STEP.CODE, "isler": ["x.md"]}]}
        old = records.server_value
        self.addCleanup(setattr, records, "server_value", old)
        records.server_value = lambda d, n, k: "codex/default"
        self.assertEqual([r["ad"] for r in akis.independent_panel("d", state, panel)], ["glm"])
        records.server_value = lambda d, n, k: "opencode-go/glm-5.3"
        self.assertEqual([r["ad"] for r in akis.independent_panel("d", state, panel)], ["codex"])


@unittest.skipUnless(REAL_CODEX and sys.platform == "darwin", "Codex is not installed")
class CanaryTest(Base):
    """The profile of a run, held against the real Codex sandbox."""

    def setUp(self):
        super().setUp()
        self.area = os.path.join(self.base, "area")
        self.runtmp = os.path.join(self.base, "runtmp")
        for path in (self.area, self.runtmp):
            os.makedirs(path)
        a = self.alistirma
        for path, text in ((".env.local", "S"), ("alt/prod.env", "S"), ("alt/.env.example", "A="), ("alt/AGENTS.md", "x"),
                           ("alt/node_modules/x/i.js", "x"), ("app/[id]/CLAUDE.md", "x"), ("kabul/t.py", "x"),
                           ("a.py", "x"), ("CLAUDE.md", "x")):
            os.makedirs(os.path.dirname(os.path.join(a, path)), exist_ok=True)
            with open(os.path.join(a, path), "w") as f:
                f.write(text)
        subprocess.run(["git", "init", "-q", a], check=True)
        self.cwd = os.path.realpath(a)
        self.options = cx.settings(cx.profile(self.cfg, self.cwd, self.runtmp, ["kabul"]),
                                   cx.command_env(self.cwd, self.runtmp))

    def run_in(self, script):
        home = os.path.join(self.base, "home")
        os.makedirs(home, exist_ok=True)
        done = subprocess.run([REAL_CODEX, "sandbox", "-P", cx.PROFILE, *self.options, "-C", self.cwd, "--", "/bin/bash",
                               "-c", script], capture_output=True, text=True, cwd=self.cwd, stdin=subprocess.DEVNULL,
                              env=cx._program_env(self.runtmp, home), timeout=120)
        return done.stdout

    def test_the_probe_passes_and_sees_a_hole(self):
        cx.probe(REAL_CODEX, self.cfg, self.cwd, self.runtmp, self.options, self.area)
        self.assertEqual(os.listdir(self.area), [])
        prof = cx.profile(self.cfg, self.cwd, self.runtmp)
        prof["filesystem"][self.area] = "read"
        with self.assertRaises(dis.Hata) as e:
            cx.probe(REAL_CODEX, self.cfg, self.cwd, self.runtmp,
                     cx.settings(prof, cx.command_env(self.cwd, self.runtmp)), self.area)
        self.assertIn("proje dışındaki dosyalar", str(e.exception))

    def test_a_planning_run_reads_the_folder_and_writes_only_its_temp(self):
        writable = self.options
        self.options = cx.settings(cx.profile(self.cfg, self.cwd, self.runtmp, salt=True),
                                   cx.command_env(self.cwd, self.runtmp))
        cx.probe(REAL_CODEX, self.cfg, self.cwd, self.runtmp, self.options, self.area, salt=True)
        out = self.run_in('cat a.py; echo; echo 1 > b.py; echo 1 >> a.py; echo 1 > "$TMPDIR/n" && echo tmp')
        self.assertEqual(out.split(), ["x", "tmp"])
        self.assertFalse(os.path.exists(os.path.join(self.cwd, "b.py")))
        with self.assertRaises(dis.Hata) as e:  # a profile that lets it write is seen before the model starts
            cx.probe(REAL_CODEX, self.cfg, self.cwd, self.runtmp, writable, self.area, salt=True)
        self.assertIn("proje klasörüne yazma", str(e.exception))
        self.assertEqual([n for n in os.listdir(self.cwd) if n.startswith(".ofis-")], [])

    def test_what_a_command_can_and_cannot_do(self):
        closed = ("cat .env.local", "cat alt/prod.env", "ls ~", "ls " + dis.ROOT, "echo 1 >> CLAUDE.md",
                  "echo 1 >> alt/AGENTS.md", "echo 1 > alt/node_modules/x/j.js", "echo 1 > kabul/t.py", "echo 1 > .git/x",
                  "mkdir .claude && echo 1 > .claude/s.json", "mv alt alt2 && cat alt2/prod.env", "echo 1 > ../x",
                  "exec 3<>/dev/tcp/1.1.1.1/443", "pbpaste", "echo 1 > x.pyc && cat x.pyc")
        allowed = ("cat alt/.env.example", "cat alt/node_modules/x/i.js", "echo 1 > b.py", 'echo 1 > "$TMPDIR/x"',
                   "git status", '[ "$(git config core.hooksPath)" = /dev/null ]')
        script = "\n".join(f"( {c} ) >/dev/null 2>&1 && echo 'y {i}' || echo 'n {i}'"
                           for i, c in enumerate(closed + allowed))
        seen = dict(reversed(line.split()) for line in self.run_in(script).splitlines())
        for i, command in enumerate(closed + allowed):
            with self.subTest(command):
                self.assertEqual(seen.get(str(i)), "n" if i < len(closed) else "y")

    def test_a_new_guarded_file_is_seen_afterwards(self):
        before = cx.guarded(self.cwd)
        self.assertEqual(set(before), {"CLAUDE.md", "alt/AGENTS.md", "alt/node_modules", "app/[id]/CLAUDE.md"})
        self.run_in("mkdir -p yeni && echo 1 > yeni/claude.md; echo 1 > a.so; echo 2 >> 'app/[id]/CLAUDE.md'; echo 1 > a.py")
        self.assertEqual(cx.changed(self.cwd, before), ["a.so", "app/[id]/CLAUDE.md", "yeni/claude.md"])


if __name__ == "__main__":
    unittest.main()
