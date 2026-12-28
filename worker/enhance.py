# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional processing of a fresh bridge export. Run only in the model worker."""

from collections import defaultdict
from functools import lru_cache
from importlib.metadata import version
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from unittest.mock import patch

import cv2
import numpy as np
from PIL import Image

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from worker.checkpoints import verify
from worker.native_refine import write_photos
from worker.predict import report
from worker.progress import track_items

DINO = "facebookresearch_dinov3_adc254450203739c8149213a7a69d8d905b4fcfa"
ROMA_SHA = "3516ccdbbd8eb89d50dfc0bc4562ccdcc2c60b7908e1819d5aae0cbe1bf979bc"


def refine(job, executable, scratch):
    """Prepare a single-lens binary prior and retain the higher-resolution photographs."""
    import pycolmap

    spec = json.loads((job / "request.json").read_text())
    if spec["layout"] != "perspective" or len(spec["images"]) < 3:
        raise ValueError("Pose refinement needs three or more single-lens views.")
    report("Preparing the pose prior")
    prior = job / "prior"
    (prior / "sparse/0").mkdir(parents=True)
    model = pycolmap.Reconstruction(job / "dataset/sparse/0")
    centers = []
    tasks = []
    for i, path in enumerate(spec["images"], 1):
        view = model.images[i]
        centers.append(view.projection_center())
        # Only the coordinator reads or changes COLMAP objects.
        with Image.open(path) as file:
            ratio = min(1536, max(file.size)) / spec["edge"]
        camera = view.camera
        w, h = round(camera.width * ratio), round(camera.height * ratio)
        camera.rescale(w, h)
        tasks.append((path, view.name, (w, h)))
    # Only the inlier threshold uses distance. Scale it to the input instead of assuming metres.
    steps = np.linalg.norm(np.diff(centers, axis=0), axis=1)
    if not np.any(steps > 1e-8):
        raise ValueError("Pose refinement requires camera translation.")
    threshold = .3 * np.median(steps[steps > 1e-8])
    write_photos(tasks, scratch, prior / "images", report)
    model.write(prior / "sparse/0")
    report("Refining poses and triangulating points")
    os.execv(executable, [executable, str(prior), str(job / "refined"), "--camera-model", "OPENCV",
                          "--align-max-error", str(float(threshold)), "--init-points", "sfm",
                          "--no-depth", "--python", sys.executable])


def local_matcher(weights):
    import torch
    from romav2 import RoMaV2

    directory = Path(torch.hub.get_dir()) / DINO
    if version("romav2") != "2.0.0" or not (directory / "hubconf.py").is_file():
        raise RuntimeError("Set up RoMa v2.0.0 and the local DINOv3 source first.")
    if not torch.cuda.is_available() or not verify(weights, 1095860824, ROMA_SHA):
        raise RuntimeError("RoMa needs CUDA and the verified romav2.pt checkpoint.")
    load = torch.hub.load

    # RoMa v2.0.0 calls Torch Hub in its constructor. Restrict both calls to local inputs.
    def descriptor(repo_or_dir, model, **kwargs):
        return load(str(directory), "dinov3_vitl16", source="local", pretrained=False)

    def checkpoint(url):
        return torch.load(weights, weights_only=True, map_location="cpu")

    with patch.object(torch.hub, "load", descriptor), patch.object(torch.hub, "load_state_dict_from_url", checkpoint):
        return RoMaV2(RoMaV2.Cfg(setting="fast", compile=False))


def pairs(views):
    """Only compare adjacent captures in the same projection, never co-located faces."""
    previous = {}
    for item in views:
        key = tuple(item.get(k) for k in ("lens", "yaw", "pitch", "fov"))
        if key in previous and previous[key]["capture_id"] != item["capture_id"]:
            yield previous[key]["image"], item["image"]
        previous[key] = item


def triangulate(P, Q, a, b, depth_a, depth_b):
    """Gate correspondences by positive depth, parallax, reprojection and depth consistency."""
    if not len(a):
        return np.empty((0, 3)), np.empty(0, dtype=int)
    X = cv2.triangulatePoints(P, Q, a.T, b.T).T
    valid = np.isfinite(X).all(axis=1) & (np.abs(X[:, 3]) > 1e-9)
    X[~valid] = (0, 0, 0, 1)
    X /= X[:, 3:]
    rays = []
    for matrix, uv, depth in ((P, a, depth_a), (Q, b, depth_b)):
        uvz = X @ matrix.T
        z = uvz[:, 2]
        pixel = uvz[:, :2] / np.maximum(z[:, None], 1e-8)
        valid &= (z > 0) & (np.linalg.norm(pixel - uv, axis=1) <= 1.5)
        if depth is not None:
            prior = depth[uv[:, 1].astype(int), uv[:, 0].astype(int)]
            valid &= (prior > 0) & (np.abs(z - prior) <= .15 * prior)
        ray = X[:, :3] + np.linalg.solve(matrix[:, :3], matrix[:, 3])
        rays.append(ray / np.maximum(np.linalg.norm(ray, axis=1, keepdims=True), 1e-9))
    valid &= np.linalg.norm(np.cross(*rays), axis=1) > np.sin(np.deg2rad(1))
    return X[valid, :3], np.flatnonzero(valid)


