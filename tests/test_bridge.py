# SPDX-License-Identifier: GPL-3.0-or-later
import ast
import hashlib
import importlib
import io
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from types import ModuleType, SimpleNamespace
import threading
import unittest
from unittest.mock import Mock, patch

# Exercise non-UI modules without loading the embedded host.
package = ModuleType("capture_under_test")
package.__path__ = [str(Path(__file__).resolve().parents[1])]
sys.modules[package.__name__] = package
bridge = importlib.import_module(package.__name__ + ".bridge")
job_files = importlib.import_module(package.__name__ + ".job_files")
jobs = importlib.import_module(package.__name__ + ".reconstruction")
models = importlib.import_module(package.__name__ + ".models")
providers = importlib.import_module(package.__name__ + ".providers")
workflow = importlib.import_module(package.__name__ + ".workflow")


def studio_modules():
    """Follow relative imports from the plugin entry, including those deferred inside functions."""
    root = Path(__file__).resolve().parents[1]
    found, pending = set(), [("__init__",)]
    while pending:
        name = pending.pop()
        path = root.joinpath(*name).with_suffix(".py")
        if name in found or not path.is_file():
            continue
        found.add(name)
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.level:
                target = tuple(filter(None, (*name[:len(name) - node.level], *(node.module or "").split("."))))
                # Either form can name a module: from .worker import planning, from .worker.planning import x.
                pending += [target, *((*target, alias.name) for alias in node.names)]
    return sorted(".".join(name) for name in found - {("__init__",)})


def model(root, ext="bin"):
    sparse = root / "sparse/0"
    sparse.mkdir(parents=True)
    (root / "images").mkdir()
    (root / "images/one.jpg").write_bytes(b"image")
    for name in ["cameras", "images", "points3D"]:
        (sparse / f"{name}.{ext}").write_bytes(
            struct.pack("<Q", 1) + b"row" if ext == "bin" else b"# header\n1 row\n")
    return root


