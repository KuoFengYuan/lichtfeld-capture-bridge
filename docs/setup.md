# Installation and input guide

English · [繁體中文](setup.zh-TW.md) · [Home](../README.md)

## Install

You need [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio/commit/1080732c83ed9340e41ace52ed75515011e94c49), an NVIDIA GPU and about 20 GB of free disk space. The installer supports Ubuntu 24.04 and Windows x64. The Windows steps still need a test on a Windows computer.

### 1. Add the plugin

In Studio, open **Tools → Plugin Marketplace**. Expand **GitHub URL or shorthand**, paste this address and click **Install**. Then expand **Capture Bridge** and tick **Load on Startup**.

```text
https://github.com/KuoFengYuan/lichtfeld-capture-bridge
```

### 2. Request LoopMap access

Sign in to Hugging Face, open the [LoopMap page](https://huggingface.co/facebook/loopmap) and request access, then wait for approval. Read the [model terms](../THIRD_PARTY_NOTICES.md#research-models) first.

**Only 360° media with Studio SLAM?** Skip this step and add `--slam-only` to the last command below.

### 3. Run the installer

Close Studio, open a terminal and run the commands for your system.

**Ubuntu**

```bash
sudo apt install python3.12-venv ffmpeg
python3.12 ~/.lichtfeld/plugins/lichtfeld_capture_bridge/install.py
```

**Windows** · Open a new PowerShell window after the first two commands.

```powershell
winget install Python.Python.3.12
winget install Gyan.FFmpeg
py -3.12 "$HOME\.lichtfeld\plugins\lichtfeld_capture_bridge\install.py"
```

It installs LoopMap, COLMAP and the pose refinement tool, then asks you to sign in to Hugging Face and downloads the 4.58 GB weights. If something is missing, it says what to do. Run the same command again to continue.

**All set?** Start Studio, open an empty project and follow the [usage steps](../README.md#how-to-use). The panel lists anything still missing above **Reconstruct**.

<details>
<summary>Options, updates and removal</summary>

- **VGGT-Omega** · Request access on [its page](https://huggingface.co/facebook/VGGT-Omega) and add `--model vggt-omega`. Both models can be installed side by side.
- **Where files go** · Everything is in `~/.local/share/lichtfeld-capture-bridge/`, or the same path under `%USERPROFILE%` on Windows. Your `PATH` and other Python environments stay unchanged. Delete this folder to remove what the installer added. Shared download caches and your Hugging Face sign-in can remain in `~/.cache`, `~/.conda` and `~/.mamba`, where other tools may use them too.
- **COLMAP** · A COLMAP 4 already on `PATH` is reused, and the installer prints its path. If the panel does not find it, Studio started with a different `PATH`. Set `CAPTURE_BRIDGE_COLMAP` to that path, or to another COLMAP 4 you prefer. Otherwise Ubuntu gets a build from conda-forge, with CUDA if the NVIDIA driver supports CUDA 12.9 or later and for the CPU if not. Windows gets the official CPU build, which needs the [Microsoft Visual C++ Redistributable](https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist).
- **Updates** · Click **Update** in the Marketplace, then run the installer again.
- **Other systems** · Follow the [manual installation](#manual-installation).

</details>

<details>
<summary>Install from a ZIP</summary>

Close Studio. [Download the v0.4.0 plugin ZIP](https://github.com/KuoFengYuan/lichtfeld-capture-bridge/releases/download/v0.4.0/lichtfeld_capture_bridge.zip), or run the build command from a source checkout to create `dist/lichtfeld_capture_bridge.zip`. Extract it into the plugins folder and check that `lichtfeld_capture_bridge/pyproject.toml` is directly below that folder. Then start Studio and load **Capture Bridge** in the Marketplace.

| System | Build command | Plugins folder |
| --- | --- | --- |
| Linux | `python3 package_plugin.py` | `~/.lichtfeld/plugins/` |
| Windows | `py package_plugin.py` | `%USERPROFILE%\.lichtfeld\plugins` |

</details>

## Pose refinement

Leave `CAPTURE_BRIDGE_REFINE` unset. The panel starts with **Enhancement → Pose refinement**. Use at least three overlapping photos or video frames from one lens, or follow the [360° instructions](#360-refinement).

Regular photos and video may use OPENCV cameras. If prompted, click **Enable Undistort** in Capture Bridge, review the updated schedule and click **Start training**. To use another supported correction, open Studio’s Training panel. The bridge respects an existing Undistort or GUT selection. Panoramas keep their PINHOLE projection. See `refined/work/` for pair counts and timings.

**Kept original poses** means that refinement could not finish, or that the source has fewer than three views. The panel shows the reason, and you can train with the original reconstruction in `dataset/`. **Too few reliable matches** usually means too little overlap. **Refinement failed** names the log to check, either in `refined/work/` or `enhancement.log`.

<details>
<summary>What runs during pose refinement?</summary>

Capture Bridge runs these [COLMAP commands](https://colmap.github.io/cli.html) automatically.

| Command | Purpose |
| --- | --- |
| `model_converter` | Converts the initial cameras and points to a binary model. |
| `feature_extractor`, `matches_importer` | Matches features across selected pairs. Studio SLAM panorama faces use up to 896 px for SIFT. Training images keep their original size. |
| `point_triangulator`, `bundle_adjuster` | Reconstructs 3D points and adjusts cameras and points to reduce reprojection error. One round for panorama faces up to 512 px, two for larger faces and three for regular images. |
| `model_aligner` | Aligns the refined model with the original camera positions. |
| `model_analyzer` | Checks how many images remain registered after alignment. |

</details>

## Select a range

LoopMap and VGGT-Omega share one workflow for regular and 360° media. Pick **Source → Engine → Range → Enhancement** and click **Reconstruct**.

Switching between regular and 360° input keeps the selected file or photo folder. **Time range** follows the video when switching between the built-in engines. A local model’s **Frame limit** stays with that model workflow. Studio SLAM shows **Full video** in its place.

| Range | What reaches the model |
| --- | --- |
| **All photos** | Supported files directly in the folder. Number them in capture order. The bridge reads `frame2` before `frame10`. |
| **Full video** | Sample the whole recording at **Sample FPS**, capped at the source rate. |
| **Time range** | Include **Start (s)** and exclude **End (s)**. Use 0 for End to continue to the end of the file. |
| **Frame limit** | Check and use the first N photos, or take N samples from the video start you choose. Lower N for fewer views. FPS changes the spacing. |

**Est. views** counts each training view once. A 10 s interval at 2 fps gives about 20 frames, 120 six-face views or 160 with **Avoid seams** on MAX2. **Batches** includes global and overlapping passes. LoopMap processes up to 96 views per batch. If **Frame limit** is 12 and **Avoid seams** is on, 12 × 8 gives 96 views at any sampling rate with enough footage. Choose **Full video** to go beyond that limit. If a batch runs out of GPU memory, the worker retries with smaller groups. The model and one minimum-size batch must still fit.

The standalone sampler now defaults to the full video at 2 fps. For example, `python bridge.py spherical tour.360 --output frames --start 5 --end 15 --fps 3` exports the selected interval. Replace `--end 15` with `--limit 12` for at most 12 samples. Use `video` for regular footage.

For a MAX2 time range, the bridge verifies both tracks, seeks near the first selected timestamp and stops decoding after the last pair. At 7 fps our [173.7 s sample](design.md#loopmap-360-benchmark) yielded 1,216 frames, or 854 for seconds 40–162. This check covered sampling only.

The bar follows the reconstruction steps. **This step** shows progress within sampling or feature matching. **Overall batch** stays visible while loading the model, running inference or reusing a prediction. For long sequences it counts across sections. For example, batch 3 of 10 in section 2 of 6 is batch 13 of 60. An alignment retry can change the count, so the panel then shows local progress only. See `model.log` for details. **Cancel reconstruction** or closing Studio stops the job.

For long sequences, choose a workspace with enough free space for sampled frames, temporary arrays, cached predictions and final images and depth maps. A low sample rate or abrupt cuts can leave too little overlap to align sections.

Our [173.7 s MAX2 run](design.md#loopmap-360-benchmark) at 2 fps produced 2,088 views. LoopMap and pose refinement retain 3.87 GiB of working files and outputs, over half of it larger training images, plus 1.90 GiB for 36 cached predictions. Allow extra space for temporary arrays and training projects.

To try a different enhancement or resume after stopping, choose the **same workspace**, model and inputs. The worker checks the checkpoint, prepares the images and looks for matching predictions in `.capture-bridge-cache/`, even for a single batch. It loads the network onto the GPU only if a batch is missing or invalid. CUDA is still required. Changes to batch boundaries may need new predictions. Alignment and export run again. When the worker reuses predictions, **Cache hits** shows how many batches it read from the cache, including retries. The cache contains private scene geometry and persists across runs. Each workspace keeps up to 20 GB, about ten recordings like the one above. When a new batch does not fit, the least recently used batches are deleted and would need inference again. To reclaim more space, remove only this cache folder while no job is using that workspace.

## Studio SLAM

For a long recording, choose **Studio SLAM** and keep **Full video**. The tracker reads the whole selected interval. **Smart keyframes** controls which views reach training. Only the optional **LoopMap points** step needs Meta weights.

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

### 360° refinement

Choose **360 photos** or **360 video**, then keep **Enhancement → Pose refinement**. Use overlapping images with camera movement. Original INSV, **Live tracking** and **Review masks** use Studio’s own workflow.

**LoopMap or VGGT-Omega** · Use at least three panoramas. The model predicts the path from images. [prior-pose-refine](#pose-refinement) and COLMAP adjust the poses directly, keeping the model’s original points. COLMAP runs one round of triangulation and bundle adjustment. Training then uses images cut again from your original panoramas, up to 1,104 px per face instead of the model’s 384 px. This path runs without SLAM.

**Studio SLAM** · The tracker first exports a six-face dataset. The following options apply to **Reconstruct**.

| Option | When to use it | Requirements |
| --- | --- | --- |
| **Off** | Check tracking and coverage first | No extra packages |
| **Face alignment** | Correct fixed offsets across the six faces along the SLAM path | `install.py --slam-only` |
| **Pose refinement** (default) | Adjust individual views using feature observations and add SfM points | `install.py --slam-only` |
| **LoopMap points** | Add points verified across timestamps to either refinement | Full [installation](#install) with LoopMap weights, CUDA and research confirmation |

Studio SLAM refinement works without PyTorch or Meta weights when **LoopMap points** is off. Leave `CAPTURE_BRIDGE_REFINE` unset for all 360° refinement.

For Studio SLAM, export at least six panoramas. **Pose refinement** needs [1,000 prior points](https://github.com/KuoFengYuan/prior-pose-refine/blob/b4529a7ef6870d70ff111ccb4b1462b659343f3c/prior_pose_refine.py#L230-L250) for pair selection. A sparse SLAM map can still use **LoopMap points**.

For both paths, `dataset/` keeps the original export. Studio imports `enhanced/` only if corrections or seeds pass validation. Both use the same PINHOLE views. After a LoopMap or VGGT-Omega refinement, those in `enhanced/` have more pixels. Original depth maps stay with the original poses. Copy either path under **Files**. Check `fusion.json` for changes, skips and timings. Diagnostics are in `setup.log`, `enhancement.log` and `refined/work/`. [Method](design.md#panoramas) · [SLAM measurements](design.md#360-refinement-benchmark)

**Kept original face poses · Correction too large** means the original reconstruction is still available to inspect and train. With 18 consecutive MAX2 panoramas at 15 fps, the median position change across 80 eligible views was 20.7% of the median distance between frames. The [20% limit](../worker/prior.py) preserved all 108 original views. To retry, choose a longer section with camera movement and overlapping views. **Refinement failed** means that a program stopped, for example COLMAP. The panel names the log to check in `refined/work/` or `enhancement.log`. **LoopMap points** are still added if you chose them and that step works.

## Inputs

| Source | Requirements |
| --- | --- |
| Photos | At least two overlapping images taken from different positions. Use a consistent lens and number in capture order. JPEG tested. |
| Video | Single-track MP4, MOV, MKV or AVI. H.264 MP4 tested. Use **Track video in Studio Capture** for native playback tracking. Studio manages this separate session and may download depth weights. |
| 360 photos | Upright stitched 2:1 images from [any 360° camera](#360-cameras-and-formats), in numeric order. JPG, PNG, TIFF, BMP or WebP. Studio SLAM needs one extension and uses a video intermediate. |
| 360 video | Upright stitched 2:1 video from [any 360° camera](#360-cameras-and-formats). Single-track MP4, MOV, MKV or AVI. Inspect the seam and confirm projection manually. |
| GoPro MAX2 | Select **360 video** and a compatible dual-track `.360`. Choose the full recording or a time range. Local models can also take the first N samples. Custom providers start at the beginning. |
| Insta360 X5 / X6 | Experimental `.insv` with calibration and companion files in place, **Studio SLAM** only. For model inference export a stitched MP4. |
| COLMAP dataset | Select a root with `images/` and nonempty cameras, images and points3D tables in `sparse/0/` or `sparse/`, all text or all binary. |

### 360° cameras and formats

The plugin reads the stitched picture, not the camera model. If the camera or its app can export an equirectangular 2:1 file, you can use it.

| Camera | Photos | Video |
| --- | --- | --- |
| GoPro MAX2 | 2:1 JPG. Set 360 Photo Format to JPG, not 36P. | Original `.360` with [FFmpeg 9.1 or later](#media-tools), or a spherical MP4 from [GoPro Player](https://gopro.com/en/us/info/gopro-player) |
| GoPro MAX | Same as MAX2 | Spherical MP4 from GoPro Player |
| Insta360 X series | JPG [stitched in the camera](https://onlinemanual.insta360.com/x6/en-us/operating-tutorials/file-info/xmp), or `.insp` exported as JPG from Insta360 Studio | [2:1 (360° Panorama) export](https://onlinemanual.insta360.com/studio/en-us/operation-guide/file-management/instructions-for-vr-panoramic-video-editing-and-export) from Insta360 Studio. X5 and X6 `.insv` is experimental. |
| DJI Osmo 360 | [2:1 JPEG](https://www.dji.com/360/specs) | The camera records `.osv`. Export a 2:1 MP4 from DJI Studio or DJI Mimo. |
| RICOH THETA X | [2:1 JPEG](https://us.ricoh-imaging.com/product/theta-x/) | 2:1 MP4 |
| Any other 360° camera | Stitched 2:1 image | Stitched 2:1 video |

Export the full 360° view. A reframed clip shows only part of it and belongs under **Source → Video**.

**Files we checked** · Photos as JPG, PNG, TIFF, BMP and WebP. Video as H.264 MP4 and MKV, 8-bit H.265 MOV, 10-bit H.265 MP4, ProRes MOV and Motion JPEG AVI. A six-second clip in each video format was reconstructed with both Studio SLAM and LoopMap. A 15520 × 7760 photo also passed the view projection. These files were converted from one recording or generated. Among the cameras, only GoPro MAX2 has been tested with its own footage.

**Not read directly** · `.osv`, `.insp`, GoPro MAX `.360`, untested MAX2 recording modes and unstitched dual-fisheye video. Export a stitched 2:1 file first.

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
    prior/ → refined/dataset/  # regular pose refinement
    fusion.json + enhanced/    # accepted 360° refinement
    roma.json + supplemented/  # RoMa
    training-<id>/
      flight.mp4-<run>.licht
```

This example uses a local model with at most one enhancement. Studio lists the new `.licht` in Projects. Existing search filters may hide it. Studio opens the result only if the same empty project is still available. Otherwise save your work, open an empty project and click **Import dataset**. **Check dataset** stays manual. Only **Start training** launches training.

Once pose refinement passes validation, the bridge deletes COLMAP’s database and intermediate models from `refined/work/`. Logs, `timing.json` and `pairs.json` stay. Failed, cancelled or rejected refinements keep every file. If Studio closes during a run, the next **Reconstruct** in the same workspace removes that run’s temporary folders, database and models. Runs still active in another Studio window and runs from earlier versions stay untouched.

**Poses refined** confirms that the dataset passed validation. For panoramas, check **Recent activity** for the number of updated poses. In the [180-JPG panel run](design.md#capture-bridge-040), 976 of 1,080 poses changed. Studio kept all 1,080 views for training.

**RoMa extra points** shows how many seed points were added. A count of zero keeps the original dataset.

The final panel adds preparation, the successful import and training. Import includes saving and listing the project. Training includes pauses and the final save. Time spent reviewing the scene before training is excluded. **Worker GPU** identifies the device reported by the local model worker, even when it reuses cached batches.

Keep the run folder with the project so Studio can [restore training](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/visualizer/project/project_lifecycle.cpp#L423-L474). Keep both private. The request file includes local paths and Studio can [store edited scripts](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/visualizer/project/session_state.cpp#L2785-L2841) in the `.licht` file.

Studio SLAM writes `studio.log`, `slam.json` and `dataset/` in its run directory. Depending on the source, it may create `clips/`, `panorama.mp4` or `clip.mp4`. Encoding diagnostics go to `encode.log`. In interactive mode, Studio Capture controls the final export.

Read `slam.json` for separate media preparation and SLAM export times. Panoramas include the number of complete groups, first and last frames and largest frame gap. Multiple clips include zero-based indices of missing clips. Tracking percentages require a known frame count and rate with no tracking rate reduction. When Studio reports sky filtering, compare `sky_filter` with the requested `settings.ignore_sky`.

### Enhancements

Pose refinement is the default. Choose **Off** for a quick preview. For regular photos and video, native [pose refinement](#pose-refinement) merges the original and SfM points. See [360° refinement](#360-refinement) for panoramas.

360° refinement, RoMa and the external script need [PyCOLMAP](https://github.com/colmap/colmap/tree/4.1.1). If your model environment lacks it, run `python -m pip install pycolmap==4.1.1`.

- **External refinement for regular photos and video** · Set `CAPTURE_BRIDGE_REFINE` to override the native helper. Without the helper, the bridge looks for [prior-pose-refine](https://github.com/KuoFengYuan/prior-pose-refine/tree/b4529a7ef6870d70ff111ccb4b1462b659343f3c#2-setup) on PATH. That script needs Bash 5+ and CUDA-enabled COLMAP 4.x on `PATH`. It does not use the installer’s copy or `CAPTURE_BRIDGE_COLMAP`.

- **RoMa v2 seeds** adds geometrically checked points without changing poses. The panel counts completed pairs during feature checks and matching. See `roma.json` for support counts and the setup steps below for installation. Studio opens `supplemented/` if points pass, otherwise the original dataset. Inspect `enhancement.log` if processing fails. The original `dataset/` remains usable.

```bash
source ~/.local/share/lichtfeld-capture-bridge/venv/bin/activate
python -m pip install torchvision==0.24.1 rich tqdm
python -m pip install --no-deps git+https://github.com/Parskatt/RoMaV2.git@6017158bfc3072fd4c5e16a0f67c34a7918375a4
weights="$HOME/.local/share/lichtfeld-capture-bridge/weights/roma"
mkdir -p "$weights"
curl -fL https://github.com/Parskatt/RoMaV2/releases/download/weights/romav2.pt -o "$weights/romav2.pt"
hub=$(python -c 'import torch; print(torch.hub.get_dir())')
rev=adc254450203739c8149213a7a69d8d905b4fcfa
git clone https://github.com/facebookresearch/dinov3.git "$hub/facebookresearch_dinov3_$rev"
git -C "$hub/facebookresearch_dinov3_$rev" checkout --detach "$rev"
```
Skip the clone if the matching DINOv3 cache already exists. Review the [model notices](../THIRD_PARTY_NOTICES.md) first.

## Media tools

Video and panoramas need `ffprobe` and `ffmpeg` on `PATH`. Photos do not.

- Ubuntu · `sudo apt install ffmpeg`
- Windows · `winget install Gyan.FFmpeg`, then open a new terminal and restart Studio

Studio SLAM needs `--slam`, `--slam-no-dense`, `--slam-equirectangular` and `--slam-frame-select`. Disabling sky filtering requires `--slam-no-sky-mask`. Use the [tested build](https://github.com/MrNeRF/LichtFeld-Studio/commit/1080732c83ed9340e41ace52ed75515011e94c49) for all controls.

`ffprobe` inspects video and panoramas. FFmpeg samples video for the local models. Trimming, resizing, MAX2 and panorama sequences need `ffmpeg` with image sequence, raw video, scaling and libx264 support. Override paths with `CAPTURE_BRIDGE_FFPROBE`, `CAPTURE_BRIDGE_FFMPEG` or `CAPTURE_BRIDGE_STUDIO`. Linux detects the running Studio executable.

Original MAX2 `.360` files need FFmpeg 9.1 or later with Vulkan. Ubuntu 24.04 packages an older version, so export a 2:1 MP4 from GoPro Player there or use a newer build. To check yours, `ffmpeg -hide_banner -h filter=v360_vulkan` must list `gopromax` and `overlap`. You can place a projection build with scaling and raw video output at `~/.local/share/lichtfeld-capture-bridge/ffmpeg` and keep the encoder on PATH. An explicit FFmpeg override must support both stages. If a vendor format fails, export a full stitched 2:1 MP4 from GoPro Player or Insta360 Studio.

## Manual installation

Use this section only to manage each part yourself, or if the installer does not support your system.

### Local models

LoopMap and VGGT-Omega run in their own Python environment. You need Python 3.12, Git and CUDA. Skip this section for Studio SLAM alone.

**1. Create and activate the environment.** The plugin finds it at this path.

Linux · On Ubuntu 24.04, run `sudo apt install python3.12-venv git` first.

```bash
python3.12 -m venv ~/.local/share/lichtfeld-capture-bridge/venv
source ~/.local/share/lichtfeld-capture-bridge/venv/bin/activate
```

Windows PowerShell

```powershell
$venv = Join-Path $HOME '.local/share/lichtfeld-capture-bridge/venv'
py -3.12 -m venv $venv
& "$venv\Scripts\Activate.ps1"
```

**2. Install [PyTorch](https://pytorch.org/get-started/locally/) for CUDA 12.8 and the shared packages** in the same terminal. [PyCOLMAP](https://github.com/colmap/colmap/tree/4.1.1) is only used by 360° refinement and RoMa.

```text
python -m pip install torch==2.9.1 --index-url https://download.pytorch.org/whl/cu128
python -m pip install 'numpy<2' 'scipy<1.16' 'opencv-python-headless<4.12' pillow einops safetensors 'huggingface_hub>=1.0' pycolmap==4.1.1
```

**3. Install the model you want.** The first line is LoopMap, the second VGGT-Omega.

```text
python -m pip install --no-deps git+https://github.com/facebookresearch/loopmap.git@551a64e4ec9ec6f1b6e22516589888ed719cee05
python -m pip install --no-deps git+https://github.com/facebookresearch/vggt-omega.git@48b23c8ce72c9a8fcf987f0d7f43d8e4870759f6
```

To use another environment, set `CAPTURE_BRIDGE_PYTHON` to the absolute path of its Python executable before starting Studio.

### Local checkpoints

1. Read the [model terms](../THIRD_PARTY_NOTICES.md#research-models). Request access on the [LoopMap](https://huggingface.co/facebook/loopmap) or [VGGT-Omega](https://huggingface.co/facebook/VGGT-Omega) page and wait for approval.
2. In the activated environment, sign in with your [Hugging Face](https://github.com/huggingface/huggingface_hub) account and download the file for your model, about 4.58 GB each.

```text
hf auth login
hf download facebook/loopmap model.safetensors --revision 62fda9617533dc0da792a8ac0062b5fb86dfd051 --local-dir "$HOME/.local/share/lichtfeld-capture-bridge/weights/loopmap"
hf download facebook/VGGT-Omega vggt_omega_1b_512.pt --revision 1041e80fc0e911235d3426b0a3d9a81075111a53 --local-dir "$HOME/.local/share/lichtfeld-capture-bridge/weights/vggt-omega"
```

The plugin finds these files by itself, so leave **Checkpoint** blank. It [verifies the size and SHA-256](../worker/checkpoints.py) at the start of each run. With the v0.4.0 ZIP, choose the file under **Checkpoint**.

For another location, choose the file under **Checkpoint** or set `CAPTURE_BRIDGE_WEIGHTS` to the `weights` folder before starting Studio. Files in the plugin’s own `weights` folder still work and come first.

| Official file | Path below `weights` |
| --- | --- |
| [LoopMap](https://huggingface.co/facebook/loopmap/blob/62fda9617533dc0da792a8ac0062b5fb86dfd051/model.safetensors) | `loopmap/model.safetensors` |
| [VGGT-Omega](https://huggingface.co/facebook/VGGT-Omega/blob/1041e80fc0e911235d3426b0a3d9a81075111a53/vggt_omega_1b_512.pt) | `vggt-omega/vggt_omega_1b_512.pt` |

### Install COLMAP

**Enhancement → Pose refinement** needs the COLMAP 4.x command-line tools. A CPU build works. Skip this if you set **Enhancement → Off** or import an existing dataset.

**Windows x64**

1. Install the x64 [Microsoft Visual C++ Redistributable](https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist). Download `colmap-x64-windows-nocuda.zip` from [COLMAP 4.1.1](https://github.com/colmap/colmap/releases/tag/4.1.1) and extract the entire archive.
2. In **Environment Variables → User variables → Path → Edit → New**, add the `bin` folder containing `colmap.exe`.
3. Open a new PowerShell window. Run `where.exe colmap` and `colmap -h`. Verify the path and version, then restart Studio.

**Linux x86-64 ([Conda](https://anaconda.org/conda-forge/colmap))**

```bash
conda create -n capture-colmap --override-channels -c conda-forge 'colmap=4.1.1=cpu*' 'openimageio=3.1'
conda activate capture-colmap
command -v colmap
colmap -h
```

Activate `capture-colmap` before each session and launch Studio from that terminal. If you still see 3.x, check your `PATH` order. [Other installation methods](https://colmap.github.io/install.html)

<details>
<summary>Use the GPU for COLMAP</summary>

Put a CUDA build first on `PATH` and check that `colmap -h` reports `with CUDA`. The native adapter requests CUDA for SIFT extraction, matching and bundle adjustment (BA). COLMAP may select CPU for BA depending on model size and Ceres support. The panel shows the requested device and any retry.

On recognized GPU failures, the adapter keeps the failed log under `refined/work/*.gpu.log`, retries that stage on CPU and uses CPU for the rest of the job. Set `CAPTURE_BRIDGE_REFINE_DEVICE=cpu` before launching Studio to reproduce CPU runs. The default is `auto`.

</details>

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

### prior-pose-refine

Download [prior-pose-refine b4529a7](https://github.com/KuoFengYuan/prior-pose-refine/tree/b4529a7ef6870d70ff111ccb4b1462b659343f3c). These commands work in Bash and PowerShell.

```text
git clone https://github.com/KuoFengYuan/prior-pose-refine.git "$HOME/.local/share/lichtfeld-capture-bridge/prior-pose-refine"
git -C "$HOME/.local/share/lichtfeld-capture-bridge/prior-pose-refine" checkout --detach b4529a7ef6870d70ff111ccb4b1462b659343f3c
```

## Development

From the checkout, run `python3 -m unittest discover -s tests -v` for unit tests and `python3 tools/check_project.py` to check both languages and the ZIP. Generate an 80-image sequence and a four-second H.264 clip locally with `python3 tests/make_fixture.py`. This requires [NumPy](https://github.com/numpy/numpy/blob/main/LICENSE.txt), [Pillow](https://github.com/python-pillow/Pillow/blob/main/LICENSE) and FFmpeg with libx264. The script refuses to overwrite `test-data/local/synthetic/`. `python tools/download_weights.py --model loopmap` downloads and verifies authorized weights into the checkout’s `weights/` folder. Use `runs/` for private results. Never commit or publish test data.
