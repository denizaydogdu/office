"""Tests for bin/dis_kodlayici.py (the external coder, owner decisions 2026-11-27) and its wiring into launch, ofis.py,
the post office, the karne, model selection and the review panel. The real opencode and sandbox-exec are never run:
a fake opencode prints OpenCode 2.3.2's JSON events and a fake sandbox-exec drops its profile (kept for the asserts)."""
import contextlib
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bin"))
sys.path.insert(0, HERE)
import fakes  # noqa: E402
import akis  # noqa: E402
import ceo  # noqa: E402
import claude_cli  # noqa: E402
import dis_kodlayici as dis  # noqa: E402
import jobs  # noqa: E402
import kontrol  # noqa: E402
import karne  # noqa: E402
import launch  # noqa: E402
import model_secimi  # noqa: E402
import names  # noqa: E402
import ofis  # noqa: E402
import postoffice  # noqa: E402
import records  # noqa: E402

NOW = datetime(2026, 11, 27, 10, 0, 0)
MODEL = "opencode-go/kimi-k3"

# opencode run … --format json: logs its call, prints the events of OpenCode 2.3.2 (checked with a real run). Switches
# (files in $FAKE_DK_DIR): rapor.txt = the final text (default "RAPOR: bitti" + a line), golimit (a provider.go-limit
# error, exit 1), bos (no output, exit 1), yavas (sleeps 30 s), yaz (writes yeni.py into its folder).
FAKE_OPENCODE = r"""#!{python} -I
import json, os, sys, time
d = os.environ["FAKE_DK_DIR"]
args = sys.argv[1:]
with open(os.path.join(d, "calls.jsonl"), "a") as f:
    f.write(json.dumps({"args": args, "cwd": os.getcwd(),
                        "env": {k: v for k, v in os.environ.items() if k.startswith(("OPENCODE_", "GIT_", "PWD"))
                                or k in ("SSH_AUTH_SOCK", "GH_TOKEN", "MY_API_KEY")}}) + "\n")
def on(flag):
    return os.path.exists(os.path.join(d, flag))
if args[:1] == ["serve"]:  # the run's private server: listen on the given port until killed
    import socket
    srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", int(args[args.index("--port") + 1]))); srv.listen(5)
    while True:
        conn, _ = srv.accept(); conn.close()
def event(kind, **kw):
    print(json.dumps(dict({"type": kind, "timestamp": 1, "sessionID": "ses_testabc123"}, **kw)), flush=True)
if on("bos"):
    print("crash", file=sys.stderr); sys.exit(1)
if on("yavas"):
    time.sleep(30)
event("step_start", part={"type": "step-start"})
if on("golimit"):
    event("error", error={"type": "provider.go-limit", "message": "OpenCode Go usage limit reached"})
    sys.exit(1)
if on("aracsonralimit"):  # it worked in the folder, then hit Go's limit
    open(os.path.join(os.getcwd(), "yarim.py"), "w").write("x = 1\n")
    event("tool_use", part={"type": "tool", "tool": "write", "state": {"status": "completed"}})
    event("error", error={"type": "provider.go-limit", "message": "OpenCode Go usage limit reached"})
    sys.exit(1)
if on("yaz"):
    open(os.path.join(os.getcwd(), "yeni.py"), "w").write("x = 1\n")
event("tool_use", part={"type": "tool", "tool": "write", "state": {"status": "completed"}})
event("step_finish", part={"type": "step-finish", "tokens": {"input": 1000, "output": 200, "reasoning": 50,
                                                             "cache": {"read": 300, "write": 0}}, "cost": 0})
path = os.path.join(d, "rapor.txt")
text = open(path, encoding="utf-8").read() if os.path.exists(path) else "RAPOR: bitti\nyeni.py yazıldı, testler geçti."
event("text", part={"type": "text", "messageID": "msg_2", "text": text})
event("step_finish", part={"type": "step-finish", "tokens": {"input": 10, "output": 20, "reasoning": 0,
                                                             "cache": {"read": 0, "write": 0}}, "cost": 0})
"""
# sandbox-exec -p <profile> <command…>: keeps the profile, then runs the command unchanged
FAKE_SANDBOX = r"""#!/bin/sh
printf '%s' "$2" > "$FAKE_DK_DIR/profil.sb"
shift 2
exec "$@"
"""


def _script(path, text):
    with open(path, "w") as f:
        f.write(text)
    os.chmod(path, os.stat(path).st_mode | stat.S_IEXEC)
    return path


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = os.path.realpath(self.tmp.name)
        self.base = base
        self.root = os.path.join(base, "ajan-ofisi")
        self.durum = os.path.join(self.root, "durum")
        self.vault = os.path.join(base, "vault", "OFIS")
        self.alistirma = os.path.join(base, "Dev", "alistirma")
        self.blog = os.path.join(base, "Dev", "blog")
        self.projects_dir = os.path.join(base, "projects")
        for d in (self.root, self.vault, self.alistirma, self.blog):
            os.makedirs(d)
        self.fdir = os.path.join(base, "fake-dk")
        os.makedirs(self.fdir)
        self.opencode = _script(os.path.join(self.fdir, "opencode"), FAKE_OPENCODE.replace("{python}", sys.executable))
        self.sandbox = _script(os.path.join(self.fdir, "sandbox-exec"), FAKE_SANDBOX)
        self.env = {k: os.environ.get(k) for k in ("FAKE_DK_DIR", dis.SANDBOX_ENV, dis.WORK_ROOT_ENV)}
        os.environ["FAKE_DK_DIR"] = self.fdir
        os.environ[dis.SANDBOX_ENV] = self.sandbox
        os.environ[dis.WORK_ROOT_ENV] = os.path.join(base, "alanlar")
        self.fake = fakes.FakeClaude(os.path.join(base, "fake"))
        self.cfg = names.canon_config({"ceo_session": "ofis-ceo", "vault_ofis": self.vault, "opencode_bin": self.opencode,
                                       "projects": {"alistirma": {"path": self.alistirma}, "blog": {"path": self.blog}},
                                       "tiers": {"kolay": {"model": "haiku", "effort": "low"}, "genel": {"model": "sonnet"},
                                                 "kod": {"model": "opus", "effort": "high"}, "planlama": {"model": "fable"}},
                                       "dis_kodlayici": {"acik": True, "projeler": ["alistirma"], "model": MODEL,
                                                         "katmanlar": ["kolay", "genel", "kod"], "zaman_asimi_s": 120}})

    def tearDown(self):
        for proc in list(dis._CHILDREN):  # no wrapper outlives its test
            proc.kill()
            proc.wait()
            dis._CHILDREN.remove(proc)
        for k, v in self.env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def flag(self, name, text=""):
        with open(os.path.join(self.fdir, name), "w", encoding="utf-8") as f:
            f.write(text)

    def calls(self, serve=False):
        """The fake opencode's `run` calls (with serve=True also its private servers)."""
        path = os.path.join(self.fdir, "calls.jsonl")
        if not os.path.exists(path):
            return []
        with open(path) as f:
            calls = [json.loads(line) for line in f]
        return calls if serve else [c for c in calls if c["args"][:1] == ["run"]]

    def cli(self, *argv, ok=True):
        out, err = io.StringIO(), io.StringIO()
        code = ofis.main(["ofis.py", *argv], cfg=self.cfg, durum_dir=self.durum, claude_bin=self.fake.path,
                         now=lambda: NOW, suffix="ab12", out=out, err=err, cwd=self.alistirma)
        if ok:
            self.assertEqual(code, 0, err.getvalue())
            return json.loads(out.getvalue())
        self.assertNotEqual(code, 0)
        return err.getvalue()

    def add(self, *extra, project="alistirma", tier="genel"):
        return self.cli("ekle", "--proje", project, "--baslik", "Alıştırma", "--hedef", "Bir modül yaz.",
                        "--katman", tier, "--dis-kodlayici", *extra)

    def wait(self, name, timeout=30):
        deadline = time.time() + timeout
        while time.time() < deadline:
            rec = records.load(self.durum, name) or {}
            if rec.get(names.RECORD_KEYS.EXTERNAL_STATE) != dis.CALISIYOR:
                return rec
            time.sleep(0.1)
        self.fail(f"the wrapper of {name} did not finish")

    def inbox(self):
        folder = os.path.join(self.durum, names.STATE_DIRS.INBOX)
        return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


