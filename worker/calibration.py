# SPDX-License-Identifier: GPL-3.0-or-later
"""Fit a small, fixed correction per panorama face while preserving the SLAM trajectory."""

from concurrent.futures import ThreadPoolExecutor
import os

import cv2
import numpy as np
from scipy import sparse
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

from .progress import track_items
from .rig import read_face


def sample_groups(count):
    """Bound feature memory while retaining contiguous runs and revisits."""
    if count <= 256:
        return np.arange(count)
    starts = np.linspace(0, count - 16, 16).round().astype(int)
    return (starts[:, None] + np.arange(16)).ravel()


def _pairs(centers, step):
    tree = cKDTree(centers)
    for i, center in enumerate(centers):
        distances, indices = tree.query(center, min(26, len(centers)))
        revisits = []
        for distance, j in zip(distances, indices, strict=True):
            if distance > 3 * step or len(revisits) == 5:
                break
            if distance > .45 * step and abs(i - j) >= 4 and all(abs(k - j) > 2 for k in revisits):
                revisits.append(int(j))
        for j in [i + 1, i + 2, *revisits]:
            if j < len(centers):
                yield min(i, j), max(i, j)


def _matches(rig, step, edge, report):
    def describe(path):
        gray = read_face(path, rig.edge, edge, gray=True)
        keys, desc = cv2.SIFT_create(nfeatures=380, contrastThreshold=.025).detectAndCompute(gray, None)
        if desc is None or len(desc) < 2:
            return None
        # RootSIFT (Arandjelović & Zisserman, 2012). COLMAP's pixel centers start at 0.5.
        uv = np.array([p.pt for p in keys]) + .5
        return uv, np.sqrt(desc / np.maximum(desc.sum(axis=1, keepdims=True), 1e-8))

    def match(pair):
        i, j = pair
        if features[i] is None or features[j] is None:
            return None
        u, left = features[i]
        v, right = features[j]
        neighbors = cv2.BFMatcher().knnMatch(left, right, k=2)
        keep = [(a.queryIdx, a.trainIdx) for a, b in neighbors
                if a.distance < .8 * b.distance and a.distance < .55]
        if keep:
            a, b = np.array(keep).T
            return np.column_stack((np.full_like(a, i), np.full_like(b, j), u[a], v[b]))

    def progress(title, function, jobs):
        return track_items(title, pool.map(function, jobs), report,
                           total=len(jobs), stride=max(1, len(jobs) // 20))

    jobs = []
    width = rig.paths.shape[1]
    for i, j in sorted(set(_pairs(rig.centers, step))):
        overlap = rig.rotations[i, :, 2] @ rig.rotations[j, :, 2].T
        jobs.extend((i * width + a, j * width + b) for a, b in np.argwhere(overlap > .48))
    with ThreadPoolExecutor(min(10, os.cpu_count() or 1)) as pool:
        features = list(progress("Finding panorama features", describe, rig.paths.ravel()))
        rows = [r for r in progress("Matching panorama faces", match, jobs) if r is not None]
    return np.concatenate(rows) if rows else np.empty((0, 6))


def _dot(a, b):
    return np.einsum("ij,ij->i", a, b)


def residual(a, b, t, focal, *, jacobian=False):
    """Signed epipolar distance for unit world rays and baseline t, in pixel equivalents."""
    cross = np.cross(a, b)
    ta, tb = _dot(t, a), _dot(t, b)
    denom = np.maximum(2 * _dot(t, t) - ta**2 - tb**2, 1e-12)
    norm = focal / np.sqrt(denom)
    triple = _dot(t, cross)
    error = triple * norm
    if not jacobian:
        return error
    # Differentiate the normalized triple product wrt world rotations and centers.
    correction = (triple / denom)[:, None]
    at, bt = np.cross(a, t), np.cross(b, t)
    rot_a = np.cross(a, bt) + correction * ta[:, None] * at
    rot_b = -np.cross(b, at) + correction * tb[:, None] * bt
    dt = cross - correction * (2 * t - ta[:, None] * a - tb[:, None] * b)
    return error, norm[:, None] * np.column_stack([rot_a, -dt, rot_b, dt])


def _rays(rotations, ids, pixels, focal, edge):
    rays = np.column_stack([pixels - edge / 2, np.full(len(ids), focal)])
    rays /= np.linalg.norm(rays, axis=1, keepdims=True)
    return np.einsum("ni,nij->nj", rays, rotations.reshape(-1, 3, 3)[ids])


def _inliers(a, b, t, focal):
    # Positions are normalized by the median SLAM step. Cull rays that are nearly
    # parallel or intersect behind a camera, too close or very far away.
    ab = _dot(a, b)
    ta, tb = _dot(t, a), _dot(t, b)
    denom = np.maximum(1 - ab**2, 1e-12)
    da, db = (ta - tb * ab) / denom, (ta * ab - tb) / denom
    return ((np.abs(residual(a, b, t, focal)) < 3) & (denom > .018**2)
            & (da > .55) & (db > .55) & (da < 65) & (db < 65))


def _solve(body_a, body_b, face_a, face_b, a, b, t, focal):
    """Six robust Gauss-Newton steps on only 36 shared parameters."""
    local_a = np.einsum("nij,nj->ni", body_a, a)
    local_b = np.einsum("nij,nj->ni", body_b, b)
    offsets = np.zeros((6, 6))
    prior = np.tile([.01] * 3 + [.07] * 3, 6) ** -2
    columns = np.column_stack([face[:, None] * 6 + np.arange(6) for face in (face_a, face_b)])
    starts = np.arange(0, len(t) * 12 + 1, 12)
    for k in range(6):
        delta = Rotation.from_rotvec(offsets[:, :3]).as_matrix()
        left = np.einsum("nji,njk,nk->ni", body_a, delta[face_a], local_a)
        right = np.einsum("nji,njk,nk->ni", body_b, delta[face_b], local_b)
        shift_a = np.einsum("nji,nj->ni", body_a, offsets[face_a, 3:])
        shift_b = np.einsum("nji,nj->ni", body_b, offsets[face_b, 3:])
        errors, jac = residual(left, right, t + shift_b - shift_a, focal, jacobian=True)
        for body, block in ((body_a, jac[:, :6]), (body_b, jac[:, 6:])):
            block[:] = np.einsum("nji,nki->nkj", body, block.reshape(-1, 2, 3)).reshape(-1, 6)
        # CSR sums both contributions when the two observations share a face.
        design = sparse.csr_matrix((jac.ravel(), columns.ravel(), starts), shape=(len(t), 36))
        weights = 1 / (1 + (errors / max(.28, .85 * .7**k))**2)
        hessian = (design.T @ design.multiply(weights[:, None])).toarray() + np.diag(prior)
        gradient = design.T @ (weights * errors) + prior * offsets.ravel()
        offsets -= np.linalg.solve(hessian, gradient).reshape(6, 6)
    return offsets


def calibrate(rig, report):
    """Return corrections only when independent timestamp pairs also improve."""
    rig = rig.subset(sample_groups(len(rig.paths)))
    stats = {"groups": len(rig.paths), "accepted": False, "reason": "too_few_groups"}
    if len(rig.paths) < 6:
        return None, stats
    step = np.median(np.linalg.norm(np.diff(rig.centers, axis=0), axis=1))
    if not np.isfinite(step) or step <= 1e-9:
        return None, dict(stats, reason="insufficient_motion")
    edge = min(rig.edge, 512)
    focal = rig.focal * edge / rig.edge
    rows = _matches(rig, step, edge, report)
    report("Checking face alignment")
    left, right = rows[:, :2].astype(int).T
    i, j = left // 6, right // 6
    a = _rays(rig.rotations, left, rows[:, 2:4], focal, edge)
    b = _rays(rig.rotations, right, rows[:, 4:6], focal, edge)
    t = (rig.centers[j] - rig.centers[i]) / step
    valid = _inliers(a, b, t, focal)
    held = (7 * i + 9 * j) % 10 < 2
    fit = np.flatnonzero(valid & ~held)
    test = np.flatnonzero(valid & held)
    stats.update(matches=len(rows), fit=len(fit), validation=len(test), edge=edge,
                 reason="insufficient_matches")
    if len(fit) < 600 or len(test) < 120:
        return None, stats
    for ids in (fit, test):
        if np.bincount(np.r_[left[ids], right[ids]] % 6, minlength=6).min() < 20:
            return None, stats
    fit = fit[::(len(fit) + 99999) // 100000]
    offsets = _solve(rig.rotations[i[fit], 0], rig.rotations[j[fit], 0],
                     left[fit] % 6, right[fit] % 6, a[fit], b[fit], t[fit], focal)
    angle = np.rad2deg(np.linalg.norm(offsets[:, :3], axis=1)).max()
    shift = np.linalg.norm(offsets[:, 3:], axis=1).max()
    stats.update(fit=len(fit), reason="large_correction")
    if not np.isfinite(offsets).all() or angle > 1.5 or shift > .15:
        return None, stats
    offsets[:, 3:] *= step
    rotations, centers = rig.poses(offsets)
    aa = _rays(rotations, left[test], rows[test, 2:4], focal, edge)
    bb = _rays(rotations, right[test], rows[test, 4:6], focal, edge)
    baseline = centers.reshape(-1, 3)[right[test]] - centers.reshape(-1, 3)[left[test]]
    before = np.percentile(abs(residual(a[test], b[test], t[test], focal)), [50, 90])
    after = np.percentile(abs(residual(aa, bb, baseline / step, focal)), [50, 90])
    accepted = bool(after[0] < .98 * before[0] and after[1] <= before[1])
    stats.update(accepted=accepted, reason="improved" if accepted else "no_gain",
                 max_degrees=float(angle), max_step_fraction=float(shift),
                 before_px=before.tolist(), after_px=after.tolist())
    return offsets if accepted else None, stats
