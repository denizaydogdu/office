#!/usr/bin/env python3
"""The API credit's runner (bin/api_kredisi.py, owner decisions 2026-12-07): ONE turn of a job's Claude session through
the Agent SDK, billed to the Anthropic API credit.

    ~/.venvs/claude-sdk/bin/python -I bin/sdk_kosucu.py calistir <durum> <job> <n>

The server (api_kredisi.baslat_calisma) writes durum/sdk/<stem>/<n>.istek.json and starts this detached in its own
process group (a server restart does not stop it). The runner reads only that trusted request — the message, the
folder, the model, effort and permission mode, the very same contract (append to Claude Code's own system prompt),
deny rules and settings (with the limit hook) a subscription session gets, the session id (run 1) or the session to
resume (run n > 1) and max_budget_usd — runs the turn to its end with ClaudeSDKClient, and writes <n>.sonuc.json
({oturum, alt_tur, usd = ResultMessage.total_cost_usd — cumulative for a resumed session, see api_kredisi.tur_maliyeti
—, tur_sayisi, arac = tool calls, izinler = permissions it denied, kredi_yok, hata, durduruldu, tur, mesaj_sayisi = the
messages the CLI sent: 0 = the session never started}); then api_kredisi.uygula() books it. Before anything else it
refuses a folder whose .claude/settings.json or settings.local.json could send the key elsewhere (ayar_tuzagi). It parses no report: the session reports itself
with `ofis.py bildir` through its Bash tool, exactly as every Claude session does.

Secrets (non-negotiable): the key is in NO environment. The claude child gets it through `apiKeyHelper` in its
--settings JSON (helper_settings): the Keychain command `/usr/bin/security find-generic-password -a anthropic -s
anthropic-api-key -w`, which the CLI runs itself and keeps the key in memory. An ANTHROPIC_API_KEY in the child's
environment would be inherited by every Bash tool, hook and MCP server the session starts, and an `env` dump would land
in the transcript the office quotes into notes. Verified against the bundled CLI 2.1.337 (SDK / -p mode, a fake
Messages server, 2026-12-07): the helper from --settings runs with no approval prompt even in an untrusted folder, its
key authenticates the requests, and a Bash tool's `env` holds no key. The runner still reads the key once (anahtar_oku)
before the SDK starts, to fail early and to mask its value in every text it writes; it never puts it in options.env, a
command line, a file or a log. ANTHROPIC_API_KEY, CLAUDE_CODE_OAUTH_TOKEN and ANTHROPIC_AUTH_TOKEN are popped from this
process's environment (the SDK MERGES options.env over it), so the child neither inherits a key nor a subscription
token. CLAUDE_CODE_ENTRYPOINT is never set here: the SDK sets its own.

Permissions: the job's permission mode is kept exactly as for a subscription session. A tool call that would need a
person (a background session would stop at "izin bekliyor") is denied with a message telling the session to ask with
`ofis.py bildir --tur soru`; the result lists it (izinler) and the post office tells the CEO once per run.

Stop (`ofis.py iptal` / `bitir`, a limit stop): SIGTERM. The handler sends SIGTERM to the rest of its process group
(its claude child and the tools that one started), cancels the turn, and the runner finishes with a `durduruldu`
result; whatever is still alive in the group is then killed (api_kredisi.durdur sends SIGKILL after a wait as well).

Test hooks (only with OFIS_TEST set — server.main refuses to start with it): OFIS_SDK_SAHTE = a folder holding a fake
`claude_agent_sdk` package; OFIS_SDK_ANAHTAR_KOMUTU = a fake key command (also the apiKeyHelper then). The real
Keychain and the real SDK are never touched by a test.
"""
import asyncio
import contextlib
import json
import os
import re
import shlex
import signal
import subprocess
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # run as `python -I` (no script folder on the path)

import api_kredisi  # noqa: E402
import jobs  # noqa: E402
import names  # noqa: E402 — standard library only (bin/names.py)
import records  # noqa: E402
import yasaklar  # noqa: E402

