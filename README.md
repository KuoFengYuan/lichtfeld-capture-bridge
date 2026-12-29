# Capture Bridge for LichtFeld Studio

[繁體中文](README.zh-TW.md) · [How to use](#how-to-use) · [Results](#results) · [Latest release](https://github.com/KuoFengYuan/lichtfeld-capture-bridge/releases/latest) · [Setup](docs/setup.md) · [Adapters](docs/design.md) · [Licenses](THIRD_PARTY_NOTICES.md)

Turn photos, video or 360° captures into a [COLMAP dataset](https://colmap.github.io/format.html). Inspect cameras and colored points in [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio), then start 3D Gaussian Splatting (3DGS) training.

![A 360° video turns into camera poses and points, then a 3DGS scene to walk through, then the same views before and after pose refinement](docs/media/demo-360.webp)

**One 173.7 s walk with a 360° camera** · [Any 360° camera works](docs/setup.md#360-cameras-and-formats). The walk through the scene follows a new camera path. The last part shows three views kept out of training, before and after pose refinement. Averaged over all 145 scored test views, refinement raised PSNR from 25.66 to 26.81 dB. [How it was made](docs/design.md#readme-animation) · [All results](#results)

## How to use

[Install Capture Bridge](docs/setup.md#install) first: add the plugin in Studio, request LoopMap access and run one command. Open an **empty project** in Studio and select the **Capture Bridge** tab on the right. Follow the guide for your source, then [reconstruct and train](#reconstruct-and-train).

**Guides** · [Photos](#photos) · [Video](#video) · [360° photos](#360-photos) · [360° video](#360-video)

### Photos

<table>
  <tr valign="top">
    <td width="36%"><a href="docs/media/panel-photos.png"><img src="docs/media/panel-photos.png" alt="Photo folder selected with LoopMap and pose refinement"></a></td>
    <td>

1. **Prepare a folder of photos** from one lens, numbered in capture order. Neighboring photos should overlap and be taken from different positions.
2. **Choose the folder.** Set **Source → Photos**, then click **Browse**.
3. **Keep Engine → LoopMap and Range → All photos.** For a quick test, choose **Frame limit** to use the first N photos.
4. **Keep Enhancement → Pose refinement** for sharper results. It needs at least three photos.
5. **Tick Research use** after reading the [model terms](THIRD_PARTY_NOTICES.md#research-models). Leave **Checkpoint** blank if you installed the weights as described.
6. **[Reconstruct and train](#reconstruct-and-train).**

</td>
  </tr>
</table>

### Video

<table>
  <tr valign="top">
    <td width="36%"><a href="docs/media/panel-video.png"><img src="docs/media/panel-video.png" alt="Regular video selected with a sampling rate of two frames per second"></a></td>
    <td>

1. **Record one continuous video** with a regular lens, such as an MP4. Move slowly around the scene to keep frames sharp and overlapping.
2. **Choose the file.** Set **Source → Video**, then click **Browse**.
3. **Choose the part to use.** **Full video** takes everything. **Time range** takes the seconds you enter, and 0 for **End** means the end of the video.
4. **Set Sample FPS.** The default takes 2 frames per second, so one minute gives about 120 views. Raise it if you moved quickly.
5. **Keep Enhancement → Pose refinement**, read the [model terms](THIRD_PARTY_NOTICES.md#research-models) and tick **Research use**.
6. **[Reconstruct and train](#reconstruct-and-train).**

</td>
  </tr>
</table>

### 360° photos

<table>
  <tr valign="top">
    <td width="36%"><a href="docs/media/panel-360-photos.png"><img src="docs/media/panel-360-photos.png" alt="Folder of stitched 360° photos selected with LoopMap"></a></td>
    <td>

1. **Export stitched photos** from your camera’s app. [Any 360° camera works](docs/setup.md#360-cameras-and-formats). Photos must be upright, twice as wide as high (2:1) and numbered in capture order. Move between shots.
2. **Choose the folder.** Set **Source → 360 photos**, then click **Browse**.
3. **Set Engine → LoopMap.** It uses every photo. The default, Studio SLAM, treats the photos as a video and keeps only some of them.
4. **Keep Range → All photos.** Each photo becomes six views, so 100 photos give 600 views.
5. **Keep Enhancement → Pose refinement**, read the [model terms](THIRD_PARTY_NOTICES.md#research-models) and tick **Research use**. Training then uses images cut from your original photos, up to 1,104 px per view.
6. **[Reconstruct and train](#reconstruct-and-train).**

</td>
  </tr>
</table>

### 360° video

<table>
  <tr valign="top">
    <td width="36%"><a href="docs/media/panel-360-video.png"><img src="docs/media/panel-360-video.png" alt="360° video selected with Studio SLAM and pose refinement"></a></td>
    <td>

1. **Export one stitched video** from your camera’s app, upright and 2:1. [Any 360° camera works](docs/setup.md#360-cameras-and-formats), with MP4, MOV, MKV or AVI files. An original GoPro MAX2 `.360` also works with [FFmpeg 9.1 or later](docs/setup.md#media-tools).
2. **Choose the file.** Set **Source → 360 video**, then click **Browse**.
3. **Keep Engine → Studio SLAM and Range → Full video.** It tracks the whole recording and needs no model weights.
4. **Keep Enhancement → Pose refinement**, which adjusts the cameras after tracking.
5. **To use LoopMap instead**, switch **Engine**, keep **Sample FPS** at 2 and tick **Research use**. Each sampled frame gives six views. **Avoid seams** hides the stitch lines of a MAX2 `.360`.
6. **[Reconstruct and train](#reconstruct-and-train).**

</td>
  </tr>
</table>

### Reconstruct and train

These steps are the same for every source.

<table>
  <tr>
    <th width="50%">Reconstruct</th>
    <th width="50%">Check and train</th>
  </tr>
  <tr valign="top">
    <td><a href="docs/media/panel-progress.png"><img src="docs/media/panel-progress.png" alt="Reconstruction progress with the current step, elapsed time and recent activity"></a></td>
    <td><a href="docs/media/panel-ready.png"><img src="docs/media/panel-ready.png" alt="Imported scene ready to train, with view count and preparation time"></a></td>
  </tr>
</table>

1. **Click Reconstruct** and keep the empty project open. The card shows the current step and elapsed time. The result opens by itself. If you switched projects, open an empty one and click **Import dataset**.
2. **Check the result** in the 3D view. The cameras should follow your path and the points should resemble the scene. If the panel asks for lens correction, click **Enable Undistort**.
3. **Click Start training.** The panel then shows the total time and splat count. **Files** shows where the project is stored.

**Reconstruct is grayed out?** The line above it says what is missing, and the button below that line opens the matching guide.

**Other sources** · An existing COLMAP dataset, several clips of one scene and Insta360 `.insv` files are covered in the [input guide](docs/setup.md#inputs).

<details>
<summary><strong>Panel settings and defaults</strong></summary>

| Control | Default | Effect |
| --- | --- | --- |
| Engine | LoopMap for regular inputs, Studio SLAM for panoramas | Leave Checkpoint blank for installed weights. Video folders use SLAM. |
| Range | All photos or Full video | Time range excludes End. Set End to 0 to continue to the end of the clip. Frame limit caps the count. |
| Sample FPS | 2 for local models | Choose 1–30 samples per second, capped at the source rate. |
| Est. views and Batches | Automatic | Each panorama stays together. Overlap and available GPU memory affect the batch count. |
| Avoid seams | Off | Eight MAX2 views omit parts of the sphere, including the ground. |
| Enhancement | Pose refinement | [Pose refinement](docs/setup.md#pose-refinement) adjusts cameras. RoMa v2 adds points with fixed poses. SLAM panoramas also offer [face alignment and LoopMap points](docs/setup.md#360-refinement). |
| Custom output | Off | Each run has its own directory. Reuse the same workspace for matching cached batches. [Project layout](docs/setup.md#project-layout) |
| **Planned coverage** | Video with Frame limit | The estimate accounts for the remaining duration and source frame rate. At 3 fps, 12 frames span 3.67 s. MAX2 seam avoidance turns these into 96 views. |

</details>

[Compare tools](README.md#tool-guide) · [Manage disk space and reuse batches](docs/setup.md#select-a-range)

## Results

**Best score: 33.01 dB PSNR** · Seating area, from 100 photos. The five scenes score from 23.93 to 33.01 dB.

All five scenes ran with the same plugin version, computer and settings. **PSNR** compares renders with photos that were kept out of 3DGS training, so higher is better. Scores depend on the scene, so they do not rank the inputs.

| Scene | Input | Reconstruct | Train | Test images | PSNR |
| --- | --- | ---: | ---: | ---: | ---: |
| Seating area | 100 photos | 1 min 16 s | 2 min 38 s | 13 | **33.01 dB** |
| Corridor | 881 photos | 9 min 1 s | 2 min 19 s | 111 | **28.70 dB** |
| Quarry, aerial | 48 photos | 46 s | 2 min 1 s | 6 | **26.34 dB** |
| Office, 360° photos | 180 panoramas | 4 min 37 s | 2 min 12 s | 120 | **27.79 dB** |
| Office, 360° video | 173.7 s video | 9 min 20 s | 2 min 8 s | 174 | **23.93 dB** |

- **Computer** · NVIDIA GeForce RTX 5070 12 GB · Intel Core Ultra 7 265K · 64 GB RAM · Ubuntu 24.04
- **Settings** · LoopMap with an empty cache, GPU pose refinement, then 15,000 MRNF steps with up to 1.4 million Gaussians. Reconstruct includes refinement. Train includes saving.
- **Scoring** · Mean of three training seeds, or two for the 360° video. Photos are scored at 1408 × 1024 and 360° views at 1104 × 1104. All photos, including the test images, informed the camera poses.
- **What refinement adds** · On the seating area, LoopMap poses alone scored 29.44 dB and refined poses scored 33.15 dB, on the same 13 test photos. On the 360° video, refinement raised 25.66 dB to 26.81 dB with the camera operator masked, as in the opening animation. The table includes the operator, so its video score is lower. Each figure is one training run.
- **Default for 360°** · Studio SLAM with pose refinement prepared the same video in 1 min 48 s, using 1,530 selected views. Its scores use other test views and are listed [separately](docs/design.md#360-refinement-benchmark).

[Method, SSIM, LPIPS and memory](docs/design.md#benchmark) · [Tests of earlier versions](docs/design.md#studio-slam-benchmark)

| [Seating area](docs/design.md#readme-animation) · 100 photos, best score | [Corridor](docs/design.md#corridor) · 881 photos |
| :---: | :---: |
| ![100 photos turn into camera poses and points, then a 3DGS scene to walk through, then the same photos before and after pose refinement](docs/media/seating-100.webp) | ![Corridor reconstruction, from camera poses to a walk through the trained 3DGS scene](docs/media/corridor-881.webp) |
| **[Quarry](docs/design.md#wietrznia) · 48 aerial photos · [Tomasz Nycz, MIT](https://github.com/merkato/odm_wietrznia/tree/f303c72a45dae2074348cfddad59b701d253a763)** | **[Indoor scan](docs/design.md#indoor-scan) · 405 photos, other computer** |
| ![Six drone passes over a quarry, from camera poses to the trained 3DGS scene](docs/media/wietrznia.webp) | ![Indoor scan with the camera path, refined points and trained 3DGS room](docs/media/indoor-405.webp) |

The corridor, quarry and indoor animations were recorded with earlier versions. The seating area animation comes from a repeat of the run in the table. The office animation at the top uses models with the camera operator masked. None of the animations shows the exact models in the table.

> **Disclaimer · Noncommercial research and experiments**
>
> This experimental plugin is provided as is, without warranty to the extent permitted by law. Verify poses, scale and geometry independently.
>
> [LoopMap and VGGT-Omega](THIRD_PARTY_NOTICES.md#research-models) and their outputs are restricted to noncommercial research. The plugin code remains [GPL-3.0-or-later](LICENSE).

## Choose a model

| Model | Capture Bridge inference |
| --- | --- |
| [LoopMap](https://github.com/facebookresearch/loopmap/tree/551a64e4ec9ec6f1b6e22516589888ed719cee05)<br>4.58 GB | Four passes. Each panorama batch holds up to 96 views, or 16 six-face or 12 eight-view groups. |
| [VGGT-Omega](https://github.com/facebookresearch/vggt-omega/tree/48b23c8ce72c9a8fcf987f0d7f43d8e4870759f6)<br>1B-512 · 4.58 GB | One pass with depth confidence. Up to 24 views per panorama batch. |
| [Custom model](docs/design.md) | Supply calibrated views and XYZRGB points or a COLMAP folder. |

Capture Bridge runs the official models locally. A full panorama uses six overlapping faces. Original MAX2 footage also supports [SplatRig seam avoidance](docs/design.md#panoramas). The bridge uses a 512 px long edge for up to 24 views and 384 px for larger jobs. Request [LoopMap](https://huggingface.co/facebook/loopmap) and [VGGT-Omega](https://huggingface.co/facebook/VGGT-Omega) separately.

## Tool guide

| Tool or action | When to use it | What it does |
| --- | --- | --- |
| [ffprobe and FFmpeg](docs/setup.md#media-tools) | Video or panoramas | ffprobe checks media properties. FFmpeg extracts video frames at the selected sample rate. |
| [LoopMap or VGGT-Omega](docs/setup.md#local-models) | Reconstruct from images | Both estimate camera poses and depth to build a colored point cloud. Both models align overlapping batches automatically for regular and 360° inputs. |
| Studio SLAM | Long video, panoramas or overlapping clips | Tracks cameras, selects keyframes and exports COLMAP without Meta weights. |
| [prior-pose-refine](docs/setup.md#pose-refinement) | Pose refinement for regular or panoramic inputs | Selects covisible images and aligns the refined cameras to the original coordinate frame. |
| [COLMAP 4.x CLI](docs/setup.md#install-colmap) | Alongside prior-pose-refine | Matches features, triangulates 3D points and jointly adjusts cameras and points. Uses CUDA automatically when available, with CPU fallback. |
| [RoMa v2 seeds](docs/setup.md#enhancements) | Add points while keeping camera poses fixed | PyCOLMAP reads the camera poses. RoMa matches views. Only points that pass geometric checks are added. |
| COLMAP dataset → Check dataset | Reuse an existing reconstruction | Checks the folder containing `images/` and `sparse/0/`. No COLMAP installation required. |
| Studio Capture | Review masks or tracking during playback | Updates poses and points from a recording. Live camera input is pending. |
| Start training | After importing and inspecting the scene | Starts 3DGS training in LichtFeld Studio. |

[Validation](docs/design.md#verification) covers both official checkpoints, COLMAP import and 3DGS training. Original X5/X6 footage remains untested.
