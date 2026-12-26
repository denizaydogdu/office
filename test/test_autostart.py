"""Tests for the login autostart (phase 6, bin/autostart.py): the LaunchAgent plist, install/uninstall/status with a
fake launchctl and temp folders. The real ~/Library/LaunchAgents and the real launchctl are never touched."""
import io
import json
import os
import plistlib
import stat
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "bin"))
sys.path.insert(0, HERE)
import fakes  # noqa: E402,F401  (isolates the job lock)
import autostart  # noqa: E402

FAKE_LAUNCHCTL = r'''#!{python} -I
import json, os, sys
d = os.path.dirname(os.path.abspath(__file__))
args = sys.argv[1:]
with open(os.path.join(d, "calls.jsonl"), "a") as f:
    f.write(json.dumps(args) + "\n")
loaded = os.path.join(d, "loaded")
if args[0] == "print":
    if not os.path.exists(loaded):
        print("Bad request.\nCould not find service in domain for user gui: 501", file=sys.stderr)
        sys.exit(113)
    print(open(os.path.join(d, "print.txt")).read() if os.path.exists(os.path.join(d, "print.txt")) else "state = running")
    sys.exit(0)
if args[0] == "bootstrap":
    if os.path.exists(os.path.join(d, "fail-bootstrap")):
        print("Bootstrap failed: 5: Input/output error", file=sys.stderr)
        sys.exit(5)
    open(loaded, "w").close()
    sys.exit(0)
if args[0] == "bootout":
    if not os.path.exists(loaded):
        print("Boot-out failed: 3: No such process", file=sys.stderr)
        sys.exit(3)
    os.remove(loaded)
    sys.exit(0)
sys.exit(64)
'''


class AutostartTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = os.path.realpath(self.tmp.name)
        self.agents = os.path.join(base, "LaunchAgents")
        self.logs = os.path.join(base, "Logs", "ofis")
        self.fake_dir = os.path.join(base, "fake")
        os.makedirs(self.fake_dir)
        self.launchctl = os.path.join(self.fake_dir, "launchctl")
        with open(self.launchctl, "w") as f:
            f.write(FAKE_LAUNCHCTL.replace("{python}", sys.executable))
        os.chmod(self.launchctl, os.stat(self.launchctl).st_mode | stat.S_IEXEC)
        self.tools = {"claude": "/Users/x/.local/bin/claude", "codex": "/Users/x/.nvm/versions/node/v18/bin/codex"}
        self.plist = os.path.join(self.agents, f"{autostart.LABEL}.plist")

    def tearDown(self):
        self.tmp.cleanup()

    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        code = autostart.main(["autostart.py", *argv], agents_dir=self.agents, log_dir=self.logs,
                              launchctl=self.launchctl, uid=501, which=self.tools.get, current_path="/usr/bin:/bin",
                              out=out, err=err, sleep=lambda s: None)
        return code, out.getvalue(), err.getvalue()

    def calls(self):
        path = os.path.join(self.fake_dir, "calls.jsonl")
        if not os.path.exists(path):
            return []
        with open(path) as f:
            return [json.loads(line) for line in f]

    def read_plist(self):
        with open(self.plist, "rb") as f:
            return plistlib.load(f)

    def test_install_writes_nothing_without_launchctl(self):
        os.unlink(self.launchctl)
        code, _out, err = self.run_main("install")
        self.assertEqual(code, 1)
        self.assertIn("nothing was written", err)
        self.assertFalse(os.path.exists(self.agents) or os.path.exists(self.logs))

    def test_install_writes_the_plist_and_bootstraps_it(self):
        code, out, err = self.run_main("install")
        self.assertEqual(code, 0, err)
        p = self.read_plist()
        self.assertEqual(p["Label"], autostart.LABEL)
        self.assertEqual(p["ProgramArguments"], [sys.executable, os.path.join(autostart.ROOT, "bin", "server.py")])
        self.assertTrue(all(os.path.isabs(a) for a in p["ProgramArguments"]))
        self.assertEqual(p["WorkingDirectory"], autostart.ROOT)
        self.assertIs(p["RunAtLoad"], True)
        self.assertEqual(p["KeepAlive"], {"SuccessfulExit": False})
        self.assertGreaterEqual(p["ThrottleInterval"], 10)
        log = os.path.join(self.logs, "server.log")
        self.assertEqual((p["StandardOutPath"], p["StandardErrorPath"]), (log, log))
        self.assertTrue(os.path.isdir(self.logs))
        env = p["EnvironmentVariables"]
        path = env["PATH"].split(":")
        self.assertEqual(path[:2], ["/Users/x/.local/bin", "/Users/x/.nvm/versions/node/v18/bin"])
        self.assertIn(os.path.dirname(sys.executable), path)
        self.assertIn("/usr/bin", path)
        self.assertEqual(len(path), len(set(path)))
        self.assertEqual(env["HOME"], os.path.expanduser("~"))
        self.assertEqual(self.calls()[-1], ["bootstrap", "gui/501", self.plist])
        self.assertIn("Autostart installed", out)

    def test_dry_run_writes_and_runs_nothing(self):
        code, out, err = self.run_main("install", "--dry-run")
        self.assertEqual(code, 0, err)
        self.assertFalse(os.path.exists(self.plist))
        self.assertEqual(self.calls(), [])
        self.assertIn(autostart.LABEL, out)
        self.assertIn("bootstrap", out)

    def test_install_refuses_without_claude(self):
        del self.tools["claude"]
        code, out, err = self.run_main("install")
        self.assertEqual(code, 1)
        self.assertIn("claude was not found", err)
        self.assertFalse(os.path.exists(self.plist))
        self.assertEqual(self.calls(), [])

    def test_codex_is_optional(self):
        del self.tools["codex"]
        code, out, err = self.run_main("install")
        self.assertEqual(code, 0, err)
        self.assertIn("codex", out)  # a warning line
        self.assertEqual(self.read_plist()["EnvironmentVariables"]["PATH"].split(":")[0], "/Users/x/.local/bin")

    def test_reinstall_replaces_its_own_plist(self):
        self.assertEqual(self.run_main("install")[0], 0)
        self.tools["claude"] = "/opt/new/claude"
        code, out, err = self.run_main("install")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.read_plist()["EnvironmentVariables"]["PATH"].split(":")[0], "/opt/new")
        verbs = [c[0] for c in self.calls() if c[0] != "print"]
        self.assertEqual(verbs, ["bootstrap", "bootout", "bootstrap"])

    def test_install_refuses_a_plist_it_did_not_write(self):
        os.makedirs(self.agents)
        with open(self.plist, "wb") as f:
            plistlib.dump({"Label": autostart.LABEL, "ProgramArguments": ["/bin/true"]}, f)
        code, out, err = self.run_main("install")
        self.assertEqual(code, 1)
        self.assertIn("another program", err)
        self.assertEqual(self.read_plist()["ProgramArguments"], ["/bin/true"])
        self.assertEqual(self.run_main("uninstall")[0], 1)
        self.assertTrue(os.path.exists(self.plist))

    def test_a_failed_bootstrap_is_reported(self):
        open(os.path.join(self.fake_dir, "fail-bootstrap"), "w").close()
        code, out, err = self.run_main("install")
        self.assertEqual(code, 1)
        self.assertIn("Input/output error", err)

    def test_uninstall_boots_out_and_removes_only_its_plist(self):
        self.run_main("install")
        other = os.path.join(self.agents, "com.example.other.plist")
        with open(other, "wb") as f:
            plistlib.dump({"Label": "com.example.other"}, f)
        code, out, err = self.run_main("uninstall")
        self.assertEqual(code, 0, err)
        self.assertIn(["bootout", f"gui/501/{autostart.LABEL}"], self.calls())
        self.assertFalse(os.path.exists(self.plist))
        self.assertTrue(os.path.exists(other))
        self.assertTrue(os.path.isdir(self.logs))  # the log stays
        code, out, err = self.run_main("uninstall")
        self.assertEqual(code, 0, err)
        self.assertIn("not installed", out)

    def test_status(self):
        code, out, _ = self.run_main("status")
        self.assertEqual(code, 0)
        self.assertIn("not installed", out)
        self.run_main("install")
        with open(os.path.join(self.fake_dir, "print.txt"), "w") as f:
            f.write(f"gui/501/{autostart.LABEL} = {{\n\tstate = running\n\tpid = 4242\n\tlast exit code = 0\n}}\n")
        with open(os.path.join(self.logs, "server.log"), "w", encoding="utf-8") as f:
            f.write("ofis: başlatılıyor (pid 1)\nOfis: http://127.0.0.1:8801\n"
                    f"{autostart.VAULT_ERROR} (/x): Operation not permitted. eski\n"
                    "ofis: başlatılıyor (pid 4242)\nOfis: http://127.0.0.1:8800\n")
        code, out, _ = self.run_main("status")
        self.assertIn("4242", out)
        self.assertIn("8800", out)
        self.assertNotIn("8801", out)
        self.assertNotIn("Operation not permitted", out)  # an older start's error
        with open(os.path.join(self.logs, "server.log"), "a", encoding="utf-8") as f:
            f.write("ofis: başlatılıyor (pid 5000)\n"
                    "ofis: HATA Obsidian (/vault): Operation not permitted. Tam Disk Erişimi …\n")
        code, out, _ = self.run_main("status")
        self.assertIn("Operation not permitted", out)  # an older server's lines are still read
        self.assertIn("Tam Disk Erişimi", out)
        self.assertTrue(all(line.isascii() or "Tam Disk" in line for line in out.splitlines()), out)
        with open(os.path.join(self.logs, "server.log"), "a", encoding="utf-8") as f:
            f.write("office: starting (pid 6000)\nOffice: http://127.0.0.1:8802\n")
        code, out, _ = self.run_main("status")
        self.assertIn("8802", out)
        self.assertNotIn("Operation not permitted", out)  # the new marker starts a new start
        self.assertIn("Obsidian access: no problem", out)
        with open(os.path.join(self.logs, "server.log"), "a", encoding="utf-8") as f:
            f.write(f"{autostart.VAULT_ERROR} (/vault): Operation not permitted. Full Disk Access …\n")
        code, out, _ = self.run_main("status")
        self.assertIn("Full Disk Access", out)

    def test_the_markers(self):
        self.assertEqual((autostart.START_MARKER, autostart.VAULT_ERROR), ("office: starting", "office: ERROR Obsidian"))
        self.assertIn("ofis: başlatılıyor", autostart.START_MARKERS)
        self.assertIn("ofis: HATA Obsidian", autostart.VAULT_ERRORS)


