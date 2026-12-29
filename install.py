# SPDX-License-Identifier: GPL-3.0-or-later
"""Install what Capture Bridge runs outside Studio: LoopMap, COLMAP and pose refinement.

Run it with Python 3.12. Run it again at any time to finish or repair an installation.
"""

import argparse
from ctypes import CDLL, byref, c_int
from hashlib import sha256
from importlib.util import find_spec
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.request import urlopen
from zipfile import ZipFile

sys.dont_write_bytecode = True  # Keep the plugin folder unchanged.
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from worker.checkpoints import MODELS, verify

SHARE = Path.home() / ".local/share/lichtfeld-capture-bridge"
WINDOWS = os.name == "nt"
TORCH = ("torch==2.9.1", "--index-url", "https://download.pytorch.org/whl/cu128")
REFINE_PACKAGES = ("numpy<2", "scipy<1.16", "opencv-python-headless<4.12", "pillow", "pycolmap==4.1.1")
MODEL_PACKAGES = ("einops", "safetensors", "huggingface_hub>=1.0")
MODEL_CODE = {
    "loopmap": ("facebookresearch/loopmap", "551a64e4ec9ec6f1b6e22516589888ed719cee05"),
    "vggt-omega": ("facebookresearch/vggt-omega", "48b23c8ce72c9a8fcf987f0d7f43d8e4870759f6"),
}
HELPER = "https://raw.githubusercontent.com/KuoFengYuan/prior-pose-refine/b4529a7ef6870d70ff111ccb4b1462b659343f3c/"
HELPER_SHA = "a3b701d831d16b164864ac4b408a3cc190d4121e353f1c66e0e6394801c3ed08"
COLMAP_WINDOWS = ("https://github.com/colmap/colmap/releases/download/4.1.1/colmap-x64-windows-nocuda.zip",
                  "faf1247d2ec90933aa8bd003709790abf0211cdc132cceec4c831718f2e0895a")
# Installs the conda-forge package into one folder, without a Conda installation or shell changes.
MICROMAMBA = ("https://github.com/mamba-org/micromamba-releases/releases/download/2.10.0-1/micromamba-linux-64",
              "73ffc9f5294c552c6abf3c647a014e3076a19e6dccd01286302e923a1cba9d1d")


class SetupError(Exception):
    """A step the user can fix. The message says how."""


def run(*command, quiet=False, **variables):
    """Run a command and return whether it succeeded."""
    output = subprocess.DEVNULL if quiet else None
    try:
        return subprocess.run([str(part) for part in command], stdout=output, stderr=output,
                              env={**os.environ, **variables}).returncode == 0
    except OSError:
        return False


def fetch(url, digest, target):
    """Download one pinned file. Keep it only when its SHA-256 matches."""
    print(f"  Downloading {url.rsplit('/', 1)[-1]}", flush=True)
    checksum = sha256()
    part = target.with_name(target.name + ".part")
    try:
        with urlopen(url, timeout=60) as source, part.open("wb") as out:
            while chunk := source.read(1 << 20):
                checksum.update(chunk)
                out.write(chunk)
        if checksum.hexdigest() != digest:
            raise SetupError(f"The download does not match its checksum. Try again later. {url}")
        part.replace(target)
    except OSError as error:
        raise SetupError(f"Download failed. Check the network and try again. {url}") from error
    finally:
        part.unlink(missing_ok=True)


def environment():
    """Create the environment the plugin looks for. Returns its Python."""
    folder = SHARE / "venv"
    python = folder / ("Scripts/python.exe" if WINDOWS else "bin/python")
    if run(python, "-m", "pip", "--version", quiet=True):
        return python
    if not find_spec("ensurepip"):  # Ubuntu ships it in a separate package.
        raise SetupError("Run: sudo apt install python3.12-venv")
    # Without a working pip the folder is a leftover, possibly from another Python.
    if not run(sys.executable, "-m", "venv", "--clear", folder):
        raise SetupError(f"Could not create the Python environment. Check the disk space and access to {folder}")
    return python


def pip(python, *packages):
    if not run(python, "-m", "pip", "install", "--disable-pip-version-check", *packages):
        raise SetupError("A Python package failed to install. Check the network and disk space, then try again.")


def model_code(python, model):
    repository, commit = MODEL_CODE[model]
    installed = ("import importlib.metadata as m, sys; "
                 "sys.exit(sys.argv[2] not in (m.distribution(sys.argv[1]).read_text('direct_url.json') or ''))")
    if not run(python, "-c", installed, model, commit, quiet=True):
        pip(python, "--no-deps", f"https://github.com/{repository}/archive/{commit}.zip")


def colmap_works(command):
    """Pose refinement needs COLMAP 4. Ubuntu packages an older version."""
    try:
        text = subprocess.run([str(command), "-h"], capture_output=True, timeout=60).stdout.decode(errors="replace")
    except (OSError, subprocess.TimeoutExpired):
        return False
    version = re.search(r"COLMAP (\d+)\.", text)
    return bool(version) and int(version[1]) >= 4


def cuda_version():
    """CUDA version of the NVIDIA driver on Linux, or an empty string."""
    try:
        version = c_int()
        if CDLL("libcuda.so.1").cuDriverGetVersion(byref(version)) == 0:
            return f"{version.value // 1000}.{version.value % 1000 // 10}"
    except (OSError, AttributeError):
        pass
    return ""


