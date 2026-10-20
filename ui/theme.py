"""Design tokens 與全域 QSS。

所有顏色、間距、字級的單一來源。Widget 內不得再寫死色碼。

視覺語言（2026-10-14「科技感」一輪，參考 Apple 的材質分層，不加新色相）：
- **冷調中性色**：灰階都帶一點藍（BG #F4F6F9），從「辦公文件」變成「軟體產品」。
- **四層材質**：底色 BG（最暗）→ 頂列／導覽／側欄 CHROME（霧面）→ 內容 SURFACE（白）
  → 浮層（最白＋邊）。層次靠明度差，不靠框線。
- **主色微漸層**：只用在少數重點（Primary 按鈕、目前步驟、分數環、進度條），
  同一個藍由淺到深，不引入第二個顏色。
- 圓角加大一階並固定三種：卡片 12、控制項 8、pill 全圓。

PyQt5 限制備忘：
- QSS 不支援 box-shadow -> 層次一律用 1px border + 背景明度差表現。
- focus ring 用 border 換色 + 外圈 1px 模擬，不用 outline。
- 不使用任何 emoji / 裝飾性 Unicode（跨系統字型渲染不一致）。
"""

# --------------------------------------------------------------------------
# Color
# --------------------------------------------------------------------------
BG = "#F4F6F9"
SURFACE = "#FFFFFF"
SURFACE_ALT = "#F8FAFC"
# 霧面層：頂列、頁內導覽、側欄。介於底色與白色內容之間，讀起來是「浮在
# 桌面上的一層玻璃」而不是另一張紙。
CHROME = "#FAFBFD"
BORDER = "#E2E6EC"
DIVIDER = "#ECEFF3"
# 可以輸入的東西要比「容器」的框深一階：輸入框跟卡片同一個 #E0E3E7 的話，
# 在白紙上幾乎看不見，使用者分不出哪裡能打字（2026-10-13 UI/UX 審查）。
# 控制項的邊界要 ≥ 3:1（WCAG 1.4.11）—— 白紙上的白色輸入框，框就是唯一的線索。
INPUT_BORDER = "#8A93A0"            # 白底 3.1:1（WCAG 1.4.11 要 ≥ 3）
INPUT_BORDER_HOVER = "#566070"

TEXT = "#1B2230"
TEXT_2 = "#566070"
# 最淡的一階**仍然要能讀**：它裝的是提示、存放位置、說明這類真的資訊。
# 舊值 #9AA0A6 在白底只有 2.64:1（WCAG AA 要 4.5），2026-10-13 依
# UI-UX-Pro-Max 的無障礙準則實測後加深。停用狀態另用 TEXT_DISABLED ——
# 停用的東西本來就該看起來不能用，對比度規範也不要求它。
# 冷調之後重新量過：白底 5.31、底色 4.90、GREY_SOFT 上 4.72，三處都 ≥ 4.5。
TEXT_3 = "#646C78"
TEXT_DISABLED = "#9AA3AE"

# 語意色一律在白底、灰底、自己的淺色底上都 ≥ 4.5:1（pill 的字就是印在淺色底上）。
# 色相不變，只是同色系深一階；匯出（export/*）用的是同一組值。
PRIMARY = "#1967D2"
# 主色漸層的亮端（上／左）。白字在它上面 4.64:1，仍然 ≥ 4.5。
PRIMARY_TOP = "#2672DC"
PRIMARY_HOVER = "#185ABC"
PRIMARY_PRESS = "#174EA6"
PRIMARY_SOFT = "#E8F0FE"
PRIMARY_RING = "#A8C7FA"

GREEN = "#137333"
GREEN_SOFT = "#E6F4EA"
AMBER = "#A85A00"
AMBER_ACCENT = "#F9AB00"
AMBER_SOFT = "#FEF7E0"
RED = "#C5221F"
RED_SOFT = "#FCE8E6"
GREY = "#646C78"
GREY_SOFT = "#EFF2F6"

# 語意對應
SOURCE_COLORS = {
    "extracted": (GREEN, GREEN_SOFT, "Extracted"),
    "inferred": (AMBER, AMBER_SOFT, "Inferred"),
    "missing": (GREY, GREY_SOFT, "Missing"),
}

# 佐證來源的顏色。刻意**不**共用 SOURCE_COLORS：那組講的是「AI 怎麼得到這個值」
# （抄的還是推的），這組講的是「這個值有沒有人確認過」。兩件事不同，
# 混用會讓「Extracted + 只有文件佐證」看起來像已經有人背書。
#
# 靛色（不是綠也不是琥珀）：綠色代表「已對回原文」，琥珀代表「請多看一眼」，
# 文件佐證兩者都不是 —— 它確實對得回原文，但對回的是一份文件不是一個人。
INDIGO = "#3F51B5"
INDIGO_SOFT = "#E8EAF6"
EVIDENCE_KIND_COLORS = {
    "interview": (PRIMARY, PRIMARY_SOFT, "逐字稿"),
    "document": (INDIGO, INDIGO_SOFT, "參考文件"),
}
SEVERITY_COLORS = {
    "high": (RED, RED_SOFT, "High"),
    "medium": (AMBER, AMBER_SOFT, "Medium"),
    "low": (GREY, GREY_SOFT, "Low"),
}
# 依 rank 上色，不依 label —— 詞彙表由組織自訂（config/priority_scheme.json），
# 寫死 "Must Have" 之後換成「必要」就全部退回灰色，而且不會報錯。
PRIORITY_RANK_COLORS = {
    1: (RED, RED_SOFT),
    2: (AMBER, AMBER_SOFT),
    3: (GREY, GREY_SOFT),
}
# 詞彙表以外的自訂值。用中性灰，不佔用任何一個分級的語意。
PRIORITY_CUSTOM_COLORS = (TEXT_2, GREY_SOFT)

# 卡片外框的語意色。**框線本身就是訊號**：預設狀態不畫框，只有需要多看
# 一眼的狀態才畫。每張卡片都有框的話，「這張要注意」就失去意義 ——
# 使用者看到的是一堆盒子，不是三個提醒。
BORDER_NONE = "transparent"
BORDER_INFERRED = "#F2D9A0"       # AI 推導：請過目
BORDER_CONFIRMED = "#C4E3CE"      # 已確認：可以放心
BORDER_DOCUMENT = "#C5CAE9"       # 只有文件佐證：未經訪談確認

# 舊 key 保留給既有專案檔與尚未改寫的呼叫端。
PRIORITY_COLORS = {
    "Must Have": (RED, RED_SOFT),
    "Should Have": (AMBER, AMBER_SOFT),
    "Nice to Have": (GREY, GREY_SOFT),
}


def priority_colors(rank: int) -> tuple:
    """rank -> (前景, 背景)。認不出來的 rank 一律用自訂色。"""
    return PRIORITY_RANK_COLORS.get(int(rank or 0), PRIORITY_CUSTOM_COLORS)

