"""What is used of the owner's other AI programs, next to the Claude plan (bin/limitler.py) in the top bar's usage pill.

- Codex writes its plan's 5-hour and weekly windows into its own session files after every turn (CODEX_HOME/sessions/
  YYYY/MM/DD/rollout-*.jsonl, `payload.rate_limits`): the newest reading is read from there. Nothing is asked over the
  network, and of those files only the percentages, the reset times and the time of the reading are used.
- OpenCode and the providers behind it (OpenCode Go, OpenRouter, …) do not tell what is left: `opencode stats` gives the
  tokens of the last 7 days per provider, and what was billed where every token is billed.
Everything is display only: no notice, no limit and no job depends on it.
"""
import json
import os
import subprocess
import threading
import time
from datetime import datetime

import budget
import dil
import limitler
import workers

CODEX_NAME = "Codex"
WINDOWS = {300: "bes_saat", 10080: "haftalik"}  # the plan's windows in minutes -> limitler's names
DAY_FOLDERS = 60    # a session goes on in the folder of the day it began, so a resumed one can be in an old folder
NEWEST = 8          # session files looked at, newest first
TAIL = 512 * 1024   # the reading follows every turn, so it is near the end
CACHE_S = 30
STATS_CACHE_S = 60
PROVIDERS = {"opencode-go": workers.OPENCODE, "openrouter": workers.OPENROUTER}
BRANDS = {"opencode": "OpenCode", "openai": "OpenAI (OpenCode)"}  # openai: a ChatGPT login or key inside OpenCode
BILLED = ("openrouter", "opencode")  # their cost is money spent; another provider may be a subscription's login
_lock = threading.Lock()
_stats_lock = threading.Lock()  # its own: a slow opencode must not hold up /api/state, which reads Codex's plan
_codex_cache = {}
_stats_cache = {}


def _newest_files(home):
    folder, days = os.path.join(home, "sessions"), []
    for year in sorted(_names(folder), reverse=True)[:2]:
        for month in sorted(_names(os.path.join(folder, year)), reverse=True):
            days += [os.path.join(folder, year, month, day)
                     for day in sorted(_names(os.path.join(folder, year, month)), reverse=True)]
            if len(days) >= DAY_FOLDERS:
                break
    found = []
    for day in days[:DAY_FOLDERS]:
        for name in _names(day):
            if name.endswith(".jsonl"):
                path = os.path.join(day, name)
                try:
                    found.append((os.stat(path).st_mtime, path))
                except OSError:
                    continue
    return [path for _, path in sorted(found, reverse=True)[:NEWEST]]


def _names(folder):
    try:
        return os.listdir(folder)
    except OSError:
        return []


def _windows(limits):
    """{limitler's name: the window in limitler's shape} of the plan's readable windows."""
    out = {}
    for part in (limits.get("primary"), limits.get("secondary")):
        minutes = part.get("window_minutes") if isinstance(part, dict) else None
        name = WINDOWS.get(minutes) if isinstance(minutes, (int, float)) else None
        raw = {"used_percentage": part.get("used_percent"), "resets_at": part.get("resets_at")} if name else None
        if raw and limitler._pencere(raw, 0) is not None:
            out[name] = raw
    return out


def _last_reading(path):
    """(epoch seconds, rate_limits) of the file's last reading of the Codex plan, None without one."""
    try:
        with open(path, "rb") as f:
            size = f.seek(0, os.SEEK_END)
            f.seek(max(0, size - TAIL))
            lines = f.read(TAIL).split(b"\n")
    except OSError:
        return None
    for line in reversed(lines):
        if b'"rate_limits"' not in line:
            continue
        try:
            record = json.loads(line)
            limits = record["payload"]["rate_limits"]
            when = datetime.fromisoformat(record["timestamp"].replace("Z", "+00:00")).timestamp()
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        # a model with a limit of its own has another limit_id: it is not the plan
        if isinstance(limits, dict) and limits.get("limit_id") in (None, "codex") and _windows(limits):
            return when, limits
    return None


