"""安裝自我檢查：確認所有修改都真的落在檔案裡。

用法（在 urd_studio/ 根目錄）：
    python3 tools/selfcheck.py

以字串比對逐項驗證。逐條 diff 套用時只要有一輪的錨點沒對上就會被靜默跳過，
而多數缺漏不會拋錯，只會讓功能默默失效 —— 這支腳本就是為了抓那種情況。

最後幾項是**跨檔案契約檢查**：字串比對驗不出「兩個檔案的約定是否一致」。

注意：這支驗的是「原始碼有沒有改到」，驗不到打包後的 dist 是否收齊 ——
那件事目前靠公司環境的實測把關。
"""

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (檔案, 標記字串, 說明)
# 「代理入口與交接說明」—— 不參與程式行為，缺了就略過相關檢查（見 main()）。
#
# **不要把 `.py` 或 `ai/prompts/*.md` 加進來。** 那些是隨程式散佈的資產，
# 缺一個就是貼漏檔案，而偵測貼漏檔案正是這支腳本存在的理由。
OPTIONAL_DOCS = {
    "CLAUDE.md",
    "AI_CONTEXT_URD_Studio.md",
    "docs/公司環境驗收清單.md",
}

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
    ("ui/tab_urd.py", "def _bad_notice", "查無此句改成欄位層級的品質警訊"),
    ("ui/tab_urd.py", "self.hint.setVisible(False)", "換欄位時提示不會殘留"),
    ("ui/tab_urd.py", "def _on_double_click", "需求清單的雙擊分流"),
    ("ui/tab_urd.py", "QTimer.singleShot(0, lambda: self.row_activated.emit(rid))",
     "跳轉延後送出（不然會在自己的事件裡把表格砍掉）"),
    ("ui/widgets/priority_editor.py", "_IGNORED_FOCUS", "彈出視窗造成的失焦不算輸入完成"),
    ("tools/uitest_editing.py", "def test_hint_reset", "提示殘留有回歸測試"),
    ("tools/uitest_editing.py", "def test_req_list_edit", "需求清單就地編輯有回歸測試"),
    ("tools/uitest_priority.py", "def audit_custom_flow", "自訂值的完整流程有回歸測試"),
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
    ("core/schema.py", "def coerce_value", "AI 輸出形狀本地收斂"),
    ("core/schema.py", "def _table_row", "表格列收斂成固定欄數"),
    ("ai/engine.py", "def _shape_note", "形狀不合約時留 warn"),
    ("ai/engine.py", "def _persist_log", "ACTIVITY 的每一行都落盤"),
    ("export/labels.py", "def label", "匯出標籤跟著 output_lang"),
    ("export/render.py", "from export.labels import label", "render 走標籤表"),
    ("export/docx_writer.py", "def _qa_columns", "追問表欄位跟著文件語言"),
    ("ai/engine.py", "不要把它加回來", "英文提示詞集必須維持移除（墓碑）"),
    ("tools/selfcheck.py", "OPTIONAL_DOCS",
     "交接文件缺席時略過而不是報紅"),

    ("ai/prompts/p3b_narrative.md", "節點文字一律使用",
     "流程圖節點跟著輸出語言，不再寫死繁中"),

    ("tools/uitest_shapes.py", "def test_export_language",
     "英文版匯出不得殘留中文標籤有驗"),
    ("ai/engine.py", "self.log.connect(self._persist_log)", "log 落盤有真的接線"),
    ("ai/engine.py", "schema.coerce_value(spec, raw_val, self.output_lang.code)",
     "_apply_fields 走形狀收斂"),
    ("core/schema.py", "coerce_value(FIELD_SPEC_BY_KEY.get(k), f.value,",
     "舊專案檔載入時收斂形狀"),
    ("tools/uitest_shapes.py", "def test_five_consumers",
     "五個消費端都驗過不合約的形狀"),
    ("tools/uitest_shapes.py", "def _negative_control",
     "形狀收斂有負向控制"),
    ("ui/theme.py", "QPushButton#Pill:disabled", "停用的 Pill 有自己的樣式"),
    ("ui/theme.py", "QPushButton#Pill:hover:enabled", "Pill 的 hover 限定啟用"),
    ("ui/tab_urd.py", "def _pager_cursor", "停用的分頁器不是手指游標"),
    ("tools/uitest_editing.py", "def test_disabled_pager", "停用狀態看得出來有驗"),
    ("export/render.py", "def qa_sheet_groups", "追問表題目只有一份"),
    ("core/qa.py", "for tbl in d.tables", "Word 表格保住格子邊界"),
    ("ui/w_export.py", "write_qa_sheet", "Export 頁接得到 Word 版追問表"),
    ("tools/uitest_sources.py", "def test_qa_sheet_docx",
     "Word 版追問表的往返有驗"),
    ("core/glossary.py", "def sanitize", "清理有害詞表規則"),
    ("ui/app.py", "def _open", "開啟既有專案"),
    ("main.py", "--report", "exe 可產診斷報告"),
    ("URD_Studio.spec", "collect_all", "PyInstaller 規格"),
    ("ui/w_diagnostic.py", "class DiagnosticDialog", "診斷輸出視窗"),
    ("main.py", "def _diagnostic", "selftest/report 走視窗輸出"),
    ("ui/w_diagnostic.py", "class SelfTestResultDialog", "連線測試只顯示成功或失敗"),
    ("ui/widgets/flow_canvas.py", "def node_geometry", "流程圖節點跟著文字長大，字不截斷"),
    ("export/render.py", "def toc_entries", "三種匯出共用同一份目錄項目"),
    ("export/render.py", "def wants_toc", "短文件不放目錄"),
    ("export/docx_writer.py", "def _mark_heading", "Word 用真正的標題，導覽窗格列得出來"),
    ("export/pdf_writer.py", "def _add_navigation", "PDF 有書籤，目錄連結點得到"),
    ("tools/uitest_toc.py", "def test_pdf", "匯出導覽有驗"),
    ("ui/widgets/flow_canvas.py", "class EdgeLabelItem", "連線標籤畫在節點上面"),
    ("ui/widgets/flow_editor.py", "class FlowViewerDialog", "流程圖可以唯讀放大檢視"),
    ("ui/tab_urd.py", "READ_LINES", "表格換行，超過行數點一下展開"),
    ("ui/tab_urd.py", "QPlainTextEdit(parent)", "儲存格用多行編輯器"),
    ("tools/uitest_longtext.py", "def test_tables", "長文字看得到全文有驗"),
    ("main.py", "w_diagnostic.show_result", "selftest 走成功／失敗畫面"),
    ("ai/tgenie.py", "self._input_ok", "提示詞寫不進去要算連線測試失敗"),
    ("tools/uitest_selftest.py", "def test_verdict", "連線測試的判定有驗（含負向）"),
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
    ("CLAUDE.md", "沒推上 GitHub 等於沒做",
     "「做完要 commit 並 push」寫在代理入口裡"),
    ("CLAUDE.md", "全綠不等於沒問題",
     "套件涵蓋不到什麼、以及這台機器測不到什麼，寫在代理入口裡"),
    ("tools/testrun.py", "REAL_PLATFORM",
     "一個指令跑完整套，平台規則寫在程式裡"),
    ("tools/testrun.py", "第一次失敗、重跑通過",
     "間歇性失敗會被重跑並如實標記，不是直接報紅也不是悄悄吞掉"),
    ("tools/urd_diff.py", "def measure",
     "兩份 URD 的客觀差異由本地計算，不問 AI"),
    ("tools/urd_diff.py", "cjk_total",
     "英文文件裡混進中文是算得出來的缺陷"),
    ("core/priority.py", "def display",
     "優先級的顯示文字跟著文件語言走"),
    ("ui/widgets/priority_editor.py", "def _shown",
     "畫面上的優先級也跟著文件語言（畫面＝匯出）"),
    ("config/i18n/en.json", "Not confirmed in an interview", "英文介面翻譯齊全"),
    ("core/translate.py", "def iter_paths",
     "翻譯視圖：可翻譯文字只有一個列舉入口"),
    ("core/translate.py", "def status",
     "翻譯過期是本地算得出來的"),
    ("ai/engine.py", "class TranslateWorker",
     "翻譯跑在自己的 worker 上"),
    ("ai/prompts/p5_translate.md", "數字一個都不能少",
     "翻譯提示詞明文要求保住數字"),
    ("ui/w_export.py", "def refresh_languages",
     "Export 頁有語言選擇"),
    ("ui/w_export.py", "def _target_lang",
     "翻譯是雙向的，方向由 canonical 的語言決定"),
    ("ui/app.py", "def start_translate",
     "翻譯有接線到主視窗"),
    ("config/aspect_scheme.json", "label_en", "面向名稱帶英文說法"),
    ("core/aspect.py", "label_en or a.label", "面向名稱跟著文件語言"),
    ("export/docx_writer.py", "def _src_kind", "來源種類跟著文件語言"),
    ("tools/uitest_translate.py", "def test_no_chinese_left_in_english",
     "英文成品不得殘留我們自己的中文，有驗"),
    ("core/translate.py", "def verify",
     "數字／術語／殘留原文的本地檢查"),
    ("core/schema.py", "class Translation",
     "翻譯掛在 canonical 底下，不是第二份文件"),
    ("tools/uitest_translate.py", "引文不在可翻譯清單裡",
     "引文絕對不翻有驗"),
    ("ai/engine.py", "def _demote_unbacked",
     "宣稱 extracted 但沒有佐證就降級為 inferred"),
    ("ai/engine.py", "_demote_unbacked(r, r.id",
     "需求層級也走同一道守門"),
    ("core/completeness.py", "and bool(r.main_flow)",
     "需求細節要情境＋主流程＋驗收條件三者齊全"),
    ("ai/prompts/p3b_narrative.md", "不可以和 `as_is_narrative` 互相矛盾",
     "Gap Summary 與流程圖不得與 As-Is 矛盾"),

    ("tools/uitest_analysis.py", "def test_extracted_needs_evidence",
     "守門有回歸檢查"),
    ("config/priority_scheme.json", "label_en",
     "詞彙表帶英文說法"),
    ("export/render.py", "def _prio",
     "四種匯出的優先級走同一個入口"),
    ("core/project.py", '"priority_scheme.json": {',
     "舊的個人詞彙表升級得到 label_en"),
    ("docs/公司環境驗收清單.md", "佐證引文仍然是原文，沒有被翻譯",
     "翻譯視圖要在公司複驗，而且引文不翻是刻意的"),
    ("samples/sample_transcript_en.txt", "contractor onboarding", "英文範例逐字稿"),
    # 英文三輪：跟 round_test_r1..r3 是同一個情境的英文版，用來測
    # 「英文 ＋ 多輪」這個組合（單獨測任一個都碰不到它）。
    ("samples/round_test_en_r1.txt", "shout in the Teams group chat",
     "英文第一輪：as-is 與痛點"),
    ("samples/round_test_en_r2.txt", "thirty percent",
     "英文第二輪：補上 KPI／權限／優先序這些缺口"),
    ("samples/round_test_en_r3.txt", "large meeting room",
     "英文第三輪：非功能需求與詞彙確認"),
    ("core/i18n.py", "def tr", "介面語系機制"),
    ("config/i18n/en.json", "Upload an interview transcript", "英文翻譯檔"),
    ("ui/app.py", "def _set_ui_lang", "介面語言切換"),
    ("core/settings.py", "ui_lang", "介面語言偏好"),
    ("tools/i18n_scan.py", "def collect_keys", "翻譯覆蓋率檢查"),
    ("main.py", 'default="tgenie"', "預設用真實 AI 而非示範模式"),
    ("ui/app.py", "示範模式", "示範模式警示標籤"),
    ("ui/tab_analysis.py", "_section_title", "策略章節標題可讀化"),
    # --- t-Genie driver（8/25–8/28 實測回報）---
    ("ai/tgenie.py", "不做模型選擇", "模型選擇已移除，且文件說明了為什麼"),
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
    ("ai/tgenie.py", "def provenance", "設定值的來源印得出來（個人覆寫會蓋掉預設）"),
    ("main.py", "def _reset_config", "個人設定可以一鍵還原成預設"),
    ("ai/tgenie.py", "def _delete_diagnosis", "刪除失敗時印得出該改哪個偏移量"),
    ("ai/tgenie.py", "def pick_hotspots", "⋮ 與確認鍵的落點是量出來的，不是固定位移"),
    ("ai/tgenie.py", "def _row_hotspots", "量列上的小圖示"),
    ("main.py", "on_log=lambda lv, msg", "--cleanup 有接 provider 的 log"),
    ("core/version.py", "BUILD =", "版本戳記"),
    ("core/feedback.py", "def scenario_codes", "回饋代碼：素材組合 -> 情境代碼"),
    ("core/feedback.py", "def from_worker", "回饋代碼：失敗時從 worker 組"),
    ("ui/w_export.py", "_copy_feedback_code", "Export 頁的複製回饋代碼"),
    ("ui/w_processing.py", "set_feedback_code", "Processing 失敗時的回饋代碼"),
    ("ui/app.py", "feedback.from_worker", "失敗時在 _stop_thread 之前組回饋代碼"),
    ("core/feedback.py", "def form_url", "UAT 表單網址從設定檔讀"),
    ("config/feedback_forms.json", "\"issue\"", "表單 B 網址的設定鍵"),
    ("ui/w_export.py", "def _open_issue_form", "Export 頁的回報問題入口"),
    ("core/intake.py", "request: List[str]", "Intake Form 的 Request 是獨立欄位"),
    ("ai/prompts/p6_intake.md", "【request】", "P6 提示詞有 Request 的規則"),
    ("export/intake_render.py", "\"Request\"", "匯出把 Request 印成自己的一段"),
    ("ui/w_intake.py", "self.in_request", "手填表也有 Request（開舊檔再存不會清掉）"),
    ("ui/tab_intake.py", "def _place_cards", "Intake 分頁照範本排成卡片，窄時改單欄"),
    ("ui/w_export.py", "reading_column(T.DOC_MAX", "Export 預覽是有固定紙寬的文件"),
    ("ui/theme.py", "INPUT_BORDER", "輸入框的框比容器深一階"),
    ("ui/w_export.py", "def _open_usage_form", "Export 頁的填使用回饋入口（與單獨的複製鈕並存）"),
    ("ui/w_processing.py", "def _open_issue_form", "失敗頁的回報問題入口（與單獨的複製鈕並存）"),
    ("ui/w_processing.py", "feedback.FORM_ISSUE", "失敗時的按鈕帶到問題回報表單"),
    ("main.py", "from core.version import stamp", "診斷輸出帶版本戳記"),
    ("ai/engine.py", "self.log.emit(\"info\", stamp())", "執行紀錄第一行是版本"),
    ("tools/report.py", "from core.version import stamp", "診斷報告帶版本戳記"),
    ("ai/tgenie.py", "HOTSPOT_ZONE", "只看列右端，避開標題左邊的裝飾圖示"),
    ("ai/engine.py", "def _auto_cleanup", "跑完自動清理對話"),
    ("ai/engine.py", "def _cleanup_tgenie_conversations", "清理邏輯抽成共用函式"),
    ("ai/engine.py", "if not ok:", "只在成功結束時才清理"),
    ("config/tgenie_profile.json", "\"auto_delete_conversations\": true", "預設開啟自動清理"),
    ("tools/uitest_cleanup.py", "def test_auto_cleanup", "自動清理有回歸測試"),
    # 2026-09-18：翻譯功能一直沒接自動清理，每翻譯一次就多一個洗不掉的
    # t-Genie 對話。PipelineWorker 與 TranslateWorker 現在共用同一個清理函式。
    ("ai/engine.py", "_cleanup_tgenie_conversations(self.provider, self.log.emit,\n                                          not interrupted)",
     "翻譯跑完也會清 t-Genie 對話，不是只有 pipeline"),
    ("tools/uitest_cleanup.py", "def test_translate_worker_cleans_up",
     "翻譯的自動清理有回歸測試"),
    ("ui/theme.py", "def palette", "明確的淺色調色盤（深色 Windows 才不會變黑）"),
    ("main.py", "app.setPalette(theme.palette())", "啟動時真的套用調色盤"),
    ("ui/widgets/priority_editor.py", "def _defer", "下拉的收尾延到事件迴圈下一輪"),
    ("ui/widgets/priority_editor.py", "cb.setView(view)", "下拉清單自己給 QListView"),
    ("ui/widgets/common.py", "def edit_box", "編輯框的字級與行高跟閱讀模式同源"),
    ("ai/engine.py", "overall = pyqtSignal", "總進度依 AI 呼叫數"),
    ("ui/w_processing.py", "def on_overall", "Processing 頁有進度條"),
    ("core/project.py", "def _merge_shipped_defaults", "個人設定檔會跟上新版預設"),
    ("core/project.py", "def program_dir", "runs 可以放在程式旁邊"),
    ("core/project.py", "def outputs_root", "產出預設放在 exe 旁邊"),
    ("core/project.py", 'USER_CONFIG_DIRNAME = "settings"',
     "可寫設定不跟隨程式散佈的預設同名"),
    ("core/project.py", "def _migrate_config_once", "舊設定會搬過來"),
    ("core/project.py", "def debug_dir", "除錯截圖跟產出放在一起"),
    ("tools/uitest_paths.py", "def test_migration", "搬遷有驗"),
    ("core/settings.py", '"workspace_dir": ""', "專案檔位置可以自己選"),
    ("ui/app.py", "def choose_workspace", "選存放位置有 UI"),
    ("core/project.py", "def project_folder", "每個專案有自己的資料夾"),
    ("core/project.py", "def folder_name", "資料夾名稱取自逐字稿檔名"),
    ("ui/w_export.py", "change_location = pyqtSignal()",
     "存放位置的設定入口只有 Export 這一個"),
    ("ui/w_export.py", "def _sync_location",
     "Export 頁寫得出檔案會存到哪個資料夾"),
    ("ui/app.py", "def _project_folder", "選單開的是當前專案的資料夾"),
    ("tools/uitest_paths.py", "def test_project_folder",
     "有工具在守每案一個資料夾"),
    ("tools/uitest_paths.py", "SSO 登入狀態不跟著走", "憑證不跟著搬有驗"),
    ("ui/tab_urd.py", "查無此句", "未驗證的佐證講得清楚它不是證據"),
    ("tools/uitest_readability.py", "def audit_palette", "調色盤有回歸測試"),
    ("tools/uitest_editing.py", "def test_edit_box", "編輯框大小有回歸測試"),
    ("tools/uitest_analysis.py", "def test_progress", "進度條有回歸測試"),
    ("ui/widgets/priority_editor.py", "CUSTOM_ITEM", "下拉有明確的自訂入口"),
    ("ui/widgets/priority_editor.py", "self._combo.hidePopup()", "藏下拉之前先關清單（不然滑鼠 grab 會留下來）"),
    ("ui/tab_urd.py", "def _on_item_changed", "需求清單的完成日可以就地編輯"),
    ("ui/tab_urd.py", 'self._sub(lay, "Item", req.item, "item")', "需求的標題改得動"),
    ("ui/tab_urd.py", "evcheck.cited(items)", "佐證面板只列真的佐證"),
    ("core/evidence.py", "def cited", "把「是佐證」與「查不到」分開的唯一入口"),
    ("export/render.py", "def _md_evidence", "Markdown 只列真的佐證"),
    ("export/render.py", "def _html_evidence", "HTML 只列真的佐證"),
    ("export/render.py", "def _qevidence", "PDF 只列真的佐證"),
    ("export/docx_writer.py", "def _evidence", "DOCX 只列真的佐證"),
    ("tools/uitest_attachment.py", "def test_export_evidence", "匯出的佐證有回歸測試"),
    ("ui/tab_urd.py", "AI 標註 %s", "查無此句的行號只說「AI 標註了它」"),
    ("ui/tab_urd.py", "def _line_text", "把 AI 標註那一行的原文貼出來對照"),
    ("core/aspect.py", "def of_field", "面向由本地查表決定，不問 AI"),
    ("config/aspect_scheme.json", "\"key\": \"business\"", "面向詞彙表外置"),
    ("core/schema.py", "aspect: str = \"\"", "追問題目帶面向"),
    ("ai/prompts/p4_review.md", "{aspects}", "提示詞給得出面向清單"),
    ("ui/tab_analysis.py", "groups = [(sc.label(a.key, ui_lang), [i for i in shown if i.aspect == a.key])", "補齊清單可以依面向排列"),
    ("core/search.py", "def find", "全域尋找"),
    ("ui/w_find.py", "class FindDialog", "尋找對話框"),
    ("ui/tab_urd.py", "def open_find", "URD 分頁接上尋找（Ctrl+F）"),
    ("core/schema.py", "roles: List[str]", "Requirement 的角色欄位叫 roles"),
    ("core/schema.py", 'elif k == "actors":', "舊專案檔的 actors 仍然讀得回來"),
    ("tools/uitest_analysis.py", "def test_aspects", "面向分組有回歸測試"),
    ("tools/uitest_analysis.py", "def test_search", "全域尋找有回歸測試"),
    ("ui/widgets/common.py", "def set_help", "子項分數有說明 icon"),
    ("ui/tab_analysis.py", "SUBSCORE_HELP", "四個子項的說明文字"),
    ("ui/widgets/common.py", '"%d / 100" % v', "分數帶滿分"),
    ("tools/uitest_editing.py", "def test_evidence_grouping", "佐證分組有回歸測試"),
    ("tools/uitest_editing.py", "def test_source_bar", "左側色條有回歸測試"),
    ("tools/uitest_priority.py", "def audit_custom_entry", "自訂入口有回歸測試"),
    ("tools/uitest_cleanup.py", "def test_old_offset_would_miss",
     "用公司現場的座標證明舊的固定位移會落空"),
    ("ai/tgenie.py", "def _shoot", "刪除的每一步都留截圖"),
    ("main.py", "def _cleanup_shots", "--cleanup 會把截圖資料夾打開"),
    ("ai/tgenie.py", "點了 Delete 但選單沒有關掉", "確認鍵之前先驗證 Delete 真的點中"),
    ("core/mermaid.py", "def _split_chain", "支援 A --> B --> C 的鏈式連線"),
    ("core/mermaid.py", "def _split_statements", "支援分號分隔的敘述"),
    ("ui/widgets/flow_canvas.py", "def defer", "訊號延後送出，rebuild 不會刪掉還在處理事件的 item"),
    ("export/flow_image.py", "def png_sized", "圖片尺寸拿得到（PDF 才能按比例縮放）"),
    ("export/render.py", "QT_FLOW_W", "QTextDocument 的流程圖寬度上限"),
    ("export/pdf_writer.py", "flow_width=", "PDF 的流程圖寬度跟著紙張走"),
    ("tools/uitest_flow.py", "def test_link_mode", "連線模式的當機有回歸測試"),
    ("tools/uitest_editing.py", "def test_no_dead_buttons", "沒接線的按鈕會被抓出來"),
    ("ui/tab_urd.py", "def _toggle_confirm", "確認是可以退回的開關，不是單向提交"),
    ("ui/tab_urd.py", "def _edit_flow", "流程圖有編輯入口"),
    ("ui/tab_urd.py", "LIST_FIELDS", "需求細節的欄位可以就地編輯"),
    ("ui/tab_urd.py", "c.changed.connect(self._on_changed)", "需求細節的改動會傳出去"),
    ("core/schema.py", "def is_empty", "只有標題的補充不算空"),
    ("core/project.py", "def default_filename", "專案檔名帶日期與專案名稱"),
    ("core/project.py", "def unique_path", "自動命名撞名時不覆蓋舊檔"),
    ("ui/w_export.py", "def _open_data_folder", "Export 頁開得了存放資料的資料夾"),
    ("ui/w_processing.py", "def _open_runs", "Processing 頁開得了執行紀錄"),
    ("ai/engine.py", "def _gap_digest", "P4 拿得到缺口清單，不只是數量"),
    ("ai/prompts/p4_review.md", "{gap_list}", "提示詞用得到缺口清單"),
    ("ui/widgets/note_card.py", "title_edit", "人工補充有標題欄"),
    ("tools/uitest_flow.py", "def test_dialects", "AI 寫得出來的 Mermaid 方言有回歸測試"),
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

    # --- UI 縮放裁切（實測：縮放 1.3 時 QLineEdit 只剩 8px）---
    ("tools/uitest_scale.py", "def audit", "縮放裁切驗收工具"),
    ("tools/uitest_scale.py", "QFontDatabase", "字型庫為空時要失敗而不是假裝通過"),
    ("ui/w_upload.py", "scroll.setWidget(center)", "Upload 頁捲動區"),
    ("ui/w_export.py", "left_scroll.setWidget(left)", "Export 左欄捲動區"),
    ("ui/widgets/common.py", "class ElidedLabel", "過長文字截斷而非擠掉按鈕"),
    ("ui/app.py", "self.title = ElidedLabel", "TopBar 標題可截斷"),

    # --- Processing 的 ACTIVITY 雙層 ---
    ("ui/w_processing.py", "def _render_narrative", "進度層渲染"),
    ("ui/w_processing.py", "def _toggle_tech", "進度 / 技術細節切換"),
    ("ui/w_processing.py", "self._render_narrative()", "進度層有被呼叫"),
    ("core/settings.py", "show_tech_log", "技術細節偏好會記住"),

    # --- Teams 逐字稿 ---
    ("core/transcript.py", "_VTT_VOICE_RE", "Teams VTT 發言者標籤"),

    # --- 流程圖編輯器（M4）---
    # 這一組的重點全部圍繞「只有一份真相」：圖是 Mermaid 文字的視圖，
    # 不是第二份資料。漏掉任何一條，圖與文字就會開始各走各的。
    ("core/mermaid.py", "def parse", "Mermaid 解析"),
    ("core/mermaid.py", "def dumps", "序列化回 Mermaid"),
    ("core/mermaid.py", "_LAYOUT_PREFIX", "座標寫在 %% 註解裡隨字串走"),
    ("core/mermaid.py", "def strip_layout", "匯出時可去掉座標註解"),
    ("core/mermaid.py", "def auto_layout", "自動排版"),
    ("core/mermaid.py", "WRAP_RANKS", "長鏈折行"),
    ("core/mermaid.py", "back.add((u, v))", "回邊不參與分層（否則無限遞迴）"),
    ("ui/widgets/flow_canvas.py", "def render_flow_image", "匯出用的圖片渲染"),
    ("ui/widgets/flow_canvas.py", "def _bow_for", "連線會繞開中間的節點"),
    ("ui/widgets/flow_editor.py", "class FlowEditorDialog", "流程圖編輯器"),
    ("ui/widgets/flow_editor.py", "def _show_source", "原始碼逃生門"),
    ("ui/widgets/flow_editor.py", "self._parse_failed", "看不懂時保留原文"),
    ("ui/tab_urd.py", "def flow_preview", "卡片裡的唯讀流程圖"),
    ("ui/tab_urd.py", "def _edit_flow", "Edit 開流程圖編輯器"),
    ("export/flow_image.py", "def data_uri", "匯出用的 data URI"),
    ("export/render.py", "def _html_flow", "HTML 內嵌流程圖"),
    ("export/render.py", "def _qt_flow", "Qt 預覽與 PDF 的流程圖"),
    ("export/render.py", "mermaid.strip_layout", "Markdown 匯出是乾淨的 Mermaid"),
    ("export/docx_writer.py", "def _flow", "DOCX 內嵌流程圖"),
    ("tools/uitest_flow.py", "def test_roundtrip", "流程圖往返驗收"),
    ("core/mermaid.py", "def summarize", "圖的內容摘要（給 alt 用，本地算）"),
    ("core/mermaid.py", "def ensure_terminals", "流程圖一定要有起訖節點"),
    ("ai/engine.py", "def _normalize_flows", "起訖節點在本地補，不只靠提示詞"),
    ("ai/engine.py", "self._normalize_flows(doc)", "本地補真的有被呼叫"),
    ("ai/prompts/p3b_narrative.md", "一定要有起點與終點", "提示詞也要求起訖"),
    ("export/labels.py", "flow_source", "匯出的圖一併帶走原始碼"),
    ("ai/prompts/p3b_narrative.md", "畫得出機制", "流程圖的提示詞有講清楚要畫什麼"),

    # --- 參考附件（§11.5）---
    # 這一組的第一優先是個資：附件真正會出事的不是「讀不到檔案」（會拋錯），
    # 而是「讀到了但沒遮乾淨」—— 整欄姓名電話送進公司 Web AI，毫無錯誤訊息。
    ("core/pii.py", "HEADER_PII", "依欄位標題整欄遮罩"),
    ("core/pii.py", "def mask_rows", "表格遮罩"),
    ("core/pii.py", "class Masker", "遮罩狀態與還原對照"),
    ("core/attachment.py", "def parse_file", "附件解析"),
    ("core/attachment.py", "_MD_SEP", "Markdown 表格走表格遮罩"),
    ("core/attachment.py", "def _from_xlsx", "xlsx 不依賴 openpyxl"),
    ("core/attachment.py", "def _from_pptx", "pptx 不依賴 python-pptx"),
    ("core/attachment.py", "def _from_pdf", "PDF 解析"),
    ("core/schema.py", "class Source", "來源資料結構"),
    ("core/schema.py", "def resolve_source", "行號優先於 source_id"),
    ("core/schema.py", "def is_document_only", "只有文件佐證的判定"),
    ("core/schema.py", "def has_interview", "有沒有訪談決定產出強度"),
    ("core/evidence.py", "def verify_all", "多來源引文驗證"),
    ("core/evidence.py", "len(doc.lines) - 2", "跨行拆解的上界要留一行"),
    ("core/completeness.py", "unconfirmed", "文件佐證不計入 filled"),
    ("ai/prompts/p1_extract_doc.md", "這是一份文件，不是一場訪談", "附件專用提示詞"),
    # 那條規則 2026-09-15 搬進片段檔 —— 因為「現況記載」與「有人提出的需求」
    # 只差這一條，其餘（擷取項目、引文規則、JSON 形狀）完全相同。
    ("ai/prompts/rules/note_document.md", "一律留空陣列",
     "現況記載的文件不得產出痛點與需求"),
    ("ai/prompts/rules/wants_reqdoc.md", "照實擷取",
     "標成「有人提出的需求」的文件，痛點與期望要照實擷取"),

    ("ai/engine.py", "def load_rule", "提示詞片段讀得進來"),
    ("ai/engine.py", "att.kind == SRC_KIND_REQDOC",
     "只對現況記載的文件剝掉痛點與需求"),
    ("core/schema.py", 'SRC_KIND_REQDOC = "req_doc"',
     "需求文件是獨立的來源種類"),
    ("ui/w_upload.py", "def _set_ref_kind", "上傳時可以標參考資料的種類"),
    ("ui/w_upload.py", 'QPushButton(tr("加入逐字稿"))',
     "首頁第一顆按鈕是逐字稿，不是追問表"),
    ("ai/engine.py", "p1_extract_doc", "engine 走附件提示詞"),
    ("ai/engine.py", "DOC_FORBIDDEN", "文件不得產出痛點與需求（本地把關）"),
    ("ai/engine.py", "self._strip_doc_wants", "本地把關真的有被呼叫"),
    ("ai/engine.py", "evcheck.verify_all", "engine 改用多來源驗證"),
    ("ai/engine.py", "SRC_KIND_DOCUMENT", "engine 記錄來源種類"),
    ("ui/w_upload.py", "def _pick_refs", "Upload 頁可加參考資料"),
    ("ui/w_upload.py", "產生 URD 草稿", "沒有逐字稿時按鈕會改字"),
    ("ui/theme.py", "EVIDENCE_KIND_COLORS", "佐證來源的第三種顏色"),
    ("ui/tab_urd.py", "未經訪談確認", "只有文件佐證的欄位有標示"),
    ("export/render.py", "def _unconfirmed_mark", "匯出標示未經訪談確認"),
    ("export/render.py", "def outline_gaps", "訪談大綱的缺口本地計算"),
    ("export/docx_writer.py", "def write_qa_sheet", "缺口清單是獨立產出"),
    ("export/labels.py", "qa_no_interview",
     "沒有訪談時追問表開宗明義講清楚"),
    ("ui/w_export.py", "write_qa_sheet", "兩個入口共用同一份追問表"),
    ("ui/w_export.py", "真正可以帶去用的是", "Export 頁會講清楚主產物是哪一份"),
    ("core/schema.py", "if not self.sources else SRC_KIND_DOCUMENT",
     "來源對不到時往「需要確認」靠，不是往 interview 靠"),
    ("export/render.py", "def _who", "文件佐證署名寫來源檔名"),
    ("tools/uitest_attachment.py", "不再出現在輸出裡", "遮罩用反向驗證"),
    ("ai/engine.py", "＋ 參考資料 %d 份", "執行畫面的進度層看得到附件"),

    # --- 品質評分的可信度分層（Coverage 本地化 / 分數可追溯）---
    # 這幾條守的是同一件事：畫面上不能讓「本地算的」與「AI 評的」看起來一樣。
    ("core/schema.py", "LOCAL_SUBSCORES", "本地計算的子項有明確清單"),
    ("core/completeness.py", "def local_coverage", "Coverage 改由本地決定性計算"),
    ("ai/engine.py", "_LOCAL_SCORERS", "engine 一律覆寫 AI 給的本地子項"),
    ("ai/engine.py", "def _norm_subscore", "target_subscore 有本地收斂"),
    ("ai/engine.py", "沒有給出對應的改善建議", "低分沒人解釋時會 log warn"),
    ("ai/engine.py", "def _clip", "digest 截斷會留下痕跡"),
    ("ai/engine.py", "def _fit_digest", "評分摘要放得下送全文，放不下平均縮短"),
    ("ai/engine.py", "def _share_budget", "評分的字數預算依實際內容分配"),
    ("ai/prompts/p4_review.md", "…（未完）", "評分提示詞說明「未完」不等於沒寫"),
    ("ai/engine.py", "[doc-only]", "Review 看得到哪些欄位只有文件佐證"),
    ("ai/engine.py", "iv_facts", "Review 分得出訪談事實與文件事實"),
    ("ai/engine.py", "question_quota", "追問題數由缺口數決定"),
    ("ai/prompts/p4_review.md", "不要回傳 `coverage`", "提示詞明講 coverage 由本地算"),
    ("ai/prompts/p4_review.md", "target_subscore", "建議必須說明解釋哪一項扣分"),
    ("ai/prompts/p4_review.md", "完全不計分", "doc-only 不計入訪談品質"),
    ("core/schema.py", "target_subscore", "Suggestion 帶得動子項"),
    ("ui/widgets/common.py", "def set_meta", "MiniBar 講得出這個數字是誰算的"),
    ("ui/tab_analysis.py", "return tr(\"本地計算\")", "本地子項在畫面上標明"),
    ("ui/tab_analysis.py", "self.show_checklist(sub=k)", "分數與補齊清單是雙向的（待補 N 項點了就篩）"),
    ("ui/tab_analysis.py", "self._items = cl.build(doc)", "畫面上的補齊清單與匯出的追問表同一份資料（含必問缺口與 Q-ID）"),
    ("ui/tab_analysis.py", "本次沒有訪談逐字稿", "沒有訪談時不給訪談品質分數"),
    ("ui/tab_analysis.py", "追問表 · NEXT INTERVIEW", "畫面與匯出用同一個名字"),
    ("tools/uitest_analysis.py", "def test_screen_equals_export",
     "有工具在守畫面與匯出的一致性"),
    ("docs/公司環境驗收清單.md", "同一份逐字稿跑第二次",
     "進公司要驗的項目有寫成可勾選的清單"),
    ("ui/app.py", "self.tab_urd if doc.has_interview() else self.tab_analysis",
     "沒有訪談時落在訪談大綱那一頁"),
    ("ui/app.py", "if not self._load_project():", "跑完自動進工作台（載入失敗才留在 Processing）"),
    ("ai/engine.py", "張流程圖解析不了", "流程圖解析失敗會 log warn，不會靜默退回原始碼"),

    # --- 內文可讀性（行距 / 行寬 / 框線噪音）---
    # 這一組守的是同一種失敗：**版面照樣畫得出來，只是沒有人讀得下去。**
    # 使用者實際回報「三窗格讓中間的 URD 不易閱讀」，量下來根因有兩個 ——
    # 行距 token 從來沒被畫出來（QSS 沒有 line-height），以及中欄無條件
    # 吃掉所有剩餘寬度（1897px 視窗上一行 80 個全形字）。
    ("ui/widgets/common.py", "def rich_body", "內文走 rich text 才有真行距"),
    ("ui/widgets/common.py", "line-height:%d%%; font-size:%dpx",
     "行距真的寫進 rich text 而不是 QSS"),
    ("ui/theme.py", "_BASE_FONT_READ", "閱讀字級與 UI chrome 字級分開"),
    ("ui/theme.py", "READ_MAX_WIDE", "行寬上限有窄／寬兩組"),
    ("ui/theme.py", "FS_READ = sp(_BASE_FONT_READ)", "閱讀字級會跟著縮放重算"),
    ("ui/theme.py", "BORDER_DOCUMENT", "卡片外框的語意色收回 theme"),
    ("ui/widgets/common.py", "def reading_column", "置中閱讀欄是共用元件"),
    ("ui/widgets/common.py", "outer.addWidget(column, 100)",
     "內容欄吃滿寬度到 maximumWidth 為止，剩下的由兩側平分"),
    ("ui/tab_urd.py", "reading_column(self.read_cap(), margin=0", "URD 內容欄有行寬上限"),
    ("ui/tab_urd.py", "def paper_cap", "紙的寬度與文字的行寬上限分開"),
    ("ui/tab_urd.py", 'QWidget#Paper { background:%s', "閱讀欄是一張白紙"),
    ("ui/tab_urd.py", "COL_W = ((0, 86)", "需求清單與其他章節同寬，固定欄跟著收窄"),
    ("ui/tab_urd.py", "full[4] = max(full[4], self._source_w())", "SOURCE 欄寬照來源 pill 實際寬度量，不寫死"),
    ("tools/uitest_scale.py", "def audit_source_pills", "SOURCE 欄的來源 pill 不被裁掉（各縮放級距）"),
    ("ui/widgets/common.py", "class ClampedLabel", "限制行數的標籤"),
    ("ui/widgets/common.py", "def budget", "行高用 QLabel 自己當量尺"),
    ("ui/tab_urd.py", "TITLE_LINES", "需求清單只顯示標題一行 ＋ 摘要兩行"),
    ("ui/tab_urd.py", "def _apply_row_heights", "列高在顯示之後重算"),
    ("ui/tab_urd.py", "overhead = (self.tb.rowHeight(row) - cw.height())",
     "列高要加回 QSS item padding 縮掉的高度"),
    ("ui/tab_analysis.py", "reading_column(T.ANALYSIS_MAX)",
     "Analysis 也有行寬上限（沒有訪談時它才是主產出）"),
    ("ui/tab_urd.py", "色條顯示的是「來源」", "每張卡片都有色條，顏色代表來源"),
    ("ui/tab_urd.py", "def set_evidence_visible", "佐證面板可收合"),
    ("ui/tab_urd.py", "def _focus_evidence", "面板收起來時仍記住最後選取的佐證"),
    ("core/settings.py", "evidence_collapsed", "佐證面板收合是個人偏好"),
    ("tools/uitest_readability.py", "def test_leading", "有工具在守行距真的存在"),
    ("tools/uitest_readability.py", "MAX_CHARS", "有工具在守行寬上限"),
    ("tools/uitest_readability.py", "內文被裁掉", "有工具在守內文沒被自己的高度裁掉"),

    # --- 可選取的內文不能吃掉點擊 ---
    # 使用者回報：點卡片空白處會跳出佐證，點到文字就沒反應。根因是
    # TextSelectableByMouse 的 QLabel 會接受滑鼠事件並停止冒泡 ——
    # 而文字正是使用者會點的地方。同樣不拋錯。
    ("ui/widgets/common.py", "def forward_text_clicks", "可選取的內文也點得到卡片"),
    ("ui/widgets/common.py", "CLICK_SLOP", "拖曳選字不算點擊"),
    ("ui/tab_urd.py", "forward_text_clicks(self, lambda: self.focused.emit(self.fld.evidence))",
     "欄位卡片的內文點得到"),
    ("ui/tab_urd.py", "forward_text_clicks(f, lambda r=ev.line_ref",
     "佐證引文點得到（它也是可選取的）"),
    ("tools/uitest_readability.py", "def audit_clicks", "有工具在守內文點得到"),
    ("tools/uitest_readability.py", "拖曳選字誤觸發", "反面也驗：選字不可以觸發"),

    # --- 版面帳：垂直 chrome 才是稀缺資源 ---
    # 三條堆疊的 chrome（標題列 / 分頁列 / 統計列）合計 200px，在 1280x800
    # 上是整整 25% 的高度。併成兩條之後剩 122px。
    ("ui/app.py", "setCornerWidget(self.tab_urd.summary", "統計條掛在分頁列右側"),
    ("ui/app.py", "def _fit_tab_corner", "分頁列的寬度預算"),
    ("ui/app.py", "tabs.installEventFilter(self)", "監看分頁列自己的 resize/show"),
    ("ui/app.py", "lay.addWidget(self.title, 1)",
     "TopBar 標題拿得到寬度（旁邊再放 stretch 會被截成空字串）"),
    ("ui/tab_urd.py", "def full_width", "統計條算得出完整寬度，不看目前藏了什麼"),
    ("ui/tab_urd.py", "def set_compact", "分頁列擠不下時先丟三個來源計數"),
    ("ui/tab_urd.py", "def set_outline_visible", "章節清單可收合"),
    ("ui/tab_urd.py", "def _pager", "章節標題上方有上一節／下一節"),
    ("core/settings.py", "outline_collapsed", "章節清單收合是個人偏好"),
    ("tools/uitest_scale.py", "def audit_tabrow", "有工具在守分頁列裝得下"),
    ("tools/uitest_scale.py", "壓縮之後沒有變窄",
     "直接演練 set_compact，不讓它變成從沒跑過的程式碼"),

    # --- 換章節時版面不可以位移 ---
    # 使用者按「下一節」發現 URD 的左上角換了位置。三個來源都不會拋錯：
    # 外欄寬度依章節切換（170px）、捲軸出現／消失（5px）、
    # 不換行的 QLabel 撐爆卡片最小寬度逼出水平捲軸。
    ("ui/tab_urd.py", "T.PAPER_MAX, spacing=T.S4", "紙的寬度不依章節切換"),
    ("ui/theme.py", "_BASE_PAPER_MAX", "紙的寬度與文字的行寬分開"),
    ("ui/tab_urd.py", "def _narrow", "章節標題與內容走固定寬度的內欄"),
    ("ui/tab_urd.py", "Qt.ScrollBarAlwaysOn", "捲軸永遠佔位，置中的欄不會左右位移"),
    ("ui/theme.py", "QScrollBar:vertical:disabled", "用不到的捲軸畫成透明但保留槽寬"),
    ("ui/tab_urd.py", "head.setContentsMargins(0, 0, 0, 0)",
     "章節標題清掉 Qt layout 預設的 9px 邊距"),
    ("ui/tab_urd.py", "title.setWordWrap(True)",
     "需求標題換行，不把卡片的最小寬度撐爆"),
    ("tools/uitest_readability.py", "def audit_alignment", "有工具在守換章節不位移"),
    ("tools/uitest_readability.py", "沒有切齊", "分頁器／章節標題／卡片三者要切齊"),
    ("ui/theme.py", "_BASE_EVIDENCE_W_MAX", "佐證面板有寬度區間，不是固定值"),
    ("ui/tab_urd.py", "def _fit_side_panels",
     "寬螢幕多出來的寬度給佐證面板，不是全部變成灰底"),
    ("ui/theme.py", "_BASE_READ_MAX_ROOMY", "收起側欄之後放寬的行寬上限"),
    ("ui/tab_urd.py", "def read_cap", "行寬上限隨側欄收合而變"),
    ("ui/tab_urd.py", "self.outline.isHidden()",
     "問的是 widget 自己有沒有被 hide，不是 isVisible（會被祖先影響）"),
    ("tools/uitest_readability.py", "收起側欄之後行寬沒有變寬",
     "有工具在驗收合真的會變寬"),

    # --- 表格儲存格裡的可編輯控制項 ---
    # 使用者回報：點 Priority 之後「跑版、不能選下拉選單」。三個原因疊在
    # 一起，每一個都不會拋錯 —— 下拉比容器寬（箭頭被裁）、箭頭太小點不準、
    # 清單彈出時 editingFinished 把編輯器收掉。
    ("ui/widgets/priority_editor.py", "cb.setMinimumWidth(T.sp(76))",
     "下拉不再比它的容器寬（箭頭會被裁掉）"),
    ("ui/widgets/priority_editor.py", "self._combo.showPopup()",
     "點一下就把清單打開，不用再瞄準箭頭"),
    ("ui/widgets/priority_editor.py", "not self._combo.view().isVisible()",
     "清單彈出時不可以 commit（清單是另一個視窗，會讓 lineEdit 失焦）"),
    ("ui/widgets/priority_editor.py", "def eventFilter", "Esc 取消編輯退回 pill"),
    ("tools/uitest_priority.py", "def check_geometry", "有工具在守下拉沒被裁掉"),
    ("tools/uitest_priority.py", "點一下沒有把清單打開",
     "有工具在守一次點擊就看得到選項"),
    ("tools/uitest_priority.py", "清單彈出時被 editingFinished 收掉",
     "有工具在守清單不會閃一下就不見"),

    # --- 交接文件的單一權威來源 ---
    ("CLAUDE.md", "可用性 > UI/UX > 功能完整性", "repo 內的代理入口"),
    ("CLAUDE.md", "已實作，未驗證", "驗收用語紀律"),
    ("AI_CONTEXT_URD_Studio.md", "進公司環境的第一次執行順序", "首次執行順序已記錄"),
    ("AI_CONTEXT_URD_Studio.md", "未遮罩的個資就已經送出去了", "PII 寫成合規曝險而非缺功能"),

    # --- 產品定位與輸入邊界（§11）---
    # 這幾條驗的是「界線有沒有寫下來」。加輸入／加功能的代理最可能踩壞的
    # 就是這條界線，而踩壞了不會有任何錯誤訊息 —— 只會慢慢長成一個系統。
    ("CLAUDE.md", "一份 URD = 一次執行 = 一組自足的證據集", "輸入邊界寫進代理入口"),
    ("AI_CONTEXT_URD_Studio.md", "13. **一份 URD = 一次執行 = 一組自足的證據集。**", "鐵則 13"),
    ("AI_CONTEXT_URD_Studio.md", "## 11. 產品定位與輸入邊界", "定位章節存在"),
    ("AI_CONTEXT_URD_Studio.md", "變弱但講清楚，是誠實的降級", "評估新輸入的唯一準則"),
    ("AI_CONTEXT_URD_Studio.md", "附件是 evidence 來源，不是 prompt context", "附件的正確接法"),
    ("AI_CONTEXT_URD_Studio.md", "URD 草稿 ＋ 訪談大綱", "無訪談時產出必須降級"),
    ("AI_CONTEXT_URD_Studio.md", "即時錄音（會中）", "即時錄音已決定不做"),

    # --- Intake Form（War Room Team 送 IT 之前的初步需求單）---
    # 跟附件（§11.5）同一個原則：獨立文件類型，不塞進 URDDocument，
    # 只靠既有的 Source(kind=document) 機制標「未經訪談確認」，見 core/intake.py。
    ("core/intake.py", "class IntakeForm", "Intake Form 是獨立的資料結構"),
    ("core/intake.py", "def build_urd_seed", "Intake Form -> URD 的單向橋樑"),
    ("core/intake.py", "SRC_KIND_DOCUMENT", "橋樑複用附件的未經訪談確認機制"),
    ("core/intake.py", "不自動長成需求", "Intake Form 不得產出 Requirement"),
    ("core/project.py", "def safe_filename", "檔名安全化公開給 Intake Form 共用"),
    ("config/intake_scope.json", "All TSMC (Global)", "Scope 詞彙表外置"),
    ("config/intake_pain_point.json", "Unintegrated System", "Pain-Point 詞彙表外置"),
    ("ui/w_intake.py", "class IntakeFormPage", "Intake Form 頁面"),
    ("ui/w_intake.py", "switch_to_urd", "任務導向切換，不是身分閘門"),
    ("ui/w_upload.py", "switch_to_intake", "Upload 頁對稱的切換入口"),
    # 只驗旗標與說明還在，**不驗它的值**：改成 True 把入口放回來是刻意的
    # 產品決定，不是回歸；真正要守的是「不要有人把這段連同理由一起刪掉，
    # 讓後人搞不清楚入口為什麼不見了」。
    ("ui/w_upload.py", "SHOW_INTAKE_ENTRY", "Intake Form 入口用旗標控制：藏入口，不刪功能"),

    # --- URD 表格欄位可以增減列（2026-09-04 公司驗收回報）---
    ("ui/tab_urd.py", "def _table_editor", "表格欄位在編輯模式下有新增/刪除列"),
    ("ui/tab_urd.py", "def _fit_table_height", "列數變了會重算表格高度，新列不會被切在畫面外"),
    ("ui/tab_urd.py", "def _sync_table", "增減列與逐格編輯共用同一條寫回路徑"),
    ("ui/tab_urd.py", "def _selected_row", "刪除列看的是實際選取，不是 currentRow() 的舊值"),
    ("tools/uitest_editing.py", "def test_table_rows", "有工具在守表格增減列，含負向控制"),

    # --- AI Analysis 的 ⓘ 改成可點擊（2026-09-04，同一件事回報兩次）---
    ("ui/widgets/common.py", "def _toggle_help", "ⓘ 點一下就地展開說明，不只靠 hover"),
    ("ui/widgets/common.py", "self.info = InlineInfo(self.lb)", "分數子項的 ⓘ 與其他頁同一個元件（點了開小視窗）"),
    ("ui/widgets/common.py", "PointingHandCursor", "ⓘ 的游標是「可以點」，不是問號"),

    # --- 介面與四種匯出用同一套中文字型（2026-09-04 使用者指定）---
    # 順序有意義：使用者的機器裝了 Noto Sans TC，Noto 排前面時介面就會用
    # Noto 而 PDF/DOCX 用正黑體，一眼看得出兩邊不一樣。
    # --- 表格編輯器蓋滿整格 / Appendix 三欄都有說明 / 待複核清單按得到（2026-09-04）---
    ("ui/tab_urd.py", "class CellEditDelegate", "儲存格編輯器蓋滿整格，底下的字不會露出來"),
    ("ui/w_export.py", "def _show_pending", "待複核清單是按得到的，不是只放 tooltip"),
    ("ui/w_export.py", "只算這", "「只算這 N 項」寫在看得到的文字裡"),
    ("ui/app.py", "build %s", "版本戳記在視窗標題上看得到（開舊檔那條路徑也看得到）"),

    ("ui/theme.py", "FONT_UI = '\"Microsoft JhengHei\", \"Noto Sans TC\"", "介面以微軟正黑體為第一順位（2026-10-20；Noto 在 GDI 上像細明體）"),
    ("export/render.py", "\"Noto Sans TC\",\"Microsoft JhengHei\"", "HTML 匯出同一套順序"),
    ("export/pdf_writer.py", "Microsoft JhengHei", "PDF 同一套順序"),

    # --- Appendix 三欄：提示詞有說明 + 全空時留訊號（2026-09-04）---

    # --- 表格編輯的可視性 + Export 複核數字可判讀（2026-09-04）---
    ("ui/tab_urd.py", "def _size_columns", "表格欄寬依內容給，而且拖得動（不是 Stretch 鎖死）"),
    ("ui/tab_urd.py", "it.setToolTip(val)", "欄位窄時被截掉的全文放 tooltip"),
    ("core/completeness.py", "pending: List[str]", "複核統計說得出還沒確認的是哪幾項"),
    ("ui/w_export.py", "st.pending", "Export 頁把待確認項目列進 tooltip"),
    ("ui/app.py", "self.tab_export.refresh_confirmation()", "文件一改，Export 的複核數字即時更新"),
    ("tools/uitest_editing.py", "def test_table_geometry", "有工具在守表格欄寬與編輯框餘裕"),
    ("tools/uitest_editing.py", "def test_confirm_stats_are_navigable", "有工具在守複核數字說得出是哪幾項且會即時更新"),
    ("ui/app.py", "PAGE_INTAKE", "主視窗接上 Intake Form 頁"),
    ("ui/app.py", "def _start_urd_from_intake", "橋樑接到 UI"),
    ("export/intake_render.py", "def to_markdown", "Intake Form 匯出"),

    # --- Intake Form 第二輪：Others 自填 / KPI 三點字數限制 / Wish Date 四欄 ---
    ("core/intake.py", "BACKGROUND_BULLET_LIMIT", "Background 字數建議值集中管理"),
    ("core/intake.py", "KPI_POINT_LIMIT", "KPI 字數建議值集中管理"),
    ("core/intake.py", "KPI_POINT_COUNT", "KPI 固定三格，不是清單"),
    ("core/intake.py", "wish_priority", "Wish Date 拆成四個具體問題"),
    ("core/intake.py", "approving_manager", "Wish Date 問得到核准主管"),
    ("ui/w_intake.py", "OTHERS", "Scope / Pain-Point 都有 Others 自填"),
    ("ui/w_intake.py", "def _build_choice_section", "Others 打勾才出現自填欄"),
    ("ui/w_intake.py", "def _update_background_hint", "Background 有即時字數提示"),
    ("ui/w_intake.py", "def _update_counter", "KPI 每點都有即時字數提示"),

    # --- UI/UX review 修復（2026-09-03）---
    ("core/completeness.py", "class ConfirmStat", "確認度守門只看真正需要複核的內容"),
    ("core/completeness.py", "def confirmation_needed_stats", "確認度統計函式"),
    ("ui/w_export.py", "def refresh_confirmation", "Export 頁顯示確認度"),
    ("ui/w_export.py", "confirmation_needed_stats", "Export 匯出前重新算一次確認度"),
    ("ui/app.py", "QApplication.alert", "Terms 關卡不是焦點視窗時會閃工作列"),
    ("ui/tab_urd.py", "def _goto_requirement", "雙擊需求會捲到那一條，不是捲到最上面"),
    ("ui/tab_urd.py", "def _build_pager", "RequirementDetailCard 有上一筆/下一筆"),
    ("ui/tab_urd.py", "jump_requested", "需求分頁器接得到跳轉"),
    ("ui/tab_urd.py", "QFrame#Card:hover", "點欄位卡片看佐證有 hover 提示"),
    ("ui/widgets/common.py", "FS_XS（11px）升到 FS_SM（13px）", "Pill 徽章字級升級"),

    # --- 出貨體積與磁碟佔用（2026-09-03）---
    ("URD_Studio.spec", "_UNUSED_QT_BINDINGS", "沒用到的 Qt 綁定被排除"),
    ("URD_Studio.spec", "_DROP_DLLS", "沒用到的 Qt DLL 被過濾掉"),
    ("URD_Studio.spec", "KEEP_GRAPHICS_FALLBACK", "圖形後備方案有獨立開關"),
    ("URD_Studio.spec", "def _drop_binary", "DLL 過濾器存在"),
    ("URD_Studio.spec", "_KEEP_QT_LOCALES", "Qt 語系檔只留需要的"),
    ("core/project.py", "def prune_runs", "執行紀錄有保留上限"),
    ("core/project.py", "_RUN_DIR_RE", "只刪自己建立的執行紀錄目錄"),
    ("core/project.py", "def settings_runs_keep", "保留筆數只有一個讀取入口"),
    ("core/settings.py", "runs_keep", "保留筆數可由設定調整"),
    ("ai/engine.py", "settings_runs_keep", "執行時會講出保留上限，不靜默刪除"),
    ("tools/uitest_cleanup.py", "def test_prune_runs", "保留上限有回歸測試"),

    # --- 打包前語言/參考資料稽核回報的三項（2026-09-04）---
    ("core/i18n.py", "_has_real_translations", "語言選單只列真的有翻譯的語言，空骨架檔不算"),
    ("ui/tab_urd.py", "self.doc.is_document_only(req.evidence)", "需求卡片也標未經訪談確認，不是只有欄位卡片"),
    ("export/render.py", "def footer_text", "匯出頁尾的語言誠實聲明，四種格式共用同一個函式"),
    ("tools/uitest_attachment.py", "def test_requirement_doc_only_pill", "有工具在守需求卡片的未經訪談確認標記"),

    # --- 公司驗收回報的六項（2026-09-04）---
    ("ui/tab_urd.py", 'Pill("Unverified"', "查無此句標籤改成跟 Extracted/Inferred 同風格的短詞，則數留在 tooltip"),
    ("core/project.py", "def readable_stem", "匯出檔名跟 .urdproj 共用同一套易讀命名規則"),
    ("ui/w_export.py", "readable_stem", "匯出檔名不再用內部識別碼"),
    ("ui/tab_urd.py", "mapTo(self.editor_holder", "跳到需求時捲軸對齊卡片頂端，不是最小捲動"),
    ("ui/app.py", "self.resize(1440, 900)", "視窗預設尺寸不隨 UI 縮放變化"),
    ("ui/theme.py", "def app_font", "app 字型用 setFamilies() 帶完整候選清單，不是只取第一個"),
    ("ui/widgets/common.py", "lb.setTextInteractionFlags(Qt.LinksAccessibleByMouse)", "行內 ⓘ 是可以點的連結（游標變手形）"),
    ("ui/w_processing.py", "rail.setWidget(rail_content)", "Processing 步驟列表包捲動區，視窗不再靠自動變大避免壓扁"),
    ("tools/uitest_editing.py", "def test_requirement_scroll_alignment", "有工具在守需求跳轉的捲動對齊"),
    ("tools/uitest_scale.py", "def audit_window_default_size", "有工具在守視窗尺寸不隨縮放變化"),
    ("tools/uitest_scale.py", "def audit_app_font_families", "有工具在守 app 字型候選清單完整"),

    # --- URD -> Intake Form **本地投影**：2026-09-04 移除，且不要加回來 ---
    # 那條路是「URD 分析完 -> 本地映射 URD 欄位 -> Intake Form」，`scope`
    # （組織/地理範圍）沒有任何 URD 欄位對應得上，所以填不滿。
    #
    # 2026-09-18 的 P6 走的是**另一條路**（逐字稿 -> Intake Form），
    # 資訊本來就在逐字稿裡。兩條不可以並存：同一份 Intake Form 有兩個來源
    # 的話，使用者無從判斷該信哪一份（§11.6a 對「訪談大綱兩個入口」的教訓）。
    # 這條標記守的是「墓碑註解還在」，不是功能還在。
    ("core/intake.py", "仍然不要把「從 URD 本地投影」那條路加回來",
     "URD->Intake 本地投影的移除有留下記錄，不是悄悄消失"),

    # --- 證據集自足性（2026-09-09，Round 2 的地基）---
    # 守的是鐵則 13 的後半句：「一份 URD ＝ 一次執行 ＝ **一組自足的證據集**」。
    # 在這一批之前，`.urdproj` 只存得下一份逐字稿，附件的正典文字根本沒有
    # 寫進去 —— 存檔再開啟之後 `D1-0042` 就對不回原文了。而且
    # `TranscriptDoc.from_dict()` 漏讀 kind / source_id，多來源時佐證會靜默
    # 掛到別的來源上。兩件事都不拋錯。
    ("core/project.py", "others: List[TranscriptDoc]", "專案檔存得下附件與其他來源的正典文字"),
    ("core/project.py", "def docs", "取全部來源有唯一的入口，不必各自去摸 transcript/others"),
    ("core/transcript.py", 'kind=d.get("kind", "") or "interview"', "from_dict 讀得回 kind"),
    ("core/transcript.py", 'source_id=d.get("source_id", "") or "T1"', "from_dict 讀得回 source_id"),
    ("ai/engine.py", "others=(list(self.transcripts[1:]) + list(self.qa_docs)",
     "pipeline 把附件、追問表與第二份以後的逐字稿一起存檔"),
    ("ui/tab_urd.py", "def as_docs", "來源正典文字在入口收斂型別，傳錯不會安靜失效"),
    ("ui/app.py", "self.project.docs()", "工作台拿到的是全部來源，不是只有逐字稿"),
    ("tools/uitest_sources.py", "def test_engine_persists_sources",
     "有工具在守證據集的自足性"),
    ("tools/uitest_sources.py", "def test_negative_control",
     "自足性檢查本身做過負向控制"),

    # --- 多份逐字稿與訪談輪次（2026-09-09，Round 2）---
    # 第二輪訪談不是「在既有 URD 上增補」，是**用更大的證據集重跑一次**。
    # 所以要做的只有兩件事：收得下多份逐字稿，以及記得住每一份是第幾輪。
    # 輪次刻意只是標籤 —— 它一旦參與任何判定，`n/n Sections Filled`
    # 就會變成一個沒有人算得出來的數字（§11.6）。
    ("core/transcript.py", "def assign_source", "逐字稿掛來源代號並重編行號"),
    ("core/transcript.py", '"%s-%04d" % (sid, i)',
     "每一份來源的行號都帶前綴，沒有例外"),
    ("core/transcript.py", "容錯：裸行號按編號對",
     "舊的裸行號還查得回去（舊專案檔與模型回舊格式）"),
    ("core/schema.py", "round_no: int = 1", "來源記得住是第幾輪訪談"),
    ("ai/engine.py", "def all_chunks", "Extract 吃得下多份逐字稿"),
    ("ai/engine.py", "def _terms_sample", "詞表樣本的額度分給每一份逐字稿"),
    ("ai/engine.py", "def _apply_glossary", "校正紀錄寫回它自己那一份逐字稿"),
    ("ai/engine.py", "來源代號由這裡權威指派", "第二輪不會沿用預設的 T1 而撞號"),
    ("ui/w_upload.py", "def _pick_transcripts", "Upload 頁加得了第二份逐字稿"),
    ("ui/w_upload.py", "def _rebuild_transcript_rows", "逐字稿是一份清單，不是單一列"),
    ("ui/w_upload.py", "第 %d 輪", "輪次在畫面上看得見、改得動"),
    ("tools/uitest_sources.py", "def test_multi_transcript_pipeline",
     "有工具在守多份逐字稿的來源分流"),
    ("tools/uitest_sources.py", "def test_round_is_label_only",
     "有工具在守「輪次不影響任何判定」"),

    # --- 追問表：Round 2 的閉環（2026-09-09）---
    # 以前的訪談大綱是一條死路：AI 列出「必問 12 項」，使用者帶去問完，
    # 回來的答案沒有任何機制接得回去。編號 ＋ 可回填的表格把它變成閉環，
    # 而且整條路徑是本地的：表格是我們印的、編號是我們算的（鐵則 6）。
    ("export/render.py", "def outline_questions", "大綱的每一題有穩定編號"),
    ("export/render.py", "def qa_sheet_groups", "追問表的題目只有一份"),
    ("export/labels.py", "qa_known",
     "收掉大綱之後，它獨有的內容搬進追問表"),
    ("core/qa.py", "def parse_file", "填好的追問表讀得回來"),
    ("core/qa.py", "def closure", "「上一輪問幾題、這一輪回幾題」本地算"),
    ("core/qa.py", "沒有答案的題目不進來", "空白題目不會變成 AI 可擷取的事實"),
    ("core/schema.py", 'SRC_KIND_QA = "qa"', "追問表是獨立的來源種類"),
    ("core/schema.py", "def kind_label", "三種來源在畫面與匯出看得出差別"),
    ("ai/engine.py", "qa_docs", "pipeline 吃得下回填的追問表"),
    ("ui/w_upload.py", "def _add_qa", "Upload 頁加得了追問表"),
    ("ui/w_upload.py", "這份追問表裡沒有任何答案", "空白的追問表會被擋下並說明原因"),
    ("ui/w_export.py", "追問表.docx", "Export 頁匯得出追問表"),
    ("tools/uitest_sources.py", "def test_qa_pipeline_round2",
     "有工具在守 Round 2 的完整流程"),
    ("tools/uitest_sources.py", "def test_qa_is_interview_grade",
     "有工具在守「追問表算訪談級佐證」"),

    # --- 英文介面的完整性（2026-09-17 回報的六項）---
    ("ui/widgets/priority_editor.py", "self._combo.setCurrentText(self._shown(self._label))",
     "編輯優先級時輸入框與清單同語言"),
    ("ui/widgets/priority_editor.py", "CUSTOM_ROLE",
     "「自訂…」用 itemData 辨識，不比對顯示文字"),
    ("tools/uitest_priority.py", "def audit_edit_language",
     "有工具在守「同一顆控制項不會講兩種語言」"),
    ("ui/w_processing.py", 'tr(d)', "PIPELINE 的步驟說明跟著介面語系"),
    ("ai/engine.py", "from core.i18n import tr as ui_text",
     "步驟結語跟著介面語系"),
    ("ui/tab_urd.py", "tr(self.spec.hint)", "欄位說明跟著介面語系"),
    ("ui/tab_urd.py", "tr(spec.subtitle)", "章節副標跟著介面語系"),
    ("ui/tab_analysis.py", "tr(SUBSCORE_HELP.get(key, desc))",
     "評分子項的 ⓘ 跟著介面語系"),
    ("core/aspect.py", "def hint", "面向說明有英文版"),
    ("config/aspect_scheme.json", "hint_en", "面向說明的英文真的填了"),
    ("tools/i18n_scan.py", "def data_keys",
     "掃得到「存在資料結構裡、顯示時才翻譯」的字串"),
    ("tools/i18n_scan.py", '"ui_text"', "掃得到 engine 的 ui_text"),
    ("tools/testrun.py", "i18n_scan", "翻譯覆蓋率進了標準驗收"),
    ("ui/w_upload.py", 'self.btn_add_qa.setObjectName("Pill")',
     "Upload 同一列的兩顆按鈕同形狀"),
    ("tools/uitest_editing.py", "def test_button_rows_line_up",
     "有工具在守「同一列的次要按鈕等高」"),
    ("tools/uitest_editing.py", "app.setStyleSheet(_theme.qss())",
     "驗收工具跟 main.py 一樣套用全域樣式（否則量到的是不存在的畫面）"),
    ("ui/w_export.py", "def _refresh_preview_tag",
     "預覽標題列講得出現在看的是哪一版"),
    # 這兩條以前挑的是整句文案，而文案 2026-09-18 被精簡過一次就失配了
    # （CLAUDE.md 早就寫過「不要挑會被改寫的註解或訊息文字」，這兩條就是
    # 反例）。改挑**結構**：函式名與變數名不會因為文案改寫而消失，
    # 而它們守的其實是「這個資訊有沒有出現在畫面上」這件事。
    ("ui/w_export.py", '選「原文」', "翻譯之後畫面上寫得出怎麼切回原文"),
    ("ui/w_export.py", "def _lang_name", "語言下拉印名稱不印語言代碼"),
    ("ui/w_export.py", "self.lb_scope = lang_row.info",
     "按下翻譯之前就講清楚範圍"),
    ("ui/w_export.py", "更新%s翻譯（%d 段待補）",
     "已翻過時按鈕講得出「為什麼還要再按」"),

    # --- 2026-09-17 審視英文版真實輸出後修的六項 ---
    ("core/translate.py", "def off_language",
     "產生路徑也檢查內容有沒有照輸出語言寫"),
    ("core/translate.py", "OFF_LANG_RATIO",
     "用比例當門檻，英文句子夾一個中文名字不算違規"),
    ("ai/engine.py", "def _check_output_lang", "pipeline 會留下語言不符的紀錄"),
    ("ui/w_export.py", "def refresh_offlang", "匯出前看得到語言不符的段落"),
    ("tools/uitest_translate.py", "def test_off_language",
     "有工具在守「英文文件裡不該有整段中文」"),
    ("core/schema.py", "def _punct", "攤平用的標點跟著文件語言"),
    ("core/schema.py", "def coerce_value(spec: Optional[FieldSpec], value: Any, lang",
     "coerce_value 收得到文件語言"),
    ("tools/uitest_shapes.py", "英文文件的 text 欄位不出現全角頓號",
     "有工具在守分隔符的語言"),
    ("export/render.py", "def source_rows",
     "匯出說得出行號前綴是哪一份來源"),
    ("tools/uitest_sources.py", "def test_export_maps_line_prefixes",
     "四種格式都驗來源對照"),
    ("export/labels.py", '"list_sep"', "串名字用的分隔符跟著文件語言"),
    ("export/labels.py", "Citations not found in the transcript",
     "未驗證引文的警語不再有單複數問題"),

    # --- 送出去的東西要跟我們以為送的一樣（2026-09-23 公司實測）---
    ("ai/tgenie.py", "def input_matches",
     "提示詞寫進輸入框之後會讀回來比對"),
    ("ai/tgenie.py", "def _write_prompt",
     "fill 不管用時會換 insert_text / JS，全部失敗就不送出"),
    ("ai/tgenie.py", "def probe_input",
     "--selftest 會先探測輸入框的體質"),
    ("ai/tgenie.py", "長度階梯",
     "--selftest 量得出「從哪個長度開始寫不進去」"),
    ("ai/tgenie.py", "def _verify_sent",
     "分得出「寫不進去」與「送出時被截斷」"),
    ("tools/uitest_cleanup.py", "def test_input_matches",
     "有工具在守輸入框寫入的守門"),

    ("core/mermaid.py", "只有**單獨成行**時才是",
     "節點取名 End 不會讓整張流程圖失效"),
    ("tools/uitest_flow.py", "def test_node_named_end",
     "有工具在守 End 節點"),

    # --- 真實產出回歸（2026-09-23，SSP 提名案例）---
    ("ai/prompts/p3b_narrative.md", "每一條「擋下來」的規則",
     "to-be 流程圖要蓋得到需求裡的每一條阻擋規則"),
    ("ai/prompts/p3c_roles_nfr.md", "同一個角色只能出現一列",
     "角色不得重複列出"),
    ("ai/prompts/p3c_roles_nfr.md", "會議待辦不是角色",
     "會後待辦不得被當成系統角色"),

    # --- 拖拉視窗：版面要跟著收，不是把右邊裁掉（2026-09-23）---
    ("ui/tab_urd.py", "def _fit_columns",
     "需求清單的欄寬跟著視窗走，固定欄也會收"),
    ("ui/tab_urd.py", "REQ_MIN = 240",
     "REQUIREMENT 欄有下限，不會被壓到剩幾十 px"),
    ("ui/tab_urd.py", "class FitTable",
     "一般表格（User Roles / Glossary）的欄寬也跟著容器收"),
    ("ui/tab_urd.py", "def fit_table_height",
     "表格放不下時水平捲軸的高度有算進固定高度"),
    ("ui/theme.py", "_BASE_EVIDENCE_W_MIN",
     "視窗窄的時候佐證面板讓寬度給白紙"),
    ("tools/uitest_scale.py", "def audit_narrow_window",
     "有工具在守最小視窗下的裁切與水平捲軸"),

    # --- Teams 匯出的 Word 逐字稿（cue 區塊格式）---
    ("core/transcript.py", "def _looks_like_speaker",
     "認得出「整行只有發言者名字」"),
    ("core/transcript.py", 'ts = s.split("-->")[0].strip().split(".")[0]',
     "整行時間碼收成 metadata，不佔行號"),
    ("ui/tab_transcript.py", "ln.ts != prev_ts",
     "逐字稿分頁看得到時間碼（存了要給人看）"),
    ("tools/uitest_sources.py", "def test_teams_cue_blocks",
     "有工具在守 Teams 的三行一組格式"),
    ("core/transcript.py", "_VTT_VOICE_ANY_RE",
     "沒有 voice span 的 .vtt 交給 cue 區塊解析，發言者不會全部落空"),
    ("core/glossary.py", "def _is_acronym",
     "全大寫縮寫（SFP -> SSP）不被短詞規則駁回，且大小寫敏感比對"),
    ("core/glossary.py", "MAX_LATIN_TERM_LEN",
     "英文片語不套用中文的 12 字上限"),
    ("tools/uitest_sources.py", "def test_latin_terms_guard",
     "有工具在守英文專有名詞守門"),
    ("core/translate.py", "def _load_glossary",
     "翻譯的術語保護真的讀得到詞表（帶路徑參數）"),
    ("tools/uitest_translate.py", "def test_glossary_terms_protected",
     "有工具在守「詞表詞被保護，不是只有縮寫」"),
    ("tools/uitest_sources.py", "def test_evidence_speaker_comes_from_transcript",
     "有工具在守「佐證的發言者來自逐字稿，不是 AI 說的」"),

    # --- 對齊公司官方 URD template（2026-09-17）---
    ("docs/公司URD_Template.md", "Basic Information",
     "官方 template 有存查，schema 的差異可以核對"),
    ("core/schema.py", '"User Role", "Group", "Permission Levels", "Notes"',
     "User Roles 欄位對齊 template"),
    ("core/schema.py", "def _migrate_roles", "舊的五欄專案檔對位搬過來"),
    ("tools/uitest_shapes.py", "def test_roles_migration",
     "有工具在守那段遷移（含負向控制）"),
    ("core/schema.py", "department: str = \"\"", "Basic Information 有 Department"),
    ("ui/w_upload.py", "self.in_dept", "Upload 頁填得了 Department"),
    ("export/render.py", '("Department", m.department)', "匯出印得出 Department"),
    ("ai/prompts/p3c_roles_nfr.md", "一種角色可以有多個 group",
     "提示詞說明 Group 可以多值"),
    ("ai/prompts/p2_consolidate.md", "日期後面接逗號再寫**為什麼是那個時間**",
     "完成日要帶理由（template 的 Date & Reason）"),
    ("export/render.py", "Expected (Date & Reason)",
     "匯出的表頭講出那一欄要日期與理由"),
    ("core/schema.py", "def from_dict(d: dict) -> \"Meta\"",
     "Meta 載入時過濾不認得的 key（刪欄位不會讓舊檔打不開）"),
    ("tools/uitest_scale.py", "def audit_english_fits",
     "有工具在守「英文比中文長，東西會被裁掉」"),
    ("ui/w_export.py", "chk.setToolTip(desc)",
     "匯出選項的說明另起一個會換行的標籤（QCheckBox 不會換行）"),
    ("ui/tab_urd.py", "head.addLayout(with_info(h, tr(spec.subtitle) if spec.subtitle else \"\"))",
     "章節副標收成標題旁的 ⓘ（不再是一行會撐寬的灰字）"),

    # --- 2026-09-17 第三批 ---
    ("ai/prompts/p4_review.md", "`suggestions[].title`、`suggestions[].detail`",
     "P4 的語言規則逐項點名它自己的輸出（不是含糊的「URD 內文」）"),
    ("ui/theme.py", "FONT_MONO_HTML",
     "有一份給 HTML style 屬性用的等寬字型（雙引號會提早結束屬性）"),
    ("ui/tab_transcript.py", "def _gutter_span",
     "行號欄的字型寫在 span 上（Qt 會把 td 上的 font-family 丟掉）"),
    ("ui/w_export.py", "是唯讀的，改不了",
     "語言不符的段落分成「改得動」與「只能重跑」兩類"),

    # --- 2026-09-17 第四批：三個小問題 ---
    ("ui/widgets/common.py", "d.setWordWrap(True)",
     "MiniBar 的說明會換行（不換行會把同一列另一欄壓窄）"),
    ("tools/uitest_scale.py", "def _audit_score_grid",
     "有工具在守四個子項等寬"),
    ("tools/uitest_scale.py", "ex.refresh_offlang()",
     "稽核會把 Export 預設隱藏的警語叫出來量"),

    # --- 2026-09-17 第五批 ---
    ("ui/w_export.py", "def formats(", "匯出格式清單是函式，不是模組層級常數"),
    # --- 2026-09-22：Export 頁的主軸改成文件 ---
    ("ui/w_export.py", "def documents(", "Export 頁先選文件，再選格式"),
    ("ui/w_export.py", "def intake_formats(", "Intake Form 有自己的格式，不跟著 URD 走"),
    ("ui/w_export.py", "def _sync_options", "PRD 交接註記沒勾 Markdown 時變灰"),
    ("ui/w_export.py", "def file_count", "匯出鈕寫出會產生幾個檔案"),
    ("ui/w_export.py", "def _qa_preview_html", "追問表也預覽得到"),
    ("tools/uitest_editing.py", "def test_export_documents", "Export 的新結構有回歸測試"),
    ("ui/w_export.py", "def options(", "匯出選項是函式，不是模組層級常數"),
    ("ui/w_processing.py", "self.desc.setWordWrap(True)",
     "PIPELINE 的步驟說明會換行（英文比中文長）"),
    ("tools/uitest_scale.py", 'audit(win.processing, "Processing")',
     "稽核也掃 Processing 頁（它不是分頁，早期整頁漏掉）"),
    ("ui/w_export.py", "self.btn_translate.setVisible(False)",
     "翻好且沒過期時收起翻譯鈕"),

    # --- 2026-09-18：逐字稿一併產出 Intake Form ---
    ("ai/prompts/p6_intake.md", "絕對不要回傳這兩個欄位",
     "提示詞明文禁止 AI 填優先序與核決主管"),
    ("ai/prompts/p6_intake.md", "沒講過的留空",
     "提示詞明文要求沒談到就留空，不要編造"),
    ("ai/engine.py", "def _run_intake", "P6 是獨立的一步（核心 pipeline 沒動）"),
    ("ai/engine.py", "def _build_intake", "AI 回傳的內容要經過本地守門"),
    ("ai/engine.py", 'form.wish_priority = ""',
     "**本地強制清空人工欄位**（提示詞不是保證）"),
    ("ai/engine.py", "if self.want_intake:", "沒勾就完全不跑這一步"),
    ("ai/engine.py", "if not doc.has_interview():",
     "**沒有訪談就不產 Intake Form**（痛點與效益是人的判斷）"),
    ("tools/uitest_intake.py", "def test_no_interview_no_form",
     "沒有訪談不產出有回歸測試"),
    ("core/settings.py", '"want_intake"', "勾選是記得住的個人偏好"),
    ("core/project.py", "intake=intake_obj", "Intake Form 存在 .urdproj 裡"),
    ("ui/tab_intake.py", "class IntakeTab", "工作台有 Intake Form 分頁"),
    ("ui/tab_intake.py", "訪談中沒有談到", "沒談到的欄位要明講，不是留白"),
    ("ui/app.py", "def _sync_intake_tab", "分頁只在有資料時出現"),
    ("ui/w_export.py", "def _export_intake", "Intake Form 有匯出路徑"),
    ("export/intake_render.py", "def content", "四種格式共用同一份組裝結果"),
    ("export/intake_render.py", "def to_html", "Intake Form 有 HTML"),
    ("export/docx_writer.py", "def write_intake", "Intake Form 有 DOCX"),
    ("export/pdf_writer.py", "def write_intake", "Intake Form 有 PDF"),
    ("ai/mockdata.py", "INTAKE = {", "mock 有 Intake 假資料（開發機才驗得到）"),
    ("tools/uitest_intake.py", "def test_human_fields_stay_empty",
     "人工欄位不被 AI 填有回歸測試"),

    # --- 2026-09-21：Solution Preview（落地路徑）---
    ("config/solution_scheme.json", "hrds_tool", "四條落地路徑的詞彙表外置"),
    # 2026-10-14：四類改成「數位方案分流」（取代 2026-09-23 的「誰動手」）。
    ("config/solution_scheme.json", "\"question\": \"是否可走正式系統改善？\"",
     "分流第 1 題：正式方案優先"),
    ("config/solution_scheme.json", "\"key\": \"existing_tool\"", "路線 3：使用既有工具"),
    ("config/solution_scheme.json", "\"aliases\": [\"hrds_advisory\"]",
     "舊的顧問服務對到「回到需求釐清」"),
    ("tools/uitest_solution.py", "詞彙表沒有 nature 欄位",
     "「系統解」不會再長回來（它不是分類）"),
    ("config/env_constraints.json", "constraints",
     "公司環境限制是使用者自己維護的外置清單"),
    ("core/solution.py", "def strip_refs",
     "**自由文字裡的行號要本地清掉**（這一區沒有任何點得回去的東西）"),
    ("core/solution.py", "def normalize", "四選一的分類守門"),
    ("core/solution.py", "def as_handoff", "交接註記用的結構"),
    ("core/solution.py", "class SolutionPreview", "落地路徑的資料模型"),
    ("ai/prompts/p7_solution.md", "絕對不要寫行號",
     "提示詞明文禁止行號（本地還會再清一次）"),
    ("ai/prompts/p7_solution.md", "一字不差",
     "提示詞明文要求環境限制只能從清單引用"),
    ("ai/engine.py", "def _run_solution", "P7 是獨立的一步（核心 pipeline 沒動）"),
    ("ai/engine.py", "def _build_solution", "AI 回傳的內容要經過本地守門"),
    ("ai/engine.py", "if self.want_solution:", "沒勾就完全不跑這一步"),
    ("ai/engine.py", "OPTIONAL_STEPS", "選配步驟只列一份清單"),
    ("ui/app.py", "want_solution = True",
     "**可能作法每次都跑**，不給使用者勾（2026-09-22 使用者決定）"),
    ("core/project.py", "solution=solution_obj", "落地路徑存在 .urdproj 裡"),
    ("ui/tab_analysis.py", "def _fill_solution",
     "落地路徑畫在 AI Analysis（這一頁的東西都是判斷，不是 URD 內容）"),
    ("ui/tab_analysis.py", "無法點回逐字稿",
     "畫面明講它沒有佐證"),
    ("export/render.py", "ai_solution_guess",
     "交接註記把它跟訪談內容分開列"),
    ("ai/mockdata.py", "SOLUTION = {", "mock 有落地路徑假資料（扮演不聽話的模型）"),
    ("tools/uitest_solution.py", "def test_never_in_urd",
     "「絕對不進 URD」有回歸測試"),
    ("core/solution.py", "def decide(answers", "分流的順序在本地決定"),
    ("core/solution.py", "def gate_answers", "說「有工具」卻點不出清單裡的就改判為否"),
    ("ai/engine.py", "sol.decide(answers)", "engine 用本地順序決定路線"),
    ("ai/prompts/p7_solution.md", "四題都要回答", "提示詞要求依序回答四題"),
    ("ui/tab_analysis.py", "def _triage_card", "畫面攤開分流的四題"),
    ("tools/uitest_solution.py", "def test_triage", "有工具在守分流"),
    # --- 2026-10-14：AI Analysis 第二階段 ---
    ("ui/tab_analysis.py", "def nav_state", "導覽有已完成／目前／待處理"),
    ("ui/tab_analysis.py", "def _auto_done", "修正 URD 指到的欄位處理過就自動勾（本地判斷）"),
    ("ui/tab_analysis.py", "def refresh_progress", "URD 一改，進度跟著重算"),
    ("ui/app.py", "self.tab_analysis.refresh_progress()", "工作台在 URD 變更時通知分析頁"),
    ("ui/tab_analysis.py", "bar.set_help(", "評分依據在每一項的 ⓘ 裡"),
    ("ui/tab_analysis.py", "def _swap_action", "每一項可以改類型（修正 URD ⇄ 問 Stakeholders）"),
    ("ui/tab_analysis.py", "def _build_filters", "補齊清單可以依對應評分／類型篩選"),
    ("core/checklist.py", "def build(doc: URDDocument)", "補齊清單：本地缺口＋AI 建議＋AI 追問合成一份"),
    ("core/checklist.py", "def _assign_qids", "Q-ID 只發給問 Stakeholders 的項目"),
    ("export/render.py", "for it in cl.asks(cl.build(doc)):", "追問表的題目來自補齊清單"),
    ("ai/engine.py", "def _norm_action", "AI 回的類型收斂成 edit／ask"),
    ("ai/prompts/p4_review.md", "**`action` 是必填**", "P4 要求每則建議標類型"),
    ("core/schema.py", "def migrate(self)", "舊版的補問併回原建議"),
    ("core/checklist.py", "def _kpi_gap", "Business KPI 空著時另外列一項（量化程度）"),
    ("ui/widgets/common.py", "def paint_glyph", "分類圖示用 QPainter 畫（單色線條）"),
    ("ui/theme.py", "def load_fonts", "介面字型隨程式散佈並在啟動時載入"),
    ("URD_Studio.spec", "if os.path.isfile(os.path.join(\"fonts\", \"NotoSansTC-VF.ttf\")):",
     "字型檔有才收進打包（公司那台沒有字型檔也打得了包）"),
    ("tools/manifest.py", "**`fonts/` 不列**", "字型檔不列進檔案清單（沒有它不算沒貼到）"),
    ("ui/tab_analysis.py", "SUBSCORE_GLYPH = {", "四項評分各一個圖示，評分條／篩選／清單共用"),
    ("ui/tab_analysis.py", "ROUTE_GLYPH = {", "解法路線各一個圖示"),
    ("ui/tab_analysis.py", "def _route_badge", "路線卡片與分流判斷用同一組路線圖示"),
    ("tools/selfcheck.py", "_report_stale_files", "直接列出沒貼到或還是舊版的檔案"),
    ("tools/manifest.py", "def head_consistent", "檔案清單跟 commit 對得上"),
    ("tools/uitest_solution.py", "def test_route_card", "路線卡片一個名稱＋誰來做，不印「可用」"),
    ("ui/tab_analysis.py", "建議工具：%s", "必須點名工具的路線印出建議工具"),
    ("ui/tab_analysis.py", "def _ai_card", "導入 AI 可能性帶高中低"),
    ("core/schema.py", "    origin: str = \"\"", "追問題目分得出 AI 建議或使用者補問"),
    ("export/render.py", "return len(qs), gap, len(qs) - gap - user, user", "補問不算進 AI 建議"),
    ("export/labels.py", "\"qa_count_user\"", "追問表的題數寫出補問"),
    ("core/solution.py", "def ai_item", "導入 AI 可能性的形狀收斂（舊字串相容）"),
    ("ai/prompts/p7_solution.md", "\"level\": \"high|medium|low\"", "提示詞要求高中低"),
    ("tools/uitest_analysis.py", "def test_checklist", "有工具在守第二階段"),
    # --- 2026-11-06：補齊清單可以自己加題目；回填時填表的人自己加的列不再被丟掉 ---
    ("core/schema.py", "class CustomQuestion", "自己加的題目有自己的資料結構"),
    ("core/schema.py", "custom_questions: List[CustomQuestion]", "自己加的題目存在 URD 文件上、不在 analysis 裡（重跑分析不會清掉）"),
    ("core/checklist.py", "it.origin == ORIGIN_CUSTOM]", "自己加的題目 Q-ID 排在最後，不推動 AI 題目的題號"),
    ("export/labels.py", "\"qa_group_custom\"", "追問表把自己加的題目分成一組"),
    ("ui/tab_analysis.py", "def _save_question", "補齊清單有新增／編輯題目的輸入區"),
    ("ui/tab_analysis.py", "def _delete_question", "自己加的題目可以刪除"),
    ("core/qa.py", "def _extra_row", "回填時讀得到填表的人自己加的列（沒有 Q-ID）"),
    ("tools/uitest_analysis.py", "def test_custom_questions", "有工具在守自己加題目"),
    ("tools/uitest_sources.py", "def test_qa_custom_and_unnumbered", "有工具在守題號不錯位與自己加的列"),
    # --- 2026-10-14：視覺語言（冷調、霧面層、主色微漸層、圓角）---
    ("ui/theme.py", "CHROME = \"#FAFBFD\"", "霧面層色票"),
    ("ui/theme.py", "PRIMARY_TOP = \"#2672DC\"", "主色漸層的亮端（白字仍 ≥ 4.5:1）"),
    ("ui/theme.py", "_BASE_RADIUS = (12, 8, 999)", "圓角三種固定：卡片 12、控制項 8、pill 全圓"),
    ("ui/theme.py", "stop:0 %(primary_top)s, stop:1 %(primary)s", "Primary 按鈕是同色系漸層"),
    ("ui/app.py", "% (T.CHROME, T.BORDER))", "頂列是霧面層"),
    ("ui/widgets/common.py", "big.setWeight(QFont.Light)", "分數大數字用細字重"),
    # --- 2026-10-14：使用者回報的一輪調整 ---
    ("ui/theme.py", "def card_qss", "閱讀欄裡的卡片白底不會被「透明」蓋掉"),
    ("ui/widgets/common.py", "+ T.card_qss() + T.tooltip_qss())", "閱讀欄再宣告卡片規則與提示框"),
    ("ui/tab_intake.py", "QWidget#IntakeGrid { background: transparent; }", "Intake 格線的透明帶選擇器"),
    ("ui/tab_analysis.py", "rail = NavRail(tr(\"章節\"))", "AI Analysis 的導覽列與 URD 章節同一個元件"),
    ("ui/tab_analysis.py", "\"Action Checklist\"", "步驟有英文標題"),
    ("ui/tab_analysis.py", "def _summary(text: str, lines: int = 2, wide: bool = False)", "卡片裡的整段文字用卡片寬"),
    ("ui/w_export.py", "left_w = T.EXPORT_PANEL_W", "Export 設定欄固定寬、預覽吃剩下的"),
    ("tools/uitest_editing.py", "def test_card_surface", "有工具取樣卡片的白底"),
    # --- 2026-10-14：說明文字收成 ⓘ；Export 交接註記 ---
    ("ui/widgets/common.py", "class InfoDot(QWidget)", "說明收成 ⓘ"),
    ("ui/widgets/common.py", "pop = QFrame(anchor.window(), Qt.Popup)", "ⓘ 點一下開自己的小視窗（掛在視窗底下，不繼承標題的粗體）"),
    ("ui/theme.py", "QToolTip { background: %(s)s; color: %(t)s;", "提示框是淺色（深色底會被 widget 的深色字蓋成看不見）"),
    ("ui/theme.py", "def with_tip(decls: str)", "裸宣告的樣式表帶上提示框的樣子（不然提示框黑底）"),
    ("ui/widgets/common.py", "QToolTip.showText(QCursor.pos(), self._text)", "ⓘ 的 hover 提示不帶 widget（不繼承標題樣式）"),
    ("ui/widgets/common.py", "QLabel#StatusPill {", "Pill 的樣式帶選擇器，不外洩到自己的 tooltip"),
    ("tools/uitest_readability.py", "def audit_tooltips", "有工具在守每一個 tooltip 的對比，含負向控制"),
    # 2026-10-15：Appendix 整節移除（公司 URD 範本沒有這一節）。守的是「不會被加回來」
    # 與「舊專案檔讀回來不會留下看不到的內容」。
    ("core/schema.py", 'REMOVED_FIELDS = ("open_questions", "assumptions", "glossary")',
     "舊專案檔的 Appendix 三欄讀回來時丟掉"),
    ("tools/uitest_analysis.py", "def test_appendix_removed", "有工具在守 Appendix 不會回來，含負向控制"),
    ("ui/tab_urd.py", "InlineInfo(t, tr(self.spec.hint) if self.spec.hint else \"\")", "URD 欄位說明是標題最後一個字後面的 ⓘ"),
    ("ui/tab_intake.py", "InlineInfo(t, hint)", "Intake 卡片說明是標題最後一個字後面的 ⓘ"),
    ("ui/w_export.py", "h.setVisible(md.isChecked())", "沒勾 MD 時交接註記選項不出現（不是變灰）"),
    ("tools/uitest_editing.py", "def test_info_dots", "有工具在守 ⓘ"),
    ("tools/uitest_solution.py", "def test_constraints_closed_list",
     "「不准編造公司限制」有回歸測試"),

    # --- 2026-09-18：取消之後重新開始，畫面要完全回得去 ---
    # 使用者回報：跑到一半按 Cancel、回到 Upload、重新開始之後，按鈕還寫著
    # 「回到 Upload」、副標還停在「已取消」。根因是 reset() 只還原了可見性，
    # 沒還原 set_failed() 改掉的文字。
    ("ui/w_processing.py", "self.btn_cancel.setText(self.CANCEL_TEXT)",
     "reset 會還原按鈕文字，不是只還原可見性"),
    ("ui/w_processing.py", "self.h_sub.setText(self._subtitle_running())",
     "reset 會還原副標（否則「已取消」會留在畫面上）"),
    ("ui/w_processing.py", "def _subtitle_running",
     "副標文字只有一個來源，而且不在模組層級求值"),
    ("ai/engine.py", 'self.failed.emit(ui_text("已取消"))',
     "取消訊息會顯示在副標上，所以要能翻譯"),
    ("tools/uitest_editing.py", "def test_processing_reset_restores_everything",
     "終態之後 reset 回得去，有通則檢查在守"),
    ("ui/w_upload.py", 'self.in_dept.setText("HRDS")', "Department 預設 HRDS"),

    # --- 2026-09-18：拿掉 Meta.version ---
    ("core/schema.py", "沒有 `version` 欄位，這是刻意的",
     "版本欄位已拿掉，且墓碑註解說明為什麼"),
    ("tools/uitest_sources.py", "def test_no_version_field",
     "有工具在守它不會被加回來"),

    # --- 2026-10-14：UI/UX 審查（設計系統、頂部、來源標示） ---
    ("ui/theme.py", "_BASE_DOC_MAX = 920", "文件檢視器（Transcript／Export 預覽）有固定紙寬"),
    ("ui/tab_transcript.py", "reading_column(T.READ_MAX_WIDE", "Transcript 置中、有紙寬上限（1100）"),
    ("ui/theme.py", "BUTTON_TIERS = {", "按鈕階層有唯一清單"),
    ("ui/theme.py", "QPushButton#Link {", "第三層（純文字）按鈕有樣式"),
    ("ui/theme.py", "def check_image", "勾選框畫得出勾，不是實心方塊"),
    ("ui/widgets/common.py", "class StatusIcon", "狀態符號一個語意一個形狀"),
    ("ui/widgets/common.py", "def status_qicon", "分頁圖示與 StatusIcon 同一種畫法"),
    ("ui/widgets/common.py", "class EmptyState", "空狀態元件"),
    ("ui/app.py", "def set_identity", "TopBar：標題深色、身分資訊是 chip"),
    ("ui/app.py", "def _fit_chips", "TopBar 窄的時候從右邊藏 chip"),
    ("ui/app.py", "def _refresh_tab_status", "分頁狀態點只標本地算得出來的狀態"),
    ("ui/tab_urd.py", "CountBadge(\"Extracted\"", "統計條是徽章"),
    ("ui/tab_urd.py", "self.pill_edit = Pill(\"Edited\"", "URD 欄位標題列看得出「人改過」"),
    ("core/intake.py", "def field_state", "Intake 每一欄有來源狀態"),
    ("core/intake.py", "def intake_gaps", "Intake 空欄清單只有一份判斷"),
    ("ai/engine.py", "def _intake_provenance", "Intake 的 Extracted 要靠本地驗證掙來"),
    ("ai/engine.py", "def _quote_digest", "P6 拿得到已驗證過的引文"),
    ("ai/prompts/p6_intake.md", "{quotes}", "P6 提示詞有可引用的原文"),
    ("ui/tab_intake.py", "class StateTag", "Intake 欄位旁有來源標籤"),
    ("tools/uitest_intake.py", "def test_provenance", "有工具在守 Intake 的來源標示"),
    ("core/schema.py", "    remedy: str = \"\"", "改善建議有「建議補充」"),
    ("ai/prompts/p4_review.md", "`remedy`：", "P4 提示詞要求影響與建議補充"),
    ("tools/uitest_analysis.py", "not hasattr(tab, \"next_card\")", "建議下一步維持拿掉（補齊清單已經講了）"),
    ("ui/tab_analysis.py", "def _fill_answered", "回填追問表的已回答數是本地數的"),
    ("ui/tab_analysis.py", "self.lb_qid = QLabel(it.qid)", "問 Stakeholders 的每一項標出與追問表相同的 Q-ID"),
    ("tools/uitest_analysis.py", "def test_screen_equals_export", "有工具在守分析頁可以行動"),
    ("ui/w_export.py", "class StatusLine", "匯出結果分成功／失敗／一般三種長相"),
    ("tools/uitest_editing.py", "def test_button_tiers", "有工具在守按鈕階層"),
    ("ui/theme.py", "def arrow_image", "下拉箭頭是畫出來的 chevron（border 三角形在 Fusion 上是一條槓）"),
    ("ui/tab_analysis.py", "class _CappedBody", "有行寬上限的內文用上限後的寬度量高度"),
    # --- 2026-10-14：SaaS 對照審查 P0（關閉不可以靜悄悄丟掉變更） ---
    ("ui/app.py", "def _ask_unsaved", "尚未儲存時三個選項：儲存／不儲存／取消"),
    ("ui/app.py", "elif not self._confirm_discard(tr(\"有尚未儲存的變更", "關閉視窗前會問"),
    ("ui/app.py", "QShortcut(QKeySequence.Save", "Ctrl+S 存檔"),
    ("ui/app.py", "old._handing_over = True", "換縮放／語言重建視窗時不誤問"),
    ("tools/uitest_editing.py", "def test_unsaved_guard", "有工具在守關閉前的確認"),
    # --- 2026-10-14：SaaS 對照審查 P1 ---
    ("ui/tab_urd.py", "def set_context", "右上角的統計跟著分頁走"),
    ("ui/tab_urd.py", "self.intake_badge = CountBadge", "Intake 分頁有自己的「N 欄要填」"),
    ("ui/tab_intake.py", "export_requested = pyqtSignal()", "Intake 分頁底部有主要動作"),
    ("ui/app.py", "def _export_intake_from_tab", "前往匯出會帶到 Intake 的預覽"),
    ("ui/theme.py", "QPushButton#Pill[plainToggle=\"true\"]:checked", "開關開著不畫成選中"),
    ("ui/theme.py", "QPushButton[kbFocus=\"true\"]", "鍵盤焦點畫得出來"),
    ("ui/widgets/common.py", "def install_focus_ring", "只有 Tab 進來才畫焦點框"),
    ("main.py", "install_focus_ring(app)", "正式程式有裝焦點框"),
    ("tools/uitest_editing.py", "def test_chrome_context", "有工具在守分頁列與焦點"),
    ("tools/uitest_intake.py", "def test_footer", "有工具在守 Intake 的主要動作"),
    # --- 2026-10-14：SaaS 對照審查 P2 ---
    ("ui/widgets/common.py", "class Toast(QFrame)", "右下角共用的短暫提示"),
    ("ui/app.py", "toast(self, tr(\"已儲存：%s\")", "存檔有看得到的回饋"),
    ("ui/tab_urd.py", "self.empty = EmptyState(", "佐證面板的空狀態"),
    ("ui/tab_urd.py", "self.btn_edit.setObjectName(\"Link\")", "卡片的「編輯」是純文字按鈕"),
    ("tools/uitest_editing.py", "def test_feedback_surfaces", "有工具在守提示與空狀態"),
    # --- 2026-10-14：測試回報（Intake 按鈕看不到字、Edited 還原、Analysis 重構）---
    ("ui/theme.py", "def primary_button_qss", "Primary 規則只有一份，閱讀欄共用"),
    ("ui/widgets/common.py", "\"* { background: transparent; }\" + T.primary_button_qss()",
     "閱讀欄裡的 Primary 不會被「透明」蓋掉"),
    ("tools/uitest_editing.py", "def test_primary_visible", "有工具取樣 Primary 的底色"),
    ("core/intake.py", "p[\"original\"] = copy.deepcopy(before)", "Intake 第一次改時記下 AI 版本"),
    ("core/intake.py", "def revert(self, key: str)", "Intake 欄位退得回 AI 版本"),
    ("core/intake.py", "def is_edited(self, key: str)", "Edited 由內容決定，改回原文就不是"),
    ("ui/tab_intake.py", "def _revert_btn", "Edited 旁邊有「還原」"),
    ("tools/uitest_intake.py", "def test_revert", "有工具在守還原"),
    ("ui/tab_analysis.py", "def scroll_to", "分析頁有頁內導覽"),
    ("ui/tab_analysis.py", "def current_section", "導覽亮的是目前那一節"),
    ("ui/tab_analysis.py", "tr(\"怎麼改：\")", "修正 URD 的項目寫出怎麼改"),
    ("core/checklist.py", "def _gap_for", "AI 指到本地缺口的欄位時併進缺口（同一件事只列一次）"),
    ("core/aspect.py", "def ask(self, key: str", "面向帶建議詢問對象"),
    ("config/aspect_scheme.json", "\"ask_en\"", "建議詢問對象有英文"),
    ("tools/uitest_analysis.py", "def test_page_structure", "有工具在守分析頁結構與導覽"),
    # --- 2026-10-14：Export 左欄改成控制面板、回饋代碼帶 URD 編號 ---
    ("ui/w_export.py", "def _segments", "格式是一列分段按鈕"),
    ("ui/theme.py", "QPushButton#Segment[pos=\"first\"]", "分段按鈕的樣式"),
    ("ui/theme.py", "\"Segment\": \"secondary\"", "分段按鈕在按鈕層級清單裡"),
    ("ui/w_export.py", "def set_advanced", "URD 進階選項可收合"),
    ("ui/w_export.py", "def _refresh_adv_summary", "收起來時有一行狀態摘要"),
    ("ui/w_export.py", "QFrame#DocBlock QWidget#Clear", "卡片的透明一律帶選擇器"),
    ("tools/uitest_editing.py", "def test_export_panel", "有工具在守 Export 控制面板"),
    ("tools/uitest_scale.py", "ex.set_advanced(True)", "縮放稽核會打開進階選項再量"),
    ("core/feedback.py", 'FIELDS = ("urd", "version", "outcome", "scenario", "run", "minutes")', "回饋代碼照閱讀順序：URD 編號在最前面，耗時接在最後"),
    ("core/feedback.py", "if len(parts) >= 7:", "舊的七段／八段回饋代碼照樣拆得開"),
    ("core/feedback.py", "urd_id=getattr(getattr(worker", "失敗時的代碼也帶 URD 編號"),
    # --- 2026-10-14：AI Analysis 從報告改成工作台 ---
    ("ui/theme.py", "QPushButton#Step:checked", "流程導覽的目前那一步是實心主色"),
    ("ui/widgets/common.py", "def number_qicon", "序號是畫的，不是字型字元"),
    ("ui/widgets/common.py", "class Expandable(QWidget)", "長文字先給摘要、可展開"),
    ("ui/widgets/common.py", "self._on_clamp(self.short.clamped)", "建構子裡的截斷狀態也補讀"),
    ("ui/widgets/common.py", "if self.shrink and not self.clamped:", "放得下的短文字不留空白"),
    ("ui/tab_analysis.py", "def _jump_item", "補齊清單每一項可以跳到 URD"),
    ("ui/tab_analysis.py", "class _CheckRow", "補齊清單是 checklist"),
    ("ui/tab_analysis.py", "self._list_timer.timeout.connect(self._render_list)", "勾選與改類型之後延到下一輪再重建清單（鐵則 14）"),
    ("ui/tab_analysis.py", "reading_column(T.ANALYSIS_MAX)", "工作台整頁寬度上限"),
    ("ui/app.py", "asked=self.project.asked", "已問的標記跟專案檔走"),
    ("ui/app.py", "asked_changed.connect(self._on_doc_changed)", "標記已問算未存的變更"),
    ("core/project.py", "asked: List[str] = field(default_factory=list)", "專案檔存已問的題目"),
    ("tools/uitest_analysis.py", "def test_workbench", "有工具在守工作台"),
    # --- 2026-10-14：Export 左欄改成「匯出設定」三段面板 ---
    ("ui/w_export.py", "def _step_head", "左欄分成 ① 選擇文件 ② 設定格式 ③ 匯出摘要"),
    ("ui/w_export.py", "def _build_advanced", "進階選項在第 ② 段、不在文件卡片裡"),
    ("ui/w_export.py", "tr(\"%d/%d 已確認\")", "複核狀態是摘要表裡的一格"),
    ("ui/w_export.py", "def set_detail", "長的東西收進「查看詳情」"),
    ("ui/w_export.py", "def _flash_copied", "複製回饋代碼：按鈕自己說已複製，不印整串"),
    # 2026-10-15：ⓘ 黏在標題最後一個字後面、導覽列共用、Export 摘要是鍵值表
    ("ui/widgets/common.py", "class InlineInfo(QObject)", "行內 ⓘ（標題換行時不會浮在旁邊）"),
    ("ui/widgets/common.py", "row.info = InlineInfo(widget, text)", "with_info 遇到 QLabel 走行內 ⓘ"),
    ("ui/widgets/common.py", "class RailRow(ClickableFrame)", "左側導覽列的一列是共用元件"),
    ("ui/tab_urd.py", "class OutlineRow(RailRow)", "URD 章節用共用的導覽列元件"),
    ("ui/w_export.py", "self._sum.addWidget(self._sum_key(tr(\"存到\")), 0, 0)", "匯出鈕上方只留存到哪＋有事才出現的警告"),
    ("ui/theme.py", "_BASE_EXPORT_PANEL_W", "Export 設定欄寬是 token、跟著縮放"),
    ("ui/widgets/common.py", "InlineInfo(self.title, info)", "空狀態的操作說明收成 ⓘ"),
    ("ui/widgets/common.py", "def chevron_qicon", "收合箭頭是畫的"),
    # --- 2026-10-14：URD 也能 Revert；按鈕統一叫 Revert ---
    ("core/schema.py", "originals: Dict[str, dict]", "URD 存 AI 原版快照"),
    ("core/schema.py", "def revert(self, key: str", "URD 欄位／需求退得回 AI 版本"),
    ("core/schema.py", "obj.status == ST_EDITED:", "舊的已編輯欄位不記快照（不說謊）"),
    ("core/schema.py", "d.pop(\"originals\", None)", "快照不進 JSON 匯出"),
    ("ui/tab_urd.py", "def _revert_button", "URD 卡片有 Revert"),
    ("ui/tab_urd.py", "self.doc.remember(\"req:\" + r.id)", "清單上改優先級也記得 AI 版本"),
    ("ui/tab_intake.py", "link_button(\"Revert\")", "Intake 的還原改叫 Revert"),
    ("tools/uitest_editing.py", "def test_urd_revert", "有工具在守 URD 的 Revert"),
    # --- 2026-10-19：§10 第 4–7 項 ---
    ("ai/prompts/rules/p2_no_doc_reqs.md", "現況文件不能單獨生出一條需求", "P2 禁令片段"),
    ("ai/prompts/p2_consolidate.md", "{doc_rule}", "P2 有禁令插槽"),
    ("ai/engine.py", "doc_rule=self._p2_doc_rule()", "P2 送出時帶禁令"),
    ("ai/engine.py", "def _warn_doc_only_reqs", "AI 沒遵守禁令時 log 得出來"),
    ("tools/uitest_attachment.py", "def test_p2_doc_rule", "有工具在守 P2 禁令"),
    ("ui/tab_urd.py", "if self.doc.is_document_only(req.evidence):\n            warn = Pill",
     "需求清單也標「未經訪談確認」"),
    ("core/settings.py", "\"terms_timeout_min\": 10", "確認關卡預設 10 分鐘逾時"),
    ("ai/engine.py", "def _wait_terms", "確認關卡會逾時"),
    ("ai/engine.py", "terms_timed_out = pyqtSignal()", "逾時通知 UI"),
    ("ui/app.py", "def _on_terms_timed_out", "逾時時收掉對話框"),
    ("ui/w_terms.py", "def _tick", "對話框顯示倒數"),
    ("core/glossary.py", "class GlossaryEditor", "詞表管理的編輯模型"),
    ("core/glossary.py", "def _drop_disabled", "共用詞表規則可在個人檔停用"),
    ("ui/w_glossary.py", "class GlossaryDialog", "詞表管理對話框"),
    ("ui/w_upload.py", "self.btn_glossary.clicked.connect(self._open_glossary)", "Upload 頁的詞表入口"),
    ("tools/uitest_terms.py", "def test_timeout", "有工具在守逾時"),
    ("tools/uitest_terms.py", "def test_editor", "有工具在守詞表管理"),
    ("tools/testrun.py", "\"uitest_terms\"", "testrun 有跑 uitest_terms"),
    # --- 2026-10-20：字型平滑（遠端桌面上正黑體畫成像細明體） ---
    ("ui/theme.py", "f.setStyleStrategy(QFont.PreferAntialias)", "字型強制平滑，不跟系統設定走"),
    ("ui/theme.py", "def font_smoothing_status", "診斷輸出印得出字型平滑狀態"),
    ("main.py", "theme.font_smoothing_status()", "連線測試／診斷報告開頭印字型平滑"),
    ("tools/uitest_readability.py", "def audit_antialias", "有工具在守字型平滑"),
    ("tools/font_check.py", "像素比對", "字型診斷工具（公司那台的中文實際用哪個字型）"),
    # --- 2026-10-20：Upload 頁說得出還差什麼 ---
    ("ui/w_upload.py", "def missing_items", "Start Analysis 按不下去時列得出缺什麼"),
    ("ui/w_upload.py", "self.need_hint", "按鈕旁的「還需要」提示"),
    ("ui/widgets/common.py", "def required_label", "必填標籤的紅色星號"),
    ("ui/theme.py", "QLineEdit[missing=\"true\"]", "漏填的輸入框畫紅框"),
    ("tools/uitest_editing.py", "def test_upload_required", "有工具在守必填提示"),
    ("tools/uitest_scale.py", "if Qt.mightBeRichText(txt):", "放不放得下量的是畫出來的字，不是 HTML"),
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
    """交給 AI 評的子項必須出現在 p4_review.md；本地算的必須有計算函式。

    實測踩過：key 對不上，AI 回傳的分數被整包丟掉，
    UI 顯示 0 分卻毫無異狀，看起來像模型不會評分。

    Coverage 改成本地計算之後多了第二種失效：有人把某一項加進
    LOCAL_SUBSCORES 卻沒寫對應的計算函式，`_LOCAL_SCORERS` 查不到就
    **原樣沿用 AI 的值** —— 畫面上照樣標「本地計算」，但那是 AI 給的。
    這正是最該被工具攔下來的那種不會拋錯的失敗。
    """
    import re
    src = _read("core/schema.py")
    prompt = _read("ai/prompts/p4_review.md")
    engine = _read("ai/engine.py")
    if not src or not prompt or not engine:
        return ["找不到 core/schema.py / p4_review.md / ai/engine.py"]
    block = re.search(r"QUALITY_SUBSCORES\s*=\s*\[(.*?)\]", src, re.S)
    if not block:
        return ["schema 裡找不到 QUALITY_SUBSCORES"]
    local_block = re.search(r"LOCAL_SUBSCORES\s*=\s*frozenset\(\{(.*?)\}\)", src, re.S)
    if not local_block:
        return ["schema 裡找不到 LOCAL_SUBSCORES"]
    keys = re.findall(r'\(\s*"([a-z_]+)"', block.group(1))
    local = set(re.findall(r'"([a-z_]+)"', local_block.group(1)))
    out = []
    for k in keys:
        if k in local:
            if '"%s":' % k not in engine:
                out.append("%s 列在 LOCAL_SUBSCORES，但 engine 的 _LOCAL_SCORERS 沒有它" % k)
        elif '"%s"' % k not in prompt:
            out.append("p4_review.md 缺少評分項 %s" % k)
    unknown = local - set(keys)
    out += ["LOCAL_SUBSCORES 有 %s，但它不是 QUALITY_SUBSCORES 的成員" % k
            for k in sorted(unknown)]
    return out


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
    # **子目錄也要掃。** `prompts/rules/` 底下是提示詞片段（現況記載 vs
    # 有人提出的需求），只認頂層 `*.md` 的迴圈會把它們靜默跳過 ——
    # 片段裡打錯一個變數名，`{gap_list}` 就會原樣送給 AI，
    # 不報錯、只是品質莫名其妙變差。
    names = []
    for root, _dirs, files in os.walk(pdir) if os.path.isdir(pdir) else []:
        rel = os.path.relpath(root, pdir)
        for f in sorted(files):
            if f.endswith(".md"):
                names.append(f if rel == "." else "%s/%s" % (rel.replace("\\", "/"), f))
    for name in sorted(names):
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


