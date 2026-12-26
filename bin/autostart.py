#!/usr/bin/env python3
"""Start the office server at login (phase 6): a macOS LaunchAgent, on Linux a systemd user service.

    python3 bin/autostart.py install [--dry-run]     # write ~/Library/LaunchAgents/local.office.server.plist, load it
    python3 bin/autostart.py uninstall [--dry-run]   # unload it and remove only our plist (the log stays)
    python3 bin/autostart.py status                  # installed? loaded? pid, port, a vault access error

The plist runs the python that ran `install` (sys.executable, absolute) with the absolute bin/server.py, in this
repository, at login (RunAtLoad). KeepAlive {SuccessfulExit: false} with ThrottleInterval restarts the server after a
crash (non-zero exit) but not after a clean exit; a second server exits 0 ("Ofis server already running"), so a
server already started by hand is never fought over. stdout and stderr go to one log file (~/Library/Logs/office/
server.log) so `status` can read the lines of the latest start in order. launchd gives a bare environment: PATH is
built at install time — the folders of `claude` (required: install refuses without it) and `codex` (optional: the
review falls back to Claude), of this python, then the PATH of the installing shell (Kontrol commands need the
project tools) and the system folders — plus HOME and LANG. Run `install` again after moving claude/codex or
changing PATH; it replaces our own plist (recognised by its OFFICE_AUTOSTART / OFIS_AUTOSTART marker) and refuses
any other file with the same name.
Names (bin/names.py AUTOSTART_*): the label, the marker and the log folder are the write form's (since stage 2
local.office.server, OFFICE_AUTOSTART, ~/Library/Logs/office; before it local.ofis.server, OFIS_AUTOSTART,
~/Library/Logs/ofis). Our plist is recognised by EITHER marker under either label; `install` first boots out and removes our plist
of another label (never a foreign file), `uninstall` removes ours of every label, `status` reports both labels.
macOS privacy (TCC) may refuse ~/Documents (the Obsidian vault) to a launchd-started python: the server then logs one
error line starting with VAULT_ERROR, which `status` shows; the fix is to grant that python binary Full Disk
Access (System Settings > Privacy & Security), see CLAUDE.md.
Every message is English (a developer-facing terminal tool, whatever the office language). The server's start and
vault error lines became English too (`office: starting`, `office: ERROR Obsidian`); a log written by an older server
still reads (START_MARKERS, VAULT_ERRORS, PORT_LINE).
On Linux the same commands write a systemd user service instead (bin/autostart_systemd.py), its log in
~/.local/state/office.
Standard library only (plistlib); every path and the launchctl binary can be overridden for tests.
"""
import argparse
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # also when run as `python3 -I` from elsewhere
import autostart_systemd as systemd  # noqa: E402
import names  # noqa: E402 — standard library only (bin/names.py)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LABEL = names.AUTOSTART_LABEL  # the label `install` writes
LABELS = names.spellings(names.AUTOSTART, LABEL)  # every generation's label, the write form first
MARKER = names.AUTOSTART_MARKER  # in EnvironmentVariables: our own plist
MARKERS = names.spellings(names.AUTOSTART, MARKER)  # either generation's marker counts as ours
THROTTLE = 30  # seconds between restarts after a crash
AGENTS_DIR = os.path.expanduser("~/Library/LaunchAgents")
LINUX = sys.platform.startswith("linux")
LAUNCHCTL = "/bin/launchctl"
LOG_DIR = os.path.expanduser("~/.local/state/office" if LINUX else names.AUTOSTART_LOG_DIR)
LOG_DIRS = (LOG_DIR,) if LINUX else \
    tuple(os.path.expanduser(d) for d in names.spellings(names.AUTOSTART, names.AUTOSTART_LOG_DIR))
LOG_NAME = "server.log"
SYSTEM_PATH = ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin", "/usr/sbin", "/sbin")
START_MARKER = "office: starting"  # server.main prints it first: the log lines after the last one are the latest start
VAULT_ERROR = "office: ERROR Obsidian"  # server.vault_problem's line starts with it
START_MARKERS = (START_MARKER, "ofis: başlatılıyor")  # the older server's marker still counts in an existing log
VAULT_ERRORS = (VAULT_ERROR, "ofis: HATA Obsidian")
PORT_LINE = re.compile(r"(?:Office|Ofis): http://127\.0\.0\.1:(\d+)")
LOG_TAIL = 256 * 1024
TIMEOUT = 30


class Refused(Exception):
    """Shown to the user."""


