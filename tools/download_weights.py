# SPDX-License-Identifier: GPL-3.0-or-later
"""Download the two authorized Fast checkpoints into an ignored local directory."""

import argparse
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "weights"
# Official files pinned by FeedForward 1.3.0. See the matching links in docs/setup.md.
MODELS = {
    "loopmap": ("facebook/loopmap", "62fda9617533dc0da792a8ac0062b5fb86dfd051",
                "model.safetensors", 4584798212,
                "7ac34169981e2846142595f1a4080a22134b68b6a9e8f41e391d103ed3621e57"),
    "vggt-omega": ("facebook/VGGT-Omega", "1041e80fc0e911235d3426b0a3d9a81075111a53",
                   "vggt_omega_1b_512.pt", 4576706117,
                   "c02da418b18bb01d0392598d3f6147366bcde1bb70fd08a5e3bf7925b0667934"),
}


class CheckpointError(ValueError):
    """A local validation failure safe to display."""


def verify(path, size, expected):
    if path.is_symlink() or not path.is_file() or path.stat().st_size != size:
        return False
    digest = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest() == expected


def download(key, fetch):
    repo, revision, filename, size, expected = MODELS[key]
    folder = ROOT / key
    path = folder / filename
    if ROOT.is_symlink() or folder.is_symlink() or path.is_symlink():
        raise CheckpointError("Use a local weights folder without symbolic links.")
    if not path.exists():
        fetch(repo_id=repo, revision=revision, filename=filename, local_dir=folder,
              endpoint="https://huggingface.co", token=True)
    if not verify(path, size, expected):
        raise CheckpointError(f"Size or SHA-256 mismatch. Inspect {path} before retrying.")
    print(f"Verified {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=MODELS, help="Download just one model.")
    args = parser.parse_args()
    try:
        from huggingface_hub import hf_hub_download
        from huggingface_hub.errors import GatedRepoError, LocalTokenNotFoundError
    except ImportError:
        parser.error("Install huggingface_hub>=1.0 in your working environment.")
    failed = False
    for key in ([args.model] if args.model else MODELS):
        try:
            download(key, hf_hub_download)
        except LocalTokenNotFoundError:
            print("Sign in with hf auth login before downloading gated checkpoints.")
            return 1
        except GatedRepoError:
            print(f"Check your account's access at https://huggingface.co/{MODELS[key][0]}")
            failed = True
        except CheckpointError as error:
            print(f"{key}: {error}")
            failed = True
        except Exception as error:
            # Hub errors can contain private signed URLs.
            print(f"{key} failed ({type(error).__name__}). Check disk space, network and Hub access.")
            failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
