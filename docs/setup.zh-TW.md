# 安裝與輸入指南

[English](setup.md) · 繁體中文 · [首頁](../README.zh-TW.md)

## 安裝

需要 [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio/commit/1080732c83ed9340e41ace52ed75515011e94c49)、NVIDIA 顯示卡，以及約 20 GB 的磁碟空間。安裝程式支援 Ubuntu 24.04 和 Windows x64，其中 Windows 的步驟尚未在 Windows 電腦上實測。

### 1. 加入外掛

在 Studio 開啟 **Tools → Plugin Marketplace**（工具 → 插件市场），展開 **GitHub URL or shorthand**，貼上以下網址並按 **Install**（安装）。接著展開 **Capture Bridge**，勾選 **Load on Startup**。

```text
https://github.com/KuoFengYuan/lichtfeld-capture-bridge
```

### 2. 申請 LoopMap 存取權

登入 Hugging Face，到 [LoopMap 頁面](https://huggingface.co/facebook/loopmap)申請存取權，並等待核准。申請前請先閱讀[模型條款](../THIRD_PARTY_NOTICES.zh-TW.md#研究模型)。

**只用 Studio SLAM 處理 360° 素材？** 可跳過這一步，並在下方最後一行指令加上 `--slam-only`。

### 3. 執行安裝程式

關閉 Studio，開啟終端機，執行對應系統的指令。

**Ubuntu**

```bash
sudo apt install python3.12-venv ffmpeg
python3.12 ~/.lichtfeld/plugins/lichtfeld_capture_bridge/install.py
```

**Windows** · 執行前兩行後，請重新開啟 PowerShell 再執行第三行。

```powershell
winget install Python.Python.3.12
winget install Gyan.FFmpeg
py -3.12 "$HOME\.lichtfeld\plugins\lichtfeld_capture_bridge\install.py"
```

安裝程式會裝好 LoopMap、COLMAP 和姿態精修工具，再請你登入 Hugging Face，下載 4.58 GB 的權重。若有缺少的項目，會說明該怎麼做。處理後再執行同一行指令即可繼續。

**裝好了？** 啟動 Studio，開啟空白專案，依照[使用步驟](../README.zh-TW.md#使用步驟)操作。若還缺少什麼，面板會列在**開始重建**上方。

<details>
<summary>選項、更新與移除</summary>

- **VGGT-Omega** · 到[模型頁面](https://huggingface.co/facebook/VGGT-Omega)申請存取權，指令加上 `--model vggt-omega`。兩個模型可以同時安裝。
- **檔案位置** · 全部放在 `~/.local/share/lichtfeld-capture-bridge/`，Windows 則是 `%USERPROFILE%` 下的相同路徑。不會更動 `PATH` 或其他 Python 環境。刪除這個資料夾，就能移除安裝程式加入的元件。共用的下載快取和 Hugging Face 登入資料可能還留在 `~/.cache`、`~/.conda` 和 `~/.mamba`，其他工具也可能會用到。
- **COLMAP** · `PATH` 上已有 COLMAP 4 時會直接沿用，並顯示它的路徑。如果面板找不到，表示 Studio 啟動時的 `PATH` 不同，請將 `CAPTURE_BRIDGE_COLMAP` 設為該路徑，也可以指定其他 COLMAP 4。沒有 COLMAP 4 時，Ubuntu 會從 conda-forge 安裝，NVIDIA 驅動程式支援 CUDA 12.9 以上就裝 CUDA 版，否則裝 CPU 版。Windows 會安裝官方 CPU 版，需要 [Microsoft Visual C++ 可轉散發套件](https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist)。
- **更新** · 在 Marketplace 按 **Update**，再執行一次安裝程式。
- **其他系統** · 請依照[手動安裝](#手動安裝)。

</details>

<details>
<summary>使用 ZIP 安裝</summary>

關閉 Studio。[下載 v0.4.0 外掛 ZIP](https://github.com/KuoFengYuan/lichtfeld-capture-bridge/releases/download/v0.4.0/lichtfeld_capture_bridge.zip)，或在原始碼目錄執行打包指令產生 `dist/lichtfeld_capture_bridge.zip`。解壓到外掛目錄，確認其下直接包含 `lichtfeld_capture_bridge/pyproject.toml`，再啟動 Studio 並於 Marketplace 載入 **Capture Bridge**。

| 系統 | 打包指令 | 外掛目錄 |
| --- | --- | --- |
| Linux | `python3 package_plugin.py` | `~/.lichtfeld/plugins/` |
| Windows | `py package_plugin.py` | `%USERPROFILE%\.lichtfeld\plugins` |

</details>

## 姿態精修

請勿設定 `CAPTURE_BRIDGE_REFINE`。面板的**重建強化**預設為**姿態精修**。請準備同一鏡頭的至少三張重疊照片或影片影格，全景請參考 [360° 精修](#360-精修)。

一般照片與影片使用 OPENCV 相機時，請依提示在 Capture Bridge 按 **啟用畸變校正**，確認更新後的排程，再按 **開始訓練**。其他校正方式請在 Studio 的訓練面板設定。外掛會保留已選用的 Undistort 或 GUT。全景保留 PINHOLE 投影。配對和計時紀錄存於 `refined/work/`。

出現**沿用原始姿態**，表示精修沒有完成，或素材少於三張影像。面板會顯示原因，仍可用 `dataset/` 裡的原始重建訓練。**可靠的匹配點不足**通常是重疊太少。**精修失敗**會列出要查看的紀錄檔，位置在 `refined/work/`，或是 `enhancement.log`。

<details>
<summary>姿態精修時，COLMAP 做了什麼？</summary>

Capture Bridge 會自動執行以下 [COLMAP 指令](https://colmap.github.io/cli.html)。

| 指令 | 功能 |
| --- | --- |
| `model_converter` | 把初始相機與點雲轉成二進位模型。 |
| `feature_extractor`、`matches_importer` | 比對所選影像的特徵。Studio SLAM 全景視角的 SIFT 配對邊長最多 896 像素，訓練影像維持原尺寸。 |
| `point_triangulator`、`bundle_adjuster` | 從對應點推算 3D 位置，再一起調整相機與點以降低重投影誤差。全景訓練視角邊長不超過 512 像素時跑一輪，更大的視角跑兩輪，一般影像跑三輪。 |
| `model_aligner` | 將精修結果對齊原本的相機位置。 |
| `model_analyzer` | 檢查對齊後仍有相機姿態的影像張數。 |

</details>

## 選擇範圍

LoopMap 和 VGGT-Omega 處理一般與 360° 素材的步驟相同。依序選擇**來源 → 引擎 → 範圍 → 重建強化**，再按**開始重建**。

切換一般與 360° 模式時會保留選取的影片或照片資料夾。切換內建引擎時，影片沿用同一段**指定時間**。**影格上限**只套用於本機模型，切到 Studio SLAM 會顯示**完整影片**。

| 範圍 | 送入模型的影像 |
| --- | --- |
| **全部照片** | 讀取資料夾內支援的檔案，不含子資料夾。請按拍攝順序編號，`frame2` 會排在 `frame10` 前面。 |
| **完整影片** | 依**取樣幀率**處理整段影片，最高為原始幀率。 |
| **指定時間** | 包含**起點（秒）**，不含**終點（秒）**。終點設為 0 即取至片尾。 |
| **影格上限** | 只檢查並使用前 N 張照片，或從影片指定起點取 N 幀。要減少視角數請調低 N，幀率決定取樣間隔。 |

**預估視角**不重複計算重疊影像。取樣 10 秒、每秒 2 幀，約有 20 幀，六面投影共 120 個視角，MAX2 開啟**避開接縫**則有 160 個。**批次**包含全域參考與重疊區段。LoopMap 每批最多 96 個視角。若**影格上限**為 12，且開啟**避開接縫**，只要影片夠長，調整取樣幀率都會得到 12 × 8 = 96 個視角。選**完整影片**即可處理更長的序列。推論時若顯存不足，程式會縮小批次重試，顯示卡仍須容納模型與最小批次。

命令列取樣也預設處理全片，每秒取 2 幀。例如 `python bridge.py spherical tour.360 --output frames --start 5 --end 15 --fps 3` 會匯出指定區段。將 `--end 15` 換成 `--limit 12` 表示最多取 12 幀。一般影片請使用 `video`。

MAX2 指定時間範圍時，外掛先核對雙軌時間戳，接著跳至第一個取樣點附近，取得最後一對影格後便停止解碼。用 [173.7 秒原片](design.zh-TW.md#loopmap-360-實測)每秒取 7 幀，完整影片取到 1,216 幀，指定第 40 到 162 秒則取到 854 幀。此項只測取樣。

進度條顯示整體重建步驟，**本步進度**顯示取樣、特徵擷取或匹配的完成比例。載入模型、推論或沿用快取時，面板仍會顯示**累計批次**。長序列會跨區段計數。例如共 6 個區段，每段 10 批，第 2 段的第 3 批就是第 13／60 批。對齊重試時批次數可能改變，面板會改為僅顯示區段內進度。詳見 `model.log`。按**取消重建**或關閉 Studio 都會停止。

長序列需要足夠的工作目錄空間，存放取樣影格、暫存陣列、批次快取，以及輸出的影像和深度圖。取樣幀率過低或突然切換場景，可能讓區段之間缺少足夠的重疊而無法拼接。

[173.7 秒 MAX2 實測](design.zh-TW.md#loopmap-360-實測) 每秒取 2 幀，共 2,088 個視角。LoopMap 與姿態精修保留的工作檔和輸出約 3.87 GiB，其中一半以上是較大的訓練影像，36 批推論快取另占 1.90 GiB。暫存陣列與訓練專案需要額外空間。

想改用其他強化方式或在中斷後重跑，請選擇**同一工作目錄**、模型和素材。外掛會驗證權重、讀圖並檢查 `.capture-bridge-cache/`，單批也能重用。遇到缺少或無效的批次才會將模型載入 GPU。仍需 CUDA，每批影像組合改變時可能要重新推論。拼接與匯出會重新執行。重用預測時，結果頁會顯示**快取命中**次數，每次讀取成功計一批，含重試。快取包含私有場景的幾何資料，完成後會保留。每個工作目錄最多保留 20 GB，約為十段上述錄影。放不下新批次時，會刪除最久沒用到的批次，之後再用到時需重新推論。需要釋出更多空間時，請先確認沒有工作在使用該目錄，再刪除這個快取資料夾。

## Studio SLAM

長影片建議選 **Studio SLAM**，範圍保留 **完整影片**。系統追蹤整個指定區間，**智慧選幀** 決定哪些視角交給訓練。預設不需要 Meta 權重，只有額外勾選 **用 LoopMap 補點** 時才需要。

| 設定 | 預設值 | 作用 |
| --- | --- | --- |
| **範圍** | 完整影片 | 一般單部影片、已拼接 2:1 影片及 MAX2 可選 **指定時間**。起點與終點以整秒輸入，包含起點、不含終點。終點填 0 會處理到片尾。 |
| **取樣幀率** 或 **播放幀率**、**全景解析度** | 10 fps、2K | MAX2 與 360° 照片會轉為 2048 × 1024 或 4096 × 2048 影片。MAX2 最高取到來源幀率，照片序列會保留每張照片，播放幀率決定序列長度。 |
| **解析度上限** | 原始解析度 | 已拼接影片預設直接使用原檔，指定剪輯範圍或縮小尺寸時才重新編碼。 |
| **SLAM 追蹤幀率** | 30 | 每秒追蹤的影格數，受可用影格數限制。 |
| **智慧選幀** | 開啟 | 優先選擇清晰且分布在不同位置的視角。清晰度門檻為中位數的 80%，最大重疊率 70%。關閉後保留所有 SLAM 關鍵幀。 |
| **匯出目標** | 自動 | 影片預設以[每秒 2 幀](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/slam/include/slam/session.hpp#L876-L879)為目標。在 **SLAM 設定** 可指定關鍵幀數或匯出幀率。每組全景匯出六個視角。影片過短或模糊時，組數可能少於指定值。 |
| **忽略天空** | 開啟 | Studio 支援且有權重時可排除天空特徵點，不會產生 3DGS 遮罩。 |
| **稠密深度** | 關閉 | 適用於一般影片與相容的校正素材，可能需要下載深度模型並使用更多顯存。全景維持稀疏追蹤。 |

- **開始重建** 會在背景準備 COLMAP。可依階段查看速度和預估剩餘時間。匯出後可比較追蹤幀數、實際視角數與 Studio 回報的均方根誤差。若有片段未匯出視角，面板會提示，訓練前請檢查涵蓋範圍。
- **即時追蹤** 會用 [Studio Capture](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/python/lfs_plugins/capture/handoff.py) 開啟錄影，投影確認後開始追蹤。**檢查遮罩** 會先開啟遮罩編輯器，可依 Studio 版本檢查行人、拍攝者和範圍設定。後續追蹤與匯出由 Capture 接手。請使用空白專案並先關閉原有的 Capture 素材。
- **多部影片資料夾** 至少需要兩部視野重疊的一般影片。外掛會在新工作目錄建立影片連結。若系統不允許符號連結，請使用同一磁碟，並保留原檔。平行追蹤與子地圖合併由 Studio 處理。此模式不適用於無關場景或多部全景影片。

### 360° 精修

選取 **360° 照片** 或 **360° 影片**，**重建強化**保持**姿態精修**。拍攝時須移動相機並保留重疊。原始 INSV、**即時追蹤** 和 **檢查遮罩** 沿用 Studio 流程。

**LoopMap 或 VGGT-Omega** · 至少使用三張全景。模型從影像預測軌跡，直接交給 [prior-pose-refine](#姿態精修) 和 COLMAP 修正姿態，保留模型原始點雲。COLMAP 執行一輪三角化與束調整。訓練影像會從原始全景圖重新裁切，每面最高 1,104 px，不再使用模型輸入的 384 px。過程不需 SLAM。

**Studio SLAM** · 先追蹤軌跡並匯出六面資料集。按**開始重建**時可使用下列選項。

| 選項 | 適合情境 | 需求 |
| --- | --- | --- |
| **關閉** | 先看 SLAM 全程與覆蓋範圍 | 無額外套件 |
| **六面校正** | 保留 SLAM 軌跡，修正六個視角的固定偏差 | `install.py --slam-only` |
| **姿態精修**（預設） | 依特徵觀測修正各視角並加入 SfM 點 | `install.py --slam-only` |
| **用 LoopMap 補點** | 在任一精修模式下加入跨時間驗證的點 | 完整[安裝](#安裝)，含 LoopMap 權重、CUDA 及研究用途確認 |

Studio SLAM 未勾選補點時不需要 PyTorch 和 Meta 權重。所有 360° 精修皆請勿設定 `CAPTURE_BRIDGE_REFINE`。

Studio SLAM 至少需匯出六個全景時間點。**姿態精修** 需要 [1,000 個初始點](https://github.com/KuoFengYuan/prior-pose-refine/blob/b4529a7ef6870d70ff111ccb4b1462b659343f3c/prior_pose_refine.py#L230-L250) 才能選擇影像配對。SLAM 地圖點不足時仍可選用 **LoopMap 補點**。

兩種流程都保留原始 `dataset/`。修正或補點通過驗證後，Studio 才會載入 `enhanced/`。兩者的 PINHOLE 視角相同，LoopMap 或 VGGT-Omega 精修後，`enhanced/` 的影像像素較多。原始深度圖只搭配原始姿態。點開 **檔案位置** 可複製路徑。`fusion.json` 記錄實際套用項目、略過原因與耗時。診斷見 `setup.log`、`enhancement.log` 及 `refined/work/`。[方法](design.zh-TW.md#全景取景) · [SLAM 實測](design.zh-TW.md#360-精修實測)

出現 **沿用原始姿態 · 修正幅度過大** 時，仍可檢視原始重建並訓練。實測每秒 15 幀、連續 18 張 MAX2 全景時，80 個通過初篩的視角，位置修正中位數達相鄰步距中位數的 20.7%，超過 [20% 上限](../worker/prior.py)，因此保留全部 108 個原始視角。若要重試，可選擇較長、相機有移動且畫面重疊的片段。**精修失敗**表示 COLMAP 等程式中途停止，面板會列出要查看的紀錄檔，位置在 `refined/work/`，或是 `enhancement.log`。若有選擇**用 LoopMap 補點**，只要該步驟正常仍會補點。

## 輸入資料

| 來源 | 需求 |
| --- | --- |
| 照片 | 至少兩個不同位置、畫面重疊的視角。使用一致鏡頭並按拍攝順序編號。已測 JPEG。 |
| 影片 | 單軌 MP4、MOV、MKV 或 AVI。已測 H.264 MP4。按「在 Studio Capture 追蹤影片」可交由 Studio 邊播放邊追蹤。該流程由 Studio 獨立管理，可能下載深度模型權重。 |
| 360° 照片 | [任何 360° 相機](#360-設備與格式)拼接好的正向 2:1 全景圖，依編號排序。可用 JPG、PNG、TIFF、BMP 或 WebP。Studio SLAM 需要相同副檔名，會轉成中間影片。 |
| 360° 影片 | [任何 360° 相機](#360-設備與格式)拼接好的正向 2:1 影片。單軌 MP4、MOV、MKV 或 AVI。請人工確認接縫和投影。 |
| GoPro MAX2 | 選擇「360° 影片」及相容的雙軌 `.360`。選擇整段或指定時間，本機模型也能限制取樣張數。自訂模型從片頭取樣。 |
| Insta360 X5／X6 | 實驗性 `.insv` 僅限 **Studio SLAM**，需保留校正資訊及配套檔案。模型推論請先匯出已拼接的 MP4。 |
| COLMAP 資料集 | 指定含 `images/` 及 `sparse/0/` 或 `sparse/` 的根目錄。cameras、images 和 points3D 皆須有資料，且同為文字或二進位格式。 |

### 360° 設備與格式

外掛讀取的是拼接好的畫面，不限相機型號。只要相機或 App 能匯出等距柱狀投影的 2:1 檔案，就可以使用。

| 相機 | 照片 | 影片 |
| --- | --- | --- |
| GoPro MAX2 | 2:1 JPG，相機的 360 Photo Format 請選 JPG，不要選 36P | 原始 `.360`（需 [FFmpeg 9.1 以上](#影音工具)），或用 [GoPro Player](https://gopro.com/en/us/info/gopro-player) 匯出全景 MP4 |
| GoPro MAX | 與 MAX2 相同 | 用 GoPro Player 匯出全景 MP4 |
| Insta360 X 系列 | [相機內拼接](https://onlinemanual.insta360.com/x6/en-us/operating-tutorials/file-info/xmp)的 JPG，或用 Insta360 Studio 將 `.insp` 匯出為 JPG | 用 Insta360 Studio [匯出 2:1（360° 全景）影片](https://onlinemanual.insta360.com/studio/en-us/operation-guide/file-management/instructions-for-vr-panoramic-video-editing-and-export)。X5 和 X6 的 `.insv` 為實驗性支援。 |
| DJI Osmo 360 | [2:1 JPEG](https://www.dji.com/360/specs) | 相機錄製 `.osv`，請用 DJI Studio 或 DJI Mimo 匯出 2:1 MP4 |
| RICOH THETA X | [2:1 JPEG](https://us.ricoh-imaging.com/product/theta-x/) | 2:1 MP4 |
| 其他 360° 相機 | 拼接好的 2:1 影像 | 拼接好的 2:1 影片 |

請匯出完整的 360° 畫面。重新取景的影片只保留部分視野，**來源**請改選**影片**。

**已檢查的檔案** · 照片：JPG、PNG、TIFF、BMP 和 WebP。影片：H.264 的 MP4 和 MKV、8 位元 H.265 MOV、10 位元 H.265 MP4、ProRes MOV、Motion JPEG AVI。每種影片格式都用一段六秒的影片，分別以 Studio SLAM 和 LoopMap 完成重建。15520 × 7760 的照片也能正常轉成各個視角。這些檔案由同一段錄影轉檔或以程式產生，相機原始素材目前只實測過 GoPro MAX2。

**無法直接讀取** · `.osv`、`.insp`、GoPro MAX 的 `.360`、尚未測試的 MAX2 錄影模式，以及未拼接的雙魚眼影片。請先匯出拼接好的 2:1 檔案。

### 專案目錄

按**開始重建**，系統會在來源檔案或資料夾旁建立獨立目錄。來源唯讀或需改用其他磁碟時，勾選**自訂輸出**。請一起保留資料集和專案，每次匯入都會建立新的訓練目錄。

```text
flight.mp4
flight.mp4.lichtfeld/
  <date>-<time>-<id>/
    dataset/                # images/, sparse/0/, depths/ …
    sample/                 # 影片取幀
    request.json
    model.log
    enhancement.log         # 選用
    prior/ → refined/dataset/  # 一般影像姿態精修
    fusion.json + enhanced/    # 通過驗證的 360° 精修
    roma.json + supplemented/  # RoMa
    training-<id>/
      flight.mp4-<run>.licht
```

以上以本機模型為例，兩種強化方式擇一。專案清單只會新增此 `.licht`，請注意清單的搜尋或篩選條件。只有原本的空白專案仍可用時，Studio 才會自動載入。若已有工作，請先儲存並開啟空白專案，再按**匯入資料集**。現有 COLMAP 資料夾仍可單獨**檢查資料集**。只有按**開始訓練**才會訓練。

姿態精修通過驗證後，外掛會刪除 `refined/work/` 裡的 COLMAP 資料庫和中間模型，保留紀錄、`timing.json` 和 `pairs.json`。精修失敗、取消或未套用時保留全部檔案。若重建途中關閉 Studio，下次在同一工作目錄按**開始重建**時，會清掉那次留下的暫存資料夾、資料庫和模型。其他 Studio 視窗仍在執行的作業，以及舊版留下的作業都不會變動。

**已精修姿態** 表示資料集已通過驗證。全景資料可從 **最近紀錄** 查看更新的姿態數。[180 張全景 JPG 面板實測](design.zh-TW.md#capture-bridge-040)中，1,080 個視角有 976 個更新姿態，全部 1,080 個視角都保留訓練。

**RoMa 新增點數** 顯示實際補入的初始點數。若為零，會沿用原始資料集。

面板的總計包含資料準備、成功的那次匯入和訓練。匯入含儲存專案和加入清單，訓練含暫停和最後存檔。開始訓練前檢視場景的時間不列入。**重建端 GPU** 顯示本機模型程序回報的裝置，沿用快取批次時也會顯示。

請保留專案與執行目錄的相對位置，方便 Studio [還原訓練](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/visualizer/project/project_lifecycle.cpp#L423-L474)。兩者都應留在本機。請求檔含本機路徑，Studio 也可能將[編輯中的腳本](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/visualizer/project/session_state.cpp#L2785-L2841)一併存入 `.licht`。

Studio SLAM 的工作目錄包含 `studio.log`、`slam.json` 及 `dataset/`。依素材另有 `clips/`、`panorama.mp4` 或 `clip.mp4`，轉檔時會寫入 `encode.log`。互動模式由 Studio Capture 控制後續匯出。

在 `slam.json` 可查閱素材處理與 SLAM 匯出各自的秒數。全景會列出完整組數、首末幀與最大幀距。多部影片會列出未匯出的片段索引，從 0 起算。只在總幀數、幀率已知且未降低追蹤幀率時列出追蹤百分比。若 Studio 有回報天空篩選狀態，請對照 `sky_filter` 與要求的 `settings.ignore_sky`。

### 重建強化

預設為姿態精修，選**關閉**可快速預覽。一般照片與影片的內建[姿態精修](#姿態精修)會合併原始點雲與 SfM 點雲。全景另見 [360° 精修](#360-精修)。

360° 精修、RoMa 及外部腳本需要 [PyCOLMAP](https://github.com/colmap/colmap/tree/4.1.1)。模型環境若未安裝，請執行 `python -m pip install pycolmap==4.1.1`。

- **一般照片與影片的外部精修**可用 `CAPTURE_BRIDGE_REFINE` 指定執行檔，優先於內建流程。未安裝輔助程式時會搜尋 PATH 上的 [prior-pose-refine](https://github.com/KuoFengYuan/prior-pose-refine/tree/b4529a7ef6870d70ff111ccb4b1462b659343f3c#2-setup)，需要 Bash 5+，以及 `PATH` 上支援 CUDA 的 COLMAP 4.x。它不會使用安裝程式裝的版本或 `CAPTURE_BRIDGE_COLMAP`。

- **RoMa v2 補點**固定姿態，僅新增通過幾何檢查的點。面板分別顯示特徵檢查和配對已完成的影像對數。配對數記錄在 `roma.json`，安裝步驟見下方。有新增點會載入 `supplemented/`，否則沿用原資料。失敗時請查閱 `enhancement.log`，仍可匯入原本的 `dataset/`。

```bash
source ~/.local/share/lichtfeld-capture-bridge/venv/bin/activate
python -m pip install torchvision==0.24.1 rich tqdm
python -m pip install --no-deps git+https://github.com/Parskatt/RoMaV2.git@6017158bfc3072fd4c5e16a0f67c34a7918375a4
weights="$HOME/.local/share/lichtfeld-capture-bridge/weights/roma"
mkdir -p "$weights"
curl -fL https://github.com/Parskatt/RoMaV2/releases/download/weights/romav2.pt -o "$weights/romav2.pt"
hub=$(python -c 'import torch; print(torch.hub.get_dir())')
rev=adc254450203739c8149213a7a69d8d905b4fcfa
git clone https://github.com/facebookresearch/dinov3.git "$hub/facebookresearch_dinov3_$rev"
git -C "$hub/facebookresearch_dinov3_$rev" checkout --detach "$rev"
```
已有相符的 DINOv3 快取時略過複製步驟。[授權與來源](../THIRD_PARTY_NOTICES.zh-TW.md)適用於選用模型。

## 影音工具

影片和全景需要 `PATH` 上有 `ffprobe` 和 `ffmpeg`，照片不需要。

- Ubuntu · `sudo apt install ffmpeg`
- Windows · `winget install Gyan.FFmpeg`，再開新的終端機並重啟 Studio

Studio SLAM 需要支援 `--slam`、`--slam-no-dense`、`--slam-equirectangular` 和 `--slam-frame-select`。關閉天空篩選需支援 `--slam-no-sky-mask`。建議使用[實測版本](https://github.com/MrNeRF/LichtFeld-Studio/commit/1080732c83ed9340e41ace52ed75515011e94c49)。

`ffprobe` 檢查影片與全景，本機模型的影片取樣使用 FFmpeg。Studio SLAM 處理剪輯、縮放、MAX2 或全景照片序列時，需要支援影像序列、原始視訊、縮放和 libx264 的 `ffmpeg`。可透過 `CAPTURE_BRIDGE_FFPROBE`、`CAPTURE_BRIDGE_FFMPEG`、`CAPTURE_BRIDGE_STUDIO` 指定路徑。Linux 可自動偵測目前的 Studio 執行檔。

直接讀取 MAX2 原始 `.360` 需要支援 Vulkan 的 FFmpeg 9.1 以上。Ubuntu 24.04 內建的版本較舊，請先用 GoPro Player 匯出 2:1 MP4，或改用新版 FFmpeg。執行 `ffmpeg -hide_banner -h filter=v360_vulkan`，有列出 `gopromax` 和 `overlap` 就表示支援。可將支援縮放和原始視訊輸出的投影專用版本放在 `~/.local/share/lichtfeld-capture-bridge/ffmpeg`，編碼器仍由 PATH 尋找。自行指定的 FFmpeg 必須支援兩個階段。廠商原檔無法讀取時，可從 GoPro Player 或 Insta360 Studio 匯出完整的 2:1 全景 MP4。

## 手動安裝

想自行管理各個元件，或安裝程式不支援你的系統時，才需要這一節。

### 本機模型

LoopMap 和 VGGT-Omega 在獨立的 Python 環境執行，需要 Python 3.12、Git 和 CUDA。只用 Studio SLAM 可跳過本節。

**1. 建立並啟用環境。** 外掛會自動使用這個路徑。

Linux · Ubuntu 24.04 請先執行 `sudo apt install python3.12-venv git`。

```bash
python3.12 -m venv ~/.local/share/lichtfeld-capture-bridge/venv
source ~/.local/share/lichtfeld-capture-bridge/venv/bin/activate
```

Windows PowerShell

```powershell
$venv = Join-Path $HOME '.local/share/lichtfeld-capture-bridge/venv'
py -3.12 -m venv $venv
& "$venv\Scripts\Activate.ps1"
```

**2. 在同一個終端機安裝 CUDA 12.8 版 [PyTorch](https://pytorch.org/get-started/locally/) 與共用套件。** 只有 360° 精修和 RoMa 會用到 [PyCOLMAP](https://github.com/colmap/colmap/tree/4.1.1)。

```text
python -m pip install torch==2.9.1 --index-url https://download.pytorch.org/whl/cu128
python -m pip install 'numpy<2' 'scipy<1.16' 'opencv-python-headless<4.12' pillow einops safetensors 'huggingface_hub>=1.0' pycolmap==4.1.1
```

**3. 安裝要用的模型。** 第一行是 LoopMap，第二行是 VGGT-Omega。

```text
python -m pip install --no-deps git+https://github.com/facebookresearch/loopmap.git@551a64e4ec9ec6f1b6e22516589888ed719cee05
python -m pip install --no-deps git+https://github.com/facebookresearch/vggt-omega.git@48b23c8ce72c9a8fcf987f0d7f43d8e4870759f6
```

若使用其他環境，請在啟動 Studio 前將 `CAPTURE_BRIDGE_PYTHON` 設為 Python 執行檔的絕對路徑。

### 本機權重

1. 閱讀[模型條款](../THIRD_PARTY_NOTICES.zh-TW.md#研究模型)，到 [LoopMap](https://huggingface.co/facebook/loopmap) 或 [VGGT-Omega](https://huggingface.co/facebook/VGGT-Omega) 頁面申請存取權，等待核准。
2. 在已啟用的環境登入自己的 [Hugging Face](https://github.com/huggingface/huggingface_hub) 帳號，下載所選模型的檔案，每個約 4.58 GB。

```text
hf auth login
hf download facebook/loopmap model.safetensors --revision 62fda9617533dc0da792a8ac0062b5fb86dfd051 --local-dir "$HOME/.local/share/lichtfeld-capture-bridge/weights/loopmap"
hf download facebook/VGGT-Omega vggt_omega_1b_512.pt --revision 1041e80fc0e911235d3426b0a3d9a81075111a53 --local-dir "$HOME/.local/share/lichtfeld-capture-bridge/weights/vggt-omega"
```

外掛會自動找到這些檔案，**本機權重檔**留白即可。每次重建開始時會[驗證檔案大小和 SHA-256](../worker/checkpoints.py)。使用 v0.4.0 ZIP 時，請在**本機權重檔**選擇檔案。

若放在其他位置，請在**本機權重檔**選擇檔案，或在啟動 Studio 前將 `CAPTURE_BRIDGE_WEIGHTS` 設為 `weights` 資料夾。外掛目錄內原有的 `weights` 仍可使用，並會優先採用。

| 官方檔案 | `weights` 內的路徑 |
| --- | --- |
| [LoopMap](https://huggingface.co/facebook/loopmap/blob/62fda9617533dc0da792a8ac0062b5fb86dfd051/model.safetensors) | `loopmap/model.safetensors` |
| [VGGT-Omega](https://huggingface.co/facebook/VGGT-Omega/blob/1041e80fc0e911235d3426b0a3d9a81075111a53/vggt_omega_1b_512.pt) | `vggt-omega/vggt_omega_1b_512.pt` |

### 安裝 COLMAP

**重建強化 → 姿態精修**需要 COLMAP 4.x 命令列工具，CPU 版即可。將**重建強化**設為**關閉**，或匯入既有資料集時可跳過。

**Windows x64**

1. 安裝 x64 版 [Microsoft Visual C++ 可轉散發套件](https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist)。從 [COLMAP 4.1.1](https://github.com/colmap/colmap/releases/tag/4.1.1) 下載 `colmap-x64-windows-nocuda.zip` 並完整解壓。
2. 在「環境變數 → 使用者變數 → Path → 編輯 → 新增」加入含 `colmap.exe` 的 `bin` 資料夾。
3. 重新開啟 PowerShell，執行 `where.exe colmap` 和 `colmap -h`。確認路徑與版本後重啟 Studio。

**Linux x86-64（[Conda](https://anaconda.org/conda-forge/colmap)）**

```bash
conda create -n capture-colmap --override-channels -c conda-forge 'colmap=4.1.1=cpu*' 'openimageio=3.1'
conda activate capture-colmap
command -v colmap
colmap -h
```

每次先啟用 `capture-colmap`，再從同一終端機啟動 Studio。若版本仍為 3.x，請檢查 `PATH` 順序。[其他安裝方式](https://colmap.github.io/install.html)

<details>
<summary>讓 COLMAP 使用 GPU</summary>

將 CUDA 版放在 `PATH` 前面，以 `colmap -h` 確認顯示 `with CUDA`。內建流程會要求 COLMAP 以 CUDA 擷取與匹配 SIFT 特徵，以及執行束調整（BA）。COLMAP 會依模型規模和 Ceres 支援情況決定 BA 是否使用 CPU。面板顯示要求的運算裝置與重試狀態。

辨識出 GPU 錯誤時，外掛會將原始紀錄保留在 `refined/work/*.gpu.log`，改用 CPU 重試該步驟並完成後續精修。若要重現 CPU 測試，請在啟動 Studio 前設定 `CAPTURE_BRIDGE_REFINE_DEVICE=cpu`，預設為 `auto`。

</details>

<details>
<summary>另一種安裝方式 · 從 GitHub 編譯 COLMAP 4.1.1</summary>

在空白資料夾執行對應系統的指令，從[官方原始碼](https://github.com/colmap/colmap/tree/4.1.1)編譯不含 CUDA 的 COLMAP 4.1.1。LoopMap 仍需 CUDA。[官方編譯說明](https://github.com/colmap/colmap/blob/4.1.1/doc/install.rst)

Git 下載原始碼，vcpkg（Windows）或 apt（Ubuntu）安裝相依套件。CMake 設定建置方式，Ninja 執行編譯。

**Windows x64** · 安裝 Visual Studio 2022「使用 C++ 的桌面開發」、Git、CMake 和 Ninja，開啟 x64 Developer PowerShell。[官方 Windows 編譯流程](https://github.com/colmap/colmap/blob/4.1.1/.github/workflows/build-windows.yml)

```powershell
git clone --depth 1 --branch 4.1.1 https://github.com/colmap/colmap.git colmap-src
git clone https://github.com/microsoft/vcpkg.git
.\vcpkg\bootstrap-vcpkg.bat
cmake -S colmap-src -B build -G Ninja -DCMAKE_BUILD_TYPE=Release `
  "-DCMAKE_TOOLCHAIN_FILE=$PWD/vcpkg/scripts/buildsystems/vcpkg.cmake" `
  -DVCPKG_TARGET_TRIPLET=x64-windows-release -DCUDA_ENABLED=OFF -DONNX_ENABLED=OFF `
  "-DCMAKE_INSTALL_PREFIX=$PWD/colmap-cli"
cmake --build build --target install --parallel 4
Copy-Item .\build\vcpkg_installed\x64-windows-release\bin\*.dll .\colmap-cli\bin\
$env:Path = "$PWD\colmap-cli\bin;$env:Path"
where.exe colmap
colmap -h
```

**Linux · Ubuntu 24.04 x86-64**

```bash
sudo apt-get update
sudo apt-get install git cmake ninja-build build-essential libboost-program-options-dev \
  libboost-graph-dev libboost-system-dev libeigen3-dev libopenimageio-dev openimageio-tools \
  libmetis-dev libgoogle-glog-dev libsqlite3-dev libglew-dev libceres-dev libsuitesparse-dev \
  libunwind-dev libmkl-full-dev
sudo mkdir -p /usr/include/opencv4
git clone --depth 1 --branch 4.1.1 https://github.com/colmap/colmap.git colmap-src
cmake -S colmap-src -B build -G Ninja -DCMAKE_BUILD_TYPE=Release -DBLA_VENDOR=Intel10_64lp \
  -DCUDA_ENABLED=OFF -DGUI_ENABLED=OFF -DONNX_ENABLED=OFF -DCGAL_ENABLED=OFF -DDOWNLOAD_ENABLED=OFF \
  -DCMAKE_INSTALL_PREFIX="$PWD/colmap-cli"
cmake --build build --target install --parallel 4
export PATH="$PWD/colmap-cli/bin:$PATH"
command -v colmap
colmap -h
```

確認第一個路徑指向 `colmap-cli/bin`，版本為 4.1.1。從同一終端機啟動 Studio。日後可將該目錄加入使用者的 `PATH`。

</details>

### prior-pose-refine

下載 [prior-pose-refine b4529a7](https://github.com/KuoFengYuan/prior-pose-refine/tree/b4529a7ef6870d70ff111ccb4b1462b659343f3c)，指令可在 Bash 和 PowerShell 執行。

```text
git clone https://github.com/KuoFengYuan/prior-pose-refine.git "$HOME/.local/share/lichtfeld-capture-bridge/prior-pose-refine"
git -C "$HOME/.local/share/lichtfeld-capture-bridge/prior-pose-refine" checkout --detach b4529a7ef6870d70ff111ccb4b1462b659343f3c
```

## 開發

在原始碼目錄用 `python3 -m unittest discover -s tests -v` 跑單元測試，用 `python3 tools/check_project.py` 檢查雙語文件與 ZIP 內容。使用 `python3 tests/make_fixture.py` 在本機產生 80 張合成影像和四秒 H.264 短片，需安裝 [NumPy](https://github.com/numpy/numpy/blob/main/LICENSE.txt)、[Pillow](https://github.com/python-pillow/Pillow/blob/main/LICENSE) 和支援 libx264 的 FFmpeg。程式不覆寫現有的 `test-data/local/synthetic/`。`python tools/download_weights.py --model loopmap` 會將已核准的權重下載到原始碼目錄的 `weights/` 並驗證。實驗輸出放在 `runs/`，一律不得提交或發布測試資料。
