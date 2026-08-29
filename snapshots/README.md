# 快照

歷史狀態的凍結副本，**不是**可維護的分支。放這裡只有一個用途：
當主線出問題時，有一個已知可用的對照點可以 diff。

不要在這裡面改東西。要修 bug 請改上層的主線。

---

## `2026-08-25/`

專案在 claude.ai 沙箱被重置**之前**的最後完整狀態。

背景：這個專案原本是在 claude.ai 的沙箱環境開發的，2026-08-25 10:42 沙箱重置，
`/home/claude/urd_studio` 整個消失。之後的開發只能靠零星貼上的片段，
於是文件描述的功能與實際程式碼開始脫節（`_ensure_model()`、`core/priority.py`、
Note 的 UI 與匯出都是「文件說有、程式碼沒有」）。

這份快照是從官方對話匯出（`conversations.json`）**重放**還原的：
把該次對話裡 326 個會改檔案的工具呼叫（`create_file` / `str_replace` / `bash_tool`）
照原順序重新執行一次。不是拼湊程式碼片段，所以可信度很高——

- 原始對話中 op 304 的輸出是 `通過 74 / 74`
- 重放後在本機跑 `tools/selfcheck.py` 也是 `通過 74 / 74`

兩者逐字相同，代表還原是忠實的。

### 與主線的差異

主線在這份快照的基礎上補了：t-Genie driver 的 `_ensure_model()` 與
`stop_button` 雙條件完成判定、對話清理的定位與備援、優先級可編輯、
人工補充 Note、路徑韌性、`tools/verify_dist.py`，以及 selfcheck 從 74 項擴到 129 項。

完整清單見主線的 `AI_CONTEXT_URD_Studio.md` §10。

### 用法

```bash
diff -ru snapshots/2026-08-25 . --exclude=.git --exclude=snapshots --exclude=.venv
```

快照本身也可以直接跑（`python main.py --provider mock`），
但它缺上述所有修正，**不要拿它當開發起點**。

### 一個 git 的細節

快照裡保留了它自己當時的 `.gitignore`，而那份有一條 `*.spec`
（當年 `URD_Studio.spec` 是打包時產生的，不進版控）。Git 會套用巢狀
`.gitignore`，所以 `snapshots/2026-08-25/URD_Studio.spec` 一開始沒被加進來——
**快照少一個檔案，而且不會有任何警告**。這裡用 `git add -f` 強制納入。

保留那份歷史 `.gitignore` 是刻意的：快照的價值在於「當時長什麼樣」，
為了讓 git 順眼而修改它，就違背了凍結副本的意義。

### 刻意不含

`URD_Studio_bundle.md`——那是 `tools/bundle.py` 產生的整包原始碼快照，
內容與同目錄下的檔案完全重複，進版控只是憑空多 460KB。
需要時在快照目錄裡跑 `python tools/bundle.py pack` 就能重新產生。