def local_programs(env=os.environ):
    """Claude Code's installer puts `claude` in ~/.local/bin, which a new Mac's PATH does not hold: looked at last. The
    server, this program and office.py call it when they start."""
    folder = os.path.join(os.path.expanduser("~"), ".local", "bin")
    path = env.get("PATH", "")
    if folder not in path.split(os.pathsep):
        env["PATH"] = os.pathsep.join(x for x in (path, folder) if x)


def build_path(which=shutil.which, python=sys.executable, current_path=None):
    """(PATH, claude, codex): claude's and codex's folders first, then this python's, the installing shell's PATH and
    the system folders, each once. Raises Refused when claude is not found."""
    claude = which("claude")
    if not claude:
        raise Refused("claude was not found (not on PATH). Autostart was not installed: the server cannot start jobs "
                      "without claude. Try again from a terminal where claude works.")
    codex = which("codex")
    folders = [os.path.dirname(claude)]
    if codex:
        folders.append(os.path.dirname(codex))
    folders.append(os.path.dirname(python))
    current = os.environ.get("PATH", "") if current_path is None else current_path
    folders += current.split(":") + list(SYSTEM_PATH)
    out = []
    for f in folders:
        if f and os.path.isabs(f) and f not in out:
            out.append(f)
    return ":".join(out), claude, codex


def build_plist(python, root, log_file, path_env, home, lang):
    server = os.path.join(root, "bin", "server.py")
    return {"Label": LABEL, "ProgramArguments": [python, server], "WorkingDirectory": root,
            "RunAtLoad": True, "KeepAlive": {"SuccessfulExit": False}, "ThrottleInterval": THROTTLE,
            "StandardOutPath": log_file, "StandardErrorPath": log_file,
            "EnvironmentVariables": {"PATH": path_env, "HOME": home, "LANG": lang, MARKER: "1"}}


def plist_path(agents_dir, label=None):
    return os.path.join(agents_dir, f"{label or LABEL}.plist")


def read_plist(path):
    """The plist as a dict, or None when it cannot be read."""
    try:
        with open(path, "rb") as f:
            data = plistlib.load(f)
    except (OSError, ValueError, plistlib.InvalidFileException):
        return None
    return data if isinstance(data, dict) else None


def is_ours(path, label=None):
    """True for our own plist: its Label is the file's label (the write form's unless given) and it carries one of
    our markers (either generation)."""
    data = read_plist(path)
    env = (data or {}).get("EnvironmentVariables")
    return bool(data) and data.get("Label") == (label or LABEL) and isinstance(env, dict) and \
        any(env.get(m) == "1" for m in MARKERS)


def available():
    """True when `install` can work here (the setup page offers the start at login only then)."""
    return systemd.answers() if LINUX else os.path.exists(LAUNCHCTL)


def installed(agents_dir=None):
    """(True when our own entry is there, its file name): a file read, no command."""
    if LINUX and agents_dir is None:
        return systemd.installed(systemd.UNIT_DIR), systemd.UNIT
    path = plist_path(agents_dir or AGENTS_DIR)
    return os.path.lexists(path) and is_ours(path), os.path.basename(path)


def _write_plist(path, data):
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "wb") as f:
            plistlib.dump(data, f)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


class Launchctl:
    def __init__(self, binary, uid):
        self.binary = binary
        self.uid = uid

    @property
    def domain(self):
        return f"gui/{self.uid}"

    @property
    def service(self):
        return self.service_of(LABEL)

    def service_of(self, label):
        return f"{self.domain}/{label}"

    def run(self, *args):
        try:
            proc = subprocess.run([self.binary, *args], capture_output=True, text=True, timeout=TIMEOUT,
                                  stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired) as e:
            return 1, f"{type(e).__name__}: {e}"
        return proc.returncode, (proc.stdout + proc.stderr).strip()

    def loaded(self, label=None):
        code, text = self.run("print", self.service_of(label or LABEL))
        return (text if code == 0 else None)


def _old_labels(paths):
    """[(label, plist path)] of our own plists under another generation's label."""
    out = []
    for label in LABELS[1:]:
        path = plist_path(paths["agents"], label)
        if os.path.lexists(path) and is_ours(path, label):
            out.append((label, path))
    return out