# `_contract_prompt_sets_match` 已退役（2026-09-15）。
#
# 它守的是「中文與英文兩套提示詞必須成對、變數集合一致」，而英文那一套
# 已經整組移除（理由見 `ai/engine.py` 的墓碑）。一個永遠不會觸發的檢查
# 只是雜訊 —— 而這個專案已經為「大家都知道可以忽略的檢查項」付過代價
# （見上面 `_contract_doc_sync` 的墓碑）。
#
# 真要重新開放雙語提示詞，這條契約要跟著回來：一個**不對等的對照組**
# 會得出錯誤的結論，那比沒有實驗更糟。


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


# `_contract_doc_sync` 已退役（2026-09-14）。
#
# 它檢查的是「AI_CONTEXT_URD_Studio.md 有沒有落後於 repo **外層**的
# CLAUDE.md」。那個流程本身已經停用 —— 現在直接維護 repo 內的
# `CLAUDE.md` 與 `AI_CONTEXT_URD_Studio.md`，外層那份不再是權威來源
# （它也不在版控裡，公司環境根本看不到）。
#
# 留這段墓碑是因為**永遠紅的檢查比沒有檢查更危險**：建立角色 A／角色 B
# 的測試迴路時，第一件事就是讓「紅」重新代表「有事發生」。一個每次都
# 失敗、而且大家都知道可以忽略的項目，會把整份報告的可信度一起拉低。
# `tools/sync_context.py` 也已於 2026-10-28 刪除（外層檔案一併收掉）：
# 它是整份覆寫，照舊文件跑一次就會把 AI_CONTEXT 蓋回 9/2 的版本。


