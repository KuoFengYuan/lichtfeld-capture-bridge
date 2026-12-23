# SPDX-License-Identifier: GPL-3.0-or-later
"""Local-only model entry point. Launched with Python -I outside the Studio process."""

import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time

import numpy as np
from PIL import Image
from scipy.spatial.transform import Rotation

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from providers import write_predictions
from worker import batching, sequence
from worker.checkpoints import MODELS
from worker.geometry import cameras, prepare, seeds


START = time.monotonic()


def report(message):
    print(f"[bridge] {time.monotonic() - START:.2f}s {message}", flush=True)


def available_memory(torch):
    """On Windows, use the smaller of device-wide and process-visible free memory."""
    free, total = torch.cuda.mem_get_info()
    if sys.platform != "win32":
        return free, total
    import subprocess

    try:
        rows = subprocess.check_output(
            ["nvidia-smi.exe", "--query-gpu=memory.free,memory.total", "--format=csv,noheader,nounits"],
            stderr=subprocess.DEVNULL, text=True, timeout=3, creationflags=subprocess.CREATE_NO_WINDOW,
        ).strip().splitlines()
        if len(rows) == 1:
            physical, capacity = [int(x) * 2**20 for x in rows[0].split(",")]
            if 0 <= physical <= capacity and abs(capacity - total) < 256 * 2**20:
                free = min(free, physical)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return free, total


def _tensor(torch, images):
    return torch.from_numpy(images).permute(0, 3, 1, 2).contiguous().float().div_(255)


def infer(engine, checkpoint, rgb, *, batchable=False, job=None):
    report("Loading model on GPU")
    import torch

    if not torch.cuda.is_available():
        raise RuntimeError("Use a CUDA-enabled PyTorch installation and GPU.")
    with torch.inference_mode():
        if batchable:
            free, total = available_memory(torch)
            budget = batching.budget_for(free, max(rgb.shape[1:3]), engine=engine)
            report(f"GPU · {torch.cuda.get_device_name()} · {free / 2**30:.1f} / {total / 2**30:.1f} GiB free")

        if engine == "loopmap":
            from loopmap import LoopMapper

            mapper = LoopMapper.from_checkpoint(checkpoint, device="cuda")

            def predict(ids):
                output = mapper.loop(_tensor(torch, rgb[ids]), adaptive_stopping=False, max_steps=4).stop_result
                return (output.camera_to_world.float().cpu().numpy(), output.intrinsics.float().cpu().numpy(),
                        output.depth.float().cpu().numpy(), None)

        elif engine == "omega":
            from vggt_omega.models import VGGTOmega
            from vggt_omega.utils.pose_enc import encoding_to_camera
            from vggt_omega.utils.geometry import closed_form_inverse_se3

            network = VGGTOmega()
            network.load_state_dict(torch.load(checkpoint, map_location="cpu", weights_only=True))
            network.eval().cuda()

            def predict(ids):
                batch = _tensor(torch, rgb[ids])
                output = network(batch.cuda())
                w2c, k = encoding_to_camera(output["pose_enc"], batch.shape[-2:])
                c2w = closed_form_inverse_se3(w2c[0].cpu().numpy())
                return (c2w, k[0].cpu().numpy(), output["depth"][0, ..., 0].cpu().numpy(),
                        output["depth_conf"][0].cpu().numpy())
        else:
            raise ValueError("Unknown engine.")

        if batchable:
            def prepare_batches(network_predict):
                report("Checking image overlap")
                digests, quality = sequence.describe(rgb)
                revision = MODELS["vggt-omega" if engine == "omega" else "loopmap"][-1]
                cached = sequence.cached_predict(
                    network_predict, rgb, digests, engine, revision, job.parent, report)
                return cached, quality

            return batching.run(len(rgb), budget, predict, report,
                                torch.cuda.OutOfMemoryError, torch.cuda.empty_cache, engine=engine,
                                scratch=job, prepare_batches=prepare_batches if job is not None else None)
        report("VGGT-Omega inference" if engine == "omega" else "LoopMap refinement · 4 passes")
        return predict(slice(None))


def export(job, engine, rgb, rig, prediction):
    c2w, intrinsics, depth, confidence = prediction
    if depth.shape != rgb.shape[:3] or (confidence is not None and confidence.shape != depth.shape):
        raise ValueError("Depth or confidence is not aligned to the input images.")
    extrinsics = cameras(rgb, rig, c2w, intrinsics)
    rotations, centers, params = extrinsics
    h, w = depth.shape[1:]
    manifest = []

    def auxiliary(stage):
        folder = stage / "depths"
        folder.mkdir()
        for i, z in enumerate(depth, 1):
            clean = np.where(np.isfinite(z) & (z > 0), z, 0).astype(np.float32)
            Image.fromarray(clean).save(folder / f"view_{i:06d}.tiff")
        info = dict(engine=engine, scale="relative", views=manifest)
        (stage / "captures.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")

    with tempfile.TemporaryDirectory(dir=job) as tmp:
        views = []
        for i, image in enumerate(rgb):
            src = Path(tmp) / f"view_{i+1:06d}.png"
            Image.fromarray(image).save(src)
            r = rotations[i].T
            q = Rotation.from_matrix(r).as_quat()
            views.append(dict(image=src, size=(w, h), pinhole=params[i],
                              qvec=q[[3, 0, 1, 2]], tvec=-r @ centers[i]))
            entry = dict(image=src.name, capture_id=i // (len(rig) or 1))
            if rig:
                face = rig[i % len(rig)]
                entry.update(yaw=face.yaw, pitch=face.pitch, fov=face.fov, lens=face.lens)
            manifest.append(entry)
        points = seeds(rgb, depth, confidence, extrinsics)
        return write_predictions(dict(views=views, points=points), job, threading.Event(), auxiliary=auxiliary)


def main(request):
    os.environ.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
    spec = json.loads(request.read_text(encoding="utf-8"))
    report("Preparing model images")
    perspective = spec["layout"] == "perspective"
    scratch = request.parent if perspective and len(spec["images"]) > 96 else None
    rgb, rig = prepare(spec["images"], spec["layout"], spec["edge"], report, scratch=scratch)
    result = infer(spec["engine"], spec["checkpoint"], rgb, batchable=perspective, job=request.parent)
    report("Exporting COLMAP dataset")
    export(request.parent, spec["engine"], rgb, rig, result)
    report(f"Saved images and depth maps · {len(rgb)}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
