# SPDX-License-Identifier: GPL-3.0-or-later
"""Prepare a dataset off the UI thread, leaving import and project saves to Studio."""

import os
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import time

from . import bridge
from .commands import read_progress, run_command
from .capture_media import prepare_capture
from .slam import SlamOptions, run_slam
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


def adjacent_workspace(source):
    path = Path(source).expanduser().absolute()
    if not path.name or path.name == "..":
        raise ValueError("Choose a source.")
    return path.with_name(path.name + ".lichtfeld")


def reconstruct(mode, source, parent, engine, fps, limit, cancel, status, *, provider=None,
                checkpoint="", acknowledged=False, avoid_seams=False, start=0, enhancement="none",
                slam=None, preview=False):
    if cancel.is_set():
        raise InterruptedError("Cancelled")
    if not source.strip():
        raise ValueError("Choose a source.")
    try:
        path = Path(source).expanduser().resolve(strict=True)
    except FileNotFoundError as error:
        raise ValueError("Source not found. Choose an existing file or folder.") from error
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
    native = engine == "studio"
    started = time.monotonic()
    if (preview or mode == "videos") and not native:
        raise ValueError("Choose Studio SLAM for this source.")
    plan = dict(route="videos") if mode == "videos" else bridge.inspect(mode, path, cancel, status=status)
    insta = plan["route"] == "insta360"
    if insta and (not native or mode != "spherical"):
        raise ValueError("Use 360 video and Studio SLAM for calibrated INSV. " + bridge.EXPORT)
    if native and not preview:
        command = host_command()
    workspace.mkdir(parents=True, exist_ok=True)
    job = Path(tempfile.mkdtemp(prefix=time.strftime("%Y%m%d-%H%M%S-"), dir=workspace))
    if native:
        options = slam or SlamOptions(select=mode != "photos")
        capture = prepare_capture(path, plan, job, fps, limit, start, options, cancel, status)
        if cancel.is_set():
            raise InterruptedError("Cancelled")
        if preview:
            return capture, job
        result = run_slam(command, capture, job, options, cancel, status, media_seconds=time.monotonic() - started)
        return validate_dataset(result), job
    if provider is None:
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
    status("Running model provider")
    result = run_provider(provider, path, job, mode, fps, limit, cancel, status)
    return validate_dataset(result), job