def _contract_no_markdown_in_ui():
    """畫面字串裡不可以有 Markdown 的強調語法（兩個星號）。

    QLabel 與 tooltip 都不吃 Markdown —— 那兩個星號會**原樣印在畫面上**。
    tooltip 吃的是 HTML、QLabel 要 setTextFormat(RichText)；與其在每一處
    決定該用哪一種，不如在畫面字串裡就不要用強調語法：要強調就把那句話
    寫成獨立的一句。（Markdown 只用在匯出的檔案裡，那裡是真的會被渲染的。）

    2026-09-03 實測踩到：佐證面板上出現「但**在逐字稿裡找不到**，」。
    這種錯誤不拋例外，離屏截圖也看不出來（那邊沒有字型）。
    """
    import re
    out = []
    star = "*" * 2
    # 正規式用 chr() 組出來：這個檔案本身經歷過好幾輪 patch script，
    # 而反斜線在那些工具鏈裡會被吃掉一層（見外層 CLAUDE.md §0.2 陷阱 1）。
    bs = chr(92)
    pat = re.compile("tr" + bs + "(" + bs + 's*((?:"(?:[^"' + bs + bs + "]|"
                     + bs + bs + '.)*"' + bs + "s*)+)", re.S)
    for rel in sorted(_ui_files()):
        src = _read(rel)
        for m in pat.finditer(src):
            if star in m.group(1):
                line = src[:m.start()].count(chr(10)) + 1
                out.append("%s:%d 的畫面字串含 Markdown 星號（QLabel 不會渲染它）"
                           % (rel, line))
    return out


