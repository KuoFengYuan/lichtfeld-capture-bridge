# SPDX-License-Identifier: GPL-3.0-or-later
"""Use the installed Studio SLAM executable for an isolated COLMAP reconstruction."""

from dataclasses import asdict, dataclass
import json
from pathlib import Path
import re
import time

from .commands import run_command
from .slam_progress import SlamProgress


@dataclass(frozen=True)
class SlamOptions:
    end: int = 0
    width: int = 0
    fps: int = 30
    select: bool = True
    sharpness: int = 80
    overlap: int = 70
    target_frames: int = 0
    export_fps: float = 0
    ignore_sky: bool = True
    dense: bool = False

    def __post_init__(self):
        if self.width not in (0, 2048, 4096) or not 1 <= self.fps <= 60:
            raise ValueError("Check the SLAM resolution and frame rate.")
        if not 0 <= self.sharpness <= 150 or not 0 <= self.overlap <= 100:
            raise ValueError("Check the sharpness and overlap thresholds.")
        if (not isinstance(self.target_frames, int) or (self.target_frames and self.target_frames < 2)
                or (self.export_fps and not 0.1 <= self.export_fps <= 30)
                or (self.target_frames and self.export_fps)):
            raise ValueError("Choose one export target, at least two keyframes or 0.1 to 30 fps.")

    def flags(self, panorama):
        flags = ["--slam-fps", str(self.fps)]
        if panorama:
            flags.append("--slam-equirectangular")
        if not self.dense or panorama:
            flags.append("--slam-no-dense")
        if not self.ignore_sky:
            flags.append("--slam-no-sky-mask")
        if self.select:
            flags.extend(["--slam-frame-select", "--slam-min-sharpness", str(self.sharpness / 100),
                          "--slam-max-overlap", str(self.overlap)])
            if self.target_frames:
                flags.extend(["--slam-max-frames", str(self.target_frames)])
            if self.export_fps:
                flags.extend(["--slam-export-fps", str(self.export_fps)])
        return flags


def _image_names(file, cancel):
    # COLMAP images.bin: pose and camera id, zero-terminated name, then 2D observations.
    with file.open("rb") as stream:
        size = file.stat().st_size
        def count64():
            raw = stream.read(8)
            if len(raw) != 8:
                raise ValueError("Incomplete COLMAP image observations.")
            return int.from_bytes(raw, "little")

        count = count64()
        for _ in range(count):
            if cancel.is_set():
                raise InterruptedError("Cancelled")
            stream.seek(64, 1)
            name = bytearray()
            while (c := stream.read(1)) != b"\x00":
                if not c or len(name) > 32768:
                    raise ValueError("Invalid COLMAP image name.")
                name.extend(c)
            observations = count64()
            if observations > (size - stream.tell()) // 24:
                raise ValueError("Incomplete COLMAP image observations.")
            stream.seek(observations * 24, 1)
            yield name.decode("utf-8")


def check_views(dataset, capture, cancel):
    """Verify references and count actual exports separately from SLAM keyframes."""
    images = dataset / "images"
    names = set()
    rigs = {}
    clips = set()
    for name in _image_names(dataset / "sparse/0/images.bin", cancel):
        path = Path(name)
        if (path.anchor or ".." in path.parts or name in names
                or not (images / path).is_file() or not (images / path).stat().st_size):
            raise ValueError("A training image is missing or duplicated.")
        names.add(name)
        if capture.clips > 1:
            match = re.match(r"clip(\d+)_", path.name)
            if not match or int(match[1]) >= capture.clips:
                raise ValueError("Cannot match exported views to the selected clips.")
            clips.add(int(match[1]))
        if capture.panorama:
            face = re.fullmatch(r"rig_(\d+)_lens([1-6])", path.stem)
            if face:
                rigs.setdefault(int(face[1]), set()).add(int(face[2]))
    if not names:
        raise ValueError("No training views survived selection.")
    report = {"views": len(names)}
    if capture.clips > 1:
        report["exported_clips"] = len(clips)
        report["missing_clip_indices"] = sorted(set(range(capture.clips)) - clips)
    if capture.panorama:
        if len(rigs) * 6 != len(names) or any(len(group) != 6 for group in rigs.values()):
            raise ValueError("Incomplete 360° keyframe. Expected all six views.")
        order = sorted(rigs)
        report.update(exported_groups=len(rigs), first_frame=order[0], last_frame=order[-1],
                      max_frame_gap=max((b - a for a, b in zip(order, order[1:])), default=0))
    return report


def run_slam(command, capture, job, options, cancel, status, *, media_seconds=None):
    result = job / "dataset"
    status("Opening capture")
    progress = SlamProgress(status)
    cmd = [command, "--slam", "-d", str(capture.path), "-o", str(result), *options.flags(capture.panorama)]
    try:
        run_command(cmd, job / "studio.log", cancel, monitor=progress)
    except RuntimeError as error:
        if capture.path.suffix.lower() == ".insv":
            raise RuntimeError(f"{error} Check lens calibration and companion files.") from error
        raise
    seconds = time.monotonic() - progress.started
    status("Validating COLMAP dataset")
    report = check_views(result, capture, cancel)
    stats = progress.summary
    if progress.sky_filter is not None:
        report["sky_filter"] = progress.sky_filter
        if options.ignore_sky and not progress.sky_filter["active"] and not progress.sky_filter["probes"]:
            status("Sky filter inactive")
    if stats:
        tracked = stats["tracked_frames"]
        count = f"{tracked:,}"
        if capture.frames and capture.rate and options.fps >= capture.rate and tracked <= capture.frames:
            report["tracked_percent"] = round(100 * tracked / capture.frames, 2)
            count += f" / {capture.frames:,} ({report['tracked_percent']:.1f}%)"
        status(f"Tracked frames · {count} · {stats['keyframes']:,} KF · "
               f"{stats['map_points']:,} pts · {stats['rmse_px']:.2f} px RMSE")
    if capture.clips > 1:
        title = "Some clips have no exported views" if report["missing_clip_indices"] else "Clips with views"
        status(f"{title} · {report['exported_clips']} / {capture.clips}")
    groups = f" · {report['exported_groups']:,} groups" if capture.panorama else ""
    status(f"Exported views · {report['views']:,}{groups} · SLAM {seconds:.1f}s")
    summary = dict(settings=asdict(options), start=capture.start, source_fps=capture.rate or None,
                   input_frames=capture.frames or None,
                   media_seconds=round(media_seconds, 3) if media_seconds is not None else None,
                   clips=capture.clips, slam_export_seconds=round(seconds, 3), **stats, **report)
    (job / "slam.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return result
