# 安裝與輸入指南

[English](setup.md) · 繁體中文 · [首頁](../README.zh-TW.md)

## 安裝

1. 更新前請關閉 [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio/commit/1080732c83ed9340e41ace52ed75515011e94c49)。需支援外掛 API v1、面板及能力註冊。
2. 使用 [main 原始碼](https://github.com/KuoFengYuan/lichtfeld-capture-bridge/archive/refs/heads/main.zip) 打包 0.3.0。將 `dist/lichtfeld_capture_bridge.zip` 解壓到下方外掛目錄，確認其下直接包含 `lichtfeld_capture_bridge/pyproject.toml`。更新前請保留本機設定與權重。

| 系統 | 打包指令 | 外掛目錄 |
| --- | --- | --- |
| Linux | `python3 package_plugin.py` | `~/.lichtfeld/plugins/` |
| Windows | `py package_plugin.py` | `%USERPROFILE%\.lichtfeld\plugins` |

3. 在 **Plugin Marketplace** 載入 **Capture Bridge**。參閱[介面操作](../README.zh-TW.md#介面操作)與[模型條款](../THIRD_PARTY_NOTICES.zh-TW.md)。

## 本機模型

只使用 Studio SLAM 時可直接前往[影音工具](setup.zh-TW.md#影音工具)。

使用 Python 3.12、Git 和 CUDA。已設定模型環境可跳過此步驟。

**Linux**

```bash
python3.12 -m venv ~/.local/share/lichtfeld-capture-bridge/venv
source ~/.local/share/lichtfeld-capture-bridge/venv/bin/activate
```

**Windows PowerShell**

```powershell
$venv = Join-Path $HOME '.local/share/lichtfeld-capture-bridge/venv'
python -m venv $venv
& "$venv\Scripts\Activate.ps1"
```

**兩平台共用** · 安裝 CUDA 12.8 版 [PyTorch](https://pytorch.org/get-started/locally/) 與共用套件。最後兩行只需執行所選模型的指令。

```text
python -m pip install torch==2.9.1 --index-url https://download.pytorch.org/whl/cu128
python -m pip install 'numpy<2' 'scipy<1.16' 'opencv-python-headless<4.12' pillow einops safetensors 'huggingface_hub>=1.0'
python -m pip install --no-deps git+https://github.com/facebookresearch/loopmap.git@551a64e4ec9ec6f1b6e22516589888ed719cee05
python -m pip install --no-deps git+https://github.com/facebookresearch/vggt-omega.git@48b23c8ce72c9a8fcf987f0d7f43d8e4870759f6
```

若使用其他環境，請在啟動 Studio 前將 `CAPTURE_BRIDGE_PYTHON` 設為 Python 執行檔的絕對路徑。

### 本機權重

分別申請 [LoopMap](https://huggingface.co/facebook/loopmap) 和 [VGGT-Omega](https://huggingface.co/facebook/VGGT-Omega) 存取權。核准後，從原始碼根目錄以自己的 [Hugging Face Hub](https://github.com/huggingface/huggingface_hub) 帳號下載。

| 官方檔案 | 專案內路徑 |
| --- | --- |
| [LoopMap](https://huggingface.co/facebook/loopmap/blob/62fda9617533dc0da792a8ac0062b5fb86dfd051/model.safetensors) | `weights/loopmap/model.safetensors` |
| [VGGT-Omega](https://huggingface.co/facebook/VGGT-Omega/blob/1041e80fc0e911235d3426b0a3d9a81075111a53/vggt_omega_1b_512.pt) | `weights/vggt-omega/vggt_omega_1b_512.pt` |

```text
hf auth login
python tools/download_weights.py --model loopmap
```

在**本機權重檔**選擇上表的檔案，或設定以下變數後從同一終端機啟動 Studio。下載 Omega 改用 `--model vggt-omega`。`download_weights.py` 和外掛都會[驗證權重檔](../worker/checkpoints.py)。

- Linux · `export CAPTURE_BRIDGE_WEIGHTS="$PWD/weights"`
- PowerShell · `$env:CAPTURE_BRIDGE_WEIGHTS = Join-Path $PWD 'weights'`

### 安裝 COLMAP

**重建強化 → 姿態精修**需要 COLMAP 4.x 命令列工具，CPU 版即可。只跑 LoopMap 或匯入既有資料集可跳過。內建精修無須安裝 PyCOLMAP。

需要 GPU 加速時，請將 CUDA 版放在 `PATH` 前面，以 `colmap -h` 確認顯示 `with CUDA`。下方的 CPU 版安裝範例仍可使用。內建流程會要求 COLMAP 以 CUDA 擷取與匹配 SIFT 特徵，以及執行束調整（BA）。COLMAP 會依模型規模和 Ceres 支援情況決定 BA 是否使用 CPU。面板顯示要求的運算裝置與重試狀態。辨識出 GPU 錯誤時，外掛會將原始紀錄保留在 `refined/work/*.gpu.log`，改用 CPU 重試該步驟並完成後續精修。若要重現 CPU 測試，請在啟動 Studio 前設定 `CAPTURE_BRIDGE_REFINE_DEVICE=cpu`，預設為 `auto`。

**Windows x64**

1. 從 [COLMAP 4.1.1](https://github.com/colmap/colmap/releases/tag/4.1.1) 下載 `colmap-x64-windows-nocuda.zip` 並完整解壓。
2. 在「環境變數 → 使用者變數 → Path → 編輯 → 新增」加入含 `colmap.exe` 的 `bin` 資料夾。
3. 重新開啟 PowerShell，執行 `where.exe colmap` 和 `colmap -h`。確認路徑與版本後重啟 Studio。

**Linux x86-64（[Conda](https://anaconda.org/conda-forge/colmap)）**

```bash
conda create -n capture-colmap --override-channels -c conda-forge 'colmap=4.1.1=cpu*'
conda activate capture-colmap
command -v colmap
colmap -h
```

每次先啟用 `capture-colmap`，再從同一終端機啟動 Studio。若版本仍為 3.x，請檢查 `PATH` 順序。[其他安裝方式](https://colmap.github.io/install.html)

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

### 姿態精修

先[安裝或編譯 COLMAP](setup.zh-TW.md#安裝-colmap)，並準備同一鏡頭的至少三張重疊影像。從 [prior-pose-refine b4529a7](https://github.com/KuoFengYuan/prior-pose-refine/tree/b4529a7ef6870d70ff111ccb4b1462b659343f3c) 原始碼目錄執行下方指令。

**Linux**

```bash
dest="$HOME/.local/share/lichtfeld-capture-bridge/prior-pose-refine"
mkdir -p "$dest"
cp prior_pose_refine.py LICENSE "$dest/"
```

**Windows PowerShell**

```powershell
$dest = Join-Path $HOME '.local/share/lichtfeld-capture-bridge/prior-pose-refine'
New-Item -ItemType Directory -Path $dest -Force
Copy-Item -LiteralPath .\prior_pose_refine.py, .\LICENSE -Destination $dest
```

使用內建流程時請勿設定 `CAPTURE_BRIDGE_REFINE`。選**重建強化 → 姿態精修**，訓練前在 Studio 啟用 **Undistort**。配對和計時紀錄存於 `refined/work/`。

<details>
<summary>姿態精修時，COLMAP 做了什麼？</summary>

Capture Bridge 會自動執行以下 [COLMAP 指令](https://colmap.github.io/cli.html)。

| 指令 | 功能 |
| --- | --- |
| `model_converter` | 把初始相機與點雲轉成二進位模型。 |
| `feature_extractor`、`matches_importer` | 擷取影像特徵，找出所選影像對中的對應點。 |
| `point_triangulator`、`bundle_adjuster` | 從對應點推算 3D 位置，再一起調整相機與點以降低重投影誤差。外掛會重複這兩步，共三輪。 |
| `model_aligner` | 將精修結果對齊原本的相機位置。 |
| `model_analyzer` | 合併點雲後統計仍有相機姿態的影像張數，供外掛確認影像是否齊全。 |

</details>

## 選擇範圍

- **照片** · 按拍攝順序為檔案編號，並讓相鄰畫面保持重疊。預設的**全部**會讀取所選資料夾內支援的檔案，不含子資料夾。
- **影片** · 設定**起點（秒）**與**取樣幀率**。選擇**全部**會依指定幀率取樣至片尾，最高為原始影片幀率。例如從頭取樣 10 分鐘的影片，每秒取 2 幀，約有 1,200 幀。
- **快速測試** · 兩款本機模型都可在**進階設定 → 影格上限 → 自訂**輸入**最多影格數**，最少 2 張。程式會取前 N 張照片或取樣影格。選回**全部**即可使用整段素材。面板按模型與輸入類型分別記住設定。
- **顯存** · 兩款模型都會自動決定每批張數。推論期間顯存不足會縮小批次重試，顯示卡仍須容納模型與最小批次。
- **MAX2** · 選**360° 影片 → LoopMap → 避開 MAX2 接縫**。起點 1 秒、每秒 1 組、上限 12 組，最多產生 96 個視角。
- **重建中** · 面板顯示批次、階段和已用時間。按**取消重建**可停止，詳見 `model.log`。

長序列需要足夠的工作目錄空間，存放取樣影格、暫存陣列、批次快取，以及輸出的影像和深度圖。素材越多，耗時與磁碟用量也會增加。取樣幀率過低或突然切換場景，可能讓區段之間缺少足夠的重疊而無法拼接。

中斷後，請在**同一工作目錄**用相同模型和素材重新開始重建。程式可以重用 `.capture-bridge-cache/` 中相符的已完成批次。讀圖、載入模型、拼接與匯出仍會重新執行。每批影像組合改變時，可能要重新推論。快取包含私有場景的幾何資料，完成後會保留。需要釋出空間時，請先確認沒有工作在使用該目錄，再刪除這個快取資料夾。

## Studio SLAM

長影片建議選 **Studio SLAM**，範圍保留 **完整影片**。系統追蹤整個指定區間，**智慧選幀** 決定哪些視角交給訓練。此引擎不需 Meta 權重。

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

## 即時攝影機

在 Linux 或 Windows 錄製 USB 攝影機或 HDMI 擷取卡，再追蹤錄好的影片。Studio [只能開啟已完成的檔案](https://github.com/MrNeRF/LichtFeld-Studio/blob/1080732c83ed9340e41ace52ed75515011e94c49/src/slam/session.cpp#L4751-L4753)，因此停止錄影後才會開始追蹤。

1. 選擇 **來源 → 即時攝影機**，再選 **攝影機** 與 **影像格式**。預設採用寬度 1920 px 以內的最大格式。接上新裝置後請按 **重新整理攝影機清單**。
2. 設定 **攝影機幀率**，並指定空間足夠的 **工作目錄**。驅動程式可能改用相近的幀率。
3. 按 **錄影並追蹤** 會交給 Studio Capture，按 **錄影並重建** 則使用所選引擎。請緩慢移動，讓相鄰畫面保持重疊。
4. 按 **停止錄影**。Studio Capture 會開啟影片並開始追蹤。選 **檢查遮罩** 會先開啟遮罩編輯器。

- **檔案** · 每次錄影都有獨立的 `camera-<date>-<time>-<id>/` 資料夾，內含 `camera.mp4` 與 `camera.json`。JSON 記錄平均幀率、估計掉幀數和最長間隔。重建結果放在影片旁的 `camera.mp4.lichtfeld/`。
- **限制** · 錄滿 60 分鐘，或磁碟空間即將不足以完成檔案時，會自動停止。不會錄製聲音。
- **中斷** · 攝影機斷線時，外掛會儲存已錄下的影片並停止。按 **以「影片」開啟錄影** 即可繼續使用。錄影中按 **取消重建**，資料夾會保留未處理的 `camera.mkv`。
- **掉幀** · 請改用較小的格式、降低幀率，或換用較快的 USB 連接埠。MJPEG 所需的 USB 頻寬低於未壓縮格式。
- **找不到攝影機或格式** · 請關閉其他使用攝影機的程式。Linux 使用者需有 `/dev/video*` 的存取權限，通常要加入 `video` 群組。部分 HDMI 擷取卡可能要先收到訊號，才會列出格式。
- **360° 攝影機** · 若攝影機輸出已拼接的 2:1 畫面，錄影仍視為一般影片。請改用 **360° 影片** 開啟 `camera.mp4`。目前不支援透過網路傳送影像的 IP 攝影機。

[運作方式與尚未測試的項目](design.zh-TW.md#即時攝影機)

## 輸入資料

| 來源 | 需求 |
| --- | --- |
| 照片 | 至少兩個不同位置、畫面重疊的視角。使用一致鏡頭並按拍攝順序編號。已測 JPEG。 |
| 影片 | 單軌 MP4、MOV、MKV 或 AVI。已測 H.264 MP4。按「在 Studio Capture 追蹤影片」可交由 Studio 邊播放邊追蹤。該流程由 Studio 獨立管理，可能下載深度模型權重。 |
| 360° 照片 | 依編號排序的正向 2:1 全景圖。Studio SLAM 需要相同副檔名，會轉成中間影片。 |
| 360° 影片 | 已拼接、方向正確的 2:1 影片。請人工確認接縫和投影。 |
| GoPro MAX2 | 選擇「360° 影片」及相容的雙軌 `.360`。Studio SLAM 可選整段或時間範圍，本機模型可指定起點，自訂模型從片頭取樣。 |
| Insta360 X5／X6 | 實驗性 `.insv` 僅限 **Studio SLAM**，需保留校正資訊及配套檔案。模型推論請先匯出已拼接的 MP4。 |
| 即時攝影機 | USB 攝影機或 HDMI 擷取卡，請參閱[即時攝影機](setup.zh-TW.md#即時攝影機)。尚未以實體攝影機測試。 |
| COLMAP 資料集 | 指定含 `images/` 及 `sparse/0/` 或 `sparse/` 的根目錄。cameras、images 和 points3D 皆須有資料，且同為文字或二進位格式。 |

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
    prior/ → refined/dataset/  # prior-pose-refine
    roma.json + supplemented/  # RoMa
    training-<id>/
      flight.mp4-<run>.licht
```

以上以本機模型為例，兩種強化方式擇一。專案清單只會新增此 `.licht`，請注意清單的搜尋或篩選條件。只有原本的空白專案仍可用時，Studio 才會自動載入。若已有工作，請先儲存並開啟空白專案，再按**匯入資料集**。現有 COLMAP 資料夾仍可單獨**檢查資料集**。只有按**開始訓練**才會訓練。取消或失敗可能留下紀錄。請勿公開執行目錄，請求檔含本機路徑。

Studio SLAM 的工作目錄包含 `studio.log`、`slam.json` 及 `dataset/`。依素材另有 `clips/`、`panorama.mp4` 或 `clip.mp4`，轉檔時會寫入 `encode.log`。互動模式由 Studio Capture 控制後續匯出。

在 `slam.json` 可查閱素材處理與 SLAM 匯出各自的秒數。全景會列出完整組數、首末幀與最大幀距。多部影片會列出未匯出的片段索引，從 0 起算。只在總幀數、幀率已知且未降低追蹤幀率時列出追蹤百分比。若 Studio 有回報天空篩選狀態，請對照 `sky_filter` 與要求的 `settings.ignore_sky`。

### 重建強化

保留**關閉**可快速預覽。[姿態精修](setup.zh-TW.md#姿態精修)可合併原始點雲與 SfM 點雲。

僅 RoMa 或外部腳本需要 [PyCOLMAP](https://github.com/colmap/colmap/tree/4.1.1)，在模型環境執行 `python -m pip install pycolmap==4.1.1`。

- **外部精修**可用 `CAPTURE_BRIDGE_REFINE` 指定執行檔，優先於內建流程。未安裝輔助程式時會搜尋 PATH 上的 [prior-pose-refine](https://github.com/KuoFengYuan/prior-pose-refine/tree/b4529a7ef6870d70ff111ccb4b1462b659343f3c#2-setup)，需要 Bash 5+ 和支援 CUDA 的 COLMAP 4.x。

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

Studio SLAM 需要支援 `--slam`、`--slam-no-dense`、`--slam-equirectangular` 和 `--slam-frame-select`。關閉天空篩選需支援 `--slam-no-sky-mask`。建議使用上述實測版本。

影片與全景檢查需要 `ffprobe`。影片取樣需要 FFmpeg。**即時攝影機** 需要 FFmpeg 5.1 以上版本，並支援 libx264，以及 Linux 的 [v4l2](https://github.com/FFmpeg/FFmpeg/blob/n8.0/libavdevice/v4l2.c) 或 Windows 的 [dshow](https://github.com/FFmpeg/FFmpeg/blob/n8.0/libavdevice/dshow.c)。Studio SLAM 處理剪輯、縮放、MAX2 或全景照片序列時，需要支援影像序列、原始視訊、縮放和 libx264 的 `ffmpeg`。可透過 `CAPTURE_BRIDGE_FFPROBE`、`CAPTURE_BRIDGE_FFMPEG`、`CAPTURE_BRIDGE_STUDIO` 指定路徑。Linux 可自動偵測目前的 Studio 執行檔。

MAX2 另需 Vulkan。用 `ffmpeg -hide_banner -h filter=v360_vulkan` 確認支援 `gopromax` 和 `overlap`。可將支援縮放和原始視訊輸出的投影專用版本放在 `~/.local/share/lichtfeld-capture-bridge/ffmpeg`，編碼器仍由 PATH 尋找。自行指定的 FFmpeg 必須支援兩個階段。廠商原檔無法讀取時，可從 GoPro Player 或 Insta360 Studio 匯出完整的 2:1 全景 MP4。

## 開發

在原始碼目錄用 `python3 -m unittest discover -s tests -v` 跑單元測試，用 `python3 tools/check_project.py` 檢查雙語文件與 ZIP 內容。使用 `python3 tests/make_fixture.py` 在本機產生 80 張合成影像和四秒 H.264 短片，需安裝 [NumPy](https://github.com/numpy/numpy/blob/main/LICENSE.txt)、[Pillow](https://github.com/python-pillow/Pillow/blob/main/LICENSE) 和支援 libx264 的 FFmpeg。程式不覆寫現有的 `test-data/local/synthetic/`。實驗輸出放在 `runs/`，一律不得提交或發布測試資料。