def colmap():
    folder = SHARE / "colmap"
    command = folder / ("bin/colmap.exe" if WINDOWS else "bin/colmap")
    if colmap_works(command):
        return command
    existing = shutil.which("colmap")
    if existing and colmap_works(existing):
        return existing
    if platform.machine().lower() not in ("x86_64", "amd64"):
        raise SetupError("Install COLMAP 4 for this processor and put it on PATH. https://colmap.github.io/install.html")
    with tempfile.TemporaryDirectory(dir=SHARE, prefix="setup-") as scratch:
        scratch = Path(scratch)
        shutil.rmtree(folder, ignore_errors=True)  # Left by an interrupted setup.
        if WINDOWS:
            fetch(*COLMAP_WINDOWS, scratch / "colmap.zip")
            with ZipFile(scratch / "colmap.zip") as archive:
                archive.extractall(folder)
        else:
            tool = scratch / "micromamba"
            fetch(*MICROMAMBA, tool)
            tool.chmod(0o755)
            print("  Installing the conda-forge packages, about 2 GB", flush=True)
            # The CUDA build needs a recent NVIDIA driver. The CPU build runs everywhere.
            cuda = cuda_version()
            for build, driver in (("cuda*", cuda), ("cpu*", "")) if cuda else (("cpu*", ""),):
                # The COLMAP package does not list OpenImageIO, which it needs to start.
                if run(tool, "create", "--no-rc", "-y", "-q", "-r", scratch / "root", "-p", folder,
                       "--override-channels", "-c", "conda-forge", f"colmap=4.1.1={build}", "openimageio=3.1",
                       quiet=True, CONDA_OVERRIDE_CUDA=driver) and colmap_works(command):
                    break
                shutil.rmtree(folder, ignore_errors=True)
    if not colmap_works(command):
        raise SetupError("COLMAP did not start. Install COLMAP 4 and put it on PATH. https://colmap.github.io/install.html")
    return command


def helper():
    folder = SHARE / "prior-pose-refine"
    script = folder / "prior_pose_refine.py"
    if script.is_file() and ((folder / ".git").exists() or sha256(script.read_bytes()).hexdigest() == HELPER_SHA):
        return  # Keep a Git checkout the user manages.
    folder.mkdir(exist_ok=True)
    fetch(HELPER + script.name, HELPER_SHA, script)


def weights(python, model):
    repository, revision, filename, size, digest = MODELS[model]
    folder = SHARE / "weights" / model
    for path in (ROOT / "weights" / model / filename, folder / filename):
        if verify(path, size, digest):
            return
    page = f"https://huggingface.co/{repository}"
    hf = python.with_name("hf.exe" if WINDOWS else "hf")
    print(f"  The weights are for noncommercial research. Request access first: {page}", flush=True)
    if not run(hf, "auth", "whoami", quiet=True) and not (sys.stdin.isatty() and run(hf, "auth", "login")):
        raise SetupError("Sign in to Hugging Face to download the weights, then run this command again.")
    if not run(hf, "download", repository, filename, "--revision", revision, "--local-dir", folder):
        raise SetupError(f"The weights were not downloaded. Once your access is approved, run this command again. {page}")
    if not verify(folder / filename, size, digest):
        raise SetupError(f"The weights file is incomplete or changed. Delete it and try again. {folder / filename}")


def media_tools():
    if not all(shutil.which(name) for name in ("ffmpeg", "ffprobe")):
        command = "winget install Gyan.FFmpeg" if WINDOWS else "sudo apt install ffmpeg"
        raise SetupError(f"Needed for video and 360° media. Run: {command}")


def main(arguments=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", choices=MODELS, default="loopmap", help="model to install, LoopMap by default")
    parser.add_argument("--slam-only", action="store_true",
                        help="skip the models and weights, for Studio SLAM with pose refinement")
    options = parser.parse_args(arguments)
    if sys.version_info[:2] != (3, 12):
        parser.error("Use Python 3.12. " + ("winget install Python.Python.3.12" if WINDOWS
                                            else "sudo apt install python3.12-venv"))
    sys.stdout.reconfigure(errors="replace")
    SHARE.mkdir(parents=True, exist_ok=True)
    print(f"Installing into {SHARE}")
    name = "LoopMap" if options.model == "loopmap" else "VGGT-Omega"
    python = None

    def packages():
        nonlocal python
        python = environment()
        if not options.slam_only:
            print("  The first run downloads about 3 GB. This can take several minutes.", flush=True)
            pip(python, *TORCH)
        pip(python, *REFINE_PACKAGES, *(() if options.slam_only else MODEL_PACKAGES))
        if not options.slam_only:
            model_code(python, options.model)

    steps = [("Python packages", packages), ("COLMAP", colmap), ("prior-pose-refine", helper), ("FFmpeg", media_tools)]
    if not options.slam_only:
        steps.append((f"{name} weights", lambda: weights(python, options.model)))
    problems = []
    for number, (title, step) in enumerate(steps, 1):
        print(f"[{number}/{len(steps)}] {title}", flush=True)
        if title.endswith("weights") and problems and problems[0][0] == "Python packages":
            problems.append((title, "Needs the Python packages above."))
            continue
        try:
            step()
        except SetupError as error:
            problems.append((title, str(error)))
    print()
    for title, text in problems:
        print(f"Not ready: {title}. {text}")
    if problems:
        print("Run the same command again after fixing this. Finished parts are kept.")
    else:
        print("All set. Restart LichtFeld Studio and open Capture Bridge.")
    return bool(problems)


if __name__ == "__main__":
    raise SystemExit(main())
