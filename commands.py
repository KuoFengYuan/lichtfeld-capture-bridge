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


# Studio exits without unloading plugins or running atexit handlers, and it can crash. In every case
# the OS closes its handles, so the guards below wait for that instead of relying on Studio.
GUARD = 'read -r _; kill -s TERM -- "-$1"; sleep 4; kill -s KILL -- "-$1"'


def _guard_group(proc):
    guard = subprocess.Popen(["/bin/sh", "-c", GUARD, "capture-bridge-guard", str(proc.pid)],
                             stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)

    def dismiss():
        with guard:
            guard.kill()  # Before the pipe closes, or the guard would signal the group.

    return dismiss


def _guard_job(proc):
    # Windows ends every process in this job once its last handle closes.
    import ctypes
    from ctypes import wintypes

    class Limits(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [("times", ctypes.c_int64 * 2), ("flags", ctypes.c_uint32), ("working_set", ctypes.c_size_t * 2),
                    ("processes", ctypes.c_uint32), ("affinity", ctypes.c_size_t), ("classes", ctypes.c_uint32 * 2),
                    ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]

    kernel = ctypes.WinDLL("kernel32")
    kernel.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    job = kernel.CreateJobObjectW(None, None)
    limits = Limits(flags=0x2000)  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    # A refused job only loses this safeguard. Cancellation still works.
    if job and kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
        kernel.AssignProcessToJobObject(job, int(proc._handle))

    def dismiss():
        if job:
            kernel.CloseHandle(job)

    return dismiss


def run_command(cmd, log, cancel, *, status=None, monitor=None, producer=None, cwd=None):
    """Pipe raw frames directly between processes. Always reap both, even on launch failure."""
    if cancel.is_set():
        raise InterruptedError("Cancelled")
    guard = _guard_group if os.name == "posix" else _guard_job
    opts = dict(start_new_session=os.name == "posix", cwd=cwd,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    with log.open("wb") as output, log.open("rb") as reader:
        upstream = None
        workers = []
        guards = []
        try:
            if producer:
                upstream = subprocess.Popen(producer, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                            stderr=output, **opts)
                workers.append(upstream)
                guards.append(guard(upstream))
            try:
                workers.append(subprocess.Popen(cmd, stdin=upstream.stdout if upstream else subprocess.DEVNULL,
                                                stdout=output, stderr=subprocess.STDOUT, **opts))
                guards.append(guard(workers[-1]))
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
            for dismiss in guards:
                dismiss()
