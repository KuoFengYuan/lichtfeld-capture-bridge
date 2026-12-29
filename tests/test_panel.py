# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the same class registration and draw calls used by the Studio plugin API."""

import ast
from importlib.util import module_from_spec, spec_from_file_location
from itertools import product
from pathlib import Path
import re
from string import Formatter
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.parse import unquote


ROOT = Path(__file__).resolve().parents[1]
UNKNOWN = "\0"


def syntax(name):
    return ast.parse((ROOT / name).read_text(encoding="utf-8"))


def texts(node, names):
    """Expand a message to its constant choices. UNKNOWN stands for values known only at run time."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return {node.value}
    if isinstance(node, ast.IfExp):
        return texts(node.body, names) | texts(node.orelse, names)
    if isinstance(node, ast.Name) and node.id in names:
        # Drop the name while expanding it, in case an assignment refers to itself.
        rest = {key: value for key, value in names.items() if key != node.id}
        return set().union(*(texts(value, rest) for value in names[node.id]))
    if isinstance(node, ast.FormattedValue):
        return texts(node.value, names)
    if isinstance(node, (ast.JoinedStr, ast.BinOp)):
        parts = node.values if isinstance(node, ast.JoinedStr) else (node.left, node.right)
        return {"".join(row) for row in product(*(texts(part, names) for part in parts))}
    return {UNKNOWN}


def reported_titles(name):
    """Collect the fixed titles that one source file passes to a progress callback."""
    calls = [node for node in ast.walk(syntax(name)) if isinstance(node, ast.Call)]
    names = {}
    for node in ast.walk(syntax(name)):
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            names.setdefault(node.targets[0].id, []).append(node.value)
    for call in calls:
        for keyword in call.keywords:
            if keyword.arg in ("label", "title"):
                names.setdefault(keyword.arg, []).append(keyword.value)
    titles = set()
    for call in calls:
        function = getattr(call.func, "id", getattr(call.func, "attr", ""))
        if call.args and function in ("status", "report", "print", "progress", "track_items", "_progress_pairs"):
            for text in texts(call.args[0], names):
                if function == "print":
                    # Worker lines carry a prefix and a time, see commands.read_progress.
                    if not text.startswith("[bridge] "):
                        continue
                    text = text.split(" ", 2)[-1]
                titles.add(text.partition(" · ")[0])
    return {title for title in titles if title and UNKNOWN not in title}


def compared_titles(name):
    """Collect the titles that one source file tests with title == ... or title in (...)."""
    found = set()
    for node in ast.walk(syntax(name)):
        if isinstance(node, ast.Compare) and isinstance(node.left, ast.Name) and node.left.id == "title":
            found.update(leaf.value for leaf in ast.walk(node.comparators[0]) if isinstance(leaf, ast.Constant))
    return found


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
        # Most tests assume a complete installation, whatever this computer has.
        self.missing = self.plugin.panels.main_panel.missing_setup = Mock(return_value=())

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
            self.assertEqual(view._header["caption"], "全部照片 · 姿態精修" if lang == "zh"
                             else "All photos · Pose refinement")
        self.lf.ui.get_current_language.return_value = "en"
        view.engine, view.enhancement = "omega", "none"
        ui.reset_mock()
        view.draw(ui)
        ui.slider_int.assert_not_called()
        ui.combo.assert_any_call("Range", 0, ["All photos", "Frame limit"])
        self.assertIn("Automatic batching", view._header["caption"])
        self.plugin.on_unload()
        self.lf.ui.remove_tick_callback.assert_called_once_with(self.plugin._advance)
        self.lf.unregister_class.assert_called_once_with(panel)
        self.assertTrue(flow.cancel.is_set())
        self.assertIsNone(self.plugin.flow)

    def test_one_scope_selector_for_photos_video_and_both_panorama_inputs(self):
        view, ui = self.plugin.CapturePanel(), self.form()
        for engine in ("loopmap", "omega"):
            view.engine = engine
            for mode in ("photos", "video", "panorama", "spherical"):
                with self.subTest(mode=mode, engine=engine):
                    ui.reset_mock()
                    view.video_range, view.photo_range = 0, 0
                    video = mode in ("video", "spherical")
                    view.source = "/movie.mp4" if video else "/images"
                    sampling = view.model_settings(ui, mode, str)
                    self.assertIsNone(sampling.limit)
                    self.assertEqual((sampling.start, sampling.end, sampling.fps), (0, 0, 2))
                    options = ["Full video", "Time range", "Frame limit"] if video else ["All photos", "Frame limit"]
                    ui.combo.assert_any_call("Range", 0, options)
                    ui.combo.assert_any_call("Enhancement", 1, ["Off", "Pose refinement", "RoMa v2 seeds"])
                    self.assertEqual(ui.slider_int.called, video)
                    view.video_range, view.photo_range = 2, 1
                    ui.input_int.side_effect = lambda label, value: (True, 1200 if label != "Start (s)" else 3)
                    sampling = view.model_settings(ui, mode, str)
                    self.assertEqual((sampling.start, sampling.end, sampling.limit), (3 if video else 0, 0, 1200))
                    view.video_range, view.photo_range = 0, 0
                    self.assertIsNone(view.model_settings(ui, mode, str).limit)

    def test_redraw_preserves_prepared_max2_and_uses_real_limits(self):
        view = self.plugin.CapturePanel()
        view.mode, view.source = 3, "/captures/file.360"
        view.confirmed["loopmap"] = view.avoid_seams = True
        ui, flow = Mock(), Mock(cache_hits=0)
        flow.busy, flow.state, flow.job = False, "prepared", None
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
        view.video_range, view.model_fps = 2, 3
        view.controls(ui, flow, str)
        ui.input_int.assert_any_call("Panoramas", 12)
        ui.text_wrapped.assert_any_call("Planned coverage · 3.67 s (0–3.67 s)")
        ui.text_wrapped.assert_any_call("Model input · 12 × 8 = 96 views")
        ui.text_wrapped.assert_any_call("Automatic batching · Up to 96 views per batch.")
        view.avoid_seams = False
        view._pending = "build"
        view.controls(ui, flow, str)
        self.assertEqual(flow.prepare.call_args.args[-1], 16)
        self.assertFalse(flow.prepare.call_args.kwargs["avoid_seams"])
        ui.text_wrapped.assert_any_call("Model input · 16 × 6 = 96 views")
        view.engine, view.start = "omega", 5
        view.caps[("omega", "cube")] = 3
        view.model_settings(ui, "spherical", self.plugin.panels.localization.translator("zh-TW"))
        ui.text_wrapped.assert_any_call("預計涵蓋 · 0.67 秒（5–5.67 秒）")
        ui.text_wrapped.assert_any_call("模型輸入 · 3 張 × 6 = 18 個視角")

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

    def test_correcting_the_source_type_keeps_the_file_or_folder_and_video_interval(self):
        view, ui = self.plugin.CapturePanel(), self.form()
        view.mode, view.source = 1, "/tour.360"
        view.video_range, view.start, view.end = 1, 15, 31
        for mode in (3, 1):
            ui.combo.side_effect = lambda label, index, items: (True, mode if label == "Source" else index)
            view.source_fields(ui, str)
            self.assertEqual(view.source, "/tour.360")
            self.assertIn("15–31 s", view.plan(str))
        for mode in (0, 2, 0):
            ui.combo.side_effect = lambda label, index, items: (True, mode if label == "Source" else index)
            old = view.source
            view.source_fields(ui, str)
            self.assertEqual(view.source, "" if old == "/tour.360" else "/photos")
            self.assertEqual((view.video_range, view.start, view.end), (0, 0, 0))
            view.source = "/photos"

    def test_engine_switch_preserves_a_time_range_but_not_a_model_frame_cap(self):
        view, flow, ui = self.plugin.CapturePanel(), self.plugin.Workflow(), self.form()
        flow.prepare = Mock()
        view.mode, view.source = 3, "/clip.mp4"
        view.video_range, view.start, view.end = 1, 2, 9
        view.confirmed.update(loopmap=True, omega=True)
        view._pending = "build"
        for engine in ("studio", "omega", "loopmap"):
            choice = ("loopmap", "omega", "studio").index(engine)
            ui.combo.side_effect = lambda label, index, items: (True, choice if label == "Engine" else index)
            view.controls(ui, flow, str)
            args, keywords = flow.prepare.call_args
            self.assertEqual((args[4], args[-1], keywords["start"]), (engine, None, 2))
            self.assertEqual(keywords["slam"].end if engine == "studio" else keywords["end"], 9)
            self.assertIn("2–9 s", view.plan(str))
        view.video_range, view.engine = 2, "studio"
        ui = self.form()
        view.controls(ui, flow, str)
        self.assertIn("Full video", view.plan(str))
        self.assertEqual(flow.prepare.call_args.kwargs["start"], 0)
        self.assertEqual(flow.prepare.call_args.kwargs["slam"].end, 0)
        view.engine = "loopmap"
        view.controls(ui, flow, str)
        self.assertEqual(flow.prepare.call_args.args[-1], 16)
        self.assertEqual(flow.prepare.call_args.kwargs["start"], 2)
        self.assertEqual(flow.prepare.call_args.kwargs["end"], 0)

    def test_default_full_video_and_model_limits_stay_separate(self):
        view = self.plugin.CapturePanel()
        view.mode, view.source, view.engine = 3, "/movie.360", "studio"
        flow = Mock(busy=False, state="idle")
        view.start, view.end = 8, 22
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
        self.assertEqual(call.args[-2:], (2, None))
        self.assertEqual((call.kwargs["start"], call.kwargs["end"]), (0, 0))
        self.assertIn("Full video", view.plan(str))
        view.video_range = 2
        view.controls(ui, flow, str)
        self.assertEqual(flow.prepare.call_args.args[-2:], (2, 16))

    def test_unavailable_actions_do_not_launch_a_job(self):
        view = self.plugin.CapturePanel()
        flow = Mock(busy=False, state="idle")
        ui = self.form()
        view._pending = "build"
        view.controls(ui, flow, str)
        self.assertFalse(view._actions["can_build"])
        view.source = "/photos"
        view.controls(ui, flow, str)
        self.assertIn("Research use", view._actions["reason"])
        view.mode, view.source, view.engine = 3, "/movie.360", "studio"
        view.video_range, view.start, view.end = 1, 10, 4
        view.controls(ui, flow, str)
        self.assertIn("End after Start", view._actions["reason"])
        self.assertFalse(view._actions["can_open"])
        view.end = 14
        view.custom_workspace = True
        view.controls(ui, flow, str)
        flow.prepare.assert_not_called()
        self.assertEqual(view._actions["reason"], "Choose a directory for the workspace.")

    def test_first_run_names_each_remaining_step_and_opens_its_guide(self):
        localization = self.plugin.panels.localization
        view, flow, ui = self.plugin.CapturePanel(), self.plugin.Workflow(), self.form()
        flow.prepare = Mock()
        view.enhancement = "refine"
        for language, how, install, terms, content in (
                ("en", "Choose a folder", "Install first · model environment, LoopMap weights", "model terms", "empty project"),
                ("zh", "請選擇照片", "請先安裝 · 模型環境、LoopMap 權重", "模型條款", "空白專案")):
            tr = localization.translator(language)
            self.lf.ui.get_current_language.return_value = language

            def step(section, *, warning=False, can_build=False):
                view._setup = None, 0, ((), False)
                view._pending = "build"
                view.controls(ui, flow, tr)
                view.update_summary(flow, tr)
                self.assertEqual((view._header["warning"], view._header["can_build"]), (warning, can_build))
                self.assertEqual(bool(view._header["guide_label"]), bool(section))
                self.assertEqual(flow.prepare.called, can_build)
                flow.prepare.reset_mock()
                if section:
                    view.submit(Mock(), None, ["guide"])
                    self.lf.ui.open_url.assert_called_with(localization.guide_url(language, section))
                else:  # A click can still arrive after the button disappeared.
                    self.lf.ui.open_url.reset_mock()
                    view.submit(Mock(), None, ["guide"])
                    self.lf.ui.open_url.assert_not_called()
                return view._header["reason"]

            with self.subTest(language=language):
                view.source, view.confirmed = "", {}
                for view.mode, section in ((1, "video"), (2, "360-photos"), (3, "360-video"), (4, "how-to-use"),
                                           (0, "photos")):
                    text = step(section)
                    self.assertEqual(view._header["guide_label"], tr("How to use"))
                self.assertIn(how, text)
                view.engine, view.enhancement = "loopmap", "refine"
                view.source = "/photos"
                self.missing.return_value = ("python", "loopmap")
                self.assertEqual(step("install", warning=True), install)
                self.missing.assert_any_call("photos", "loopmap", "refine", "", "/photos")
                self.missing.return_value = ()
                self.assertIn(terms, step("research-models"))
                view.confirmed["loopmap"] = True
                # Content in the open project delays the import. It does not block the job.
                self.lf.project_is_dirty.return_value = True
                self.assertIn(content, step("", can_build=True))
                for name in ("project_is_dirty", "project_has_path", "has_scene", "has_trainer"):
                    getattr(self.lf, name).return_value = False
                self.assertEqual(step("", can_build=True), "")

    def test_any_stitched_360_video_is_accepted_and_raw_camera_files_name_the_export(self):
        view, flow, ui = self.plugin.CapturePanel(), self.plugin.Workflow(), self.form()
        flow.prepare = Mock()
        view.mode = 3
        view.confirmed["loopmap"] = True
        for name in ("walk.mp4", "walk.MOV", "walk.mkv", "walk.avi", "walk.360", "walk.osv", "walk.lrv", "walk"):
            for engine in ("studio", "loopmap"):
                with self.subTest(name=name, engine=engine):
                    view.source, view.engine = "/videos/" + name, engine
                    view.controls(ui, flow, str)
                    raw = name in ("walk.osv", "walk.lrv", "walk")
                    self.assertEqual("Export a stitched 2:1 MP4" in view._actions["reason"], raw)
                    self.assertEqual(view._actions["can_build"], not raw)

    def test_pose_refinement_is_the_default_until_it_is_turned_off(self):
        view, ui = self.plugin.CapturePanel(), self.form()
        chosen = []
        ui.combo.side_effect = lambda label, index, items: (True, chosen[-1]) if label == "Source" else (False, index)

        def switch(mode):
            chosen.append(mode)
            view.source_fields(ui, str)
            return view.enhancement, view.panorama_option(self.plugin.panels.main_panel.SOURCES[mode])

        self.assertEqual(view.enhancement, "refine")
        self.assertEqual(switch(2), ("refine", "prior"))
        self.assertEqual(switch(3), ("refine", "prior"))
        view.enhancement, view.panorama_method, view.add_depth = "roma", "rig", True
        self.assertEqual(switch(2), ("refine", "prior"))
        view.enhancement = view.panorama_method = "none"
        self.assertEqual(switch(3), ("none", "none"))
        self.assertEqual(switch(0), ("none", "none"))

    def test_missing_refinement_tools_offer_a_way_to_continue(self):
        localization = self.plugin.panels.localization
        flow, ui = self.plugin.Workflow(), self.form()
        flow.prepare = Mock()
        tools = {"refine": ("colmap", "refine"), "prior": ("python", "colmap", "refine"), "none": ()}
        self.missing.side_effect = lambda mode, engine, enhancement, *rest: tools[enhancement]
        for language, mode, engine, reason in (
                ("en", 0, "loopmap", "Install first · COLMAP, prior-pose-refine. Or set Enhancement to Off."),
                ("zh", 3, "studio", "請先安裝 · 模型環境、COLMAP、prior-pose-refine。也可以將重建強化設為關閉。")):
            with self.subTest(language=language):
                view, tr = self.plugin.CapturePanel(), localization.translator(language)
                view.mode, view.engine, view.source, view._pending = mode, engine, "/input.mp4", "build"
                view.confirmed["loopmap"] = True
                view.controls(ui, flow, tr)
                self.assertEqual((view._actions["reason"], view._actions["can_build"]), (reason, False))
                flow.prepare.assert_not_called()
                view.enhancement = view.panorama_method = "none"
                view._pending = "build"
                view.controls(ui, flow, tr)
                self.assertTrue(view._actions["can_build"])
                self.assertEqual(flow.prepare.call_args.kwargs["enhancement"], "none")
                flow.prepare.reset_mock()

    def test_setup_is_checked_again_after_a_change_or_two_seconds(self):
        view = self.plugin.CapturePanel()
        view.source = "/photos"
        clock = self.plugin.panels.main_panel.time
        with patch.object(clock, "monotonic", return_value=100) as now:
            self.missing.return_value = ("colmap",)
            for _ in range(3):
                self.assertEqual(view.missing("photos", "refine", "loopmap"), (("colmap",), False))
            # Once with the enhancement and once without it.
            self.assertEqual(self.missing.call_count, 2)
            view.missing("photos", "none", "loopmap")
            self.assertEqual(self.missing.call_count, 3)
            self.missing.return_value = ()
            now.return_value = 102
            self.assertEqual(view.missing("photos", "none", "loopmap"), ((), False))

    def test_guide_links_match_headings_in_both_languages(self):
        localization, panel = self.plugin.panels.localization, self.plugin.panels.main_panel
        self.assertLessEqual({section for _, section in panel.SETUP.values()}, localization.GUIDES.keys())
        for section in localization.GUIDES:
            for language in ("en", "zh"):
                with self.subTest(section=section, language=language):
                    page, _, anchor = localization.guide_url(language, section).partition("#")
                    self.assertTrue(page.startswith(localization.SITE))
                    text = (ROOT / page.removeprefix(localization.SITE)).read_text(encoding="utf-8")
                    titles = re.findall(r"^#{1,6} (.+)$", text, re.M)
                    self.assertIn(unquote(anchor), {
                        re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-") for title in titles})

    def test_running_job_says_where_the_result_will_open(self):
        view, flow, ui = self.plugin.CapturePanel(), self.plugin.Workflow(), self.form()
        flow.state = "working"
        for generation, text in ((3, "opens here automatically"), (None, "click Import dataset")):
            flow.auto_generation = generation
            view.controls(ui, flow, str)
            self.assertIn(text, ui.text_wrapped.call_args.args[0])
        ui.reset_mock()
        flow.cancel.set()
        view.controls(ui, flow, str)
        ui.text_wrapped.assert_not_called()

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
        view.video_range, view.start, view.end = 1, 20, 5
        view.draw(ui)
        flow.prepare.assert_not_called()
        view.end = 25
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
        flow, ui = Mock(busy=False, state="idle"), self.form()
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
        view.video_range, view.start, view.end = 1, 2, 20
        view.slam_width, view.dense = 1, True
        flow = Mock(busy=False, state="idle")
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

    def test_panorama_options_require_only_the_selected_model_and_leave_preview_native(self):
        view = self.plugin.CapturePanel()
        flow = self.plugin.Workflow()
        flow.prepare = Mock()
        ui = self.form()
        view.mode, view.engine, view.source = 3, "studio", "/file.360"
        view.panorama_method, view.add_depth = "prior", True
        view.confirmed["omega"] = True
        view.checkpoints["loopmap"] = "/authorized/model.safetensors"
        view._pending = "build"
        view.controls(ui, flow, str)
        self.assertFalse(view._actions["can_build"])
        self.assertTrue(view._actions["can_open"])
        flow.prepare.assert_not_called()
        view._pending = "preview"
        view.controls(ui, flow, str)
        args = flow.prepare.call_args.kwargs
        self.assertTrue(args["preview"])
        self.assertEqual((args["enhancement"], args["checkpoint"], args["acknowledged"]), ("none", "", False))
        view._pending = "build"
        view.confirmed["loopmap"] = True
        view.controls(ui, flow, str)
        args = flow.prepare.call_args.kwargs
        self.assertEqual((args["enhancement"], args["checkpoint"], args["acknowledged"]),
                         ("prior_loopmap", view.checkpoints["loopmap"], True))
        view.confirmed["loopmap"] = False
        view.source = "/file.INSV"
        view.controls(ui, flow, str)
        self.assertEqual(flow.prepare.call_args.kwargs["enhancement"], "none")
        self.assertTrue(view._actions["can_build"])
        self.assertEqual(view.panorama_option("video"), "none")
        view.mode, view.source, view.panorama_method, view.add_depth = 2, "/photos", "rig", False
        view.controls(ui, flow, str)
        self.assertEqual(flow.prepare.call_args.kwargs["enhancement"], "rig")
        self.assertTrue(view._actions["can_build"])

    def test_loopmap_video_range_reacts_to_fps_seam_avoidance_and_invalid_intervals(self):
        view, flow, ui = self.plugin.CapturePanel(), self.plugin.Workflow(), self.form()
        flow.prepare = Mock()
        view.mode, view.engine, view.source = 3, "loopmap", "/recording.360"
        view.confirmed["loopmap"] = view.avoid_seams = True
        view._pending = "build"
        view.estimate.select("spherical", view.source)
        view.estimate.stream = dict(duration="60", avg_frame_rate="30/1")
        view.estimate.free = 10 * 2**30
        view.controls(ui, flow, str)
        view.update_summary(flow, str)
        self.assertEqual(view._counts[:2], (120, 960))
        self.assertEqual(view._header["value2"], "960")
        self.assertGreater(view._counts[2], 10)
        view.video_range, view.start, view.end = 1, 10, 14
        view.model_fps = 3
        view.controls(ui, flow, str)
        self.assertEqual(view._counts, (12, 96, 1))
        args, kwargs = flow.prepare.call_args
        self.assertEqual((args[-1], kwargs["start"], kwargs["end"]), (None, 10, 14))
        view.model_fps = 7
        view.avoid_seams = False
        view.controls(ui, flow, str)
        self.assertEqual(view._counts, (28, 168, 4))
        view.end = 10
        view.controls(ui, flow, str)
        self.assertFalse(view._actions["can_build"])
        self.assertIn("End", view._actions["reason"])
        view.video_range, view.end = 0, 0
        view.controls(ui, flow, str)
        self.assertEqual(flow.prepare.call_args.kwargs["start"], 0)
        self.assertEqual(view._counts[:2], (420, 2520))

    def test_video_probe_updates_the_summary_without_reordering_controls(self):
        view = self.plugin.CapturePanel()
        view.source, view.mode = "/capture.360", 3
        view.enhancement = "refine"
        ui = self.form()
        view.model_settings(ui, "spherical", str)
        before = list(ui.method_calls)
        view.estimate.stream = dict(duration="173.7", avg_frame_rate="30000/1001")
        view.estimate.free = 10 * 2**30
        ui.reset_mock()
        view.model_settings(ui, "spherical", str)
        self.assertEqual(view._counts, (348, 2088, 36))
        self.assertEqual(ui.method_calls, before)
        view.video_range = 2
        view.avoid_seams = True
        ui.is_item_hovered.return_value = True
        view.model_settings(ui, "spherical", str)
        self.assertEqual(view._counts, (12, 96, 1))
        ui.set_tooltip.assert_any_call("Frame limit sets the count. FPS sets the spacing.")
        view.model_fps = 7
        view.model_settings(ui, "spherical", str)
        self.assertEqual(view._counts, (12, 96, 1))
        ui.text_wrapped.assert_any_call("Planned coverage · 1.57 s (0–1.57 s)")
        view.caps[("loopmap", "lens")] = 8
        view.model_settings(ui, "spherical", str)
        self.assertEqual(view._counts, (8, 64, 1))
        ui.text_wrapped.assert_any_call("Model input · 8 × 8 = 64 views")

    def test_video_limit_respects_native_fps_remaining_duration_and_batch_capacity(self):
        for index, mode in ((1, "video"), (3, "spherical")):
            with self.subTest(mode=mode):
                view, ui = self.plugin.CapturePanel(), self.form()
                view.mode, view.source, view.video_range = index, "/clip.mp4", 2
                view.model_fps, view.start = 10, 7
                view.estimate.select(mode, view.source)
                view.estimate.stream = dict(duration="10", avg_frame_rate="5/1")
                view.estimate.free = 7 * 2**30
                view.model_settings(ui, mode, str)
                self.assertIn("frames from 7 s", view.plan(str))
                ui.text_wrapped.assert_any_call("Planned coverage · 2.80 s (7–9.80 s)")
                self.assertEqual(view._counts[0], 15)
                if mode == "spherical":
                    self.assertGreater(view._counts[2], 1)
                    ui.text_wrapped.assert_any_call("Automatic batching · Up to 60 views per batch.")
                view.start = 15
                view.model_settings(ui, mode, str)
                ui.text_wrapped.assert_any_call("No frames expected in this range.")
                self.assertEqual(view._counts, (0, 0, 0))

    def test_estimates_remain_advisory_and_idling_panel_redraws_until_ready(self):
        self.plugin.on_load()
        self.addCleanup(self.plugin.on_unload)
        view, flow, ui = self.plugin.CapturePanel(), self.plugin.flow, self.form()
        flow.prepare = Mock()
        view.source = "/changing"
        view.confirmed["loopmap"] = True
        view.enhancement = "refine"
        view.estimate.select("photos", view.source)
        view.estimate.stream = {"photos": 1}
        view._pending = "build"
        view.draw_workflow(ui, flow, str)
        self.assertTrue(view.estimate.waiting)
        self.lf.ui.request_redraw.assert_called_with(.25)
        self.assertEqual(view._counts[0], 1)
        flow.prepare.assert_called_once()
        view.estimate.select("", "")
        self.assertFalse(view.estimate.waiting)

    def test_estimate_ignores_stale_probes_and_never_calls_studio_from_background(self):
        view = self.plugin.CapturePanel()
        estimate = view.estimate
        estimate.select("spherical", "/second.360")
        estimate.pending = True
        estimate.results.put((("spherical", "/first.360"), {"duration": "123"}, None))
        self.assertFalse(estimate.advance())
        sampling = self.plugin.panels.estimate.Sampling(1, avoid_seams=True)
        self.assertIsNone(estimate.counts("loopmap", sampling, 8))
        estimate.pending = True
        estimate.results.put((("spherical", "/second.360"), {"duration": "12"}, 7 * 2**30))
        self.assertTrue(estimate.advance())
        self.assertEqual(estimate.counts("loopmap", sampling, 8), (12, 96, 3))

    def test_background_probe_counts_exactly_the_files_used_for_both_photo_sources(self):
        mod = self.plugin.panels.estimate
        with tempfile.TemporaryDirectory() as tmp, patch.object(mod, "_free_memory", return_value=10 * 2**30):
            folder = Path(tmp)
            for file in ("view10.JPG", "view2.jpg", "view3.png", "info.txt", "movie.mp4"):
                (folder / file).touch()
            (folder / "album.jpg").mkdir()
            (folder / "album.jpg" / "nested.png").touch()
            files = mod.bridge.photo_files(folder)
            self.assertEqual([p.name for p in files], ["view2.jpg", "view3.png", "view10.JPG"])
            estimate = mod.CaptureEstimate()
            for mode, width in (("photos", 1), ("panorama", 6)):
                estimate.select(mode, tmp)
                with patch.object(mod.threading, "Thread") as thread, \
                        patch.object(mod.time, "monotonic", return_value=estimate.ready_at + 1):
                    self.assertFalse(estimate.advance())
                    thread.return_value.start.assert_called_once()
                    task = thread.call_args.kwargs
                    task["target"](*task["args"])
                self.assertTrue(estimate.advance())
                self.assertFalse(estimate.waiting)
                for limit, count in ((None, 3), (2, 2), (10, 3)):
                    sample = mod.Sampling(fps=2, limit=limit)
                    self.assertEqual(estimate.counts("loopmap", sample, width), (count, count * width, 1))

    def test_video_probe_keeps_a_duration_without_vram_or_a_known_gpu(self):
        mod = self.plugin.panels.estimate
        with tempfile.TemporaryDirectory() as tmp, patch.object(mod.bridge, "probe") as probe, \
                patch.object(mod.subprocess, "run") as command, patch.dict(mod.os.environ, clear=True):
            source = Path(tmp) / "take.mp4"
            source.touch()
            stream = dict(duration="173.7", avg_frame_rate="30000/1001", index=0, width=1920, height=1080)
            probe.return_value = [stream]
            command.return_value.stdout = b"1234\n5678\n"
            result = mod.SimpleQueue()
            key = ("video", str(source))
            mod._inspect(key, result)
            self.assertEqual(result.get_nowait(), (key, stream, None))
            mod.os.environ["CUDA_VISIBLE_DEVICES"] = "1,0"
            command.return_value.stdout = b"8192\n"
            self.assertEqual(mod._free_memory(), 8 * 2**30)
            self.assertIn("--id=1", command.call_args.args[0])
            command.side_effect = OSError()
            self.assertIsNone(mod._free_memory())
            probe.side_effect = ValueError("unreadable")
            mod._inspect(key, result)
            self.assertEqual(result.get_nowait(), (key, {}, None))

    def test_new_source_resets_custom_frame_limits_and_time_range(self):
        view, ui = self.plugin.CapturePanel(), self.form()
        view.video_range, view.photo_range, view.end = 2, 1, 40
        view.start, view.avoid_seams = 4, True
        ui.combo.side_effect = lambda label, index, choices: (True, 3 if label == "Source" else index)
        view.source_fields(ui, str)
        self.assertEqual((view.video_range, view.photo_range, view.start, view.end), (0, 0, 0, 0))
        self.assertFalse(view.avoid_seams)

    def test_model_panoramas_can_go_straight_to_prior_refinement(self):
        for mode, engine, source, seam, count in ((3, "loopmap", "/recording.360", False, 16),
                                                   (3, "loopmap", "/recording.360", True, 12),
                                                   (2, "omega", "/photos", False, 4)):
            with self.subTest(engine=engine, seam=seam):
                view, flow, ui = self.plugin.CapturePanel(), self.plugin.Workflow(), self.form()
                view.mode, view.engine, view.source = mode, engine, source
                view.avoid_seams, view._pending = seam, "build"
                view.video_range, view.photo_range = 2, 1
                flow.prepare = Mock()
                ui.combo.side_effect = lambda label, index, items: (
                    (True, items.index("Pose refinement")) if label == "Enhancement" else (False, index))
                view.controls(ui, flow, str)
                self.assertFalse(view._actions["can_build"])
                self.assertFalse(view._actions["show_preview"])
                flow.prepare.assert_not_called()
                view.confirmed[engine] = True
                view.controls(ui, flow, str)
                args, kwargs = flow.prepare.call_args
                self.assertEqual((args[-3], args[-1], kwargs["avoid_seams"]), (engine, count, seam))
                self.assertEqual(kwargs["enhancement"], "refine")
                self.assertIsNone(kwargs["slam"])
                self.assertIn("Pose refinement", view.plan(str))
                view.caps[engine, "lens" if seam else "cube"] = 2
                view.controls(ui, flow, str)
                self.assertEqual(view._actions["reason"], "Use at least three panoramas")
                flow.prepare.assert_called_once()

    def test_panorama_summary_retains_slam_counts_after_worker_and_shows_actual_outcome(self):
        flow, view = self.plugin.Workflow(), self.plugin.CapturePanel()
        view.mode, view.engine = 3, "studio"
        flow.started, flow.state = 10, "working"
        events = ["Tracked frames · 300 · 0.95 px RMSE", "Exported views · 96 · 16 groups"]
        events += [f"Worker stage {n}" for n in range(9)]
        events += ["Poses refined · 90 / 96", "LoopMap points added · 4,321"]
        for n, event in enumerate(events):
            flow.events.put(("progress", (10+n, event)))
        flow.tick(self.lf)
        flow.finished, flow.state = 65, "ready"
        view.update_summary(flow, self.plugin.panels.localization.translator("zh-TW"))
        self.assertEqual(view._header["caption"], "已精修姿態 · LoopMap 補點 4,321 個")
        self.assertEqual((view._header["value1"], view._header["value3"]), ("96", "0.95 px"))
        flow.reconstruction_summary = {"Kept original face poses": "Refinement failed · matching.log"}
        view.update_summary(flow, self.plugin.panels.localization.translator("zh-TW"))
        self.assertEqual(view._header["caption"], "沿用原始姿態 · 精修失敗 · matching.log")
        flow.reconstruction_summary = {"Kept original face poses": "", "LoopMap skipped": "Insufficient depth agreement"}
        view.update_summary(flow, str)
        self.assertEqual(view._header["caption"], "Kept original face poses · LoopMap skipped")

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

    def test_result_counts_cache_hits_even_when_one_tick_drains_the_whole_log(self):
        view, flow = self.plugin.CapturePanel(), self.plugin.Workflow()
        flow.started, flow.state = 0, "working"
        for i in range(60):
            flow.events.put(("progress", (i, "Reusing batch · 96 views")))
        for i in range(7):
            flow.events.put(("progress", (60 + i, f"Final step {i}")))
        flow.tick(self.lf)
        self.assertFalse(any(title == "Reusing batch" for _, title, _ in flow.history))
        for state, lang, message in (("ready", "en", "Cache hits · 60"), ("done", "zh-TW", "快取命中 · 60")):
            flow.state = state
            ui = self.form()
            view.result(ui, flow, self.plugin.panels.localization.translator(lang))
            ui.text_wrapped.assert_any_call(message)

    def test_ready_caption_preserves_the_actual_enhancement_result(self):
        view = self.plugin.CapturePanel()
        for event, localized in (("Poses refined", "已精修姿態"),
                                 ("Kept original poses · Refinement failed · matching.log", "沿用原始姿態 · 精修失敗 · matching.log"),
                                 ("Kept original poses · Needs at least three views", "沿用原始姿態 · 至少需要三張影像"),
                                 ("RoMa extra points · 5,151", "RoMa 新增點數 · 5,151"),
                                 ("RoMa extra points · 0", "RoMa 新增點數 · 0")):
            flow = self.plugin.Workflow()
            flow.started, flow.state = 10, "working"
            flow.events.put(("progress", (11, event)))
            flow.events.put(("progress", (12, "Validating COLMAP dataset")))
            flow.tick(self.lf)
            flow.finished, flow.state = 13, "ready"
            view.update_summary(flow, str)
            self.assertEqual(view._header["caption"], event)
            view.update_summary(flow, self.plugin.panels.localization.translator("zh-TW"))
            self.assertEqual(view._header["caption"], localized)

    def test_finished_summary_shows_wall_times_and_worker_device_in_both_languages(self):
        flow, view = self.plugin.Workflow(), self.plugin.CapturePanel()
        flow.started, flow.state = 0, "working"
        flow.events.put(("progress", (1, "GPU · Example GPU · 10.1 / 11.5 GiB free")))
        for i in range(7):
            flow.events.put(("progress", (2 + i, f"Step {i}")))
        flow.tick(self.lf)
        flow.finished, flow.import_seconds, flow.train_seconds = 232, 1.5, 35
        flow.iteration = flow.iterations = 15000
        flow.splats = 396770
        flow.state, flow.message = "done", "Training complete"
        for lang, labels, timing, device in (
            ("en", ["Total", "Train", "Splats"], "Preparation 03:52 · Import 1.5 s", "Worker GPU"),
            ("zh-TW", ["總計", "訓練", "高斯點數"], "資料準備 03:52 · 匯入 1.5 秒", "重建端 GPU"),
        ):
            tr = self.plugin.panels.localization.translator(lang)
            view.update_summary(flow, tr)
            self.assertEqual([view._header[f"key{i}"] for i in (1, 2, 3)], labels)
            self.assertEqual([view._header[f"value{i}"] for i in (1, 2, 3)], ["04:28", "00:35", "396,770"])
            ui = self.form()
            view.result(ui, flow, tr)
            self.assertEqual([c.args[0] for c in ui.text_wrapped.call_args_list],
                             [timing, device + " · Example GPU"])
            flow.project = Path("/run/scene.licht")
            view.result(ui, flow, tr)
            self.assertIn(tr("Files"), ui.text_wrapped.call_args.args[0])
            flow.project = None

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
        self.assertNotIn("Total", view._header.values())
        ui = self.form()
        view.result(ui, flow, str)
        ui.text_wrapped.assert_not_called()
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

    def test_model_steps_separate_the_job_from_individual_percentages(self):
        view = self.plugin.CapturePanel()
        view.mode = 3
        view.enhancement = "refine"
        events = ("Checking source", "Checking panorama worker", "Verifying local model weights",
                  "Sampling panoramas", "Checking GPU memory", "Checking image overlap", "Processing section",
                  "LoopMap batch", "Reusing batch", "LoopMap batch", "Loading model on GPU",
                  "Aligning batches", "Exporting COLMAP dataset", "Preparing high-resolution faces",
                  "Extracting features", "Selecting overlapping views", "Matching features",
                  "Triangulating points", "Refining poses", "Triangulating points", "Checking refined poses",
                  "Saving enhanced dataset", "Validating COLMAP dataset", "Poses refined")
        stages = [view.model_step(title) for title in events]
        self.assertEqual(stages, sorted(stages))
        self.assertEqual(stages[-1], (14, 14))
        for outcome in ("Kept original face poses", "Kept original poses"):
            self.assertEqual(view.model_step(outcome), stages[-1])
        view.enhancement = "roma"
        self.assertEqual(view.model_step("Checking feature support"), (9, 11))
        self.assertEqual(view.model_step("RoMa matching"), (10, 11))
        view.engine = "studio"
        self.assertIsNone(view.model_step("Refining poses"))

    def test_progress_titles_match_between_workers_workflow_panel_and_translations(self):
        """Titles are the only link between a stage and its display. Renaming one side must fail here."""
        panel, localization = self.plugin.panels.main_panel, self.plugin.panels.localization
        sources = [path.relative_to(ROOT).as_posix() for path in (*ROOT.glob("*.py"), *ROOT.glob("worker/*.py"))]
        reported = {name: reported_titles(name) for name in sources}
        reported["slam_progress.py"].update(self.plugin.slam_progress.SlamProgress.STAGES.values())
        produced = set().union(*reported.values())
        model_steps = {title for step in (*panel.MODEL_STEPS, panel.FINAL_STEP) for title in step}
        refine_steps = {title for steps in panel.ENHANCEMENT_STEPS.values() for step in steps for title in step}

        # Every title the panel looks for must still be reported by some stage.
        for consumer, titles in (("MODEL_STEPS", model_steps), ("ENHANCEMENT_STEPS", refine_steps),
                                 ("workflow.py", compared_titles("workflow.py")),
                                 ("panels/summary.py", compared_titles("panels/summary.py"))):
            with self.subTest(consumer=consumer):
                self.assertTrue(titles)
                self.assertEqual(titles - produced, set())

        # A title from the model route without a step would clear the job bar while that stage runs.
        errors = {"Not enough GPU memory to load the model."}
        for name in ("models.py", "bridge.py", "worker/predict.py", "worker/geometry.py", "worker/sequence.py",
                     "worker/batching.py", "worker/native_refine.py", "worker/enhance.py", "worker/panorama.py"):
            with self.subTest(producer=name):
                self.assertTrue(reported[name])
                self.assertEqual(reported[name] - model_steps - refine_steps - errors, set())

        tr = localization.translator("zh-TW")
        self.assertEqual({title for title in produced if tr(title) == title}, {"GPU"})

    def test_live_activity_and_cleanup(self):
        self.plugin.on_load()
        self.addCleanup(self.plugin.on_unload)
        flow = self.plugin.flow
        view, doc = self.plugin.CapturePanel(), Mock()
        view.enhancement = "none"
        view.on_mount(doc)
        doc.create_data_model.return_value.bind_event.assert_called_once_with("submit", view.submit)
        handle = doc.create_data_model.return_value.get_handle.return_value
        view.refresh_progress()
        handle.request_update.assert_not_called()
        flow.started, flow.state = 10.0, "working"
        for n, msg in enumerate(["Starting local worker · 12 × 8 = 96 (384px)",
                                 "Preparing model images · 8 / 96", "Preparing model images · 96 / 96",
                                 "Checking GPU memory"]):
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
        flow.events.put(("progress", (14, "Processing section · 2 / 6 · 576 views")))
        flow.events.put(("progress", (14, "LoopMap batch · 3 / 7 · 96 views")))
        flow.tick(self.lf)
        view.update_summary(flow, str)
        self.assertEqual(view._header["badge"], "Step 7 of 9")
        self.assertEqual(view._header["title"], "LoopMap batch")
        self.assertIn("3 / 7 · 96 views", view._header["caption"])
        self.assertEqual((view._header["key2"], view._header["value2"]), ("Section", "2 / 6"))
        self.assertEqual((view._header["key3"], view._header["value3"]), ("Overall batch", "10 / 42"))
        view.update_summary(flow, self.plugin.panels.localization.translator("zh-TW"))
        self.assertIn("3 / 7 · 96 個視角", view._header["caption"])
        view.engine = "omega"
        flow.events.put(("progress", (15, "VGGT-Omega batch · 2 / 3 · 24 views")))
        flow.tick(self.lf)
        view.update_summary(flow, str)
        self.assertEqual(view._header["badge"], "Step 7 of 9")
        self.assertEqual(view._header["title"], "VGGT-Omega batch")
        self.assertIn("2 / 3 · 24 views", view._header["caption"])
        self.assertEqual(self.plugin.panels.localization.translator("zh")("VGGT-Omega batch"), "VGGT-Omega 批次")
        view.enhancement = "refine"
        flow.events.put(("progress", (16, "Preparing high-resolution photos · 4 / 24")))
        flow.tick(self.lf)
        view.update_summary(flow, self.plugin.panels.localization.translator("zh-TW"))
        self.assertEqual(view._header["progress_pct"], 64)
        self.assertEqual(view._header["title"], "正在準備高解析照片")
        self.assertIn("4 / 24", view._header["caption"])
        flow.events.put(("progress", (17, "Matching features · 1,510 pairs · CUDA · 1 / 4 · 25%")))
        flow.tick(self.lf)
        view.update_summary(flow, self.plugin.panels.localization.translator("zh-TW"))
        self.assertEqual(view._header["badge"], "第 11 步，共 14 步")
        self.assertEqual(view._header["progress_pct"], 79)
        self.assertEqual((view._header["key2"], view._header["value2"]), ("本步進度", "25%"))
        self.assertIn("1,510 組影像對", view._header["caption"])
        view.on_unmount(doc)
        self.lf.ui.remove_tick_callback.assert_called_once_with(view._callback)
        doc.remove_data_model.assert_called_once_with("capture_bridge_progress")

    def test_distorted_cameras_offer_an_explicit_correction_before_training(self):
        view, flow, ui = self.plugin.CapturePanel(), self.plugin.Workflow(), self.form()
        flow.state, flow.lens_action = "ready", "undistort"
        flow.enable_undistort, flow.train = Mock(), Mock()
        tr = self.plugin.panels.localization.translator("zh-TW")
        view.update_summary(flow, tr)
        self.assertEqual(view._header["title"], "請選擇鏡頭校正方式")
        ui.button_styled.side_effect = lambda label, *_: label in ("啟用畸變校正", "開始訓練")
        view.result(ui, flow, tr)
        flow.enable_undistort.assert_called_once_with(self.lf)
        flow.train.assert_not_called()
        flow.lens_action = "studio"
        view.result(ui, flow, tr)
        flow.train.assert_not_called()
        flow.lens_action = ""
        view.update_summary(flow, tr)
        self.assertEqual(view._header["title"], "可以開始訓練")
        view.result(ui, flow, tr)
        flow.train.assert_called_once_with(self.lf)

    def test_batch_position_stays_visible_during_load_inference_and_reuse(self):
        view, flow = self.plugin.CapturePanel(), self.plugin.Workflow()
        flow.started, flow.state = 0, "working"

        def report(*events):
            for event in events:
                flow.events.put(("progress", (10, event)))
            flow.tick(self.lf)
            view.update_summary(flow, str)
            card = view._header
            self.assertEqual(card["title"], events[-1].partition(" · ")[0])
            metrics = {card[f"key{i}"]: card[f"value{i}"] for i in (1, 2, 3)}
            return metrics.get("Overall batch")

        self.assertEqual(report("Processing section · 1 / 6 · 576 views", "LoopMap batch · 1 / 10 · 96 views",
                                "Loading model on GPU"), "1 / 60")
        self.assertEqual(report("LoopMap refinement · 4 passes"), "1 / 60")
        self.assertIsNone(report("Exporting COLMAP dataset"))

        flow = self.plugin.Workflow()
        flow.started, flow.state, view.engine = 0, "working", "omega"
        self.assertEqual(report("VGGT-Omega batch · 1 / 6 · 24 views", "Reusing batch · 24 views"), "1 / 6")
        self.assertEqual(report("VGGT-Omega batch · 2 / 6 · 24 views", "Loading model on GPU"), "2 / 6")
        self.assertEqual(report("VGGT-Omega inference"), "2 / 6")
        self.assertIsNone(report("Aligning batches · 6 / 6"))

    def test_aggregate_batches_survive_cache_hits_and_reset_on_replanning(self):
        view, flow = self.plugin.CapturePanel(), self.plugin.Workflow()
        flow.started, flow.state = 0, "working"

        def report(*titles):
            for title in titles:
                flow.events.put(("progress", (10, title)))
            flow.tick(self.lf)
            view.update_summary(flow, self.plugin.panels.localization.translator("zh-TW"))
            return view._header["key3"], view._header["value3"]

        self.assertEqual(report("Processing section · 2 / 6 · 576 views", "LoopMap batch · 3 / 10 · 96 views",
                                "Reusing batch · 96 views"), ("累計批次", "13 / 60"))
        self.assertEqual(report("Retrying alignment", "LoopMap batch · 1 / 12 · 96 views"), ("", ""))
        self.assertEqual(report("Retrying smaller batches · 64 views", "LoopMap batch · 1 / 4 · 64 views"), ("", ""))
        self.assertEqual(report("Processing section · 1 / 5 · 192 views", "VGGT-Omega batch · 1 / 12 · 24 views"),
                         ("累計批次", "1 / 60"))

    def test_localized_controls_and_placeholders(self):
        tr = self.plugin.panels.localization.translator("zh-TW")
        tree = ast.parse("\n".join((ROOT / "panels" / name).read_text(encoding="utf-8")
                                   for name in ("main_panel.py", "summary.py")))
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