class Inputs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.stream = dict(index=0, width=2048, height=1024)

    def test_all_photos_and_custom_limit_preserve_natural_order(self):
        paths = [self.root / f"img{i}.jpg" for i in range(1, 626)]
        with (patch.object(Path, "iterdir", return_value=paths[::-1]),
              patch.object(Path, "is_file", return_value=True)):
            for limit in (None, 610):
                files = models.prepare_inputs("photos", self.root, self.root, 1, limit, None, 0)
                self.assertEqual(files, list(map(str, paths[:limit])))

    def test_panorama_limit_validates_only_the_selected_photos_in_capture_order(self):
        for name in ("view10.jpg", "view2.jpg", "view1.jpg", "poses.txt"):
            (self.root / name).touch()
        checked = []

        def probe(path):
            checked.append(path.name)
            return [dict(width=123 if path.name == "view10.jpg" else 2048, height=1024)]

        with patch.object(bridge, "probe", side_effect=probe):
            info = bridge.inspect("panorama", self.root, photo_limit=2)
            self.assertEqual(info["count"], 2)
            files = models.prepare_inputs("panorama", self.root, self.root, 1, 2, None, 0)
            self.assertEqual([Path(p).name for p in files], ["view1.jpg", "view2.jpg"])
            self.assertCountEqual(checked, ["view1.jpg", "view2.jpg"])
            with self.assertRaisesRegex(ValueError, "Photo 3"):
                bridge.inspect("panorama", self.root)

    def test_full_recording_and_time_range_do_not_truncate_at_the_old_panorama_limit(self):
        source = self.root / "input.mp4"
        source.touch()

        def decode(args, log, cancel, *, monitor, cwd):
            log.touch()
            for name in ("000001.jpg", "000002.jpg"):
                (cwd / "frames" / name).write_bytes(b"image")

        with (patch.object(bridge, "probe", return_value=[self.stream]),
              patch.object(bridge, "tool", return_value="ffmpeg"),
              patch.object(bridge, "run_command", side_effect=decode) as command):
            for limit in (None, 2400):
                bridge.sample("video", source, self.root / str(limit), fps=3, limit=limit, start=5)
                args = command.call_args.args[0]
                self.assertEqual(args[args.index("-ss") + 1], "5")
                self.assertIn("fps=3:start_time=0:round=up", args)
                if limit is None:
                    self.assertNotIn("-frames:v", args)
                else:
                    self.assertEqual(args[args.index("-frames:v") + 1], str(limit))
                data = bridge.sample("spherical", source, self.root / f"360-{limit}", limit=limit,
                                     start=2, end=10)
                args = command.call_args.args[0]
                self.assertIn("-t", args)
                self.assertEqual(args[args.index("-t") + 1], "8")
                self.assertEqual(data["end_seconds"], 10)
                self.assertEqual("-frames:v" in args, limit is not None)

    def test_sampling_reports_progress_and_explains_a_failed_decode(self):
        source = self.root / "input.mp4"
        source.touch()
        events = []

        def fail(args, log, cancel, *, monitor, cwd):
            for data in ("frame=1\n", "frame=1\nframe=3\n", "frame=1\nframe=3\n"):
                (cwd / "progress.txt").write_text(data)
                monitor(b"", final=False)
            raise RuntimeError("ffmpeg failed. See a log in the temporary folder")

        with (patch.object(bridge, "probe", return_value=[self.stream]),
              patch.object(bridge, "tool", return_value="ffmpeg"),
              patch.object(bridge, "run_command", side_effect=fail),
              self.assertRaisesRegex(ValueError, "FFmpeg decode")):
            bridge.sample("video", source, self.root / "out", limit=4, status=events.append)
        self.assertEqual([event.split(" · ")[1:] for event in events], [[], ["1 / 4", "25%"], ["3 / 4", "75%"]])
        self.assertFalse((self.root / "out").exists())

    def test_sampler_cli_uses_panel_defaults_and_exclusive_ranges(self):
        args = ["bridge.py", "spherical", "walk.360", "--output", "frames"]
        for extra, fps, start, end, limit in [
            ([], 2, 0, 0, None),
            (["--start", "7", "--end", "17", "--fps", "3"], 3, 7, 17, None),
            (["--start", "5", "--limit", "30"], 2, 5, 0, 30),
        ]:
            with (self.subTest(extra=extra), patch.object(sys, "argv", args + extra),
                  patch.object(sys, "stdout", io.StringIO()),
                  patch.object(bridge, "sample", return_value={"ready": True}) as sample):
                self.assertEqual(bridge.main(), 0)
                sample.assert_called_once_with("spherical", "walk.360", "frames", fps, limit,
                                               record_indices=True, start=start, end=end)
        with (patch.object(sys, "argv", args + ["--end", "20", "--limit", "10"]),
              patch.object(sys, "stderr", io.StringIO()), self.assertRaises(SystemExit)):
            bridge.main()

    def test_video_estimates_respect_source_rate_end_and_frame_cap(self):
        stream = dict(duration_ts=173700, time_base="1/1000", avg_frame_rate="30000/1001")
        self.assertEqual(bridge.estimated_frames(stream, 2), 348)
        self.assertEqual(bridge.estimated_frames(dict(nb_frames=100, avg_frame_rate="15/1"), 2), 14)
        self.assertEqual(bridge.estimated_frames(stream, 3, 10, 20), 30)
        self.assertEqual(bridge.estimated_frames(stream, 3, 171, 190), 9)
        self.assertEqual(bridge.estimated_frames(stream, 7, 0, 0, 12), 12)
        self.assertEqual(bridge.estimated_frames(dict(duration="1", avg_frame_rate="5/1"), 20), 5)
        self.assertEqual(bridge.estimated_frames({}, 2, 17, 25), 16)
        self.assertIsNone(bridge.estimated_frames({}, 2))
        for rate in ("0/0", "0/1", "N/A", None):
            self.assertEqual(bridge.estimated_frames(dict(duration="2", avg_frame_rate=rate), 2), 4)
        with self.assertRaisesRegex(ValueError, "End"):
            bridge.sample("spherical", self.root, self.root / "test", start=9, end=9)

    def test_irregular_timestamps_respect_the_half_open_video_range(self):
        native = bridge.sample_rate(dict(avg_frame_rate="30000/1001"), 30)
        self.assertEqual(bridge.select_indices(list(range(0, 10010, 1001)), "1/30000", native, None),
                         list(range(10)))
        pts = [100, 120, 202, 279, 288, 300, 340]
        self.assertEqual(bridge.select_indices(pts, "1/100", 2, None), [0, 2, 3, 5])
        self.assertEqual(bridge.select_indices(pts, "1/100", 2, None, start=1, end=2), [2, 3])
        self.assertEqual(bridge.select_indices(pts, "1/100", 2, None, start=1), [2, 3, 5])
        ids = bridge.select_indices(list(range(6002)), "1/30", 30, None)
        self.assertEqual(len(ids), 6002)
        expr = bridge.graph((0, 4), 30, ids)
        self.assertEqual(expr.count("eq(n"), 2 * len(ids))
        self.assertIn("if(lt(", expr)

    def test_projection_is_explicit(self):
        for mode, route in (("video", "perspective"), ("spherical", "equirectangular")):
            self.assertEqual(bridge.plan(mode, Path("p.MOV"), [self.stream])["route"], route)

    def test_reject_proxy_and_wrong_ratio(self):
        for path in ["p.lrv", "p.THM", "p.mp4"]:
            with self.assertRaises(ValueError):
                bridge.plan("spherical", Path(path), [dict(self.stream, height=900)])

    def test_max2_preserves_container_indices(self):
        common = dict(width=5888, height=1920, codec_name="hevc", pix_fmt="yuvj420p",
                      time_base="1/90000", start_pts=0, duration_ts=6000,
                      avg_frame_rate="30/1", nb_frames="2", tags={"handler_name": "GoPro H.265"})
        first, second = dict(common, index=0), dict(common, index=4)
        self.assertEqual(bridge.max2_tracks([second, first]), [0, 4])
        for bad in (dict(second, start_pts=2), dict(second, width=4096), dict(second, index=0)):
            with self.assertRaises(ValueError):
                bridge.max2_tracks([first, bad])

    def test_insv_does_not_go_to_generic_decoder(self):
        file = self.root / "CAM.INSV"
        file.touch()
        with patch.object(bridge, "probe", side_effect=AssertionError):
            self.assertEqual(bridge.inspect("spherical", file)["route"], "insta360")
            with self.assertRaises(ValueError):
                bridge.inspect("video", file)

    def test_panorama_checks_each_photo(self):
        for name in ["1.jpg", "2.jpg"]:
            (self.root / name).touch()
        def read_image(file):
            return [self.stream if file.stem == "1" else dict(self.stream, height=800)]

        with patch.object(bridge, "probe", side_effect=read_image):
            with self.assertRaisesRegex(ValueError, "Photo 2"):
                bridge.inspect("panorama", self.root)

    def test_missing_point_data(self):
        for ext in ["bin", "txt"]:
            root = model(self.root / ext, ext)
            self.assertEqual(jobs.validate_dataset(root), root)
            (root / f"sparse/0/points3D.{ext}").write_bytes(b"# header\n" if ext == "txt" else bytes(8))
            with self.assertRaises(ValueError):
                jobs.validate_dataset(root)

    def test_cancelled_or_overlapping_output(self):
        cancelled = threading.Event()
        cancelled.set()
        for event, error in [(cancelled, InterruptedError), (threading.Event(), ValueError)]:
            with self.assertRaises(error):
                jobs.reconstruct("photos", str(self.root), str(self.root / "out"), "studio",
                                 5, 20, event, lambda msg: None)
        self.assertFalse((self.root / "out").exists())

    def test_local_runtime_rejects_unconfirmed_or_corrupt_files(self):
        path = self.root / "wrong.pt"
        with self.assertRaises(PermissionError):
            models.runtime("omega", str(path), False, threading.Event())
        with self.assertRaisesRegex(ValueError, "checkpoint"):
            models.runtime("omega", str(path), True, threading.Event())
        path.write_bytes(b"bad")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            models.runtime("omega", str(path), True, threading.Event())

    def test_local_model_command_and_source_order(self):
        source = self.root / "photos"
        source.mkdir()
        for name in ("10.jpg", "2.jpg", "1.jpg"):
            (source / name).touch()
        for engine, key in models.ENGINES.items():
            path = self.root / key / "checkpoint"
            path.parent.mkdir()
            path.write_bytes(b"abc")
            spec = ("repo", "rev", "checkpoint", 3, hashlib.sha256(b"abc").hexdigest())

            def launch(cmd, log, cancel, *, status):
                self.assertEqual(cmd[:2], [sys.executable, "-I"])
                self.assertEqual(Path(cmd[2]).name, "predict.py")
                data = json.loads(Path(cmd[3]).read_text())
                self.assertEqual(data["layout"], "perspective")
                self.assertEqual(data["engine"], engine)
                self.assertEqual(data["checkpoint"], str(path))
                self.assertEqual([Path(p).name for p in data["images"]], ["1.jpg", "2.jpg"])
                model(log.parent / "dataset", "txt")

            env = dict(CAPTURE_BRIDGE_PYTHON=sys.executable, CAPTURE_BRIDGE_WEIGHTS=str(self.root))
            with (patch.dict(os.environ, env), patch.dict(models.MODELS, {key: spec}),
                  patch.object(jobs, "run_command", side_effect=launch)):
                ds, job = jobs.reconstruct("photos", str(source), str(self.root), engine, 2, 2,
                                           threading.Event(), Mock(), acknowledged=True)
            self.assertEqual(ds, job / "dataset")

    def test_batch_sizes_do_not_truncate_requested_media(self):
        for engine, cube, lens in (("loopmap", 16, 12), ("omega", 4, 3)):
            self.assertEqual(models.default_limit("cube", engine), cube)
            self.assertEqual(models.default_limit("lens", engine), lens)
            for mode, layout in (("panorama", "cube"), ("spherical", "lens"),
                                 ("photos", "perspective"), ("video", "perspective")):
                for limit in (None, 700):
                    files = ["frame"] * (704 if limit is None else limit)
                    with (self.subTest(engine=engine, mode=mode, limit=limit),
                          patch.object(models, "runtime", return_value=("python", "model")),
                          patch.object(models, "prepare_inputs", return_value=files) as prepare):
                        models.export_dataset(engine, self.root / "input.360", self.root, mode, 2, limit,
                                              threading.Event(), Mock(), Mock(), checkpoint="", acknowledged=True,
                                              avoid_seams=layout == "lens", start=0)
                        self.assertEqual(prepare.call_args.args[4], limit)
                        request = json.loads((self.root / "request.json").read_text())
                        self.assertEqual((request["layout"], request["images"]), (layout, files))
        self.assertEqual(models.image_edge(24), 512)
        self.assertEqual(models.image_edge(96), 384)

    def test_single_lens_adapter_rejects_rig_bundle_adjustment(self):
        self.assertIsNone(models.enhancement_resource("none", "panorama"))
        for mode in ("panorama", "spherical"):
            with self.assertRaisesRegex(ValueError, "Unsupported"):
                models.enhancement_resource("refine", mode)
        with patch.dict(os.environ, CAPTURE_BRIDGE_WEIGHTS=str(self.root)):
            with self.assertRaisesRegex(ValueError, "RoMa"):
                models.enhancement_resource("roma", "photos")

    def test_missing_setup_agrees_with_the_components_a_job_loads(self):
        share = self.root / ".local/share/lichtfeld-capture-bridge"
        tools = {}

        def add(path):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()

        with (patch.object(Path, "home", return_value=self.root), patch.dict(os.environ, clear=True),
              patch.object(models, "__file__", str(self.root / "plugin/models.py")),
              patch.object(models.shutil, "which", side_effect=tools.get)):
            check = models.missing_setup
            self.assertEqual(check("photos", "loopmap", "refine"), ("python", "loopmap", "colmap", "refine"))
            self.assertEqual(check("photos", "omega", "roma"), ("python", "omega", "roma"))
            self.assertEqual(check("spherical", "studio", "prior_loopmap", "", "/a.360"),
                             ("python", "loopmap", "colmap", "refine", "ffmpeg"))
            self.assertEqual(check("panorama", "studio", "rig", "", "/photos"), ("python", "ffmpeg"))
            # These jobs use Studio alone.
            for job in (("photos", "studio"), ("dataset", "loopmap"), ("photos", "capture_bridge.v1.custom"),
                        ("spherical", "studio", "none", "", "/a.insv")):
                self.assertEqual(check(*job), ())
            self.assertEqual(check("video", "studio", "none", "", "/a.mp4"), ("ffmpeg",))
            tools["ffprobe"] = "ffprobe"
            self.assertEqual(check("video", "studio", "none", "", "/a.mp4"), ())

            python = share / ("venv/Scripts/python.exe" if os.name == "nt" else "venv/bin/python")
            tools[str(python)] = str(python)
            weights = share / "weights/loopmap/model.safetensors"
            add(weights)
            self.assertEqual(models.checkpoint_file("loopmap"), weights)
            self.assertEqual(check("video", "loopmap", "none", "", "/a.mp4"), ("ffmpeg",))
            self.assertEqual(check("photos", "loopmap", "none", str(self.root / "typo")), ("loopmap",))
            self.assertEqual(check("spherical", "loopmap", "refine", "", "/a.360"), ("colmap", "refine", "ffmpeg"))
            # install.py puts COLMAP next to the environment. An explicit choice replaces it.
            installed = share / ("colmap/bin/colmap.exe" if os.name == "nt" else "colmap/bin/colmap")
            add(installed)
            self.assertEqual(models.find_colmap(), str(installed))
            os.environ["CAPTURE_BRIDGE_COLMAP"] = "other"
            self.assertIsNone(models.find_colmap())
            tools["other"] = "/other/colmap"
            self.assertEqual(models.find_colmap(), "/other/colmap")
            del os.environ["CAPTURE_BRIDGE_COLMAP"]
            installed.unlink()
            tools["colmap"] = "colmap"
            self.assertEqual(models.find_colmap(), "colmap")
            add(share / "ffmpeg")
            add(share / "prior-pose-refine/prior_pose_refine.py")
            self.assertEqual(check("spherical", "loopmap", "refine", "", "/a.360"), ())
            os.environ["CAPTURE_BRIDGE_REFINE"] = "external"
            self.assertEqual(check("photos", "loopmap", "refine"), ("refine",))
            tools["external"] = "external"
            self.assertEqual(check("photos", "loopmap", "refine"), ())
            self.assertEqual(check("panorama", "loopmap", "refine", "", "/photos"), ("refine",))
            # The external script searches PATH, so the installer's COLMAP does not help it.
            add(installed)
            del tools["colmap"]
            self.assertIsNotNone(models.find_colmap())
            self.assertEqual(check("photos", "loopmap", "refine"), ("colmap",))

            # Weights inside the plugin folder come first. An explicit setting replaces both.
            local = self.root / "plugin/weights/loopmap/model.safetensors"
            add(local)
            self.assertEqual(models.checkpoint_file("loopmap"), local)
            os.environ["CAPTURE_BRIDGE_WEIGHTS"] = str(self.root / "other")
            self.assertEqual(check("photos", "loopmap"), ("loopmap",))

    def test_installed_refiner_and_external_override(self):
        helper = self.root / ".local/share/lichtfeld-capture-bridge/prior-pose-refine/prior_pose_refine.py"
        helper.parent.mkdir(parents=True)
        helper.touch()
        external = self.root / "custom tool" / helper.name
        fallback = self.root / "path" / helper.name
        tools = {"colmap": "colmap", "prior-pose-refine": str(fallback), str(external): str(external)}
        with (patch.object(Path, "home", return_value=self.root),
              patch.dict(os.environ, clear=True),
              patch.object(models.shutil, "which", side_effect=tools.get),
              patch.object(models, "colmap_version", return_value=(4, 1, 1)),
              patch.object(models, "runtime", return_value=("python", "checkpoint")),
              patch.object(models, "prepare_inputs", return_value=["1", "2", "3"])):
            for route in ("installed", "override", "fallback"):
                with self.subTest(route=route):
                    if route == "override":
                        os.environ["CAPTURE_BRIDGE_REFINE"] = str(external)
                    elif route == "fallback":
                        del os.environ["CAPTURE_BRIDGE_REFINE"]
                        helper.unlink()
                    job = self.root / route
                    job.mkdir()
                    commands = {}

                    def run(command, log, cancel, **kwargs):
                        commands[log.name] = command
                        if log.name == "pairs.log":
                            (log.parent / "pairs.json").write_text(
                                json.dumps(dict(frames=3, selected=3, tolerance=.01)))
                        if log.name.startswith("triangulate_"):
                            output = Path(command[command.index("--output_path") + 1])
                            (output / "points3D.bin").write_bytes(struct.pack("<Q", 500))
                        if log.name == "verify.log":
                            log.write_text("Registered images: 3\n")

                    result = models.export_dataset("loopmap", self.root, job, "photos", 1, 3,
                                                   threading.Event(), Mock(), run, checkpoint="",
                                                   acknowledged=True, avoid_seams=False, start=0,
                                                   enhancement="refine")
                    self.assertEqual(result, job / "refined/dataset")
                    if route == "installed":
                        self.assertIn(str(helper), commands["merge.log"])
                    else:
                        expected = external if route == "override" else fallback
                        command = commands["enhancement.log"]
                        self.assertEqual(command[3:6], ["refine", str(job), str(expected)])
                        self.assertFalse(Path(command[6]).exists())

    def refine_job(self, name, *, images=3, native=True, cancel=None, refine=None, run=None):
        """Export with refinement. Returns the chosen dataset and the status messages."""
        job = self.root / name
        job.mkdir()
        helper = self.root / "helper.py"
        events = []

        def predict(command, log, *args, **kwargs):
            if log.name == "model.log":
                model(job / "dataset")
            elif run:
                run(log)

        with (patch.object(models, "runtime", return_value=("python", "checkpoint")),
              patch.object(models, "prepare_inputs", return_value=["1"] * images),
              patch.object(models, "_native_helper", return_value=helper if native else None),
              patch.object(models, "enhancement_resource", return_value=helper),
              patch.object(models, "refine", side_effect=refine) as started):
            result = models.export_dataset("loopmap", self.root, job, "photos", 1, 3, cancel or threading.Event(),
                                           events.append, predict, checkpoint="", acknowledged=True,
                                           avoid_seams=False, start=0, enhancement="refine")
        return result.relative_to(job).as_posix(), events, started

    def test_failed_refinement_keeps_the_original_reconstruction_and_says_why(self):
        for i, (error, reason) in enumerate((
                (RuntimeError("colmap failed. See /private/path/refined/work/matching.log"), "Refinement failed · matching.log"),
                (models.InsufficientSupport(), "Too few reliable matches"),
                (ValueError("Refinement did not retain the full capture."),
                 "Refinement failed · Refinement did not retain the full capture."),
                (OSError(28, "No space left on device"), "Refinement failed · [Errno 28] No space left on device"))):
            with self.subTest(reason=reason):
                result, events, _ = self.refine_job(f"native{i}", refine=error)
                self.assertEqual((result, events[-1]), ("dataset", f"Kept original poses · {reason}"))

        def fail(log):
            raise RuntimeError(f"python failed. See {log}")

        result, events, _ = self.refine_job("external", native=False, run=fail)
        self.assertEqual((result, events[-1]), ("dataset", "Kept original poses · Refinement failed · enhancement.log"))
        result, events, _ = self.refine_job("success")
        self.assertEqual(result, "refined/dataset")
        self.assertFalse(any("Kept original" in event for event in events))

    def test_two_photos_are_reconstructed_without_refinement(self):
        result, events, refine = self.refine_job("two", images=2)
        self.assertEqual((result, events[-1]), ("dataset", "Kept original poses · Needs at least three views"))
        refine.assert_not_called()

    def test_cancelling_a_refinement_is_not_a_failed_refinement(self):
        for i, error in enumerate((InterruptedError("Cancelled"), RuntimeError("colmap failed. See /x/ba_0.log"))):
            cancel = threading.Event()

            def stop(*args, **kwargs):
                cancel.set()
                raise error

            with self.subTest(error=error), self.assertRaises(InterruptedError):
                self.refine_job(f"cancel{i}", cancel=cancel, refine=stop)

    def test_an_unusable_colmap_is_reported_before_the_model_runs(self):
        helper = self.root / "helper.py"
        helper.touch()
        for version, message in (((3, 9, 1), "needs COLMAP 4"), ((), "did not start"), ((4, 0), None)):
            with (self.subTest(version=version), patch.object(models, "_native_helper", return_value=helper),
                  patch.object(models, "find_colmap", return_value="colmap"),
                  patch.object(models, "colmap_version", return_value=version)):
                for check in (models.panorama_helper, lambda: models.enhancement_resource("refine", "photos")):
                    if message:
                        with self.assertRaisesRegex(ValueError, message):
                            check()
                    else:
                        self.assertEqual(check(), helper)

    def test_default_workspace_rejects_redirect(self):
        source = self.root / "clip.mp4"
        source.touch()
        workspace = jobs.adjacent_workspace(source)
        self.assertEqual(workspace, self.root / "clip.mp4.lichtfeld")
        try:
            workspace.symlink_to(self.root, target_is_directory=True)
        except OSError as exc:
            if getattr(exc, "winerror", None) == 1314:
                self.skipTest("Windows denied permission to create a symbolic link")
            raise
        with self.assertRaisesRegex(ValueError, "symbolic link"):
            jobs.reconstruct("video", str(source), "", "studio", 1, 2, threading.Event(), Mock())

    def test_single_lens_refinement_is_reported_only_after_validation(self):
        source = self.root / "capture"
        source.mkdir()
        valid = model(self.root / "refined/dataset")
        for mode, engine in (("photos", "loopmap"), ("video", "omega")):
            with (self.subTest(mode=mode), patch.object(bridge, "inspect", return_value={"route": mode}),
                  patch.object(jobs, "export_dataset", return_value=valid) as export):
                events = []
                args = (mode, str(source), str(self.root), engine, 2, 3, threading.Event(), events.append)
                jobs.reconstruct(*args, enhancement="refine", acknowledged=True)
                self.assertEqual(events[-2:], ["Validating COLMAP dataset", "Poses refined"])
                events.clear()
                jobs.reconstruct(*args, acknowledged=True)
                self.assertNotIn("Poses refined", events)
                export.return_value = source
                with self.assertRaisesRegex(ValueError, "No training images"):
                    jobs.reconstruct(*args, enhancement="refine", acknowledged=True)
                self.assertNotIn("Poses refined", events)

    def test_enhancement_selects_the_completed_dataset(self):
        for i, (method, result) in enumerate([("none", "dataset"), ("refine", "refined/dataset"),
                                              ("roma", "supplemented"), ("roma", "dataset")]):
            with self.subTest(method=method, result=result):
                job = self.root / str(i)
                job.mkdir()
                resource = self.root / "tool" if method != "none" else None
                def run(command, log, cancel, **kwargs):
                    if log.name == "model.log":
                        model(job / "dataset")
                    else:
                        self.assertEqual(command[3:6], [method, str(job), str(resource)])
                        if method == "refine":
                            self.assertEqual(Path(command[6]).parent, job)
                            self.assertTrue(Path(command[6]).is_dir())
                        else:
                            self.assertEqual(len(command), 6)
                        if result != "dataset":
                            model(job / result)
                with (patch.object(models, "runtime", return_value=("python", "checkpoint")),
                      patch.object(models, "prepare_inputs", return_value=["1", "2", "3"]),
                      patch.object(models, "enhancement_resource", return_value=resource)):
                    path = models.export_dataset("loopmap", self.root, job, "photos", 1, 3,
                                                 threading.Event(), Mock(), run, checkpoint="",
                                                 acknowledged=True, avoid_seams=False, start=0,
                                                 enhancement=method)
                self.assertEqual(jobs.validate_dataset(path), job / result)
                self.assertTrue((job / "dataset/images/one.jpg").is_file())

    def test_partial_worker_output_is_not_a_progress_event(self):
        events = []
        reader = io.BytesIO(b"ignored diagnostic\n[bridge] 0.02s Loading")
        jobs.read_progress(reader, events.append)
        self.assertEqual(events, [])
        start = reader.tell()
        reader.seek(0, 2)
        reader.write(b" model on GPU\n[bridge] 1.21s Exporting COLMAP dataset\n")
        reader.seek(start)
        jobs.read_progress(reader, events.append)
        jobs.read_progress(reader, events.append)
        self.assertEqual(events, ["Loading model on GPU", "Exporting COLMAP dataset"])

    def test_max2_uses_synchronized_source_indices(self):
        pts = [900 + n * 1001 for n in range(100)]
        ids = bridge.select_indices(pts, "1/30000", 2, 4)
        self.assertEqual(ids, [0, 15, 30, 45])
        self.assertEqual(bridge.select_indices(pts, "1/30000", 2, 4, start=2), [60, 75, 90])
        self.assertEqual(bridge.select_indices(pts, "1/30000", 2, 4, start=5), [])
        graph = bridge.graph([0, 4], 2, ids)
        self.assertEqual(graph.count(r"eq(n\,45)"), 2)
        self.assertIn("[0:4]", graph)
        self.assertEqual(bridge.select_indices([0, 100, 200], "1/10", 1, 4), [0, 1])

    def test_max2_stops_both_tracks_at_the_last_sample_and_seeks_by_pts(self):
        stamps = [900 + i * 1001 for i in range(5200)]
        ids = bridge.select_indices(stamps, "1/30000", 2, 16)
        first = bridge.graph([0, 4], 2, ids)
        self.assertEqual(first.count(f"trim=end_frame={ids[-1] + 1},"), 2)
        ids = bridge.select_indices(stamps, "1/30000", 2, None, start=122, end=130)
        clip = bridge.graph([0, 4], 2, ids, stamps=stamps)
        self.assertEqual(clip.count(f"trim=end_pts={stamps[ids[-1]] + 1},"), 2)
        self.assertNotIn("eq(n", clip)
        self.assertIn("if(lt(pts", clip)
        for i in ids:
            self.assertEqual(clip.count(fr"eq(pts\,{stamps[i]})"), 2)

    def test_long_max2_selection_uses_a_temporary_filter_and_rejects_short_output(self):
        source, dest = self.root / "walk.360", self.root / "sample"
        source.touch()
        stream = dict(time_base="1/30", duration_ts=6000, avg_frame_rate="30/1", nb_frames="6000")
        with (patch.object(bridge, "probe", return_value=[stream, stream]),
              patch.object(bridge, "max2_tracks", return_value=[0, 4]),
              patch.object(bridge, "max2_projector", return_value="ffmpeg"),
              patch.object(bridge, "verify_timestamps", return_value=range(6000)),
              patch.object(bridge, "run_command") as launch):
            def finish_early(args, log, cancel, *, monitor, cwd):
                self.assertNotIn("-filter_complex", args)
                script = cwd / args[args.index("-/filter_complex") + 1]
                self.assertEqual(script.read_text().count("eq(pts"), 2 * 7 * 180)
                for i in (1, 2):
                    (cwd / "frames" / f"{i:06d}.jpg").write_bytes(b"image")

            launch.side_effect = finish_early
            with self.assertRaisesRegex(ValueError, "Projected frame count"):
                bridge.sample("spherical", source, dest, fps=7, start=10, end=190)
        self.assertFalse(dest.exists())
        self.assertFalse(launch.call_args.kwargs["cwd"].exists())

    def test_panorama_model_skips_video_intermediate(self):
        source = self.root / "photos"
        source.mkdir()
        for n in range(3):
            (source / f"{n}.jpg").touch()
        with (patch.object(bridge, "probe", return_value=[self.stream]),
              patch.object(jobs, "prepare_capture", side_effect=AssertionError),
              patch.object(jobs, "export_dataset", return_value=model(self.root / "done")) as export):
            jobs.reconstruct("panorama", str(source), str(self.root), "loopmap", 2, 3,
                             threading.Event(), Mock(), acknowledged=True)
        self.assertEqual(export.call_args.args[1], source)
        self.assertEqual(export.call_args.args[3], "panorama")


class JobFiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def refined(self, job):
        """Leave the files a finished refinement has in its work folder."""
        work = job / "refined/work"
        for name in ("init", "tri0", "ba0", "aligned"):
            (work / name).mkdir(parents=True)
            (work / name / "points3D.bin").write_bytes(b"model")
        (work / "logs").mkdir()  # The external script keeps its logs in a folder.
        for name in ("database.db", "database.db-wal", "timing.json", "pairs.json", "pairs.txt", "ba_0.log"):
            (work / name).write_bytes(b"data")
        return work

    def names(self, folder):
        return sorted(p.name for p in folder.iterdir())

    def interrupted(self, name):
        """A job as Studio leaves it when the process ends during matching."""
        job = self.root / name
        work = self.refined(job)
        for scratch in ("tmpab12_xyz/matching", ".bridge-ab12_xyz/frames"):
            (job / scratch).mkdir(parents=True)
            (job / scratch / "view_000001.png").write_bytes(b"image")
        (job / "tmp-notes").mkdir()
        (job / "model.log").write_bytes(b"log")
        return job, work

    def test_only_a_validated_refinement_drops_its_database_and_models(self):
        source = self.root / "capture"
        source.mkdir()
        for outcome in ("done", "invalid", "failed"):
            def export(*args, **kwargs):
                self.refined(args[2])
                if outcome == "failed":
                    raise RuntimeError("COLMAP failed")
                return model(args[2] / "refined/dataset") if outcome == "done" else source

            with (self.subTest(outcome=outcome), patch.object(bridge, "inspect", return_value={"route": "photos"}),
                  patch.object(jobs, "export_dataset", side_effect=export)):
                workspace = self.root / outcome
                args = ("photos", str(source), str(workspace), "loopmap", 2, 3, threading.Event(), Mock())
                if outcome == "done":
                    jobs.reconstruct(*args, enhancement="refine", acknowledged=True)
                else:
                    with self.assertRaises((RuntimeError, ValueError)):
                        jobs.reconstruct(*args, enhancement="refine", acknowledged=True)
                job, = workspace.iterdir()
                kept = {"ba_0.log", "logs", "pairs.json", "pairs.txt", "timing.json"}
                found = set(self.names(job / "refined/work"))
                self.assertEqual(found == kept, outcome == "done")
                self.assertLessEqual(kept, found)
                self.assertFalse((job / job_files.ACTIVE).exists())

    def test_original_poses_are_never_reported_as_refined(self):
        source = self.root / "capture"
        source.mkdir()

        def export(*args, **kwargs):
            args[7]("Kept original poses · Too few reliable matches")
            self.refined(args[2])
            return model(args[2] / "dataset")

        with (patch.object(bridge, "inspect", return_value={"route": "photos"}),
              patch.object(jobs, "export_dataset", side_effect=export)):
            events = []
            dataset, job = jobs.reconstruct("photos", str(source), str(self.root / "kept"), "loopmap", 2, 3,
                                            threading.Event(), events.append, enhancement="refine", acknowledged=True)
        self.assertEqual(dataset, job / "dataset")
        self.assertIn("Kept original poses · Too few reliable matches", events)
        self.assertNotIn("Poses refined", events)
        # The unfinished refinement stays available for diagnosis.
        self.assertTrue((job / "refined/work/database.db").is_file())

    def test_panorama_files_outlive_the_worker_and_rejected_corrections(self):
        native = importlib.import_module(package.__name__ + ".worker.native_refine")
        for accepted in (True, False):
            job = self.root / str(accepted)
            source = model(job / "dataset")

            def refine(*args, **kwargs):
                return self.refined(job) / "aligned"

            def check(command, log, cancel, status):
                # The panorama worker reads the aligned model after refine() returns.
                aligned = Path(command[command.index("--aligned") + 1])
                self.assertTrue((aligned / "points3D.bin").is_file())
                scratch = Path(command[4])
                calibration = dict(accepted=accepted, reason="large_correction", updated=1, views=1)
                (scratch / "fusion.json").write_text(json.dumps(dict(enhanced=accepted, calibration=calibration)))
                if accepted:
                    model(scratch / "dataset")

            with (self.subTest(accepted=accepted), patch.object(native, "refine", side_effect=refine),
                  patch.object(jobs, "_prior_skip_reason", return_value=None),
                  patch.object(jobs, "run_command", side_effect=check),
                  patch.object(jobs, "check_views", return_value=dict(views=1))):
                (source / "captures.json").write_text(json.dumps(dict(views=[1])))
                result = jobs._enhance_panorama((["python", "-I", "worker"], None, "helper"), source, job,
                                                Mock(), threading.Event(), Mock(), engine="loopmap")
                self.assertEqual(result.name, "enhanced" if accepted else "dataset")
                self.assertEqual((job / "refined/work/database.db").exists(), not accepted)
                self.assertEqual((job / "refined/work/aligned").exists(), not accepted)
                self.assertTrue((job / "refined/work/timing.json").is_file())

    def test_next_run_cleans_interrupted_jobs_only(self):
        stopped, work = self.interrupted("stopped")
        (stopped / job_files.ACTIVE).touch()
        running, _ = self.interrupted("running")
        unknown, _ = self.interrupted("unknown")
        cache = self.root / ".capture-bridge-cache"
        cache.mkdir()
        for name, age in (("old.partial", 7200), ("new.partial", 0), ("batch.npz", 7200)):
            (cache / name).touch()
            when = (cache / name).stat().st_mtime - age
            os.utime(cache / name, (when, when))
        before = self.names(unknown)
        with job_files.active(running):
            job_files.remove_interrupted(self.root)
            self.assertEqual(self.names(running), sorted([*before, job_files.ACTIVE]))
            self.assertTrue((running / "refined/work/database.db").exists())
        self.assertEqual(self.names(running), before)
        self.assertEqual(self.names(unknown), before)
        self.assertEqual(self.names(stopped), ["model.log", "refined", "tmp-notes"])
        self.assertEqual(self.names(work), ["ba_0.log", "logs", "pairs.json", "pairs.txt", "timing.json"])
        self.assertEqual(self.names(cache), ["batch.npz", "new.partial"])

    def test_a_killed_process_releases_its_job(self):
        job, work = self.interrupted("job")
        code = ("import importlib.util, pathlib, sys, time\n"
                "spec = importlib.util.spec_from_file_location('job_files', sys.argv[1])\n"
                "job_files = importlib.util.module_from_spec(spec)\n"
                "spec.loader.exec_module(job_files)\n"
                "with job_files.active(pathlib.Path(sys.argv[2])):\n"
                "    print('ready', flush=True)\n"
                "    time.sleep(60)\n")
        with subprocess.Popen([sys.executable, "-c", code, job_files.__file__, str(job)],
                              stdout=subprocess.PIPE, text=True) as studio:
            try:
                self.assertEqual(studio.stdout.readline().strip(), "ready")
                job_files.remove_interrupted(self.root)
                self.assertTrue((work / "database.db").exists())
            finally:
                studio.kill()
        self.assertTrue((job / job_files.ACTIVE).exists())
        job_files.remove_interrupted(self.root)
        self.assertFalse((work / "database.db").exists())
        self.assertEqual(self.names(job), ["model.log", "refined", "tmp-notes"])

    def test_unsupported_locks_never_mark_a_job_as_interrupted(self):
        job, _ = self.interrupted("job")
        before = self.names(job)
        with patch.object(job_files, "_lock", side_effect=OSError("No locks available")):
            with job_files.active(job):
                self.assertFalse((job / job_files.ACTIVE).exists())
                job_files.remove_interrupted(self.root)
        self.assertEqual(self.names(job), before)


