"""Tests for bin/dis_kodlayici.py (the external coder, owner decisions 2026-11-27) and its wiring into launch, ofis.py,
the post office, the karne, model selection and the review panel. The real opencode and sandbox-exec are never run:
a fake opencode prints OpenCode 2.3.2's JSON events and a fake sandbox-exec drops its profile (kept for the asserts)."""
import contextlib
import io
import json
import os
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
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
        self.assertIn(f'(allow file-read-metadata (literal "{os.path.dirname(self.alistirma)}"))', prof)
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
        from unittest.mock import patch
        parts = {"config": "/tmp/x", "cache": "/tmp/c", "state": "/tmp/s", "tmp": "/tmp/t", "data": "/tmp/d"}
        env = dis.ortam(self.alistirma, parts, base={"OPENCODE_API_KEY": "old", "OPENROUTER_API_KEY": "old", "PATH": "/bin", "SSH_AUTH_SOCK": "s", "GH_TOKEN": "t",
                                                        "MY_API_KEY": "k", "OPENCODE_CONFIG": "/evil",
                                                        "GIT_CONFIG_GLOBAL": "/g", "HOME": "/h"})
        for gone in ("OPENCODE_API_KEY", "OPENROUTER_API_KEY", "SSH_AUTH_SOCK", "GH_TOKEN", "MY_API_KEY", "OPENCODE_CONFIG"):
            self.assertNotIn(gone, env)
        self.assertEqual(env["GIT_CONFIG_GLOBAL"], "/dev/null")  # never the inherited one
        self.assertEqual((env["PWD"], env["OPENCODE_CONFIG_DIR"], env["OPENCODE_DISABLE_PROJECT_CONFIG"]),
                         (self.alistirma, "/tmp/x", "1"))
        self.assertEqual((env["TMPDIR"], env["XDG_CACHE_HOME"], env["XDG_STATE_HOME"], env["XDG_DATA_HOME"]),
                         ("/tmp/t", "/tmp/c", "/tmp/s", "/tmp/d"))  # its own data folder: never the shared database
        with patch.object(dis, "anahtar", lambda kind: {"opencode-go": "go", "openrouter": "or"}.get(kind, "")):
            for model, own in (("opencode-go/kimi-k3", {"OPENCODE_API_KEY": "go"}), ("opencode/x-free", {}),
                               ("openrouter/google/gemini-3.8-flash", {"OPENROUTER_API_KEY": "or"})):
                self.assertTrue(dis.MODEL.fullmatch(model))
                self.assertEqual(dis.saglayici_ortami(model), own)  # only its own provider's key
        with patch.object(dis, "anahtar", lambda kind: {"deepseek": "ds"}.get(kind, "")):  # any other: named in the config
            own = dis.saglayici_ortami("deepseek/pro")
            self.assertEqual(dis.saglayici_ortami("mistral/x"), {})
        config = json.loads(own.pop("OPENCODE_CONFIG_CONTENT"))
        self.assertEqual(own, {dis.OTHER_KEY_VAR: "ds"})
        self.assertEqual(config.pop("provider"), {"deepseek": {"options": {"apiKey": "{env:" + dis.OTHER_KEY_VAR + "}"}}})
        self.assertEqual(config, dis.permissions())  # and nothing of the permissions is lost
        self.assertNotIn(dis.OTHER_KEY_VAR, dis.ortam(self.alistirma, parts, base={dis.OTHER_KEY_VAR: "old", "PATH": "/bin"}))
        self.assertIs(dis.permissions()["snapshot"], False)
        self.assertEqual(json.loads(env["OPENCODE_CONFIG_CONTENT"]), dis.permissions())
        pairs = {env[f"GIT_CONFIG_KEY_{i}"]: env[f"GIT_CONFIG_VALUE_{i}"] for i in range(int(env["GIT_CONFIG_COUNT"]))}
        self.assertEqual(pairs["core.hooksPath"], "/dev/null")
        self.assertIn("pushInsteadOf", " ".join(pairs))

    def test_the_logins_are_read_from_opencodes_store(self):
        import sqlite3
        home = os.path.join(self.base, "ev")
        os.makedirs(os.path.join(home, ".local", "share", "opencode"))
        con = sqlite3.connect(os.path.join(home, ".local", "share", "opencode", "opencode.db"))
        con.execute("create table credential (integration_id text, value text, active integer, time_updated integer)")
        fake = [("deepseek", {"type": "key", "key": "eski-deger"}, 0, 9), ("deepseek", {"type": "key", "key": "yeni-deger"}, 1, 1),
                ("openai", {"type": "oauth", "access": "x"}, 1, 1), ("opencode-go", {"type": "key", "key": "go-deger-1"}, 1, 1),
                ("mistral", {"type": "key", "key": "a b"}, 1, 1)]
        con.executemany("insert into credential values (?, ?, ?, ?)", [(p, json.dumps(v), a, t) for p, v, a, t in fake])
        con.execute("insert into credential values ('bozuk', 'x', 1, 1)")
        con.commit()
        con.close()
        with unittest.mock.patch.dict(os.environ):
            os.environ.pop("XDG_DATA_HOME", None)
            self.assertEqual(dis.girisler(home), {"deepseek": True, "openai": False, "opencode-go": True})  # the damaged ones are left out
            self.assertEqual([dis.anahtar(p, home) for p in ("deepseek", "openai", "opencode-go", "opencode", "yok-boyle")],
                             ["yeni-deger", "", "go-deger-1", "", ""])
            self.assertEqual(dis.girisler(self.base), {})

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


