# Capture Bridge for LichtFeld Studio

[繁體中文](README.zh-TW.md) · [Setup](docs/setup.md) · [Adapters](docs/design.md) · [Licenses](THIRD_PARTY_NOTICES.md)

Turn photos, video or 360° captures into a [COLMAP dataset](https://colmap.github.io/format.html). Inspect cameras and colored points in [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio), then start 3D Gaussian Splatting (3DGS) training.

## Panel guide

[Install on Linux or Windows](docs/setup.md#install) · [Set up the model](docs/setup.md#local-models). Open **Capture Bridge** in an empty project.

[Tool guide](README.md#tool-guide) · Optional refinement · [Install or build COLMAP](docs/setup.md#install-colmap) → [Set up pose refinement](docs/setup.md#pose-refinement)

![Choose photos, confirm research use, select pose refinement and reconstruct. Check the batch counter, enable Undistort and start training.](docs/media/panel-guide.png)

**LoopMap and VGGT-Omega use all selected photos or sampled video frames by default.** Keep neighboring shots in capture order with enough overlap to recognize the same features.

- **Photos** uses every supported image in the folder, sorted by filename in natural order (2 before 10).
- **Video** samples from **Start (s)** to the end at **Sample FPS**, up to the source frame rate.
- **For a preview**, choose **Advanced → Frame Limit → Custom** and enter **Max frames** (at least 2). This uses the first N photos or samples. Leave **Enhancement** off for a faster preview. Choose **All** to restore the default.

The worker chooses a batch size from available GPU memory and retries with smaller batches if inference runs out of VRAM. Long sequences are aligned in overlapping sections. Leave disk space for temporary data, output files and a private batch cache. [How to reuse or clear cached predictions](docs/setup.md#select-a-range).

Inspect the cameras and points after import. If prompted, open an empty project and click **Import dataset**.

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
| [COLMAP 4.x CLI](docs/setup.md#install-colmap) | Alongside prior-pose-refine | Matches features, triangulates 3D points and jointly adjusts cameras and points. A CPU build works. |
| [RoMa v2 seeds](docs/setup.md#enhancements) | Add points while keeping camera poses fixed | PyCOLMAP reads the camera poses. RoMa matches views. Only points that pass geometric checks are added. |
| COLMAP dataset → Check dataset | Reuse an existing reconstruction | Checks the folder containing `images/` and `sparse/0/`. No COLMAP installation required. |
| Video → Track video in Studio Capture | Follow tracking during playback | Updates poses and points from a recording. Live camera input is pending. |
| Start training | After importing and inspecting the scene | Starts 3DGS training in LichtFeld Studio. |

[Validation](docs/design.md#verification) covers both official checkpoints, COLMAP import and 3DGS training. Original X5/X6 footage remains untested.
