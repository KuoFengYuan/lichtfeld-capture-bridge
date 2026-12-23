# SPDX-License-Identifier: GPL-3.0-or-later
"""Prepare a dataset off the UI thread, leaving import and project saves to Studio."""

import os
from pathlib import Path
import re
import signal
import shutil
import struct
import subprocess
import sys
import tempfile
import time

from . import bridge
from .providers import run_provider
from .models import ENGINES, export_dataset


def host_command():
    requested = os.getenv("CAPTURE_BRIDGE_STUDIO")
    if requested:
        binary = shutil.which(requested)
        if not binary:
            raise ValueError("Check CAPTURE_BRIDGE_STUDIO.")
        return binary
    candidates = [Path("/proc/self/exe").resolve(), Path(sys.executable)]
    for path in candidates:
        if path.is_file() and "lichtfeld" in path.stem.lower():
            return str(path)
    raise ValueError("Set CAPTURE_BRIDGE_STUDIO to the absolute LichtFeld Studio executable path.")


def validate_dataset(path):
    root = Path(path).resolve(strict=True)
    if not (root / "images").is_dir() or not any(p.is_file() and p.stat().st_size
            for p in (root / "images").rglob("*") if p.suffix.lower() in bridge.PHOTOS):
        raise ValueError("No training images found in images/.")
    for model in (root / "sparse" / "0", root / "sparse"):
        for ext in ("bin", "txt"):
            files = [model / f"{name}.{ext}" for name in ("cameras", "images", "points3D")]
            if not all(p.is_file() for p in files):
                continue
            for file in files:
                with file.open("rb") as stream:
                    if ext == "bin":
                        header = stream.read(8)
                        ok = len(header) == 8 and struct.unpack("<Q", header)[0] and stream.read(1)
                    else:
                        ok = any(line.strip() and not line.lstrip().startswith(b"#") for line in stream)
                    if not ok:
                        raise ValueError(f"Empty or truncated {file.name}. Check tracking and overlap.")
            return root
    raise ValueError("Expected COLMAP cameras, images and points3D in sparse/0 or sparse/.")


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


def run_command(cmd, log, cancel, *, status=None):
    if cancel.is_set():
        raise InterruptedError("Cancelled")
    with log.open("wb") as output, log.open("rb") as reader, subprocess.Popen(
            cmd, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT,
            start_new_session=os.name == "posix",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as proc:
        while proc.poll() is None:
            if status:
                read_progress(reader, status)
            if cancel.wait(0.15):
                # A refinement command can own a COLMAP subprocess.
                if os.name == "posix":
                    try:
                        os.killpg(proc.pid, signal.SIGTERM)
                    except ProcessLookupError:
                        pass
                else:
                    proc.terminate()
                try:
                    proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    if os.name == "posix":
                        os.killpg(proc.pid, signal.SIGKILL)
                    else:
                        proc.kill()
                raise InterruptedError("Cancelled")
        if status:
            read_progress(reader, status)
        if proc.returncode:
            raise RuntimeError(f"{Path(cmd[0]).name} failed. See {log}")


def as_movie(folder, job, rate, cancel):
    # The host accepts the explicit equirectangular override only on a single file.
    frames = [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in bridge.PHOTOS]
    frames.sort(key=lambda p: [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", p.name)])
    ext = frames[0].suffix.lower()
    if any(p.suffix.lower() != ext for p in frames):
        raise ValueError("Use one image format per panorama sequence.")
    movie = job / "panorama.mp4"
    with tempfile.TemporaryDirectory(dir=job) as tmp:
        for number, photo in enumerate(frames):
            if cancel.is_set():
                raise InterruptedError("Cancelled")
            name = Path(tmp) / f"{number:06d}{ext}"
            try:
                name.symlink_to(photo)
            except OSError:
                shutil.copyfile(photo, name)
        run_command([bridge.tool("ffmpeg"), "-nostdin", "-v", "error", "-xerror",
                     "-framerate", str(rate), "-i", str(Path(tmp) / ("%06d" + ext)),
                     "-vf", "scale=2048:1024", "-pix_fmt", "yuv420p", "-c:v", "libx264",
                     "-preset", "veryfast", "-crf", "15", str(movie)], job / "sequence.log", cancel)
    return movie


def adjacent_workspace(source):
    path = Path(source).expanduser().absolute()
    if not path.name or path.name == "..":
        raise ValueError("Choose a source.")
    return path.with_name(path.name + ".lichtfeld")


def reconstruct(mode, source, parent, engine, fps, limit, cancel, status, *, provider=None,
                checkpoint="", acknowledged=False, avoid_seams=False, start=0, enhancement="none"):
    if cancel.is_set():
        raise InterruptedError("Cancelled")
    if not source.strip():
        raise ValueError("Choose a source.")
    path = Path(source).expanduser().resolve(strict=True)
    workspace = Path(parent).expanduser() if parent.strip() else adjacent_workspace(source)
    if not parent.strip() and workspace.is_symlink():
        raise ValueError("Choose a custom workspace instead of a symbolic link.")
    workspace = workspace.resolve()
    if workspace.exists() and not workspace.is_dir():
        raise ValueError("Choose a directory for the workspace.")
    if path.is_dir() and workspace.is_relative_to(path):
        raise ValueError("Keep the workspace outside the source folder.")
    status("Checking source")
    if mode == "dataset":
        return validate_dataset(path), workspace
    if provider is None and engine != "studio" and engine not in ENGINES:
        raise ValueError("Unknown reconstruction engine.")
    plan = bridge.inspect(mode, path, cancel)
    native = engine == "studio"
    insta = plan["route"] == "insta360"
    if insta and (not native or mode != "spherical"):
        raise ValueError("Use 360 video and Studio SLAM for calibrated INSV. " + bridge.EXPORT)
    if native:
        command = host_command()
    workspace.mkdir(parents=True, exist_ok=True)
    job = Path(tempfile.mkdtemp(prefix=time.strftime("%Y%m%d-%H%M%S-"), dir=workspace))
    spherical = mode in ("spherical", "panorama")
    if not native and provider is None:
        result = export_dataset(engine, path, job, mode, fps, limit, cancel, status, run_command,
                                checkpoint=checkpoint, acknowledged=acknowledged, avoid_seams=avoid_seams,
                                start=start, enhancement=enhancement)
        if cancel.is_set():
            raise InterruptedError("Cancelled")
        return validate_dataset(result), job
    if plan["route"] == "gopro_eac":
        status("Checking both MAX2 tracks and projecting panoramas")
        sampled = bridge.sample(mode, path, job / "sample", fps, limit, cancel)
        path = job / "sample" / "frames"
        mode, fps = "panorama", sampled["sample_fps"]
    if provider is not None:
        status("Running model provider")
        result = run_provider(provider, path, job, mode, fps, limit, cancel, status)
        return validate_dataset(result), job
    if mode == "panorama":
        status("Encoding a 2:1 panorama sequence")
        path = as_movie(path, job, fps, cancel)
    if cancel.is_set():
        raise InterruptedError("Cancelled")
    status("Tracking cameras and building a sparse map")
    result = job / "dataset"
    cmd = [command, "--slam", "-d", str(path), "-o", str(result), "--slam-no-dense",
           "--slam-fps", "30"]
    if spherical and not insta:
        cmd.append("--slam-equirectangular")
    try:
        run_command(cmd, job / "studio.log", cancel)
    except RuntimeError as error:
        if insta:
            raise RuntimeError(f"{error} Check lens calibration and companion files. {bridge.EXPORT}") from error
        raise
    if cancel.is_set():
        raise InterruptedError("Cancelled")
    return validate_dataset(result), job
