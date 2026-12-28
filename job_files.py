# SPDX-License-Identifier: GPL-3.0-or-later
"""Remove finished refinement files and whatever an interrupted reconstruction left behind."""

from contextlib import contextmanager, suppress
import os
import re
import shutil
import time

ACTIVE = ".capture-bridge-active"
# Names from tempfile, which removes these folders itself unless the process ends first.
SCRATCH = re.compile(r"(tmp|\.bridge-)[a-z0-9_]{8}")
# COLMAP models written by native_refine.py and by the external prior-pose-refine script.
MODELS = re.compile(r"init|mapper|aligned|tri\d+|ba\d+")


def _lock(stream, *, wait):
    if os.name == "posix":
        import fcntl

        fcntl.flock(stream, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
    else:
        import msvcrt

        msvcrt.locking(stream.fileno(), msvcrt.LK_LOCK if wait else msvcrt.LK_NBLCK, 1)


@contextmanager
def active(job):
    """Hold a lock while a job runs. The OS releases it if Studio exits, and the marker stays."""
    marker = job / ACTIVE
    with marker.open("wb") as stream:
        try:
            _lock(stream, wait=True)
        except OSError:
            # Without locks, an interrupted job looks like a running one. Leave its files alone.
            with suppress(OSError):
                marker.unlink()
        try:
            yield
        finally:
            with suppress(OSError):
                marker.unlink()
    # Windows refuses to delete an open file.
    with suppress(OSError):
        marker.unlink()


def remove_refinement(job):
    """Drop COLMAP's database and models. Logs, timing.json and pairs.json stay."""
    work = job / "refined/work"
    for path in list(work.iterdir()) if work.is_dir() else ():
        if MODELS.fullmatch(path.name) and path.is_dir() and not path.is_symlink():
            shutil.rmtree(path, ignore_errors=True)
        elif path.name.startswith("database.db"):
            with suppress(OSError):
                path.unlink()


def remove_interrupted(workspace):
    """Clean jobs whose marker outlived its lock. Jobs without a marker finished or are unknown."""
    for marker in list(workspace.glob(f"*/{ACTIVE}")):
        job = marker.parent
        if job.is_symlink() or marker.is_symlink():
            continue
        try:
            with marker.open("r+b") as stream:
                _lock(stream, wait=False)
                for path in list(job.iterdir()):
                    if SCRATCH.fullmatch(path.name) and path.is_dir() and not path.is_symlink():
                        shutil.rmtree(path, ignore_errors=True)
                remove_refinement(job)
                with suppress(OSError):
                    marker.unlink()
        except OSError:
            continue  # Another Studio still runs this job.
        with suppress(OSError):
            marker.unlink()
    # A batch takes seconds to write, so an old partial file has no writer.
    for path in list(workspace.glob(".capture-bridge-cache/*.partial")):
        with suppress(OSError):
            if time.time() - path.lstat().st_mtime > 3600:
                path.unlink()
