# Licenses and attribution

English · [繁體中文](THIRD_PARTY_NOTICES.zh-TW.md)

Capture Bridge is an independent plugin for LichtFeld Studio. Project and camera names identify compatibility. No sponsorship or endorsement is implied. The source is offered under [GPL-3.0-or-later](LICENSE). This license permits commercial use of the plugin code. It grants no rights to external models, recordings or trademarks.

## What ships

The plugin package contains the bridge source, manifest, documentation and license. No Studio binary, other plugin source, model code, checkpoints, FFmpeg executable, camera SDK, raw media or trained scene is included. Keep this notice and the GPL text with redistributed copies. Preserve relevant attribution, identify modifications and comply with the GPL corresponding-source requirements when conveying builds.

## Host and optional worker

- [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/LICENSE) is GPL-3.0-or-later with a specific [NVIDIA GPU library exception](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/LICENSE-EXCEPTION.txt). The host exception is specific to its terms. Review it before redistributing a host build.
- Host components [AnyCalib](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/external/anycalib/MODEL_CARD.md) and [DA3METRIC-LARGE](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/external/da3/MODEL_CARD.md) are identified by the host as Apache-2.0 for code and weights. Studio SLAM requests sparse tracking with dense depth disabled. The separate native Capture playback route uses Studio settings.
- The optional checkout downloader uses [Hugging Face Hub](https://github.com/huggingface/huggingface_hub) 1.0 or later ([Apache-2.0](https://github.com/huggingface/huggingface_hub/blob/main/LICENSE)). Its revisions, sizes and SHA-256 values come from the FeedForward registry below. The ZIP omits the downloader.
- [FeedForward for LichtFeld Studio](https://github.com/Draftmode25/FeedForward-for-LichtFeld-Studio/tree/c537fd1cc013056eecde43034dd99f284b770300), © 2026 Joshua Trapani (Draftmode25), is GPL-3.0-or-later. Its worker handles inference, rig fitting and COLMAP export on the optional route. Capture Bridge uses its active plugin interface. No patches to FeedForward are bundled.
- For exact dependency versions and notices see [FeedForward third-party notices](https://github.com/Draftmode25/FeedForward-for-LichtFeld-Studio/blob/c537fd1cc013056eecde43034dd99f284b770300/THIRD_PARTY_NOTICES.md). These include PyTorch and torchvision (BSD-style), NumPy and SciPy (BSD), Pillow (MIT-CMU), OpenCV (Apache-2.0 with separate wheel notices), Hugging Face Hub and Safetensors (Apache-2.0), Triton (MIT) and optional PyCOLMAP (BSD-3-Clause core). GPU libraries, drivers and wheel contents have their own conditions. See the [CUDA EULA](https://docs.nvidia.com/cuda/eula/). Optional segmentation packages are not requested by the bridge.

## Research models

| Materials | Source | Model repository | Terms |
| --- | --- | --- | --- |
| Meta VGGT-Omega | [Source license](https://github.com/facebookresearch/vggt-omega/blob/48b23c8ce72c9a8fcf987f0d7f43d8e4870759f6/LICENSE) | [Weight agreement](https://huggingface.co/facebook/VGGT-Omega/blob/1041e80fc0e911235d3426b0a3d9a81075111a53/LICENSE.txt) | FAIR Noncommercial Research License v1 and Acceptable Use Policy |
| Meta LoopMap | [Source license](https://github.com/facebookresearch/loopmap/blob/7b8a2a7762b6545a3fb1912db3787881d6349a1a/LICENSE) | [Weight agreement](https://huggingface.co/facebook/loopmap/blob/62fda9617533dc0da792a8ac0062b5fb86dfd051/LICENSE) | FAIR Noncommercial Research License v1 and Acceptable Use Policy |
| DINOv3 | [DINOv3 License](https://github.com/facebookresearch/dinov3/blob/main/LICENSE.md) | [FeedForward bundled legal text](https://github.com/Draftmode25/FeedForward-for-LichtFeld-Studio/blob/c537fd1cc013056eecde43034dd99f284b770300/LICENSES/DINOv3-License.txt) | Separate encoder terms and attribution where applicable |

Review the current access agreement before obtaining any checkpoint. Gated files may require approval. The checkpoint links above follow the upstream release's pinned records. No gated weights were retrieved or independently verified for this release. LoopMap includes VGGT-Omega functionality in its own model.

Under FAIR section 1.b, research materials and their outputs or results are limited to noncommercial research uses as defined by the agreement. This includes camera estimates, depths and point data. Retain notices and provenance with exported datasets. Do not presume a trained splat or a converted COLMAP folder is free to reuse or redistribute. Review downstream rights before sharing. Acknowledge relevant research materials in publications. Supply the agreement and apply its distribution terms when distributing covered materials or derivatives. Follow the acceptable use policy and applicable law. Separate permission is needed for uses outside the grant.

## Media tools and data

[FFmpeg](https://ffmpeg.org/legal.html) is generally LGPL-2.1-or-later. Enabling GPL components such as libx264 changes the applicable terms for the executable. Check the actual build with `ffmpeg -L` and `ffmpeg -buildconf`. The tested Vulkan filter comes from [FFmpeg source](https://github.com/FFmpeg/FFmpeg/tree/dfcf3ed575c58cecdbe01bdc9c3f96dc5d77c734). External encoders, codec patent rights and camera software have separate conditions.

[COLMAP](https://colmap.github.io/format.html) defines the dataset format. Development uses [NumPy](https://github.com/numpy/numpy/blob/main/LICENSE.txt) (BSD) and [Pillow](https://github.com/python-pillow/Pillow/blob/main/LICENSE) (MIT-CMU) for the optional synthetic generator.

GoPro Player and Insta360 Studio are vendor products under their respective terms. This plugin does not bundle or automate them. [Insta360 X5 file formats](https://onlinemanual.insta360.com/x5/en-us/operating-tutorials/storage/fileformat) and [X6 transfer guidance](https://onlinemanual.insta360.com/x6/en-us/camera/file-transfer-footage-management/connecting-to-studio-and-transferring-files) are operational references. Use recordings you are entitled to process. Keep people, location metadata, reconstruction outputs and logs private unless sharing is authorized.
