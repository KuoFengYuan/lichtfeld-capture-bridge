# SPDX-License-Identifier: GPL-3.0-or-later
"""Translate FFmpeg records and Studio's carriage-return progress bar into panel events."""

from collections import deque
import re
import time


class _Lines:
    def __init__(self, status):
        self.status = status
        self.pending = b""
        self.started = time.monotonic()

    def __call__(self, chunk, *, final=False):
        rows = re.split(rb"[\r\n]", self.pending + chunk)
        self.pending = b"" if final else rows.pop()[-4096:]
        for row in rows:
            if row:
                self.line(row.decode("utf-8", "replace"))


class EncodingProgress(_Lines):
    def __init__(self, status, expected):
        super().__init__(status)
        self.expected = expected
        self.samples = deque(maxlen=12)
        self.status("Preparing video")

    def line(self, line):
        if not (match := re.fullmatch(r"frame=\s*(\d+)", line)):
            return
        frames = int(match[1])
        if frames:
            self.samples.append((time.monotonic(), frames))
        total = self.expected
        detail = f"{min(100, int(100 * frames / total))}% · {frames} / {total}" if total else str(frames)
        # Exclude decoder warm-up. A startup average on a long recording can
        # overstate the time left by an order of magnitude.
        if len(self.samples) >= 3:
            elapsed = self.samples[-1][0] - self.samples[0][0]
            count = frames - self.samples[0][1]
            if elapsed >= 0.8 and count > 0:
                fps = count / elapsed
                detail += f" · {fps:.1f} fps"
                if total > frames:
                    detail += f" · ETA {round((total - frames) / fps)}s"
        self.status(f"Preparing video · {detail}")


class SlamProgress(_Lines):
    STAGES = {
        "Opening capture": "Opening capture", "Calibrating": "Calibrating",
        "Initializing": "Initializing", "Tracking": "SLAM tracking",
        "Refining": "Refining map", "Loop closure": "Loop closure",
        "Colorizing": "Colorizing", "Exporting COLMAP": "Exporting COLMAP dataset",
    }

    def __init__(self, status):
        super().__init__(status)
        self.summary = {}
        self.sky_filter = None

    def line(self, line):
        # The host can append a diagnostic to a progress row before the next CR.
        sky = re.search(r"SLAM sky filter: ignore_sky=\w+, active=(on|off), mode=(\w+), "
                        r"probes=(\d+), sky_masked_keypoints=(\d+)", line)
        if sky:
            self.sky_filter = dict(active=sky[1] == "on", mode=sky[2],
                                   probes=int(sky[3]), masked_keypoints=int(sky[4]))
        summary = re.search(r"SLAM finished: (\d+) tracked frames, (\d+) keyframes, "
                            r"(\d+) map points, ([\d.]+) px RMSE", line)
        if summary:
            frames, keys, points, error = summary.groups()
            self.summary = dict(tracked_frames=int(frames), keyframes=int(keys),
                                map_points=int(points), rmse_px=float(error))
        match = re.search(r"SLAM \[[^\]]+\]\s*(\d+)%\s*\[[^\]]*?<([^\]]+)\]\s*([A-Za-z ]+)", line)
        if not match:
            return
        percent, eta, name = match.groups()
        title = self.STAGES.get(name.strip())
        if not title:
            return
        detail = f"{percent}%"
        if name.strip() == "Tracking":
            # CLI counts can be rounded to thousands. Display a rate estimate only.
            count = re.search(r"Tracking \| ([\d.]+)([kM]?)f (\S+)kf (\S+) pts", line)
            elapsed = time.monotonic() - self.started
            if count:
                tracked = float(count[1]) * {"": 1, "k": 1000, "M": 1000000}[count[2]]
                if elapsed > 0.5 and tracked:
                    detail += f" · ≈{tracked / elapsed:.1f} fps"
                detail += f" · {count[3]} KF · {count[4]} pts"
        if eta and re.search(r"[1-9]", eta):
            detail += f" · ETA {eta}"
        self.status(f"{title} · {detail}")
