# 授權與出處

[English](THIRD_PARTY_NOTICES.md) · 繁體中文

Capture Bridge 是獨立開發的 LichtFeld Studio 外掛。專案名稱與相機名稱僅供說明相容性，並無贊助或背書關係。外掛原始碼採用 [GPL-3.0-or-later](LICENSE)，允許商業使用程式碼。此授權不涵蓋外部模型、拍攝素材或商標。

## 非商業研究與實驗用途免責聲明

本專案供非商業研究與實驗使用。這是專案的預期用途，程式碼的使用及散布權利仍依 [GPL](LICENSE) 辦理。在法律允許的範圍內，外掛依現況提供，不保證重建精度、完整性或適合特定用途。保固與責任限制詳見 GPL 第 15、16 節。

相機軌跡可能漂移，深度與點雲也可能只有相對尺度。請保留原始素材，並使用獨立量測資料驗證結果。請勿單憑本外掛的輸出做工程測量或安全決策。

## 發布內容

安裝包包含外掛原始碼、設定、文件與授權。未隨附 Studio 執行檔、其他外掛原始碼、外部模型程式、權重、FFmpeg 執行檔、相機 SDK、原始素材或訓練場景。再散布時請保留本聲明、GPL 全文及相關署名，標明修改，並遵守 GPL 對提供對應原始碼的要求。

## 宿主程式與選用的背景程序

