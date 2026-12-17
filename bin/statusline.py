#!/usr/bin/env python3
"""A Claude Code statusline command that saves your plan's usage limits for the office.

Claude Code runs the statusline command on every turn with a JSON object on stdin; its `rate_limits` holds the
5-hour and weekly windows (`used_percentage`, `resets_at`). This script writes only those two windows and the time,
atomically and private to you (mode 0600), to the file bin/limitler.py reads (`~/.claude/ofis/limitler.json`, or
office.json `plan_limits.file` passed as `--file`). It prints a short line ("5h 42% · week 18%") so it can be the
whole statusline; with `--quiet` it prints nothing, for calling it from a statusline script you already have:

    "statusLine": {"type": "command", "command": "python3 /path/to/office/bin/statusline.py"}
    # or, inside your own script:  echo "$input" | python3 /path/to/office/bin/statusline.py --quiet

It never fails the statusline: any problem means no file change and exit 0. Standard library only."""
import argparse
import json
import os
import sys
import tempfile
import time

DEFAULT_FILE = "~/.claude/ofis/limitler.json"  # bin/limitler.py VARSAYILAN_DOSYA
WINDOWS = (("five_hour", "5h"), ("seven_day", "week"))


def limits(payload):
    """{five_hour, seven_day, saved_at} from the statusline JSON, or None when it carries no usable window."""
    raw = payload.get("rate_limits") if isinstance(payload, dict) else None
    if not isinstance(raw, dict):
        return None
    out = {key: raw.get(key) for key, _ in WINDOWS if isinstance(raw.get(key), dict)}
    if not out:
        return None
    out["saved_at"] = int(time.time())
    return out


def save(data, path):
    folder = os.path.dirname(path) or "."
    os.makedirs(folder, mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".limits-", dir=folder)  # created 0600
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def line(data):
    parts = []
    for key, label in WINDOWS:
        pct = (data.get(key) or {}).get("used_percentage")
        if isinstance(pct, (int, float)) and not isinstance(pct, bool):
            parts.append(f"{label} {round(pct)}%")
    return " · ".join(parts)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Save Claude Code's plan usage limits for the office page.")
    ap.add_argument("--file", default=DEFAULT_FILE, help=f"where to write (default {DEFAULT_FILE})")
    ap.add_argument("--quiet", action="store_true", help="print nothing (when called from another statusline)")
    args = ap.parse_args(argv)
    try:
        data = limits(json.loads(sys.stdin.read() or "null"))
        if data is None:
            return 0
        save(data, os.path.expanduser(args.file))
        if not args.quiet:
            print(line(data))
    except Exception:  # never break the statusline
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
