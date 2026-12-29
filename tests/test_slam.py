# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the Studio adapter without a GPU, host installation or private recordings."""

import importlib
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import tempfile
import threading
from types import ModuleType
import unittest
from unittest.mock import Mock, patch

pkg = ModuleType("capture_slam_tests")
pkg.__path__ = [str(Path(__file__).resolve().parents[1])]
sys.modules[pkg.__name__] = pkg
media = importlib.import_module(pkg.__name__ + ".capture_media")
commands = importlib.import_module(pkg.__name__ + ".commands")
slam = importlib.import_module(pkg.__name__ + ".slam")
progress = importlib.import_module(pkg.__name__ + ".slam_progress")
jobs = importlib.import_module(pkg.__name__ + ".reconstruction")
workflow = importlib.import_module(pkg.__name__ + ".workflow")
options = slam.SlamOptions


def tracks():
    return [dict(index=i, width=5888, height=1920, codec_name="hevc", pix_fmt="yuvj420p",
                 time_base="1/30000", start_pts=0, duration_ts=9000000, avg_frame_rate="30/1",
                 nb_frames="9000", tags={"handler_name": "GoPro H.265"}) for i in (0, 4)]


def write_images(root, names):
    (root / "images").mkdir(parents=True, exist_ok=True)
    model = root / "sparse/0"
    model.mkdir(parents=True, exist_ok=True)
    with (model / "images.bin").open("wb") as stream:
        stream.write(struct.pack("<Q", len(names)))
        for name in names:
            (root / "images" / name).write_bytes(b"image")
            stream.write(bytes(64) + name.encode() + b"\0" + struct.pack("<Q", 1) + bytes(24))


class CaptureTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.file = self.root / "recording.360"
        self.file.touch()
        self.cancel, self.status = threading.Event(), Mock()

    def prepare(self, *, start=0, end=0, expected=3000, limit=None, width=2048):
        def probe(path):
            if path == self.file:
                return tracks()
            return [dict(index=0, width=width, height=width//2, nb_frames=str(expected), avg_frame_rate="10/1")]

        with (patch.object(media.bridge, "probe", side_effect=probe),
              patch.object(media.bridge, "max2_projector", return_value="projector"),
              patch.object(media.bridge, "verify_timestamps") as verify,
              patch.object(media.bridge, "tool", return_value="encoder"),
              patch.object(media, "run_command", side_effect=lambda args, *a, **k: Path(args[-1]).touch()) as run):
            result = media.prepare_capture(self.file, dict(route="gopro_eac"), self.root, 10, limit, start,
                                           options(end=end, width=width), self.cancel, self.status)
        verify.assert_called_once_with(self.file, [0, 4], self.cancel, 9000)
        self.assertFalse((self.root / "sample").exists())
        self.assertTrue(result.panorama and result.path.exists())
        return result, run.call_args.kwargs["producer"], run.call_args.args[0]

    def test_full_max2_stream_exceeds_the_model_sampling_limit(self):
        capture, producer, encoder = self.prepare()
        self.assertEqual(capture.frames, 3000)
        self.assertNotIn("-frames:v", producer)
        self.assertNotIn("-ss", producer)
        self.assertNotIn("-t", producer)
        self.assertIn("pipe:1", producer)
        self.assertIn("pipe:0", encoder)
        self.assertIn("2048x1024", encoder)
        graph = producer[producer.index("-filter_complex") + 1]
        self.assertIn("[0:4]", graph)
        self.assertIn("overlap=64", graph)
        self.assertIn("w=4096:h=2048", graph)
        self.assertIn("scale=2048:1024:in_range=full:out_range=tv", graph)
        self.assertNotIn("scale=", media.bridge.graph([0, 4], 10))
        self.assertEqual(encoder[encoder.index("-color_range")+1], "tv")

    def test_interval_and_custom_limit_do_not_truncate_other_modes(self):
        capture, producer, encoder = self.prepare(start=12, end=18, limit=55, expected=55, width=4096)
        self.assertEqual(capture.start, 12)
        self.assertEqual(producer[producer.index("-ss")+1], "12")
        self.assertEqual(producer[producer.index("-t")+1], "6")
        self.assertEqual(producer[producer.index("-frames:v")+1], "55")
        self.assertIn("4096x2048", encoder)

    def test_invalid_and_truncated_intervals(self):
        for start, end in ((-1, 0), (5, 3), (1, -1), (5, 5), (300, 0)):
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                self.prepare(start=start, end=end)
        with self.assertRaisesRegex(ValueError, "differs"):
            self.prepare(start=13, end=23, expected=70)
        self.assertFalse((self.root / "panorama.mp4").exists())
        self.assertFalse((self.root / "panorama.part.mp4").exists())

    def test_encoder_failure_cannot_publish_partial_output(self):
        def fail(args, *a, **k):
            Path(args[-1]).touch()
            raise InterruptedError("Cancelled")
        with (patch.object(media, "run_command", side_effect=fail),
              self.assertRaises(InterruptedError)):
            media._encode(["encoder"], self.root, self.cancel, self.status, 50)
        self.assertEqual(list(self.root.iterdir()), [self.file])

    def test_original_stitched_video_uses_no_encoder_or_upsampling(self):
        with (patch.object(media.bridge, "probe", return_value=[dict(index=0, width=2048, height=1024,
                                                                  nb_frames="180", avg_frame_rate="15/1")]),
              patch.object(media, "run_command", side_effect=AssertionError)):
            for width in (0, 2048, 4096):
                source = media.prepare_capture(self.file, dict(route="equirectangular"), self.root, 10, None,
                                               0, options(width=width), self.cancel, self.status)
                self.assertEqual((source.path, source.frames, source.rate), (self.file, 180, 15))
                self.assertTrue(source.panorama)

    def test_only_video_files_enter_multi_clip_job(self):
        folder = self.root / "clips-in"
        folder.mkdir()
        for name in ("c2.MOV", "c10.mp4", "poses.json", "points.ply", "calibration.json"):
            (folder / name).touch()
        with patch.object(media.bridge, "probe", return_value=[dict(index=0, width=1920, height=1080)]):
            capture = media.prepare_capture(folder, dict(route="videos"), self.root, 10, None, 0,
                                            options(), self.cancel, self.status)
        self.assertEqual(capture.clips, 2)
        self.assertEqual({p.name for p in capture.path.iterdir()}, {"c2.MOV", "c10.mp4"})
        self.assertEqual(len(list(folder.iterdir())), 5)

    def test_only_overlapping_regular_video_collections_are_supported(self):
        folder = self.root / "inputs"
        folder.mkdir()
        source = folder / "one.mp4"
        source.touch()
        def prepare():
            return media.prepare_capture(folder, dict(route="videos"), self.root, 10, None, 0, options(),
                                         self.cancel, self.status)

        with self.assertRaisesRegex(ValueError, "overlapping"):
            prepare()
        (folder / "two.mp4").touch()
        with (patch.object(media.bridge, "probe", return_value=[dict(index=0, width=2048, height=1024)]),
              self.assertRaisesRegex(ValueError, "2:1")):
            prepare()
        with self.assertRaisesRegex(ValueError, "Studio SLAM"):
            jobs.reconstruct("videos", str(folder), "", "loopmap", 10, None, self.cancel, self.status)
        (folder / "third.360").touch()
        with self.assertRaisesRegex(ValueError, "360°"):
            prepare()

    def test_missing_source_reports_a_recoverable_error_without_creating_output(self):
        with self.assertRaisesRegex(ValueError, "Source not found"):
            jobs.reconstruct("video", str(self.root / "missing.mp4"), "", "studio", 10,
                             None, self.cancel, self.status)
        self.assertEqual(list(self.root.iterdir()), [self.file])

    def test_parallel_panorama_checks_are_ordered_and_cancellable(self):
        for i in range(20):
            (self.root / f"{i:02}.jpg").touch()
        with patch.object(media.bridge, "probe", return_value=[dict(width=4096, height=2048)]) as probe:
            info = media.bridge.inspect("panorama", self.root, self.cancel, status=self.status)
            self.assertEqual((info["count"], probe.call_count), (20, 20))
            self.status.assert_called_with("Checking source · 20 / 20")
            probe.reset_mock()
            self.cancel.set()
            with self.assertRaises(InterruptedError):
                media.bridge.inspect("panorama", self.root, self.cancel)
            probe.assert_not_called()

    def test_colmap_truncated_observations_and_mislabelled_rig(self):
        write_images(self.root, [f"face{n}.jpg" for n in range(6)])
        clip = media.Capture(self.file, panorama=True)
        with self.assertRaisesRegex(ValueError, "six"):
            slam.check_views(self.root, clip, self.cancel)
        path = self.root / "sparse/0/images.bin"
        path.write_bytes(path.read_bytes()[:-1])
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            slam.check_views(self.root, clip, self.cancel)

    def test_unsupported_interval_is_not_silently_ignored(self):
        for route in ("videos", "panorama", "photos", "insta360"):
            with self.assertRaisesRegex(ValueError, "Studio Capture"):
                media.prepare_capture(self.file, dict(route=route), self.root, 10, None, 1, options(),
                                      self.cancel, self.status)

    def test_incomplete_max2_timestamp_check_blocks_both_stages(self):
        with (patch.object(media.bridge, "probe", return_value=tracks()),
              patch.object(media.bridge, "max2_projector", return_value="projector"),
              patch.object(media.bridge, "verify_timestamps", side_effect=ValueError("timestamps")),
              patch.object(media, "run_command") as run, self.assertRaisesRegex(ValueError, "timestamps")):
            media.prepare_capture(self.file, dict(route="gopro_eac"), self.root, 10, None, 0,
                                  options(), self.cancel, self.status)
        run.assert_not_called()

    def test_preview_never_runs_headless_studio_or_requires_an_executable(self):
        source = self.root / "clip.mp4"
        source.touch()
        with (patch.object(media.bridge, "probe", return_value=[dict(index=0, width=2048, height=1024)]),
              patch.object(jobs, "host_command", side_effect=AssertionError),
              patch.object(jobs, "run_slam", side_effect=AssertionError)):
            clip, job = jobs.reconstruct("spherical", str(source), "", "studio", 10, None,
                                         self.cancel, self.status, preview=True, enhancement="rig_loopmap")
        self.assertTrue(clip.panorama)
        self.assertFalse((job / "dataset").exists())

    def test_loopmap_terms_checked_before_preparing_or_running_slam(self):
        with (patch.object(jobs.bridge, "inspect", return_value={"route": "gopro_eac"}),
              patch.object(jobs, "host_command", return_value="studio"),
              patch.object(jobs, "prepare_capture") as prepare,
              self.assertRaisesRegex(PermissionError, "research terms")):
            jobs.reconstruct("spherical", str(self.file), "", "studio", 10, None,
                             self.cancel, self.status, enhancement="rig_loopmap")
        prepare.assert_not_called()

    def test_unsupported_sources_do_not_launch_panorama_worker(self):
        for mode, route in (("video", "perspective"), ("spherical", "insta360"), ("photos", "photos")):
            with (self.subTest(route=route), patch.object(jobs.bridge, "inspect", return_value={"route": route}),
                  patch.object(jobs, "host_command", return_value="studio"),
                  patch.object(jobs, "_panorama_worker") as worker,
                  self.assertRaisesRegex(ValueError, "Unsupported enhancement")):
                jobs.reconstruct(mode, str(self.file), "", "studio", 10, None,
                                 self.cancel, self.status, enhancement="prior")
            worker.assert_not_called()

    def test_local_panorama_models_use_their_own_prior_without_slam_or_external_poses(self):
        for mode, engine in (("spherical", "loopmap"), ("panorama", "omega")):
            source = self.root / "dataset"
            with (self.subTest(engine=engine), patch.object(jobs.bridge, "inspect", return_value={"route": "equirect"}),
                  patch.object(jobs, "host_command", side_effect=AssertionError),
                  patch.object(jobs, "run_slam", side_effect=AssertionError),
                  patch.object(jobs, "_panorama_worker") as setup,
                  patch.object(jobs, "export_dataset", return_value=source) as predict,
                  patch.object(jobs, "validate_dataset", side_effect=lambda dataset: dataset),
                  patch.object(jobs, "_enhance_panorama", return_value=self.root / "enhanced") as refine):
                args = (mode, str(self.file), str(self.root), engine, 2, 3, self.cancel, self.status)
                with self.assertRaises(PermissionError):
                    jobs.reconstruct(*args, enhancement="refine")
                setup.assert_not_called()
                predict.assert_not_called()
                dataset, job = jobs.reconstruct(*args, enhancement="refine", acknowledged=True)
                self.assertEqual(dataset.name, "enhanced")
                self.assertEqual(setup.call_args.args[:2], ("prior", job))
                self.assertEqual(predict.call_args.args[0], engine)
                self.assertEqual(predict.call_args.kwargs["enhancement"], "none")
                self.assertEqual(refine.call_args.args[:4], (setup.return_value, source, job, None))
                self.assertEqual(refine.call_args.kwargs["engine"], engine)

    def test_short_or_sparse_model_prediction_does_not_launch_colmap(self):
        source = self.root / "dataset"
        sparse = source / "sparse/0"
        sparse.mkdir(parents=True)
        for groups, points, expected in ((2, 1500, "too_few_captures"), (3, 999, "insufficient_points"),
                                         (3, 1000, None)):
            (self.root / "request.json").write_text(json.dumps(dict(images=["file"] * groups)))
            (sparse / "points3D.txt").write_text("# points\n\n" + "1 2 3 4 5 6 7 8\n" * points)
            self.assertEqual(jobs._prior_skip_reason(self.root, source, True), expected)

    def test_skipped_enhancement_returns_the_original_and_records_why(self):
        source = self.root / "dataset"
        capture = media.Capture(self.file, panorama=True)

        def skip(cmd, log, cancel, status):
            stats = dict(enhanced=False, calibration=dict(accepted=False, reason="no_gain"),
                         depth=dict(added=0, reason="gpu_memory"))
            (Path(cmd[4]) / "fusion.json").write_text(json.dumps(stats))

        with patch.object(jobs, "run_command", side_effect=skip):
            result = jobs._enhance_panorama((["python", "-I", "worker"], "file", None), source,
                                            self.root, capture, self.cancel, self.status)
        self.assertEqual(result, source)
        self.assertFalse((self.root / "enhanced").exists())
        self.assertFalse(json.loads((self.root / "fusion.json").read_text())["enhanced"])
        self.status.assert_any_call("LoopMap skipped · Check CUDA and GPU memory")

    def test_weak_prior_keeps_slam_without_silently_switching_methods(self):
        capture = media.Capture(self.file, panorama=True)
        source = self.root / "dataset"
        sparse = source / "sparse/0"
        sparse.mkdir(parents=True)
        worker = (["python", "-I", "worker"], "weights", "helper")

        def skip(cmd, log, cancel, status):
            self.assertIn("--checkpoint", cmd)
            self.assertNotIn("--aligned", cmd)
            reason = cmd[cmd.index("--skip-prior") + 1]
            info = dict(enhanced=False, calibration=dict(accepted=False, reason=reason))
            (Path(cmd[4]) / "fusion.json").write_text(json.dumps(info))

        for groups, points, expected in ((5, 1500, "too_few_groups"), (6, 999, "insufficient_points"),
                                         (6, 1000, "insufficient_motion")):
            (sparse / "points3D.bin").write_bytes(struct.pack("<Q", points))
            (self.root / "slam.json").write_text(json.dumps(dict(exported_groups=groups)))
            with (self.subTest(expected=expected), patch.object(jobs, "run_command", side_effect=skip),
                  patch(pkg.__name__ + ".worker.native_refine.refine", return_value=None) as refine):
                output = jobs._enhance_panorama(worker, source, self.root, capture, self.cancel,
                                                self.status, setup_seconds=1.5)
                self.assertEqual(output, source)
                self.assertEqual(refine.called, expected == "insufficient_motion")
                stats = json.loads((self.root / "fusion.json").read_text())
                self.assertEqual(stats["calibration"]["reason"], expected)
                self.assertEqual((stats["method"], stats["setup_seconds"]), ("prior", 1.5))

    def test_unconstrained_model_poses_return_original_and_clear_temporary_faces(self):
        native = importlib.import_module(pkg.__name__ + ".worker.native_refine")
        source = self.root / "dataset"
        source.mkdir()

        def skip(cmd, log, cancel, status):
            self.assertEqual(cmd[-2:], ["--skip-prior", "insufficient_support"])
            info = dict(enhanced=False, calibration=dict(accepted=False, reason=cmd[-1]))
            (Path(cmd[4]) / "fusion.json").write_text(json.dumps(info))

        with (patch.object(jobs, "run_command", side_effect=skip),
              patch.object(jobs, "_prior_skip_reason", return_value=None),
              patch.object(native, "refine", side_effect=native.InsufficientSupport) as refine):
            result = jobs._enhance_panorama((["python", "-I", "worker"], None, "helper"), source,
                                            self.root, None, self.cancel, self.status, engine="loopmap")
            self.assertEqual(result, source)
            self.assertFalse(refine.call_args.kwargs["view_dir"].parent.exists())
            self.assertTrue(refine.call_args.kwargs["panorama"])
            self.status.assert_any_call("Kept original face poses · Too few reliable matches")

    def test_failed_360_refinement_keeps_the_original_and_can_still_add_points(self):
        native = importlib.import_module(pkg.__name__ + ".worker.native_refine")
        source = self.root / "dataset"
        source.mkdir()
        error = RuntimeError("colmap failed. See /private/refined/work/matching.log")

        def finish(cmd, log, cancel, status):
            self.assertEqual(cmd[cmd.index("--skip-prior") + 1], "refinement_failed")
            self.assertNotIn("--aligned", cmd)
            info = dict(enhanced=False, calibration=dict(accepted=False, reason="refinement_failed"),
                        depth=dict(added=0, reason="no_cuda"))
            (Path(cmd[4]) / "fusion.json").write_text(json.dumps(info))

        for weights in (None, "weights"):
            with (self.subTest(weights=weights), patch.object(jobs, "run_command", side_effect=finish) as run,
                  patch.object(jobs, "_prior_skip_reason", return_value=None),
                  patch.object(native, "refine", side_effect=error)):
                result = jobs._enhance_panorama((["python", "-I", "worker"], weights, "helper"), source,
                                                self.root, None, self.cancel, self.status, engine="loopmap")
                self.assertEqual(result, source)
                self.assertEqual("--checkpoint" in run.call_args.args[0], bool(weights))
            self.status.assert_any_call("Kept original face poses · Refinement failed · matching.log")
            self.assertEqual(json.loads((self.root / "fusion.json").read_text())["calibration"]["reason"],
                             "refinement_failed")

        def cancelled(*args, **kwargs):
            self.cancel.set()
            raise error

        with (patch.object(jobs, "run_command") as run, patch.object(jobs, "_prior_skip_reason", return_value=None),
              patch.object(native, "refine", side_effect=cancelled), self.assertRaises(InterruptedError)):
            jobs._enhance_panorama((["python", "-I", "worker"], None, "helper"), source,
                                   self.root, None, self.cancel, self.status, engine="loopmap")
        run.assert_not_called()

    def test_failed_360_worker_or_validation_keeps_the_original_dataset(self):
        source = self.root / "dataset"
        for number, (error, reason) in enumerate((
                (RuntimeError("python failed. See /private/enhancement.log"), "Refinement failed · enhancement.log"),
                (ValueError("Refinement did not retain the full capture."),
                 "Refinement failed · Refinement did not retain the full capture."),
                (InterruptedError("Cancelled"), None), (RuntimeError("python failed. See /private/enhancement.log"), None))):
            self.status.reset_mock()
            self.cancel.clear()

            def enhance(*args, **kwargs):
                if number == 3:
                    self.cancel.set()
                raise error

            with (self.subTest(number=number), patch.object(jobs.bridge, "inspect", return_value={"route": "equirect"}),
                  patch.object(jobs, "_panorama_worker"), patch.object(jobs, "export_dataset", return_value=source),
                  patch.object(jobs, "validate_dataset", side_effect=lambda dataset: dataset),
                  patch.object(jobs, "_enhance_panorama", side_effect=enhance)):
                args = ("spherical", str(self.file), str(self.root), "loopmap", 2, 3, self.cancel, self.status)
                if reason:
                    dataset, _ = jobs.reconstruct(*args, enhancement="refine", acknowledged=True)
                    self.assertEqual(dataset, source)
                    self.status.assert_called_with(f"Kept original face poses · {reason}")
                else:
                    with self.assertRaises(InterruptedError):
                        jobs.reconstruct(*args, enhancement="refine", acknowledged=True)
                    self.assertFalse(any("Kept" in str(call) for call in self.status.mock_calls))

    def test_larger_faces_reach_the_worker_only_after_refinement_and_only_if_projected(self):
        native = importlib.import_module(pkg.__name__ + ".worker.native_refine")
        source = self.root / "dataset"
        source.mkdir()
        commands = []

        def stop(cmd, log, cancel, status):
            commands.append(cmd)
            raise InterruptedError("Cancelled")

        def refine(*args, view_dir, **options):
            for folder in folders:
                (view_dir / folder).mkdir(parents=True)
            return "aligned"

        for folders in (("matching", "training"), ("matching",), ()):
            with (self.subTest(folders=folders), patch.object(jobs, "run_command", side_effect=stop),
                  patch.object(jobs, "_prior_skip_reason", return_value=None),
                  patch.object(native, "refine", side_effect=refine), self.assertRaises(InterruptedError)):
                jobs._enhance_panorama((["python", "-I", "worker"], None, "helper"), source,
                                       self.root, None, self.cancel, self.status, engine="loopmap")
        for command, folder in zip(commands, ("training", "matching")):
            self.assertEqual(command[command.index("--views") + 1], str(Path(command[4]) / "views" / folder))
        self.assertNotIn("--views", commands[2])

    def test_unverified_or_cancelled_panorama_output_is_never_published(self):
        capture = media.Capture(self.file, panorama=True)
        for cancelled in (False, True):
            def stage(cmd, log, cancel, status):
                scratch = Path(cmd[4])
                (scratch / "fusion.json").write_text('{"enhanced":true}')
                write_images(scratch / "dataset", ["rig_000000000001_lens1.jpg"])
                if cancelled:
                    cancel.set()

            with (self.subTest(cancelled=cancelled), patch.object(jobs, "run_command", side_effect=stage),
                  patch.object(jobs, "validate_dataset", side_effect=lambda path: path),
                  self.assertRaises(InterruptedError if cancelled else ValueError)):
                jobs._enhance_panorama((["python", "-I", "worker"], None, None), self.root / "dataset",
                                       self.root, capture, self.cancel, self.status)
            self.assertEqual(list(self.root.iterdir()), [self.file])

    def test_360_groups_verified_before_import(self):
        names = [f"rig_{k:012d}_lens{i}.jpg" for k in (0, 4, 15) for i in range(1, 7)]
        capture = media.Capture(self.file, panorama=True)
        write_images(self.root, names)
        self.assertEqual(slam.check_views(self.root, capture, self.cancel),
                         dict(views=18, exported_groups=3, first_frame=0, last_frame=15, max_frame_gap=11))
        (self.root / "images" / names[0]).unlink()
        with self.assertRaisesRegex(ValueError, "missing"):
            slam.check_views(self.root, capture, self.cancel)
        write_images(self.root, names[:-1] + ["rig_000000000020_lens1.jpg"])
        with self.assertRaisesRegex(ValueError, "six"):
            slam.check_views(self.root, capture, self.cancel)

    def test_multi_clip_coverage_and_summary(self):
        capture = media.Capture(self.root, clips=3)
        def export(args, log, cancel, monitor):
            write_images(self.root / "dataset", ["clip00_frame_0000.jpg", "clip02_frame_0000.jpg"])
            monitor(b"SLAM finished: 20 tracked frames, 9 keyframes, 150 map points, 1.03 px RMSE (done)", final=True)
        with patch.object(slam, "run_command", side_effect=export):
            slam.run_slam("studio", capture, self.root, options(), self.cancel, self.status)
        info = json.loads((self.root / "slam.json").read_text())
        self.assertEqual(info["missing_clip_indices"], [1])
        self.assertEqual(info["tracked_frames"], 20)
        self.assertEqual(info["views"], 2)
        self.status.assert_any_call("Some clips have no exported views · 2 / 3")
        write_images(self.root / "dataset", ["clip03_frame_0000.jpg"])
        with self.assertRaisesRegex(ValueError, "match exported"):
            slam.check_views(self.root / "dataset", capture, self.cancel)

    def test_report_separates_requested_and_actual_sky_filter_and_sample_rate(self):
        capture = media.Capture(self.file, frames=120, rate=30)
        def export(args, log, cancel, monitor):
            write_images(self.root / "dataset", ["frame_0000.jpg", "frame_0020.jpg"])
            monitor(b"SLAM sky filter: ignore_sky=on, active=off, mode=active, probes=0, "
                    b"sky_masked_keypoints=0, last_sky_fraction=0.0%\n"
                    b"SLAM finished: 90 tracked frames, 31 keyframes, 912 map points, 1.04 px RMSE", final=True)
        with patch.object(slam, "run_command", side_effect=export):
            for rate in (30, 15):
                slam.run_slam("studio", capture, self.root, options(fps=rate), self.cancel, self.status,
                              media_seconds=2.23)
                info = json.loads((self.root / "slam.json").read_text())
                self.assertTrue(info["settings"]["ignore_sky"])
                self.assertFalse(info["sky_filter"]["active"])
                self.assertEqual(info["media_seconds"], 2.23)
                self.assertEqual(info.get("tracked_percent"), 75 if rate == 30 else None)
                self.status.assert_any_call("Sky filter inactive")

    def test_native_options(self):
        flags = options(fps=14, overlap=62, sharpness=75, ignore_sky=False).flags(True)
        self.assertIn("--slam-equirectangular", flags)
        self.assertIn("--slam-no-sky-mask", flags)
        self.assertIn("--slam-frame-select", flags)
        self.assertIn("--slam-no-dense", flags)
        self.assertEqual(flags[flags.index("--slam-min-sharpness") + 1], "0.75")
        self.assertEqual(flags[flags.index("--slam-max-overlap") + 1], "62")
        self.assertEqual(flags[flags.index("--slam-fps") + 1], "14")
        self.assertEqual(options(dense=True, select=False).flags(False), ["--slam-fps", "30"])
        self.assertIn("--slam-max-frames", options(target_frames=75).flags(True))
        self.assertIn("--slam-export-fps", options(export_fps=0.5).flags(False))
        for kw in (dict(fps=0), dict(width=1440), dict(sharpness=180), dict(overlap=-1),
                   dict(target_frames=1), dict(target_frames=2, export_fps=1), dict(export_fps=0.09)):
            with self.assertRaises(ValueError):
                options(**kw)


class PreviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.job = Path(temp.name).resolve()
        self.clip = media.Capture(self.job / "source.mp4", panorama=True)
        self.host = Mock()
        for field in ("project_is_dirty", "project_has_path", "has_scene", "has_trainer", "is_training_active"):
            getattr(self.host, field).return_value = False
        self.host.get_scene_generation.return_value = 1
        self.flow = workflow.Workflow()
        self.capture = Mock()
        self.controller = self.capture.get_controller.return_value
        self.controller.source = None
        self.controller.calibration_path = ""
        self.controller.dropped_mask_paths = []
        self.controller.source_change_blocked.return_value = False
        self.controller.loading = True
        self.controller.error = ""
        self.controller.slam_ignore_sky = True
        self.controller.slam_no_dense = False
        self.controller.can_start_slam.return_value = True
        self.controller.packed_layout_choice.return_value = "side_by_side"
        self.controller.metadata = {}
        self.controller.capture_path = str(self.clip.path)
        self.controller.frame_sel_sharp_only = self.controller.frame_sel_spatial = True
        modules = patch.dict(sys.modules, {"lfs_plugins.capture": self.capture})
        modules.start()
        self.addCleanup(modules.stop)

    def submit(self, **kwargs):
        with patch.object(workflow, "reconstruct", return_value=(self.clip, self.job)):
            self.flow.prepare(self.host, "spherical", str(self.clip.path), "", "studio", 10, None,
                              preview=True, **kwargs)
            self.flow.thread.join(5)
        self.capture.open_capture.assert_not_called()

    def opened(self):
        self.flow.tick(self.host)
        self.assertEqual(self.flow.state, "opening")
        self.controller.source = object()
        self.controller.loading = False

    def test_wait_for_equirectangular_reload_before_tracking(self):
        self.submit(slam=options(fps=16, ignore_sky=False, target_frames=60, sharpness=65, overlap=50))
        self.opened()
        c = self.controller
        self.capture.open_capture.assert_called_once_with(str(self.clip.path), auto_start=False,
                                                          output_path=str(self.job / "dataset"))
        self.flow.tick(self.host)
        c.change_packed_layout.assert_called_once_with("equirectangular")
        c.start_slam.assert_not_called()
        c.metadata["equirectangular_tracking"] = True
        self.flow.tick(self.host)
        self.assertEqual(self.flow.state, "idle")
        c.set_slam_fps.assert_called_once_with(16)
        c.toggle_slam_no_dense.assert_called_once()
        c.toggle_slam_ignore_sky.assert_called_once()
        c.set_frame_sel_min_sharpness_pct.assert_called_once_with(65)
        c.set_frame_sel_max_overlap_pct.assert_called_once_with(50)
        c.set_frame_sel_max_frames.assert_called_once_with(60)
        c.open_stage.assert_called_once_with(4)
        c.start_slam.assert_called_once()
        self.host.load_file.assert_not_called()
        self.host.start_training.assert_not_called()

    def test_review_masks_leaves_tracking_to_the_user(self):
        self.submit(review=True, slam=options(select=False))
        self.opened()
        self.controller.metadata["equirectangular_tracking"] = True
        self.flow.tick(self.host)
        self.controller.change_packed_layout.assert_not_called()
        self.controller.open_stage.assert_called_once_with(3)
        self.controller.start_slam.assert_not_called()
        self.controller.toggle_frame_sel_sharp_only.assert_called_once()
        self.assertEqual(self.controller.frame_sel_export_fps, 0)

    def test_existing_capture_blocks_early_and_late_handoff(self):
        self.controller.source = object()
        with self.assertRaisesRegex(RuntimeError, "Close the current"):
            self.submit()
        self.controller.source = None
        self.controller.dropped_mask_paths = ["unsaved.png"]
        with self.assertRaisesRegex(RuntimeError, "Close the current"):
            self.submit()
        self.controller.dropped_mask_paths = []
        self.submit()
        self.controller.source = object()
        self.flow.tick(self.host)
        self.capture.open_capture.assert_not_called()
        self.assertIn("Close the current", self.flow.message)

    def test_project_change_or_cancel_does_not_start_slam(self):
        self.submit()
        self.host.get_scene_generation.return_value = 2
        self.flow.tick(self.host)
        self.capture.open_capture.assert_not_called()
        self.assertIn("scene changed", self.flow.message)
        self.submit()
        self.opened()
        self.flow.cancel.set()
        self.flow.tick(self.host)
        self.controller.start_slam.assert_not_called()
        self.assertEqual((self.flow.state, self.flow.message), ("idle", "Cancelled"))

    def test_changed_capture_path_does_not_start_slam(self):
        self.submit()
        self.opened()
        self.controller.capture_path = str(self.job / "other.mp4")
        self.flow.tick(self.host)
        self.controller.start_slam.assert_not_called()
        self.assertIn("source changed", self.flow.message)

    def test_unconfirmed_projection_never_starts_pinhole_tracking(self):
        self.submit()
        self.opened()
        self.flow.tick(self.host)
        self.flow.tick(self.host)
        self.controller.start_slam.assert_not_called()
        self.assertIn("Equirectangular", self.flow.message)


HELPERS = ("taskkill", "/bin/sh")
# Runs a worker the way the panel does, then leaves without cleanup once told to.
HOST = """import os, sys, threading
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from commands import run_command
running = threading.Event()
threading.Thread(target=run_command, args=(sys.argv[3:], Path(sys.argv[2]), threading.Event()),
                 kwargs={"monitor": lambda data, final: running.set()}, daemon=True).start()
running.wait()
print("running", flush=True)
sys.stdin.readline()
os._exit(0)
"""


def wrapped_program(root, server):
    # The Windows COLMAP package includes COLMAP.bat, which runs colmap.exe as a grandchild.
    program = "import socket, sys; socket.create_connection(('127.0.0.1', int(sys.argv[1]))).recv(1)"
    wrapper = Path(root) / "colmap.bat"
    wrapper.write_text("@%*\n" if os.name == "nt" else '"$@"\nexit $?\n')
    shell = [] if os.name == "nt" else ["sh"]
    return [*shell, str(wrapper), sys.executable, "-c", program, str(server.getsockname()[1])]


class ProcessTests(unittest.TestCase):
    def assert_ended(self, peer):
        # The OS closes the connection when the program ends. Closing our side frees a survivor.
        with peer:
            peer.settimeout(8)
            try:
                self.assertEqual(peer.recv(1), b"")
            except ConnectionResetError:
                pass
            except TimeoutError:
                self.fail("The wrapped program is still running")

    def test_carriage_returns_and_split_records(self):
        events = []
        reader = progress.SlamProgress(events.append)
        reader.started -= 10
        reader(b"\rSLAM [###] 46% [00m:10s<00m:12s] Tracking | 1.2k")
        self.assertFalse(events)
        reader(b"f 67kf 500 pts\rSLAM [###] 94% [00m:20s<00m:01s] Refining | 67kf 529 pts\r")
        self.assertIn("SLAM tracking · 46%", events[0])
        self.assertIn("67 KF · 500 pts · ETA 00m:12s", events[0])
        self.assertIn("Refining map", events[1])
        reader(b"[info] SLAM finished: 1203 tracked frames, 67 keyframes, 529 map points, 1.04 px RMSE", final=True)
        self.assertEqual(reader.summary["tracked_frames"], 1203)
        self.assertEqual(reader.summary["rmse_px"], 1.04)

    def test_encoder_estimate_uses_steady_speed_and_complete_rows(self):
        events = []
        with patch.object(progress.time, "monotonic", side_effect=[0, 10, 10.5, 11]):
            reader = progress.EncodingProgress(events.append, 200)
            reader(b"frame=0\nframe=5\nframe=3")
            self.assertNotIn("ETA", events[-1])
            reader(b"0\n")
            self.assertNotIn("ETA", events[-1])
            reader(b"frame=55", final=True)
            self.assertEqual(events[-1], "Preparing video · 27% · 55 / 200 · 50.0 fps · ETA 3s")

    def test_encoder_launch_failure_reaps_started_producer(self):
        spawned = []
        popen = subprocess.Popen

        def launch(*args, **kwargs):
            child = popen(*args, **kwargs)
            if args[0][0] not in HELPERS:
                spawned.append(child)
            return child

        with (tempfile.TemporaryDirectory() as tmp, patch.object(commands.subprocess, "Popen", side_effect=launch),
              self.assertRaises(FileNotFoundError)):
            commands.run_command([str(Path(tmp) / "missing")], Path(tmp) / "worker.log", threading.Event(),
                                 producer=[sys.executable, "-c", "import time; time.sleep(20)"])
        self.assertEqual(len(spawned), 1)
        self.assertIsNotNone(spawned[0].poll())

    def test_failed_producer_stops_encoder(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(RuntimeError):
            commands.run_command([sys.executable, "-c", "import time; time.sleep(20)"],
                                 Path(tmp) / "worker.log", threading.Event(),
                                 producer=[sys.executable, "-c", "raise SystemExit(2)"])

    def test_cancel_stops_both_processes(self):
        cancel = threading.Event()
        created, guards = [], []
        popen = subprocess.Popen
        def launch(*args, **kwargs):
            proc = popen(*args, **kwargs)
            (guards if args[0][0] in HELPERS else created).append(proc)
            if len(created) == 2:
                cancel.set()
            return proc
        with (tempfile.TemporaryDirectory() as tmp, patch.object(commands.subprocess, "Popen", side_effect=launch),
              self.assertRaises(InterruptedError)):
            cmd = [sys.executable, "-c", "import time; time.sleep(20)"]
            commands.run_command(cmd, Path(tmp) / "worker.log", cancel, producer=cmd)
        self.assertEqual(len(created), 2)
        self.assertTrue(all(p.poll() is not None for p in created + guards))

    def test_cancel_stops_program_behind_wrapper(self):
        cancel = threading.Event()
        peers = []
        with (tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp,
              socket.create_server(("127.0.0.1", 0)) as server):
            server.settimeout(30)

            def cancel_once_running(data, *, final):
                if not peers:
                    peers.append(server.accept()[0])
                    cancel.set()

            with self.assertRaises(InterruptedError):
                commands.run_command(wrapped_program(tmp, server), Path(tmp) / "worker.log", cancel,
                                     monitor=cancel_once_running)
            self.assert_ended(peers[0])

    def test_program_ends_when_studio_exits_or_crashes(self):
        for crash in (False, True):
            with (self.subTest(crash=crash), tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp,
                  socket.create_server(("127.0.0.1", 0)) as server):
                server.settimeout(30)
                cmd = [sys.executable, "-c", HOST, str(Path(commands.__file__).parent), str(Path(tmp) / "worker.log"),
                       *wrapped_program(tmp, server)]
                with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as host:
                    try:
                        peer = server.accept()[0]
                        self.assertEqual(host.stdout.readline().strip(), b"running")
                    finally:
                        if crash:
                            host.kill()
                self.assert_ended(peer)
