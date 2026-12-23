# SPDX-License-Identifier: GPL-3.0-or-later
"""Files and LFS object metadata from the official Hugging Face revisions in docs/setup.md."""

from hashlib import sha256

MODELS = {
    "loopmap": ("facebook/loopmap", "62fda9617533dc0da792a8ac0062b5fb86dfd051",
                "model.safetensors", 4584798212,
                "7ac34169981e2846142595f1a4080a22134b68b6a9e8f41e391d103ed3621e57"),
    "vggt-omega": ("facebook/VGGT-Omega", "1041e80fc0e911235d3426b0a3d9a81075111a53",
                   "vggt_omega_1b_512.pt", 4576706117,
                   "c02da418b18bb01d0392598d3f6147366bcde1bb70fd08a5e3bf7925b0667934"),
}


def verify(path, size, expected, cancel=None):
    if path.is_symlink() or not path.is_file() or path.stat().st_size != size:
        return False
    digest = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            if cancel is not None and cancel.is_set():
                raise InterruptedError("Cancelled")
            digest.update(chunk)
    return digest.hexdigest() == expected
