# 安裝與輸入指南

[English](setup.md) · 繁體中文 · [首頁](../README.zh-TW.md)

## 安裝

1. 使用支援外掛 API v1、面板及能力註冊的 [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio/commit/2de8f4f491dd0d5a62128e94d253afb7f649adc9)。已測試 Linux x86-64。原生重建另需支援 `--slam`、`--slam-no-dense` 及 `--slam-equirectangular`。
2. 在專案根目錄執行 `python3 package_plugin.py`，解壓 ZIP 至 `~/.lichtfeld/plugins/`。確認此處直接包含 `lichtfeld_capture_bridge/pyproject.toml`。Windows 家目錄為 `%USERPROFILE%`，尚未實測。
3. 重新整理 **Plugin Marketplace** 或重啟 Studio，載入 **Capture Bridge**。分頁僅在載入期間顯示。Studio 設為中文時顯示繁中控制項，其他語系使用英文。外部工具訊息可能保留英文。
4. 若使用 Meta 模型，請安裝並載入 [FeedForward 1.3.0](https://github.com/Draftmode25/FeedForward-for-LichtFeld-Studio/blob/c537fd1cc013056eecde43034dd99f284b770300/SETUP.md)。閱讀[條款](../THIRD_PARTY_NOTICES.zh-TW.md)、取得存取權並備妥所選模型的權重。使用期間保持載入。本外掛要求離線推論，不會代替使用者接受授權。
5. 匯入或訓練完成後可卸載外掛以移除分頁。更換檔案前先關閉 Studio。

## 本機權重

先用自己的帳號向 [LoopMap](https://huggingface.co/facebook/loopmap) 和 [VGGT-Omega](https://huggingface.co/facebook/VGGT-Omega) 分別申請，核准後再下載對應版本。在 **本機權重檔（選填）** 選擇檔案，或留空使用 FeedForward 快取。每個引擎分別記住本次操作的路徑。

| 引擎 | [指定版本與 SHA-256](https://github.com/Draftmode25/FeedForward-for-LichtFeld-Studio/blob/c537fd1cc013056eecde43034dd99f284b770300/backends/__init__.py) 所對應的專案內建議路徑 |
| --- | --- |
| LoopMap | `weights/loopmap/model.safetensors` |
| VGGT-Omega | `weights/vggt-omega/vggt_omega_1b_512.pt` |

在原始碼目錄執行以下指令。下載工具使用 [Hugging Face Hub](https://github.com/huggingface/huggingface_hub) 的登入狀態，驗證大小與 SHA-256，並保留既有檔案。若只需單一模型，請加上 `--model loopmap` 或 `--model vggt-omega`。

```bash
python3 -m pip install 'huggingface_hub>=1.0'
hf auth login
python3 tools/download_weights.py
```

FeedForward 會驗證本機檔案。Git 與外掛 ZIP 都排除 `weights/`。只有模型檔案可放在這個目錄，登入憑證請交給 Hugging Face 管理。

## 輸入資料

| 來源 | 需求 |
| --- | --- |
| 照片 | 至少兩個不同位置、畫面重疊的視角。使用一致鏡頭並按拍攝順序編號。已測 JPEG。 |
| 影片 | 單軌 MP4、MOV、MKV 或 AVI。已測 H.264 MP4。按「在 Studio Capture 追蹤影片」可交由 Studio 邊播放邊追蹤。該流程由 Studio 獨立管理，可能下載深度模型權重。 |
| 360° 照片 | 已拼接、方向正確的 2:1 影像，副檔名一致，依數字排序。內建引擎會產生 2048 × 1024 中間影片。 |
| 360° 影片 | 已拼接、方向正確的 2:1 影片。請人工確認接縫和投影。 |
| GoPro MAX2 | 選擇「360° 影片」及相容的雙軌 `.360`，由片頭開始取樣。 |
| Insta360 X5／X6 | 實驗性 `.insv` 僅限 **Studio SLAM**，需保留校正資訊及配套檔案。模型推論請先匯出已拼接的 MP4。 |
| COLMAP 資料集 | 指定含 `images/` 及 `sparse/0/` 或 `sparse/` 的根目錄。cameras、images 和 points3D 皆須有資料，且同為文字或二進位格式。 |

工作目錄應放在來源目錄外。每次重建各自建立新目錄。先匯入空白專案，再另按「開始訓練」。若有輸出衝突、參數錯誤或鏡頭畸變問題，請先在 Studio 處理。失敗或取消後可能保留紀錄和部分結果。

## 影音工具

影片與全景檢查需要 `ffprobe`。全景序列需安裝支援影像序列、縮放和 libx264 的 `ffmpeg`。可透過 `CAPTURE_BRIDGE_FFPROBE`、`CAPTURE_BRIDGE_FFMPEG`、`CAPTURE_BRIDGE_STUDIO` 指定路徑。Linux 可自動偵測目前的 Studio 執行檔。

MAX2 另需 Vulkan。用 `ffmpeg -hide_banner -h filter=v360_vulkan` 確認支援 `gopromax` 和 `overlap`。可將投影專用版本放在 `~/.local/share/lichtfeld-capture-bridge/ffmpeg`，編碼器仍由 PATH 尋找。自行指定的 FFmpeg 必須支援兩個階段。廠商原檔無法讀取時，可從 GoPro Player 或 Insta360 Studio 匯出完整的 2:1 全景 MP4。

## 開發

在原始碼目錄執行 `python3 -m unittest discover -s tests -v` 和 `python3 tools/check_project.py`。使用 `python3 tests/make_fixture.py` 在本機產生 80 張合成影像和四秒 H.264 短片，需安裝 [NumPy](https://github.com/numpy/numpy/blob/main/LICENSE.txt)、[Pillow](https://github.com/python-pillow/Pillow/blob/main/LICENSE) 和支援 libx264 的 FFmpeg。程式不覆寫現有的 `test-data/local/synthetic/`。實驗輸出放在 `runs/`，一律不得提交或發布測試資料。
