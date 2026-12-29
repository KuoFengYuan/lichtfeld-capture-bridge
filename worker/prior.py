# SPDX-License-Identifier: GPL-3.0-or-later
"""Accept bounded pose corrections from prior-pose-refine in the original capture frame."""

import numpy as np
from scipy.spatial.transform import Rotation


def _rotvec(matrices):
    return Rotation.from_matrix(matrices.reshape(-1, 3, 3)).as_rotvec().reshape(*matrices.shape[:-2], 3)


def _matrix(vectors):
    return Rotation.from_rotvec(vectors.reshape(-1, 3)).as_matrix().reshape(*vectors.shape[:-1], 3, 3)


def _shared_motion(rig, rotations, centers):
    """Alternate robust estimates of the per-time body pose and fixed face offsets."""
    body = rig.rotations[:, 0]
    local = rig.rotations @ body[:, None].swapaxes(-1, -2)
    first = local.swapaxes(-1, -2) @ rotations

    def consensus(votes):
        # Small relative rotations avoid the ±pi discontinuity of absolute orientations.
        errors = _rotvec(votes @ body[:, None].swapaxes(-1, -2))
        return _matrix(np.median(errors, axis=1)) @ body

    rotation = consensus(first)
    center = np.median(centers, axis=1)
    for _ in range(3):
        shift = np.median((centers - center[:, None]) @ rotation.swapaxes(-1, -2), axis=0)
        bias = _matrix(np.median(_rotvec(first @ rotation[:, None].swapaxes(-1, -2)), axis=0))
        rotation = consensus(bias.swapaxes(-1, -2) @ first)
        center = np.median(centers - shift @ rotation, axis=1)
    return local @ bias @ rotation[:, None], center[:, None] + shift @ rotation


def _limit_unit(centers, step, depth):
    """Length that the position limits scale with.

    Pose noise follows scene depth, not capture rate, so closely spaced captures need limits
    larger than their spacing. The path extent keeps an almost stationary camera on a short leash.
    """
    extent = np.linalg.norm(np.ptp(centers, axis=0))
    return max(step, min(.1 * depth, .05 * extent))


def guarded_poses(rig, rotations, centers, support, depth=0.):
    """Let well-supported faces move independently, shrinking weaker ones toward the rig."""
    stats = dict(accepted=False, reason="insufficient_motion", views=rig.paths.size, updated=0)
    steps = np.linalg.norm(np.diff(rig.centers, axis=0), axis=1)
    if not len(steps) or np.median(steps) <= 1e-9:
        return None, stats
    unit = _limit_unit(rig.centers, np.median(steps), depth)
    stats["limit_steps"] = float(unit / np.median(steps))
    if not np.isfinite(rotations).all() or not np.isfinite(centers).all():
        return None, dict(stats, reason="invalid_pose")
    relative = rotations @ rig.rotations.swapaxes(-1, -2)
    angles = np.rad2deg(np.linalg.norm(_rotvec(relative), axis=-1))
    distances = np.linalg.norm(centers - rig.centers[:, None], axis=-1) / unit
    # A virtual face has no independent path. Reject large departures even when
    # COLMAP found many consistent features on a moving subject.
    keep = (support >= 20) & (angles <= 3) & (distances <= .35)
    stats.update(weak=int((support < 20).sum()), outside_bounds=int(((angles > 3) | (distances > .35)).sum()),
                 eligible=int(keep.sum()))
    # A whole sequence can drift even when no single face exceeds its limits.
    # Keep the evidence for rejected corrections, too.
    if keep.any():
        stats.update(median_degrees=float(np.median(angles[keep])),
                     median_step_fraction=float(np.median(distances[keep]) * stats["limit_steps"]))
    if (support >= 20).mean() < .6:
        return None, dict(stats, reason="insufficient_support")
    if keep.mean() < .6 or stats["median_degrees"] > 1.5 or np.median(distances[keep]) > .2:
        return None, dict(stats, reason="large_correction")
    shared_r, shared_c = _shared_motion(rig, np.where(keep[..., None, None], rotations, rig.rotations),
                                       np.where(keep[..., None], centers, rig.centers[:, None]))
    weight = np.clip((support - 40) / 120, 0, 1)
    weight *= np.minimum(1, (.15 / np.maximum(1e-9, distances)) ** 2)
    weight *= np.minimum(1, (1 / np.maximum(1e-9, angles)) ** 2)
    weight[~keep] = 0
    delta = _rotvec(rotations @ shared_r.swapaxes(-1, -2))
    blended_r = _matrix(weight[..., None] * delta) @ shared_r
    blended_c = shared_c + weight[..., None] * (centers - shared_c)
    # A timestamp with fewer than three reliable faces has no robust body estimate.
    use = (keep.sum(axis=1, keepdims=True) >= 3) & (keep.mean(axis=0) >= .25)
    use &= np.linalg.norm(blended_c - rig.centers[:, None], axis=-1) <= .35 * unit
    use &= np.linalg.norm(_rotvec(blended_r @ rig.rotations.swapaxes(-1, -2)), axis=-1) <= np.deg2rad(3)
    if not use.any():
        return None, dict(stats, reason="insufficient_support")
    stats.update(accepted=True, reason="supported", updated=int(use.sum()),
                 shared=int((use & (weight == 0)).sum()), blended=int((use & (weight > 0) & (weight < 1)).sum()))
    poses = (np.where(use[..., None, None], blended_r, rig.rotations),
             np.where(use[..., None], blended_c, rig.centers[:, None]))
    return poses, stats


def refine_faces(rig, model, *, add_points=True):
    images = {image.name: image for image in model.images.values()}
    if set(images) != {path.name for path in rig.paths.ravel()} or not model.is_valid():
        raise ValueError("Refinement did not retain the full capture.")
    ordered = [images[path.name] for path in rig.paths.ravel()]
    rotations = np.array([im.cam_from_world().rotation.matrix() for im in ordered]).reshape(*rig.paths.shape, 3, 3)
    centers = np.array([im.projection_center() for im in ordered]).reshape(*rig.paths.shape, 3)
    support = np.array([im.num_points3D for im in ordered]).reshape(rig.paths.shape)
    depth = [np.linalg.norm(point.xyz - model.images[point.track.elements[0].image_id].projection_center())
             for point in model.points3D.values() if point.track.length()]
    depth = float(np.median(depth)) if depth else 0.
    poses, stats = guarded_poses(rig, rotations, centers, support, depth if np.isfinite(depth) else 0.)
    if poses is None:
        return None, np.empty((0, 6)), stats
    if not add_points:
        # Dense predictions already seed every face. Additional, uneven SfM
        # samples can hurt novel-view quality even at low reprojection error.
        stats.update(sfm_points=0, triangulated_points=model.num_points3D())
        return poses, np.empty((0, 6)), stats
    # Preserve the original PINHOLE and unmodified image pixels. The OPENCV bundle
    # supplies geometry only. Never attach its distorted 2D tracks to the export.
    points = [(*p.xyz, *p.color) for p in model.points3D.values()
              if 0 <= p.error < 8 and p.track.length() >= 2 and np.isfinite(p.xyz).all()]
    stats.update(sfm_points=len(points), discarded_points=model.num_points3D() - len(points))
    return poses, np.asarray(points, dtype=float).reshape(-1, 6), stats
