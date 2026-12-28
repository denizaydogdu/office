"""Which AI programs the owner has and who works first (owner decision 2026-12-23): the settings behind the page's
"Üyelikler ve çalışanlar" section and the first-run wizard.

- office.json `memberships` {codex, opencode_go, openrouter, <provider id>…}: a membership set to false is used nowhere: not as the external coder
  (bin/dis_kodlayici.py izin_reddi) and, for codex, not as a reviewer (bin/denetci.py reviewers). Absent = allowed, as
  before this setting. Claude has no switch: the CEO, planning and the reviews run on it.
- Any other provider the owner saved a key for in OpenCode (`opencode auth login`) is found by itself and named by its
  OpenCode id ("deepseek", "mistral"). What it bills is not known, so it counts as real money: only a yes makes it a
  membership, and it never takes over by itself.
- The two choices live in the `external_coder` block: the program is its `model` (codex/… or an OpenCode model), `role`
  says whether it is the first or the second choice for its projects' easy / general / code jobs, Claude is the other
  one; `takeover` says what happens when the first one cannot work: "auto" (the second takes the job if nothing was
  written yet) or "ask" (the owner is asked). The defaults, second + ask, are the office's behaviour before this
  setting: the external coder works only when it is asked for.
- `tier_models` in that block (2026-12-27) names who does one kind of task: {tier: "claude" or a model}, for planning,
  code, general and easy. A tier without an entry follows the two choices (planning: Claude). `role: none` = no program
  for the other tiers, only these entries.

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
PROVIDER = re.compile(r"[a-z0-9][a-z0-9.-]{0,30}")  # an OpenCode provider id
OWN_IDS = (CLAUDE, CODEX, OPENROUTER, NONE, "opencode", "opencode-go")  # never the id of another provider
FIRST, SECOND, ONLY_TIERS = "first", "second", "none"
TIERS = (names.TIER.PLANNING, names.TIER.CODE, names.TIER.GENERAL, names.TIER.EASY)  # the rows of "Hangi işi kim yapsın?"
AUTO, ASK = "auto", "ask"
MODELS = {CODEX: codex_runner.DEFAULT_MODEL, OPENCODE: "opencode-go/kimi-k3",
          OPENROUTER: "openrouter/google/gemini-3.8-flash"}
HOSTS = {CODEX: codex_runner.HOST, OPENCODE: "opencode.ai", OPENROUTER: "openrouter.ai"}  # the one model host of an isolated project
FIELDS = ("uyelikler", "birinci", "ikinci", "kendiliginden", "projeler", "ucretsiz_projeler", "model", "katmanlar")
M = dil.Metin


def _block(cfg, key):
    value = names.canon_config(cfg).get(key) if isinstance(cfg, dict) else None
    return value if isinstance(value, dict) else {}


def other(kind):
    """True for a provider the office has no row of its own for."""
    return isinstance(kind, str) and bool(PROVIDER.fullmatch(kind)) and kind not in OWN_IDS


def per_token(coder):
    """OpenRouter bills every token; what another provider bills is not known, so it counts the same."""
    return coder == OPENROUTER or other(coder)


def name_of(coder):
    return NAMES.get(coder, coder)


def known_coder(coder):
    """A program or provider whose models may be asked for: one of ours, or one with a login in OpenCode."""
    import dis_kodlayici as dis
    return coder in CODERS or (other(coder) and coder in dis.girisler())


def member(cfg, kind):
    """False only when the owner said they do not have it; where every token may be billed only a yes counts."""
    if per_token(kind):
        return _block(cfg, C.MEMBERSHIPS).get(kind) is True
    return _block(cfg, C.MEMBERSHIPS).get(kind) is not False


def coder_of(model):
    if codex_runner.mine(model):
        return CODEX
    provider, slash, _ = str(model or "").partition("/")
    return provider if slash and per_token(provider) else OPENCODE


def role(cfg):
    value = _block(cfg, E).get(E.ROLE)
    return value if value in (FIRST, ONLY_TIERS) else SECOND


def tier_models(cfg):
    """{tier: CLAUDE or a model id}: the owner's own choice per kind of task; an entry that cannot be read is none."""
    raw = _block(cfg, E).get(E.TIER_MODELS)
    return {t: v for t, v in raw.items() if t in TIERS and isinstance(v, str) and
            (v == CLAUDE or names.CODER_MODEL.fullmatch(v))} if isinstance(raw, dict) else {}


