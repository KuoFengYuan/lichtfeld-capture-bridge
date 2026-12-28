# SPDX-License-Identifier: GPL-3.0-or-later
"""Local media inspection and frame sampling. No host or ML imports."""

import argparse
import json
import os
import shutil
import subprocess
import tempfile
import threading
from bisect import bisect_left
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction
from math import ceil
from pathlib import Path
import re

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PHOTOS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
VIDEOS = {".mp4", ".mov", ".avi", ".mkv"}
MODES = ("photos", "video", "panorama", "spherical")
DEFAULT_SAMPLE_FPS = 2
EXPORT = "Export an uncropped 2:1 equirectangular MP4, then select 360 video."
PROBE_FIELDS = (
    "stream=index,width,height,codec_name,pix_fmt,avg_frame_rate,time_base,"
    "start_pts,duration_ts,nb_frames,duration,color_space,color_transfer,color_primaries:stream_tags=handler_name:"
    "stream_side_data=rotation:stream_disposition=attached_pic"
)


def tool(name):
    value = os.getenv("CAPTURE_BRIDGE_" + name.upper(), name)
    path = shutil.which(value)
    if not path:
        raise ValueError(f"Cannot find {name}. Check PATH or CAPTURE_BRIDGE_{name.upper()}.")
    return path


def probe(path):
    cmd = [tool("ffprobe"), "-v", "error", "-select_streams", "v",
           "-show_entries", PROBE_FIELDS, "-of", "json", str(path)]
    try:
        data = subprocess.run(cmd, check=True, capture_output=True, timeout=25, creationflags=NO_WINDOW)
    except subprocess.CalledProcessError as error:
        raise ValueError("Cannot read this recording. Check the container and file integrity.") from error
    streams = json.loads(data.stdout).get("streams", [])
    return [s for s in streams if not s.get("disposition", {}).get("attached_pic")]


def max2_tracks(streams):
    """Only the tested 8-bit dual EAC layout. Keep both actual container indices."""
    if len(streams) != 2:
        raise ValueError("Expected two GoPro video tracks. " + EXPORT)
    a, b = sorted(streams, key=lambda item: item["index"])
    for s in (a, b):
        if (s.get("codec_name") != "hevc" or s.get("pix_fmt") != "yuvj420p"
                or (s.get("width"), s.get("height")) != (5888, 1920)
                or s.get("tags", {}).get("handler_name") != "GoPro H.265"
                or any(d.get("rotation", 0) for d in s.get("side_data_list", []))):
            raise ValueError("Unverified GoPro recording mode. " + EXPORT)
    timing = ("time_base", "start_pts", "duration_ts", "nb_frames", "avg_frame_rate")
    if (a["index"] == b["index"] or any(a.get(k) in (None, "N/A") or a[k] != b.get(k) for k in timing)
            or int(a["nb_frames"]) < 2 or int(a["duration_ts"]) <= 0):
        raise ValueError("Missing or mismatched GoPro track timing. " + EXPORT)
    return [int(a["index"]), int(b["index"])]


def plan(mode, path, streams):
    if mode not in ("video", "spherical"):
        raise ValueError("Select a video mode.")
    ext = path.suffix.lower()
    if ext in (".lrv", ".thm"):
        raise ValueError("Select the original recording instead of its proxy or thumbnail.")
    if ext == ".insv":
        if mode != "spherical":
            raise ValueError("Select 360 video for an INSV recording.")
        return dict(route="insta360", tracks=None, ready=False,
                    next="Keep the original X5/X6 recording. Check it in LichtFeld Capture "
                         "or use Insta360 Studio. " + EXPORT)
    if ext == ".360":
        if mode != "spherical":
            raise ValueError("Select 360 video for GoPro .360 recordings.")
        return dict(route="gopro_eac", tracks=max2_tracks(streams), ready=True,
                    next="Use 360 photos for the extracted panoramas. Check seams before reconstruction.")
    if ext not in VIDEOS or len(streams) != 1:
        raise ValueError("Choose a single-track MP4, MOV, MKV or AVI. " + EXPORT)
    s = streams[0]
    if mode == "spherical":
        if (not s.get("height") or s.get("width") != 2*s["height"]
                or any(d.get("rotation", 0) for d in s.get("side_data_list", []))):
            raise ValueError("Expected a level, unrotated 2:1 image. " + EXPORT)
        return dict(route="equirectangular", ready=True, tracks=[s["index"]],
                    next="Confirm this is a stitched panorama. Choose 360 video.")
    return dict(route="perspective", ready=True, tracks=[s["index"]],
                next="Choose Video or use the sampled frames with Photos.")


