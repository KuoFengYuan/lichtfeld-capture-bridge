# 模型轉接器與訓練

[English](design.md) · 繁體中文 · [安裝](setup.zh-TW.md)

## Studio 架構

本外掛參照 LichtFeld Studio `2de8f4f49`，在 Studio 內執行，不修改宿主程式。

| 職責 | Capture Bridge | Studio 參照 |
| --- | --- | --- |
| 生命週期與介面 | `__init__.py` 在載入時註冊 `panels/main_panel.py`，卸載時移除。 | [外掛範本](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/src/python/lfs_plugins/templates.py) |
| 模型探索 | `models.py` 串接 [FeedForward 1.3.0](https://github.com/Draftmode25/FeedForward-for-LichtFeld-Studio/tree/c537fd1cc013056eecde43034dd99f284b770300)，`providers.py` 尋找已載入的相容外掛。 | [能力註冊](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/src/python/lfs_plugins/capabilities.py) |
| 擷取 | `bridge.py` 檢查素材，`reconstruction.py` 在背景建立資料集。播放追蹤按鈕交由 Studio 處理。 | [Capture 控制器](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/src/python/lfs_plugins/capture/controller.py) |
| 匯入 | `workflow.py` 從佇列讀取結果，建立新輸出目錄，並以 `min_track_length=0` 呼叫 `load_file`，保留沒有特徵軌跡的初始點。 | [Capture 資料交接](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/src/python/lfs_plugins/capture/handoff.py) |
| 訓練 | 確認場景代次、資料與輸出路徑一致，訓練器已就緒，設定相容且無覆寫衝突。暫停、停止與儲存由 Studio 管理。 | [訓練面板](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/src/python/lfs_plugins/training_panel.py) |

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

[FeedForward 的尺度預設為相對值](https://github.com/Draftmode25/FeedForward-for-LichtFeld-Studio/blob/c537fd1cc013056eecde43034dd99f284b770300/backends/__init__.py#L47)，[匯出器](https://github.com/Draftmode25/FeedForward-for-LichtFeld-Studio/blob/c537fd1cc013056eecde43034dd99f284b770300/colmap.py) 會寫入文字模型。[prior-pose-refine 的輸入規格](https://github.com/KuoFengYuan/prior-pose-refine/tree/b4529a7ef6870d70ff111ccb4b1462b659343f3c#3-input) 要求二進位模型、公尺尺度、按拍攝順序命名的影像與一組共用相機內參。此步驟在外掛外執行。

1. 保留原始匯出。選用單鏡頭、有重疊與視差的影像。以已知基線或量測距離求出尺度，將相機平移及三維點乘以相同倍率。單純轉成 BIN 會保留原單位。
2. 對已換算成公尺的副本執行以下指令。此例以一般透視鏡頭、SfM 初始點和無深度監督為條件。若只有相對尺度或使用 360° 虛擬相機組，請略過本步驟。

```bash
mkdir -p run/prior
colmap model_converter --input_path metric/sparse/0 --output_path run/prior --output_type BIN
prior-pose-refine metric run/refined --prior-model run/prior --camera-model OPENCV --init-points sfm --no-depth
```

3. 透過 **COLMAP 資料集** 匯入 `run/refined/dataset`，檢查註冊影像數與離群相機。使用相同的保留影像和訓練預算比較兩條流程。精修也會更換初始點雲。

## 拍攝限制

MAX2 目前需兩條 5888 × 1920、全範圍 8 位元 GoPro H.265 影像軌，封包時間戳必須相同。投影依實際軌道索引與 64 像素重疊區處理。內建引擎將 4096 × 2048 JPEG 轉為 2048 × 1024 H.264 中間影片。自訂引擎會收到全景照片資料夾。請人工檢查接縫。INSV 的[宿主校正流程](https://github.com/MrNeRF/LichtFeld-Studio/blob/2de8f4f49/src/slam/recording_calibration.cpp#L359-L416) 取決於鏡頭資訊與軌道配置。

## 驗證

本機環境為 Linux、Studio `2de8f4f49`、RTX 5070。面板內的訓練驗證均在第 12 次迭代結束，只確認資料傳遞及訓練啟動。外掛檢查模型資料表和影像是否有內容，完整解析交由 Studio。

| 來源和方法 | 觀察結果 |
| --- | --- |
| 已知水平位移的合成牆面轉接器 | 8 個視角、8,160 點。PyCOLMAP 可讀取並確認最後一台相機的中心。 |
| 合成相機和深度套用兩種快速設定，透過指定版本 FeedForward 匯出 | 每組 8 個視角、8 張深度圖、300,000 點。兩組皆未執行權重推論。 |
| 私人手機掃描經 [prior-pose-refine](https://github.com/KuoFengYuan/prior-pose-refine) 處理後匯入既有 COLMAP | 匯入 620 張影像、292,886 點。 |
| 以原生稀疏 SLAM 處理 100 張手機照片、兩段衍生影片、已拼接全景素材和 MAX2 片段 | 各路徑均啟動訓練。透視影片分別從照片編碼及 MAX2 投影產生。 |
| Studio Capture 播放 12 秒透視影片 | 101 筆姿態和 52 張關鍵影格。此項只測追蹤。 |

另以三組各 48 張的真實手機照片，執行 [Solv3R](https://github.com/ubc-vision/solv3r/tree/c3851d30fa5c8574352d6b2e1144b5b25143640d) 離線推論（16 輪），用手機軌跡換算公尺尺度，再透過 FeedForward 匯出器與上方選配流程精修。精修前後皆在 Studio 命令列完成每組 3,000 步 3DGS 訓練。Solv3R 僅用於外部驗證，外掛未內建此模型。

外掛未附私人素材。即時感測器輸入、持續即時效能、受限模型推論、X5／X6 原始素材與最終畫質仍待驗證。
