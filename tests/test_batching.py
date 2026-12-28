# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline checks for perspective model batching."""

from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

try:
    import cv2
    import numpy as np
    from PIL import Image
    from scipy.spatial.transform import Rotation
except ModuleNotFoundError:
    np = None
else:
    from worker import batching, sequence


def scene(ids):
    poses = np.repeat(np.eye(4)[None], len(ids), axis=0)
    poses[:, :3, :3] = Rotation.from_euler("y", ids[:, None] * .005).as_matrix()
    poses[:, :3, 3] = np.stack((ids * .04, np.sin(ids * .1), ids * .03), axis=1)
    k = np.tile([[22., 0, 12], [0, 21., 8], [0, 0, 1]], (len(ids), 1, 1))
    k[:, 0, 0] += ids * .1
    yy, xx = np.mgrid[:16, :24]
    depth = 2 + ids[:, None, None] * .01 + xx * .02 + yy * .01
    return poses, k, depth.astype(np.float32), None


@unittest.skipIf(np is None, "Requires the isolated model environment")
class Batching(unittest.TestCase):
    def test_full_coverage_and_order(self):
        for count, budget in [(405, 96), (600, 8), (5000, 24), (128, 64), (98, 96), (25, 24), (4, 2)]:
            anchor, *windows = batching.plan(count, budget)
            self.assertEqual((anchor[0], anchor[-1]), (0, count - 1))
            for chunk in [anchor, *windows]:
                self.assertLessEqual(len(chunk), budget)
                self.assertTrue((np.diff(chunk) > 0).all())
            np.testing.assert_array_equal(np.unique(np.concatenate(windows)), np.arange(count))
            for prev, cur in zip(windows, windows[1:]):
                self.assertTrue(len(np.intersect1d(prev, cur)) >= budget // 3)
        self.assertEqual(len(batching.plan(405, 96)), 7)
        self.assertEqual(len(batching.plan(24, 24)), 1)

    def test_hierarchy_preserves_all_views_and_depth_on_disk(self):
        count = 701
        ids = np.arange(count)
        reference = scene(ids)
        quality = np.ones(count)
        quality[10] = 9.
        calls = []

        def predict(indices):
            calls.append(len(indices))
            poses, k, depth, _ = scene(indices)
            return poses, k, depth, depth * 2

        with tempfile.TemporaryDirectory() as tmp:
            progress = Mock()
            poses, k, depth, confidence = batching.run(
                count, 24, predict, progress, MemoryError, Mock(),
                engine="omega", scratch=Path(tmp), quality=quality)
            self.assertTrue(any(c.args[0].startswith("Processing section") for c in progress.call_args_list))
            self.assertLessEqual(max(calls), 24)
            self.assertIsInstance(depth, np.memmap)
            self.assertIsInstance(confidence, np.memmap)
            for value, target in zip((poses, k, depth), reference[:3]):
                np.testing.assert_allclose(value, target, atol=2e-5)
            np.testing.assert_allclose(confidence, reference[2] * 2)
            del depth, confidence

    def test_anchor_quality_and_bounded_alignment_retry(self):
        quality = np.ones(100)
        quality[10] = 10
        anchor = batching.plan(100, 12, quality=quality)[0]
        self.assertEqual((anchor[0], anchor[1], anchor[-1]), (0, 10, 99))
        progress = Mock()
        with patch.object(batching, "_merge", side_effect=batching.AlignmentError("no overlap")) as merge:
            with self.assertRaises(batching.AlignmentError):
                batching.run(100, 12, scene, progress, MemoryError, Mock(), quality=quality)
        self.assertEqual(merge.call_count, 2)
        self.assertGreater(len(merge.call_args_list[1].args[0]), len(merge.call_args_list[0].args[0]))
        progress.assert_any_call("Retrying alignment")

    def test_batch_cache_requires_same_content_order_model_and_revision(self):
        rgb = np.arange(4 * 16 * 24 * 3, dtype=np.uint16).reshape(4, 16, 24, 3)
        rgb = (rgb // 100).astype(np.uint8)
        ids = np.arange(len(rgb))
        progress = Mock()

        def predict(indices):
            poses, k, depth, _ = scene(indices)
            return poses, k, depth, depth * 2

        network = Mock(side_effect=predict)
        with tempfile.TemporaryDirectory() as tmp:
            def run(indices, engine="omega", revision="one"):
                digests, _ = sequence.describe(rgb)
                return sequence.cached_predict(network, rgb, digests, engine, revision, tmp, progress)(indices)

            first = run(ids)
            second = run(ids)
            self.assertEqual(network.call_count, 1)
            np.testing.assert_array_equal(first[3], second[3])
            progress.assert_called_once_with("Reusing batch · 4 views")
            folder = Path(tmp) / ".capture-bridge-cache"
            next(folder.glob("*.npz")).write_bytes(b"interrupted")
            run(ids)
            run(ids[::-1])
            run(ids, revision="two")
            run(ids, engine="loopmap")
            rgb[0, 0, 0, 0] += 1
            run(ids)
            self.assertEqual(network.call_count, 6)
            self.assertFalse(list(folder.glob("*.partial")))

    def test_prepare_cache_on_first_split_even_after_single_pass_oom(self):
        def predict(ids):
            if len(ids) > 10:
                raise MemoryError("allocation")
            return scene(ids)

        prepare = Mock(return_value=(predict, np.ones(21)))
        output = batching.run(21, 24, predict, Mock(), MemoryError, Mock(), prepare_batches=prepare)
        prepare.assert_called_once_with(predict)
        np.testing.assert_allclose(output[0], scene(np.arange(21))[0], atol=2e-5)

    def test_invalid_cameras_never_become_cache_entries(self):
        rgb = np.zeros((3, 16, 24, 3), dtype=np.uint8)
        poses, k, depth, _ = scene(np.arange(3))
        k[1, 0, 0] = 0
        with tempfile.TemporaryDirectory() as tmp:
            predict = sequence.cached_predict(
                Mock(return_value=(poses, k, depth, None)), rgb, sequence.describe(rgb)[0],
                "loopmap", "one", tmp, Mock())
            with self.assertRaises(ValueError):
                predict(np.arange(3))
            self.assertFalse(list((Path(tmp) / ".capture-bridge-cache").iterdir()))

    def test_budget_and_single_batch(self):
        for gib, edge, expected in [(14, 384, 96), (8, 384, 64), (6, 384, 48),
                                    (5, 384, 24), (5, 512, 12), (14, 512, 24)]:
            self.assertEqual(batching.budget_for(gib * 2**30, edge), expected)
        prediction = Mock(side_effect=scene)
        result = batching.run(20, 24, prediction, Mock(), MemoryError, Mock())
        prediction.assert_called_once()
        np.testing.assert_array_equal(result[0], scene(np.arange(20))[0])

    def test_registration_recovers_pose_intrinsics_and_depth_after_oom(self):
        count = 45
        attempts = []
        progress, clear = Mock(), Mock()

        def predict(ids):
            if len(ids) > 16 and attempts:
                raise MemoryError("allocator")
            poses, k, depth, _ = scene(ids)
            attempts.append(len(ids))
            # Each local model has its own arbitrary orientation, scale and origin.
            if np.all(np.diff(ids) == 1):
                factor = 1.5 + ids[0] * .05
                r = Rotation.from_euler("xyz", [.8, .7, -.4]).as_matrix()
                poses[:, :3, :3] = r @ poses[:, :3, :3]
                poses[:, :3, 3] = factor * poses[:, :3, 3] @ r.T + [1., -2., .5]
                depth *= factor
            return poses, k, depth, None

        result = batching.run(count, 24, predict, progress, MemoryError, clear)
        clear.assert_called_once_with()
        self.assertEqual(attempts[0], 24)
        self.assertTrue(all(n == 16 for n in attempts[1:]))
        for value, target in zip(result[:3], scene(np.arange(count))[:3]):
            np.testing.assert_allclose(value, target, atol=2e-5)
        self.assertIsNone(result[3])
        progress.assert_any_call("Retrying smaller batches · 16 views")

    def test_omega_budget_and_single_pass(self):
        for gib, edge, expected in [(11, 384, 96), (9, 384, 48), (8, 384, 24),
                                    (7, 384, 12), (9, 512, 24), (8, 512, 12)]:
            self.assertEqual(batching.budget_for(gib * 2**30, edge, engine="omega"), expected)
        poses, k, depth, _ = scene(np.arange(12))
        result = (poses, k, depth, depth * 3)
        predict, progress = Mock(return_value=result), Mock()
        output = batching.run(12, 24, predict, progress, MemoryError, Mock(), engine="omega")
        self.assertIs(output, result)
        predict.assert_called_once()
        progress.assert_called_once_with("VGGT-Omega inference")

    def test_omega_retries_and_keeps_confidence_with_its_depth(self):
        count = 45
        attempts = []
        progress, clear = Mock(), Mock()

        def predict(ids):
            attempts.append(len(ids))
            if len(attempts) == 2:
                raise MemoryError("allocation")
            poses, k, depth, _ = scene(ids)
            # Distinguish repeated views without changing the geometry significantly.
            marker = np.float32(len(attempts) / 10000)
            k[:, 1, 1] += marker
            confidence = np.broadcast_to(ids[:, None, None] + len(attempts) * 100, depth.shape).copy()
            return poses, k, depth, confidence

        poses, k, depth, confidence = batching.run(
            count, 24, predict, progress, MemoryError, clear, engine="omega")
        self.assertEqual(attempts[:2], [24, 24])
        self.assertEqual(attempts[2:], [16] * len(batching.plan(count, 16)))
        clear.assert_called_once_with()
        progress.assert_any_call("Retrying smaller batches · 16 views")
        progress.assert_any_call("VGGT-Omega batch · 1 / 5 · 16 views")
        self.assertEqual(confidence.shape, depth.shape)
        self.assertEqual(len(poses), count)
        owner = np.rint((k[:, 1, 1] - 21) * 10000)
        self.assertTrue(np.all(owner >= 4))  # Failed attempt and global anchors are excluded.
        expected = (np.arange(count) + 100 * owner)[:, None, None]
        np.testing.assert_array_equal(confidence, np.broadcast_to(expected, depth.shape))

    def test_omega_rejects_missing_or_misaligned_confidence(self):
        for bad in [None, np.ones((2, 1, 1))]:
            def predict(ids):
                return (*scene(ids)[:3], bad)

            with self.assertRaisesRegex(ValueError, "confidence"):
                batching.run(40, 16, predict, Mock(), MemoryError, Mock(), engine="omega")

    def test_retry_is_bounded_and_only_handles_allocator_failure(self):
        for failure, calls in [(MemoryError(), 3), (ValueError(), 1)]:
            prediction = Mock(side_effect=failure)
            with self.assertRaises(type(failure)):
                batching.run(24, 16, prediction, Mock(), MemoryError, Mock())
            self.assertEqual(prediction.call_count, calls)

    def test_rejects_invalid_depth_and_batch_disagreement(self):
        def broken(ids):
            poses, k, depth, _ = scene(ids)
            depth.fill(0)
            return poses, k, depth, None

        with self.assertRaises(ValueError):
            batching.run(48, 16, broken, Mock(), MemoryError, Mock())

        def inconsistent(ids):
            poses, k, depth, _ = scene(ids)
            if ids[0] > 0:
                poses[:, :3, :3] = Rotation.from_euler("x", ids[:, None] * 1.25).as_matrix()
            return poses, k, depth, None

        with self.assertRaises(ValueError):
            batching.run(32, 16, inconsistent, Mock(), MemoryError, Mock())

    def test_windows_budget_uses_free_physical_vram_when_cuda_overreports(self):
        import subprocess
        from unittest.mock import patch
        from worker import predict

        torch = Mock()
        torch.cuda.mem_get_info.return_value = (14 * 2**30, 16 * 2**30)
        with (patch.object(predict.sys, "platform", "win32"),
              patch.object(subprocess, "CREATE_NO_WINDOW", 0, create=True),
              patch.object(subprocess, "check_output", return_value="9216,16384") as call):
            free, total = predict.available_memory(torch)
            self.assertEqual(free, 9 * 2**30)
            self.assertEqual(batching.budget_for(free, 384), 64)
            self.assertEqual(total, 16 * 2**30)
            call.return_value = "9216,16384\n1024,8192"
            self.assertEqual(predict.available_memory(torch), torch.cuda.mem_get_info.return_value)
            call.side_effect = FileNotFoundError()
            self.assertEqual(predict.available_memory(torch), torch.cuda.mem_get_info.return_value)

    def test_linux_budget_uses_cuda_device_memory(self):
        from unittest.mock import patch
        from worker import predict

        torch = Mock()
        torch.cuda.mem_get_info.return_value = (8 * 2**30, 16 * 2**30)
        with (patch.object(predict.sys, "platform", "linux"),
              patch("subprocess.check_output", side_effect=AssertionError)):
            free, total = predict.available_memory(torch)
            self.assertEqual((free, total), torch.cuda.mem_get_info.return_value)
            self.assertEqual(batching.budget_for(free, 384), 64)


class NativeRefine(unittest.TestCase):
    def test_photo_writes_are_bounded_and_published_together(self):
        from worker import native_refine

        with tempfile.TemporaryDirectory() as tmp:
            scratch = Path(tmp)
            target = scratch / "published"
            tasks = [(i, f"view_{i:06d}.png", (12, 8)) for i in range(1, 12)]
            progress = []
            barrier = threading.Barrier(4, timeout=5)
            writers = set()

            def save(index, path, size):
                self.assertFalse(target.exists())
                writers.add(threading.get_ident())
                if index <= 4:
                    barrier.wait()
                path.write_text(str(index))

            with (patch.object(native_refine.os, "cpu_count", return_value=16),
                  patch.object(native_refine, "_save_photo", save)):
                native_refine.write_photos(tasks, scratch, target, progress.append)
            self.assertEqual(len(writers), 4)
            self.assertEqual([int(p.read_text()) for p in sorted(target.iterdir())], list(range(1, 12)))
            counts = [int(message.split(" · ")[1].split()[0]) for message in progress]
            self.assertEqual(counts, sorted(set(counts)))
            self.assertEqual((counts[0], counts[-1]), (0, 11))

    def test_photo_failure_stops_submission_without_publishing(self):
        from worker import native_refine

        with tempfile.TemporaryDirectory() as tmp:
            scratch = Path(tmp)
            target = scratch / "published"
            tasks = [(i, f"{i}.png", (12, 8)) for i in range(10)]
            with (patch.object(native_refine.os, "cpu_count", return_value=1),
                  patch.object(native_refine, "_save_photo", side_effect=OSError("decode")) as save):
                with self.assertRaisesRegex(OSError, "decode"):
                    native_refine.write_photos(tasks, scratch, target, Mock())
            save.assert_called_once()
            self.assertFalse(target.exists())

    def simulate(self, *, build="with CUDA", mode="auto", visible="0", fail=None):
        from worker import native_refine

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.job = Path(temp.name)
        self.work = self.job / "refined/work"
        self.commands = {}
        self.events = []
        cancel = object()

        def execute(cmd, log, token, **kwargs):
            self.assertIs(token, cancel)
            self.commands.setdefault(log.stem, []).append(cmd)
            log.write_text("")
            if log.stem == "colmap":
                log.write_text(f"COLMAP 4.3.0 (Commit ABC {build})\n")
            elif log.stem == "pairs":
                (log.parent / "pairs.json").write_text('{"frames":100,"selected":550,"tolerance":0.01}')
            elif log.stem == "verify":
                log.write_text("Registered images: 100\n")
            if fail and log.stem == fail[0] and len(self.commands[log.stem]) == 1:
                log.write_text(fail[1])
                if fail[2]:
                    raise fail[2]("stage failed")

        with (patch.object(native_refine.shutil, "which", return_value="colmap"),
              patch.dict("os.environ", CAPTURE_BRIDGE_REFINE_DEVICE=mode, CUDA_VISIBLE_DEVICES=visible)):
            native_refine.refine(self.job, "python", self.job / "prior_pose_refine.py",
                                 cancel, self.events.append, execute)

    def test_refine_keeps_stages_separate_and_merges_without_second_image_export(self):
        self.simulate()
        commands = {stage: cmds[0] for stage, cmds in self.commands.items()}
        self.assertEqual(len([k for k in commands if k.startswith("ba_")]), 3)
        self.assertLess(list(commands).index("matching"), list(commands).index("init"))
        self.assertIn("restore-prior-poses", commands["restore"])
        self.assertIn("merge-points", commands["merge"])
        self.assertFalse(any("image_undistorter" in cmd for cmd in commands.values()))
        self.assertTrue((self.work / "timing.json").is_file())
        self.assertEqual(commands["extract"][-2:], ["--FeatureExtraction.use_gpu", "1"])
        self.assertEqual(commands["matching"][-2:], ["--FeatureMatching.use_gpu", "1"])
        for i in range(3):
            self.assertEqual(commands[f"triangulate_{i}"][-2:], ["--Mapper.ba_use_gpu", "1"])
            self.assertEqual(commands[f"ba_{i}"][-2:], ["--BundleAdjustmentCeres.use_gpu", "1"])

    def test_cpu_build_masked_gpu_and_explicit_cpu(self):
        for options in (dict(build="without CUDA"), dict(visible=""), dict(visible="-1"), dict(mode="cpu")):
            with self.subTest(options=options):
                self.simulate(**options)
                for name in ("extract", "matching", "triangulate_0", "ba_2"):
                    self.assertEqual(self.commands[name][0][-1], "0")

    def test_retry_only_failed_stage_then_stay_on_cpu(self):
        for name, message, error in (("extract", "Failed to create feature extractor.", None),
                                     ("matching", "Not enough GPU memory", RuntimeError),
                                     ("ba_0", "CUDA error: out of memory", RuntimeError)):
            with self.subTest(name=name):
                self.simulate(fail=(name, message, error))
                self.assertEqual([c[-1] for c in self.commands[name]], ["1", "0"])
                self.assertEqual(self.commands["ba_2"][0][-1], "0")
                self.assertEqual(len(self.commands["photos"]), 1)
                self.assertEqual((self.work / f"{name}.gpu.log").read_text(), message)
                self.assertTrue(any("CUDA → CPU" in event for event in self.events))

    def test_cancel_and_non_gpu_failure_do_not_retry(self):
        for message, error in (("CUDA error", InterruptedError), ("Invalid database", RuntimeError)):
            with self.subTest(error=error):
                with self.assertRaises(error):
                    self.simulate(fail=("matching", message, error))
                self.assertEqual(len(self.commands["matching"]), 1)
                self.assertNotIn("init", self.commands)

    def test_cancel_during_photo_preparation_removes_scratch(self):
        with self.assertRaises(InterruptedError):
            self.simulate(fail=("photos", "Interrupted", InterruptedError))
        self.assertFalse(Path(self.commands["photos"][0][-1]).exists())
        self.assertFalse((self.job / "refined/dataset/images").exists())
        self.assertNotIn("extract", self.commands)
