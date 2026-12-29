# SPDX-License-Identifier: GPL-3.0-or-later
"""Plan Capture Bridge jobs without importing Torch into LichtFeld Studio."""

import json
import os
from pathlib import Path
import re
import shutil
import tempfile

from . import bridge
from .worker.checkpoints import MODELS, verify
from .worker.native_refine import COLMAP_NEEDED, InsufficientSupport, colmap_version, find_colmap, refine

ENGINES = {"loopmap": "loopmap", "omega": "vggt-omega"}
VIEWS = {"perspective": 1, "cube": 6, "lens": 8}


def shared(*parts):
    """Worker environment, helpers and weights that stay in place when the plugin is updated."""
    return Path.home().joinpath(".local/share/lichtfeld-capture-bridge", *parts)


def default_limit(layout, engine):
    """A starting value for the optional frame limit. It never truncates a full source."""
    if layout == "perspective":
        return 100
    return (96 if engine == "loopmap" else 24) // VIEWS[layout]


def image_edge(view_count):
    return 384 if view_count > 24 else 512


def worker_python():
    default = shared("venv") / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    python = Path(os.environ.get("CAPTURE_BRIDGE_PYTHON", default)).expanduser()
    if not python.is_absolute() or not shutil.which(str(python)):
        raise ValueError("Set CAPTURE_BRIDGE_PYTHON to the Python executable in the model environment.")
    # Preserve the venv symlink. Resolving it would select the base Python instead.
    return str(python)


def weights_file(*parts):
    """Prefer weights inside the plugin folder. The shared copy survives a Marketplace update."""
    override = os.environ.get("CAPTURE_BRIDGE_WEIGHTS")
    roots = [Path(override).expanduser()] if override else [Path(__file__).parent / "weights", shared("weights")]
    paths = [root.absolute().joinpath(*parts) for root in roots]
    return next((path for path in paths if path.is_file()), paths[-1])


def checkpoint_file(engine, checkpoint=""):
    key = ENGINES[engine]
    return Path(checkpoint).expanduser() if checkpoint.strip() else weights_file(key, MODELS[key][2])


def runtime(engine, checkpoint, acknowledged, cancel):
    if not acknowledged:
        raise PermissionError("Confirm the research terms for the selected model.")
    _, _, filename, size, digest = MODELS[ENGINES[engine]]
    path = checkpoint_file(engine, checkpoint)
    if not path.is_file():
        raise ValueError(f"Select the authorized local checkpoint {filename}.")
    if not verify(path, size, digest, cancel):
        raise ValueError("Checkpoint size or SHA-256 mismatch. Check the selected model and revision.")
    return worker_python(), str(path.resolve())


def prepare_inputs(mode, source, job, fps, cap, cancel, start, *, end=0, status=None):
    if mode in ("photos", "panorama"):
        return [str(p) for p in bridge.photo_files(source, cap)]
    out = job / "sample"
    bridge.sample(mode, source, out, fps, cap, cancel, record_indices=True, start=start, end=end, status=status)
    return [str(p) for p in sorted((out / "frames").glob("*.jpg"), key=lambda p: int(p.stem))]


def _native_helper():
    if "CAPTURE_BRIDGE_REFINE" in os.environ:
        return None
    return shared("prior-pose-refine/prior_pose_refine.py")


def _check_colmap(command):
    """Start COLMAP before the model runs. The panel only looks for the file."""
    version = colmap_version(command)
    if not version:
        raise ValueError("COLMAP did not start. Run install.py again or set Enhancement to Off.")
    if version < COLMAP_NEEDED:
        raise ValueError("Pose refinement needs COLMAP 4 or later. Run install.py again or set Enhancement to Off.")


def panorama_helper():
    helper, colmap = _native_helper(), find_colmap()
    if not helper or not helper.is_file() or not colmap:
        raise ValueError("360° pose refinement needs the native prior-pose-refine helper and COLMAP.")
    _check_colmap(colmap)
    return helper


def enhancement_resource(method, mode):
    if method == "none":
        return None
    if method == "refine" and mode in ("photos", "video"):
        helper, colmap = _native_helper(), find_colmap()
        if helper and helper.is_file() and colmap:
            _check_colmap(colmap)
            return helper
        tool = shutil.which(os.environ.get("CAPTURE_BRIDGE_REFINE", "prior-pose-refine"))
        colmap = shutil.which("colmap")  # The external script searches PATH itself.
        if not tool or not colmap:
            raise ValueError("Set up prior-pose-refine and COLMAP first.")
        _check_colmap(colmap)
        return Path(tool).resolve()
    if method == "roma":
        path = weights_file("roma", "romav2.pt")
        if not path.is_file():
            raise ValueError("Set up RoMa v2 and its local weights first.")
        return path
    raise ValueError("Unsupported enhancement for this source.")


