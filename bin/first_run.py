"""The first start (owner decision 2026-12-23): without a settings file `python3 bin/server.py` serves a setup page
instead of the office. The owner goes through it step by step (web/setup.html, web/setup.js): language and names, which
AI memberships they have, who works first and second, the notes folder, the projects, the limits and the privacy
lists. The last step writes office.json once and the office starts in its place.

- Nothing is written before the last step. The page keeps the answers; check() tells what is wrong with one step's,
  with the same rules as the Settings tab (bin/ayarlar.py, bin/workers.py, bin/sahip.py). Everything set here can be
  changed there later, except the notes folder.
- An existing settings file is never overwritten (O_EXCL), and an office that has one never sees this page.
- The server: 127.0.0.1 only, the office's own ports, its Host / Origin / page-token checks and its security headers;
  only the page's own files are served.
- `python3 bin/first_run.py --preview` shows the page beside a running office and writes nothing.
"""
import hmac
import json
import os
import re
import secrets
import shlex
import sys
import threading
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ayarlar  # noqa: E402
import autostart  # noqa: E402
import dil  # noqa: E402
import launch  # noqa: E402
import names  # noqa: E402
import sahip  # noqa: E402
import workers  # noqa: E402
import yasaklar  # noqa: E402

ROOT = launch.ROOT
C, P = names.CONFIG, names.CONFIG.PROJECTS
M = dil.Metin
WEB_DIR = os.path.join(ROOT, "web")
FILES = {"style.css": "text/css; charset=utf-8", "favicon.svg": "image/svg+xml",
         **{f: "text/javascript; charset=utf-8" for f in ("setup.js", "calisanlar.js", "i18n.js", "i18n-en.js")}}
STEPS = ("ad", "uyelik", "secim", "notlar", "projeler", "sinirlar", "ozet")
FIELDS = ("dil", "ofis_adi", "sahip_adi", "uyelikler", "birinci", "ikinci", "kendiliginden", "notlar", "arge",
          "projeler", "sinirlar", "gizlilik", "otomatik")
PROJECT_FIELDS = ("ad", "path", "description", "dis", "ucretsiz")
MAX_PROJECTS = 40
MAX_BODY = 128 * 1024
PORTS = range(8800, 8820)
# where people keep their projects; ~/Documents and ~/Desktop are left out (macOS asks for permission to look there)
CODE_FOLDERS = ("Dev", "Developer", "Projects", "Code", "src", "repos", "git", "workspace", "work")
STARTED, AUTOSTARTED, STOPPED = "started", "autostarted", "stopped"


# --- suggestions ---

def _home(path):
    home = os.path.realpath(os.path.expanduser("~"))
    return "~" + path[len(home):] if path.startswith(home + os.sep) else path


def vaults():
    """The Obsidian vaults of this computer, the open one first, from Obsidian's own list (the notes are not read)."""
    path = os.path.expanduser("~/Library/Application Support/obsidian/obsidian.json")
    try:
        with open(path, encoding="utf-8") as f:
            items = json.load(f)["vaults"].values()
        items = [v for v in items if isinstance(v, dict) and isinstance(v.get("path"), str)]
        items.sort(key=lambda v: (v.get("open") is not True, -(v.get("ts") or 0)))
        return [_home(v["path"]) for v in items][:10]
    except (OSError, ValueError, KeyError, AttributeError, TypeError):
        return []


def _about(folder):
    """The title of the project's README, "" without one: a first draft of its description."""
    for name in ("README.md", "readme.md"):
        try:
            with open(os.path.join(folder, name), encoding="utf-8", errors="replace") as f:
                for line in f.read(4096).splitlines():
                    if re.match(r"#\s+\S", line):
                        return " ".join(re.sub(r"[#*_`<>\[\]]|\([^)]*\)", " ", line).split())[:120]
        except OSError:
            continue
    return ""