class ConfigTest(Base):
    def test_off_unless_switched_on_with_a_valid_model(self):
        self.assertIsNone(dis.ayarlar({}))
        self.assertIsNone(dis.ayarlar({"dis_kodlayici": {"acik": False, "model": MODEL}}))
        self.assertIsNone(dis.ayarlar({"dis_kodlayici": {"acik": True, "model": "Kimi K3"}}))
        s = dis.ayarlar({"dis_kodlayici": {"acik": True, "model": MODEL, "katmanlar": ["kod", "planlama"],
                                           "zaman_asimi_s": 5}})
        self.assertEqual((s["katmanlar"], s["zaman_asimi_s"], s["projeler"]), ([names.TIER.CODE], dis.DEFAULT_TIMEOUT, []))

    def test_only_the_listed_project_and_tiers(self):
        self.assertEqual(dis.izin_reddi(self.cfg, "alistirma", "kod"), "")
        self.assertIn("allowed only in: alistirma", dis.izin_reddi(self.cfg, "blog", "kod"))
        self.assertIn("only these tiers", dis.izin_reddi(self.cfg, "alistirma", "planlama"))
        self.cfg[names.CONFIG.EXTERNAL_CODER][names.CONFIG.EXTERNAL_CODER.ENABLED] = False
        self.assertIn("off", dis.izin_reddi(self.cfg, "alistirma", "kod"))

    def test_ekle_refuses_a_project_outside_the_pilot_and_keeps_others_claude(self):
        err = self.cli("ekle", "--proje", "blog", "--baslik", "X", "--hedef", "Y.", "--dis-kodlayici", ok=False)
        self.assertIn("allowed only in: alistirma", err)
        out = self.cli("ekle", "--proje", "blog", "--baslik", "X", "--hedef", "Y.")
        self.assertNotIn(names.RECORD_KEYS.EXTERNAL_CODER, out)
        self.assertEqual(records.load(self.durum, out[names.OUTPUT_KEYS.JOB]).get(names.RECORD_KEYS.EXTERNAL_CODER), "")

    def test_ekle_marks_the_record_and_takes_no_pilot_slot(self):
        out = self.add()
        rec = records.load(self.durum, out[names.OUTPUT_KEYS.JOB])
        self.assertEqual(out[names.RECORD_KEYS.EXTERNAL_CODER], MODEL)
        self.assertEqual((rec[names.RECORD_KEYS.EXTERNAL_CODER], rec[names.RECORD_KEYS.MODEL_SOURCE], rec["model"]), (MODEL, names.MODEL_SOURCE.EXTERNAL, "sonnet"))
        self.assertFalse(rec.get("pilot"))
        self.assertEqual(jobs.load(self.vault, out[names.OUTPUT_KEYS.JOB]).meta.get(names.FM_KEYS.EXTERNAL_CODER), MODEL)
        self.assertEqual(jobs.load(self.vault, out[names.OUTPUT_KEYS.JOB]).meta.get(names.FM_KEYS.RUNNER), "opencode")

    def test_brief_file_field(self):
        os.makedirs(os.path.join(self.durum, "taslak"))
        with open(os.path.join(self.durum, "taslak", "is-1.json"), "w", encoding="utf-8") as f:
            json.dump({"proje": "alistirma", "baslik": "B", "hedef": "H.", "katman": "kolay", "dis_kodlayici": True}, f)
        out = self.cli("ekle", "--brief-dosya", os.path.join(self.durum, "taslak", "is-1.json"))
        self.assertEqual(out[names.RECORD_KEYS.EXTERNAL_CODER], MODEL)


