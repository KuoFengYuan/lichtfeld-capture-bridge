# Capture Bridge for LichtFeld Studio

[English](README.md) · [最新發行版](https://github.com/KuoFengYuan/lichtfeld-capture-bridge/releases/latest) · [安裝](docs/setup.zh-TW.md) · [模型轉接器](docs/design.zh-TW.md) · [授權](THIRD_PARTY_NOTICES.zh-TW.md)

將照片、影片或 360° 素材轉成 [COLMAP 資料集](https://colmap.github.io/format.html)。在 [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio) 檢查相機位置與彩色點雲後，即可啟動 3D 高斯潑濺（3DGS）訓練。

![一段 360° 影片變成相機位置和點雲，再變成可以走動的 3DGS 場景，最後比較姿態精修前後](docs/media/demo-360.webp)

**一段 173.7 秒的 360° 影片** · [各廠牌的 360° 相機都適用](docs/setup.zh-TW.md#360-設備與格式)。場景走動使用全新的相機路線。最後一段是沒有參與訓練的視角，比較姿態精修前後。[製作方式](docs/design.zh-TW.md#首頁動畫)

## 使用步驟

請先[安裝 Capture Bridge](docs/setup.zh-TW.md#安裝)：在 Studio 加入外掛、申請 LoopMap 存取權，再執行一行指令。在 Studio 開啟**空白專案**，切到右側的 **Capture Bridge** 分頁。依照素材類型完成設定，再[重建並訓練](#重建並訓練)。

**素材類型** · [照片](#照片) · [影片](#影片) · [360° 照片](#360-照片) · [360° 影片](#360-影片)

### 照片

<table>
  <tr valign="top">
    <td width="36%"><a href="docs/media/panel-photos.zh-TW.png"><img src="docs/media/panel-photos.zh-TW.png" alt="已選照片資料夾，使用 LoopMap 和姿態精修"></a></td>
    <td>

1. **準備一個照片資料夾**。用同一顆鏡頭拍攝，按拍攝順序編號。相鄰照片要有重疊，並從不同位置拍攝。
2. **選資料夾**。**來源**選**照片**，再按**瀏覽**。
3. **引擎保持 LoopMap，範圍保持全部照片**。想先快速測試，可改選**影格上限**，只用前 N 張。
4. **重建強化保持姿態精修**，結果通常更清晰，至少需要三張照片。
5. 閱讀[模型條款](THIRD_PARTY_NOTICES.zh-TW.md#研究模型)後，**勾選確認研究用途**。權重若照安裝說明放置，**本機權重檔**留白即可。
6. **[重建並訓練](#重建並訓練)**。

</td>
  </tr>
</table>

### 影片

<table>
  <tr valign="top">
    <td width="36%"><a href="docs/media/panel-video.zh-TW.png"><img src="docs/media/panel-video.zh-TW.png" alt="已選一般影片，每秒取樣 2 幀"></a></td>
    <td>

1. **用一般鏡頭連續拍一段影片**，例如 MP4。放慢移動速度，讓畫面清晰且前後重疊。
2. **選檔案**。**來源**選**影片**，再按**瀏覽**。
3. **選要用的範圍**。**完整影片**會使用全片。**指定時間**只取填入的秒數，**終點**填 0 表示到片尾。
4. **設定取樣幀率**。預設每秒取 2 幀，一分鐘約有 120 個視角。移動較快時可調高。
5. **重建強化保持姿態精修**，閱讀[模型條款](THIRD_PARTY_NOTICES.zh-TW.md#研究模型)後，**勾選確認研究用途**。
6. **[重建並訓練](#重建並訓練)**。

</td>
  </tr>
</table>

### 360° 照片

<table>
  <tr valign="top">
    <td width="36%"><a href="docs/media/panel-360-photos.zh-TW.png"><img src="docs/media/panel-360-photos.zh-TW.png" alt="已選拼接好的 360° 照片資料夾，使用 LoopMap"></a></td>
    <td>

1. **從相機的 App 匯出拼接好的照片**，[各廠牌的 360° 相機都適用](docs/setup.zh-TW.md#360-設備與格式)。畫面須保持水平，寬高比 2:1，並按拍攝順序編號。每張之間要移動位置。
2. **選資料夾**。**來源**選 **360° 照片**，再按**瀏覽**。
3. **引擎改選 LoopMap**，每張照片都會用到。預設的 Studio SLAM 會把照片當成影片，只挑一部分使用。
4. **範圍保持全部照片**。每張照片會變成六個視角，100 張就是 600 個視角。
5. **重建強化保持姿態精修**，閱讀[模型條款](THIRD_PARTY_NOTICES.zh-TW.md#研究模型)後，**勾選確認研究用途**。訓練會使用從原始照片重新裁切的影像，每個視角最高 1,104 px。
6. **[重建並訓練](#重建並訓練)**。

</td>
  </tr>
</table>

### 360° 影片

<table>
  <tr valign="top">
    <td width="36%"><a href="docs/media/panel-360-video.zh-TW.png"><img src="docs/media/panel-360-video.zh-TW.png" alt="已選 360° 影片，使用 Studio SLAM 和姿態精修"></a></td>
    <td>

1. **從相機的 App 匯出一段拼接好的影片**，[各廠牌的 360° 相機都適用](docs/setup.zh-TW.md#360-設備與格式)。畫面須保持水平，寬高比 2:1，檔案可用 MP4、MOV、MKV 或 AVI。有 [FFmpeg 9.1 以上](docs/setup.zh-TW.md#影音工具)時，也可直接選 GoPro MAX2 的原始 `.360`。
2. **選檔案**。**來源**選 **360° 影片**，再按**瀏覽**。
3. **引擎保持 Studio SLAM，範圍保持完整影片**。它會追蹤整段影片，不需要模型權重。
4. **重建強化保持姿態精修**，在追蹤後調整相機位置。
5. **想改用 LoopMap** 時，切換**引擎**，**取樣幀率**保持 2，並勾選**確認研究用途**。每個取樣畫面會產生六個視角。MAX2 `.360` 可開啟**避開接縫**，略過拼接線。
6. **[重建並訓練](#重建並訓練)**。

</td>
  </tr>
</table>

### 重建並訓練

以下步驟四種素材都相同。

<table>
  <tr>
    <th width="50%">重建</th>
    <th width="50%">檢查與訓練</th>
  </tr>
  <tr valign="top">
    <td><a href="docs/media/panel-progress.zh-TW.png"><img src="docs/media/panel-progress.zh-TW.png" alt="重建進度，顯示目前步驟、已用時間和最近紀錄"></a></td>
    <td><a href="docs/media/panel-ready.zh-TW.png"><img src="docs/media/panel-ready.zh-TW.png" alt="場景已匯入，可以開始訓練，並顯示視角數和準備時間"></a></td>
  </tr>
</table>

1. **按開始重建**，並保留這個空白專案。卡片會顯示目前步驟和已用時間，完成後自動載入結果。若已切換專案，請開啟空白專案再按**匯入資料集**。
2. **檢查結果**。在 3D 畫面確認相機位置符合拍攝路線，點雲看得出場景的樣子。若面板提示鏡頭校正，請按**啟用畸變校正**。
3. **按開始訓練**。完成後會顯示總耗時和高斯點數，專案位置在**檔案位置**。

**開始重建是灰色的？** 按鈕上方會說明還缺什麼，提示下方的按鈕可開啟對應的說明。

**其他素材** · 現有的 COLMAP 資料集、同一場景的多部影片和 Insta360 `.insv`，請看[輸入格式說明](docs/setup.zh-TW.md#輸入資料)。

<details>
<summary><strong>面板設定與預設值</strong></summary>

| 控制項 | 預設值 | 用途 |
| --- | --- | --- |
| 引擎 | 一般素材用 LoopMap，全景用 Studio SLAM | 使用已安裝的模型時，本機權重檔可留白。多部影片資料夾使用 SLAM。 |
| 範圍 | 全部照片或完整影片 | 指定時間從起點取到終點之前，終點 0 表示取到片尾。影格上限可限制取樣張數。 |
| 取樣幀率 | 本機模型每秒 2 幀 | 每秒取 1 到 30 幀，最高為原始幀率。 |
| 預估視角、批次 | 自動計算 | 全景按時間點分組。重疊量和可用顯存會影響批次數。 |
| 避開接縫 | 關閉 | MAX2 的八個視角會略過部分球面，包含地面。 |
| 重建強化 | 姿態精修 | [姿態精修](docs/setup.zh-TW.md#姿態精修)調整相機。RoMa v2 固定相機補點。SLAM 全景另有[六面校正與 LoopMap 補點](docs/setup.zh-TW.md#360-精修)。 |
| 自訂輸出 | 關閉 | 每次重建另建目錄。重用相符的批次時，請選相同工作目錄。[目錄結構](docs/setup.zh-TW.md#專案目錄) |
| **預計涵蓋** | 影片設有影格上限時 | 依剩餘片長和原始幀率估算。每秒取 3 幀時，12 幀從首張到末張相隔 3.67 秒。開啟 MAX2 避縫後，共有 96 個視角。 |

</details>

[比較工具功能](README.zh-TW.md#工具功能) · [管理磁碟空間與重用批次](docs/setup.zh-TW.md#選擇範圍)

### 360° 實測

**Studio SLAM 全片實測** · MAX2，173.7 秒 · 2K，每秒 10 幀 · RTX 5070。三次測試的資料集準備時間中位數從 88.09 秒降至 **67.42 秒**，中間檔減少 78.5%。[視角數、PSNR 與設備](docs/design.zh-TW.md#studio-slam-實測)

**360° 姿態精修** · 同一段 173.7 秒的影片，使用 [prior-pose-refine](https://github.com/KuoFengYuan/prior-pose-refine/tree/b4529a7ef6870d70ff111ccb4b1462b659343f3c)。PSNR 取三個訓練種子的平均，限同一列比較。留測影像參與幾何估計，未參與 3DGS 訓練。

| 引擎 | 留測視角 | 原始 | 精修後 | 額外準備 |
| --- | ---: | ---: | ---: | ---: |
| [LoopMap](docs/design.zh-TW.md#loopmap-360-實測) | 174 | 23.385 dB | **24.056 dB** | 152.7 秒 |
| [Studio SLAM](docs/design.zh-TW.md#360-精修實測) | 138 | 23.390 dB | **23.852 dB** | 40.8 秒 |

[另測 29 個全新時間點](docs/design.zh-TW.md#loopmap-360-實測) · 影像完全未參與重建或訓練。內插相機姿態後，LoopMap 精修前後的 PSNR 為 19.804 → 19.764 dB，LPIPS 為 0.305 → 0.298（越低越好）。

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
| [LoopMap](https://github.com/facebookresearch/loopmap/tree/551a64e4ec9ec6f1b6e22516589888ed719cee05)<br>4.58 GB | 每批四輪。全景每批最多 96 個視角，即 16 張六面或 12 張八面。 |
| [VGGT-Omega](https://github.com/facebookresearch/vggt-omega/tree/48b23c8ce72c9a8fcf987f0d7f43d8e4870759f6)<br>1B-512 · 4.58 GB | 每批一輪，保留深度信心值。全景每批最多 24 個視角。 |
| [自訂模型](docs/design.zh-TW.md) | 提供已校正的影像與 XYZRGB 點，或 COLMAP 資料夾。 |

Capture Bridge 直接在本機執行官方模型。完整全景使用六個重疊視角，MAX2 原檔另可選 [SplatRig 避縫取景](docs/design.zh-TW.md#全景取景)。24 個視角以內使用 512 px 長邊，超過時改用 384 px。請分別申請 [LoopMap](https://huggingface.co/facebook/loopmap) 和 [VGGT-Omega](https://huggingface.co/facebook/VGGT-Omega) 存取權。

## 工具功能

| 工具或操作 | 何時使用 | 功能 |
| --- | --- | --- |
| [ffprobe 與 FFmpeg](docs/setup.zh-TW.md#影音工具) | 影片或全景素材 | ffprobe 檢查媒體資訊，FFmpeg 依取樣幀率擷取影片影格。 |
| [LoopMap、VGGT-Omega](docs/setup.zh-TW.md#本機模型) | 從影像重建 | 估算相機位置、朝向與深度，產生彩色點雲。兩款模型都能自動分批拼接一般及全景影像。 |
| Studio SLAM | 長影片、全景或多部影片 | 追蹤相機、選幀並匯出 COLMAP，不需 Meta 權重。 |
| [prior-pose-refine](docs/setup.zh-TW.md#姿態精修) | 一般或全景影像的姿態精修 | 依相機位置和共視點配對，精修相機並對齊原始座標。 |
| [COLMAP 4.x 命令列工具](docs/setup.zh-TW.md#安裝-colmap) | 搭配 prior-pose-refine | 匹配影像特徵，從多個視角計算 3D 點，再一起調整相機和點的位置。自動使用可用的 CUDA，也支援 CPU 回退。 |
| [RoMa v2 補點](docs/setup.zh-TW.md#重建強化) | 想保留原相機姿態 | PyCOLMAP 讀取相機姿態，RoMa 配對影像。只加入通過幾何檢查的點。 |
| COLMAP 資料集 → 檢查資料集 | 已有重建結果 | 檢查含 `images/` 和 `sparse/0/` 的資料夾，無須安裝 COLMAP。 |
| Studio Capture | 想在錄影中檢查遮罩或追蹤結果 | 播放錄影並更新相機姿態和點雲。尚未支援即時攝影機。 |
| 開始訓練 | 匯入並檢查結果後 | 在 LichtFeld Studio 啟動 3DGS 訓練。 |

[驗證紀錄](docs/design.zh-TW.md#驗證)包含兩款官方權重推論、COLMAP 匯入及 3DGS 訓練。尚未測試 X5／X6 原始錄影。
