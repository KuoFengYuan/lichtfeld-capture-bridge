# Licenses and attribution

English · [繁體中文](THIRD_PARTY_NOTICES.zh-TW.md)

Capture Bridge is an independent plugin for LichtFeld Studio. Project and camera names identify compatibility. No sponsorship or endorsement is implied. The source is offered under [GPL-3.0-or-later](LICENSE). This license permits commercial use of the plugin code. It grants no rights to external models, recordings or trademarks.

## Disclaimer for noncommercial research and experiments

This project is intended for noncommercial research and experimentation. The [GPL](LICENSE) governs use and distribution of the plugin code. To the extent permitted by law, the plugin is provided as is, without guarantees of accuracy, completeness or fitness for a particular purpose. See GPL sections 15 and 16 for warranty and liability terms.

Camera trajectories can drift. Depth maps and point clouds may have only relative scale. Keep the original captures and verify results against independent measurements. Do not rely on the output alone for surveying or safety decisions.

## What ships

The plugin package contains the bridge source, manifest, documentation and license. No Studio binary, other plugin source, model code, checkpoints, FFmpeg executable, camera SDK, raw media or trained scene is included. The user runs `install.py` to download the optional parts below from their original sources. Keep this notice and the GPL text with redistributed copies. Preserve relevant attribution, identify modifications and comply with the GPL corresponding-source requirements when conveying builds.

## Host and optional worker

