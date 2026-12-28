# SPDX-License-Identifier: GPL-3.0-or-later
"""Use local LoopMap depths to supplement an existing Studio panorama map."""

import numpy as np
from scipy.spatial.transform import Rotation

from .progress import track_items
from .rig import read_face

EDGE = 256
MAX_POINTS = 160_000


def windows(count):
    """Sample at most eight short runs, including both ends of long paths."""
    if count < 4:
        return
    if count < 16:
        yield np.linspace(0, count - 1, min(8, count)).round().astype(int)
        return
    for part in np.array_split(np.arange(count), max(1, min(8, count // 8))):
        stride = 2 if len(part) >= 15 else 1
        spare = max(0, len(part) - 1 - stride * 7)
        start = 0 if part[0] == 0 else spare if part[-1] == count - 1 else spare // 2
        yield part[start::stride][:8]


def estimate_scale(rig, poses, intrinsics, depth):
    """Reject windows with insufficient parallax or incompatible camera estimates."""
    n = len(rig.paths)
    if (poses.shape != (6 * n, 4, 4) or intrinsics.shape != (6 * n, 3, 3)
            or depth.shape != (6 * n, EDGE, EDGE)):
        raise ValueError("Unexpected LoopMap output shape.")
    if not np.isfinite(poses).all() or not np.isfinite(intrinsics).all():
        return None
    focal = rig.focal * EDGE / rig.edge
    if (np.percentile(abs(intrinsics[:, [0, 1], [0, 1]] / focal - 1), 90) > .15
            or np.percentile(abs(intrinsics[:, :2, 2] - EDGE / 2), 90) > .1 * EDGE):
        return None
    predicted = poses[:, :3, :3]
    if not np.allclose(predicted @ predicted.swapaxes(1, 2), np.eye(3), atol=.01) or (
            np.linalg.det(predicted) < .99).any():
        return None
    align = Rotation.from_matrix((rig.rotations.reshape(-1, 3, 3).swapaxes(1, 2)
                                  @ predicted.swapaxes(1, 2)))
    mean = align.mean()
    if np.percentile((align * mean.inv()).magnitude(), 90) > np.deg2rad(4):
        return None
    centers = mean.apply(poses[:, :3, 3].reshape(n, 6, 3).mean(axis=1))
    i, j = np.triu_indices(n, k=1)
    target = np.linalg.norm(rig.centers[i] - rig.centers[j], axis=1)
    source = np.linalg.norm(centers[i] - centers[j], axis=1)
    baseline = np.median(target)
    useful = (target > .1 * baseline) & (source > 1e-8)
    positive = np.isfinite(depth) & (depth > 0)
    if baseline < 1e-9 or useful.sum() < n or positive.mean() < .9:
        return None
    scale = np.median(target[useful] / source[useful])
    delta = rig.centers - centers * scale
    scatter = np.linalg.norm(delta - np.median(delta, axis=0), axis=1)
    typical_depth = np.median(depth[positive])
    if np.percentile(scatter, 90) > .1 * baseline or baseline < .03 * typical_depth * scale:
        return None
    return scale


def supported_points(index, rig, depth, rgb, rng):
    """Check depth, color and parallax at distinct times, counting one face per time."""
    focal = rig.focal * EDGE / rig.edge
    half = min(EDGE // 2, round(focal * .99))
    faces = np.repeat(np.arange(6), 2200)
    x, y = rng.integers(EDGE // 2 - half, EDGE // 2 + half, (2, len(faces)))
    z = depth[index, faces, y, x]
    valid = np.isfinite(z) & (z > 0)
    x, y, faces = x[valid], y[valid], faces[valid]
    colors = rgb[index, faces, y, x].astype(np.int16)
    rays = np.column_stack([(x + .5 - EDGE / 2) / focal, (y + .5 - EDGE / 2) / focal, np.ones(len(x))])
    vectors = np.einsum("ni,nij->nj", rays, rig.rotations[index, faces]) * z[valid, None]
    world = vectors + rig.centers[index]
    count = np.zeros(len(x), np.int16)
    total = colors.copy()
    distances = np.linalg.norm(rig.centers - rig.centers[index], axis=1)
    neighbors = np.argsort(distances)
    for j in neighbors[distances[neighbors] > 0][:5]:
        other = world - rig.centers[j]
        face = (other @ rig.rotations[j, :, 2].T).argmax(axis=1)
        camera = np.einsum("nij,nj->ni", rig.rotations[j, face], other)
        uv = camera[:, :2] / np.maximum(camera[:, 2:], 1e-12) * focal + EDGE / 2
        inside = ((uv >= 0) & (uv < EDGE)).all(axis=1) & (camera[:, 2] > 0)
        u, v = np.clip(uv, 0, EDGE - 1).astype(int).T
        predicted = depth[j, face, v, u]
        sample = rgb[j, face, v, u].astype(np.int16)
        cross = np.linalg.norm(np.cross(vectors, other), axis=1)
        norm = np.linalg.norm(vectors, axis=1) * np.linalg.norm(other, axis=1)
        ok = (inside & (cross > .03 * norm) & (abs(predicted - camera[:, 2]) < .07 * camera[:, 2])
              & (abs(colors - sample).sum(axis=1) < 66))
        count[ok] += 1
        total[ok] += sample[ok]
    keep = count >= 2
    return np.column_stack([world[keep], np.rint(total[keep] / (1 + count[keep, None])), count[keep]])


def fuse(rig, predict, report):
    """Depth is camera Z. Back-project with native intrinsics and native SLAM poses."""
    rng = np.random.default_rng(42)
    batches = list(windows(len(rig.paths)))
    chunks, sizes = [], []
    for ids in track_items("Checking LoopMap depth", batches, report):
        part = rig.subset(ids)
        rgb = np.stack([read_face(path, rig.edge, EDGE) for path in part.paths.ravel()])
        poses, intrinsics, depth, _ = predict(rgb)
        scale = estimate_scale(part, poses, intrinsics, depth)
        if scale is None:
            continue
        depth = depth.reshape(-1, 6, EDGE, EDGE).astype(np.float64) * scale
        rgb = rgb.reshape(-1, 6, EDGE, EDGE, 3)
        sizes.append(np.median(depth[np.isfinite(depth) & (depth > 0)]))
        chunks.extend(supported_points(k, part, depth, rgb, rng) for k in range(len(ids)))
    stats = dict(windows=len(batches), accepted_windows=len(sizes), added=0)
    if not sizes:
        return np.empty((0, 6)), stats
    report("Filtering seed points")
    candidates = np.concatenate(chunks)
    # Keep the strongest vote in each voxel. Tie-breaking and thinning are repeatable.
    points = candidates[np.argsort(-candidates[:, 6] + rng.random(len(candidates)))]
    keys = np.floor((points[:, :3] - rig.centers[0]) / (.006 * np.median(sizes)))
    keep = np.unique(keys, axis=0, return_index=True)[1]
    selected = rng.permutation(keep)[:MAX_POINTS] if len(keep) >= 128 else []
    stats.update(candidates=len(points), added=len(selected))
    return points[selected, :6], stats
