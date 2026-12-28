# SPDX-License-Identifier: GPL-3.0-or-later
"""UI-thread handoff to Studio Capture. Only the native controller owns the live scene."""

from pathlib import Path
import time


def available_controller():
    from lfs_plugins.capture import get_controller

    controller = get_controller()
    if (controller.source is not None or controller.source_change_blocked()
            or controller.calibration_path or controller.dropped_mask_paths):
        raise RuntimeError("Close the current Studio Capture source before previewing another.")
    return controller


class Preview:
    def __init__(self, capture, job, options, review):
        from lfs_plugins.capture import open_capture

        self.controller = available_controller()
        self.capture = capture
        self.options = options
        self.review = review
        self.switched = False
        self.since = time.monotonic()
        # Untagged 2:1 input initially opens as a pinhole. Do not auto-start on the wrong projection.
        if not open_capture(str(capture.path), auto_start=False, output_path=str(job / "dataset")):
            raise RuntimeError("Studio Capture could not open the recording.")

    def advance(self):
        """Wait for both the initial open and any projection change before starting SLAM."""
        c = self.controller
        if c.loading:
            if time.monotonic() - self.since > 180:
                raise RuntimeError("Check the source in Studio Capture.")
            return False
        if c.error:
            raise RuntimeError(c.error)
        if c.source is None or not c.can_start_slam():
            raise RuntimeError("Check the source in Studio Capture.")
        if self.capture.clips > 1:
            current = {Path(p).resolve() for p in c.video_paths}
            expected = {p.resolve() for p in self.capture.path.iterdir()}
            matches = len(expected) == self.capture.clips and current == expected
        else:
            matches = Path(c.capture_path).resolve() == self.capture.path
        if not matches:
            raise RuntimeError("The Studio Capture source changed. Preview stopped.")
        if self.capture.panorama and not c.metadata.get("equirectangular_tracking"):
            if self.switched or c.packed_layout_choice() != "side_by_side":
                raise RuntimeError("Choose Equirectangular in Studio Capture before starting SLAM.")
            c.change_packed_layout("equirectangular")
            self.switched = True
            return False
        c.set_slam_fps(self.options.fps)
        if c.slam_no_dense != (self.capture.panorama or not self.options.dense):
            c.toggle_slam_no_dense()
        if hasattr(c, "toggle_slam_ignore_sky") and c.slam_ignore_sky != self.options.ignore_sky:
            c.toggle_slam_ignore_sky()
        if hasattr(c, "frame_selection_dict"):
            self.apply_selection()
        if self.review:
            c.open_stage(3)  # Capture's mask editor, before SLAM.
        else:
            c.open_stage(4)
            c.start_slam()
            if c.error:
                raise RuntimeError(c.error)
        return True

    def apply_selection(self):
        """Seed the new Capture session. Studio still owns edits and final export."""
        c, opt = self.controller, self.options
        c.set_frame_sel_min_sharpness_pct(opt.sharpness)
        c.set_frame_sel_max_overlap_pct(opt.overlap)
        if c.frame_sel_sharp_only != (opt.select and opt.sharpness > 0):
            c.toggle_frame_sel_sharp_only()
        if c.frame_sel_spatial != (opt.select and opt.overlap < 100):
            c.toggle_frame_sel_spatial()
        # Studio's FPS setter clears the explicit frame count and overlap-only mode.
        c.set_frame_sel_export_fps(opt.export_fps or 2)
        if opt.select:
            c.set_frame_sel_max_frames(opt.target_frames)
        else:
            # The setter clamps to at least 0.1. Zero in frame_selection_dict
            # disables the last selection rule when the user requests all keyframes.
            c.frame_sel_export_fps = 0.0
