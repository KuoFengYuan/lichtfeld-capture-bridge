# Capture Bridge for LichtFeld Studio

[繁體中文](README.zh-TW.md) · [Setup](docs/setup.md) · [Adapters](docs/design.md) · [Licenses](THIRD_PARTY_NOTICES.md)

Turn photos, video or 360° captures into a [COLMAP dataset](https://colmap.github.io/format.html). Inspect cameras and colored points in [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio), then start 3D Gaussian Splatting (3DGS) training.

> **Disclaimer · Noncommercial research and experiments**
>
> This experimental plugin is provided as is, without warranty to the extent permitted by law. Verify poses, scale and geometry independently.
>
> [LoopMap and VGGT-Omega](THIRD_PARTY_NOTICES.md#research-models) and their outputs are restricted to noncommercial research. The plugin code remains [GPL-3.0-or-later](LICENSE).

## Choose a model

| Model | Capture Bridge inference |
| --- | --- |
| [LoopMap](https://github.com/facebookresearch/loopmap/tree/551a64e4ec9ec6f1b6e22516589888ed719cee05)<br>4.58 GB | Four passes. Up to 48 photos, 16 full panoramas or 12 MAX2 seam-safe groups. |
| [VGGT-Omega](https://github.com/facebookresearch/vggt-omega/tree/48b23c8ce72c9a8fcf987f0d7f43d8e4870759f6)<br>1B-512 · 4.58 GB | One pass with depth confidence. Up to 24 photos, 4 full panoramas or 3 MAX2 seam-safe groups. |
| [Custom model](docs/design.md) | Supply calibrated views and XYZRGB points or a COLMAP folder. |

Capture Bridge runs the official models locally. A full panorama uses six overlapping faces. Original MAX2 footage also supports [SplatRig seam avoidance](docs/design.md#panoramas). The bridge uses a 512 px long edge for up to 24 views and 384 px for larger jobs. Request [LoopMap](https://huggingface.co/facebook/loopmap) and [VGGT-Omega](https://huggingface.co/facebook/VGGT-Omega) separately.

## Get started

1. Run `python3 package_plugin.py`. [Install the ZIP](docs/setup.md#install) from `dist/` and load **Capture Bridge** in **Plugin Marketplace**.
2. [Set up the local model environment](docs/setup.md#local-models) and select your authorized checkpoint. Open an empty project and choose your source, workspace and engine.
3. Choose **Reconstruct → Import dataset**. Review the scene and training settings, then click **Start training**.

## Other workflows

- **Existing COLMAP export** — Select **COLMAP dataset → Check dataset** and choose the folder containing `images/` and `sparse/0/`.
- **Sparse reconstruction** — Use **Studio SLAM** without the Meta checkpoints.
- **Playback tracking** — Choose **Video → Track video in Studio Capture** to see pose and point updates from a recording. Live camera input is pending.

[Validation](docs/design.md#verification) covers both official checkpoints, COLMAP import and 3DGS training. Original X5/X6 footage remains untested.