# --------------------------------------------------------------------------
# Metrics
#
# 所有尺寸都是「邏輯像素」。開啟 AA_EnableHighDpiScaling 後 Qt 會依螢幕 DPI 換算，
# 所以這裡**不要改用 pt**（會變成雙重縮放，在 150% 螢幕上大到離譜）。
#
# UI_SCALE 是使用者偏好的額外縮放，與 DPI 無關 —— DPI 管的是「同樣大小在不同螢幕
# 上看起來一樣」，UI_SCALE 管的是「我就是想要更大」。兩者要分開，混在一起會失控。
# --------------------------------------------------------------------------
UI_SCALE = 1.0

# 基準值（UI_SCALE = 1.0 時）。apply_scale() 一律從這裡重算，
# 不從當前值再乘，否則反覆調整會累積誤差。
_BASE_SPACING = (4, 8, 12, 16, 24, 32)
_BASE_RADIUS = (12, 8, 999)
# 正文 14px：URD 是長時間閱讀的文件，13px 對多數人偏小。
# XS 保留 11px —— 那是標籤與徽章，不是內文。
# 最小一階 12px：11px 的 pill 與小標低於可讀下限（UI-UX-Pro-Max：正文不得 < 12px）。
_BASE_FONT = (12, 13, 14, 16, 20, 26)

# **閱讀字級與 UI chrome 字級刻意分開。**
# 內文是要一句一句讀完的，chrome（按鈕、pill、表頭）是要一眼掃過的，
# 兩者的最佳字級本來就不同。共用同一個 token 的結果是「內文想大一點」
# 會連按鈕標籤一起放大，於是誰都不敢調 —— 這正是內文卡在 14px 的原因。
_BASE_FONT_READ = 16

# 內文行寬上限。中文排版的舒適區是每行 30–45 全形字，超過 50 之後
# 眼睛回行容易找錯行。760px @ 16px ≈ 42 全形字。
#
# 這是 **max 不是 min**：1280 的筆電上中欄本來就只有 ~600px，這個上限
# 根本不會生效，只有寬螢幕才會被收斂。換句話說三窗格從來不是問題，
# 「中欄無條件吃掉所有剩餘寬度」才是。
_BASE_READ_MAX = 760
# 收起側欄之後放寬的上限與級距。收起側欄是一個明確的「我要更多空間」的
# 手勢，畫面不回應那兩顆按鈕在寬螢幕上就等於沒有作用。
# 900px @ 16px ≈ 54 全形字 —— 舒適區（30–45）的上緣，還讀得下去；
# 再寬就退回「一行 80 個字」那個被抱怨的問題了。
_BASE_READ_MAX_ROOMY = 900
_BASE_READ_STEP = 70

# **紙的寬度 ≠ 文字的行寬。** 一張印刷頁本來就有頁邊距：白紙盡量寬
# （灰底因此變少），但紙裡的內容欄仍然守著行寬上限，多出來的成為頁邊距。
# 白底變大、每行字數不變 —— 這是「灰底佔比太大」與「行寬不能再寬」
# 這兩個互相衝突的要求唯一能同時滿足的解。
_BASE_PAPER_MAX = 1120
_BASE_PAPER_STEP = 110
# 含表格與流程圖的章節（Requirement List / Detail）另給一組上限：
# 那些內容不是拿來逐字讀的，硬套 760 只會逼出橫向捲軸。
_BASE_READ_MAX_WIDE = 1100
# **文件檢視器的紙寬**：Transcript 與 Export 預覽。它們是「一份要讀的文件」，
# 不是工作區 —— 行號欄（68）＋ 760 的行寬 ＋ 兩側內距，920 剛好裝得下，
# 再寬就退回「一行 80 個字」（2026-10-14 UI/UX 審查：寬螢幕上被拉得太長）。
_BASE_DOC_MAX = 920

# 佐證面板的寬度區間。閱讀欄有上限，所以寬螢幕上一定會剩下空間 ——
# 與其全部變成灰底，不如給右欄：佐證是 context 不是 measure，
# 330px 的面板裡 14px 的引文一行只有 20 個字，讀起來一樣不舒服。
# 佐證面板刻意偏窄：引文通常只有一兩句，而省下來的寬度給白紙更有用。
_BASE_EVIDENCE_W = 260
_BASE_EVIDENCE_W_MAX = 320
# 視窗窄的時候反過來：佐證面板讓寬度給白紙。1100px 的視窗（最小尺寸）下
# 兩個側欄就吃掉 510px，紙放不下就會冒出水平捲軸 —— 那是 §6.9 明文禁止
# 的東西。引文通常只有一兩句，窄一點仍然讀得完；紙放不下則是整頁都歪掉。
_BASE_EVIDENCE_W_MIN = 200

S1, S2, S3, S4, S5, S6 = _BASE_SPACING
R_CARD, R_INPUT, R_PILL = _BASE_RADIUS
FS_XS, FS_SM, FS_MD, FS_LG, FS_XL, FS_XXL = _BASE_FONT
FS_READ = _BASE_FONT_READ
READ_MAX, READ_MAX_WIDE = _BASE_READ_MAX, _BASE_READ_MAX_WIDE
DOC_MAX = _BASE_DOC_MAX
# AI Analysis 工作台（2026-10-14）：整頁 1200（要放分數環＋2×2 分項＋下一步），
# 長文字卡片 1040（修正卡片、追問清單、可能解法）。卡片裡的段落仍然各自
# 封頂在 READ_MAX —— 卡片寬是版面，行寬是閱讀，兩件事。
# 2026-10-15：跟 CARD_MAX 一樣寬。原本 1200，審查總覽比下面幾節寬 160px、右緣對不齊
# （使用者回報）。整頁跟卡片同寬，每一節的左右緣自然切齊。
_BASE_ANALYSIS_MAX = 1040
_BASE_CARD_MAX = 1040
ANALYSIS_MAX = _BASE_ANALYSIS_MAX
CARD_MAX = _BASE_CARD_MAX
# Export 的設定欄（2026-10-15）：固定寬、預覽吃剩下的，跟列印對話框同一個比例。
_BASE_EXPORT_PANEL_W = 400
EXPORT_PANEL_W = _BASE_EXPORT_PANEL_W
READ_MAX_ROOMY, READ_STEP = _BASE_READ_MAX_ROOMY, _BASE_READ_STEP
PAPER_MAX, PAPER_STEP = _BASE_PAPER_MAX, _BASE_PAPER_STEP
EVIDENCE_W, EVIDENCE_W_MAX = _BASE_EVIDENCE_W, _BASE_EVIDENCE_W_MAX
EVIDENCE_W_MIN = _BASE_EVIDENCE_W_MIN

# 行高。**注意：QSS 沒有 line-height**，`setStyleSheet("line-height:...")`
# 會被 Qt 靜默忽略（實測同一段文字加不加那一行，渲染高度完全一樣）。
# 只有 rich text 的 CSS 子集吃這個屬性，所以這個 token 唯一的正確用法是
# 走 `ui/widgets/common.rich_body()`。寫進 QSS 等於寫在註解裡。
LH = 1.65