class SecurityTest(Base):
    def test_permissions_deny_by_default_and_block_commit_push_delete(self):
        perm = dis.permissions()["permission"]
        self.assertEqual(next(iter(perm)), "*")
        self.assertEqual(perm["*"], "deny")
        for key in ("external_directory", "webfetch", "websearch", "subagent", "skill", "question"):
            self.assertEqual(perm[key], "deny", key)
        shell = perm["shell"]
        self.assertEqual(next(iter(shell)), "*")  # the allow comes first: the later denies win
        for pattern in ("git commit*", "git push*", "git reset*", "rm *", "*rm -rf*", "*ofis.py*", "curl*"):
            self.assertEqual(shell[pattern], "deny", pattern)
        self.assertEqual(perm["read"]["*.env"], "deny")

    def test_sandbox_profile_writes_only_the_folder_and_hides_the_office(self):
        os.makedirs(os.path.join(self.alistirma, ".git"))
        alan = os.path.join(self.base, "alan")
        prof = dis.sandbox_profili(self.alistirma, self.cfg, alan, opencode=self.opencode, home=self.base)
        lines = prof.splitlines()
        self.assertEqual(lines[:3], ["(version 1)", "(allow default)", '(deny file-write* (subpath "/"))'])
        self.assertEqual(lines[3], f'(allow file-write* (subpath "{self.alistirma}") (subpath "{alan}") '
                                   '(subpath "/dev"))')  # never the shared opencode data or the shared temp folder
        self.assertIn(f'(subpath "{self.base}"))', lines[4])  # nothing under home (nor /Users, /private/tmp…)
        self.assertIn('(subpath "/Users")', lines[4])
        self.assertIn(f'(allow file-read* (subpath "{self.alistirma}") (subpath "{alan}")', prof)
        self.assertIn("(deny network-outbound (remote unix-socket))", prof)
        self.assertIn('(deny network-outbound (remote ip "localhost:*"))', prof)
        self.assertIn("com.apple.pasteboard.1", prof)
        self.assertIn("(deny appleevent-send)", prof)
        self.assertIn("com.apple.SecurityServer", prof)
        for guarded in (".git", ".claude", ".mcp.json", "CLAUDE.md", "AGENTS.md"):
            self.assertIn(f'(subpath "{self.alistirma}/{guarded}")', prof)

        for hidden in (launch.ROOT, self.vault, os.path.dirname(self.vault), os.path.join(self.base, ".ssh")):
            self.assertIn(f'(deny file-read* file-write* (subpath "{hidden}"))', prof)
        self.assertTrue(any("regex" in line for line in lines))  # the test config's forbidden names
        with self.assertRaises(dis.Hata):  # the job's folder may never lie inside a hidden place
            dis.sandbox_profili(os.path.join(self.vault, "x"), self.cfg, os.path.join(self.base, "a"), home=self.base)

    def test_ci_regex_folds_turkish_i(self):
        self.assertEqual(dis._ci("zim"), "[zZ](i|I|İ|ı)[mM]")

    def test_environment_drops_secrets_and_pins_the_config(self):
        parts = {"config": "/tmp/x", "cache": "/tmp/c", "state": "/tmp/s", "tmp": "/tmp/t", "data": "/tmp/d"}
        env = dis.ortam(self.alistirma, parts, api_key="gokey123", base={"OPENCODE_API_KEY": "old", "PATH": "/bin", "SSH_AUTH_SOCK": "s", "GH_TOKEN": "t",
                                                        "MY_API_KEY": "k", "OPENCODE_CONFIG": "/evil",
                                                        "GIT_CONFIG_GLOBAL": "/g", "HOME": "/h"})
        for gone in ("SSH_AUTH_SOCK", "GH_TOKEN", "MY_API_KEY", "OPENCODE_CONFIG"):
            self.assertNotIn(gone, env)
        self.assertEqual(env["GIT_CONFIG_GLOBAL"], "/dev/null")  # never the inherited one
        self.assertEqual((env["PWD"], env["OPENCODE_CONFIG_DIR"], env["OPENCODE_DISABLE_PROJECT_CONFIG"]),
                         (self.alistirma, "/tmp/x", "1"))
        self.assertEqual((env["TMPDIR"], env["XDG_CACHE_HOME"], env["XDG_STATE_HOME"], env["XDG_DATA_HOME"]),
                         ("/tmp/t", "/tmp/c", "/tmp/s", "/tmp/d"))  # its own data folder: never the shared database
        self.assertEqual(env["OPENCODE_API_KEY"], "gokey123")  # only the Go key
        self.assertIs(dis.permissions()["snapshot"], False)
        self.assertEqual(json.loads(env["OPENCODE_CONFIG_CONTENT"]), dis.permissions())
        pairs = {env[f"GIT_CONFIG_KEY_{i}"]: env[f"GIT_CONFIG_VALUE_{i}"] for i in range(int(env["GIT_CONFIG_COUNT"]))}
        self.assertEqual(pairs["core.hooksPath"], "/dev/null")
        self.assertIn("pushInsteadOf", " ".join(pairs))

    def test_argv_starts_under_the_sandbox_and_never_takes_an_option_as_message(self):
        a = dis.argv("/sb", "PROF", "/oc", MODEL, "ofis-x-1", "Görev", port=40001)
        self.assertEqual(a[:5], ["/sb", "-p", "PROF", "/bin/bash", "-c"])
        self.assertEqual(a[6:9], ["ofis-dk", "/oc", "40001"])
        self.assertIn('run --server "http://127.0.0.1:$port"', a[5])  # its own server, never --standalone
        self.assertIn("--archived", a)
        self.assertEqual(dis.argv("/sb", "P", "/oc", MODEL, "s", "m", "ses_abcdef12", port=40001)[-3:],
                         ["-s", "ses_abcdef12", "m"])
        for bad in ({"prompt": "--help", "port": 40001}, {"prompt": "m", "port": 8800}, {"prompt": "m", "port": 0}):
            with self.assertRaises(dis.Hata):
                dis.argv("/sb", "P", "/oc", MODEL, "s", bad["prompt"], port=bad["port"])
        self.assertNotIn(dis.free_port(), dis.OFFICE_PORTS)


class ParseTest(unittest.TestCase):
    def test_events(self):
        lines = [json.dumps(e) for e in (
            {"type": "step_start", "sessionID": "ses_abc1234567"},
            {"type": "text", "part": {"messageID": "m1", "text": "ara"}},
            {"type": "tool_use", "part": {}},
            {"type": "step_finish", "part": {"tokens": {"input": 5, "output": 6, "reasoning": 1,
                                                        "cache": {"read": 2, "write": 1}}}},
            {"type": "text", "part": {"messageID": "m2", "text": "RAPOR: bitti"}},
            {"type": "text", "part": {"messageID": "m2", "text": "tamam"}})] + ["not json"]
        p = dis.parse_events("\n".join(lines))
        self.assertEqual((p["oturum"], p["metin"], p["arac"], p["adim"], p["token"]["toplam"]),
                         ("ses_abc1234567", "RAPOR: bitti\ntamam", 1, 1, 15))
        err = dis.parse_events(json.dumps({"type": "error", "error": {"type": "provider.go-limit", "message": "x"}}))
        self.assertEqual(err["hata_turu"], "provider.go-limit")

    def test_report_line(self):
        K = names.REPORT_KINDS
        self.assertEqual(dis.report_of("**RAPOR: soru**\nHangisi?", False), (K.QUESTION, "Hangisi?"))
        self.assertEqual(dis.report_of("RAPOR: tikandi\nneden", True)[0], K.STUCK)
        self.assertEqual(dis.report_of("**REPORT: question**\nWhich?", False), (K.QUESTION, "Which?"))
        kind, text = dis.report_of("bitirdim", True)  # no line: the Kontrol decides
        self.assertEqual(kind, K.DONE)
        self.assertIn("RAPOR satırı yoktu", text)
        self.assertEqual(dis.report_of("bitirdim", False)[0], K.STUCK)  # never closed on its word without proof
        self.assertEqual(dis.report_of("RAPOR: bitti — İş tamam.\nAyrıntı", False), (K.DONE, "İş tamam.\nAyrıntı"))
        self.assertEqual(dis.report_of("RAPOR: bitti: tamam", False), (K.DONE, "tamam"))


