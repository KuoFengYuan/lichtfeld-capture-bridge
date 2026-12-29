# SPDX-License-Identifier: GPL-3.0-or-later
"""Prepare a dataset off the UI thread, leaving import and project saves to Studio."""

import json
import os
from pathlib import Path
import shutil
import struct
import sys
import tempfile
import time

from . import bridge
from .commands import read_progress as read_progress
from .commands import run_command
from .job_files import active, remove_interrupted, remove_refinement
from .capture_media import Capture, prepare_capture
from .slam import SlamOptions, check_views, run_slam
from .providers import run_provider
from .models import ENGINES, export_dataset, panorama_helper, refinement_failure, runtime, worker_python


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


def _panorama_worker(method, job, checkpoint, acknowledged, cancel, status):
    """Check requirements before converting a potentially long recording."""
    if method not in ("rig", "rig_loopmap", "prior", "prior_loopmap"):
        raise ValueError("Unsupported enhancement for this source.")
    helper = panorama_helper() if method.startswith("prior") else None
    if method.endswith("_loopmap"):
        status("Verifying local model weights")
        python, weights = runtime("loopmap", checkpoint, acknowledged, cancel)
    else:
        python, weights = worker_python(), None
    command = [python, "-I", str(Path(__file__).resolve().parent / "worker/panorama.py")]
    status("Checking panorama worker")
    try:
        run_command([*command, "--check", method], job / "setup.log", cancel)
    except RuntimeError as exc:
        raise ValueError("Check the panorama worker dependencies and setup.log.") from exc
    return command, weights, helper


def _prior_skip_reason(job, source, projected):
    # The helper's covisibility matcher requires at least 1,000 prior points.
    if projected:
        spec = json.loads((job / "request.json").read_text(encoding="utf-8"))
        if len(spec["images"]) < 3:
            return "too_few_captures"
        with (source / "sparse/0/points3D.txt").open(encoding="utf-8") as stream:
            points = 0
            for line in stream:
                if line.strip() and not line.lstrip().startswith("#"):
                    points += 1
                    if points >= 1000:
                        break
    else:
        if json.loads((job / "slam.json").read_text(encoding="utf-8"))["exported_groups"] < 6:
            return "too_few_groups"
        with (source / "sparse/0/points3D.bin").open("rb") as stream:
            points, = struct.unpack("<Q", stream.read(8))
    return "insufficient_points" if points < 1000 else None


def _enhance_panorama(worker, source, job, capture, cancel, status, *, setup_seconds=0, engine="studio"):
    command, weights, helper = worker
    projected = engine in ENGINES
    started = time.monotonic()
    with tempfile.TemporaryDirectory(dir=job) as folder:
        scratch = Path(folder)
        args = [*command, str(source), folder]
        failure = None
        if helper:
            from .worker.native_refine import InsufficientSupport, refine

            views = scratch / "views"
            reason = _prior_skip_reason(job, source, projected)
            if not reason:
                try:
                    aligned = refine(job, command[0], helper, cancel, status, run_command,
                                     panorama=True, view_dir=views if projected else None)
                    if aligned is None:
                        reason = "insufficient_motion"
                except InsufficientSupport:
                    reason = "insufficient_support"
                except InterruptedError:
                    raise
                except (OSError, RuntimeError, ValueError) as error:
                    if cancel.is_set():
                        raise InterruptedError("Cancelled") from error
                    # The worker can still add LoopMap points to the original poses.
                    reason, failure = "refinement_failed", refinement_failure(error)
            args.extend(["--skip-prior", reason] if reason else ["--aligned", str(aligned)])
            if not reason and views.is_dir():
                # Train on the detail in the original panoramas, not on the model's small input.
                larger = views / "training"
                args.extend(["--views", str(larger if larger.is_dir() else views / "matching")])
        if weights:
            args.extend(["--checkpoint", weights])
        run_command(args, job / "enhancement.log", cancel, status=status)
        stats = json.loads((scratch / "fusion.json").read_text(encoding="utf-8"))
        if stats["enhanced"]:
            status("Validating COLMAP dataset")
            staged = validate_dataset(scratch / "dataset")
            report = check_views(staged, capture or Capture(source), cancel)
            if projected:
                manifest = json.loads((source / "captures.json").read_text(encoding="utf-8"))
                if report["views"] != len(manifest["views"]):
                    raise ValueError("Refinement did not retain the full capture.")
        if cancel.is_set():
            raise InterruptedError("Cancelled")
        stats["engine"] = engine
        stats["method"] = "prior" if helper else "rig"
        stats["setup_seconds"] = round(setup_seconds, 3)
        stats["enhancement_seconds"] = round(time.monotonic() - started, 3)
        (job / "fusion.json").write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
        if stats["enhanced"]:
            source = staged.rename(job / "enhanced")
        calibration = stats["calibration"]
        if not calibration["accepted"]:
            reason = {"too_few_groups": "Export at least six panoramas",
                      "too_few_captures": "Use at least three panoramas",
                      "insufficient_points": "Fewer than 1,000 initial points",
                      "insufficient_motion": "Too little camera movement",
                      "unsupported_layout": "Unsupported camera layout",
                      "no_gain": "No reliable improvement",
                      "large_correction": "Correction too large"}.get(calibration.get("reason"), "Too few reliable matches")
            status(f"Kept original face poses · {failure or reason}")
        elif helper:
            status(f"Poses refined · {calibration['updated']:,} / {calibration['views']:,}")
            remove_refinement(job)
        else:
            status(f"Faces aligned · {calibration['before_px'][0]:.3f} → {calibration['after_px'][0]:.3f} px")
        if weights:
            depth = stats.get("depth", {})
            if depth.get("added"):
                status(f"LoopMap points added · {depth['added']:,}")
            elif depth.get("reason") in ("no_cuda", "gpu_memory"):
                status("LoopMap skipped · Check CUDA and GPU memory")
            else:
                status("LoopMap skipped · Insufficient depth agreement")
    return source