def install(paths, ctl, which, python, current_path, dry_run, out, sleep=time.sleep):
    target = plist_path(paths["agents"])
    if os.path.lexists(target) and not is_ours(target):
        raise Refused(f"{target} was written by another program; it was not overwritten. Check it and remove it "
                      "yourself.")
    if not dry_run and not os.path.exists(ctl.binary):
        raise Refused("autostart uses macOS's launchctl, which was not found here; nothing was written. Start the "
                      "office yourself: python3 bin/server.py")
    path_env, claude, codex = build_path(which, python, current_path)
    log_file = os.path.join(paths["logs"], LOG_NAME)
    data = build_plist(python, ROOT, log_file, path_env, os.path.expanduser("~"),
                       os.environ.get("LANG") or "en_US.UTF-8")
    if not codex:
        out.write("Warning: codex was not found; code reviews are done with Claude.\n")
    old = _old_labels(paths)
    if dry_run:
        out.write(plistlib.dumps(data).decode())
        for label, path in old:
            out.write(f"\n(dry run) the old-name entry would be removed: launchctl bootout {ctl.service_of(label)} "
                      f"(if loaded); would delete: {path}")
        out.write(f"\n(dry run) would write: {target}\n(dry run) would run: launchctl bootout {ctl.service} (if loaded); "
                  f"launchctl bootstrap {ctl.domain} {target}\n")
        return 0
    for label, path in old:  # our plist of another label first: never two of ours at login
        if ctl.loaded(label) is not None:
            ctl.run("bootout", ctl.service_of(label))
        os.unlink(path)
        out.write(f"Removed the autostart under the old name: {path}\n")
    os.makedirs(paths["logs"], exist_ok=True)
    was_loaded = ctl.loaded() is not None
    _write_plist(target, data)
    if was_loaded:
        ctl.run("bootout", ctl.service)
    code, text = 1, ""
    for attempt in range(3):  # right after a bootout launchd may still answer "Input/output error"
        code, text = ctl.run("bootstrap", ctl.domain, target)
        if code == 0:
            break
        sleep(1 + attempt)
    if code != 0:
        raise Refused(f"the plist was written ({target}) but launchctl could not load it: {text}")
    out.write(f"Autostart installed: {target}\nclaude: {claude}\ncodex: {codex or 'none'}\n"
              f"Log: {log_file}\nThe server starts by itself at login. If a server you started by hand is running, "
              "the new one exits (no conflict); to check: python3 bin/autostart.py status\n")
    return 0


def uninstall(paths, ctl, dry_run, out):
    """Removes our plist of every label (the write form's and the older generation's); a foreign file under the write
    form's label is refused (as before), one under an older label is left alone."""
    target = plist_path(paths["agents"])
    if os.path.lexists(target) and not is_ours(target):
        raise Refused(f"{target} was written by another program; it was not removed.")
    ours = ([(LABEL, target)] if os.path.lexists(target) else []) + _old_labels(paths)
    if not ours:
        out.write("Autostart is not installed.\n")
        return 0
    if dry_run:
        for label, path in ours:
            out.write(f"(dry run) would run: launchctl bootout {ctl.service_of(label)}; would delete: {path}\n")
        return 0
    for label, path in ours:
        code, text = ctl.run("bootout", ctl.service_of(label))
        os.unlink(path)
        note = "" if code == 0 else f" (launchctl: {text})"
        out.write(f"Autostart removed: {path}{note}\n")
    out.write(f"The running server was stopped; the log stays: {os.path.join(paths['logs'], LOG_NAME)}\n")
    return 0


def latest_start(log_file):
    """The log lines of the latest server start (after the last start marker of either generation)."""
    try:
        with open(log_file, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - LOG_TAIL))
            text = f.read().decode("utf-8", "replace")
    except OSError:
        return None
    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines) if line.startswith(START_MARKERS)]
    return lines[starts[-1]:] if starts else lines


def status(paths, ctl, out):
    """Reports the write form's label and, when present, our plist or a loaded service under an older label."""
    for label in LABELS:
        target = plist_path(paths["agents"], label)
        primary = label == LABEL
        if not primary and not os.path.lexists(target):
            continue  # no plist under an older label: not worth a line
        info = ctl.loaded(label)
        prefix = "" if primary else f"Old name ({label}): "
        if not os.path.lexists(target):
            out.write(f"{prefix}Autostart: not installed.\n")
        elif is_ours(target, label):
            out.write(f"{prefix}Autostart: installed ({target}).\n")
        else:
            out.write(f"{prefix}Autostart: {target} belongs to another program.\n")
        _launchd_line(info, prefix, out)
    return _log_status(paths, out)


