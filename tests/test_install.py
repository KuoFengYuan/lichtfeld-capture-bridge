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

    def run_command(self, *command, quiet=False, explain=False, **variables):
        text = " ".join(map(str, (*command, *(f"{k}={v}" for k, v in variables.items()))))
        self.commands.append(text)
        return not any(part in text for part in self.fail)

    def setup(self, *arguments, colmap="/usr/bin/colmap"):
        output = io.StringIO()
        output.reconfigure = lambda **_: None
        with (patch.object(install, "run", self.run_command), patch.object(install, "colmap_works", lambda path: str(path) == colmap),
              patch.object(install.shutil, "which", lambda name: None if "missing" in name else "/usr/bin/" + name),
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

    def test_an_unusable_environment_is_moved_and_a_repairable_one_is_kept(self):
        folder = self.share / "venv"
        def command(*parts, quiet=False, **options):
            result = self.run_command(*parts, **options)
            # A repair makes the second pip check succeed.
            if "ensurepip" in parts and result and repaired:
                self.fail = ()
            return result

        for fail, repaired, moved in (((), False, False), (("-m pip --version",), True, False),
                                      (("-m pip --version",), False, True),
                                      (("-m pip --version", "ensurepip"), False, True),
                                      (("-m pip --version", "version_info"), False, True)):
            with self.subTest(fail=fail, repaired=repaired):
                folder.mkdir(parents=True, exist_ok=True)
                (folder / "own-package").touch()
                self.commands.clear()
                self.fail = fail
                with (patch.object(install, "run", command), patch.object(install, "find_spec", return_value=True),
                      redirect_stdout(io.StringIO()) as output):
                    install.environment()
                self.assertEqual(any("-m venv" in line for line in self.commands), moved)
                kept = [path for path in self.share.glob("venv-old-*") if str(path) in output.getvalue()]
                self.assertEqual(len(kept), moved)
                self.assertTrue(((kept or [folder])[0] / "own-package").is_file())
        self.assertEqual(len(list(self.share.glob("venv-old-*"))), 3)

    def colmap_folder(self):
        """A copy from an earlier installation, at the path the plugin prefers."""
        command = self.share / ("colmap/bin/colmap.exe" if install.WINDOWS else "colmap/bin/colmap")
        command.parent.mkdir(parents=True, exist_ok=True)
        command.touch()
        return command

    def test_a_broken_colmap_does_not_hide_the_working_one_on_path(self):
        command = self.colmap_folder()
        refine = sys.modules["worker.native_refine"]
        with (patch.object(install, "colmap_works", lambda path: path == "/usr/bin/colmap"),
              patch.object(install.shutil, "which", return_value="/usr/bin/colmap"),
              patch.object(Path, "home", return_value=self.share.parent), patch.dict(install.os.environ, clear=True),
              redirect_stdout(io.StringIO()) as output):
            installed = self.share.parent / ".local/share/lichtfeld-capture-bridge/colmap"
            installed.parent.mkdir(parents=True)
            with patch.object(install, "SHARE", installed.parent):
                command.parents[1].rename(installed)
                self.assertEqual(refine.find_colmap(), str(installed / "bin" / command.name))
                self.assertEqual(install.colmap(), "/usr/bin/colmap")
            self.assertEqual(refine.find_colmap(), "/usr/bin/colmap")
        self.assertFalse(installed.exists())
        self.assertIn("Using /usr/bin/colmap", output.getvalue())
        self.assertIn("CAPTURE_BRIDGE_COLMAP", output.getvalue())

    def test_a_working_installed_colmap_is_kept(self):
        command = self.colmap_folder()
        with (patch.object(install, "colmap_works", lambda path: True), patch.object(install.shutil, "which") as which):
            self.assertEqual(install.colmap(), command)
        which.assert_not_called()
        self.assertTrue(command.is_file())

    def test_an_old_colmap_on_path_is_not_reused(self):
        target = self.share / "colmap/bin/colmap"
        with (patch.object(install, "colmap_works", return_value=False), patch.object(install, "WINDOWS", False),
              patch.object(install, "install_colmap", return_value="CPU"),
              patch.object(install.platform, "machine", return_value="x86_64"),
              patch.object(install.shutil, "which", return_value="/usr/bin/colmap"),
              redirect_stdout(io.StringIO()) as output):
            self.assertEqual(install.colmap(), target)
        self.assertNotIn("/usr/bin/colmap", output.getvalue())

    def test_a_new_colmap_that_does_not_start_is_removed_and_explained(self):
        def installed(folder, command):
            self.colmap_folder()
            if error:
                raise error
            return ""

        for error, expected in ((None, install.SetupError), (OSError(28, "No space left on device"), OSError)):
            with (self.subTest(error=error), patch.object(install, "colmap_works", return_value=False),
                  patch.object(install, "install_colmap", installed),
                  patch.object(install.platform, "machine", return_value="x86_64"),
                  patch.object(install.shutil, "which", return_value=None)):
                with self.assertRaisesRegex(expected, "COLMAP did not start" if error is None else "No space left"):
                    install.colmap()
                self.assertFalse((self.share / "colmap").exists())

    def test_a_full_disk_is_reported_and_the_other_parts_continue(self):
        with patch.object(install, "colmap", side_effect=OSError(28, "No space left on device")):
            code, text = self.setup()
        self.assertEqual(code, 1)
        self.assertRegex(text, r"Not ready: COLMAP\. .*No space left on device.* Check the disk space")
        self.assertIn("[5/5] LoopMap weights", text)

    def test_environment_variables_that_replace_a_part_are_named(self):
        for value in ("", "/other/colmap"):
            with patch.dict(install.os.environ, {"CAPTURE_BRIDGE_COLMAP": value}):
                _, text = self.setup()
            self.assertEqual("CAPTURE_BRIDGE_COLMAP is set to /other/colmap" in text, bool(value))

    def test_an_environment_variable_the_plugin_cannot_use_is_not_ready(self):
        weights = self.share.parent / "weights"
        file = weights / "loopmap" / install.MODELS["loopmap"][2]
        file.parent.mkdir(parents=True)
        file.touch()
        missing = str(self.share.parent / "missing")
        for variable, value, options, ready in (
                ("CAPTURE_BRIDGE_WEIGHTS", str(weights), (), True), ("CAPTURE_BRIDGE_WEIGHTS", missing, (), False),
                ("CAPTURE_BRIDGE_WEIGHTS", str(weights), ("--model", "vggt-omega"), False),
                ("CAPTURE_BRIDGE_WEIGHTS", missing, ("--slam-only",), True),
                ("CAPTURE_BRIDGE_COLMAP", "/usr/bin/colmap", (), True), ("CAPTURE_BRIDGE_COLMAP", missing, (), False),
                ("CAPTURE_BRIDGE_PYTHON", sys.executable, (), True), ("CAPTURE_BRIDGE_PYTHON", missing, (), False),
                ("CAPTURE_BRIDGE_REFINE", missing, (), False)):
            with (self.subTest(variable=variable, value=value, options=options),
                  patch.dict(install.os.environ, {variable: value})):
                code, text = self.setup(*options)
                self.assertEqual(code, not ready, text)
                self.assertEqual(f"Not ready: {variable}. The plugin cannot use {value}" in text, not ready)
                self.assertEqual("All set" in text, ready)

    def test_a_failed_command_explains_itself_only_when_asked(self):
        for explain in (True, False):
            with redirect_stdout(io.StringIO()) as output:
                self.assertFalse(install.run(sys.executable, "-c", "raise SystemExit('the real reason')",
                                             quiet=True, explain=explain))
                self.assertFalse(install.run(self.share / "missing", quiet=True, explain=explain))
                self.assertTrue(install.run(sys.executable, "-c", "print('fine')", quiet=True, explain=explain))
            self.assertEqual("the real reason" in output.getvalue(), explain)
            self.assertNotIn("fine", output.getvalue())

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
            for driver, builds in (((13, 2), ["cuda", "cpu"]), ((12, 9), ["cuda", "cpu"]), ((12, 8), ["cpu"]), (None, ["cpu"])):
                self.commands.clear()
                with (patch.object(install, "cuda_version", return_value=driver),
                      redirect_stdout(io.StringIO()) as output):
                    self.assertEqual(install.colmap(), target)
                self.assertIn("Installed the CPU build", output.getvalue())
                self.assertEqual("supports CUDA 12.8" in output.getvalue(), driver == (12, 8))
                if len(builds) == 2:
                    self.assertIn("CONDA_OVERRIDE_CUDA={}.{}".format(*driver), self.commands[0])
                self.assertEqual([line.split("colmap=4.1.1=")[1].split("*")[0] for line in self.commands], builds)
                self.assertTrue(self.commands[-1].endswith("CONDA_OVERRIDE_CUDA="))
        self.assertEqual(list(self.share.iterdir()), [])

    def test_colmap_3_is_not_accepted(self):
        for text, accepted in (("COLMAP 3.9.1 (Commit x)", False), ("COLMAP 4.1.1 (Commit x)", True), ("", False)):
            result = types.SimpleNamespace(stdout=text.encode())
            with patch.object(install.subprocess, "run", return_value=result):
                self.assertEqual(install.colmap_works("colmap"), accepted)

    def test_weights_go_where_the_plugin_looks_and_must_match_the_checksum(self):
        plugin = types.ModuleType("bridge_weights_test")
        plugin.__path__ = [str(ROOT)]
        with patch.dict(sys.modules, {plugin.__name__: plugin}):
            models = import_module(plugin.__name__ + ".models")
        for engine, key in models.ENGINES.items():
            repository, revision, name, size, digest = install.MODELS[key]
            expected = self.share / "weights" / key / name
            with patch.object(models, "shared", lambda *parts: self.share.joinpath(*parts)):
                self.assertEqual(models.checkpoint_file(engine), expected)
            for accepted in (True, False):
                self.commands.clear()
                checks = []

                def verify(path, *pin):
                    checks.append((path, *pin[:2]))
                    return accepted and any(" download " in line for line in self.commands)

                with (self.subTest(key=key, accepted=accepted), patch.object(install, "run", self.run_command),
                      patch.object(install, "verify", verify), redirect_stdout(io.StringIO())):
                    if accepted:
                        install.weights(self.share / "venv/bin/python", key)
                    else:
                        with self.assertRaises(install.SetupError):
                            install.weights(self.share / "venv/bin/python", key)
                download, = (line for line in self.commands if " download " in line)
                for part in (repository, name, revision, str(expected.parent)):
                    self.assertIn(part, download)
                self.assertIn((expected, size, digest), checks)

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
