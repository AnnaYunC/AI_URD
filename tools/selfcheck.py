"""安裝自我檢查：確認所有修改都真的落在檔案裡。

用法（在 urd_studio/ 根目錄）：
    python3 tools/selfcheck.py

以字串比對逐項驗證。逐條 diff 套用時只要有一輪的錨點沒對上就會被靜默跳過，
而多數缺漏不會拋錯，只會讓功能默默失效 —— 這支腳本就是為了抓那種情況。

最後三項是**跨檔案契約檢查**：字串比對驗不出「兩個檔案的約定是否一致」。

注意：這支驗的是「原始碼有沒有改到」，驗不到打包後的 dist 是否收齊 ——
那件事目前靠公司環境的實測把關。
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (檔案, 標記字串, 說明)
CHECKS = [
    # --- 檔案必須存在 ---
    ("core/evidence.py", "def verify_list", "引文本地驗證模組"),
    ("core/glossary.py", "def screen", "詞表守門"),
    ("core/glossary.py", "def learn", "詞表自我累積"),
    ("core/glossary.py", "Tuple", "typing 匯入含 Tuple"),
    ("ui/w_terms.py", "class TermsDialog", "校正確認對話框"),
    ("ai/prompts/p0_terms.md", "只是一張詞語對照表", "P0.5 提示詞"),

    # --- 提示詞（最容易漏，因為是整檔覆蓋）---
    ("ai/prompts/p1_extract.md", "【引文規則（最重要，務必逐條遵守）】", "P1 引文規則"),
    ("ai/prompts/p1_extract.md", "禁止跨行拼接", "P1 禁跨行拼接"),
    ("ai/prompts/p1_extract.md", "【排除規則（不要擷取這些）】", "P1 排除規則"),
    ("ai/prompts/p1_extract.md", "不要**把「會議發言者」「提問者」當成角色", "P1 roles 定義"),
    ("ai/prompts/p1_extract.md", "【正確與錯誤的引文示範】", "P1 正反示範"),
    ("ai/prompts/p2_consolidate.md", "不可以寫成「身為自助餐系統", "P2 角色須為人"),
    ("ai/prompts/p2_consolidate.md", "直接略過", "P2 略過無關事實"),

    # --- engine ---
    ("ai/engine.py", "glossary as gloss", "engine 匯入 glossary"),
    ("ai/engine.py", "evidence as evcheck", "engine 匯入 evidence"),
    ("ai/engine.py", "import threading", "engine 匯入 threading"),
    ("ai/engine.py", "ST_PRE, ST_TERMS, ST_EXTRACT", "步驟具名常數"),
    ("ai/engine.py", "def _run_terms", "Terms 步驟實作"),
    ("ai/engine.py", "self._run_terms()", "Terms 步驟被呼叫"),
    ("ai/engine.py", "def _verify_facts", "引文驗證實作"),
    ("ai/engine.py", "ev_stats = self._verify_facts(facts)", "引文驗證被呼叫"),
    ("ai/engine.py", "if isinstance(items, dict):", "_ev 型別收斂"),
    ("ai/engine.py", "n_new, err = gl.learn", "詞表寫入失敗會 warn"),

    # --- schema / provider ---
    ("core/schema.py", "verified: bool = True", "Evidence.verified 欄位"),
    ("ai/provider.py", 'tag == "p0_terms"', "Mock 支援 p0_terms"),
    ("ai/mockdata.py", "TERMS = {", "Mock 詞表資料"),

    # --- ui ---
    ("ui/app.py", "from .w_terms import TermsDialog", "app 匯入對話框"),
    ("ui/app.py", "def _on_terms_proposed", "對話框接線"),
    ("ui/tab_urd.py", "未對回原文", "未驗證引文標示"),
    ("ui/w_export.py", "def _open_in_browser", "在瀏覽器中開啟"),
    ("ai/tgenie.py", "chromium_sandbox=True", "消除 Chrome 提示列"),

    # --- 匯出 ---
    ("export/docx_writer.py", "w:eastAsia", "DOCX 中文字型"),
    ("export/pdf_writer.py", "QPrinter", "PDF 匯出"),
    ("ui/w_export.py", "docx_writer.write", "Export 接上 DOCX"),

    # --- 路徑分離 / 打包 ---
    ("core/project.py", "def user_dir", "可寫的個人目錄"),
    ("core/project.py", "def resource_dir", "唯讀資源目錄"),
    ("ai/tgenie.py", "browser_profile_dir()", "登入 session 放個人目錄"),
    ("core/evidence.py", "def split_across_lines", "跨行引文自動拆解"),
    ("ai/engine.py", "PROMPT_BUDGET", "提示詞長度預算"),
    ("ai/engine.py", "def _norm_source", "列舉值正規化"),
    ("core/glossary.py", "def sanitize", "清理有害詞表規則"),
    ("ui/app.py", "def _open", "開啟既有專案"),
    ("main.py", "--report", "exe 可產診斷報告"),
    ("URD_Studio.spec", "collect_all", "PyInstaller 規格"),
    ("ui/w_diagnostic.py", "class DiagnosticDialog", "診斷輸出視窗"),
    ("main.py", "def _diagnostic", "selftest/report 走視窗輸出"),
    ("tools/report.py", "def build_report", "報告可被程式呼叫"),
    ("core/transcript.py", "def sniff_format", "依內容判斷檔案格式"),
    ("core/transcript.py", "_doc_pieces", "舊版 .doc piece table 解析"),
    ("core/transcript.py", "def detect_protection", "偵測加密 / IRM 文件"),
    ("tools/bundle.py", "def unpack", "原始碼快照打包"),
    ("main.py", "HighDpiScaleFactorRoundingPolicy", "高 DPI 分數縮放"),
    ("ui/theme.py", "def apply_scale", "UI 縮放"),
    ("ui/theme.py", "def sp", "尺寸縮放輔助"),
    ("core/settings.py", "ui_scale", "個人偏好設定"),
    ("ui/app.py", "def rebuild_window", "切換縮放時重建視窗"),

    # --- 多語 ---
    ("core/lang.py", "def detect", "語言偵測"),
    ("core/lang.py", "chunk_chars", "分語言 chunk 大小"),
    ("core/schema.py", "output_lang", "輸出語言欄位"),
    ("ai/prompts/p3b_narrative.md", "【輸出語言（務必遵守）】", "提示詞輸出語言指令"),
    ("ai/engine.py", "self.output_lang", "engine 傳遞輸出語言"),
    ("ui/w_upload.py", "Output Language", "Upload 頁語言下拉"),
    ("core/glossary.py", "def pairs(self, doc_lang", "詞表分語言"),
    ("core/glossary.py", "def _pattern_for", "拉丁語系詞邊界取代"),
    ("core/transcript.py", "_BRACKET_SPEAKER_RE", "英文發言者格式"),
    ("samples/sample_transcript_en.txt", "contractor onboarding", "英文範例逐字稿"),
    ("core/i18n.py", "def tr", "介面語系機制"),
    ("config/i18n/en.json", "Upload an interview transcript", "英文翻譯檔"),
    ("ui/app.py", "def _set_ui_lang", "介面語言切換"),
    ("core/settings.py", "ui_lang", "介面語言偏好"),
    ("tools/i18n_scan.py", "def collect_keys", "翻譯覆蓋率檢查"),
    ("main.py", 'default="tgenie"', "預設用真實 AI 而非示範模式"),
    ("ui/app.py", "示範模式", "示範模式警示標籤"),
    ("ui/tab_analysis.py", "_section_title", "策略章節標題可讀化"),
    # --- t-Genie driver（8/25–8/28 實測回報）---
    ("ai/tgenie.py", "def _ensure_model", "開新對話後重選模型"),
    ("ai/tgenie.py", "self._ensure_model()", "_ensure_model 真的被呼叫"),
    ("ai/tgenie.py", "def _read_last", "讀取最後一則回覆"),
    ("ai/tgenie.py", "seen_stop", "停止鈕雙條件完成判定"),
    ("ai/tgenie.py", "def _wait_stable(self, deadline: float, tag", "完成判定帶 tag"),
    ("ai/tgenie.py", "def _send_once(self, prompt: str, tag", "對話標題帶階段 tag"),
    ("ai/tgenie.py", "starts-with(normalize-space(.)", "只刪標題開頭為標記者"),
    ("ai/tgenie.py", "delete_menu_fallback_dx", "刪除選單備援落點"),
    ("ai/tgenie.py", "def probe_dom", "側欄 DOM 探測"),
    ("ai/tgenie.py", "def probe_buttons", "hover 前後按鈕探測"),
    ("ai/tgenie.py", "def _overlay", "設定疊加式載入"),
    ("config/tgenie_profile.json", "stop-tooltip", "停止鈕 selector 已設定"),
    ("config/tgenie_profile.json", "Claude Opus", "指定模型已設定"),
    ("main.py", "--cleanup", "手動清理對話參數"),
    ("main.py", "def _cleanup", "清理對話實作"),

    # --- 優先級可編輯 ---
    ("core/priority.py", "def normalize", "優先級正規化"),
    ("core/priority.py", "NEGATION_PREFIX", "否定詞守門（「不必要」不是「必要」）"),
    ("core/priority.py", "def prompt_hint", "詞彙表注入提示詞"),
    ("config/priority_scheme.json", "custom_rank", "優先級詞彙表設定檔"),
    ("core/schema.py", "priority_rank", "需求帶機器用排序值"),
    ("core/schema.py", "def priorities", "UI 優先級選項走詞彙表"),
    ("ai/engine.py", "priority.normalize", "engine 優先級交給詞彙表"),
    ("ai/engine.py", "req.priority, req.priority_rank", "收斂時一併寫入 rank"),
    ("ai/prompts/p2_consolidate.md", "{priority_labels}", "P2 提示詞注入詞彙"),
    ("ui/widgets/priority_editor.py", "class PriorityEditor", "可編輯的優先級控制項"),
    ("ui/tab_urd.py", "def _priority_cell", "表格接上優先級控制項"),
    ("ui/theme.py", "def priority_colors", "優先級依 rank 上色"),
    ("export/docx_writer.py", "def _prio_color", "DOCX 優先級依 rank 上色"),

    # --- 人工補充 Note ---
    ("core/schema.py", "class Note", "Note 資料結構"),
    ("core/schema.py", "def notes_for", "依 target 取補充"),
    ("core/schema.py", "def add_note", "新增補充"),
    ("core/schema.py", "def remove_note", "刪除補充"),
    ("ui/widgets/note_card.py", "class NoteCard", "補充卡片"),
    ("ui/widgets/note_card.py", "class NotesSection", "補充區塊"),
    ("ui/tab_urd.py", "def _notes", "工作台接上補充"),
    ("ui/tab_urd.py", 'self._notes("req:%s" % req.id)', "Requirement Detail 補充"),
    ("export/render.py", "def _md_notes", "Markdown 補充渲染"),
    ("export/render.py", "def _html_notes", "HTML 補充渲染"),
    ("export/render.py", "def _qnote", "Qt 預覽補充渲染"),
    ("export/render.py", "_qnotes_for(doc, spec.key)", "Qt 預覽章節補充被呼叫"),
    ("export/render.py", "human_notes:", "PRD handoff 標示人工補充"),
    ("export/docx_writer.py", "def _notes", "DOCX 補充渲染"),
    ("export/docx_writer.py", '_notes(d, doc_model, spec.key)', "DOCX 章節補充被呼叫"),

    # --- 路徑與打包 ---
    ("core/project.py", "_RESOURCE_MARKER", "資源目錄探測式判斷"),
    ("core/project.py", "def seeded_user_config", "可寫設定檔種子複製"),
    ("core/project.py", "def diagnose_paths", "路徑診斷"),
    ("main.py", "seeded_user_config", "啟動時種下個人設定"),
    ("URD_Studio.spec", "greenlet", "Playwright sync 底層已收"),
    ("URD_Studio.spec", "olefile", "舊版 .doc 解析套件已收"),
    ("build.bat", "清理對話.bat", "散佈包附清理捷徑"),

    # --- 風險審視後的強化（刪除誤刪防護、設定遮蔽、UI 狀態管理）---
    ("ai/tgenie.py", "delete_menu_item_text", "刪除備援落點的前置守門"),
    ("ai/tgenie.py", "為避免誤刪，略過這一列", "找不到 Delete 就放棄該列"),
    ("ai/tgenie.py", "ping_timeout_sec", "selftest 的 ping 有界逾時"),
    ("ai/tgenie.py", "閒置時停止鈕仍命中", "停止鈕語意探測"),
    ("core/priority.py", "for path in (resource_path(", "優先級設定疊加式載入"),
    ("core/schema.py", "def prune_empty_notes", "清除空白補充"),
    ("ui/tab_urd.py", "self.doc.prune_empty_notes()", "切換章節時清空白補充"),
    ("ui/tab_urd.py", "if not req.priority_rank:", "渲染路徑只補 rank 不改 label"),
    ("ui/widgets/note_card.py", "def _live_save", "補充即時儲存"),
    ("ui/widgets/note_card.py", "textChanged.connect(self._live_save)", "即時儲存已接線"),
    ("tools/uitest_notes.py", "拆掉 widget 之後文字仍在", "補充狀態管理的離屏測試"),

    # --- 交接文件的單一權威來源 ---
    ("CLAUDE.md", "可用性 > UI/UX > 功能完整性", "repo 內的代理入口"),
    ("CLAUDE.md", "已實作，未驗證", "驗收用語紀律"),
    ("tools/sync_context.py", "LOCAL-ONLY", "文件同步工具"),
    ("AI_CONTEXT_URD_Studio.md", "進公司環境的第一次執行順序", "首次執行順序已記錄"),
    ("AI_CONTEXT_URD_Studio.md", "未遮罩的個資就已經送出去了", "PII 寫成合規曝險而非缺功能"),
]


# --------------------------------------------------------------------------
# 跨檔案契約檢查
#
# 字串比對只能驗「某個東西在不在」，驗不出「兩個檔案的約定是否一致」。
# 這類不一致最陰險 —— 不會拋錯，只會讓功能靜默失效。
# --------------------------------------------------------------------------
def _read(rel: str) -> str:
    path = os.path.join(ROOT, rel)
    if not os.path.exists(path):
        return ""
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def _contract_quality_keys():
    """schema.QUALITY_SUBSCORES 的 key 必須都出現在 p4_review.md。

    實測踩過：key 對不上，AI 回傳的分數被整包丟掉，
    UI 顯示 0 分卻毫無異狀，看起來像模型不會評分。
    """
    import re
    src = _read("core/schema.py")
    prompt = _read("ai/prompts/p4_review.md")
    if not src or not prompt:
        return ["找不到 core/schema.py 或 ai/prompts/p4_review.md"]
    block = re.search(r"QUALITY_SUBSCORES\s*=\s*\[(.*?)\]", src, re.S)
    if not block:
        return ["schema 裡找不到 QUALITY_SUBSCORES"]
    keys = re.findall(r'\(\s*"([a-z_]+)"', block.group(1))
    missing = [k for k in keys if '"%s"' % k not in prompt]
    return ["p4_review.md 缺少評分項 %s" % k for k in missing]


def _contract_prompt_vars():
    """提示詞裡的 {var} 必須都有在 engine 提供。

    漏了會把 `{priority_labels}` 這串字面文字原樣送給 AI ——
    不報錯，但品質會莫名其妙變差。
    """
    import re
    engine = _read("ai/engine.py")
    if not engine:
        return ["找不到 ai/engine.py"]
    out = []
    pdir = os.path.join(ROOT, "ai", "prompts")
    for name in sorted(os.listdir(pdir)) if os.path.isdir(pdir) else []:
        if not name.endswith(".md"):
            continue
        text = _read("ai/prompts/%s" % name)
        # 只看單一小寫底線變數，避開 JSON 範例裡的大括號
        for var in sorted(set(re.findall(r"\{([a-z][a-z0-9_]*)\}", text))):
            # setdefault 提供的變數（contract / output_lang）不會以 var= 的形式
            # 出現在呼叫端，但它們一定有值，不算缺漏。
            if 'kw.setdefault("%s"' % var in engine:
                continue
            if ("%s=" % var) not in engine:
                out.append("%s 用了 {%s}，但 engine 沒有提供" % (name, var))
    return out


def _contract_schema_smoke():
    """schema 的建構與序列化要能真的跑通。

    字串比對驗不出函式簽章。少一個參數會在 pipeline 第一步才炸 ——
    8/27 的 `URDDocument.blank() takes 0 positional arguments` 就是這樣來的。
    """
    sys.path.insert(0, ROOT)
    try:
        import json as _json
        from core.schema import URDDocument, Meta, Requirement
        doc = URDDocument.blank(Meta(title="smoke"))
        doc.requirements.append(Requirement(id="REQ-01", priority="Must Have"))
        doc.add_note("background", "smoke")
        back = URDDocument.from_dict(_json.loads(doc.to_json()))
        errs = []
        if len(back.notes) != 1:
            errs.append("notes 沒有往返成功")
        if not back.requirements[0].priority_rank:
            errs.append("priority_rank 沒有在載入時補算")
        return errs
    except Exception as e:                                # noqa: BLE001
        return ["schema 冒煙測試失敗：%s" % e]


CONTRACTS = [
    ("品質評分 key 對照", _contract_quality_keys),
    ("提示詞變數對照", _contract_prompt_vars),
    ("schema 冒煙測試", _contract_schema_smoke),
]


def main() -> int:
    ok, bad = 0, []
    for rel, marker, desc in CHECKS:
        path = os.path.join(ROOT, rel)
        if not os.path.exists(path):
            bad.append((rel, desc, "檔案不存在"))
            continue
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
        if marker in text:
            ok += 1
        else:
            bad.append((rel, desc, "找不到標記：%s" % marker[:40]))

    contract_bad = []
    for title, fn in CONTRACTS:
        try:
            problems = fn()
        except Exception as e:                            # noqa: BLE001
            problems = ["檢查本身失敗：%s" % e]
        if problems:
            contract_bad.append((title, problems))
        else:
            ok += 1

    total = len(CHECKS) + len(CONTRACTS)
    print("通過 %d / %d" % (ok, total))
    if contract_bad:
        print("\n跨檔案契約不一致：")
        for title, problems in contract_bad:
            for p in problems:
                print("  %-16s %s" % (title, p))
    if bad:
        print("\n以下項目未套用：")
        width = max(len(b[0]) for b in bad)
        for rel, desc, why in bad:
            print("  %-*s  %-22s %s" % (width, rel, desc, why))
    if bad or contract_bad:
        return 1
    print("所有修改都已套用。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