# 使用者可選的縮放級距。做成離散選項而非任意數值：
# 滑桿會讓人反覆微調卻永遠不滿意，四個明確的級距反而更快找到舒服的設定。
SCALE_STEPS = [1.0, 1.15, 1.3, 1.5]
SCALE_LABELS = {1.0: "標準", 1.15: "大", 1.3: "特大", 1.5: "最大"}


def sp(v: float) -> int:
    """把一個基準像素值換算成目前縮放下的值。

    所有寫死的尺寸（欄寬、列高、對話框大小）都必須經過它，
    否則放大字級後文字會撐爆固定寬度的側欄。
    """
    return max(1, int(round(v * UI_SCALE)))


def apply_scale(factor: float) -> float:
    """重算所有尺寸常數。**必須在建立任何 widget 之前呼叫。**

    widget 是在建構時讀取 T.FS_MD 這類模組變數，事後改動不會回溯生效，
    所以切換縮放的作法是重建整個視窗（見 ui/app.py 的 rebuild_window）。
    """
    global UI_SCALE, S1, S2, S3, S4, S5, S6, R_CARD, R_INPUT, R_PILL
    global FS_XS, FS_SM, FS_MD, FS_LG, FS_XL, FS_XXL
    global FS_READ, READ_MAX, READ_MAX_WIDE, EVIDENCE_W, EVIDENCE_W_MAX
    global EVIDENCE_W_MIN
    global READ_MAX_ROOMY, READ_STEP, PAPER_MAX, PAPER_STEP, DOC_MAX, ANALYSIS_MAX, CARD_MAX
    global EXPORT_PANEL_W

    UI_SCALE = max(0.8, min(2.0, float(factor or 1.0)))
    S1, S2, S3, S4, S5, S6 = (sp(v) for v in _BASE_SPACING)
    r_card, r_input, r_pill = _BASE_RADIUS
    R_CARD, R_INPUT, R_PILL = sp(r_card), sp(r_input), r_pill    # pill 保持 999
    FS_XS, FS_SM, FS_MD, FS_LG, FS_XL, FS_XXL = (sp(v) for v in _BASE_FONT)
    FS_READ = sp(_BASE_FONT_READ)
    # 行寬上限要跟著字級一起放大，否則調到「最大」時每行的字數反而變少，
    # 使用者把字調大是想看得清楚，不是想每行只剩 28 個字。
    READ_MAX, READ_MAX_WIDE = sp(_BASE_READ_MAX), sp(_BASE_READ_MAX_WIDE)
    EVIDENCE_W, EVIDENCE_W_MAX = sp(_BASE_EVIDENCE_W), sp(_BASE_EVIDENCE_W_MAX)
    EVIDENCE_W_MIN = sp(_BASE_EVIDENCE_W_MIN)
    READ_MAX_ROOMY, READ_STEP = sp(_BASE_READ_MAX_ROOMY), sp(_BASE_READ_STEP)
    PAPER_MAX, PAPER_STEP = sp(_BASE_PAPER_MAX), sp(_BASE_PAPER_STEP)
    DOC_MAX = sp(_BASE_DOC_MAX)
    ANALYSIS_MAX = sp(_BASE_ANALYSIS_MAX)
    CARD_MAX = sp(_BASE_CARD_MAX)
    EXPORT_PANEL_W = sp(_BASE_EXPORT_PANEL_W)
    return UI_SCALE

# **微軟正黑體排第一，不是 Noto Sans TC**（2026-09-04 使用者指定）。
#
# 兩者都是可讀的黑體，差別不在好壞而在一致性：PDF 與 DOCX 匯出用的就是
# 微軟正黑體（`export/pdf_writer.py`、`export/docx_writer.py`），而使用者
# 是拿匯出的檔案去面對主管的。介面跟產出用同一套字，看起來才是同一個
# 工具做的東西。
#
# 順序有實際差別：Noto Sans TC 是 Google 字型，一般 Windows 沒有內建，
# 但**有裝的機器上它會贏**——使用者就是這樣看出來介面跟 PDF 不一樣的。
# 後面幾個留著是給沒有正黑體的環境（macOS 的 PingFang、Linux 的 Noto）。
# 2026-10-15 使用者要求換成 Noto Sans TC（設計預覽用的那一套）。**字型檔隨程式散佈**
# （`fonts/NotoSansTC-VF.ttf`，SIL OFL 1.1，授權檔在旁邊），`load_fonts()` 在啟動時
# 載入 —— 公司電腦多半沒裝 Noto，靠系統的話介面會在不同電腦上長得不一樣。
# 實測（2026-10-15）：從檔案載入的可變字型在 Qt 5.15 有 Regular 與 Bold 兩個樣式，
# 400／600／700 都畫得正確（拿改名的副本測，排除系統已安裝的干擾）。
# 2026-10-20 介面改回**微軟正黑體第一**（匯出不動，仍是 Noto）。公司那台系統另外裝了
# 一份 Noto Sans TC，Qt 5 用 GDI 畫它，筆畫細、看起來像新細明體；同一台機器上 Word
# 與瀏覽器（DirectWrite）畫 Noto 卻很好 —— 使用者回報「匯出的字很好，工具的字像細明體」。
# 使用者在自己那台看過 `tools/font_check.py --samples` 的五種畫法後選了正黑體 GDI：
# 它是 Windows 內建、為螢幕 hinting 過的字型，每台公司電腦畫出來都一樣。
# Noto 字型檔照樣載入（`load_fonts()`），因為 PDF 匯出走 QTextDocument，需要它。
FONT_UI = '"Microsoft JhengHei", "Noto Sans TC", "PingFang TC", sans-serif'
FONT_MONO = '"Cascadia Mono", "Consolas", "Noto Sans Mono", monospace'
# **給 HTML 的 `style="…"` 屬性用的版本。** 上面那個字串裡有雙引號，
# 塞進雙引號界定的 HTML 屬性會把屬性提早結束掉，Qt 於是把整條宣告丟掉 ——
# 不報錯，只是字型悄悄變回預設的比例字型。2026-09-17 才發現逐字稿的行號欄
# **從來沒有真的是等寬字**：`T1-0001` 用 14px 比例字型渲染是 54px，
# 欄寬放不下就在連字號處斷行，畫面上看到 `T1-` 與 `0001` 拆成兩行。
# 單引號在雙引號屬性裡是合法的，QSS 也照樣吃。
FONT_MONO_HTML = "'Cascadia Mono', 'Consolas', 'Noto Sans Mono', monospace"
# 跟 FONT_UI 同一份候選清單，給 QFont.setFamilies() 用（見 app_font()）。
FONT_UI_FAMILIES = ["Microsoft JhengHei", "Noto Sans TC", "PingFang TC", "Noto Sans CJK TC"]

FONT_FILES = ("NotoSansTC-VF.ttf",)
_FONTS_LOADED = []