def candidates(limit=60):
    """The git projects in the usual code folders: [{ad, path, description}]."""
    out, seen, used = [], set(), {"arge", *ayarlar.AYRILMIS}
    for base in CODE_FOLDERS:
        base = os.path.join(os.path.expanduser("~"), base)
        try:
            entries = sorted(os.scandir(base), key=lambda e: e.name.casefold())
        except OSError:
            continue
        for e in entries:
            if e.name.startswith(".") or launch.is_forbidden_path(e.path):
                continue
            try:
                if not e.is_dir(follow_symlinks=False) or not os.path.exists(os.path.join(e.path, ".git")):
                    continue
                st = os.stat(e.path)
            except OSError:
                continue
            real = os.path.realpath(e.path)
            if (st.st_dev, st.st_ino) in seen or launch.is_forbidden_path(real) or \
                    ayarlar._icinde(real, ROOT) or ayarlar._icinde(ROOT, real):
                continue
            seen.add((st.st_dev, st.st_ino))
            name = re.sub(r"[^a-z0-9]+", "-", yasaklar.fold(e.name)).strip("-")[:40].strip("-")
            if not name or name in used:
                continue
            used.add(name)
            out.append({"ad": name, "path": _home(real), "description": _about(real) or e.name})
            if len(out) == limit:
                return out
    return out


def start_values():
    """What the page starts from."""
    example = names.canon_config(_example())
    found = vaults()
    privacy = example.get(C.PRIVACY) or {}
    return {"adimlar": list(STEPS), "klasor": _home(ROOT), "obsidian": found,
            "notlar": (found[0] if found else "~/Documents/Obsidian Vault") + "/" + names.VAULT_FOLDER,
            "arge": example[C.PROJECTS]["arge"][P.PATH], "adaylar": candidates(),
            "sinirlar": ayarlar.sinirlar_ozet(example),
            "gizlilik": {field: list(privacy.get(key) or []) for field, key in ayarlar.GIZLILIK.items()},
            "ad_regex": ayarlar.AD.pattern, "ayrilmis": [*ayarlar.AYRILMIS, "arge"],
            "macos": sys.platform == "darwin"}


# --- the answers ---

def _example():
    with open(os.path.join(ROOT, names.EXAMPLE_FILE), encoding="utf-8") as f:
        return json.load(f)


def notes_errors(value, field="notlar"):
    """The office's folder inside an Obsidian vault: its parent counts as the vault, so it cannot lie directly in the
    home folder or in ~/Documents (every project below that folder would count as part of the notes)."""
    if not isinstance(value, str) or not value.strip():
        return [M("Klasör yolu boş olamaz.", field)]
    if len(value) > ayarlar.YOL_SINIRI or ayarlar.KONTROL.search(value) or ayarlar.SATIR.search(value):
        return [M("Klasör yolu geçersiz.", field)]
    full = os.path.expanduser(value.strip())
    if not os.path.isabs(full):
        return [M("Klasör yolu tam yol olmalı (/ ya da ~ ile başlamalı).", field)]
    real, home = os.path.realpath(full), os.path.realpath(os.path.expanduser("~"))
    wide = (home, os.path.join(home, "Documents"), os.path.join(home, "Desktop"), os.path.dirname(home), os.sep)
    if real in wide or (field == "notlar" and os.path.dirname(real) in wide):
        return [M("Bu klasör fazla geniş bir yerde. Obsidian klasörünün içinde bir klasör seç, ör. "
                  "~/Documents/Obsidian Vault/Office.", field) if field == "notlar" else
                M("Kendi başına bir klasör seç, ör. ~/ofis-arge.", field)]
    if os.path.lexists(real) and not os.path.isdir(real):
        return [M("Bu adda bir dosya var; bir klasör yaz.", field)]
    root = os.path.realpath(ROOT)
    if ayarlar._icinde(real, root) or real == root or real.startswith(root + os.sep):
        return [M("Klasör, ofisin kendi klasörünün içinde olamaz.", field)]
    if ayarlar._kisisel_klasor(real) and "/Library/Mobile Documents/" not in real:  # iCloud vaults live there
        return [M("Bu klasör bilgisayarın kişisel ayar klasörlerinden biri; başka bir klasör seç.", field)]
    return []


def _text(data, key):
    return data[key].strip() if isinstance(data.get(key), str) else ""


def _projects(data):
    items = data.get("projeler")
    return [p for p in items if isinstance(p, dict)] if isinstance(items, list) else []


def _worker_body(data):
    items = _projects(data)
    return {"uyelikler": data.get("uyelikler"), "birinci": data.get("birinci"), "ikinci": data.get("ikinci"),
            "kendiliginden": data.get("kendiliginden"),
            "projeler": [p["ad"] for p in items if p.get("dis") is True and isinstance(p.get("ad"), str)],
            "ucretsiz_projeler": [p["ad"] for p in items if p.get("ucretsiz") is True and isinstance(p.get("ad"), str)]}