def _inspect_panoramas(files, cancel, status):
    def check(file):
        if cancel and cancel.is_set():
            raise InterruptedError("Cancelled")
        rows = probe(file)
        return (len(rows) == 1 and rows[0].get("height") and rows[0].get("width") == rows[0]["height"] * 2
                and not any(d.get("rotation", 0) for d in rows[0].get("side_data_list", [])))

    # Probe a bounded window at a time. Report the first bad image in input order.
    with ThreadPoolExecutor(max_workers=4, thread_name_prefix="Panorama probe") as pool:
        for offset in range(0, len(files), 16):
            checks = pool.map(check, files[offset:offset + 16])
            for number, valid in enumerate(checks, offset + 1):
                if not valid:
                    raise ValueError(f"Photo {number} must be an upright stitched 2:1 panorama.")
                if status and (number % 4 == 0 or number == len(files)):
                    status(f"Checking source · {number} / {len(files)}")


def natural_key(path):
    """Keep validation and export in the same order, even for frame2 and frame10."""
    parts = [int(s) if s.isdecimal() else s.lower() for s in re.split(r"(\d+)", path.name)]
    return parts, path.name


def iter_photos(folder):
    """Apply the same file filter to the panel estimate and the ordered input list."""
    return (p for p in folder.iterdir() if p.suffix.lower() in PHOTOS and p.is_file())


def photo_files(folder, limit=None):
    if limit is not None and (not isinstance(limit, int) or limit < 2):
        raise ValueError("Allow at least two source frames for reconstruction.")
    return sorted(iter_photos(folder), key=natural_key)[:limit]


def inspect(mode, source, cancel=None, *, status=None, photo_limit=None):
    path = Path(source).expanduser().resolve(strict=True)
    if mode in ("photos", "panorama"):
        if not path.is_dir():
            raise ValueError("Select a photo folder.")
        files = photo_files(path, photo_limit)
        if len(files) < 2:
            raise ValueError("Choose at least two overlapping photos from different positions.")
        if mode == "panorama":
            _inspect_panoramas(files, cancel, status)
        return dict(route=mode, count=len(files), ready=True,
                    next="Use one ordered sequence with overlapping positions.")
    if not path.is_file():
        raise ValueError("Select a video file.")
    if path.suffix.lower() in (".lrv", ".thm", ".insv"):
        return plan(mode, path, [])
    return plan(mode, path, probe(path))


def max2_projector():
    special = Path.home() / ".local/share/lichtfeld-capture-bridge/ffmpeg"
    command = (str(special) if special.is_file() and not os.getenv("CAPTURE_BRIDGE_FFMPEG")
               else tool("ffmpeg"))
    help_text = subprocess.run([command, "-hide_banner", "-h", "filter=v360_vulkan"],
                               capture_output=True, timeout=10, creationflags=NO_WINDOW).stdout
    if b"gopromax" not in help_text or b"overlap" not in help_text:
        raise ValueError("FFmpeg lacks v360_vulkan with gopromax and overlap. " + EXPORT)
    return command


