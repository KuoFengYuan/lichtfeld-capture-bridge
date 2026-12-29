# SPDX-License-Identifier: GPL-3.0-or-later
"""The one-command setup, without network access or real packages."""

from hashlib import sha256
from importlib import import_module
import io
from pathlib import Path
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import install


class InstallTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.share = Path(folder.name) / "share"
        for name, value in (("SHARE", self.share), ("ROOT", Path(folder.name) / "plugin")):
            change = patch.object(install, name, value)
            change.start()
            self.addCleanup(change.stop)
        self.commands = []
        self.fail = ()

    def run_command(self, *command, quiet=False, **variables):
        text = " ".join(map(str, (*command, *(f"{k}={v}" for k, v in variables.items()))))
        self.commands.append(text)
        return not any(part in text for part in self.fail)

    def setup(self, *arguments, colmap="/usr/bin/colmap"):
        output = io.StringIO()
        output.reconfigure = lambda **_: None
        with (patch.object(install, "run", self.run_command), patch.object(install, "colmap_works", lambda path: path == colmap),
              patch.object(install.shutil, "which", lambda name: "/usr/bin/" + name),
              patch.object(install, "fetch", lambda url, digest, target: target.touch()),
              patch.object(install, "verify", lambda path, *_: any("hf download" in c or "hf.exe download" in c
                                                                   for c in self.commands)),
              patch.object(install.sys, "version_info", (3, 12, 0)), redirect_stdout(output)):
            code = install.main(arguments)
        return code, output.getvalue()

    def test_paths_and_pins_match_the_plugin_and_the_manual_steps(self):
        plugin = types.ModuleType("bridge_install_test")
        plugin.__path__ = [str(ROOT)]
        with patch.dict(sys.modules, {plugin.__name__: plugin}):
            models = import_module(plugin.__name__ + ".models")
            with patch.object(Path, "home", return_value=Path("/home/user")):
                self.assertEqual(models.shared(), Path("/home/user/.local/share/lichtfeld-capture-bridge"))
                self.assertIn(".local/share/lichtfeld-capture-bridge",
                              (ROOT / "install.py").read_text(encoding="utf-8"))
        for language in ("setup.md", "setup.zh-TW.md"):
            guide = (ROOT / "docs" / language).read_text(encoding="utf-8")
            for pin in (install.TORCH[0], install.TORCH[-1], *install.REFINE_PACKAGES, *install.MODEL_PACKAGES,
                        *(commit for _, commit in install.MODEL_CODE.values()), install.HELPER.split("/")[-2]):
                self.assertIn(pin, guide)

    def test_setup_installs_every_part_and_can_run_again(self):
        code, text = self.setup()
        self.assertEqual(code, 0, text)
        self.assertIn("Restart LichtFeld Studio", text)
        joined = "\n".join(self.commands)
        for part in ("torch==2.9.1", "pycolmap==4.1.1", "hf download facebook/loopmap model.safetensors --revision"):
            self.assertIn(part, joined)
        self.assertTrue((self.share / "prior-pose-refine/prior_pose_refine.py").is_file())
        self.commands = [line for line in self.commands if "download" in line]
        self.assertEqual(self.setup()[0], 0)

    def test_slam_only_needs_no_model_account_or_torch(self):
        code, text = self.setup("--slam-only")
        self.assertEqual(code, 0, text)
        joined = "\n".join(self.commands)
        self.assertIn("pycolmap==4.1.1", joined)
        for part in ("torch==", "huggingface", "loopmap", "hf "):
            self.assertNotIn(part, joined)

    def test_one_problem_does_not_stop_the_other_parts(self):
        self.fail = ("hf download",)
        code, text = self.setup()
        self.assertEqual(code, 1)
        self.assertIn("Not ready: LoopMap weights", text)
        self.assertIn("https://huggingface.co/facebook/loopmap", text)
        self.assertNotIn("Not ready: COLMAP", text)
        self.assertNotIn("All set", text)

    def test_missing_venv_support_names_the_package_and_skips_the_weights(self):
        self.fail = ("-m pip",)
        with patch.object(install, "find_spec", return_value=None):
            code, text = self.setup()
        self.assertEqual(code, 1)
        self.assertIn("sudo apt install python3.12-venv", text)
        self.assertFalse(any("hf" in line.split()[0] for line in self.commands))

    def test_a_broken_environment_is_replaced_and_a_working_one_is_kept(self):
        for broken in (True, False):
            self.commands.clear()
            self.fail = ("-m pip --version",) if broken else ()
            with patch.object(install, "run", self.run_command), patch.object(install, "find_spec", return_value=True):
                install.environment()
            self.assertEqual(any("-m venv --clear" in line for line in self.commands), broken)

    def test_colmap_falls_back_to_the_cpu_build(self):
        if install.WINDOWS:
            self.skipTest("Windows uses the official ZIP.")
        self.share.mkdir(parents=True)
        self.fail = ("cuda*",)
        target = self.share / "colmap/bin/colmap"
        works = lambda path: path == target and any("cpu*" in line for line in self.commands)
        with (patch.object(install, "run", self.run_command), patch.object(install, "colmap_works", works),
              patch.object(install, "fetch", lambda url, digest, path: path.touch()),
              patch.object(install.platform, "machine", return_value="x86_64"),
              patch.object(install.shutil, "which", return_value=None), redirect_stdout(io.StringIO())):
            for driver, builds in (("13.2", ["cuda", "cpu"]), ("", ["cpu"])):
                self.commands.clear()
                with patch.object(install, "cuda_version", return_value=driver):
                    self.assertEqual(install.colmap(), target)
                self.assertEqual([line.split("colmap=4.1.1=")[1].split("*")[0] for line in self.commands], builds)
                self.assertTrue(self.commands[-1].endswith("CONDA_OVERRIDE_CUDA="))
        self.assertEqual(list(self.share.iterdir()), [])

    def test_colmap_3_is_not_accepted(self):
        for text, accepted in (("COLMAP 3.9.1 (Commit x)", False), ("COLMAP 4.1.1 (Commit x)", True), ("", False)):
            result = types.SimpleNamespace(stdout=text.encode())
            with patch.object(install.subprocess, "run", return_value=result):
                self.assertEqual(install.colmap_works("colmap"), accepted)

    def test_a_download_is_kept_only_when_its_checksum_matches(self):
        self.share.mkdir(parents=True)
        target = self.share / "file"
        with redirect_stdout(io.StringIO()):
            with patch.object(install, "urlopen", lambda *_, **__: io.BytesIO(b"changed")):
                with self.assertRaisesRegex(install.SetupError, "checksum"):
                    install.fetch("https://example.test/file", sha256(b"file").hexdigest(), target)
            self.assertEqual(list(self.share.iterdir()), [])
            with patch.object(install, "urlopen", lambda *_, **__: io.BytesIO(b"file")):
                install.fetch("https://example.test/file", sha256(b"file").hexdigest(), target)
        self.assertEqual(target.read_bytes(), b"file")


if __name__ == "__main__":
    unittest.main()
