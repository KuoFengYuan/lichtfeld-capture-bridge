# 授權與出處

[English](THIRD_PARTY_NOTICES.md) · 繁體中文

Capture Bridge 是獨立開發的 LichtFeld Studio 外掛。專案名稱與相機名稱僅供說明相容性，並無贊助或背書關係。外掛原始碼採用 [GPL-3.0-or-later](LICENSE)，允許商業使用程式碼。此授權不涵蓋外部模型、拍攝素材或商標。

## 非商業研究與實驗用途免責聲明

本專案供非商業研究與實驗使用。這是專案的預期用途，程式碼的使用及散布權利仍依 [GPL](LICENSE) 辦理。在法律允許的範圍內，外掛依現況提供，不保證重建精度、完整性或適合特定用途。保固與責任限制詳見 GPL 第 15、16 節。

相機軌跡可能漂移，深度與點雲也可能只有相對尺度。請保留原始素材，並使用獨立量測資料驗證結果。請勿單憑本外掛的輸出做工程測量或安全決策。

## 發布內容

安裝包包含外掛原始碼、設定、文件與授權。未隨附 Studio 執行檔、其他外掛原始碼、外部模型程式、權重、FFmpeg 執行檔、相機 SDK、原始素材或訓練場景。下列選用元件由使用者執行 `install.py`，從原始來源下載。再散布時請保留本聲明、GPL 全文及相關署名，標明修改，並遵守 GPL 對提供對應原始碼的要求。

## 宿主程式與選用的背景程序