def _index_expression(indices, field):
    """Use a shallow decision tree for long, irregular PTS selections on both tracks."""
    if len(indices) <= 12:
        return "+".join(f"eq({field}\\,{i})" for i in indices)
    pivot = len(indices) // 2
    left = _index_expression(indices[:pivot], field)
    right = _index_expression(indices[pivot:], field)
    return f"if(lt({field}\\,{indices[pivot]})\\,{left}\\,{right})"


def graph(tracks, fps, indices=None, *, movie_width=None, stamps=None):
    # For 5888 x 1920, two 1984-wide outer faces each include 64 overlap pixels.
    a, b = tracks
    selector = f"fps={fps}"
    if indices is not None:
        # Frame numbers restart after a seek. Match original PTS in that case.
        # Trim both tracks so framesync can flush the last pair without reading to EOF.
        if stamps is None:
            selector = f"trim=end_frame={indices[-1] + 1},select=" + _index_expression(indices, "n")
        else:
            pts = [stamps[i] for i in indices]
            selector = f"trim=end_pts={pts[-1] + 1},select=" + _index_expression(pts, "pts")
    stage = selector + ",format=yuv420p,hwupload"
    # MAX2 uses full-range samples. Raw pipes carry no range metadata, so
    # convert to video levels once, while reducing aliasing for 2K output.
    scale = (f",scale={movie_width}:{movie_width//2}:in_range=full:out_range=tv:flags=bicubic"
             if movie_width else "")
    return (f"[0:{a}]{stage}[a];[0:{b}]{stage}[b];"
            "[a][b]v360_vulkan=input=gopromax:overlap=64:output=e:w=4096:h=2048,"
            f"hwdownload,format=yuv420p{scale}[out]")


def verify_timestamps(path, tracks, cancel, expected):
    cmd = [tool("ffprobe"), "-v", "error", "-select_streams", "v",
           "-show_entries", "packet=stream_index,pts", "-of", "csv=p=0", str(path)]
    stamps = {k: set() for k in tracks}
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                          creationflags=NO_WINDOW) as proc:
        try:
            for line in proc.stdout:
                if cancel.is_set():
                    raise InterruptedError("Cancelled")
                if not line.strip():
                    continue
                track, pts = map(int, line.split(",")[:2])
                if track not in stamps or pts in stamps[track]:
                    raise ValueError("Unexpected track or duplicate presentation timestamp.")
                stamps[track].add(pts)
        finally:
            if proc.poll() is None and proc.stdout and not proc.stdout.closed:
                proc.stdout.close()
        if proc.wait() or len(stamps[tracks[0]]) != expected or stamps[tracks[0]] != stamps[tracks[1]]:
            raise ValueError("Incomplete or unsynchronized GoPro tracks. " + EXPORT)
    return sorted(stamps[tracks[0]])


def stream_duration(stream):
    """Seconds when available. Missing duration must never truncate a full capture."""
    try:
        if stream.get("duration_ts") not in (None, "N/A") and stream.get("time_base"):
            return float(int(stream["duration_ts"]) * Fraction(stream["time_base"]))
        if stream.get("duration") not in (None, "N/A"):
            return float(Fraction(stream["duration"]))
        return float(int(stream["nb_frames"]) / Fraction(stream["avg_frame_rate"]))
    except (KeyError, ValueError, TypeError, ZeroDivisionError):
        return 0


def sample_rate(stream, fps):
    try:
        native = float(Fraction(stream["avg_frame_rate"]))
    except (KeyError, ValueError, TypeError, ZeroDivisionError, OverflowError):
        return fps
    return min(fps, native) if native > 0 else fps


def estimated_frames(stream, fps, start=0, end=0, limit=None):
    duration = stream_duration(stream)
    if duration and end:
        duration = min(duration, end)
    if not (duration or end):
        return limit
    n = max(0, ceil(((duration or end) - start) * sample_rate(stream, fps) - 1e-8))
    return min(n, limit) if limit is not None else n