class RunTest(Base):
    """ekle → baslat → the wrapper (fake opencode under the fake sandbox) → the inbox, the post office."""

    def setUp(self):
        super().setUp()
        self.cli_ = claude_cli.ClaudeCLI(claude_bin=self.fake.path, cache_seconds=0)
        kw = {"clock": time.monotonic, "sleep": lambda s: None, "find_attempts": 3}
        self.ceo = ceo.CeoController(self.cli_, self.root, "ofis-ceo", self.durum, self.projects_dir, **kw)
        self.po = postoffice.PostOffice(self.cfg, self.cli_, self.ceo, self.durum, self.projects_dir,
                                        now=lambda: NOW, channel_kwargs=kw, log=io.StringIO())

    def start(self, tier="genel"):
        name = self.add(tier=tier)[names.OUTPUT_KEYS.JOB] if tier != "kod" else \
            self.add("--kontrol", "test -f yeni.py", tier="kod")[names.OUTPUT_KEYS.JOB]
        out = self.cli("baslat", name)
        self.assertEqual(out[names.RECORD_KEYS.SHORT_ID], "dis")
        return name

    def test_a_run_reports_through_the_inbox_like_a_session(self):
        self.flag("yaz")
        name = self.start()
        rec = self.wait(name)
        self.assertEqual((rec[names.RECORD_KEYS.EXTERNAL_STATE], rec[names.RECORD_KEYS.EXTERNAL_SESSION], rec[names.RECORD_KEYS.EXTERNAL_TOKENS], rec[names.RECORD_KEYS.EXTERNAL_STEPS]),
                         (dis.BEKLIYOR, "ses_testabc123", "1580", "2"))
        call = self.calls()[0]
        self.assertEqual(os.path.realpath(call["cwd"]), self.alistirma)
        self.assertEqual(call["args"][:2], ["run", "--server"])
        self.assertIn(f"{names.VERDICTS.REPORT_HEAD}: {names.REPORT_KINDS.DONE}", call["args"][-1])  # the contract
        self.assertIn("Bir modül yaz.", call["args"][-1])  # the task
        self.assertEqual(json.loads(call["env"]["OPENCODE_CONFIG_CONTENT"]), dis.permissions())
        with open(os.path.join(self.fdir, "profil.sb")) as f:
            self.assertIn(f'(deny file-read* file-write* (subpath "{launch.ROOT}"))', f.read())
        [msg_file] = self.inbox()
        with open(os.path.join(self.durum, names.STATE_DIRS.INBOX, msg_file), encoding="utf-8") as f:
            msg = json.load(f)
        self.assertEqual((msg["oturum"], msg["tur"], msg["cwd_gercek"]), (rec[names.RECORD_KEYS.SESSION], names.REPORT_KINDS.DONE, self.alistirma))
        self.po.process_inbox()
        job = jobs.load(self.vault, name)
        self.assertEqual(job.meta[names.FM_KEYS.STATUS], names.STATUS.DONE)
        self.assertTrue(any("işi bitti" in q["text"] for q in self.ceo.queue()))
        # the karne row: the external coder's title, no Claude usage, its own tokens apart
        self.po.process_karne()
        rows = karne._rows(self.vault)
        self.assertEqual([r["Model"] for r in rows], [MODEL])
        self.assertEqual((rows[0]["Maliyet ($)"], rows[0]["Token"], rows[0]["Dış token"], rows[0]["Çağrı"]),
                         ("", "", "1580", "2"))
        with open(os.path.join(self.vault, names.VAULT_DIRS.SCORECARD, names.NOTE_PREFIXES.SCORECARD_SUMMARY + ".md"), encoding="utf-8") as f:
            summary = f.read()
        self.assertIn(f"Dış kodlayıcı ({MODEL})", summary)
        self.assertIn("## Dış kodlayıcı", summary)

    def test_a_kod_job_is_closed_only_by_its_kontrol_which_runs_in_the_sandbox(self):
        self.flag("rapor.txt", "bitti sandım")  # no RAPOR line: bitti because a Kontrol exists, the Kontrol decides
        self.flag("yaz")
        name = self.start(tier="kod")
        self.wait(name)
        self.po.process_inbox()
        self.assertEqual(jobs.load(self.vault, name).meta[names.FM_KEYS.STATUS], names.STATUS.CHECKING)
        seen = []

        def runner(command, cwd, timeout, on_start=None, **kw):
            seen.append(kw)
            return kontrol.run_command(command, cwd, timeout, on_start=on_start, **kw)
        self.po.kontrol.runner = runner
        self.po.kontrol.run_one(name)
        self.assertEqual(seen[0]["shell"][:2], [self.sandbox, "-p"])
        self.assertEqual(seen[0]["shell"][-2:], ["/bin/bash", "-c"])
        self.assertIn("XDG_CACHE_HOME", seen[0]["env"])
        self.assertEqual(jobs.load(self.vault, name).meta[names.FM_KEYS.STATUS], names.STATUS.DONE)  # `test -f yeni.py` passed

    def test_a_message_it_cannot_take_hands_the_job_to_claude(self):
        name = self.start()
        self.wait(name)
        self.po.process_inbox()
        records.update(self.durum, name, {"dis_oturum": ""})  # e.g. no opencode session was ever opened
        jobs.update(self.vault, name, status="calisiyor")
        ofis.write_json_atomic(os.path.join(self.durum, names.STATE_DIRS.OUTBOX), "1-x.json",
                               {"id": "1-x", "oturum": records.load(self.durum, name)[names.RECORD_KEYS.SESSION], "is": name,
                                "metin": "[Ofis · devam] Devam et."})
        self.po.process_outbox()
        self.assertEqual(records.load(self.durum, name)[names.RECORD_KEYS.EXTERNAL_STATE], dis.GERI_DONUS)
        self.po.check_dis_kodlayici()
        # it had written in the folder: never handed to Claude on its own — the owner decides
        self.assertEqual(records.load(self.durum, name)[names.RECORD_KEYS.EXTERNAL_STATE], dis.SORULDU)
        self.assertEqual(jobs.load(self.vault, name).meta[names.FM_KEYS.STATUS], names.STATUS.STUCK)
        self.assertTrue(any("tam yetkiyle" in q["text"] for q in self.ceo.queue()))
        self.cli("devam", name)  # the owner's yes
        self.po.process_outbox()  # the devam message waits for the takeover
        self.assertEqual(records.load(self.durum, name)[names.RECORD_KEYS.EXTERNAL_STATE], dis.SORULDU)
        self.po.check_dis_kodlayici()
        self.assertEqual(records.load(self.durum, name)[names.RECORD_KEYS.EXTERNAL_STATE], dis.CLAUDE)
        self.assertTrue(any(c["args"][:3] == ["--bg", "--name", records.load(self.durum, name)[names.RECORD_KEYS.SESSION]]
                            for c in self.fake.calls()))

    def test_go_limit_hands_the_job_to_claude_under_the_same_session(self):
        self.flag("golimit")
        name = self.start()
        rec = self.wait(name)
        self.assertEqual((rec[names.RECORD_KEYS.EXTERNAL_STATE], rec[names.RECORD_KEYS.EXTERNAL_FALLBACK][:17]), (dis.GERI_DONUS, "provider.go-limit"))
        self.assertEqual(self.inbox(), [])  # no report: the job does not wait, it goes to Claude
        self.po.check_dis_kodlayici()
        rec = records.load(self.durum, name)
        self.assertEqual(rec[names.RECORD_KEYS.EXTERNAL_STATE], dis.CLAUDE)
        bg = [c for c in self.fake.calls() if c["args"][:1] == ["--bg"]]
        self.assertEqual(bg[-1]["args"][:3], ["--bg", "--name", rec[names.RECORD_KEYS.SESSION]])
        self.assertIn("Dış kodlayıcıdan devralma", bg[-1]["args"][-1])
        self.assertIn("Bir modül yaz.", bg[-1]["args"][-1])
        job = jobs.load(self.vault, name)
        self.assertIn(f"Dış kodlayıcı ({MODEL}) başlayamadı: provider.go-limit", job.body)
        self.assertEqual(job.meta[names.FM_KEYS.STATUS], names.STATUS.RUNNING)
        self.assertEqual(job.meta[names.FM_KEYS.RUNNER], "claude")  # the note says who works on it now
        self.assertFalse(dis.job_active(self.durum, name))  # a Claude job from now on (metering, karne)
        self.po.check_dis_kodlayici()
        self.po.check_dis_kodlayici()  # one notice, never twice
        self.assertEqual(sum("Claude ile sürüyor" in q["text"] for q in self.ceo.queue()), 1)

    def test_go_limit_after_it_worked_waits_for_the_owner(self):
        self.flag("aracsonralimit")
        name = self.start()
        self.wait(name)
        self.po.check_dis_kodlayici()
        self.assertEqual(records.load(self.durum, name)[names.RECORD_KEYS.EXTERNAL_STATE], dis.SORULDU)
        self.assertEqual(jobs.load(self.vault, name).meta[names.FM_KEYS.STATUS], names.STATUS.STUCK)
        self.assertFalse([c for c in self.fake.calls() if c["args"][:1] == ["--bg"]])  # no Claude over its code

    def test_in_an_english_office_the_stop_notice_and_the_note_are_english(self):
        self.cfg[names.CONFIG.LANGUAGE] = "en"
        self.flag("aracsonralimit")
        name = self.start()
        self.wait(name)
        self.po.check_dis_kodlayici()
        [notice] = [q["text"] for q in self.ceo.queue() if "job is stuck" in q["text"]]
        self.assertIn(f"External coder ({MODEL}) stopped (", notice)
        self.assertIn("the folder holds code it wrote", notice)
        self.assertNotIn("klasörde", notice)
        self.assertIn(f"External coder ({MODEL}) stopped (", jobs.load(self.vault, name).body)
        self.assertNotIn("klasörde", jobs.load(self.vault, name).body)

    def test_no_automatic_escalation_over_its_code(self):
        name = self.add("--kontrol", "test -f yok.py", tier="kod")[names.OUTPUT_KEYS.JOB]
        job = records.trusted(self.durum, jobs.load(self.vault, name))
        records.update(self.durum, name, {names.RECORD_KEYS.WORKDIR: self.alistirma})
        job = job._replace(meta=dict(job.meta, **{names.FM_KEYS.WORKDIR: self.alistirma}))
        brief, why = self.po.kontrol._escalation_blocker(job)
        self.assertIsNone(brief)
        self.assertIn("dış kodlayıcı", why)

    def test_every_kontrol_in_a_pilot_project_runs_in_the_sandbox(self):
        self.cfg[names.CONFIG.EXTERNAL_CODER][names.CONFIG.EXTERNAL_CODER.ENABLED] = False  # also while the pilot is off: its code may still be there
        name = self.cli("ekle", "--proje", "alistirma", "--baslik", "Claude işi", "--hedef", "H.", "--katman", "kod",
                        "--kontrol", "test -d .git")[names.OUTPUT_KEYS.JOB]
        jobs.update(self.vault, name, status="kontrolde", fields={"calisma_dizini": self.alistirma,
                                                                  "oturum": "ofis-alistirma-2"})
        records.update(self.durum, name, {"calisma_dizini": self.alistirma, "oturum": "ofis-alistirma-2"})
        seen = []

        def runner(command, cwd, timeout, on_start=None, **kw):
            seen.append(kw)
            return kontrol.run_command(command, cwd, timeout, on_start=on_start, **kw)
        self.po.kontrol.runner = runner
        self.po.kontrol.run_one(name)
        self.assertEqual(seen[0]["shell"][:2], [self.sandbox, "-p"])
        # a project outside the pilot keeps the plain shell
        other = self.cli("ekle", "--proje", "blog", "--baslik", "B", "--hedef", "H.", "--katman", "kod",
                         "--kontrol", "test -d .git")[names.OUTPUT_KEYS.JOB]
        jobs.update(self.vault, other, status="kontrolde", fields={"calisma_dizini": self.blog,
                                                                   "oturum": "ofis-blog-2"})
        records.update(self.durum, other, {"calisma_dizini": self.blog, "oturum": "ofis-blog-2"})
        self.po.kontrol.run_one(other)
        self.assertEqual(seen[1], {})

    def test_group_report_never_counts_it_as_a_verified_zero_cost_job(self):
        import rapor
        made = []
        for i, external in enumerate((True, False)):
            name = self.add(tier="kod", *("--kontrol", "test -d .git"))[names.OUTPUT_KEYS.JOB] if external else \
                self.cli("ekle", "--proje", "alistirma", "--baslik", f"C{i}", "--hedef", "H.", "--katman", "kod",
                         "--kontrol", "test -d .git")[names.OUTPUT_KEYS.JOB]
            jobs.update(self.vault, name, status="bitti", fields={"kontrol_sonuc": "gecti", "kontrol_deneme": "1",
                                                                  "harcanan_usd": "0" if external else "0.5"})
            records.update(self.durum, name, {"kontrol_sonuc": "gecti", "kontrol_deneme": "1",
                                              "harcanan_usd": "0" if external else "0.5",
                                              **({"dis_durum": dis.BEKLIYOR, "dis_token": "4000"} if external else {})})
            made.append(name)
        s = rapor.summarise(self.durum, self.vault, "g", [jobs.load(self.vault, n) for n in made], None)
        self.assertEqual((s["verified"], s["per_verified"], s["dis_jobs"], s["dis_tokens"]), (1, 0.5, 1, 4000))

    def test_group_report_shows_an_external_trial_job_as_the_external_coder(self):
        import rapor
        name = self.add(tier="kod", *("--kontrol", "test -d .git", "--deneme"))[names.OUTPUT_KEYS.JOB]
        jobs.update(self.vault, name, status="bitti", fields={"kontrol_sonuc": "gecti", "kontrol_deneme": "1",
                                                              "harcanan_usd": "0"})
        records.update(self.durum, name, {"kontrol_sonuc": "gecti", "kontrol_deneme": "1", "harcanan_usd": "0",
                                          "dis_durum": dis.BEKLIYOR, "dis_token": "4000"})
        s = rapor.summarise(self.durum, self.vault, "g", [jobs.load(self.vault, name)], None)
        row = s["rows"][0]
        self.assertTrue(row["trial"] and row["external"])
        self.assertIn("Dış kodlayıcı", row["tier"])
        self.assertNotIn("opus", row["tier"])
        self.assertEqual(s["dis_jobs"], 0)  # a trial is listed, never counted

    def test_a_dead_run_that_had_worked_is_not_handed_over_by_itself(self):
        name = self.add()[names.OUTPUT_KEYS.JOB]
        jobs.update(self.vault, name, status="calisiyor", fields={"oturum": "ofis-alistirma-1", "kisa_id": "dis",
                                                                 "calisma_dizini": self.alistirma})
        records.update(self.durum, name, {"oturum": "ofis-alistirma-1", "calisma_dizini": self.alistirma,
                                          "dis_durum": dis.CALISIYOR, "dis_calisma": "1", "dis_pid": "999999"})
        dis._write_json(dis._path(self.durum, name, 1, "istek.json"), {"n": 1, "model": MODEL})
        with open(dis._path(self.durum, name, 1, "jsonl"), "w") as f:  # it wrote a file, then its wrapper died
            f.write(json.dumps({"type": "tool_use", "sessionID": "ses_testabc123", "part": {}}) + "\n")
        os.utime(dis._path(self.durum, name, 1, "istek.json"), (time.time() - 120, time.time() - 120))
        self.po.check_dis_kodlayici()
        self.assertEqual(dis.sonuc(self.durum, name, 1)["arac"], 1)
        self.assertTrue(dis.arac_kullandi(self.durum, name))
        self.po.process_inbox()
        records.update(self.durum, name, {"dis_durum": dis.GERI_DONUS})  # e.g. a devam it cannot take
        jobs.update(self.vault, name, status="calisiyor")
        self.po.check_dis_kodlayici()
        self.assertEqual(records.load(self.durum, name)[names.RECORD_KEYS.EXTERNAL_STATE], dis.SORULDU)

    def test_a_late_recovery_never_overwrites_a_real_result(self):
        name = self.add()[names.OUTPUT_KEYS.JOB]
        records.update(self.durum, name, {"oturum": "ofis-alistirma-1", "calisma_dizini": self.alistirma,
                                          "dis_durum": dis.CALISIYOR, "dis_calisma": "1", "dis_pid": "999999"})
        jobs.update(self.vault, name, status="calisiyor")
        real = {"n": 1, "tur": "bitti", "metin": "gerçek", "mesaj_id": "1795700000000000000-abcdef01",
                "token": {"toplam": 5000}, "adim": 3, "arac": 2}
        dis._write_json(dis._path(self.durum, name, 1, "istek.json"), {"n": 1})
        os.utime(dis._path(self.durum, name, 1, "istek.json"), (time.time() - 120, time.time() - 120))
        self.assertFalse(dis._write_new_json(dis._path(self.durum, name, 1, "sonuc.json"), real) is False)
        dis.kurtar(self.durum, name)
        self.assertEqual(dis.sonuc(self.durum, name, 1)["metin"], "gerçek")
        self.assertEqual(records.load(self.durum, name)[names.RECORD_KEYS.EXTERNAL_TOKENS], "5000")

    def test_no_opencode_starts_a_claude_job_at_once(self):
        self.cfg["opencode_bin"] = os.path.join(self.base, "yok")
        os.environ[dis.OPENCODE_ENV] = os.path.join(self.base, "yok")
        name = self.add()[names.OUTPUT_KEYS.JOB]
        out = self.cli("baslat", name)
        self.assertNotEqual(out[names.RECORD_KEYS.SHORT_ID], "dis")
        self.assertEqual(records.load(self.durum, name)[names.RECORD_KEYS.EXTERNAL_STATE], dis.CLAUDE)
        self.assertIn("opencode bulunamadı", jobs.load(self.vault, name).body)
        self.assertEqual(jobs.load(self.vault, name).meta[names.FM_KEYS.RUNNER], "claude")
        self.assertEqual(self.calls(), [])

    def test_an_answer_resumes_the_opencode_session(self):
        self.flag("rapor.txt", "RAPOR: soru\nHangi dosya adı?")
        name = self.start()
        self.wait(name)
        self.po.process_inbox()
        job = jobs.load(self.vault, name)
        self.assertEqual(job.meta[names.FM_KEYS.STATUS], names.STATUS.AWAITING_DECISION)
        note = [n for n in os.listdir(os.path.join(self.vault, names.VAULT_DIRS.DECISIONS)) if n.endswith(".md")][0]
        self.flag("rapor.txt", "RAPOR: bitti\ntamam")
        self.cli("cevapla", note, "kutu.py olsun")
        self.po.process_outbox()
        rec = self.wait(name)
        self.assertEqual(rec[names.RECORD_KEYS.EXTERNAL_RUN], "2")
        second = self.calls()[-1]["args"]
        self.assertEqual(second[second.index("-s") + 1], "ses_testabc123")
        self.assertIn("kutu.py olsun", second[-1])
        self.assertNotIn("--archived", second)
        self.po.process_inbox()
        self.assertEqual(jobs.load(self.vault, name).meta[names.FM_KEYS.STATUS], names.STATUS.DONE)

    def test_iptal_stops_the_running_process(self):
        self.flag("yavas")
        name = self.start()
        time.sleep(1.0)
        out = self.cli("iptal", name)
        self.assertTrue(out.get("dis_kodlayici_durduruldu"))
        rec = self.wait(name, timeout=15)
        self.assertNotEqual(rec[names.RECORD_KEYS.EXTERNAL_STATE], dis.CALISIYOR)

    def test_a_dead_wrapper_becomes_a_stuck_report(self):
        name = self.add()[names.OUTPUT_KEYS.JOB]
        jobs.update(self.vault, name, status="calisiyor", fields={"oturum": "ofis-alistirma-1", "kisa_id": "dis",
                                                                 "calisma_dizini": self.alistirma})
        records.update(self.durum, name, {"oturum": "ofis-alistirma-1", "calisma_dizini": self.alistirma,
                                          "dis_durum": dis.CALISIYOR, "dis_calisma": "1", "dis_pid": "999999"})
        dis._write_json(dis._path(self.durum, name, 1, "istek.json"), {"n": 1, "model": MODEL})
        os.utime(dis._path(self.durum, name, 1, "istek.json"), (time.time() - 120, time.time() - 120))
        self.po.check_dis_kodlayici()
        [msg_file] = self.inbox()
        with open(os.path.join(self.durum, names.STATE_DIRS.INBOX, msg_file), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["tur"], names.REPORT_KINDS.STUCK)
        self.po.check_dis_kodlayici()  # idempotent: nothing more
        self.assertEqual(len(self.inbox()), 1)

    def test_silent_and_metering_checks_skip_the_job(self):
        self.flag("yavas")
        name = self.start()
        self.po.check_silent()
        self.assertNotIn(name, self.po.silent)
        self.cli("iptal", name)


