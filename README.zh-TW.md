# Capture Bridge for LichtFeld Studio

[English](README.md) · **繁體中文** · [安裝](docs/setup.zh-TW.md) · [模型轉接器](docs/design.zh-TW.md) · [授權](THIRD_PARTY_NOTICES.zh-TW.md)

在 [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio) 內將照片或影片轉成可訓練的 [COLMAP 資料集](https://colmap.github.io/format.html)。選好模型後，先檢查相機位置和初始點雲，再啟動 3D 高斯潑濺（3DGS）訓練。

**照片／影片／360° → 模型 → 相機參數與彩色點雲 → COLMAP → Studio 3DGS**

## 模型選擇

| 引擎 | 推論方式 | 權重檔大小 | 快速設定 | 最多視角／全景張數 |
| --- | --- | ---: | --- | ---: |
| [LoopMap](https://github.com/facebookresearch/loopmap/tree/7b8a2a7762b6545a3fb1912db3787881d6349a1a) | 迭代精修相機姿態與深度 | 4.58 GB | 384 px，2 輪 | 48／6 |
| [VGGT-Omega 1B-512](https://github.com/facebookresearch/vggt-omega/tree/48b23c8ce72c9a8fcf987f0d7f43d8e4870759f6) | 一次推論相機、深度與信心值 | 4.58 GB | 384 px，1 輪 | 32／4 |
| [自訂模型](docs/design.zh-TW.md) | 回傳已校正的影像與 XYZRGB 點，或 COLMAP 資料夾 | 依模型 | 依模型 | 依模型 |

規格取自 [FeedForward 1.3.0](https://github.com/Draftmode25/FeedForward-for-LichtFeld-Studio/blob/c537fd1cc013056eecde43034dd99f284b770300/backends/__init__.py)。每張全景圖使用八個視角。檔案大小不含推論所需的記憶體。兩款 Meta 模型均須取得授權，僅限非商業研究。

## 快速開始

1. 執行 `python3 package_plugin.py`，把 `dist/lichtfeld_capture_bridge.zip` 解壓到 `~/.lichtfeld/plugins/`。於 **Plugin Marketplace** 載入 **Capture Bridge**。
2. 使用 LoopMap 或 VGGT-Omega 時，先[設定 FeedForward](https://github.com/Draftmode25/FeedForward-for-LichtFeld-Studio/blob/c537fd1cc013056eecde43034dd99f284b770300/SETUP.md)。開啟空白專案，選擇素材、工作目錄與引擎。
3. 按 **開始重建 → 匯入資料集**。檢查場景與訓練設定，再按 **開始訓練**。

| 其他用途 | 操作 |
| --- | --- |
| 已有模型匯出結果 | 選 **COLMAP 資料集 → 檢查資料集**，指定含有 `images/` 與 `sparse/0/` 的資料夾。 |
| 沒有模型權重 | 選 **Studio SLAM** 進行稀疏重建。 |
| 邊播放邊追蹤 | 選 **影片 → 在 Studio Capture 追蹤影片**，由 Studio 處理錄影並更新姿態和點雲。即時相機輸入尚待實作。 |

[驗證紀錄](docs/design.zh-TW.md)涵蓋原生重建、自訂轉接器和使用 FeedForward 匯出合成預測。尚未用受限權重執行推論，也尚未測試 X5／X6 原始錄影。

獨立社群外掛 · [GPL-3.0-or-later](LICENSE)
