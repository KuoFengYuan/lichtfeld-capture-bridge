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
        flow = self.plugin.flow
        view = panel()
        ui = Mock()
        ui.combo.side_effect = lambda label, index, items: (False, index)
        ui.path_input.side_effect = lambda label, path, folder: (False, path)
        ui.slider_int.side_effect = lambda label, value, low, high: (False, value)
        ui.button.return_value = False
        for lang, label in [("en", "Reconstruct"), ("zh", "開始重建"), ("de", "Reconstruct")]:
            self.lf.ui.get_current_language.return_value = lang
            view.draw(ui)
            ui.button.assert_called_with(label)
        self.plugin.on_unload()
        self.lf.unregister_class.assert_called_once_with(panel)
        self.assertTrue(flow.cancel.is_set())
        self.assertIsNone(self.plugin.flow)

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
