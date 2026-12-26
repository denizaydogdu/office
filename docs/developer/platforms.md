# Linux and Windows: what the office depends on

Ofis is supported on macOS only. This page lists what stands in the way elsewhere, and what a first trial on Linux showed
(2026-12-24). It is an inventory, not a promise of support.

**In short:** on Linux the core already runs, and since 2026-12-26 it starts at login and shows the computer's numbers; what is
missing is confinement and the key store. On Windows the server does not start; Windows' own Linux (WSL2) is the shorter way and was not tried.

## The Linux trial

A clean copy of the repository in a throwaway container: Debian, Python 3.13, git and Node.js, no network, a normal user, no
`claude`. The 19 test files closest to the system ran (1106 tests, 34 skipped); the page's tests and the rest did not.

- 1103 passed or were skipped. The other 3 (two in `test_dis_kodlayici`, one in `test_codex_runner`) need `sandbox-exec`.
- `install.sh` warns that this is not macOS and starts the server; the setup page answers.
- Most of these tests use a fake `claude` and recorded command output. **No real Claude session ran on Linux**, so background
  sessions (`claude --bg`), their permissions and a job from start to end are unknown there.

## Dependency by dependency

| Dependency | Where | Linux | Windows |
|---|---|---|---|
| Start at login: launchd | `bin/autostart.py` | Works (2026-12-26): a systemd user service, `bin/autostart_systemd.py`. Without systemd `install` writes nothing and the setup page does not offer it | Missing. Needs a Task Scheduler entry |
| Confinement: `/usr/bin/sandbox-exec` | `bin/dis_kodlayici.py`, `bin/acceptance.py` | Missing. The external coder does not start and its Check is refused. Needs an equal of the profile (bubblewrap or Landlock) that passes the same canary tests | Missing, no close equal |
| Codex's own sandbox | `bin/codex_runner.py` | Codex has one for Linux; the office's probe was not tried with it. The Check still needs the row above | Not tried |
| Key store: `/usr/bin/security` (Keychain) | `bin/sdk_kosucu.py` | Missing. An API credit run stops with "anahtar okunamadı" before Claude starts. Needs libsecret (`secret-tool`) or another store that keeps the key out of files and logs | Missing. Needs Credential Manager |
| Computer numbers: `sysctl`, `vm_stat`, `memory_pressure`, `pmset` | `bin/sistem.py` | Works (2026-12-26), from `/proc` and `/sys`; there is no memory pressure level, so the colour follows the load alone. The battery was tried with made-up files only | All missing |
| Processes: sessions, process groups, `ps` with `lstart` | `bin/kontrol.py`, `bin/api_kredisi.py`, `bin/dis_kodlayici.py`, `bin/yurutucu.py` | Works | Missing: `os.killpg`, `SIGKILL` and `ps` do not exist. Stopping a job safely needs Job Objects |
| File locks: `fcntl` | `bin/jobs.py`, `bin/server.py` and others | Works | Missing, imported at the start: the server does not open |
| Checks: `/bin/bash -lc` | `bin/kontrol.py` | Works | No bash; a project's Checks would differ too |
| Safe replace after a power cut | `bin/durable.py` | `fsync` instead of macOS's barrier: the branch exists, a power cut was not tried | A folder cannot be opened for `fsync` |
| Opening files without following links (`O_NOFOLLOW`, `dir_fd`) | `bin/acceptance.py`, `bin/denetci.py` | Works | Missing |
| Upper and lower case in paths | `bin/yasaklar.py`, `bin/guard.py` | Paths differ by case. The privacy words are matched without case (`bin/yasaklar.py`); the guard's path rules were not reviewed for this | As on macOS, plus drive letters and `\\` |
| Finding the Obsidian vaults | `bin/first_run.py` | Not found: only the macOS place is read. The folder can be typed | The same |
| Log folder `~/Library/Logs` | `bin/names.py` | Used only by autostart | The same |
| Privacy permission for `~/Documents` | `bin/server.py` | Not needed | Not needed |

## What stays closed

A path without its protection does not run with less of it: without `sandbox-exec` the external coder and the isolated projects
refuse to work, and without the Keychain the API credit stops before a session starts. A port keeps that rule.

## If Linux is taken up

1. One real job from start to end with a logged-in `claude`: this decides whether the rest is worth doing.
2. Done (2026-12-26): a systemd user service, and the computer's numbers from `/proc`. Tried on Ubuntu 24.04 with a real systemd:
   install, a restart after a killed server, uninstall; a process of the service lived through a restart, and died without
   `KillMode=process`. Not tried: a real login, and WSL2.
3. A key store for the API credit.
4. Confinement for the external coder, last: it is the largest part, and the office works without it.

## If Windows is taken up

The way chosen (the owner, 2026-12-26): run the office inside WSL2 and open its page in the Windows browser, not a native port.

1. The Linux list above, starting with its first step.
2. A trial on a real Windows computer, because none was used so far: the page from the Windows browser, projects and Obsidian
   notes that stay in Windows folders, and start at login.
3. A setup guide for Windows after that trial. Until then the README has [untried steps](../../README.md#trying-it-on-windows-wsl2) for
   anyone who wants to be the first (the owner, 2026-12-26).
