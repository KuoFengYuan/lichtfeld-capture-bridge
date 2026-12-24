# SPDX-License-Identifier: GPL-3.0-or-later
"""Capture source selection, import and training controls."""

import time

import lichtfeld as lf

from ..bridge import MODES
from ..models import ENGINES, VIEWS, frame_limit, image_edge
from ..providers import engines
from ..reconstruction import adjacent_workspace
from .localization import translator


# Progress is measured by milestones. GPU runtimes do not expose a reliable ETA.
STEPS = (
    "Checking source", "Verifying local model weights", "Preparing capture groups",
    "Starting local worker", "Preparing model images", "Loading model on GPU",
    "Predicting cameras and depth locally", "Exporting COLMAP dataset", "Validating COLMAP dataset",
)


def clock(seconds):
    minutes, seconds = divmod(int(seconds), 60)
    return f"{minutes:02d}:{seconds:02d}"


class CapturePanel(lf.ui.Panel):
    id = "lichtfeld_capture_bridge.panel"
    label = "Capture Bridge"
    space = lf.ui.PanelSpace.MAIN_PANEL_TAB
    order = 210
    update_policy = "interval"
    update_interval_ms = 250

    def __init__(self):
        self.mode = 0
        self.engine = "loopmap"
        self.enhancement = "none"
        self.checkpoints = {}
        self.confirmed = {}
        self.caps = {}
        self.avoid_seams = False
        self.source = ""
        self.workspace = ""
        self.custom_workspace = False
        self.fps, self.limit = 10, 180
        self.model_fps, self.start = 2, 0

    def on_mount(self, doc):
        # A redraw alone may reuse Studio's retained surface while the mouse is idle.
        self._handle = doc.create_data_model("capture_bridge_progress").get_handle()
        self._next_refresh = 0
        self._was_busy = False
        self._callback = self.refresh_progress
        lf.ui.add_tick_callback(self._callback)

    def on_unmount(self, doc):
        lf.ui.remove_tick_callback(self._callback)
        self._handle = None
        doc.remove_data_model("capture_bridge_progress")

    def refresh_progress(self):
        from .. import flow

        if flow is None or not self._handle:
            return
        if (flow.busy and time.monotonic() >= self._next_refresh) or (self._was_busy and not flow.busy):
            self._next_refresh = time.monotonic() + self.update_interval_ms / 1000
            self._handle.request_update()
            lf.ui.request_redraw()
        self._was_busy = flow.busy

    def draw(self, ui):
        from .. import flow

        if flow is None:
            return
        language = lf.ui.get_current_language()
        tr = translator(language)
        # Studio retains widgets by row. Rebuild the rows when their meaning changes.
        layout_id = (language, self.mode, self.engine, self.source.lower().endswith(".360"),
                     self.avoid_seams, self.custom_workspace, self.enhancement, flow.state)
        ui.push_id(str(layout_id))
        try:
            self.draw_workflow(ui, flow, tr)
        finally:
            ui.pop_id()

    def draw_workflow(self, ui, flow, tr):
        try:
            if flow.state == "ready":
                flow.tick(lf)
            self.controls(ui, flow, tr)
        except Exception as error:
            flow.message = str(error)
        if flow.busy:
            lf.ui.request_redraw(self.update_interval_ms / 1000)
        if flow.state == "working":
            self.progress(ui, flow, tr)
        else:
            ui.separator()
            ui.text_wrapped(tr(flow.message))
            if flow.finished is not None and flow.history:
                ui.text_wrapped(tr("Preparation {time}").format(time=clock(flow.finished - flow.started)))
            if flow.dataset:
                ui.text_wrapped(str(flow.dataset))
            if flow.state in ("ready", "done") and flow.project:
                ui.text_wrapped(str(flow.project))
            if flow.finished is not None and flow.history and flow.state in ("prepared", "idle", "ready"):
                self.recent(ui, flow, tr)

    def recent(self, ui, flow, tr):
        ui.heading(tr("Recent activity"))
        for seconds, title, detail in reversed(flow.history):
            suffix = " · " + tr(detail) if detail else ""
            ui.text_wrapped(f"{clock(seconds)}  {tr(title)}{suffix}")

    def progress(self, ui, flow, tr):
        elapsed = time.monotonic() - flow.started
        title, _, detail = flow.message.partition(" · ")
        ui.separator()
        if flow.cancel.is_set():
            ui.heading(tr("Cancelling"))
        else:
            dots = "." * (int(elapsed * 2) % 3 + 1)
            ui.heading(tr("Running") + dots)
        ui.text_wrapped(tr("Elapsed {time}").format(time=clock(elapsed)))
        if flow.views:
            ui.text_wrapped(tr("Views") + "  " + flow.views)
        if self.engine in ENGINES and self.mode < len(MODES):
            step = title
            if title == "GPU":
                step = STEPS[5]
            elif title in ("LoopMap refinement", "VGGT-Omega inference", "LoopMap batch", "VGGT-Omega batch",
                           "Aligning batches", "Retrying smaller batches", "Processing section",
                           "Reusing batch", "Retrying alignment", "Checking image overlap"):
                step = STEPS[6]
            elif title == "Saved images and depth maps":
                step = STEPS[7]
            elif title in ("Preparing the pose prior", "Preparing high-resolution photos",
                           "Refining poses and triangulating points",
                           "Extracting features", "Selecting overlapping views", "Matching features",
                           "Merging point clouds", "Checking feature support", "Loading RoMa v2", "RoMa matching", "RoMa extra points"):
                step = STEPS[7]
            if step in STEPS:
                number = STEPS.index(step) + 1
                ui.progress_bar(number / len(STEPS), tr("Step {n} of {total}").format(n=number, total=len(STEPS)))
        ui.text_wrapped(tr(title) + (" · " + tr(detail) if detail and detail != flow.views else ""))
        self.recent(ui, flow, tr)

    def settings(self):
        return (self.mode, self.engine, self.source, self.workspace, self.custom_workspace, self.enhancement,
                self.fps, self.limit, self.start, self.model_fps,
                self.avoid_seams, self.confirmed.get(self.engine, False),
                self.checkpoints.get(self.engine, ""), self.caps.copy())

    def perspective_limit(self, ui, mode, tr):
        key = (self.engine, mode)
        limit = self.caps.get(key)
        if ui.collapsing_header(tr("Advanced")):
            _, selected = ui.combo(tr("Frame Limit"), int(limit is not None), [tr("All"), tr("Custom")])
            if selected:
                _, value = ui.input_int(tr("Max frames"), limit if limit is not None else 100)
                limit = self.caps[key] = max(2, value)
            else:
                self.caps.pop(key, None)
                limit = None
        if limit is None:
            ui.text_wrapped(tr("All photos") if mode == "photos" else tr("All sampled frames"))
        else:
            ui.text_wrapped(tr("First {n} frames").format(n=limit))
        ui.text_wrapped(tr("Batching · Automatic"))
        return limit

    def controls(self, ui, flow, tr):
        if flow.state == "working":
            ui.heading(tr("2. Reconstruction"))
            ui.text_wrapped(engines(lf).get(self.engine, self.engine))
            if not flow.cancel.is_set() and ui.button(tr("Cancel reconstruction")):
                flow.cancel.set()
            return
        if not flow.busy:
            ui.heading(tr("1. Capture"))
            previous = self.settings()
            limit, fps, start = self.limit, self.fps, 0
            lens = False
            _, self.mode = ui.combo(tr("Source"), self.mode,
                [tr("Photos"), tr("Video"), tr("360 photos"), tr("360 video"), tr("COLMAP dataset")])
            if previous[0] != self.mode:
                self.source = ""
                self.enhancement = "none"
            mode = (MODES + ("dataset",))[self.mode]
            folder = mode in ("photos", "panorama", "dataset")
            _, self.source = ui.path_input(tr("Folder") if folder else tr("File"), self.source, folder)
            _, self.custom_workspace = ui.checkbox(tr("Custom workspace"), self.custom_workspace)
            if self.custom_workspace:
                _, self.workspace = ui.path_input(tr("Workspace"), self.workspace, True)
            else:
                try:
                    target = str(adjacent_workspace(self.source)) if self.source.strip() else tr("Beside the source")
                except (ValueError, RuntimeError):
                    target = tr("Choose a source.")
                ui.text_wrapped(tr("Output") + "  " + target)
            ui.heading(tr("2. Reconstruction"))
            if mode != "dataset":
                choices = engines(lf)
                if self.engine not in choices:
                    self.engine = "studio"
                keys = list(choices)
                _, selected = ui.combo(tr("Engine"), keys.index(self.engine), list(choices.values()))
                self.engine = keys[selected]
                use_model = self.engine != "studio"
                if mode == "panorama":
                    ui.text_wrapped(tr("Select a sequence of upright, stitched 2:1 photos."))
                if mode == "spherical":
                    ui.text_wrapped(tr("Choose stitched 2:1 video, MAX2 .360 or experimental INSV with Studio SLAM."))
                    if self.source.lower().endswith(".360") and self.engine not in ENGINES:
                        ui.text_wrapped(tr("MAX2 uses the first frames up to the limit. Check seams and available disk space."))
                if self.engine in ENGINES:
                    ui.text_wrapped(tr("Authorized local weights required. Noncommercial research only."))
                    _, self.confirmed[self.engine] = ui.checkbox(
                        tr("Research use"), self.confirmed.get(self.engine, False))
                    _, self.checkpoints[self.engine] = ui.path_input(
                        tr("Checkpoint"), self.checkpoints.get(self.engine, ""), False)
                    options = {"none": tr("Off"), "roma": tr("RoMa v2 seeds")}
                    if mode in ("photos", "video"):
                        options["refine"] = tr("Pose refinement")
                    _, option = ui.combo(tr("Enhancement"), list(options).index(self.enhancement),
                                         list(options.values()))
                    self.enhancement = list(options)[option]
                    if self.enhancement == "refine":
                        ui.text_wrapped(tr("Rebuilds SfM points from 3+ overlapping views of one lens."))
                    elif self.enhancement == "roma":
                        ui.text_wrapped(tr("Experimental. Adds verified points and keeps camera poses fixed."))
                max2 = self.source.lower().endswith(".360")
                if self.engine in ENGINES and mode == "spherical" and max2:
                    _, self.avoid_seams = ui.checkbox(tr("Avoid MAX2 seams"), self.avoid_seams)
                    lens = self.avoid_seams
                    if lens:
                        ui.text_wrapped(tr("Eight lens views omit parts of the sphere, including the ground."))
                if self.engine in ENGINES and mode in ("video", "spherical"):
                    _, self.start = ui.input_int(tr("Start (s)"), self.start)
                    start = self.start
                    _, self.model_fps = ui.slider_int(tr("Sample FPS"), self.model_fps, 1, 30)
                    fps = self.model_fps
                elif ((use_model and mode in ("video", "spherical"))
                        or (mode == "panorama" and self.engine not in ENGINES) or max2):
                    _, self.fps = ui.slider_int(tr("Sample FPS"), self.fps, 1, 30)
                    fps = self.fps
                if self.engine in ENGINES:
                    layout = "perspective"
                    if mode in ("panorama", "spherical"):
                        layout = "lens" if lens else "cube"
                        if not lens:
                            ui.text_wrapped(tr("Six overlapping faces cover the sphere."))
                    if layout == "perspective":
                        limit = self.perspective_limit(ui, mode, tr)
                    else:
                        cap = frame_limit(layout, None, self.engine)
                        preference = (self.engine, layout)
                        _, limit = ui.slider_int(tr("Frame limit"), self.caps.get(preference, cap), 2, cap)
                        if limit != cap:
                            self.caps[preference] = limit
                        else:
                            self.caps.pop(preference, None)
                        count = limit * VIEWS[layout]
                        ui.text_wrapped(tr("Up to {n} views · {size} px").format(n=count, size=image_edge(count)))
                    if mode in ("video", "spherical") and limit is not None:
                        end = start + (limit - 1) / fps
                        ui.text_wrapped(tr("Requested span {start}–{end:.1f} s").format(start=start, end=end))
                elif use_model or max2:
                    _, self.limit = ui.slider_int(tr("Frame limit"), self.limit, 2, 600)
                    limit = self.limit
            if previous != self.settings():
                flow.state, flow.dataset, flow.message = "idle", None, "Source or settings changed."
                flow.history.clear()
            if ui.button(tr("Check dataset") if mode == "dataset" else tr("Reconstruct")):
                if self.custom_workspace and not self.workspace.strip():
                    raise ValueError("Choose a directory for the workspace.")
                flow.prepare(lf, mode, self.source, self.workspace if self.custom_workspace else "",
                             self.engine, fps, limit,
                             checkpoint=self.checkpoints.get(self.engine, ""),
                             acknowledged=self.confirmed.get(self.engine, False), avoid_seams=lens, start=start,
                             enhancement=self.enhancement if self.engine in ENGINES else "none")
            elif mode == "video" and ui.button(tr("Track video in Studio Capture")):
                flow.track_video(lf, self.source)
        if flow.state == "prepared":
            ui.heading(tr("3. Import"))
            if ui.button(tr("Import dataset")):
                flow.load(lf)
        if flow.state == "ready":
            ui.heading(tr("4. Gaussian splats"))
            if ui.button(tr("Start training")):
                flow.train(lf)
