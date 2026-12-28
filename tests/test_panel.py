# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the same class registration and draw calls used by the Studio plugin API."""

import ast
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from string import Formatter
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]


class PanelTests(unittest.TestCase):
    def setUp(self):
        self.lf = Mock()
        self.lf.plugins.list_capabilities.return_value = []
        self.lf.ui.Panel = object
        self.lf.ui.PanelSpace.MAIN_PANEL_TAB = 1
        spec = spec_from_file_location("bridge_test_plugin", ROOT / "__init__.py")
        self.plugin = module_from_spec(spec)
        modules = patch.dict(sys.modules, {"lichtfeld": self.lf, spec.name: self.plugin})
        modules.start()
        self.addCleanup(modules.stop)
        spec.loader.exec_module(self.plugin)

    @staticmethod
    def form():
        ui = Mock()
        ui.combo.side_effect = lambda label, index, items: (False, index)
        ui.input_text.side_effect = lambda label, value: (False, value)
        ui.small_button.return_value = False
        ui.slider_int.side_effect = lambda label, value, low, high: (False, value)
        ui.input_int.side_effect = lambda label, value: (False, value)
        ui.checkbox.side_effect = lambda label, value: (False, value)
        ui.button.return_value = ui.collapsing_header.return_value = False
        ui.is_item_hovered.return_value = False
        ui.button_styled.return_value = False
        return ui

    def test_load_draw_and_unload(self):
        panel = self.plugin.CapturePanel
        self.lf.register_class.assert_not_called()
        self.plugin.on_load()
        self.lf.register_class.assert_called_once_with(panel)
        self.lf.ui.add_tick_callback.assert_called_once_with(self.plugin._advance)
        flow = self.plugin.flow
        view = panel()
        ui = self.form()
        ui.collapsing_header.return_value = True
        for lang, label in [("en", "Reconstruct"), ("zh", "開始重建"), ("de", "Reconstruct")]:
            self.lf.ui.get_current_language.return_value = lang
            view.draw(ui)
            self.assertEqual(view._header["submit_label"], label)
            self.assertTrue(view._header["show_actions"])
            self.assertFalse(view._header["can_build"])
            ui.slider_int.assert_not_called()
            self.assertEqual(view._header["caption"], "全部照片 · 自動分批" if lang == "zh"
                             else "All photos · Automatic batching")
        self.lf.ui.get_current_language.return_value = "en"
        view.engine = "omega"
        ui.reset_mock()
        view.draw(ui)
        ui.slider_int.assert_not_called()
        ui.combo.assert_any_call("Frame Limit", 0, ["All", "Custom"])
        self.assertIn("Automatic batching", view._header["caption"])
        self.plugin.on_unload()
        self.lf.ui.remove_tick_callback.assert_called_once_with(self.plugin._advance)
        self.lf.unregister_class.assert_called_once_with(panel)
        self.assertTrue(flow.cancel.is_set())
        self.assertIsNone(self.plugin.flow)

    def test_advanced_limit_is_optional_and_scoped_to_model_and_input(self):
        view = self.plugin.CapturePanel()
        view.engine = "loopmap"
        ui = Mock()
        ui.collapsing_header.return_value = False
        self.assertIsNone(view.perspective_limit(ui, "photos", str))
        ui.combo.assert_not_called()
        ui.collapsing_header.return_value = True
        ui.combo.return_value = True, 1
        ui.input_int.return_value = True, 1200
        self.assertEqual(view.perspective_limit(ui, "photos", str), 1200)
        ui.collapsing_header.return_value = False
        self.assertEqual(view.perspective_limit(ui, "photos", str), 1200)
        self.assertIsNone(view.perspective_limit(ui, "video", str))
        view.mode = 1
        self.assertIn("All sampled frames", view.plan(str))
        view.engine = "omega"
        self.assertIsNone(view.perspective_limit(ui, "photos", str))
        view.engine = "loopmap"
        ui.collapsing_header.return_value = True
        ui.combo.return_value = True, 0
        self.assertIsNone(view.perspective_limit(ui, "photos", str))

    def test_redraw_preserves_prepared_max2_and_uses_real_limits(self):
        view = self.plugin.CapturePanel()
        view.mode, view.source = 3, "/captures/file.360"
        view.confirmed["loopmap"] = view.avoid_seams = True
        ui, flow = Mock(), Mock()
        flow.busy, flow.state, flow.recording = False, "prepared", None
        ui.combo.side_effect = lambda label, index, items: (True, index)
        ui.input_text.side_effect = lambda label, value: (True, value)
        ui.small_button.return_value = False
        ui.input_int.side_effect = lambda label, value: (False, value)
        ui.checkbox.side_effect = lambda label, value: (True, value)
        ui.slider_int.side_effect = lambda label, value, lo, hi: (True, value)
        ui.button_styled.return_value = False
        view.controls(ui, flow, str)
        self.assertEqual(flow.state, "prepared")
        ui.button_styled.side_effect = lambda label, *_: label == "Import dataset"
        view.controls(ui, flow, str)
        flow.load.assert_called_once_with(self.lf)
        self.assertEqual(view.source, "/captures/file.360")
        flow.state = "idle"
        view.controls(ui, flow, str)
        ui.slider_int.assert_called_with("Frame limit", 12, 2, 12)
        view.avoid_seams = False
        view._pending = "build"
        view.controls(ui, flow, str)
        self.assertEqual(flow.prepare.call_args.args[-1], 16)
        self.assertFalse(flow.prepare.call_args.kwargs["avoid_seams"])

    def test_localized_browse_preserves_typed_value_and_native_selection(self):
        view = self.plugin.CapturePanel()
        ui = self.form()
        tr = self.plugin.panels.localization.translator("zh-TW")
        ui.input_text.return_value = (True, "/photos/new")
        ui.input_text.side_effect = None
        ui.small_button.return_value = True
        self.lf.ui.open_folder_dialog.return_value = ""
        self.assertEqual(view.path_field(ui, tr, "資料夾", "/photos", True), "/photos/new")
        ui.small_button.assert_called_with("瀏覽##資料夾")
        self.lf.ui.open_folder_dialog.assert_called_once_with("選擇資料夾", "/photos/new")
        self.lf.ui.open_file_dialog.return_value = "/video.360"
        self.assertEqual(view.path_field(ui, tr, "檔案", ""), "/video.360")
        self.lf.ui.open_file_dialog.assert_called_once_with("/photos/new")

    def test_source_specific_engine_and_workspace(self):
        view = self.plugin.CapturePanel()
        view.engine, view.source = "omega", "/images"
        ui = self.form()
        for mode, name in ((3, "studio"), (0, "omega"), (5, "studio"), (2, "studio")):
            ui.combo.side_effect = lambda label, index, items: (True, mode if label == "Source" else index)
            view.source_fields(ui, str)
            self.assertEqual((view.mode, view.engine, view.source), (mode, name, ""))
        view.source = "/photos"
        view.workspace_fields(ui, str)
        ui.text_wrapped.assert_called_with("Output  ·  photos.lichtfeld")

    def test_default_full_video_and_model_limits_stay_separate(self):
        view = self.plugin.CapturePanel()
        view.mode, view.source, view.engine = 3, "/movie.360", "studio"
        flow = Mock(busy=False, state="idle", recording=None)
        view.slam_start, view.slam_end = 8, 22
        ui = self.form()
        view._pending = "build"
        view.controls(ui, flow, str)
        call = flow.prepare.call_args
        self.assertEqual(call.args[1:], ("spherical", "/movie.360", "", "studio", 10, None))
        self.assertEqual(call.kwargs["start"], 0)
        self.assertEqual(call.kwargs["slam"].width, 2048)
        self.assertEqual(call.kwargs["slam"].end, 0)
        self.assertTrue(call.kwargs["slam"].select)
        ui.input_int.assert_not_called()
        view.engine = "loopmap"
        view.confirmed["loopmap"] = True
        view.controls(ui, flow, str)
        call = flow.prepare.call_args
        self.assertIsNone(call.kwargs["slam"])
        self.assertEqual(call.args[-2:], (2, 16))
        self.assertEqual(call.kwargs["start"], 0)

    def test_unavailable_actions_do_not_launch_a_job(self):
        view = self.plugin.CapturePanel()
        flow = Mock(busy=False, state="idle", recording=None)
        ui = self.form()
        view._pending = "build"
        view.controls(ui, flow, str)
        self.assertFalse(view._actions["can_build"])
        view.source = "/photos"
        view.controls(ui, flow, str)
        self.assertIn("Confirm", view._actions["reason"])
        view.mode, view.source, view.engine = 3, "/movie.360", "studio"
        view.trim, view.slam_start, view.slam_end = True, 10, 4
        view.controls(ui, flow, str)
        self.assertIn("End after Start", view._actions["reason"])
        self.assertFalse(view._actions["can_open"])
        view.slam_end = 14
        view.custom_workspace = True
        view.controls(ui, flow, str)
        flow.prepare.assert_not_called()
        self.assertEqual(view._actions["reason"], "Choose a directory for the workspace.")

    def test_submit_uses_current_inputs_once_and_ignores_stale_clicks(self):
        self.plugin.on_load()
        self.addCleanup(self.plugin.on_unload)
        self.lf.ui.get_current_language.return_value = "en"
        view, doc, ui = self.plugin.CapturePanel(), Mock(), self.form()
        view.on_mount(doc)
        self.addCleanup(view.on_unmount, doc)
        flow = self.plugin.flow
        flow.prepare = Mock()
        view.mode, view.engine, view.source = 3, "studio", "/movie.360"
        view.draw(ui)
        self.assertTrue(view._header["can_build"])
        self.assertTrue(view._header["show_preview"])
        view.submit(view._handle, None, ["preview"])
        view.trim, view.slam_start, view.slam_end = True, 20, 5
        view.draw(ui)
        flow.prepare.assert_not_called()
        view.slam_end = 25
        view.draw(ui)
        flow.prepare.assert_not_called()
        view.submit(view._handle, None, ["build"])
        view.draw(ui)
        view.draw(ui)
        flow.prepare.assert_called_once()
        self.assertEqual(flow.prepare.call_args.kwargs["slam"].end, 25)
        flow.state = "working"
        view.draw(ui)
        self.assertFalse(view._header["show_actions"])
        view.submit(view._handle, None, ["build"])
        self.assertIsNone(view._pending)

    def test_recording_hints_and_panorama_playback(self):
        view = self.plugin.CapturePanel()
        flow, ui = Mock(busy=False, state="idle", recording=None), self.form()
        view._pending = "build"
        view.confirmed["loopmap"] = True
        view.mode, view.source = 1, "/recording.360"
        view.controls(ui, flow, str)
        self.assertIn("360 video", view._actions["reason"])
        self.assertFalse(view._actions["can_open"])
        view.mode, view.source = 3, "/recording.INSV"
        view.controls(ui, flow, str)
        self.assertIn("Studio SLAM", view._actions["reason"])
        flow.prepare.assert_not_called()
        view.mode, view.engine, view.source = 2, "studio", "/sequence"
        view.controls(ui, flow, str)
        ui.slider_int.assert_called_with("Playback FPS", 10, 1, 30)
        flow.prepare.assert_called_once()

    def test_review_preview_export_targets_and_visibility(self):
        view = self.plugin.CapturePanel()
        view.mode, view.source, view.engine = 3, "/movie.360", "studio"
        view.trim, view.slam_start, view.slam_end = True, 2, 20
        view.slam_width, view.dense = 1, True
        flow = Mock(busy=False, state="idle", recording=None)
        for target, action in enumerate(("build", "review", "preview")):
            view.target = target
            view.target_frames = 18
            ui = self.form()
            view._pending = action
            view.controls(ui, flow, str)
            call = flow.prepare.call_args
            self.assertEqual(call.kwargs["preview"], target != 0)
            self.assertEqual(call.kwargs["review"], target == 1)
            opt = call.kwargs["slam"]
            self.assertEqual((call.kwargs["start"], opt.end, opt.width), (2, 20, 4096))
            self.assertFalse(opt.dense)
            self.assertEqual((opt.target_frames, opt.export_fps), [(0, 0), (18, 0), (0, 2)][target])
        view.select_frames = False
        view.controls(ui, flow, str)
        self.assertEqual(flow.prepare.call_args.kwargs["slam"].export_fps, 0)

    def test_slam_status_and_clip_warning_are_localized(self):
        view = self.plugin.CapturePanel()
        view.mode, view.engine = 5, "studio"
        flow = self.plugin.Workflow()
        flow.started, flow.state = 10, "working"
        for i, event in enumerate(("Checking source", "Opening capture · 0%",
                                   "SLAM tracking · 34% · ≈83.9 fps · 57 KF · 7.1k pts · ETA 01m:02s")):
            flow.events.put(("progress", (10+i, event)))
        flow.tick(self.lf)
        tr = self.plugin.panels.localization.translator("zh")
        view.update_summary(flow, tr)
        self.assertEqual((view._header["stage"], view._header["title"]), (2, "SLAM 追蹤中"))
        self.assertEqual(view._header["caption"], "57 個關鍵幀 · 7.1k 個地圖點")
        self.assertEqual(view._header["value2"], "≈83.9 fps")
        self.assertEqual(view._header["value3"], "01:02")
        self.assertEqual(view._header["progress_pct"], 34)
        self.assertEqual(len(view._activity), 2)
        for event in ("Tracked frames · 88 · 55 KF · 350 pts · 0.88 px RMSE",
                      "Some clips have no exported views · 1 / 2", "Exported views · 56 · 9.0s"):
            flow.events.put(("progress", (19, event)))
        flow.tick(self.lf)
        flow.finished, flow.state = 20, "ready"
        view.update_summary(flow, tr)
        self.assertEqual([view._header["value"+str(i)] for i in (1, 2, 3)], ["56", "00:10", "0.88 px"])
        self.assertIn("1 / 2", view._header["caption"])
        self.assertEqual(view._header["title"], "部分重建")
        self.assertEqual(view._activity[1]["label"], "已匯出視角的片段")
        self.assertIn("350 個地圖點", view._activity[2]["detail"])
        self.assertTrue(view._header["alert"])
        self.assertFalse(view._header["ready"])
        self.assertEqual(view._header["progress_pct"], -1)

    def test_model_input_summary_survives_activity_rollover(self):
        view = self.plugin.CapturePanel()
        flow = self.plugin.Workflow()
        flow.started, flow.state = 10, "working"
        flow.events.put(("progress", (10, "Starting local worker · 12 × 8 = 96 (384px)")))
        for i in range(7):
            flow.events.put(("progress", (11 + i, f"Step {i}")))
        flow.tick(self.lf)
        flow.finished, flow.state = 20, "prepared"
        view.update_summary(flow, str)
        self.assertEqual(view._header["key1"], "Input views")
        self.assertEqual([view._header["value"+str(i)] for i in (1, 2, 3)], ["96", "00:10", "384 px"])

    def test_training_state_reports_real_iterations_and_errors(self):
        flow = self.plugin.Workflow()
        view = self.plugin.CapturePanel()
        flow.state, flow.since = "starting", 10
        self.lf.training_get_state.return_value = dict(iteration=1250, max_iterations=2500, num_gaussians=50000)
        self.lf.trainer_state.return_value = "running"
        self.lf.trainer_saving_model.return_value = False
        self.lf.is_training_active.return_value = True
        flow.tick(self.lf)
        view.update_summary(flow, str)
        self.assertEqual((view._header["stage"], view._header["progress_pct"]), (3, 50))
        self.assertEqual(view._header["value3"], "50,000")
        self.lf.trainer_state.return_value = "paused"
        flow.tick(self.lf)
        view.update_summary(flow, str)
        self.assertTrue(flow.busy)
        self.assertIn("Paused", view._header["caption"])
        self.assertEqual(view._header["key2"], "Splats")
        self.lf.trainer_state.return_value = "running"
        flow.tick(self.lf)
        self.assertEqual(flow.state, "training")
        self.lf.is_training_active.return_value = False
        self.lf.trainer_state.return_value = "error"
        flow.tick(self.lf)
        view.update_summary(flow, str)
        self.assertEqual(view._header["title"], "Training failed")
        self.assertTrue(view._header["alert"])
        self.assertFalse(view._header["ready"])

    def test_background_preparation_schedules_progress_without_a_mounted_panel(self):
        self.plugin.on_load()
        self.addCleanup(self.plugin.on_unload)
        flow = self.plugin.flow
        flow.started, flow.state = 10.0, "working"
        flow.events.put(("progress", (11, "Preparing high-resolution photos · 2 / 4")))
        self.plugin._advance()
        self.assertEqual(flow.message, "Preparing high-resolution photos · 2 / 4")
        self.lf.ui.request_redraw.assert_called_once_with(0.25)
        self.lf.ui.request_redraw.reset_mock()
        flow.events.put(("failed", "Cancelled"))
        self.plugin._advance()
        self.lf.ui.request_redraw.assert_not_called()

    def camera_view(self):
        camera = self.plugin.camera
        fast, large = camera.CameraFormat(1920, 1080, "mjpeg", max_fps=30), camera.CameraFormat(3840, 2160, "mjpeg")
        view = self.plugin.CapturePanel()
        view.mode, view.engine = 6, "studio"
        view.live.cameras.scanned = True
        view.live.cameras.items = (camera.Camera("/dev/video0", "Webcam", (large, fast)),
                              camera.Camera("/dev/video2", "HDMI card", ()))
        return view, fast, large

    def test_camera_scan_does_not_block_and_empty_list_cannot_record(self):
        view, ui = self.plugin.CapturePanel(), self.form()
        view.mode, view.engine, view.workspace = 6, "studio", "/captures"
        flow = Mock(busy=False, state="idle", recording=None)
        view._pending = "build"
        with patch.object(self.plugin.camera.threading, "Thread") as thread:
            view.controls(ui, flow, str)
            view.controls(ui, flow, str)
        thread.assert_called_once()
        ui.text_wrapped.assert_any_call("Looking for cameras")
        self.assertFalse(view._actions["can_build"])
        view.live.cameras.scanning = False
        view.controls(ui, flow, str)
        ui.text_wrapped.assert_any_call("No camera found. Connect one, then refresh the list.")
        flow.prepare.assert_not_called()
        self.assertEqual(view.plan(str), "Choose a camera.")

    def test_camera_request_uses_the_chosen_format_and_workspace(self):
        view, fast, large = self.camera_view()
        flow, ui = Mock(busy=False, state="idle", recording=None), self.form()
        view._pending = "preview"
        view.controls(ui, flow, str)
        flow.prepare.assert_not_called()
        self.assertEqual(view._actions["reason"], "Choose a directory for the workspace.")
        self.assertEqual(view._actions["preview_label"], "Record and track")
        self.assertFalse(view._actions["show_track"])
        self.assertEqual(view.plan(str), "1920 × 1080 · 30 fps")
        ui.slider_int.assert_any_call("Camera FPS", 30, 5, 30)
        ui.input_int.assert_not_called()  # A new recording has no range to select.
        view.workspace = "/captures"
        view.live.format, view.live.fps = large, 60
        view.controls(ui, flow, str)
        call = flow.prepare.call_args
        self.assertEqual(call.args[1:4], ("camera", "Live camera", "/captures"))
        self.assertTrue(call.kwargs["preview"])
        request = call.kwargs["recording"]
        self.assertEqual((request.camera.id, request.format, request.fps), ("/dev/video0", large, 60))
        view.live.format = fast
        view.controls(ui, flow, str)
        self.assertEqual(flow.prepare.call_args.kwargs["recording"].fps, 30)
        # A card without a signal has no formats, so it cannot start.
        flow.prepare.reset_mock()
        ui.combo.side_effect = lambda label, index, items: (False, 1 if label == "Camera" else index)
        view.controls(ui, flow, str)
        flow.prepare.assert_not_called()
        self.assertFalse(view._actions["can_open"])

    def test_stop_finishes_a_recording_and_cancel_stays_separate(self):
        view, fast, _ = self.camera_view()
        recording = self.plugin.camera.Recording(view.live.cameras.items[0], fast, 30)
        recording.active = True
        flow, ui = self.plugin.Workflow(), self.form()
        flow.state, flow.recording = "working", recording
        with tempfile.TemporaryDirectory() as root:
            recording.preview = Path(root) / "preview.jpg"
            self.lf.ui.load_image_texture.return_value = (7, 320, 180)
            recording.preview.write_bytes(b"\xff\xd8 half")
            view.controls(ui, flow, str)
            self.lf.ui.load_image_texture.assert_not_called()
            recording.preview.write_bytes(b"\xff\xd8 whole \xff\xd9")
            view.controls(ui, flow, str)
            view.controls(ui, flow, str)
            self.lf.ui.load_image_texture.assert_called_once()
            ui.image.assert_called_with(7, (320.0, 180.0))
            ui.image.side_effect = RuntimeError("No graphics context")
        ui.button_styled.side_effect = lambda label, *_: label == "Stop recording"
        view.controls(ui, flow, str)
        self.assertTrue(recording.stop.is_set())
        self.assertFalse(flow.cancel.is_set())
        recording.active = False
        view.controls(ui, flow, str)
        self.lf.ui.release_texture.assert_called_once_with(7)

    def test_failed_run_offers_the_saved_recording_as_video(self):
        view, fast, _ = self.camera_view()
        flow, ui = self.plugin.Workflow(), self.form()
        view.controls(ui, flow, str)
        flow.recording = self.plugin.camera.Recording(view.live.cameras.items[0], fast, 30)
        flow.message = "The camera stopped early. The recording up to that point is saved."
        flow.recording.path = Path("/captures/run/camera.mp4")
        view.controls(ui, flow, str)
        self.assertIn("stopped early", flow.message)
        ui.button.side_effect = lambda label: label == "Open recording as Video"
        view.controls(ui, flow, str)
        self.assertEqual((view.mode, view.source), (1, str(Path("/captures/run/camera.mp4"))))
        self.assertIsNone(flow.recording)
        self.assertTrue(view._actions["can_open"])

    def test_live_activity_and_cleanup(self):
        self.plugin.on_load()
        self.addCleanup(self.plugin.on_unload)
        flow = self.plugin.flow
        view, doc = self.plugin.CapturePanel(), Mock()
        view.on_mount(doc)
        doc.create_data_model.return_value.bind_event.assert_called_once_with("submit", view.submit)
        handle = doc.create_data_model.return_value.get_handle.return_value
        view.refresh_progress()
        handle.request_update.assert_not_called()
        flow.started, flow.state = 10.0, "working"
        for n, msg in enumerate(["Starting local worker · 12 × 8 = 96 (384px)",
                                 "Preparing model images · 8 / 96", "Preparing model images · 96 / 96",
                                 "Loading model on GPU"]):
            flow.events.put(("progress", (10.0 + n, msg)))
        flow.tick(self.lf)
        view.refresh_progress()
        handle.request_update.assert_called_once()
        self.assertEqual(len(flow.history), 3)
        self.assertEqual(flow.history[1], (2, "Preparing model images", "96 / 96"))
        view.update_summary(flow, str)
        self.assertEqual(view._header["badge"], "Step 6 of 9")
        self.assertEqual(view._header["progress_pct"], 67)
        handle.dirty.assert_any_call("progress_pct")
        flow.events.put(("progress", (14, "LoopMap batch · 3 / 7 · 96 views")))
        flow.tick(self.lf)
        view.update_summary(flow, str)
        self.assertEqual(view._header["badge"], "Step 7 of 9")
        self.assertEqual(view._header["title"], "LoopMap batch")
        self.assertIn("3 / 7 · 96 views", view._header["caption"])
        view.engine = "omega"
        flow.events.put(("progress", (15, "VGGT-Omega batch · 2 / 3 · 24 views")))
        flow.tick(self.lf)
        view.update_summary(flow, str)
        self.assertEqual(view._header["badge"], "Step 7 of 9")
        self.assertEqual(view._header["title"], "VGGT-Omega batch")
        self.assertIn("2 / 3 · 24 views", view._header["caption"])
        self.assertEqual(self.plugin.panels.localization.translator("zh")("VGGT-Omega batch"), "VGGT-Omega 批次")
        flow.events.put(("progress", (16, "Preparing high-resolution photos · 4 / 24")))
        flow.tick(self.lf)
        view.update_summary(flow, self.plugin.panels.localization.translator("zh-TW"))
        self.assertEqual(view._header["progress_pct"], 89)
        self.assertEqual(view._header["title"], "正在準備高解析照片")
        self.assertIn("4 / 24", view._header["caption"])
        view.on_unmount(doc)
        self.lf.ui.remove_tick_callback.assert_called_once_with(view._callback)
        doc.remove_data_model.assert_called_once_with("capture_bridge_progress")

    def test_localized_controls_and_placeholders(self):
        tr = self.plugin.panels.localization.translator("zh-TW")
        tree = ast.parse("\n".join((ROOT / "panels" / name).read_text(encoding="utf-8")
                                   for name in ("main_panel.py", "camera_controls.py", "summary.py")))
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id == "tr" and isinstance(node.args[0], ast.Constant)):
                value = node.args[0].value
                self.assertNotEqual(value, tr(value))
                self.assertEqual(self.fields(value), self.fields(tr(value)))
        self.assertEqual(tr("External diagnostic"), "External diagnostic")

    @staticmethod
    def fields(text):
        return sorted(f for _, f, _, _ in Formatter().parse(text) if f)
