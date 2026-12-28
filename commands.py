# SPDX-License-Identifier: GPL-3.0-or-later
"""Supervise cancellable workers and an optional raw-video producer."""

import os
from pathlib import Path
import signal
import subprocess


def read_progress(stream, status):
    # Consume only complete events from our worker. Leave diagnostics in the file.
    while True:
        offset = stream.tell()
        line = stream.readline()
        if not line.endswith(b"\n"):
            stream.seek(offset)
            return
        if line.startswith(b"[bridge] "):
            status(line.decode("utf-8", errors="replace").strip().split(" ", 2)[-1])


def _end_windows_tree(proc):
    # terminate() ends only the direct process. With COLMAP.bat that is cmd.exe, not COLMAP.
    try:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], stdin=subprocess.DEVNULL,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        pass
    # Still end the direct process if taskkill is unavailable or fails.
    proc.terminate()


def _stop(proc):
    if proc.poll() is not None:
        return
    try:
        if os.name == "posix":
            # A refinement command can own a COLMAP subprocess.
            os.killpg(proc.pid, signal.SIGTERM)
        else:
            _end_windows_tree(proc)
        proc.wait(timeout=4)
    except subprocess.TimeoutExpired:
        if os.name == "posix":
            os.killpg(proc.pid, signal.SIGKILL)
        else:
            proc.kill()
    except ProcessLookupError:
        pass
    proc.wait()


def run_command(cmd, log, cancel, *, status=None, monitor=None, producer=None):
    """Pipe raw frames directly between processes. Always reap both, even on launch failure."""
    if cancel.is_set():
        raise InterruptedError("Cancelled")
    opts = dict(start_new_session=os.name == "posix",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    with log.open("wb") as output, log.open("rb") as reader:
        upstream = None
        workers = []
        try:
            if producer:
                upstream = subprocess.Popen(producer, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                            stderr=output, **opts)
                workers.append(upstream)
            try:
                workers.append(subprocess.Popen(cmd, stdin=upstream.stdout if upstream else subprocess.DEVNULL,
                                                stdout=output, stderr=subprocess.STDOUT, **opts))
            finally:
                if upstream:
                    # Allow the OS to signal a broken pipe if the encoder stops reading.
                    upstream.stdout.close()
            while True:
                codes = [proc.poll() for proc in workers]
                if status:
                    read_progress(reader, status)
                if monitor:
                    monitor(reader.read(), final=None not in codes)
                if cancel.is_set():
                    raise InterruptedError("Cancelled")
                for proc, code in zip(workers, codes):
                    if code:
                        raise RuntimeError(f"{Path(proc.args[0]).name} failed. See {log}")
                if None not in codes:
                    return
                cancel.wait(0.15)
        finally:
            for proc in reversed(workers):
                _stop(proc)