FAKE_SYSTEMCTL = r'''#!{python} -I
import json, os, sys
d = os.path.dirname(os.path.abspath(__file__))
args = sys.argv[1:]
with open(os.path.join(d, "calls.jsonl"), "a") as f:
    f.write(json.dumps(args) + "\n")
print("Warning: a word on stderr", file=sys.stderr)
link = os.path.join(d, "user", "default.target.wants", "office.service")
if args[1] == "enable" and not os.path.lexists(link):  # a failing one leaves its link too
    os.makedirs(os.path.dirname(link), exist_ok=True)
    os.symlink(os.path.join(d, "user", "office.service"), link)
if os.path.exists(os.path.join(d, "fail-" + args[1])):
    print("Failed to connect to bus", file=sys.stderr)
    sys.exit(1)
if args[1] == "disable" and os.path.lexists(link):
    os.unlink(link)
if "Version" in args:
    sys.stdout.buffer.write(b"255 \xff\xfe\n")  # not UTF-8
elif "--value" in args and "ActiveState" in args:
    print("activating" if os.path.exists(os.path.join(d, "dies")) else "active")
elif "FragmentPath" in args:
    other = os.path.join(d, "other-unit")
    print(open(other).read() if os.path.exists(other) else "")
elif args[1] == "show":
    print("ActiveState=active\nMainPID=321\nExecMainStatus=0")
'''


