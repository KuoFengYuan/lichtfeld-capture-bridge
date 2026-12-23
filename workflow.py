# SPDX-License-Identifier: GPL-3.0-or-later
"""UI-owned workflow with a single background process supervisor."""

from collections import deque
from pathlib import Path
from queue import Empty, SimpleQueue
import tempfile
import threading
import time

from .bridge import VIDEOS
from .providers import PREFIX, resolve_worker
from .reconstruction import reconstruct, validate_dataset


def require_empty_project(host):
    if (host.project_is_dirty() or host.project_has_path()
            or host.has_scene() or host.has_trainer()):
        raise RuntimeError("Save your work and open an empty project before importing.")


class Workflow:
    def __init__(self):
        self.cancel = threading.Event()
        self.events = SimpleQueue()
        self.thread = None
        self.state = "idle"
        self.message = "Select a capture or an existing COLMAP folder."
        self.dataset = self.job = self.output = None
        self.generation = None
        self.history = deque(maxlen=6)
        self.started = self.finished = None
        self.views = ""

    @property
    def busy(self):
        return self.state in ("working", "loading", "starting", "training")

    def prepare(self, host, mode, source, workspace, engine, fps, limit, *, checkpoint="",
                acknowledged=False, avoid_seams=False, start=0):
        if self.busy or host.is_training_active():
            raise RuntimeError("Finish the current operation first.")
        worker = resolve_worker(host, engine) if mode != "dataset" and engine.startswith(PREFIX) else None
        self.cancel.clear()
        self.dataset = self.job = self.output = self.generation = None
        self.history.clear()
        self.views = ""
        self.started, self.finished = time.monotonic(), None
        self.state, self.message = "working", "Starting"

        def work():
            def status(text):
                self.events.put(("progress", (time.monotonic(), str(text))))
            try:
                result = reconstruct(mode, source, workspace, engine, fps, limit,
                                     self.cancel, status, provider=worker, checkpoint=checkpoint,
                                     acknowledged=acknowledged, avoid_seams=avoid_seams, start=start)
                self.events.put(("prepared", result))
            except Exception as exc:
                self.events.put(("failed", str(exc)))

        self.thread = threading.Thread(target=work, name="Capture Bridge", daemon=True)
        self.thread.start()

    def track_video(self, host, source):
        """Hand a recording to Studio's native Capture controller on the UI thread."""
        if self.busy or host.is_training_active():
            raise RuntimeError("Finish the current operation first.")
        require_empty_project(host)
        path = Path(source).expanduser().resolve(strict=True)
        if not path.is_file() or path.suffix.lower() not in VIDEOS:
            raise ValueError("Choose a regular video file for Studio Capture.")
        from lfs_plugins.capture import open_capture
        if not open_capture(str(path), auto_start=True):
            raise RuntimeError("Studio Capture could not open the recording.")
        self.state, self.dataset = "idle", None
        self.message = "Follow tracking and export in Studio Capture."

    def load(self, host):
        if self.state != "prepared" or host.is_training_active():
            raise RuntimeError("Prepare a dataset and stop active training first.")
        require_empty_project(host)
        validate_dataset(self.dataset)
        self.job.mkdir(parents=True, exist_ok=True)
        self.output = Path(tempfile.mkdtemp(prefix="training-", dir=self.job))
        # Model-derived seed points may have no feature tracks.
        host.load_file(str(self.dataset), is_dataset=True, min_track_length=0,
                       output_path=str(self.output))
        self.since = time.monotonic()
        self.state, self.message = "loading", "Waiting for Studio to load the training images"

    def matches(self, host):
        if not host.has_trainer():
            return False
        params = host.dataset_params()
        return (Path(params.data_path).resolve() == self.dataset
                and Path(params.output_path).resolve() == self.output
                and self.generation == host.get_scene_generation())

    def train(self, host):
        if (self.state != "ready" or not self.matches(host) or host.is_training_active()
                or host.trainer_state().lower() != "ready"):
            raise RuntimeError("The imported dataset is no longer ready.")
        if host.training_start_overwrite_conflict() is not None:
            raise RuntimeError("Resolve the output conflict in Studio before training.")
        params = host.optimization_params()
        if params is not None and params.has_params():
            error = params.validate()
            if error:
                raise RuntimeError(f"Check the Studio training settings. {error}")
            scene = host.get_scene()
            if (not (params.undistort or params.gut) and scene is not None
                    and scene.has_active_distorted_cameras()):
                raise RuntimeError("Use the Studio training panel to resolve camera distortion.")
        host.start_training()
        self.since = time.monotonic()
        self.state, self.message = "starting", "Starting Gaussian splat training"

    def tick(self, host):
        while True:
            try:
                event, data = self.events.get_nowait()
            except Empty:
                break
            if event == "progress":
                when, text = data
                title, _, detail = text.partition(" · ")
                if title == "Starting local worker":
                    self.views = detail
                if self.history and self.history[-1][1] == title:
                    self.history.pop()
                self.history.append((int(when - self.started), title, detail))
                self.message = text
                continue
            self.finished = time.monotonic()
            if event == "prepared" and not self.cancel.is_set():
                self.dataset, self.job = data
                self.state, self.message = "prepared", "COLMAP dataset prepared. Import into an empty project."
            else:
                self.state, self.message = "idle", "Cancelled" if self.cancel.is_set() else data
        if self.state == "loading":
            self.generation = host.get_scene_generation()
            if host.trainer_state().lower() == "ready" and self.matches(host):
                self.state, self.message = "ready", "Review the scene and Studio training settings."
            elif host.trainer_state().lower() == "error" or time.monotonic() - self.since > 180:
                self.state, self.message = "prepared", "Import incomplete. Check the Studio log and scene."
        elif self.state == "ready" and not self.matches(host):
            self.state, self.message = "prepared", "The scene or output changed. Import again to train."
        elif self.state in ("starting", "training"):
            stats = host.training_get_state()
            if host.is_training_active():
                self.state = "training"
                self.message = f"Iteration {stats['iteration']} / {stats['max_iterations']}. Use Studio to pause or stop."
            elif host.trainer_state().lower() == "ready" and time.monotonic() - self.since > 8:
                self.state, self.message = "ready", "Training has not started. Check Studio for prompts."
            elif (self.state == "training" or host.trainer_state().lower() in ("finished", "error", "stopped")
                  or time.monotonic() - self.since > 8):
                self.state = "done"
                self.message = f"Studio trainer {host.trainer_state()} at iteration {stats['iteration']}."

    def close(self):
        self.cancel.set()
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=0.5)