def _ui_files():
    base = os.path.join(ROOT, "ui")
    for root, _d, files in os.walk(base):
        if "__pycache__" in root:
            continue
        for fn in files:
            if fn.endswith(".py"):
                rel = os.path.relpath(os.path.join(root, fn), ROOT)
                yield rel.replace(chr(92), "/")


def _contract_no_markdown_in_tooltips():
    """tooltip / hint 用的字典字面值裡不可以有 `**`。

    `_contract_no_markdown_in_ui` 只掃 `tr(...)` 呼叫，但 2026-09-03 實測踩到
    的是 `ui/tab_analysis.py` 的 `SUBSCORE_HELP`：一份直接餵給
    `MiniBar.set_help()` -> `setToolTip()` 的純文字字典，從頭到尾沒有經過
    `tr()`，於是逃過那條檢查。畫出來是「六大 Section...有多少比例拿到了
    **訪談**佐證」——星號原樣印在畫面上（實測用 QHelpEvent 直接觸發過）。

    用 AST 抓變數名以 `HELP` / `HINT` 結尾的字典字面值，比對字串常數是否
    含 `**`。這類字典正是「集中維護 tooltip 內容」的慣用命名，不用字串
    搜尋是因為 docstring 裡本來就該用星號解釋「為什麼不能這樣寫」。
    """
    import ast
    out = []
    star = "*" * 2
    for rel in sorted(_ui_files()):
        src = _read(rel)
        try:
            tree = ast.parse(src)
        except SyntaxError as e:
            out.append("%s 解析失敗：%s" % (rel, e))
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Assign):
                continue
            names = [t.id for t in node.targets if isinstance(t, ast.Name)]
            if not any(n.upper().endswith(("HELP", "HINT")) for n in names):
                continue
            if not isinstance(node.value, ast.Dict):
                continue
            for v in node.value.values:
                if isinstance(v, ast.Constant) and isinstance(v.value, str) \
                        and star in v.value:
                    out.append("%s:%d 的 %s 含 Markdown 星號（tooltip 是純文字，"
                               "不會渲染它）" % (rel, v.lineno, "/".join(names)))
    return out