class StudioImports(unittest.TestCase):
    def test_studio_modules_load_without_the_model_environment(self):
        names = studio_modules()
        # The panel, the supervisor and the worker files shared with Studio must all be covered.
        for name in ("panels.main_panel", "reconstruction", "worker.checkpoints", "worker.image_io",
                     "worker.native_refine", "worker.planning"):
            self.assertIn(name, names)
        isolated = ModuleType("studio_import_test")
        isolated.__path__ = package.__path__
        # None makes a later import statement raise ModuleNotFoundError, even if a test already loaded it.
        blocked = dict.fromkeys(("numpy", "scipy", "cv2", "PIL", "torch", "pycolmap"))
        with patch.dict(sys.modules, {**blocked, "lichtfeld": Mock(), isolated.__name__: isolated}):
            sys.modules["lichtfeld"].ui.Panel = object
            for name in names:
                with self.subTest(module=name):
                    importlib.import_module(f"{isolated.__name__}.{name}")


class Providers(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.source = self.root / "source"
        self.source.mkdir()
        self.views = []
        for n in range(2):
            image = self.source / f"{n}.jpg"
            image.write_bytes(b"image")
            self.views.append(dict(image=image, size=(16, 12), pinhole=(10, 10, 8, 6),
                                   qvec=(1, 0, 0, 0), tvec=(-n, 0, 0)))
        self.prediction = dict(views=self.views, points=[(0, 0, 2, 240, 0, 25)])
        self.cancel = threading.Event()

    def test_registered_provider_writes_untracked_colmap(self):
        host = Mock()
        host.is_training_active.return_value = False
        name = providers.PREFIX + "Example"
        host.plugins.list_capabilities.return_value = [{"name": name}, {"name": "other"}]
        self.assertEqual(providers.engines(host)[name], "Example")
        self.assertNotIn("other", providers.engines(host))
        worker = Mock(return_value=self.prediction)
        host.plugins.invoke.return_value = dict(success=True, worker=worker)
        flow = workflow.Workflow()
        self.addCleanup(flow.close)
        flow.prepare(host, "photos", str(self.source), str(self.root), name, 2, 8)
        flow.thread.join(5)
        flow.tick(host)
        self.assertEqual(flow.state, "prepared", flow.message)
        host.plugins.invoke.assert_called_once_with(name, {})
        self.assertEqual(worker.call_args.args[0], dict(mode="photos", source=str(self.source),
                                                      workspace=str(flow.job), fps=2, limit=8))
        model = flow.dataset / "sparse/0"
        rows = (model / "images.txt").read_text().splitlines()
        self.assertEqual(rows[1::2], ["", ""])
        self.assertEqual(rows[2].split()[5:], ["-1.0", "0.0", "0.0", "2", "view_000002.jpg"])
        self.assertTrue((flow.dataset / "images/view_000002.jpg").is_file())
        self.assertEqual((model / "points3D.txt").read_text().split()[4:], ["240", "0", "25", "0"])
        host.load_file.assert_not_called()

    def test_incomplete_predictions_never_publish(self):
        for invalid in (dict(qvec=(0, 0, 0, 0)), dict(tvec=(0, 0, float("nan"))),
                        dict(pinhole=(0, 1, 0, 0)), dict(size=(1.5, 1))):
            views = [self.views[0], dict(self.views[1], **invalid)]
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                providers.write_predictions(dict(self.prediction, views=views), self.root, self.cancel)
        for points in ([], [(1, 2, 3, 4, 5, 256)]):
            with self.assertRaises(ValueError):
                providers.write_predictions(dict(self.prediction, points=points), self.root, self.cancel)
        self.cancel.set()
        with self.assertRaises(InterruptedError):
            providers.write_predictions(self.prediction, self.root, self.cancel)
        self.assertEqual(list(self.root.iterdir()), [self.source])

    def test_adjacent_imports_preserve_source_and_previous_runs(self):
        results = []
        for _ in range(2):
            ds, job = jobs.reconstruct("photos", str(self.source), "", "custom", 1, 2,
                                       self.cancel, Mock(), provider=Mock(return_value=self.prediction))
            self.assertEqual(job.parent, self.root / "source.lichtfeld")
            self.assertEqual(ds, job / "dataset")
            results.append(ds)
        self.assertNotEqual(*results)
        for path in results:
            self.assertEqual(jobs.validate_dataset(path), path)
        self.assertEqual(len(list(self.source.iterdir())), 2)

    def test_existing_model_must_be_in_workspace(self):
        job = self.root / "job"
        job.mkdir()
        worker = Mock(return_value=model(self.root / "outside"))
        args = worker, self.source, job, "photos", 5, 10, self.cancel, Mock()
        with self.assertRaisesRegex(ValueError, "workspace"):
            providers.run_provider(*args)
        worker.return_value = model(job / "inside")
        self.assertEqual(providers.run_provider(*args), worker.return_value)


class Training(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.flow = workflow.Workflow()
        self.flow.dataset = model(Path(tmp.name).resolve() / "dataset")
        self.flow.job = self.flow.dataset.parent
        self.flow.state = "prepared"
        host = self.host = Mock()
        host.has_trainer.return_value = False
        host.is_training_active.return_value = False
        host.project_is_dirty.return_value = False
        host.project_has_path.return_value = False
        host.has_scene.return_value = False
        host.optimization_params.return_value = SimpleNamespace(
            has_params=lambda: True, validate=lambda: "", undistort=True, gut=False)
        host.trainer_state.return_value = "ready"
        host.trainer_saving_model.return_value = False
        host.finish_reason.return_value = "completed"
        host.training_start_overwrite_conflict.return_value = None
        host.get_scene_generation.return_value = 4

    def ready(self):
        self.flow.load(self.host)
        self.host.has_trainer.return_value = True
        self.host.dataset_params.return_value = SimpleNamespace(
            data_path=str(self.flow.dataset), output_path=str(self.flow.output))
        self.flow.tick(self.host)
        self.assertEqual(self.flow.state, "ready")

    def test_timing_excludes_review_and_counts_only_the_successful_import(self):
        flow, host = self.flow, self.host
        flow.started, flow.finished = 5, 15
        with patch.object(workflow.time, "monotonic", return_value=40) as now:
            flow.load(host)
            host.trainer_state.return_value = "error"
            now.return_value = 44
            flow.tick(host)
            self.assertEqual(flow.state, "prepared")
            self.assertIsNone(flow.import_seconds)
            now.return_value = 60
            host.trainer_state.return_value = "ready"
            host.load_file.side_effect = lambda *args, **kwargs: setattr(now, "return_value", 62.5)
            self.ready()
            self.assertEqual(flow.import_seconds, 2.5)
            now.return_value = 130
            flow.tick(host)
            self.assertEqual(flow.import_seconds, 2.5)
            self.assertIsNone(flow.total_seconds)
            flow.train(host)
            host.training_get_state.return_value = dict(iteration=12)
            host.trainer_state.return_value = "finished"
            host.trainer_saving_model.return_value = True
            now.return_value = 150
            flow.tick(host)
            self.assertIsNone(flow.total_seconds)
            host.trainer_saving_model.return_value = False
            now.return_value = 156
            flow.tick(host)
            self.assertEqual(flow.train_seconds, 26)
            self.assertEqual(flow.total_seconds, 38.5)
        host.load_file.reset_mock(side_effect=True)
        flow.cache_hits = 9
        self.complete()
        self.assertEqual(flow.cache_hits, 0)
        self.assertIsNone(flow.import_seconds)
        self.assertIsNone(flow.total_seconds)

    def test_dirty_project_is_preserved(self):
        self.host.project_is_dirty.return_value = True
        with self.assertRaises(RuntimeError):
            self.flow.load(self.host)
        self.host.load_file.assert_not_called()

    def complete(self, mode="photos"):
        result = (self.flow.dataset, self.flow.job)
        with patch.object(workflow, "reconstruct", return_value=result):
            self.flow.prepare(self.host, mode, "flight", "", "loopmap", 1, 2)
            self.flow.thread.join(5)
        self.host.load_file.assert_not_called()

    @patch.object(workflow.time, "monotonic", return_value=10)
    def test_empty_scene_opens_and_saves_exactly_once_without_training(self, now):
        self.complete()
        self.flow.tick(self.host)
        self.host.load_file.assert_called_once()
        self.assertEqual(self.flow.state, "loading")
        self.host.has_trainer.return_value = True
        self.host.dataset_params.return_value = SimpleNamespace(
            data_path=str(self.flow.dataset), output_path=str(self.flow.output))
        self.flow.tick(self.host)
        self.assertEqual(self.flow.state, "saving")
        project = self.flow.project
        self.assertEqual(project.parent, self.flow.output)
        self.assertTrue(project.name.startswith("flight-"))
        self.host.project_save_as.assert_called_once_with(str(project), wait=False)
        self.host.project_poll_write.return_value = dict(running=False, path=str(project), error="")
        self.host.project_uuid.return_value = "saved-project"
        self.host.project_path.return_value = str(project)
        project.touch()
        panel = self.host.ui.get_panel_object.return_value
        panel.catalog_entry_for_path.side_effect = [None, None, {"path": str(project)}]
        panel.native_file_drop.side_effect = [False, True]
        self.host.ui.is_panel_enabled.return_value = False
        now.return_value = 12
        self.flow.tick(self.host)
        self.assertEqual(self.flow.state, "listing")
        self.assertIsNone(self.flow.import_seconds)
        self.host.ui.set_main_panel_active_tab.assert_not_called()
        now.return_value = 14.5
        self.host.ui.set_panel_enabled.assert_called_once_with("lfs.asset_manager", True)
        self.flow.tick(self.host)
        panel.native_file_drop.assert_called_with(str(project))
        self.assertEqual(self.flow.import_seconds, 4.5)
        self.assertEqual(self.flow.state, "ready")
        self.host.ui.set_main_panel_active_tab.assert_called_once_with(workflow.PANEL_ID)
        self.host.start_training.assert_not_called()
        self.host.load_file.assert_called_once()
        self.host.get_scene_generation.return_value += 1
        self.flow.tick(self.host)
        self.assertEqual(self.flow.state, "ready")
        self.host.project_uuid.return_value = "other-project"
        self.flow.tick(self.host)
        self.assertEqual(self.flow.state, "prepared")

    def test_auto_load_respects_scene_switch_dirty_project_and_training(self):
        for check in ("has_scene", "project_is_dirty", "project_has_path", "is_training_active"):
            with self.subTest(check=check):
                self.complete()
                getattr(self.host, check).return_value = True
                self.flow.tick(self.host)
                self.assertEqual(self.flow.state, "prepared")
                getattr(self.host, check).return_value = False
        self.complete()
        self.host.get_scene_generation.return_value += 1
        self.flow.tick(self.host)
        self.host.load_file.assert_not_called()
        self.host.project_save_as.assert_not_called()

    def test_failed_save_does_not_register_a_different_project(self):
        self.complete()
        self.flow.tick(self.host)
        self.host.has_trainer.return_value = True
        self.host.dataset_params.return_value = SimpleNamespace(
            data_path=str(self.flow.dataset), output_path=str(self.flow.output))
        self.flow.tick(self.host)
        self.host.project_poll_write.return_value = dict(running=False, path="other.licht", error="")
        self.flow.tick(self.host)
        self.assertEqual(self.flow.state, "ready")
        self.assertIsNone(self.flow.project)
        self.assertIn("Save As", self.flow.message)
        self.host.ui.get_panel_object.assert_not_called()
        self.host.start_training.assert_not_called()

    def test_project_listing_timeout_keeps_the_saved_scene(self):
        self.ready()
        self.flow.project = self.flow.output / "saved.licht"
        self.flow.project.touch()
        self.flow.state = "saving"
        self.host.project_path.return_value = str(self.flow.project)
        self.host.ui.get_panel_object.return_value = None
        self.host.project_poll_write.return_value = dict(running=False, path=str(self.flow.project), error="")
        self.flow.tick(self.host)
        self.assertEqual(self.flow.state, "listing")
        self.flow.since -= 11
        self.flow.tick(self.host)
        self.assertEqual(self.flow.state, "ready")
        self.assertTrue(self.flow.project.is_file())
        self.assertIn("Drag", self.flow.message)

    def test_checks_and_cancellation_do_not_import(self):
        self.complete("dataset")
        self.flow.tick(self.host)
        self.assertEqual(self.flow.state, "prepared")
        self.complete()
        self.flow.cancel.set()
        self.flow.tick(self.host)
        self.assertEqual(self.flow.state, "idle")
        self.host.load_file.assert_not_called()

    def test_bound_project_and_non_training_scene_are_preserved(self):
        for check in (self.host.project_has_path, self.host.has_scene):
            check.return_value = True
            with self.assertRaisesRegex(RuntimeError, "empty project"):
                self.flow.load(self.host)
            check.return_value = False
        self.host.load_file.assert_not_called()

    def test_invalid_settings_are_left_to_studio(self):
        self.ready()
        self.host.optimization_params().validate = lambda: "Invalid strategy"
        with self.assertRaisesRegex(RuntimeError, "Invalid strategy"):
            self.flow.train(self.host)
        self.host.start_training.assert_not_called()

    def test_distortion_requires_a_deliberate_choice(self):
        self.ready()
        params = self.host.optimization_params()
        params.undistort = False
        self.host.get_scene().has_active_distorted_cameras.return_value = True
        with self.assertRaisesRegex(RuntimeError, "distortion"):
            self.flow.train(self.host)
        self.host.start_training.assert_not_called()
        params.gut = True
        self.flow.train(self.host)
        self.host.start_training.assert_called_once()

    def test_enable_undistort_requires_a_matching_idle_scene_and_separate_training_action(self):
        self.ready()
        params = self.host.optimization_params()
        params.undistort = False
        params.reconcile_auto_schedule = Mock()
        scene = self.host.get_scene()
        scene.has_active_distorted_cameras.return_value = True
        scene.can_undistort_active_cameras.return_value = True
        self.flow.tick(self.host)
        self.assertEqual(self.flow.lens_action, "undistort")
        self.assertFalse(params.undistort)
        self.host.is_training_active.return_value = True
        with self.assertRaisesRegex(RuntimeError, "no longer ready"):
            self.flow.enable_undistort(self.host)
        self.host.is_training_active.return_value = False
        self.host.get_scene_generation.return_value += 1
        with self.assertRaisesRegex(RuntimeError, "no longer ready"):
            self.flow.enable_undistort(self.host)
        params.reconcile_auto_schedule.assert_not_called()
        self.host.get_scene_generation.return_value -= 1
        self.flow.enable_undistort(self.host)
        self.assertTrue(params.undistort)
        params.reconcile_auto_schedule.assert_called_once()
        self.assertEqual(self.flow.lens_action, "")
        self.host.start_training.assert_not_called()
        self.flow.train(self.host)
        self.host.start_training.assert_called_once()

    def test_unsupported_distortion_and_rejected_schedules_preserve_the_choice(self):
        self.ready()
        params = self.host.optimization_params()
        params.undistort = False
        scene = self.host.get_scene()
        scene.has_active_distorted_cameras.return_value = True
        scene.can_undistort_active_cameras.return_value = True
        self.flow.tick(self.host)
        self.assertEqual(self.flow.lens_action, "studio")  # Earlier Studio without the schedule API.
        params.reconcile_auto_schedule = Mock(side_effect=ValueError("invalid schedule"))
        scene.can_undistort_active_cameras.return_value = False
        self.flow.tick(self.host)
        self.assertEqual(self.flow.lens_action, "studio")
        with self.assertRaisesRegex(RuntimeError, "distortion"):
            self.flow.enable_undistort(self.host)
        scene.can_undistort_active_cameras.return_value = True
        with self.assertRaisesRegex(ValueError, "invalid schedule"):
            self.flow.enable_undistort(self.host)
        self.assertFalse(params.undistort)
        params.gut = True
        self.flow.tick(self.host)
        self.assertEqual(self.flow.lens_action, "")
        with self.assertRaisesRegex(RuntimeError, "distortion"):
            self.flow.enable_undistort(self.host)
        self.assertTrue(params.gut)
        self.assertFalse(params.undistort)
        self.host.start_training.assert_not_called()

    def test_import_never_starts_automatically(self):
        self.ready()
        self.assertEqual(self.host.load_file.call_args.kwargs["min_track_length"], 0)
        self.host.start_training.assert_not_called()
        self.flow.train(self.host)
        self.host.start_training.assert_called_once()
        self.host.trainer_state.return_value = "finished"
        self.host.training_get_state.return_value = dict(iteration=12)
        self.flow.tick(self.host)
        self.assertEqual(self.flow.state, "done")
        self.assertEqual(self.flow.message, "Training complete")

    def test_training_finish_reason_is_read_after_saving(self):
        self.ready()
        self.flow.train(self.host)
        self.host.training_get_state.return_value = dict(iteration=2500, max_iterations=2500)
        for state, saving in [("running", False), ("stopping", False), ("finished", True)]:
            self.host.trainer_state.return_value = state
            self.host.trainer_saving_model.return_value = saving
            self.flow.tick(self.host)
            self.assertTrue(self.flow.busy)
        self.host.finish_reason.assert_not_called()
        self.host.trainer_saving_model.return_value = False
        for reason, message in [("completed", "Training complete"), ("error", "Training failed"),
                                ("stopped", "Training stopped"), (None, "Training ended")]:
            self.flow.state = "finishing"
            self.host.finish_reason.return_value = reason
            self.flow.tick(self.host)
            self.assertEqual((self.flow.state, self.flow.message), ("done", message))

    def test_native_tracking_uses_capture_without_starting_training(self):
        capture = Mock()
        controller = capture.get_controller.return_value
        controller.source_change_blocked.return_value = False
        controller.calibration_path = ""
        controller.dropped_mask_paths = []
        clip = self.flow.job / "clip.mp4"
        clip.touch()
        with patch.dict(sys.modules, {"lfs_plugins.capture": capture}):
            self.host.has_scene.return_value = True
            with self.assertRaises(RuntimeError):
                self.flow.track_video(self.host, str(clip))
            self.host.has_scene.return_value = False
            with self.assertRaisesRegex(RuntimeError, "Close the current"):
                self.flow.track_video(self.host, str(clip))
            controller.source = None
            self.flow.track_video(self.host, str(clip))
        capture.open_capture.assert_called_once_with(str(clip), auto_start=True)
        self.host.start_training.assert_not_called()
        self.assertIsNone(self.flow.dataset)

    def test_different_scene_is_rejected(self):
        self.ready()
        self.host.get_scene_generation.return_value = 5
        with self.assertRaises(RuntimeError):
            self.flow.train(self.host)
        self.host.start_training.assert_not_called()

    def test_existing_output_is_rejected(self):
        self.ready()
        self.host.training_start_overwrite_conflict.return_value = 100
        with self.assertRaises(RuntimeError):
            self.flow.train(self.host)
        self.host.start_training.assert_not_called()

    def test_other_dataset_is_rejected(self):
        self.ready()
        self.host.dataset_params.return_value.data_path = "/another"
        with self.assertRaises(RuntimeError):
            self.flow.train(self.host)
        self.host.start_training.assert_not_called()
