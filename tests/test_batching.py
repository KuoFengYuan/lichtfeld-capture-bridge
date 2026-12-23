# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline checks for the perspective LoopMap worker."""

import unittest
from unittest.mock import Mock

try:
    import cv2
    import numpy as np
    from PIL import Image
    from scipy.spatial.transform import Rotation
except ModuleNotFoundError:
    np = None
else:
    from worker import batching


def scene(ids):
    poses = np.repeat(np.eye(4)[None], len(ids), axis=0)
    poses[:, :3, :3] = Rotation.from_euler("y", ids * .005).as_matrix()
    poses[:, :3, 3] = np.stack((ids * .04, np.sin(ids * .1), ids * .03), axis=1)
    k = np.tile([[22., 0, 12], [0, 21., 8], [0, 0, 1]], (len(ids), 1, 1))
    k[:, 0, 0] += ids * .1
    yy, xx = np.mgrid[:16, :24]
    depth = 2 + ids[:, None, None] * .01 + xx * .02 + yy * .01
    return poses, k, depth.astype(np.float32), None


@unittest.skipIf(np is None, "Requires the isolated model environment")
class Batching(unittest.TestCase):
    def test_full_coverage_and_order(self):
        for count, budget in [(405, 96), (600, 8), (128, 64), (98, 96), (25, 24), (4, 2)]:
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
                poses[:, :3, :3] = Rotation.from_euler("x", ids * 1.25).as_matrix()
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

    def test_refine_keeps_stages_separate_and_merges_without_second_image_export(self):
        import json
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from worker import native_refine

        commands = {}
        cancel = object()
        with tempfile.TemporaryDirectory() as directory:
            job = Path(directory)

            def execute(cmd, log, token, **kwargs):
                self.assertIs(token, cancel)
                commands[log.stem] = cmd
                if log.stem == "pairs":
                    (log.parent / "pairs.json").write_text(
                        json.dumps(dict(frames=30, selected=55, tolerance=.01)))
                if log.stem == "verify":
                    log.write_text("Registered images: 30\n")

            with patch.object(native_refine.shutil, "which", return_value="colmap"):
                native_refine.refine(job, "python", job / "prior_pose_refine.py", cancel, Mock(), execute)
            self.assertEqual(len([k for k in commands if k.startswith("ba_")]), 3)
            self.assertLess(list(commands).index("matching"), list(commands).index("init"))
            self.assertIn("restore-prior-poses", commands["restore"])
            self.assertIn("merge-points", commands["merge"])
            self.assertFalse(any("image_undistorter" in cmd for cmd in commands.values()))
            self.assertTrue((job / "refined/work/timing.json").is_file())
