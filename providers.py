# SPDX-License-Identifier: GPL-3.0-or-later
"""Adapter discovery on the Studio thread and model-independent COLMAP export."""

import math
from pathlib import Path
import shutil
import tempfile

if __package__:
    from .bridge import PHOTOS
else:  # Standalone model process, with the plugin root on its import path.
    from bridge import PHOTOS

PREFIX = "capture_bridge.v1."


def engines(host):
    choices = {
        "loopmap": "LoopMap",
        "omega": "VGGT-Omega",
        "studio": "Studio SLAM",
    }
    for cap in host.plugins.list_capabilities():
        name = cap["name"]
        if name.startswith(PREFIX) and name != PREFIX:
            choices[name] = name[len(PREFIX):]
    return choices


def resolve_worker(host, engine):
    # Invocation builds a PluginContext, which must stay on the Studio thread.
    response = host.plugins.invoke(engine, {})
    if not response.get("success"):
        raise RuntimeError(response.get("error", "Model provider unavailable."))
    if not callable(response.get("worker")):
        raise ValueError("Model provider must return a worker.")
    return response["worker"]


def _vector(values, size):
    numbers = tuple(float(x) for x in values)
    if len(numbers) != size or not all(map(math.isfinite, numbers)):
        raise ValueError(f"Expected {size} finite numbers.")
    return numbers


def write_predictions(prediction, job, cancel, *, auxiliary=None):
    """Write undistorted PINHOLE views and untracked world-space RGB seeds."""
    output = job / "dataset"
    with tempfile.TemporaryDirectory(dir=job) as tmp:
        stage = Path(tmp)
        images = stage / "images"
        model = stage / "sparse/0"
        images.mkdir()
        model.mkdir(parents=True)
        count = 0
        with (model / "cameras.txt").open("w") as cameras, (model / "images.txt").open("w") as poses:
            for count, view in enumerate(prediction["views"], 1):
                if cancel.is_set():
                    raise InterruptedError("Cancelled")
                src = Path(view["image"]).resolve(strict=True)
                if not src.is_file() or src.suffix.lower() not in PHOTOS or not src.stat().st_size:
                    raise ValueError("Missing or unsupported training image.")
                w, h = _vector(view["size"], 2)
                intrinsics = _vector(view["pinhole"], 4)
                if min(w, h, *intrinsics[:2]) <= 0 or not w.is_integer() or not h.is_integer():
                    raise ValueError("Invalid image dimensions or focal length.")
                q = _vector(view["qvec"], 4)
                if not math.isclose(math.hypot(*q), 1, abs_tol=1e-5):
                    raise ValueError("Expected a unit world-to-camera quaternion (wxyz).")
                t = _vector(view["tvec"], 3)
                name = f"view_{count:06d}{src.suffix.lower()}"
                shutil.copyfile(src, images / name)
                print(count, "PINHOLE", int(w), int(h), *intrinsics, file=cameras)
                print(count, *q, *t, count, name, file=poses)
                print(file=poses)  # Empty POINTS2D record.
        if count < 2:
            raise ValueError("Supply at least two calibrated views.")
        seeds = 0
        with (model / "points3D.txt").open("w") as points:
            for seeds, point in enumerate(prediction["points"], 1):
                if cancel.is_set():
                    raise InterruptedError("Cancelled")
                x, y, z, *rgb = _vector(point, 6)
                if any(not c.is_integer() or not 0 <= c <= 255 for c in rgb):
                    raise ValueError("Point colors must be RGB integers in [0, 255].")
                print(seeds, x, y, z, *map(int, rgb), 0, file=points)
        if not seeds:
            raise ValueError("No 3D seed points.")
        if cancel.is_set():
            raise InterruptedError("Cancelled")
        if auxiliary is not None:
            auxiliary(stage)
        stage.rename(output)
    return output


def run_provider(worker, source, job, mode, fps, limit, cancel, status):
    request = dict(source=str(source), mode=mode, workspace=str(job), fps=fps, limit=limit)
    result = worker(request, cancel, status)
    if cancel.is_set():
        raise InterruptedError("Cancelled")
    if isinstance(result, dict):
        status("Exporting COLMAP dataset")
        return write_predictions(result, job, cancel)
    dataset = Path(result).resolve(strict=True)
    if not dataset.is_relative_to(job):
        raise ValueError("Providers must export inside this job's workspace.")
    return dataset
