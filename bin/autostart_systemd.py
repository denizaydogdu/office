"""Start the office server at login on Linux (also inside Windows' WSL2): a systemd user service.

bin/autostart.py calls this in place of launchd when the computer runs Linux; the commands are the same (install,
uninstall, status, --dry-run). The unit is ~/.config/systemd/user/office.service (XDG_CONFIG_HOME). Restart=on-failure restarts the server
after a crash but not after a clean exit, like the LaunchAgent. KillMode=process: a restart ends the server alone; by
default systemd would also kill every job session the server had started. The log is opened for appending, so
the server's own rotation works (server.LogRotator). Our unit is recognised by its marker line; another file of that name is
never touched. A user service runs from the first login to the last logout.
"""
import os
import re
import subprocess
import tempfile
import time

import names

UNIT = "office.service"
SYSTEMCTL = "systemctl"  # looked up on PATH


def unit_dir(env=os.environ):
    """systemd's own folder for a user's units: under XDG_CONFIG_HOME when that is an absolute path, else ~/.config."""
    base = env.get("XDG_CONFIG_HOME") or ""
    return os.path.join(base if os.path.isabs(base) else os.path.expanduser("~/.config"), "systemd", "user")


UNIT_DIR = unit_dir()
MARKER_LINE = f"# {names.AUTOSTART_MARKER}=1"
TIMEOUT = 30
START_WAIT = 4  # seconds


def unit_path(folder):
    return os.path.join(folder, UNIT)