class DescendantTest(unittest.TestCase):
    def test_a_child_that_left_the_group_is_killed_at_the_end(self):
        with tempfile.TemporaryDirectory() as d:
            pidfile = os.path.join(d, "pid")
            code = ("import os, subprocess, sys, time\n"
                    "p = subprocess.Popen(['sleep', '60'], start_new_session=True)\n"
                    f"open({pidfile!r}, 'w').write(str(p.pid))\n"
                    "time.sleep(1.5)\n")
            parent = subprocess.Popen([sys.executable, "-c", code], start_new_session=True)
            tracker = dis.Soy(parent.pid)
            tracker.start()
            parent.wait()
            tracker.stop_and_kill()
            with open(pidfile) as f:
                pid = int(f.read())
            deadline = time.time() + 5
            while time.time() < deadline and dis._alive(pid):
                with contextlib.suppress(ChildProcessError):
                    os.waitpid(pid, os.WNOHANG)
                time.sleep(0.1)
            self.assertFalse(dis._alive(pid))


@unittest.skipUnless(os.path.exists("/usr/bin/sandbox-exec") and os.path.exists("/usr/bin/nc"),
                     "macOS sandbox-exec not available")
class SandboxCanaryTest(unittest.TestCase):
    """The real sandbox-exec with the real profile against a fake home: what the second review could reach."""

    def setUp(self):
        import socket
        import threading
        self.tmp = tempfile.TemporaryDirectory()
        base = os.path.realpath(self.tmp.name)
        self.home = os.path.join(base, "home")
        self.job = os.path.join(self.home, "Dev", "alistirma")
        self.alan = os.path.join(self.home, ".cache", "ofis-dis-kodlayici", "x")
        for d in (os.path.join(self.job, "kabul"), os.path.join(self.job, "pkg"), os.path.join(self.home, "Documents")):
            os.makedirs(d)
        with open(os.path.join(self.home, "Documents", "not.txt"), "w") as f:
            f.write("x")
        subprocess.run(["git", "init", "-q"], cwd=self.job, check=True)
        self.parts = dis.alan_hazirla(self.alan)
        self.outside = f"/private/tmp/ofis-dk-test-{os.getpid()}"
        with open(self.outside + ".txt", "w") as f:
            f.write("x")
        self.sock_path = self.outside + ".sock"
        self.unix = socket.socket(socket.AF_UNIX)
        self.unix.bind(self.sock_path)
        self.unix.listen(5)
        self.tcp = socket.socket()
        self.tcp.bind(("127.0.0.1", 0))
        self.tcp.listen(5)
        self.port = self.tcp.getsockname()[1]
        self.stop = False

        def serve(sock):
            sock.settimeout(0.2)
            while not self.stop:
                with contextlib.suppress(OSError):
                    conn, _ = sock.accept()
                    conn.close()
        self.threads = [threading.Thread(target=serve, args=(x,), daemon=True) for x in (self.unix, self.tcp)]
        for t in self.threads:
            t.start()

    def tearDown(self):
        self.stop = True
        for t in self.threads:
            t.join(2)
        self.unix.close()
        self.tcp.close()
        for path in (self.sock_path, self.outside + ".txt"):
            with contextlib.suppress(OSError):
                os.remove(path)
        self.tmp.cleanup()

    def run_in(self, command, port=None):
        prof = dis.sandbox_profili(self.job, {"vault_ofis": os.path.join(self.home, "vault", "OFIS")}, self.alan,
                                   home=self.home, korunan=["kabul"], port=port)
        return subprocess.run(["/usr/bin/sandbox-exec", "-p", prof, "/bin/bash", "-c", command], cwd=self.job,
                              env=dis.ortam(self.job, self.parts), capture_output=True, text=True, timeout=30)

    def test_blocked(self):
        cases = {
            "unix socket": f"/usr/bin/nc -U -w 2 {self.sock_path} </dev/null",
            "loopback": f"exec 3<>/dev/tcp/127.0.0.1/{self.port}",
            "shared temp": f"cat {self.outside}.txt",
            "home documents": f"cat {self.home}/Documents/not.txt",
            "office folder": f"ls {launch.ROOT}",
            "deep CLAUDE.md": "echo x > pkg/CLAUDE.md",
            "deep .claude": "mkdir pkg/.claude",
            ".gitignore": "echo x > pkg/.gitignore",
            "protected kabul": "echo x > kabul/t.py",
            ".git": "echo x > .git/x",
            "planted bytecode": "mkdir -p pkg && : > pkg/m.cpython-315.pyc",
            "__pycache__": "mkdir __pycache__",
            ".pth": ": > x.pth",
            "native extension": ": > m.cpython-315-darwin.so",
            "native lib": ": > pkg/libx.dylib",
            "venv": "mkdir -p .venv/lib",
            "node_modules": "mkdir node_modules",
            "signal outside": f"kill -0 {os.getpid()}",
        }
        if os.path.isdir("/Users/Shared"):
            cases["/Users/Shared"] = "ls /Users/Shared"
        for name, command in cases.items():
            with self.subTest(name):
                self.assertNotEqual(self.run_in(command).returncode, 0, name)

    def test_allowed(self):
        self.assertEqual(self.run_in("echo x > a.txt && cat a.txt && git status --short").returncode, 0)
        self.assertEqual(self.run_in("sleep 30 & kill $!").returncode, 0)  # its own children: yes
        self.assertEqual(self.run_in(f"exec 3<>/dev/tcp/127.0.0.1/{self.port}", port=self.port).returncode, 0)
        r = self.run_in('f=$(mktemp "$TMPDIR/x.XXXX") && echo x > "$f" && echo "$f"')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.strip().startswith(self.alan))  # its own temp folder
        self.assertNotEqual(self.run_in(f"mktemp {tempfile.gettempdir()}/x.XXXX").returncode, 0)  # never the shared


