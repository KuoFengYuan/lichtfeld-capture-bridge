# 授權與出處

[English](THIRD_PARTY_NOTICES.md) · 繁體中文

Capture Bridge 是獨立開發的 LichtFeld Studio 外掛。專案名稱與相機名稱僅供說明相容性，並無贊助或背書關係。外掛原始碼採用 [GPL-3.0-or-later](LICENSE)，允許商業使用程式碼。此授權不涵蓋外部模型、拍攝素材或商標。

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

取得權重前請閱讀當下的存取協議，受限檔案可能需要核准。以上連結依上游版本鎖定。本版未下載受限權重或獨立驗證權重檔案。LoopMap 模型已整合 VGGT-Omega 功能。

依 FAIR 第 1.b 節，研究素材及其輸出或成果僅限條款定義的非商業研究用途，包含相機估計值、深度及點雲。請隨匯出的資料集保留聲明與來源。分享訓練後的場景或轉換的 COLMAP 資料夾前，須另行確認權利。發表研究時應註明所用素材。散布涵蓋的素材或衍生物時須附協議並遵循散布條款。遵守可接受使用政策及適用法律，超出授權的用途須另外取得許可。

## 影音工具和資料

[FFmpeg](https://ffmpeg.org/legal.html) 一般採用 LGPL-2.1-or-later。啟用 libx264 等 GPL 元件會影響執行檔的適用條款，請用 `ffmpeg -L` 和 `ffmpeg -buildconf` 核對。測試的 Vulkan 濾鏡來自 [FFmpeg 原始碼](https://github.com/FFmpeg/FFmpeg/tree/dfcf3ed575c58cecdbe01bdc9c3f96dc5d77c734)。外部編碼器、編解碼專利和相機軟體各有不同條件。

[COLMAP](https://colmap.github.io/format.html) 定義資料集格式。選用的合成素材產生器使用 [NumPy](https://github.com/numpy/numpy/blob/main/LICENSE.txt)（BSD）與 [Pillow](https://github.com/python-pillow/Pillow/blob/main/LICENSE)（MIT-CMU）。

GoPro Player 和 Insta360 Studio 各依原廠條款使用，外掛未內附或自動操作這些軟體。操作參考 [Insta360 X5 格式](https://onlinemanual.insta360.com/x5/en-us/operating-tutorials/storage/fileformat) 和 [X6 檔案傳輸說明](https://onlinemanual.insta360.com/x6/en-us/camera/file-transfer-footage-management/connecting-to-studio-and-transferring-files)。僅處理有權使用的素材。未獲授權時，人物、地理資訊、重建輸出與紀錄請留在本機。