def _project_errors(data):
    """The errors of every project row; an error's field is "<row>.<field>"."""
    raw = data.get("projeler")
    if not isinstance(raw, list) or len(raw) > MAX_PROJECTS or not all(
            isinstance(p, dict) and set(p) <= set(PROJECT_FIELDS) for p in raw):
        return [M("Projeler okunamadı; en çok {sayi} proje ekleyebilirsin.", "projeler", sayi=MAX_PROJECTS)]
    errors, cfg = [], {C.VAULT_FOLDER: _text(data, "notlar"),
                       C.PROJECTS: {"arge": {P.PATH: _text(data, "arge")}}}
    for i, p in enumerate(raw):
        fields = {"path": p.get("path"), "description": p.get("description")}
        for e in ayarlar.proje_dogrula(cfg, p.get("ad"), fields):
            e.alan = f"{i}.{e.alan or 'ad'}"
            errors.append(e)
        if isinstance(p.get("ad"), str) and isinstance(p.get("path"), str):
            cfg[C.PROJECTS].setdefault(p["ad"], {P.PATH: p["path"]})
    return errors


def check(data, step):
    """The errors of one step's answers (dil.Metin with their field), [] when the page may go on."""
    if step == "ad":
        return dil.dogrula(data.get("dil")) + ayarlar.ofis_adi_dogrula(data.get("ofis_adi")) + \
            ayarlar._alanda(sahip.dogrula(data.get("sahip_adi")), "sahip_adi")
    if step in ("uyelik", "secim"):
        body = {**_worker_body(data), "projeler": [], "ucretsiz_projeler": []}
        if step == "uyelik":
            body.update(birinci=workers.CLAUDE, ikinci=workers.NONE, kendiliginden=False)
        return workers.check({}, body)
    if step == "notlar":
        errors = notes_errors(data.get("notlar")) + notes_errors(data.get("arge"), "arge")
        if not errors:
            notes, arge = (os.path.realpath(os.path.expanduser(_text(data, k))) for k in ("notlar", "arge"))
            vault = os.path.dirname(notes)
            if (arge + os.sep).startswith(vault + os.sep) or (vault + os.sep).startswith(arge + os.sep):
                errors.append(M("Araştırma klasörü Obsidian klasörünün içinde ya da üstünde olamaz.", "arge"))
        return errors
    if step == "projeler":
        return _project_errors(data)
    if step == "sinirlar":
        limits, privacy = data.get("sinirlar"), data.get("gizlilik")
        if not isinstance(limits, dict) or not isinstance(privacy, dict):
            return [M("Sınırlar okunamadı; sayfayı yenileyip tekrar dene.")]
        return ayarlar.sinirlar_dogrula(limits) + ayarlar.gizlilik_dogrula(
            {C.VAULT_FOLDER: _text(data, "notlar"),
             C.PROJECTS: {p["ad"]: {P.PATH: p.get("path")} for p in _projects(data) if isinstance(p.get("ad"), str)}},
            privacy)
    return [] if isinstance(data.get("otomatik"), bool) else [M("Ofisin ne zaman başlayacağını seç.", "otomatik")]


def build(data):
    """The whole office.json of checked answers: office.example.json with them in place."""
    cfg = names.canon_config(_example())
    cfg.update({C.OFFICE_NAME: _text(data, "ofis_adi"), C.OWNER_NAME: _text(data, "sahip_adi"), C.LANGUAGE: data["dil"],
                C.VAULT_FOLDER: _home(os.path.realpath(os.path.expanduser(_text(data, "notlar"))))})
    projects = cfg[C.PROJECTS]
    projects["arge"][P.PATH] = _home(os.path.realpath(os.path.expanduser(_text(data, "arge"))))
    for p in _projects(data):
        projects[p["ad"]] = {P.PATH: ayarlar.yol_yazimi(p["path"]), P.DESCRIPTION: p["description"].strip()}
    workers.apply(cfg, _worker_body(data))
    cfg.update({key: data["sinirlar"][field] for field, (key, _, _) in ayarlar.SINIRLAR.items()
                if field in data["sinirlar"]})
    cfg[C.PRIVACY] = ayarlar.gizlilik_blogu(data["gizlilik"])
    return cfg


