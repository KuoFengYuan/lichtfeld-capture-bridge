# SPDX-License-Identifier: GPL-3.0-or-later
"""Plan Capture Bridge jobs without importing Torch into LichtFeld Studio."""

import json
import os
from pathlib import Path
import re
import shutil

from . import bridge
from .worker.checkpoints import MODELS, verify

ENGINES = {"loopmap": "loopmap", "omega": "vggt-omega"}
VIEWS = {"perspective": 1, "cube": 6, "lens": 8}


def frame_limit(layout, requested, engine):
    # Keep the larger sequence budget specific to the tested LoopMap schedule.
    budget = 24
    if engine == "loopmap":
        budget = 48 if layout == "perspective" else 96
    return min(requested, budget // VIEWS[layout])


def image_edge(view_count):
    return 384 if view_count > 24 else 512


def runtime(engine, checkpoint, acknowledged, cancel):
    if not acknowledged:
        raise PermissionError("Confirm the research terms for the selected model.")
    key = ENGINES[engine]
    _, _, filename, size, digest = MODELS[key]
    root = Path(os.environ.get("CAPTURE_BRIDGE_WEIGHTS", Path(__file__).parent / "weights")).expanduser()
    path = Path(checkpoint).expanduser() if checkpoint.strip() else root / key / filename
    if not path.is_file():
        raise ValueError(f"Select the authorized local checkpoint {filename}.")
    if not verify(path, size, digest, cancel):
        raise ValueError("Checkpoint size or SHA-256 mismatch. Check the selected model and revision.")
    home = Path.home() / ".local/share/lichtfeld-capture-bridge/venv"
    default = home / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    python = Path(os.environ.get("CAPTURE_BRIDGE_PYTHON", default)).expanduser()
    if not python.is_absolute() or not shutil.which(str(python)):
        raise ValueError("Set CAPTURE_BRIDGE_PYTHON to the Python executable in the model environment.")
    # Preserve the venv symlink. Resolving it would select the base Python instead.
    return str(python), str(path.resolve())


def prepare_inputs(mode, source, job, fps, cap, cancel, start):
    if cap < 2:
        raise ValueError("Allow at least two source frames for reconstruction.")
    if mode in ("photos", "panorama"):
        files = [p for p in source.iterdir() if p.is_file() and p.suffix.lower() in bridge.PHOTOS]
        files.sort(key=lambda p: [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", p.name)])
        return [str(p) for p in files[:cap]]
    out = job / "sample"
    bridge.sample(mode, source, out, fps, cap, cancel, record_indices=True, start=start)
    return [str(p) for p in sorted((out / "frames").glob("*.jpg"))]


def export_dataset(engine, source, job, mode, fps, limit, cancel, status, run_command, *,
                   checkpoint, acknowledged, avoid_seams, start):
    status("Verifying local model weights")
    python, path = runtime(engine, checkpoint, acknowledged, cancel)
    layout = "cube" if mode in ("panorama", "spherical") else "perspective"
    if avoid_seams:
        if mode != "spherical" or source.suffix.lower() != ".360":
            raise ValueError("Seam avoidance requires an original MAX2 recording.")
        layout = "lens"
    status("Preparing capture groups")
    cap = frame_limit(layout, limit, engine)
    images = prepare_inputs(mode, source, job, fps, cap, cancel, start)
    views = len(images) * VIEWS[layout]
    edge = image_edge(views)
    request = job / "request.json"
    request.write_text(json.dumps(dict(engine=engine, checkpoint=path, images=images,
                                       layout=layout, edge=edge)), encoding="utf-8")
    status(f"Starting local worker · {len(images)} × {VIEWS[layout]} = {views} ({edge}px)")
    script = Path(__file__).resolve().parent / "worker/predict.py"
    run_command([python, "-I", str(script), str(request)], job / "model.log", cancel, status=status)
    status("Validating COLMAP dataset")
    return job / "dataset"
