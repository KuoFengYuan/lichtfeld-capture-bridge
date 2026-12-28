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
from pathlib import Path

PHOTOS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
VIDEOS = {".mp4", ".mov", ".avi", ".mkv"}
MODES = ("photos", "video", "panorama", "spherical")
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
        data = subprocess.run(cmd, check=True, capture_output=True, timeout=25)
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


def inspect(mode, source, cancel=None, *, status=None):
    path = Path(source).expanduser().resolve(strict=True)
    if mode in ("photos", "panorama"):
        if not path.is_dir():
            raise ValueError("Select a photo folder.")
        files = sorted(p for p in path.iterdir() if p.is_file() and p.suffix.lower() in PHOTOS)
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
                               capture_output=True, timeout=10).stdout
    if b"gopromax" not in help_text or b"overlap" not in help_text:
        raise ValueError("FFmpeg lacks v360_vulkan with gopromax and overlap. " + EXPORT)
    return command


def graph(tracks, fps, indices=None, *, movie_width=None):
    # For 5888 x 1920, two 1984-wide outer faces each include 64 overlap pixels.
    a, b = tracks
    selector = f"fps={fps}"
    if indices is not None:
        selector = "select=" + "+".join(f"eq(n\\,{i})" for i in indices)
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
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) as proc:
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


def select_indices(stamps, time_base, rate, limit, start=0):
    """Select actual presentation frames at or after each requested media time."""
    step = 1 / (Fraction(time_base) * Fraction(str(rate)))
    first = stamps[0] + start / Fraction(time_base)
    indices = []
    for k in range(limit):
        i = bisect_left(stamps, first + k * step)
        if i == len(stamps):
            break
        if not indices or indices[-1] != i:
            indices.append(i)
    return indices


def sample(mode, source, dest, fps=1.0, limit=12, cancel=None, *, record_indices=False, start=0):
    cancel = cancel or threading.Event()
    if not isinstance(start, int) or start < 0:
        raise ValueError("Start time must be a nonnegative whole number of seconds.")
    if not 0.1 <= fps <= 30:
        raise ValueError("Choose 0.1 to 30 FPS.")
    if limit is not None and (not isinstance(limit, int) or limit < 2):
        raise ValueError("Allow at least two frames.")
    if mode != "video" and (limit is None or limit > 2000):
        raise ValueError("Choose a limit of 2 to 2000 frames for 360 video.")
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
    rate = min(fps, float(Fraction(streams[0]["avg_frame_rate"]))) if streams[0].get("avg_frame_rate") not in (None, "0/0") else fps
    if rate <= 0:
        raise ValueError("Cannot establish a positive frame rate.")
    if job["route"] == "gopro_eac":
        stamps = verify_timestamps(path, job["tracks"], cancel, int(streams[0]["nb_frames"]))
        indices = None
        if record_indices or start:
            time_base = streams[0]["time_base"]
            indices = select_indices(stamps, time_base, rate, limit, start)
            if len(indices) < 2:
                raise ValueError("Too few frames after the selected start time.")
            job.update(time_base=time_base, frames=[
                dict(index=i, pts=stamps[i]) for i in indices
            ])
        args += ["-init_hw_device", "vulkan", "-i", str(path), "-filter_complex",
                 graph(job["tracks"], rate, indices), "-map", "[out]"]
        if indices is not None:
            args += ["-fps_mode", "passthrough"]
    else:
        if start:
            args += ["-ss", str(start)]
        args += ["-i", str(path), "-map", f"0:{job['tracks'][0]}", "-vf", f"fps={rate}"]
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".bridge-") as tmp:
        stage = Path(tmp)
        frames = stage / "frames"
        frames.mkdir()
        if limit is not None:
            args += ["-frames:v", str(limit)]
        args += ["-an", "-map_metadata", "-1", "-q:v", "2", "frames/%06d.jpg"]
        with (stage / "ffmpeg.log").open("wb") as log:
            with subprocess.Popen(args, cwd=stage, stderr=log, stdout=subprocess.DEVNULL) as proc:
                while proc.poll() is None:
                    if cancel.wait(0.1):
                        proc.terminate()
                        try:
                            proc.wait(timeout=3)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                        raise InterruptedError("Cancelled")
                if proc.returncode:
                    raise ValueError("FFmpeg decode or projection failed. Check the video mode and GPU.")
        images = list(frames.glob("*.jpg"))
        if "frames" in job and len(images) != len(job["frames"]):
            raise ValueError("Projected frame count differs from the MAX2 timestamp selection.")
        if len(images) < 2 or any(not f.stat().st_size for f in images):
            raise ValueError("Too few frames. Increase the sample rate or choose a longer recording.")
        if cancel.is_set():
            raise InterruptedError("Cancelled")
        job.update(count=len(images), sample_fps=rate, limit=limit, start_seconds=start,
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
    parser.add_argument("--fps", type=float, default=1)
    parser.add_argument("--limit", type=int, default=12)
    a = parser.parse_args()
    try:
        result = (sample(a.mode, a.source, a.output, a.fps, a.limit) if a.output
                  else inspect(a.mode, a.source))
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))
    return 0 if result["ready"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