def write(target, cfg):
    """Creates the folders and the settings file (0600, never over an existing one): written beside its place and linked
    there whole, so a full disk leaves no half file behind."""
    for folder in (cfg[C.VAULT_FOLDER], cfg[C.PROJECTS]["arge"][P.PATH]):
        os.makedirs(os.path.expanduser(folder), exist_ok=True)
    draft = f"{target}.{secrets.token_hex(4)}.tmp"
    fd = os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.link(draft, target)  # FileExistsError when a settings file appeared meanwhile
    finally:
        os.unlink(draft)


def left_to_do(cfg):
    """The folders Claude Code does not trust yet, each with the command that asks: no session starts in them before."""
    out = []
    for name, path in [("", ROOT)] + [(n, e[P.PATH]) for n, e in cfg[C.PROJECTS].items()]:
        real = os.path.realpath(os.path.expanduser(path))
        if launch.folder_trusted(real) is not True:
            out.append({"ad": name, "komut": f"cd {shlex.quote(real)} && claude"})
    return out


def disk_access(cfg):
    """The python program macOS has to let in ("" = none): launchd starts the office without the Terminal's rights, so
    notes in Documents, on the Desktop or in iCloud stay closed to it until it has Full Disk Access."""
    notes, home = os.path.realpath(os.path.expanduser(cfg[C.VAULT_FOLDER])), os.path.realpath(os.path.expanduser("~"))
    closed = ("Documents", "Desktop", os.path.join("Library", "Mobile Documents"))
    return os.path.realpath(sys.executable) if any(notes.startswith(os.path.join(home, d) + os.sep) for d in closed) else ""


