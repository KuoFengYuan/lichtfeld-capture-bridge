# SPDX-License-Identifier: GPL-3.0-or-later
"""Capture source selection, import and training controls."""

from pathlib import Path
import time

import lichtfeld as lf

from ..bridge import DEFAULT_SAMPLE_FPS, MODES, VIDEOS, sample_rate
from ..models import ENGINES, VIEWS, default_limit, image_edge, missing_setup
from ..providers import engines
from ..reconstruction import adjacent_workspace
from ..slam import SlamOptions
from ..workflow import PANEL_ID, empty_project
from .estimate import CaptureEstimate, Sampling
from .localization import GUIDES, guide_url, translator
from .summary import activity, clock, empty_summary, summary


SOURCES = MODES + ("dataset", "videos")
EXPORT_RATES = (0.1, 0.2, 0.5, 1, 2, 3, 4, 5, 10, 20, 30)

# Progress is measured by milestones. GPU runtimes do not expose a reliable ETA.
MODEL_STEPS = (
    ("Checking source", "Checking panorama worker"),
    ("Verifying local model weights",),
    ("Preparing capture groups", "Sampling panoramas", "Sampling video frames"),
    ("Starting local worker",),
    ("Preparing model images",),
    ("Checking GPU memory", "GPU"),
    ("Loading model on GPU", "LoopMap refinement", "VGGT-Omega inference",
     "LoopMap batch", "VGGT-Omega batch", "Aligning batches", "Retrying smaller batches",
     "Processing section", "Reusing batch", "Retrying alignment", "Checking image overlap"),
    ("Exporting COLMAP dataset", "Saved images and depth maps", "Checking model output"),
)
ENHANCEMENT_STEPS = {
    "refine": (
        ("Preparing the pose prior", "Preparing high-resolution photos", "Preparing high-resolution faces"),
        ("Extracting features",),
        ("Selecting overlapping views", "Matching features"),
        ("Refining poses and triangulating points", "Triangulating points", "Refining poses"),
        ("Merging point clouds", "Checking refined poses", "Saving enhanced dataset"),
    ),
    "roma": (("Checking feature support", "Loading RoMa v2"), ("RoMa matching", "RoMa extra points")),
}
# Component, its name in the panel and its section in docs/setup.md.
SETUP = {
    "python": ("model environment", "install"),
    "loopmap": ("LoopMap weights", "install"),
    "omega": ("VGGT-Omega weights", "install"),
    "colmap": ("COLMAP", "install"),
    "refine": ("prior-pose-refine", "install"),
    "roma": ("RoMa v2", "enhancements"),
    "ffmpeg": ("FFmpeg", "install"),
}
FINAL_STEP = ("Validating COLMAP dataset", "Poses refined", "Kept original face poses", "Kept original poses")


