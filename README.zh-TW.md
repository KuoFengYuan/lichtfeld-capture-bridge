# Capture Bridge for LichtFeld Studio

[English](README.md) · [安裝](docs/setup.zh-TW.md) · [模型轉接器](docs/design.zh-TW.md) · [授權](THIRD_PARTY_NOTICES.zh-TW.md)

將照片、影片或 360° 素材轉成 [COLMAP 資料集](https://colmap.github.io/format.html)。在 [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio) 檢查相機位置與彩色點雲後，即可啟動 3D 高斯潑濺（3DGS）訓練。

## 介面操作

[Linux 與 Windows 安裝](docs/setup.zh-TW.md#安裝) · [設定模型](docs/setup.zh-TW.md#本機模型)。開啟空白專案，切到 **Capture Bridge**。

| 面板 | 操作 |
| --- | --- |
| 1. 擷取素材 | **來源 → 照片 → 資料夾**。若選**影片**，指定**檔案**後到「重建」設定**取樣幀率**。 |
| 2. 重建 | **引擎 → LoopMap**，勾選**確認研究用途**。預覽時保留**重建強化 → 關閉**，要精修相機則選[**姿態精修**](docs/setup.zh-TW.md#姿態精修)。 |
| 執行 | **影格上限**是總張數，預設 600。按**開始重建**，查看自動分批進度。 |
| 3. 匯入 | 自動載入後檢查相機與點雲。若顯示**匯入資料集**，先開空白專案再按。 |
| 4. 高斯潑濺 | 使用內建姿態精修時，先在 Studio 啟用 **Undistort**，再按**開始訓練**。 |

![Wietrznia 採石場的六條航線，從 LoopMap 相機位置、點雲到訓練完成的 3DGS 飛覽](docs/media/wietrznia.webp)

**Wietrznia 採石場** · 48 張實拍空照，最遠兩個拍攝點相距約 309 公尺。[Tomasz Nycz，MIT](https://github.com/merkato/odm_wietrznia/tree/f303c72a45dae2074348cfddad59b701d253a763) · [實驗與耗時](docs/design.zh-TW.md#wietrznia)

RTX 5070 · LoopMap 17.8 秒 · 精修 11.5 秒 · 3DGS 訓練 127.8 秒

> **免責聲明 · 非商業研究與實驗用途**
>
> 本實驗性外掛依現況提供，在法律允許的範圍內不提供任何保證。請自行驗證相機姿態、尺度與幾何精度。
>
> 依 [LoopMap 與 VGGT-Omega 授權條款](THIRD_PARTY_NOTICES.zh-TW.md#研究模型)，這兩款模型及其輸出僅限非商業研究使用。外掛程式碼維持 [GPL-3.0-or-later](LICENSE) 授權。

## 模型選擇

| 模型 | Capture Bridge 推論方式 |
| --- | --- |
| [LoopMap](https://github.com/facebookresearch/loopmap/tree/551a64e4ec9ec6f1b6e22516589888ed719cee05)<br>4.58 GB | 每批推論四輪。一般照片與影片自動分批，最多 600 張依序拍攝的照片或影片影格。全景上限為 16 張完整全景或 12 組 MAX2 避縫取景。 |
| [VGGT-Omega](https://github.com/facebookresearch/vggt-omega/tree/48b23c8ce72c9a8fcf987f0d7f43d8e4870759f6)<br>1B-512 · 4.58 GB | 單次推論，含深度信心值。最多 24 張照片、4 張完整全景或 3 組 MAX2 避縫取景。 |
| [自訂模型](docs/design.zh-TW.md) | 提供已校正的影像與 XYZRGB 點，或 COLMAP 資料夾。 |

Capture Bridge 直接在本機執行官方模型。完整全景使用六個重疊視角，MAX2 原檔另可選 [SplatRig 避縫取景](docs/design.zh-TW.md#全景取景)。24 個視角以內使用 512 px 長邊，超過時改用 384 px。請分別申請 [LoopMap](https://huggingface.co/facebook/loopmap) 和 [VGGT-Omega](https://huggingface.co/facebook/VGGT-Omega) 存取權。

## 其他用法

- **已有 COLMAP 匯出結果** — 選 **COLMAP 資料集 → 檢查資料集**，指定含有 `images/` 和 `sparse/0/` 的資料夾。
- **稀疏重建** — 選 **Studio SLAM**，無須下載 Meta 權重。
- **邊播放邊追蹤** — 選 **影片 → 在 Studio Capture 追蹤影片**，由 Studio 播放錄影並更新姿態和點雲。即時相機輸入尚待實作。

[驗證紀錄](docs/design.zh-TW.md#驗證)包含兩款官方權重推論、COLMAP 匯入及 3DGS 訓練。尚未測試 X5／X6 原始錄影。
