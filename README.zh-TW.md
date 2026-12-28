# Capture Bridge for LichtFeld Studio

[English](README.md) · [最新發行版](https://github.com/KuoFengYuan/lichtfeld-capture-bridge/releases/latest) · [安裝](docs/setup.zh-TW.md) · [模型轉接器](docs/design.zh-TW.md) · [授權](THIRD_PARTY_NOTICES.zh-TW.md)

將照片、影片或 360° 素材轉成 [COLMAP 資料集](https://colmap.github.io/format.html)。在 [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio) 檢查相機位置與彩色點雲後，即可啟動 3D 高斯潑濺（3DGS）訓練。

## 介面操作

從[原始碼安裝 Capture Bridge](docs/setup.zh-TW.md#安裝)，在 Studio 開啟空白專案並切到 **Capture Bridge**。面板會依序顯示 **來源 → 重建 → 訓練**。

<table>
  <tr>
    <th width="33%">照片 · LoopMap</th>
    <th width="33%">360° 影片 · Studio SLAM</th>
    <th width="33%">追蹤進度</th>
  </tr>
  <tr>
    <td><a href="docs/media/panel-guide.zh-TW.png"><img src="docs/media/panel-guide.zh-TW.png" alt="選擇照片資料夾並啟用姿態精修"></a></td>
    <td><a href="docs/media/panel-video.zh-TW.png"><img src="docs/media/panel-video.zh-TW.png" alt="MAX2 完整影片，2K、每秒 10 幀並啟用智慧選幀"></a></td>
    <td><a href="docs/media/panel-slam.zh-TW.png"><img src="docs/media/panel-slam.zh-TW.png" alt="SLAM 進度、處理速度、預估剩餘時間與最近紀錄"></a></td>
  </tr>
</table>

1. **選擇來源**。選取按拍攝順序排列且畫面重疊的照片、影片、全景照片序列，或包含多部視野重疊的一般影片資料夾。使用 USB 攝影機或 HDMI 擷取卡時，請選[即時攝影機](docs/setup.zh-TW.md#即時攝影機)。
2. **選擇引擎**。照片與一般影片預設使用 **LoopMap**。使用 [LoopMap 或 VGGT-Omega](docs/setup.zh-TW.md#本機模型) 前，請閱讀[模型條款](THIRD_PARTY_NOTICES.zh-TW.md#研究模型)並勾選 **確認研究用途**。使用預設權重時，**本機權重檔** 可留白，也可另選[姿態精修](docs/setup.zh-TW.md#姿態精修)。
3. **開始重建**。全景素材預設使用 **Studio SLAM**，建議先用 **完整影片** 和 **智慧選幀**。若想邊播放邊檢查，可選 **即時追蹤** 或 **檢查遮罩** 進入 Studio Capture。[SLAM 設定與輸出](docs/setup.zh-TW.md#studio-slam)
4. **檢查並訓練**。若原專案仍為空白，結果會自動載入。否則請開啟空白專案並按 **匯入資料集**。檢查相機與點雲，OPENCV 相機請啟用 **去畸變**，確認後按 **開始訓練**。

**MAX2 全片實測** · 173.7 秒 · 2K，每秒 10 幀 · RTX 5070。三次測試的資料集準備時間中位數從 88.09 秒降至 **67.42 秒**，中間檔減少 78.5%。[視角數、PSNR 與設備](docs/design.zh-TW.md#studio-slam-實測)

<details>
<summary><strong>面板參數與預設值</strong> · 來源、引擎、重建強化、取樣範圍和操作按鈕</summary>

以下是初次開啟 Capture Bridge 的預設值。面板會依來源與引擎顯示適用的欄位。

| 素材與重建 | 預設值 | 如何選擇 |
| --- | --- | --- |
| **來源** | **照片** | 一般錄影選 **影片**，全景素材選 **360° 照片** 或 **360° 影片**。多部一般影片可選 **多部影片資料夾**。已有重建結果可選 **COLMAP 資料集**。**即時攝影機** 會先錄影，再重建或開啟 Studio Capture。 |
| **資料夾** 或 **檔案** | 空白 | 按 **瀏覽**。照片請選含有至少兩張重疊影像的資料夾。程式只讀取這一層的支援檔案，按檔名自然排序，例如 2 排在 10 前面。影片請選單一檔案。 |
| **自訂輸出** | 關閉 | **輸出位置** 預設在來源旁。若要改用其他磁碟，開啟此項並指定 **工作目錄**。請放在來源資料夾之外。重用相符批次時請選同一工作目錄。 |
| **引擎** | 依來源決定 | LoopMap 每批推論四輪。**VGGT-Omega** 每批推論一次並估算深度信心值。**Studio SLAM** 使用 Studio 的追蹤器。安裝其他模型外掛後可能出現更多選項。 |
| **確認研究用途** | 未勾選 | 先閱讀所選模型的條款，確認用途符合後再勾選。兩款本機研究模型需分別確認。 |
| **本機權重檔** | 空白 | 留白會使用預設位置的權重。要改用其他位置時，請選擇符合所選模型版本的權重檔。 |
| **重建強化** | **關閉** | 初次預覽選 **關閉**。**RoMa v2 補點** 固定相機姿態，只加入通過驗證的點。**姿態精修** 同時準備最多四張高解析照片，再用 COLMAP 調整相機並合併點雲，限一般照片與影片，需要同一鏡頭拍攝的至少三張重疊影像。 |

全景與多部影片的設定請參閱 [Studio SLAM](docs/setup.zh-TW.md#studio-slam)。以下取樣設定適用於 LoopMap 與 VGGT-Omega。

| 取樣與進度 | 預設值 | 影響 |
| --- | --- | --- |
| **起點（秒）** | 0 | 從影片中的指定秒數開始取樣。請輸入 0 或正整數。 |
| **取樣幀率** | 每秒 2 幀 | 每秒可取 1 到 30 幀，最高為影片原始幀率。移動快時可調高以增加重疊，移動慢時可調低以減少處理量。 |
| **進階設定 → 影格上限** | **全部** | 使用所有支援的照片，或依指定幀率取樣到片尾。選 **自訂** 會取前 N 張。面板開啟期間會依模型分別記住照片與影片的設定。 |
| **最多影格數** | 切換到 **自訂** 時為 100 | 最少 2 張。若從第 0 秒開始、每秒取 2 幀、上限 60 幀，**預計範圍** 為 0 到 29.5 秒。影片較短時只會取到片尾。 |
| **自動分批** | 僅顯示 | 每批張數由可用顯存決定。相鄰批次會共用部分影像，輸出時每張只保留一次。 |
| **360° 影格上限** | 模型可用上限 | 以完整拍攝組數計算。每組全景產生 6 個視角，LoopMap 最多 16 組，VGGT-Omega 最多 4 組。 |
| **避開 MAX2 接縫** | 關閉 | MAX2 原始影片每組改用 8 個鏡頭視角，會略過部分球面，包含地面。LoopMap 最多 12 組，VGGT-Omega 最多 3 組。 |

**開始重建** 會執行所選引擎。按 **取消重建** 可停止工作，再以相同輸入和工作目錄重跑，可重用已完成的批次。**在 Studio Capture 追蹤影片** 會另開一般影片追蹤流程。**檢查資料集** 驗證既有 COLMAP 資料夾。**匯入資料集** 將結果載入空白專案。按 **開始訓練** 才會依 Studio 目前的設定啟動 3DGS 訓練。

</details>

[比較工具功能](README.zh-TW.md#工具功能) · [管理磁碟空間與重用批次](docs/setup.zh-TW.md#選擇範圍)

## 重建案例

![走廊漫遊依序展示 LoopMap、姿態精修與 3DGS，各階段皆有獨立進度條](docs/media/corridor-881.webp)

**走廊漫遊** · 881 張實拍照片 · 32 個重疊批次 · 保留全部 881 個視角

**訓練設備** · NVIDIA GeForce RTX 5070 12 GB · Intel Core Ultra 7 265K · 64 GB RAM

LoopMap 約 513.5 秒 · 姿態精修（GPU）258.9 秒 · 3DGS 訓練與存檔 152.3 秒 · 合計約 15 分 25 秒

**PSNR** · 3DGS 訓練保留 111 張做驗證。同解析度下，姿態精修後平均為 **29.80 dB**，單用 LoopMap 為 26.45 dB。動畫模型在全部 881 張訓練影像上平均為 29.99 dB。各組皆用全部 881 張照片估算相機姿態與點雲。[評估方法與耗時](docs/design.zh-TW.md#走廊)

---

![室內實拍重建，依序展示 LoopMap 相機軌跡、精修後的點雲與 3DGS 室內場景](docs/media/indoor-405.webp)

**室內掃描** · 405 張實拍照片 · 7 個重疊批次 · 保留全部 405 個視角

**訓練設備** · NVIDIA GeForce RTX 5070 Ti 16 GB · Intel Core i7-14700F · 96 GB RAM

LoopMap 166.4 秒 · 3DGS 訓練 137.5 秒 · 不含 CPU 姿態精修時間

**PSNR** · 另一次 3DGS 訓練保留 51 張做驗證，平均 **32.26 dB**。動畫模型使用全部 405 張訓練，在這些影像上平均為 33.36 dB。兩次都沿用全部照片估算的相機姿態與點雲。[評估方法與耗時](docs/design.zh-TW.md#室內掃描)

---

![座椅區實拍重建，依序展示 LoopMap 相機軌跡、精修後的點雲與訓練完成的 3DGS 場景](docs/media/seating-100.webp)

**座椅區** · 100 張實拍照片 · 3 個重疊批次 · 保留全部 100 個視角

**訓練設備** · NVIDIA GeForce RTX 5070 12 GB · Intel Core Ultra 7 265K · 64 GB RAM

LoopMap 57.1 秒 · CPU 姿態精修 31.8 秒 · 3DGS 訓練與存檔 165.2 秒

**PSNR** · 另以相同解析度訓練兩組 3DGS，保留 13 張做驗證，精修後平均從 27.70 提升至 **34.07 dB**。動畫模型在全部 100 張訓練影像上平均為 36.70 dB。各組皆用全部 100 張照片估算相機姿態與點雲。[評估方法與耗時](docs/design.zh-TW.md#座椅區)

---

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
| Studio SLAM | 長影片、全景或多部影片 | 追蹤相機、選幀並匯出 COLMAP，不需 Meta 權重。 |
| [prior-pose-refine](docs/setup.zh-TW.md#姿態精修) | 照片或影片選「姿態精修」 | 依相機位置和共視點篩選影像對，精修後合併原始點雲與新點。 |
| [COLMAP 4.x 命令列工具](docs/setup.zh-TW.md#安裝-colmap) | 搭配 prior-pose-refine | 匹配影像特徵，從多個視角計算 3D 點，再一起調整相機和點的位置。自動使用可用的 CUDA，也支援 CPU 回退。 |
| [RoMa v2 補點](docs/setup.zh-TW.md#重建強化) | 想保留原相機姿態 | PyCOLMAP 讀取相機姿態，RoMa 配對影像。只加入通過幾何檢查的點。 |
| COLMAP 資料集 → 檢查資料集 | 已有重建結果 | 檢查含 `images/` 和 `sparse/0/` 的資料夾，無須安裝 COLMAP。 |
| Studio Capture | 想在錄影中檢查遮罩或追蹤結果 | 播放錄影並更新相機姿態和點雲。[即時攝影機](docs/setup.zh-TW.md#即時攝影機)可錄製 USB 攝影機或 HDMI 擷取卡，停止後自動交給 Studio Capture。尚未以實體攝影機測試。 |
| 開始訓練 | 匯入並檢查結果後 | 在 LichtFeld Studio 啟動 3DGS 訓練。 |

[驗證紀錄](docs/design.zh-TW.md#驗證)包含兩款官方權重推論、COLMAP 匯入及 3DGS 訓練。尚未測試 X5／X6 原始錄影。
