# Installation and input guide

English · [繁體中文](setup.zh-TW.md) · [Home](../README.md)

## Install

1. Close [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio/commit/1080732c83ed9340e41ace52ed75515011e94c49) before updating. Use a build with plugin API v1, panels and capabilities.
2. Build 0.3.0 from the [main source tree](https://github.com/KuoFengYuan/lichtfeld-capture-bridge/archive/refs/heads/main.zip). Extract `dist/lichtfeld_capture_bridge.zip` into the plugins folder below, keeping `lichtfeld_capture_bridge/pyproject.toml` directly under it. Preserve local settings and weights when updating.

| System | Build from source | Plugins folder |
| --- | --- | --- |
| Linux | `python3 package_plugin.py` | `~/.lichtfeld/plugins/` |
| Windows | `py package_plugin.py` | `%USERPROFILE%\.lichtfeld\plugins` |

3. Load **Capture Bridge** in **Plugin Marketplace**. See the [panel guide](../README.md#panel-guide) and check the [model terms](../THIRD_PARTY_NOTICES.md).

## Local models

For Studio SLAM alone, skip to [Media tools](setup.md#media-tools).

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

## Studio SLAM

For a long recording, choose **Studio SLAM** and keep **Full video**. The tracker reads the whole selected interval. **Smart keyframes** controls which views reach training. Meta checkpoints are optional for this plugin and unused by this engine.

| Control | Default | Effect |
| --- | --- | --- |
| **Range** | Full video | For a single regular video, stitched 2:1 video or MAX2, **Time range** takes whole seconds from **Start** up to, but excluding, **End**. Zero for End means through the last frame. |
| **Sample FPS** or **Playback FPS**, **Panorama size** | 10 fps, 2K | MAX2 and 360° photos create a 2048 × 1024 or 4096 × 2048 video. MAX2 sampling is capped at the source rate. Photo sequences keep every image. Playback FPS sets the sequence duration. |
| **Size limit** | Original | Pass stitched video through when possible. Trim or shrink it only when requested. |
| **SLAM FPS** | 30 | Tracking rate in frames per second, limited by available frames. |
| **Smart keyframes** | On | Prefer sharp views spread across the route. Start at 80% of median sharpness and 70% maximum overlap. Turn off to keep all SLAM keyframes. |
| **Export target** | Automatic | Video targets [2 fps by default](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/slam/include/slam/session.hpp#L876-L879). Under **SLAM settings**, choose a keyframe count or a target rate. Each exported panorama supplies six faces. A short or blurry sequence may yield fewer groups. |
| **Ignore sky** | On | Allow Studio to reject sky features when supported and weights are available. This does not create 3DGS masks. |
| **Dense depth** | Off | Optional for regular video and compatible calibrated input. Studio may need depth weights and more GPU memory. Panorama tracking stays sparse. |

- **Reconstruct** prepares COLMAP in the background. Check speed and estimated time by stage. At export, compare tracked frames, selected views and the RMSE reported by Studio. A warning identifies partial multi-clip coverage. Check all clips before training.
- **Live tracking** opens the recording in [Studio Capture](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/python/lfs_plugins/capture/handoff.py) and starts tracking once the projection is ready. **Review masks** opens the mask editor first. Check people, operator and range controls supported by your Studio build. Finish tracking and export in Capture. Use an empty project and close any previous Capture source first.
- **Video folder** requires at least two overlapping perspective clips. The bridge links video files into a new job folder. Use the same drive if symbolic links are unavailable. Keep the originals in place. Studio owns parallel tracking and submap merging. Unrelated scenes and multiple panoramic clips are outside this mode.

## Live camera

Record a USB camera or HDMI capture card on Linux or Windows, then track the recording. Studio [opens finished files only](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/slam/session.cpp#L4751-L4753), so tracking starts after you stop recording.

1. Choose **Source → Live camera**. Pick a **Camera** and **Format**. The default is the largest format up to 1920 px wide. Click **Refresh cameras** after connecting a device.
2. Set **Camera FPS** and a **Workspace** with free space. The driver may choose a nearby rate.
3. Click **Record and track** for Studio Capture, or **Record and reconstruct** for the selected engine. Move slowly and keep consecutive views overlapping.
4. Click **Stop recording**. Studio Capture opens the video and starts tracking. **Review masks** opens the mask editor first.

- **Files** · Each recording gets a `camera-<date>-<time>-<id>/` folder with `camera.mp4` and `camera.json`. The JSON lists the average rate, estimated dropped frames and longest gap. Reconstruction runs go in `camera.mp4.lichtfeld/` beside the video.
- **Limits** · Recording ends by itself after 60 minutes, or when the disk has too little space left to finish the file. Audio is not recorded.
- **Interruptions** · If the camera disconnects, the bridge saves the video up to that point and stops. Click **Open recording as Video** to use it. **Cancel reconstruction** while recording leaves an unprocessed `camera.mkv` in the folder.
- **Dropped frames** · Choose a smaller format or a lower rate, or use a faster USB port. MJPEG formats need less USB bandwidth than raw ones.
- **No camera or formats** · Close other camera apps. On Linux, your user needs access to `/dev/video*`, often through the `video` group. Some HDMI cards may need a signal before they list formats.
- **360° cameras** · A webcam that outputs stitched 2:1 video is recorded as regular video. Open its `camera.mp4` with **360 video** instead. Network (IP) cameras are not supported yet.

[How it works and what remains untested](design.md#live-camera)

## Inputs

| Source | Requirements |
| --- | --- |
| Photos | At least two overlapping images taken from different positions. Use a consistent lens and number in capture order. JPEG tested. |
| Video | Single-track MP4, MOV, MKV or AVI. H.264 MP4 tested. Use **Track video in Studio Capture** for native playback tracking. Studio manages this separate session and may download depth weights. |
| 360 photos | Upright stitched 2:1 images in numeric order. Studio SLAM needs one extension and uses a video intermediate. |
| 360 video | Upright stitched 2:1 video. Inspect the seam and confirm projection manually. |
| GoPro MAX2 | Select **360 video** and a compatible dual-track `.360`. Set **Start (s)** for either local model. Studio SLAM supports a full run or a range. Custom providers start at the beginning. |
| Insta360 X5 / X6 | Experimental `.insv` with calibration and companion files in place, **Studio SLAM** only. For model inference export a stitched MP4. |
| Live camera | USB camera or HDMI capture card. See [Live camera](setup.md#live-camera). Not yet tested with a physical camera. |
| COLMAP dataset | Select a root with `images/` and nonempty cameras, images and points3D tables in `sparse/0/` or `sparse/`, all text or all binary. |

### Project layout

**Reconstruct** writes a new run beside the selected file or folder. Choose **Custom output** for a different drive or read-only source. Keep datasets with their projects. Each import receives a fresh training directory.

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

Studio SLAM writes `studio.log`, `slam.json` and `dataset/` in its run directory. Depending on the source, it may create `clips/`, `panorama.mp4` or `clip.mp4`. Encoding diagnostics go to `encode.log`. In interactive mode, Studio Capture controls the final export.

Read `slam.json` for separate media preparation and SLAM export times. Panoramas include the number of complete groups, first and last frames and largest frame gap. Multiple clips include zero-based indices of missing clips. Tracking percentages require a known frame count and rate with no tracking rate reduction. When Studio reports sky filtering, compare `sky_filter` with the requested `settings.ignore_sky`.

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

Studio SLAM needs `--slam`, `--slam-no-dense`, `--slam-equirectangular` and `--slam-frame-select`. Disabling sky filtering requires `--slam-no-sky-mask`. Use the tested build linked above for all controls.

Use `ffprobe` for video inspection and panorama checks. For video sampling install FFmpeg. **Live camera** needs FFmpeg 5.1 or later with libx264 and [v4l2](https://github.com/FFmpeg/FFmpeg/blob/n8.0/libavdevice/v4l2.c) on Linux or [dshow](https://github.com/FFmpeg/FFmpeg/blob/n8.0/libavdevice/dshow.c) on Windows. Trimming, resizing, MAX2 and panorama sequences need `ffmpeg` with image sequence, raw video, scaling and libx264 support. Override paths with `CAPTURE_BRIDGE_FFPROBE`, `CAPTURE_BRIDGE_FFMPEG` or `CAPTURE_BRIDGE_STUDIO`. Linux detects the running Studio executable.

MAX2 also requires Vulkan. Check that `ffmpeg -hide_banner -h filter=v360_vulkan` lists `gopromax` and `overlap`. You can place a projection build with scaling and raw video output at `~/.local/share/lichtfeld-capture-bridge/ffmpeg` and keep the encoder on PATH. An explicit FFmpeg override must support both stages. If a vendor format fails, export a full stitched 2:1 MP4 from GoPro Player or Insta360 Studio.

## Development

From the checkout, run `python3 -m unittest discover -s tests -v` for unit tests and `python3 tools/check_project.py` to check both languages and the ZIP. Generate an 80-image sequence and a four-second H.264 clip locally with `python3 tests/make_fixture.py`. This requires [NumPy](https://github.com/numpy/numpy/blob/main/LICENSE.txt), [Pillow](https://github.com/python-pillow/Pillow/blob/main/LICENSE) and FFmpeg with libx264. The script refuses to overwrite `test-data/local/synthetic/`. Use `runs/` for private results. Never commit or publish test data.