def _contract_no_model_switch():
    """模型選擇必須保持「不存在」。

    這是少數幾條**檢查某個東西不在**的契約。理由是它很容易被好意加回來：
    「指定強一點的模型，產出品質應該會更好」聽起來完全合理，而程式碼也
    只有五十行。但成本不在程式 —— 開新對話會整頁重載、模型被重設，所以
    正確的實作必須在**每一次呼叫**都重選一次，一次分析就是七到十次；
    使用者會看著瀏覽器自己開七到十次模型選單。2026-09-02 實測後移除。

    順帶擋住設定檔：`preferred_model` 留在 json 裡的話，看起來像還能用。

    **用 AST 而不是字串比對**：程式裡刻意留了一段墓碑註解說明這三個函式
    去哪了，字串比對會把那段註解本身當成違規（實測踩到）。
    註解要留 —— 沒有它，下一個人只會覺得功能是忘了做。
    """
    import ast
    out = []
    src = _read("ai/tgenie.py")
    gone = {"_select_model", "_ensure_model", "_find_model_button"}
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        return ["ai/tgenie.py 解析失敗：%s" % e]
    for node in ast.walk(tree):
        name = ""
        if isinstance(node, ast.FunctionDef):
            name = node.name
        elif isinstance(node, ast.Attribute):
            name = node.attr
        if name in gone:
            out.append("ai/tgenie.py 又出現 %s（第 %d 行）—— 模型選擇已於 "
                       "2026-09-02 移除，理由見類別 docstring 的「不做模型選擇」"
                       % (name, getattr(node, "lineno", 0)))
    cfg = _read("config/tgenie_profile.json")
    for token in ("preferred_model", "model_button_"):
        if token in cfg:
            out.append("config/tgenie_profile.json 還有 %s，程式已經不讀它了" % token)
    if "不做模型選擇" not in src:
        out.append("ai/tgenie.py 少了「不做模型選擇」的說明，"
                   "下一個人會以為只是忘了做")
    return out


