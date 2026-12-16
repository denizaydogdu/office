"""PostToolUse hook of project sessions: hands the session the server's limit warning mid-turn (2026-11-25).

The office's answer path (durum/giden) never interrupts a busy session, and a job usually works in one long turn, so
a "report now" warning sent that way arrived only after the turn (too late). Instead the post office writes a flag
file durum/sinir_uyarisi/<session>.json ({"id", "is", "metin"}; bin/postoffice.py _warn_near_limit) and every project
session carries this hook in its --settings (bin/launch.py bg_settings). The hook command first tests the flag file
in the shell (`[ -e … ] && python3 …`), so a tool call without a warning starts no Python at all.

When the flag exists the hook claims it with one atomic rename to <session>.verildi.json (parallel tool calls: only
the renamer emits) and prints the text as PostToolUse additionalContext, which the model sees after the tool result.
It never blocks a tool call and never fails one: every path exits 0 with no output on error. The session can write
neither file through its tools (Edit/Write are denied in this repository); a forged flag could only put text into
its own context, a removed one only drops its own warning. The server's record (`bildirilen`) stays the source of
idempotency: the flag is written once per job and limit pair. Standard library only.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # run as `python3 -I` (no script folder on the path)
import names  # noqa: E402 — standard library only (bin/names.py)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOLDER = names.STATE_DIRS.LIMIT_WARNINGS  # written in the write form; claim() looks in every spelling
SESSION_NAME = names.session_name_re()  # any generation ("ofis-…", "office-…")
MAX_FLAG = 16 * 1024
CLAIMED = ".verildi.json"


def flag_path(durum_dir, session):
    return os.path.join(durum_dir, FOLDER, f"{session}.json")


def claim(durum_dir, session):
    """The flag's text once (renamed to <session>.verildi.json first), else None. The flag folder of every spelling
    is tried (the write form first)."""
    if not SESSION_NAME.fullmatch(session or ""):
        return None
    for folder in names.dirs(FOLDER, "state_dirs"):
        if os.path.lexists(os.path.join(durum_dir, folder, f"{session}.json")):
            return _claim(os.path.join(durum_dir, folder), session)
    return None


def _claim(folder, session):
    path = os.path.join(folder, f"{session}.json")
    claimed = os.path.join(folder, f"{session}{CLAIMED}")
    try:
        if os.path.islink(path):
            return None
        os.replace(path, claimed)  # atomic: a parallel hook finds no flag any more
        with open(claimed, encoding="utf-8") as f:
            data = json.loads(f.read(MAX_FLAG))
    except (OSError, ValueError):
        return None
    text = data.get("metin") if isinstance(data, dict) else None
    return text.strip() if isinstance(text, str) and text.strip() else None


def output(text):
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text}},
                      ensure_ascii=False)


def main(argv):
    try:
        session = argv[1] if len(argv) > 1 else ""
        durum_dir = argv[2] if len(argv) > 2 else names.state_dir(ROOT)
        text = claim(durum_dir, session)
        if text:
            sys.stdout.write(output(text) + "\n")
    except Exception:  # noqa: BLE001 — a hook never fails a tool call
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
