# Licenses and attribution

English · [繁體中文](THIRD_PARTY_NOTICES.zh-TW.md)

Capture Bridge is an independent plugin for LichtFeld Studio. Project and camera names identify compatibility. No sponsorship or endorsement is implied. The source is offered under [GPL-3.0-or-later](LICENSE). This license permits commercial use of the plugin code. It grants no rights to external models, recordings or trademarks.

## Disclaimer for noncommercial research and experiments

This project is intended for noncommercial research and experimentation. The [GPL](LICENSE) governs use and distribution of the plugin code. To the extent permitted by law, the plugin is provided as is, without guarantees of accuracy, completeness or fitness for a particular purpose. See GPL sections 15 and 16 for warranty and liability terms.

Camera trajectories can drift. Depth maps and point clouds may have only relative scale. Keep the original captures and verify results against independent measurements. Do not rely on the output alone for surveying or safety decisions.

## What ships

The plugin package contains the bridge source, manifest, documentation and license. No Studio binary, other plugin source, model code, checkpoints, FFmpeg executable, camera SDK, raw media or trained scene is included. Keep this notice and the GPL text with redistributed copies. Preserve relevant attribution, identify modifications and comply with the GPL corresponding-source requirements when conveying builds.

## Host and optional worker

- [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/LICENSE) is GPL-3.0-or-later with a specific [NVIDIA GPU library exception](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/LICENSE-EXCEPTION.txt). The host exception is specific to its terms. Review it before redistributing a host build.
- Host components [AnyCalib](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/external/anycalib/MODEL_CARD.md) and [DA3METRIC-LARGE](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/external/da3/MODEL_CARD.md) are identified by the host as Apache-2.0 for code and weights. Studio SLAM requests sparse tracking with dense depth disabled. The separate native Capture playback route uses Studio settings.
- The checkout downloader uses [Hugging Face Hub](https://github.com/huggingface/huggingface_hub) ([Apache-2.0](https://github.com/huggingface/huggingface_hub/blob/main/LICENSE)). [Checkpoint pins](worker/checkpoints.py) use the official file sizes and SHA-256 values. The ZIP omits the downloader.
- The local worker uses [PyTorch](https://github.com/pytorch/pytorch/blob/v2.9.1/LICENSE) (BSD), [SciPy](https://github.com/scipy/scipy/blob/v1.15.3/LICENSE.txt) (BSD), [OpenCV](https://github.com/opencv/opencv/blob/4.11.0/LICENSE) (Apache-2.0), [einops](https://github.com/arogozhnikov/einops/blob/main/LICENSE) (MIT), [Safetensors](https://github.com/huggingface/safetensors/blob/main/LICENSE) (Apache-2.0), NumPy and Pillow. GPU runtimes, drivers and wheels have separate terms, including the [CUDA EULA](https://docs.nvidia.com/cuda/eula/).
- The six-face and optional dual-lens sampling directions reference [KuoFengYuan's SplatRig layout](https://github.com/KuoFengYuan/splatrig/blob/7c446a5f52be8e59b2219935479d357217aa1199/src/splatrig/panorama.py) ([MIT](https://github.com/KuoFengYuan/splatrig/blob/7c446a5f52be8e59b2219935479d357217aa1199/LICENSE)). Capture Bridge implements its own resampling, orientation consensus, depth sampling and export. It runs the official model APIs unmodified in a separate process. No other plugin is required.

## Research models

| Materials | Source | Model repository | Terms |
| --- | --- | --- | --- |
| Meta VGGT-Omega | [Source license](https://github.com/facebookresearch/vggt-omega/blob/48b23c8ce72c9a8fcf987f0d7f43d8e4870759f6/LICENSE) | [Weight agreement](https://huggingface.co/facebook/VGGT-Omega/blob/1041e80fc0e911235d3426b0a3d9a81075111a53/LICENSE.txt) | FAIR Noncommercial Research License v1 and Acceptable Use Policy |
| Meta LoopMap | [Source license](https://github.com/facebookresearch/loopmap/blob/551a64e4ec9ec6f1b6e22516589888ed719cee05/LICENSE) | [Weight agreement](https://huggingface.co/facebook/loopmap/blob/62fda9617533dc0da792a8ac0062b5fb86dfd051/LICENSE) | FAIR Noncommercial Research License v1 and Acceptable Use Policy |
| DINOv3 | [DINOv3 License](https://github.com/facebookresearch/dinov3/blob/main/LICENSE.md) | [DINOv3](https://github.com/facebookresearch/dinov3) | Separate encoder terms and attribution where applicable |
| Solv3R (external experiment only) | [Apache-2.0](https://github.com/ubc-vision/solv3r/blob/c3851d30fa5c8574352d6b2e1144b5b25143640d/LICENSE) | [NVIDIA License §3.3](https://github.com/ubc-vision/solv3r/blob/c3851d30fa5c8574352d6b2e1144b5b25143640d/LICENSES/NVIDIA-LICENSE.txt) | Weights and derivatives are limited to noncommercial research and evaluation. The plugin does not include this model. |

### Using LoopMap and VGGT-Omega

Request access separately for each model and review the applicable [FAIR license and Acceptable Use Policy](https://github.com/facebookresearch/loopmap/blob/551a64e4ec9ec6f1b6e22516589888ed719cee05/LICENSE). Local tests used both verified checkpoints.

| Activity | Terms and practical guidance |
| --- | --- |
| Research experiments | The FAIR definition and §1.b.i limit use to noncommercial research. Qualifying experiments can compare camera poses, depth and 3DGS reconstruction quality. |
| COLMAP and 3DGS | The use restriction covers outputs such as camera estimates, depth and points. Format conversion, pose refinement and 3DGS training with these results grant no commercial rights. Keep a record of the model, revision and license source. |
| Products and paid services | This license prohibits commercial use of the models and their outputs, including in commercial products, paid reconstruction services and commercial client deliverables. Obtain separate rights for those uses. |
| Publication and redistribution | Acknowledge the research materials in publications. Distribute covered materials or their derivatives under the same agreement and include a copy (§1.b.ii–iii). Check rights to the source data and results before sharing datasets or scenes. |

For custom models, check the terms for code, weights and outputs separately. This summary is for guidance. The original agreements govern each component.

## Media tools and data

[FFmpeg](https://ffmpeg.org/legal.html) is generally LGPL-2.1-or-later. Enabling GPL components such as libx264 changes the applicable terms for the executable. Check the actual build with `ffmpeg -L` and `ffmpeg -buildconf`. The tested Vulkan filter comes from [FFmpeg source](https://github.com/FFmpeg/FFmpeg/tree/dfcf3ed575c58cecdbe01bdc9c3f96dc5d77c734). External encoders, codec patent rights and camera software have separate conditions.

[COLMAP](https://colmap.github.io/format.html) defines the dataset format. Development uses [NumPy](https://github.com/numpy/numpy/blob/main/LICENSE.txt) (BSD) and [Pillow](https://github.com/python-pillow/Pillow/blob/main/LICENSE) (MIT-CMU) for projection, export and the optional synthetic generator.

GoPro Player and Insta360 Studio are vendor products under their respective terms. This plugin does not bundle or automate them. [Insta360 X5 file formats](https://onlinemanual.insta360.com/x5/en-us/operating-tutorials/storage/fileformat) and [X6 transfer guidance](https://onlinemanual.insta360.com/x6/en-us/camera/file-transfer-footage-management/connecting-to-studio-and-transferring-files) are operational references. Use recordings you are entitled to process. Keep people, location metadata, reconstruction outputs and logs private unless sharing is authorized.
