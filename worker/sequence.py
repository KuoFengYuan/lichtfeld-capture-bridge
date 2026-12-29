# SPDX-License-Identifier: GPL-3.0-or-later
"""Disk-backed arrays and reusable predictions for ordered captures."""

from contextlib import suppress
from hashlib import sha256
import os
from pathlib import Path
import shutil
import tempfile
import time
from zipfile import BadZipFile

import cv2
import numpy as np

# Per workspace. A full MAX2 recording at 2 fps takes about 2 GB.
CACHE_LIMIT = 20 * 10**9


def array(shape, dtype, directory=None):
    """Map large intermediates. The OS releases the scratch file with the last view."""
    if directory is None:
        return np.empty(shape, dtype=dtype)
    if shutil.disk_usage(directory).free < int(np.prod(shape)) * np.dtype(dtype).itemsize:
        raise OSError("Not enough disk space in the workspace for this sequence.")
    with tempfile.TemporaryFile(dir=directory) as stream:
        return np.memmap(stream, mode="w+", dtype=dtype, shape=shape)


def describe(rgb, *, group=1):
    """Rate links to adjacent captures without changing their order."""
    digests, previews, texture = [], [], []
    for frame in rgb:
        digests.append(sha256(frame).digest())
        small = cv2.resize(frame, (48, 32), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
        texture.append(cv2.Laplacian(gray, cv2.CV_32F).var())
        previews.append(cv2.resize(gray, (12, 8), interpolation=cv2.INTER_AREA))
    # Measure changes between the same direction at adjacent timestamps.
    previews = np.asarray(previews, dtype=np.float32).reshape(-1, group, 8, 12)
    delta = np.abs(np.diff(previews, axis=0)).mean(axis=(1, 2, 3))
    similarity = np.exp(-delta / max(1., np.median(delta)))
    links = np.minimum(np.r_[1., similarity], np.r_[similarity, 1.])
    quality = np.log1p(texture) * np.repeat(links, group)
    return digests, quality


def valid_cameras(poses, k, count):
    """Keep invalid cameras out of both the cache and the alignment solver."""
    if poses.shape != (count, 4, 4) or k.shape != (count, 3, 3):
        return False
    rotations = poses[:, :3, :3].astype(float)
    return (np.isfinite(poses).all() and np.isfinite(k).all()
            and np.all(k[:, (0, 1), (0, 1)] > 0) and np.all(np.linalg.det(k.astype(float)) > 0)
            and np.all(np.linalg.det(rotations) > 0)
            and np.allclose(rotations @ rotations.transpose(0, 2, 1), np.eye(3), atol=1e-3))


def make_room(folder, size, keep):
    """Delete the least recently used batches until another one fits. Never delete those in keep."""
    total, unused = size, []
    for path in folder.glob("*.npz"):
        with suppress(OSError):
            info = path.lstat()
            total += info.st_size
            if path.name not in keep:
                unused.append((info.st_mtime_ns, path, info.st_size))
    for _, path, freed in sorted(unused):
        if total <= CACHE_LIMIT:
            break
        # Another process can have the file open on Windows or have deleted it already.
        with suppress(OSError):
            path.unlink()
            total -= freed
    return total <= CACHE_LIMIT


def cached_predict(predict, rgb, digests, engine, revision, workspace, report):
    """Publish only complete numeric batches. Reuse requires identical ordered model inputs."""
    folder = Path(workspace) / ".capture-bridge-cache"
    if folder.is_symlink() or folder.resolve().parent != Path(workspace).resolve():
        raise ValueError("Choose a workspace without a linked batch cache.")
    folder.mkdir(exist_ok=True)
    prefix = f"v1/{engine}/{revision}/{rgb.shape[1:]}/{rgb.dtype}".encode()
    keys = ("poses", "k", "depth", "confidence") if engine == "omega" else ("poses", "k", "depth")
    started, used = time.time(), set()

    def mark(path):
        # The first batch of a run counts as the newest. Cleanup then shortens an old run from its
        # end, and repeating that run does not delete each batch just before reading it.
        if path.name not in used:
            stamp = started - .01 * len(used)
            used.add(path.name)
            with suppress(OSError):
                os.utime(path, (stamp, stamp))

    def valid(arrays, shapes):
        return (len(arrays) >= len(keys)
                and all(isinstance(a, np.ndarray) and a.shape == s and a.dtype.kind == "f"
                        for a, s in zip(arrays, shapes))
                and valid_cameras(arrays[0], arrays[1], shapes[0][0])
                and np.any(np.isfinite(arrays[2]) & (arrays[2] > 0)))

    def run(ids):
        digest = sha256(prefix)
        for i in ids:
            digest.update(digests[i])
        path = folder / (digest.hexdigest() + ".npz")
        shapes = [(len(ids), 4, 4), (len(ids), 3, 3)] + [(len(ids), *rgb.shape[1:3])] * (len(keys) - 2)
        if path.is_file() and not path.is_symlink():
            try:
                with np.load(path, allow_pickle=False) as data:
                    arrays = tuple(data[key] for key in keys)
                if valid(arrays, shapes):
                    mark(path)
                    report(f"Reusing batch · {len(ids)} views")
                    return arrays if engine == "omega" else (*arrays, None)
            except (BadZipFile, KeyError, ValueError, OSError, EOFError, TypeError):
                pass
        result = predict(ids)
        if not valid(result, shapes):
            raise ValueError("Model output does not match the requested views.")
        tmp = tempfile.NamedTemporaryFile(dir=folder, delete=False, suffix=".partial")
        try:
            with tmp:
                np.savez(tmp, **dict(zip(keys, result)))
            # A run larger than the limit keeps its first batches.
            if make_room(folder, Path(tmp.name).stat().st_size, used):
                os.replace(tmp.name, path)
                mark(path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
        return result

    return run
