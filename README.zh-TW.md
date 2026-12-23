# Capture Bridge for LichtFeld Studio

[English](README.md) · [安裝](docs/setup.zh-TW.md) · [模型轉接器](docs/design.zh-TW.md) · [授權](THIRD_PARTY_NOTICES.zh-TW.md)

將照片、影片或 360° 素材轉成 [COLMAP 資料集](https://colmap.github.io/format.html)。在 [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio) 檢查相機位置與彩色點雲後，即可啟動 3D 高斯潑濺（3DGS）訓練。

> **免責聲明 · 非商業研究與實驗用途**
>
> 本實驗性外掛依現況提供，在法律允許的範圍內不提供任何保證。請自行驗證相機姿態、尺度與幾何精度。
>
> 依 [LoopMap 與 VGGT-Omega 授權條款](THIRD_PARTY_NOTICES.zh-TW.md#研究模型)，這兩款模型及其輸出僅限非商業研究使用。外掛程式碼維持 [GPL-3.0-or-later](LICENSE) 授權。

## 模型選擇

| 模型 | 推論方式與快速模式上限 |
| --- | --- |
| [LoopMap](https://github.com/facebookresearch/loopmap/tree/7b8a2a7762b6545a3fb1912db3787881d6349a1a)<br>4.58 GB | 以 384 px 執行兩輪，精修相機姿態與深度。<br>最多 48 個視角或 6 張全景圖。 |
| [VGGT-Omega](https://github.com/facebookresearch/vggt-omega/tree/48b23c8ce72c9a8fcf987f0d7f43d8e4870759f6)<br>1B-512 · 4.58 GB | 以 384 px 一次推論相機、深度與信心值。<br>最多 32 個視角或 4 張全景圖。 |
| [自訂模型](docs/design.zh-TW.md) | 提供已校正的影像與 XYZRGB 點，或 COLMAP 資料夾。處理上限由轉接器設定。 |

[FeedForward 1.3.0](https://github.com/Draftmode25/FeedForward-for-LichtFeld-Studio/blob/c537fd1cc013056eecde43034dd99f284b770300/backends/__init__.py) 每張全景圖使用八個視角。表中容量為權重檔大小。請分別申請 [LoopMap](https://huggingface.co/facebook/loopmap) 和 [VGGT-Omega](https://huggingface.co/facebook/VGGT-Omega) 的存取權。

## 快速開始

1. 執行 `python3 package_plugin.py`，從 `dist/` [安裝 ZIP](docs/setup.zh-TW.md#安裝)，再於 **Plugin Marketplace** 載入 **Capture Bridge**。
2. 使用兩款 Meta 模型時，先[設定 FeedForward](https://github.com/Draftmode25/FeedForward-for-LichtFeld-Studio/blob/c537fd1cc013056eecde43034dd99f284b770300/SETUP.md)。開啟空白專案，選擇素材、工作目錄與引擎。
3. 按 **開始重建 → 匯入資料集**。檢查場景與訓練設定，再按 **開始訓練**。

## 其他用法

- **已有 COLMAP 匯出結果** — 選 **COLMAP 資料集 → 檢查資料集**，指定含有 `images/` 和 `sparse/0/` 的資料夾。
- **稀疏重建** — 選 **Studio SLAM**，無須下載 Meta 權重。
- **邊播放邊追蹤** — 選 **影片 → 在 Studio Capture 追蹤影片**，由 Studio 播放錄影並更新姿態和點雲。即時相機輸入尚待實作。

[驗證紀錄](docs/design.zh-TW.md#驗證)涵蓋手機實拍、原生重建、自訂轉接器及 FeedForward 合成預測匯出。尚未以受限模型執行推論，也尚未測試 X5／X6 原始錄影。