def external(models):
    """The entries of a tier_models dict that name a program besides Claude."""
    return {t: m for t, m in models.items() if m and m != CLAUDE}


def auto(cfg):
    return _block(cfg, E).get(E.TAKEOVER) == AUTO


def _names(value):
    return [p for p in value if isinstance(p, str)] if isinstance(value, list) else []


def choice(cfg):
    """The page's view: {uyelikler {codex, opencode_go, openrouter}, birinci, ikinci, kendiliginden, projeler, ucretsiz_projeler,
    model, kayitli_model (also while the external coder is off), varsayilan_modeller, katmanlar {tier: "" (follows the two
    choices), "claude" or a model}, genel_katmanlar: the tiers the two choices cover}."""
    block = _block(cfg, E)
    model = block.get(E.MODEL) if isinstance(block.get(E.MODEL), str) else ""
    coder = coder_of(model) if block.get(E.ENABLED) is True and model and role(cfg) != ONLY_TIERS else ""
    own, covered = tier_models(cfg), block.get(E.TIERS)
    first = role(cfg) == FIRST
    cfg = names.canon_config(cfg) if isinstance(cfg, dict) else {}
    others = [k for k in _block(cfg, C.MEMBERSHIPS) if other(k)]
    return {"uyelikler": {k: member(cfg, k) for k in (*CODERS, *others)},
            "birinci": coder if coder and first else CLAUDE, "ikinci": (CLAUDE if first else coder) if coder else NONE,
            "kendiliginden": auto(cfg), "projeler": _names(block.get(E.PROJECTS)),
            "ucretsiz_projeler": _names(cfg.get(C.FREE_REVIEWER_PROJECTS)), "model": model if coder else "",
            "kayitli_model": model, "varsayilan_modeller": dict(MODELS), "katmanlar": {t: own.get(t, "") for t in TIERS},
            "genel_katmanlar": [t for t in TIERS if t != names.TIER.PLANNING and
                                (not isinstance(covered, list) or t in covered)]}


def check(cfg, body):
    """The errors of a page body (FIELDS), [] when it can be written."""
    errors = []
    have = body.get("uyelikler")
    if not isinstance(have, dict) or not set(CODERS) <= set(have) or len(have) > 100 or \
            not all(k in CODERS or other(k) for k in have) or not all(isinstance(v, bool) for v in have.values()):
        return [M("Üyelikler okunamadı; sayfayı yenileyip tekrar dene.", "uyelikler")]
    first, second, coder = body.get("birinci"), body.get("ikinci"), None
    if first not in (CLAUDE, *have):
        errors.append(M("Birinci seçeneği seç.", "birinci"))
    elif second not in (CLAUDE, NONE, *have):
        errors.append(M("İkinci seçeneği seç.", "ikinci"))
    elif first == second:
        errors.append(M("Birinci ve ikinci seçenek aynı olamaz.", "ikinci"))
    elif CLAUDE not in (first, second):
        errors.append(M("İki seçenekten biri Claude olmalı: CEO, müdürler ve hakem Claude ile çalışır.", "ikinci"))
    else:
        coder = _coder(body)
        if coder and not have[coder]:
            errors.append(M("{ad} üyeliğin işaretli değil; önce onu işaretle ya da başka bir seçenek seç.",
                            "birinci" if coder == first else "ikinci", ad=name_of(coder)))
        model = body.get("model")  # not sent: it stays; "": the program's default
        stored = _block(cfg, E).get(E.MODEL)  # what the file already has for this program may always stay
        same = isinstance(model, str) and model == stored and coder_of(model) == coder
        if coder and other(coder) and not model and not (model is None and stored and coder_of(stored) == coder):
            errors.append(M("Listeden bir model seç.", "model"))  # it has no default here
        if coder and model not in (None, "") and not same and not (
                isinstance(model, str) and names.CODER_MODEL.fullmatch(model) and coder_of(model) == coder and
                (coder != OPENCODE or model.startswith("opencode-go/"))):
            errors.append(M("Bu ad {ad} için geçerli bir model adı değil. Örnek: {ornek}", "model",
                            ad=name_of(coder), ornek=MODELS.get(coder, coder + "/…")))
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
        elif key == "projeler" and other(coder):  # its host is not known here, so the one host cannot be named
            shut = next((p for p in value if isinstance(projects[p], dict) and projects[p].get("isolation")), None)
            if shut:
                errors.append(M("{proje} projesinde yalıtım açık; {ad} orada şimdilik çalışamaz.", key, proje=shut,
                                ad=name_of(coder)))
    return errors + (_check_tiers(cfg, body, have, coder) if body.get("katmanlar") is not None else [])


