# 安裝與輸入指南

[English](setup.md) · 繁體中文 · [首頁](../README.zh-TW.md)

## 安裝

1. 使用支援外掛 API v1、面板及能力註冊的 [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio/commit/2de8f4f491dd0d5a62128e94d253afb7f649adc9)。已測試 Linux x86-64。原生重建另需支援 `--slam`、`--slam-no-dense` 及 `--slam-equirectangular`。
2. 在專案根目錄執行 `python3 package_plugin.py`，解壓 ZIP 至 `~/.lichtfeld/plugins/`。確認此處直接包含 `lichtfeld_capture_bridge/pyproject.toml`。Windows 家目錄為 `%USERPROFILE%`，尚未實測。
3. 重新整理 **Plugin Marketplace** 或重啟 Studio，載入 **Capture Bridge**。分頁僅在載入期間顯示。Studio 設為中文時顯示繁中控制項，其他語系使用英文。外部工具訊息可能保留英文。
4. 使用 Meta 模型時，請閱讀[條款](../THIRD_PARTY_NOTICES.zh-TW.md)，依下方說明準備獨立的 Python 環境，再到面板確認所選模型的條款。本次使用期間分別記住兩款模型的確認狀態。
5. 匯入或訓練完成後可卸載外掛以移除分頁。更換檔案前先關閉 Studio。

## 本機模型

