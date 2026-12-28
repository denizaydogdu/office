"""The folders Claude Code does not trust yet, and the owner's one click that asks about one of them.

Claude refuses a background session in a folder the owner has not accepted (launch.folder_trusted), so a job there waits.
The page shows these folders in the top bar (GET /api/guven); "Aç ve onayla" (POST /api/guven {ad}) opens the Terminal in
that folder with Claude's own question, which the office never answers.

Under a parent folder the owner has trusted Claude never shows that question, while its background sessions still need
the folder's own record. Only there "Onayla" (POST {ad, onayla: true}, after the page's own question that names the folder;
the owner's decision of 2026-12-27) writes the record itself (approve): that one folder, with a backup, under Claude's
lock. Every other folder keeps Claude's question. The page sends a project's name, never a path or a command.
"""
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

import ayarlar
import dil
import launch
import names

M = dil.Metin
LOCK_WAIT_S = 5
OPEN = "/usr/bin/open"
OFFICE = ""  # the name of the office's own folder (the CEO works there)


def folders(cfg):
    """[(name, path)] of the office itself and every project."""
    projects = (cfg or {}).get(names.CONFIG.PROJECTS)
    projects = projects if isinstance(projects, dict) else {}
    return [(OFFICE, launch.ROOT)] + [(name, entry.get(names.CONFIG.PROJECTS.PATH)) for name, entry in projects.items()
                                      if isinstance(entry, dict) and isinstance(entry.get(names.CONFIG.PROJECTS.PATH), str)]


def can_open():
    return sys.platform == "darwin" and os.path.isfile(OPEN)


def waiting(cfg):
    """{klasorler: [{ad, komut, yol, sorulmaz}], onayli: [ad], acilabilir}: only the folders known to be untrusted wait (unknown =
    Claude decides); onayli = the trusted ones, so the page tells an approval from a removed project."""
    out, approved = [], []
    for name, path in folders(cfg):
        trusted, command = ayarlar.guven(path)
        if trusted is False:
            real = os.path.realpath(os.path.expanduser(path))
            out.append({"ad": name, "komut": command, "yol": real, "sorulmaz": not_asked(real)})
        elif trusted:
            approved.append(name)
    return {"klasorler": out, "onayli": approved, "acilabilir": can_open()}


def not_asked(real):
    """True when a parent folder is trusted: Claude then opens here without its question."""
    parent = os.path.dirname(real)
    while parent != os.path.dirname(parent):
        if launch.folder_trusted(parent) is True:
            return True
        parent = os.path.dirname(parent)
    return False


class _ClaudeLock:
    """The lock Claude Code itself takes to write its config: the folder <config>.lock, stale after 10 seconds."""

    def __init__(self, config):
        self.path = f"{config}.lock"

    def __enter__(self):
        end = time.monotonic() + LOCK_WAIT_S
        while True:
            try:
                os.mkdir(self.path)
                return self
            except FileExistsError:
                try:
                    if time.time() - os.stat(self.path).st_mtime > 10:
                        os.rmdir(self.path)
                        continue
                except FileNotFoundError:
                    continue
                if time.monotonic() > end:
                    raise
                time.sleep(0.05)

    def __exit__(self, *exc):
        try:
            os.rmdir(self.path)
        except OSError:
            pass


def _write(target, data, mode):
    fd, draft = tempfile.mkstemp(dir=os.path.dirname(target), prefix=".office-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(draft, mode)
        os.replace(draft, target)
    except OSError:
        os.unlink(draft)
        raise


def approve(cfg, state_dir, name):
    """Writes the owner's yes for one folder Claude will not ask about -> (status, body)."""
    path = dict(folders(cfg)).get(name) if isinstance(name, str) else None
    if path is None:
        return 404, {"error": "unknown project"}
    trusted, command = ayarlar.guven(path)
    if trusted is not False:
        return 200, {"tamam": True, "guven": trusted}
    real, config = os.path.realpath(os.path.expanduser(path)), os.path.realpath(launch.claude_config_path())
    if not os.path.isdir(real) or launch.is_forbidden_path(real) or not not_asked(real):
        return 409, {"error": "Claude asks about this folder itself", "komut": command}
    try:
        with _ClaudeLock(config):
            with open(config, "rb") as f:
                before = f.read()
            data = json.loads(before)
            projects = data.setdefault("projects", {})
            projects.setdefault(real, {})["hasTrustDialogAccepted"] = True
            backup = os.path.join(state_dir, "trust")
            os.makedirs(backup, mode=0o700, exist_ok=True)
            _write(os.path.join(backup, "claude.json.backup"), before, 0o600)
            with open(config, "rb") as f:
                if f.read() != before:  # a program that does not take the lock wrote meanwhile: its data stays
                    raise OSError("the config changed")
            _write(config, json.dumps(data, indent=2, ensure_ascii=False).encode("utf-8"), os.stat(config).st_mode & 0o777)
    except (OSError, ValueError, AttributeError, TypeError):
        return 500, {"error": "Claude's config could not be written", "komut": command}
    return 200, {"tamam": True, "guven": launch.folder_trusted(real)}


def script(path, claude, cfg):
    """The Terminal window's commands: what to do, then Claude in the folder."""
    say = dil.cevir(M("Claude bu klasöre güvenip güvenmediğini soracak. Yes (evet) seçeneğini seç, sonra /exit yaz."), cfg)
    return (f"#!/bin/sh\ncd {shlex.quote(path)} || exit 1\nclear\n"
            f"printf '%s\\n\\n' {shlex.quote(say)}\nexec {shlex.quote(claude)}\n")


def ask(cfg, state_dir, name, run=subprocess.run):
    """Opens the Terminal for one untrusted folder -> (status, body)."""
    path = dict(folders(cfg)).get(name) if isinstance(name, str) else None
    if path is None:
        return 404, {"error": "unknown project"}
    trusted, command = ayarlar.guven(path)
    if trusted is not False:
        return 200, {"tamam": True, "guven": trusted}
    real, claude = os.path.realpath(os.path.expanduser(path)), shutil.which("claude")
    if not can_open() or claude is None or not os.path.isdir(real):
        return 409, {"error": "the Terminal cannot be opened", "komut": command}
    folder = os.path.join(state_dir, "trust")
    # one file per folder: a second click for another folder never changes the script the Terminal is about to read
    target = os.path.join(folder, f"{hashlib.sha256(real.encode()).hexdigest()[:16]}.command")
    try:
        os.makedirs(folder, mode=0o700, exist_ok=True)
        fd, draft = tempfile.mkstemp(dir=folder, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(script(real, claude, cfg))
            os.chmod(draft, 0o700)
            os.replace(draft, target)
        except OSError:
            os.unlink(draft)
            raise
        done = run([OPEN, "-a", "Terminal", target], capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return 500, {"error": "the Terminal could not be opened", "komut": command}
    if done.returncode != 0:
        return 500, {"error": "the Terminal could not be opened", "komut": command}
    return 202, {"tamam": True, "guven": False}