class Setup:
    """One setup page. finished: None while it runs, then STARTED or AUTOSTARTED."""

    def __init__(self, target, preview=False):
        self.target, self.preview = target, preview
        self.token = secrets.token_urlsafe(32)
        self.finished = None
        self.lock = threading.Lock()
        self.port = 0
        self.httpd = None

    def answer(self, status, errors, data, step=""):
        lang = data.get("dil") if data.get("dil") in dil.DILLER else "en"
        return status, {"hatalar": [dil.cevir(e, lang) for e in errors], "alanlar": [getattr(e, "alan", "") for e in errors],
                        "adim": step}

    def post(self, path, body):
        data = body.get("veri")
        if not isinstance(data, dict) or not set(data) <= set(FIELDS):
            return 400, {"error": "unknown fields"}
        if path == "/api/setup/check":
            if body.get("adim") not in STEPS:
                return 400, {"error": "unknown step"}
            errors = check(data, body["adim"])
            return self.answer(400 if errors else 200, errors, data, body["adim"])
        with self.lock:
            if self.finished:
                return 409, {"error": "already finished"}
            for step in STEPS:
                errors = check(data, step)
                if errors:
                    return self.answer(400, errors, data, step)
            cfg = build(data)
            if not self.preview:
                try:
                    write(self.target, cfg)
                except FileExistsError:
                    return self.answer(409, [M("Ayar dosyası bu arada oluşmuş; üzerine yazılmadı. Ofisi yeniden başlat.")],
                                       data, "ozet")
                except OSError as e:
                    return self.answer(500, [M("Yazılamadı: {neden}. Klasörü ve izinleri denetle.",
                                               neden=f"{e.strerror or type(e).__name__}: {e.filename or ''}")],
                                       data, "ozet")
                self.finished = AUTOSTARTED if data["otomatik"] else STARTED
            return 200, {"tamam": True, "onizleme": self.preview, "klasorler": left_to_do(cfg),
                         "tam_disk": disk_access(cfg) if data["otomatik"] else ""}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    page = None  # the Setup it serves

    def log_message(self, *args):
        pass

    def _send(self, status, data, ctype, extra=None):
        self.send_response(status)
        for key, value in {"Content-Type": ctype, "Content-Length": str(len(data)), "Cache-Control": "no-store",
                           "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
                           **(extra or {})}.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)

    def _json(self, status, data):
        self._send(status, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def _origins(self):
        return {f"http://{h}:{self.page.port}" for h in ("127.0.0.1", "localhost")}

    def _host_ok(self):
        if f"http://{self.headers.get('Host')}" in self._origins():
            return True
        self.close_connection = True
        self._json(403, {"error": "host not allowed"})
        return False

    def do_GET(self):
        if not self._host_ok():
            return
        path = urlsplit(self.path).path
        if path in ("/", "/index.html"):
            import server  # lazy: bin/server.py loads this module at a first start
            with open(os.path.join(WEB_DIR, "setup.html"), encoding="utf-8") as f:
                html = f.read().replace(server.INJECT_MARKER, self.page.token)
            return self._send(200, html.encode(), "text/html; charset=utf-8",
                              {"Content-Security-Policy": server.App.csp(html)})
        if path == "/api/setup":
            return self._json(200, start_values())
        if path == "/api/programlar":
            return self._json(200, workers.found({}))
        name = path.lstrip("/")
        if name in FILES:
            with open(os.path.join(WEB_DIR, name), "rb") as f:
                return self._send(200, f.read(), FILES[name])
        return self._json(404, {"error": "not found"})

    def do_POST(self):
        self.close_connection = True  # a refused body is never read as the next request
        if not self._host_ok():
            return
        if self.headers.get("Origin") not in self._origins():
            return self._json(403, {"error": "origin not allowed"})
        if not hmac.compare_digest((self.headers.get("X-Ofis-Token") or "").encode(), self.page.token.encode()):
            return self._json(403, {"error": "invalid token"})
        if self.headers.get_content_type() != "application/json":
            return self._json(415, {"error": "content type must be application/json"})
        length = self.headers.get("Content-Length") or ""
        if not length.isdigit() or int(length) > MAX_BODY:
            return self._json(413, {"error": "body too large"})
        try:
            body = json.loads(self.rfile.read(int(length)).decode("utf-8"))
        except ValueError:
            return self._json(400, {"error": "invalid JSON"})
        path = urlsplit(self.path).path
        if not isinstance(body, dict) or path not in ("/api/setup/check", "/api/setup/finish"):
            return self._json(404, {"error": "not found"})
        self._json(*self.page.post(path, body))
        if self.page.finished:
            threading.Thread(target=self.page.httpd.shutdown, daemon=True).start()


def bind(setup, ports=PORTS):
    from server import PageServer  # lazy: bin/server.py loads this module at a first start
    handler = type("SetupHandler", (Handler,), {"page": setup})
    for port in ports:
        try:
            setup.httpd = PageServer(("127.0.0.1", port), handler)
        except OSError:
            continue
        setup.httpd.daemon_threads = True
        setup.port = setup.httpd.server_address[1]
        return setup
    raise OSError(f"no free port in {ports[0]}-{ports[-1]}")


def run(target, preview=False, ports=PORTS, open_page=None):
    """Serves the page until the owner finishes (-> STARTED or AUTOSTARTED) or stops it (-> STOPPED)."""
    setup = bind(Setup(target, preview), ports)
    url = f"http://127.0.0.1:{setup.port}"
    print(f"office: first start — open {url} to set the office up", flush=True)
    if open_page:
        open_page(url)
    try:
        setup.httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        setup.httpd.server_close()
    return setup.finished or STOPPED


def open_browser(url):
    """Opens the page for someone who started the server in a Terminal (never under launchd or in a test)."""
    if sys.stdout.isatty():
        import webbrowser
        webbrowser.open(url)


def start_office(outcome, lock=None):
    """What follows the setup page: the office itself in this process's place, or its autostart entry (launchd then
    runs the office and this process ends). Returns an exit code when nothing takes over."""
    if outcome == STOPPED:
        return 0
    if lock is not None:
        lock.close()  # the office that starts now takes it
    if outcome == AUTOSTARTED and os.environ.get("XPC_SERVICE_NAME") not in autostart.LABELS and \
            autostart.main(["autostart.py", "install"]) == 0:  # (started by launchd: the entry is there already)
        return 0
    os.execv(sys.executable, [sys.executable, os.path.join(ROOT, "bin", "server.py")])


def main(argv):
    if argv != ["--preview"]:
        print("usage: python3 bin/first_run.py --preview   (shows the setup page; writes nothing)\n"
              "The real setup starts by itself: python3 bin/server.py without an office.json.", file=sys.stderr)
        return 2
    run("", preview=True, open_page=open_browser)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
