# SPDX-License-Identifier: GPL-3.0-or-later
"""Projection and geometry for the offline worker. OpenCV axes, COLMAP pixel centers."""

from dataclasses import dataclass
from functools import lru_cache
from itertools import chain
from threading import Lock

import cv2
import numpy as np
from PIL import Image, ImageOps
from scipy.spatial.transform import Rotation

from .image_io import read_images
from .sequence import array

EDGE = 512


@dataclass(frozen=True)
class Face:
    yaw: int
    pitch: int
    fov: int
    lens: str = ""
    size: int = EDGE

    @property
    def orientation(self):
        # Local camera axes expressed in the capture frame, positive pitch looks up.
        return Rotation.from_euler("YX", [self.yaw, self.pitch], degrees=True).as_matrix()

    @property
    def focal(self):
        return self.size / (2 * np.tan(np.deg2rad(self.fov / 2)))


def faces(layout, edge=EDGE):
    if layout == "perspective":
        return []
    if layout == "cube":
        return [Face(y, 0, 104, size=edge) for y in range(0, 360, 90)] + [Face(0, p, 104, size=edge) for p in (90, -90)]
    if layout == "lens":
        # SplatRig lens layout, KuoFengYuan (MIT), linked in docs/design.md.
        return [Face(axis + yaw, pitch, 80, label, edge)
                for axis, label in ((0, "front"), (180, "back"))
                for yaw, pitch in ((0, 0), (40, 0), (-40, 0), (0, 40))]
    raise ValueError("Unknown projection.")


def sampling_grid(face, width, height):
    # Supersample at twice the output resolution and integrate each 2x2 footprint.
    a = (np.arange(2 * face.size, dtype=np.float32) + .5 - face.size) / (2 * float(face.focal))
    x, y = np.meshgrid(a, a)
    rays = np.stack([x, y, np.ones_like(x)], axis=-1) @ face.orientation.T.astype(np.float32)
    right, down, forward = np.moveaxis(rays, -1, 0)
    longitude = np.arctan2(right, forward)
    latitude = np.arctan2(down, np.hypot(right, forward))
    u = (longitude / (2 * np.pi) + .5) * width - .5
    v = (latitude / np.pi + .5) * height - .5
    # Wrap only longitude. The two poles must never interpolate with each other.
    return cv2.convertMaps(u, np.clip(v, 0, height - 1), cv2.CV_16SC2)


def _read_photo(path):
    with Image.open(path) as file:
        return ImageOps.exif_transpose(file).convert("RGB")


def project_faces(paths, rig):
    """Yield one RGB face at a time in capture order, reusing ray grids for equal-size inputs."""
    lock = Lock()

    @lru_cache(maxsize=1)
    def sampling_grids(width, height):
        return [sampling_grid(face, width, height) for face in rig]

    def project(path):
        photo = _read_photo(path)
        w, h = photo.size
        if w != 2 * h or w >= 32767:
            raise ValueError("Expected a 2:1 panorama narrower than 32767 px.")
        with lock:
            # Build the grids once instead of once per thread.
            grids = sampling_grids(w, h)
        pixels = np.asarray(photo)
        tiles = (cv2.remap(pixels, *grid, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP) for grid in grids)
        return [cv2.resize(tile, (face.size, face.size), interpolation=cv2.INTER_AREA)
                for tile, face in zip(tiles, rig)]

    for tiles in read_images(project, paths):
        yield from tiles


def prepare(paths, layout, edge=EDGE, report=None, *, scratch=None):
    rig = faces(layout, edge)
    if len(paths) < 2:
        raise ValueError("At least two source captures are required.")
    if rig:
        count = len(paths) * len(rig)
        views = array((count, edge, edge, 3), np.uint8, scratch)
        for index, image in enumerate(project_faces(paths, rig), 1):
            views[index - 1] = image
            if report and index % len(rig) == 0:
                report(f"Preparing model images · {index} / {count}")
        return views, rig

    def fit(photo):
        return np.asarray(ImageOps.fit(photo, size, method=Image.Resampling.LANCZOS))

    # The first photo sets the size of every view.
    first = _read_photo(paths[0])
    size = tuple(max(16, round(edge * n / max(first.size) / 16) * 16) for n in first.size)
    views = array((len(paths), size[1], size[0], 3), np.uint8, scratch)
    images = chain([fit(first)], read_images(lambda path: fit(_read_photo(path)), paths[1:]))
    for index, image in enumerate(images, 1):
        views[index - 1] = image
        if report:
            report(f"Preparing model images · {index} / {len(paths)}")
    return views, rig