def _contract_no_meta_version():
    """`Meta` 不可以再長出 `version` 欄位。

    2026-09-18 使用者的理由很直接：「一個需求只需要一個 URD，不管匯入
    幾份逐字稿」——重跑、補幾輪訪談，產出的都還是同一份文件，不是它的
    另一個版本。這條會被加回來的方式跟模型選擇那條一樣：「文件應該要有
    版本號吧」聽起來很合理，而且只要加一行 dataclass 欄位。

    **用 AST 而不是字串比對**：`Meta` 以外的地方（例如 `URDDocument.
    schema_version`、`core/version.py` 的 `BUILD`）本來就合法帶著
    `version` 這個詞，字串比對會把它們也當成違規。
    """
    import ast
    out = []
    src = _read("core/schema.py")
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        return ["core/schema.py 解析失敗：%s" % e]
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == "Meta":
            for stmt in node.body:
                target = None
                if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                    target = stmt.target.id
                elif isinstance(stmt, ast.Assign):
                    for t in stmt.targets:
                        if isinstance(t, ast.Name) and t.id == "version":
                            target = "version"
                if target == "version":
                    out.append("core/schema.py 的 Meta 又長出 version 欄位"
                              "（第 %d 行）—— 已於 2026-09-18 拿掉，"
                              "理由見 Meta 裡的「沒有 version 欄位」墓碑註解"
                              % getattr(stmt, "lineno", 0))
    for path in ("export/render.py", "export/docx_writer.py"):
        text = _read(path)
        if "m.version" in text or "meta.version" in text:
            out.append("%s 還在讀 m.version / meta.version" % path)
    return out


