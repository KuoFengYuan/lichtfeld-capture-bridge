# SPDX-License-Identifier: GPL-3.0-or-later
"""Render a short deterministic multi-depth translation with parallax."""

from pathlib import Path
import subprocess
import sys

import numpy as np
from PIL import Image


def create(root):
    photos = root / "photos"
    root.mkdir(parents=True, exist_ok=False)
    photos.mkdir()
    rng = np.random.default_rng(194)
    rng.integers(0, 256, (300, 660, 3), dtype=np.uint8)  # Preserve the original fixture's sequence.

    def texture(h, w):
        small = Image.fromarray(rng.integers(0, 256, (h // 4, w // 4, 3), dtype=np.uint8))
        return np.array(small.resize((w, h), Image.Resampling.BICUBIC))

    wall = texture(600, 1700)
    layers = [(1.7, 300, 80, 220, 180), (1.42, 750, 310, 250, 210),
              (2.1, 1150, 10, 180, 200), (2.45, 600, 230, 100, 230),
              (1.7, 1100, 120, 120, 100)]
    patches = [(speed, x, y, texture(h, w)) for speed, x, y, w, h in layers]
    for frame in range(80):
        offset = frame * 4
        image = wall[:540, offset:offset + 960].copy()
        for speed, x, y, patch in patches:
            left = x - round(speed * offset)
            start, end = max(0, left), min(960, left + patch.shape[1])
            if end > start:
                image[y:y + len(patch), start:end] = patch[:, start - left:end - left]
        Image.fromarray(image).save(photos / f"{frame:05}.jpg", quality=96)
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-framerate", "20", "-i",
                    str(photos / "%05d.jpg"), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-crf", "15", str(root / "clip.mp4")], check=True)


if __name__ == "__main__":
    base = Path(__file__).resolve().parents[1] / "test-data/local/synthetic"
    create(Path(sys.argv[1]) if len(sys.argv) > 1 else base)