def constrain_group(rotations, centers, relative):
    """Find a majority orientation among independent estimates of the same capture."""
    candidates = rotations @ relative.transpose(0, 2, 1)
    chord = np.linalg.norm(candidates[:, None] - candidates[None, :], axis=(2, 3))
    medoid = np.argmin(np.median(chord, axis=1))
    inliers = chord[medoid] < 2 * np.sqrt(2) * np.sin(np.deg2rad(15))  # 30 degrees apart
    if inliers.sum() <= len(inliers) // 2:
        raise ValueError("Inconsistent panorama poses. Try a different interval or Studio SLAM.")
    pose = Rotation.from_matrix(candidates[inliers]).mean().as_matrix()
    return pose @ relative, np.median(centers[inliers], axis=0)


def cameras(rgb, rig, c2w, intrinsics):
    n, h, w = rgb.shape[:3]
    if c2w.shape != (n, 4, 4) or intrinsics.shape != (n, 3, 3):
        raise ValueError("Wrong number or shape of camera predictions.")
    if not np.isfinite(c2w).all() or not np.isfinite(intrinsics).all():
        raise ValueError("Invalid camera prediction.")
    rotations = c2w[:, :3, :3].astype(float)
    centers = c2w[:, :3, 3].astype(float)
    if (not np.allclose(rotations @ rotations.transpose(0, 2, 1), np.eye(3), atol=1e-3)
            or np.any(np.linalg.det(rotations) < 0)):
        raise ValueError("Invalid camera rotation.")
    params = intrinsics[:, (0, 1, 0, 1), (0, 1, 2, 2)].astype(float)
    # Model rays are indexed from pixel zero. COLMAP's first pixel center is (0.5, 0.5).
    params[:, 2:] += .5
    if rig:
        count = len(rig)
        relative = np.stack([f.orientation for f in rig])
        if n % count or (h, w) != (rig[0].size, rig[0].size):
            raise ValueError("Incomplete panorama group.")
        for start in range(0, n, count):
            s = slice(start, start + count)
            # The models have unknown scale. Retain lens IDs without injecting metric offsets.
            rotations[s], centers[s] = constrain_group(rotations[s], centers[s], relative)
            params[s] = [(f.focal, f.focal, w/2, h/2) for f in rig]
    if np.any(params[:, :2] <= 0) or np.max(np.linalg.norm(centers - centers[0], axis=1)) == 0:
        raise ValueError("Invalid focal length or no camera translation.")
    return rotations, centers, params


def seeds(rgb, depth, confidence, extrinsics, budget=160_000):
    """Sample valid depth pixels evenly per view in raster order, preserving RGB alignment."""
    rotations, centers, params = extrinsics
    quota = max(1, budget // len(rgb))
    for i, image in enumerate(rgb):
        good = np.isfinite(depth[i]) & (depth[i] > 0)
        if confidence is not None:
            quality = confidence[i]
            good &= np.isfinite(quality)
            if good.any():
                good &= quality >= np.percentile(quality[good], 25)
        y, x = np.nonzero(good)
        if not len(y):
            raise ValueError(f"No usable depth for view {i + 1}.")
        # Jitter each stratum to avoid repeating diagonal bands on square 360 faces.
        count = min(quota, len(y))
        jitter = np.random.default_rng(42 + i).random(count)
        take = ((np.arange(count) + jitter) * (len(y) / count)).astype(int)
        y, x = y[take], x[take]
        fx, fy, cx, cy = params[i]
        rays = np.column_stack(((x + .5 - cx) / fx, (y + .5 - cy) / fy, np.ones(len(x))))
        xyz = (rays * depth[i, y, x, None]) @ rotations[i].T + centers[i]
        yield from np.column_stack((xyz, image[y, x]))
