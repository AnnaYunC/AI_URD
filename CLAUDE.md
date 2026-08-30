# URD Studio — 給 AI 代理的入口

**動任何程式之前，先完整讀 [`AI_CONTEXT_URD_Studio.md`](AI_CONTEXT_URD_Studio.md)。**
那份是這個專案的權威文件：架構鐵則、資料模型、AI pipeline、t-Genie driver、
UI 規格、已修的坑、以及待辦。這裡只放「立刻就必須知道」的三件事。

---

## 1. 取捨順序：可用性 > UI/UX > 功能完整性

使用者是 HR，不是工程師。他要的是「今天就能拿去用」，不是「功能表很長」。

1. **可用性** —— 跑得起來、不會炸、出錯時看得懂發生什麼事。
   一個會在使用者端拋 traceback 的新功能，價值是負的。
2. **UI / UX** —— 看得懂、點得到、不用教學就會用。**順帶要好看**：
   對齊、間距、留白、色彩克制。這個工具的產出要拿去面對主管，
   介面醜會直接折損使用者對內容的信心。設計 token 一律從 `ui/theme.py` 取。
3. **功能完整性** —— 最後才補。缺一個進階選項不會擋住任何人，
   一個半成品的進階選項會。

**快、狠、準**：有把握就直接做完，不要先問「要不要做」；判斷不了才問，
而且要問「A 還是 B」。一次改到底，不要留 TODO、不要留「之後再接上」的半截函式
—— 這個專案已經因為「文件說有、程式碼沒有」吃過大虧。
寧可少做一個功能，也不要多做一個沒接線的功能。

## 2. 用語紀律：「已驗證」與「已實作，未驗證」不可混用

| 說法 | 條件 |
|---|---|
| 「已驗證」 | 在手上這台機器實際跑過並看到結果 |
| 「已實作，未驗證」 | 程式寫完、`compileall` + `selfcheck` 過，但這台機器跑不到那條路徑 |

**開發機連不到 t-Genie**（它在公司內網），所以 `ai/tgenie.py` 的每一項都屬於
第二類。混用這兩種說法會讓使用者帶著錯誤的信心進公司環境，
浪費的是他往返兩地的時間。

## 3. 改完一定要跑的四件事

```bash
python -m compileall -q core ai ui export tools main.py
python tools/selfcheck.py
python -c "import ai.engine, ui.app, export.docx_writer, export.pdf_writer"
QT_QPA_PLATFORM=offscreen python tools/shoot.py          # 動到 UI 才需要
```

第三步不能省：`compileall` 抓不到 NameError 與漏掉的 import。
動到人工補充（Note）相關程式時，另外跑 `python tools/uitest_notes.py`。

**每加一項功能，同時在 `tools/selfcheck.py` 加一條標記。這一步不是可選的。**
標記要挑「這項功能存在就一定會有」的字串（函式名、關鍵常數），
不要挑檔案裡到處都是的通用字，也不要挑會被改寫的註解或訊息文字。

---

> 開發機專屬的限制（哪些套件沒裝、Windows 的 patch 陷阱）寫在
> repo 外層的 `CLAUDE.md`，那份不隨 repo 散佈。
> 這裡與 `AI_CONTEXT_URD_Studio.md` 的內容以外層那份為權威來源，
> 由腳本同步，**不要只改其中一份**。
