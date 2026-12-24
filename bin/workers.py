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
FIELDS = ("uyelikler", "birinci", "ikinci", "kendiliginden", "projeler", "ucretsiz_projeler", "model")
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
    model, kayitli_model (also while the external coder is off), varsayilan_modeller}."""
    block = _block(cfg, E)
    model = block.get(E.MODEL) if isinstance(block.get(E.MODEL), str) else ""
    coder = coder_of(model) if block.get(E.ENABLED) is True and model else ""
    first = role(cfg) == FIRST
    cfg = names.canon_config(cfg) if isinstance(cfg, dict) else {}
    return {"uyelikler": {k: member(cfg, k) for k in CODERS},
            "birinci": coder if coder and first else CLAUDE, "ikinci": (CLAUDE if first else coder) if coder else NONE,
            "kendiliginden": auto(cfg), "projeler": _names(block.get(E.PROJECTS)),
            "ucretsiz_projeler": _names(cfg.get(C.FREE_REVIEWER_PROJECTS)), "model": model if coder else "",
            "kayitli_model": model, "varsayilan_modeller": dict(MODELS)}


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
        model = body.get("model")  # not sent: it stays; "": the program's default
        stored = _block(cfg, E).get(E.MODEL)  # what the file already has for this program may always stay
        same = isinstance(model, str) and model == stored and coder_of(model) == coder
        if coder and model not in (None, "") and not same and not (
                isinstance(model, str) and names.CODER_MODEL.fullmatch(model) and coder_of(model) == coder and
                (coder != OPENCODE or model.startswith("opencode-go/"))):
            errors.append(M("Bu ad {ad} için geçerli bir model adı değil. Örnek: {ornek}", "model", ad=NAMES[coder],
                            ornek=MODELS[coder]))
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
        if body.get("model"):
            block[E.MODEL] = body["model"]
        elif body.get("model") == "" or not isinstance(block.get(E.MODEL), str) or coder_of(block[E.MODEL]) != coder:
            block[E.MODEL] = MODELS[coder]
        block[E.ROLE] = FIRST if first == coder else SECOND
        block[E.TAKEOVER] = AUTO if body["kendiliginden"] else ASK
        for name in new_hosts(data, body):  # an isolated project names the one host its worker may reach
            data[C.PROJECTS][name]["isolation"]["model_host"] = HOSTS[coder]
    data[E] = block
    data[C.FREE_REVIEWER_PROJECTS] = list(dict.fromkeys(body["ucretsiz_projeler"]))


# --- the models to choose from ---

MODEL_LIST = "https://openrouter.ai/api/v1/models"  # public: asked without a key and without anything of the owner's
MAX_LIST = 20_000_000


def _price(value):
    """US dollars per million tokens, None when unknown (a router's price is -1)."""
    try:
        price = float(value) * 1_000_000
    except (TypeError, ValueError):
        return None
    return round(price, 4) if 0 <= price < 1_000_000 else None


def _opencode_models(cfg, run):
    """The model names the opencode program knows, [] when it cannot tell."""
    import arge
    import dis_kodlayici as dis
    program = dis.binary(cfg)
    if not program:
        return []
    try:
        done = run([program, "models", "--standalone"], capture_output=True, text=True, errors="replace", timeout=30,
                   stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return []
    return arge.modelleri_ayikla(done.stdout)


def _openrouter_models(fetch, known):
    """Its models that can use tools (a job needs them), with their prices; only those opencode knows (known), when it
    could say."""
    known = {m for m in known if m.startswith(OPENROUTER + "/")}
    data = json.loads(fetch(MODEL_LIST))
    out = []
    for item in data["data"]:
        model = f"{OPENROUTER}/{item['id']}"
        if "tools" not in (item.get("supported_parameters") or []) or model.endswith(":batch") or \
                not names.CODER_MODEL.fullmatch(model) or (known and model not in known):
            continue
        price = item.get("pricing") or {}
        out.append({"model": model, "girdi": _price(price.get("prompt")), "cikti": _price(price.get("completion"))})
    return out


def _fetch(url, seconds=20):
    """The answer's bytes; OSError when it is too long or takes longer than that in all (a timeout is per read)."""
    import time
    import urllib.request
    end, parts, size = time.monotonic() + seconds, [], 0
    with urllib.request.urlopen(url, timeout=10) as answer:
        while True:
            part = answer.read1(65536)
            if not part:
                return b"".join(parts)
            parts.append(part)
            size += len(part)
            if size > MAX_LIST or time.monotonic() > end:
                raise OSError("the model list took too long")


def models(cfg, coder, fetch=_fetch, run=subprocess.run):
    """[{model, girdi, cikti}] the owner can choose from for this program (dollars per million tokens, None = not told),
    sorted by name; None when the list could not be read. Codex has no list to ask for."""
    if coder == CODEX:
        return [{"model": MODELS[CODEX], "girdi": None, "cikti": None}]
    try:
        if coder == OPENROUTER:
            out = _openrouter_models(fetch, _opencode_models(cfg, run))
        else:
            out = [{"model": m, "girdi": None, "cikti": None} for m in _opencode_models(cfg, run)
                   if m.startswith("opencode-go/") and names.CODER_MODEL.fullmatch(m)]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    return sorted(out, key=lambda m: m["model"]) or None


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
