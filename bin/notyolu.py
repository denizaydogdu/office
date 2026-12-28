"""A bare note name ([[2026-11-13]]) -> its path in the vault, for the page's obsidian:// links, and its text, for an
office whose notes folder is not an Obsidian vault (the page then shows the note itself).

GET /api/not-yolu?ad=<name>[&tercih=<folder>] (bin/server.py) answers {yol, kasa, obsidian}: yol is the note's path relative to
the vault root without ".md" (it starts with the office folder's own name, e.g. "Office/…"; the vault root is the
nearest folder above the office folder that holds .obsidian, else its parent), kasa the vault's name (the vault root's
folder name) — the page builds
obsidian://open?vault=<kasa>&file=<yol> from them. Only plain files under OFIS/ count: no symlinked file or folder is
followed, no hidden folder (.obsidian, .trash), and nothing whose path reaches a forbidden project, the credential notes or the private
vault folders (adimlar.forbidden, the guard's patterns). A name that is a path, or carries a link's own syntax, is
refused. A bare name can exist in several folders: the one under the hinted OFIS sub-folder (`tercih`, from the
notice kind: Ozetler for the morning summary) wins, otherwise the newest file. The hint matches every spelling of the
folder (names.dirs: Ozetler / Summaries). A fixed note name that is not found is tried in its other spellings
(names.note_aliases: an old [[Ozet]] or [[Kayitlar-2026-12]] link still opens after the rename, and back). obsidian: the
vault root holds .obsidian, i.e. the owner opened it in Obsidian once.

GET /api/not?ad=&tercih= answers {ad, yol, metin, kesik}: the same note, found by the same rules, with its text without
the frontmatter (at most MAX_BYTES; kesik: it was longer). Read-only; nothing else is returned.
"""
import os
import stat
import unicodedata

import adimlar
import jobs
import names

MAX_NAME = 200
MAX_BYTES = 512 * 1024
MAX_FILES = 20000  # a walk that would look at more files than this stops (the vault's OFIS folder is far smaller)


def _valid_name(name):
    return (isinstance(name, str) and 0 < len(name) <= MAX_NAME and name.strip() == name and not name.startswith(".")
            and not any(c in name for c in "/\\[]|#^") and all(c >= " " and c != "\x7f" for c in name))


def bul(vault_ofis, ad, tercih=None):
    """{yol, kasa, obsidian} of the note named `ad` under vault_ofis, or None."""
    found = _ara(vault_ofis, ad, tercih)
    if found is None:
        return None
    top, rel = found
    kasa = _vault_root(top)
    yol = "/".join([*os.path.relpath(top, kasa).split(os.sep), *rel[:-3].split(os.sep)])
    return {"yol": yol, "kasa": os.path.basename(kasa), "obsidian": os.path.isdir(os.path.join(kasa, ".obsidian"))}


def oku(vault_ofis, ad, tercih=None):
    """{ad, yol, metin, kesik} of the note named `ad` (yol: under the office folder), or None."""
    found = _ara(vault_ofis, ad, tercih)
    if found is None:
        return None
    top, rel = found
    try:
        with os.fdopen(_ac(top, rel), "rb") as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                return None
            raw = f.read(MAX_BYTES + 1)
    except OSError:
        return None
    text = raw[:MAX_BYTES].decode("utf-8", "replace").replace("\r\n", "\n")
    return {"ad": os.path.basename(rel)[:-3], "yol": rel.replace(os.sep, "/"), "metin": jobs.parse(text)[2],
            "kesik": len(raw) > MAX_BYTES}


def _ac(top, rel):
    """A descriptor of top/rel, opened folder by folder: no part below top may be (or meanwhile become) a symlink."""
    *folders, name = rel.split(os.sep)
    at = os.open(top, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for folder in folders:
            inner = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=at)
            os.close(at)
            at = inner
        return os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=at)  # a FIFO never blocks the open
    finally:
        os.close(at)


def _ara(vault_ofis, ad, tercih):
    """(the office folder's real path, the note's path in it) or None."""
    if isinstance(ad, str) and ad.endswith(".md"):
        ad = ad[:-3]
    if not _valid_name(ad) or adimlar.forbidden(ad):
        return None
    if tercih is not None and tercih != "" and not _valid_name(tercih):
        return None
    try:
        top = os.path.realpath(vault_ofis)
        if not os.path.isdir(top) or os.path.islink(vault_ofis):
            return None
    except OSError:
        return None
    for name in (ad,) + names.note_aliases(ad):
        if name != ad and (not _valid_name(name) or adimlar.forbidden(name)):
            continue
        found = _bul(top, name, tercih)
        if found is not None:
            return top, found
    return None


def _bul(top, ad, tercih):
    target = unicodedata.normalize("NFC", ad + ".md")  # macOS may keep a file name decomposed (NFD)
    found = []
    seen = 0
    for folder, dirs, files in os.walk(top, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not os.path.islink(os.path.join(folder, d))
                         and not adimlar.forbidden(d))
        seen += len(files)
        if seen > MAX_FILES:
            break
        match = next((f for f in files if unicodedata.normalize("NFC", f) == target), None)
        if match is None:
            continue
        path = os.path.join(folder, match)
        rel = os.path.relpath(path, top)
        if os.path.islink(path) or not os.path.isfile(path) or adimlar.forbidden(rel) or rel.startswith(".."):
            continue
        try:
            found.append((os.stat(path).st_mtime, rel))
        except OSError:
            continue
    if not found:
        return None
    hints = set(names.dirs(tercih)) if tercih else set()
    hinted = [f for f in found if f[1].split(os.sep)[0] in hints]
    return max(hinted or found)[1]


def _vault_root(top, depth=8):
    """The vault root of the office folder `top`: the nearest folder above it that holds .obsidian, else its parent."""
    d = os.path.dirname(top)
    for _ in range(depth):
        if os.path.isdir(os.path.join(d, ".obsidian")):
            return d
        up = os.path.dirname(d)
        if up == d:
            break
        d = up
    return os.path.dirname(top)
