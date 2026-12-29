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
from worker.native_refine import COLMAP_NEEDED, colmap_version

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
COLMAP_CUDA = 12, 9  # The oldest CUDA version with a conda-forge build of COLMAP 4.1.1.
VC_RUNTIME = "https://aka.ms/vc14/vc_redist.x64.exe"
# The plugin reads these. Each one replaces a part from this installer.
OVERRIDES = ("CAPTURE_BRIDGE_PYTHON", "CAPTURE_BRIDGE_COLMAP", "CAPTURE_BRIDGE_REFINE", "CAPTURE_BRIDGE_WEIGHTS")


class SetupError(Exception):
    """A step the user can fix. The message says how."""


def run(*command, quiet=False, explain=False, **variables):
    """Run a command and return whether it succeeded. With explain, print the end of its output if it failed."""
    output = subprocess.PIPE if explain else subprocess.DEVNULL if quiet else None
    try:
        result = subprocess.run([str(part) for part in command], stdout=output,
                                stderr=subprocess.STDOUT if explain else output, env={**os.environ, **variables})
    except OSError as error:
        if explain:
            print(f"  {error}", flush=True)
        return False
    if explain and result.returncode:
        lines = [line for line in result.stdout.decode(errors="replace").splitlines() if line.strip()]
        print("\n".join("  " + line for line in lines[-8:]), flush=True)
    return result.returncode == 0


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
    # Some tools create environments without pip. Add it instead of replacing the packages.
    # ensurepip also succeeds without a repair if damaged pip files are still listed as installed.
    if run(python, "-c", "import sys; sys.exit(sys.version_info[:2] != (3, 12))", quiet=True) and run(
            python, "-m", "ensurepip", quiet=True) and run(python, "-m", "pip", "--version", quiet=True):
        return python
    if folder.exists():  # An interrupted setup, or an environment for another Python.
        backup = next(path for path in (folder.with_name(f"venv-old-{n}") for n in range(1, 1000)) if not path.exists())
        folder.rename(backup)
        print(f"  The previous environment is damaged or uses another Python. It was moved to {backup}", flush=True)
    if not run(sys.executable, "-m", "venv", folder):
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
    return colmap_version(command) >= COLMAP_NEEDED


def cuda_version():
    """CUDA version of the NVIDIA driver on Linux as two numbers, or None."""
    try:
        version = c_int()
        if CDLL("libcuda.so.1").cuDriverGetVersion(byref(version)) == 0:
            return version.value // 1000, version.value % 1000 // 10
    except (OSError, AttributeError):
        pass
    return None


def colmap():
    folder = SHARE / "colmap"
    command = folder / ("bin/colmap.exe" if WINDOWS else "bin/colmap")
    if colmap_works(command):
        return command
    # The plugin prefers this folder, so a copy that does not start must not stay behind.
    shutil.rmtree(folder, ignore_errors=True)
    existing = shutil.which("colmap")
    if existing and colmap_works(existing):
        print(f"  Using {existing}. If the panel does not find it, start Studio from this terminal "
              "or set CAPTURE_BRIDGE_COLMAP to this path.", flush=True)
        return existing
    if platform.machine().lower() not in ("x86_64", "amd64"):
        raise SetupError("Install COLMAP 4 for this processor and put it on PATH. https://colmap.github.io/install.html")
    try:
        build = install_colmap(folder, command)
    finally:
        if not colmap_works(command):
            shutil.rmtree(folder, ignore_errors=True)
    if not build:
        raise SetupError("COLMAP did not start. " + (
            f"Install the Microsoft Visual C++ Redistributable, then try again. {VC_RUNTIME}" if WINDOWS else
            "The reason is above. You can also install COLMAP 4 yourself and put it on PATH. "
            "https://colmap.github.io/install.html"))
    print(f"  Installed the {build} build", flush=True)
    return command


def install_colmap(folder, command):
    """Returns the build that starts, or an empty string."""
    with tempfile.TemporaryDirectory(dir=SHARE, prefix="setup-") as scratch:
        scratch = Path(scratch)
        if WINDOWS:
            fetch(*COLMAP_WINDOWS, scratch / "colmap.zip")
            with ZipFile(scratch / "colmap.zip") as archive:
                archive.extractall(folder)
            return "CPU" if colmap_works(command) else ""
        tool = scratch / "micromamba"
        fetch(*MICROMAMBA, tool)
        tool.chmod(0o755)
        print("  Installing the conda-forge packages, about 2 GB", flush=True)
        # The CUDA build needs a recent NVIDIA driver. The CPU build runs everywhere.
        cuda = cuda_version()
        builds = [("CPU", "")]
        if cuda and cuda >= COLMAP_CUDA:
            builds.insert(0, ("CUDA", "{}.{}".format(*cuda)))
        elif cuda:
            print("  This NVIDIA driver supports CUDA {}.{}. The CUDA build needs {}.{}, so this installs the CPU "
                  "build.".format(*cuda, *COLMAP_CUDA), flush=True)
        for build, driver in builds:
            # The COLMAP package does not list OpenImageIO, which it needs to start.
            # Its -q option would also hide the reason for a failure.
            if run(tool, "create", "--no-rc", "-y", "-r", scratch / "root", "-p", folder,
                   "--override-channels", "-c", "conda-forge", f"colmap=4.1.1={build.lower()}*", "openimageio=3.1",
                   explain=True, CONDA_OVERRIDE_CUDA=driver) and (
                       colmap_works(command) or run(command, "-h", explain=True) and colmap_works(command)):
                return build
            print(f"  The {build} build did not install or start.", flush=True)
            shutil.rmtree(folder, ignore_errors=True)
    return ""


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


def usable(variable, value, model):
    """Whether the plugin can use the part a variable points to. The model is None without one."""
    path = Path(value).expanduser()
    if variable == "CAPTURE_BRIDGE_WEIGHTS":
        return model is None or (path / model / MODELS[model][2]).is_file()
    if variable == "CAPTURE_BRIDGE_COLMAP":
        return colmap_works(path)
    return bool(shutil.which(str(path)))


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
    overrides = {variable: os.environ[variable] for variable in OVERRIDES if os.environ.get(variable)}
    for variable, value in overrides.items():
        print(f"Note: {variable} is set to {value}. The plugin uses that instead of the part installed here.")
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
        except OSError as error:  # Mostly a full disk or missing access.
            problems.append((title, f"{error}. Check the disk space and access to {SHARE}"))
    for variable, value in overrides.items():
        if not usable(variable, value, None if options.slam_only else options.model):
            problems.append((variable, f"The plugin cannot use {value}. Correct this environment variable or remove it."))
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