def _media_tools(mode, engine, source):
    suffix = Path(source).suffix.lower()
    if mode in ("photos", "dataset") or suffix == ".insv":
        return ()
    if mode == "panorama":
        needs_encoder = engine == "studio"
    elif suffix == ".360":
        needs_encoder = engine == "studio" or not shared("ffmpeg").is_file()
    else:
        # Studio reads regular and stitched recordings itself unless they are trimmed.
        needs_encoder = engine != "studio"
    return ("ffprobe", "ffmpeg") if needs_encoder else ("ffprobe",)


def missing_setup(mode, engine, enhancement="none", checkpoint="", source=""):
    """List components this job would fail to find. Looks for files only, so the panel can call it."""
    if mode == "dataset" or (engine != "studio" and engine not in ENGINES):
        return ()
    missing = []
    model = "loopmap" if enhancement.endswith("_loopmap") else engine
    if model in ENGINES or enhancement != "none":
        try:
            worker_python()
        except ValueError:
            missing.append("python")
    if model in ENGINES and not checkpoint_file(model, checkpoint).is_file():
        missing.append(model)
    if enhancement == "refine" or enhancement.startswith("prior"):
        helper = _native_helper()
        native = helper is not None and helper.is_file()
        # Only regular photos and video can fall back to the external script. It searches PATH for COLMAP.
        script = not native and mode in ("photos", "video") and shutil.which(
            os.environ.get("CAPTURE_BRIDGE_REFINE", "prior-pose-refine"))
        if not (shutil.which("colmap") if script else find_colmap()):
            missing.append("colmap")
        if not native and not script:
            missing.append("refine")
    if enhancement == "roma" and not weights_file("roma", "romav2.pt").is_file():
        missing.append("roma")
    if not all(shutil.which(os.environ.get("CAPTURE_BRIDGE_" + name.upper(), name))
               for name in _media_tools(mode, engine, source)):
        missing.append("ffmpeg")
    return tuple(missing)


def refinement_failure(error):
    """A short reason for the panel. Failed commands name their log."""
    if isinstance(error, InsufficientSupport):
        return "Too few reliable matches"
    log = re.search(r"failed\. See (.+)$", str(error))
    return f"Refinement failed · {Path(log[1]).name if log else error}"


def _refined(job, python, resource, native, cancel, status, run_command):
    """Return the refined dataset. If refinement cannot finish, say why and keep the model's own poses."""
    try:
        if native:
            refine(job, python, resource, cancel, status, run_command)
        else:
            command = [python, "-I", str(Path(__file__).resolve().parent / "worker/enhance.py"),
                       "refine", str(job), str(resource)]
            with tempfile.TemporaryDirectory(dir=job) as scratch:
                run_command([*command, scratch], job / "enhancement.log", cancel, status=status)
        return job / "refined/dataset"
    except InterruptedError:  # Cancelling is not a failed refinement.
        raise
    except (InsufficientSupport, OSError, RuntimeError, ValueError) as error:
        if cancel.is_set():
            raise InterruptedError("Cancelled") from error
        status(f"Kept original poses · {refinement_failure(error)}")
    return job / "dataset"


def export_dataset(engine, source, job, mode, fps, limit, cancel, status, run_command, *,
                   checkpoint, acknowledged, avoid_seams, start, end=0, enhancement="none"):
    status("Verifying local model weights")
    python, path = runtime(engine, checkpoint, acknowledged, cancel)
    resource = enhancement_resource(enhancement, mode)
    use_native = enhancement == "refine" and resource == _native_helper()
    layout = "cube" if mode in ("panorama", "spherical") else "perspective"
    if avoid_seams:
        if mode != "spherical" or source.suffix.lower() != ".360":
            raise ValueError("Seam avoidance requires an original MAX2 recording.")
        layout = "lens"
    status("Preparing capture groups")
    if end and (mode not in ("video", "spherical") or limit is not None):
        raise ValueError("Choose a video and a time range.")
    images = prepare_inputs(mode, source, job, fps, limit, cancel, start, end=end, status=status)
    views = len(images) * VIEWS[layout]
    edge = image_edge(views)
    request = job / "request.json"
    request.write_text(json.dumps(dict(engine=engine, checkpoint=path, images=images,
                                       layout=layout, edge=edge)), encoding="utf-8")
    status(f"Starting local worker · {len(images)} × {VIEWS[layout]} = {views} ({edge}px)")
    script = Path(__file__).resolve().parent / "worker/predict.py"
    run_command([python, "-I", str(script), str(request)], job / "model.log", cancel, status=status)
    result = job / "dataset"
    if enhancement == "refine":
        if len(images) >= 3:
            return _refined(job, python, resource, use_native, cancel, status, run_command)
        status("Kept original poses · Needs at least three views")
    elif resource is not None:
        command = [python, "-I", str(script.with_name("enhance.py")), enhancement, str(job), str(resource)]
        run_command(command, job / "enhancement.log", cancel, status=status)
        if (job / "supplemented").is_dir():
            result = job / "supplemented"
    return result
