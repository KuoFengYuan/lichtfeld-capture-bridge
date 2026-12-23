# Capture Bridge for LichtFeld Studio

[English](README.md) · [安裝](docs/setup.zh-TW.md) · [模型轉接器](docs/design.zh-TW.md) · [授權](THIRD_PARTY_NOTICES.zh-TW.md)

將照片、影片或 360° 素材轉成 [COLMAP 資料集](https://colmap.github.io/format.html)。在 [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio) 檢查相機位置與彩色點雲後，即可啟動 3D 高斯潑濺（3DGS）訓練。

## 介面操作

[Linux 與 Windows 安裝](docs/setup.zh-TW.md#安裝) · [設定模型](docs/setup.zh-TW.md#本機模型)。開啟空白專案，切到 **Capture Bridge**。

[工具功能](README.zh-TW.md#工具功能) · 選用精修時先[安裝或編譯 COLMAP](docs/setup.zh-TW.md#安裝-colmap) → [設定姿態精修](docs/setup.zh-TW.md#姿態精修)

![選擇照片、勾選研究用途、啟用姿態精修後按開始重建。查看批次，確認去畸變，再開始訓練。](docs/media/panel-guide.zh-TW.png)

**LoopMap 與 VGGT-Omega 預設使用全部一般照片或影片取樣影格。** 請按拍攝順序排列，讓相鄰畫面保留足夠的共同特徵。

- **照片**會讀取資料夾內所有支援的影像，按檔名自然排序，例如 2 排在 10 前面。
- **影片**從**起點（秒）**開始，依**取樣幀率**取樣到片尾，最高為原始影片幀率。
- **快速預覽**可選**進階設定 → 影格上限 → 自訂**，在**最多影格數**輸入至少 2 張，取前 N 張照片或取樣影格。關閉**重建強化**可縮短預覽時間。選回**全部**即可恢復預設。

程式會依 GPU 可用顯存自動分批，推論時顯存不足會縮小批次重試。長序列會切成重疊區段再拼接。請預留磁碟空間給暫存資料、輸出檔和私人批次快取。[如何重用或清除快取](docs/setup.zh-TW.md#選擇範圍)。

自動匯入後先檢查相機與點雲。若顯示**匯入資料集**，先開空白專案再按。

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
| [LoopMap](https://github.com/facebookresearch/loopmap/tree/551a64e4ec9ec6f1b6e22516589888ed719cee05)<br>4.58 GB | 每批推論四輪。一般照片與影片自動分批。全景上限為 16 張完整全景或 12 組 MAX2 避縫取景。 |
| [VGGT-Omega](https://github.com/facebookresearch/vggt-omega/tree/48b23c8ce72c9a8fcf987f0d7f43d8e4870759f6)<br>1B-512 · 4.58 GB | 每批推論一次，保留深度信心值。一般照片與影片自動分批。全景上限為 4 張完整全景或 3 組 MAX2 避縫取景。 |
| [自訂模型](docs/design.zh-TW.md) | 提供已校正的影像與 XYZRGB 點，或 COLMAP 資料夾。 |

Capture Bridge 直接在本機執行官方模型。完整全景使用六個重疊視角，MAX2 原檔另可選 [SplatRig 避縫取景](docs/design.zh-TW.md#全景取景)。24 個視角以內使用 512 px 長邊，超過時改用 384 px。請分別申請 [LoopMap](https://huggingface.co/facebook/loopmap) 和 [VGGT-Omega](https://huggingface.co/facebook/VGGT-Omega) 存取權。

## 工具功能

| 工具或操作 | 何時使用 | 功能 |
| --- | --- | --- |
| [ffprobe 與 FFmpeg](docs/setup.zh-TW.md#影音工具) | 影片或全景素材 | ffprobe 檢查媒體資訊，FFmpeg 依取樣幀率擷取影片影格。 |
| [LoopMap、VGGT-Omega](docs/setup.zh-TW.md#本機模型) | 從影像重建 | 估算相機位置、朝向與深度，產生彩色點雲。兩款模型都能自動分批拼接一般照片與影片影格。 |
| Studio SLAM | 不想下載 Meta 權重時 | 追蹤相機並建立稀疏點雲。 |
| [prior-pose-refine](docs/setup.zh-TW.md#姿態精修) | 照片或影片選「姿態精修」 | 依相機位置和共視點篩選影像對，精修後合併原始點雲與新點。 |
| [COLMAP 4.x 命令列工具](docs/setup.zh-TW.md#安裝-colmap) | 搭配 prior-pose-refine | 匹配影像特徵，從多個視角計算 3D 點，再一起調整相機和點的位置。CPU 版即可。 |
| [RoMa v2 補點](docs/setup.zh-TW.md#重建強化) | 想保留原相機姿態 | PyCOLMAP 讀取相機姿態，RoMa 配對影像。只加入通過幾何檢查的點。 |
| COLMAP 資料集 → 檢查資料集 | 已有重建結果 | 檢查含 `images/` 和 `sparse/0/` 的資料夾，無須安裝 COLMAP。 |
| 影片 → 在 Studio Capture 追蹤影片 | 想邊播放邊看追蹤結果 | 播放錄影並更新相機姿態和點雲。尚未支援即時攝影機。 |
| 開始訓練 | 匯入並檢查結果後 | 在 LichtFeld Studio 啟動 3DGS 訓練。 |

[驗證紀錄](docs/design.zh-TW.md#驗證)包含兩款官方權重推論、COLMAP 匯入及 3DGS 訓練。尚未測試 X5／X6 原始錄影。