class CapturePanel(lf.ui.Panel):
    id = PANEL_ID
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
        self._guide = ""
        self._setup = None, 0, ((), False)
        self.mode = 0
        self.engine = "loopmap"
        self.engines_by_mode = {}
        self.engine_label = "LoopMap"
        self.enhancement = "refine"
        self.panorama_method = "prior"
        self.add_depth = False
        self.checkpoints = {}
        self.confirmed = {}
        self.caps = {}
        self.avoid_seams = False
        self.source = ""
        self.workspace = ""
        self.custom_workspace = False
        self.fps, self.limit = 10, 180
        self.model_fps, self.start = DEFAULT_SAMPLE_FPS, 0
        self.video_range, self.end = 0, 0
        self.photo_range = 0
        self.estimate = CaptureEstimate()
        self._counts = None
        self.slam_fps, self.slam_width, self.video_width = 30, 0, 0
        self.select_frames, self.sharpness, self.overlap = True, 80, 70
        self.ignore_sky, self.dense = True, False
        self.target, self.target_frames, self.rate_index = 0, 250, EXPORT_RATES.index(2)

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
        self._handle = self._scroll = self._pending = None
        doc.remove_data_model("capture_bridge_progress")

    def refresh_progress(self):
        from .. import flow

        if flow is None or not self._handle:
            return
        estimated = flow.state == "idle" and self.estimate.advance()
        if estimated or (flow.busy and time.monotonic() >= self._next_refresh) or (self._was_busy and not flow.busy):
            self._next_refresh = time.monotonic() + self.update_interval_ms / 1000
            self._handle.request_update()
            lf.ui.request_redraw()
        self._was_busy = flow.busy

    def submit(self, handle, event, args):
        if not args or not self._header["show_actions"]:
            return
        if args[0] == "guide":
            if self._guide:  # The last draw may have finished the step while the button was still visible.
                lf.ui.open_url(guide_url(lf.ui.get_current_language(), self._guide))
            return
        # Consume a click on the next draw, after Studio has committed edited fields.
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
                     self.avoid_seams, self.enhancement, self.panorama_method, self.add_depth,
                     self.select_frames, self.video_range, self.photo_range,
                     self.custom_workspace, self.target, flow.state, flow.lens_action)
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
        if flow.busy or (flow.state == "idle" and self.estimate.waiting):
            lf.ui.request_redraw(self.update_interval_ms / 1000)

    def result(self, ui, flow, tr):
        if flow.state == "done":
            if flow.total_seconds is not None:
                imported = tr("Import {n} s").format(n=f"{flow.import_seconds:.1f}")
                ui.text_wrapped(f"{tr('Preparation')} {clock(flow.preparation_seconds)} · {imported}")
            if gpu := flow.reconstruction_summary.get("GPU"):
                ui.text_wrapped(tr("Worker GPU") + " · " + gpu)
            if flow.project and flow.message == "Training complete":
                ui.text_wrapped(tr("Explore the trained scene in the 3D view. Files shows the project location."))
        else:
            ui.text_wrapped(tr(flow.message))
        if flow.cache_hits:
            ui.text_wrapped(f"{tr('Cache hits')} · {flow.cache_hits:,}")
        if flow.state == "prepared" and ui.button_styled(tr("Import dataset"), "primary", (-1, 0)):
            flow.load(lf)
            return False
        if flow.state == "ready":
            if flow.lens_action == "undistort":
                ui.text_wrapped(tr("Studio can correct these cameras and update the training schedule."))
                if ui.button_styled(tr("Enable Undistort"), "primary", (-1, 0)):
                    flow.enable_undistort(lf)
                    return False
            elif flow.lens_action:
                ui.text_wrapped(tr("Use the Studio training panel to resolve camera distortion."))
            elif ui.button_styled(tr("Start training"), "primary", (-1, 0)):
                flow.train(lf)
                return False
        if flow.dataset and ui.collapsing_header(tr("Files")):
            ui.text_wrapped(str(flow.dataset))
            if ui.button(tr("Copy dataset path")):
                lf.ui.set_clipboard_text(str(flow.dataset))
            if (flow.job and flow.dataset != flow.job / "dataset" and flow.dataset.is_relative_to(flow.job)
                    and (flow.job / "dataset").is_dir()):
                if ui.button(tr("Copy original dataset path")):
                    lf.ui.set_clipboard_text(str(flow.job / "dataset"))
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
            span = tr("All photos") if mode == "panorama" else self.video_caption(tr)
            target = ""
            if self.select_frames and self.target == 1:
                target = tr("{n} keyframes").format(n=self.target_frames)
            elif self.select_frames and self.target == 2:
                target = tr("Export {rate} fps").format(rate=EXPORT_RATES[self.rate_index])
            extra = self.panorama_option(mode)
            method = ""
            if extra != "none":
                method = tr("Faces + LoopMap") if self.add_depth else tr("Face alignment")
                if extra.startswith("prior"):
                    method = tr("Poses + LoopMap") if self.add_depth else tr("Pose refinement")
            return " · ".join(filter(None, (span, size, rate, target, method)))
        if self.engine not in ENGINES:
            return tr("Custom model")
        video = mode in ("video", "spherical")
        limited = self.video_range == 2 if video else self.photo_range == 1
        if limited:
            layout = self.model_layout(mode)
            limit = self.caps.get((self.engine, layout if layout != "perspective" else mode),
                                  default_limit(layout, self.engine))
            if video and self.start:
                scope = tr("{n} frames from {start} s").format(n=limit, start=self.start)
            else:
                scope = (tr("First {n} frames") if video else tr("First {n} photos")).format(n=limit)
        elif video:
            scope = self.video_caption(tr)
        else:
            scope = tr("All photos")
        if video:
            scope += f" · {self.model_fps} fps"
        if self.enhancement == "refine":
            return scope + " · " + tr("Pose refinement")
        if self.enhancement == "roma":
            return scope + " · " + tr("RoMa v2 seeds")
        return scope if video else scope + " · " + tr("Automatic batching")

    def update_summary(self, flow, tr):
        engine = "COLMAP" if SOURCES[self.mode] == "dataset" else self.engine_label
        step = self.model_step(flow.message.partition(" · ")[0]) if flow.state == "working" else None
        values = summary(flow, tr, Path(self.source).name, engine, self.plan(tr), step)
        if flow.state == "idle":
            values.update(self._actions)
            if self._counts and not values["alert"]:
                groups, views, batches = self._counts
                if SOURCES[self.mode] in ("panorama", "spherical"):
                    values.update(key1=tr("Panoramas"), value1=f"{groups:,}")
                else:
                    values.update(key1=tr("Input edge"), value1=f"{image_edge(views)} px")
                values.update(key2=tr("Est. views"), value2=f"{views:,}",
                              key3=tr("Batches"), value3=f"≈{batches:,}")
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
        if self.engine not in ENGINES or self.mode >= len(MODES):
            return None
        steps = (*MODEL_STEPS, *ENHANCEMENT_STEPS.get(self.enhancement, ()), FINAL_STEP)
        for number, events in enumerate(steps, 1):
            if title in events:
                return number, len(steps)
        return None

    def settings(self):
        return (self.mode, self.engine, self.source, self.workspace, self.custom_workspace, self.enhancement,
                self.panorama_method, self.add_depth, self.confirmed.get("loopmap", False),
                self.checkpoints.get("loopmap", ""),
                self.fps, self.limit, self.start, self.model_fps, self.video_range, self.end, self.photo_range,
                self.slam_fps, self.slam_width, self.video_width,
                self.select_frames, self.sharpness, self.overlap, self.ignore_sky, self.dense,
                self.target, self.target_frames, self.rate_index,
                self.avoid_seams, self.confirmed.get(self.engine, False),
                self.checkpoints.get(self.engine, ""), self.caps.copy())

    def video_caption(self, tr):
        if self.video_range == 1:
            if self.start < 0 or (self.end and self.end <= self.start):
                return tr("Check time range")
            if self.end:
                return f"{self.start}–{self.end} s"
            if self.start:
                return tr("From {n} s").format(n=self.start)
        return tr("Full video")

    def video_scope(self, ui, tr, *, allow_limit):
        """Share the selected interval across engines. Frame limits stay local to the model."""
        choices = [tr("Full video"), tr("Time range")]
        if allow_limit:
            choices.append(tr("Frame limit"))
        current = self.video_range if self.video_range < len(choices) else 0
        _, selected = ui.combo(tr("Range"), current, choices)
        if selected != current:
            self.video_range = selected
        if not selected:
            return 0, 0
        _, self.start = ui.input_int(tr("Start (s)"), self.start)
        if selected == 2:
            return self.start, 0
        _, self.end = ui.input_int(tr("End (s)"), self.end)
        ui.text_disabled(tr("0 runs to the end of the video."))
        return self.start, self.end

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
            start, end = self.video_scope(ui, tr, allow_limit=False)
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
        if panorama:
            self.panorama_settings(ui, tr)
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

    def panorama_option(self, mode):
        if (self.engine != "studio" or mode not in ("panorama", "spherical")
                or (mode == "spherical" and self.source.lower().endswith(".insv"))
                or self.panorama_method == "none"):
            return "none"
        return self.panorama_method + ("_loopmap" if self.add_depth else "")

    def panorama_settings(self, ui, tr):
        methods = {"none": tr("Off"), "prior": tr("Pose refinement"), "rig": tr("Face alignment")}
        _, choice = ui.combo(tr("Enhancement"), list(methods).index(self.panorama_method),
                             list(methods.values()))
        if ui.is_item_hovered():
            ui.set_tooltip(tr("Applies to Reconstruct. Keeps the original SLAM export."))
        self.panorama_method = list(methods)[choice]
        if self.panorama_method == "none":
            self.add_depth = False
            return
        if self.panorama_method == "rig":
            ui.text_wrapped(tr("CPU · Align the six faces along the SLAM path."))
        else:
            ui.text_wrapped(tr("COLMAP · Refine with prior-pose-refine."))
        _, self.add_depth = ui.checkbox(tr("LoopMap points"), self.add_depth)
        if ui.is_item_hovered():
            ui.set_tooltip(tr("Add points supported by at least three panoramas. Requires CUDA."))
        if self.add_depth:
            self.model_access(ui, tr, "loopmap")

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
             tr("Video folder")])
        mode = SOURCES[self.mode]
        if previous_mode != self.mode:
            self.engines_by_mode[previous_mode] = self.engine
            self.engine = self.engines_by_mode.get(self.mode, "loopmap" if mode in ("photos", "video") else "studio")
            switch = {SOURCES[previous_mode], mode}
            if switch not in ({"photos", "panorama"}, {"video", "spherical"}):
                self.source = ""
            if switch != {"video", "spherical"}:
                self.video_range, self.start, self.end = 0, 0, 0
            self.photo_range = 0
            self.avoid_seams = False
            # Start every source with pose refinement, unless it was turned off.
            self.enhancement = "refine" if self.enhancement != "none" else "none"
            self.panorama_method = "prior" if self.panorama_method != "none" else "none"
            self.add_depth = False
        folder = mode in ("photos", "panorama", "dataset", "videos")
        self.source = self.path_field(ui, tr, tr("Folder") if folder else tr("File"), self.source, folder)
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
        if mode == "panorama":
            ui.text_wrapped(tr("Stitched 2:1 photos from any 360° camera, upright and in capture order."))
        if mode == "spherical":
            if not self.source:
                ui.text_wrapped(tr("A stitched 2:1 video from any 360° camera, or an original MAX2 .360."))
            if self.source.lower().endswith(".360") and use_model and self.engine not in ENGINES:
                ui.text_wrapped(tr("MAX2 uses the first frames up to the limit. Check seams and available disk space."))
        return mode

    def model_access(self, ui, tr, engine):
        ui.text_wrapped(tr("Use approved weights for noncommercial research only."))
        _, self.confirmed[engine] = ui.checkbox(tr("Research use"), self.confirmed.get(engine, False))
        self.checkpoints[engine] = self.path_field(ui, tr, tr("Checkpoint"), self.checkpoints.get(engine, ""))

    def model_layout(self, mode):
        if mode not in ("panorama", "spherical"):
            return "perspective"
        if mode == "spherical" and self.avoid_seams and self.source.lower().endswith(".360"):
            return "lens"
        return "cube"

    def model_scope(self, ui, mode, tr):
        """Use one range selector across all local models and media types."""
        video = mode in ("video", "spherical")
        start = end = 0
        if video:
            start, end = self.video_scope(ui, tr, allow_limit=True)
            _, self.model_fps = ui.slider_int(tr("Sample FPS"), self.model_fps, 1, 30)
            limited = self.video_range == 2
            if limited and ui.is_item_hovered():
                ui.set_tooltip(tr("Frame limit sets the count. FPS sets the spacing."))
        else:
            _, self.photo_range = ui.combo(tr("Range"), self.photo_range, [tr("All photos"), tr("Frame limit")])
            limited = self.photo_range == 1
        if mode == "spherical" and self.source.lower().endswith(".360"):
            _, self.avoid_seams = ui.checkbox(tr("Avoid seams"), self.avoid_seams)
            if ui.is_item_hovered():
                ui.set_tooltip(tr("Use eight views away from the MAX2 stitch lines."))
        layout = self.model_layout(mode)
        width = VIEWS[layout]
        limit = None
        if limited:
            key = self.engine, layout if width > 1 else mode
            current = self.caps.get(key, default_limit(layout, self.engine))
            _, value = ui.input_int(tr("Panoramas") if width > 1 else tr("Max frames"), current)
            limit = self.caps[key] = max(2, value)
        self.estimate.select(mode, self.source.strip() if not self.source.lower().endswith(".insv") else "")
        sampling = Sampling(self.model_fps, start, end, limit, layout == "lens")
        self._counts = self.estimate.counts(self.engine, sampling, width)
        if video and limit is not None and start >= 0:
            count = self._counts[0] if self._counts else limit
            rate = sample_rate(self.estimate.stream, self.model_fps)
            if count and rate > 0:
                span = (count - 1) / rate
                ui.text_wrapped(tr("Planned coverage · {span:.2f} s ({start}–{end:.2f} s)").format(
                    span=span, start=start, end=start + span))
            else:
                ui.text_wrapped(tr("No frames expected in this range."))
        if width > 1:
            self.panorama_plan(ui, layout, tr, limit)
        return sampling

    def panorama_plan(self, ui, layout, tr, limit):
        width = VIEWS[layout]
        if layout == "lens":
            ui.text_wrapped(tr("Eight lens views omit parts of the sphere, including the ground."))
        else:
            ui.text_wrapped(tr("Six overlapping faces cover the sphere."))
        views = self._counts[1] if self._counts else (limit or default_limit(layout, self.engine)) * width
        capacity = self.estimate.batch_size(self.engine, views, width)
        if limit is not None:
            # Keep the same rows while the background probe completes.
            ui.text_wrapped(tr("Model input · {n} × {faces} = {views} views").format(
                n=f"{views // width:,}", faces=width, views=f"{views:,}"))
        ui.text_wrapped(tr("Automatic batching · Up to {n} views per batch.").format(n=capacity))
        if ui.is_item_hovered():
            ui.set_tooltip(tr("Overlap and free GPU memory affect the batch count."))

    def model_settings(self, ui, mode, tr):
        scope = self.model_scope(ui, mode, tr)
        options = {"none": tr("Off"), "refine": tr("Pose refinement"), "roma": tr("RoMa v2 seeds")}
        _, option = ui.combo(tr("Enhancement"), list(options).index(self.enhancement), list(options.values()))
        self.enhancement = list(options)[option]
        if self.enhancement == "refine":
            if mode in ("panorama", "spherical"):
                ui.text_wrapped(tr("Use 3+ overlapping panoramas with prior-pose-refine."))
            else:
                ui.text_wrapped(tr("Use 3+ overlapping views from one lens."))
        elif self.enhancement == "none":
            ui.text_wrapped(tr("Pose refinement usually gives sharper training results."))
        elif self.enhancement == "roma":
            ui.text_wrapped(tr("Experimental. Adds verified points and keeps camera poses fixed."))
        self.model_access(ui, tr, self.engine)
        return scope

    def workspace_fields(self, ui, tr):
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
            if (flow.state in ("working", "opening") and not flow.cancel.is_set()
                    and ui.button_styled(tr("Cancel reconstruction"), "secondary", (-1, 0))):
                flow.cancel.set()
            if flow.state == "working" and not flow.cancel.is_set():
                ui.text_wrapped(tr("Keep this empty project open. The result opens here automatically.")
                                if flow.auto_generation is not None else
                                tr("When this finishes, open an empty project and click Import dataset."))
            return
        if flow.state in ("prepared", "ready", "done") and not self.result(ui, flow, tr):
            return
        previous = self.settings()
        self._counts = None
        mode = self.source_fields(ui, tr)
        if mode == "dataset" or self.engine not in ENGINES:
            self.estimate.select("", "")
        sampling, slam = Sampling(self.fps), None
        if mode != "dataset":
            if self.engine == "studio":
                start, slam = self.slam_settings(ui, mode, tr)
                sampling = Sampling(self.fps, start=start)
            elif self.engine in ENGINES:
                sampling = self.model_settings(ui, mode, tr)
            else:
                if mode in ("video", "spherical", "panorama"):
                    _, self.fps = ui.slider_int(tr("Sample FPS"), self.fps, 1, 30)
                _, self.limit = ui.slider_int(tr("Frame limit"), self.limit, 2, 600)
                sampling = Sampling(self.fps, limit=self.limit)
        self.workspace_fields(ui, tr)
        if previous != self.settings():
            flow.state, flow.dataset, flow.message = "idle", None, "Source or settings changed."
            flow.history.clear()
        self.actions(flow, tr, mode, sampling, slam)

    def missing(self, mode, enhancement, model):
        """Look for the required components at most every two seconds, or when the job changes.

        Also tells whether the job could start with Enhancement off.
        """
        job = mode, self.engine, enhancement, self.checkpoints.get(model, ""), self.source.strip()
        previous, checked, result = self._setup
        if job != previous or time.monotonic() - checked >= 2:
            missing = missing_setup(*job)
            optional = bool(missing) and enhancement != "none" and not missing_setup(mode, self.engine, "none", *job[3:])
            result = missing, optional
            self._setup = job, time.monotonic(), result
        return result

    def next_step(self, tr, mode, invalid, missing, optional, confirmed):
        """Say what is left to do. Returns the text, whether it is a warning and the matching guide section."""
        if not self.source.strip():
            text, section = {
                "photos": (tr("Choose a folder of overlapping photos."), "photos"),
                "video": (tr("Choose a video."), "video"),
                "panorama": (tr("Choose a folder of stitched 360° photos."), "360-photos"),
                "spherical": (tr("Choose a 360° video."), "360-video"),
                "dataset": (tr("Choose a COLMAP folder with images and sparse."), "how-to-use"),
                "videos": (tr("Choose a folder of overlapping videos."), "how-to-use")}[mode]
            return text, False, section
        if invalid:
            return invalid, True, ""
        if missing:
            names = tr(", ").join(tr(SETUP[name][0]) for name in missing)
            text = (tr("Install first · {names}. Or set Enhancement to Off.") if optional
                    else tr("Install first · {names}"))
            return text.format(names=names), True, SETUP[missing[0]][1]
        if not confirmed:
            return tr("Read the model terms, then tick Research use."), False, "research-models"
        if mode != "dataset" and not empty_project(lf):
            return tr("This project has content. Open an empty project to load the result automatically."), False, ""
        return "", False, ""

    def actions(self, flow, tr, mode, sampling, slam):
        invalid = ""
        end = slam.end if slam else sampling.end
        if mode == "video" and self.source.lower().endswith((".360", ".insv")):
            invalid = tr("Choose 360 video for this recording.")
        elif mode == "spherical" and self.source.lower().endswith(".insv") and not slam:
            invalid = tr("Choose Studio SLAM for INSV or use a stitched 2:1 video.")
        elif (mode == "spherical" and self.source.strip() and not Path(self.source.strip()).is_dir()
              and Path(self.source.strip()).suffix.lower() not in VIDEOS | {".360", ".insv"}):
            invalid = tr("Export a stitched 2:1 MP4 from your camera's app, then choose that file.")
        elif sampling.start < 0:
            invalid = tr("Start time must be a nonnegative whole number of seconds.")
        elif end and end <= sampling.start:
            invalid = tr("Set End after Start or enter 0 for the full remaining video.")
        # An estimate can be stale or approximate. Only explicit limits can block submission here.
        elif (self.engine in ENGINES and self.enhancement == "refine"
              and sampling.limit is not None and sampling.limit < 3):
            invalid = (tr("Use at least three panoramas") if mode in ("panorama", "spherical")
                       else tr("Pose refinement needs three or more single-lens views."))
        elif self.custom_workspace and not self.workspace.strip():
            invalid = tr("Choose a directory for the workspace.")
        allowed = bool(self.source.strip()) and not invalid
        enhancement = self.enhancement if self.engine in ENGINES else self.panorama_option(mode)
        model = "loopmap" if enhancement.endswith("_loopmap") else self.engine
        confirmed = mode == "dataset" or model not in ENGINES or self.confirmed.get(model, False)
        missing, optional = self.missing(mode, enhancement, model) if allowed else ((), False)
        reason, warning, self._guide = self.next_step(tr, mode, invalid, missing, optional, confirmed)
        ready = allowed and confirmed and not missing
        interactive = slam is not None and mode != "photos"
        track = mode == "video" and slam is None
        self._actions = dict(
            show_actions=True, can_build=ready, can_open=allowed, reason=reason, warning=warning,
            guide_label={"README": tr("How to use"), "THIRD_PARTY_NOTICES": tr("Model terms"),
                         "docs/setup": tr("Installation guide")}[GUIDES[self._guide][0]] if self._guide else "",
            show_preview=interactive, show_track=track,
            submit_label=tr("Check dataset") if mode == "dataset" else tr("Reconstruct"),
            interactive_label=tr("Interactive · Studio Capture"), preview_label=tr("Live tracking"),
            preview_hint=tr("Track during playback, then review and export in Studio Capture."),
            review_label=tr("Review masks"), review_hint=tr("Open the mask editor before tracking."),
            track_label=tr("Track video in Studio Capture"))
        if not allowed or not self._pending:
            return
        if self._pending == "track" and track:
            flow.track_video(lf, self.source)
            return
        preview = interactive and self._pending in ("preview", "review")
        if preview or (self._pending == "build" and ready):
            flow.prepare(lf, mode, self.source, self.workspace if self.custom_workspace else "",
                         self.engine, sampling.fps, sampling.limit,
                         checkpoint="" if preview else self.checkpoints.get(model, ""),
                         acknowledged=not preview and self.confirmed.get(model, False),
                         avoid_seams=sampling.avoid_seams, start=sampling.start, end=sampling.end,
                         enhancement="none" if preview else enhancement,
                         slam=slam, preview=preview, review=self._pending == "review")
