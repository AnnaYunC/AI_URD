"""Design tokens 與全域 QSS。

所有顏色、間距、字級的單一來源。Widget 內不得再寫死色碼。

PyQt5 限制備忘：
- QSS 不支援 box-shadow -> 層次一律用 1px border + 背景明度差表現。
- focus ring 用 border 換色 + 外圈 1px 模擬，不用 outline。
- 不使用任何 emoji / 裝飾性 Unicode（跨系統字型渲染不一致）。
"""

# --------------------------------------------------------------------------
# Color
# --------------------------------------------------------------------------
BG = "#F8F9FA"
SURFACE = "#FFFFFF"
SURFACE_ALT = "#FAFBFC"
BORDER = "#E0E3E7"
DIVIDER = "#EEF0F2"

TEXT = "#1F2328"
TEXT_2 = "#5F6368"
TEXT_3 = "#9AA0A6"

PRIMARY = "#1A73E8"
PRIMARY_HOVER = "#1765CC"
PRIMARY_PRESS = "#155AB6"
PRIMARY_SOFT = "#E8F0FE"
PRIMARY_RING = "#A8C7FA"

GREEN = "#1E8E3E"
GREEN_SOFT = "#E6F4EA"
AMBER = "#B06000"
AMBER_ACCENT = "#F9AB00"
AMBER_SOFT = "#FEF7E0"
RED = "#D93025"
RED_SOFT = "#FCE8E6"
GREY = "#80868B"
GREY_SOFT = "#F1F3F4"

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
_BASE_RADIUS = (8, 6, 999)
# 正文 14px：URD 是長時間閱讀的文件，13px 對多數人偏小。
# XS 保留 11px —— 那是標籤與徽章，不是內文。
_BASE_FONT = (11, 13, 14, 16, 20, 26)

S1, S2, S3, S4, S5, S6 = _BASE_SPACING
R_CARD, R_INPUT, R_PILL = _BASE_RADIUS
FS_XS, FS_SM, FS_MD, FS_LG, FS_XL, FS_XXL = _BASE_FONT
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

    UI_SCALE = max(0.8, min(2.0, float(factor or 1.0)))
    S1, S2, S3, S4, S5, S6 = (sp(v) for v in _BASE_SPACING)
    r_card, r_input, r_pill = _BASE_RADIUS
    R_CARD, R_INPUT, R_PILL = sp(r_card), sp(r_input), r_pill    # pill 保持 999
    FS_XS, FS_SM, FS_MD, FS_LG, FS_XL, FS_XXL = (sp(v) for v in _BASE_FONT)
    return UI_SCALE

FONT_UI = '"Noto Sans TC", "Microsoft JhengHei", "PingFang TC", sans-serif'
FONT_MONO = '"Cascadia Mono", "Consolas", "Noto Sans Mono", monospace'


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
QWidget#Rail  { background: %(surface)s; border-right: 1px solid %(border)s; }
QWidget#RailRight { background: %(surface)s; border-left: 1px solid %(border)s; }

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
QPushButton:hover  { background: %(grey_soft)s; }
QPushButton:pressed{ background: %(divider)s; }
QPushButton:disabled { color: %(text3)s; background: %(surface)s; border-color: %(divider)s; }

QPushButton#Primary {
    background: %(primary)s; color: #FFFFFF; border: 1px solid %(primary)s; font-weight: 600;
    padding: 9px 22px;
}
QPushButton#Primary:hover   { background: %(primary_h)s; border-color: %(primary_h)s; }
QPushButton#Primary:pressed { background: %(primary_p)s; border-color: %(primary_p)s; }
QPushButton#Primary:disabled{ background: #C8CCD0; border-color: #C8CCD0; color: #FFFFFF; }

QPushButton#Secondary {
    background: transparent; color: %(primary)s; border: 1px solid %(primary)s; font-weight: 600;
}
QPushButton#Secondary:hover { background: %(primary_soft)s; }

QPushButton#Ghost { background: transparent; border: none; color: %(text2)s; padding: 6px 10px; }
QPushButton#Ghost:hover { background: %(grey_soft)s; color: %(text)s; }