def load_fonts() -> list:
    """把隨程式散佈的字型載入 Qt（只做一次）。回傳載入成功的字型家族。

    要在 QApplication 建好之後呼叫；`app_font()` 會順便呼叫，所以 main.py 與
    每一支驗收工具都不必另外記得。載入失敗（檔案不在、打包漏收）不拋錯 ——
    字型清單的下一個（微軟正黑體）會接手，只是長相跟設計不同。"""
    if _FONTS_LOADED:
        return _FONTS_LOADED[0]
    fams = []
    try:
        from PyQt5.QtGui import QFontDatabase
        from core.project import resource_path
        for name in FONT_FILES:
            fid = QFontDatabase.addApplicationFont(resource_path("fonts", name))
            if fid >= 0:
                fams += list(QFontDatabase.applicationFontFamilies(fid))
    except Exception:                                     # noqa: BLE001
        pass
    _FONTS_LOADED.append(fams)
    return fams


def app_font(size: int = 0):
    """app 層級的預設字型，`QFont.setFamilies()` 帶完整候選清單。

    **這裡以前是一個看起來在做候選、其實只取第一個的死迴圈**：

        for name in ("Noto Sans TC", "Microsoft JhengHei", ...):
            f.setFamily(name)
            break

    `break` 在第一輪就跳出，等於 `f.setFamily("Noto Sans TC")`。多數
    Windows 機器沒裝 Noto Sans TC（那是 Google Font，不隨系統或 Office
    附帶），Qt 找不到指定字型就退回它自己的預設替代字型——不是清單裡的
    下一個候選，是完全繞過清單。而 QSS 的 `font-family` 屬性本來就會
    正確依序 fallback，於是同一個 app 裡吃 QSS 的元件顯示 Microsoft
    JhengHei、吃這個 QFont 物件的顯示別的字，兩者長得不一樣；使用者拿去
    跟匯出的 HTML（在瀏覽器裡渲染，瀏覽器的字型 fallback 從來沒壞過）比，
    自然覺得「工具的字跟 Export 的字不一樣」（2026-09-04 回報）。

    `QFont.setFamilies()`（Qt 5.13+，這裡用的是 5.15）才是做「依序找第一個
    裝了的字型」這件事該用的 API。
    """
    from PyQt5.QtGui import QFont
    load_fonts()
    f = QFont()
    f.setFamilies(FONT_UI_FAMILIES)
    f.setPixelSize(size or FS_MD)
    # **強制邊緣平滑，不跟著 Windows 的設定走**（2026-10-20 公司實測）。
    # Qt 5 在 Windows 上用 GDI 畫字，品質預設是 DEFAULT_QUALITY —— 意思是
    # 「照系統的『字型平滑』設定」。遠端桌面／VDI 常把它關掉，於是微軟正黑體
    # 畫成沒有平滑的鋸齒邊，看起來像新細明體，而 Word 與瀏覽器（DirectWrite，
    # 自己決定要不要平滑）同一台機器上卻是正常的 —— 使用者回報「匯出的字很好，
    # 工具的字像細明體」就是這個。PreferAntialias 讓 Qt 改用
    # ANTIALIASED_QUALITY（不管系統設定都做灰階平滑）。系統有開 ClearType 時
    # Qt 照樣用 ClearType，所以開發機上看不出差別。
    # 不帶字型的 `QFont()` 與 `QFont(widget.font())` 都從這裡繼承，QSS 的
    # font-family / font-size 也不會把它蓋掉（`uitest_readability` 第 8 項守著）。
    f.setStyleStrategy(QFont.PreferAntialias)
    return f


def font_smoothing_status() -> str:
    """一行字：這台 Windows 的字型平滑有沒有開、是不是遠端桌面。

    印在 `--selftest` / `--report` 的開頭。字看起來像細明體的時候，
    這一行就能分辨是「系統關掉了平滑」還是「字型根本沒對到」（2026-10-20）。
    讀不到（非 Windows、API 失敗）回空字串，不拋錯 —— 這是診斷輸出。"""
    try:
        import ctypes
        u = ctypes.windll.user32
        on = ctypes.c_int(0)
        u.SystemParametersInfoW(0x004A, 0, ctypes.byref(on), 0)        # SPI_GETFONTSMOOTHING
        kind = ctypes.c_uint(0)
        u.SystemParametersInfoW(0x200A, 0, ctypes.byref(kind), 0)      # SPI_GETFONTSMOOTHINGTYPE
        remote = bool(u.GetSystemMetrics(0x1000))                      # SM_REMOTESESSION
    except Exception:                                                  # noqa: BLE001
        return ""
    smooth = ("ClearType" if kind.value == 2 else "標準") if on.value else "關閉（程式會自己做平滑）"
    return "字型平滑：%s　·　遠端桌面：%s" % (smooth, "是" if remote else "否")


def palette():
    """明確的淺色調色盤。**這一行不設，整個 app 在深色 Windows 上會壞掉。**

    Qt 的 Fusion style 是從**系統調色盤**取色的。使用者的 Windows 開深色
    模式時，任何沒有被我們的 QSS 明確蓋到的表面都會用系統的深色 ——
    而 QSS 蓋不到的地方比想像的多：QComboBox 彈出的清單（它是另一個
    top-level 視窗）、QMessageBox、QInputDialog、tooltip、右鍵選單、
    QFileDialog。

    2026-09-02 使用者回報「優先級下拉選單是黑色的、選不到」，根因就是這個。
    整個產品的視覺設計是一套淺色系統（§6.1），沒有第二套；與其逐個 widget
    補 QSS，不如把調色盤一次釘死。

    色碼一律取自本模組的 token（鐵則 9），不要在這裡另外寫死顏色。
    """
    from PyQt5.QtGui import QColor, QPalette
    p = QPalette()
    c = QColor
    p.setColor(QPalette.Window, c(BG))
    p.setColor(QPalette.WindowText, c(TEXT))
    p.setColor(QPalette.Base, c(SURFACE))
    p.setColor(QPalette.AlternateBase, c(SURFACE_ALT))
    p.setColor(QPalette.Text, c(TEXT))
    p.setColor(QPalette.Button, c(SURFACE))
    p.setColor(QPalette.ButtonText, c(TEXT))
    p.setColor(QPalette.BrightText, c(RED))
    p.setColor(QPalette.Highlight, c(PRIMARY_SOFT))
    p.setColor(QPalette.HighlightedText, c(TEXT))
    p.setColor(QPalette.Link, c(PRIMARY))
    p.setColor(QPalette.LinkVisited, c(PRIMARY_PRESS))
    p.setColor(QPalette.ToolTipBase, c(SURFACE))
    p.setColor(QPalette.ToolTipText, c(TEXT))
    p.setColor(QPalette.PlaceholderText, c(TEXT_3))
    # Disabled 也要給，否則深色系統下「不能按的按鈕」會變成黑底黑字。
    for role, col in ((QPalette.Text, TEXT_3), (QPalette.ButtonText, TEXT_3),
                      (QPalette.WindowText, TEXT_3), (QPalette.Base, GREY_SOFT),
                      (QPalette.Button, GREY_SOFT), (QPalette.Highlight, GREY_SOFT),
                      (QPalette.HighlightedText, TEXT_3)):
        p.setColor(QPalette.Disabled, role, c(col))
    return p