def codex(now=None, home=None):
    """{bes_saat, haftalik, olculdu, eski} like limitler.oku, None when Codex has told nothing yet."""
    now = time.time() if now is None else float(now)
    home = home or os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex")
    readings = [r for r in map(_last_reading, _newest_files(home)) if r and r[0] <= now + limitler.GELECEK_TOLERANS_S]
    if not readings:
        return None
    when, limits = max(readings, key=lambda r: r[0])
    windows = _windows(limits)
    return {**{name: limitler._pencere(windows.get(name), now) for name in WINDOWS.values()}, "olculdu": int(when), "eski": now - when > limitler.ESKI_DK * 60}


def plans(cfg, now=None, home=None):
    """[(name, reading)] of the plans besides Claude's that tell their limits; none while `plan_limits` is off or the
    owner has no such membership."""
    if not limitler.ayar(cfg)["acik"] or not workers.member(cfg, workers.CODEX):
        return []
    now = time.time() if now is None else float(now)
    with _lock:
        hit = _codex_cache.get(home)
        if not hit or not 0 <= now - hit[0] < CACHE_S:
            hit = _codex_cache[home] = (now, codex(now, home))
    return [(CODEX_NAME, hit[1])] if hit[1] else []


def page(cfg, now=None, lang="tr", home=None):
    """/api/state.limitler_diger: every such plan's reading with its name and the tooltip's text."""
    now = time.time() if now is None else float(now)
    return [{"ad": name, **reading, "metin": limitler.metin(reading, now, limitler._tz(cfg), lang)}
            for name, reading in plans(cfg, now, home)]


def _stats(program, run):
    try:
        done = run([program, "stats", "--days", "7", "--models", "--limit", "100", "--json", "--standalone"], capture_output=True,
                   text=True, errors="replace", timeout=15, stdin=subprocess.DEVNULL, cwd=os.path.expanduser("~"))
        rows = json.loads(done.stdout).get("models")
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        return {}
    out = {}
    for row in rows if isinstance(rows, list) else []:
        try:
            provider, tokens = row["model"]["providerID"], row["tokens"]
            total = sum(int(tokens.get(k) or 0) for k in ("input", "output", "reasoning"))
            total += sum(int((tokens.get("cache") or {}).get(k) or 0) for k in ("read", "write"))
            usd = float(row.get("cost") or 0)
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        if isinstance(provider, str) and total > 0:
            before = out.get(provider, (0, 0.0))
            out[provider] = (before[0] + total, before[1] + usd)
    return out


def programs(cfg, now=None, lang="tr", run=subprocess.run):
    """[{ad, metin}] of the providers used through OpenCode in the last 7 days, the most used first."""
    import dis_kodlayici as dis
    program = dis.binary(cfg)
    if not program or not limitler.ayar(cfg)["acik"]:
        return []
    now = time.time() if now is None else float(now)
    with _stats_lock:
        hit = _stats_cache.get(program)
        if not hit or not 0 <= now - hit[0] < STATS_CACHE_S:
            hit = _stats_cache[program] = (now, _stats(program, run))
    text = budget.token_text_en if lang == "en" else budget.token_text
    out = []
    for provider, (tokens, usd) in sorted(hit[1].items(), key=lambda x: -x[1][0]):
        name = BRANDS.get(provider) or workers.name_of(PROVIDERS.get(provider, provider))
        line = text(tokens)
        if usd > 0 and provider not in BILLED and provider != "opencode-go":
            line = budget.spend_text(usd, tokens, lang)  # the list price ("API karşılığı"), not called spent
        elif usd > 0 and provider in BILLED:
            line = dil.t("{token} · gerçek para ~${usd}", lang, token=line, usd=f"{max(usd, 0.01):.2f}")
        out.append({"ad": name, "metin": line})
    return out
