# SPDX-License-Identifier: GPL-3.0-or-later
"""Numerical invariants of the optional worker. No model downloads or media files."""

from importlib.util import find_spec
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

if all(find_spec(name) for name in ("cv2", "numpy", "PIL", "scipy")):
    import numpy as np
    from scipy.spatial.transform import Rotation

    from worker import calibration, depth_fusion, prior, rig
else:
    np = None


@unittest.skipIf(np is None, "Requires the optional panorama worker dependencies")
class PanoramaGeometry(unittest.TestCase):
    def setUp(self):
        rotations = Rotation.from_euler("YX", [[0, 0], [90, 0], [-90, 0], [0, 90], [0, -90], [180, 0]],
                                        degrees=True).as_matrix()
        times = np.arange(8)
        paths = [[Path(f"rig_{11 * t:012}_lens{i}.jpg") for i in range(1, 7)] for t in times]
        centers = np.zeros((8, 3))
        centers[:, 0] = .12 * times
        self.rig = rig.Rig(np.array(paths), np.broadcast_to(rotations, (8, 6, 3, 3)), centers, 512, 215.)

    def test_only_complete_fixed_native_groups_are_accepted_in_numeric_order(self):
        model = Mock()
        model.num_images.return_value = model.num_frames.return_value = model.num_reg_images.return_value = 48
        model.num_cameras.return_value = 1
        model.cameras = {1: SimpleNamespace(model_name="PINHOLE", width=512, height=512,
                                           params=(215., 215., 256., 256.))}
        model.images = {}
        for i, name in reversed(list(enumerate(self.rig.paths.ravel()))):
            image = Mock()
            image.name = name.name
            image.num_points2D.return_value = 0
            image.cam_from_world().rotation.matrix.return_value = self.rig.rotations[i // 6, i % 6]
            image.projection_center.return_value = self.rig.centers[i // 6]
            model.images[i] = image
        loaded = rig.load_rig(model, Path("."))
        np.testing.assert_array_equal(loaded.paths, self.rig.paths)
        model.images[1].name = model.images[0].name
        self.assertIsNone(rig.load_rig(model, Path(".")))
        model.images[1].name = self.rig.paths[0, 1].name
        model.images[1].projection_center.return_value = np.ones(3)
        self.assertIsNone(rig.load_rig(model, Path(".")))

    def test_larger_faces_keep_capture_order_and_never_upscale_small_panoramas(self):
        from PIL import Image
        from worker import geometry, native_refine

        for layout, width, source, sizes in (
                ("cube", 6, 1024, {}), ("cube", 6, 2048, dict(matching=576)),
                ("cube", 6, 4096, dict(matching=768, training=1104)), ("cube", 6, 8192, dict(matching=768, training=1104)),
                ("lens", 8, 4096, dict(matching=768, training=896))):
            with self.subTest(layout=layout, source=source), tempfile.TemporaryDirectory() as tmp:
                job = Path(tmp)
                spec = dict(layout=layout, images=["a", "b", "c"], edge=384)
                (job / "request.json").write_text(json.dumps(spec))
                target = job / "views"

                def images(paths, projection):
                    self.assertEqual(paths, spec["images"])
                    self.assertEqual([face.size for face in projection],
                                     [edge for edge in sizes.values() for _ in range(width)])
                    for capture in range(3):
                        for face in projection:
                            index = capture * width + projection.index(face) % width + 1
                            yield np.full((2, 2, 3), (index, face.size // 16, 0), np.uint8)

                with (patch.object(Image, "open") as read, patch.object(geometry, "project_faces", images),
                      patch("builtins.print") as report):
                    read.return_value.__enter__.return_value.size = (source, source // 2)
                    native_refine.project_views(job, target)
                self.assertEqual({path.name for path in target.iterdir()} if target.exists() else set(), set(sizes))
                if sizes:
                    self.assertIn(f"{3 * width} / {3 * width} · {max(sizes.values())} px", report.call_args.args[0])
                for folder, edge in sizes.items():
                    self.assertEqual(len(list((target / folder).iterdir())), 3 * width)
                    for i in range(1, 3 * width + 1):
                        with Image.open(target / folder / f"view_{i:06d}.png") as frame:
                            self.assertEqual(frame.getpixel((0, 0)), (i, edge // 16, 0))

    @unittest.skipUnless(find_spec("pycolmap"), "Requires pycolmap")
    def test_refined_dataset_scales_every_camera_with_its_larger_images(self):
        import pycolmap
        from PIL import Image
        from worker import panorama

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            names = [f"view_{i:06d}.png" for i in range(1, 7)]
            model = pycolmap.Reconstruction()
            for i, name in enumerate(names, 1):
                camera = pycolmap.Camera(camera_id=i, model="PINHOLE", width=384, height=384,
                                         params=[150., 150., 192., 192.])
                model.add_camera_with_trivial_rig(camera)
                model.add_image_with_trivial_frame(pycolmap.Image(name=name, camera_id=i, image_id=i),
                                                   pycolmap.Rigid3d())
            model.add_point3D(np.array([1., 2., 3.]), pycolmap.Track(), np.array([9, 8, 7], np.uint8))
            group = SimpleNamespace(paths=np.array([[root / "source/images" / name for name in names]]))
            for folder, edge in (("source/images", 384), ("views", 1104)):
                (root / folder).mkdir(parents=True)
                for name in names:
                    Image.new("RGB", (edge, edge)).save(root / folder / name)
            args = (model, group, None, np.empty((0, 6)), root / "source")
            panorama.write_dataset(*args, root / "plain")
            panorama.write_dataset(*args, root / "large", root / "views")
            for folder, edge in (("plain", 384), ("large", 1104)):
                saved = pycolmap.Reconstruction(root / folder / "sparse/0")
                self.assertEqual(saved.num_points3D(), 1)
                for image in saved.images.values():
                    camera = image.camera
                    with Image.open(root / folder / "images" / image.name) as file:
                        self.assertEqual(file.size, (camera.width, camera.height))
                    scale = edge / 384
                    np.testing.assert_allclose(camera.params, np.array([150, 150, 192, 192]) * scale)
            self.assertFalse((root / "views").exists())
            self.assertEqual(len(list((root / "source/images").iterdir())), 6)
            (root / "views").mkdir()
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                panorama.write_dataset(*args, root / "broken", root / "views")

    def test_projected_groups_match_the_original_six_or_eight_virtual_directions(self):
        from worker.geometry import faces

        for layout, width in (("cube", 6), ("lens", 8)):
            with self.subTest(layout=layout), tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp) / "dataset"
                folder.mkdir()
                spec = dict(engine="loopmap", edge=384, layout=layout, images=["a", "b", "c"])
                (folder.parent / "request.json").write_text(json.dumps(spec))
                entries = []
                model = Mock()
                model.images = {}
                model.num_images.return_value = model.num_reg_images.return_value = 3 * width
                model.num_frames.return_value = 3 * width
                for t in range(3):
                    for face in faces(layout, 384):
                        img = Mock(num_points3D=100)
                        img.name = f"view_{len(entries) + 1:06d}.png"
                        img.num_points2D.return_value = 0
                        img.camera = SimpleNamespace(model_name="PINHOLE", width=384, height=384,
                                                     params=[face.focal, face.focal, 192., 192.])
                        img.cam_from_world().rotation.matrix.return_value = face.orientation.T
                        img.projection_center.return_value = self.rig.centers[t]
                        model.images[len(entries)] = img
                        entries.append(dict(image=img.name, capture_id=t, yaw=face.yaw, pitch=face.pitch,
                                            fov=face.fov, lens=face.lens))
                model.points3D = {}
                model.num_points3D.return_value = 0
                manifest = folder / "captures.json"

                def load():
                    manifest.write_text(json.dumps(dict(views=entries, engine="loopmap", scale="relative")))
                    return rig.load_projected_rig(model, folder)

                group = load()
                self.assertEqual(group.paths.shape, (3, width))
                poses, _, stats = prior.refine_faces(group, model)
                self.assertEqual(stats["updated"], 3 * width)
                np.testing.assert_allclose(poses[0], group.rotations, atol=1e-10)
                entries[-1]["capture_id"] = 0
                self.assertIsNone(load())
                entries[-1]["capture_id"] = 2
                img.cam_from_world().rotation.matrix.return_value = np.eye(3)
                self.assertIsNone(load())

    def test_every_camera_keeps_its_pose_for_zero_offset(self):
        rotations, centers = self.rig.poses(np.zeros((6, 6)))
        np.testing.assert_allclose(rotations, self.rig.rotations, atol=1e-12)
        np.testing.assert_allclose(centers, self.rig.centers[:, None].repeat(6, axis=1))

    def test_epipolar_jacobian_matches_rotation_and_center_perturbations(self):
        a, b = np.array([[0., 0., 1.]]), np.array([[.6, 0., .8]])
        t = np.array([[-.8, .2, -.3]])
        _, jacobian = calibration.residual(a, b, t, 215., jacobian=True)

        def error(delta):
            left = Rotation.from_rotvec(delta[:3]).apply(a)
            right = Rotation.from_rotvec(delta[6:9]).apply(b)
            return calibration.residual(left, right, t - delta[3:6] + delta[9:], 215.)

        eps = 1e-6
        numerical = [(error(d) - error(-d)) / (2 * eps) for d in np.eye(12) * eps]
        np.testing.assert_allclose(jacobian, np.array(numerical).T, atol=1e-6)

    def test_short_stationary_and_featureless_paths_skip_calibration(self):
        for subset in (self.rig.subset([0, 1]), self.rig.subset([1] * 8)):
            self.assertIsNone(calibration.calibrate(subset, Mock())[0])
        with patch.object(calibration, "_matches", return_value=np.empty((0, 6))):
            correction, stats = calibration.calibrate(self.rig, Mock())
        self.assertIsNone(correction)
        self.assertEqual(stats["reason"], "insufficient_matches")

    def test_long_capture_sampling_is_bounded_and_visits_both_ends(self):
        ids = calibration.sample_groups(10000)
        self.assertEqual((ids[0], ids[-1], len(set(ids))), (0, 9999, 256))
        windows = list(depth_fusion.windows(10000))
        self.assertEqual((len(windows), windows[0][0], windows[-1][-1]), (8, 0, 9999))
        self.assertTrue(all(len(w) == 8 and (np.diff(w) <= 2).all() for w in windows))
        self.assertFalse(list(depth_fusion.windows(3)))
        np.testing.assert_array_equal(list(depth_fusion.windows(4))[0], np.arange(4))
        for count in range(4, 260):
            chunks = list(depth_fusion.windows(count))
            self.assertEqual((chunks[0][0], chunks[-1][-1]), (0, count - 1))
            self.assertLessEqual(len(chunks), 8)
            self.assertTrue(np.all(np.diff(np.concatenate(chunks)) > 0))
            self.assertTrue(all(4 <= len(ids) <= 8 and np.max(np.diff(ids)) <= 2 for ids in chunks))

    def test_featureless_faces_complete_both_progress_stages(self):
        events = []
        with patch.object(calibration, "read_face"), patch.object(calibration.cv2, "SIFT_create") as sift:
            sift.return_value.detectAndCompute.return_value = ((), None)
            results = calibration._matches(self.rig, .12, 512, events.append)
        self.assertEqual(results.shape, (0, 6))
        for title in ("Finding panorama features", "Matching panorama faces"):
            counts = [row.split(" · ") for row in events if row.startswith(title)]
            self.assertEqual(counts[0][-1], "0%")
            self.assertEqual(counts[-1][-1], "100%")
            for _, fraction, percent in counts:
                n, total = map(int, fraction.split(" / "))
                self.assertEqual(percent, f"{100 * n // total}%")

    def test_depth_counts_completed_windows_including_rejected_predictions(self):
        events = []
        windows = [np.arange(4), np.arange(4, 8)]
        predict = Mock(return_value=(None, None, None, None))
        with patch.object(depth_fusion, "windows", return_value=windows), \
                patch.object(depth_fusion, "read_face", return_value=np.zeros(1)), \
                patch.object(depth_fusion, "estimate_scale", return_value=None):
            points, stats = depth_fusion.fuse(self.rig, predict, events.append)
        self.assertEqual(predict.call_count, 2)
        self.assertEqual(points.shape, (0, 6))
        self.assertEqual(stats, {"windows": 2, "accepted_windows": 0, "added": 0})
        self.assertEqual(events, ["Checking LoopMap depth · 0 / 2 · 0%",
                                  "Checking LoopMap depth · 1 / 2 · 50%",
                                  "Checking LoopMap depth · 2 / 2 · 100%"])

    def test_interrupted_depth_window_is_never_counted_as_complete(self):
        events = []
        for failure in (InterruptedError, RuntimeError):
            with self.subTest(failure=failure), patch.object(depth_fusion, "read_face", return_value=np.zeros(1)):
                events.clear()
                with self.assertRaises(failure):
                    depth_fusion.fuse(self.rig, Mock(side_effect=failure), events.append)
                self.assertEqual(events, ["Checking LoopMap depth · 0 / 1 · 0%"])

    def test_scale_is_independent_of_the_prediction_frame_and_rejects_inconsistent_windows(self):
        size = depth_fusion.EDGE
        rotation = Rotation.from_rotvec([.6, .1, -.3]).as_matrix()
        poses = np.tile(np.eye(4), (48, 1, 1))
        poses[:, :3, :3] = rotation @ self.rig.rotations.reshape(-1, 3, 3).swapaxes(-1, -2)
        poses[:, :3, 3] = self.rig.centers.repeat(6, axis=0) @ rotation.T / 3 + [1., 3., 5.]
        intrinsics = np.tile([[107.5, 0, 128], [0, 107.5, 128], [0, 0, 1]], (48, 1, 1))
        depth = np.ones((48, size, size), np.float32)

        def scale():
            return depth_fusion.estimate_scale(self.rig, poses, intrinsics, depth)

        self.assertAlmostEqual(scale(), 3)
        depth[:10] = np.nan
        self.assertIsNone(scale())
        depth[:] = 1
        intrinsics[:, 0, 0] *= 2
        self.assertIsNone(scale())
        intrinsics[:, 0, 0] /= 2
        poses[:10, :3, :3] = np.eye(3)
        self.assertIsNone(scale())
        poses[:, :3, 3] = 0
        self.assertIsNone(scale())

    def test_depth_requires_two_other_timestamps_and_agreeing_colors(self):
        n = depth_fusion.EDGE
        subset = self.rig.subset([0, 1, 2, 3])
        depth = np.zeros((4, 6, n, n))
        depth[:2, 0] = 1
        colors = np.zeros(depth.shape + (3,), np.uint8)

        def count():
            return len(depth_fusion.supported_points(0, subset, depth, colors, np.random.default_rng(0)))

        self.assertEqual(count(), 0)
        depth[2, 0] = 1
        self.assertGreater(count(), 0)
        colors[2] = 255
        self.assertEqual(count(), 0)

    def test_weak_faces_follow_the_rig_and_unsupported_timestamps_keep_slam(self):
        support = np.full((8, 6), 200)
        centers = self.rig.centers[:, None].repeat(6, axis=1) + .001
        centers[1, 3] += 1
        support[6, 2] = 5
        support[4] = 0
        rotations = self.rig.rotations.copy()
        rotations[2, 5] = Rotation.from_rotvec([0., .5, 0.]).as_matrix() @ rotations[2, 5]
        poses, stats = prior.guarded_poses(self.rig, rotations, centers, support)
        self.assertEqual((stats["updated"], stats["shared"]), (42, 3))
        self.assertEqual((stats["weak"], stats["outside_bounds"]), (7, 2))
        for i, j in [(1, 3), (6, 2), (2, 5)]:
            np.testing.assert_allclose(poses[0][i, j], self.rig.rotations[i, j], atol=1e-10)
            np.testing.assert_allclose(poses[1][i, j], self.rig.centers[i] + .001)
        np.testing.assert_array_equal(poses[1][4], self.rig.centers[[4] * 6])
        rejected, stats = prior.guarded_poses(self.rig, rotations, centers * 30, support)
        self.assertIsNone(rejected)
        self.assertEqual(stats["reason"], "large_correction")
        rejected, stats = prior.guarded_poses(self.rig, rotations, centers, np.zeros_like(support))
        self.assertIsNone(rejected)
        self.assertEqual(stats["reason"], "insufficient_support")
        self.assertEqual(stats["eligible"], 0)
        self.assertNotIn("median_degrees", stats)
        self.assertNotIn("median_step_fraction", stats)

    def test_sequence_drift_reports_medians_even_when_every_face_passes_individually(self):
        support = np.full(self.rig.paths.shape, 200)
        centers = np.broadcast_to(self.rig.centers[:, None], (*support.shape, 3)).copy()
        step = np.median(np.linalg.norm(np.diff(self.rig.centers, axis=0), axis=1))
        for degrees, fraction in [(2., .1), (1., .25)]:
            with self.subTest(degrees=degrees, fraction=fraction):
                rotations = Rotation.from_euler("y", degrees, degrees=True).as_matrix() @ self.rig.rotations
                moved = centers + np.array([step * fraction, 0., 0.])
                poses, stats = prior.guarded_poses(self.rig, rotations, moved, support)
                self.assertIsNone(poses)
                self.assertEqual(stats["reason"], "large_correction")
                self.assertEqual((stats["outside_bounds"], stats["eligible"]), (0, support.size))
                self.assertAlmostEqual(stats["median_degrees"], degrees)
                self.assertAlmostEqual(stats["median_step_fraction"], fraction)

    def test_closely_spaced_captures_scale_the_limits_with_scene_depth(self):
        # The same correction, 0.6% of scene depth, at spacings of 15% and 1% of the depth.
        support = np.full(self.rig.paths.shape, 200)
        moved = np.array([.006, 0., 0.])
        for spacing, count, limit in ((.15, 40, 1.), (.01, 400, 10.)):
            with self.subTest(spacing=spacing):
                centers = np.zeros((count, 3))
                centers[:, 0] = spacing * np.arange(count)
                paths = np.empty((count, 6), object)
                dense = rig.Rig(paths, np.broadcast_to(self.rig.rotations[0], (count, 6, 3, 3)), centers, 384, 150.)
                support = np.full(paths.shape, 200)
                shifted = centers[:, None] + np.broadcast_to(moved, (count, 6, 3))
                poses, stats = prior.guarded_poses(dense, dense.rotations, shifted, support, depth=1.)
                self.assertAlmostEqual(stats["limit_steps"], limit)
                self.assertEqual((stats["outside_bounds"], stats["updated"]), (0, support.size))
                self.assertAlmostEqual(stats["median_step_fraction"], .006 / spacing)
                np.testing.assert_allclose(poses[1], shifted, atol=1e-9)
        # Spacing alone rejects all of it.
        self.assertIsNone(prior.guarded_poses(dense, dense.rotations, shifted, support)[0])
        # Little overall movement keeps the limits at the capture spacing.
        short = rig.Rig(paths[:12], dense.rotations[:12], centers[:12], 384, 150.)
        poses, stats = prior.guarded_poses(short, short.rotations, shifted[:12], support[:12], depth=1.)
        self.assertIsNone(poses)
        self.assertEqual((stats["reason"], stats["limit_steps"]), ("large_correction", 1.))

    def test_prior_only_adds_finite_points_with_enough_observations_and_bounded_error(self):
        model = Mock()
        model.is_valid.return_value = True
        model.images = {}
        for i, path in enumerate(self.rig.paths.flat):
            view = Mock(num_points3D=200)
            view.name = path.name
            view.cam_from_world().rotation.matrix.return_value = self.rig.rotations[i // 6, i % 6]
            view.projection_center.return_value = self.rig.centers[i // 6]
            model.images[i] = view
        model.points3D = {}
        for i, error in enumerate((.5, -1, 8., 1e153, np.nan, .1, .3)):
            point = Mock(error=error, color=[30, 90, 155], xyz=[1., np.inf if i == 5 else 0., 3.])
            point.track.length.return_value = 1 if i == 6 else 2
            point.track.elements = [SimpleNamespace(image_id=0)]
            model.points3D[i] = point
        model.num_points3D.return_value = 7
        _, points, stats = prior.refine_faces(self.rig, model)
        np.testing.assert_array_equal(points, [[1., 0., 3., 30, 90, 155]])
        self.assertEqual((stats["sfm_points"], stats["discarded_points"]), (1, 6))
        poses, points, stats = prior.refine_faces(self.rig, model, add_points=False)
        self.assertIsNotNone(poses)
        self.assertEqual((points.shape, stats["sfm_points"], stats["triangulated_points"]), ((0, 6), 0, 7))
        del model.images[2]
        with self.assertRaisesRegex(ValueError, "full capture"):
            prior.refine_faces(self.rig, model)
