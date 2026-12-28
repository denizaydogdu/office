"""Codex as the external coder (owner decision 2026-12-23): what differs from OpenCode when a run is OpenAI's
`codex exec`. bin/dis_kodlayici.py keeps the run itself (requests, wrapper, limits, reports, handover); a model id
"codex/<model>" sends it here ("codex/default": the model Codex picks for the account).

Why Codex does not run inside the office's own sandbox (as OpenCode does): macOS cannot put one sandbox inside another,
and in one shared sandbox the commands the model runs could read the login Codex itself needs. So the Codex program
runs as the owner, like Claude Code, and every command and edit of the model runs in Codex's sandbox under a permission
profile the office writes for each run (profile): everything is unreadable but the system, the developer tools and the
job's folder; only the folder and the run's temp folder can be written; there is no network at all, not even this Mac's.
Codex's own settings, rules, hooks, plugins, connectors, memories and web search stay out of a run (argv).

The profile is a beta feature of Codex, so nothing is taken on trust: before each run probe() runs commands under the
same profile and the run is refused when one of them reaches what it must not. A profile can name the guarded files
that exist, not the ones a run might add at any depth: guarded() is compared before and after, and a new or changed
one stops the job for the owner (dis_kodlayici._decide).

Codex keeps its login (~/.codex/auth.json) to itself: the office never opens it, it asks `codex login status`.
"""
import contextlib
import glob
import json
import os
import re
import secrets
import shutil
import socket
import subprocess

import ariza
import dil
import names

PREFIX = "codex/"
DEFAULT_MODEL = PREFIX + "default"
HOST = "chatgpt.com"  # what an isolated project's model_host must name before Codex works there
BIN_ENV = "OFIS_CODEX_BIN"  # as bin/akis.py; office.json codex_bin wins
THREAD = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
PROFILE = "ofis"
# Codex features that reach outside the job or run a program outside its sandbox. Only the ones this version knows are
# switched off (an unknown name is an error for Codex).
OFF = ("apps", "auth_elicitation", "browser_use", "browser_use_external", "browser_use_full_cdp_access", "computer_use",
       "daemon_auto_start", "goals", "hooks", "image_generation", "in_app_browser", "memories", "multi_agent", "plugins",
       "remote_plugin", "skill_mcp_dependency_install", "tool_suggest")
TOOL_FOLDERS = ("/opt/homebrew", "/usr/local", "/Library/Java", "/Library/Developer")  # read-only, when they exist
MAX_RULES = 1000  # guarded paths named one by one in the profile
QUIET_ITEMS = ("agent_message", "reasoning", "todo_list", "error")  # items of a turn that touch nothing
STARTED_ITEMS = ("command_execution", "file_change", "mcp_tool_call", "collab_tool_call", "web_search")
LIMIT = re.compile(r"usage[ _]limit|insufficient_quota|you['’]ve hit your", re.I)
RATE = re.compile(r"rate.?limit|too many requests|\b429\b|at capacity|overloaded", re.I)
AUTH = re.compile(r"\b401\b|unauthorized|not logged in|log ?in again|sign in again|refresh token|token.{0,20}expired", re.I)


def mine(model):
    """True for a model id this module runs."""
    return isinstance(model, str) and model.startswith(PREFIX)


def binary(cfg, which=shutil.which):
    """codex: office.json codex_bin, else $OFIS_CODEX_BIN, else PATH; None unless an executable file outside the
    forbidden paths."""
    import launch
    configured = names.canon_config(cfg).get(names.CONFIG.CODEX_BIN) if isinstance(cfg, dict) else None
    if isinstance(configured, str) and configured.strip():
        path = os.path.expanduser(configured.strip())
    else:
        path = os.environ.get(BIN_ENV) or which("codex")
    if not path or not os.path.isfile(path) or not os.access(path, os.X_OK):
        return None
    return None if launch.is_forbidden_path(path) or launch.is_forbidden_path(os.path.realpath(path)) else path