- 面板截圖使用 Linux 上的 Capture Bridge 與 [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio/commit/1080732c83ed9340e41ace52ed75515011e94c49)（GPL-3.0-or-later）。表單顯示示例路徑，進度取自本機實拍測試。介面參照 [Studio 混合式面板](https://github.com/MrNeRF/LichtFeld-Studio/tree/1080732c83ed9340e41ace52ed75515011e94c49/docs/plugins/examples/03_hybrid_plugin)，外掛自行實作工作流程、樣式與進度解析。
- [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/LICENSE) 採用 GPL-3.0-or-later，另有 [NVIDIA GPU 函式庫例外](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/LICENSE-EXCEPTION.txt)。該例外依宿主程式的條款適用，重新散布前請查閱原文。
- 宿主程式將 [AnyCalib](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/external/anycalib/MODEL_CARD.md)、[DA3METRIC-LARGE](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/external/da3/MODEL_CARD.md) 的程式與權重標示為 Apache-2.0。Studio SLAM 預設採用稀疏追蹤。選用稠密深度與遮罩功能時會使用 Studio 自身的資源和設定。
- 原始碼內的下載工具使用 [Hugging Face Hub](https://github.com/huggingface/huggingface_hub)（[Apache-2.0](https://github.com/huggingface/huggingface_hub/blob/main/LICENSE)）。[權重版本](worker/checkpoints.py)依官方檔案的大小與 SHA-256 驗證。ZIP 不含下載工具。
- [安裝程式](install.py)在 Linux 下載 [micromamba 2.10.0](https://github.com/mamba-org/micromamba-releases/releases/tag/2.10.0-1)（[BSD-3-Clause](https://github.com/mamba-org/mamba/blob/main/LICENSE)），用來安裝 [conda-forge 的 COLMAP 套件](https://github.com/conda-forge/colmap-feedstock)及相依套件，完成後移除 micromamba。CUDA 版包含 NVIDIA 函式庫，適用其個別條款。Windows 則下載[官方 COLMAP 4.1.1 壓縮檔](https://github.com/colmap/colmap/releases/tag/4.1.1)。micromamba、Windows 壓縮檔和精修輔助程式都以固定的 SHA-256 驗證。
- 本機程序使用 [PyTorch](https://github.com/pytorch/pytorch/blob/v2.9.1/LICENSE) (BSD), [SciPy](https://github.com/scipy/scipy/blob/v1.15.3/LICENSE.txt) (BSD), [OpenCV](https://github.com/opencv/opencv/blob/4.11.0/LICENSE) (Apache-2.0), [einops](https://github.com/arogozhnikov/einops/blob/main/LICENSE) (MIT), [Safetensors](https://github.com/huggingface/safetensors/blob/main/LICENSE) (Apache-2.0)、NumPy 和 Pillow。GPU 執行環境、驅動與套件各有條款，包含 [CUDA EULA](https://docs.nvidia.com/cuda/eula/)。
- 六面和選用的雙鏡頭取景方向參考 [KuoFengYuan 的 SplatRig](https://github.com/KuoFengYuan/splatrig/blob/7c446a5f52be8e59b2219935479d357217aa1199/src/splatrig/panorama.py)（[MIT](https://github.com/KuoFengYuan/splatrig/blob/7c446a5f52be8e59b2219935479d357217aa1199/LICENSE)）。Capture Bridge 自行實作重取樣、旋轉一致性檢查、深度取點與匯出。在獨立程序呼叫未修改的官方模型 API，無需其他外掛。

## 研究模型

| 項目 | 原始碼 | 模型 | 適用條款 |
| --- | --- | --- | --- |
| Meta VGGT-Omega | [程式授權](https://github.com/facebookresearch/vggt-omega/blob/48b23c8ce72c9a8fcf987f0d7f43d8e4870759f6/LICENSE) | [權重條款](https://huggingface.co/facebook/VGGT-Omega/blob/1041e80fc0e911235d3426b0a3d9a81075111a53/LICENSE.txt) | FAIR 非商業研究授權 v1 及可接受使用政策 |
| Meta LoopMap | [程式授權](https://github.com/facebookresearch/loopmap/blob/551a64e4ec9ec6f1b6e22516589888ed719cee05/LICENSE) | [權重條款](https://huggingface.co/facebook/loopmap/blob/62fda9617533dc0da792a8ac0062b5fb86dfd051/LICENSE) | FAIR 非商業研究授權 v1 及可接受使用政策 |
| DINOv3 | [DINOv3 授權](https://github.com/facebookresearch/dinov3/blob/main/LICENSE.md) | [DINOv3](https://github.com/facebookresearch/dinov3) | 適用時須遵守獨立的編碼器條款及署名規定 |
| Solv3R（僅用於外部實驗） | [Apache-2.0](https://github.com/ubc-vision/solv3r/blob/c3851d30fa5c8574352d6b2e1144b5b25143640d/LICENSE) | [NVIDIA 授權第 3.3 節](https://github.com/ubc-vision/solv3r/blob/c3851d30fa5c8574352d6b2e1144b5b25143640d/LICENSES/NVIDIA-LICENSE.txt) | 權重及其衍生物限非商業研究與評估。外掛未內建此模型。 |

### LoopMap 與 VGGT-Omega 的使用範圍

兩款模型須分別申請並閱讀適用的 [FAIR 授權及可接受使用政策](https://github.com/facebookresearch/loopmap/blob/551a64e4ec9ec6f1b6e22516589888ed719cee05/LICENSE)。本機測試使用兩款已通過驗證的權重。

| 情境 | 適用條款與實務注意事項 |
| --- | --- |
| 研究實驗 | 依 FAIR 定義及第 1.b.i 節，僅限非商業研究。可在符合條款的研究中比較相機姿態、深度與 3DGS 重建品質。 |
| COLMAP 與 3DGS | 相機估計、深度或點雲等模型輸出也受用途限制。轉換格式、精修姿態或用這些結果訓練 3DGS，都不會授予商用權。建議記錄模型名稱、版本及授權來源。 |
| 產品與付費服務 | 依此授權不得將模型或其輸出用於商業產品、付費重建服務或客戶商業交付。此類用途須另取得相應權利。 |
| 發表與再散布 | 發表研究成果時須註明所用研究素材。散布受涵蓋的研究素材或其衍生物時，須沿用該協議並附上副本（第 1.b.ii–iii 節）。分享資料集或場景前，另行檢查素材與輸出的權利。 |

自訂模型請分別核對程式碼、權重與輸出條款。以上為使用摘要，實際權利與義務以各項原始授權條款為準。

## 影音工具和資料

[FFmpeg](https://ffmpeg.org/legal.html) 一般採用 LGPL-2.1-or-later。啟用 libx264 等 GPL 元件會影響執行檔的適用條款，請用 `ffmpeg -L` 和 `ffmpeg -buildconf` 核對。測試的 Vulkan 濾鏡來自 [FFmpeg 原始碼](https://github.com/FFmpeg/FFmpeg/tree/dfcf3ed575c58cecdbe01bdc9c3f96dc5d77c734)。外部編碼器、編解碼專利和相機軟體各有不同條件。

[COLMAP](https://colmap.github.io/format.html) 定義資料集格式。投影、匯出與選用的合成素材產生器使用 [NumPy](https://github.com/numpy/numpy/blob/main/LICENSE.txt)（BSD）與 [Pillow](https://github.com/python-pillow/Pillow/blob/main/LICENSE)（MIT-CMU）。

GoPro Player 和 Insta360 Studio 各依原廠條款使用，外掛未內附或自動操作這些軟體。操作參考 [Insta360 X5 格式](https://onlinemanual.insta360.com/x5/en-us/operating-tutorials/storage/fileformat) 和 [X6 檔案傳輸說明](https://onlinemanual.insta360.com/x6/en-us/camera/file-transfer-footage-management/connecting-to-studio-and-transferring-files)。僅處理有權使用的素材。未獲授權時，人物、地理資訊、重建輸出與紀錄請留在本機。

## 選用強化功能

- [KuoFengYuan / prior-pose-refine](https://github.com/KuoFengYuan/prior-pose-refine/tree/b4529a7ef6870d70ff111ccb4b1462b659343f3c) (MIT) · [COLMAP / PyCOLMAP 4.1.1](https://github.com/colmap/colmap/tree/4.1.1) (BSD). 輔助程式維持原版並獨立安裝。Linux 與 Windows 共用的 `worker/native_refine.py` 依照上游快速流程，在 COLMAP 自動選擇 CUDA 並支援 CPU 回退、選擇性增加配對，並保留原始鏡頭畸變。
- 360° 精修沿用上述 KuoFengYuan 的 MIT 輔助程式及 COLMAP，外掛另實作虛擬視角權重、姿態限制和點雲篩選。六面校正用 [OpenCV 4.11 SIFT](https://github.com/opencv/opencv/blob/4.11.0/modules/features2d/src/sift.dispatch.cpp)（Apache-2.0），描述子正規化參考 [Arandjelović 與 Zisserman 的 RootSIFT，CVPR 2012](https://www.robots.ox.ac.uk/~vgg/publications/2012/Arandjelovic12/)。補點呼叫上述 Meta LoopMap，沿用研究模型條款。
- 僅實驗評分使用 [TorchVision 0.24.1](https://github.com/pytorch/vision/blob/v0.24.1/LICENSE)（BSD-3-Clause）的 [Mask R-CNN ResNet-50 FPN v2，COCO_V1](https://docs.pytorch.org/vision/0.24/models/generated/torchvision.models.detection.maskrcnn_resnet50_fpn_v2.html) 估計人物區域。權重、遮罩及私人錄影皆留在本機。
- [Johan Edstedt et al., RoMa v2.0.0](https://github.com/Parskatt/RoMaV2/tree/6017158bfc3072fd4c5e16a0f67c34a7918375a4) (MIT) · [romav2.pt](https://github.com/Parskatt/RoMaV2/releases/tag/weights) · [Meta DINOv3 License](https://github.com/facebookresearch/dinov3/blob/adc254450203739c8149213a7a69d8d905b4fcfa/LICENSE.md). 背景程序改從本機載入模型並在三角化前篩選配對。編碼器另有授權條款。

## 辦公室 360° 影片

專案擁有者拍攝這段 173.7 秒的非公開 GoPro MAX2 影片。README 依 [LoopMap 條款](THIRD_PARTY_NOTICES.zh-TW.md#研究模型)以 30 秒的開頭動畫展示短片段和渲染畫面，僅供非商業研究。原始影片、相機檔和訓練好的場景都留在本機。

- 重建 · Capture Bridge、Meta LoopMap、prior-pose-refine 和 COLMAP，出處同上。
- 訓練與呈現 · [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio/commit/1080732c83ed9340e41ace52ed75515011e94c49)（GPL-3.0-or-later）訓練場景，[gsplat](https://github.com/nerfstudio-project/gsplat/tree/c3d59bbb54f91d1c93f1a80dc86960c696b4a059)（Apache-2.0）渲染畫面，FFmpeg 編碼動畫。

## 走廊

專案擁有者提供 881 張非公開室內實拍照片。README 僅展示 26 秒的入口、走廊與辦公區漫遊動畫，依 [LoopMap 條款](THIRD_PARTY_NOTICES.zh-TW.md#研究模型) 限非商業研究使用。原始照片、相機檔、點雲與訓練模型皆保留在本機。

- 重建 · 本機版本以 [Capture Bridge v0.2.0](https://github.com/KuoFengYuan/lichtfeld-capture-bridge/commit/2f1baeb4aa24db9cb6a8f1a9aca07665b8420b39)（GPL-3.0-or-later）搭配 [Meta LoopMap](https://github.com/facebookresearch/loopmap/tree/551a64e4ec9ec6f1b6e22516589888ed719cee05)，並為 [COLMAP 6b5b1a85](https://github.com/colmap/colmap/commit/6b5b1a855fcfe4ef809d20c1f8c6466172d38fa2)（BSD）加入 CUDA 自動選擇與 CPU 回退機制。prior-pose-refine 與另一組 RoMa v2 對照實驗的來源見[選用強化功能](THIRD_PARTY_NOTICES.zh-TW.md#選用強化功能)。
- 訓練與呈現 · [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio/commit/2de8f4f491dd0d5a62128e94d253afb7f649adc9)（GPL-3.0-or-later）負責訓練。動畫先呈現部分 LoopMap 重建點與相機姿態，再由 [gsplat](https://github.com/nerfstudio-project/gsplat/tree/c3d59bbb54f91d1c93f1a80dc86960c696b4a059)（Apache-2.0）沿自訂路徑渲染場景，使用 FFmpeg 6.1.1 編碼。

## 室內掃描

專案擁有者提供了 405 張私人實拍照片供本次實驗使用。README 展示渲染片段。原始照片、相機檔案及訓練後的場景保留在本機。重建結果適用上方的 LoopMap 研究用途條款。

[Capture Bridge](https://github.com/KuoFengYuan/lichtfeld-capture-bridge/commit/75aba0bc3d945e172098a58a5bdb08825a8bcc24) 與前述姿態精修工具產生相機姿態和幾何資料。[LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio/commit/f0153a622fe60d24d952d41c416277c39ffd2cda) 負責訓練及渲染。兩個專案都使用 GPL-3.0-or-later。動畫以剖面方式呈現點雲，選取部分相機繪出視錐，另行設計虛擬運鏡，並以 FFmpeg 編碼。

## 座椅區

專案擁有者提供 100 張非公開室內實拍照片。README 以 30 秒動畫顯示重建點雲和渲染畫面，依上述 LoopMap 條款僅供非商業研究。原始照片、相機檔與訓練模型都留在本機。

- 重建 · [Capture Bridge v0.2.0](https://github.com/KuoFengYuan/lichtfeld-capture-bridge/commit/2f1baeb4aa24db9cb6a8f1a9aca07665b8420b39)（GPL-3.0-or-later）、上述 Meta LoopMap 和 prior-pose-refine，以及 [COLMAP 6b5b1a85](https://github.com/colmap/colmap/commit/6b5b1a855fcfe4ef809d20c1f8c6466172d38fa2)（BSD）。
- 訓練與呈現 · [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio/commit/2de8f4f491dd0d5a62128e94d253afb7f649adc9)（GPL-3.0-or-later）、[gsplat](https://github.com/nerfstudio-project/gsplat/tree/c3d59bbb54f91d1c93f1a80dc86960c696b4a059)（Apache-2.0）與 FFmpeg 6.1.1。
- README 動畫 · 由 [LichtFeld Studio 1080732c8](https://github.com/MrNeRF/LichtFeld-Studio/commit/1080732c83ed9340e41ace52ed75515011e94c49) 訓練場景，並以 [COLMAP 4.1.1](https://github.com/colmap/colmap/tree/4.1.1)（BSD）精修姿態。

## Wietrznia

[Tomasz Nycz, Wietrznia](https://github.com/merkato/odm_wietrznia/tree/f303c72a45dae2074348cfddad59b701d253a763) · [MIT](https://github.com/merkato/odm_wietrznia/blob/f303c72a45dae2074348cfddad59b701d253a763/LICENSE.md). 首頁動畫使用 48 張經旋轉或縮放並移除中繼資料的空拍照，呈現 Meta LoopMap 重建及精修後在 LichtFeld Studio 訓練的 3DGS。適用上列研究條款。

- 訓練與算圖 · [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio/commit/2de8f4f491dd0d5a62128e94d253afb7f649adc9) (GPL-3.0-or-later), [gsplat](https://github.com/nerfstudio-project/gsplat/tree/c3d59bbb54f91d1c93f1a80dc86960c696b4a059) (Apache-2.0), FFmpeg.
- 展示方式參考 · [Draftmode25, FeedForward for LichtFeld Studio](https://github.com/Draftmode25/FeedForward-for-LichtFeld-Studio/blob/c537fd1cc013056eecde43034dd99f284b770300/README.md#from-video-to-gaussian-splat) (GPL-3.0). 僅參考分階段呈現的方式。鏡頭路徑與畫面均獨立製作。

<details>
<summary>原始資料集授權</summary>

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