def select_indices(stamps, time_base, rate, limit, start=0, end=0):
    """Select actual presentation frames at or after each requested media time."""
    # Recover rates such as 30000/1001 after the native-rate cap. A rounded
    # float just below the true FPS would advance bisect_left by one frame.
    step = 1 / (Fraction(time_base) * Fraction(str(rate)).limit_denominator(1_000_000))
    first = stamps[0] + start / Fraction(time_base)
    stop = stamps[0] + end / Fraction(time_base) if end else None
    indices = []
    for k in range(len(stamps) if limit is None else limit):
        i = bisect_left(stamps, first + k * step)
        if i == len(stamps) or (stop is not None and stamps[i] >= stop):
            break
        if not indices or indices[-1] != i:
            indices.append(i)
    return indices


def _sampled_count(path):
    try:
        with path.open("rb") as stream:
            stream.seek(max(0, path.stat().st_size - 1024))
            for line in reversed(stream.read().splitlines()):
                if line.startswith(b"frame=") and line[6:].strip().isdigit():
                    return int(line[6:])
    except OSError:
        pass
    return 0


def sample(mode, source, dest, fps=DEFAULT_SAMPLE_FPS, limit=None, cancel=None, *, record_indices=False, start=0, end=0,
           status=None):
    cancel = cancel or threading.Event()
    if not isinstance(start, int) or start < 0:
        raise ValueError("Start time must be a nonnegative whole number of seconds.")
    if not isinstance(end, int) or (end and end <= start):
        raise ValueError("Set End after Start or enter 0 for the full remaining video.")
    if not 0.1 <= fps <= 30:
        raise ValueError("Choose 0.1 to 30 FPS.")
    if limit is not None and (not isinstance(limit, int) or limit < 2):
        raise ValueError("Allow at least two frames.")
    path = Path(source).expanduser().resolve(strict=True)
    target = Path(dest).expanduser().absolute()
    if target.exists() or target.is_symlink():
        raise FileExistsError("Choose a new output directory.")
    if not path.is_file():
        raise ValueError("Sampling requires a video file.")
    streams = probe(path)
    job = plan(mode, path, streams)
    if not job["ready"]:
        raise ValueError(job["next"])
    ffmpeg = max2_projector() if job["route"] == "gopro_eac" else tool("ffmpeg")
    args = [ffmpeg, "-nostdin", "-v", "error", "-xerror"]
    if cancel.is_set():
        raise InterruptedError("Cancelled")
    rate = sample_rate(streams[0], fps)
    expected = estimated_frames(streams[0], fps, start, end, limit)
    if rate <= 0:
        raise ValueError("Cannot establish a positive frame rate.")
    if job["route"] == "gopro_eac":
        stamps = verify_timestamps(path, job["tracks"], cancel, int(streams[0]["nb_frames"]))
        indices = None
        if record_indices or start or end or limit is None:
            time_base = streams[0]["time_base"]
            indices = select_indices(stamps, time_base, rate, limit, start, end)
            expected = len(indices)
            if len(indices) < 2:
                raise ValueError("Too few frames after the selected start time.")
            job.update(time_base=time_base, frames=[
                dict(index=i, pts=stamps[i]) for i in indices
            ])
        args += ["-init_hw_device", "vulkan"]
        if start:
            # Seek to the previous presentation frame, rounding down to a whole
            # second. Keep the original time base on both synchronized tracks.
            seek = stamps[max(0, indices[0] - 1)] * Fraction(time_base)
            args += ["-copyts", "-seek_timestamp", "1", "-ss", str(max(0, int(seek)))]
        args += ["-i", str(path), "-filter_complex",
                 graph(job["tracks"], rate, indices, stamps=stamps if start else None), "-map", "[out]"]
        if indices is not None:
            args += ["-fps_mode", "passthrough"]
    else:
        if start:
            args += ["-ss", str(start)]
        args += ["-i", str(path)]
        if end:
            args += ["-t", str(end - start)]
        # Anchor the first sample at the requested start, including after a
        # seek between frames. Keep the final fractional sampling interval.
        args += ["-map", f"0:{job['tracks'][0]}", "-vf", f"fps={rate}:start_time=0:round=up"]
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".bridge-") as tmp:
        stage = Path(tmp)
        frames = stage / "frames"
        frames.mkdir()
        if "-filter_complex" in args:
            pos = args.index("-filter_complex")
            # Long MAX2 clips can exceed the Windows or POSIX argument length limit.
            if len(args[pos + 1]) > 24000:
                (stage / "projection.txt").write_text(args[pos + 1], encoding="utf-8")
                args[pos:pos + 2] = ["-/filter_complex", "projection.txt"]
        label = "Sampling panoramas" if mode == "spherical" else "Sampling video frames"
        if status:
            args += ["-progress", "progress.txt", "-nostats"]
            last = 0
            status(label)
        if limit is not None:
            args += ["-frames:v", str(limit)]
        args += ["-an", "-map_metadata", "-1", "-q:v", "2", "frames/%06d.jpg"]
        with (stage / "ffmpeg.log").open("wb") as log:
            with subprocess.Popen(args, cwd=stage, stderr=log, stdout=subprocess.DEVNULL,
                                  creationflags=NO_WINDOW) as proc:
                while proc.poll() is None:
                    if cancel.wait(0.1):
                        proc.terminate()
                        try:
                            proc.wait(timeout=3)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                        raise InterruptedError("Cancelled")
                    if status:
                        count = _sampled_count(stage / "progress.txt")
                        if count > last:
                            last = count
                            percent = f" / {expected:,} · {min(99, 100 * count // expected)}%" if expected else ""
                            status(f"{label} · {count:,}{percent}")
                if proc.returncode:
                    raise ValueError("FFmpeg decode or projection failed. Check the video mode and GPU.")
        images = list(frames.glob("*.jpg"))
        if "frames" in job and len(images) != len(job["frames"]):
            raise ValueError("Projected frame count differs from the MAX2 timestamp selection.")
        if len(images) < 2 or any(not f.stat().st_size for f in images):
            raise ValueError("Too few frames. Increase the sample rate or choose a longer recording.")
        if cancel.is_set():
            raise InterruptedError("Cancelled")
        if status:
            status(f"{label} · {len(images):,} / {len(images):,} · 100%")
        job.update(count=len(images), sample_fps=rate, limit=limit, start_seconds=start, end_seconds=end,
                   next="Choose Photos." if mode == "video" else "Choose 360 photos.")
        (stage / "ffmpeg.log").unlink()
        (stage / "capture.json").write_text(json.dumps(job, indent=2) + "\n", encoding="utf-8")
        target.mkdir()
        try:
            (stage / "capture.json").rename(target / "capture.json")
            frames.rename(target / "frames")
        except OSError:
            (target / "capture.json").unlink(missing_ok=True)
            target.rmdir()
            raise
        return job


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=MODES)
    parser.add_argument("source")
    parser.add_argument("--output", help="New folder for sampled video frames")
    parser.add_argument("--fps", type=float, help=f"Video samples per second (default {DEFAULT_SAMPLE_FPS})")
    parser.add_argument("--start", type=int, default=0, help="Start in seconds (default 0)")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--end", type=int, default=0, help="Exclusive end in seconds (default to end of video)")
    scope.add_argument("--limit", type=int, help="Maximum photos or video samples (default all)")
    a = parser.parse_args()
    photos = a.mode in ("photos", "panorama")
    if a.output and photos:
        parser.error("--output is only for video sampling.")
    if not a.output and (a.start or a.end or a.fps is not None or (a.limit is not None and not photos)):
        parser.error("Specify --output to sample video frames.")
    try:
        if a.output:
            rate = a.fps if a.fps is not None else DEFAULT_SAMPLE_FPS
            result = sample(a.mode, a.source, a.output, rate, a.limit, record_indices=True, start=a.start, end=a.end)
        else:
            result = inspect(a.mode, a.source, photo_limit=a.limit)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))
    return 0 if result["ready"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