QPushButton#Pill {
    border-radius: %(r_pill)dpx; padding: 4px 12px; font-size: %(fs_sm)dpx; color: %(text2)s;
}
QPushButton#Pill:hover { background: %(grey_soft)s; }
/* 可勾選的 Pill 用來表示「模式開著」（流程圖編輯器的「連線」「原始碼」）。
   模式看不出開關狀態的話，使用者會以為按鈕沒反應。 */
QPushButton#Pill:checked {
    color: %(primary)s; border-color: %(ring)s; background: %(primary_soft)s; font-weight: 600;
}
QPushButton#PillPrimary {
    border-radius: %(r_pill)dpx; padding: 4px 12px; font-size: %(fs_sm)dpx;
    color: %(primary)s; border-color: %(ring)s; background: %(primary_soft)s; font-weight: 600;
}
QPushButton#Danger { color: %(red)s; border-color: %(border)s; }
QPushButton#Danger:hover { background: %(red_soft)s; border-color: %(red)s; }

/* ---------- 輸入 ---------- */
QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QDateEdit, QSpinBox {
    background: %(surface)s; border: 1px solid %(border)s; border-radius: %(r_input)dpx;
    padding: 7px 10px; color: %(text)s; selection-background-color: %(primary_soft)s;
    selection-color: %(text)s;
}
QLineEdit:hover, QTextEdit:hover, QComboBox:hover, QDateEdit:hover { border-color: #C6CACE; }
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QDateEdit:focus {
    border: 2px solid %(primary)s; padding: 6px 9px;
}
QLineEdit:disabled, QTextEdit:disabled { background: %(grey_soft)s; color: %(text3)s; }

QComboBox::drop-down { border: none; width: 22px; }
QComboBox::down-arrow { image: none; width: 0px; height: 0px;
    border-left: 4px solid transparent; border-right: 4px solid transparent;
    border-top: 5px solid %(text2)s; margin-right: 8px; }
QDateEdit::drop-down { border: none; width: 22px; }
QDateEdit::down-arrow { image: none; width: 0px; height: 0px;
    border-left: 4px solid transparent; border-right: 4px solid transparent;
    border-top: 5px solid %(text2)s; margin-right: 8px; }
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

/* ---------- Tab ---------- */
QTabWidget::pane { border: none; background: %(bg)s; }
QTabWidget::tab-bar { left: 20px; }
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
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: #D2D6DA; border-radius: 5px; min-width: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0px; width: 0px; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

/* ---------- 其他 ---------- */
QCheckBox { spacing: 8px; color: %(text)s; background: transparent; }
QCheckBox::indicator { width: 16px; height: 16px; border: 1px solid #B9BEC3;
    border-radius: 3px; background: %(surface)s; }
QCheckBox::indicator:checked { background: %(primary)s; border-color: %(primary)s; }
QProgressBar { background: %(divider)s; border: none; border-radius: 3px; height: 6px;
    text-align: center; color: transparent; }
QProgressBar::chunk { background: %(primary)s; border-radius: 3px; }
QToolTip { background: #202124; color: #FFFFFF; border: none; padding: 6px 9px;
    border-radius: 4px; font-size: %(fs_sm)dpx; }
QSplitter::handle { background: %(border)s; }
QSplitter::handle:horizontal { width: 1px; }
""" % dict(
        font=FONT_UI, mono=FONT_MONO, bg=BG, surface=SURFACE, surface_alt=SURFACE_ALT,
        border=BORDER, divider=DIVIDER, text=TEXT, text2=TEXT_2, text3=TEXT_3,
        primary=PRIMARY, primary_h=PRIMARY_HOVER, primary_p=PRIMARY_PRESS,
        primary_soft=PRIMARY_SOFT, ring=PRIMARY_RING, grey_soft=GREY_SOFT,
        red=RED, red_soft=RED_SOFT,
        r_card=R_CARD, r_input=R_INPUT, r_pill=R_PILL,
        fs_xs=FS_XS, fs_sm=FS_SM, fs_md=FS_MD, fs_lg=FS_LG, fs_xl=FS_XL, fs_xxl=FS_XXL,
    )