def reconstruct(mode, source, parent, engine, fps, limit, cancel, status, *, provider=None,
                checkpoint="", acknowledged=False, avoid_seams=False, start=0, end=0, enhancement="none",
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
    plan = dict(route="videos") if mode == "videos" else bridge.inspect(
        mode, path, cancel, status=status, photo_limit=limit if engine in ENGINES else None)
    insta = plan["route"] == "insta360"
    if insta and (not native or mode != "spherical"):
        raise ValueError("Use 360 video and Studio SLAM for calibrated INSV. " + bridge.EXPORT)
    if native and not preview:
        command = host_command()
    workspace.mkdir(parents=True, exist_ok=True)
    remove_interrupted(workspace)
    job = Path(tempfile.mkdtemp(prefix=time.strftime("%Y%m%d-%H%M%S-"), dir=workspace))
    with active(job):
        if provider is not None and not native:
            if plan["route"] == "gopro_eac":
                status("Checking both MAX2 tracks and projecting panoramas")
                sampled = bridge.sample(mode, path, job / "sample", fps, limit, cancel)
                path = job / "sample" / "frames"
                mode, fps = "panorama", sampled["sample_fps"]
            status("Running model provider")
            result = run_provider(provider, path, job, mode, fps, limit, cancel, status)
            return validate_dataset(result), job

        # Run dependency checks before sampling. Grouped faces from either engine
        # share validation and refinement, separate from single-lens processing.
        panorama = mode in ("panorama", "spherical") and not insta
        method = "none"
        if native and not preview:
            method = enhancement
        elif not native and panorama and enhancement == "refine":
            if not acknowledged:
                raise PermissionError("Confirm the research terms for the selected model.")
            method = "prior"

        worker = capture = None
        setup_seconds = 0
        if method != "none":
            if not panorama:
                raise ValueError("Unsupported enhancement for this source.")
            setup_start = time.monotonic()
            worker = _panorama_worker(method, job, checkpoint, acknowledged, cancel, status)
            setup_seconds = time.monotonic() - setup_start

        if native:
            options = slam or SlamOptions(select=mode != "photos")
            capture = prepare_capture(path, plan, job, fps, limit, start, options, cancel, status)
            if cancel.is_set():
                raise InterruptedError("Cancelled")
            if preview:
                return capture, job
            media_seconds = time.monotonic() - started - setup_seconds
            result = run_slam(command, capture, job, options, cancel, status, media_seconds=media_seconds)
        else:
            result = export_dataset(engine, path, job, mode, fps, limit, cancel, status, run_command,
                                    checkpoint=checkpoint, acknowledged=acknowledged, avoid_seams=avoid_seams,
                                    start=start, end=end, enhancement="none" if worker else enhancement)
            status("Checking model output" if worker else "Validating COLMAP dataset")

        if cancel.is_set():
            raise InterruptedError("Cancelled")
        refined = result != job / "dataset"
        result = validate_dataset(result)
        if worker:
            try:
                result = _enhance_panorama(worker, result, job, capture, cancel, status,
                                           setup_seconds=setup_seconds, engine=engine)
            except InterruptedError:
                raise
            except (OSError, RuntimeError, ValueError) as error:
                if cancel.is_set():
                    raise InterruptedError("Cancelled") from error
                status(f"Kept original face poses · {refinement_failure(error)}")
        elif not native and enhancement == "refine" and refined:
            # Grouped cameras report their own accepted or rejected corrections above.
            # Single-lens captures that kept their original poses have already said why.
            status("Poses refined")
            remove_refinement(job)
        return result, job
