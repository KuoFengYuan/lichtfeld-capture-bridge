# Capture Bridge 專案協作規範

[English](AGENTS.md) · 繁體中文

## 交付流程

專案擁有者已授權依下列流程完成指定的變更。若使用者之後有明確指示，依最新指示辦理。

1. 讀取適用的專案規則，檢查工作目錄、暫存區與目前分支。保留其他人的變更與工作樹。先執行 `git fetch origin`。確認能安全切換後，以快轉方式將 `main` 同步至 `origin/main`，再建立任務分支。接續同一項工作時沿用原任務分支。
2. 依用途選用下列前綴，大小寫必須一致。說明部分用小寫英文，以連字號分隔。

   | 用途 | 範例 |
   | --- | --- |
   | 新功能 | `Feature/import-photo-sequences` |
   | 修正錯誤 | `Bugfix/preserve-existing-output` |
   | 效能、體驗、文件或維護 | `Enhance/bilingual-project-docs` |

   不使用 `codex/`、全小寫前綴或額外長期分支。
3. 完成實作、雙語文件及下方驗證，只暫存本次變更。檢查相對於 `origin/main` 的完整差異、暫存內容及 `git diff --cached --check`。Git 和發布包都應排除私人掃描、本機路徑、密鑰、快取、建置及重建產物。
4. 提交標題以 `feat:`、`fix:`、`enhance:` 或 `docs:` 開頭，後接具體英文說明，例如 `fix: preserve existing reconstructions when retrying an import`。推送任務分支並建立以 `main` 為目標的 PR。工具支援時，將 PR 關聯到目前任務。
5. PR 先用英文說明實際行為、取捨、測試指令與結果及待驗證的硬體，再附繁體中文摘要。提交、PR 及專案文字不加入自動化工具署名、產生器宣告或工具共同作者標記。保留上游著作權聲明。
6. 確認 PR 最新提交可合併，必要審查與 CI 都已通過。修正失敗項目並重跑相關檢查。通常以 squash 合併已驗證的版本，並在標題保留 PR 編號 `(#N)`。禁止直接推送 `main`、略過審查、停用保護或使用管理員特權繞過限制。若受外部條件阻擋，回報具體原因並保留 PR 與分支。
7. 核對已合併的 PR 最新提交與合併提交。只刪除此任務的遠端分支，切回 `main`，從 `origin/main` 快轉更新後刪除本機任務分支。只有確認 squash 合併成功、工作目錄乾淨且本機分支與已合併的 PR 來源提交 SHA 一致，才能使用 `git branch -D`。清理失效的遠端追蹤參照。核實分支狀態後，回報 PR 連結、合併提交、變更、測試和未完成事項。

## 雙語文件與來源

- [README.md](README.md) 是英文首頁，與 [README.zh-TW.md](README.zh-TW.md) 互相連結。兩版的範例、限制與來源同步更新。
- 在使用處列明上游軟體、演算法、改編程式碼與素材的作者或專案、原始連結、版本或提交、適用授權及本地改動。保留必要的授權聲明。分別說明本外掛、[LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio) 與 [COLMAP 模型格式](https://colmap.github.io/format.html) 的角色。
- 實測數據須註明資料來源、處理步驟、版本、設定、樣本數及指標定義。區分合成素材、轉投影畫面和直接實拍。私人資料及可識別身分的中繼資料留在本機。

## 外掛的職責範圍

- 一律參照 [LichtFeld Studio](https://github.com/MrNeRF/LichtFeld-Studio) 架構。改動介面前，核對本機對應版本的外掛範本、Capture 匯入與訓練流程，遵守[轉接器介面](docs/design.zh-TW.md)。禁止提交 `test-data/` 和 `runs/` 的任何內容，包含合成素材和檢查碼。
- 只有載入外掛時才顯示面板。保持宿主程式原始碼不變。資料準備在背景執行，場景操作交由 Studio 處理，只在原本的空白專案維持不變時自動匯入。訓練需由使用者主動啟動。
- 輸入資料一律唯讀。私人素材放在 `test-data/local/`，開發輸出放在 `runs/`。公開議題及 PR 排除實拍資料和執行紀錄。
- 使用獨立本機程序執行官方模型，先完成環境設定與各模型條款確認。禁止打包模型程式、權重、存取憑證或其他外掛。相依項目變更時同步更新[授權聲明](THIRD_PARTY_NOTICES.zh-TW.md)。

## 驗證

- 執行 `python3 -m unittest discover -s tests -v` 和 `python3 tools/check_project.py`，核對雙語內容、範例與來源連結。調整發布內容時用 `python3 package_plugin.py` 打包，並檢查 ZIP 內容。
- 調整擷取流程時，測試受影響的照片、透視影片或 360° 影片。每次使用新的輸出目錄，確認模型引用的影像存在，重跑時保留舊結果。若有深度圖與法線圖，按影像名稱配對，容許影格編號跳號。
- 改動外掛時，在隔離的 LichtFeld Studio 環境驗證載入與卸載。分別回報重建、匯入與訓練結果。短程訓練只驗證能否啟動。列出未實測的硬體及合成測試的限制。
