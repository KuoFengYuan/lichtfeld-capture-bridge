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
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from providers import write_predictions
from worker.geometry import cameras, prepare, seeds


START = time.monotonic()


def report(message):
    print(f"[bridge] {time.monotonic() - START:.2f}s {message}", flush=True)


def infer(engine, checkpoint, rgb):
    report("Loading model on GPU")
    import torch

    if not torch.cuda.is_available():
        raise RuntimeError("Use a CUDA-enabled PyTorch installation and GPU.")
    batch = torch.from_numpy(rgb).permute(0, 3, 1, 2).contiguous().float().div_(255)
    with torch.inference_mode():
        if engine == "loopmap":
            from loopmap import LoopMapper

            mapper = LoopMapper.from_checkpoint(checkpoint, device="cuda")
            report("LoopMap refinement · 4 passes")
            output = mapper.loop(batch, adaptive_stopping=False, max_steps=4).stop_result
            return (output.camera_to_world.cpu().numpy(), output.intrinsics.cpu().numpy(),
                    output.depth.cpu().numpy(), None)
        if engine == "omega":
            from vggt_omega.models import VGGTOmega
            from vggt_omega.utils.pose_enc import encoding_to_camera
            from vggt_omega.utils.geometry import closed_form_inverse_se3

            network = VGGTOmega()
            network.load_state_dict(torch.load(checkpoint, map_location="cpu", weights_only=True))
            network.eval().cuda()
            report("VGGT-Omega inference")
            output = network(batch.cuda())
            w2c, k = encoding_to_camera(output["pose_enc"], batch.shape[-2:])
            c2w = closed_form_inverse_se3(w2c[0].cpu().numpy())
            return (c2w, k[0].cpu().numpy(), output["depth"][0, ..., 0].cpu().numpy(),
                    output["depth_conf"][0].cpu().numpy())
    raise ValueError("Unknown engine.")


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
    rgb, rig = prepare(spec["images"], spec["layout"], spec["edge"], report)
    result = infer(spec["engine"], spec["checkpoint"], rgb)
    report("Exporting COLMAP dataset")
    export(request.parent, spec["engine"], rgb, rig, result)
    report(f"Saved images and depth maps · {len(rgb)}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
