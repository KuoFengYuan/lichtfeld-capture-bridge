# SPDX-License-Identifier: GPL-3.0-or-later
"""Record a USB camera or HDMI capture card to a local file. No Studio imports.

Studio tracks finished files only, so a live source must become a recording first.
Device options follow FFmpeg's v4l2 (Linux) and dshow (Windows) input devices.
"""

from collections import deque
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time

from . import bridge
from .commands import _stop, run_command
from .slam_progress import _Lines

# An unattended recording ends on its own, even if Studio crashed and left FFmpeg running.
MAX_SECONDS = 3600
# Finalizing copies the recording once, so keep room for a second copy.
SPARE_BYTES = 1 << 30
# A stalled device can block FFmpeg. Stop it after this wait and keep the file.
FINISH_SECONDS = 15
START_FAILED = "The camera did not start. Check the cable, close other camera apps or try another format."
UNREADABLE = "The recording could not be converted. Open camera.mkv from the run folder as Video."
STOPPED_EARLY = "The camera stopped early. The recording up to that point is saved."
NO_DEVICE_SUPPORT = "This FFmpeg build cannot read cameras. Install one with v4l2 or dshow support."
AUDIO_CATEGORY = "33D9A762-90C8-11D0-BD43-00A0C911CE86"  # DirectShow audio inputs


@dataclass(frozen=True)
class CameraFormat:
    width: int
    height: int
    codec: str
    raw: bool = False
    max_fps: float = 0  # Zero when the driver listing has no rates.

    @property
    def label(self):
        rate = f" · {self.max_fps:g} fps" if self.max_fps else ""
        return f"{self.width} × {self.height} · {self.codec.upper()}{rate}"


@dataclass(frozen=True)
class Camera:
    id: str
    name: str
    formats: tuple = ()

    @property
    def default(self):
        """Studio tracks at up to 1920 px, so prefer the largest format within that width."""
        return next((f for f in self.formats if f.width <= 1920), self.formats[0] if self.formats else None)


class Recording:
    """One request, shared by the panel and the worker. The worker owns everything except stop."""

    def __init__(self, camera, mode, fps):
        self.camera, self.format, self.fps = camera, mode, fps
        self.stop = threading.Event()
        self.active = False
        self.preview = None
        self.path = None


def _platform():
    if sys.platform.startswith("linux"):
        return "v4l2"
    if sys.platform == "win32":
        return "dshow"
    raise ValueError("Live camera recording supports Linux and Windows.")