def _check_tiers(cfg, body, have, coder):
    """The errors of the body's katmanlar {tier: "" | "claude" | a model}; a field is "katman-<tier>"."""
    rows = body["katmanlar"]
    if not isinstance(rows, dict) or not set(rows) <= set(TIERS) or not all(isinstance(m, str) for m in rows.values()):
        return [M("Hangi işi kimin yapacağı okunamadı; sayfayı yenileyip tekrar dene.", "katmanlar")]
    errors, stored = [], tier_models(cfg)
    listed = [p for p in body["projeler"] if isinstance(p, str)] if isinstance(body.get("projeler"), list) else []
    for tier, model in external(rows).items():
        field, kind = f"katman-{tier}", coder_of(model)
        if not have.get(kind):
            errors.append(M("{ad} üyeliğin işaretli değil; önce onu işaretle ya da başka bir seçenek seç.", field,
                            ad=name_of(kind)))
        elif model.endswith("/"):  # a provider without a default, nothing chosen yet
            errors.append(M("Listeden bir model seç.", field))
        elif not names.CODER_MODEL.fullmatch(model) or (kind == OPENCODE and model != stored.get(tier) and
                                                        not model.startswith("opencode-go/")):
            errors.append(M("Bu ad {ad} için geçerli bir model adı değil. Örnek: {ornek}", field, ad=name_of(kind),
                            ornek=MODELS.get(kind, kind + "/…")))
        else:
            shut = next((p for p in listed if not reaches(cfg, p, kind, coder)), None)
            if shut:
                errors.append(M("{proje} projesinde yalıtım açık; {ad} orada şimdilik çalışamaz.", field, proje=shut,
                                ad=name_of(kind)))
    return errors


def reaches(cfg, project, kind, coder=None):
    """False when the project is isolated and its one model host is not this program's. coder: the program of the two
    choices about to be saved, whose host an isolated project then gets (apply)."""
    entry = _block(cfg, C.PROJECTS).get(project)
    if not isinstance(entry, dict) or "isolation" not in entry:
        return True
    policy = entry["isolation"] if isinstance(entry["isolation"], dict) else {}
    host = policy.get("model_host")
    if coder in HOSTS and host in HOSTS.values():
        host = HOSTS[coder]
    return fits(kind, host)


def fits(kind, host):
    """True when this program works through an isolated project's one model host. A host of the operator's own that the
    office does not know: only OpenCode can be sent there, its tunnel decides."""
    return kind in HOSTS and (HOSTS[kind] == host or (kind != CODEX and host not in HOSTS.values()))


NAMES = {CLAUDE: "Claude", CODEX: "Codex", OPENCODE: "OpenCode Go", OPENROUTER: "OpenRouter"}  # brands, the same in every language


def _coder(body):
    """The external coder of a page body's two choices, None for Claude alone."""
    return next((x for x in (body["birinci"], body["ikinci"]) if x not in (CLAUDE, NONE)), None)


