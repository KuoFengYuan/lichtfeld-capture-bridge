# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline checks for perspective and grouped panorama model batching."""

from contextlib import nullcontext
from importlib.util import find_spec
import json
from pathlib import Path
import struct
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

if all(find_spec(name) for name in ("cv2", "numpy", "PIL", "scipy")):
    import numpy as np
    from scipy.spatial.transform import Rotation

    from worker import batching, planning, predict as inference, sequence
else:
    np = None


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

    def test_batch_estimates_cover_whole_inputs_across_window_and_section_boundaries(self):
        for group in (1, 6, 8):
            for budget in (12, 24, 64, 96):
                capacity = planning.group_capacity(budget, group)
                threshold = min(576, max(128, capacity * 8)) // group
                whole = 22 * capacity // group
                for count in (2, capacity // group, capacity // group + 1, threshold, threshold + 1, 348,
                              whole, whole + 1):
                    views = count * group
                    size = planning.section_size(views, capacity, group)
                    sections = batching.plan(views, size, group=group)
                    windows = batching.plan(size, capacity, group=group)
                    self.assertEqual(planning.estimated_batches(views, budget, group), len(sections) * len(windows))
                    for chunks, total in ((sections, views), (windows, size)):
                        ids = np.concatenate(chunks)
                        np.testing.assert_array_equal(np.unique(ids), np.arange(total))
                        self.assertTrue((ids[::group] % group == 0).all())
                        self.assertTrue((np.diff(ids.reshape(-1, group), axis=1) == 1).all())

    def test_medium_panorama_recordings_use_one_section_if_batches_hold_enough_anchors(self):
        # 180 and 348 panoramas needed 40 and 60 passes with sections.
        for panoramas, budget, passes in ((180, 96, 19), (348, 96, 36), (352, 96, 36), (180, 64, 31)):
            self.assertEqual(planning.estimated_batches(panoramas * 6, budget, 6), passes)
        # Longer recordings, small batches and regular views keep bounded sections.
        for views, budget, group in ((353 * 6, 96, 6), (348 * 6, 60, 6), (180 * 6, 24, 6), (881, 96, 1)):
            self.assertLessEqual(planning.section_size(views, budget, group), 576)

    def test_full_panorama_groups_survive_anchors_sections_and_cuda_retry(self):
        for width in (6, 8):
            count = 240 * width
            calls = []
            progress = Mock()

            def predict(ids):
                np.testing.assert_array_equal(ids.reshape(-1, width) % width,
                                              np.tile(np.arange(width), (len(ids) // width, 1)))
                calls.append(len(ids))
                if len(calls) == 1:
                    raise MemoryError
                return scene(ids)

            with self.subTest(width=width):
                actual = batching.run(count, 96, predict, progress, MemoryError, Mock(),
                                      group=width, quality=np.ones(count))
                self.assertEqual(calls[0], 96)
                self.assertLessEqual(max(calls[1:]), 64)
                self.assertEqual(len(calls) - 1, planning.estimated_batches(count, 64, width))
                self.assertTrue(any("Processing section" in c.args[0] for c in progress.call_args_list))
                for array, expected in zip(actual[:3], scene(np.arange(count))[:3]):
                    np.testing.assert_allclose(array, expected, atol=2e-5)
                with self.assertRaisesRegex(ValueError, "Incomplete"):
                    batching.run(count - 1, 96, predict, Mock(), MemoryError, Mock(), group=width)

    def test_overlaps_blend_every_face_at_the_same_weight_and_switch_depth_together(self):
        for width in (6, 8):
            ids = [np.arange(7 * width), np.arange(5 * width), np.arange(2 * width, 7 * width)]
            chunks = []
            for i, indices in enumerate(ids):
                poses, k, depth, _ = scene(indices)
                poses[:, 0, 3] = i
                depth[:] = i
                chunks.append(batching._Chunk(indices, poses, k, depth, None))
            with patch.object(batching, "_align", return_value=[(1, np.eye(3), np.zeros(3))] * 3):
                poses, _, depth, _ = batching._merge(chunks, 7 * width, group=width)
            centers = poses[:, 0, 3].reshape(-1, width)
            np.testing.assert_allclose(centers, centers[:, :1].repeat(width, axis=1))
            self.assertAlmostEqual(centers[3, 0], 1.5)
            np.testing.assert_array_equal(depth[:, 0, 0], np.repeat([1, 1, 1, 2, 2, 2, 2], width))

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

    def cached_inference(self, engine, count, factory, *, group=1):
        # Use distinct RGB pixels so a cache hit must also respect view order.
        rgb = np.zeros((count, 16, 24, 3), dtype=np.uint8)
        rgb[:, 0, 0, 0] = np.arange(count)
        # SciPy's array dispatcher checks torch.Tensor whenever the module is present.
        gpu = Mock(Tensor=type("Tensor", (), {}))
        gpu.cuda.OutOfMemoryError = MemoryError
        gpu.inference_mode.side_effect = nullcontext
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        job = Path(folder.name) / "job"
        job.mkdir()
        self.events = []
        backend = "loopmap_predictor" if engine == "loopmap" else "_omega_predictor"

        def run():
            self.events.clear()
            with (patch.dict("sys.modules", torch=gpu), patch.object(inference, backend, factory),
                  patch.object(inference, "available_memory", return_value=(12 * 2**30,) * 2),
                  patch.object(inference, "report", self.events.append)):
                return inference.infer(engine, "checkpoint", rgb, batchable=True, job=job, group=group)

        return run, job.parent / ".capture-bridge-cache"

    def test_single_batch_cache_reuses_predictions_without_loading_either_model(self):
        for engine in ("loopmap", "omega"):
            with self.subTest(engine=engine):
                poses, k, z, _ = scene(np.arange(12))
                result = (poses, k, z, z * 2 if engine == "omega" else None)
                factory = Mock(return_value=Mock(return_value=result))
                run, folder = self.cached_inference(engine, 12, factory, group=6)
                first = run()
                self.assertIn("Loading model on GPU", self.events)
                cached = run()
                for value, expected in zip(cached, first, strict=True):
                    np.testing.assert_array_equal(value, expected)
                self.assertEqual(factory.call_count, 1)
                self.assertNotIn("Loading model on GPU", self.events)
                self.assertIn("Reusing batch · 12 views", self.events)
                next(folder.glob("*.npz")).write_bytes(b"invalid")
                run()
                self.assertEqual(factory.call_count, 2)

    def test_first_split_after_oom_reuses_the_mapper_and_all_completed_windows(self):
        def network(images):
            if len(images) > 10:
                raise MemoryError("allocation")
            return scene(images[:, 0, 0, 0].astype(int))

        factory = Mock(return_value=network)
        run, folder = self.cached_inference("loopmap", 21, factory)
        output = run()
        self.assertEqual(factory.call_count, 1)
        self.assertIn("Retrying smaller batches · 9 views", self.events)
        np.testing.assert_allclose(output[0], scene(np.arange(21))[0], atol=2e-5)
        # Removing just one prediction must trigger only one network evaluation.
        missing = next(folder.glob("*.npz"))
        missing.unlink()
        smaller = Mock(side_effect=network)
        factory.return_value = smaller
        with patch.object(batching, "budget_for", return_value=9):
            run()
            self.assertTrue(missing.is_file())
            self.assertEqual(smaller.call_count, 1)
            run()
            self.assertNotIn("Loading model on GPU", self.events)
            self.assertEqual(factory.call_count, 2)

    def test_loading_oom_does_not_retry_batch_sizes_or_publish_a_cache(self):
        factory = Mock(side_effect=MemoryError("weights"))
        run, folder = self.cached_inference("loopmap", 32, factory)
        with self.assertRaisesRegex(RuntimeError, "load the model"):
            run()
        self.assertEqual(factory.call_count, 1)
        self.assertFalse(list(folder.iterdir()))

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

    def test_full_cache_drops_the_least_recently_used_batches(self):
        rgb = np.arange(12 * 16 * 24 * 3, dtype=np.uint32).reshape(12, 16, 24, 3)
        rgb = (rgb // 60).astype(np.uint8)
        digests, _ = sequence.describe(rgb)
        network = Mock(side_effect=lambda ids: scene(ids))
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / ".capture-bridge-cache"

            def run(*starts):
                """Predict pairs of views as one job. Return the pairs that missed the cache."""
                network.reset_mock()
                predict = sequence.cached_predict(network, rgb, digests, "loopmap", "one", tmp, Mock())
                for start in starts:
                    poses, _, depth, _ = predict(np.arange(start, start + 2))
                    np.testing.assert_array_equal(depth, scene(np.arange(start, start + 2))[2])
                self.assertLessEqual(sum(f.stat().st_size for f in folder.glob("*.npz")), sequence.CACHE_LIMIT)
                self.assertFalse(list(folder.glob("*.partial")))
                return [int(call.args[0][0]) for call in network.call_args_list]

            run(0)
            size = next(folder.glob("*.npz")).stat().st_size
            next(folder.glob("*.npz")).unlink()
            with patch.object(sequence, "CACHE_LIMIT", 5 * size), patch.object(sequence.time, "time") as clock:
                clock.return_value = 1000
                self.assertEqual(run(0, 2), [0, 2])
                clock.return_value = 2000
                self.assertEqual(run(8, 6, 4), [8, 6, 4])
                # Reading a batch protects it, although it was written first.
                clock.return_value = 3000
                self.assertEqual(run(0, 2), [])
                clock.return_value = 4000
                self.assertEqual(run(10, 1), [10, 1])
                # The second job lost only its last batches. Repeating it still finds the first one.
                clock.return_value = 5000
                self.assertEqual(run(8, 6, 4), [6, 4])
                # A job larger than the limit keeps its first batches and still returns every result.
                clock.return_value = 6000
                self.assertEqual(run(0, 2, 4, 6, 8, 10), [0, 2, 10])
                self.assertEqual(run(0, 2, 4, 6, 8), [])
            with patch.object(sequence, "CACHE_LIMIT", size - 1):
                self.assertEqual(run(10), [10])
                self.assertFalse(list(folder.iterdir()))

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
        progress.assert_called_once_with("VGGT-Omega batch · 1 / 1 · 12 views")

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
    def test_image_writers_reject_sequence_length_errors(self):
        from worker.image_io import write_images

        for count, message in [(0, "Empty"), (1, "More images"), (3, "Incomplete")]:
            with self.subTest(count=count), self.assertRaisesRegex(ValueError, message):
                list(write_images(Mock(), iter([(1,), (2,)]), count))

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

    def simulate(self, *, build="with CUDA", mode="auto", visible="0", fail=None, panorama=False,
                 projected=False, larger_faces=False, points=500, face_edge=512):
        from worker import native_refine

        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.job = Path(temp.name)
        if projected:
            model = self.job / "dataset/sparse/0"
            model.mkdir(parents=True)
            (model / "images.txt").touch()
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
            elif log.stem == "project" and larger_faces:
                Path(cmd[-1]).mkdir()
            elif log.stem == "pairs":
                pairs = dict(frames=100, selected=550, tolerance=0.01)
                if panorama:
                    pairs["face_edge"] = face_edge
                (log.parent / "pairs.json").write_text(json.dumps(pairs))
            elif log.stem.startswith("triangulate_"):
                tri = Path(cmd[cmd.index("--output_path") + 1])
                (tri / "points3D.bin").write_bytes(b"" if points is None else struct.pack("<Q", points))
            elif log.stem == "verify":
                log.write_text("Registered images: 100\n")
            if fail and log.stem == fail[0] and len(self.commands[log.stem]) == 1:
                log.write_text(fail[1])
                if fail[2]:
                    raise fail[2]("stage failed")

        with (patch.object(native_refine, "find_colmap", return_value="colmap"),
              patch.dict("os.environ", CAPTURE_BRIDGE_REFINE_DEVICE=mode, CUDA_VISIBLE_DEVICES=visible)):
            native_refine.refine(self.job, "python", self.job / "prior_pose_refine.py",
                                 cancel, self.events.append, execute, panorama=panorama,
                                 view_dir=self.job / "views" if projected else None)

    def test_feature_progress_accepts_partial_lines_and_counts_only_finished_blocks(self):
        from worker.native_refine import FeatureProgress

        events = []
        progress = FeatureProgress(events.append, "Extracting features · CUDA")
        progress(b"info Processed file [2/10]\rProcessed file [6/")
        progress(b"10]\nnoise\n")
        progress(b"Processed file [5/10]\nProcessed file [1/0]\n")
        self.assertEqual(events, ["Extracting features · CUDA · 2 / 10 · 20%",
                                  "Extracting features · CUDA · 6 / 10 · 60%"])
        progress = FeatureProgress(events.append, "Matching features")
        progress(b"Processing block [4/4]", final=True)
        self.assertEqual(events[-1], "Matching features · 3 / 4 · 75%")
        progress.complete()
        self.assertEqual(events[-1], "Matching features · 4 / 4 · 100%")

    def test_panorama_refinement_keeps_virtual_images_untouched_and_returns_an_aligned_prior(self):
        self.simulate(panorama=True)
        commands = {stage: cmds[0] for stage, cmds in self.commands.items()}
        for stage in ("convert", "photos", "project", "merge"):
            self.assertNotIn(stage, commands)
        self.assertIn(str(self.job / "dataset/images"), commands["extract"])
        self.assertIn(str(self.job / "dataset/sparse/0"), commands["restore"])
        self.assertIn("panorama-pairs", commands["pairs"])
        self.assertIn(str(self.work / "aligned"), commands["verify"])
        self.assertIn(str(self.work / "ba0"), commands["align"])
        self.assertNotIn("triangulate_1", commands)

    def test_large_slam_faces_use_two_refinement_rounds(self):
        self.simulate(panorama=True, face_edge=1024)
        extract = self.commands["extract"][0]
        self.assertEqual(extract[extract.index("--FeatureExtraction.max_image_size") + 1], "896")
        self.assertIn(str(self.work / "ba1"), self.commands["align"][0])
        self.assertIn("triangulate_1", self.commands)
        self.assertNotIn("triangulate_2", self.commands)
        self.assertIn("Refining poses · 2 / 2 · BA CUDA/CPU", self.events)

    def test_projected_views_convert_the_pose_prior_without_single_lens_cropping(self):
        self.simulate(panorama=True, projected=True)
        commands = {stage: calls[0] for stage, calls in self.commands.items()}
        self.assertIn("project", commands)
        self.assertNotIn("--FeatureExtraction.max_image_size", commands["extract"])
        self.assertNotIn("merge", commands)
        self.assertNotIn("photos", commands)
        self.assertIn(str(self.work / "ba0"), commands["align"])
        self.assertNotIn("triangulate_1", commands)
        self.assertIn("Refining poses · 1 / 1 · BA CUDA/CPU", self.events)
        self.assertIn(str(self.job / "dataset/sparse/0"), commands["convert"])
        for stage in ("convert", "centers", "init", "restore"):
            self.assertIn(str(self.job / "prior/sparse/0"), commands[stage])
        self.assertIn(str(self.job / "dataset/images"), commands["extract"])
        self.assertIn("panorama-pairs", commands["pairs"])

    def test_projected_matching_uses_larger_faces_without_changing_refinement_rounds(self):
        self.simulate(panorama=True, projected=True, larger_faces=True, face_edge=384)
        for stage in ("extract", "triangulate_0"):
            command = self.commands[stage][0]
            self.assertEqual(command[command.index("--image_path") + 1], str(self.job / "views/matching"))
        self.assertNotIn("triangulate_1", self.commands)
        self.assertIn(str(self.work / "ba0"), self.commands["align"][0])

    def test_underconstrained_refinement_is_distinct_from_runtime_failure(self):
        from worker.native_refine import InsufficientSupport

        for panorama in (True, False):
            with self.subTest(panorama=panorama), self.assertRaises(InsufficientSupport):
                self.simulate(panorama=panorama, points=19)
            self.assertNotIn("ba_0", self.commands)
            # A full disk can leave an empty file without an error from COLMAP.
            with self.subTest(panorama=panorama), self.assertRaisesRegex(ValueError, "disk space"):
                self.simulate(panorama=panorama, points=None)
            for step, text in (("align", "=> Alignment failed"),
                               ("restore", "restore-prior-poses: only 2 frames have at least 20 observations")):
                with self.subTest(panorama=panorama, step=step):
                    with self.assertRaises(InsufficientSupport):
                        self.simulate(panorama=panorama, fail=(step, text, RuntimeError))
                    with self.assertRaises(RuntimeError):
                        self.simulate(panorama=panorama, fail=(step, "read error", RuntimeError))

    def test_refine_keeps_stages_separate_and_merges_without_second_image_export(self):
        self.simulate()
        commands = {stage: cmds[0] for stage, cmds in self.commands.items()}
        self.assertEqual(len([k for k in commands if k.startswith("ba_")]), 3)
        self.assertLess(list(commands).index("matching"), list(commands).index("init"))
        self.assertIn("restore-prior-poses", commands["restore"])
        self.assertIn("merge-points", commands["merge"])
        self.assertIn(str(self.work / "ba2"), commands["align"])
        self.assertFalse(any("image_undistorter" in cmd for cmd in commands.values()))
        self.assertTrue((self.work / "timing.json").is_file())
        self.assertNotIn("--FeatureExtraction.max_image_size", commands["extract"])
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
