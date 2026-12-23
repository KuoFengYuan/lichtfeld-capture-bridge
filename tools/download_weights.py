# SPDX-License-Identifier: GPL-3.0-or-later
"""Download the two authorized model checkpoints into an ignored local directory."""

import argparse
from pathlib import Path
import sys

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
from worker.checkpoints import MODELS, verify

ROOT = PROJECT / "weights"


class CheckpointError(ValueError):
    """A local validation failure safe to display."""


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
