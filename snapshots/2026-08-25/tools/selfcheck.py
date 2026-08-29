"""安裝自我檢查：確認所有修改都真的落在檔案裡。

用法（在 urd_studio/ 根目錄）：
    python3 tools/selfcheck.py

以字串比對逐項驗證。逐條 diff 套用時只要有一輪的錨點沒對上就會被靜默跳過，
而多數缺漏不會拋錯，只會讓功能默默失效 —— 這支腳本就是為了抓那種情況。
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

    print("通過 %d / %d" % (ok, len(CHECKS)))
    if bad:
        print("\n以下項目未套用：")
        width = max(len(b[0]) for b in bad)
        for rel, desc, why in bad:
            print("  %-*s  %-22s %s" % (width, rel, desc, why))
        return 1
    print("所有修改都已套用。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