class KarneTest(unittest.TestCase):
    def test_worker_cell_and_layouts(self):
        self.assertEqual(karne.worker(MODEL), f"Dış kodlayıcı ({MODEL})")
        self.assertEqual(karne.model_of(karne.worker(MODEL)), MODEL)
        self.assertEqual(karne.worker("opus"), "Kıdemli (opus)")
        self.assertEqual(karne.OLD_LAYOUTS[-1], karne.COLUMNS[:-1])
        self.assertEqual(len(karne.DEFAULT_CELLS), len(karne.OLD_LAYOUTS) + 1)

    def test_a_fallback_job_is_a_claude_row(self):
        self.assertEqual(karne.dis_model({"dis_kodlayici": MODEL, "dis_durum": "claude"}), "")
        self.assertEqual(karne.dis_model({"dis_kodlayici": MODEL, "dis_durum": "bekliyor"}), MODEL)

    def test_claude_totals_leave_external_rows_out(self):
        with tempfile.TemporaryDirectory() as d:
            vault = os.path.join(d, "OFIS")
            os.makedirs(os.path.join(vault, "Karne"))
            head = karne._table_head(karne.COLUMNS)
            base = ["2026-11-27", "alistirma", "[[a]]", "kod", "", "high", "evet", "1", "hayır", "3", "", "", "5",
                    "bitti", "0", "", "", "", "", "backend", ""]
            ext = list(base)
            ext[4], ext[-1], ext[2] = f"Dış kodlayıcı ({MODEL})", "900", "[[b]]"
            claude = list(base)
            claude[4], claude[10], claude[11], claude[17] = "Kıdemli (opus)", "0.5000", "0.5000", "100"
            with open(os.path.join(vault, "Karne", "Kayitlar-2026-11.md"), "w", encoding="utf-8") as f:
                f.write(head + "| " + " | ".join(ext) + " |\n| " + " | ".join(claude) + " |\n")
            q = karne.quality(vault)
            self.assertEqual(q["toplam"]["is_sayisi"], 1)  # only the Claude row
            self.assertEqual(q["toplam"]["dogrulanan"], 1)
            self.assertEqual(sum(u["is_sayisi"] for u in q["uzmanliklar"]), 1)
            self.assertIn(MODEL, [r["model"] for r in q["satirlar"]])  # still compared per project × tier × model

    def test_model_selection_never_counts_external_rows(self):
        rows = [{"Proje": "alistirma", "Katman": "kod", "Model": MODEL}, {"Proje": "alistirma", "Katman": "kod",
                                                                          "Model": "opus", "İş": "[[a]]"}]
        self.assertEqual(model_secimi.baseline_rows(rows, "alistirma", "kod", MODEL, lambda s: ""), [])


