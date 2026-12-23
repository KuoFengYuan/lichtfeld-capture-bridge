# SPDX-License-Identifier: GPL-3.0-or-later
import hashlib
import importlib
import io
import json
import os
from pathlib import Path
import struct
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
jobs = importlib.import_module(package.__name__ + ".reconstruction")
models = importlib.import_module(package.__name__ + ".models")
providers = importlib.import_module(package.__name__ + ".providers")
workflow = importlib.import_module(package.__name__ + ".workflow")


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
        with patch.object(bridge, "probe", side_effect=[[self.stream], [dict(self.stream, height=800)]]):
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

    def test_projection_budgets_are_whole_captures(self):
        for engine, caps in (("loopmap", (48, 16, 12)), ("omega", (24, 4, 3))):
            for layout, cap in zip(("perspective", "cube", "lens"), caps):
                self.assertEqual(models.frame_limit(layout, 200, engine), cap)
                self.assertEqual(models.frame_limit(layout, 2, engine), 2)
        self.assertEqual(models.image_edge(24), 512)
        self.assertEqual(models.image_edge(96), 384)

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

    def test_panorama_model_skips_video_intermediate(self):
        source = self.root / "photos"
        source.mkdir()
        for n in range(3):
            (source / f"{n}.jpg").touch()
        with (patch.object(bridge, "probe", return_value=[self.stream]),
              patch.object(jobs, "as_movie", side_effect=AssertionError),
              patch.object(jobs, "export_dataset", return_value=model(self.root / "done")) as export):
            jobs.reconstruct("panorama", str(source), str(self.root), "loopmap", 2, 3,
                             threading.Event(), Mock(), acknowledged=True)
        self.assertEqual(export.call_args.args[1], source)
        self.assertEqual(export.call_args.args[3], "panorama")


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
        host.training_start_overwrite_conflict.return_value = None
        host.get_scene_generation.return_value = 4

    def ready(self):
        self.flow.load(self.host)
        self.host.has_trainer.return_value = True
        self.host.dataset_params.return_value = SimpleNamespace(
            data_path=str(self.flow.dataset), output_path=str(self.flow.output))
        self.flow.tick(self.host)
        self.assertEqual(self.flow.state, "ready")

    def test_dirty_project_is_preserved(self):
        self.host.project_is_dirty.return_value = True
        with self.assertRaises(RuntimeError):
            self.flow.load(self.host)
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

    def test_native_tracking_uses_capture_without_starting_training(self):
        capture = Mock()
        clip = self.flow.job / "clip.mp4"
        clip.touch()
        with patch.dict(sys.modules, {"lfs_plugins.capture": capture}):
            self.host.has_scene.return_value = True
            with self.assertRaises(RuntimeError):
                self.flow.track_video(self.host, str(clip))
            self.host.has_scene.return_value = False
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