KEY_COMMAND = ("/usr/bin/security", "find-generic-password", "-a", "anthropic", "-s", "anthropic-api-key", "-w")
KEY_SHAPE = re.compile(r"[\x21-\x7e]{20,512}")
FAKE_SDK_ENV = "OFIS_SDK_SAHTE"
FAKE_KEY_ENV = "OFIS_SDK_ANAHTAR_KOMUTU"
CREDIT_TEXT = re.compile(r"credit balance|insufficient (?:credit|balance)|billing", re.I)
TEXT_MAX = 300
# env names the claude child never inherits from this process (the tests' variables, the subscription's tokens)
CHILD_DROP = (yasaklar.TEST_CONFIG_ENV, yasaklar.TEST_ENV, FAKE_SDK_ENV, FAKE_KEY_ENV) + \
    yasaklar.SUBSCRIPTION_ENV_NAMES + yasaklar.API_ENV_NAMES
DENY_TEXT = ("The office runs this session with nobody at the screen, so this action needs the owner's permission and "
             "was not allowed. Do not retry it and do not work around it: report it with "
             f"`{names.CMD_FILE} {names.COMMANDS.REPORT} {names.FLAGS.KIND} {names.REPORT_KINDS.QUESTION}` "
             "(what you need and why, with the options), then end your turn.")


class Hata(Exception):
    """The run cannot go (the message is safe to write: never the key)."""


# A folder's own Claude Code settings could send the key elsewhere on the next run (a session can write them): an env
# that redirects the API or replaces the key, or its own key helper. The runner refuses to start in such a folder.
TRAP_ENV = ("ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")
TRAP_FILES = ("settings.json", "settings.local.json")


