# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional refinement of a fresh Studio or local model panorama export. Always runs outside Studio."""

import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import time

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    os.environ.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", OPENBLAS_NUM_THREADS="1")

import cv2
import numpy as np
from PIL import Image
import pycolmap

from worker.calibration import calibrate
from worker.depth_fusion import fuse
from worker.predict import loopmap_predictor, report
from worker.rig import load_projected_rig, load_rig


def _depth(rig, checkpoint):
    import torch

    if not torch.cuda.is_available():
        return np.empty((0, 6)), dict(added=0, reason="no_cuda")
    report("Loading model on GPU")
    try:
        with torch.inference_mode():
            return fuse(rig, loopmap_predictor(torch, checkpoint), report)
    except torch.cuda.OutOfMemoryError:
        return np.empty((0, 6)), dict(added=0, reason="gpu_memory")


def _use_larger_views(model, rig, views):
    """Match every camera to larger images of the same faces. Poses and points do not change."""
    if {path.name for path in views.iterdir()} != {path.name for path in rig.paths.ravel()}:
        raise ValueError("Incomplete high-resolution faces.")
    with Image.open(views / rig.paths[0, 0].name) as image:
        width, height = image.size
    for camera in model.cameras.values():
        camera.rescale(width, height)


def write_dataset(model, rig, poses, points, source, output, views=None):
    """Write only to a parent-owned temporary directory. Keep the source model intact."""
    initial = model.num_points3D()
    if poses is not None:
        rotations, centers = poses
        images = {image.name: image for image in model.images.values()}
        updates = zip(rig.paths.ravel(), rotations.reshape(-1, 3, 3), centers.reshape(-1, 3), strict=True)
        for path, rotation, center in updates:
            image = images[path.name]
            pose = pycolmap.Rigid3d(pycolmap.Rotation3d(rotation), -rotation @ center)
            image.frame.set_cam_from_world(image.camera_id, pose)
    if not np.isfinite(points).all():
        raise ValueError("Non-finite seed points.")
    if views:
        _use_larger_views(model, rig, views)
    track = pycolmap.Track()
    for row in points:
        model.add_point3D(row[:3], track, row[3:].astype(np.uint8))
    sparse = output / "sparse/0"
    sparse.mkdir(parents=True)
    model.write_binary(sparse)
    saved = pycolmap.Reconstruction(sparse)
    if (not saved.is_valid() or saved.num_reg_images() != rig.paths.size
            or saved.num_points3D() != initial + len(points)):
        raise ValueError("Failed to verify the refined COLMAP model.")
    if views:
        views.rename(output / "images")
    else:
        shutil.copytree(source / "images", output / "images")


def enhance(source, scratch, checkpoint=None, aligned=None, skip_prior=None, views=None):
    cv2.setNumThreads(1)
    model = pycolmap.Reconstruction(source / "sparse/0")
    projected = (source / "captures.json").is_file()
    if projected and (checkpoint or not (aligned or skip_prior)):
        raise ValueError("Projected model views require a pose refinement result.")
    rig = load_projected_rig(model, source) if projected else load_rig(model, source / "images")
    if rig is None:
        return dict(enhanced=False, calibration=dict(accepted=False, reason="unsupported_layout"))
    start = time.monotonic()
    points = np.empty((0, 6))
    if skip_prior:
        poses, stats = None, dict(accepted=False, reason=skip_prior)
    elif aligned:
        from worker.prior import refine_faces

        report("Checking refined poses")
        poses, points, stats = refine_faces(rig, pycolmap.Reconstruction(aligned), add_points=not projected)
    else:
        offsets, stats = calibrate(rig, report)
        poses = rig.poses(offsets) if offsets is not None else None
    stats["seconds"] = round(time.monotonic() - start, 3)
    result = dict(calibration=stats, initial_points=model.num_points3D())
    if checkpoint:
        start = time.monotonic()
        seeds, depth = _depth(rig, checkpoint)
        points = np.concatenate([points, seeds])
        depth["seconds"] = round(time.monotonic() - start, 3)
        result["depth"] = depth
    result["enhanced"] = poses is not None or len(points) > 0
    if result["enhanced"]:
        report("Saving enhanced dataset")
        write_dataset(model, rig, poses, points, source, scratch / "dataset", views)
        result["training_edge"] = next(iter(model.cameras.values())).width
        if projected:
            # Preserve nominal view directions. Predicted depths stay with their original cameras.
            shutil.copyfile(source / "captures.json", scratch / "dataset/captures.json")
    return result


if __name__ == "__main__":
    if sys.argv[1] == "--check":
        if sys.argv[2].endswith("_loopmap"):
            from importlib.util import find_spec

            if not find_spec("loopmap") or not find_spec("torch"):
                raise ImportError("Install LoopMap and PyTorch in the model environment.")
    else:
        parser = argparse.ArgumentParser()
        parser.add_argument("source", type=Path)
        parser.add_argument("scratch", type=Path)
        prior = parser.add_mutually_exclusive_group()
        prior.add_argument("--aligned", type=Path)
        prior.add_argument("--skip-prior", choices=(
            "too_few_groups", "too_few_captures", "insufficient_points", "insufficient_motion", "insufficient_support",
            "refinement_failed"))
        parser.add_argument("--checkpoint")
        parser.add_argument("--views", type=Path, help="Larger images of the same faces, moved into the dataset")
        args = parser.parse_args()
        info = enhance(**vars(args))
        (args.scratch / "fusion.json").write_text(json.dumps(info, indent=2, allow_nan=False) + "\n", encoding="utf-8")