- [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/LICENSE) 採用 GPL-3.0-or-later，另有 [NVIDIA GPU 函式庫例外](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/LICENSE-EXCEPTION.txt)。該例外依宿主程式的條款適用，重新散布前請查閱原文。
- 宿主程式將 [AnyCalib](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/external/anycalib/MODEL_CARD.md)、[DA3METRIC-LARGE](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/external/da3/MODEL_CARD.md) 的程式與權重標示為 Apache-2.0。Studio SLAM 路徑關閉稠密深度，另行啟動的 Capture 影片追蹤則使用 Studio 自身設定。
- 原始碼目錄內的選用下載工具透過 [Hugging Face Hub](https://github.com/huggingface/huggingface_hub)（1.0 以上，[Apache-2.0](https://github.com/huggingface/huggingface_hub/blob/main/LICENSE)）取得官方權重。工具依據下方 FeedForward 的模型清單指定版本、大小與 SHA-256，不隨外掛封裝。
- [FeedForward for LichtFeld Studio](https://github.com/Draftmode25/FeedForward-for-LichtFeld-Studio/tree/c537fd1cc013056eecde43034dd99f284b770300)，© 2026 Joshua Trapani (Draftmode25)，採用 GPL-3.0-or-later。選用此路徑時，由已載入的 FeedForward 背景程序執行推論、相機組擬合和 COLMAP 匯出。本包未包含 FeedForward 修改檔。
- [FeedForward 第三方聲明](https://github.com/Draftmode25/FeedForward-for-LichtFeld-Studio/blob/c537fd1cc013056eecde43034dd99f284b770300/THIRD_PARTY_NOTICES.md) 列出各項版本和授權，包含 PyTorch、torchvision（BSD 類）、NumPy、SciPy（BSD）、Pillow（MIT-CMU）、OpenCV（Apache-2.0，另有套件聲明）、Hugging Face Hub、Safetensors（Apache-2.0）、Triton（MIT）及選用的 PyCOLMAP（核心採 BSD-3-Clause）。GPU 函式庫、驅動和套件各有條款，詳見 [CUDA EULA](https://docs.nvidia.com/cuda/eula/)。本外掛未要求安裝選用的分割套件。

## 研究模型

| 項目 | 原始碼 | 模型 | 適用條款 |
| --- | --- | --- | --- |
| Meta VGGT-Omega | [程式授權](https://github.com/facebookresearch/vggt-omega/blob/48b23c8ce72c9a8fcf987f0d7f43d8e4870759f6/LICENSE) | [權重條款](https://huggingface.co/facebook/VGGT-Omega/blob/1041e80fc0e911235d3426b0a3d9a81075111a53/LICENSE.txt) | FAIR 非商業研究授權 v1 及可接受使用政策 |
| Meta LoopMap | [程式授權](https://github.com/facebookresearch/loopmap/blob/7b8a2a7762b6545a3fb1912db3787881d6349a1a/LICENSE) | [權重條款](https://huggingface.co/facebook/loopmap/blob/62fda9617533dc0da792a8ac0062b5fb86dfd051/LICENSE) | FAIR 非商業研究授權 v1 及可接受使用政策 |
| DINOv3 | [DINOv3 授權](https://github.com/facebookresearch/dinov3/blob/main/LICENSE.md) | [FeedForward 所附條款](https://github.com/Draftmode25/FeedForward-for-LichtFeld-Studio/blob/c537fd1cc013056eecde43034dd99f284b770300/LICENSES/DINOv3-License.txt) | 適用時須遵守獨立的編碼器條款及署名規定 |
| Solv3R（僅用於外部實驗） | [Apache-2.0](https://github.com/ubc-vision/solv3r/blob/c3851d30fa5c8574352d6b2e1144b5b25143640d/LICENSE) | [NVIDIA 授權第 3.3 節](https://github.com/ubc-vision/solv3r/blob/c3851d30fa5c8574352d6b2e1144b5b25143640d/LICENSES/NVIDIA-LICENSE.txt) | 權重及其衍生物限非商業研究與評估。外掛未內建此模型。 |

### LoopMap 與 VGGT-Omega 的使用範圍

請按所選模型分別申請存取權，並閱讀當下的授權協議。取得下載權限後仍須遵守 [FAIR 授權及可接受使用政策](https://github.com/Draftmode25/FeedForward-for-LichtFeld-Studio/blob/c537fd1cc013056eecde43034dd99f284b770300/LICENSES/FAIR-Noncommercial-Research-License-v1.txt)。本版依 FeedForward 鎖定的版本列出權重條款，未下載或獨立驗證受限權重。

| 情境 | 適用條款與實務注意事項 |
| --- | --- |
| 研究實驗 | 依 FAIR 定義及第 1.b.i 節，僅限非商業研究。可在符合條款的研究中比較相機姿態、深度與 3DGS 重建品質。 |
| COLMAP 與 3DGS | 相機估計、深度或點雲等模型輸出也受用途限制。轉換格式、精修姿態或用這些結果訓練 3DGS，都不會授予商用權。建議記錄模型名稱、版本及授權來源。 |
| 產品與付費服務 | 依此授權不得將模型或其輸出用於商業產品、付費重建服務或客戶商業交付。此類用途須另取得相應權利。 |
| 發表與再散布 | 發表研究成果時須註明所用研究素材。散布受涵蓋的研究素材或其衍生物時，須沿用該協議並附上副本（第 1.b.ii–iii 節）。分享資料集或場景前，另行檢查素材與輸出的權利。 |

自訂模型請分別核對程式碼、權重與輸出條款。以上為使用摘要，實際權利與義務以各項原始授權條款為準。

## 影音工具和資料

[FFmpeg](https://ffmpeg.org/legal.html) 一般採用 LGPL-2.1-or-later。啟用 libx264 等 GPL 元件會影響執行檔的適用條款，請用 `ffmpeg -L` 和 `ffmpeg -buildconf` 核對。測試的 Vulkan 濾鏡來自 [FFmpeg 原始碼](https://github.com/FFmpeg/FFmpeg/tree/dfcf3ed575c58cecdbe01bdc9c3f96dc5d77c734)。外部編碼器、編解碼專利和相機軟體各有不同條件。

[COLMAP](https://colmap.github.io/format.html) 定義資料集格式。選用的合成素材產生器使用 [NumPy](https://github.com/numpy/numpy/blob/main/LICENSE.txt)（BSD）與 [Pillow](https://github.com/python-pillow/Pillow/blob/main/LICENSE)（MIT-CMU）。

GoPro Player 和 Insta360 Studio 各依原廠條款使用，外掛未內附或自動操作這些軟體。操作參考 [Insta360 X5 格式](https://onlinemanual.insta360.com/x5/en-us/operating-tutorials/storage/fileformat) 和 [X6 檔案傳輸說明](https://onlinemanual.insta360.com/x6/en-us/camera/file-transfer-footage-management/connecting-to-studio-and-transferring-files)。僅處理有權使用的素材。未獲授權時，人物、地理資訊、重建輸出與紀錄請留在本機。