def _log_status(paths, out):
    """What the log says about the latest start."""
    log_file = _log_file(paths)
    lines = latest_start(log_file)
    if lines is None:
        out.write(f"No log: {log_file}\n")
        return 0
    ports = [m.group(1) for m in (PORT_LINE.search(line) for line in lines) if m]
    out.write(f"Page: http://127.0.0.1:{ports[-1]}\n" if ports else "Page: no port was written at the last start.\n")
    if any("already running" in line for line in lines):
        out.write("Note: at the last start another office server was already running, so the new one exited.\n")
    errors = [line for line in lines if line.startswith(VAULT_ERRORS)]
    out.write(f"Obsidian access: {errors[-1]}\n" if errors else
              "Obsidian access: no problem was written at the last start.\n")
    return 0


def _log_file(paths):
    """The server log to read: the configured folder's; with the default folder, the newest log among the folder's
    generations (an install under the older names logs to the older folder)."""
    log_file = os.path.join(paths["logs"], LOG_NAME)
    if paths["logs"] != LOG_DIR:
        return log_file
    found = [os.path.join(d, LOG_NAME) for d in LOG_DIRS if os.path.isfile(os.path.join(d, LOG_NAME))]
    return max(found, key=os.path.getmtime) if found else log_file


def _launchd_line(info, prefix, out):
    if info is None:
        out.write(f"{prefix}launchd: not loaded.\n")
    else:
        state = re.search(r"^\s*state = (\S+)", info, re.M)
        pid = re.search(r"^\s*pid = (\d+)", info, re.M)
        last = re.search(r"^\s*last exit code = (.+)$", info, re.M)
        parts = [f"state {state.group(1)}" if state else "state unknown"]
        if pid:
            parts.append(f"pid {pid.group(1)}")
        if last:
            parts.append(f"last exit code {last.group(1).strip()}")
        out.write(f"{prefix}launchd: loaded, " + ", ".join(parts) + ".\n")


def _main_systemd(command, dry_run, systemctl, folder, logs, which, current_path, out, sleep):
    if command == "status":
        systemd.status(systemctl, folder, out)
        return _log_status({"logs": logs}, out)
    if command == "uninstall":
        if systemd.uninstall(systemctl, folder, dry_run, out, Refused):
            out.write(f"The running server was stopped; the log stays: {os.path.join(logs, LOG_NAME)}\n")
        return 0
    path_env, claude, codex = build_path(which, sys.executable, current_path)
    log_file = os.path.join(logs, LOG_NAME)
    env = {"PATH": path_env, "LANG": os.environ.get("LANG") or "C.UTF-8", MARKER: "1"}
    try:
        text = systemd.build_unit(sys.executable, os.path.join(ROOT, "bin", "server.py"), ROOT, log_file, env, THROTTLE)
    except ValueError as e:
        raise Refused(f"{e}; nothing was written") from e
    systemd.install(systemctl, folder, text, logs, dry_run, out, Refused, sleep)
    if not dry_run:
        out.write(f"claude: {claude}\ncodex: {codex or 'none'}\nLog: {log_file}\nThe server starts by itself at login. "
                  "To check: python3 bin/autostart.py status\n")
    return 0


def main(argv, agents_dir=None, log_dir=None, launchctl=LAUNCHCTL, uid=None, which=shutil.which,
         current_path=None, out=None, err=None, sleep=time.sleep, systemctl=None, unit_dir=None):
    out, err = out or sys.stdout, err or sys.stderr
    p = argparse.ArgumentParser(prog="autostart.py", description="Start the office server at login (macOS, Linux).")
    p.add_argument("komut", choices=("install", "uninstall", "status"))
    p.add_argument("--dry-run", action="store_true", help="print what would be done; change nothing")
    args = p.parse_args(argv[1:])
    paths = {"agents": agents_dir or AGENTS_DIR, "logs": log_dir or LOG_DIR}
    ctl = Launchctl(launchctl, os.getuid() if uid is None else uid)
    if systemctl is None and LINUX and launchctl == LAUNCHCTL:
        systemctl = systemd.SYSTEMCTL  # also when it is missing: each command then says so, never launchd's words
    try:
        if systemctl:
            return _main_systemd(args.komut, args.dry_run, systemctl, unit_dir or systemd.UNIT_DIR, paths["logs"], which,
                                 current_path, out, sleep)
        if args.komut == "install":
            return install(paths, ctl, which, sys.executable, current_path, args.dry_run, out, sleep)
        if args.komut == "uninstall":
            return uninstall(paths, ctl, args.dry_run, out)
        return status(paths, ctl, out)
    except Refused as e:
        err.write(f"REFUSED: {e}\n")
        return 1
    except OSError as e:
        err.write(f"REFUSED: {type(e).__name__}: {e}\n")
        return 1


if __name__ == "__main__":
    local_programs()
    sys.exit(main(sys.argv))
