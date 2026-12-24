"""Which AI programs the owner has and who works first (owner decision 2026-12-23): the settings behind the page's
"Üyelikler ve çalışanlar" section and the first-run wizard.

- office.json `memberships` {codex, opencode_go, openrouter}: a membership set to false is used nowhere: not as the external coder
  (bin/dis_kodlayici.py izin_reddi) and, for codex, not as a reviewer (bin/denetci.py reviewers). Absent = allowed, as
  before this setting. Claude has no switch: the CEO, planning and the reviews run on it.
- The two choices live in the `external_coder` block: the program is its `model` (codex/… or an OpenCode model), `role`
  says whether it is the first or the second choice for its projects' easy / general / code jobs, Claude is the other
  one; `takeover` says what happens when the first one cannot work: "auto" (the second takes the job if nothing was
  written yet) or "ask" (the owner is asked). The defaults, second + ask, are the office's behaviour before this
  setting: the external coder works only when it is asked for.

choice() reads that as the page shows it, check() and apply() write it (bin/ayarlar.py calls them under the config lock),
found() tells which programs are installed and logged in. It never returns an e-mail address, a key or a token.
"""
import json
import os
import re
import shutil
import subprocess

import codex_runner
import dil
import names

C = names.CONFIG
E = C.EXTERNAL_CODER
CLAUDE, CODEX, OPENCODE, OPENROUTER, NONE = "claude", "codex", "opencode_go", "openrouter", "yok"
CODERS = (CODEX, OPENCODE, OPENROUTER)
FIRST, SECOND = "first", "second"
AUTO, ASK = "auto", "ask"
MODELS = {CODEX: codex_runner.DEFAULT_MODEL, OPENCODE: "opencode-go/kimi-k3",
          OPENROUTER: "openrouter/google/gemini-3.8-flash"}
HOSTS = {CODEX: codex_runner.HOST, OPENCODE: "opencode.ai", OPENROUTER: "openrouter.ai"}  # the one model host of an isolated project
FIELDS = ("uyelikler", "birinci", "ikinci", "kendiliginden", "projeler", "ucretsiz_projeler")
M = dil.Metin


def _block(cfg, key):
    value = names.canon_config(cfg).get(key) if isinstance(cfg, dict) else None
    return value if isinstance(value, dict) else {}


def member(cfg, kind):
    """False only when the owner said they do not have it; OpenRouter bills every token, so there only a yes counts."""
    if kind == OPENROUTER:
        return _block(cfg, C.MEMBERSHIPS).get(kind) is True
    return _block(cfg, C.MEMBERSHIPS).get(kind) is not False


def coder_of(model):
    if codex_runner.mine(model):
        return CODEX
    return OPENROUTER if str(model).startswith(OPENROUTER + "/") else OPENCODE


def role(cfg):
    return FIRST if _block(cfg, E).get(E.ROLE) == FIRST else SECOND


def auto(cfg):
    return _block(cfg, E).get(E.TAKEOVER) == AUTO


def _names(value):
    return [p for p in value if isinstance(p, str)] if isinstance(value, list) else []


def choice(cfg):
    """The page's view: {uyelikler {codex, opencode_go, openrouter}, birinci, ikinci, kendiliginden, projeler, ucretsiz_projeler,
    model}."""
    block = _block(cfg, E)
    model = block.get(E.MODEL) if isinstance(block.get(E.MODEL), str) else ""
    coder = coder_of(model) if block.get(E.ENABLED) is True and model else ""
    first = role(cfg) == FIRST
    cfg = names.canon_config(cfg) if isinstance(cfg, dict) else {}
    return {"uyelikler": {k: member(cfg, k) for k in CODERS},
            "birinci": coder if coder and first else CLAUDE, "ikinci": (CLAUDE if first else coder) if coder else NONE,
            "kendiliginden": auto(cfg), "projeler": _names(block.get(E.PROJECTS)),
            "ucretsiz_projeler": _names(cfg.get(C.FREE_REVIEWER_PROJECTS)), "model": model if coder else ""}


def check(cfg, body):
    """The errors of a page body (FIELDS), [] when it can be written."""
    errors = []
    have = body.get("uyelikler")
    if not isinstance(have, dict) or set(have) != set(CODERS) or not all(isinstance(v, bool) for v in have.values()):
        return [M("Üyelikler okunamadı; sayfayı yenileyip tekrar dene.", "uyelikler")]
    first, second = body.get("birinci"), body.get("ikinci")
    if first not in (CLAUDE, *CODERS):
        errors.append(M("Birinci seçeneği seç.", "birinci"))
    elif second not in (CLAUDE, NONE, *CODERS):
        errors.append(M("İkinci seçeneği seç.", "ikinci"))
    elif first == second:
        errors.append(M("Birinci ve ikinci seçenek aynı olamaz.", "ikinci"))
    elif CLAUDE not in (first, second):
        errors.append(M("İki seçenekten biri Claude olmalı: CEO, planlama ve denetim Claude ile çalışır.", "ikinci"))
    else:
        coder = next((x for x in (first, second) if x in CODERS), None)
        if coder and not have[coder]:
            errors.append(M("{ad} üyeliğin işaretli değil; önce onu işaretle ya da başka bir seçenek seç.",
                            "birinci" if coder == first else "ikinci", ad=NAMES[coder]))
    if not isinstance(body.get("kendiliginden"), bool):
        errors.append(M("Sınır dolunca ne olacağını seç.", "kendiliginden"))
    projects = _block(cfg, C.PROJECTS)
    for key in ("projeler", "ucretsiz_projeler"):
        value = body.get(key)
        if not isinstance(value, list) or not all(isinstance(p, str) for p in value):
            errors.append(M("Projeler okunamadı; sayfayı yenileyip tekrar dene.", key))
            continue
        unknown = [p for p in value if p not in projects]
        if unknown:
            errors.append(M("'{ad}' adında bir proje yok.", key, ad=unknown[0]))
    return errors


