# SPDX-License-Identifier: GPL-3.0-or-later
"""UI-owned workflow with a single background process supervisor."""

from collections import deque
from pathlib import Path
from queue import Empty, SimpleQueue
import tempfile
import threading
import time

from .bridge import VIDEOS
from .preview import Preview, available_controller
from .providers import PREFIX, resolve_worker
from .reconstruction import reconstruct, validate_dataset
from .slam import SlamOptions

PANEL_ID = "lichtfeld_capture_bridge.panel"
TRAINING_STATES = ("starting", "training", "paused", "finishing")


def empty_project(host):
    return not (host.project_is_dirty() or host.project_has_path()
                or host.has_scene() or host.has_trainer())


def require_empty_project(host):
    if not empty_project(host):
        raise RuntimeError("Save your work and open an empty project before importing.")


def required_lens_action(host):
    """Mirror Studio's camera check. Other correction modes stay in its training panel."""
    params = host.optimization_params()
    if params is None or not params.has_params() or params.undistort or params.gut:
        return ""
    scene = host.get_scene()
    if scene is None or not scene.has_active_distorted_cameras():
        return ""
    supported = getattr(scene, "can_undistort_active_cameras", None)
    if (callable(supported) and supported()
            and callable(getattr(params, "reconcile_auto_schedule", None))):
        return "undistort"
    return "studio"


