# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline numeric checks. Run in the optional model environment."""

import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

try:
    import cv2
    import numpy as np
    from PIL import Image, ImageOps
    from scipy.spatial.transform import Rotation
except ModuleNotFoundError:
    np = None
else:
    from worker import enhance, geometry, image_io, native_refine, predict


@unittest.skipIf(np is None, "Requires the isolated model environment")
class Projection(unittest.TestCase):
    def test_refinement_preserves_exif_orientation_crop_and_view_order(self):
        with tempfile.TemporaryDirectory() as folder:
            job = Path(folder)
            (job / "dataset/images").mkdir(parents=True)
            (job / "refined/dataset").mkdir(parents=True)
            Image.new("RGB", (32, 24)).save(job / "dataset/images/view_000001.png")
            paths = []
            for i, name in enumerate(("z", "a", "b")):
                src = job / f"{name}.jpg"
                image = Image.new("RGB", (80, 48), (i * 80, 30, 10))
                image.paste((0, 200, 100), (0, 0, 40, 48))
                exif = image.getexif()
                exif[274] = 6
                exif[270] = "original"
                image.save(src, exif=exif)
                paths.append(str(src))
            (job / "request.json").write_text(json.dumps(dict(layout="perspective", images=paths)))
            with tempfile.TemporaryDirectory(dir=job) as scratch:
                native_refine.prepare_photos(job, Path(scratch))
            for i, source in enumerate(paths, 1):
                with Image.open(source) as raw:
                    expected = ImageOps.fit(ImageOps.exif_transpose(raw).convert("RGB"),
                                            (80, 60), method=Image.Resampling.LANCZOS)
                with Image.open(job / "refined/dataset/images" / f"view_{i:06d}.png") as result:
                    self.assertFalse(result.getexif())
                    np.testing.assert_array_equal(result, expected)

    def test_mapped_photos_match_regular_preparation_in_input_order(self):
        with tempfile.TemporaryDirectory() as folder:
            paths = [Path(folder) / f"{n}.png" for n in (2, 10, 11)]
            for i, path in enumerate(paths):
                Image.new("RGB", (62 + i, 44), (i * 40, 0, 80)).save(path)
            expected, _ = geometry.prepare(paths, "perspective", 48)
            mapped, rig = geometry.prepare(paths, "perspective", 48, scratch=Path(folder))
            self.assertFalse(rig)
            self.assertIsInstance(mapped, np.memmap)
            np.testing.assert_array_equal(mapped, expected)
            np.testing.assert_array_equal(mapped[:, 0, 0, 0], [0, 40, 80])
            del mapped

    def test_images_load_in_parallel_but_arrive_in_order_with_a_bounded_window(self):
        started, taken, lock = [], [], threading.Lock()
        second = threading.Event()

        def load(i):
            with lock:
                started.append(i)
                # Never run more than four images ahead of the caller.
                self.assertLessEqual(len(started) - len(taken), 4)
            if i == 1:
                second.set()
            elif i == 0:
                # The first load can finish only if another one runs beside it.
                self.assertTrue(second.wait(5))
            return i

        with patch.object(image_io.os, "cpu_count", return_value=8):
            for i in image_io.read_images(load, range(20)):
                taken.append(i)
        self.assertEqual(taken, list(range(20)))
        self.assertEqual(list(image_io.read_images(load, [])), [])

    def test_the_first_bad_image_wins_and_later_loads_stop(self):
        later, started = threading.Event(), []

        def load(i):
            started.append(i)
            if i == 3:
                later.set()
                raise OSError("image 3")
            if i == 2:
                # Image 3 has already failed, but image 2 comes first in the capture.
                self.assertTrue(later.wait(5))
                raise ValueError("image 2")
            return i

        taken = []
        with patch.object(image_io.os, "cpu_count", return_value=8), self.assertRaisesRegex(ValueError, "image 2"):
            for i in image_io.read_images(load, range(100)):
                taken.append(i)
        self.assertEqual(taken, [0, 1])
        self.assertLessEqual(len(started), 6)

    def test_damaged_photo_stops_preparation_after_the_good_ones(self):
        with tempfile.TemporaryDirectory() as folder:
            paths = [Path(folder) / f"{i}.png" for i in range(9)]
            for path in paths:
                Image.new("RGB", (64, 32)).save(path)
            paths[5].write_bytes(paths[5].read_bytes()[:40])
            for layout, count in (("perspective", 1), ("cube", 6)):
                with self.subTest(layout=layout):
                    events = []
                    with self.assertRaises(OSError):
                        geometry.prepare(paths, layout, 16, events.append)
                    self.assertEqual(events, [f"Preparing model images · {i * count} / {9 * count}"
                                              for i in range(1, 6)])

    def test_panoramas_of_different_sizes_each_use_their_own_grids(self):
        with tempfile.TemporaryDirectory() as folder:
            paths = []
            noise = np.random.default_rng(1)
            for i, height in enumerate((32, 32, 48, 32, 64, 48, 48, 32)):
                paths.append(Path(folder) / f"{i}.png")
                Image.fromarray(noise.integers(0, 255, (height, 2 * height, 3), np.uint8)).save(paths[-1])
            rig = geometry.faces("lens", 16)
            together = list(geometry.project_faces(paths, rig))
            expected = []
            for path in paths:
                with Image.open(path) as image:
                    pixels = np.asarray(image)
                for face in rig:
                    grid = geometry.sampling_grid(face, *pixels.shape[1::-1])
                    tile = cv2.remap(pixels, *grid, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
                    expected.append(cv2.resize(tile, (16, 16), interpolation=cv2.INTER_AREA))
            np.testing.assert_array_equal(together, expected)
            Image.new("RGB", (40, 30)).save(paths[2])
            with self.assertRaisesRegex(ValueError, "2:1"):
                list(geometry.project_faces(paths, rig))

    def test_only_compare_adjacent_matching_faces(self):
        views = [dict(capture_id=t, yaw=y, image=f"{t}-{y}") for t in (1, 3, 4) for y in (0, 90)]
        self.assertEqual(list(enhance.pairs(views)), [("1-0", "3-0"), ("1-90", "3-90"),
                                                     ("3-0", "4-0"), ("3-90", "4-90")])

    def test_roma_progress_counts_completed_pairs_and_always_reports_the_last(self):
        with patch.object(enhance, "report") as report:
            self.assertEqual(list(enhance._progress_pairs("RoMa matching", [])), [])
            report.assert_not_called()
            pairs = [(i, i + 1) for i in range(219)]
            stream = enhance._progress_pairs("Checking feature support", pairs)
            self.assertEqual(next(stream), pairs[0])
            report.assert_called_once_with("Checking feature support · 0 / 219 · 0%")
            self.assertEqual(list(stream), pairs[1:])
            self.assertLess(report.call_count, len(pairs))
            report.assert_called_with("Checking feature support · 219 / 219 · 100%")

    def test_roma_rejects_depth_disagreement_and_degenerate_geometry(self):
        P = np.eye(3, 4)
        Q = P.copy()
        Q[0, 3] = -1
        a = np.array([[1., 1.], [2., 1.], [3., 1.], [4., 1.]])
        b = a.copy()
        b[:, 0] -= [.5, .1, 0, -.5]
        depth = np.full((6, 6), 2.)
        xyz, ids = enhance.triangulate(P, Q, a, b, depth, depth)
        np.testing.assert_array_equal(ids, [0])
        np.testing.assert_allclose(xyz, [[2, 2, 2]])
        self.assertFalse(len(enhance.triangulate(P, P, a, a, None, None)[1]))

    def test_lens_footprints_and_cube_centers(self):
        for face in geometry.faces("lens"):
            s = geometry.EDGE / (2 * face.focal)
            for x in (-s, s):
                for y in (-s, s):
                    z = (face.orientation @ [x, y, 1])[2]
                    self.assertGreater(z if face.lens == "front" else -z, 0)
        cube = geometry.faces("cube")
        axes = np.array([f.orientation[:, 2] for f in cube])
        self.assertTrue(np.allclose(axes.sum(axis=0), 0))
        self.assertTrue(np.allclose(axes[4], [0, -1, 0]))
        grid = geometry.sampling_grid(cube[1], 2048, 1024)
        x, y = cv2.convertMaps(*grid, cv2.CV_32FC1)
        self.assertAlmostEqual(x[511:513, 511:513].mean(), 1535.5, places=1)
        self.assertAlmostEqual(y[511:513, 511:513].mean(), 511.5, places=1)

    def test_capture_consensus_rejects_unrelated_poses(self):
        local = np.array([face.orientation for face in geometry.faces("cube")])
        centers = np.zeros((6, 3))
        with self.assertRaisesRegex(ValueError, "Inconsistent"):
            geometry.constrain_group(np.repeat(np.eye(3)[None], 6, axis=0), centers, local)
        correct = Rotation.from_euler("YX", [20, 10], degrees=True).as_matrix() @ local
        est = correct.copy()
        est[0] = correct[2]
        centers[0] = 100
        rot, center = geometry.constrain_group(est, centers, local)
        self.assertTrue(np.allclose(rot, correct))
        self.assertTrue(np.allclose(center, 0))

    def test_unprojection_colors_poses_and_depth_files(self):
        rgb = np.zeros((2, 2, 3, 3), dtype=np.uint8)
        rgb[:, 0, 1] = [15, 20, 25]
        k = np.stack([np.eye(3)] * 2)
        poses = np.stack([np.eye(4)] * 2)
        poses[1, 0, 3] = 4
        z = np.zeros(rgb.shape[:3])
        z[:, 0, 1] = 2
        z[:, 1, 1] = np.nan
        with tempfile.TemporaryDirectory() as folder:
            output = predict.export(Path(folder), "test", rgb, [], (poses, k, z, None))
            points = (output / "sparse/0/points3D.txt").read_text().splitlines()
            self.assertEqual(len(points), 2)
            self.assertEqual(list(map(float, points[-1].split()[1:7])), [6, 0, 2, 15, 20, 25])
            line = (output / "sparse/0/images.txt").read_text().splitlines()[2]
            self.assertEqual(float(line.split()[5]), -4)
            for image in (output / "images").iterdir():
                with Image.open(output / "depths" / (image.stem + ".tiff")) as data:
                    self.assertEqual(float(np.array(data).sum()), 2)

    def test_export_tracks_progress_and_never_publishes_partial_pngs(self):
        rgb = np.zeros((17, 2, 3, 3), dtype=np.uint8)
        rgb[:, :, :, 0] = np.arange(17)[:, None, None]
        k = np.tile(np.eye(3), (17, 1, 1))
        poses = np.tile(np.eye(4), (17, 1, 1))
        poses[:, 0, 3] = np.arange(17)
        depth = np.ones(rgb.shape[:3])
        results = (poses, k, depth, None)
        with tempfile.TemporaryDirectory() as folder, patch.object(predict, "report") as report:
            job = Path(folder)
            with patch.object(Image.Image, "save", side_effect=OSError("disk full")):
                with self.assertRaisesRegex(OSError, "disk full"):
                    predict.export(job, "test", rgb, [], results)
            self.assertEqual(list(job.iterdir()), [])
            output = predict.export(job, "test", rgb, [], results)
            report.assert_called_with("Exporting COLMAP dataset · 17 / 17 views")
            for i in range(17):
                with Image.open(output / "images" / f"view_{i + 1:06d}.png") as frame:
                    self.assertEqual(frame.getpixel((0, 0)), (i, 0, 0))

    def test_reject_bad_confidence_shape(self):
        rgb = np.zeros((2, 4, 4, 3), np.uint8)
        with self.assertRaisesRegex(ValueError, "not aligned"):
            predict.export(None, "test", rgb, [], (None, None, np.ones(rgb.shape[:3]), np.ones(4)))