NAMES = {CLAUDE: "Claude", CODEX: "Codex", OPENCODE: "OpenCode Go", OPENROUTER: "OpenRouter"}  # brands, the same in every language


def new_hosts(data, body):
    """The isolated projects whose one model host the choice in `body` would change (apply)."""
    coder = next((x for x in (body["birinci"], body["ikinci"]) if x in CODERS), None)
    out = []
    for name in body["projeler"] if coder else ():
        entry = _block(data, C.PROJECTS).get(name)
        policy = entry.get("isolation") if isinstance(entry, dict) else None
        if isinstance(policy, dict) and policy.get("model_host") in HOSTS.values() and \
                policy["model_host"] != HOSTS[coder]:
            out.append(name)
    return out


def apply(data, body):
    """Writes a checked body into the config dict (keys in the write form)."""
    data[C.MEMBERSHIPS] = {**_block(data, C.MEMBERSHIPS), **body["uyelikler"]}
    block = dict(_block(data, E))
    first, second = body["birinci"], body["ikinci"]
    coder = next((x for x in (first, second) if x in CODERS), None)
    projects = list(dict.fromkeys(body["projeler"]))
    block[E.ENABLED] = bool(coder)
    block[E.PROJECTS] = projects
    if coder:
        if not isinstance(block.get(E.MODEL), str) or coder_of(block[E.MODEL]) != coder:
            block[E.MODEL] = MODELS[coder]
        block[E.ROLE] = FIRST if first == coder else SECOND
        block[E.TAKEOVER] = AUTO if body["kendiliginden"] else ASK
        for name in new_hosts(data, body):  # an isolated project names the one host its worker may reach
            data[C.PROJECTS][name]["isolation"]["model_host"] = HOSTS[coder]
    data[E] = block
    data[C.FREE_REVIEWER_PROJECTS] = list(dict.fromkeys(body["ucretsiz_projeler"]))


# --- what is on this computer ---

def _version(path):
    try:
        done = subprocess.run([path, "--version"], capture_output=True, text=True, errors="replace", timeout=15,
                              stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return ""
    found = re.search(r"\d+\.\d+[0-9A-Za-z.+-]*", done.stdout + done.stderr)
    return found.group(0)[:30] if found else ""


def _claude(path):
    """{giris, plan} from `claude auth status`: only whether someone is logged in and the plan's name."""
    try:
        done = subprocess.run([path, "auth", "status"], capture_output=True, text=True, errors="replace", timeout=20,
                              stdin=subprocess.DEVNULL)
        data = json.loads(done.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return {"giris": None, "plan": ""}
    if not isinstance(data, dict) or not isinstance(data.get("loggedIn"), bool):
        return {"giris": None, "plan": ""}
    plan = data.get("subscriptionType")
    return {"giris": data["loggedIn"], "plan": plan if isinstance(plan, str) and re.fullmatch(r"[a-z_ ]{1,20}", plan)
            else ""}


def found(cfg=None, which=shutil.which):
    """The programs on this computer: {claude, codex, opencode_go, openrouter, agy: {kurulu, surum, giris (True / False / None =
    unknown), plan}}. For codex plan "chatgpt" or "api" (an API key: real money); for opencode_go and openrouter giris = its key is
    saved."""
    import dis_kodlayici as dis
    cfg = cfg if isinstance(cfg, dict) else {}
    out = {}
    claude = which("claude") or next((p for p in (os.path.expanduser("~/.local/bin/claude"),) if os.path.isfile(p)), None)
    out[CLAUDE] = {"kurulu": bool(claude), "surum": _version(claude) if claude else "",
                   **(_claude(claude) if claude else {"giris": None, "plan": ""})}
    codex = codex_runner.binary(cfg, which)
    login = codex_runner.login(codex) if codex else None
    out[CODEX] = {"kurulu": bool(codex), "surum": _version(codex) if codex else "",
                  "giris": None if login is None else bool(login), "plan": login or ""}
    opencode = dis.binary(cfg, which)
    out[OPENCODE] = {"kurulu": bool(opencode), "surum": _version(opencode) if opencode else "",
                     "giris": bool(dis.anahtar()) if opencode else None, "plan": ""}
    out[OPENROUTER] = {**out[OPENCODE], "giris": bool(dis.anahtar(OPENROUTER)) if opencode else None,
                       "plan": "api"}  # every token is billed: the setup page never ticks it by itself
    agy = which("agy")
    out["agy"] = {"kurulu": bool(agy), "surum": _version(agy) if agy else "", "giris": None, "plan": ""}
    return out
