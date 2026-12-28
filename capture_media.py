# SPDX-License-Identifier: GPL-3.0-or-later
"""Prepare Studio inputs without modifying a source or loading image libraries in Studio."""

from dataclasses import dataclass, replace
from fractions import Fraction
import math
import os
from pathlib import Path
import re
import shutil
import tempfile

from . import bridge
from .commands import run_command
from .slam_progress import EncodingProgress


@dataclass(frozen=True)
class Capture:
    path: Path
    panorama: bool = False
    frames: int = 0
    clips: int = 1
    rate: float = 0
    start: int = 0


def _natural(path):
    return [int(s) if s.isdigit() else s.lower() for s in re.split(r"(\d+)", path.name)]


def _video_folder(path, job, cancel, status):
    if not path.is_dir():
        raise ValueError("Select a folder of overlapping perspective videos.")
    clips = []
    for file in path.iterdir():
        if not file.is_file():
            continue
        if file.suffix.lower() in (".360", ".insv"):
            raise ValueError("Use a separate folder for regular video clips. Open 360° recordings individually.")
        if file.suffix.lower() in bridge.VIDEOS:
            clips.append(file)
    clips.sort(key=_natural)
    if len(clips) < 2:
        raise ValueError("Select a folder of overlapping perspective videos.")
    # Give the host only the requested videos. Never import adjacent pose, mask or calibration files.
    folder = job / "clips"
    folder.mkdir()
    for index, clip in enumerate(clips, 1):
        if cancel.is_set():
            raise InterruptedError("Cancelled")
        status(f"Checking video clips · {index} / {len(clips)}")
        streams = bridge.probe(clip)
        bridge.plan("video", clip, streams)
        if streams[0].get("width") == 2 * streams[0].get("height", 0):
            raise ValueError("Open 2:1 panoramas separately as 360 video.")
        target = folder / clip.name
        try:
            target.symlink_to(clip)
        except OSError:
            try:
                os.link(clip, target)
            except OSError as exc:
                raise ValueError("Choose a workspace on the video drive or allow symbolic links.") from exc
    return Capture(folder, clips=len(clips))


def _stream_rate(stream):
    value = stream.get("avg_frame_rate")
    if value in (None, "0/0", "N/A"):
        return Fraction(0)
    rate = Fraction(value)
    if rate <= 0:
        raise ValueError("Cannot establish a positive frame rate.")
    return rate


def _range(start, end, duration):
    if duration and start >= duration:
        raise ValueError("Start is outside the recording.")
    stop = min(end, duration) if duration and end else end or duration
    args = ["-ss", str(start)] if start else []
    if end:
        args.extend(["-t", str(end - start)])
    return args, max(0, stop - start)


def _encoder():
    return [bridge.tool("ffmpeg"), "-nostdin", "-v", "error", "-xerror", "-progress", "pipe:1"]


def _encode(args, job, cancel, status, expected, *, producer=None, panorama=True, photos=False):
    """FFmpeg reports encoded frames in machine-readable progress records."""
    movie = job / ("panorama.mp4" if panorama else "clip.mp4")
    partial = movie.with_suffix(".part.mp4")
    args += ["-an", "-map_metadata", "-1", "-pix_fmt", "yuv420p", "-c:v", "libx264",
             "-preset", "veryfast", "-crf", "15", str(partial)]
    try:
        run_command(args, job / "encode.log", cancel, producer=producer,
                    monitor=EncodingProgress(status, expected))
        if cancel.is_set():
            raise InterruptedError("Cancelled")
        streams = bridge.probe(partial)
        frames = int(streams[0].get("nb_frames", 0)) if len(streams) == 1 else 0
        if frames < 2:
            raise ValueError("Too few frames in the selected interval.")
        if producer and abs(frames - expected) > 1:
            raise ValueError("Projected frame count differs from the selected interval.")
        if photos and frames != expected:
            raise ValueError("Encoded frame count differs from the panorama sequence.")
        if panorama:
            bridge.plan("spherical", movie, streams)
        rate = float(_stream_rate(streams[0]))
        partial.rename(movie)
        return Capture(movie, panorama=panorama, frames=frames, rate=rate)
    finally:
        partial.unlink(missing_ok=True)


