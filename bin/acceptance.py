"""Owner-managed, versioned black-box tests for standalone Python CLI programs and for Java classes.

Only the office reads the suite or decides the outcome. Each case gets a fresh
offline process with its arguments, never the expected output or a test runner.
Java: the suite names the project's source files and holds the owner's own files (a main class that calls them). The
office compiles copies of both without annotation processors or the project's build, then runs the main class.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time

import names

VERSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}")
RUNNER = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
MAX_BYTES = 128 * 1024
MAX_SCRIPT = 1024 * 1024
JAVA_FILE = re.compile(r"(?:[A-Za-z0-9_][A-Za-z0-9_-]*/)*[A-Za-z_][A-Za-z0-9_]*\.java")
JAVA_CLASS = re.compile(r"(?:[a-z_][A-Za-z0-9_]*\.)*[A-Za-z_][A-Za-z0-9_]*")
JAVA_HOME = "/usr/libexec/java_home"


class Invalid(ValueError):
    pass


def required(cfg, project, record):
    """A project policy covers standalone jobs and workflow code, never plan or review steps."""
    entry = cfg.get("projects", {}).get(project)
    return (record.get(names.RECORD_KEYS.STEP_KIND) in (None, "", names.STEP.CODE)
            and isinstance(entry, dict) and "acceptance_suite" in entry)


def configured(cfg, project):
    entry = cfg.get("projects", {}).get(project)
    if not isinstance(entry, dict) or "acceptance_suite" not in entry:
        return None
    version = entry["acceptance_suite"]
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        raise Invalid("invalid acceptance_suite version")
    return version


def read(state, project, version):
    if not state or not isinstance(project, str) or not VERSION.fullmatch(project) or not VERSION.fullmatch(version):
        raise Invalid("invalid acceptance suite location")
    root = Path(state).resolve()
    path = root / "acceptance" / project / (version + ".json")
    try:
        if path.resolve() != path or not path.is_file():
            raise Invalid("missing or linked acceptance suite")
        with path.open("rb") as f:
            raw = f.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise Invalid("acceptance suite too large")
        try:
            spec = json.loads(raw.decode("utf-8"))
        except ValueError as exc:
            raise Invalid("invalid acceptance JSON") from exc
    except (OSError, RuntimeError) as exc:
        raise Invalid("unreadable acceptance suite") from exc
    if isinstance(spec, dict) and set(spec) == {"java", "cases"}:
        _check_java(spec["java"])
    elif not isinstance(spec, dict) or set(spec) != {"script", "cases"} or not isinstance(spec["script"], str) or \
            not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_-]{0,79}\.py", spec["script"]):
        raise Invalid("acceptance requires a top-level Python script or a java block, and cases")
    cases = spec["cases"]
    if not isinstance(cases, list) or not 1 <= len(cases) <= 64:
        raise Invalid("acceptance requires 1 to 64 cases")
    for case in cases:
        if not isinstance(case, dict) or set(case) != {"args", "stdout"} or not isinstance(case["args"], list) or \
                len(case["args"]) > 32 or not isinstance(case["stdout"], str):
            raise Invalid("invalid acceptance case")
        for text in [*case["args"], case["stdout"]]:
            if not isinstance(text, str) or len(text) > 4096 or re.search(r"[\x00\ud800-\udfff]", text):
                raise Invalid("invalid acceptance argument or output")
    return f"{version}:{hashlib.sha256(raw).hexdigest()}:{RUNNER}", spec


def _check_java(java):
    """{"release": 21, "main": class, "sources": [the project's files], "files": {the owner's file: [its lines]}}."""
    if not isinstance(java, dict) or set(java) != {"release", "main", "sources", "files"}:
        raise Invalid("acceptance java requires release, main, sources and files")
    sources, files = java["sources"], java["files"]
    if type(java["release"]) is not int or not 17 <= java["release"] <= 99 or \
            not isinstance(java["main"], str) or not JAVA_CLASS.fullmatch(java["main"]):
        raise Invalid("invalid acceptance java release or main class")
    if not isinstance(sources, list) or not isinstance(files, dict) or not 1 <= len(sources) <= 16 or \
            not 1 <= len(files) <= 16 or len(set(map(str, sources))) != len(sources):
        raise Invalid("acceptance java requires 1 to 16 sources and 1 to 16 files")
    for path in [*sources, *files]:
        if not isinstance(path, str) or len(path) > 300 or not JAVA_FILE.fullmatch(path) or \
                max(map(len, path.split("/"))) > 200:
            raise Invalid("invalid acceptance java path")
    for lines in files.values():
        if not isinstance(lines, list) or not all(isinstance(x, str) and not re.search(r"[\x00\ud800-\udfff]", x)
                                                  for x in lines):
            raise Invalid("invalid acceptance java file")


def verify(state, project, pin):
    if not isinstance(pin, str):
        raise Invalid("invalid acceptance pin")
    version = pin.split(":", 1)[0]
    current, spec = read(state, project, version)
    if current != pin:
        raise Invalid("acceptance suite or runner changed")
    return spec


def summary(proof, lang):
    ok = proof["passed"] == proof["total"]
    if lang == "tr":
        label, outcome = "Kabul", "geçti" if ok else "başarısız"
    else:
        label, outcome = "Acceptance", "passed" if ok else "failed"
    return f"{label} · {proof['version']} · {proof['passed']}/{proof['total']} · {outcome}"


def target(root, path):
    """The bytes of a file under root, read once: a regular file of at most MAX_SCRIPT bytes, never a link, FIFO or
    device. Each folder is opened from the one before it, so none can be swapped for a link on the way."""
    *folders, name = path.split("/")
    try:
        at = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            for folder in folders:
                inner = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=at)
                os.close(at)
                at = inner
            fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=at)  # a FIFO never blocks the open
        finally:
            os.close(at)
        with open(fd, "rb") as f:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise Invalid("missing or linked acceptance target")
            source = f.read(MAX_SCRIPT + 1)
    except OSError as exc:
        raise Invalid("missing or linked acceptance target") from exc
    if len(source) > MAX_SCRIPT:
        raise Invalid("acceptance target too large")
    return source


def _java_home(release, timeout=20, exact=False):
    """A JDK of at least this release (exact: of this one); found by the office, outside the sandbox."""
    try:
        out = subprocess.run([JAVA_HOME, "-v", f"{release}" if exact else f"{release}+"], capture_output=True, text=True,
                             timeout=max(0.1, min(20, timeout)),
                             env={"PATH": "/usr/bin:/bin"})
    except (OSError, subprocess.SubprocessError) as exc:
        raise Invalid("no JDK for acceptance") from exc
    home = os.path.realpath(out.stdout.strip()) if out.returncode == 0 and out.stdout.strip() else ""
    try:  # java_home answers with an older JDK when none fits
        text = Path(home, "release").read_text(encoding="utf-8") if home else ""
    except (OSError, ValueError):
        text = ""
    found = re.search(r'^JAVA_VERSION="(\d+)', text, re.M)
    if not found or int(found.group(1)) < release or (exact and int(found.group(1)) != release) or not os.path.isfile(os.path.join(home, "bin", "javac")):
        raise Invalid(f"no JDK {release} for acceptance")
    return home


def _copy(folder, path, source):
    path = os.path.join(folder, path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Path(path).write_bytes(source)
    return path


def run(cfg, state, project, name, cwd, pin, timeout, on_start):
    import kontrol
    import dis_kodlayici as dis

    spec = verify(state, project, pin)
    version, digest, runner = pin.split(":")
    proof = {"version": version, "digest": digest, "runner": runner, "total": len(spec["cases"]), "passed": 0}
    deadline = time.monotonic() + timeout
    paths = [spec["script"]] if "script" in spec else spec["java"]["sources"]
    sources = {path: target(cwd, path) for path in paths}
    java = spec.get("java")
    home = _java_home(java["release"], deadline - time.monotonic()) if java else ""
    (sandbox, flag, profile), env, area = dis.acceptance_sandbox(cfg, name, cwd, project)

    def execute(argv, readable, writable, **kwargs):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise Invalid("acceptance timeout")
        rules = "(allow file-read* " + " ".join(f"(subpath {dis._q(p)})" for p in [*readable, writable] if p) + ")\n"
        rules += f"(allow file-read-metadata (literal {dis._q(folder)}))\n"  # java resolves its class path through it
        rules += f"(allow file-write* (subpath {dis._q(writable)}))\n"
        # the variables that name the job's area (home, temp, cache …) name this run's own folder instead
        own = {k: v.replace(area, writable) for k, v in env.items()}
        for key, value in own.items():
            if value != env[key] and value.startswith(writable):
                os.makedirs(value, exist_ok=True)
        try:
            return kontrol.run_argv([sandbox, flag, profile + rules, *argv], cwd, remaining, on_start=on_start, env=own,
                                    **kwargs)
        finally:
            dis.surecleri_bitir(area)  # nothing of one case runs beside the next one

    try:
        # Every case runs one copy in a temp folder that no sandboxed process of the project can write or list.
        with tempfile.TemporaryDirectory(prefix="acceptance-") as folder:
            folder = os.path.realpath(folder)
            given, program = os.path.join(folder, "project"), os.path.join(folder, "program")
            copies = [_copy(given if java else program, path, source) for path, source in sources.items()]
            if java:
                owner = os.path.join(folder, "owner")
                copies += [_copy(owner, path, "\n".join(lines).encode("utf-8")) for path, lines in java["files"].items()]
                os.mkdir(program)
                # no processor, no other source or class of the project: only the files the suite names
                compiled = execute([os.path.join(home, "bin", "javac"), "-J-XX:-UsePerfData", "-proc:none",
                                    "-implicit:none", "-encoding", "UTF-8", "--release", str(java["release"]),
                                    "-cp", program, "-sourcepath", program, "-d", program, *copies],
                                   [home, given, owner], program)
                if not kontrol.passed(compiled):
                    # only the lines about the project's files: the others would quote the owner's
                    about = [x[len(given) + 1:] for x in compiled.output.splitlines() if x.startswith(given + "/")]
                    proof["failure"] = "timeout" if compiled.timed_out else ": ".join(["compile", *about[:1]])[:400]
                command = [os.path.join(home, "bin", "java"), "-XX:-UsePerfData", "-XX:TieredStopAtLevel=1",
                           "-Dfile.encoding=UTF-8", "-Dstdout.encoding=UTF-8", "-cp", program, java["main"]]
            else:
                command = [sys.executable, "-I", "-S", copies[0]]
            for number, case in enumerate(spec["cases"] if "failure" not in proof else []):
                # its own empty folder: a case leaves nothing for the next one, the next attempt or the project
                scratch = os.path.join(folder, f"case-{number}")
                os.mkdir(scratch)
                result = execute([*command, *case["args"]], [home, program], scratch,
                                 expected_stdout=case["stdout"].encode("utf-8"))
                shutil.rmtree(scratch, ignore_errors=True)
                if not kontrol.passed(result):
                    proof["failure"] = "timeout" if result.timed_out else (result.output or "exit")
                    break
                proof["passed"] += 1
    finally:
        dis.kontrol_bitti(area)  # also a process that left its group; Hata: the proof does not count
    verify(state, project, pin)
    return proof
