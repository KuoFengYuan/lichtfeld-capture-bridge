# Installation and input guide

English · [繁體中文](setup.zh-TW.md) · [Home](../README.md)

## Install

1. Close [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio/commit/2de8f4f491dd0d5a62128e94d253afb7f649adc9) before updating. Use a build with plugin API v1, panels and capabilities.
2. [Download the v0.2.1 plugin ZIP](https://github.com/KuoFengYuan/lichtfeld-capture-bridge/releases/download/v0.2.1/lichtfeld_capture_bridge.zip) or build `dist/lichtfeld_capture_bridge.zip` from source. Extract the ZIP into the plugins folder below, keeping `lichtfeld_capture_bridge/pyproject.toml` directly under it.

| System | Optional source build | Plugins folder |
| --- | --- | --- |
| Linux | `python3 package_plugin.py` | `~/.lichtfeld/plugins/` |
| Windows | `py package_plugin.py` | `%USERPROFILE%\.lichtfeld\plugins` |

3. Load **Capture Bridge** in **Plugin Marketplace**. See the [panel guide](../README.md#panel-guide) and check the [model terms](../THIRD_PARTY_NOTICES.md).

## Local models

Use a Python 3.12 terminal with Git and CUDA. Skip this step if the worker is already installed.

**Linux**

```bash
python3.12 -m venv ~/.local/share/lichtfeld-capture-bridge/venv
source ~/.local/share/lichtfeld-capture-bridge/venv/bin/activate
```

**Windows PowerShell**

```powershell
$venv = Join-Path $HOME '.local/share/lichtfeld-capture-bridge/venv'
python -m venv $venv
& "$venv\Scripts\Activate.ps1"
```

**Both systems** · Install [PyTorch](https://pytorch.org/get-started/locally/) for CUDA 12.8 and the shared packages. Of the last two commands, run only those for your chosen models.

```text
python -m pip install torch==2.9.1 --index-url https://download.pytorch.org/whl/cu128
python -m pip install 'numpy<2' 'scipy<1.16' 'opencv-python-headless<4.12' pillow einops safetensors 'huggingface_hub>=1.0'
python -m pip install --no-deps git+https://github.com/facebookresearch/loopmap.git@551a64e4ec9ec6f1b6e22516589888ed719cee05
python -m pip install --no-deps git+https://github.com/facebookresearch/vggt-omega.git@48b23c8ce72c9a8fcf987f0d7f43d8e4870759f6
```

For another environment, set `CAPTURE_BRIDGE_PYTHON` to its absolute Python executable path before starting Studio.

### Local checkpoints

Request access to [LoopMap](https://huggingface.co/facebook/loopmap) and [VGGT-Omega](https://huggingface.co/facebook/VGGT-Omega) separately. From the checkout, use your [Hugging Face Hub](https://github.com/huggingface/huggingface_hub) login after approval.

| Official file | Checkout path |
| --- | --- |
| [LoopMap](https://huggingface.co/facebook/loopmap/blob/62fda9617533dc0da792a8ac0062b5fb86dfd051/model.safetensors) | `weights/loopmap/model.safetensors` |
| [VGGT-Omega](https://huggingface.co/facebook/VGGT-Omega/blob/1041e80fc0e911235d3426b0a3d9a81075111a53/vggt_omega_1b_512.pt) | `weights/vggt-omega/vggt_omega_1b_512.pt` |

```text
hf auth login
python tools/download_weights.py --model loopmap
```

Choose the file under **Checkpoint** or set the variable below and launch Studio from that shell. Use `--model vggt-omega` for Omega. `download_weights.py` and the plugin [verify the weights](../worker/checkpoints.py).

- Linux · `export CAPTURE_BRIDGE_WEIGHTS="$PWD/weights"`
- PowerShell · `$env:CAPTURE_BRIDGE_WEIGHTS = Join-Path $PWD 'weights'`

### Install COLMAP

**Enhancement → Pose refinement** requires the COLMAP 4.x command-line tools. A CPU build works. Skip this step for LoopMap alone or an existing dataset. Native refinement does not require PyCOLMAP.

For GPU acceleration, put a CUDA build first on `PATH` and check that `colmap -h` reports `with CUDA`. The CPU installation examples below remain supported. The native adapter requests CUDA for SIFT extraction, matching and bundle adjustment (BA). COLMAP may select CPU for BA depending on model size and Ceres support. The panel shows the requested device and any retry. On recognized GPU failures, the adapter keeps the failed log under `refined/work/*.gpu.log`, retries that stage on CPU and uses CPU for the rest of the job. Set `CAPTURE_BRIDGE_REFINE_DEVICE=cpu` before launching Studio to reproduce CPU runs. The default is `auto`.

**Windows x64**

1. Download `colmap-x64-windows-nocuda.zip` from [COLMAP 4.1.1](https://github.com/colmap/colmap/releases/tag/4.1.1) and extract the entire archive.
2. In **Environment Variables → User variables → Path → Edit → New**, add the `bin` folder containing `colmap.exe`.
3. Open a new PowerShell window. Run `where.exe colmap` and `colmap -h`. Verify the path and version, then restart Studio.

**Linux x86-64 ([Conda](https://anaconda.org/conda-forge/colmap))**

```bash
conda create -n capture-colmap --override-channels -c conda-forge 'colmap=4.1.1=cpu*'
conda activate capture-colmap
command -v colmap
colmap -h
```

Activate `capture-colmap` before each session and launch Studio from that terminal. If you still see 3.x, check your `PATH` order. [Other installation methods](https://colmap.github.io/install.html)

<details>
<summary>Alternative · Build COLMAP 4.1.1 from GitHub</summary>

Start in an empty folder. Run the block for your OS to build [COLMAP 4.1.1](https://github.com/colmap/colmap/tree/4.1.1) without CUDA. LoopMap still needs CUDA. [Build instructions](https://github.com/colmap/colmap/blob/4.1.1/doc/install.rst)

Git downloads the source. vcpkg (Windows) or apt (Ubuntu) installs dependencies. CMake configures the build and Ninja runs the compiler.

**Windows x64** · Install Visual Studio 2022 with Desktop development with C++, Git, CMake and Ninja. Open x64 Developer PowerShell. [Windows build](https://github.com/colmap/colmap/blob/4.1.1/.github/workflows/build-windows.yml)

```powershell
git clone --depth 1 --branch 4.1.1 https://github.com/colmap/colmap.git colmap-src
git clone https://github.com/microsoft/vcpkg.git
.\vcpkg\bootstrap-vcpkg.bat
cmake -S colmap-src -B build -G Ninja -DCMAKE_BUILD_TYPE=Release `
  "-DCMAKE_TOOLCHAIN_FILE=$PWD/vcpkg/scripts/buildsystems/vcpkg.cmake" `
  -DVCPKG_TARGET_TRIPLET=x64-windows-release -DCUDA_ENABLED=OFF -DONNX_ENABLED=OFF `
  "-DCMAKE_INSTALL_PREFIX=$PWD/colmap-cli"
cmake --build build --target install --parallel 4
Copy-Item .\build\vcpkg_installed\x64-windows-release\bin\*.dll .\colmap-cli\bin\
$env:Path = "$PWD\colmap-cli\bin;$env:Path"
where.exe colmap
colmap -h
```

**Linux · Ubuntu 24.04 x86-64**

```bash
sudo apt-get update
sudo apt-get install git cmake ninja-build build-essential libboost-program-options-dev \
  libboost-graph-dev libboost-system-dev libeigen3-dev libopenimageio-dev openimageio-tools \
  libmetis-dev libgoogle-glog-dev libsqlite3-dev libglew-dev libceres-dev libsuitesparse-dev \
  libunwind-dev libmkl-full-dev
sudo mkdir -p /usr/include/opencv4
git clone --depth 1 --branch 4.1.1 https://github.com/colmap/colmap.git colmap-src
cmake -S colmap-src -B build -G Ninja -DCMAKE_BUILD_TYPE=Release -DBLA_VENDOR=Intel10_64lp \
  -DCUDA_ENABLED=OFF -DGUI_ENABLED=OFF -DONNX_ENABLED=OFF -DCGAL_ENABLED=OFF -DDOWNLOAD_ENABLED=OFF \
  -DCMAKE_INSTALL_PREFIX="$PWD/colmap-cli"
cmake --build build --target install --parallel 4
export PATH="$PWD/colmap-cli/bin:$PATH"
command -v colmap
colmap -h
```

Confirm that the first path points to `colmap-cli/bin` and the version is 4.1.1. Launch Studio from this terminal. For future sessions, add that folder to your user `PATH`.

</details>

### Pose refinement

[Install or build COLMAP](setup.md#install-colmap) first. Use at least three overlapping views from one lens. Run the commands below from the [prior-pose-refine b4529a7](https://github.com/KuoFengYuan/prior-pose-refine/tree/b4529a7ef6870d70ff111ccb4b1462b659343f3c) checkout.

**Linux**

```bash
dest="$HOME/.local/share/lichtfeld-capture-bridge/prior-pose-refine"
mkdir -p "$dest"
cp prior_pose_refine.py LICENSE "$dest/"
```

**Windows PowerShell**

```powershell
$dest = Join-Path $HOME '.local/share/lichtfeld-capture-bridge/prior-pose-refine'
New-Item -ItemType Directory -Path $dest -Force
Copy-Item -LiteralPath .\prior_pose_refine.py, .\LICENSE -Destination $dest
```

Leave `CAPTURE_BRIDGE_REFINE` unset. Choose **Enhancement → Pose refinement**. Enable **Undistort** in Studio before training. See `refined/work/` for pair counts and timings.

<details>
<summary>What runs during pose refinement?</summary>

Capture Bridge runs these [COLMAP commands](https://colmap.github.io/cli.html) automatically.

| Command | Purpose |
| --- | --- |
| `model_converter` | Converts the initial cameras and points to a binary model. |
| `feature_extractor`, `matches_importer` | Finds distinctive features and matches them across selected image pairs. |
| `point_triangulator`, `bundle_adjuster` | Reconstructs 3D points and adjusts cameras and points to reduce reprojection error. The bridge repeats this three times. |
| `model_aligner` | Aligns the refined model with the original camera positions. |
| `model_analyzer` | Reports how many images remain registered after the helper merges the point clouds. |

</details>

## Select a range

- **Photos** · Number files in capture order. The default **All** uses all supported files directly in the selected folder. Consecutive views need visible overlap.
- **Video** · Choose **Start (s)** and **Sample FPS**. **All** samples through the end of the file at the requested rate or the source rate, whichever is lower. For example, 10 minutes at 2 fps from the beginning gives about 1,200 samples.
- **Short runs** · For either local model, open **Advanced → Frame Limit → Custom** and enter **Max frames**. Values of 2 and above are accepted. This keeps the first N eligible views. Choose **All** again for the full sequence. The panel remembers separate choices for each model and input type.
- **GPU memory** · Both models adjust batch size automatically. If an inference batch runs out of VRAM the worker retries with smaller batches. The model and the smallest batch must still fit.
- **MAX2** · Select **360 video → LoopMap → Avoid MAX2 seams**. Start at 1 s with 1 fps and a limit of 12 groups for up to 96 views.
- **During reconstruction** · Watch the batch, stage and elapsed time. Click **Cancel reconstruction** to stop. See `model.log` for details.

For long sequences, choose a workspace with enough free space for sampled frames, temporary arrays, cached predictions and final images and depth maps. Processing time and disk use grow with the sequence. A low sampling rate or abrupt cuts can leave too little overlap to align the sections.

To reuse completed batches after a cancellation, run reconstruction again in the **same workspace** with the same model and inputs. The worker can reuse matching predictions in `.capture-bridge-cache/`. It still prepares inputs, loads the model and repeats alignment and export. Different batch boundaries can require new predictions. The cache contains private scene geometry and persists across runs. To reclaim space, remove only this cache folder while no job is using that workspace.

## Inputs

| Source | Requirements |
| --- | --- |
| Photos | At least two overlapping images taken from different positions. Use a consistent lens and number in capture order. JPEG tested. |
| Video | Single-track MP4, MOV, MKV or AVI. H.264 MP4 tested. Use **Track video in Studio Capture** for native playback tracking. Studio manages this separate session and may download depth weights. |
| 360 photos | Upright stitched 2:1 images in numeric order. Studio SLAM needs one extension and uses a video intermediate. |
| 360 video | Upright stitched 2:1 video. Inspect the seam and confirm projection manually. |
| GoPro MAX2 | Select **360 video** and a compatible dual-track `.360`. Set **Start (s)** for either local model. Studio SLAM and custom providers start at the beginning. |
| Insta360 X5 / X6 | Experimental `.insv` with calibration and companion files in place, **Studio SLAM** only. For model inference export a stitched MP4. |
| COLMAP dataset | Select a root with `images/` and nonempty cameras, images and points3D tables in `sparse/0/` or `sparse/`, all text or all binary. |

### Project layout

**Reconstruct** writes a new run beside the selected file or folder. Choose **Custom workspace** for a different drive or read-only source. Keep datasets with their projects. Each import receives a fresh training directory.

```text
flight.mp4
flight.mp4.lichtfeld/
  <date>-<time>-<id>/
    dataset/                # images/, sparse/0/, depths/ …
    sample/                 # video
    request.json
    model.log
    enhancement.log         # optional
    prior/ → refined/dataset/  # prior-pose-refine
    roma.json + supplemented/  # RoMa
    training-<id>/
      flight.mp4-<run>.licht
```

This example uses a local model with at most one enhancement. Studio lists the new `.licht` in Projects. Existing search filters may hide it. Studio opens the result only if the same empty project is still available. Otherwise save your work, open an empty project and click **Import dataset**. **Check dataset** stays manual. Only **Start training** launches training. Failed or cancelled runs may retain diagnostics. Keep run folders private. The request file includes local paths.

### Enhancements

Keep **Off** for a preview. [Pose refinement](setup.md#pose-refinement) merges the original and SfM points.

For RoMa or the external script only, install [PyCOLMAP](https://github.com/colmap/colmap/tree/4.1.1) with `python -m pip install pycolmap==4.1.1` in the model environment.

- **External refinement** · Set `CAPTURE_BRIDGE_REFINE` to override the native helper. Without the helper, the bridge looks for [prior-pose-refine](https://github.com/KuoFengYuan/prior-pose-refine/tree/b4529a7ef6870d70ff111ccb4b1462b659343f3c#2-setup) on PATH. That script needs Bash 5+ and CUDA-enabled COLMAP 4.x.

- **RoMa v2 seeds** adds geometrically checked points without changing poses. Install the optional matcher below. `roma.json` records the support counts. Studio opens `supplemented/` if points pass, otherwise the original dataset. Inspect `enhancement.log` if processing fails. The original `dataset/` remains usable.

```bash
python -m pip install torchvision==0.24.1 rich tqdm
python -m pip install --no-deps git+https://github.com/Parskatt/RoMaV2.git@6017158bfc3072fd4c5e16a0f67c34a7918375a4
mkdir -p weights/roma
curl -fL https://github.com/Parskatt/RoMaV2/releases/download/weights/romav2.pt -o weights/roma/romav2.pt
export CAPTURE_BRIDGE_WEIGHTS="$PWD/weights"
hub=$(python -c 'import torch; print(torch.hub.get_dir())')
rev=adc254450203739c8149213a7a69d8d905b4fcfa
git clone https://github.com/facebookresearch/dinov3.git "$hub/facebookresearch_dinov3_$rev"
git -C "$hub/facebookresearch_dinov3_$rev" checkout --detach "$rev"
```
Skip the clone if the matching DINOv3 cache already exists. Review the [model notices](../THIRD_PARTY_NOTICES.md) first.

## Media tools

Studio SLAM needs `--slam`, `--slam-no-dense` and `--slam-equirectangular`.

Use `ffprobe` for video inspection and panorama checks. For video sampling install FFmpeg. For Studio SLAM panorama sequences install `ffmpeg` with the image sequence reader, scaling and libx264. Override paths with `CAPTURE_BRIDGE_FFPROBE`, `CAPTURE_BRIDGE_FFMPEG` or `CAPTURE_BRIDGE_STUDIO`. Linux detects the running Studio executable.

MAX2 also requires Vulkan. Check that `ffmpeg -hide_banner -h filter=v360_vulkan` lists `gopromax` and `overlap`. You can place a projection-only build at `~/.local/share/lichtfeld-capture-bridge/ffmpeg` and keep the encoder on PATH. An explicit FFmpeg override must support both stages. If a vendor format fails, export a full stitched 2:1 MP4 from GoPro Player or Insta360 Studio.

## Development

From the checkout, run `python3 -m unittest discover -s tests -v` for unit tests and `python3 tools/check_project.py` to check both languages and the ZIP. Generate an 80-image sequence and a four-second H.264 clip locally with `python3 tests/make_fixture.py`. This requires [NumPy](https://github.com/numpy/numpy/blob/main/LICENSE.txt), [Pillow](https://github.com/python-pillow/Pillow/blob/main/LICENSE) and FFmpeg with libx264. The script refuses to overwrite `test-data/local/synthetic/`. Use `runs/` for private results. Never commit or publish test data.
