# SPDX-License-Identifier: GPL-3.0-or-later
"""Fixed virtual faces grouped by panorama timestamp, in world-to-camera order."""

from dataclasses import dataclass
import json
from pathlib import Path
import re

import cv2
import numpy as np
from scipy.spatial.transform import Rotation


@dataclass(frozen=True)
class Rig:
    paths: np.ndarray
    rotations: np.ndarray  # [timestamp, face, 3, 3], world to camera
    centers: np.ndarray    # [timestamp, 3], before any per-face corrections
    edge: int
    focal: float

    def subset(self, indices):
        return Rig(self.paths[indices], self.rotations[indices], self.centers[indices], self.edge, self.focal)

    def poses(self, offsets):
        """Apply one SE(3) correction per face, expressed in the first face's coordinates."""
        body = self.rotations[:, 0]
        local = self.rotations @ body[:, None].swapaxes(-1, -2)
        delta = Rotation.from_rotvec(offsets[:, :3]).as_matrix()
        rotations = local @ delta.swapaxes(-1, -2) @ body[:, None]
        centers = self.centers[:, None] + offsets[None, :, 3:] @ body
        return rotations, centers


def load_rig(model, folder):
    """Require the geometry emitted by Studio's six-face COLMAP exporter."""
    if (model.num_cameras() != 1 or not model.num_images()
            or model.num_reg_images() != model.num_images() or model.num_frames() != model.num_images()):
        return None
    camera = next(iter(model.cameras.values()))
    if camera.model_name != "PINHOLE" or camera.width != camera.height:
        return None
    edge = camera.width
    focal = camera.params[0]
    if not (0.25 * edge <= focal <= 0.5 * edge
            and np.allclose(camera.params, [focal, focal, edge / 2, edge / 2])):
        return None
    views = {}
    for image in model.images.values():
        match = re.fullmatch(r"rig_(\d+)_lens([1-6])\.[a-zA-Z0-9]+", image.name)
        if not match or image.num_points2D():
            return None
        key = int(match[1]), int(match[2])
        if key in views:
            return None
        views[key] = image
    if 6 * len({k[0] for k in views}) != len(views):
        return None
    ordered = [views[k] for k in sorted(views)]
    paths = np.array([Path(folder) / im.name for im in ordered]).reshape(-1, 6)
    rotations = np.array([im.cam_from_world().rotation.matrix() for im in ordered]).reshape(-1, 6, 3, 3)
    centers = np.array([im.projection_center() for im in ordered]).reshape(-1, 6, 3)
    axes = rotations[0, :, 2]
    # Each viewing axis needs exactly one opposite and four orthogonal neighbors.
    relative = rotations @ rotations[:, :1].swapaxes(-1, -2)
    if (not np.isfinite(centers).all() or not np.allclose(centers, centers[:, :1], atol=1e-7, rtol=0)
            or not np.allclose(relative, relative[:1], atol=1e-6)
            or not np.allclose(np.sort(axes @ axes.T), [-1, 0, 0, 0, 0, 1], atol=1e-6)):
        return None
    return Rig(paths, rotations, centers[:, 0], edge, focal)


def load_projected_rig(model, source):
    """Validate the model's capture IDs, virtual intrinsics and relative rotations."""
    from .geometry import faces

    info = json.loads((source / "captures.json").read_text(encoding="utf-8"))
    spec = json.loads((source.parent / "request.json").read_text(encoding="utf-8"))
    if (spec["layout"] not in ("cube", "lens") or info["engine"] != spec["engine"]
            or info["scale"] != "relative" or not model.is_valid()):
        return None
    edge = spec["edge"]
    projection = faces(spec["layout"], edge)
    width = len(projection)
    n = len(spec["images"]) * width
    if (not n or len(info["views"]) != n or model.num_images() != n
            or model.num_reg_images() != n or model.num_frames() != n):
        return None
    images = {im.name: im for im in model.images.values()}
    order = []
    for index, entry in enumerate(info["views"]):
        face = projection[index % width]
        name = f"view_{index + 1:06d}.png"
        wanted = dict(image=name, capture_id=index // width, yaw=face.yaw,
                      pitch=face.pitch, fov=face.fov, lens=face.lens)
        image = images.get(name)
        if image is None or image.num_points2D() or any(entry.get(k) != v for k, v in wanted.items()):
            return None
        camera = image.camera
        if (camera.model_name != "PINHOLE" or (camera.width, camera.height) != (edge, edge)
                or not np.allclose(camera.params, [face.focal, face.focal, edge / 2, edge / 2])):
            return None
        order.append(image)
    paths = np.array([source / "images" / im.name for im in order]).reshape(-1, width)
    rotations = np.array([im.cam_from_world().rotation.matrix() for im in order]).reshape(-1, width, 3, 3)
    centers = np.array([im.projection_center() for im in order]).reshape(-1, width, 3)
    body = np.array([face.orientation for face in projection]) @ rotations
    if (not np.isfinite(centers).all() or not np.allclose(centers, centers[:, :1], atol=1e-7, rtol=0)
            or not np.allclose(body, body[:, :1], atol=1e-6, rtol=0)):
        return None
    return Rig(paths, rotations, centers[:, 0], edge, projection[0].focal)


def read_face(path, edge, target, *, gray=False):
    pixels = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_GRAYSCALE if gray else cv2.IMREAD_COLOR)
    if pixels is None or pixels.shape[:2] != (edge, edge):
        raise ValueError("Invalid panorama face.")
    if target != edge:
        pixels = cv2.resize(pixels, (target, target), interpolation=cv2.INTER_AREA)
    return pixels if gray else pixels[:, :, ::-1]