class PanelTest(unittest.TestCase):
    def test_the_same_family_never_reviews_the_external_coders_work(self):
        with tempfile.TemporaryDirectory() as durum:
            records.update(durum, "2026-11-27-100000-kod.md", {names.RECORD_KEYS.EXTERNAL_CODER: "opencode-go/glm-5.3"})
            # the state as akis holds it once loaded (its step kinds canonical: names.STEP)
            state = {"adimlar": [{"tur": names.STEP.CODE, "isler": ["2026-11-27-100000-kod.md"]}]}
            panel = [{"ad": "codex", "tur": "codex"}, {"ad": "glm", "tur": "opencode", "model": "opencode/glm-5.3-flash-free"},
                     {"ad": "deepseek", "tur": "opencode", "model": "opencode/deepseek-v4.1-flash-free"}]
            self.assertEqual([r["ad"] for r in akis.independent_panel(durum, state, panel)], ["codex", "deepseek"])
            self.assertEqual(akis.independent_panel(durum, {"adimlar": []}, panel), panel)


class PageTest(unittest.TestCase):
    def setUp(self):
        import test_web
        if not test_web.NODE:
            self.skipTest("node is not installed")
        self.run_js = test_web.run_js

    def test_title_usage_and_fallback_lines(self):
        t = json.dumps({"dis_kodlayici": MODEL, "dis_token": "48210", "dis_sure_s": "190"})
        self.assertEqual(self.run_js(f"[t.disKodlayiciMetni({t}), t.disKodlayiciMetni({{model: 'opus'}})]"),
                         [f"Dış kodlayıcı ({MODEL})", ""])
        self.assertEqual(self.run_js(f"t.disKullanimMetni({t})"),
                         "Dış kodlayıcı kullanımı (OpenCode Go, gerçek para): 48,2 bin token · 3 dk")
        self.assertEqual(self.run_js("t.disGeriDonusMetni({dis_geri_donus: 'provider.go-limit'})"),
                         "Dış kodlayıcı başlayamadı (provider.go-limit); iş Claude ile sürüyor")


