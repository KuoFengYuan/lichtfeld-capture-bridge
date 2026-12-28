# SPDX-License-Identifier: GPL-3.0-or-later
"""Check live camera recording with FFmpeg's documented listings and a simulated device."""

import importlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from types import ModuleType
import unittest
from unittest.mock import Mock, patch

pkg = ModuleType("capture_camera_tests")
pkg.__path__ = [str(Path(__file__).resolve().parents[1])]
sys.modules[pkg.__name__] = pkg
camera = importlib.import_module(pkg.__name__ + ".camera")
jobs = importlib.import_module(pkg.__name__ + ".reconstruction")
workflow = importlib.import_module(pkg.__name__ + ".workflow")

# Line layout from FFmpeg n8.0 libavdevice/v4l2.c and dshow.c. Device names are invented.
V4L2 = """[video4linux2,v4l2 @ 0x55d0] Raw       :     yuyv422 :           YUYV 4:2:2 : 640x480 1920x1080 160x120
[video4linux2,v4l2 @ 0x55d0] Compressed:       mjpeg :          Motion-JPEG : 640x480 1920x1080 3840x2160
[video4linux2,v4l2 @ 0x55d0] Compressed: Unsupported :                 VP80 : 4096x2160
[in#0 @ 0x55d0] Error opening input: Immediate exit requested
"""
DSHOW = """[dshow @ 0001] "網路攝影機: HD" (video)\r
[dshow @ 0001]   Alternative name "@device_pnp_\\\\?\\usb#vid_1&mi_00#a#{65e8773d-8f56-11d0-a3b9-00a0c9223196}\\global"\r
[dshow @ 0001] "HDMI Card" (none)\r
[dshow @ 0001]   Alternative name "@device_sw_{860BB310-5D01-11D0-BD3B-00A0C911CE86}\\{1}"\r
[dshow @ 0001] "Line In" (none)\r
[dshow @ 0001]   Alternative name "@device_cm_{33D9A762-90C8-11D0-BD43-00A0C911CE86}\\wave_{2}"\r
[dshow @ 0001] "Microphone" (audio)\r
[dshow @ 0001]   Alternative name "@device_cm_{33D9A762-90C8-11D0-BD43-00A0C911CE86}\\wave_{3}"\r
"""
OPTIONS = """[dshow @ 0001] DirectShow video device options (from video devices)\r
[dshow @ 0001]   vcodec=mjpeg  min s=1920x1080 fps=5 max s=1920x1080 fps=30\r
[dshow @ 0001]   vcodec=mjpeg  min s=1920x1080 fps=5 max s=1920x1080 fps=60.0002 (pc, bt470bg/bt709/unknown, center)\r
[dshow @ 0001]   pixel_format=yuyv422  min s=1920x1080 fps=5 max s=1920x1080 fps=5\r
[dshow @ 0001]   pixel_format=nv12  min s=1280x720 fps=5 max s=1280x720 fps=29.97\r
[dshow @ 0001]   unknown compression type 0x30313050  min s=800x600 fps=5 max s=800x600 fps=30\r
"""


def request(width=640, height=360, fps=30):
    mode = camera.CameraFormat(width, height, "mjpeg")
    return camera.Recording(camera.Camera("/dev/video0", "Test camera", (mode,)), mode, fps)


