# Capture Bridge for LichtFeld Studio

[繁體中文](README.zh-TW.md) · [Setup](docs/setup.md) · [Adapters](docs/design.md) · [Licenses](THIRD_PARTY_NOTICES.md)

Turn photos, video or 360° captures into a [COLMAP dataset](https://colmap.github.io/format.html). Inspect cameras and colored points in [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio), then start 3D Gaussian Splatting (3DGS) training.

> **Disclaimer · Noncommercial research and experiments**
>
> This experimental plugin is provided as is, without warranty to the extent permitted by law. Verify poses, scale and geometry independently.
>
> [LoopMap and VGGT-Omega](THIRD_PARTY_NOTICES.md#research-models) and their outputs are restricted to noncommercial research. The plugin code remains [GPL-3.0-or-later](LICENSE).

## Choose a model

| Model | Inference and Fast preset limits |
| --- | --- |
| [LoopMap](https://github.com/facebookresearch/loopmap/tree/7b8a2a7762b6545a3fb1912db3787881d6349a1a)<br>4.58 GB | Refines camera poses and depth in two passes at 384 px.<br>Up to 48 views or 6 panoramas. |
| [VGGT-Omega](https://github.com/facebookresearch/vggt-omega/tree/48b23c8ce72c9a8fcf987f0d7f43d8e4870759f6)<br>1B-512 · 4.58 GB | Estimates cameras, depth and confidence in one pass at 384 px.<br>Up to 32 views or 4 panoramas. |
| [Custom model](docs/design.md) | Supply calibrated views and XYZRGB points or a COLMAP folder. The provider sets the limits. |

[FeedForward 1.3.0](https://github.com/Draftmode25/FeedForward-for-LichtFeld-Studio/blob/c537fd1cc013056eecde43034dd99f284b770300/backends/__init__.py) uses eight views per panorama. Sizes refer to files on disk. Request weights separately for [LoopMap](https://huggingface.co/facebook/loopmap) and [VGGT-Omega](https://huggingface.co/facebook/VGGT-Omega).

## Get started

1. Run `python3 package_plugin.py`. [Install the ZIP](docs/setup.md#install) from `dist/` and load **Capture Bridge** in **Plugin Marketplace**.
2. For either Meta model, [set up FeedForward](https://github.com/Draftmode25/FeedForward-for-LichtFeld-Studio/blob/c537fd1cc013056eecde43034dd99f284b770300/SETUP.md). Open an empty project and select a source, workspace and engine.
3. Choose **Reconstruct → Import dataset**. Review the scene and training settings, then click **Start training**.

## Other workflows

- **Existing COLMAP export** — Select **COLMAP dataset → Check dataset** and choose the folder containing `images/` and `sparse/0/`.
- **Sparse reconstruction** — Use **Studio SLAM** without the Meta checkpoints.
- **Playback tracking** — Choose **Video → Track video in Studio Capture** to see pose and point updates from a recording. Live camera input is pending.

[Validation](docs/design.md#verification) covers real phone captures, native reconstruction, a custom adapter and synthetic FeedForward exports. Gated model inference and original X5/X6 footage remain untested.
