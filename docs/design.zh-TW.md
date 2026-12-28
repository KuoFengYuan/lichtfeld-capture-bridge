# 模型轉接器與訓練

[English](design.md) · 繁體中文 · [安裝](setup.zh-TW.md)

## Studio 架構

本外掛參照 LichtFeld Studio `1080732c8`，在 Studio 內執行，不修改宿主程式。

| 職責 | Capture Bridge | Studio 參照 |
| --- | --- | --- |
| 生命週期與介面 | [外掛面板](../panels/main_panel.py) 使用原生控制項，搭配 [RML 進度摘要](../panels/main_panel.rml)，註冊與卸載均由 Studio 管理。 | [外掛範本](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/python/lfs_plugins/templates.py) |
| 模型探索 | `models.py` 啟動本機程序，`providers.py` 尋找已載入的自訂外掛。 | [能力註冊](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/python/lfs_plugins/capabilities.py) |
| 擷取 | [素材準備](../capture_media.py) 和 [SLAM 匯出](../slam.py) 在背景執行。[互動預覽](../preview.py) 由主執行緒交給 Capture。 | [Capture 控制器](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/python/lfs_plugins/capture/controller.py) |
| 匯入 | `workflow.py` 從佇列讀取結果，建立新輸出目錄，並以 `min_track_length=0` 呼叫 `load_file`，保留沒有特徵軌跡的初始點。 | [Capture 資料交接](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/python/lfs_plugins/capture/handoff.py) |
| 專案 | 在同一個空白專案載入，確認輸出與資料路徑後呼叫 `project_save_as`，只登錄本次的 `.licht`。 | [Studio 專案清單](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/python/lfs_plugins/asset_manager_panel.py#L3541-L3557) |
| 訓練 | 核對已儲存專案的 UUID 和路徑（未儲存時核對場景代次），檢查資料與輸出路徑、訓練器狀態、參數和覆寫衝突。使用者選擇畸變校正後，透過 Studio 更新訓練排程，另按開始才訓練。暫停、停止與儲存由 Studio 管理。 | [訓練面板](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/python/lfs_plugins/training_panel.py#L3427-L3474) |

面板依循 [Studio 介面設計規範](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/docs/docs/development/ui-design-language.md) 與[混合式面板範例](https://github.com/MrNeRF/LichtFeld-Studio/tree/1080732c83ed9340e41ace52ed75515011e94c49/docs/plugins/examples/03_hybrid_plugin)。進度列顯示目前階段，讀取 [Studio 進度事件](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/app/include/app/slam_cli_progress.hpp) 及 FFmpeg 編碼統計。初始解碼不計入編碼速度，SLAM 速度依終端機顯示的約略幀數估算。模型的步驟編號表示里程碑。

取消 Studio 的[原生檔案或資料夾選擇器](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/python/lfs/py_ui.cpp#L3487-L3510)時會保留原路徑。訓練結束時，面板會等模型存檔完畢，依[訓練器回報的結束原因](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/python/lfs/module.cpp#L1167-L1188)顯示完成、手動停止或失敗。

[SLAM 參數](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/core/argument_parser.cpp#L837-L854) 由外掛轉交給 Studio。[關鍵幀篩選](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/slam/colmap_export.cpp#L3409-L3424) 與[多部影片的平行追蹤](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/slam/include/slam/session.hpp#L86-L96) 均由 Studio 負責。外掛驗證 `images.bin` 中的影像參照、各片段匯出情形與全景六視角組，並將統計寫入 `slam.json`。

## 本機推論

面板啟動可取消的作業。外掛先檢查權重，取樣指定範圍，再把清單傳給[獨立程序](../worker/predict.py)。[Meta LoopMapper](https://github.com/facebookresearch/loopmap/blob/551a64e4ec9ec6f1b6e22516589888ed719cee05/docs/api.md) 固定精修四輪，輸出相機到世界的矩陣。[Meta VGGTOmega](https://github.com/facebookresearch/vggt-omega/blob/48b23c8ce72c9a8fcf987f0d7f43d8e4870759f6/README.md) 使用官方解碼器取得世界到相機的矩陣，先反轉再分組。宿主程式讀取附時間的紀錄，透過回呼刷新面板，無需載入 Torch。

透視影像依 EXIF 轉正後，中央裁切到相同的 16 像素倍數網格。以有限且大於零的 Z 深度反投影並校正 COLMAP 的半像素偏移。Omega 取點時去除低於信心值第 25 百分位的像素。分層取樣使用固定亂數種子，目標為 16 萬個彩色初始點，每個視角至少取一點。[共用匯出器](../providers.py) 同時發布 PNG 訓練影像、COLMAP 文字格式的 PINHOLE 相機、無軌跡點雲、`depths/` 下的同名浮點 TIFF 與 `captures.json`。可在 Studio 選用深度監督。

### LoopMap 與 VGGT-Omega 自動分批

[面板](../panels/estimate.py)在背景讀取資料夾張數或影片片長，以及可用顯存，[預估](../worker/planning.py)不重複視角數與包含重疊、全域參考的推論批次數。顯存未知時，先按最大批次估算。工作程序載入模型前會讀取 CUDA 可用顯存。Windows 的 NVIDIA SMI 若只列出一張顯示卡，也會參考整張卡的可用顯存，採用較小值。

| 輸入 | LoopMap 每批視角 | VGGT-Omega 每批視角 |
| --- | --- | --- |
| 384 px 一般影像 | 24、48、64、96，可用顯存門檻為 0、6、7、10 GiB | 12、24、48、96，門檻為 0、8、9、11 GiB |
| 384 px 全景 | 同上，向下取整組，9 GiB 起可用 96 個視角 | 24 |
| 512 px | 12，6 GiB 起為 24 | 一般影像為 12，9 GiB 起為 24。全景為 24 |

推論時若 CUDA 無法配置記憶體，程式會把每批上限縮至約三分之二，最少八個一般視角或三組全景，總量不足時以實際數量為準。重試時會為整段序列重新分批，並重用相符的快取。

**全部照片**與**完整影片**會依序處理所有照片或取樣影格。**影格上限**限制的是來源張數，與顯存決定的每批張數分開設定。[序列分析程式](../worker/sequence.py)評估縮圖清晰度和相鄰畫面的相似度，全景則比較相鄰時間點的相同方向。[分批程式](../worker/batching.py)會將中間的參考影像移至附近分數較高的位置，同時保留首尾與原始順序，適合連續拍攝的素材。

每次多批拼接會選出全域參考影像，並將相鄰局部批次保持至少三分之一的重疊。分段門檻為每批張數的 8 倍，最低 128 張、最高 576 張。超過門檻時，先各自重建互相重疊的區段，再統一對齊。程式用共同影像的深度取樣點與相機中心估計相似變換，在重疊處平滑銜接旋轉與位置，每張影像依序輸出一次。VGGT-Omega 的深度圖、內參與信心圖來自同一批預測，尺度校正只套用至深度。拼接失敗且能再增加重疊時，程式會加密分批重試一次。若仍不一致就停止輸出。同一全景的所有視角都保留在同一批。對齊時，每對批次最多取 96 個共同視角。混合時，同一全景各面使用相同權重，深度也取自同一批。

一般或全景影像超過 96 個視角時，縮放後的 RGB 陣列會使用記憶體映射暫存檔，合併後的深度與信心陣列也採用同樣方式。外掛會在工作目錄下的 `.capture-bridge-cache/` 保留所有完整批次。單批與多批共用查詢方式，首次缺少可用預測時才載入模型，供後續批次重用。快取鍵包含模型、權重摘要、陣列尺寸、資料型別與依順序排列的縮放後影像像素摘要。未寫完的檔案不會成為正式快取。[工作目錄與快取管理](setup.zh-TW.md#選擇範圍)。

## 全景取景

[外掛投影](../worker/geometry.py)參考 [SplatRig 的視角配置](https://github.com/KuoFengYuan/splatrig/blob/7c446a5f52be8e59b2219935479d357217aa1199/src/splatrig/panorama.py)。六個 104° 視角涵蓋完整球面。MAX2 避縫模式在每顆鏡頭上取四個 80° 視角，略過地面、部分側面和上方。兩種模式均以雙倍解析度取樣、水平環繞及面積降採樣。同一時間點共用一個擷取編號，固定視角間的相對旋轉。多數姿態必須落在代表旋轉的 30° 內，再取其平均旋轉與相機中心中位數。避縫模式仍以共用中心近似，另保留鏡頭標籤。未知尺度無法直接套用實體鏡頭間距。

### 模型直接精修

**LoopMap** 和 **VGGT-Omega** 可把模型預測的 COLMAP 資料直接交給 [prior-pose-refine b4529a7](https://github.com/KuoFengYuan/prior-pose-refine/tree/b4529a7ef6870d70ff111ccb4b1462b659343f3c) 與 COLMAP，無須外部姿態、點雲或 SLAM。至少使用三張重疊全景，原圖解析度足夠時，[配對程式](../worker/native_refine.py)會重投影至最高 768 px 用於 SIFT。訓練與配對影像會先指定視角編號，再用[最多四個執行緒](../worker/image_io.py)寫入 PNG。

[全景檢查](../worker/rig.py)會依 `captures.json` 和工作設定核對名稱、順序、投影與各時間點的六或八個姿態。下方的[姿態篩選](../worker/prior.py)要求全程至少 60% 視角合格，修正量中位數不得超過 1.5° 或步長中位數的 20%。修正後保留原始 PINHOLE 影像、內參與模型點雲。COLMAP 執行一輪三角化與束調整。新增點只用來求解姿態，原始深度圖仍與原相機一起留在 `dataset/`。若特徵觀測不足或無法對齊，程式會保留原始匯出，在 `fusion.json` 記錄原因。`eligible` 記錄合格視角數。只要有合格視角，`median_degrees` 會記錄旋轉角度中位數，`median_step_fraction` 則記錄位移中位數相對於步長中位數的比例。

### Studio SLAM 的六面匯出

選用 Studio SLAM 時，[全景精修程序](../worker/panorama.py)讀取本次重建的 [Studio 匯出](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/slam/colmap_export.cpp#L3719-L3728)。[幾何檢查](../worker/rig.py)依[時間與視角編號](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/slam/colmap_export.cpp#L4169-L4171)分組，容許跳號。每組須有六個共心視角、固定相對方向，共用一台正方形 PINHOLE 相機。沿用相同像素、內參與 SLAM 點雲。

- [六面校正](../worker/calibration.py)使用 [RootSIFT](https://www.robots.ox.ac.uk/~vgg/publications/2012/Arandjelovic12/) 匹配相鄰時間和重訪位置，最多取 256 組。每個方向只估一組固定旋轉與平移。保留約五分之一的時間對驗證，對極誤差中位數須下降 2% 以上，第 90 百分位也不得變差。旋轉上限為 1.5°，平移上限為 SLAM 步長中位數的 15%。
- [姿態精修](../worker/prior.py)透過 [prior-pose-refine](https://github.com/KuoFengYuan/prior-pose-refine/tree/b4529a7ef6870d70ff111ccb4b1462b659343f3c) 選取最多 25 個共視鄰居及前後各 3 張影像。COLMAP 使用 OPENCV 內參執行三角化與束調整。訓練視角邊長不超過 512 像素時跑一輪，更大的視角跑兩輪。Studio SLAM 的 SIFT 配對邊長上限為 896 像素，輪數依匯出的影像尺寸決定。對齊容差為非零步長中位數的 70%。少於 20 筆觀測、偏轉超過 3° 或位移超過步長中位數 35% 的視角，不採用獨立解。每組至少需要三個可信視角。40 至 160 筆觀測間逐步增加獨立解的權重，位移或旋轉較大時下修。新增的 SfM 點至少有兩筆觀測且重投影誤差低於 8 px。
- [LoopMap 補點](../worker/depth_fusion.py)最多取 8 個區段，每段至多 8 個時間點，每個時間點六個 256 px 視角。依相機中心距離中位比例估算各區段尺度，檢查焦距、方向及位置一致性。以原始 SLAM 姿態和 [LoopMap 相機 Z 深度](https://github.com/facebookresearch/loopmap/blob/551a64e4ec9ec6f1b6e22516589888ed719cee05/loopmap/inference.py#L20-L30) 反投影。每個點至少要有另外兩個時間點支持，深度差小於 7%、RGB 平均絕對差小於 22/255、視差角正弦大於 0.03。以體素去重後最多保留 16 萬點。

[安裝與選項](setup.zh-TW.md#360-精修) · 這些修正描述虛擬視角，沒有公尺尺度或實體雙鏡頭標定。只有通過檢查的候選資料集才會載入。SLAM 的 RMSE 仍是追蹤時的數值。

## 串接模型

模型已有 [COLMAP](https://colmap.github.io/format.html) 輸出時，直接使用「COLMAP 資料集」。若要加入引擎選單，可在自己的 Studio 外掛註冊能力，指定外掛名稱與唯一的引擎名稱。

```python
import lichtfeld as lf
from .backend import reconstruct

NAME = "capture_bridge.v1.MyModel"

def on_load():
    lf.plugins.register_capability(
        NAME, lambda args, ctx: {"worker": reconstruct},
        plugin_name="my_plugin", requires_gui=False,
    )

def on_unload():
    lf.plugins.unregister_capability(NAME)
```

註冊的函式在 Studio 介面執行緒上執行，應立即回傳。外掛在背景呼叫 `reconstruct(request, cancel, status)`。背景作業不要呼叫 Studio 介面，模型相依套件應使用獨立程序。定期檢查 `cancel.is_set()`，透過 `status(text)` 回報進度。轉接器自行執行授權檢查，執行期間保持載入。

| 請求欄位 | 意義 |
| --- | --- |
| `source`、`mode` | 絕對路徑與 `photos`、`video`、`panorama`（2:1 照片資料夾）或 `spherical`（2:1 影片）。遇到不支援的模式應明確拒絕。 |
| `workspace` | 本次工作專用的新目錄。保留原始素材。 |
| `fps`、`limit` | 指定取樣幀率與來源影格上限。 |

自訂 `capture_bridge.v1` 轉接器沿用數值影格上限，自行管理分批。MAX2 會先投影選取的影格，再把 `panorama` 資料夾交給轉接器。完整影片與時間範圍選項適用於 Studio SLAM 及兩款內建模型。

回傳工作目錄內的資料集路徑，或回傳含 `views` 和 `points` 兩個可迭代物件的字典。後者會產生文字稀疏模型並複製影像。模型轉接器需先完成座標與內參轉換。若模型提供相機到世界的旋轉 R 與相機中心 C，應使用 R 的轉置與平移量 −RᵀC。

| 預測欄位 | 必要資料 |
| --- | --- |
| `views` | 至少兩個字典。各含 `image`（去畸變影像路徑）、`size`（寬、高）、`pinhole`（像素單位的 fx、fy、cx、cy）、`qvec`（世界到相機的單位四元數，wxyz）及 `tvec`（tx、ty、tz）。 |
| `points` | 非空的 (X, Y, Z, R, G, B) 序列。位置和相機共用世界座標及尺度，顏色為 0 至 255 的整數。 |

可先產生[合成影像序列](setup.zh-TW.md#開發)。在 Studio Python 編輯器執行以下範例，替換為實際的 [demo_provider.py](../tests/demo_provider.py) 路徑。選擇「照片 → Synthetic wall」及產生的 `photos/` 資料夾。結束後執行 `demo["unregister"](lf)`。

```python
import lichtfeld as lf
import runpy
demo = runpy.run_path("tests/demo_provider.py")
demo["register"](lf)
```

## 選配的姿態精修

本節適用於一般照片和影片。模型直出或 Studio SLAM 的全景精修另見[全景取景](#全景取景)。

Linux 和 Windows 共用的精修流程呼叫 [prior-pose-refine b4529a7](https://github.com/KuoFengYuan/prior-pose-refine/tree/b4529a7ef6870d70ff111ccb4b1462b659343f3c) 的外部輔助程式和[自動選擇 CUDA 的 COLMAP](setup.zh-TW.md#安裝-colmap)。每張先選六張共視影像與前後各兩張。SIFT 特徵少於 1,500 個或相機運動突變的影像，會保留較大共視範圍的 25 張候選配對。一般單鏡頭影像完成三輪三角測量和束調整後，再對齊相機。少於 20 筆觀測的影像沿用對齊後的原始姿態。流程合併原始點雲和 SfM 點雲，讓 Studio 在訓練時執行一次去畸變。

兩種精修流程都在獨立程序中使用最多四個 CPU 執行緒[準備訓練影像](../worker/native_refine.py)，依輸入順序預先指定檔名與裁切尺寸。面板顯示已完成的張數，全部 PNG 寫入後才將影像目錄交給 COLMAP。中止時會清除暫存檔。

### 外部執行檔

面板的 **姿態精修** 用 [prior-pose-refine](https://github.com/KuoFengYuan/prior-pose-refine/tree/b4529a7ef6870d70ff111ccb4b1462b659343f3c#3-input) 做單鏡頭 OPENCV 校正，重建 SfM 點。對齊容許值設為非零相鄰位移中位數的 30%，保留相對尺度。需要公尺單位時，依下列方式在外部處理。

1. 保留原始匯出。選用單鏡頭、有重疊與視差的影像。以已知基線或量測距離求出尺度，將相機平移及三維點乘以相同倍率。單純轉成 BIN 會保留原單位。
2. 對已換算成公尺的副本執行以下指令。此例以一般透視鏡頭、SfM 初始點和無深度監督為條件。若只有相對尺度或使用 360° 虛擬相機組，請略過本步驟。

```bash
mkdir -p run/prior
colmap model_converter --input_path metric/sparse/0 --output_path run/prior --output_type BIN
prior-pose-refine metric run/refined --prior-model run/prior --camera-model OPENCV --init-points sfm --no-depth
```

3. 透過 **COLMAP 資料集** 匯入 `run/refined/dataset`，檢查註冊影像數與離群相機。使用相同的保留影像和訓練預算比較兩條流程。精修也會更換初始點雲。

## 拍攝限制

MAX2 目前需兩條 5888 × 1920、全範圍 8 位元 GoPro H.265 影像軌，封包時間戳必須相同。投影依實際軌道索引與 64 像素重疊區處理。本機模型直接讀取 4096 × 2048 JPEG，在 `sample/capture.json` 保留原始幀號、PTS 和時間基準。Studio SLAM 將投影後的影格直接送入 H.264 編碼器，先把全範圍轉為影片亮度範圍。2K 模式會將 4K 投影縮小。自訂引擎會收到全景照片資料夾。請人工檢查接縫。INSV 的[宿主校正流程](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/slam/recording_calibration.cpp#L364-L418) 取決於鏡頭資訊與軌道配置。

## Studio SLAM 實測

**一段私人 GoPro MAX2 實拍錄影** · 173.7 秒 · 兩條 5888 × 1920、29.97 fps 影像軌 · 每秒取樣 10 幀，共 1,737 幀全景。僅使用影片，不匯入外部相機姿態或點雲。

**設備與軟體** · RTX 5070 12 GB · Core Ultra 7 265K · 64 GB RAM · Ubuntu 24.04.4 · [Studio 1080732c8](https://github.com/MrNeRF/LichtFeld-Studio/commit/1080732c83ed9340e41ace52ed75515011e94c49) · [FFmpeg](../THIRD_PARTY_NOTICES.zh-TW.md#影音工具和資料) 9.1.git 用於 Vulkan 投影，6.1.1 用於 H.264 編碼（veryfast、CRF 15）。

### 2K 全片處理

為了比較同一段完整影片，測試直接呼叫 [0.2.1 取樣流程](https://github.com/KuoFengYuan/lichtfeld-capture-bridge/blob/4542b982285d20f53c153d98d01a2aec3fb378b8/bridge.py#L168-L200)，將上限調至面板範圍外的 1,800 幀。兩組使用相同的 Studio 設定。SLAM 以最高 30 fps 追蹤 2K 影片，關閉稠密深度。選幀門檻為清晰度中位數的 80%，最大重疊率 70%。每組全景匯出六個視角。

每種流程各跑三次，交替先後順序。耗時與中間檔大小取中位數，視角數列出範圍。直接編碼使資料集準備時間縮短 **23.5%**，中間檔減少 **78.5%**。中間檔只計算 JPEG 序列和 MP4，不含原檔與匯出資料。

| 流程 | 素材處理 | SLAM 與匯出 | 全程含驗證 | 中間檔 | 匯出視角 |
| --- | ---: | ---: | ---: | ---: | ---: |
| JPEG → MP4 | 58.93 秒 | 29.14 秒 | 88.09 秒 | 1,625 MB | 1,470–1,476 |
| 直接編碼 MP4 | 39.46 秒 | 27.94 秒 | 67.42 秒 | 349 MB | 1,512–1,518 |

另一次畫質測試中，0.3.0 追蹤到 1,733 幀，匯出 253 組全景（1,518 個視角），Studio 回報 RMSE 為 1.10 px。下表以兩組共同保留的 19 個時間點、114 個視角計分。

| 2K 輸入流程 | 訓練／測試視角 | 資料集準備 | 3DGS | PSNR | SSIM | LPIPS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 4K JPEG 序列 → 2K 影片 | 1,440／120 | 89.26 秒 | 67.09 秒 | 22.882 dB | 0.837 | 0.270 |
| 直接編碼 2K 影片 | 1,380／138 | 66.37 秒 | 66.61 秒 | 22.887 dB | 0.838 | 0.267 |

### 2K 與 4K

第二組實驗重新切分資料，比較共同保留的 23 個時間點、138 個視角。從 [Studio 儲存的評估影像](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/training/metrics/metrics.cpp#L2655-L2710) 取出渲染圖，分別以 2K 和 4K 來源作為參考。1024 px 的影像以 2 × 2 像素取平均，統一在 512 × 512 計分。在這段錄影中，**2K** 較快，兩種參考下的分數也最高。4K 地圖點較多（94,281 比 55,196）。

| 來源與訓練視角邊長 | 訓練／測試視角 | 資料集準備 | 3DGS | 以 2K 為參考的 PSNR | 以 4K 為參考的 PSNR |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2K · 512 px | 1,380／138 | 67.71 秒 | 65.21 秒 | 23.41 dB | 23.25 dB |
| 4K · 512 px | 1,296／162 | 112.34 秒 | 73.87 秒 | 23.11 dB | 22.98 dB |
| 4K · 1024 px | 1,296／162 | 112.34 秒 | 127.51 秒 | 23.19 dB | 23.06 dB |

**方法與限制** · 3DGS 使用 MRNF、線性排程、15,000 次迭代、隨機種子 42、140 萬點上限，並指定 `--no-calibration-correction`。時間含評估與存檔。測試副本重新編排檔名，保證每個測試時間點的六個視角都不參與訓練，只對共同保留的視角取平均。SLAM 仍使用整段影片估計幾何。各組的訓練視角與編碼後的像素有差異，每個模型只訓練一次，第一組微小的 PSNR 差距不足以判定畫質優劣。這項實驗量測視角重現品質，沒有測量級幾何真值。

**其他驗證** · 12 秒已拼接片段自動選幀匯出 114 個視角、保留全部關鍵幀為 138 個、指定 8 個關鍵幀為 48 個、指定每秒 1 幀為 72 個。從實拍影片擷取兩段重疊的一般影片，兩段都有匯出，共 36 個視角，耗時 2.63 秒。另以 180 張實拍衍生的 4K 全景照片測試標頭檢查，四路平行處理讓耗時中位數從 5.61 秒降至 1.50 秒，每種設定執行三次。以上時間不含訓練。

Linux 介面測試涵蓋九種 Studio 主題與 1366 × 780 視窗。輸入兩段互不重疊的影片時，Studio 只匯出其中一段的視角，面板會標示**部分重建**。另測試了暫停、繼續並完成 2,500 步訓練，以及在另一輪訓練中途按停止。

### 360° 精修實測

使用上方相同的 MAX2 影片和 RTX 5070 主機。Capture Bridge 0.4.0 沿用同一份 1,518 視角的 SLAM 輸出。**姿態精修** 平均提升 0.46 dB，23 個時間點中有 22 個改善。精修後再加 LoopMap 補點，PSNR 變化 +0.06 dB，準備時間多 28.4 秒。

| 2K · 15,000 步 | PSNR | SSIM | LPIPS ↓ | 精修 | 3DGS | 估計總計 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 純 SLAM | 23.39 dB | 0.8463 | 0.2601 | — | 69.8 秒 | 136.2 秒 |
| 六面校正 | 23.59 dB | 0.8519 | 0.2547 | 9.3 秒 | 69.4 秒 | 145.1 秒 |
| 六面校正 + LoopMap | 23.69 dB | 0.8537 | 0.2453 | 37.5 秒 | 83.5 秒 | 187.4 秒 |
| 姿態精修 | 23.85 dB | 0.8565 | 0.2478 | 40.8 秒 | 76.8 秒 | 184.0 秒 |
| 姿態精修 + LoopMap | 23.91 dB | 0.8572 | 0.2423 | 69.2 秒 | 85.0 秒 | 220.5 秒 |

- **分組** · 保留 23 個完整時間點，每組六面。以 1,380 個視角訓練，評估全部 138 個留測視角，每面 512 px。沿用上方 MRNF 設定，對所有視角和亂數種子 42–44 的全畫面分數取平均。各次姿態精修提升 +0.45 至 +0.47 dB。幾何估計和原始 55,196 個 SLAM 點使用全片。新增 SfM 點至少有兩個訓練觀測值，只用訓練視角取色。LoopMap 僅用訓練影像。這是單一場景，沒有獨立測量真值。
- **耗時** · 總時間加總相同的 66.37 秒 SLAM 準備、量測一次的精修和三次訓練含評估與存檔的中位數。姿態精修、精修加 LoopMap 和 3DGS 訓練的顯示記憶體峰值依序為 1,637 / 4,172 / 2,714 MiB。每 200 毫秒取樣，含桌面用量。
- **改善來源** · 使用 [prior-pose-refine b4529a7](https://github.com/KuoFengYuan/prior-pose-refine/tree/b4529a7ef6870d70ff111ccb4b1462b659343f3c) 和 [COLMAP CUDA](https://github.com/colmap/colmap/commit/6b5b1a855fcfe4ef809d20c1f8c6466172d38fa2)，另以亂數種子 42 試跑三輪。單換相機姿態 +0.39 dB，僅加 SfM 點 +0.05 dB。另用原始 OPENCV 解，在相同的 480 px 中央區域排除去畸變邊框後，從 23.39 升至 23.90 dB。外掛保留 PINHOLE 影像並限制姿態變化。
- **人物影響** · 另用 [Mask R-CNN](../THIRD_PARTY_NOTICES.zh-TW.md#選用強化功能) 排除可能有人物的區域，平均保留 93.0% 像素，分數由 25.83 升至 26.30 dB。訓練與上表評分均未使用遮罩。
- **4K 輸入** · 亂數種子 42–44，純 SLAM → 姿態精修平均為 22.98 → 23.62 dB。用 1,296 個視角以 512 px 訓練，留測其餘 27 個時間點共 162 個視角。取其中與 2K 相同的 138 個時間與方向，4K 姿態精修前後為 22.967 → 23.618 dB (+0.651 dB)。各自以該解析度的影像為評估基準。
- **SIFT 邊長** · 同一組 4K 影像僅調整特徵擷取尺寸。1,024 / 896 / 768 / 512 px 的額外處理各量一次，依序為 127.5 / 117.0 / 92.5 / 54.8 秒。同三個亂數種子的平均 PSNR 為 23.627 / 23.614 / 23.591 / 23.534 dB。 採用 896 px 上限後重新精修花了 118.9 秒，結果見上一項。
- **精修輪數** · 另取各自相同的配對跑一、二、三輪。2K 為 23.842 / 23.867 / 23.849 dB，後兩輪共 23.7 秒。4K 為 23.541 / 23.609 / 23.637 dB，後兩輪共 31.8 秒。
- **30,000 步** · 同一組 2K 影像，亂數種子 42，純 SLAM → 姿態精修為 23.51 → 24.01 dB。

## LoopMap 360° 實測

沿用上方的 [MAX2 影片與 RTX 5070](#studio-slam-實測)，只輸入影像。每秒取 2 幀，[LoopMap](https://github.com/facebookresearch/loopmap/tree/551a64e4ec9ec6f1b6e22516589888ed719cee05) 將 348 張全景分為六個區段，共 60 個重疊批次，每批 96 個視角。全部 2,088 個視角各輸出一次。[姿態精修](#全景取景) 以 768 px 匹配 49,577 對影像。三個訓練種子的平均 PSNR 提升 **0.67 dB**，29 個留測時間點有 29 個改善。

| 流程 | PSNR | SSIM | LPIPS ↓ | 準備 | 3DGS | 估計總計 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 純 LoopMap | 23.385 dB | 0.8289 | 0.2456 | 629.0 秒 | 46.5 秒 | 675.5 秒 |
| 加姿態精修 | 24.056 dB | 0.8482 | 0.2299 | 781.7 秒 | 46.2 秒 | 827.9 秒 |

- **評估方式** · 每批推論四輪。從第六個時間點開始，每隔 12 個時間點保留一整組六面。用 1,914 個視角訓練，留測 174 個，在 384 px 全畫面評分，不套遮罩。MRNF 線性排程、15,000 步、上限 60 萬點，關閉校正補償，亂數種子 42–44。全片參與相機估計。兩組使用相同內參、RGB 與 145,464 個取自訓練視角的初始點，僅改變相機姿態。上方 SLAM 實驗的留測時間點與解析度不同。
- **耗時** · 從空快取重建一次。純 LoopMap 計時至模型輸出，第二列另含環境檢查、[prior-pose-refine](https://github.com/KuoFengYuan/prior-pose-refine/tree/b4529a7ef6870d70ff111ccb4b1462b659343f3c)、驗證與匯出。總計加上訓練含評估和存檔的中位數。每 200 毫秒取樣，含桌面的顯示記憶體峰值為準備 8,367.0 MiB、訓練 2,166 MiB。
- **精修輪數** · 另用同一組匹配做對照。三角化與束調整跑一輪為 24.06 dB，三輪為 24.08 dB。後兩輪多花 73.4 秒。一輪在 29/29 個留測時間點的 PSNR 高於純 LoopMap。
- **重現性** · 重用同一組 60 批預測時，4,180 個匯出檔逐位元組相同。兩次空快取推論的訓練影像相同，有 14 批預測不同。各組對照都共用同一次預測。束調整代價從 0.86 降到 0.66 像素，達到迭代上限。
- **指定時間** · 取前 8 秒、每秒 2 幀。[取得最後一對影格後停止解碼](../bridge.py)，取樣耗時中位數從 30.48 秒降到 2.87 秒。各跑三次，16 張 JPEG 都與整段解碼的輸出逐位元組相同。此項不含推論與訓練。
- **未見時間點** · 另取 29 個完全未參與重建、精修或訓練的影格。使用原有 2,088 個視角訓練，依顯示時間戳在相鄰的相機中心做線性內插、旋轉做球面線性內插。使用相同三組種子，174 個新視角為 19.804 → 19.764 dB（-0.040 dB），結果包含軌跡內插誤差。

## 驗證

Linux x86-64、RTX 5070、Studio `2de8f4f49`、Python 3.12、PyTorch 2.9.1+cu128。原始檔僅保留於本機。以 PyCOLMAP 檢查相機中心、影像引用及深度圖配對。

| 實拍素材與其他測試 | 驗證結果 |
| --- | --- |
| MAX2 原檔，LoopMap 避縫，第 1 到第 12 秒，每秒 1 組 | 面板產生 96 張 384 px 影像、96 張深度圖與 159,936 個初始點。匯入後以 60 萬點上限完成 6,000 步 MRNF。 |
| 同一支錄影，從片頭每秒取 2 組，共 3 組 | LoopMap 與 Omega 各產生 24 個 512 px 避縫視角，命令列各完成 500 步訓練。LoopMap 另於介面完成 3,000 步。 |
| 同一段手機透視照片序列 | LoopMap 取 24 張，Omega 取 12 張，命令列各完成 500 步。 |
| Studio SLAM 與自訂模型 | 先前驗證涵蓋手機照片、衍生影片、已拼接全景、MAX2 和合成牆面轉接器。 |

上述測試驗證資料交接與訓練，無獨立測量真值。長篇 360° 影片可用 Studio SLAM 或讓本機模型自動分批。即時相機、持續即時效能及 X5／X6 原檔尚未實測。

## 走廊

[影像來源與軟體版本](../THIRD_PARTY_NOTICES.zh-TW.md#走廊) · LoopMap 將 881 張 1920 × 1440 實拍 JPEG 分為 4 個區段、32 個重疊批次，成功註冊全部視角。僅依拍攝順序輸入照片，未匯入原始掃描的相機姿態、深度圖或點雲。26 秒動畫分為 LoopMap（0–3.5 秒）、姿態精修（3.5–6 秒）與 3DGS（6–26 秒）。各段進度條顯示該段的播放進度。右上角的路線圖同步顯示虛擬鏡頭沿走廊前進，穿過藍門進入辦公區。

### 使用 881 張照片的訓練耗時

測試設備為 Ubuntu 24.04、RTX 5070 12 GB、Core Ultra 7 265K 與 64 GB RAM，每種設定各跑一次。Studio 使用 MRNF 訓練 15,000 步，高斯數量上限 140 萬，隨機種子為 42，開啟去畸變並關閉相機標定修正。

| 流程 | 訓練解析度 | 強化 | 訓練與存檔 | 估計總耗時 |
| --- | ---: | ---: | ---: | ---: |
| LoopMap | 384 × 288 | — | 44.3 秒 | 557.8 秒 |
| LoopMap + GPU 姿態精修 | 1536 × 1152 | 258.9 秒 | 152.3 秒 | **924.7 秒** |
| LoopMap + RoMa v2 | 384 × 288 | 150.6 秒 | 46.6 秒 | 710.7 秒 |

各組均計入同一次 LoopMap 重建，排除評分、驗證與渲染時間。監控中斷 27.9 秒，依紀錄時間估算重建約 513.5 秒。GPU 精修使用 CUDA 加速 SIFT 特徵擷取與配對，耗時已計入另外量測的 84.7 秒影像準備時間，比前次 CPU 精修的 359.8 秒 **縮短 28.0%**。

5,328 對影像中有 4,758 對各保留至少 20 個通過幾何驗證的匹配。三輪束調整的代價都下降，但均達迭代上限。精修後合併 241,229 個 SfM 點與 159,461 個 LoopMap 點。另一組 RoMa 實驗固定 LoopMap 相機姿態，新增 84,321 個點。

**高解析備圖實測** · 同機[依序備圖](https://github.com/KuoFengYuan/lichtfeld-capture-bridge/blob/8d8bafce071ac00b93bf3fc98b00dec12d39bc9f/worker/native_refine.py#L143-L159)需 84.15 秒，四個執行緒需 **25.57 秒**，速度為原本的 3.29 倍。兩組輸出的 881 張 1536 × 1152 PNG 逐位元組一致。使用 Python 3.12.13、Pillow 13.0.0，先依序再平行，各量測一次完整備圖程序。磁碟快取可能影響結果，上表總耗時保留原始依序備圖紀錄。

### 保留 111 個視角驗證

三組皆以 1536 × 1152 解析度、相同的 770 張照片另行訓練，從第 1 張起每隔 8 張保留 1 張。全部 881 張照片皆參與幾何估計，保留視角不參與 3DGS 訓練與初始點取色。兩組未精修的模型將 LoopMap 相機內參等比放大 4 倍。

| 流程 | 平均 PSNR | 較 LoopMap 提升 | 改善視角數 |
| --- | ---: | ---: | ---: |
| LoopMap | 26.45 dB | — | — |
| LoopMap + GPU 姿態精修 | **29.80 dB** | **+3.35 dB** | 109 / 111 |
| LoopMap + RoMa v2 | 26.48 dB | +0.02 dB | 62 / 111 |

逐張取相同的 1408 × 1024 中央區域，避開去畸變邊界，計算 RGB8 PSNR 後取平均。差值以未四捨五入的分數計算。CPU 精修在相同視角為 29.74 dB，單次實驗相差 0.06 dB，尚不足以判定 GPU 版畫質較好。動畫模型的 29.99 dB 另以全部 881 張訓練影像評分，計算原始鏡頭投影下的有效像素。

## 室內掃描

[Capture Bridge 75aba0b](https://github.com/KuoFengYuan/lichtfeld-capture-bridge/commit/75aba0bc3d945e172098a58a5bdb08825a8bcc24) 依拍攝順序讀取同一房間的 405 張實拍照片。本次從空白批次快取開始，量測一次重建及一次使用全部 405 張照片的訓練。

**訓練設備** · NVIDIA GeForce RTX 5070 Ti（16 GB 顯存）、Intel Core i7-14700F、96 GB 系統記憶體。

| 階段 | 結果 | 耗時 |
| --- | --- | ---: |
| LoopMap | 384 × 288 像素、405 個相機姿態、159,975 個初始點 | 166.4 秒 |
| 3DGS 訓練 | MRNF、15,000 步、1,400,000 個高斯點 | 137.5 秒 |

LoopMap 先推論 1 批全域參考影像，再處理 6 批互相重疊的局部影像，每批 96 張。每張照片只輸出一次。重建計時包括權重驗證、讀圖與縮放、推論、拼接及匯出 COLMAP 資料集。

CPU 姿態精修配對了 3,759 對影像，執行 3 輪三角化與光束法平差，保留全部 405 個相機姿態。程式將 82,454 個 SfM 點與原有的 159,975 個 LoopMap 點合併。Studio 使用全部視角訓練，啟用 **去畸變**，亂數種子設為 42。訓練耗時取自 Studio 完成紀錄。表中不計 CPU 精修、影片渲染與編碼時間。

[16 秒示範動畫](../THIRD_PARTY_NOTICES.zh-TW.md#室內掃描) 依序呈現相機軌跡、合併後的 242,429 個點與訓練完成的室內場景。展示畫面避開電腦螢幕和個人物品特寫。這組資料沒有經過實測校正的公尺尺度。

### 室內掃描的 PSNR

峰值訊噪比（PSNR）衡量渲染影像與參考照片之間的像素差異。在相同評估條件下，分貝值越高，代表像素誤差越小。PSNR 無法衡量相機位置誤差或場景的實際尺度。

| 實驗 | 3DGS 訓練張數 | 評估影像 | 平均 PSNR |
| --- | ---: | --- | ---: |
| 獨立驗證訓練 | 354 | 51 張未參與 3DGS 訓練的照片 | **32.26 dB** |
| 動畫使用的模型 | 405 | 全部 405 張訓練照片 | 33.36 dB |

兩次訓練都沿用全部 405 張照片估算的相機姿態和初始點雲，差別在於 3DGS 的訓練影像。驗證時，Studio 依檔名排序，從第 1 張起每隔 8 張保留 1 張，以剩下 354 張訓練。這項分數反映高斯模型對保留視角的渲染能力。這 51 張仍參與了前面的相機定位與點雲重建。

原始照片為 1920 × 1440。Studio 使用精修後的 1536 × 1152 資料集，以 MRNF 訓練 15,000 步，高斯點上限 140 萬，亂數種子設為 42，啟用 **去畸變**。評估時，Studio 將渲染結果映射回原鏡頭投影，在 1536 × 1152 影像的有效像素上逐張計算 PSNR，再將各張的 dB 值取算術平均。每張影像平均有 98.74% 的像素納入評估。兩次評估都使用 `--eval-space distorted` 和 `--no-calibration-correction`。驗證模型使用 `--eval --test-every 8`，動畫模型則在訓練完成後以 `eval --eval-all` 評估。

137.5 秒是動畫模型使用全部 405 張照片的訓練耗時，不含兩次 PSNR 評估與另一次驗證訓練。

## 座椅區

[影像來源與軟體版本](../THIRD_PARTY_NOTICES.zh-TW.md#座椅區) · 100 張 1920 × 1440 室內實拍照片，依拍攝順序輸入。LoopMap 從空快取開始，每批 96 個視角，分 3 個重疊批次，成功註冊全部 100 個視角。CPU 精修匹配 522 對影像，執行三輪三角化與束調整，在 160,000 個 LoopMap 初始點上加入 25,312 個 SfM 點。動畫採用全部 100 張訓練的精修模型。

### 從照片到模型存檔

測試設備為 Ubuntu 24.04、RTX 5070 12 GB、Core Ultra 7 265K 與 64 GB RAM，每種設定各跑一次。Studio 使用 MRNF，訓練 15,000 步，最終有 1,400,000 個高斯。隨機種子為 42，開啟去畸變，關閉相機校正修正選項（`--no-calibration-correction`）。步數與室內掃描案例相同，早於 MRNF 預設的細化截止點。

| 使用全部 100 張訓練 | 輸入尺寸 | 訓練與存檔 | 總耗時 | 訓練視角 PSNR |
| --- | ---: | ---: | ---: | ---: |
| LoopMap | 384 × 288 | 46.42 秒 | **103.52 秒** | 34.65 dB |
| LoopMap 等比調整相機內參 | 1536 × 1152 | 151.44 秒 | — | 32.61 dB |
| LoopMap ＋ 姿態精修 | 1536 × 1152 | 165.20 秒 | **254.09 秒** | 36.70 dB |

兩組總耗時都計入同一次 57.10 秒的 LoopMap 重建。精修流程多花 31.79 秒準備影像與執行 CPU 精修，訓練影像的像素數增加至 16 倍，訓練與存檔多花 118.78 秒。第二列沿用 LoopMap 原始姿態與點雲，直接使用精修組已準備好的高解析照片，因此只計算訓練與存檔時間。各模型皆於存檔後用 `eval --eval-all` 在原始畸變影像座標下評分。總耗時不含評分、額外驗證與影片渲染。

### 相同解析度的驗證

兩組都用相同的 87 張 1536 × 1152 照片另行訓練，從第 1 張起每 8 張保留 1 張驗證。LoopMap 對照組將內參等比放大 4 倍。兩組各保留來自訓練視角的 139,200 個 LoopMap 點。精修組另加入 25,214 個至少由兩個訓練視角觀測的 SfM 點，僅用訓練照片重新取色。

逐張取相同的 1408 × 1024 中央區域，避開去畸變邊界，計算 RGB8 PSNR 後取平均。15,000 步時，平均從 **27.70 提升至 34.07 dB**（+6.37 dB），13 張皆有改善。全部 100 張都參與幾何估計。此結果反映相機姿態、鏡頭校正與初始點對這個場景渲染品質的綜合影響，無法推算實際定位精度。

## Wietrznia

* [Tomasz Nycz 的 Wietrznia 採石場](https://github.com/merkato/odm_wietrznia/tree/f303c72a45dae2074348cfddad59b701d253a763/images)，實拍 DJI 影像編號 6–13、26–33、53–60、74–81、100–107、118–125。偶數航線旋轉 180°，縮到 1536 × 1152 並清除中繼資料。約 309 m 由最遠兩拍攝點的平面 GPS 估算。
* [示範動畫與出處](../THIRD_PARTY_NOTICES.zh-TW.md#wietrznia) 依序重播 48 個視角，使用 LoopMap 384 × 288 的 159,984 個點、外部 OPENCV 精修後的 19,838 個 SfM 點，以及 15,000 步 MRNF 訓練結果（140 萬點）。動畫是離線重播。
* Core Ultra 7 265K、64 GB、RTX 5070 12 GB。單次重建 17.8 秒、精修 11.5 秒、訓練 127.8 秒。各階段計時均不含前置檔案轉換。匯出影片另花 9.9 秒。

| 空拍，12,000 步 | PSNR | 訓練與評估 | 顯存峰值 |
| --- | ---: | ---: | ---: |
| LoopMap | 24.66 dB | 35.79 s | 2038 MiB |
| 僅精修外參 | 18.11 dB | 35.58 s | 2055 MiB |
| 精修相機，保留原點雲 | 22.65 dB | 37.95 s | 2200 MiB |
| 精修與重建點，GPS 估尺 | 30.40 dB | 34.67 s | 2202 MiB |
| 精修與重建點，相對尺度 | **30.40 dB** | 34.49 s | 2015 MiB |

42 張訓練，各航線保留第 4 張。共用高解析照片，縮至 768 × 576，以相同 704 × 512 中央區域計算六張 RGB8 影像的平均 PSNR，避開去畸變邊界。前四組以 GPS 長基線估尺，末組採外掛相對尺度。評估使用 OPENCV 相機，平常外掛載入已去畸變的資料。另測外掛備圖及精修共 18.75 秒。

### MAX2 實驗

| 12 個時刻 | 6,000 步 PSNR | 重建 | 顯存峰值 |
| --- | ---: | ---: | ---: |
| 完整六面 | 19.50 dB | 25.05 s | 6613 MiB |
| 六視角避縫（對照） | 20.05 dB | 24.51 s | 6608 MiB |
| 八視角避縫 | 20.58 dB | 21.10 s | 7917 MiB |
| 八視角再用 RoMa | 20.62 dB | 另加 18.08 s | 補點 4203 MiB |

保留第 3、9 秒各八個 80° 視角，訓練 60 或 80 張。八視角覆蓋較少，3,000 步時已有 20.97 dB。RoMa 新增 11,697 點，預設關閉。另試逐相機精修為 20.78 dB，再限制共心降至 19.72 dB，均未開放為 360° 選項。

同機輪換順序，從全景圖投影到 LoopMap 匯出取三次中位數。其他工作各跑一次。每 200 ms 取整張顯示卡的顯存，含桌面負載。兩組場景皆設種子 42、上限 60 萬點。全部影像參與姿態估計，僅訓練影像用於初始點取色。這項測試衡量視角重現，無測量真值。

RoMa 只比較相鄰時刻的同方向畫面。若最佳相鄰配對少於 20 個通過幾何檢查的 SIFT 點，才以雙向比對補點。篩選條件為信心值至少 0.5、往返誤差最多 2 px、視差角大於 1°、兩張重投影誤差各最多 1.5 px、正深度且兩邊深度差各不超過 15%。每對至少保留 20 點才加入。