# 按鈕階層。`QPushButton` 的 objectName 只能是這幾個（或空字串＝預設的
# Secondary）。`tools/uitest_editing.py` 走過整個工作台確認沒有例外 ——
# 一個拼錯的 objectName 不會拋錯，只會讓那顆按鈕悄悄退回預設樣式。
BUTTON_TIERS = {
    "Primary": "primary",
    "": "secondary", "Secondary": "secondary", "Pill": "secondary",
    "PillPrimary": "secondary", "Ghost": "secondary", "Segment": "secondary",
    "Step": "secondary",
    "Link": "tertiary",
    "Danger": "destructive",
}


def check_image() -> str:
    """畫一個白色的勾，存成 PNG，回傳路徑（給 QSS 的 `image: url()` 用）。

    **不用 SVG**：那要靠 Qt 的 qsvg 外掛，打包後有沒有被收進去沒有人驗過
    （§10 第 1 項）。PNG 是 Qt 內建就讀得懂的格式。畫成 2 倍大，
    QSS 會縮到 indicator 的大小，高 DPI 螢幕上才不會糊。

    寫在 `user_dir()`（鐵則 8），失敗回空字串 —— 呼叫端退回實心方塊。
    只在有 QGuiApplication 時才畫：QPixmap 需要它，而 `qss()` 也會在
    沒有 GUI 的工具裡被呼叫。
    """
    try:
        import os
        from PyQt5.QtCore import QPointF, Qt
        from PyQt5.QtGui import QColor, QGuiApplication, QImage, QPainter, QPen
        if QGuiApplication.instance() is None:
            return ""
        from core.project import user_dir
        d = os.path.join(user_dir(), "cache")
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, "check_v1.png")
        if not os.path.exists(path):
            img = QImage(32, 32, QImage.Format_ARGB32)
            img.fill(Qt.transparent)
            p = QPainter(img)
            p.setRenderHint(QPainter.Antialiasing)
            pen = QPen(QColor("#FFFFFF"), 4.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
            p.setPen(pen)
            p.drawPolyline(QPointF(7.5, 16.5), QPointF(13.5, 22.5), QPointF(24.5, 10.0))
            p.end()
            if not img.save(path, "PNG"):
                return ""
        return path.replace("\\", "/")
    except Exception:                                          # noqa: BLE001
        return ""


def _check_qss() -> str:
    path = check_image()
    return ('image: url("%s");' % path) if path else ""


def arrow_image() -> str:
    """下拉箭頭（灰色 chevron）的 PNG 路徑，畫法與失敗退路同 `check_image()`。

    **以前用 border 拼三角形**（`border-top: 5px solid; border-left/right:
    transparent`）。那在這台 Windows 的 Fusion 上畫出來是一條深色橫槓
    「▬」，不是三角形 —— 每一個下拉選單都長這樣，截圖裡一直看得到
    （2026-10-14 審查時發現）。畫不出 PNG 時仍退回那個寫法。
    """
    try:
        import os
        from PyQt5.QtCore import QPointF, Qt
        from PyQt5.QtGui import QColor, QGuiApplication, QImage, QPainter, QPen
        if QGuiApplication.instance() is None:
            return ""
        from core.project import user_dir
        d = os.path.join(user_dir(), "cache")
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, "chevron_v1.png")
        if not os.path.exists(path):
            img = QImage(24, 24, QImage.Format_ARGB32)
            img.fill(Qt.transparent)
            p = QPainter(img)
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QPen(QColor(TEXT_2), 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPolyline(QPointF(6.0, 9.0), QPointF(12.0, 15.0), QPointF(18.0, 9.0))
            p.end()
            if not img.save(path, "PNG"):
                return ""
        return path.replace(chr(92), "/")
    except Exception:                                          # noqa: BLE001
        return ""


def _arrow_qss() -> str:
    path = arrow_image()
    if path:
        return 'image: url("%s"); width: 12px; height: 12px; margin-right: 8px;' % path
    return ("image: none; width: 0px; height: 0px; border-left: 4px solid transparent;"
            " border-right: 4px solid transparent; border-top: 5px solid %s;"
            " margin-right: 8px;" % TEXT_2)


def primary_button_qss() -> str:
    """Primary 按鈕的整組規則。**全域 QSS 與 `common.reading_column()` 共用這一份。**

    為什麼要抽出來（2026-10-14 使用者回報「Intake 右下角按鈕看不到文字」）：
    Qt 的 widget 層級樣式表**不論特異性，一律蓋過** application 層級的。
    `reading_column()` 在欄上寫了一句不帶選擇器的 `background:transparent`，
    它會套到欄裡每一個子孫 —— 包括 Primary 按鈕。於是按鈕變透明、白字疊在
    白底上，而且不拋錯。Secondary／Link 本來就是透明底、深色字，所以一直沒
    人發現；Intake 頁尾是第一顆放進閱讀欄的 Primary。

    所以閱讀欄的樣式表要把這一組再宣告一次（同一張樣式表裡，帶選擇器的
    規則勝過不帶的）。兩邊抄兩份遲早會不一致，所以只有這一份。
    `uitest_editing.test_primary_visible` 取樣每一顆 Primary 的底色。
    """
    return """
QPushButton#Primary {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 %(primary_top)s, stop:1 %(primary)s);
    color: #FFFFFF; border: 1px solid %(primary)s; font-weight: 600;
    padding: 9px 22px;
}
QPushButton#Primary:hover   { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 %(primary)s, stop:1 %(primary_h)s); border-color: %(primary_h)s; }
QPushButton#Primary:pressed { background: %(primary_p)s; border-color: %(primary_p)s; }
QPushButton#Primary:disabled{ background: #C8CCD0; border-color: #C8CCD0; color: #FFFFFF; }
QPushButton#Primary[kbFocus="true"] { background: %(primary_p)s; border: 1px solid %(text)s; }
""" % dict(primary=PRIMARY, primary_h=PRIMARY_HOVER, primary_p=PRIMARY_PRESS, text=TEXT,
           primary_top=PRIMARY_TOP)


def card_qss() -> str:
    """卡片的白底。**閱讀欄的樣式表要再宣告一次**，理由同 `primary_button_qss()`：
    閱讀欄那句「透明」會蓋掉全域 QSS 的 `QFrame#Card`，卡片於是只剩框線、
    底色跟頁面一樣（2026-10-14 使用者回報 Intake「每個區塊的白底不見了」）。"""
    return """
QFrame#Card { background: %(s)s; border: 1px solid %(b)s; border-radius: %(r)dpx; }
QFrame#CardFlat { background: %(s)s; border: 1px solid %(b)s; border-radius: %(r)dpx; }
""" % dict(s=SURFACE, b=BORDER, r=R_CARD)


def tooltip_qss() -> str:
    """提示框的樣子。**全域 QSS 與任何寫了 `* { }` 的容器共用這一份。**

    2026-10-15 使用者回報：URD 表格、AI 結論摘要這些地方 hover 出來的說明是
    **黑底**。根因跟 `primary_button_qss()` 是同一類：Qt 會把持有 tooltip 的
    widget **連同它所有祖先**的樣式表套到提示框上，而且一律蓋過全域 QSS。
    `reading_column()` 那一句 `* { background: transparent; }` 也套到了提示框
    —— 一個透明的頂層視窗畫出來就是黑的。實測工作台 214 個 tooltip 全部黑底，
    只有 ⓘ 的（`InlineInfo` 不傳 widget）是白的。

    同一張樣式表裡 `QToolTip`（型別選擇器）的特異性高於 `*`，所以在那張表裡
    再宣告一次就蓋得回來。`uitest_readability` 第 7 項量提示框的**底色**。"""
    return """
QToolTip { background: %(s)s; color: %(t)s; border: 1px solid %(b)s;
    padding: 6px 9px; border-radius: %(r)dpx; font-size: %(fs)dpx; }
""" % dict(s=SURFACE, t=TEXT, b=BORDER, r=R_INPUT, fs=FS_SM)


def with_tip(decls: str) -> str:
    """不帶選擇器的樣式（`background: transparent;` 這類）**一律走這裡**。

    不帶選擇器的宣告會套到這個 widget 與它所有子孫 —— 也包括子孫的提示框
    （Qt 把持有者與祖先的樣式表套到提示框上）。`background: transparent`
    套到提示框，那個頂層視窗就畫成**黑的**（2026-10-15 使用者回報）。

    寫成 `* { … }` 的套用範圍跟裸宣告一模一樣（實測：兩者都會往下傳），
    但後面可以接規則 —— 裸宣告後面一接規則，整張樣式表會被 Qt 靜默丟掉。
    接上 `tooltip_qss()`，提示框就蓋得回淺色。`selfcheck` 的契約守著：
    裸宣告裡有 background 就不准直接傳給 setStyleSheet。"""
    return "* { %s }" % decls.strip() + tooltip_qss()


def qss() -> str:
    return """
* { font-family: %(font)s; }

QWidget { background: %(bg)s; color: %(text)s; font-size: %(fs_md)dpx; }
QLabel { background: transparent; }
QMainWindow, QDialog { background: %(bg)s; }

/* ---------- 通用容器 ---------- */
QFrame#Card {
    background: %(surface)s; border: 1px solid %(border)s; border-radius: %(r_card)dpx;
}
QFrame#CardFlat { background: %(surface)s; border: 1px solid %(border)s; border-radius: %(r_card)dpx; }
QFrame#Divider { background: %(divider)s; border: none; max-height: 1px; min-height: 1px; }
QFrame#VDivider { background: %(divider)s; border: none; max-width: 1px; min-width: 1px; }
QWidget#Panel { background: %(surface)s; }
QWidget#Rail  { background: %(chrome)s; border-right: 1px solid %(border)s; }
QWidget#RailRight { background: %(chrome)s; border-left: 1px solid %(border)s; }

/* ---------- 文字 ---------- */
QLabel#H1 { background: transparent; font-size: %(fs_xxl)dpx; font-weight: 600; color: %(text)s; }
QLabel#H2 { background: transparent; font-size: %(fs_xl)dpx;  font-weight: 600; color: %(text)s; }
QLabel#H3 { background: transparent; font-size: %(fs_lg)dpx;  font-weight: 600; color: %(text)s; }
QLabel#Label { background: transparent; font-size: %(fs_sm)dpx; font-weight: 600; color: %(text2)s; }
QLabel#Overline { background: transparent;
    font-size: %(fs_xs)dpx; font-weight: 700; color: %(text2)s; letter-spacing: 1px;
}
QLabel#Muted { background: transparent; color: %(text2)s; font-size: %(fs_sm)dpx; }
QLabel#Faint { background: transparent; color: %(text3)s; font-size: %(fs_sm)dpx; }
QLabel#Body  { color: %(text)s; font-size: %(fs_md)dpx; }
QLabel#Mono  { font-family: %(mono)s; color: %(text2)s; font-size: %(fs_sm)dpx; }

/* ---------- 按鈕 ---------- */
QPushButton {
    background: %(surface)s; color: %(text)s; border: 1px solid %(border)s;
    border-radius: %(r_input)dpx; padding: 7px 16px; font-size: %(fs_md)dpx;
}
/* hover / pressed 一律限定 `:enabled`。**Qt 的 `:hover` 對停用的 widget
   照樣生效**，不加這個限定的話，停用的按鈕滑過去會亮起來 —— 那是在說
   「我可以按」，而它按了不會有任何反應。 */
QPushButton:hover:enabled  { background: %(grey_soft)s; }
QPushButton:pressed:enabled{ background: %(divider)s; }
QPushButton:disabled { color: %(text_dis)s; background: %(surface)s; border-color: %(divider)s; }

%(primary_rules)s

QPushButton#Secondary {
    background: transparent; color: %(primary)s; border: 1px solid %(primary)s; font-weight: 600;
}
QPushButton#Secondary:hover { background: %(primary_soft)s; }

/* 靜止時也要有邊界：完全無框無底的按鈕在截圖裡跟純文字沒有分別，
   使用者只能靠滑鼠移過去才會發現它可以點。用 divider 這種極淡的顏色，
   讓它看起來像「有一顆按鈕在那裡」而不是搶戲——這一層的按鈕
   （移除、複製 Markdown…）本來就是次要動作，不需要強邊框。 */
QPushButton#Ghost { background: transparent; border: 1px solid %(divider)s; color: %(text2)s; padding: 6px 10px; }
QPushButton#Ghost:hover { background: %(grey_soft)s; border-color: %(border)s; color: %(text)s; }

QPushButton#Pill {
    border-radius: %(r_pill)dpx; padding: 4px 12px; font-size: %(fs_sm)dpx; color: %(text2)s;
}
QPushButton#Pill:hover:enabled { background: %(grey_soft)s; }
/* **停用的 Pill 必須自己寫一條。** `QPushButton#Pill` 是 ID 選擇器，
   特異性比上面那條 `QPushButton:disabled`（pseudo-class）高，所以它的
   `color` 會把停用色蓋回去 —— 停用的按鈕看起來和能按的一模一樣。
   2026-09-14 使用者回報「最後一筆還是有『下一筆』，點了沒反應」就是這個。 */
QPushButton#Pill:disabled {
    color: %(text_dis)s; background: transparent; border-color: %(divider)s;
}
/* 可勾選的 Pill 用來表示「模式開著」（流程圖編輯器的「連線」「原始碼」）。
   模式看不出開關狀態的話，使用者會以為按鈕沒反應。 */
QPushButton#Pill:checked {
    color: %(primary)s; border-color: %(ring)s; background: %(primary_soft)s; font-weight: 600;
}
/* 分段按鈕（Export 的格式列）：一列相連的小按鈕，可以複選。
   相鄰的兩顆只畫一條邊線（非第一顆不畫左框），頭尾才有圓角。 */
QPushButton#Segment {
    background: %(surface)s; color: %(text2)s; border: 1px solid %(border)s; border-left: none;
    border-radius: 0px; padding: 5px 2px; font-size: %(fs_sm)dpx; min-width: 0px;
}
QPushButton#Segment[pos="first"], QPushButton#Segment[pos="only"] {
    border-left: 1px solid %(border)s;
    border-top-left-radius: %(r_input)dpx; border-bottom-left-radius: %(r_input)dpx;
}
QPushButton#Segment[pos="last"], QPushButton#Segment[pos="only"] {
    border-top-right-radius: %(r_input)dpx; border-bottom-right-radius: %(r_input)dpx;
}
QPushButton#Segment:hover:enabled { background: %(grey_soft)s; }
QPushButton#Segment:checked { background: %(primary_soft)s; color: %(primary)s; font-weight: 600; }
QPushButton#Segment:disabled { color: %(text_dis)s; background: %(surface)s; }
QPushButton#Segment:checked:disabled { background: %(grey_soft)s; color: %(text3)s; }
QPushButton#Segment[kbFocus="true"] { background: %(primary_soft)s; color: %(primary)s; }

/* 流程導覽（AI Analysis 頁首的 ① ② ③ ④）。目前那一步是實心主色，
   一眼看得出「我在哪一步」；其他是透明底灰字。數字是 QPainter 畫的圖示
   （`common.number_qicon`），不是字型字元。 */
/* 左側直排的步驟（2026-10-14 改成跟 URD「章節」同一個形狀）：選中是淡藍底，
   不是實心 —— 直排的四列裡，實心藍會比內容本身還搶眼。文字顏色由
   `AnalysisTab._paint_nav` 設在裡面的 QLabel 上。 */
QPushButton#Step {
    background: transparent; border: 1px solid transparent;
    border-radius: %(r_input)dpx; padding: 0px; text-align: left;
}
QPushButton#Step:hover:enabled { background: %(grey_soft)s; }
QPushButton#Step:checked { background: %(primary_soft)s; }
QPushButton#Step[kbFocus="true"] { border: 1px solid %(primary)s; }

QPushButton#PillPrimary {
    border-radius: %(r_pill)dpx; padding: 4px 12px; font-size: %(fs_sm)dpx;
    color: %(primary)s; border-color: %(ring)s; background: %(primary_soft)s; font-weight: 600;
}
/* ID 選擇器的特異性比上面那條 `QPushButton:hover:enabled` 高，所以那條
   共用的 hover 對這顆完全沒有作用 —— 不自己寫一條的話，這顆按鈕滑過去
   毫無反應，讀起來像一塊不能按的標籤（`Pill:disabled` 是同一個坑）。 */
QPushButton#PillPrimary:hover:enabled  { background: %(ring)s; }
QPushButton#PillPrimary:pressed:enabled{ background: %(ring)s; color: #FFFFFF; }
/* ---------- 按鈕階層（2026-10-14 定案，`BUTTON_TIERS` 是唯一清單）----------
   Primary   一頁一顆的主要動作（匯出、開始分析）
   Secondary 白底框線：預設 QPushButton、Pill（小一號，也當可勾選的開關/格式標籤）、
             Ghost（框線更淡，用在卡片裡的次要動作）
   Link      純文字：跳至該欄位、變更…、複製問題 —— 低權重、就地的動作
   Danger    移除／刪除。**靜止時不畫框**：跟一般按鈕長得一樣的話，
             「移除」與「編輯」並排時只差在字的顏色，很容易按錯。 */
/* Link 用一般字重（2026-10-15 換成 Noto Sans TC 之後）：Qt 5 只看得到這套字型的
   Regular 與 Bold，600 會畫成全粗，右側一排連結比標題還重。藍色已經說明它能按。 */
QPushButton#Link {
    background: transparent; border: 1px solid transparent; color: %(primary)s;
    padding: 4px 6px; font-size: %(fs_sm)dpx; font-weight: 400;
}
QPushButton#Link:hover:enabled { background: %(primary_soft)s; }
QPushButton#Link:pressed:enabled { background: %(ring)s; }
QPushButton#Link:disabled { color: %(text_dis)s; background: transparent; border-color: transparent; }
QPushButton#Danger {
    background: transparent; color: %(red)s; border: 1px solid transparent; padding: 6px 10px;
}
QPushButton#Danger:hover:enabled { background: %(red_soft)s; border-color: %(red_soft)s; }
QPushButton#Danger:pressed:enabled { background: %(red_soft)s; border-color: %(red)s; }
QPushButton#Danger:disabled { color: %(text_dis)s; background: transparent; border-color: transparent; }

/* **開關的「開著」不畫成選中的藍底**（2026-10-14 SaaS 對照審查）。
   側欄開關的文字寫的是「按下去會發生什麼」（隱藏章節），開著的時候卻是
   藍底 —— 看起來像「被選取」，跟文字講的是兩件事。這類開關用
   `plainToggle` 屬性，checked 時長得跟一般 Pill 一樣，狀態只靠文字。 */
QPushButton#Pill[plainToggle="true"]:checked {
    color: %(text2)s; border-color: %(border)s; background: %(surface)s; font-weight: 400;
}

/* ---------- 鍵盤焦點 ----------
   **只在用鍵盤移過去時才畫**（`kbFocus` 屬性由 `common.install_focus_ring()`
   在 Tab 進來時設上）。QSS 的 `:focus` 分不出是滑鼠點的還是 Tab 過去的，
   直接寫 `:focus` 的話每一顆按鈕點完都會留著一圈藍框；而完全不畫的話，
   用鍵盤操作的人不知道現在停在哪一顆（WCAG 2.4.7）。
   每一級都要自己寫一條：ID 選擇器的特異性比通用的那條高。 */
QPushButton[kbFocus="true"],
QPushButton#Secondary[kbFocus="true"], QPushButton#Pill[kbFocus="true"],
QPushButton#PillPrimary[kbFocus="true"], QPushButton#Ghost[kbFocus="true"] {
    border: 1px solid %(primary)s; background: %(primary_soft)s; color: %(primary)s;
}
QPushButton#Link[kbFocus="true"] { background: %(primary_soft)s; border: 1px solid %(ring)s; }
QPushButton#Danger[kbFocus="true"] { background: %(red_soft)s; border: 1px solid %(red)s; }

/* ---------- 輸入 ---------- */
QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QDateEdit, QSpinBox {
    background: %(surface)s; border: 1px solid %(input_border)s; border-radius: %(r_input)dpx;
    padding: 7px 10px; color: %(text)s; selection-background-color: %(primary_soft)s;
    selection-color: %(text)s;
}
QLineEdit:hover, QTextEdit:hover, QComboBox:hover, QDateEdit:hover { border-color: %(input_border_h)s; }
/* 必填還沒填（Upload 頁）。排在 :focus 前面：游標進去打字時換回藍框，
   紅框只負責「你漏了這一格」，不跟輸入中的狀態搶。 */
QLineEdit[missing="true"] { border-color: %(red)s; }
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QDateEdit:focus {
    border: 2px solid %(primary)s; padding: 6px 9px;
}
QLineEdit:disabled, QTextEdit:disabled { background: %(grey_soft)s; color: %(text_dis)s; }

QComboBox::drop-down { border: none; width: 22px; }
QComboBox::down-arrow { %(arrow)s }
QDateEdit::drop-down { border: none; width: 22px; }
QDateEdit::down-arrow { %(arrow)s }
QComboBox QAbstractItemView {
    background: %(surface)s; border: 1px solid %(border)s; border-radius: %(r_input)dpx;
    selection-background-color: %(primary_soft)s; selection-color: %(text)s; padding: 4px;
    outline: none;
}

/* 唯讀顯示：純文字、無輸入框外觀 */
QTextEdit#ReadOnly, QLabel#ReadOnly { background: transparent;
    background: transparent; border: none; padding: 0px; color: %(text)s;
}

/* ---------- 表格 ---------- */
QTableWidget, QTableView {
    background: %(surface)s; border: 1px solid %(border)s; border-radius: %(r_card)dpx;
    gridline-color: transparent; outline: none;
}
QTableWidget::item, QTableView::item {
    border: none; border-bottom: 1px solid %(divider)s; padding: 9px 12px; color: %(text)s;
}
QTableWidget::item:selected, QTableView::item:selected {
    background: %(primary_soft)s; color: %(text)s;
}
QHeaderView::section {
    background: %(surface)s; color: %(text2)s; border: none;
    border-bottom: 1px solid %(border)s; padding: 9px 12px;
    font-size: %(fs_xs)dpx; font-weight: 700;
}
QTableCornerButton::section { background: %(surface)s; border: none; }

/* ---------- 清單 / 樹 ---------- */
QListWidget, QTreeWidget {
    background: transparent; border: none; outline: none;
}
QListWidget::item {
    border-radius: %(r_input)dpx; padding: 8px 10px; color: %(text)s; margin: 1px 0px;
}
QListWidget::item:hover { background: %(grey_soft)s; }
QListWidget::item:selected { background: %(primary_soft)s; color: %(text)s; }

/* ---------- Tab ----------
   分頁列整條是灰的，唯一的分隔線是標題列自己的下邊框（滿版）。
   **`QTabBar { border: none }` 不能省**：documentMode 下 Fusion 會自己畫一條
   `#c8c8c8` 的基線，而它只畫到分頁列的寬度為止（統計條在它右邊）——
   右半邊因此少一條線，看起來就像白色凸出一塊。實測 y=52 的 #c8c8c8
   只到 x=1272。 */
QTabWidget::pane { border: none; background: %(bg)s; }
QTabWidget::tab-bar { left: 20px; }
QTabBar { background: transparent; border: none; }
QTabBar::tab {
    background: transparent; color: %(text2)s; padding: 11px 20px; margin-right: 2px;
    border: none; border-bottom: 2px solid transparent; font-size: %(fs_md)dpx;
}
QTabBar::tab:hover { color: %(text)s; }
QTabBar::tab:selected { color: %(primary)s; border-bottom: 2px solid %(primary)s; }

/* ---------- 捲軸 ---------- */
QScrollArea { border: none; background: transparent; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: #D2D6DA; border-radius: 5px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: #B9BEC3; }
/* 內容不需要捲動時，捲軸是 disabled 的。把它畫成透明而不是隱藏，
   槽寬就永遠保留 —— 否則捲軸一出現一消失，置中的閱讀欄會左右位移 5px，
   換章節時看起來像整個版面在抖（相當於 CSS 的 scrollbar-gutter: stable）。*/
QScrollBar:vertical:disabled { background: transparent; }
QScrollBar::handle:vertical:disabled { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: #D2D6DA; border-radius: 5px; min-width: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0px; width: 0px; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

/* ---------- 其他 ---------- */
QCheckBox { spacing: 8px; color: %(text)s; background: transparent; }
QCheckBox::indicator { width: 16px; height: 16px; border: 1px solid %(input_border)s;
    border-radius: 3px; background: %(surface)s; }
/* **勾選要畫得出勾。** 以前是一塊實心藍方塊，跟「選中的文件」「題目」
   「完成狀態」長得一樣，四種語意共用同一個符號（2026-10-14 UI/UX 審查）。
   勾是程式畫出來的 PNG（`check_image()`），畫不出來就退回實心方塊 ——
   降級可以，壞掉不行。 */
QCheckBox::indicator:checked { background: %(primary)s; border-color: %(primary)s; %(check_img)s }
QCheckBox::indicator:hover { border-color: %(input_border_h)s; }
QCheckBox::indicator:checked:hover { background: %(primary_h)s; border-color: %(primary_h)s; }
/* 停用的勾選框要**看得出**是停用的。上面那條寫死了文字色，所以 Qt 自己的
   停用灰被蓋掉 —— 2026-09-22 Export 頁「PRD 交接註記」沒勾 Markdown 時
   停用，畫面上卻跟能按的一模一樣（與 `Pill:disabled` 同一個坑）。 */
QCheckBox:disabled { color: %(text_dis)s; }
QCheckBox::indicator:disabled { background: %(divider)s; border-color: %(divider)s; }
QCheckBox::indicator:checked:disabled { background: %(text_dis)s; border-color: %(text_dis)s; }
QProgressBar { background: %(divider)s; border: none; border-radius: 3px; height: 6px;
    text-align: center; color: transparent; }
QProgressBar::chunk { background: %(primary)s; border-radius: 3px; }
/* 提示框是**淺色**，跟 ⓘ 點開的小視窗（`common.show_info_popup`）同一個樣子
   （2026-10-15 使用者回報 URD 的 ⓘ「字不是白的、看不清楚」）。
   根因：Qt 把**持有 tooltip 的那個 widget 自己的樣式表**套到提示框上，而 widget
   層級的樣式永遠贏過這裡。URD 的標題寫了不帶選擇器的 `color:` 深色 —— 深色字
   疊上舊版的深色底（#202124）就看不見，實測 27 處。淺色底才是穩的：會被帶過來
   的字色本來就是設計給淺色表面讀的。`uitest_readability` 的 tooltip 對比檢查守著。 */
%(tooltip)s
QSplitter::handle { background: %(border)s; }
QSplitter::handle:horizontal { width: 1px; }
""" % dict(
        tooltip=tooltip_qss(),
        font=FONT_UI, mono=FONT_MONO, bg=BG, surface=SURFACE, surface_alt=SURFACE_ALT,
        border=BORDER, divider=DIVIDER, text=TEXT, text2=TEXT_2, text3=TEXT_3,
        text_dis=TEXT_DISABLED,
        input_border=INPUT_BORDER, input_border_h=INPUT_BORDER_HOVER,
        primary=PRIMARY, primary_h=PRIMARY_HOVER, primary_p=PRIMARY_PRESS,
        primary_top=PRIMARY_TOP, chrome=CHROME,
        primary_soft=PRIMARY_SOFT, ring=PRIMARY_RING, grey_soft=GREY_SOFT,
        red=RED, red_soft=RED_SOFT, check_img=_check_qss(), arrow=_arrow_qss(),
        primary_rules=primary_button_qss(),
        r_card=R_CARD, r_input=R_INPUT, r_pill=R_PILL,
        fs_xs=FS_XS, fs_sm=FS_SM, fs_md=FS_MD, fs_lg=FS_LG, fs_xl=FS_XL, fs_xxl=FS_XXL,
    )
