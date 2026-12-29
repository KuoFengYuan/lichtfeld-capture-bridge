# SPDX-License-Identifier: GPL-3.0-or-later
"""Run the external prior-pose-refine helper and COLMAP without Bash on Linux and Windows.

Stage order follows KuoFengYuan/prior-pose-refine b4529a7 (MIT). The bridge
selects extra pairs for difficult views and leaves undistortion to Studio.
Only worker subprocesses import image or numeric dependencies.
"""

import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from worker.image_io import write_images
else:
    from .image_io import write_images


# Largest panorama faces for SIFT and for the refined training images.
MATCHING_EDGE = 768
TRAINING_EDGE = 1104
COLMAP_NEEDED = 4,  # Earlier versions lack the FeatureExtraction and BundleAdjustmentCeres options.


def find_colmap():
    """An explicit choice comes first, then the copy from install.py, then PATH."""
    chosen = os.environ.get("CAPTURE_BRIDGE_COLMAP")
    if chosen:
        return shutil.which(str(Path(chosen).expanduser()))
    installed = Path.home() / ".local/share/lichtfeld-capture-bridge/colmap/bin" / (
        "colmap.exe" if os.name == "nt" else "colmap")
    return str(installed) if installed.is_file() else shutil.which("colmap")


def colmap_version(command):
    """Version numbers of a COLMAP executable. Empty if it does not start."""
    try:
        text = subprocess.run([str(command), "-h"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=60,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ()
    found = re.search(rb"COLMAP (\d+(?:\.\d+)*)", text)
    return tuple(map(int, found[1].split(b"."))) if found else ()


class InsufficientSupport(Exception):
    """The images do not constrain enough poses. The original poses stay usable."""


class FeatureProgress:
    """Translate COLMAP's completed files and started pair blocks into bounded updates."""
    pattern = re.compile(rb"(Processed file|Processing block) \[(\d+)/(\d+)\]")

    def __init__(self, status, title):
        self.status, self.title = status, title
        self.pending = b""
        self.percent = -1
        self.total = 0

    def __call__(self, chunk, *, final=False):
        rows = re.split(rb"[\r\n]", self.pending + chunk)
        self.pending = b"" if final else rows.pop()[-1024:]
        for row in reversed(rows):
            match = self.pattern.search(row)
            if not match:
                continue
            done, total = int(match[2]), int(match[3])
            if match[1] == b"Processing block":
                done -= 1
            if total and 0 <= done <= total and 100 * done // total > self.percent:
                self.total = total
                self.percent = 100 * done // total
                self.status(f"{self.title} · {done:,} / {total:,} · {self.percent}%")
            break

    def complete(self):
        if self.total and self.percent < 100:
            self.status(f"{self.title} · {self.total:,} / {self.total:,} · 100%")


def _cuda_enabled(colmap, work, cancel, run_command):
    """Probe the actual CLI on PATH, independently of the model worker's CUDA build."""
    mode = os.environ.get("CAPTURE_BRIDGE_REFINE_DEVICE", "auto").strip().lower()
    if mode not in ("auto", "cpu"):
        raise ValueError("Set CAPTURE_BRIDGE_REFINE_DEVICE to auto or cpu.")
    if mode == "cpu" or os.environ.get("CUDA_VISIBLE_DEVICES", "0").strip() in ("", "-1"):
        return False
    log = work / "colmap.log"
    try:
        run_command([colmap, "-h"], log, cancel)
    except RuntimeError:
        return False
    return log.is_file() and "with cuda" in log.read_text(encoding="utf-8", errors="replace").lower()


def _gpu_failure(log):
    # Some SIFT workers signal initialization failure only in the log.
    markers = ("cuda error", "cudaerror", "cuda driver", "cuda runtime", "no cuda",
               "num_gpu_devices", "gpu memory", "cudss_status", "cublas_status",
               "cusolver_status", "failed to create feature extractor",
               "failed to create feature matcher", "cannot use gpu")
    with log.open(encoding="utf-8", errors="replace") as stream:
        for line in map(str.lower, stream):
            if any(token in line for token in markers):
                return True
    return False


def _prior_path(job, panorama):
    # Studio writes binary poses. Model predictions are text and must stay unchanged.
    source = job / "dataset/sparse/0"
    return source if panorama and not (source / "images.txt").is_file() else job / "prior/sparse/0"


def refine(job, python, helper, cancel, status, run_command, *, panorama=False, view_dir=None):
    """Launch each stage separately so the host can cancel the active child.

    view_dir receives larger panorama faces for project_views. The caller owns it.
    """
    colmap = find_colmap()
    if not colmap:
        raise ValueError("Set up prior-pose-refine and COLMAP first.")
    work = job / "refined" / "work"
    prior = _prior_path(job, panorama)
    if panorama:
        photos = job / "dataset/images"
        output = work / "aligned"
    else:
        photos = job / "refined/dataset/images"
        output = photos.parent / "sparse/0"
    work.mkdir(parents=True)
    output.mkdir(parents=True)
    db = work / "database.db"
    tools = [python, "-I", "-B", helper]
    local = [python, "-I", "-B", Path(__file__).resolve()]
    timings = {}
    cuda = _cuda_enabled(colmap, work, cancel, run_command)

    def accelerated(args, log, flag, label):
        nonlocal cuda
        sift = flag.startswith("--Feature")

        def launch(gpu, retry=False):
            device = "CUDA" if gpu else "CPU"
            # COLMAP chooses the BA solver by problem size and Ceres support.
            if not sift:
                device = "BA CUDA/CPU" if gpu else "BA CPU"
            title = f"{label} · " + ("CUDA → CPU" if retry else device)
            status(title)
            monitor = FeatureProgress(status, title) if sift else None
            run_command([*args, flag, str(int(gpu))], log, cancel, monitor=monitor)
            if gpu and sift and _gpu_failure(log):
                return False
            if monitor:
                monitor.complete()
            return True

        retry = cuda
        if cuda:
            try:
                if launch(True):
                    return
            except RuntimeError:
                if not _gpu_failure(log):
                    raise
            cuda = False
            log.rename(log.with_suffix(".gpu.log"))
        # COLMAP resumes committed features and matches from this job's SQLite database.
        launch(False, retry)

    def stage(name, *cmd, gpu_flag=None, label=None):
        start = time.monotonic()
        log = work / (name + ".log")
        args = [str(x) for x in cmd]
        try:
            if gpu_flag:
                accelerated(args, log, gpu_flag, label)
            else:
                run_command(args, log, cancel, status=status)
        except RuntimeError as error:
            # COLMAP and the helper explicitly reject underconstrained solutions.
            # Name the log of any other failure. The caller keeps the original poses either way.
            if name in ("align", "restore"):
                text = log.read_text(encoding="utf-8", errors="replace")
                if ((name == "align" and "=> Alignment failed" in text)
                        or (name == "restore" and "restore-prior-poses: only " in text)):
                    raise InsufficientSupport from error
            raise
        finally:
            timings[name] = round(time.monotonic() - start, 3)
            (work / "timing.json").write_text(json.dumps(timings, indent=2), encoding="utf-8")

    status("Preparing the pose prior")
    if prior != job / "dataset/sparse/0":
        prior.mkdir(parents=True)
        stage("convert", colmap, "model_converter", "--input_path", job / "dataset/sparse/0",
              "--output_path", prior, "--output_type", "BIN")
    if panorama and view_dir is not None:
        # The caller's temporary directory is removed on success, failure or cancellation.
        stage("project", *local, "project", job, view_dir)
        if view_dir.is_dir():
            photos = view_dir / "matching"
    if not panorama:
        # The parent owns the staging directory even if cancellation kills the worker.
        with tempfile.TemporaryDirectory(dir=job) as scratch:
            stage("photos", *local, "photos", job, scratch)
    stage("centers", *tools, "export-centers", "--prior", prior, "--out", work / "centers.txt")
    # Limit SIFT work on large SLAM faces only. COLMAP keeps the original pixel
    # coordinates. Feed-forward views already have separate matching images.
    size_args = ("--FeatureExtraction.max_image_size", 896) if panorama and view_dir is None else ()
    stage("extract", colmap, "feature_extractor", "--database_path", db, "--image_path", photos,
          "--ImageReader.camera_model", "OPENCV", "--ImageReader.single_camera", 1,
          "--SiftExtraction.max_num_features", 4096, "--FeatureExtraction.num_threads", 12,
          *size_args, gpu_flag="--FeatureExtraction.use_gpu", label="Extracting features")
    status("Selecting overlapping views")
    stage("pairs", *local, "panorama-pairs" if panorama else "pairs", job, helper)
    info = json.loads((work / "pairs.json").read_text())
    if panorama and info.get("skip") == "insufficient_motion":
        return None
    if panorama and info.get("skip") == "insufficient_support":
        raise InsufficientSupport
    stage("matching", colmap, "matches_importer", "--database_path", db,
          "--match_list_path", work / "pairs.txt", "--match_type", "pairs",
          "--FeatureMatching.guided_matching", 0, "--FeatureMatching.num_threads", 16,
          gpu_flag="--FeatureMatching.use_gpu", label=f"Matching features · {info['selected']:,} pairs")
    model = work / "init"
    stage("init", *tools, "init-model", "--prior", prior, "--database", db,
          "--out", model, "--camera-model", "OPENCV")
    # Choose from the exported face size, not the temporary SIFT size.
    rounds = 3
    if panorama:
        rounds = 1 if info["face_edge"] <= 512 else 2
    for i in range(rounds):
        progress = f"{i + 1} / {rounds}"
        tri = work / f"tri{i}"
        bundle = work / f"ba{i}"
        tri.mkdir()
        bundle.mkdir()
        stage(f"triangulate_{i}", colmap, "point_triangulator", "--database_path", db,
              "--image_path", photos, "--input_path", model, "--output_path", tri,
              "--Mapper.num_threads", 16, "--Mapper.ba_global_max_refinements", 2,
              "--Mapper.max_extra_param", "1e9", gpu_flag="--Mapper.ba_use_gpu",
              label=f"Triangulating points · {progress}")
        # A view needs at least 20 distinct observations to qualify.
        with (tri / "points3D.bin").open("rb") as stream:
            count = stream.read(8)
        if len(count) < 8:  # COLMAP can exit normally after the disk filled up.
            raise ValueError("COLMAP wrote an incomplete model. Check the disk space.")
        if struct.unpack("<Q", count)[0] < 20:
            raise InsufficientSupport
        stage(f"ba_{i}", colmap, "bundle_adjuster", "--input_path", tri, "--output_path", bundle,
              "--BundleAdjustmentCeres.max_num_iterations", 15,
              gpu_flag="--BundleAdjustmentCeres.use_gpu", label=f"Refining poses · {progress}")
        model = bundle
    stage("align", colmap, "model_aligner", "--input_path", model, "--output_path", output,
          "--ref_images_path", work / "centers.txt", "--ref_is_gps", 0, "--alignment_type", "custom",
          "--alignment_max_error", info["tolerance"])
    stage("restore", *tools, "restore-prior-poses", "--prior", prior, "--model", output, "--min-obs", 20)
    if not panorama:
        status("Merging point clouds")
        stage("merge", *tools, "merge-points", "--prior", prior, "--model", output,
              "--out", output / "points3D.bin")
    stage("verify", colmap, "model_analyzer", "--path", output)
    report = (work / "verify.log").read_text(encoding="utf-8", errors="replace")
    if f"Registered images: {info['frames']}\n" not in report:
        raise ValueError("Refinement did not retain the full capture.")
    return output


def _save_photo(source, path, size):
    from PIL import Image, ImageOps

    with Image.open(source) as image:
        photo = ImageOps.exif_transpose(image).convert("RGB")
    pixels = ImageOps.fit(photo, size, method=Image.Resampling.LANCZOS)
    # Rebuild from pixels to keep EXIF and other source metadata out of the PNG.
    Image.frombytes("RGB", size, pixels.tobytes()).save(path, compress_level=1)


def write_photos(tasks, scratch, destination, report):
    """Bind names and sizes before dispatch. Publish only a complete image set."""
    stage = scratch / "images"
    stage.mkdir()
    total = len(tasks)
    report(f"Preparing high-resolution photos · 0 / {total}")
    jobs = ((source, stage / name, size) for source, name, size in tasks)
    for completed in write_images(_save_photo, jobs, total):
        if completed < total:
            report(f"Preparing high-resolution photos · {completed} / {total}")
    stage.rename(destination)
    report(f"Preparing high-resolution photos · {total} / {total}")


def prepare_photos(job, scratch):
    from PIL import Image

    spec = json.loads((job / "request.json").read_text(encoding="utf-8"))
    if spec["layout"] != "perspective" or len(spec["images"]) < 3:
        raise ValueError("Pose refinement needs three or more single-lens views.")
    with Image.open(job / "dataset/images/view_000001.png") as image:
        width, height = image.size
    with Image.open(spec["images"][0]) as image:
        scale = min(max(image.size), 1536) / max(width, height)
    size = round(width * scale), round(height * scale)
    tasks = [(source, f"view_{i:06d}.png", size) for i, source in enumerate(spec["images"], 1)]
    start = time.monotonic()

    def report(message):
        print(f"[bridge] {time.monotonic() - start:.2f}s {message}", flush=True)

    write_photos(tasks, scratch, job / "refined/dataset/images", report)


def project_views(job, destination):
    """Sample the original panoramas again, in matching/ for SIFT and training/ for the refined dataset.

    Sources without the detail for larger training images only fill matching/, which serves both.
    """
    import cv2
    from PIL import Image

    from worker.geometry import faces, project_faces

    cv2.setNumThreads(1)
    start = time.monotonic()
    spec = json.loads((job / "request.json").read_text(encoding="utf-8"))
    paths = spec["images"]
    layout = spec["layout"]
    fov = faces(layout)[0].fov
    # Limit the requested pixels to the horizontal span available in every source.
    available = TRAINING_EDGE
    for path in paths:
        with Image.open(path) as image:
            available = min(available, int(max(image.size) * fov / 360))
    available -= available % 16
    if available <= spec["edge"]:
        return
    sizes = {"matching": min(available, MATCHING_EDGE)}
    if available > MATCHING_EDGE:
        sizes["training"] = available
    for folder in sizes:
        (destination / folder).mkdir(parents=True)
    # Project both sizes from one decoded panorama.
    rig = [(folder, face) for folder, edge in sizes.items() for face in faces(layout, edge)]
    group = len(rig) // len(sizes)
    total = len(paths) * len(rig)

    def save(pixels, path):
        Image.fromarray(pixels).save(path, compress_level=1)

    # View IDs follow capture order. Reprojection and PNG writes each overlap on up to four threads.
    tasks = ((pixels, destination / rig[i % len(rig)][0] / f"view_{i // len(rig) * group + i % group + 1:06d}.png")
             for i, pixels in enumerate(project_faces(paths, [face for _, face in rig])))
    last = 0
    for completed in write_images(save, tasks, total):
        if completed == total or completed - last >= len(rig):
            last = completed
            print(f"[bridge] {time.monotonic() - start:.2f}s Preparing high-resolution faces · "
                  f"{completed // len(sizes)} / {len(paths) * group} · {available} px", flush=True)


def select_pairs(job, helper, *, panorama=False):
    import sqlite3
    from contextlib import closing
    from types import SimpleNamespace

    import numpy as np
    from scipy.spatial.transform import Rotation

    sys.path.insert(0, str(helper.parent))
    import prior_pose_refine as api

    work = job / "refined/work"
    prior = _prior_path(job, panorama)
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
        if panorama:
            (work / "pairs.json").write_text(json.dumps(dict(skip="insufficient_motion")), encoding="utf-8")
            return
        raise ValueError("Pose refinement requires camera translation.")
    if panorama and sum(n >= 20 for n in counts.values()) < .6 * len(names):
        (work / "pairs.json").write_text(json.dumps(dict(skip="insufficient_support")), encoding="utf-8")
        return
    step = float(np.median(steps[steps > 1e-8]))
    # Covisibility uses prior coordinates. COLMAP may match a larger image.
    _, w, h, _ = api.read_cameras(prior)[frames[0]["camera_id"]]
    cell = max(1, round(20 * max(w, h) / max(width, height)))
    if panorama:
        # The simultaneous views change orientation abruptly by design.
        # Use the upstream covisibility defaults and a scale-relative alignment threshold.
        output = work / "pairs.txt"
        api.cmd_select_pairs(SimpleNamespace(prior=prior, out=output, top_k=25, seq=3,
                                             cell=cell, max_points=400000))
        summary = dict(frames=len(names), selected=len(output.read_text().splitlines()),
                       tolerance=.7 * step, face_edge=max(w, h))
        (work / "pairs.json").write_text(json.dumps(summary), encoding="utf-8")
        return
    angles = np.stack([f["R"] for f in frames])
    turns = angles[:-1] @ angles[1:].transpose(0, 2, 1)
    change = Rotation.from_matrix(turns[1:] @ turns[:-1].transpose(0, 2, 1))
    jumps = np.linalg.norm(centers[1:-1] - (centers[:-2] + centers[2:]) * .5, axis=1)
    abrupt = (jumps > max(.25 * step, 5 * np.median(jumps))) | (np.rad2deg(change.magnitude()) > 3)
    hard = {name for name in names if counts[name] < 1500}
    hard.update(names[i + 1] for i in np.flatnonzero(abrupt))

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
        prepare_photos(Path(sys.argv[2]), Path(sys.argv[3]))
    elif sys.argv[1] == "project":
        project_views(Path(sys.argv[2]), Path(sys.argv[3]))
    elif sys.argv[1] in ("pairs", "panorama-pairs"):
        select_pairs(Path(sys.argv[2]), Path(sys.argv[3]), panorama=sys.argv[1] == "panorama-pairs")
    else:
        raise ValueError("Unknown refinement stage.")
