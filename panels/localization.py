# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugin-owned labels. Pass technical diagnostics from Studio and media tools through."""

_ZH_TW = {
    "1. Capture": "1. 擷取素材",
    "Source": "來源",
    "Photos": "照片",
    "Video": "影片",
    "360 photos": "360° 照片",
    "360 video": "360° 影片",
    "COLMAP dataset": "COLMAP 資料集",
    "Folder": "資料夾",
    "File": "檔案",
    "Workspace": "工作目錄",
    "2. Reconstruction": "2. 重建",
    "Engine": "引擎",
    "Local checkpoint (optional)": "本機權重檔（選填）",
    "Choose a checkpoint file or clear the path to use the cache.": "請選擇權重檔，或清空欄位以使用快取。",
    "Select a sequence of upright, stitched 2:1 photos.": "請選擇方向正確、已拼接的 2:1 全景照片序列。",
    "Choose stitched 2:1 video, MAX2 .360 or experimental INSV with Studio SLAM.":
        "請選擇已拼接的 2:1 影片或 MAX2 .360。實驗性 INSV 支援限用 Studio SLAM。",
    "MAX2 uses the first frames up to the limit. Check seams and available disk space.":
        "MAX2 從片頭取樣至指定上限。請檢查接縫及可用磁碟空間。",
    "Noncommercial research only. Requires FeedForward 1.3.0 and authorized weights.":
        "僅限非商業研究。需安裝 FeedForward 1.3.0 並備妥已取得授權的本機權重。",
    "Sample / sequence FPS": "取樣或序列幀率",
    "Frame limit": "影格上限",
    "Fast preset uses at most {count} source frames.": "快速模式最多使用 {count} 張來源影格。",
    "Check dataset": "檢查資料集",
    "Track video in Studio Capture": "在 Studio Capture 追蹤影片",
    "Follow tracking and export in Studio Capture.": "請在 Studio Capture 查看追蹤進度並匯出資料集。",
    "Use the Studio training panel to resolve camera distortion.": "請在 Studio 訓練面板設定鏡頭畸變處理方式。",
    "Reconstruct": "開始重建",
    "Cancel reconstruction": "取消重建",
    "3. Import": "3. 匯入",
    "Import dataset": "匯入資料集",
    "4. Gaussian splats": "4. 高斯潑濺",
    "Start training": "開始訓練",
    "Select a capture or an existing COLMAP folder.": "選擇拍攝素材或現有的 COLMAP 資料夾。",
    "Source or settings changed.": "來源或設定已變更。",
    "Running model provider": "正在執行模型轉接器",
    "Exporting COLMAP dataset": "正在匯出 COLMAP 資料集",
    "Starting": "正在啟動",
    "Checking source": "正在檢查來源",
    "Checking both MAX2 tracks and projecting panoramas": "正在檢查 MAX2 雙軌並投影全景畫面",
    "Encoding a 2:1 panorama sequence": "正在編碼 2:1 全景序列",
    "Tracking cameras and building a sparse map": "正在追蹤相機並建立稀疏地圖",
    "Starting the installed FeedForward worker": "正在啟動已安裝的 FeedForward 背景程序",
    "Cancelled": "已取消",
    "COLMAP dataset prepared. Import into an empty project.": "已備妥 COLMAP 資料集。請匯入空白專案。",
    "Waiting for Studio to load the training images": "等待 Studio 載入訓練影像",
    "Review the scene and Studio training settings.": "請檢查場景與 Studio 訓練設定。",
    "Starting Gaussian splat training": "正在啟動高斯潑濺訓練",
    "Save your work and open an empty project before importing.": "請先儲存工作並開啟空白專案，再匯入資料。",
    "Resolve the output conflict in Studio before training.": "請先在 Studio 解決輸出衝突，再開始訓練。",
    "Import incomplete. Check the Studio log and scene.": "匯入未完成。請檢查 Studio 紀錄和場景。",
    "The scene or output changed. Import again to train.": "場景或輸出已變更。請重新匯入後再訓練。",
    "Training has not started. Check Studio for prompts.": "訓練尚未開始。請檢查 Studio 提示。",
}


def translator(language):
    if language.lower().replace("_", "-").split("-")[0] == "zh":
        return lambda text: _ZH_TW.get(text, text)
    return str
