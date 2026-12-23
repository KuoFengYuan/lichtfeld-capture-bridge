# Capture Bridge for LichtFeld Studio

**English** · [繁體中文](README.zh-TW.md) · [Setup](docs/setup.md) · [Model adapters](docs/design.md) · [Licenses](THIRD_PARTY_NOTICES.md)

Turn photos or video into a trainable [COLMAP dataset](https://colmap.github.io/format.html) inside [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio). Choose a model, inspect the cameras and seed points, then start 3D Gaussian Splatting (3DGS) training.

**Photos / video / 360° → model → cameras + colored points → COLMAP → Studio 3DGS**

## Choose a model

| Engine | Inference | Checkpoint on disk | Fast preset | Max views / panoramas |
| --- | --- | ---: | --- | ---: |
| [LoopMap](https://github.com/facebookresearch/loopmap/tree/7b8a2a7762b6545a3fb1912db3787881d6349a1a) | Iterative pose and depth refinement | 4.58 GB | 384 px, 2 passes | 48 / 6 |
| [VGGT-Omega 1B-512](https://github.com/facebookresearch/vggt-omega/tree/48b23c8ce72c9a8fcf987f0d7f43d8e4870759f6) | One global pass for cameras, depth and confidence | 4.58 GB | 384 px, 1 pass | 32 / 4 |
| [Custom model](docs/design.md) | Return calibrated views and XYZRGB points or a COLMAP folder | Provider-defined | Provider-defined | Provider-defined |

Settings come from [FeedForward 1.3.0](https://github.com/Draftmode25/FeedForward-for-LichtFeld-Studio/blob/c537fd1cc013056eecde43034dd99f284b770300/backends/__init__.py). Each panorama uses eight views. Checkpoint size excludes runtime memory. Both Meta models require authorized weights and are restricted to noncommercial research.

## Get started

1. Run `python3 package_plugin.py`. Extract `dist/lichtfeld_capture_bridge.zip` into `~/.lichtfeld/plugins/`. In **Plugin Marketplace**, load **Capture Bridge**.
2. For LoopMap or VGGT-Omega, [set up FeedForward](https://github.com/Draftmode25/FeedForward-for-LichtFeld-Studio/blob/c537fd1cc013056eecde43034dd99f284b770300/SETUP.md) separately. Open an empty project and select a source, workspace and engine.
3. Choose **Reconstruct → Import dataset**. Review the scene and training settings, then click **Start training**.

| Other paths | Action |
| --- | --- |
| Already have a model export | **COLMAP dataset → Check dataset**. Select the folder containing `images/` and `sparse/0/`. |
| No model weights | Select **Studio SLAM** for sparse reconstruction. |
| Watch tracking during playback | **Video → Track video in Studio Capture** hands a recording to Studio for pose and point updates. Live camera input is pending. |

[Validation](docs/design.md) covers native captures, a custom adapter and synthetic predictions exported through FeedForward. Gated model inference and original X5/X6 recordings remain untested.

Independent community plugin · [GPL-3.0-or-later](LICENSE)