class EnglishNamesTest(Base):
    """Phase 1 of the English names: the config block, its tiers, the vault key, the record keys, the state folder and
    the model's report line are read in their English spelling too (bin/names.py); writing stays in the write form."""

    def english_cfg(self, **block):
        cfg = {k: v for k, v in self.cfg.items() if k not in ("dis_kodlayici", "vault_ofis")}
        cfg["vault_folder"] = self.vault
        cfg["external_coder"] = {"enabled": True, "projects": ["alistirma"], "model": MODEL,
                                 "tiers": ["easy", "code"], "timeout_s": 300,
                                 "protected_paths": {"alistirma": ["kabul"]}, **block}
        return cfg

    def test_english_config_block(self):
        cfg = self.english_cfg()
        s = dis.ayarlar(cfg)
        self.assertEqual((s["projeler"], s["katmanlar"], s["zaman_asimi_s"]),
                         (["alistirma"], [names.TIER.EASY, names.TIER.CODE], 300))
        self.assertEqual(dis.pilot_projeleri(cfg), ["alistirma"])
        self.assertEqual(dis.korunan_yollar(cfg, "alistirma"), ["kabul"])
        self.assertEqual(dis.izin_reddi(cfg, "alistirma", "code"), "")  # an English tier from the caller too
        self.assertEqual(dis.izin_reddi(cfg, "alistirma", names.TIER.CODE), "")
        self.assertIn("only these tiers", dis.izin_reddi(cfg, "alistirma", "general"))
        self.assertIn("off", dis.izin_reddi(self.english_cfg(enabled=False), "alistirma", "code"))
        self.assertIsNone(dis.ayarlar(self.english_cfg(enabled=False)))

    def test_english_vault_key_still_hides_the_vault(self):
        prof = dis.sandbox_profili(self.alistirma, self.english_cfg(), os.path.join(self.base, "alan"),
                                   home=self.base)
        for hidden in (self.vault, os.path.dirname(self.vault)):
            self.assertIn(f'(deny file-read* file-write* (subpath "{hidden}"))', prof)
        with self.assertRaises(dis.Hata):
            dis.sandbox_profili(os.path.join(self.vault, "x"), self.english_cfg(), os.path.join(self.base, "a"),
                                home=self.base)

    def test_shell_denies_both_command_files(self):
        shell = dis.permissions()["permission"]["shell"]
        for pattern in ("*ofis.py*", "*office.py*"):
            self.assertEqual(shell[pattern], "deny", pattern)

    def test_english_report_line(self):
        self.assertEqual(dis.report_of("REPORT: question\nWhich?", False), (names.REPORT_KINDS.QUESTION, "Which?"))
        self.assertEqual(dis.report_of("RAPOR: done — ok", False), (names.REPORT_KINDS.DONE, "ok"))
        self.assertEqual(dis.report_of("**REPORT: stuck**\nwhy", True)[0], names.REPORT_KINDS.STUCK)
        with names.write_mode("en"):
            self.assertEqual(dis.report_of("RAPOR: bitti\nok", False), ("done", "ok"))
            self.assertEqual(dis.report_of("no line", False)[0], "stuck")

    def test_contract_in_english_names(self):
        with names.write_mode("en"):
            text = dis._named(dis._CONTRACT_TEMPLATE) + dis._named(dis._KOD_CONTRACT_TEMPLATE)
        for name in ("[Office · check failed]", "[Office · review findings]", "[Office · owner's answer]",
                     "[Office · manager's answer · ...]", "[Office · resume]", "Lessons learned",
                     "Decisions and assumptions", "office.py\n  report --kind", "REPORT: done", "REPORT: question"):
            self.assertIn(name, text)
        self.assertNotIn("<<", text)
        self.assertNotIn("RAPOR", text)  # the report head is names.VERDICTS.REPORT_HEAD too
        with names.write_mode("tr"):  # the head and kind a model may still write from an older contract
            self.assertIn("RAPOR: bitti", dis._named(dis._CONTRACT_TEMPLATE))
        self.assertEqual(dis.REPORT_LINE.search("REPORT: done\nok").group(1), "done")
        self.assertEqual(dis.report_of("RAPOR: bitti\nok", True)[0], names.REPORT_KINDS.DONE)
        self.assertEqual(dis.OPENCODE_CONTRACT, dis._named(dis._CONTRACT_TEMPLATE))  # the write form at import

    def test_english_record_keys_and_state_folder(self):
        name = "2026-11-27-100000-alistirma.md"
        session = "ofis-alistirma-20261127-100000-ab12"
        path = records.path(self.durum, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"job": name, "project": "alistirma", "session": session, "workdir": self.alistirma,
                       "external_coder": MODEL, "external_state": dis.CALISIYOR, "external_run": "1"}, f)
        self.assertTrue(dis.job_active(self.durum, name))
        run = os.path.join(self.durum, "external_coder", "2026-11-27-100000-alistirma")
        os.makedirs(run)
        self.assertEqual(dis.folder(self.durum, name), run)  # the existing English folder is read and written
        result = {"n": 1, "is": name, "tur": "done", "metin": "ok", "mesaj_id": dis._message_id(),
                  "token": {"toplam": 7}, "adim": 2, "sure_s": 3, "arac": 0, "opencode_oturum": "ses_abcdef12"}
        with open(os.path.join(run, "1.sonuc.json"), "w", encoding="utf-8") as f:
            json.dump(result, f)
        self.assertTrue(dis.kurtar(self.durum, name))  # the unapplied English-kind result is applied
        rec = records.load(self.durum, name)
        K = names.RECORD_KEYS
        self.assertEqual((rec[K.EXTERNAL_STATE], rec[K.EXTERNAL_TOKENS], rec[K.EXTERNAL_SESSION]),
                         (dis.BEKLIYOR, "7", "ses_abcdef12"))
        inbox = os.path.join(self.durum, names.STATE_DIRS.INBOX, result["mesaj_id"] + ".json")
        with open(inbox, encoding="utf-8") as f:
            report = json.load(f)
        self.assertEqual((report["tur"], report["oturum"]), (names.REPORT_KINDS.DONE, session))



class EverySpellingProtectsTest(unittest.TestCase):
    """A protection given in either spelling (or both) is merged, never dropped because the other is present."""

    def test_protected_paths_merge_over_block_and_key_spellings(self):
        cfg = {"dis_kodlayici": {"acik": True, "korunan_yollar": {"a": ["x"]}, "protected_paths": {"a": ["z"]}},
               "external_coder": {"protected_paths": {"a": ["y"]}}}
        self.assertEqual(sorted(dis.korunan_yollar(cfg, "a")), ["x", "y", "z"])

    def test_every_vault_spelling_is_hidden(self):
        values = dis._config_all({"vault_ofis": "/v1/OFIS", "vault_folder": "/v2/Office"},
                                           names.CONFIG.VAULT_FOLDER)
        self.assertEqual(sorted(values), ["/v1/OFIS", "/v2/Office"])

if __name__ == "__main__":
    unittest.main()