def _listing(args):
    # FFmpeg exits with an error after printing a device listing, so read the text only.
    result = subprocess.run([bridge.tool("ffmpeg"), "-hide_banner", "-nostdin", *args],
                            stdin=subprocess.DEVNULL, capture_output=True, timeout=20,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    text = result.stderr.decode("utf-8", "replace")
    if "Unknown input format" in text:
        raise ValueError(NO_DEVICE_SUPPORT)
    return text


def _choices(formats):
    """Keep one format per size. MJPEG sustains higher rates over USB than raw frames."""
    best = {}
    for item in formats:
        if item.width < 320 or item.height < 240:
            continue
        rank = (item.codec == "mjpeg", item.raw, item.max_fps)
        size = (item.width, item.height)
        if size not in best or rank > best[size][0]:
            best[size] = rank, item
    return tuple(item for _, item in sorted(best.values(), key=lambda row: -row[1].width * row[1].height))


def v4l2_formats(text):
    formats = []
    for kind, codec, rest in re.findall(r"(Raw|Compressed)\s*:\s*(\S+) :(.*)", text):
        if codec == "Unsupported":
            continue
        # The description may contain colons, as in YUYV 4:2:2. Sizes follow the last one.
        sizes = rest.rpartition(":")[2]
        for width, height in (re.findall(r"(\d+)x(\d+)", sizes)
                              + re.findall(r"\{\d+-(\d+), \d+\}x\{\d+-(\d+), \d+\}", sizes)):
            formats.append(CameraFormat(int(width), int(height), codec, kind == "Raw"))
    return _choices(formats)


def dshow_formats(text):
    formats = []
    pattern = r"(vcodec|pixel_format)=(\S+)\s+min s=\S+ fps=\S+ max s=(\d+)x(\d+) fps=([\d.e+]+)"
    for kind, codec, width, height, rate in re.findall(pattern, text):
        formats.append(CameraFormat(int(width), int(height), codec, kind == "pixel_format", float(rate)))
    return _choices(formats)


def dshow_devices(text):
    """Pair each friendly name with its alternative name, which is unique and has no colon."""
    devices = []
    pattern = r'"([^"\n]+)" \(([^)\n]*)\)\s*\n[^\n]*Alternative name "([^"\n]+)"'
    for name, kinds, unique in re.findall(pattern, text):
        # Some capture cards report no media types. Only the audio category rules them out.
        if "video" in kinds or (kinds == "none" and AUDIO_CATEGORY not in unique.upper()):
            devices.append((unique, name))
    return devices


def v4l2_devices(root=Path("/sys/class/video4linux")):
    devices = []
    nodes = [p for p in root.glob("video*") if p.name[5:].isdigit()]
    for node in sorted(nodes, key=lambda p: int(p.name[5:])):
        try:
            # A UVC camera also registers a metadata node, with a higher index.
            if (node / "index").read_text().strip() == "0":
                devices.append((f"/dev/{node.name}", (node / "name").read_text().strip() or node.name))
        except OSError:
            continue
    return devices


def find_cameras():
    system = _platform()
    if system == "v4l2":
        devices = v4l2_devices()
    else:
        devices = dshow_devices(_listing(["-f", "dshow", "-list_devices", "true", "-i", "dummy"]))
    names = [name for _, name in devices]
    cameras = []
    for index, (device, name) in enumerate(devices):
        if system == "v4l2":
            formats = v4l2_formats(_listing(["-f", "v4l2", "-list_formats", "all", "-i", device]))
        else:
            formats = dshow_formats(_listing(["-f", "dshow", "-list_options", "true", "-i", "video=" + device]))
        if names.count(name) > 1:
            name += f" ({names[:index + 1].count(name)})"
        cameras.append(Camera(device, name, formats))
    return tuple(cameras)


class CameraList:
    """Query drivers on a background thread. The panel reads the last complete result."""

    def __init__(self):
        self.items = ()
        self.error = ""
        self.scanning = self.scanned = False

    def scan(self):
        if not self.scanning:
            self.scanning = self.scanned = True
            threading.Thread(target=self._scan, name="Camera list", daemon=True).start()

    def _scan(self):
        try:
            self.items, self.error = find_cameras(), ""
        except subprocess.TimeoutExpired:
            self.items, self.error = (), "A camera did not respond. Reconnect it, then refresh the list."
        except Exception as error:
            self.items, self.error = (), str(error)
        finally:
            self.scanning = False


def input_args(recording):
    system, mode = _platform(), recording.format
    rate = min(recording.fps, mode.max_fps) if mode.max_fps else recording.fps
    common = ["-framerate", f"{rate:g}", "-video_size", f"{mode.width}x{mode.height}"]
    if system == "v4l2":
        # The driver picks the nearest rate it supports.
        return ["-f", "v4l2", "-input_format", mode.codec, *common, "-i", recording.camera.id]
    codec = ["-pixel_format" if mode.raw else "-vcodec", mode.codec]
    return ["-f", "dshow", "-rtbufsize", "256M", *codec, *common, "-i", "video=" + recording.camera.id]


def record_command(recording, movie, preview):
    limit = ["-t", str(MAX_SECONDS)]
    return [bridge.tool("ffmpeg"), "-hide_banner", "-v", "error", "-stats_period", "0.5", "-progress", "pipe:1",
            "-thread_queue_size", "64", *input_args(recording),
            # Keep the camera's own timestamps. A dropped frame stays visible as a gap.
            "-map", "0:v:0", "-an", "-vf", "scale=out_range=tv,format=yuv420p", "-fps_mode", "vfr",
            "-enc_time_base", "1:90000", "-c:v", "libx264", "-preset", "veryfast", "-crf", "15",
            # Write out each second, so a crash loses little of the recording.
            "-color_range", "tv", "-cluster_time_limit", "1000", "-flush_packets", "1", *limit, str(movie),
            "-map", "0:v:0", "-an", "-vf", "fps=2,scale=320:-2", "-q:v", "4", "-update", "1", *limit, str(preview)]


def timing(path):
    """Estimate dropped frames from gaps in the presentation timestamps."""
    result = subprocess.run([bridge.tool("ffprobe"), "-v", "error", "-select_streams", "v:0",
                             "-show_entries", "packet=pts_time", "-of", "csv=p=0", str(path)],
                            check=True, capture_output=True, text=True, timeout=120)
    stamps = sorted(float(value) for value in re.findall(r"^[\d.]+", result.stdout, re.M))
    if len(stamps) < 2:
        raise ValueError("Too few frames in the selected interval.")
    gaps = [b - a for a, b in zip(stamps, stamps[1:])]
    usual = statistics.median(gaps)
    seconds = stamps[-1] - stamps[0]
    dropped = sum(max(0, round(gap / usual) - 1) for gap in gaps) if usual else 0
    return dict(frames=len(stamps), seconds=round(seconds, 3),
                average_fps=round(len(gaps) / seconds, 2) if seconds else 0,
                dropped_frames=dropped, longest_gap_seconds=round(max(gaps), 3))


class RecordingProgress(_Lines):
    """Show the recent rate. An average since the start would hide a camera that slows down."""

    def __init__(self, status):
        super().__init__(status)
        self.samples = deque(maxlen=6)
        self.status("Starting camera")

    def line(self, line):
        if not (match := re.fullmatch(r"frame=\s*(\d+)", line)) or not int(match[1]):
            return
        frames = int(match[1])
        self.samples.append((time.monotonic(), frames))
        detail = f"{frames:,} frames"
        elapsed = self.samples[-1][0] - self.samples[0][0]
        if elapsed >= 0.8:
            detail += f" · {(frames - self.samples[0][1]) / elapsed:.1f} fps"
        self.status(f"Recording · {detail}")


def _capture(command, log, stop, cancel, monitor):
    """Run FFmpeg until stop is set or the device ends. Its exit code cannot tell an unplugged
    camera from one that never started, so the caller checks the recorded file instead."""
    with log.open("wb") as output, log.open("rb") as reader:
        proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=output, stderr=subprocess.STDOUT,
                                start_new_session=os.name == "posix",
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        deadline = None
        try:
            while True:
                ended = proc.poll() is not None
                monitor(reader.read(), final=ended)
                if cancel.is_set():
                    raise InterruptedError("Cancelled")
                if ended or (deadline and time.monotonic() > deadline):
                    return
                if stop.is_set() and deadline is None:
                    # FFmpeg's quit key closes the file cleanly on both Linux and Windows.
                    deadline = time.monotonic() + FINISH_SECONDS
                    try:
                        proc.stdin.write(b"q")
                        proc.stdin.flush()
                    except OSError:
                        pass
                cancel.wait(0.15)
        finally:
            _stop(proc)
            try:
                proc.stdin.close()
            except OSError:
                pass


def _finalize(partial, movie, job, cancel):
    """Copy Matroska, which survives a crash, into the MP4 that Studio is tested with."""
    staged = movie.with_suffix(".part.mp4")
    try:
        run_command([bridge.tool("ffmpeg"), "-nostdin", "-v", "error", "-i", str(partial), "-map", "0:v:0",
                     "-c", "copy", "-video_track_timescale", "90000", str(staged)], job / "finalize.log", cancel)
        report = timing(staged)
        staged.rename(movie)
    finally:
        staged.unlink(missing_ok=True)
    partial.unlink()
    (job / "finalize.log").unlink(missing_ok=True)
    return report


def record(recording, workspace, cancel, status):
    """Record until stop is set, then return an MP4 in a new folder. Cancelling leaves camera.mkv there."""
    if recording.format is None:
        raise ValueError("Choose a camera.")
    if not workspace.strip():
        raise ValueError("Choose a directory for the workspace.")
    bridge.tool("ffprobe")
    root = Path(workspace).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(root).free < 2 * SPARE_BYTES:
        raise ValueError("Free at least 2 GB in the workspace before recording.")
    job = Path(tempfile.mkdtemp(prefix=time.strftime("camera-%Y%m%d-%H%M%S-"), dir=root))
    partial, movie, preview = job / "camera.mkv", job / "camera.mp4", job / "preview.jpg"
    progress = RecordingProgress(status)

    def monitor(chunk, *, final=False):
        progress(chunk, final=final)
        used = partial.stat().st_size if partial.exists() else 0
        if shutil.disk_usage(job).free < used + SPARE_BYTES:
            recording.stop.set()

    recording.preview, recording.active = preview, True
    try:
        _capture(record_command(recording, partial, preview), job / "camera.log", recording.stop, cancel, monitor)
    finally:
        recording.active, recording.preview = False, None
        preview.unlink(missing_ok=True)
    try:
        timing(partial)
    except (ValueError, subprocess.SubprocessError) as error:
        raise RuntimeError(START_FAILED) from error
    status("Saving recording")
    try:
        report = _finalize(partial, movie, job, cancel)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        raise RuntimeError(UNREADABLE) from error
    recording.path = movie
    mode = recording.format
    summary = dict(camera=recording.camera.name, width=mode.width, height=mode.height, codec=mode.codec,
                   requested_fps=recording.fps, **report)
    (job / "camera.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    status(f"Recording saved · {report['frames']:,} frames · {report['seconds']:.1f} s"
           f" · {report['dropped_frames']:,} dropped")
    if not recording.stop.is_set() and report["seconds"] < MAX_SECONDS - 5:
        raise RuntimeError(STOPPED_EARLY)
    return movie