def is_ours(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.readline().rstrip("\n") == MARKER_LINE
    except (OSError, UnicodeDecodeError):
        return False


def _link(folder):
    """The link `enable` makes (WantedBy=default.target): without it nothing starts at login."""
    return os.path.join(folder, "default.target.wants", UNIT)


def installed(folder):
    return is_ours(unit_path(folder)) and os.path.lexists(_link(folder))


def _plain(value):
    """A value as systemd reads it back: % starts a specifier. A line break would start another setting."""
    if re.search(r"[\x00-\x1f\x7f]", value):
        raise ValueError("a path or the PATH holds a control character")
    return value.replace("%", "%%")


def _quoted(value):
    return '"' + _plain(value).replace("\\", "\\\\").replace('"', '\\"') + '"'


def build_unit(python, server, root, log_file, env, throttle):
    lines = [MARKER_LINE, "[Unit]", "Description=Office server", "", "[Service]", "Type=exec",  # a start fails when python cannot be run
             # $ would be read as a variable in a command line (not in the settings below)
             f"ExecStart={_quoted(python).replace('$', '$$')} {_quoted(server).replace('$', '$$')}",
             f"WorkingDirectory={_plain(root)}"]
    lines += [f"Environment={_quoted(f'{k}={v}')}" for k, v in env.items()]
    lines += ["Restart=on-failure", f"RestartSec={throttle}", "KillMode=process", f"StandardOutput=append:{_plain(log_file)}",
              f"StandardError=append:{_plain(log_file)}", "", "[Install]", "WantedBy=default.target", ""]
    return "\n".join(lines)


def run(systemctl, *args):
    try:
        proc = subprocess.run([systemctl, "--user", *args], capture_output=True, encoding="utf-8",
                              errors="replace", timeout=TIMEOUT, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, f"{type(e).__name__}: {e}"
    # a warning beside a good answer must not be read as part of it
    return proc.returncode, (proc.stdout if proc.returncode == 0 else proc.stdout + proc.stderr).strip()


def answers(systemctl=SYSTEMCTL):
    """True when this user's systemd is running: the program alone is not enough (a container, WSL without systemd)."""
    return _alive(systemctl)[0] == 0


def _alive(systemctl):
    """Asks for the version only: show-environment would put the user's variables, secrets too, into an error text."""
    return run(systemctl, "show", "-p", "Version", "--value")


def _check_loaded(systemctl, target, refused):
    """Refuses when systemd takes office.service from another file than ours: our commands would act on that one."""
    code, answer = run(systemctl, "show", UNIT, "-p", "FragmentPath", "--value")
    if code != 0:
        raise refused(f"systemd could not say whether another {UNIT} exists, so nothing was changed: {answer}")
    if answer and os.path.realpath(answer) != os.path.realpath(target):
        raise refused(f"another {UNIT} is already there ({answer}); nothing was changed.")


def install(systemctl, folder, text, log_dir, dry_run, out, refused, sleep=time.sleep):
    target = unit_path(folder)
    if os.path.lexists(target) and not is_ours(target):
        raise refused(f"{target} was written by another program; it was not overwritten. Check it and remove it yourself.")
    if dry_run:
        out.write(f"{text}\n(dry run) would write: {target}\n(dry run) would run: systemctl --user daemon-reload; "
                  f"systemctl --user enable {UNIT}; systemctl --user restart {UNIT}\n")
        return
    code, answer = _alive(systemctl)
    if code != 0:
        raise refused("systemd does not answer for this user, so nothing was written (in WSL, turn systemd on in "
                      f"/etc/wsl.conf). Start the office yourself: python3 bin/server.py\n{answer}")
    _check_loaded(systemctl, target, refused)
    os.makedirs(log_dir, exist_ok=True)
    os.makedirs(folder, exist_ok=True)
    enabled = os.path.lexists(_link(folder))
    old = None
    if os.path.lexists(target):
        with open(target, encoding="utf-8") as f:
            old = f.read()
    _write(folder, target, text)
    for args in (("daemon-reload",), ("enable", UNIT)):
        code, answer = run(systemctl, *args)
        if code != 0:  # a unit that is not enabled must not look installed
            if not enabled:  # a failed or timed out enable may have made its link
                run(systemctl, "disable", UNIT)
                if os.path.lexists(_link(folder)):
                    os.unlink(_link(folder))
            if old is None:
                os.unlink(target)
            else:
                _write(folder, target, old)
            run(systemctl, "daemon-reload")
            raise refused(f"'systemctl --user {' '.join(args)}' failed; {target} is as it was before: {answer}")
    code, answer = run(systemctl, "restart", UNIT)
    if code != 0:
        raise refused(f"the start at login is set ({target}), but the server could not be started now: {answer}")
    sleep(START_WAIT)  # systemd answers once python runs; the server may still stop at once
    code, state = run(systemctl, "show", UNIT, "-p", "ActiveState", "--value")
    if code != 0 or state != "active":
        raise refused(f"the start at login is set ({target}), but the server is not running (systemd: {state or 'no answer'}). "
                      f"See the log in {log_dir}")
    out.write(f"Autostart installed: {target}\n")


def _write(folder, target, text):
    fd, tmp = tempfile.mkstemp(prefix=".", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, 0o644)
        os.replace(tmp, target)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def uninstall(systemctl, folder, dry_run, out, refused):
    """True when our unit was (or, on a dry run, would be) removed."""
    target = unit_path(folder)
    if not os.path.lexists(target):
        out.write("Autostart is not installed.\n")
        return False
    if not is_ours(target):
        raise refused(f"{target} was written by another program; it was not removed.")
    if dry_run:
        out.write(f"(dry run) would run: systemctl --user stop {UNIT}; systemctl --user disable {UNIT}; would delete: {target}\n")
        return False
    _check_loaded(systemctl, target, refused)
    code, answer = run(systemctl, "stop", UNIT)  # first: when it fails, the start at login is still whole
    if code != 0:
        raise refused(f"the service could not be stopped, so {target} stays: {answer}")
    code, answer = run(systemctl, "disable", UNIT)
    if code != 0:
        raise refused(f"the server was stopped, but its start at login could not be removed; {target} stays: {answer}")
    os.unlink(target)
    code, answer = run(systemctl, "daemon-reload")
    out.write(f"Autostart removed: {target}\n")
    if code != 0:
        out.write(f"Warning: systemd could not reload, so it may still list {UNIT} until the next login: {answer}\n")
    return True


def status(systemctl, folder, out):
    target = unit_path(folder)
    if not os.path.lexists(target):
        out.write("Autostart: not installed.\n")
    elif is_ours(target) and not installed(folder):
        out.write(f"Autostart: {target} is there but not enabled, so the office does not start at login. Run install again.\n")
    elif is_ours(target):
        out.write(f"Autostart: installed ({target}).\n")
    else:
        out.write(f"Autostart: {target} belongs to another program.\n")
    code, answer = run(systemctl, "show", UNIT, "-p", "ActiveState", "-p", "MainPID", "-p", "ExecMainStatus")
    values = dict(line.split("=", 1) for line in answer.splitlines() if "=" in line) if code == 0 else {}
    if not values:
        out.write("systemd: no answer.\n")
        return
    pid = values.get("MainPID", "0")
    out.write(f"systemd: {values.get('ActiveState', 'unknown')}" + (f", pid {pid}" if pid != "0" else "") +
              f", last exit code {values.get('ExecMainStatus', '?')}.\n")