def _max2(path, job, fps, limit, start, end, width, cancel, status):
    # The sampled JPEG path remains available to models. For SLAM the Vulkan
    # projector and H.264 encoder may come from different FFmpeg installations.
    status("Checking MAX2 timestamps")
    streams = bridge.probe(path)
    tracks = bridge.max2_tracks(streams)
    stream = streams[0]
    projector = bridge.max2_projector()
    rate = min(_stream_rate(stream), Fraction(str(fps)))
    if not rate:
        raise ValueError("Cannot establish a positive frame rate.")
    trim, duration = _range(start, end, float(int(stream["duration_ts"]) * Fraction(stream["time_base"])))
    if limit is not None and (not isinstance(limit, int) or limit < 2):
        raise ValueError("Allow at least two frames.")
    bridge.verify_timestamps(path, tracks, cancel, int(stream["nb_frames"]))
    expected = round(duration * float(rate))
    producer = [projector, "-nostdin", "-v", "error", "-xerror", "-init_hw_device", "vulkan",
                *trim, "-i", str(path), "-filter_complex", bridge.graph(tracks, rate, movie_width=width),
                "-map", "[out]", "-an", "-map_metadata", "-1"]
    if limit is not None:
        expected = min(expected, limit)
        producer += ["-frames:v", str(limit)]
    producer += ["-c:v", "rawvideo", "-pix_fmt", "yuv420p", "-f", "rawvideo", "pipe:1"]
    args = _encoder() + ["-f", "rawvideo", "-pixel_format", "yuv420p",
                         "-video_size", f"{width}x{width//2}", "-framerate", str(rate), "-i", "pipe:0"]
    if all(s.get(key) == "bt709" for s in streams
           for key in ("color_space", "color_transfer", "color_primaries")):
        args += ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
    args += ["-color_range", "tv"]
    result = _encode(args, job, cancel, status, expected, producer=producer)
    return replace(result, start=start)


def _photos(path, job, fps, width, cancel, status):
    frames = sorted((p for p in path.iterdir() if p.is_file() and p.suffix.lower() in bridge.PHOTOS),
                    key=_natural)
    if len(frames) < 2:
        raise ValueError("Choose at least two overlapping photos from different positions.")
    ext = frames[0].suffix.lower()
    if any(p.suffix.lower() != ext for p in frames):
        raise ValueError("Use one image format per panorama sequence.")
    with tempfile.TemporaryDirectory(dir=job) as tmp:
        for number, photo in enumerate(frames):
            if cancel.is_set():
                raise InterruptedError("Cancelled")
            name = Path(tmp) / f"{number:06d}{ext}"
            try:
                name.symlink_to(photo)
            except OSError:
                shutil.copyfile(photo, name)
        args = _encoder() + ["-framerate", str(fps), "-i", str(Path(tmp) / ("%06d" + ext)),
                             "-vf", f"scale={width}:{width//2}"]
        return _encode(args, job, cancel, status, len(frames), photos=True)


def prepare_capture(path, plan, job, fps, limit, start, options, cancel, status):
    route = plan["route"]
    end, width = options.end, options.width
    if (not isinstance(start, int) or not isinstance(end, int) or start < 0 or end < 0
            or (end and end <= start)):
        raise ValueError("Set End after Start or enter 0 for the full remaining video.")
    if (start or end) and route not in ("gopro_eac", "equirectangular", "perspective"):
        raise ValueError("Select this range in Studio Capture.")
    if route == "videos":
        return _video_folder(path, job, cancel, status)
    if route in ("gopro_eac", "panorama"):
        if not 1 <= fps <= 30:
            raise ValueError("Choose a sample rate between 1 and 30 FPS.")
        if route == "gopro_eac":
            return _max2(path, job, fps, limit, start, end, width or 2048, cancel, status)
        return _photos(path, job, fps, width or 2048, cancel, status)
    if route not in ("perspective", "equirectangular"):
        # Preserve calibrated INSV and ordered photo inputs for the host.
        return Capture(path)
    panorama = route == "equirectangular"
    stream = bridge.probe(path)[0]
    count = int(stream["nb_frames"]) if str(stream.get("nb_frames")).isdigit() else 0
    resize = panorama and width and width < stream["width"]
    if not start and not end and not resize:
        return Capture(path, panorama, count, rate=float(_stream_rate(stream)))
    length = stream.get("duration")
    trim, duration = _range(start, end, float(length) if length and length != "N/A" else 0)
    args = _encoder() + [*trim, "-i", str(path), "-map", f"0:{stream['index']}"]
    if resize:
        args += ["-vf", f"scale={width}:{width//2}"]
    expected = math.ceil(duration * _stream_rate(stream))
    result = _encode(args, job, cancel, status, expected, panorama=panorama)
    return replace(result, start=start)
