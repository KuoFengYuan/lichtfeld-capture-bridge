# Capture Bridge for LichtFeld Studio

[繁體中文](README.zh-TW.md) · [Setup](docs/setup.md) · [Adapters](docs/design.md) · [Licenses](THIRD_PARTY_NOTICES.md)

Turn photos, video or 360° captures into a [COLMAP dataset](https://colmap.github.io/format.html). Inspect cameras and colored points in [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio), then start 3D Gaussian Splatting (3DGS) training.

## Panel guide

[Install on Linux or Windows](docs/setup.md#install) · [Set up the model](docs/setup.md#local-models). Open **Capture Bridge** in an empty project.

| Panel | Action |
| --- | --- |
| 1. Capture | **Source → Photos → Folder**. For **Video**, choose **File** and set **Sample FPS** under Reconstruction. |
| 2. Reconstruction | Select **Engine → LoopMap** and confirm **Research use**. Keep **Enhancement → Off** for a preview or choose [**Pose refinement**](docs/setup.md#pose-refinement). |
| Run | **Frame limit** caps the total at 600 by default. Click **Reconstruct** and follow the automatic batch counter. |
| 3. Import | Review cameras and points after automatic import. If prompted, open an empty project and click **Import dataset**. |
| 4. Gaussian splats | For native pose refinement, enable **Undistort** in Studio before clicking **Start training**. |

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
| [LoopMap](https://github.com/facebookresearch/loopmap/tree/551a64e4ec9ec6f1b6e22516589888ed719cee05)<br>4.58 GB | Four passes per batch. Up to 600 ordered photos or video frames with automatic batching, 16 full panoramas, or 12 MAX2 seam-safe groups. |
| [VGGT-Omega](https://github.com/facebookresearch/vggt-omega/tree/48b23c8ce72c9a8fcf987f0d7f43d8e4870759f6)<br>1B-512 · 4.58 GB | One pass with depth confidence. Up to 24 photos, 4 full panoramas or 3 MAX2 seam-safe groups. |
| [Custom model](docs/design.md) | Supply calibrated views and XYZRGB points or a COLMAP folder. |

Capture Bridge runs the official models locally. A full panorama uses six overlapping faces. Original MAX2 footage also supports [SplatRig seam avoidance](docs/design.md#panoramas). The bridge uses a 512 px long edge for up to 24 views and 384 px for larger jobs. Request [LoopMap](https://huggingface.co/facebook/loopmap) and [VGGT-Omega](https://huggingface.co/facebook/VGGT-Omega) separately.

## Other workflows

- **Existing COLMAP export** — Select **COLMAP dataset → Check dataset** and choose the folder containing `images/` and `sparse/0/`.
- **Sparse reconstruction** — Use **Studio SLAM** without the Meta checkpoints.
- **Playback tracking** — Choose **Video → Track video in Studio Capture** to see pose and point updates from a recording. Live camera input is pending.

[Validation](docs/design.md#verification) covers both official checkpoints, COLMAP import and 3DGS training. Original X5/X6 footage remains untested.