class DiscoveryTests(unittest.TestCase):
    def test_linux_formats_prefer_mjpeg_and_default_to_tracking_size(self):
        formats = camera.v4l2_formats(V4L2)
        self.assertEqual([(f.width, f.height, f.codec) for f in formats],
                         [(3840, 2160, "mjpeg"), (1920, 1080, "mjpeg"), (640, 480, "mjpeg")])
        self.assertEqual(camera.Camera("0", "a", formats).default.width, 1920)
        raw = camera.v4l2_formats("[x] Raw       :        nv12 :  Y/UV 4:2:0 : {32-1920, 2}x{32-1080, 2}")
        self.assertEqual((raw[0].width, raw[0].height, raw[0].raw), (1920, 1080, True))
        self.assertIsNone(camera.Camera("0", "a").default)

    def test_windows_devices_keep_cards_and_exclude_audio(self):
        devices = camera.dshow_devices(DSHOW)
        self.assertEqual([name for _, name in devices], ["網路攝影機: HD", "HDMI Card"])
        self.assertTrue(all(":" not in device for device, _ in devices))

    def test_windows_formats_report_the_fastest_rate(self):
        formats = camera.dshow_formats(OPTIONS)
        self.assertEqual([(f.width, f.codec, f.raw, f.max_fps) for f in formats],
                         [(1920, "mjpeg", False, 60.0002), (1280, "nv12", True, 29.97)])

    def test_linux_nodes_skip_metadata_and_number_duplicate_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for node, index in (("video0", 0), ("video1", 1), ("video10", 0), ("video2", 0)):
                (root / node).mkdir()
                (root / node / "index").write_text(f"{index}\n")
                (root / node / "name").write_text("USB Camera\n")
            devices = camera.v4l2_devices(root)
        self.assertEqual([device for device, _ in devices], ["/dev/video0", "/dev/video2", "/dev/video10"])
        self.assertEqual(camera.v4l2_devices(root), [])
        with (patch.object(camera, "_platform", return_value="v4l2"),
              patch.object(camera, "v4l2_devices", return_value=devices),
              patch.object(camera, "_listing", return_value=V4L2)):
            found = camera.find_cameras()
        self.assertEqual([c.name for c in found], ["USB Camera (1)", "USB Camera (2)", "USB Camera (3)"])
        self.assertEqual(len(found[0].formats), 3)

    def test_device_arguments_follow_the_platform_and_rate_limit(self):
        item = request(1920, 1080, 60)
        with patch.object(camera.sys, "platform", "linux"):
            args = camera.input_args(item)
        self.assertEqual(args, ["-f", "v4l2", "-input_format", "mjpeg", "-framerate", "60",
                                "-video_size", "1920x1080", "-i", "/dev/video0"])
        item.format = camera.CameraFormat(1280, 720, "nv12", True, 29.97)
        item.camera = camera.Camera("@device_pnp_x", "Card")
        with patch.object(camera.sys, "platform", "win32"):
            args = camera.input_args(item)
        self.assertEqual(args[args.index("-pixel_format") + 1], "nv12")
        self.assertEqual(args[args.index("-framerate") + 1], "29.97")
        self.assertEqual(args[-1], "video=@device_pnp_x")
        with patch.object(camera.sys, "platform", "darwin"), self.assertRaisesRegex(ValueError, "Linux and Windows"):
            camera.input_args(item)

    def test_background_scan_reports_errors(self):
        found = camera.CameraList()
        for error, text in ((ValueError("Cannot find ffmpeg."), "Cannot find ffmpeg."),
                            (subprocess.TimeoutExpired("ffmpeg", 20), "did not respond")):
            with patch.object(camera, "find_cameras", side_effect=error):
                found._scan()
            self.assertIn(text, found.error)
        with patch.object(camera, "find_cameras", return_value=("item",)):
            found._scan()
        self.assertEqual((found.items, found.error, found.scanning), (("item",), "", False))
        with (patch.object(camera.bridge, "tool", return_value="ffmpeg"),
              patch.object(camera.subprocess, "run", return_value=Mock(stderr=b"Unknown input format: 'v4l2'")),
              self.assertRaisesRegex(ValueError, "v4l2 or dshow")):
            camera._listing([])


class StopTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.log = Path(temp.name) / "log"
        self.stop, self.cancel = threading.Event(), threading.Event()

    def run_child(self, code):
        camera._capture([sys.executable, "-c", code], self.log, self.stop, self.cancel, Mock())

    def test_stop_presses_the_quit_key(self):
        self.stop.set()
        self.run_child("import sys; print(sys.stdin.buffer.read(1))")
        self.assertIn("b'q'", self.log.read_text())

    def test_stalled_device_is_stopped_after_the_deadline(self):
        self.stop.set()
        started = time.monotonic()
        with patch.object(camera, "FINISH_SECONDS", 0.3):
            self.run_child("import time; time.sleep(60)")
        self.assertLess(time.monotonic() - started, 10)

    def test_cancel_does_not_wait_for_the_device(self):
        self.cancel.set()
        with self.assertRaises(InterruptedError):
            self.run_child("import time; time.sleep(60)")


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Requires FFmpeg")
class RecordingTests(unittest.TestCase):
    """FFmpeg generates a paced full-range stream in place of the device. Everything after it is real."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.cancel, self.events = threading.Event(), []
        self.recording = request()

    def record(self, source, seconds=None, cancel=False):
        args = ["-re", "-f", "lavfi", "-i", source + ",format=yuvj422p"]
        seen = []

        def finish():
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline and not (seen and self.frames() >= seconds * 30):
                preview = self.recording.preview
                if preview and preview.exists() and preview.read_bytes()[-2:] == b"\xff\xd9":
                    seen.append(preview)
                time.sleep(0.05)
            (self.cancel if cancel else self.recording.stop).set()

        if seconds:
            thread = threading.Thread(target=finish, daemon=True)
            thread.start()
            self.addCleanup(thread.join)
        with patch.object(camera, "input_args", return_value=args):
            try:
                return camera.record(self.recording, str(self.root), self.cancel, self.events.append)
            finally:
                self.assertFalse(self.recording.active)
                self.assertEqual(list(self.root.rglob("preview.jpg")), [])
                self.assertEqual(bool(seen), bool(seconds))

    @property
    def job(self):
        return next(self.root.iterdir())

    def frames(self):
        rows = [e.split(" · ")[1] for e in list(self.events) if e.startswith("Recording · ")]
        return int(rows[-1].split()[0].replace(",", "")) if rows else 0

    def test_stop_saves_a_playable_video_with_gap_report(self):
        path = self.record("testsrc2=s=640x360:r=30,select='not(between(n,20,24))'", 2)
        self.assertEqual((path, self.recording.path), (self.job / "camera.mp4",) * 2)
        self.assertFalse((self.job / "camera.mkv").exists())
        stream = camera.bridge.probe(path)[0]
        self.assertEqual((stream["width"], stream["height"], stream["codec_name"], stream["pix_fmt"]),
                         (640, 360, "h264", "yuv420p"))
        report = json.loads((self.job / "camera.json").read_text(encoding="utf-8"))
        self.assertEqual(int(stream["nb_frames"]), report["frames"])
        self.assertEqual(report["dropped_frames"], 5)
        self.assertAlmostEqual(report["longest_gap_seconds"], 0.2, delta=0.01)
        self.assertEqual(camera.bridge.inspect("video", path)["route"], "perspective")
        self.assertIn("5 dropped", self.events[-1])

    def test_unplugged_camera_keeps_the_recording(self):
        with self.assertRaisesRegex(RuntimeError, "stopped early"):
            self.record("testsrc2=s=640x360:r=30:d=1")
        self.assertEqual(self.recording.path, self.job / "camera.mp4")
        self.assertTrue(self.recording.path.stat().st_size)

    def test_killed_recorder_loses_only_the_last_moments(self):
        def watch(event):
            self.events.append(event)
            if self.frames() >= 90:
                self.process.kill()

        launch = subprocess.Popen

        def popen(command, **options):
            process = launch(command, **options)
            if str(command[-1]).endswith("preview.jpg"):
                self.process = process
            return process

        args = ["-re", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30"]
        with (patch.object(camera, "input_args", return_value=args),
              patch.object(camera.subprocess, "Popen", side_effect=popen),
              self.assertRaisesRegex(RuntimeError, "stopped early")):
            camera.record(self.recording, str(self.root), self.cancel, watch)
        self.assertGreater(camera.timing(self.recording.path)["frames"], 30)

    def test_camera_that_never_starts_leaves_a_log(self):
        with self.assertRaisesRegex(RuntimeError, "did not start"):
            self.record("nosuchsource")
        self.assertIsNone(self.recording.path)
        self.assertTrue((self.job / "camera.log").stat().st_size)

    def test_cancel_keeps_the_unfinished_file(self):
        with self.assertRaises(InterruptedError):
            self.record("testsrc2=s=640x360:r=30", 1, cancel=True)
        self.assertIsNone(self.recording.path)
        self.assertGreater(camera.timing(self.job / "camera.mkv")["frames"], 1)

    def test_low_disk_space_blocks_or_ends_a_recording(self):
        usage = Mock(return_value=Mock(free=camera.SPARE_BYTES))
        with patch.object(camera.shutil, "disk_usage", usage), self.assertRaisesRegex(ValueError, "2 GB"):
            self.record("testsrc2=s=640x360:r=30")
        self.assertEqual(list(self.root.iterdir()), [])
        usage.side_effect = lambda _: Mock(free=(1 if self.frames() > 30 else 9) * camera.SPARE_BYTES)
        with patch.object(camera.shutil, "disk_usage", usage):
            self.assertTrue(self.record("testsrc2=s=640x360:r=30").is_file())
        self.assertTrue(self.recording.stop.is_set())


class HandoffTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.movie = self.root / "camera-run/camera.mp4"
        self.recording, self.flow, self.host = request(), workflow.Workflow(), Mock()
        self.host.is_training_active.return_value = False

    def run_job(self, error=None, **options):
        def record(recording, workspace, cancel, status):
            self.movie.parent.mkdir()
            self.movie.touch()
            recording.path = self.movie
            if error:
                raise error
            return self.movie

        stream = [dict(index=0, width=640, height=360, nb_frames="60", avg_frame_rate="30/1")]
        with (patch.object(workflow, "record", side_effect=record) as self.record,
              patch.object(jobs.bridge, "probe", return_value=stream),
              patch.object(workflow, "require_empty_project"), patch.object(workflow, "available_controller"),
              patch.object(workflow, "Preview") as self.preview):
            self.flow.prepare(self.host, "camera", "Live camera", str(self.root), "studio", 10, None,
                              recording=self.recording, **options)
            self.flow.thread.join(5)
            self.flow.auto_generation = self.host.get_scene_generation()
            self.flow.tick(self.host)

    def test_recording_opens_in_studio_capture_as_perspective_video(self):
        self.run_job(preview=True)
        capture, job, _, review = self.preview.call_args.args
        self.assertEqual((capture.path, capture.panorama, capture.frames, review), (self.movie, False, 60, False))
        self.assertEqual(job.parent, self.movie.with_name("camera.mp4.lichtfeld"))

    def test_background_tracking_checks_studio_before_recording(self):
        with patch.object(workflow, "host_command", side_effect=ValueError("Set CAPTURE_BRIDGE_STUDIO")):
            self.run_job()
        self.record.assert_not_called()
        self.assertEqual((self.flow.state, self.flow.message), ("idle", "Set CAPTURE_BRIDGE_STUDIO"))
        self.assertEqual(list(self.root.iterdir()), [])

    def test_background_tracking_uses_the_recording(self):
        with (patch.object(workflow, "host_command"), patch.object(jobs, "host_command", return_value="studio"),
              patch.object(jobs, "run_slam", return_value=self.root) as slam,
              patch.object(jobs, "validate_dataset", side_effect=lambda path: path)):
            self.flow.load = Mock()
            self.run_job()
        self.assertEqual(slam.call_args.args[1].path, self.movie)
        self.assertEqual((self.flow.state, self.flow.dataset), ("prepared", self.root))

    def test_failed_run_keeps_the_recording_reference(self):
        with patch.object(workflow, "host_command"):
            self.run_job(RuntimeError(camera.STOPPED_EARLY))
        self.assertEqual((self.flow.state, self.flow.message), ("idle", camera.STOPPED_EARLY))
        self.assertEqual(self.flow.recording.path, self.movie)

    def test_workspace_and_format_are_required(self):
        with self.assertRaisesRegex(ValueError, "directory for the workspace"):
            camera.record(self.recording, " ", threading.Event(), Mock())
        self.recording.format = None
        with self.assertRaisesRegex(ValueError, "Choose a camera"):
            camera.record(self.recording, str(self.root), threading.Event(), Mock())
        self.assertEqual(list(self.root.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