class SystemdTest(unittest.TestCase):
    """The same commands on Linux: a systemd user service (bin/autostart_systemd.py), with a fake systemctl."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = os.path.realpath(self.tmp.name)
        self.units, self.logs = os.path.join(self.base, "user"), os.path.join(self.base, "log 100%")
        self.unit = os.path.join(self.units, "office.service")
        self.link = os.path.join(self.units, "default.target.wants", "office.service")
        self.systemctl = os.path.join(self.base, "systemctl")
        with open(self.systemctl, "w") as f:
            f.write(FAKE_SYSTEMCTL.replace("{python}", sys.executable))
        os.chmod(self.systemctl, 0o755)

    def run_main(self, *argv, path="/usr/bin:/bin"):
        out, err = io.StringIO(), io.StringIO()
        code = autostart.main(["autostart.py", *argv], log_dir=self.logs, which={"claude": "/home/x/.local/bin/claude"}.get,
                              current_path=path, out=out, err=err, systemctl=self.systemctl, unit_dir=self.units,
                              sleep=lambda s: None)
        return code, out.getvalue(), err.getvalue()

    def calls(self):
        path = os.path.join(self.base, "calls.jsonl")
        if not os.path.exists(path):
            return []
        with open(path) as f:
            return [json.loads(line)[1:] for line in f]

    def break_command(self, command):  # never named fail: that is unittest's own
        open(os.path.join(self.base, f"fail-{command}"), "w").close()

    def test_install_writes_the_unit_and_starts_it(self):
        code, _out, err = self.run_main("install", path='/usr/bin:/opt/a "b" 5%')
        self.assertEqual(code, 0, err)
        with open(self.unit) as f:
            text = f.read()
        lines = text.splitlines()
        self.assertIn(f'ExecStart="{sys.executable}" "{os.path.join(autostart.ROOT, "bin", "server.py")}"', lines)
        self.assertIn("KillMode=process", lines)  # a restart must not kill the job sessions the server started
        self.assertIn("Restart=on-failure", lines)
        self.assertIn(f"StandardOutput=append:{self.logs}/server.log".replace("%", "%%"), lines)
        self.assertIn('/opt/a \\"b\\" 5%%', text)
        self.assertEqual(self.calls(), [["show", "-p", "Version", "--value"],
                                        ["show", "office.service", "-p", "FragmentPath", "--value"],
                                        ["daemon-reload"], ["enable", "office.service"],
                                        ["restart", "office.service"],
                                        ["show", "office.service", "-p", "ActiveState", "--value"]])
        self.assertIn("Type=exec", lines)
        self.assertEqual(self.run_main("install")[0], 0)  # its own unit is replaced

    def test_nothing_is_written_without_systemd_or_on_a_dry_run(self):
        self.assertIn("(dry run)", self.run_main("install", "--dry-run")[1])
        self.assertEqual(self.calls(), [])
        self.break_command("show")
        code, _out, err = self.run_main("install")
        self.assertEqual(code, 1)
        self.assertIn("nothing was written", err)
        self.assertIn("nothing was written", self.run_main("install", path="/usr/bin:/a\nExecStart=/x")[2])
        self.assertFalse(os.path.exists(self.units) or os.path.exists(self.logs))

    def test_a_foreign_unit_is_never_touched(self):
        os.makedirs(self.units)
        with open(self.unit, "w") as f:
            f.write("[Unit]\n")
        for command in ("install", "uninstall"):
            self.assertEqual(self.run_main(command)[0], 1)
        with open(self.unit) as f:
            self.assertEqual(f.read(), "[Unit]\n")
        self.assertEqual(self.calls(), [])

    def test_uninstall_keeps_the_unit_when_the_service_does_not_stop(self):
        self.run_main("install")
        self.break_command("stop")
        self.assertEqual(self.run_main("uninstall")[0], 1)
        self.assertTrue(autostart.systemd.installed(self.units))  # still starts at login, as it says
        os.unlink(os.path.join(self.base, "fail-stop"))
        self.assertEqual(self.run_main("uninstall")[0], 0)
        self.assertFalse(os.path.exists(self.unit))
        self.assertIn("not installed", self.run_main("uninstall")[1])

    def test_a_unit_of_that_name_elsewhere_is_never_hidden(self):
        with open(os.path.join(self.base, "other-unit"), "w") as f:
            f.write("/usr/lib/systemd/user/office.service")
        code, _out, err = self.run_main("install")
        self.assertEqual(code, 1)
        self.assertIn("/usr/lib/systemd/user/office.service", err)
        self.assertFalse(os.path.exists(self.units))
        self.assertNotIn(["restart", "office.service"], self.calls())

    def test_uninstall_never_stops_a_unit_loaded_from_elsewhere(self):
        self.run_main("install")
        with open(os.path.join(self.base, "other-unit"), "w") as f:
            f.write("/run/systemd/user/office.service")
        code, _out, err = self.run_main("uninstall")
        self.assertEqual(code, 1)
        self.assertIn("/run/systemd/user/office.service", err)
        self.assertTrue(os.path.exists(self.unit))
        self.assertFalse([c for c in self.calls() if c[0] == "disable"])

    def test_a_server_that_stops_at_once_is_not_a_success(self):
        open(os.path.join(self.base, "dies"), "w").close()
        code, out, err = self.run_main("install")
        self.assertEqual(code, 1)
        self.assertNotIn("Autostart installed", out)
        self.assertIn("the server is not running (systemd: activating)", err)

    def test_the_users_variables_are_never_asked_for(self):
        for command in ("install", "status", "uninstall"):
            self.run_main(command)
        self.assertNotIn(["show-environment"], self.calls())

    def test_a_unit_that_could_not_be_enabled_does_not_stay(self):
        for command in ("daemon-reload", "enable"):
            self.break_command(command)
            self.assertEqual(self.run_main("install")[0], 1)
            self.assertFalse(os.path.exists(self.unit))
            self.assertFalse(os.path.lexists(self.link))
            os.unlink(os.path.join(self.base, f"fail-{command}"))
        self.break_command("enable")
        self.break_command("disable")  # the link goes also when systemd cannot take it back
        self.assertEqual(self.run_main("install")[0], 1)
        self.assertFalse(os.path.lexists(self.link))
        for command in ("enable", "disable"):
            os.unlink(os.path.join(self.base, f"fail-{command}"))
        self.run_main("install")
        with open(self.unit) as f:
            before = f.read()
        self.break_command("enable")
        self.assertEqual(self.run_main("install", path="/other")[0], 1)
        with open(self.unit) as f:
            self.assertEqual(f.read(), before)  # the working one is back
        self.assertTrue(autostart.systemd.installed(self.units))

    def test_a_unit_without_its_link_is_not_installed(self):
        self.run_main("install")
        self.assertTrue(autostart.systemd.installed(self.units))
        os.unlink(self.link)
        self.assertFalse(autostart.systemd.installed(self.units))
        self.assertIn("not enabled", self.run_main("status")[1])

    def test_uninstall_tells_a_failed_reload(self):
        self.run_main("install")
        self.break_command("daemon-reload")
        code, out, _err = self.run_main("uninstall")
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(self.unit))
        self.assertIn("Warning: systemd could not reload", out)

    def test_it_is_offered_only_when_the_users_systemd_answers(self):
        self.assertTrue(autostart.systemd.answers(self.systemctl))
        self.break_command("show")  # the program is there, the user's manager is not
        self.assertFalse(autostart.systemd.answers(self.systemctl))
        self.assertFalse(autostart.systemd.answers(os.path.join(self.base, "missing")))

    def test_linux_without_systemctl_never_speaks_of_launchd(self):
        self.systemctl = None
        with mock.patch.object(autostart, "LINUX", True), \
                mock.patch.object(autostart.systemd, "SYSTEMCTL", os.path.join(self.base, "missing")):
            status, dry, install = self.run_main("status")[1], self.run_main("install", "--dry-run")[1], self.run_main("install")
        self.assertIn("systemd: no answer", status)
        self.assertIn("[Service]", dry)
        self.assertEqual(install[0], 1)
        self.assertNotIn("launch", status + dry + install[2])
        self.assertFalse(os.path.exists(self.units))

    def test_the_unit_folder_follows_xdg_config_home(self):
        home = os.path.expanduser("~/.config/systemd/user")
        self.assertEqual(autostart.systemd.unit_dir({"XDG_CONFIG_HOME": "/x/conf"}), "/x/conf/systemd/user")
        for env in ({}, {"XDG_CONFIG_HOME": ""}, {"XDG_CONFIG_HOME": "relative"}):
            self.assertEqual(autostart.systemd.unit_dir(env), home)

    def test_status(self):
        self.assertIn("not installed", self.run_main("status")[1])
        self.run_main("install")
        with open(os.path.join(self.logs, "server.log"), "w") as f:
            f.write("office: starting (pid 321)\nOffice: http://127.0.0.1:8803\n")
        out = self.run_main("status")[1]
        self.assertIn("installed (", out)
        self.assertIn("active, pid 321", out)
        self.assertIn("8803", out)


class EnglishNamesTest(unittest.TestCase):
    """Stage 1 of the English names (bin/names.py AUTOSTART_*): our plist under the other generation's label or with
    the other marker is recognised; install replaces it, uninstall removes it, status reports it."""
    tearDown = AutostartTest.tearDown
    run_main = AutostartTest.run_main
    calls = AutostartTest.calls
    read_plist = AutostartTest.read_plist

    def setUp(self):
        AutostartTest.setUp(self)
        [self.other_label] = [lb for lb in autostart.LABELS if lb != autostart.LABEL]
        [self.other_marker] = [m for m in autostart.MARKERS if m != autostart.MARKER]
        self.other_plist = os.path.join(self.agents, f"{self.other_label}.plist")

    def write(self, path, label, marker):
        os.makedirs(self.agents, exist_ok=True)
        with open(path, "wb") as f:
            plistlib.dump({"Label": label, "ProgramArguments": ["/x"], "EnvironmentVariables": {marker: "1"}}, f)

    def test_both_generations_are_known(self):
        self.assertEqual(set(autostart.LABELS), {"local.ofis.server", "local.office.server"})
        self.assertEqual(set(autostart.MARKERS), {"OFIS_AUTOSTART", "OFFICE_AUTOSTART"})
        self.assertEqual(autostart.LABELS[0], autostart.LABEL)

    def test_stage_two_installs_the_english_label_and_removes_our_old_one(self):
        # stage 2 (bin/names.py WRITE = "en"): local.office.server is written; our local.ofis.server (OFIS_AUTOSTART)
        # is booted out and removed
        self.assertEqual((autostart.LABEL, autostart.MARKER), ("local.office.server", "OFFICE_AUTOSTART"))
        old = os.path.join(self.agents, "local.ofis.server.plist")
        self.write(old, "local.ofis.server", "OFIS_AUTOSTART")
        open(os.path.join(self.fake_dir, "loaded"), "w").close()
        code, out, err = self.run_main("install")
        self.assertEqual(code, 0, err)
        self.assertFalse(os.path.exists(old))
        self.assertEqual(os.path.basename(self.plist), "local.office.server.plist")
        data = self.read_plist()
        self.assertEqual((data["Label"], data["EnvironmentVariables"]["OFFICE_AUTOSTART"]), ("local.office.server", "1"))
        self.assertNotIn("OFIS_AUTOSTART", data["EnvironmentVariables"])
        self.assertIn(["bootout", "gui/501/local.ofis.server"], self.calls())

    def test_install_removes_our_plist_of_the_other_label_first(self):
        self.write(self.other_plist, self.other_label, self.other_marker)
        open(os.path.join(self.fake_dir, "loaded"), "w").close()
        code, out, err = self.run_main("install")
        self.assertEqual(code, 0, err)
        self.assertFalse(os.path.exists(self.other_plist))
        self.assertEqual(self.read_plist()["Label"], autostart.LABEL)
        self.assertIn(["bootout", f"gui/501/{self.other_label}"], self.calls())
        self.assertEqual(self.calls()[-1], ["bootstrap", "gui/501", self.plist])

    def test_the_other_marker_counts_as_ours(self):
        self.write(self.plist, autostart.LABEL, self.other_marker)
        code, out, err = self.run_main("install")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.read_plist()["EnvironmentVariables"][autostart.MARKER], "1")

    def test_a_foreign_file_under_the_other_label_is_never_touched(self):
        os.makedirs(self.agents)
        with open(self.other_plist, "wb") as f:
            plistlib.dump({"Label": self.other_label, "ProgramArguments": ["/bin/true"]}, f)
        self.assertEqual(self.run_main("install")[0], 0)
        self.assertEqual(self.run_main("uninstall")[0], 0)
        self.assertTrue(os.path.exists(self.other_plist))
        self.assertFalse(os.path.exists(self.plist))

    def test_uninstall_removes_ours_under_both_labels(self):
        self.run_main("install")
        self.write(self.other_plist, self.other_label, self.other_marker)
        code, out, err = self.run_main("uninstall")
        self.assertEqual(code, 0, err)
        self.assertFalse(os.path.exists(self.plist))
        self.assertFalse(os.path.exists(self.other_plist))
        self.assertIn(["bootout", f"gui/501/{self.other_label}"], self.calls())

    def test_status_reports_both_labels(self):
        self.write(self.other_plist, self.other_label, self.other_marker)
        code, out, _ = self.run_main("status")
        self.assertEqual(code, 0)
        self.assertIn("Autostart: not installed.", out)  # the write form's label
        self.assertIn(f"Old name ({self.other_label}): Autostart: installed ({self.other_plist})", out)


if __name__ == "__main__":
    unittest.main()
