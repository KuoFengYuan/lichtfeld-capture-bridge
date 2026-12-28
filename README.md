# Capture Bridge for LichtFeld Studio

[繁體中文](README.zh-TW.md) · [Latest release](https://github.com/KuoFengYuan/lichtfeld-capture-bridge/releases/latest) · [Setup](docs/setup.md) · [Adapters](docs/design.md) · [Licenses](THIRD_PARTY_NOTICES.md)

Turn photos, video or 360° captures into a [COLMAP dataset](https://colmap.github.io/format.html). Inspect cameras and colored points in [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio), then start 3D Gaussian Splatting (3DGS) training.

## Panel guide

[Install Capture Bridge from source](docs/setup.md#install) and open **Capture Bridge** in an empty Studio project. The panel follows **Source → Reconstruction → Train**.

<table>
  <tr>
    <th width="33%">Photos · LoopMap</th>
    <th width="33%">360° video · LoopMap</th>
    <th width="33%">Studio SLAM progress</th>
  </tr>
  <tr valign="top">
    <td><a href="docs/media/panel-guide.png"><img src="docs/media/panel-guide.png" alt="Photo folder with pose refinement enabled"></a></td>
    <td><a href="docs/media/panel-video.png"><img src="docs/media/panel-video.png" alt="Full MAX2 recording with pose refinement, 348 panoramas and 2,088 estimated views"></a></td>
    <td><a href="docs/media/panel-slam.png"><img src="docs/media/panel-slam.png" alt="SLAM progress, speed, remaining time and recent activity"></a></td>
  </tr>
</table>

1. **Source and engine.** Choose an input below. For [LoopMap or VGGT-Omega](docs/setup.md#local-models), read the [model terms](THIRD_PARTY_NOTICES.md#research-models) and confirm **Research use**.
2. **Range and enhancement.** Start with all photos or the full video. With either local model, choose **Enhancement → Pose refinement** for any of the four inputs. [prior-pose-refine](docs/setup.md#pose-refinement) uses the images and predicted path directly.
3. **Reconstruct.** Studio loads the result in the same empty project. If you switch projects, open an empty project and click **Import dataset**.
4. **Inspect and train.** Check camera coverage and points. For OPENCV cameras, click **Enable Undistort** if prompted. Click **Start training** when ready. The result shows preparation, import, training and total time. [Compare all four inputs](docs/design.md#capture-bridge-040)

| Source | Input | Sampling with local models |
| --- | --- | --- |
| Photos | JPGs or other photos in capture order | All or first N photos |
| Video | One regular recording | Full video, time range or N frames at the selected rate |
| 360 photos | Stitched 2:1 images | All or first N panoramas, six views each |
| 360 video | Stitched 2:1 video or MAX2 `.360` | Same video controls, six views per frame or eight with MAX2 seam avoidance |

**Panoramas open with [Studio SLAM](docs/setup.md#studio-slam)**. Select **LoopMap** for direct pose prediction. It splits sequences above 96 views into overlapping batches and exports each view once. [Sampling and batch estimates](docs/setup.md#select-a-range)

**Studio SLAM on MAX2** · 173.7 s · 2K at 10 fps · RTX 5070. Median time to a training dataset fell from 88.09 s to **67.42 s** over three runs per path. Intermediate files used 78.5% less space. [View counts, PSNR and hardware](docs/design.md#studio-slam-benchmark)

**360° pose refinement** · [prior-pose-refine](https://github.com/KuoFengYuan/prior-pose-refine/tree/b4529a7ef6870d70ff111ccb4b1462b659343f3c) on the same 173.7 s recording. Mean PSNR over three training seeds. Compare within each row. All views informed reconstruction. Held-out views were excluded from 3DGS training.

| Engine | Held out | Original | Refined | Extra prep |
| --- | ---: | ---: | ---: | ---: |
| [LoopMap](docs/design.md#loopmap-360-benchmark) | 174 views | 23.385 dB | **24.056 dB** | 152.7 s |
| [Studio SLAM](docs/design.md#360-refinement-benchmark) | 138 views | 23.390 dB | **23.852 dB** | 40.8 s |

[29 unseen timestamps](docs/design.md#loopmap-360-benchmark) · We excluded these frames from reconstruction and training. With interpolated poses, LoopMap scored 19.804 → 19.764 dB and LPIPS changed from 0.305 to 0.298 (lower is better).

<details>
<summary><strong>Panel settings and defaults</strong></summary>

| Control | Default | Effect |
| --- | --- | --- |
| Engine | LoopMap for regular inputs, Studio SLAM for panoramas | Leave Checkpoint blank for installed weights. Video folders use SLAM. |
| Range | All photos or Full video | Time range excludes End. Set End to 0 to continue to the end of the clip. Frame limit caps the count. |
| Sample FPS | 2 for local models | Choose 1–30 samples per second, capped at the source rate. |
| Est. views and Batches | Automatic | Each panorama stays together. Overlap and available GPU memory affect the batch count. |
| Avoid seams | Off | Eight MAX2 views omit parts of the sphere, including the ground. |
| Enhancement | Off | [Pose refinement](docs/setup.md#pose-refinement) adjusts cameras. RoMa v2 adds points with fixed poses. SLAM panoramas also offer [face alignment and LoopMap points](docs/setup.md#360-refinement). |
| Custom output | Off | Each run has its own directory. Reuse the same workspace for matching cached batches. [Project layout](docs/setup.md#project-layout) |
| **Planned coverage** | Video with Frame limit | The estimate accounts for the remaining duration and source frame rate. At 3 fps, 12 frames span 3.67 s. MAX2 seam avoidance turns these into 96 views. |

</details>

[Compare tools](README.md#tool-guide) · [Manage disk space and reuse batches](docs/setup.md#select-a-range)

## Reconstruction examples

![LoopMap, Pose refinement and 3DGS with a progress bar for each stage of the corridor walkthrough](docs/media/corridor-881.webp)

**Corridor walkthrough** · 881 photos · 32 overlapping batches · 881 registered views

**Training hardware** · NVIDIA GeForce RTX 5070 12 GB · Intel Core Ultra 7 265K · 64 GB RAM

LoopMap ≈ 513.5 s · Pose refinement (GPU) 258.9 s · 3DGS training and saving 152.3 s · Total ≈ 15 min 25 s

**PSNR** · **29.80 dB** on 111 views held out of 3DGS training, up from 26.45 dB with LoopMap alone at the same resolution. The animation model scored 29.99 dB on its 881 training views. All runs used geometry estimated from all 881 photos. [Evaluation method and timings](docs/design.md#corridor)

---

![An indoor scan showing the LoopMap camera path, the refined point cloud, and the trained 3DGS room](docs/media/indoor-405.webp)

**Indoor scan** · 405 photos · 7 overlapping batches · 405 registered views

**Training hardware** · NVIDIA GeForce RTX 5070 Ti 16 GB · Intel Core i7-14700F · 96 GB RAM

LoopMap 166.4 s · 3DGS training 137.5 s · CPU pose refinement excluded

**PSNR** · **32.26 dB** on 51 views held out from a separate 3DGS training run · 33.36 dB on the animation model’s 405 training views. Both runs used cameras and points estimated from all 405 photos. [Evaluation method and timings](docs/design.md#indoor-scan)

---

![Seating area with the LoopMap camera path, refined point cloud and a flythrough of the trained 3DGS model](docs/media/seating-100.webp)

**Seating area** · 100 photos · 3 overlapping batches · 100 registered views

**Training hardware** · NVIDIA GeForce RTX 5070 12 GB · Intel Core Ultra 7 265K · 64 GB RAM

LoopMap 57.1 s · CPU pose refinement 31.8 s · 3DGS training and saving 165.2 s

**PSNR** · **34.07 dB** on 13 views held out of 3DGS training, up from 27.70 dB without refinement at the same resolution · 36.70 dB on the animation model’s 100 training views. All runs used geometry estimated from all 100 photos. [Evaluation method and timings](docs/design.md#seating-area)

---

![Six drone passes over Wietrznia Quarry, from LoopMap cameras and points to the trained 3DGS flyover](docs/media/wietrznia.webp)

**Wietrznia Quarry** · 48 real aerial photos · ~309 m between the farthest cameras. [Tomasz Nycz, MIT](https://github.com/merkato/odm_wietrznia/tree/f303c72a45dae2074348cfddad59b701d253a763) · [Experiment and timings](docs/design.md#wietrznia)

RTX 5070 · LoopMap 17.8 s · Refinement 11.5 s · 3DGS training 127.8 s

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
