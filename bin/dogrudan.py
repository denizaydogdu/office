"""Notices that go straight to the page's chat and never to the CEO (the owner, 2026-12-30).

A notice in the CEO's queue costs a turn of the office's most expensive model. Since 2026-12-14 those turns were about 89 %
of the CEO's usage, most of them for notices that ask for nothing: the CEO only repeated them in one line. The page draws every
notice as its own card anyway (web/ofis-text.js bildirimKarti), so these skip the CEO.

ANAHTARLAR is the whole rule: a notice whose key matches goes to the page, every other one to the CEO. A new kind of notice
therefore reaches the CEO until someone adds it here. Never add one that names a card, asks the owner, reports something
stuck, or carries an answer the owner asked for (a finished job).

The lines are kept in <state>/page_notices.jsonl (the newest TUTULAN). CeoController.enqueue (bin/ceo.py) writes them under
the queue's lock and notes the key in the CEO's sent log, so a key is shown once; Hub._chat (bin/server.py) puts them into the
chat by time. When the owner asks about one, the CEO reads that file (CLAUDE.md)."""
import json
import os
import re
from datetime import datetime, timezone

DOSYA = "page_notices.jsonl"
SAYFA = "sayfa-"  # + key in the CEO's sent log: this notice went to the page (bin/state.py, the progress line)
TUTULAN = 200
GUN = r"\d{4}-\d\d-\d\d"
ANAHTARLAR = re.compile("|".join((
    r"limit-\w+-\d+-\d+",              # the owner's plan limit is 80 % / 95 % full (bin/limitler.py)
    r"credit-limit-.+-80-\d+",         # 80 % of an API credit limit; at 100 % a card waits: the CEO's (bin/credit_limits.py)
    rf"sabah-ozeti-{GUN}",             # the morning summary (bin/ozet.py)
    rf"gunsonu-{GUN}",                 # the end-of-day review; its suggestions (gunsonu-oneri-) are the CEO's (bin/gunsonu.py)
    rf"hafiza-saglik-{GUN}",           # the memory health check (bin/hafiza_saglik.py)
    r"kota-yedegi-.+",                 # new jobs start on the backup model (bin/dispatcher.py)
    r"kota-devam-(?!sor-).+",          # a job goes on after its quota; the third time it asks: the CEO's (bin/postoffice.py)
    r"api-abonelik-.+",                # a credit job goes on with the subscription (bin/postoffice.py)
    r"dis-(?:claude|sira)-.+",         # an external coder's job goes on with Claude, or waits for it (bin/postoffice.py)
    r"yukseltme-.+",                   # a job moved up a tier (bin/kontrol.py)
    r"mudur-.+",                       # a manager answered a question (bin/mudur.py)
    r"duyuru-.+",                      # an announcement was delivered (bin/duyuru.py)
    r"ayarlar-.+",                     # the owner's own change on the Settings tab (bin/server.py)
    r"sistem-domain:.+",               # a domain does not open, its certificate ends, its DNS changed (bin/sistem.py)
)))


def dogrudan_mi(key):
    return isinstance(key, str) and ANAHTARLAR.fullmatch(key) is not None


def _yol(durum_dir):
    return os.path.join(durum_dir, DOSYA)


def _kayitlar(durum_dir):
    try:
        with open(_yol(durum_dir), encoding="utf-8") as f:
            raw = f.read().split("\n")  # never splitlines(): a notice may hold U+2028, which JSON writes as it is
    except FileNotFoundError:
        return []
    out = []
    for line in raw:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict) and all(isinstance(r.get(k), str) for k in ("key", "time", "text")):
            out.append(r)
    return out


def yaz(durum_dir, key, text, now=None):
    """Keeps one notice (its text without the head). True when written, False when this key is there already. Raises
    OSError / UnicodeDecodeError: the caller then queues it for the CEO, so no notice is lost."""
    rows = _kayitlar(durum_dir)
    if any(r["key"] == key for r in rows):
        return False
    stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec="milliseconds")
    rows.append({"key": key, "time": stamp.replace("+00:00", "Z"), "text": text})
    os.makedirs(durum_dir, exist_ok=True)
    path = _yol(durum_dir)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        f.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows[-TUTULAN:]))
    os.replace(path + ".tmp", path)
    return True


def satirlar(durum_dir):
    """The kept notices as chat lines, oldest first; dogrudan: the CEO never saw it (the page tells it with a toast)."""
    try:
        rows = _kayitlar(durum_dir)
    except (OSError, UnicodeDecodeError):
        return []
    return [{"role": "system", "kind": "notice", "text": r["text"], "time": r["time"], "dogrudan": True} for r in rows]
