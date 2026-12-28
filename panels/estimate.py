# SPDX-License-Identifier: GPL-3.0-or-later
"""Estimate capture sampling and batch counts without loading Torch into Studio."""

from dataclasses import dataclass
import os
from pathlib import Path
from queue import Empty, SimpleQueue
import subprocess
import threading
import time

from .. import bridge
from ..models import image_edge
from ..worker.planning import budget_for, estimated_batches, group_capacity


def _free_memory():
    # A single visible device can be identified without creating a CUDA context.
    # The model worker checks actual free memory again just before loading weights.
    try:
        cmd = ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"]
        visible = os.environ.get("CUDA_VISIBLE_DEVICES")
        if visible is not None:
            gpu = visible.split(",")[0]
            if not gpu.isdigit() and not gpu.startswith("GPU-"):
                return None
            cmd.append("--id=" + gpu)
        result = subprocess.run(cmd, check=True, capture_output=True, timeout=3,
                                creationflags=bridge.NO_WINDOW)
        return int(result.stdout.strip()) * 2**20
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _inspect(key, results):
    mode, source = key
    stream, free = {}, None
    try:
        path = Path(source).expanduser().resolve(strict=True)
        if mode in ("photos", "panorama") and path.is_dir():
            stream = {"photos": sum(1 for _ in bridge.iter_photos(path))}
            free = _free_memory()
        elif path.is_file():
            streams = bridge.probe(path)
            if bridge.plan(mode, path, streams)["ready"]:
                stream = streams[0]
                free = _free_memory()
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError):
        # An estimate is optional. Reconstruction performs full validation.
        pass
    finally:
        results.put((key, stream, free))


@dataclass(frozen=True)
class Sampling:
    """Use the same active fields for the estimate, validation and submission."""
    fps: int
    start: int = 0
    end: int = 0
    limit: int | None = None
    avoid_seams: bool = False


class CaptureEstimate:
    """Keep only the latest source, with one background probe at a time."""

    def __init__(self):
        self.results = SimpleQueue()
        self.key = None
        self.pending = False
        self.ready_at = None
        self.stream = {}
        self.free = None

    @property
    def waiting(self):
        return self.pending or self.ready_at is not None

    def select(self, mode, source):
        key = (mode, source) if source else None
        if self.key != key:
            self.key = key
            self.ready_at = time.monotonic() + .3 if source else None
            self.stream, self.free = {}, None

    def advance(self):
        if self.pending:
            try:
                key, stream, free = self.results.get_nowait()
            except Empty:
                return False
            self.pending = False
            if key == self.key:
                self.stream, self.free = stream, free
                return True
        if self.ready_at is not None and time.monotonic() >= self.ready_at:
            self.ready_at, self.pending = None, True
            threading.Thread(target=_inspect, args=(self.key, self.results),
                             name="Capture Bridge input info", daemon=True).start()
        return False

    def counts(self, engine, sampling, width):
        if "photos" in self.stream:
            groups = self.stream["photos"]
            if sampling.limit is not None:
                groups = min(groups, sampling.limit)
        else:
            groups = bridge.estimated_frames(self.stream, sampling.fps, sampling.start, sampling.end, sampling.limit)
        if groups is None:
            return None
        n = groups * width
        return groups, n, estimated_batches(n, self.batch_size(engine, n, width), width)

    def batch_size(self, engine, views, width):
        # With unknown VRAM, display the best-case pass count at the model cap.
        budget = budget_for(self.free if self.free is not None else 12 * 2**30, image_edge(views),
                            engine=engine, group=width)
        return group_capacity(budget, width)