- Panel captures use Capture Bridge in [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio/commit/1080732c83ed9340e41ace52ed75515011e94c49) on Linux (GPL-3.0-or-later). Forms show example paths. Progress comes from a local recording. The bridge implements its own workflow, styling and progress parsing following [Studio’s hybrid panel example](https://github.com/MrNeRF/LichtFeld-Studio/tree/1080732c83ed9340e41ace52ed75515011e94c49/docs/plugins/examples/03_hybrid_plugin).
- [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/LICENSE) is GPL-3.0-or-later with a specific [NVIDIA GPU library exception](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/LICENSE-EXCEPTION.txt). The host exception is specific to its terms. Review it before redistributing a host build.
- Host components [AnyCalib](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/external/anycalib/MODEL_CARD.md) and [DA3METRIC-LARGE](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/external/da3/MODEL_CARD.md) are identified by the host as Apache-2.0 for code and weights. Studio SLAM defaults to sparse tracking. Optional dense depth and masking use Studio’s own resources and settings.
- The checkout downloader uses [Hugging Face Hub](https://github.com/huggingface/huggingface_hub) ([Apache-2.0](https://github.com/huggingface/huggingface_hub/blob/main/LICENSE)). [Checkpoint pins](worker/checkpoints.py) use the official file sizes and SHA-256 values. The ZIP omits the downloader.
- On Linux, [the installer](install.py) downloads [micromamba 2.10.0](https://github.com/mamba-org/micromamba-releases/releases/tag/2.10.0-1) ([BSD-3-Clause](https://github.com/mamba-org/mamba/blob/main/LICENSE)) to install the [conda-forge COLMAP package](https://github.com/conda-forge/colmap-feedstock) and its dependencies, then removes it. The CUDA build includes NVIDIA libraries under their own terms. On Windows it downloads the [official COLMAP 4.1.1 archive](https://github.com/colmap/colmap/releases/tag/4.1.1). Pinned SHA-256 values cover micromamba, the Windows archive and the refinement helper.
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

## Optional enhancements

- [KuoFengYuan / prior-pose-refine](https://github.com/KuoFengYuan/prior-pose-refine/tree/b4529a7ef6870d70ff111ccb4b1462b659343f3c) (MIT) · [COLMAP / PyCOLMAP 4.1.1](https://github.com/colmap/colmap/tree/4.1.1) (BSD). The helper stays external and unmodified. The Linux and Windows adapter in `worker/native_refine.py` follows the upstream fast pipeline with automatic CUDA selection and CPU fallback in COLMAP, selective pair expansion, and native distorted image output.
- The 360° path uses KuoFengYuan’s MIT helper and COLMAP above. Capture Bridge adds virtual face weighting, pose limits and point filtering. Face alignment uses [OpenCV 4.11 SIFT](https://github.com/opencv/opencv/blob/4.11.0/modules/features2d/src/sift.dispatch.cpp) (Apache-2.0) with normalization based on [RootSIFT by Arandjelović and Zisserman, CVPR 2012](https://www.robots.ox.ac.uk/~vgg/publications/2012/Arandjelovic12/). Optional depth fusion calls the same Meta LoopMap under the research terms above.
- Evaluation only · [TorchVision 0.24.1](https://github.com/pytorch/vision/blob/v0.24.1/LICENSE) (BSD-3-Clause), [Mask R-CNN ResNet-50 FPN v2, COCO_V1](https://docs.pytorch.org/vision/0.24/models/generated/torchvision.models.detection.maskrcnn_resnet50_fpn_v2.html) estimated areas likely to contain people. The checkpoint, masks and private recording stay local.
- [Johan Edstedt et al., RoMa v2.0.0](https://github.com/Parskatt/RoMaV2/tree/6017158bfc3072fd4c5e16a0f67c34a7918375a4) (MIT) · [romav2.pt](https://github.com/Parskatt/RoMaV2/releases/tag/weights) · [Meta DINOv3 License](https://github.com/facebookresearch/dinov3/blob/adc254450203739c8149213a7a69d8d905b4fcfa/LICENSE.md). The worker redirects model loading to local files and filters correspondences before triangulation. Check the encoder terms separately.

## Office, 360° video

The project owner recorded the private 173.7 s GoPro MAX2 video. The README shows a short excerpt and renders in the 30-second opening animation for noncommercial research under the [LoopMap terms](THIRD_PARTY_NOTICES.md#research-models). The original recording, camera files and trained scenes stay local.

- Reconstruction · Capture Bridge, Meta LoopMap, prior-pose-refine and COLMAP, as cited above.
- Training and presentation · [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio/commit/1080732c83ed9340e41ace52ed75515011e94c49) (GPL-3.0-or-later) trained the scenes. [gsplat](https://github.com/nerfstudio-project/gsplat/tree/c3d59bbb54f91d1c93f1a80dc86960c696b4a059) (Apache-2.0) rendered them and FFmpeg encoded the animation.

## Corridor

The project owner provided 881 private indoor photos. The README shows a 26-second render of the entrance, corridor and office for noncommercial research under the [LoopMap terms](THIRD_PARTY_NOTICES.md#research-models). The source photos, camera files, point clouds and trained models stay local.

- Reconstruction · A local build of [Capture Bridge v0.2.0](https://github.com/KuoFengYuan/lichtfeld-capture-bridge/commit/2f1baeb4aa24db9cb6a8f1a9aca07665b8420b39) (GPL-3.0-or-later) used [Meta LoopMap](https://github.com/facebookresearch/loopmap/tree/551a64e4ec9ec6f1b6e22516589888ed719cee05) and added automatic CUDA selection and CPU fallback for [COLMAP 6b5b1a85](https://github.com/colmap/colmap/commit/6b5b1a855fcfe4ef809d20c1f8c6466172d38fa2) (BSD). See [optional enhancements](THIRD_PARTY_NOTICES.md#optional-enhancements) for prior-pose-refine and the separate RoMa v2 comparison.
- Training and presentation · [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio/commit/2de8f4f491dd0d5a62128e94d253afb7f649adc9) (GPL-3.0-or-later) trained the scene. The preview shows selected LoopMap points and camera poses followed by a custom flythrough rendered with [gsplat](https://github.com/nerfstudio-project/gsplat/tree/c3d59bbb54f91d1c93f1a80dc86960c696b4a059) (Apache-2.0) and encoded with FFmpeg 6.1.1.

## Indoor scan

The project owner supplied 405 private photos for this experiment. The README shows a rendered excerpt. The source photos, camera files, and trained scene stay local. The research terms for LoopMap above apply to the reconstruction.

[Capture Bridge](https://github.com/KuoFengYuan/lichtfeld-capture-bridge/commit/75aba0bc3d945e172098a58a5bdb08825a8bcc24) and the pose refinement tools above produced the poses and geometry. [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio/commit/f0153a622fe60d24d952d41c416277c39ffd2cda) trained and rendered the scene. Both projects use GPL-3.0-or-later. The presentation uses a cutaway point cloud, selected camera frustums, an independent camera path, and FFmpeg encoding.

## Seating area

The project owner supplied 100 private indoor photos. A 30-second README animation shows reconstructed points and rendered views for noncommercial research under the LoopMap terms above. The original photos, camera files and trained scenes stay local.

- Reconstruction · [Capture Bridge v0.2.0](https://github.com/KuoFengYuan/lichtfeld-capture-bridge/commit/2f1baeb4aa24db9cb6a8f1a9aca07665b8420b39) (GPL-3.0-or-later), Meta LoopMap and prior-pose-refine as cited above, [COLMAP 6b5b1a85](https://github.com/colmap/colmap/commit/6b5b1a855fcfe4ef809d20c1f8c6466172d38fa2) (BSD).
- Training and presentation · [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio/commit/2de8f4f491dd0d5a62128e94d253afb7f649adc9) (GPL-3.0-or-later), [gsplat](https://github.com/nerfstudio-project/gsplat/tree/c3d59bbb54f91d1c93f1a80dc86960c696b4a059) (Apache-2.0), FFmpeg 6.1.1.
- README animation · [LichtFeld Studio 1080732c8](https://github.com/MrNeRF/LichtFeld-Studio/commit/1080732c83ed9340e41ace52ed75515011e94c49) trained the scenes and [COLMAP 4.1.1](https://github.com/colmap/colmap/tree/4.1.1) (BSD) refined the poses.

## Wietrznia

[Tomasz Nycz, Wietrznia](https://github.com/merkato/odm_wietrznia/tree/f303c72a45dae2074348cfddad59b701d253a763) · [MIT](https://github.com/merkato/odm_wietrznia/blob/f303c72a45dae2074348cfddad59b701d253a763/LICENSE.md). The README animation uses 48 rotated or resized aerial views with metadata removed. It shows Meta LoopMap's reconstruction and a refined 3DGS scene trained in LichtFeld Studio. Research terms above apply.

- Training and rendering · [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio/commit/2de8f4f491dd0d5a62128e94d253afb7f649adc9) (GPL-3.0-or-later), [gsplat](https://github.com/nerfstudio-project/gsplat/tree/c3d59bbb54f91d1c93f1a80dc86960c696b4a059) (Apache-2.0), FFmpeg.
- Presentation reference · [Draftmode25, FeedForward for LichtFeld Studio](https://github.com/Draftmode25/FeedForward-for-LichtFeld-Studio/blob/c537fd1cc013056eecde43034dd99f284b770300/README.md#from-video-to-gaussian-splat) (GPL-3.0). Only the idea of showing successive stages informed this preview. All camera paths and frames were produced independently.

<details>
<summary>Original dataset license</summary>

```text
MIT License

Copyright (c) 2019 Tomasz Nycz

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
</details>