def _contract_solution_not_in_urd():
    """Solution Preview 絕對不可以流進 `URDDocument`。

    這一段是整個工具裡唯一沒有佐證的產出，而它掛在一個賣「每個欄位都能
    點回某個人講過的某一句話」的產品上（§11.1）。混進 URD 欄位的後果不是
    「多了一段文字」，是一段 AI 推測掛著 `Extracted` 的綠標出現在一份宣稱
    可追溯的文件裡 —— 鐵則 5 當場被打穿，而且**畫面看起來一切正常**。

    它會被加回來的方式非常合理：「使用者想把這段一起送出去」「Appendix
    放一下應該沒關係吧」。所以擋的是**依賴方向**，不是某一行字串：

    1. `core/schema.py` 不可以 import `core/solution.py`，也不可以出現
       `SolutionPreview` —— URD 的資料模型完全不該知道它存在。
    2. `ai/engine.py` 裡 `_build_solution` 回傳的東西只能交給 `Project`，
       不可以有 `doc.field(...)` 或 `doc.add_note(...)` 之類的寫入。
       用 AST 取那一個函式的子樹來看，才不會被檔案其他地方的合法寫入誤判。
    3. 文件本體的四種匯出不可以印它；唯一合法的落點是 Markdown 的
       PRD 交接註記（HTML 註解，render 後看不到）。
    """
    import ast
    out = []
    schema_src = _read("core/schema.py")
    if "SolutionPreview" in schema_src or "from .solution" in schema_src:
        out.append("core/schema.py 提到了 SolutionPreview —— URD 的資料模型"
                   "不該知道它存在（見 core/solution.py 開頭）")

    src = _read("ai/engine.py")
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        return out + ["ai/engine.py 解析失敗：%s" % e]
    for node in ast.walk(tree):
        if not (isinstance(node, ast.FunctionDef) and node.name == "_build_solution"):
            continue
        for sub in ast.walk(node):
            if not isinstance(sub, ast.Call) or not isinstance(sub.func, ast.Attribute):
                continue
            fn = sub.func
            if fn.attr in ("field", "add_note", "set_field") \
                    and isinstance(fn.value, ast.Name) and fn.value.id == "doc":
                out.append("ai/engine.py 的 _build_solution 寫進了 URD"
                           "（doc.%s，第 %d 行）—— 落地方式沒有佐證，"
                           "它只能存在 Project.solution" % (fn.attr, sub.lineno))

    # 文件本體不可以印它。`render.py` 唯一合法的用法是交接註記那一區。
    # 用詞界比對而不是 `in`：`QPrinter.HighResolution` 裡就有 "solution"，
    # 而它跟這件事完全無關 —— 第一版因此誤報（正是 CLAUDE.md 說的
    # 「不要挑檔案裡到處都是的通用字」）。
    word = re.compile(r"(?<![A-Za-z])[Ss]olution(?![A-Za-z])")
    for path in ("export/docx_writer.py", "export/pdf_writer.py"):
        if word.search(_read(path)):
            out.append("%s 提到了 solution —— 落地方式只能出現在 Markdown 的"
                       "PRD 交接註記裡（收到 URD 的人沒有工具可以查證）" % path)
    rsrc = _read("export/render.py")
    if "as_handoff" in rsrc and "_handoff_block" not in rsrc:
        out.append("export/render.py 用了 as_handoff 但沒有 _handoff_block")
    return out


def _contract_tab_order():
    """URD 必須是第一格，而且沒有人寫死分頁索引。

    分頁順序是一種宣告：第一格放什麼，等於告訴使用者這個工具是做什麼的。
    而寫死索引是這裡最陰險的失效 —— 改了順序之後 `setCurrentIndex(1)`
    會安靜地跳到別的分頁，`tools/shoot.py` 會把 URD 存成 `10_analysis.png`，
    `tools/uitest_scale.py` 會重複稽核同一頁然後照樣印綠色。**全都不會拋錯。**
    """
    import re
    out = []
    app = _read("ui/app.py")
    if not app:
        return ["找不到 ui/app.py"]
    order = re.findall(r"tabs\.addTab\(self\.(\w+)", app)
    if not order:
        out.append("ui/app.py 找不到 addTab")
    elif order[0] != "tab_urd":
        out.append("第一個分頁是 %s，應該是 tab_urd —— URD 才是主產物" % order[0])
    for rel in ("ui/app.py", "tools/shoot.py", "tools/uitest_scale.py"):
        src = _read(rel)
        if re.search(r"tabs\.setCurrentIndex\(\s*[\dA-Z]", src):
            out.append("%s 寫死了分頁索引，順序一改就會靜默跳到別的分頁" % rel)
    return out


def _contract_no_module_level_tr():
    """**`tr()` 不可以出現在模組層級。**

    模組層級的 `tr()` 在 **import 當下**就求值，而 `main.py` 的
    `from ui.app import …` 發生在 `i18n.set_language()` **之前** ——
    那些字串於是永遠凍結在繁體中文，不管使用者選了什麼介面語言。

    症狀是「某一塊畫面永遠是中文」，不拋錯、`tools/i18n_scan.py` 也照樣
    印 100%（翻譯檔裡有那一條，只是沒人去查表）。2026-09-17 使用者拿英文
    逐字稿測試時回報 Export 頁的 FORMAT 與 OPTIONS 全是中文，根因就是
    `FORMATS` / `OPTIONS` 兩個模組層級常數。§8 早就記過同一個坑，
    當時修的是別的字串，這兩張表漏掉了 —— 所以改用 AST 一次守住整個 `ui/`。

    正確寫法是把清單包成函式，在 `_build()` 執行時才呼叫。
    函式預設參數也算模組層級（`def f(x=tr("…"))` 一樣在 import 時求值）。
    """
    import ast
    out = []
    ui_dir = os.path.join(ROOT, "ui")
    for base, _dirs, files in os.walk(ui_dir):
        for name in sorted(files):
            if not name.endswith(".py"):
                continue
            rel = os.path.relpath(os.path.join(base, name), ROOT).replace("\\", "/")
            try:
                tree = ast.parse(_read(rel))
            except SyntaxError as e:
                out.append("%s 解析失敗：%s" % (rel, e))
                continue

            def walk(node, inside_func: bool):
                for child in ast.iter_child_nodes(node):
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        # 預設參數在 def 執行時求值 —— 那也是模組層級。
                        for d in child.args.defaults + [
                                x for x in child.args.kw_defaults if x]:
                            walk_expr(d, inside_func)
                        walk(child, True)
                    elif isinstance(child, ast.ClassDef):
                        # 類別本體也是 import 時執行的。
                        walk(child, inside_func)
                    else:
                        if not inside_func:
                            walk_expr(child, inside_func)
                        walk(child, inside_func)

            def walk_expr(node, inside_func: bool):
                if inside_func:
                    return
                for n in ast.walk(node):
                    if (isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                            and n.func.id == "tr"):
                        out.append("%s:%d 在模組層級呼叫 tr()，"
                                   "字串會凍結在 import 當時的語言"
                                   % (rel, getattr(n, "lineno", 0)))

            walk(tree, False)
    # 同一行可能被走訪兩次，去重後再回報。
    return sorted(set(out))


