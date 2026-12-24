"""Puts a file's bytes on the disk before it replaces another one.

os.replace alone keeps a reader from seeing half a file, but after a power cut the new name can point at an empty file:
the rename may reach the disk before the text does. Call sync(f) between the last write and os.replace. macOS gets a
write barrier (the order is all a replace needs; under a millisecond), other systems an fsync.
"""
import os
import sys

BARRIER = 85  # F_BARRIERFSYNC of macOS <sys/fcntl.h>; the fcntl module has no name for it


def sync(f):
    f.flush()
    if sys.platform == "darwin":
        import fcntl
        try:
            fcntl.fcntl(f.fileno(), BARRIER)
            return
        except OSError:
            pass  # a file system without barriers (a network share)
    os.fsync(f.fileno())


def refused(path):
    """True when the system refuses to read a plain file for now (no permission, too many open files, a disk error):
    nothing can be said about what it holds."""
    if os.path.islink(path) or not os.path.isfile(path):
        return False
    try:
        with open(path, "rb") as f:
            f.read()
    except OSError:
        return True
    return False


def sync_folder(path):
    """Waits until the folder's names (a file just renamed into it) are on the disk: a few milliseconds. For a mark that
    must be there before the next step happens, not only in the right order."""
    fd = os.open(path, os.O_RDONLY)
    try:
        if sys.platform == "darwin":
            import fcntl
            try:
                fcntl.fcntl(fd, fcntl.F_FULLFSYNC)
                return
            except OSError:
                pass
        os.fsync(fd)
    finally:
        os.close(fd)
