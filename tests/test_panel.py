# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the same class registration and draw calls used by the Studio plugin API."""

import ast
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from string import Formatter
import sys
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

    def test_load_draw_and_unload(self):
        panel = self.plugin.CapturePanel
        self.lf.register_class.assert_not_called()
        self.plugin.on_load()
        self.lf.register_class.assert_called_once_with(panel)
        self.lf.ui.add_tick_callback.assert_called_once_with(self.plugin._advance)
        flow = self.plugin.flow
        view = panel()
        ui = Mock()
        ui.combo.side_effect = lambda label, index, items: (False, index)
        ui.path_input.side_effect = lambda label, path, folder: (False, path)
        ui.slider_int.side_effect = lambda label, value, low, high: (False, value)
        ui.input_int.side_effect = lambda label, value: (False, value)
        ui.checkbox.side_effect = lambda label, value: (False, value)
        ui.button.return_value = False
        for lang, label in [("en", "Reconstruct"), ("zh", "開始重建"), ("de", "Reconstruct")]:
            self.lf.ui.get_current_language.return_value = lang
            view.draw(ui)
            ui.button.assert_called_with(label)
            ui.slider_int.assert_not_called()
            ui.text_wrapped.assert_any_call("全部照片" if lang == "zh" else "All photos")
            ui.text_wrapped.assert_any_call("分批 · 自動" if lang == "zh" else "Batching · Automatic")
        self.lf.ui.get_current_language.return_value = "en"
        view.engine = "omega"
        ui.reset_mock()
        view.draw(ui)
        ui.slider_int.assert_not_called()
        ui.combo.assert_any_call("Frame Limit", 0, ["All", "Custom"])
        ui.text_wrapped.assert_any_call("Batching · Automatic")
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
        ui.text_wrapped.assert_any_call("All sampled frames")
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
        flow.busy, flow.state = False, "prepared"
        ui.combo.side_effect = lambda label, index, items: (True, index)
        ui.path_input.side_effect = lambda label, value, folder: (True, value)
        ui.input_int.side_effect = lambda label, value: (False, value)
        ui.checkbox.side_effect = lambda label, value: (True, value)
        ui.slider_int.side_effect = lambda label, value, lo, hi: (True, value)
        ui.button.side_effect = lambda label: label == "Import dataset"
        view.controls(ui, flow, str)
        flow.load.assert_called_once_with(self.lf)
        self.assertEqual(view.source, "/captures/file.360")
        ui.slider_int.assert_called_with("Frame limit", 12, 2, 12)
        view.avoid_seams = False
        ui.button.side_effect = lambda label: label == "Reconstruct"
        view.controls(ui, flow, str)
        self.assertEqual(flow.prepare.call_args.args[-1], 16)
        self.assertFalse(flow.prepare.call_args.kwargs["avoid_seams"])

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

    def test_live_activity_and_cleanup(self):
        self.plugin.on_load()
        self.addCleanup(self.plugin.on_unload)
        flow = self.plugin.flow
        view, doc, ui = self.plugin.CapturePanel(), Mock(), Mock()
        view.on_mount(doc)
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
        view.progress(ui, flow, str)
        ui.progress_bar.assert_called_with(6 / 9, "Step 6 of 9")
        flow.events.put(("progress", (14, "LoopMap batch · 3 / 7 · 96 views")))
        flow.tick(self.lf)
        view.progress(ui, flow, str)
        ui.progress_bar.assert_called_with(7 / 9, "Step 7 of 9")
        ui.text_wrapped.assert_any_call("LoopMap batch · 3 / 7 · 96 views")
        view.engine = "omega"
        flow.events.put(("progress", (15, "VGGT-Omega batch · 2 / 3 · 24 views")))
        flow.tick(self.lf)
        ui.reset_mock()
        view.progress(ui, flow, str)
        ui.progress_bar.assert_called_with(7 / 9, "Step 7 of 9")
        ui.text_wrapped.assert_any_call("VGGT-Omega batch · 2 / 3 · 24 views")
        self.assertEqual(self.plugin.panels.localization.translator("zh")("VGGT-Omega batch"), "VGGT-Omega 批次")
        flow.events.put(("progress", (16, "Preparing high-resolution photos · 4 / 24")))
        flow.tick(self.lf)
        ui.reset_mock()
        view.progress(ui, flow, self.plugin.panels.localization.translator("zh-TW"))
        self.assertEqual(ui.progress_bar.call_args.args[0], 8 / 9)
        ui.text_wrapped.assert_any_call("正在準備高解析照片 · 4 / 24")
        view.on_unmount(doc)
        self.lf.ui.remove_tick_callback.assert_called_once_with(view._callback)
        doc.remove_data_model.assert_called_once_with("capture_bridge_progress")

    def test_localized_controls_and_placeholders(self):
        tr = self.plugin.panels.localization.translator("zh-TW")
        tree = ast.parse((ROOT / "panels/main_panel.py").read_text(encoding="utf-8"))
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