def _contract_no_qss_line_height():
    """QSS 裡不准出現 `line-height` —— Qt 會**靜默忽略**它。

    這是這個專案最典型的失敗形狀：設計 token 寫著 1.65、AI_CONTEXT §6.1
    寫著 1.65、程式碼也寫著 1.65，實際畫出來的卻是字型預設的 1.15，
    而且沒有任何錯誤訊息、截圖上也看不出來（離屏沒有字型）。
    實測：同一段文字同一個寬度，加不加 `line-height` 那一行，
    渲染高度完全一樣（65 / 65）；改走 rich text 才變成 113。

    唯一有效的寫法是 `ui/widgets/common.rich_body()`。
    """
    import ast
    out = []
    ui_dir = os.path.join(ROOT, "ui")
    for base, _dirs, files in os.walk(ui_dir):
        for name in sorted(files):
            if not name.endswith(".py"):
                continue
            rel = os.path.relpath(os.path.join(base, name), ROOT).replace("\\", "/")
            src = _read(rel)
            try:
                tree = ast.parse(src)
            except SyntaxError as e:
                out.append("%s 解析失敗：%s" % (rel, e))
                continue
            # 用 AST 而不是字串搜尋：註解與 docstring 裡本來就該解釋
            # 「為什麼不能這樣寫」，字串搜尋會把那些說明當成違規。
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                fn = node.func
                if not (isinstance(fn, ast.Attribute) and fn.attr == "setStyleSheet"):
                    continue
                seg = ast.get_source_segment(src, node) or ""
                if "line-height" in seg:
                    out.append("%s:%d 把 line-height 傳給 setStyleSheet，"
                               "Qt 會靜默忽略它" % (rel, node.lineno))
    common = _read("ui/widgets/common.py")
    if "T.LH" not in common or "line-height" not in common:
        out.append("ui/widgets/common.py 的 rich_body 沒有用到 T.LH，"
                   "行距 token 又變成裝飾品了")
    return out


def _contract_tooltip_safe_qss():
    """會套到提示框上、而且設了 background 的樣式表，必須同時宣告提示框的樣子。

    Qt 把持有 tooltip 的 widget **連同祖先**的樣式表套到提示框上，而且一律蓋過
    全域 QSS。不帶選擇器的 `background: transparent;`（或 `* { background… }`）
    會把提示框畫成黑底（2026-10-15 使用者回報；工作台 214 個 tooltip 全黑）。
    裸宣告一律走 `theme.with_tip()`；`* { }` 的樣式表要接 `theme.tooltip_qss()`。
    """
    import ast
    out = []
    for base, _dirs, files in os.walk(os.path.join(ROOT, "ui")):
        for name in sorted(files):
            if not name.endswith(".py"):
                continue
            rel = os.path.relpath(os.path.join(base, name), ROOT).replace("\\", "/")
            src = _read(rel)
            try:
                tree = ast.parse(src)
            except SyntaxError as e:
                out.append("%s 解析失敗：%s" % (rel, e))
                continue
            for node in ast.walk(tree):
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and node.func.attr == "setStyleSheet" and node.args):
                    continue
                a = node.args[0]
                lit = None
                if isinstance(a, ast.Constant) and isinstance(a.value, str):
                    lit = a.value
                elif (isinstance(a, ast.BinOp) and isinstance(a.op, ast.Mod)
                      and isinstance(a.left, ast.Constant) and isinstance(a.left.value, str)):
                    lit = a.left.value
                if lit is not None and "{" not in lit and "background" in lit:
                    out.append("%s:%d 不帶選擇器的 background 直接傳給 setStyleSheet，"
                               "提示框會變黑底 —— 改用 T.with_tip()" % (rel, node.lineno))
                    continue
                seg = ast.get_source_segment(src, node) or ""
                if "* {" in seg and "background" in seg and "tooltip_qss" not in seg \
                        and "with_tip" not in seg:
                    out.append("%s:%d `* { background… }` 沒有接 T.tooltip_qss()，"
                               "提示框會變黑底" % (rel, node.lineno))
    return out


def _contrast_ratio(a: str, b: str) -> float:
    """WCAG 2.x 相對亮度對比。"""
    def lum(h):
        c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


# (前景 token, 背景 token, 下限, 為什麼)。文字 4.5、控制項邊界 3（WCAG 1.4.11）。
CONTRAST_PAIRS = [
    ("TEXT", "SURFACE", 4.5, "內文"), ("TEXT_2", "SURFACE", 4.5, "次要文字"),
    ("TEXT_3", "SURFACE", 4.5, "提示／說明（Faint）"), ("TEXT_3", "BG", 4.5, "灰底上的提示"),
    ("PRIMARY", "SURFACE", 4.5, "連結與主色字"), ("PRIMARY", "PRIMARY_SOFT", 4.5, "選中的格式 chip"),
    ("GREEN", "GREEN_SOFT", 4.5, "Extracted pill"), ("AMBER", "AMBER_SOFT", 4.5, "Inferred pill"),
    ("GREY", "GREY_SOFT", 4.5, "Missing pill"), ("RED", "RED_SOFT", 4.5, "Must Have pill"),
    ("INDIGO", "INDIGO_SOFT", 4.5, "參考文件 pill"),
    ("INPUT_BORDER", "SURFACE", 3.0, "白紙上輸入框的邊界"),
]


def _contract_contrast(tokens: dict = None):
    """**設計 token 的對比度要過 WCAG AA。**

    2026-10-13 依 UI-UX-Pro-Max 的無障礙準則實測：最淡的文字色在白底只有
    2.64:1（要 4.5），而它裝的是提示、存放位置這類真的資訊；pill 的字印在
    自己的淺色底上也有三組不到 4.5。這一類退化**不會拋錯**，誰哪天把顏色調淡
    一點，畫面照樣正常 —— 所以用算的守著。停用色（TEXT_DISABLED）不在此列，
    停用的東西本來就該看起來不能用。
    """
    import re
    if tokens is None:
        src = _read("ui/theme.py")
        tokens = dict(re.findall(r'^([A-Z_0-9]+)\s*=\s*"(#[0-9A-Fa-f]{6})"', src, re.M))
    out = []
    for fg, bg, need, why in CONTRAST_PAIRS:
        if fg not in tokens or bg not in tokens:
            out.append("ui/theme.py 找不到 %s 或 %s（%s）" % (fg, bg, why))
            continue
        r = _contrast_ratio(tokens[fg], tokens[bg])
        if r < need:
            out.append("%s %s 在 %s %s 上只有 %.2f:1，要 ≥ %.1f（%s）"
                       % (fg, tokens[fg], bg, tokens[bg], r, need, why))
    # 負向控制：把提示色換回舊值，這條契約一定要叫。
    if tokens.get("_neg") is None and not out:
        bad = dict(tokens, TEXT_3="#9AA0A6", _neg="1")
        if not _contract_contrast(bad):
            out.append("負向控制失敗：TEXT_3 換回 #9AA0A6 時對比度契約沒有叫")
    return out


def _contract_no_stale_api_refs():
    """不可以有人引用一個已經不存在的函式。

    **這一條是「貼到舊檔案」專用的偵測器。** 公司環境是一個檔案一個檔案
    手動貼的，於是會出現「render.py 是新的、呼叫它的那支測試是舊的」——
    程式碼本身沒有任何一行是錯的，兩邊各自都對，錯的是版本組合。

    2026-09-15 實際發生：`to_outline_markdown()` 在 2026-09-14 隨著「缺口
    清單只留一個出口」被移除，但公司那台的 `uitest_attachment.py` 與
    `uitest_analysis.py` 還是舊版，於是整整一輪 85 秒的測試跑到一半才炸，
    而且錯誤訊息（AttributeError）看起來像程式壞了，不像檔案貼錯。

    這裡用 AST 靜態檢查，**不 import** —— selfcheck 不該因為缺 Qt 或缺
    python-docx 就變紅。只檢查白名單裡那幾個「純資料／純函式」的模組：
    它們的公開介面完全靜態，不會有動態掛上去的屬性，所以不會誤判。
    """
    import ast

    # 只收公開介面完全靜態的模組。ui/ 那些有 Qt 的不收 —— 它們的屬性會在
    # 執行期被掛上去，靜態看不全，誤判會讓紅色失去意義。
    TARGETS = {
        "export.render": "export/render.py",
        "export.labels": "export/labels.py",
        "core.evidence": "core/evidence.py",
        "core.completeness": "core/completeness.py",
        "core.qa": "core/qa.py",
        "core.priority": "core/priority.py",
        "core.aspect": "core/aspect.py",
        "core.mermaid": "core/mermaid.py",
    }

    def top_level_names(path):
        try:
            with open(os.path.join(ROOT, path), encoding="utf-8") as f:
                tree = ast.parse(f.read())
        except (OSError, SyntaxError):
            return None
        names = set()

        def bind(target):
            # `NODE_W, NODE_H = 168, 56` 是元組指派 —— 只認單一 Name 的話
            # 這兩個常數會被判定成「不存在」，而它們在畫布與測試裡到處都是。
            if isinstance(target, ast.Name):
                names.add(target.id)
            elif isinstance(target, (ast.Tuple, ast.List)):
                for el in target.elts:
                    bind(el)
            elif isinstance(target, ast.Starred):
                bind(target.value)

        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.add(node.name)
            elif isinstance(node, ast.Assign):
                for t in node.targets:
                    bind(t)
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                names.add(node.target.id)
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                for a in node.names:
                    names.add(a.asname or a.name.split(".")[0])
        return names

    api = {}
    for mod, path in TARGETS.items():
        got = top_level_names(path)
        if got is None:
            return ["讀不到 %s" % path]
        api[mod] = got

    problems = []
    for dirpath, _dirs, files in os.walk(ROOT):
        rel_dir = os.path.relpath(dirpath, ROOT).replace("\\", "/")
        if rel_dir.split("/")[0] in (".git", ".venv", "snapshots", "build",
                                     "dist", "__pycache__", "runs", "workspace"):
            continue
        for fn in files:
            if not fn.endswith(".py"):
                continue
            rel = os.path.join(rel_dir, fn).replace("\\", "/").lstrip("./")
            try:
                with open(os.path.join(dirpath, fn), encoding="utf-8") as f:
                    tree = ast.parse(f.read())
            except (OSError, SyntaxError):
                continue

            # alias -> 模組名。兩種寫法都要認：
            #   from export import render        /  from export.render import X
            #   import export.render as render
            alias = {}
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module:
                    if node.module in api:            # from export.render import X
                        for a in node.names:
                            if a.name != "*" and a.name not in api[node.module]:
                                problems.append("%s 引用了 %s.%s，但它不存在"
                                                % (rel, node.module, a.name))
                    else:                             # from export import render
                        for a in node.names:
                            full = "%s.%s" % (node.module, a.name)
                            if full in api:
                                alias[a.asname or a.name] = full
                elif isinstance(node, ast.Import):
                    for a in node.names:
                        if a.name in api and a.asname:
                            alias[a.asname] = a.name

            # 別名被重新指派過就整支跳過：那時候 `render.x` 指的可能是別的東西，
            # 靜態分不出來，而誤判比漏判更糟（紅色一旦變成雜訊就沒人看了）。
            reassigned = {t.id for node in ast.walk(tree)
                          if isinstance(node, ast.Assign)
                          for t in node.targets if isinstance(t, ast.Name)}
            for node in ast.walk(tree):
                if (isinstance(node, ast.Attribute)
                        and isinstance(node.value, ast.Name)
                        and node.value.id in alias
                        and node.value.id not in reassigned):
                    mod = alias[node.value.id]
                    if node.attr not in api[mod] and not node.attr.startswith("__"):
                        problems.append("%s 引用了 %s.%s，但它不存在"
                                        % (rel, mod, node.attr))
    return sorted(set(problems))


CONTRACTS = [
    ("引用的函式必須存在（抓貼到舊檔案）", _contract_no_stale_api_refs),
    ("分頁順序與索引", _contract_tab_order),
    ("模型選擇必須維持移除", _contract_no_model_switch),
    ("Meta 不可以長出 version 欄位", _contract_no_meta_version),
    ("落地方式不得流進 URD", _contract_solution_not_in_urd),
    ("畫面字串不得含 Markdown", _contract_no_markdown_in_ui),
    ("tooltip 字典不得含 Markdown", _contract_no_markdown_in_tooltips),
    ("行距不得寫進 QSS", _contract_no_qss_line_height),
    ("提示框不得被樣式表套成黑底", _contract_tooltip_safe_qss),
    ("設計 token 對比度（WCAG AA）", _contract_contrast),
    ("介面字串不得在模組層級翻譯", _contract_no_module_level_tr),
    ("品質評分 key 對照", _contract_quality_keys),
    ("提示詞變數對照", _contract_prompt_vars),
    ("schema 冒煙測試", _contract_schema_smoke),
]


def _report_stale_files() -> int:
    """跟 `tools/manifest.json` 比對，直接列出沒貼到或還是舊版的檔案。回傳 1 = 有。

    開發機（有 .git）：先重建清單（commit 時要一起加進去），再確認 HEAD 裡的清單
    跟 HEAD 裡的檔案對得上 —— 對不上的話推上去之後，公司那台會把貼對的檔案
    誤報成舊的。公司那台：只比對。"""
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    try:
        import manifest as MF
    except Exception:                                     # noqa: BLE001
        print("（找不到 tools/manifest.py —— 請把它和 tools/manifest.json 一起貼上，"
              "才能列出哪些檔案是舊的）\n")
        return 1
    if MF.is_dev():
        try:
            MF.write()
            off = MF.head_consistent()
        except Exception as e:                            # noqa: BLE001
            print("（檔案清單重建失敗：%s）\n" % e)
            return 1
        if off:
            print("【開發機】上一個 commit 的 tools/manifest.json 跟檔案對不上（%d 個），"
                  "公司那台會誤報。重新 commit 一次清單：" % len(off))
            for r in off[:12]:
                print("    " + r)
            print()
            return 1
        return 0
    m = MF.load()
    if not m:
        print("（找不到 tools/manifest.json —— 請把它貼上，才能列出哪些檔案是舊的）\n")
        return 1
    try:
        from core.version import BUILD
    except Exception:                                     # noqa: BLE001
        BUILD = ""
    if m.get("algo", 1) != getattr(MF, "ALGO", 1):
        print("tools/manifest.py 與 tools/manifest.json 不是同一版 —— 這兩個檔案要一起貼，"
              "貼完再跑一次才列得出哪些檔案是舊的。\n")
        return 1
    r = MF.compare(m)
    if BUILD and m.get("build") and BUILD != m.get("build"):
        print("注意：tools/manifest.json 是 %s 的，core/version.py 是 %s 的 —— "
              "兩個其中一個沒貼到最新版。" % (m.get("build"), BUILD))
    todo = r["missing"] + r["stale"]
    if todo:
        print("=" * 60)
        print("以下 %d 個檔案跟 GitHub 上的版本（%s）不一樣，請重新貼上：" % (len(todo), m.get("build", "?")))
        for rel in r["missing"]:
            print("    %s　　（這台沒有這個檔案）" % rel)
        for rel in r["stale"]:
            print("    %s" % rel)
        print("=" * 60)
    if r["edited_config"]:
        print("以下設定檔跟 GitHub 版不同（如果是你自己在公司改的，可以不用理）：")
        for rel in r["edited_config"]:
            print("    %s" % rel)
    if todo or r["edited_config"]:
        print()
    else:
        print("所有檔案都是最新版（%s）。\n" % m.get("build", "?"))
    return 1 if todo else 0


def main() -> int:
    # 版本戳記印在最前面。公司環境不一定能 git pull —— 有人是**一個檔案
    # 一個檔案手動貼**的，貼漏一個就會出現「程式行為跟說明對不上」而且
    # 完全看不出原因（2026-09-02 為此白跑了兩趟）。
    # 下面的 NG 清單會直接指名是哪一個檔案還是舊的，那正是這支腳本存在的理由。
    try:
        sys.path.insert(0, ROOT)
        from core.version import stamp
        print(stamp())
        print()
    except Exception:                                     # noqa: BLE001
        print("（找不到 core/version.py —— 這個檔案本身就是漏貼的）")
        print()

    # **第一件事：哪幾個檔案還是舊的**（2026-10-16 使用者：公司只能手動貼，
    # selfcheck 要直接列出沒更新的檔案，不要讓人從契約訊息反推）。
    stale_rc = _report_stale_files()

    # **交接文件不在，不算缺陷。**
    #
    # 2026-09-14 實測：使用者把程式貼到公司時沒有帶 `CLAUDE.md`，
    # 於是這裡報了「檔案不存在」。一個「執行的人無論如何都無法讓它變綠」
    # 的檢查不是檢查，是雜訊，而雜訊會訓練人忽略紅色。所以缺少這一類
    # 檔案改成**跳過並明講**。
    #
    # 界線要畫清楚：`.py` 與 `ai/prompts/*.md` 是隨程式散佈的資產，
    # 缺了就是**貼漏檔案** —— 那正是 selfcheck 存在的理由，一律維持 NG。
    # 這份清單只收「代理入口與交接說明」，它們不參與程式行為。
    checks = CHECKS
    skipped = [(rel, desc) for rel, marker, desc in checks
               if rel in OPTIONAL_DOCS and not os.path.exists(os.path.join(ROOT, rel))]
    if skipped:
        checks = [c for c in checks if not (c[0] in OPTIONAL_DOCS
                                            and not os.path.exists(os.path.join(ROOT, c[0])))]
        print("（以下交接文件不在這台機器上，相關檢查略過 —— 不影響程式行為）")
        for rel, desc in skipped:
            print("    略過  %-24s %s" % (rel, desc))
        print()

    ok, bad = 0, []
    for rel, marker, desc in checks:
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

    total = len(checks) + len(CONTRACTS)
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
    if stale_rc and (bad or contract_bad):
        print("\n（上面的項目多半是那幾個舊檔造成的：先把最上面列出的檔案貼完，再跑一次。）")
    if bad or contract_bad or stale_rc:
        return 1
    print("所有修改都已套用。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