def dense_matches(matcher, first, second, size):
    # Sample bounded, well-spaced correspondences with a forward/backward check.
    def predict(a, b):
        out = matcher.match(str(a), str(b))
        return [out[key][0].float().cpu().numpy() for key in ("warp_AB", "overlap_AB")]

    warp, conf = predict(first, second)
    back, other = predict(second, first)
    h, w = warp.shape[:2]
    y, x = np.mgrid[8:h:16, 8:w:16]
    a = (np.stack((x, y), axis=-1) + .5) / (w, h)
    b = (warp[y, x] + 1) * .5
    grid = (b * (w, h) - .5).astype(np.float32)
    check = (cv2.remap(back, grid, None, cv2.INTER_LINEAR) + 1) * .5
    score = np.minimum(conf[y, x, 0], cv2.remap(other, grid, None, cv2.INTER_LINEAR))
    ok = (score >= .5) & (np.linalg.norm((check - a) * size, axis=-1) <= 2)
    ok &= ((b > 0) & (b < 1)).all(axis=-1)
    return a[ok] * size, b[ok] * size


def _progress_pairs(title, pairs):
    """Count completed pairs, including images without usable descriptors."""
    stride = max(1, min(20, len(pairs) // 100))
    return track_items(title, pairs, report, stride=stride)


def supplement(job, weights):
    import pycolmap

    src = job / "dataset"
    rec = pycolmap.Reconstruction(src / "sparse/0")
    views = json.loads((src / "captures.json").read_text())["views"]
    projections = {im.name: im.camera.calibration_matrix() @ im.cam_from_world().matrix()
                   for im in rec.images.values()}
    cv2.setNumThreads(2)
    sift = cv2.SIFT_create(nfeatures=2000)
    bf = cv2.BFMatcher()
    folder = src / "images"

    @lru_cache(maxsize=20)
    def features(name):
        with Image.open(folder / name) as image:
            k, desc = sift.detectAndCompute(np.asarray(image.convert("L")), None)
        return np.array([x.pt for x in k]) + .5, desc

    @lru_cache(maxsize=20)
    def depth(name):
        with Image.open(src / "depths" / (Path(name).stem + ".tiff")) as file:
            return np.asarray(file)

    support = defaultdict(int)
    candidates = list(pairs(views))
    for left, right in _progress_pairs("Checking feature support", candidates):
        a, da = features(left)
        b, db = features(right)
        if da is None or db is None or len(db) < 2:
            continue
        good = [m for m, n in bf.knnMatch(da, db, k=2) if m.distance < .75 * n.distance]
        if good:
            _, ids = triangulate(projections[left], projections[right], a[[m.queryIdx for m in good]],
                                 b[[m.trainIdx for m in good]], None, None)
            for name in (left, right):
                support[name] = max(support[name], len(ids))
    weak = {name for name in projections if support[name] < 20}
    work = [(i, j) for i, j in candidates if i in weak or j in weak]
    added = []
    counts = []
    if work:
        report("Loading RoMa v2")
        matcher = local_matcher(weights)
        for left, right in _progress_pairs("RoMa matching", work):
            size = depth(left).shape[::-1]
            a, b = dense_matches(matcher, folder / left, folder / right, size)
            xyz, ids = triangulate(projections[left], projections[right], a, b, depth(left), depth(right))
            counts.append([left, right, len(ids)])
            if len(ids) < 20:
                continue
            with Image.open(folder / left) as image:
                rgb = np.asarray(image)[a[ids, 1].astype(int), a[ids, 0].astype(int)]
            added.extend(zip(xyz, rgb))
    summary = dict(weak=sorted(weak), support=dict(support), pairs=counts, added=len(added))
    (job / "roma.json").write_text(json.dumps(summary, indent=2))
    if added:
        with tempfile.TemporaryDirectory(dir=job) as temp:
            stage = Path(temp) / "dataset"
            shutil.copytree(src, stage)
            with (stage / "sparse/0/points3D.txt").open("a") as file:
                for i, (xyz, rgb) in enumerate(added, rec.num_points3D() + 1):
                    print(i, *map(float, xyz), *map(int, rgb), 0, file=file)
            stage.rename(job / "supplemented")
    report(f"RoMa extra points · {len(added):,}")
    return summary


if __name__ == "__main__":
    method, job, resource = sys.argv[1:4]
    if method == "refine":
        refine(Path(job), resource, Path(sys.argv[4]))
    elif method == "roma":
        supplement(Path(job), Path(resource))
    else:
        raise ValueError("Unknown enhancement.")
