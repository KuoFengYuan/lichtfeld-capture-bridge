# Capture Bridge for LichtFeld Studio

[繁體中文](README.zh-TW.md) · [Release v0.2.1](https://github.com/KuoFengYuan/lichtfeld-capture-bridge/releases/tag/v0.2.1) · [Setup](docs/setup.md) · [Adapters](docs/design.md) · [Licenses](THIRD_PARTY_NOTICES.md)

Turn photos, video or 360° captures into a [COLMAP dataset](https://colmap.github.io/format.html). Inspect cameras and colored points in [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio), then start 3D Gaussian Splatting (3DGS) training.

## Panel guide

[Install Capture Bridge](docs/setup.md#install) and [set up your model](docs/setup.md#local-models). Open **Capture Bridge** in an empty Studio project.

| Photos · All views | Video · First 60 samples |
| --- | --- |
| ![LoopMap with Photos, Pose refinement and Frame Limit set to All](docs/media/panel-guide.png) | ![VGGT-Omega with Video, Sample FPS set to 2 and a custom limit of 60 frames](docs/media/panel-video.png) |

1. Choose a **Source**. For **Photos**, select a folder with overlapping images numbered in capture order. For **Video**, select a file and set **Start (s)** and **Sample FPS**.
2. Choose **LoopMap** or **VGGT-Omega** under **Engine**. Read the [model terms](THIRD_PARTY_NOTICES.md#research-models). Check **Research use** only if your project meets those terms. Leave **Checkpoint** blank for the default weights.
3. Leave **Enhancement** set to **Off** for a first pass. To match the indoor example, [install COLMAP](docs/setup.md#install-colmap), [set up pose refinement](docs/setup.md#pose-refinement), and choose **Pose refinement**.
4. Click **Reconstruct**. The panel shows the total views and current batch. Both models size batches to fit available GPU memory and retry with smaller batches if needed.
5. Inspect the cameras and point cloud after import. If prompted, open an empty project and click **Import dataset**. For refined OPENCV cameras, enable **Undistort** in Studio's training panel. Return to Capture Bridge and click **Start training** when ready.

**Advanced → Frame Limit** controls the total input. **All** uses every eligible photo or video sample. For the video preview above, choose **Custom** and enter **60** in **Max frames**. At 2 fps this covers 0 to 29.5 seconds. The worker chooses the batch size separately.

<details>
<summary><strong>Panel settings and defaults</strong> · Source, engine, enhancements, frame limits, and actions</summary>

These defaults apply to a fresh Capture Bridge panel. Controls change with the source and engine.

| Capture and reconstruction | Default | What to choose |
| --- | --- | --- |
| **Source** | **Photos** | Choose **Video** for a regular recording. Use **360 photos** or **360 video** for panoramas. Choose **COLMAP dataset** to import an existing reconstruction. |
| **Folder** or **File** | Empty | Click **Browse**. For photos, select a folder containing at least two overlapping views. The worker reads supported files in that folder in natural filename order, such as 2 before 10. For video, select one file. |
| **Custom workspace** | Off | **Output** shows the destination beside your source. Enable this option to set **Workspace** on a different drive. Keep it outside the source folder. Use the same workspace to reuse matching batches. |
| **Engine** | **LoopMap** | LoopMap runs four passes per batch. **VGGT-Omega** runs one and estimates depth confidence. **Studio SLAM** uses Studio's tracker. Installed providers may add choices. |
| **Research use** | Unchecked | Confirm only after reviewing the selected model's terms. Each local research model requires its own confirmation. |
| **Checkpoint** | Empty | Leave blank for the installed weights. To override them, select the verified weight file for the chosen model. |
| **Enhancement** | **Off** | Use **Off** for a first pass. **RoMa v2 seeds** adds verified points while keeping the cameras fixed. **Pose refinement** prepares up to four high-resolution images at once, then adjusts cameras and merges points using COLMAP. It needs at least three overlapping views from one lens and is available for ordinary photos and video. |

The following sampling settings apply to LoopMap and VGGT-Omega.

| Sampling and progress | Default | Effect |
| --- | --- | --- |
| **Start (s)** | 0 | Start video sampling this many whole seconds into the clip. Use a nonnegative value. |
| **Sample FPS** | 2 | Select 1 to 30 samples per second, capped at the source rate. Increase it for fast motion. Lower it for slow footage to reduce processing time. |
| **Advanced → Frame Limit** | **All** | Use every supported photo or every sampled frame through the end of the clip. **Custom** takes the first N inputs. Each model remembers separate photo and video choices while the panel stays open. |
| **Max frames** | 100 when switching to **Custom** | Enter at least 2. With **Start (s)** at 0, **Sample FPS** at 2 and **Max frames** at 60, **Requested span** shows 0 to 29.5 seconds. A shorter clip yields fewer samples. |
| **Batching · Automatic** | Read-only | The GPU budget controls each batch. Overlapping views can appear in several batches. Each input appears once in the output. |
| **Frame limit** for 360° | Model maximum | Counts complete capture groups. For six faces per panorama, the limits are 16 groups with LoopMap and 4 with VGGT-Omega. |
| **Avoid MAX2 seams** | Off | For original MAX2 video, use eight lens views per group. This omits parts of the sphere, including the ground. Limits are 12 groups with LoopMap and 3 with VGGT-Omega. |

**Reconstruct** runs the chosen engine. **Cancel reconstruction** stops the job. Run it again with the same inputs and workspace to reuse completed batches. **Track video in Studio Capture** opens a separate tracking session for ordinary video. **Check dataset** validates an existing COLMAP folder. **Import dataset** loads the result into an empty project. **Start training** begins 3DGS training with Studio's current settings.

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
| [LoopMap](https://github.com/facebookresearch/loopmap/tree/551a64e4ec9ec6f1b6e22516589888ed719cee05)<br>4.58 GB | Four passes per batch. Automatic batches for photos and video. Up to 16 full panoramas or 12 MAX2 seam-safe groups. |
| [VGGT-Omega](https://github.com/facebookresearch/vggt-omega/tree/48b23c8ce72c9a8fcf987f0d7f43d8e4870759f6)<br>1B-512 · 4.58 GB | One pass per batch with depth confidence. Automatic batches for photos and video. Up to 4 full panoramas or 3 MAX2 seam-safe groups. |
| [Custom model](docs/design.md) | Supply calibrated views and XYZRGB points or a COLMAP folder. |

Capture Bridge runs the official models locally. A full panorama uses six overlapping faces. Original MAX2 footage also supports [SplatRig seam avoidance](docs/design.md#panoramas). The bridge uses a 512 px long edge for up to 24 views and 384 px for larger jobs. Request [LoopMap](https://huggingface.co/facebook/loopmap) and [VGGT-Omega](https://huggingface.co/facebook/VGGT-Omega) separately.

## Tool guide

| Tool or action | When to use it | What it does |
| --- | --- | --- |
| [ffprobe and FFmpeg](docs/setup.md#media-tools) | Video or panoramas | ffprobe checks media properties. FFmpeg extracts video frames at the selected sample rate. |
| [LoopMap or VGGT-Omega](docs/setup.md#local-models) | Reconstruct from images | Both estimate camera poses and depth to build a colored point cloud. Both models align overlapping batches automatically for photos and video. |
| Studio SLAM | Reconstruct without Meta weights | Tracks the camera and builds a sparse point cloud. |
| [prior-pose-refine](docs/setup.md#pose-refinement) | **Pose refinement** for photos or video | Selects image pairs using camera positions and shared points. Merges the original and new points after refinement. |
| [COLMAP 4.x CLI](docs/setup.md#install-colmap) | Alongside prior-pose-refine | Matches features, triangulates 3D points and jointly adjusts cameras and points. Uses CUDA automatically when available, with CPU fallback. |
| [RoMa v2 seeds](docs/setup.md#enhancements) | Add points while keeping camera poses fixed | PyCOLMAP reads the camera poses. RoMa matches views. Only points that pass geometric checks are added. |
| COLMAP dataset → Check dataset | Reuse an existing reconstruction | Checks the folder containing `images/` and `sparse/0/`. No COLMAP installation required. |
| Video → Track video in Studio Capture | Follow tracking during playback | Updates poses and points from a recording. Live camera input is pending. |
| Start training | After importing and inspecting the scene | Starts 3DGS training in LichtFeld Studio. |

[Validation](docs/design.md#verification) covers both official checkpoints, COLMAP import and 3DGS training. Original X5/X6 footage remains untested.
