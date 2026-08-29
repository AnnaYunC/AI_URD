# URD Studio

上傳需求訪談逐字稿 → AI 產出可審核、可追溯的 URD 草稿 → 人工確認 → 匯出。

## 執行

```bash
pip install -r requirements.txt
python main.py                    # Mock 供應者，離線可完整跑通（附範例逐字稿）
python main.py --provider tgenie  # 接公司 Web AI
python main.py --provider tgenie --selftest   # 只做連線自我檢測
```

`samples/sample_transcript.txt` 是可直接使用的範例逐字稿，evidence 行號與 Mock 資料對齊。

## 首次接 t-Genie

1. `pip install playwright`（不需 `playwright install`，channel=chrome 直接用系統 Chrome）。
2. `python main.py --provider tgenie --selftest`，會開啟獨立 Chrome profile，手動完成 SSO。
3. session 保存在程式旁的 `.browser_profile/`，之後不必重登。
4. 公司前端改版時，只需改 `config/tgenie_profile.json` 的 selector，不必動程式。

## 產出物

| 路徑 | 說明 |
|---|---|
| `workspace/*.urdproj` | 專案檔（JSON），含 URD、逐字稿、遮罩對照 |
| `runs/<timestamp>/` | 每次 AI 呼叫的 prompt 與 response 原文，可單獨重跑除錯 |
| `.browser_profile/` | t-Genie 登入 session（勿進版控） |

## 目錄

```
core/    資料模型、逐字稿前處理、完整度計算、專案檔
ai/      供應者抽象、pipeline engine、提示詞模板、t-Genie driver
ui/      三個主畫面 + 四個分頁 + design tokens
export/  Markdown / HTML / Qt 預覽 渲染
```