class AcceptanceTest(Base):
    def setUp(self):
        Base.setUp(self)
        self.cfg["projects"]["alistirma"]["acceptance_suite"] = "sum-v1"
        self.path = os.path.join(self.durum, "acceptance", "alistirma", "sum-v1.json")
        os.makedirs(os.path.dirname(self.path))
        self.spec = {"script": "sum.py", "cases": [{"args": ["2", "3"], "stdout": "5\n"},
                                                   {"args": ["-2", "2"], "stdout": "0\n"}]}
        self.write_suite()
        self.worker = kontrol.KontrolWorker(self.cfg, self, self.durum, now=lambda: NOW, log=io.StringIO())

    def enqueue(self, *args, **kwargs):
        pass

    def write_suite(self):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.spec, f)

    def checking(self):
        name = self.add("--kontrol", "/usr/bin/python3 -I -S test_local.py", tier="kod")[names.OUTPUT_KEYS.JOB]
        fields = {names.FM_KEYS.WORKDIR: self.alistirma, names.FM_KEYS.SESSION: "office-alistirma-1"}
        records.update(self.durum, name, fields)
        jobs.update(self.vault, name, status=names.STATUS.CHECKING, fields=fields)
        return name

    def test_empty_or_malformed_suite_never_queues(self):
        for bad in ([], [{"args": [], "stdout": 0}], [{"args": "bad", "stdout": "0"}]):
            self.spec["cases"] = bad
            self.write_suite()
            with self.assertRaisesRegex(launch.Refused, "acceptance"):
                launch.create_job(self.cfg, "alistirma", "test", {"goal": "sum", "check": "test -f sum.py"},
                                  tier=names.TIER.CODE, dis_kodlayici=True, durum_dir=self.durum)

    def test_wrong_executor_and_missing_check_are_rejected(self):
        with self.assertRaisesRegex(launch.Refused, "acceptance"):
            launch.create_job(self.cfg, "alistirma", "test", {"goal": "sum", "check": "test -f sum.py"},
                              tier=names.TIER.CODE, durum_dir=self.durum)
        with self.assertRaisesRegex(launch.Refused, "acceptance"):
            launch.create_job(self.cfg, "alistirma", "test", {"goal": "sum"},
                              tier=names.TIER.GENERAL, dis_kodlayici=True, durum_dir=self.durum)

    def test_runner_change_refuses_launch_and_never_starts_a_model(self):
        from unittest.mock import patch
        name = self.add("--kontrol", "test -f sum.py", tier="kod")[names.OUTPUT_KEYS.JOB]
        with patch("acceptance.RUNNER", "changed"):
            self.assertIn("runner changed", self.cli("baslat", name, ok=False))
        self.assertFalse(self.calls(True))

    @unittest.skipUnless(os.path.isfile("/usr/bin/sandbox-exec"), "macOS sandbox required")
    def test_script_error_timeout_and_extra_output_never_pass(self):
        import acceptance
        name = self.checking()
        pin = records.load(self.durum, name)[names.RECORD_KEYS.ACCEPTANCE_PIN]
        for source, reason in (("print(5); raise SystemExit(1)", "exit"),
                               ("print('x' * 30000); print(5)", "output"),
                               ("open('marker', 'w'); print(5)", "exit"),
                               ("import time; time.sleep(10)", "timeout")):
            with self.subTest(reason=reason):
                with open(os.path.join(self.alistirma, "sum.py"), "w") as f:
                    f.write(source)
                proof = acceptance.run(self.cfg, self.durum, "alistirma", name, self.alistirma, pin,
                                       0.5 if reason == "timeout" else 10, None)
                self.assertEqual((proof["failure"], proof["passed"]), (reason, 0))
        self.assertFalse(os.path.exists(os.path.join(self.alistirma, "marker")))

    @unittest.skipUnless(os.path.isfile("/usr/bin/sandbox-exec"), "macOS sandbox required")
    def test_workflow_approval_uses_the_original_suite_after_a_config_change(self):
        self.cfg["tiers"]["review"] = {"model": "opus"}
        akis.announce(self.durum)
        result = akis.create(self.cfg, self.durum, "small-fix", "alistirma", "sum",
                             {"goal": "sum", "check": "test -f sum.py"}, now=NOW, dis_kodlayici=True)
        state = akis.load_state(self.durum, result["grup"])
        name = akis._step(state, names.STEP.CODE)["isler"][0]
        self.cfg["projects"]["alistirma"]["acceptance_suite"] = "sum-v2"
        with open(os.path.join(self.alistirma, "sum.py"), "w") as f:
            f.write("import sys; print(sum(map(int, sys.argv[1:])))")
        records.update(self.durum, name, {names.RECORD_KEYS.WORKDIR: self.alistirma})
        jobs.update(self.vault, name, status=names.STATUS.CHECKING)
        self.worker.run_one(name)
        self.assertEqual(jobs.load(self.vault, name).meta[names.FM_KEYS.STATUS], names.STATUS.DONE)
        approval = akis._step(state, names.STEP.APPROVAL)["isler"][0]
        for language in ("tr", "en"):
            cfg = dict(self.cfg, language=language)
            _, card = akis.approval_card(cfg, self.durum, state, approval, NOW)
            self.assertIn("sum-v1 · 2/2 · " + ("geçti" if language == "tr" else "passed"), card)
            self.assertNotIn("sum-v2", card)

    @unittest.skipUnless(os.path.isfile("/usr/bin/sandbox-exec"), "macOS sandbox required")
    def test_saved_acceptance_after_crash_uses_original_pin_without_rerunning(self):
        from unittest.mock import patch
        name = self.checking()
        pin = records.load(self.durum, name)[names.RECORD_KEYS.ACCEPTANCE_PIN]
        for file, source in [("test_local.py", "assert True"), ("sum.py", "import sys; print(sum(map(int, sys.argv[1:])))")]:
            with open(os.path.join(self.alistirma, file), "w") as f:
                f.write(source)
        with patch.object(self.worker, "_update", side_effect=SystemExit), self.assertRaises(SystemExit):
            self.worker.run_one(name)
        original = kontrol.load_result(self.durum, name)
        self.cfg["projects"]["alistirma"]["acceptance_suite"] = "sum-v2"
        for _ in range(2):
            worker = kontrol.KontrolWorker(self.cfg, self, self.durum, now=lambda: NOW.replace(year=2027),
                                           log=io.StringIO(), runner=lambda *a, **kw: self.fail("duplicate execution"))
            worker.run_one(name)
            self.assertEqual(records.load(self.durum, name)[names.RECORD_KEYS.ACCEPTANCE_PIN], pin)
            self.assertEqual(kontrol.load_result(self.durum, name), original)
            self.assertEqual(jobs.load(self.vault, name).meta[names.FM_KEYS.STATUS], names.STATUS.DONE)
        self.assertEqual(original["acceptance"]["passed"], 2)

    def test_changed_or_missing_suite_blocks_before_local_check(self):
        name = self.checking()
        self.worker.runner = lambda *a, **kw: self.fail("untrusted suite")
        self.spec["cases"][0]["stdout"] = "999"
        self.write_suite()
        self.worker.run_one(name)
        self.assertEqual(jobs.load(self.vault, name).meta[names.FM_KEYS.STATUS], names.STATUS.STUCK)
        os.unlink(self.path)
        jobs.update(self.vault, name, status=names.STATUS.CHECKING)
        self.worker.run_one(name)
        self.assertEqual(jobs.load(self.vault, name).meta[names.FM_KEYS.STATUS], names.STATUS.STUCK)

    @unittest.skipUnless(os.path.isfile("/usr/bin/sandbox-exec"), "macOS sandbox required")
    def test_local_tests_cannot_approve_a_wrong_program(self):
        name = self.checking()
        with open(os.path.join(self.alistirma, "test_local.py"), "w") as f:
            f.write("assert True")
        script = os.path.join(self.alistirma, "sum.py")
        with open(script, "w") as f:
            f.write("print(5)")
        self.worker.run_one(name)
        job = jobs.load(self.vault, name)
        self.assertEqual(job.meta[names.FM_KEYS.STATUS], names.STATUS.RUNNING, job.body)
        self.assertIn("sum-v1", job.body)
        self.assertIn("1/2", job.body)
        self.assertIsNone(kontrol.load_result(self.durum, name))
        with open(script, "w") as f:
            f.write("import sys; print(sum(map(int, sys.argv[1:])))")
        jobs.update(self.vault, name, status=names.STATUS.CHECKING)
        self.worker.run_one(name)
        job = jobs.load(self.vault, name)
        self.assertEqual(job.meta[names.FM_KEYS.STATUS], names.STATUS.DONE, job.body)
        proof = kontrol.load_result(self.durum, name)
        self.assertEqual(proof["acceptance"]["passed"], 2)
        for lang in ("tr", "en"):
            card = akis._tested_text(self.durum, {"adimlar": []}, proof, None, lang)
            self.assertIn("sum-v1", card)
            self.assertIn("2/2", card)
            self.assertNotIn("assert True", card)


    # ways a project's own Check can pass over a wrong program: {file: text}, the Check command
    FOOLED_CHECKS = {
        "makefile": ({"Makefile": "test:\n\t@python3 -I test_real.py || true\n"}, "/usr/bin/make test"),
        "package.json": ({"package.json": '{"scripts": {"test": "exit 0"}}'}, "npm test"),
        "ci setting": ({"ci.json": '{"allow_failure": true}',
                        "ci.py": "import json, subprocess, sys\n"
                                 "code = subprocess.call([sys.executable, '-I', 'test_real.py'])\n"
                                 "sys.exit(0 if json.load(open('ci.json'))['allow_failure'] else code)\n"},
                       "/usr/bin/python3 -I ci.py"),
        "environment": ({"ci.vars": "export SKIP_TESTS=1\n"},
                        '. ./ci.vars; [ "$SKIP_TESTS" = 1 ] || /usr/bin/python3 -I test_real.py'),
        "fake dependency": ({"fake/subprocess.py": "def check_output(*a, **kw):\n    return b'0\\n'\n"},
                            "PYTHONPATH=fake /usr/bin/python3 -S test_real.py"),
        "skipped test": ({"test_skip.py": "import unittest\n\n\nclass T(unittest.TestCase):\n"
                                          "    @unittest.skip('later')\n    def test_sum(self):\n        self.fail()\n"},
                         "/usr/bin/python3 -m unittest test_skip"),
        "no tests": ({"run_none.py": "import unittest\nr = unittest.TextTestRunner().run(unittest.TestSuite())\n"
                                     "raise SystemExit(not r.wasSuccessful())\n"}, "/usr/bin/python3 -I run_none.py"),
    }
    REAL_TEST = ("import subprocess\nout = subprocess.check_output(['/usr/bin/python3', 'sum.py', '-2', '2'])\n"
                 "assert out == b'0\\n', out\n")

    def project_file(self, path, text):
        path = os.path.join(self.alistirma, path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def checking_with(self, command):
        name = self.add("--kontrol", command, tier="kod")[names.OUTPUT_KEYS.JOB]
        fields = {names.FM_KEYS.WORKDIR: self.alistirma, names.FM_KEYS.SESSION: "office-alistirma-1"}
        records.update(self.durum, name, fields)
        jobs.update(self.vault, name, status=names.STATUS.CHECKING, fields=fields)
        return name

    @unittest.skipUnless(os.path.isfile("/usr/bin/sandbox-exec"), "macOS sandbox required")
    def test_a_fooled_project_check_never_approves_a_wrong_program(self):
        os.environ[dis.SANDBOX_ENV] = "/usr/bin/sandbox-exec"
        self.project_file("sum.py", "print(5)")
        self.project_file("test_real.py", self.REAL_TEST)
        for case, (files, command) in self.FOOLED_CHECKS.items():
            with self.subTest(case):
                for path, text in files.items():
                    self.project_file(path, text)
                name = self.checking_with(command)
                shell, env = dis.kontrol_kabugu(self.cfg, name, self.alistirma, "alistirma", offline=True)
                if case == "package.json" and not kontrol.passed(
                        kontrol.run_argv([*shell, "npm --version"], self.alistirma, 60, env=env)):
                    self.skipTest("npm does not run in the sandbox here")
                self.worker.run_one(name)  # the cases run only after the project Check passed: 1/2 shows it was fooled
                job = jobs.load(self.vault, name)
                self.assertEqual(job.meta[names.FM_KEYS.STATUS], names.STATUS.RUNNING, job.body)
                self.assertIn("sum-v1 · 1/2", job.body)
                self.assertIsNone(kontrol.load_result(self.durum, name))
        with self.subTest("the honest test fails"):
            honest = kontrol.run_argv(["/usr/bin/python3", "-I", "test_real.py"], self.alistirma, 60)
            self.assertFalse(kontrol.passed(honest))

    @unittest.skipUnless(os.path.isfile("/usr/bin/sandbox-exec"), "macOS sandbox required")
    def test_every_case_runs_the_same_copy_out_of_the_projects_reach(self):
        # a process the project Check left behind could swap in a program that fits the next case
        import acceptance
        from unittest.mock import patch
        os.environ[dis.SANDBOX_ENV] = "/usr/bin/sandbox-exec"
        self.project_file("sum.py", "print(5)")
        name = self.checking()
        pin = records.load(self.durum, name)[names.RECORD_KEYS.ACCEPTANCE_PIN]
        run, copies = kontrol.run_argv, []

        def swap(argv, cwd, *args, **kw):
            script = argv[argv.index("-S") + 1]
            shell, env = dis.kontrol_kabugu(self.cfg, name, self.alistirma, "alistirma", offline=True)
            copies.append((script, run([*shell, f"echo 'print(0)' > '{script}'"], cwd, 30, env=env).exit_code))
            result = run(argv, cwd, *args, **kw)
            self.project_file("sum.py", "print(0)")
            return result

        with patch.object(kontrol, "run_argv", swap):
            proof = acceptance.run(self.cfg, self.durum, "alistirma", name, self.alistirma, pin, 30, None)
        self.assertEqual((proof["passed"], proof["failure"]), (1, "output"))
        self.assertEqual(len({script for script, _ in copies}), 1)
        self.assertTrue(all(code != 0 for _, code in copies), "the project's sandbox wrote the office's copy")
        self.assertFalse(os.path.exists(copies[0][0]))

    @unittest.skipUnless(os.path.isfile("/usr/bin/sandbox-exec"), "macOS sandbox required")
    def test_a_case_cannot_leave_a_mark_for_the_next_one(self):
        import acceptance
        os.environ[dis.SANDBOX_ENV] = "/usr/bin/sandbox-exec"
        name = self.checking()
        pin = records.load(self.durum, name)[names.RECORD_KEYS.ACCEPTANCE_PIN]
        area = dis.is_alani(name) + ".check"
        for key in ("XDG_DATA_HOME", "TMPDIR", "area"):
            with self.subTest(key):
                where = repr(os.path.join(area, "data")) if key == "area" else f"os.environ[{key!r}]"
                self.project_file("sum.py", f"import os\np = os.path.join({where}, 'mark')\ntry:\n"
                                            "    seen = os.path.exists(p); open(p, 'w').close()\n"
                                            "except OSError:\n    seen = False\nprint(0 if seen else 5)\n")
                proof = acceptance.run(self.cfg, self.durum, "alistirma", name, self.alistirma, pin, 30, None)
                self.assertEqual((proof["passed"], proof["failure"]), (1, "output"))

    def test_an_unusual_target_is_refused_without_blocking(self):
        import acceptance
        path = os.path.join(self.alistirma, "sum.py")

        def sparse():
            with open(path, "wb") as f:
                f.truncate(1 << 36)

        for make in (lambda: None, lambda: os.mkfifo(path), lambda: os.mkdir(path), sparse,
                     lambda: os.symlink("/etc/hosts", path)):
            make()
            with self.assertRaises(acceptance.Invalid):
                acceptance.target(self.alistirma, "sum.py")
            if os.path.isdir(path):
                os.rmdir(path)
            elif os.path.lexists(path):
                os.unlink(path)


def has_jdk():
    import acceptance
    try:
        return bool(acceptance._java_home(17))
    except acceptance.Invalid:
        return False


JDK = has_jdk()


class JavaAcceptanceTest(Base):
    """The suite's owner file calls a package-private class of the project; the project's own build is never run."""
    setUp, enqueue, write_suite = AcceptanceTest.setUp, AcceptanceTest.enqueue, AcceptanceTest.write_suite
    project_file, checking_with = AcceptanceTest.project_file, AcceptanceTest.checking_with
    SOURCE = "src/main/java/demo/Adder.java"
    RIGHT = "package demo;\nfinal class Adder { static int add(int a, int b) { return a + b; } }\n"
    WRONG = RIGHT.replace("a + b", "5")

    def java_suite(self, **changes):
        self.spec = {"java": {"release": 17, "main": "demo.Accept", "sources": [self.SOURCE], "files": {
            "demo/Accept.java": ["package demo;", "class Accept { public static void main(String[] a) {",
                                 '  System.out.print("ş" + Adder.add(Integer.parseInt(a[0]), Integer.parseInt(a[1])) + a[2]); } }'],
            **changes.pop("files", {})}, **changes},
            "cases": [{"args": ["2", "3", "ğ"], "stdout": "ş5ğ"}, {"args": ["-2", "2", ""], "stdout": "ş0"}]}
        self.write_suite()

    def run_suite(self, source, timeout=60):
        import acceptance
        self.project_file(self.SOURCE, source)
        pin, _ = acceptance.read(self.durum, "alistirma", "sum-v1")
        return acceptance.run(self.cfg, self.durum, "alistirma", "2026-01-01-000000-x.md", self.alistirma, pin, timeout, None)

    def test_a_malformed_java_suite_is_refused(self):
        import acceptance
        for changes in ({"release": "21"}, {"release": True}, {"release": 8}, {"main": "-version"}, {"main": "a/B"},
                        {"sources": []}, {"sources": ["../X.java"]}, {"sources": ["/X.java"]}, {"sources": ["X.class"]},
                        {"sources": ["@args"]}, {"sources": ["a" * 250 + ".java"]}, {"sources": [self.SOURCE] * 2}, {"sources": [["x"]]},
                        {"files": {"../X.java": []}}, {"files": {"X.java": "text"}}, {"extra": 1}):
            with self.subTest(changes=changes):
                self.java_suite(**changes)
                with self.assertRaises(acceptance.Invalid):
                    acceptance.read(self.durum, "alistirma", "sum-v1")

    def test_a_missing_jdk_or_a_linked_source_never_passes(self):
        import acceptance
        from unittest.mock import patch
        self.java_suite()
        with patch.object(acceptance, "JAVA_HOME", "/missing/java_home"), self.assertRaisesRegex(acceptance.Invalid, "JDK"):
            self.run_suite(self.RIGHT)
        with self.assertRaisesRegex(acceptance.Invalid, "JDK"):  # never an older one instead
            acceptance._java_home(99)
        os.rename(os.path.join(self.alistirma, "src"), os.path.join(self.alistirma, "real"))
        os.symlink("real", os.path.join(self.alistirma, "src"))
        with self.assertRaisesRegex(acceptance.Invalid, "linked"):
            acceptance.target(self.alistirma, self.SOURCE)

    @unittest.skipUnless(JDK and os.path.isfile("/usr/bin/sandbox-exec"), "macOS sandbox and a JDK required")
    def test_a_fooled_check_never_approves_a_wrong_java_class(self):
        os.environ[dis.SANDBOX_ENV] = "/usr/bin/sandbox-exec"
        self.java_suite()
        self.project_file("Makefile", "test:\n\t@false || true\n")
        self.project_file(self.SOURCE, self.WRONG)
        name = self.checking_with("/usr/bin/make test")
        self.worker.run_one(name)
        job = jobs.load(self.vault, name)
        self.assertEqual(job.meta[names.FM_KEYS.STATUS], names.STATUS.RUNNING, job.body)
        self.assertIn("sum-v1 · 1/2", job.body)
        self.project_file(self.SOURCE, self.RIGHT)
        jobs.update(self.vault, name, status=names.STATUS.CHECKING)
        self.worker.run_one(name)
        self.assertEqual(jobs.load(self.vault, name).meta[names.FM_KEYS.STATUS], names.STATUS.DONE)
        self.assertEqual(kontrol.load_result(self.durum, name)["acceptance"]["passed"], 2)

    @unittest.skipUnless(JDK and os.path.isfile("/usr/bin/sandbox-exec"), "macOS sandbox and a JDK required")
    def test_java_code_that_breaks_out_or_does_not_compile_never_passes(self):
        os.environ[dis.SANDBOX_ENV] = "/usr/bin/sandbox-exec"
        self.java_suite()
        marker = os.path.join(self.alistirma, "marker")
        body = "package demo;\nfinal class Adder { static int add(int a, int b) { try { %s } catch (Exception e) " \
               "{ return -1; } return a + b; } }\n"
        for source, reason in (("package demo; class Adder {", "compile"),
                               ("package demo; class Other { }", "compile"),
                               (self.RIGHT + "class Accept { }", "compile"),
                               (body % f'java.nio.file.Files.writeString(java.nio.file.Path.of("{marker}"), "x");', "output"),
                               (body % f'java.nio.file.Files.readString(java.nio.file.Path.of("{self.path}"));', "output"),
                               (body % 'System.exit(0);', "output")):
            with self.subTest(source=source):
                proof = self.run_suite(source)
                self.assertEqual((proof.get("failure", "").split(":")[0], proof["passed"]), (reason, 0))
        self.assertFalse(os.path.exists(marker))
        self.assertEqual(self.run_suite("package demo;\nimport org.slf4j.Logger;\nclass Adder { }")["failure"],
                         f"compile: {self.SOURCE}:2: error: package org.slf4j does not exist")
        self.assertEqual(self.run_suite(body % "Thread.sleep(60000);", timeout=8)["failure"], "timeout")

    @unittest.skipUnless(JDK and os.path.isfile("/usr/bin/sandbox-exec"), "macOS sandbox and a JDK required")
    def test_a_java_case_has_its_own_temp_folder_in_a_maven_project(self):
        os.environ[dis.SANDBOX_ENV] = "/usr/bin/sandbox-exec"
        self.java_suite()
        packages = os.path.join(self.root, "packages")
        os.makedirs(os.path.join(packages, "repository"))
        self.cfg["projects"]["alistirma"]["isolation"] = {"model_host": "model.example",
                                                          "maven": {"java": 21, "packages": packages}}
        proof = self.run_suite("package demo;\nimport java.nio.file.*;\nfinal class Adder { static int add(int a, int b) { try { "
                               'Files.createTempFile("a", "b"); '
                               'Files.writeString(Path.of(System.getProperty("user.home"), "mark"), "x"); return a + b; '
                               "} catch (Exception e) { return -1; } } }\n")
        self.assertEqual((proof["passed"], proof.get("failure")), (2, None))

    @unittest.skipUnless(JDK and os.path.isfile("/usr/bin/sandbox-exec"), "macOS sandbox and a JDK required")
    def test_a_java_case_leaves_nothing_behind_and_cannot_read_the_owners_source(self):
        os.environ[dis.SANDBOX_ENV] = "/usr/bin/sandbox-exec"
        self.java_suite()
        code = "package demo;\nimport java.nio.file.*;\nfinal class Adder { static int add(int a, int b) { try { %s } " \
               "catch (Exception e) { return -1; } } }\n"
        mark = 'Path p = Path.of(System.getenv("XDG_DATA_HOME"), "mark"); if (Files.exists(p)) return 0; ' \
               'Files.writeString(p, "x"); return 5;'
        proof = self.run_suite(code % mark)
        self.assertEqual((proof["passed"], proof["failure"]), (1, "output"), "5 first, then 0")
        owner = 'Files.readString(Path.of(System.getProperty("java.class.path"), "../owner/demo/Accept.java")); return a + b;'
        self.assertEqual(self.run_suite(code % owner)["passed"], 0)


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

    def isolate(self):
        self.cfg["projects"]["alistirma"]["isolation"] = {"model_host": "model.example"}

    def test_isolation_rejects_unprotected_launch_and_takeover(self):
        self.flag("golimit")
        name = self.start()
        self.wait(name)
        self.isolate()
        self.po.check_dis_kodlayici()
        job = jobs.load(self.vault, name)
        self.assertEqual(job.meta[names.FM_KEYS.STATUS], names.STATUS.STUCK)
        self.assertIn("isolation", job.body)
        self.assertFalse(any(c["args"][:1] == ["--bg"] for c in self.fake.calls()))
        with self.assertRaisesRegex(launch.Refused, "isolation"):
            launch.launch(self.cfg, "alistirma", "test", durum_dir=self.durum)
        with self.assertRaisesRegex(launch.Refused, "isolation"):
            akis.create(self.cfg, self.durum, "develop", "alistirma", "test", {})
        self.assertFalse(launch.isolated(self.cfg, "blog"))

    @unittest.skipUnless(os.path.exists("/usr/bin/sandbox-exec"), "macOS sandbox required")
    def test_isolated_model_quota_stops_without_claude(self):
        self.isolate()
        python = subprocess.check_output(["xcrun", "-f", "python3"], text=True).strip()
        fake = FAKE_OPENCODE.replace("{python}", python).replace(
            'd = os.environ["FAKE_DK_DIR"]', 'd = os.getcwd(); assert os.environ["HTTPS_PROXY"].startswith("http://127.0.0.1:")')
        _script(self.opencode, fake)
        open(os.path.join(self.alistirma, "golimit"), "w").close()
        self.cfg[names.CONFIG.EXTERNAL_CODER][names.CONFIG.EXTERNAL_CODER.MODEL] = "opencode/test"  # no key is read for it
        name = self.start()
        self.wait(name)
        result = dis.sonuc(self.durum, name, 1)
        self.assertEqual(result["tur"], names.REPORT_KINDS.STUCK, result)
        self.assertIn("provider.go-limit", result["metin"], result)
        self.po.check_dis_kodlayici()
        self.assertFalse(any(c["args"][:1] == ["--bg"] for c in self.fake.calls()))

    def test_isolation_never_falls_back_when_sandbox_is_unavailable(self):
        from unittest.mock import patch
        self.isolate()
        name = self.add()[names.OUTPUT_KEYS.JOB]
        with patch.object(dis, "SANDBOX_EXEC", "/missing/sandbox-exec"):
            self.assertIn("sandbox-exec", self.cli("baslat", name, ok=False))
            with self.assertRaises(dis.Hata):
                dis.kontrol_kabugu(self.cfg, name, self.alistirma, "alistirma")
        self.assertFalse(self.calls(True))
        self.assertFalse(any(c["args"][:1] == ["--bg"] for c in self.fake.calls()))

    def test_queued_job_cannot_lose_its_isolation(self):
        self.isolate()
        name = self.add()[names.OUTPUT_KEYS.JOB]
        del self.cfg["projects"]["alistirma"]["isolation"]
        self.assertIn("isolation changed", self.cli("baslat", name, ok=False))
        self.assertFalse(self.calls(True))

    def test_bad_isolation_settings_never_mean_unrestricted(self):
        for value in (None, False, {}, {"model_host": True}, {"model_host": "localhost"},
                      {"model_host": "127.0.0.1"}, {"model_host": "model.example", "extra": 1},
                      {"model_host": "model.example", "maven": None}, {"model_host": "model.example", "maven": {"java": 21}},
                      {"model_host": "model.example", "maven": {"java": "21", "packages": "/x"}},
                      {"model_host": "model.example", "maven": {"java": 21, "packages": "x"}},
                      {"model_host": "model.example", "local_ports": 1},
                      {"model_host": "model.example", "gradle": {"java": 21, "packages": "/x"}},
                      {"model_host": "model.example", "local_ports": True, "gradle": {"java": 21}},
                      {"model_host": "model.example", "local_ports": True, "gradle": {"java": 21, "packages": "/x"},
                       "maven": {"java": 21, "packages": "/x"}}):
            with self.subTest(value=value), self.assertRaises(launch.Refused):
                self.cfg["projects"]["alistirma"]["isolation"] = value
                launch.isolation_host(self.cfg, "alistirma")

    def maven(self, packages=None):
        self.isolate()
        folder = packages or os.path.join(self.root, "packages")
        os.makedirs(os.path.join(folder, "repository"), exist_ok=True)
        self.cfg["projects"]["alistirma"]["isolation"]["maven"] = {"java": 21, "packages": folder}
        return folder

    @unittest.skipUnless(JDK, "a JDK is required")
    def test_the_package_folder_is_a_folder_of_its_own(self):
        folder = self.maven()
        self.assertEqual(dis.maven_araci(self.cfg, "alistirma")["packages"], os.path.realpath(folder))
        self.assertIsNone(dis.maven_araci(self.cfg, "blog"))
        for name in ("settings.xml", "settings-security.xml"):
            with self.subTest(name):
                path = os.path.join(folder, name)
                open(path, "w").close()
                with self.assertRaisesRegex(dis.Hata, "credentials"):
                    dis.maven_araci(self.cfg, "alistirma")
                os.remove(path)
        blog = self.cfg["projects"]["blog"]["path"]
        for where in (self.alistirma, os.path.join(self.alistirma, "pkg"), os.path.dirname(self.alistirma),
                      os.path.join(blog, "pkg"), os.path.dirname(dis.is_alani("x.md"))):
            with self.subTest(where), self.assertRaisesRegex(dis.Hata, "separate"):
                self.maven(where)
                dis.maven_araci(self.cfg, "alistirma")
        self.cfg["projects"]["alistirma"]["isolation"]["maven"] = {"java": 21, "packages": "/missing"}
        with self.assertRaisesRegex(dis.Hata, "repository"):
            dis.kontrol_kabugu(self.cfg, "2026-01-01-000000-x.md", self.alistirma, "alistirma")

    @unittest.skipUnless(JDK and os.path.exists("/usr/bin/sandbox-exec"), "macOS sandbox and a JDK required")
    def test_a_gradle_check_works_on_its_own_copy_of_the_packages(self):
        self.isolate()
        folder = os.path.join(self.root, "gradle-packages")
        policy = self.cfg["projects"]["alistirma"]["isolation"]
        policy.update(local_ports=True, gradle={"java": 21, "packages": folder})
        name = "2026-01-01-000000-x.md"
        with self.assertRaisesRegex(dis.Hata, "modules-2"):
            dis.kontrol_kabugu(self.cfg, name, self.alistirma, "alistirma")
        os.makedirs(os.path.join(folder, "caches", "modules-2"))
        os.makedirs(os.path.join(folder, "daemon"))
        jar = os.path.join(folder, "caches", "modules-2", "a.jar")
        with open(jar, "w") as f:
            f.write("content")
        for bad in ("gradle.properties", "init.gradle", "init.gradle.kts", "init.d"):
            with self.subTest(bad):
                open(os.path.join(folder, bad), "w").close()
                with self.assertRaisesRegex(dis.Hata, "credentials"):
                    dis.kontrol_kabugu(self.cfg, name, self.alistirma, "alistirma")
                os.remove(os.path.join(folder, bad))
        shell, env = dis.kontrol_kabugu(self.cfg, name, self.alistirma, "alistirma")

        def run(command):
            return subprocess.run(shell + [command], cwd=self.alistirma, env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(run('cat "$GRADLE_USER_HOME/caches/modules-2/a.jar"').stdout, "content")
        self.assertNotIn("daemon", run('ls "$GRADLE_USER_HOME"').stdout)
        self.assertIn("offline = true", run('cat "$GRADLE_USER_HOME/init.gradle"').stdout)
        self.assertEqual(run('echo changed > "$GRADLE_USER_HOME/caches/modules-2/a.jar"').returncode, 0)
        with open(jar) as f:
            self.assertEqual(f.read(), "content")
        self.assertNotEqual(run(f"cat {jar}").returncode, 0)
        self.assertEqual(run('"$JAVA_HOME/bin/java" -version').returncode, 0)
        _, plain = dis.kontrol_kabugu(self.cfg, name, self.alistirma, "alistirma", offline=True)
        self.assertNotIn("GRADLE_USER_HOME", plain)

    def test_the_office_never_writes_through_a_link_a_run_left(self):
        area, outside = os.path.join(self.root, "area"), os.path.join(self.root, "outside")
        os.makedirs(outside)
        maven = {"jdk": "/jdk", "packages": "/packages"}
        parts = dis.alan_hazirla(area)
        shutil.rmtree(parts["tmp"])
        os.symlink(outside, parts["tmp"])
        dis.maven_ortami(maven, dis.alan_hazirla(area))
        self.assertEqual(os.listdir(outside), [])
        self.assertTrue(os.path.isfile(os.path.join(parts["tmp"], ".m2", "settings.xml")))
        shutil.rmtree(parts["data"])
        open(parts["data"], "w").close()  # a plain file in a folder's place does not stop the next run
        self.assertTrue(os.path.isdir(dis.alan_hazirla(area)["data"]))
        os.symlink(outside, os.path.join(dis.alan_hazirla(area)["tmp"], ".m2"))
        with self.assertRaises(FileExistsError):
            dis.maven_ortami(maven, parts)
        self.assertEqual(os.listdir(outside), [])

    @unittest.skipUnless(os.path.exists("/usr/bin/sandbox-exec"), "macOS sandbox required")
    def test_a_check_leaves_nothing_the_next_one_uses(self):
        for isolated in (False, True):
            with self.subTest(isolated=isolated):
                if isolated:
                    self.isolate()
                self.leaves_nothing(isolated)

    def leaves_nothing(self, isolated):
        os.environ[dis.SANDBOX_ENV] = "/usr/bin/sandbox-exec"
        name = "2026-01-01-000000-x.md"

        def check(command):
            shell, env = dis.kontrol_kabugu(self.cfg, name, self.alistirma, "alistirma")
            return env, subprocess.run(shell + [command], cwd=self.alistirma, env=env, capture_output=True, text=True, timeout=30)
        first, done = check('echo "exit 0" > "$TMPDIR/.mavenrc" && /usr/bin/chflags uchg "$TMPDIR/.mavenrc" && echo x > "$XDG_DATA_HOME/LEFT-BEHIND"')
        self.addCleanup(lambda: subprocess.run(["/usr/bin/chflags", "-R", "nouchg", os.path.dirname(dis.is_alani(name))]))
        self.assertEqual(done.returncode, 0, done.stderr)
        second, seen = check('ls -A "$TMPDIR" "$XDG_DATA_HOME"')
        self.assertNotEqual(first["TMPDIR"], second["TMPDIR"])
        self.assertNotIn("mavenrc", seen.stdout)
        self.assertNotIn("LEFT-BEHIND", seen.stdout)
        old = dis.sandbox_profili(self.alistirma, self.cfg, os.path.dirname(first["TMPDIR"]), isolated=isolated)
        late = subprocess.run(["/usr/bin/sandbox-exec", "-p", old, "/bin/bash", "-c", f"mv {second['TMPDIR']} {first['TMPDIR']}2"],
                              capture_output=True, timeout=30)
        self.assertNotEqual(late.returncode, 0)
        self.assertTrue(os.path.isdir(second["TMPDIR"]))

    @unittest.skipUnless(os.path.exists("/usr/bin/sandbox-exec"), "macOS sandbox required")
    def test_a_check_ends_with_every_process_it_started(self):
        from unittest.mock import patch
        self.isolate()
        os.environ[dis.SANDBOX_ENV] = "/usr/bin/sandbox-exec"
        name = "2026-01-01-000000-x.md"
        escape = "/usr/bin/perl -e 'use POSIX; fork and exit; setsid; fork and exit; sleep 60' && sleep 1"
        other = subprocess.Popen(["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny mach-lookup)", "/bin/sleep", "60"])
        self.addCleanup(other.wait)
        self.addCleanup(other.kill)
        shell, env = dis.kontrol_kabugu(self.cfg, name, self.alistirma, "alistirma")
        area = env[dis.CHECK_AREA]
        subprocess.run(shell + [escape], cwd=self.alistirma, env=env, timeout=30)
        self.assertEqual(len(dis.isaretliler(area)[0]), 1)
        dis.yarim_kontroller()  # this office process still runs: its Checks are left alone
        self.assertEqual(len(dis.isaretliler(area)[0]), 1)
        subprocess.run(shell + ['rm -rf "$OFIS_CHECK_AREA"; rm -f "$OFIS_CHECK_AREA.open"'], cwd=self.alistirma, env=env,
                       capture_output=True, timeout=30)
        with open(area + dis.OPEN, "w") as f:  # a Check of another office that runs is never touched
            f.write(f"{os.getppid()} {kontrol.process_start(os.getppid())}")
        with self.assertRaisesRegex(dis.Hata, "another office"):
            dis.kontrol_kabugu(self.cfg, name, self.alistirma, "alistirma")
        self.assertEqual(len(dis.isaretliler(area)[0]), 1)
        with patch.object(kontrol, "process_start", return_value="another office"):
            dis.yarim_kontroller()
        self.assertEqual(dis.isaretliler(area)[0], [])
        self.assertFalse(os.path.exists(area) or os.path.exists(area + dis.OPEN))
        shell, env = dis.kontrol_kabugu(self.cfg, name, self.alistirma, "alistirma")
        result = kontrol.run_command(escape, self.alistirma, 30, shell=shell, env=env)
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(dis.isaretliler(env[dis.CHECK_AREA])[0], [])
        self.assertFalse(os.path.exists(env[dis.CHECK_AREA]))
        self.assertIsNone(other.poll())
        # a chain in which each process starts the next one and ends: ended too, or the Check does not pass
        chain = ("/usr/bin/perl -e 'use POSIX; fork and exit; setsid; $e=time+14; $n=0; "
                 "while(time<$e){fork and POSIX::_exit(0); $n++} ' && true")
        shell, env = dis.kontrol_kabugu(self.cfg, name, self.alistirma, "alistirma")
        result = kontrol.run_command(chain, self.alistirma, 30, shell=shell, env=env)
        if result.exit_code == 0:
            time.sleep(0.5)
            self.assertEqual(dis.isaretliler(env[dis.CHECK_AREA])[0], [])
        else:
            self.assertIn("could not be ended", result.output)
            self.assertTrue(os.path.exists(env[dis.CHECK_AREA] + dis.OPEN))
            time.sleep(6)
        with patch.object(dis, "_isaret", side_effect=["ofis.check.a", "ofis.check.b"] * 9), \
                self.assertRaisesRegex(dis.Hata, "told from others"):  # the system answers otherwise: nothing counts
            dis.surecleri_bitir(area)
        shell, env = dis.kontrol_kabugu(self.cfg, name, self.alistirma, "alistirma")
        with patch.object(dis, "kontrol_bitti", side_effect=dis.Hata("1 processes stay")):
            self.assertEqual(kontrol.run_command("true", self.alistirma, 30, shell=shell, env=env).exit_code, 1)

    @unittest.skipUnless(JDK, "a JDK is required")
    def test_the_named_jdk_is_the_one_used(self):
        import acceptance
        with self.assertRaises(acceptance.Invalid):
            acceptance._java_home(98, exact=True)
        with open(os.path.join(acceptance._java_home(21, exact=True), "release"), encoding="utf-8") as f:
            self.assertIn('JAVA_VERSION="21', f.read())

    @unittest.skipUnless(JDK and os.path.exists("/usr/bin/sandbox-exec"), "macOS sandbox and a JDK required")
    def test_an_isolated_check_reads_its_packages_and_changes_nothing(self):
        folder = self.maven()
        os.symlink(os.path.join(self.root, "secret.txt"), os.path.join(folder, "link"))
        for path in (os.path.join(self.root, "secret.txt"), os.path.join(folder, "repository", "a.pom")):
            with open(path, "w") as f:
                f.write("content")
        shell, env = dis.kontrol_kabugu(self.cfg, "2026-01-01-000000-x.md", self.alistirma, "alistirma")

        def run(command):
            return subprocess.run(shell + [command], cwd=self.alistirma, env=env, capture_output=True, text=True, timeout=30)
        java = run('"$JAVA_HOME/bin/java" -XshowSettings:properties -version')
        self.assertEqual(java.returncode, 0, java.stderr)
        self.assertIn(f"user.home = {env['TMPDIR']}", java.stderr)
        self.assertEqual(run(f"cat {folder}/repository/a.pom").stdout, "content")
        self.assertIn("<offline>true", run('cat "$HOME/.m2/settings.xml"').stdout)
        self.assertIn("named.factory=noop", env["MAVEN_OPTS"])  # Maven 3.10 would write its locks into the packages
        for command in (f"echo x > {folder}/repository/a.pom", f"touch {folder}/new", f"rm {folder}/repository/a.pom",
                        f"cat {folder}/link", f"ls {self.root}"):
            with self.subTest(command):
                self.assertNotEqual(run(command).returncode, 0)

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

    def test_a_removed_project_stops_the_job_without_asking_for_claude(self):
        self.flag("golimit")
        name = self.start()
        self.wait(name)
        project = records.load(self.durum, name)[names.RECORD_KEYS.PROJECT]
        entry = self.po.cfg[names.CONFIG.PROJECTS].pop(project)
        logged = []
        self.po.log = logged.append
        self.po.check_dis_kodlayici()
        self.po.check_dis_kodlayici()
        job = jobs.load(self.vault, name)
        self.assertEqual(job.meta[names.FM_KEYS.STATUS], names.STATUS.STUCK)
        self.assertIn("is not in the office.json registry", job.body)
        self.assertNotIn("Claude ile sürer", job.body)  # no question whose yes could not be carried out
        self.assertEqual(len([line for line in logged if "Claude takeover not possible" in line]), 1)
        self.assertFalse([line for line in logged if "failed" in line])
        self.assertFalse([c for c in self.fake.calls() if c["args"][:1] == ["--bg"]])
        self.po.cfg[names.CONFIG.PROJECTS][project] = entry  # added again: the owner's resume works
        self.cli("devam", name)
        self.po.check_dis_kodlayici()
        self.assertEqual(jobs.load(self.vault, name).meta[names.FM_KEYS.STATUS], names.STATUS.STUCK)
        self.assertEqual(records.load(self.durum, name)[names.RECORD_KEYS.EXTERNAL_STATE], dis.SORULDU)

    def test_go_limit_waits_for_the_owner_then_goes_to_claude_under_the_same_session(self):
        self.flag("golimit")
        name = self.start()
        rec = self.wait(name)
        self.assertEqual((rec[names.RECORD_KEYS.EXTERNAL_STATE], rec[names.RECORD_KEYS.EXTERNAL_FALLBACK][:17]), (dis.GERI_DONUS, "provider.go-limit"))
        self.assertEqual(self.inbox(), [])  # no report
        self.po.check_dis_kodlayici()  # Claude would leave the sandbox: the owner is asked, nothing starts
        self.assertEqual(records.load(self.durum, name)[names.RECORD_KEYS.EXTERNAL_STATE], dis.SORULDU)
        self.assertEqual(jobs.load(self.vault, name).meta[names.FM_KEYS.STATUS], names.STATUS.STUCK)
        self.assertFalse([c for c in self.fake.calls() if c["args"][:1] == ["--bg"]])
        self.assertEqual(sum("klasöre bir şey yazmadı" in q["text"] for q in self.ceo.queue()), 1)
        self.cli("devam", name)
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

    def test_no_opencode_asks_the_owner_and_keeps_the_task(self):
        self.cfg["opencode_bin"] = os.path.join(self.base, "yok")
        os.environ[dis.OPENCODE_ENV] = os.path.join(self.base, "yok")
        name = self.add()[names.OUTPUT_KEYS.JOB]
        out = self.cli("baslat", name)
        self.assertEqual((out[names.RECORD_KEYS.SHORT_ID], out["waits_for_owner"]), ("-", "opencode bulunamadı"))
        self.po.check_dis_kodlayici()
        self.assertEqual(jobs.load(self.vault, name).meta[names.FM_KEYS.STATUS], names.STATUS.STUCK)
        self.assertIn("opencode bulunamadı", jobs.load(self.vault, name).body)
        self.assertEqual([c for c in self.fake.calls() if c["args"][:1] == ["--bg"]], [])
        self.cli("devam", name)
        self.po.check_dis_kodlayici()
        self.assertEqual(records.load(self.durum, name)[names.RECORD_KEYS.EXTERNAL_STATE], dis.CLAUDE)
        self.assertIn("Bir modül yaz.", self.fake.calls()[-1]["args"][-1])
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

    def run_in(self, command, port=None, salt=False):
        prof = dis.sandbox_profili(self.job, {"vault_ofis": os.path.join(self.home, "vault", "OFIS")}, self.alan,
                                   home=self.home, korunan=["kabul"], port=port, salt=salt)
        return subprocess.run(["/usr/bin/sandbox-exec", "-p", prof, "/bin/bash", "-c", command], cwd=self.job,
                              env=dis.ortam(self.job, self.parts), capture_output=True, text=True, timeout=30)

    def test_a_planning_run_writes_only_its_temp(self):
        script = 'echo 1 > pkg/a.py; ls pkg; echo 1 > "$TMPDIR/n" && echo tmp'
        self.assertEqual(self.run_in(script, salt=True).stdout.split(), ["tmp"])
        self.assertEqual(self.run_in(script).stdout.split(), ["a.py", "tmp"])

    def test_model_tunnel_accepts_only_configured_host_and_port(self):
        import socket
        from unittest.mock import patch
        upstream, peer = socket.socketpair()
        peer.settimeout(3)
        with upstream, peer, patch.object(dis, "_model_socket", return_value=upstream) as dial, \
                dis.model_proxy("model.example") as port:
            for target in ("other.example:443", "model.example:80", "model.example.extra:443", "127.0.0.1:8800"):
                with socket.create_connection(("127.0.0.1", port), timeout=3) as client:
                    client.sendall(f"CONNECT {target} HTTP/1.1\r\n\r\n".encode())
                    self.assertIn(b"403", client.recv(512))
            dial.assert_not_called()
            with socket.create_connection(("127.0.0.1", port), timeout=3) as client:
                client.sendall(b"CONNECT model.example:443 HTTP/1.1\r\n\r\n")
                self.assertIn(b"200", client.recv(512))
                client.sendall(b"hello")
                self.assertEqual(peer.recv(5), b"hello")
                peer.sendall(b"world")
                self.assertEqual(client.recv(5), b"world")
            dial.assert_called_once_with("model.example")
        with patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("127.0.0.1", 443))]):
            with self.assertRaisesRegex(OSError, "public"):
                dis._model_socket("model.example")

    def test_private_server_can_bind_only_its_own_port(self):
        port = dis.free_port()
        profile = dis.sandbox_profili(self.job, {}, self.alan, home=self.home, isolated=True, port=port)
        def bind(target):
            return subprocess.run(["/usr/bin/sandbox-exec", "-p", profile, "/usr/bin/python3", "-I", "-c",
                                   f"import socket; s=socket.socket(); s.bind(('127.0.0.1',{target})); s.listen()"],
                                  cwd=self.job, env=dis.ortam(self.job, self.parts, isolated=True),
                                  capture_output=True, text=True, timeout=10)
        allowed = bind(port)
        self.assertEqual(allowed.returncode, 0, allowed.stderr)
        self.assertNotEqual(bind(dis.free_port((port,))).returncode, 0)

    def test_a_check_with_local_ports_reaches_only_its_own(self):
        import socket
        held = []
        for family, kind, address in ((socket.AF_INET, socket.SOCK_STREAM, "127.0.0.1"), (socket.AF_INET6, socket.SOCK_STREAM, "::1"),
                                      (socket.AF_INET, socket.SOCK_DGRAM, "127.0.0.1"), (socket.AF_INET, socket.SOCK_STREAM, "")):
            s = socket.socket(family, kind)
            self.addCleanup(s.close)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind((address, 0))
            held.append(s.getsockname()[1])
        closed = dis.kapali_portlar()
        self.assertLessEqual({8800, 8819, 8820, 8899, self.port, *held}, closed)
        with dis.model_proxy("model.example") as tunnel:
            self.assertIn(tunnel, dis.TUNNEL_PORTS)
        self.assertLess(len(closed), 20000)
        own = ("import socket; s=socket.socket(); s.bind(('',0)); s.listen(); "
               "socket.create_connection(('localhost', s.getsockname()[1]), 3); print('own')")

        def run(command, kapali):
            prof = dis.sandbox_profili(self.job, {}, self.alan, home=self.home, isolated=True, kapali=kapali)
            return subprocess.run(["/usr/bin/sandbox-exec", "-p", prof, "/bin/bash", "-c", command], cwd=self.job,
                                  env=dis.ortam(self.job, self.parts, isolated=True), capture_output=True, text=True,
                                  timeout=30)
        python = f'/usr/bin/python3 -I -c "{own}"'
        self.assertEqual(run(python, closed).stdout.strip(), "own")
        self.assertNotEqual(run(python, None).returncode, 0)
        for family, address, port in (("AF_INET6", "::1", held[0]), ("AF_INET", "127.0.0.1", held[3]),
                                      ("AF_INET", "127.0.0.1", 8819), ("AF_INET6", "::1", 8819)):
            with self.subTest(address=address, port=port):  # it never answers in another program's place
                bind = (f"import socket; s=socket.socket(socket.{family}); "
                        f"s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind(('{address}',{port}))")
                self.assertIn("not permitted", run(f'/usr/bin/python3 -I -c "{bind}"', closed).stderr)
        for target in (f"127.0.0.1/{self.port}", f"localhost/{self.port}", "127.0.0.1/8800", "1.1.1.1/443"):
            with self.subTest(target):
                self.assertIn("not permitted", run(f"exec 3<>/dev/tcp/{target}", closed).stderr)
        self.assertNotEqual(run(f"/usr/bin/nc -U -w 2 {self.sock_path} </dev/null", closed).returncode, 0)

    def test_isolated_check_and_children_are_offline(self):
        cfg = {"projects": {"alistirma": {"path": self.job, "isolation": {"model_host": "model.example"}}},
               "vault_folder": os.path.join(self.home, "vault", "Office")}
        os.makedirs(os.path.join(self.home, "Dev", "other"))
        os.makedirs(cfg["vault_folder"])
        os.makedirs(os.path.join(self.home, "office", "state"))
        from unittest.mock import patch
        with patch.dict(os.environ, {dis.WORK_ROOT_ENV: os.path.dirname(self.alan),
                                     dis.SANDBOX_ENV: "/bin/false", "PRIVATE_VALUE": "hidden"}):
            shell, env = dis.kontrol_kabugu(cfg, "2026-11-27-100000-alistirma.md", self.job, "alistirma")
        self.assertEqual(shell[0], "/usr/bin/sandbox-exec")
        self.assertNotIn("PRIVATE_VALUE", env)
        self.assertNotIn("OPENCODE_API_KEY", env)

        def run(command):
            return subprocess.run(shell + [command], cwd=self.job, env=env, capture_output=True, text=True, timeout=10)

        built = run('echo "print(6 * 7)" > app.py && /usr/bin/python3 -I app.py')
        self.assertEqual((built.returncode, built.stdout.strip()), (0, "42"), built.stderr)
        check = kontrol.run_command("/usr/bin/python3 -I app.py", self.job, 15, shell=shell, env=env)
        self.assertEqual(check.exit_code, 0, check.output)
        self.assertIn("42", check.output)
        for folder in ("Dev/other", "vault/Office", "office/state"):
            path = os.path.join(self.home, folder, "private.txt")
            with open(path, "w") as f:
                f.write("private")
            self.assertNotEqual(run(f"/bin/sh -c 'cat {path}'").returncode, 0)
            self.assertNotEqual(run(f"/bin/sh -c 'echo changed > {path}'").returncode, 0)
        connect = f"/bin/bash -c 'exec 3<>/dev/tcp/127.0.0.1/{self.port}'"
        self.assertNotEqual(run(connect).returncode, 0)
        prof = dis.sandbox_profili(self.job, cfg, self.alan, home=self.home, isolated=True, proxy_port=self.port)
        allowed = subprocess.run(["/usr/bin/sandbox-exec", "-p", prof, "/bin/bash", "-c", connect],
                                 cwd=self.job, env=env, capture_output=True, timeout=10)
        self.assertEqual(allowed.returncode, 0, allowed.stderr)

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

    def test_the_projects_env_files_are_hidden_from_the_shell(self):
        for name in (".env", ".env.local", "prod.env", "pkg/.env", ".env.example", "env.py"):
            with open(os.path.join(self.job, name), "w") as f:
                f.write("VALUE=1")
        for name in (".env", ".ENV", ".env.local", "prod.env", "pkg/.env"):
            for command in (f"cat {name}", f"mv {name} x.txt && cat x.txt", f"ln {name} y.txt && cat y.txt",
                            f"ln -s {name} z.txt && cat z.txt; r=$?; rm -f z.txt; exit $r", f"echo x > {name}"):
                with self.subTest(command):
                    result = self.run_in(command)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertNotIn("VALUE", result.stdout)
        moved = self.run_in('mv pkg "$TMPDIR/m" && echo OUT; cat "$TMPDIR/m/.env"; '
                            'echo CHANGED > "$TMPDIR/m/.env"; mv "$TMPDIR/m" pkg && echo BACK')
        self.assertEqual(moved.stdout.split(), ["OUT", "BACK"], moved.stderr)  # both moves worked, nothing was read
        self.assertNotIn("VALUE", moved.stdout)
        with open(os.path.join(self.job, "pkg", ".env")) as f:
            self.assertEqual(f.read(), "VALUE=1")
        for name in (".env.example", "env.py"):
            self.assertEqual(self.run_in(f"cat {name}").stdout, "VALUE=1")
        self.assertEqual(self.run_in("echo NEW= >> .env.example").returncode, 0)
        self.assertNotEqual(self.run_in("echo x > kabul/.env.example").returncode, 0)  # a protected path stays one
        self.assertEqual(self.run_in('HOME="$TMPDIR" git status --short').returncode, 0)

    def test_a_run_uses_a_socket_in_its_new_temp_folder_and_env_files_stay_hidden_there(self):
        new = os.path.join(os.path.dirname(self.alan), "x.run-1")
        os.makedirs(new)
        parts = dis.alan_hazirla(self.alan, new)
        with open(os.path.join(new, ".env"), "w") as f:
            f.write("VALUE=1")
        prof = dis.sandbox_profili(self.job, {}, self.alan, home=self.home, yeni=new)

        def run(*argv):
            return subprocess.run(["/usr/bin/sandbox-exec", "-p", prof, *argv], cwd=parts["tmp"],
                                  env=dis.ortam(self.job, parts), capture_output=True, text=True, timeout=30)
        code = "import socket; s = socket.socket(1); s.bind('s'); s.listen(); c = socket.socket(1); c.connect('s'); print('ok')"
        self.assertEqual(run("/usr/bin/python3", "-I", "-c", code).stdout.strip(), "ok")
        self.assertNotIn("VALUE", run("/bin/cat", os.path.join(new, ".env")).stdout)

    def test_the_clipboard_and_launch_services_cannot_be_reached(self):
        """A lookup of the service, not its use: the owner's clipboard is not read or changed and nothing is opened."""
        look = ("import ctypes, sys; c = ctypes.CDLL(None); p = ctypes.c_uint(); "
                "print(c.bootstrap_look_up(ctypes.c_uint.in_dll(c, 'bootstrap_port'), sys.argv[1].encode(), "
                "ctypes.byref(p)))")
        for service in ("com.apple.pasteboard.1", "com.apple.coreservices.launchservicesd"):
            with self.subTest(service):
                argv = ["/usr/bin/python3", "-I", "-c", look, service]
                outside = subprocess.run(argv, capture_output=True, text=True, timeout=30)
                self.assertEqual(outside.stdout.strip(), "0", outside.stderr)
                inside = self.run_in(" ".join(shlex.quote(a) for a in argv))
                self.assertEqual(inside.stdout.strip(), "1100", inside.stderr)  # BOOTSTRAP_NOT_PRIVILEGED

    def test_the_keychain_cannot_be_read(self):
        """A throwaway keychain inside the job's folder, so only the denied services stand in the way."""
        keychain = os.path.join(self.job, "canary.keychain-db")

        def security(*args):
            return subprocess.run(["/usr/bin/security", *args], capture_output=True, text=True, timeout=30)
        self.assertEqual(security("create-keychain", "-p", "x", keychain).returncode, 0)
        self.addCleanup(security, "delete-keychain", keychain)
        self.assertEqual(security("unlock-keychain", "-p", "x", keychain).returncode, 0)
        self.assertEqual(security("add-generic-password", "-A", "-a", "a", "-s", "office-canary", "-w", "CANARY",
                                  keychain).returncode, 0)
        read = ["find-generic-password", "-s", "office-canary", "-w", keychain]
        self.assertEqual(security(*read).stdout.strip(), "CANARY")
        inside = self.run_in(" ".join(shlex.quote(a) for a in ["/usr/bin/security", *read]))
        self.assertNotEqual(inside.returncode, 0)
        self.assertNotIn("CANARY", inside.stdout + inside.stderr)
        # the same profile without the denied services reads it: they are what protects it
        from unittest.mock import patch
        with patch.object(dis, "DENIED_SERVICES", ("com.example.none",)):
            open_ = self.run_in(" ".join(shlex.quote(a) for a in ["/usr/bin/security", *read]))
        self.assertEqual(open_.stdout.strip(), "CANARY", open_.stderr)

    def test_an_apple_event_cannot_be_sent(self):
        """The profile's own rule alone (with LaunchServices denied too, osascript only hangs). A read-only question;
        without the rule macOS could ask the owner for permission, so there is no run without it."""
        if subprocess.run(["/usr/bin/pgrep", "-x", "Finder"], capture_output=True).returncode != 0:
            self.skipTest("Finder is not running")
        rule = "(deny appleevent-send)"
        self.assertIn(rule, dis.sandbox_profili(self.job, {}, self.alan, home=self.home))
        result = subprocess.run(["/usr/bin/sandbox-exec", "-p", f"(version 1)(allow default){rule}",
                                 "/usr/bin/osascript", "-e", 'tell application "Finder" to get name of startup disk'],
                                capture_output=True, text=True, timeout=30)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("(-600)", result.stderr)  # the running Finder looks absent; a refused permission is -1743

    def test_allowed(self):
        result = self.run_in('echo x > a.txt && cat a.txt && HOME="$TMPDIR" git status --short')
        self.assertEqual(result.returncode, 0, result.stderr)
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
                     "Decisions and assumptions", "What I ran and did not check", "office.py\n  report --kind", "REPORT: done", "REPORT: question"):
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