在 Studio 外建立獨立 CUDA 環境。以下 Linux 範例使用 Python 3.12 與 CUDA 12.8 版 [PyTorch](https://pytorch.org/get-started/locally/)。最後兩行只需安裝要執行的官方模型，兩者共用同一套無圖形介面的 OpenCV。

```bash
python3.12 -m venv ~/.local/share/lichtfeld-capture-bridge/venv
source ~/.local/share/lichtfeld-capture-bridge/venv/bin/activate
python -m pip install torch==2.9.1 --index-url https://download.pytorch.org/whl/cu128
python -m pip install 'numpy<2' 'scipy<1.16' 'opencv-python-headless<4.12' pillow einops safetensors 'huggingface_hub>=1.0'
python -m pip install --no-deps git+https://github.com/facebookresearch/loopmap.git@551a64e4ec9ec6f1b6e22516589888ed719cee05
python -m pip install --no-deps git+https://github.com/facebookresearch/vggt-omega.git@48b23c8ce72c9a8fcf987f0d7f43d8e4870759f6
```

若使用其他環境，請在啟動 Studio 前將 `CAPTURE_BRIDGE_PYTHON` 指向 Python 執行檔絕對路徑。推論只使用本機檔案。顯示記憶體有限時請調低影格上限，錯誤紀錄存於作業資料夾的 `model.log`。

### 本機權重

分別申請 [LoopMap](https://huggingface.co/facebook/loopmap) 和 [VGGT-Omega](https://huggingface.co/facebook/VGGT-Omega) 存取權。核准後，從原始碼根目錄以自己的 [Hugging Face Hub](https://github.com/huggingface/huggingface_hub) 帳號下載。

| 官方檔案 | 專案內路徑 |
| --- | --- |
| [LoopMap](https://huggingface.co/facebook/loopmap/blob/62fda9617533dc0da792a8ac0062b5fb86dfd051/model.safetensors) | `weights/loopmap/model.safetensors` |
| [VGGT-Omega](https://huggingface.co/facebook/VGGT-Omega/blob/1041e80fc0e911235d3426b0a3d9a81075111a53/vggt_omega_1b_512.pt) | `weights/vggt-omega/vggt_omega_1b_512.pt` |

```bash
hf auth login
python tools/download_weights.py --model loopmap
export CAPTURE_BRIDGE_WEIGHTS="$PWD/weights"
```

改用 `--model vggt-omega` 下載 Omega，省略參數可下載兩款。下載工具保留已有檔案，工具和外掛都依[官方檔案資訊](../worker/checkpoints.py)檢查大小與 SHA-256。權重和憑證不進 Git 或 ZIP。請從同一終端機啟動 Studio，或於**本機權重檔**直接選取。留空時使用 `CAPTURE_BRIDGE_WEIGHTS`，未設定則讀取已安裝外掛內的 `weights/`。

### Windows 姿態精修

在 Windows 使用**姿態精修**時，先把 CPU 版 COLMAP 4.x 加入 PATH。在 [prior-pose-refine b4529a7](https://github.com/KuoFengYuan/prior-pose-refine/tree/b4529a7ef6870d70ff111ccb4b1462b659343f3c) 的原始碼目錄開啟 PowerShell，複製原版輔助程式與授權檔。

```powershell
$dest = Join-Path $HOME '.local/share/lichtfeld-capture-bridge/prior-pose-refine'
New-Item -ItemType Directory -Path $dest -Force
Copy-Item -LiteralPath .\prior_pose_refine.py, .\LICENSE -Destination $dest
```

Windows 原生流程請留空 `CAPTURE_BRIDGE_REFINE` 環境變數。此流程直接呼叫輔助程式，無須安裝 PyCOLMAP 或 Bash。選擇**照片**或**影片**，再選**姿態精修**。輸出保留 OPENCV 鏡頭參數，訓練前請在 Studio 啟用 **Undistort**。配對數量、各階段計時和紀錄存放於 `refined/work/` 下的 `pairs.json`、`timing.json` 和各步驟記錄檔。

## 選擇範圍

一般照片和影片使用 **LoopMap** 時，面板會顯示**分批 · 自動**。將**影格上限**設為要處理的總數，最多 600 張。影片另選**取樣幀率**。請依拍攝順序排列素材，讓相鄰畫面有足夠重疊。按**開始重建**後，面板與 `model.log` 會顯示 GPU、可用顯存、目前批次和對齊進度。推論期間若 CUDA 無法配置記憶體，程式會縮小批次並重新規劃。工作失敗時可重新開始，原本的輸出目錄會保留。

以 MAX2 原檔為例，選擇**360° 影片 → LoopMap → 避開 MAX2 接縫**，勾選**確認研究用途**。將**起點（秒）**設為 1、**取樣幀率**設為 1、**影格上限**設為 12。預計涵蓋第 1 到第 12 秒，最多 96 個視角。移動快時可改成每秒 2 組來增加重疊。實際範圍取決於取樣率、影格數及剩餘片長。MAX2 指定較晚起點時可能需要先解碼前面的影格。長片可改起點分段執行，每次重建各有獨立座標系。

按下**開始重建**後會顯示已用時間、視角數、目前步驟及最近六筆紀錄。九個步驟代表實際執行階段。GPU 推論期間持續顯示時間，不推估完成時間。完整背景程序事件及診斷存於 `model.log`。顯示記憶體不足時可先結束其他 GPU 工作再降低上限。超過 24 個視角會縮小解析度，降回 24 個時解析度可能提高。

## 輸入資料

| 來源 | 需求 |
| --- | --- |
| 照片 | 至少兩個不同位置、畫面重疊的視角。使用一致鏡頭並按拍攝順序編號。已測 JPEG。 |
| 影片 | 單軌 MP4、MOV、MKV 或 AVI。已測 H.264 MP4。按「在 Studio Capture 追蹤影片」可交由 Studio 邊播放邊追蹤。該流程由 Studio 獨立管理，可能下載深度模型權重。 |
| 360° 照片 | 依編號排序的正向 2:1 全景圖。Studio SLAM 需要相同副檔名，會轉成中間影片。 |
| 360° 影片 | 已拼接、方向正確的 2:1 影片。請人工確認接縫和投影。 |
| GoPro MAX2 | 選擇「360° 影片」及相容的雙軌 `.360`。本機模型可指定起點，Studio SLAM 和自訂模型從片頭取樣。 |
| Insta360 X5／X6 | 實驗性 `.insv` 僅限 **Studio SLAM**，需保留校正資訊及配套檔案。模型推論請先匯出已拼接的 MP4。 |
| COLMAP 資料集 | 指定含 `images/` 及 `sparse/0/` 或 `sparse/` 的根目錄。cameras、images 和 points3D 皆須有資料，且同為文字或二進位格式。 |

### 專案目錄

按**開始重建**，系統會在來源檔案或資料夾旁建立獨立目錄。來源唯讀或需改用其他磁碟時，勾選**自訂工作目錄**。請一起保留資料集和專案，每次匯入都會建立新的訓練目錄。

```text
flight.mp4
flight.mp4.lichtfeld/
  <date>-<time>-<id>/
    dataset/                # images/, sparse/0/, depths/ …
    sample/                 # 影片取幀
    request.json
    model.log
    enhancement.log         # 選用
    prior/ → refined/dataset/  # prior-pose-refine
    roma.json + supplemented/  # RoMa
    training-<id>/
      flight.mp4-<run>.licht
```

以上以本機模型為例，兩種強化方式擇一。專案清單只會新增此 `.licht`，請注意清單的搜尋或篩選條件。只有原本的空白專案仍可用時，Studio 才會自動載入。若已有工作，請先儲存並開啟空白專案，再按**匯入資料集**。現有 COLMAP 資料夾仍可單獨**檢查資料集**。只有按**開始訓練**才會訓練。取消或失敗可能留下紀錄。請勿公開執行目錄，請求檔含本機路徑。

### 重建強化

兩種選項皆在 Meta 本機推論後執行。快速預覽可保留**關閉**。在模型環境用 `python -m pip install pycolmap==4.1.1` 安裝 [PyCOLMAP](https://github.com/colmap/colmap/tree/4.1.1)。

- **姿態精修**需要同一鏡頭的三張以上重疊照片或影片影格。在 Linux 使用 Bash 5 以上版本與支援 CUDA 的 COLMAP 4.x，依 [prior-pose-refine](https://github.com/KuoFengYuan/prior-pose-refine/tree/b4529a7ef6870d70ff111ccb4b1462b659343f3c#2-setup) 設定 PATH 和 COLMAP，也可用 `CAPTURE_BRIDGE_REFINE` 指定腳本絕對路徑。程式會從原圖取最高 1536 px 長邊，建立 `prior/`，載入含新 SfM 點的 `refined/dataset/`。尺度仍為相對值。
- **RoMa v2 補點**固定姿態，僅新增通過幾何檢查的點。請依下方步驟安裝。配對數記錄在 `roma.json`。有新增點會載入 `supplemented/`，否則沿用原資料。失敗時請查閱 `enhancement.log`，仍可匯入原本的 `dataset/`。

```bash
python -m pip install torchvision==0.24.1 rich tqdm
python -m pip install --no-deps git+https://github.com/Parskatt/RoMaV2.git@6017158bfc3072fd4c5e16a0f67c34a7918375a4
mkdir -p weights/roma
curl -fL https://github.com/Parskatt/RoMaV2/releases/download/weights/romav2.pt -o weights/roma/romav2.pt
export CAPTURE_BRIDGE_WEIGHTS="$PWD/weights"
hub=$(python -c 'import torch; print(torch.hub.get_dir())')
rev=adc254450203739c8149213a7a69d8d905b4fcfa
git clone https://github.com/facebookresearch/dinov3.git "$hub/facebookresearch_dinov3_$rev"
git -C "$hub/facebookresearch_dinov3_$rev" checkout --detach "$rev"
```
已有相符的 DINOv3 快取時略過複製步驟。[授權與來源](../THIRD_PARTY_NOTICES.zh-TW.md)適用於選用模型。

## 影音工具

影片與全景檢查需要 `ffprobe`。影片取樣需要 FFmpeg。Studio SLAM 處理全景照片序列時需安裝支援影像序列、縮放和 libx264 的 `ffmpeg`。可透過 `CAPTURE_BRIDGE_FFPROBE`、`CAPTURE_BRIDGE_FFMPEG`、`CAPTURE_BRIDGE_STUDIO` 指定路徑。Linux 可自動偵測目前的 Studio 執行檔。

MAX2 另需 Vulkan。用 `ffmpeg -hide_banner -h filter=v360_vulkan` 確認支援 `gopromax` 和 `overlap`。可將投影專用版本放在 `~/.local/share/lichtfeld-capture-bridge/ffmpeg`，編碼器仍由 PATH 尋找。自行指定的 FFmpeg 必須支援兩個階段。廠商原檔無法讀取時，可從 GoPro Player 或 Insta360 Studio 匯出完整的 2:1 全景 MP4。

## 開發

在原始碼目錄執行 `python3 -m unittest discover -s tests -v` 和 `python3 tools/check_project.py`。使用 `python3 tests/make_fixture.py` 在本機產生 80 張合成影像和四秒 H.264 短片，需安裝 [NumPy](https://github.com/numpy/numpy/blob/main/LICENSE.txt)、[Pillow](https://github.com/python-pillow/Pillow/blob/main/LICENSE) 和支援 libx264 的 FFmpeg。程式不覆寫現有的 `test-data/local/synthetic/`。實驗輸出放在 `runs/`，一律不得提交或發布測試資料。
