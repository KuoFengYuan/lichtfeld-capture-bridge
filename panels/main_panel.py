# SPDX-License-Identifier: GPL-3.0-or-later
"""Capture source selection, import and training controls."""

from pathlib import Path

import lichtfeld as lf

from ..bridge import MODES
from ..models import FAST_VIEWS, frame_limit
from ..providers import engines
from .localization import translator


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
        self.checkpoints = {}
        self.source = ""
        self.workspace = str(Path.home() / "LichtFeld Captures")
        self.fps, self.limit = 10, 180

    def draw(self, ui):
        from .. import flow

        if flow is None:
            return
        tr = translator(lf.ui.get_current_language())
        try:
            flow.tick(lf)
            self.controls(ui, flow, tr)
        except Exception as error:
            flow.message = str(error)
        ui.separator()
        ui.text_wrapped(tr(flow.message))
        if flow.dataset:
            ui.text_wrapped(str(flow.dataset))

    def controls(self, ui, flow, tr):
        ui.heading(tr("1. Capture"))
        if not flow.busy:
            previous = (self.mode, self.engine, self.source, self.workspace, self.fps, self.limit)
            checkpoint_changed = False
            changed, self.mode = ui.combo(tr("Source"), self.mode,
                [tr("Photos"), tr("Video"), tr("360 photos"), tr("360 video"), tr("COLMAP dataset")])
            if changed:
                self.source = ""
            mode = (MODES + ("dataset",))[self.mode]
            folder = mode in ("photos", "panorama", "dataset")
            _, self.source = ui.path_input(tr("Folder") if folder else tr("File"), self.source, folder)
            _, self.workspace = ui.path_input(tr("Workspace"), self.workspace, True)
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
                    if self.source.lower().endswith(".360"):
                        ui.text_wrapped(tr("MAX2 uses the first frames up to the limit. Check seams and available disk space."))
                if self.engine in FAST_VIEWS:
                    ui.text_wrapped(tr("Noncommercial research only. Requires FeedForward 1.3.0 and authorized weights."))
                    checkpoint_changed, self.checkpoints[self.engine] = ui.path_input(
                        tr("Local checkpoint (optional)"), self.checkpoints.get(self.engine, ""), False)
                max2 = self.source.lower().endswith(".360")
                if (use_model and mode != "photos") or mode == "panorama" or max2:
                    _, self.fps = ui.slider_int(tr("Sample / sequence FPS"), self.fps, 1, 30)
                if use_model or max2:
                    _, self.limit = ui.slider_int(tr("Frame limit"), self.limit, 2, 600)
                if self.engine in FAST_VIEWS:
                    cap = frame_limit(self.engine, mode in ("panorama", "spherical"), self.limit)
                    ui.text_wrapped(tr("Fast preset uses at most {count} source frames.").format(count=cap))
            if checkpoint_changed or previous != (self.mode, self.engine, self.source, self.workspace, self.fps, self.limit):
                flow.state, flow.dataset, flow.message = "idle", None, "Source or settings changed."
            if ui.button(tr("Check dataset") if mode == "dataset" else tr("Reconstruct")):
                flow.prepare(lf, mode, self.source, self.workspace, self.engine, self.fps, self.limit,
                             checkpoint=self.checkpoints.get(self.engine, ""))
            elif mode == "video" and ui.button(tr("Track video in Studio Capture")):
                flow.track_video(lf, self.source)
        elif flow.state == "working" and ui.button(tr("Cancel reconstruction")):
            flow.cancel.set()
        if flow.state == "prepared":
            ui.heading(tr("3. Import"))
            if ui.button(tr("Import dataset")):
                flow.load(lf)
        if flow.state == "ready":
            ui.heading(tr("4. Gaussian splats"))
            if ui.button(tr("Start training")):
                flow.train(lf)