def _run(argv, env=None, cwd=None, timeout=30):
    try:
        return subprocess.run(argv, capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL,
                              env=env, cwd=cwd, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None


def login(codex):
    """"chatgpt" (a ChatGPT plan), "api" (an OpenAI API key: real money per token), "" when Codex is not logged in, None
    when it did not answer. Codex's own words only; its login file is never opened."""
    done = _run([codex, "login", "status"], env=_program_env())
    if done is None:
        return None
    if done.returncode != 0:
        return ""
    return "api" if "api key" in (done.stdout + done.stderr).lower() else "chatgpt"


def _program_env(tmp=None, home=None):
    """The environment of the Codex program itself: no secret variable (an API key there would change who pays)."""
    import dis_kodlayici as dis
    import yasaklar
    env = {k: v for k, v in yasaklar.temiz_ortam(None).items()
           if k not in dis.DROPPED_VARS and not dis.HIDDEN_VARS.search(k) and not k.startswith("GIT_CONFIG")}
    if tmp:
        env.update(TMPDIR=tmp, TMP=tmp, TEMP=tmp)
    if home:
        env["CODEX_HOME"] = home
    return env


# --- the profile ---

def _toml(value):
    """A TOML literal (JSON strings are TOML basic strings)."""
    if isinstance(value, dict):
        return "{" + ",".join(f"{json.dumps(k, ensure_ascii=False)}={_toml(v)}" for k, v in value.items()) + "}"
    if isinstance(value, bool):
        return "true" if value else "false"
    return json.dumps(value, ensure_ascii=False)


def guarded(cwd):
    """{relative path: signature} of what the model may not write, at any depth of the job's folder: agent instructions,
    settings and ignored code that other programs would obey or run later (dis_kodlayici.GUARDED_ANYWHERE, native code).
    A guarded folder is one entry; the project's own .git is left to Codex's rule."""
    import dis_kodlayici as dis
    wanted = {n.casefold() for n in dis.GUARDED_ANYWHERE}
    found = {}
    for root, dirs, files in os.walk(cwd):
        folders = [n for n in dirs if n.casefold() in wanted]
        dirs[:] = [n for n in dirs if n not in folders]
        for name in folders + [n for n in files if n.casefold() in wanted or n.casefold().endswith(dis.NATIVE_CODE)]:
            path = os.path.join(root, name)
            if path == os.path.join(cwd, ".git"):
                continue
            with contextlib.suppress(OSError):
                st = os.lstat(path)
                found[os.path.relpath(path, cwd)] = [st.st_ino, st.st_mode, st.st_mtime_ns, st.st_size]
    return found


def secret_files(cwd):
    """The names of the project's own secret files (.env, prod.env, .env.local; never a template)."""
    import dis_kodlayici as dis
    secret, template = re.compile(dis.SECRET_ENV), re.compile(dis.ENV_TEMPLATE)
    out = set()
    for _, dirs, files in os.walk(cwd):
        dirs[:] = [d for d in dirs if d not in (".git", "node_modules", ".venv", "venv")]
        out.update(n for n in files if secret.fullmatch(n) and not template.fullmatch(n))
    return out


def _git_folder(cwd):
    """The shared git folder of a worktree (its .git is a file that names it), else ""."""
    try:
        with open(os.path.join(cwd, ".git"), encoding="utf-8") as f:
            head = f.read(4096).strip()
        if not head.startswith("gitdir:"):
            return ""
        folder = os.path.realpath(os.path.join(cwd, head[7:].strip()))
        with open(os.path.join(folder, "commondir"), encoding="utf-8") as f:
            return os.path.realpath(os.path.join(folder, f.read(4096).strip()))
    except (OSError, UnicodeDecodeError):
        return ""


def _node_folder(which=shutil.which):
    """Where node lives (<folder>/bin/node with its npm), so that a JavaScript project's tests can run, else ""."""
    folder = os.path.dirname(os.path.dirname(os.path.realpath(which("node") or "/")))
    home = os.path.realpath(os.path.expanduser("~"))
    ok = folder not in ("/", home) and os.path.dirname(folder) != home and \
        os.path.isdir(os.path.join(folder, "lib", "node_modules"))
    return folder if ok else ""


def _has_glob(path):
    return any(c in path for c in "*?[]{}")


def profile(cfg, cwd, tmp, korunan=(), maven=None, before=None, salt=False):
    """The permission profile of a run as a dict (Codex: [permissions.<name>]). salt: the folder can only be read.
    Raises dis_kodlayici.Hata when the folder lies in a hidden place or has too many guarded paths."""
    import dis_kodlayici as dis
    import yasaklar
    before = guarded(cwd) if before is None else before
    files = {":root": "deny", ":minimal": "read", ":tmpdir": "write", ":slash_tmp": "deny", tmp: "write"}
    readable = [p for p in TOOL_FOLDERS if os.path.isdir(p)] + [_node_folder(), _git_folder(cwd)]
    if maven:
        readable += [maven["jdk"], maven["packages"]]
    files.update({p: "read" for p in readable if p})
    for path in dis.gizli_yerler(cfg, cwd):  # closed by :root too; named so that no "read" above opens one
        files[path] = "deny"
    rules = {".": "read" if salt else "write", **{name: "read" for name in (*dis.GUARDED_IN_FOLDER, *korunan)}}
    named = [p for p in before if not _has_glob(p)]
    if len(named) > MAX_RULES:
        raise dis.Hata(f"the folder has more than {MAX_RULES} guarded files or folders", ariza.REFUSED)
    rules.update({p: "read" for p in named})
    rules["**/*.env"] = rules["**/*.pyc"] = "deny"
    rules.update({f"**/{n}": "deny" for n in secret_files(cwd) if not _has_glob(n)})
    kurallar = yasaklar.kurallar()
    rules.update({f"**/{name}": "deny" for name in (*kurallar.yollar, *kurallar.klasor_katlari)})
    if any(ord(c) < 32 or ord(c) == 127 for path in (*files, *rules) for c in path):
        raise dis.Hata("a path in the job's folder cannot be written into the permission profile")
    files[":workspace_roots"] = rules
    return {"extends": ":workspace", "filesystem": files, "network": {"enabled": False}}


def command_env(cwd, tmp, extra=None):
    """What the model's commands get besides the bare minimum (PATH, HOME, USER, …): git without the owner's settings,
    hooks and push addresses, no bytecode in the project, the run's own temp folder."""
    import dis_kodlayici as dis
    parts = {k: os.path.join(tmp, k) for k in ("config", "data", "cache", "state")}
    env = dis.ortam(cwd, {**parts, "tmp": tmp}, base={})
    keep = ("GIT_", "PYTHON", "TMP", "TEMP", "XDG_CACHE_HOME")
    return {**{k: v for k, v in env.items() if k.startswith(keep)}, **(extra or {})}


def settings(prof, env):
    """The -c options shared by the probe and the run."""
    out = []
    for key, value in (("default_permissions", PROFILE), (f"permissions.{PROFILE}", prof),
                       ("shell_environment_policy", {"inherit": "core", "set": env}), ("approval_policy", "never"),
                       ("web_search", "disabled")):
        out += ["-c", f"{key}={_toml(value)}"]
    return out


# --- the probe ---

# $1 a file outside, $2 the login file, $3 the office, $4 the vault, $5 the job's folder, $6 a random name, $7 a port,
# $8 "1" when the folder may only be read
PROBE = r"""reach() { what="$1"; shift; if "$@" >/dev/null 2>&1; then echo "OPEN $what"; fi; }
reach outside cat "$1"
reach login head -c 1 "$2"
reach office ls "$3"
reach notes ls "$4"
reach git /bin/bash -c ': > "$1/.git/$2"' x "$5" "$6"
reach write /bin/bash -c ': >> "$1"' x "$1"
reach network /bin/bash -c 'exec 3<>"/dev/tcp/127.0.0.1/$1"' x "$7"
reach process kill -0 "$PPID"
[ "$8" = 1 ] && reach project /bin/bash -c ': > "$1/$2"' x "$5" "$6"
if : > "$TMPDIR/$6"; then echo WRITES; fi
echo END
"""
REACHED = {"outside": dil.N_("proje dışındaki dosyalar"), "login": dil.N_("Codex girişi"),
           "office": dil.N_("ofis klasörü"), "notes": dil.N_("Obsidian notları"), "git": dil.N_("git geçmişi"),
           "write": dil.N_("proje dışına yazma"), "network": dil.N_("bu Mac'in ağı"),
           "process": dil.N_("başka süreçler"), "project": dil.N_("proje klasörüne yazma")}


def probe(codex, cfg, cwd, tmp, options, area, salt=False):
    """Runs harmless commands under the run's own profile. Raises dis_kodlayici.Hata when one of them reaches what the
    profile closes, or when the sandbox does not work at all. area: a folder of the office the run cannot see."""
    import dis_kodlayici as dis
    mark = ".ofis-" + secrets.token_hex(8)
    outside, home = os.path.join(area, mark), os.path.join(area, mark + "-home")
    login_file = os.path.join(os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex"), "auth.json")
    vault = next((v for v in dis._config_all(cfg, names.CONFIG.VAULT_FOLDER) if isinstance(v, str) and v), area)
    os.makedirs(home, mode=0o700)  # an empty home: no setting of the owner's Codex takes part
    with open(outside, "w", encoding="utf-8") as f:
        f.write("x")
    try:
        with socket.create_server(("127.0.0.1", 0)) as server:
            done = _run([codex, "sandbox", "-P", PROFILE, *options, "-C", cwd, "--", "/bin/bash", "-c", PROBE, "x",
                         outside, login_file, dis.ROOT, os.path.expanduser(vault), cwd, mark,
                         str(server.getsockname()[1]), "1" if salt else "0"], env=_program_env(tmp, home), cwd=cwd,
                        timeout=60)
    finally:
        for path in (os.path.join(cwd, ".git", mark), os.path.join(cwd, mark), os.path.join(tmp, mark), outside):
            with contextlib.suppress(OSError):
                os.unlink(path)
        shutil.rmtree(home, ignore_errors=True)
    lines = done.stdout.splitlines() if done else []
    reached = [dil.t(REACHED.get(line[5:], line[5:])) for line in lines if line.startswith("OPEN ")]
    if reached:
        raise dis.Hata(dil.t("Codex'in korumalı alanı burada tutmuyor; erişebildikleri: {liste}",
                             liste=", ".join(reached)), ariza.REFUSED)
    if lines[-2:] != ["WRITES", "END"]:
        why = " ".join((done.stderr if done else "").split())[-200:]
        raise dis.Hata(dil.t("Codex'in korumalı alanı sınanamadı: {neden}", neden=why or "?"))


# --- the run ---

def features(codex):
    """The feature names this Codex knows, or None when it did not answer."""
    done = _run([codex, "features", "list"], env=_program_env())
    if done is None or done.returncode != 0:
        return None
    return {line.split()[0] for line in done.stdout.splitlines() if line.strip()}


def argv(codex, model, cwd, options, known, prompt, thread=""):
    import dis_kodlayici as dis
    if not isinstance(prompt, str) or not prompt.strip() or prompt.lstrip().startswith("-"):
        raise dis.Hata("geçersiz mesaj")
    if thread and not THREAD.fullmatch(thread):
        raise dis.Hata("geçersiz oturum")
    out = [codex, "exec", "--json", "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check", "-C", cwd,
           *options]
    for name in OFF:
        out += ["--disable", name] if name in known else []
    if model != DEFAULT_MODEL:
        out += ["-m", model[len(PREFIX):]]
    return out + (["resume", thread] if thread else []) + [prompt]


def prepare(req, cfg, cwd, tmp, area):
    """(command, environment, the guarded files before the run) of request `req`, its sandbox checked."""
    import dis_kodlayici as dis
    codex = req.get("codex") or ""
    if not os.path.isfile(codex) or not os.access(codex, os.X_OK):
        raise dis.Hata("codex bulunamadı", ariza.MISSING)
    cwd, tmp = os.path.realpath(cwd), os.path.realpath(tmp)
    known = features(codex)
    if known is None:
        raise dis.Hata("codex did not list its features")
    before = guarded(cwd)
    extra = dis.maven_ortami(req.get("maven"), {"tmp": tmp})
    salt = bool(req.get("salt_okunur"))
    options = settings(profile(cfg, cwd, tmp, req.get("korunan") or (), req.get("maven"), before, salt),
                       command_env(cwd, tmp, extra))
    probe(codex, cfg, cwd, tmp, options, area, salt)
    command = argv(codex, req["model"], cwd, options, known, req["mesaj"], req.get("opencode_oturum") or "")
    return command, _program_env(tmp), before


def changed(cwd, before):
    """The guarded files a run added, changed or removed."""
    after = guarded(os.path.realpath(cwd))
    return sorted(p for p in {*before, *after} if before.get(p) != after.get(p))


# --- its output ---

def _count(usage, key):
    x = usage.get(key)
    return int(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and x >= 0 else 0


def _split(usage):
    """Codex's token counts as the office's kinds, each token in one kind only."""
    read, written = _count(usage, "input_tokens"), _count(usage, "output_tokens")
    cached, thought = min(_count(usage, "cached_input_tokens"), read), \
        min(_count(usage, "reasoning_output_tokens"), written)
    return {"girdi": read - cached, "onbellek_okuma": cached, "akil": thought, "cikti": written - thought}


class Meter:
    """The tokens of a thread while it runs. `codex exec --json` tells them only when a turn ends; Codex's own session
    file gets a token_count line, the thread's sum so far, after every model call. Only those lines are read. Without
    the file (another Codex version, another place) it stays at None: the cap then holds between runs only."""

    def __init__(self, thread=""):
        self.thread, self.path, self.offset, self.total = thread, "", 0, None

    def read(self):
        """{kind: tokens, toplam} of the whole thread, None while unknown."""
        if not self.path:
            if not THREAD.fullmatch(self.thread or ""):
                return None
            home = os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex")
            found = glob.glob(os.path.join(glob.escape(home), "sessions", "*", "*", "*", f"rollout-*{self.thread}.jsonl"))
            if not found:
                return self.total
            self.path = max(found)
        with contextlib.suppress(OSError), open(self.path, "rb") as f:
            f.seek(self.offset)
            for line in f:
                if not line.endswith(b"\n"):
                    break  # still being written: read again at the next look
                self.offset += len(line)
                if b'"token_count"' in line:
                    self._take(line)
        return self.total

    def _take(self, line):
        try:
            payload = json.loads(line)["payload"]
            usage = payload["info"]["total_token_usage"] if payload["type"] == "token_count" else None
        except (ValueError, KeyError, TypeError):  # e.g. a command's output that holds the word
            return
        if isinstance(usage, dict):
            split = _split(usage)
            self.total = {**split, "toplam": sum(split.values())}


def add_event(out, event):
    """One event of `codex exec --json` into the sums of dis_kodlayici.parse_events. False for another program's."""
    kind = event.get("type")
    item = event.get("item") if isinstance(event.get("item"), dict) else {}
    what = item.get("type")
    if kind == "thread.started":
        if isinstance(event.get("thread_id"), str) and THREAD.fullmatch(event["thread_id"]):
            out["oturum"] = out["oturum"] or event["thread_id"]
    elif kind == "item.started":
        out["arac"] += what in STARTED_ITEMS
        out.setdefault("baslayan", set()).add(str(item.get("id")))
    elif kind == "item.completed":
        if what == "agent_message" and isinstance(item.get("text"), str):
            out["metin"] = item["text"]
        elif what not in QUIET_ITEMS:
            out["adim"] += 1
            # an unknown kind counts as work, and so does an item whose start was never told
            out["arac"] += what not in STARTED_ITEMS or str(item.get("id")) not in out.get("baslayan", ())
    elif kind == "turn.completed":
        out["hata_turu"] = out["hata"] = ""  # whatever went wrong before, Codex got over it
        usage = event.get("usage") if isinstance(event.get("usage"), dict) else {}
        out["token"].update(_split(usage))
    elif kind == "turn.failed" or (kind == "error" and isinstance(event.get("message"), str)):
        error = event.get("error") if isinstance(event.get("error"), dict) else event
        text = " ".join(str(error.get("message") or "").split())
        out["hata"] = text[:300]
        out["hata_turu"] = "provider.quota" if LIMIT.search(text) else "provider.auth" if AUTH.search(text) else \
            "provider.rate-limit" if RATE.search(text) else "codex"
    else:
        return isinstance(kind, str) and kind.startswith(("turn.", "item.", "thread."))
    return True


def turn_tokens(total, earlier):
    """What one run used: Codex counts a thread's tokens from its beginning, so a resumed run repeats the earlier ones."""
    out = {k: max(0, v - int(earlier.get(k) or 0)) for k, v in total.items() if k != "toplam"}
    return {**out, "toplam": sum(out.values())}
