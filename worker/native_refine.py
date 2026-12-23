# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the external prior-pose-refine helper and CPU COLMAP without Bash on Linux and Windows.

Stage order follows KuoFengYuan/prior-pose-refine b4529a7 (MIT). The bridge
selects extra pairs for difficult views and leaves undistortion to Studio.
Only the two script entry points import image or numeric dependencies.
"""

import json
from pathlib import Path
import shutil
import sys
import time


def refine(job, python, helper, cancel, status, run_command):
    """Launch each stage separately so the host can cancel the active child."""
    colmap = shutil.which("colmap")
    if not colmap:
        raise ValueError("Set up prior-pose-refine and COLMAP first.")
    prior = job / "prior" / "sparse" / "0"
    work = job / "refined" / "work"
    photos = job / "refined" / "dataset" / "images"
    output = photos.parent / "sparse" / "0"
    prior.mkdir(parents=True)
    work.mkdir(parents=True)
    photos.mkdir(parents=True)
    output.mkdir(parents=True)
    db = work / "database.db"
    tools = [python, "-I", "-B", helper]
    local = [python, "-I", "-B", Path(__file__).resolve()]
    timings = {}

    def stage(name, *cmd):
        start = time.monotonic()
        run_command([str(x) for x in cmd], work / (name + ".log"), cancel, status=status)
        timings[name] = round(time.monotonic() - start, 3)
        (work / "timing.json").write_text(json.dumps(timings, indent=2), encoding="utf-8")

    status("Preparing the pose prior")
    stage("convert", colmap, "model_converter", "--input_path", job / "dataset/sparse/0",
          "--output_path", prior, "--output_type", "BIN")
    stage("photos", *local, "photos", job)
    stage("centers", *tools, "export-centers", "--prior", prior, "--out", work / "centers.txt")
    status("Extracting features")
    stage("extract", colmap, "feature_extractor", "--database_path", db, "--image_path", photos,
          "--ImageReader.camera_model", "OPENCV", "--ImageReader.single_camera", 1,
          "--SiftExtraction.max_num_features", 4096, "--FeatureExtraction.use_gpu", 0,
          "--FeatureExtraction.num_threads", 12)
    status("Selecting overlapping views")
    stage("pairs", *local, "pairs", job, helper)
    info = json.loads((work / "pairs.json").read_text())
    status(f"Matching features · {info['selected']}")
    stage("matching", colmap, "matches_importer", "--database_path", db,
          "--match_list_path", work / "pairs.txt", "--match_type", "pairs",
          "--FeatureMatching.guided_matching", 0, "--FeatureMatching.use_gpu", 0,
          "--FeatureMatching.num_threads", 16)
    model = work / "init"
    stage("init", *tools, "init-model", "--prior", prior, "--database", db,
          "--out", model, "--camera-model", "OPENCV")
    for i in range(3):
        status(f"Refining poses and triangulating points · {i + 1} / 3")
        tri = work / f"tri{i}"
        bundle = work / f"ba{i}"
        tri.mkdir()
        bundle.mkdir()
        stage(f"triangulate_{i}", colmap, "point_triangulator", "--database_path", db,
              "--image_path", photos, "--input_path", model, "--output_path", tri,
              "--Mapper.num_threads", 16, "--Mapper.ba_use_gpu", 0,
              "--Mapper.ba_global_max_refinements", 2, "--Mapper.max_extra_param", "1e9")
        stage(f"ba_{i}", colmap, "bundle_adjuster", "--input_path", tri, "--output_path", bundle,
              "--BundleAdjustmentCeres.use_gpu", 0, "--BundleAdjustmentCeres.max_num_iterations", 15)
        model = bundle
    stage("align", colmap, "model_aligner", "--input_path", model, "--output_path", output,
          "--ref_images_path", work / "centers.txt", "--ref_is_gps", 0, "--alignment_type", "custom",
          "--alignment_max_error", info["tolerance"])
    stage("restore", *tools, "restore-prior-poses", "--prior", prior, "--model", output, "--min-obs", 20)
    status("Merging point clouds")
    stage("merge", *tools, "merge-points", "--prior", prior, "--model", output,
          "--out", output / "points3D.bin")
    stage("verify", colmap, "model_analyzer", "--path", output)
    report = (work / "verify.log").read_text(encoding="utf-8", errors="replace")
    if f"Registered images: {info['frames']}\n" not in report:
        raise ValueError("Refinement did not retain the full capture.")


def prepare_photos(job):
    from PIL import Image, ImageOps

    spec = json.loads((job / "request.json").read_text(encoding="utf-8"))
    if spec["layout"] != "perspective" or len(spec["images"]) < 3:
        raise ValueError("Pose refinement needs three or more single-lens views.")
    with Image.open(job / "dataset/images/view_000001.png") as image:
        width, height = image.size
    with Image.open(spec["images"][0]) as image:
        scale = min(max(image.size), 1536) / max(width, height)
    size = round(width * scale), round(height * scale)
    for i, source in enumerate(spec["images"], 1):
        with Image.open(source) as image:
            photo = ImageOps.exif_transpose(image).convert("RGB")
        pixels = ImageOps.fit(photo, size, method=Image.Resampling.LANCZOS)
        Image.frombytes("RGB", size, pixels.tobytes()).save(
            job / "refined/dataset/images" / f"view_{i:06d}.png", compress_level=1)


def select_pairs(job, helper):
    import sqlite3
    from contextlib import closing
    from types import SimpleNamespace

    import numpy as np
    from scipy.spatial.transform import Rotation

    sys.path.insert(0, str(helper.parent))
    import prior_pose_refine as api

    work = job / "refined/work"
    prior = job / "prior/sparse/0"
    frames = api.read_images(prior)
    names = [f["name"] for f in frames]
    db = (work / "database.db").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(db, uri=True)) as con:
        counts = dict(con.execute("SELECT name, keypoints.rows FROM images JOIN keypoints USING(image_id)"))
        width, height = con.execute("SELECT width,height FROM cameras").fetchone()
    if len(names) < 3 or set(names) != set(counts):
        raise ValueError("Missing source features.")
    centers = np.stack([-f["R"].T @ f["t"] for f in frames])
    steps = np.linalg.norm(np.diff(centers, axis=0), axis=1)
    if not np.any(steps > 1e-8):
        raise ValueError("Pose refinement requires camera translation.")
    step = float(np.median(steps[steps > 1e-8]))
    angles = np.stack([f["R"] for f in frames])
    turns = angles[:-1] @ angles[1:].transpose(0, 2, 1)
    change = Rotation.from_matrix(turns[1:] @ turns[:-1].transpose(0, 2, 1))
    jumps = np.linalg.norm(centers[1:-1] - (centers[:-2] + centers[2:]) * .5, axis=1)
    abrupt = (jumps > max(.25 * step, 5 * np.median(jumps))) | (np.rad2deg(change.magnitude()) > 3)
    hard = {name for name in names if counts[name] < 1500}
    hard.update(names[i + 1] for i in np.flatnonzero(abrupt))
    # Prior intrinsics describe model images. COLMAP sees the higher-resolution crop.
    _, w, h, _ = api.read_cameras(prior)[frames[0]["camera_id"]]
    cell = max(1, round(20 * max(w, h) / max(width, height)))

    def candidates(k, seq):
        output = work / f"pairs-{k}.txt"
        api.cmd_select_pairs(SimpleNamespace(prior=prior, out=output, top_k=k, seq=seq,
                                             cell=cell, max_points=400000))
        return {tuple(row.split()) for row in output.read_text().splitlines()}

    compact = candidates(6, 2)
    selected = compact
    if hard:
        dense = candidates(25, 3)
        selected = compact | {edge for edge in dense if hard.intersection(edge)}
    with (work / "pairs.txt").open("x", encoding="utf-8", newline="\n") as out:
        for a, b in sorted(selected):
            print(a, b, file=out)
    summary = dict(frames=len(names), protected=sorted(hard), selected=len(selected),
                   compact=len(compact), tolerance=.3 * step)
    (work / "pairs.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1] == "photos":
        prepare_photos(Path(sys.argv[2]))
    elif sys.argv[1] == "pairs":
        select_pairs(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        raise ValueError("Unknown refinement stage.")