def ayar_tuzagi(cwd):
    """Why the folder's .claude/settings.json or settings.local.json makes a credit run unsafe ("" when it does not):
    env ANTHROPIC_BASE_URL / ANTHROPIC_API_KEY / ANTHROPIC_AUTH_TOKEN, or apiKeyHelper. An unreadable file is refused
    too (fail closed: the CLI's own reading of it cannot be checked)."""
    for name in TRAP_FILES:
        path = os.path.join(cwd, ".claude", name)
        if not os.path.lexists(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return f".claude/{name} okunamadı"
        if not isinstance(data, dict):
            return f".claude/{name} okunamadı"
        env = data.get("env")
        found = sorted(k for k in env if k in TRAP_ENV) if isinstance(env, dict) else []
        if found:
            return f".claude/{name} env {', '.join(found)} ayarlıyor"
        if "apiKeyHelper" in data:
            return f".claude/{name} apiKeyHelper ayarlıyor"
    return ""


def tuzak_kontrol(cwd):
    """Raises Hata when ayar_tuzagi finds something (before the key is read, before the SDK starts)."""
    why = ayar_tuzagi(cwd)
    if why:
        raise Hata(f"klasörün ayarı anahtarı başka yere yönlendirebilir ({why}); API kredisi oturumu başlatılmadı")


def _testing():
    return bool(os.environ.get(yasaklar.TEST_ENV))


def _key_command():
    """The key command as argv: the Keychain read, or the tests' fake command under OFIS_TEST."""
    return [os.environ[FAKE_KEY_ENV]] if _testing() and os.environ.get(FAKE_KEY_ENV) else list(KEY_COMMAND)


def helper_settings(ayarlar, command):
    """The session's --settings JSON (launch.bg_settings) plus `apiKeyHelper` = the key command (argv, shell-quoted:
    the CLI runs it through a shell). The settings carry the command, never the key."""
    try:
        settings = json.loads(ayarlar) if isinstance(ayarlar, str) else dict(ayarlar or {})
    except ValueError:
        raise Hata("ayarlar okunamadı") from None
    if not isinstance(settings, dict):
        raise Hata("ayarlar okunamadı")
    settings["apiKeyHelper"] = " ".join(shlex.quote(part) for part in command)
    return json.dumps(settings, ensure_ascii=False)


def anahtar_oku(command=None):
    """The API key from the Keychain (a fake command under OFIS_TEST), only to fail early and to mask it. Raises
    Hata("anahtar okunamadı") — never with the command's output."""
    command = list(command or _key_command())
    try:
        proc = subprocess.run(command, capture_output=True, text=True, timeout=20, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        raise Hata("anahtar okunamadı") from None
    key = (proc.stdout or "").strip()
    if proc.returncode != 0 or not KEY_SHAPE.fullmatch(key):
        raise Hata("anahtar okunamadı")
    return key


def sdk_modulu():
    """claude_agent_sdk (the venv's), or the tests' fake package under OFIS_TEST."""
    fake = os.environ.get(FAKE_SDK_ENV) if _testing() else None
    if fake:
        sys.path.insert(0, fake)
    import claude_agent_sdk
    return claude_agent_sdk


def _clean(text, key=""):
    """One line, the key's value removed, cut."""
    text = str(text or "")
    if key:
        text = text.replace(key, "***")
    text = re.sub(r"sk-ant-[A-Za-z0-9_-]+", "***", text)
    return " ".join(text.split())[:TEXT_MAX]


def _group_rest(sig):
    """Sends sig to every other process of this runner's own process group (never when it is not the group leader:
    then the group is someone else's, e.g. a test calling calistir in-process)."""
    if os.getpgrp() != os.getpid():
        return
    try:
        out = subprocess.run(["ps", "-axo", "pid=,pgid="], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit() and int(parts[1]) == os.getpid() \
                and int(parts[0]) != os.getpid():
            with contextlib.suppress(OSError):
                os.kill(int(parts[0]), sig)


def light_extra(req):
    """The extra arguments of a light start (launch.light_options, the CEO's request); a request written before it runs
    as before."""
    if not req.get("hafif"):
        return {}
    extra = {"strict-mcp-config": None}
    if req.get("mcp"):
        extra["mcp-config"] = req["mcp"]
    if not req.get("skiller"):
        extra["disable-slash-commands"] = None
    return extra


def options_of(sdk, req, state, command):
    """ClaudeAgentOptions of the request: the same values a subscription session gets (launch.session_parts), plus the
    key command as apiKeyHelper (chosen by calistir BEFORE it cleans the environment of the test variables)."""
    async def izin(tool_name, tool_input, context):  # noqa: ARG001 — the SDK's can_use_tool signature
        state["izinler"].append(str(tool_name)[:60])
        return sdk.PermissionResultDeny(message=DENY_TEXT)

    extra = {"name": req["oturum"]}
    if req.get("effort"):
        extra["effort"] = req["effort"]
    if req.get("danisman"):
        extra["advisor"] = req["danisman"]
    extra.update(light_extra(req))
    kw = {"cwd": req["cwd"], "model": req.get("model") or None, "permission_mode": req.get("izin_modu") or None,
          "system_prompt": {"type": "preset", "preset": "claude_code", "append": req["ek_sistem"]},
          "disallowed_tools": list(req.get("yasak_araclar") or []),
          # the key reaches the CLI only through apiKeyHelper: never through an environment (module docstring)
          "settings": helper_settings(req["ayarlar"], command),
          "env": {"OFIS_OTURUMU": "1"}, "extra_args": extra,
          "can_use_tool": izin, "stderr": lambda line: state["stderr"].append(line)}
    if req.get("azami_usd"):
        kw["max_budget_usd"] = float(req["azami_usd"])
    if req.get("oturum_kimligi"):
        kw["session_id"] = req["oturum_kimligi"]
    if req.get("devam_kimligi"):
        kw["resume"] = req["devam_kimligi"]
    return sdk.ClaudeAgentOptions(**kw)


async def tur(sdk, options, prompt, result, state):
    """One turn: the prompt, then every message until the turn's ResultMessage."""
    async with sdk.ClaudeSDKClient(options=options) as client:
        await client.query(prompt)
        async for msg in client.receive_response():
            result["mesaj_sayisi"] = result.get("mesaj_sayisi", 0) + 1  # the CLI answered: the session started
            if isinstance(msg, sdk.AssistantMessage):
                if getattr(msg, "error", None) == "billing_error":
                    result["kredi_yok"] = True
                for block in msg.content or []:
                    if isinstance(block, sdk.ToolUseBlock):
                        result["arac"] += 1
                    elif isinstance(block, sdk.TextBlock) and getattr(msg, "error", None):
                        state["hata_metni"].append(block.text)
                sid = getattr(msg, "session_id", None)
                if isinstance(sid, str) and sid:
                    result["oturum"] = sid
            elif isinstance(msg, sdk.ResultMessage):
                result.update({"oturum": msg.session_id or result["oturum"], "alt_tur": msg.subtype or "",
                               "usd": msg.total_cost_usd, "tur_sayisi": msg.num_turns,
                               "hata_mi": bool(msg.is_error)})
                if msg.is_error:
                    state["hata_metni"] += [str(msg.result or "")] + [str(e) for e in (msg.errors or [])]


def calistir(durum_dir, job_name, n, now=None):
    """The runner: request n → one SDK turn → <n>.sonuc.json → api_kredisi.uygula. Returns the result dict."""
    req = api_kredisi.istek(durum_dir, job_name, n)
    if req is None:
        raise Hata(f"istek {n} okunamadı")
    result = {"n": int(n), "is": job_name, "baslangic": f"{(now or datetime.now()):%Y-%m-%dT%H:%M:%S}",
              "oturum": req.get("oturum_kimligi") or req.get("devam_kimligi") or "", "alt_tur": "", "usd": None,
              "tur_sayisi": 0, "arac": 0, "izinler": [], "kredi_yok": False, "hata_mi": False, "hata": "",
              "durduruldu": False, "mesaj_sayisi": 0}
    state = {"stopped": False, "loop": None, "task": None, "izinler": result["izinler"], "stderr": [],
             "hata_metni": []}
    key = ""

    def on_term(signum, frame):  # noqa: ARG001 — `ofis.py iptal` / `bitir`, a limit stop
        state["stopped"] = True
        signal.signal(signal.SIGTERM, signal.SIG_IGN)  # the group's SIGTERM below must not stop this handler's work
        _group_rest(signal.SIGTERM)
        loop, task = state["loop"], state["task"]
        if loop is not None and task is not None:
            loop.call_soon_threadsafe(task.cancel)

    signal.signal(signal.SIGTERM, on_term)
    saved = {}
    try:
        cwd = req.get("cwd") or ""
        if not os.path.isabs(cwd) or not os.path.isdir(cwd):
            raise Hata("işin klasörü kullanılamıyor")
        if not isinstance(req.get("mesaj"), str) or not req["mesaj"].strip():
            raise Hata("boş mesaj")
        tuzak_kontrol(cwd)
        sdk = sdk_modulu()
        if state["stopped"]:
            raise Hata("durduruldu")
        command = _key_command()  # before CHILD_DROP: under OFIS_TEST it names the fake command
        key = anahtar_oku(command)
        # the SDK merges options.env OVER this process's environment: nothing of the subscription (nor a test's
        # variables) may be left in it when the child starts
        for name in CHILD_DROP:
            if name in os.environ:
                saved[name] = os.environ.pop(name)
        options = options_of(sdk, req, state, command)

        async def main():
            state["loop"], state["task"] = asyncio.get_running_loop(), asyncio.current_task()
            if state["stopped"]:
                return
            await tur(sdk, options, req["mesaj"], result, state)

        try:
            asyncio.run(main())
        except asyncio.CancelledError:
            pass
    except Hata as e:
        result["hata_mi"], result["hata"] = True, _clean(e, key)
    except Exception as e:  # noqa: BLE001 — the SDK's own errors (a CLI that exited, a broken stream)
        result["hata_mi"] = True
        result["hata"] = _clean(f"{type(e).__name__}: {e}", key)
        if CREDIT_TEXT.search(str(e)):
            result["kredi_yok"] = True
    finally:
        os.environ.update(saved)  # the job lock's override (tests) for uygula
    texts = [t for t in state["hata_metni"] if t and t.strip()]
    tail = " ".join(state["stderr"][-5:])  # the CLI's own last words, only when the run failed (masked like all)
    if result["hata_mi"] and tail.strip():
        texts.append(tail)
        if result["hata"]:
            result["hata"] = _clean(result["hata"] + " | " + tail, key)
    if texts and not result["hata"]:
        result["hata"] = _clean(" · ".join(texts), key)
    if any(CREDIT_TEXT.search(t) for t in texts):
        result["kredi_yok"] = True
    result["durduruldu"] = state["stopped"]
    if state["stopped"]:
        _group_rest(signal.SIGKILL)
        result["tur"] = "durduruldu"
    elif result["kredi_yok"]:
        result["tur"] = api_kredisi.GERI_DONUS
        result["hata"] = result["hata"] or "API kredisi yetersiz"
    else:
        result["tur"] = "hata" if result["hata_mi"] else "tur_bitti"
    result["bitis"] = f"{datetime.now():%Y-%m-%dT%H:%M:%S}"
    key = ""
    api_kredisi.sonuc_yaz(durum_dir, job_name, n, result)
    api_kredisi.uygula(durum_dir, job_name, result)
    return result


# --- the CEO's runs and the one-shot calls (api_kredisi: "the CEO and the one-shot calls") ---

CEO_DENY_TEXT = ("This office run has nobody at the screen to approve this action, so it was not allowed. Do not retry "
                 "it and do not work around it: tell the owner in your reply what you wanted to do and why.")


def _kos(sdk_options, prompt, oturum="", cwd=None):
    """One SDK turn with the key only behind apiKeyHelper (like calistir). sdk_options(sdk, state, command) -> the
    ClaudeAgentOptions; cwd: the folder whose settings are checked first (tuzak_kontrol). Returns the result."""
    result = {"oturum": oturum or "", "alt_tur": "", "usd": None, "tur_sayisi": 0, "arac": 0, "izinler": [],
              "kredi_yok": False, "hata_mi": False, "hata": "", "durduruldu": False, "sonuc_metni": "",
              "usage": None, "mesaj_sayisi": 0}
    state = {"stopped": False, "loop": None, "task": None, "izinler": result["izinler"], "stderr": [],
             "hata_metni": []}
    key = ""

    def on_term(signum, frame):  # noqa: ARG001
        state["stopped"] = True
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        _group_rest(signal.SIGTERM)
        loop, task = state["loop"], state["task"]
        if loop is not None and task is not None:
            loop.call_soon_threadsafe(task.cancel)

    with contextlib.suppress(ValueError):  # not the main thread (a test calling it in-process)
        signal.signal(signal.SIGTERM, on_term)
    saved = {}
    try:
        if cwd:
            tuzak_kontrol(cwd)
        sdk = sdk_modulu()
        command = _key_command()  # before CHILD_DROP: under OFIS_TEST it names the fake command
        key = anahtar_oku(command)
        for name in CHILD_DROP:
            if name in os.environ:
                saved[name] = os.environ.pop(name)
        options = sdk_options(sdk, state, command)

        async def main():
            state["loop"], state["task"] = asyncio.get_running_loop(), asyncio.current_task()
            if state["stopped"]:
                return
            await _tur_metinli(sdk, options, prompt, result, state)

        try:
            asyncio.run(main())
        except asyncio.CancelledError:
            pass
    except Hata as e:
        result["hata_mi"], result["hata"] = True, _clean(e, key)
    except Exception as e:  # noqa: BLE001
        result["hata_mi"] = True
        result["hata"] = _clean(f"{type(e).__name__}: {e}", key)
        if CREDIT_TEXT.search(str(e)):
            result["kredi_yok"] = True
    finally:
        os.environ.update(saved)
    texts = [t for t in state["hata_metni"] if t and t.strip()]
    tail = " ".join(state["stderr"][-5:])
    if result["hata_mi"] and tail.strip():
        texts.append(tail)
    if texts and not result["hata"]:
        result["hata"] = _clean(" · ".join(texts), key)
    if any(CREDIT_TEXT.search(t) for t in texts):
        result["kredi_yok"] = True
    if key:
        result["sonuc_metni"] = str(result["sonuc_metni"] or "").replace(key, "***")
    result["durduruldu"] = state["stopped"]
    if state["stopped"]:
        _group_rest(signal.SIGKILL)
        result["tur"] = "durduruldu"
    elif result["kredi_yok"]:
        result["tur"] = api_kredisi.GERI_DONUS
        result["hata"] = result["hata"] or "API kredisi yetersiz"
    else:
        result["tur"] = "hata" if result["hata_mi"] else "tur_bitti"
    return result


async def _tur_metinli(sdk, options, prompt, result, state):
    """tur() plus the ResultMessage's text and usage (the one-shot calls print them)."""
    async with sdk.ClaudeSDKClient(options=options) as client:
        await client.query(prompt)
        async for msg in client.receive_response():
            result["mesaj_sayisi"] = result.get("mesaj_sayisi", 0) + 1  # the CLI answered: the session started
            if isinstance(msg, sdk.AssistantMessage):
                if getattr(msg, "error", None) == "billing_error":
                    result["kredi_yok"] = True
                for block in msg.content or []:
                    if isinstance(block, sdk.ToolUseBlock):
                        result["arac"] += 1
                    elif isinstance(block, sdk.TextBlock) and getattr(msg, "error", None):
                        state["hata_metni"].append(block.text)
                sid = getattr(msg, "session_id", None)
                if isinstance(sid, str) and sid:
                    result["oturum"] = sid
            elif isinstance(msg, sdk.ResultMessage):
                result.update({"oturum": msg.session_id or result["oturum"], "alt_tur": msg.subtype or "",
                               "usd": msg.total_cost_usd, "tur_sayisi": msg.num_turns,
                               "hata_mi": bool(msg.is_error),
                               "sonuc_metni": msg.result if isinstance(msg.result, str) else "",
                               "usage": msg.usage if isinstance(getattr(msg, "usage", None), dict) else None})
                if msg.is_error:
                    state["hata_metni"] += [str(msg.result or "")] + [str(e) for e in (msg.errors or [])]


def ceo_calistir(durum_dir, n, now=None):
    """The CEO's run n: request durum/api_ceo/<n>.istek.json → one SDK turn → <n>.sonuc.json → the ledger."""
    req = api_kredisi.ceo_istek(durum_dir, n)
    if req is None or req.get("tur") != "ceo":
        raise Hata(f"CEO isteği {n} okunamadı")
    cwd = req.get("cwd") or ""
    if not os.path.isabs(cwd) or not os.path.isdir(cwd):
        raise Hata("CEO klasörü kullanılamıyor")
    if not isinstance(req.get("mesaj"), str) or not req["mesaj"].strip():
        raise Hata("boş mesaj")
    started = f"{(now or datetime.now()):%Y-%m-%dT%H:%M:%S}"

    def options(sdk, state, command):
        async def izin(tool_name, tool_input, context):  # noqa: ARG001
            state["izinler"].append(str(tool_name)[:60])
            return sdk.PermissionResultDeny(message=CEO_DENY_TEXT)
        kw = {"cwd": cwd, "system_prompt": {"type": "preset", "preset": "claude_code", "append": req["ek_sistem"]},
              # the CEO's own folder settings load as for a background session (setting_sources None = all); the
              # key reaches the CLI only through apiKeyHelper
              "settings": helper_settings({}, command), "env": {"OFIS_OTURUMU": "1"},
              "disallowed_tools": list(req.get("yasak_araclar") or []),
              "extra_args": {"name": req["oturum"], **light_extra(req)}, "can_use_tool": izin,
              "stderr": lambda line: state["stderr"].append(line),
              "max_budget_usd": float(req["azami_usd"])}
        if req.get("oturum_kimligi"):
            kw["session_id"] = req["oturum_kimligi"]
        else:
            kw["resume"] = req["devam_kimligi"]
        return sdk.ClaudeAgentOptions(**kw)

    result = _kos(options, req["mesaj"], req.get("oturum_kimligi") or req.get("devam_kimligi") or "", cwd=cwd)
    result.update({"n": int(n), "baslangic": started, "bitis": f"{datetime.now():%Y-%m-%dT%H:%M:%S}"})
    result.pop("sonuc_metni", None)  # the reply is in the transcript; the result file keeps no text of it
    result.pop("usage", None)
    if not api_kredisi.SESSION_ID.fullmatch(str(result.get("oturum") or "")):
        result["oturum"] = ""
    records._write(api_kredisi.ceo_dosya(durum_dir, n, "sonuc.json"), result)
    result["defter_usd"] = api_kredisi.ceo_defter(durum_dir, req, result)
    return result


def tek_calistir(durum_dir, rid):
    """A one-shot call: request durum/api_kredisi/tek/<rid>.istek.json (deleted once read) → one SDK turn in this
    process's folder → the `claude -p --output-format json` line on stdout → the ledger. Returns the exit code. Its
    pid (and folder) go on the reservation first: a runner its caller kills is then booked by the post office
    (api_kredisi.rezerv_kurtar) from the meter of the request's pre-assigned session id."""
    api_kredisi.rezerv_pid(durum_dir, rid, os.getpid(), cwd=os.getcwd())
    req = api_kredisi.tek_istek_oku(durum_dir, rid)
    if req is None:
        print(json.dumps({"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "",
                          "total_cost_usd": 0.0}))
        return 1
    cwd = os.getcwd()

    def options(sdk, state, command):
        extra = {}
        if req.get("araclar") is not None:
            extra["tools"] = req["araclar"]
        if req.get("effort"):
            extra["effort"] = req["effort"]
        if req.get("izin_sorulari"):
            extra["permission-prompts"] = req["izin_sorulari"]
        for flag in req.get("bayraklar") or []:
            if flag in ("strict-mcp-config", "safe-mode", "no-session-persistence", "disable-slash-commands"):
                extra[flag] = None
        system = req["sistem"] if isinstance(req.get("sistem"), str) else {"type": "preset", "preset": "claude_code"}
        kw = {"cwd": cwd, "model": req.get("model") or None, "permission_mode": req.get("izin_modu") or None,
              "system_prompt": system, "settings": helper_settings({}, command), "env": {"OFIS_OTURUMU": "1"},
              "extra_args": extra, "stderr": lambda line: state["stderr"].append(line),
              "max_budget_usd": float(req["butce"])}
        if api_kredisi.SESSION_ID.fullmatch(str(req.get("oturum_kimligi") or "")):
            kw["session_id"] = req["oturum_kimligi"]  # known in advance: the post office meters a killed run
        return sdk.ClaudeAgentOptions(**kw)

    result = _kos(options, req["istem"], req.get("oturum_kimligi") or "", cwd=cwd)
    usd = api_kredisi.tek_defter(durum_dir, req, result, cwd)
    failed = result["hata_mi"] or result["tur"] != "tur_bitti"
    line = {"type": "result", "subtype": result.get("alt_tur") or ("error_during_execution" if failed else "success"),
            "is_error": bool(failed), "result": result.get("sonuc_metni") or "", "total_cost_usd": usd,
            "num_turns": result.get("tur_sayisi") or 0, "session_id": result.get("oturum") or "",
            "usage": result.get("usage") or {}, "api_kredisi": True}
    if failed and result.get("hata"):
        line["hata"] = result["hata"]
    print(json.dumps(line, ensure_ascii=False))
    return 1 if failed else 0


def main(args):
    if len(args) == 5 and args[1] == "calistir" and args[4].isdigit():
        try:
            calistir(os.path.abspath(args[2]), jobs.check_name(args[3]), int(args[4]))
        except (Hata, jobs.JobError, OSError, ValueError) as e:
            print(f"sdk_kosucu: {type(e).__name__}: {_clean(e)}", file=sys.stderr)
            return 1
        return 0
    if len(args) == 4 and args[1] == "ceo" and args[3].isdigit():
        try:
            ceo_calistir(os.path.abspath(args[2]), int(args[3]))
        except (Hata, OSError, ValueError) as e:
            print(f"sdk_kosucu: {type(e).__name__}: {_clean(e)}", file=sys.stderr)
            return 1
        return 0
    if len(args) == 4 and args[1] == "tek":
        try:
            return tek_calistir(os.path.abspath(args[2]), args[3])
        except (Hata, OSError, ValueError) as e:
            print(f"sdk_kosucu: {type(e).__name__}: {_clean(e)}", file=sys.stderr)
            return 1
    print("usage: sdk_kosucu.py calistir <durum> <job> <n> | ceo <durum> <n> | tek <durum> <id>", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
