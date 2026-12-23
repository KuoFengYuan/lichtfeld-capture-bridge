# SPDX-License-Identifier: GPL-3.0-or-later
"""FeedForward 1.3.0 adapter. Inference and COLMAP export stay in its worker."""

from importlib import import_module
from pathlib import Path

# Fast view budgets from FeedForward's pinned backend registry. One panorama
# uses six horizontal views, a zenith view and a nadir view.
FAST_VIEWS = {"loopmap": 48, "omega": 32}
PANORAMA_VIEWS = 8


def frame_limit(engine, spherical, requested, *, available=None):
    views_per_frame = PANORAMA_VIEWS if spherical else 1
    views = FAST_VIEWS[engine]
    if available is not None:
        views = min(views, available)
    return min(requested, views // views_per_frame)


def model_adapter(key):
    # Only use an explicitly activated installation owned by Studio's plugin manager.
    from lfs_plugins.manager import PluginManager
    active = dict(PluginManager.instance().get_active_plugins_snapshot())
    plugin = active.get("FeedForward")
    if not plugin or plugin.info.version != "1.3.0":
        raise ValueError("Enable FeedForward 1.3.0 and finish its model setup first.")
    base = plugin.module.__name__
    spec = import_module(base + ".backends").MODELS[key]
    import_module(base + ".licensing").require_ack(spec)
    runtime = import_module(base + ".runtime")
    if not runtime.interpreter(key).is_file():
        raise ValueError("Install the selected backend in FeedForward Setup first.")
    return spec, runtime.run_worker


def export_dataset(spec, worker, engine, source, job, *, photos, spherical, fps, limit, cancel, status,
                   checkpoint=""):
    options = spec.options(0)
    # Use the smaller budget if the installed worker has a lower ceiling.
    count = frame_limit(engine, spherical, limit, available=options["max_frames"])
    if count < 2:
        raise ValueError("Allow at least two source frames for reconstruction.")
    if checkpoint.strip():
        file = Path(checkpoint).expanduser().resolve(strict=True)
        if not file.is_file():
            raise ValueError("Choose a checkpoint file or clear the path to use the cache.")
        # FeedForward verifies the file against its pinned size and SHA-256.
        options["checkpoint"] = str(file)
    options.update(
        input_path=[str(source)] if spherical else str(source),
        input_is_images=photos, panorama=spherical, output_dir=str(job),
        fps=fps, offline=True, max_frames=count, point_budget=300_000, write_depth_maps=True,
    )
    return worker(options, cancel, lambda progress, message: status(str(message)))
