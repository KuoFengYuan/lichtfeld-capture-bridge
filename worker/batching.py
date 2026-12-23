# SPDX-License-Identifier: GPL-3.0-or-later
"""Plan perspective windows and register their poses and Z depths together."""

from dataclasses import dataclass
from math import ceil

import numpy as np
from scipy.optimize import least_squares
from scipy.sparse import lil_matrix
from scipy.spatial.transform import Rotation

from .sequence import array, valid_cameras


class AlignmentError(ValueError):
    """Shared geometry did not establish a reliable transform."""


def budget_for(free_bytes, edge, *, engine="loopmap"):
    """Initial estimate before loading weights. Shrink further on a CUDA allocation failure."""
    gib = free_bytes / 2**30
    if engine == "omega":
        # Omega needs more weight and activation memory even for a small window.
        if edge > 384:
            return 24 if gib >= 9 else 12
        if gib >= 11:
            return 96
        if gib >= 9:
            return 48
        return 24 if gib >= 8 else 12
    if edge > 384:
        return 24 if gib >= 6 else 12
    if gib >= 10:
        return 96
    if gib >= 7:
        return 64
    return 48 if gib >= 6 else 24


def plan(count, budget, *, quality=None, dense=False):
    """One pass, or a global anchor pass followed by overlapping local windows."""
    if count < 2 or budget < 2:
        raise ValueError("Each batch needs at least two views.")
    if count <= budget:
        return [np.arange(count)]
    stride = max(1, 2 * budget // 3)
    gaps = ceil((count - budget) / stride)
    if dense:
        gaps = min(count - budget, max(gaps + 1, ceil((count - budget) / max(1, budget // 2))))
    starts = np.linspace(0, count - budget, gaps + 1).round().astype(int)
    anchors = np.linspace(0, count - 1, budget).round().astype(int)
    # Search inside disjoint neighborhoods. Keep endpoints and preserve coverage.
    radius = min(8, (count - 1) // (3 * (budget - 1)))
    if quality is not None and radius and not dense:
        for i in range(1, budget - 1):
            center = anchors[i]
            candidates = quality[center - radius:center + radius + 1]
            if np.max(candidates) > 1.1 * quality[center]:
                anchors[i] += int(np.argmax(candidates)) - radius
    return [anchors, *(np.arange(start, start + budget) for start in starts)]


@dataclass
class _Chunk:
    ids: np.ndarray
    poses: np.ndarray
    k: np.ndarray
    depth: np.ndarray
    confidence: np.ndarray | None

    def probes(self, indices):
        """Compare identical rays and camera centers in shared frames at their predicted depths."""
        h, w = self.depth.shape[1:]
        yy, xx = np.meshgrid(np.linspace(.14, .86, 5), np.linspace(.1, .9, 6), indexing="ij")
        y = np.rint(yy.ravel() * (h - 1)).astype(int)
        x = np.rint(xx.ravel() * (w - 1)).astype(int)
        pixels = np.stack((x, y, np.ones_like(x)), axis=1)
        z = self.depth[indices[:, None], y, x]
        rays = pixels @ np.linalg.inv(self.k[indices]).transpose(0, 2, 1)
        pose = self.poses[indices]
        centers = pose[:, None, :3, 3]
        xyz = (rays * z[..., None]) @ pose[:, :3, :3].transpose(0, 2, 1) + centers
        xyz[~np.isfinite(z) | (z <= 0)] = np.nan
        return np.concatenate((xyz, np.repeat(centers, 8, axis=1)), axis=1).reshape(-1, 3)


def _similarity(a, b):
    """Least-squares similarity from a to b, without reflections."""
    x, y = a - a.mean(0), b - b.mean(0)
    u, singular, vt = np.linalg.svd(y.T @ x)
    if singular[1] <= singular[0] * 1e-10:
        raise AlignmentError("Insufficient shared geometry between batches.")
    sign = np.array([1, 1, np.linalg.det(u @ vt)])
    rotation = (u * sign) @ vt
    scale = (singular @ sign) / np.sum(x * x)
    translation = b.mean(0) - scale * rotation @ a.mean(0)
    return np.r_[np.log(scale), Rotation.from_matrix(rotation).as_rotvec(), translation]


def _transform(v):
    return np.exp(v[0]), Rotation.from_rotvec(v[1:4]).as_matrix(), v[4:]


def _apply(t, points):
    scale, rotation, offset = t
    return scale * (points @ rotation.T) + offset


def _align(chunks):
    # Keep the anchor fixed. A small budget may leave a window with no anchor frame.
    edges = {}
    start = [np.zeros(7)]
    for i, a in enumerate(chunks[1:], 1):
        # Local windows are ordered. Earlier disjoint ones cannot share a frame.
        neighbors = [0]
        for j in range(i - 1, 0, -1):
            if chunks[j].ids[-1] < a.ids[0]:
                break
            neighbors.append(j)
        for j in neighbors:
            b = chunks[j]
            _, ia, ib = np.intersect1d(a.ids, b.ids, return_indices=True)
            if not len(ia):
                continue
            if len(ia) > 96:
                sample = np.linspace(0, len(ia) - 1, 96).round().astype(int)
                ia, ib = ia[sample], ib[sample]
            pa, pb = a.probes(ia), b.probes(ib)
            valid = np.isfinite(pa).all(1) & np.isfinite(pb).all(1)
            if valid.sum() >= 8 * len(ia) + 3:
                edges[i, j] = pa[valid], pb[valid]
        parent = 0 if (i, 0) in edges else i - 1
        if (i, parent) not in edges:
            raise AlignmentError("Batches lack shared depth. Try closer frame spacing.")
        pa, pb = edges[i, parent]
        start.append(_similarity(pa, _apply(_transform(start[parent]), pb)))

    def transforms(x):
        return [_transform(start[0])] + [_transform(v) for v in x.reshape(-1, 7)]

    def residual(x):
        tr = transforms(x)
        return np.concatenate([(_apply(tr[i], a) - _apply(tr[j], b)).ravel()
                               for (i, j), (a, b) in edges.items()])

    depth = chunks[0].depth
    if len(depth) > 96:
        depth = depth[:, ::8, ::8]
    valid = depth[np.isfinite(depth) & (depth > 0)]
    if not len(valid):
        raise AlignmentError("The anchor batch has no valid depth.")
    span = np.median(valid)
    x = np.concatenate(start[1:])
    # Each residual touches only two windows. Bound the Jacobian for small VRAM budgets.
    sparsity = lil_matrix((sum(a.size for a, _ in edges.values()), len(x)), dtype=bool)
    row = 0
    for (i, j), (a, _) in edges.items():
        for n in (i, j):
            if n:
                sparsity[row:row + a.size, 7 * (n - 1):7 * n] = True
        row += a.size
    fit = least_squares(residual, x, loss="soft_l1", f_scale=.025 * span,
                        jac_sparsity=sparsity.tocsr(), max_nfev=55, ftol=1e-7)
    tr = transforms(fit.x)
    for i in range(2, len(chunks)):
        if (i, i - 1) not in edges:
            raise AlignmentError("Missing overlap between neighboring batches.")
        a, b = edges[i, i - 1]
        error = np.linalg.norm(_apply(tr[i], a) - _apply(tr[i - 1], b), axis=1)
        if not np.isfinite(error).all() or np.median(error) > .25 * span:
            raise AlignmentError("Inconsistent batch alignment. Try more overlapping photographs.")
    return tr


def _merge(chunks, count, scratch=None):
    transforms = _align(chunks)
    poses = np.empty((count, 4, 4))
    k = np.empty((count, 3, 3))
    depth = array((count, *chunks[0].depth.shape[1:]), np.float32, scratch)
    confidence = array(depth.shape, np.float32, scratch) if chunks[0].confidence is not None else None
    filled = 0
    for chunk, (scale, rotation, offset) in zip(chunks[1:], transforms[1:]):
        ids = chunk.ids
        mapped = chunk.poses.copy()
        mapped[:, :3, :3] = rotation @ chunk.poses[:, :3, :3]
        mapped[:, :3, 3] = scale * (chunk.poses[:, :3, 3] @ rotation.T) + offset
        overlap = filled - ids[0]
        if overlap:
            old = poses[ids[:overlap]]
            new = mapped[:overlap]
            weight = .5 - .5 * np.cos(np.pi * np.arange(1, overlap + 1) / (overlap + 1))
            a, b = (Rotation.from_matrix(p[:, :3, :3]) for p in (old, new))
            delta = (a.inv() * b).as_rotvec()
            if np.median(np.linalg.norm(delta, axis=1)) > np.pi / 6:
                raise AlignmentError("Inconsistent camera orientations between batches.")
            new[:, :3, :3] = (a * Rotation.from_rotvec(delta * weight[:, None])).as_matrix()
            new[:, :3, 3] = old[:, :3, 3] + weight[:, None] * (new[:, :3, 3] - old[:, :3, 3])
        poses[ids] = mapped
        # Depth, intrinsics and confidence must come from the same prediction.
        start = overlap // 2
        k[ids[start:]] = chunk.k[start:]
        dest = slice(ids[start], ids[-1] + 1)
        np.multiply(chunk.depth[start:], scale, out=depth[dest])
        if confidence is not None:
            confidence[dest] = chunk.confidence[start:]
        filled = ids[-1] + 1
    return poses, k, depth, confidence


def _attempt(count, budget, predict, report, engine, scratch, quality, dense, sections):
    windows = plan(count, budget, quality=quality, dense=dense)
    if len(windows) == 1:
        report("VGGT-Omega inference" if engine == "omega" else "LoopMap refinement · 4 passes")
        return predict(windows[0])
    label = "VGGT-Omega" if engine == "omega" else "LoopMap"
    event = "Processing section" if sections else f"{label} batch"
    chunks = []
    for index, ids in enumerate(windows, 1):
        report(f"{event} · {index} / {len(windows)} · {len(ids)} views")
        poses, k, depth, confidence = predict(ids)
        if engine == "omega" and confidence is None:
            raise ValueError("Missing VGGT-Omega depth confidence.")
        if confidence is not None and confidence.shape != depth.shape:
            raise ValueError("Depth confidence is not aligned to the batch.")
        if (not valid_cameras(poses, k, len(ids))
                or depth.ndim != 3 or len(depth) != len(ids)
                or (chunks and depth.shape[1:] != chunks[0].depth.shape[1:])):
            raise ValueError(f"Invalid {label} batch prediction.")
        chunks.append(_Chunk(ids, poses.astype(float), k.astype(float), depth, confidence))
    report(f"Aligning batches · {len(windows)} / {len(windows)}")
    return _merge(chunks, count, scratch)


def _register(count, budget, predict, report, engine, scratch, quality, *, sections=False):
    try:
        return _attempt(count, budget, predict, report, engine, scratch, quality, False, sections)
    except AlignmentError:
        if count <= budget + 1:
            raise
    report("Retrying alignment")
    return _attempt(count, budget, predict, report, engine, scratch, quality, True, sections)


def _sequence(count, budget, predict, report, engine, scratch, quality):
    # Limit the number of full-resolution predictions held by a single local solve.
    size = min(576, max(128, budget * 8))
    if count <= size:
        return _register(count, budget, predict, report, engine, scratch, quality)

    size = min(size, ceil(count / 2))

    def section(ids):
        scores = quality[ids] if quality is not None else None
        return _register(len(ids), budget, lambda local: predict(ids[local]),
                         report, engine, scratch, scores)

    return _register(count, size, section, report, engine, scratch, quality, sections=True)


def run(count, budget, predict, report, oom_error, clear_cache, *, engine="loopmap",
        scratch=None, quality=None, prepare_batches=None):
    """Restart inference with a smaller plan after all failed batch references have unwound."""
    budget = min(count, budget)
    while True:
        # The first split can happen only after an initially single-pass job runs out of VRAM.
        if count > budget and prepare_batches is not None:
            predict, quality = prepare_batches(predict)
            prepare_batches = None
        try:
            return _sequence(count, budget, predict, report, engine, scratch, quality)
        except oom_error:
            if budget <= 8:
                raise
        clear_cache()
        budget = max(8, budget * 2 // 3)
        report(f"Retrying smaller batches · {budget} views")
