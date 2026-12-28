# SPDX-License-Identifier: GPL-3.0-or-later
"""Capture source selection, import and training controls."""

from pathlib import Path
import time

import lichtfeld as lf

from ..bridge import MODES
from ..models import ENGINES, VIEWS, frame_limit, image_edge
from ..providers import engines
from ..reconstruction import adjacent_workspace
from ..slam import SlamOptions
from .camera_controls import CameraControls
from .localization import translator
from .summary import activity, empty_summary, summary


SOURCES = MODES + ("dataset", "videos", "camera")
EXPORT_RATES = (0.1, 0.2, 0.5, 1, 2, 3, 4, 5, 10, 20, 30)

# Progress is measured by milestones. GPU runtimes do not expose a reliable ETA.
STEPS = (
    "Checking source", "Verifying local model weights", "Preparing capture groups",
    "Starting local worker", "Preparing model images", "Loading model on GPU",
    "Predicting cameras and depth locally", "Exporting COLMAP dataset", "Validating COLMAP dataset",
)


class CapturePanel(lf.ui.Panel):
    id = "lichtfeld_capture_bridge.panel"
    label = "Capture Bridge"
    space = lf.ui.PanelSpace.MAIN_PANEL_TAB
    order = 210
    template = str(Path(__file__).with_suffix(".rml").resolve())
    update_policy = "interval"
    update_interval_ms = 250

    def __init__(self):
        self._handle = None
        self._header = empty_summary()
        self._activity = []
        self._pending = self._scroll = self._last_stage = None
        self._actions = {}
        self.mode = 0
        self.engine = "loopmap"
        self.engines_by_mode = {}
        self.engine_label = "LoopMap"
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
        self.trim = False
        self.slam_start, self.slam_end = 0, 0
        self.slam_fps, self.slam_width, self.video_width = 30, 0, 0
        self.select_frames, self.sharpness, self.overlap = True, 80, 70
        self.ignore_sky, self.dense = True, False
        self.target, self.target_frames, self.rate_index = 0, 250, EXPORT_RATES.index(2)
        self.live = CameraControls()

    def on_bind_model(self, ctx):
        model = ctx.create_data_model("capture_bridge_progress")
        if model is not None:
            for key in self._header:
                model.bind_func(key, lambda key=key: self._header[key])
            model.bind_record_list("events")
            model.bind_event("submit", self.submit)
            self._activity = []
            self._handle = model.get_handle()

    def on_mount(self, doc):
        # A redraw alone may reuse Studio's retained surface while the mouse is idle.
        if self._handle is None:
            self.on_bind_model(doc)
        self._scroll = doc.query_selector("#content-wrap")
        self._next_refresh = 0
        self._was_busy = False
        self._callback = self.refresh_progress
        lf.ui.add_tick_callback(self._callback)

    def on_unmount(self, doc):
        lf.ui.remove_tick_callback(self._callback)
        self.live.release_frame()
        self._handle = self._scroll = self._pending = None
        doc.remove_data_model("capture_bridge_progress")

    def refresh_progress(self):
        from .. import flow

        if flow is None or not self._handle:
            return
        busy = flow.busy or self.live.scanning
        if (busy and time.monotonic() >= self._next_refresh) or (self._was_busy and not busy):
            self._next_refresh = time.monotonic() + self.update_interval_ms / 1000
            self._handle.request_update()
            lf.ui.request_redraw()
        self._was_busy = busy

    def submit(self, handle, event, args):
        # Consume a click on the next draw, after Studio has committed edited fields.
        if not args or not self._header["show_actions"]:
            return
        self._pending = str(args[0])
        handle.request_update()
        lf.ui.request_redraw()

    def draw(self, ui):
        from .. import flow

        if flow is None:
            return
        language = lf.ui.get_current_language()
        tr = translator(language)
        # Studio retains widgets by row. Rebuild the rows when their meaning changes.
        layout_id = (language, self.mode, self.engine, Path(self.source).suffix.lower(),
                     self.avoid_seams, self.enhancement, self.select_frames, self.trim, flow.state,
                     self.live.layout(flow.recording))
        ui.push_id(str(layout_id))
        self._actions = {}
        try:
            self.draw_workflow(ui, flow, tr)
            self.update_summary(flow, tr)
        finally:
            self._pending = None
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

    def result(self, ui, flow, tr):
        if flow.state != "done":
            ui.text_wrapped(tr(flow.message))
        if flow.state == "prepared" and ui.button_styled(tr("Import dataset"), "primary", (-1, 0)):
            flow.load(lf)
            return False
        if flow.state == "ready" and ui.button_styled(tr("Start training"), "primary", (-1, 0)):
            flow.train(lf)
            return False
        if flow.dataset and ui.collapsing_header(tr("Files")):
            ui.text_wrapped(str(flow.dataset))
            if ui.button(tr("Copy dataset path")):
                lf.ui.set_clipboard_text(str(flow.dataset))
            if flow.project and flow.state != "prepared":
                ui.text_wrapped(str(flow.project))
        if ui.button_styled(tr("New reconstruction"), "secondary", (-1, 0)):
            flow.state, flow.dataset, flow.message = "idle", None, "Source or settings changed."
            flow.history.clear()
            return True
        return False

    def plan(self, tr):
        mode = SOURCES[self.mode]
        if mode == "dataset":
            return tr("Open an existing COLMAP folder.")
        if mode == "camera":
            return self.live.plan(tr)
        if self.engine == "studio":
            if mode == "videos":
                return tr("Overlapping perspective clips")
            if mode == "photos":
                return tr("Ordered photos")
            if self.source.lower().endswith(".insv"):
                return tr("Original lens calibration")
            if mode == "panorama" or (mode == "spherical" and self.source.lower().endswith(".360")):
                rate = f"{self.fps} fps"
                size = ("2K", "4K")[self.slam_width]
            else:
                rate = f"SLAM {self.slam_fps} fps"
                size = (tr("Original"), "2K", "4K")[self.video_width] if mode == "spherical" else ""
            span = tr("Full video")
            if mode == "panorama":
                span = tr("All photos")
            elif self.trim and (self.slam_start < 0 or (self.slam_end and self.slam_end <= self.slam_start)):
                span = tr("Check time range")
            elif self.trim and self.slam_end:
                span = f"{self.slam_start}–{self.slam_end} s"
            elif self.trim and self.slam_start:
                span = tr("From {n} s").format(n=self.slam_start)
            target = ""
            if self.select_frames and self.target == 1:
                target = tr("{n} keyframes").format(n=self.target_frames)
            elif self.select_frames and self.target == 2:
                target = tr("Export {rate} fps").format(rate=EXPORT_RATES[self.rate_index])
            return " · ".join(filter(None, (span, size, rate, target)))
        if self.engine not in ENGINES:
            return tr("Custom model")
        if mode in ("panorama", "spherical"):
            layout = "lens" if self.avoid_seams and self.source.lower().endswith(".360") else "cube"
            groups = self.caps.get((self.engine, layout), frame_limit(layout, None, self.engine))
            return tr("Up to {n} views · {size} px").format(n=groups*VIEWS[layout],
                                                            size=image_edge(groups*VIEWS[layout]))
        limit = self.caps.get((self.engine, mode))
        scope = tr("All photos") if mode == "photos" else tr("All sampled frames")
        if limit:
            scope = tr("First {n} frames").format(n=limit)
        return scope + " · " + (tr("Automatic batching") if mode == "photos" else f"{self.model_fps} fps")

    def update_summary(self, flow, tr):
        engine = "COLMAP" if SOURCES[self.mode] == "dataset" else self.engine_label
        step = self.model_step(flow.message.partition(" · ")[0]) if flow.state == "working" else None
        name = self.live.name if SOURCES[self.mode] == "camera" else Path(self.source).name
        values = summary(flow, tr, name, engine, self.plan(tr), step)
        if flow.state == "idle":
            values.update(self._actions)
        if self._scroll and self._last_stage != flow.state:
            self._last_stage = flow.state
            self._scroll.scroll_top = 0
        for key, value in values.items():
            if self._header[key] != value:
                self._header[key] = value
                if self._handle:
                    self._handle.dirty(key)

        rows = activity(flow, tr)
        if self._activity != rows:
            self._activity = rows
            if self._handle:
                self._handle.update_record_list("events", rows)

    def model_step(self, title):
        if self.engine in ENGINES and SOURCES[self.mode] in MODES + ("camera",):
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
                return number, len(STEPS)
        return None

    def settings(self):
        return (self.mode, self.engine, self.source, self.workspace, self.custom_workspace, self.enhancement,
                self.fps, self.limit, self.start, self.model_fps,
                self.slam_start, self.slam_end, self.slam_fps, self.slam_width, self.video_width,
                self.trim, self.select_frames, self.sharpness, self.overlap, self.ignore_sky, self.dense,
                self.target, self.target_frames, self.rate_index,
                self.live.settings(), self.avoid_seams, self.confirmed.get(self.engine, False),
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
        return limit

    def slam_settings(self, ui, mode, tr):
        max2 = mode == "spherical" and self.source.lower().endswith(".360")
        insv = mode == "spherical" and self.source.lower().endswith(".insv")
        panorama = mode == "panorama" or (mode == "spherical" and not insv)
        if mode == "videos":
            ui.text_wrapped(tr("Use a folder of overlapping perspective videos. Review missing clips in Studio Capture."))
        if mode == "photos":
            return 0, SlamOptions(select=False)
        start = end = width = 0
        if mode in ("video", "spherical") and not insv:
            _, selected = ui.combo(tr("Range"), int(self.trim), [tr("Full video"), tr("Time range")])
            self.trim = bool(selected)
            if self.trim:
                _, self.slam_start = ui.input_int(tr("Start (s)"), self.slam_start)
                _, self.slam_end = ui.input_int(tr("End (s)"), self.slam_end)
                start, end = self.slam_start, self.slam_end
                if not end:
                    ui.text_disabled(tr("0 runs to the end of the video."))
        if mode == "panorama" or max2:
            label = tr("Playback FPS") if mode == "panorama" else tr("Sample FPS")
            _, self.fps = ui.slider_int(label, self.fps, 1, 30)
            if ui.is_item_hovered():
                ui.set_tooltip(tr("Keep every photo and set the speed of the sequence.") if mode == "panorama"
                               else tr("Sample the recording before tracking. Higher rates take longer."))
            _, self.slam_width = ui.combo(tr("Panorama size"), self.slam_width,
                                          ["2K · 2048 × 1024", "4K · 4096 × 2048"])
            width = (2048, 4096)[self.slam_width]
        elif panorama:
            _, self.video_width = ui.combo(tr("Size limit"), self.video_width,
                                           [tr("Original"), "2K · 2048 × 1024", "4K · 4096 × 2048"])
            width = (0, 2048, 4096)[self.video_width]
        _, self.select_frames = ui.checkbox(tr("Smart keyframes"), self.select_frames)
        if ui.is_item_hovered():
            ui.set_tooltip(tr("Prefer sharp, distinct views when exporting the training dataset."))
        if ui.collapsing_header(tr("SLAM settings")):
            _, self.slam_fps = ui.slider_int(tr("SLAM FPS"), self.slam_fps, 1, 60)
            if ui.is_item_hovered():
                ui.set_tooltip(tr("Tracking speed is capped by the available frames per second."))
            if self.select_frames:
                _, self.sharpness = ui.slider_int(tr("Sharpness (%)"), self.sharpness, 0, 100)
                _, self.overlap = ui.slider_int(tr("Max overlap (%)"), self.overlap, 20, 100)
                _, self.target = ui.combo(tr("Export target"), self.target,
                                          [tr("Automatic"), tr("Keyframe count"), tr("Export FPS")])
                if self.target == 1:
                    _, count = ui.input_int(tr("Keyframes"), self.target_frames)
                    self.target_frames = max(2, count)
                    if panorama:
                        ui.text_disabled(tr("Six training views per keyframe."))
                elif self.target == 2:
                    _, self.rate_index = ui.combo(tr("Export FPS"), self.rate_index,
                                                  [str(rate) for rate in EXPORT_RATES])
            _, self.ignore_sky = ui.checkbox(tr("Ignore sky"), self.ignore_sky)
            if not panorama:
                _, self.dense = ui.checkbox(tr("Dense depth"), self.dense)
        return start, SlamOptions(end=end, width=width, fps=self.slam_fps, select=self.select_frames,
                                  sharpness=self.sharpness, overlap=self.overlap,
                                  target_frames=self.target_frames if self.select_frames and self.target == 1 else 0,
                                  export_fps=EXPORT_RATES[self.rate_index] if self.select_frames and self.target == 2 else 0,
                                  ignore_sky=self.ignore_sky, dense=self.dense and not panorama)

    @staticmethod
    def path_field(ui, tr, label, value, folder=False):
        # Studio's path_input fixes the button text to English. Retain native
        # dialogs while making the visible action and the full path accessible.
        _, value = ui.input_text(label, value)
        if value and ui.is_item_hovered():
            ui.set_tooltip(value)
        ui.same_line()
        if ui.small_button(tr("Browse") + "##" + label):
            selected = (lf.ui.open_folder_dialog(tr("Select folder"), value) if folder
                        else lf.ui.open_file_dialog(value))
            return selected or value
        return value

    def source_fields(self, ui, tr):
        previous_mode = self.mode
        _, self.mode = ui.combo(tr("Source"), self.mode,
            [tr("Photos"), tr("Video"), tr("360 photos"), tr("360 video"), tr("COLMAP dataset"),
             tr("Video folder"), tr("Live camera")])
        mode = SOURCES[self.mode]
        if previous_mode != self.mode:
            self.engines_by_mode[previous_mode] = self.engine
            self.engine = self.engines_by_mode.get(self.mode, "loopmap" if mode in ("photos", "video") else "studio")
            self.source = ""
            self.enhancement = "none"
            self.trim = False
        folder = mode in ("photos", "panorama", "dataset", "videos")
        self.source = (self.live.fields(ui, tr) if mode == "camera" else
                       self.path_field(ui, tr, tr("Folder") if folder else tr("File"), self.source, folder))
        if mode == "dataset":
            return mode
        choices = engines(lf)
        if mode == "videos":
            choices = {"studio": choices["studio"]}
        if self.engine not in choices:
            self.engine = "studio"
        keys = list(choices)
        if len(keys) > 1:
            _, selected = ui.combo(tr("Engine"), keys.index(self.engine), list(choices.values()))
            self.engine = keys[selected]
        self.engine_label = choices[self.engine]
        use_model = self.engine != "studio"
        ui.separator()
        if mode == "panorama" and not self.source:
            ui.text_wrapped(tr("Select a sequence of upright, stitched 2:1 photos."))
        if mode == "spherical":
            if not self.source:
                ui.text_wrapped(tr("Choose stitched 2:1 video, MAX2 .360 or experimental INSV with Studio SLAM."))
            if self.source.lower().endswith(".360") and use_model and self.engine not in ENGINES:
                ui.text_wrapped(tr("MAX2 uses the first frames up to the limit. Check seams and available disk space."))
        return mode

    def model_settings(self, ui, mode, tr):
        ui.text_wrapped(tr("Authorized local weights required. Noncommercial research only."))
        _, self.confirmed[self.engine] = ui.checkbox(
            tr("Research use"), self.confirmed.get(self.engine, False))
        self.checkpoints[self.engine] = self.path_field(
            ui, tr, tr("Checkpoint"), self.checkpoints.get(self.engine, ""))
        options = {"none": tr("Off"), "roma": tr("RoMa v2 seeds")}
        if mode in ("photos", "video", "camera"):
            options["refine"] = tr("Pose refinement")
        _, option = ui.combo(tr("Enhancement"), list(options).index(self.enhancement),
                             list(options.values()))
        self.enhancement = list(options)[option]
        if self.enhancement == "refine":
            ui.text_wrapped(tr("Rebuilds SfM points from 3+ overlapping views of one lens."))
        elif self.enhancement == "roma":
            ui.text_wrapped(tr("Experimental. Adds verified points and keeps camera poses fixed."))
        lens = False
        max2 = self.source.lower().endswith(".360")
        if mode == "spherical" and max2:
            _, self.avoid_seams = ui.checkbox(tr("Avoid MAX2 seams"), self.avoid_seams)
            lens = self.avoid_seams
            if lens:
                ui.text_wrapped(tr("Eight lens views omit parts of the sphere, including the ground."))
        fps, start = self.model_fps, 0
        if mode in ("video", "spherical"):
            _, self.start = ui.input_int(tr("Start (s)"), self.start)
            start = self.start
        if mode in ("video", "spherical", "camera"):
            _, self.model_fps = ui.slider_int(tr("Sample FPS"), self.model_fps, 1, 30)
            fps = self.model_fps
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
        if mode in ("video", "spherical") and limit is not None:
            end = start + (limit - 1) / fps
            ui.text_wrapped(tr("Requested span {start}–{end:.1f} s").format(start=start, end=end))
        return start, fps, limit, lens

    def workspace_fields(self, ui, tr):
        if SOURCES[self.mode] == "camera":
            # There is no source folder to save beside.
            self.workspace = self.path_field(ui, tr, tr("Workspace"), self.workspace, True)
            return
        _, self.custom_workspace = ui.checkbox(tr("Custom output"), self.custom_workspace)
        if self.custom_workspace:
            self.workspace = self.path_field(ui, tr, tr("Workspace"), self.workspace, True)
        else:
            folder = None
            try:
                folder = adjacent_workspace(self.source) if self.source.strip() else None
                target = folder.name if folder else tr("Beside the source")
            except (ValueError, RuntimeError):
                target = tr("Choose a source.")
            ui.text_wrapped(tr("Output") + "  ·  " + target)
            if folder and ui.is_item_hovered():
                ui.set_tooltip(str(folder))

    def controls(self, ui, flow, tr):
        if flow.busy:
            self.live.recording(ui, flow, tr)
            if (flow.state in ("working", "opening") and not flow.cancel.is_set()
                    and ui.button_styled(tr("Cancel reconstruction"), "secondary", (-1, 0))):
                flow.cancel.set()
            return
        if flow.state in ("prepared", "ready", "done") and not self.result(ui, flow, tr):
            return
        if saved := self.live.saved(ui, flow, tr):
            self.mode, self.source = SOURCES.index("video"), saved
        previous = self.settings()
        mode = self.source_fields(ui, tr)
        limit, fps, start, slam, lens = None, self.fps, 0, None, False
        if mode != "dataset":
            if self.engine == "studio":
                start, slam = self.slam_settings(ui, mode, tr)
                fps = self.fps
            elif self.engine in ENGINES:
                start, fps, limit, lens = self.model_settings(ui, mode, tr)
            else:
                if mode in ("video", "spherical", "panorama", "camera"):
                    _, self.fps = ui.slider_int(tr("Sample FPS"), self.fps, 1, 30)
                    fps = self.fps
                _, self.limit = ui.slider_int(tr("Frame limit"), self.limit, 2, 600)
                limit = self.limit
        self.workspace_fields(ui, tr)
        if previous != self.settings():
            flow.state, flow.dataset, flow.message = "idle", None, "Source or settings changed."
            flow.history.clear()
        self.actions(flow, tr, mode, start, fps, limit, lens, slam)

    def actions(self, flow, tr, mode, start, fps, limit, lens, slam):
        invalid = ""
        if mode == "video" and self.source.lower().endswith((".360", ".insv")):
            invalid = tr("Choose 360 video for this recording.")
        elif mode == "spherical" and self.source.lower().endswith(".insv") and not slam:
            invalid = tr("Choose Studio SLAM for INSV or use a stitched 2:1 video.")
        elif start < 0:
            invalid = tr("Start time must be a nonnegative whole number of seconds.")
        elif slam and slam.end and slam.end <= start:
            invalid = tr("Set End after Start or enter 0 for the full remaining video.")
        elif (self.custom_workspace or mode == "camera") and not self.workspace.strip():
            invalid = tr("Choose a directory for the workspace.")
        allowed = bool(self.source.strip()) and not invalid
        confirmed = mode == "dataset" or self.engine not in ENGINES or self.confirmed.get(self.engine, False)
        reason = tr("Confirm the research terms for the selected model.") if allowed and not confirmed else invalid
        interactive = slam is not None and mode != "photos"
        track = mode == "video" and slam is None
        self._actions = dict(
            show_actions=True, can_build=allowed and confirmed, can_open=allowed, reason=reason,
            show_preview=interactive, show_track=track,
            submit_label=tr("Check dataset") if mode == "dataset" else tr("Reconstruct"),
            interactive_label=tr("Interactive · Studio Capture"), preview_label=tr("Live tracking"),
            preview_hint=tr("Track during playback, then review and export in Studio Capture."),
            review_label=tr("Review masks"), review_hint=tr("Open the mask editor before tracking."),
            track_label=tr("Track video in Studio Capture"))
        camera = mode == "camera"
        if camera:
            self._actions.update(self.live.labels(tr))
        if not allowed or not self._pending:
            return
        if self._pending == "track" and track:
            flow.track_video(lf, self.source)
            return
        preview = interactive and self._pending in ("preview", "review")
        if preview or (self._pending == "build" and confirmed):
            flow.prepare(lf, mode, self.source, self.workspace if self.custom_workspace or camera else "",
                         self.engine, fps, limit,
                         checkpoint=self.checkpoints.get(self.engine, ""),
                         acknowledged=self.confirmed.get(self.engine, False), avoid_seams=lens, start=start,
                         enhancement=self.enhancement if self.engine in ENGINES else "none",
                         slam=slam, preview=preview, review=self._pending == "review",
                         recording=self.live.request() if camera else None)