class Workflow:
    def __init__(self):
        self.cancel = threading.Event()
        self.events = SimpleQueue()
        self.thread = None
        self.preview = None
        self.state = "idle"
        self.message = "Select a capture or an existing COLMAP folder."
        self.dataset = self.job = self.output = None
        self.generation = None
        self.auto_generation = self.project = self.saved_uuid = None
        self.source_name = ""
        self.lens_action = ""
        self.history = deque(maxlen=6)
        self.reconstruction_summary = {}
        self.started = self.finished = None
        self._import_started = self.import_seconds = None
        self.views = self.section = self.batch = ""
        self.cache_hits = 0
        self.iteration = self.iterations = self.splats = self.train_seconds = 0

    @property
    def busy(self):
        return self.state in ("working", "opening", "loading", "saving", "listing") or self.state in TRAINING_STATES

    @property
    def preparation_seconds(self):
        if self.started is not None and self.finished is not None:
            return self.finished - self.started
        return None

    @property
    def total_seconds(self):
        # Count only the successful import and exclude time spent reviewing the scene.
        preparation = self.preparation_seconds
        if self.state == "done" and preparation is not None and self.import_seconds is not None:
            return preparation + self.import_seconds + self.train_seconds
        return None

    def prepare(self, host, mode, source, workspace, engine, fps, limit, *, checkpoint="",
                acknowledged=False, avoid_seams=False, start=0, end=0, enhancement="none",
                slam=None, preview=False, review=False):
        if self.busy or host.is_training_active():
            raise RuntimeError("Finish the current operation first.")
        if preview:
            require_empty_project(host)
            # Check before a long projection, and again at handoff.
            available_controller()
        worker = resolve_worker(host, engine) if mode != "dataset" and engine.startswith(PREFIX) else None
        self.cancel.clear()
        self.dataset = self.job = self.output = self.generation = None
        self.project = self.saved_uuid = None
        self.source_name = Path(source).name[:40] if mode != "dataset" else ""
        self.auto_generation = host.get_scene_generation() if self.source_name and empty_project(host) else None
        self.history.clear()
        self.reconstruction_summary.clear()
        self.views = self.section = self.batch = ""
        self.cache_hits = 0
        self.iteration = self.iterations = self.splats = self.train_seconds = 0
        self.started, self.finished = time.monotonic(), None
        self._import_started = self.import_seconds = None
        self.state, self.message = "working", "Starting"

        def work():
            def status(text):
                self.events.put(("progress", (time.monotonic(), str(text))))
            try:
                result = reconstruct(mode, source, workspace, engine, fps, limit,
                                     self.cancel, status, provider=worker, checkpoint=checkpoint,
                                     acknowledged=acknowledged, avoid_seams=avoid_seams, start=start, end=end,
                                     enhancement=enhancement, slam=slam, preview=preview)
                if preview:
                    self.events.put(("preview", (result, slam or SlamOptions(), review)))
                else:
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
        available_controller()
        if not open_capture(str(path), auto_start=True):
            raise RuntimeError("Studio Capture could not open the recording.")
        self.state, self.dataset = "idle", None
        self.message = "Follow tracking and export in Studio Capture."

    def load(self, host):
        if self.state != "prepared" or host.is_training_active():
            raise RuntimeError("Prepare a dataset and stop active training first.")
        started = time.monotonic()
        require_empty_project(host)
        validate_dataset(self.dataset)
        self.job.mkdir(parents=True, exist_ok=True)
        self.output = Path(tempfile.mkdtemp(prefix="training-", dir=self.job))
        self.saved_uuid = None
        self.project = (self.output / f"{self.source_name}-{self.job.name}.licht"
                        if self.source_name else None)
        # Model-derived seed points may have no feature tracks.
        host.load_file(str(self.dataset), is_dataset=True, min_track_length=0,
                       output_path=str(self.output))
        self._import_started, self.import_seconds = started, None
        self.since = time.monotonic()
        self.state, self.message = "loading", "Waiting for Studio to load the training images"

    def save_preview(self, host):
        self.state, self.message = "ready", "Check the cameras and points in the 3D view, then start training."
        if self.project is None:
            return
        try:
            if (not host.project_has_path() and not host.is_training_active()
                    and not self.project.exists() and not self.project.is_symlink()
                    and host.project_save_as(str(self.project), wait=False)):
                self.since = time.monotonic()
                self.state, self.message = "saving", "Saving the Studio project"
                return
        except (OSError, RuntimeError, ValueError):
            pass
        self.message = "Scene loaded. Use Save As to keep the project."
        self.project = None

    def list_project(self, host):
        """Register only the new .licht, using Studio's single-project drop handler."""
        path = str(self.project)
        try:
            if self.state == "saving":
                self.state, self.message = "listing", "Adding the project to Studio"
                self.since = time.monotonic()
                if not host.ui.is_panel_enabled("lfs.asset_manager"):
                    host.ui.set_panel_enabled("lfs.asset_manager", True)
            panel = host.ui.get_panel_object("lfs.asset_manager")
            # A lazily mounted Projects panel loads its catalog asynchronously.
            entry = panel and panel.catalog_entry_for_path(path)
            if not entry:
                if panel and panel.native_file_drop(path):
                    entry = panel.catalog_entry_for_path(path)
                elif time.monotonic() - self.since < 10:
                    return
            if entry:
                self.state, self.message = "ready", "Check the cameras and points in the 3D view, then start training."
                return
        except (AttributeError, OSError, RuntimeError, ValueError):
            pass
        self.state, self.message = "ready", "Project saved. Drag the .licht file into Projects to list it."

    def matches(self, host):
        if not host.has_trainer():
            return False
        params = host.dataset_params()
        if (Path(params.data_path).resolve() != self.dataset
                or Path(params.output_path).resolve() != self.output):
            return False
        # Editing the iteration schedule also bumps Studio's scene generation.
        # Once saved, the master project has a stable identity across such edits.
        if self.saved_uuid:
            return (host.project_uuid() == self.saved_uuid
                    and Path(host.project_path() or "").resolve() == self.project)
        return self.generation == host.get_scene_generation()

    def require_ready(self, host):
        if (self.state != "ready" or not self.matches(host) or host.is_training_active()
                or host.trainer_state().lower() != "ready"):
            raise RuntimeError("The imported dataset is no longer ready.")

    def enable_undistort(self, host):
        """An explicit settings change. The user still starts training separately."""
        self.require_ready(host)
        if required_lens_action(host) != "undistort":
            raise RuntimeError("Use the Studio training panel to resolve camera distortion.")
        params = host.optimization_params()
        params.undistort = True
        try:
            params.reconcile_auto_schedule()
        except (RuntimeError, ValueError):
            params.undistort = False
            raise
        self.lens_action = ""
        self.message = "Undistort enabled. Review the training settings."

    def train(self, host):
        self.require_ready(host)
        if host.training_start_overwrite_conflict() is not None:
            raise RuntimeError("Resolve the output conflict in Studio before training.")
        params = host.optimization_params()
        if params is not None and params.has_params():
            error = params.validate()
            if error:
                raise RuntimeError(f"Check the Studio training settings. {error}")
        if required_lens_action(host):
            raise RuntimeError("Use the Studio training panel to resolve camera distortion.")
        self.since = time.monotonic()
        host.start_training()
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
                elif title == "GPU":
                    self.reconstruction_summary[title] = detail.partition(" · ")[0]
                elif title == "Reusing batch":
                    # Count each read even when one UI tick processes multiple batches.
                    self.cache_hits += 1
                elif title == "Processing section":
                    self.section = detail.partition(" · ")[0]
                elif title == "Retrying smaller batches":
                    self.section = self.batch = ""
                elif title == "Retrying alignment":
                    # A denser retry can use a different number of windows per section.
                    self.batch = None
                elif title in ("LoopMap batch", "VGGT-Omega batch") and self.batch is not None:
                    self.batch = detail.partition(" · ")[0]
                elif title in ("Tracked frames", "Exported views", "Some clips have no exported views",
                               "Faces aligned", "Poses refined", "Kept original face poses", "Kept original poses",
                               "LoopMap points added", "LoopMap skipped", "RoMa extra points"):
                    self.reconstruction_summary[title] = detail
                if self.history and self.history[-1][1] == title:
                    self.history.pop()
                self.history.append((int(when - self.started), title, detail))
                self.message = text
                continue
            self.finished = time.monotonic()
            if event == "preview" and not self.cancel.is_set():
                (capture, self.job), options, review = data
                try:
                    self.check_preview(host)
                    self.preview = Preview(capture, self.job, options, review)
                    self.state, self.message = "opening", "Opening capture"
                except (AttributeError, ImportError, OSError, ValueError, RuntimeError) as exc:
                    self.state, self.message = "idle", str(exc)
            elif event == "prepared" and not self.cancel.is_set():
                self.dataset, self.job = data
                self.state, self.message = "prepared", "COLMAP dataset prepared. Import into an empty project."
                if self.auto_generation is not None and self.auto_generation == host.get_scene_generation():
                    try:
                        self.load(host)
                    except (OSError, ValueError, RuntimeError) as exc:
                        self.message = str(exc)
            else:
                self.state, self.message = "idle", "Cancelled" if self.cancel.is_set() else data
        if self.state == "opening":
            try:
                self.check_preview(host)
                if not self.preview.advance():
                    return
                self.state, self.message = "idle", "Follow tracking and export in Studio Capture."
            except (AttributeError, OSError, ValueError, RuntimeError) as exc:
                self.state, self.message = "idle", str(exc)
            self.preview = None
        elif self.state == "loading":
            self.generation = host.get_scene_generation()
            if host.trainer_state().lower() == "ready" and self.matches(host):
                self.save_preview(host)
            elif host.trainer_state().lower() == "error" or time.monotonic() - self.since > 180:
                self.state, self.message = "prepared", "Import incomplete. Check the Studio log and scene."
        elif self.state == "saving":
            write = host.project_poll_write()
            if not self.matches(host):
                self.state, self.message = "prepared", "The scene or output changed. Import again to train."
            elif write["running"] and time.monotonic() - self.since < 180:
                return
            elif (write["running"] or write["error"] or not write["path"]
                  or Path(write["path"]).resolve() != self.project or not self.project.is_file()):
                self.state, self.message = "ready", "Scene loaded. Use Save As to keep the project."
                self.project = None
            else:
                self.saved_uuid = host.project_uuid()
                self.list_project(host)
        elif self.state == "listing":
            if self.matches(host):
                self.list_project(host)
            else:
                self.state, self.message = "prepared", "The scene or output changed. Import again to train."
        elif self.state == "ready" and not self.matches(host):
            self.state, self.message = "prepared", "The scene or output changed. Import again to train."
        elif self.state in TRAINING_STATES:
            self.tick_training(host)
        if self.state == "ready" and self._import_started is not None:
            self.import_seconds = time.monotonic() - self._import_started
            self._import_started = None
            # Studio switches to its Training tab after every import. Come back to show the next step.
            host.ui.set_main_panel_active_tab(PANEL_ID)
        elif self.state == "prepared":
            self._import_started = self.import_seconds = None
        self.lens_action = required_lens_action(host) if self.state == "ready" else ""

    def tick_training(self, host):
        stats = host.training_get_state()
        self.iteration, self.iterations = stats["iteration"], stats.get("max_iterations", 0)
        self.splats = stats.get("num_gaussians", 0)
        trainer = host.trainer_state().lower()
        # A normal save also goes through Stopping, when is_training_active() is already false.
        if trainer == "stopping" or host.trainer_saving_model():
            self.state, self.message = "finishing", "Waiting for Studio to finish."
        elif trainer == "paused":
            self.state, self.message = "paused", "Paused. Resume or stop in Studio."
        elif trainer in ("running", "starting"):
            self.state, self.message = "training", "Use Studio to pause or stop."
        elif self.state == "starting" and trainer in ("idle", "ready") and time.monotonic() - self.since <= 8:
            return
        elif trainer == "ready":
            self.state, self.message = "ready", "Training has not started. Check Studio for prompts."
        else:
            reason = host.finish_reason() if trainer == "finished" else trainer
            self.state = "done"
            self.train_seconds = time.monotonic() - self.since
            self.message = {"completed": "Training complete", "stopped": "Training stopped",
                            "error": "Training failed"}.get(reason, "Training ended")

    def check_preview(self, host):
        if self.cancel.is_set():
            raise RuntimeError("Cancelled")
        if self.auto_generation != host.get_scene_generation() or host.is_training_active():
            raise RuntimeError("The scene changed. Preview stopped.")
        require_empty_project(host)

    def close(self):
        self.cancel.set()
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=0.5)