def new_hosts(data, body):
    """The isolated projects whose one model host the choice in `body` would change (apply)."""
    coder = _coder(body)
    out = []
    for name in body["projeler"] if coder in HOSTS else ():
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
    coder = _coder(body)
    projects = list(dict.fromkeys(body["projeler"]))
    if body.get("katmanlar") is not None:  # not sent (the setup page): they stay
        block[E.TIER_MODELS] = {t: m for t, m in body["katmanlar"].items() if m}
        if not block[E.TIER_MODELS]:
            del block[E.TIER_MODELS]
    alone = not coder and bool(external(tier_models({E: block})))  # only for the kinds of task that name it
    block[E.ENABLED] = bool(coder) or alone
    block[E.PROJECTS] = projects
    if alone:
        block[E.ROLE] = ONLY_TIERS
        block[E.TAKEOVER] = AUTO if body["kendiliginden"] else ASK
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
CATALOG = "https://models.dev/api.json"  # the public list OpenCode itself uses: names and prices of every provider's models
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


def _provider_models(provider, fetch, known):
    """The models opencode offers for this provider's key, with the public list's prices. A price of 0 there often means
    "part of a plan", so it is shown as not known. Without that list the names alone."""
    try:
        listed = json.loads(fetch(CATALOG))[provider]["models"]
    except (OSError, ValueError, KeyError, TypeError):
        listed = {}
    out = []
    for model in known:
        if not model.startswith(provider + "/") or not names.CODER_MODEL.fullmatch(model):
            continue
        item = listed.get(model.partition("/")[2]) if isinstance(listed, dict) else None
        item = item if isinstance(item, dict) else {}
        if item.get("tool_call") is False:  # a job needs tools
            continue
        cost = item.get("cost") if isinstance(item.get("cost"), dict) else {}
        read, write = (c if isinstance(c, (int, float)) and not isinstance(c, bool) and c >= 0 else None
                       for c in (cost.get("input"), cost.get("output")))
        out.append({"model": model, "girdi": read, "cikti": write} if read or write else
                   {"model": model, "girdi": None, "cikti": None})
    return out


def _fetch(url, seconds=20):
    """The answer's bytes; OSError when it is too long or takes longer than that in all (a timeout is per read)."""
    import time
    import urllib.request
    end, parts, size = time.monotonic() + seconds, [], 0
    ask = urllib.request.Request(url, headers={"User-Agent": "office"})  # models.dev refuses Python's own name
    with urllib.request.urlopen(ask, timeout=10) as answer:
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
        elif other(coder):
            out = _provider_models(coder, fetch, _opencode_models(cfg, run))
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


KEY_NAME = re.compile(r"KEY|TOKEN|PAT$")


def _provider_list():
    """{provider id: {isim, yalniz_anahtar}} from OpenCode's own copy of the public list, {} without one: no request for
    it. yalniz_anahtar False: it asks for more than a key (Azure's resource name, an account id), which a run does not get."""
    cache = os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache")
    try:
        with open(os.path.join(cache, "opencode", "models.json"), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    out = {}
    for k, v in data.items() if isinstance(data, dict) else ():
        if isinstance(v, dict) and isinstance(v.get("name"), str) and v["name"].isprintable():
            env = v.get("env") if isinstance(v.get("env"), list) else []
            out[k] = {"isim": v["name"][:40], "yalniz_anahtar": all(KEY_NAME.search(str(x)) for x in env)}
    return out


def _others():
    """{provider id: {isim, anahtar, eksik}} of the other logins in OpenCode; anahtar False = logged in with an account,
    eksik = it needs more than a key: neither can be handed to a run."""
    import dis_kodlayici as dis
    logins = {k: v for k, v in dis.girisler().items() if other(k)}
    known = _provider_list() if logins else {}
    return {k: {"isim": known.get(k, {}).get("isim", k), "anahtar": v,
                "eksik": not known.get(k, {}).get("yalniz_anahtar", True)} for k, v in sorted(logins.items())}


def found(cfg=None, which=shutil.which):
    """The programs on this computer: {claude, codex, opencode_go, openrouter, agy: {kurulu, surum, giris (True / False / None =
    unknown), plan}}. For codex plan "chatgpt" or "api" (an API key: real money); for opencode_go and openrouter giris = its key is
    saved. And saglayicilar: the other providers with a login in OpenCode (_others)."""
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
    out["saglayicilar"] = _others() if opencode else {}
    agy = which("agy")
    out["agy"] = {"kurulu": bool(agy), "surum": _version(agy) if agy else "", "giris": None, "plan": ""}
    return out
