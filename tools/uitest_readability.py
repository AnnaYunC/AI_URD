"""內文驗收：行距存不存在、行寬有沒有上限、有沒有被裁掉、點不點得到。

用法（在 urd_studio/ 根目錄）：
    python tools/uitest_readability.py
    python tools/uitest_readability.py --width 2560 --height 1440

**不要加 QT_QPA_PLATFORM=offscreen。** 理由與 `tools/uitest_scale.py` 相同：
offscreen plugin 在多數機器上一個字型都沒有，QFontMetrics 會全部失真，
而這支腳本量的每一件事都建立在 QFontMetrics 上。腳本會自己檢查字型庫，
空的就直接失敗，不會假裝通過。

視窗刻意開得**很寬**（預設 1920x1080），與 uitest_scale 的 1440x900 互補：
「文字放不放得下」是窄視窗才會踩到的 bug，「一行 80 個字讀不下去」則是
寬視窗才會踩到的。兩支腳本量的是相反方向的失敗。

守的三件事，共同點是**都不會拋任何錯誤**：

1. **行距真的有被畫出來。**
   `T.LH = 1.65` 曾經只寫在 QSS 裡 —— 而 **QSS 沒有 line-height**，Qt 會
   靜默忽略它。實測同一段文字、同一個寬度，加不加那一行渲染高度完全一樣
   （65 / 65）。也就是說設計 token 寫著 1.65、文件寫著 1.65、程式碼寫著
   1.65，實際畫出來的是字型預設的 1.15，而且沒有任何人會發現。

2. **內文行寬有上限。**
   1897px 的視窗上，欄位內文一行約 80 個全形字，是中文排版舒適區
   （30–45 字）的兩倍。這是使用者實際回報的問題。

3. **內文沒有被自己的高度裁掉。**
   自動換行的 QLabel 改走 rich text 之後，heightForWidth 的協商方式跟著變，
   放進 QScrollArea 有機率量出比實際需要更矮的高度 —— 症狀是最後一行被切掉，
   一樣不報錯。第 1 條修好了卻踩到第 3 條的話，等於白修。

4. **點在內文上，佐證面板要有反應。**
   `TextSelectableByMouse` 的 QLabel 會**吃掉**滑鼠事件、不往上冒泡，
   於是「點欄位 -> 右欄顯示佐證」變成點空白處才有效、點到文字就失效 ——
   而文字正是使用者會點的地方。使用者實際回報過這一條。
   同時驗反面：**拖曳選字不可以觸發**，否則想複製一段話會順便跳掉右欄。

5. **換章節時版面不可以位移。**
   使用者按「下一節」時回報「URD 左上角的位置不一樣」——「外欄依章節在
   760 / 1100 之間切換 + 置中」讓章節標題左右跳了 170px。同一個症狀還有兩個
   來源：捲軸出現／消失（差 5px），以及不換行的 QLabel 把卡片的最小寬度撐爆
   而逼出水平捲軸。三者都不會拋錯，只會讓人覺得畫面在抖。
   這一條同時驗**分頁器／章節標題／卡片三者切齊**（Qt 的 layout 預設有 9px
   邊距，忘了清就會差一點點）。

6. **帶 ⓘ 的標題，放得下一行就不可以換行。**（2026-10-15 使用者回報）
   舊版是「可換行的 QLabel ＋ 並排一顆 ⓘ」：Qt 給可換行標籤的寬度是估計值，
   Intake 的「效益指標 Benefit (KPI)」明明放得下也被折成兩行，ⓘ 浮在盒子
   外面。現在 ⓘ 是標題的一部分（`common.InlineInfo`），這一條掃 Intake、
   URD 每一節、AI Analysis 上所有帶 ⓘ 的標題。

7. **每一個 tooltip 的字都看得見。**（2026-10-15 使用者回報 URD 的 ⓘ「字不是白的」）
   Qt 把持有 tooltip 的 widget **自己的樣式表**套到提示框上，而 widget 層級永遠
   贏過全域 QSS。標題寫了不帶選擇器的深色 `color:`，疊上舊版深色提示框就看不見
   —— 實測 27 處，全域那條「白字」的規則一處都救不回來。這一條走過工作台每一頁、
   每一個有 tooltip 的元件，真的把提示框畫出來取樣對比。
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
# 驗收工具會改東西再關視窗；關閉前的「尚未儲存」對話框會讓它卡住不動。
os.environ.setdefault("URD_STUDIO_NO_CLOSE_PROMPT", "1")

# 這幾支的輸出含 ⓘ ⋮ ✓ 這類字元，而 Windows 主控台預設是 cp950，
# 印下去會直接拋 UnicodeEncodeError —— 驗收工具不該因為終端機編碼而失敗。
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:                                          # noqa: BLE001
    pass


# 必須在 QApplication 之前清掉，否則會沿用外部環境的 offscreen 設定。
os.environ.pop("QT_QPA_PLATFORM", None)

from PyQt5.QtCore import QEvent, QPoint, Qt                          # noqa: E402
from PyQt5.QtGui import QFont, QFontDatabase, QMouseEvent            # noqa: E402
from PyQt5.QtWidgets import QApplication, QLabel, QPushButton        # noqa: E402

from ai.engine import PipelineWorker                                 # noqa: E402
from ai.provider import MockProvider                                 # noqa: E402
from core import settings                                           # noqa: E402
from core.schema import Meta                                         # noqa: E402
from ui import theme as T                                            # noqa: E402
from ui.app import MainWindow, PAGE_PROCESSING, PAGE_WORKBENCH       # noqa: E402
from core.schema import SECTIONS                                     # noqa: E402
from ui.tab_urd import FieldCard, RequirementDetailCard                 # noqa: E402
from ui.widgets.common import body_text                              # noqa: E402

SAMPLE = os.path.join(ROOT, "samples", "sample_transcript.txt")

# 只掃純欄位的章節：需求清單與需求細節裡是表格與流程圖，那些不是拿來
# 逐字讀的，套同一條行寬規則只會逼出橫向捲軸。
FIELD_SECTIONS = ["background", "overview", "roles_scope", "nfr"]

# 每行的全形字數上限。中文排版的舒適區是 30–45。
# 兩側側欄都開著時行寬是 760（45 字），收起側欄會放寬到最多 900（54 字）——
# 所以上限抓 56：容得下「兩側都收」那一階，但擋得住任何再寬的改動。
# 抓在邊界而不是理想值，是為了讓這支腳本只在真的退步時才叫。
MAX_CHARS = 56

# AI Analysis 與需求清單套的是「寬」的那組上限（那些版面不是純文字，
# 有 ScoreRing、兩欄 grid 與表格），所以字數上限也跟著放寬。
# 放寬的是**上限**不是原則：1920 螢幕上不設限會排到 90 個字。
MAX_CHARS_WIDE = 72

# 行距比下限。1.65 是設計值，量到的會因字型 ascent/descent 略有出入，
# 1.40 只用來分辨「有沒有行距」，不是用來驗「是不是剛好 1.65」。
MIN_LEADING = 1.40

TOL = 2


# --------------------------------------------------------------------------
def _body_labels(root):
    """root 底下所有看得見的內文 QLabel。"""
    return [w for w in root.findChildren(QLabel)
            if w.objectName() == "Body" and w.isVisibleTo(root)
            and not w.size().isEmpty() and w.text()]


def test_leading() -> list:
    """`body_text()` 產出的標籤，行距必須明顯大於同字級的純文字標籤。

    直接量函式本身而不是量畫面：這一條守的是「有沒有人把 rich text 改回
    setStyleSheet('line-height:...')」，那是一行 diff 就能造成的退步。
    """
    txt = ("使用者以公司 SSO 登入，不另建帳號密碼。權限依角色與廠區決定可視範圍，"
           "廠區 HR 僅能看到所屬廠區案件。薪資與候選人個資屬敏感資料，僅授權角色可見。")
    width = 520

    plain = QLabel(txt)
    plain.setWordWrap(True)
    f = QFont(plain.font())
    f.setPixelSize(T.FS_READ)
    plain.setFont(f)

    rich = body_text(txt)
    rich.setFont(f)

    h_plain = plain.heightForWidth(width)
    h_rich = rich.heightForWidth(width)
    if h_plain <= 0:
        return ["量不到基準高度（heightForWidth 回 %d）" % h_plain]
    ratio = h_rich / float(h_plain)
    if ratio < MIN_LEADING:
        return ["body_text() 的行距比只有 %.2f（純文字 %dpx → 內文 %dpx）。"
                "QSS 的 line-height 會被 Qt 靜默忽略，內文必須走 rich text。"
                % (ratio, h_plain, h_rich)]
    return []


def audit_column(win, where: str, col, cap: int, max_chars: int) -> list:
    """回傳 [(where, 問題, 細節)]。"""
    out = []
    for _ in range(2):
        QApplication.processEvents()
        win.grab()
        QApplication.processEvents()

    if col.width() > cap + TOL:
        out.append((where, "閱讀欄超過行寬上限",
                    "欄寬 %d > 上限 %d" % (col.width(), cap)))

    for lb in _body_labels(col):
        chars = lb.width() / float(T.FS_READ)
        if chars > max_chars:
            out.append((where, "一行 %.0f 個全形字" % chars,
                        "寬 %d / 字級 %d，上限 %d 字"
                        % (lb.width(), T.FS_READ, max_chars)))
        need = lb.heightForWidth(lb.width())
        if need > 0 and lb.height() + TOL < need:
            out.append((where, "內文被裁掉",
                        "高 %d < 需要 %d（寬 %d）" % (lb.height(), need, lb.width())))
    return out


def audit_alignment(win) -> list:
    """七個章節的左緣必須完全一樣，而且不可以有水平捲軸。

    使用者是這樣發現的：按「下一節」，URD 的左上角換了位置。根因是外欄的
    `maximumWidth` 依章節在 760 / 1100 之間切換，而欄是置中的 —— 一換就位移
    (1100-760)/2 = 170px。另外兩個 5px 級的來源同樣會被這條抓到：
    捲軸出現／消失，以及卡片最小寬度撐爆 viewport 逼出水平捲軸。
    """
    out = []
    t = win.tab_urd
    heads, pagers, cards, hscroll = [], [], [], []
    for spec in SECTIONS:
        t.outline.select(spec.key)
        for _ in range(2):
            QApplication.processEvents()
            win.grab()
            QApplication.processEvents()
        lb = [l for l in t.column.findChildren(QLabel) if l.text() == spec.title]
        if not lb:
            out.append(("版面", "找不到章節標題", spec.key))
            continue
        heads.append((spec.key, lb[0].mapTo(win, QPoint(0, 0)).x()))
        pg = [b for b in t.column.findChildren(QPushButton) if b.text() == tr_prev()]
        if pg:
            pagers.append((spec.key, pg[0].mapTo(win, QPoint(0, 0)).x()))
        cs = (t.column.findChildren(FieldCard)
              + t.column.findChildren(RequirementDetailCard))
        if cs:
            cards.append((spec.key, cs[0].mapTo(win, QPoint(0, 0)).x()))
        if t.scroll.horizontalScrollBar().isVisible():
            hscroll.append(spec.key)

    xs = {x for _k, x in heads}
    if len(xs) > 1:
        out.append(("版面", "換章節時標題會位移",
                    "左緣 %s" % sorted(xs)))
    # 卡片要與章節標題切齊（Qt layout 預設 9px 邊距最容易漏掉）。
    card_x = {x for _k, x in cards} | xs
    if cards and len(card_x) > 1:
        out.append(("版面", "卡片與章節標題沒有切齊", "左緣 %s" % sorted(card_x)))
    # 分頁器是**靠右**放在標題那一列的，所以不跟標題比左緣 ——
    # 但它自己在七個章節之間必須固定，否則按「下一節」時按鈕會跳。
    pager_x = {x for _k, x in pagers}
    if pagers and len(pager_x) > 1:
        out.append(("版面", "分頁器在不同章節之間會位移", "左緣 %s" % sorted(pager_x)))
    if hscroll:
        out.append(("版面", "出現水平捲軸", "章節 %s" % hscroll))
    return out


def tr_prev() -> str:
    """分頁器上一節按鈕的文字。經過 tr() 才能在切換語系後仍然找得到。"""
    from core.i18n import tr
    return tr("上一節")


def _send(w, etype, pos):
    QApplication.sendEvent(w, QMouseEvent(etype, pos, w.mapToGlobal(pos),
                                          Qt.LeftButton, Qt.LeftButton, Qt.NoModifier))


def _click(w, pos):
    _send(w, QEvent.MouseButtonPress, pos)
    _send(w, QEvent.MouseButtonRelease, pos)
    QApplication.processEvents()


def _drag(w, a, b):
    _send(w, QEvent.MouseButtonPress, a)
    _send(w, QEvent.MouseMove, b)
    _send(w, QEvent.MouseButtonRelease, b)
    QApplication.processEvents()


def _selectable(root):
    return [lb for lb in root.findChildren(QLabel)
            if lb.textInteractionFlags() & Qt.TextSelectableByMouse
            and lb.isVisibleTo(root) and not lb.size().isEmpty()]


def audit_clicks(win) -> list:
    """點在內文上，該有反應的都要有反應；拖曳選字則不可以有反應。"""
    out = []

    # --- 欄位卡片 ---
    win.tab_urd.outline.select("nfr")
    QApplication.processEvents()
    win.grab()
    QApplication.processEvents()
    cards = win.tab_urd.column.findChildren(FieldCard)
    if not cards:
        return [("點擊", "找不到 FieldCard", "這支腳本量不到東西，不要當成通過")]
    card = cards[0]
    fired = []
    card.focused.connect(lambda ev: fired.append(1))

    labels = _selectable(card)
    if not labels:
        out.append(("點擊", "欄位卡片裡沒有可選取的內文", "檢查條件失效了"))
    else:
        lb = labels[0]
        fired.clear()
        _click(lb, QPoint(20, 10))
        if not fired:
            out.append(("點擊", "點內文沒有反應",
                        "可選取的 QLabel 吃掉了事件，佐證面板不會更新"))
        fired.clear()
        _drag(lb, QPoint(10, 10), QPoint(min(300, lb.width() - 10), 10))
        if fired:
            out.append(("點擊", "拖曳選字誤觸發",
                        "想複製一段話會順便換掉右欄的內容"))

        # 切到編輯模式再切回來：重建內容之後接線要還在
        card._toggle_edit()
        QApplication.processEvents()
        card._toggle_edit()
        QApplication.processEvents()
        win.grab()
        QApplication.processEvents()
        again = _selectable(card)
        if again:
            fired.clear()
            _click(again[0], QPoint(20, 10))
            if not fired:
                out.append(("點擊", "編輯來回之後點內文沒反應",
                            "重建 body 之後沒有重新接線"))

    # --- 需求細節卡片 ---
    win.tab_urd.outline.select("req_detail")
    QApplication.processEvents()
    win.grab()
    QApplication.processEvents()
    rcs = win.tab_urd.column.findChildren(RequirementDetailCard)
    if rcs:
        rfired = []
        rcs[0].focused.connect(lambda ev: rfired.append(1))
        rlabels = _selectable(rcs[0])
        if rlabels:
            _click(rlabels[0], QPoint(10, 6))
            if not rfired:
                out.append(("點擊", "點需求細節的內文沒有反應", ""))

    # --- 佐證引文 -> 跳到逐字稿 ---
    win.tab_urd.outline.select("background")
    QApplication.processEvents()
    win.grab()
    QApplication.processEvents()
    fcs = win.tab_urd.column.findChildren(FieldCard)
    if fcs and _selectable(fcs[0]):
        _click(_selectable(fcs[0])[0], QPoint(20, 10))
        QApplication.processEvents()
        win.grab()
        QApplication.processEvents()
        jumped = []
        win.tab_urd.goto_line.connect(lambda r: jumped.append(r))
        quotes = _selectable(win.tab_urd.evidence)
        if not quotes:
            out.append(("點擊", "佐證面板沒有可點的引文", "點欄位之後右欄是空的"))
        else:
            _click(quotes[0], QPoint(10, 6))
            if not jumped:
                out.append(("點擊", "點引文沒有跳到逐字稿",
                            "引文是可選取的，同樣會吃掉點擊"))
    return out


def _find_row(layout, w):
    """包著 w 的那一個 layout（遞迴往下找）。"""
    for i in range(layout.count()):
        it = layout.itemAt(i)
        if it.widget() is w:
            return layout
        if it.layout() is not None:
            r = _find_row(it.layout(), w)
            if r is not None:
                return r
    return None


def _premature_wrap(lb, extra: int = 0) -> bool:
    """這個標題**在它那一列放得下一行**，卻被折成了不只一行？

    「放不放得下」量的是整列：列寬扣掉同一列其他元件（pill、按鈕）與間距。
    舊版的 bug 正是標籤自己被 Qt 估成很窄、旁邊卻空著一大段 —— 只拿標籤
    自己的寬度來比，永遠量不到。「有沒有換行」看文字需要的高度
    （`heightForWidth`），不看標籤的實際高度（旁邊有一顆高的按鈕時，標籤會
    被拉高，那不是換行）。`extra` 是並排 ⓘ 的寬度（舊寫法用）。"""
    from ui.widgets.common import info_of
    inf = info_of(lb)
    title = inf.title() if inf is not None else QLabel.text(lb)
    if inf is not None and inf.text():
        extra = T.sp(16) + lb.fontMetrics().horizontalAdvance(" ") + 4
    need = lb.fontMetrics().horizontalAdvance(title) + extra
    room = lb.width()
    par = lb.parentWidget()
    row = _find_row(par.layout(), lb) if par is not None and par.layout() else None
    if row is not None:
        others = [row.itemAt(i).widget() for i in range(row.count())
                  if row.itemAt(i).widget() not in (None, lb)
                  and not row.itemAt(i).widget().isHidden()]
        taken = sum(o.width() for o in others) + row.spacing() * len(others)
        room = row.geometry().width() - taken
    wrapped = lb.heightForWidth(lb.width()) > lb.heightForWidth(10000) + 2
    return need <= room and wrapped


def audit_inline_titles(win, where: str, root) -> list:
    """第 6 條：帶 ⓘ 的標題不提早換行。"""
    from ui.widgets.common import info_of
    bad = []
    n = 0
    for lb in root.findChildren(QLabel):
        inf = info_of(lb)
        if inf is None or not inf.text() or not lb.isVisibleTo(root):
            continue
        n += 1
        if _premature_wrap(lb):
            bad.append((where, "標題放得下卻換行", "%s（寬 %d、高 %d）"
                        % (inf.title()[:20], lb.width(), lb.height())))
    if n == 0:
        bad.append((where, "掃不到任何帶 ⓘ 的標題", "檢查量不到東西"))
    return bad


def control_inline_titles() -> list:
    """負向控制：用舊版的寫法（可換行 QLabel ＋ 並排 InfoDot ＋ stretch）排一張
    Intake 寬度的卡片標題 —— 第 6 條的判準必須抓得到它。"""
    from PyQt5.QtWidgets import QHBoxLayout, QSizePolicy, QWidget
    from ui.widgets.common import InfoDot, InlineInfo, label
    out = []
    for old in (True, False):
        w = QWidget()
        w.setAttribute(Qt.WA_DontShowOnScreen, True)
        row = QHBoxLayout(w)
        row.setContentsMargins(0, 0, 0, 0)
        t = label("效益指標 Benefit (KPI)", "H3")
        # **字型釘在微軟正黑體**：舊寫法提早換行是 Qt 估寬度的毛病，跟字型的字寬
        # 有關 —— 介面換成 Noto Sans TC（2026-10-15）之後同一個標題剛好不會換行，
        # 負向控制就量不到東西了。正黑體仍然是字型載入失敗時的後備，這個毛病在
        # 那裡還會出現，所以用它來證明判準有效。
        t.setStyleSheet("QLabel { font-family: 'Microsoft JhengHei'; }")
        t.setWordWrap(True)
        if old:
            t.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
            row.addWidget(t)
            row.addWidget(InfoDot("說明"), 0, Qt.AlignVCenter)
            row.addStretch(1)
        else:
            InlineInfo(t, "說明")
            row.addWidget(t, 1)
        row.addWidget(label("Extracted", "Faint"))
        w.resize(T.sp(320), T.sp(80))
        w.show()
        for _ in range(3):
            QApplication.processEvents()
        out.append(_premature_wrap(t))
        w.close()
    bad = []
    if not out[0]:
        bad.append(("負向控制", "舊寫法（並排 ⓘ）沒有被抓到", "第 6 條的判準量不到東西"))
    if out[1]:
        bad.append(("行內 ⓘ", "同一個標題用 InlineInfo 仍然換行", ""))
    return bad


def _tip_contrast(wd, text, with_bg=False):
    """把 wd 的 tooltip 真的畫出來：字與底的明度最大差距。畫不出來回 None。
    `with_bg`：改回傳 (差距, 底色明度) —— 黑底白字的對比很高，只量差距會放過它
    （2026-10-15 使用者回報黑底提示框，這一條當時是綠的）。

    **提示框只會為畫在螢幕上、而且是作用中的視窗出現**（WA_DontShowOnScreen
    的視窗叫 showText 什麼都不會發生），所以呼叫端要先把視窗放到螢幕上。"""
    from PyQt5.QtCore import QPoint
    from PyQt5.QtGui import QColor
    from PyQt5.QtTest import QTest
    from PyQt5.QtWidgets import QToolTip
    QToolTip.showText(wd.mapToGlobal(QPoint(2, 2)), text, wd)
    QTest.qWait(60)
    tips = [x for x in QApplication.allWidgets()
            if x.metaObject().className() == "QTipLabel" and x.isVisible()]
    if not tips:
        return None
    img = tips[0].grab().toImage()
    bg = QColor(img.pixel(1, img.height() // 2)).lightness()
    far = max(abs(QColor(img.pixel(x, y)).lightness() - bg)
              for x in range(0, img.width(), 2) for y in range(0, img.height(), 2))
    QToolTip.hideText()
    QTest.qWait(20)
    return (far, bg) if with_bg else far


TIP_MIN_CONTRAST = 120     # 明度差（0–255）。深底深字實測只有 5
# 提示框的底色明度下限。設計是淺色（白底，跟 ⓘ 的小視窗一樣）；祖先的樣式表
# 把它套成透明時畫出來是 0（黑）。
TIP_MIN_BG = 200


def tip_bg_control() -> list:
    """負向控制（同一個行程）：舊寫法 —— 容器上不帶選擇器的
    `background: transparent;` —— 裡面的提示框必須量得出是深色底。"""
    from PyQt5.QtTest import QTest
    from PyQt5.QtWidgets import QLabel as _QL, QVBoxLayout as _QV, QWidget as _QW
    box = _QW()
    box.setStyleSheet("background: transparent;")
    lay = _QV(box)
    probe = _QL("Background")
    lay.addWidget(probe)
    box.show()
    res = None
    for _ in range(5):
        box.raise_()
        box.activateWindow()
        QTest.qWait(200)
        res = _tip_contrast(probe, "說明說明", with_bg=True)
        if res is not None:
            break
    box.close()
    if res is None:
        return [("負向控制", "舊寫法的提示框沒有畫出來，量不到", "")]
    if res[1] >= TIP_MIN_BG:
        return [("負向控制", "舊寫法（透明容器）的黑底提示框沒有被抓到", "底色明度 %d" % res[1])]
    return []


def tip_control() -> int:
    """負向控制（在**另一個行程**裡跑）：用舊版的深色提示框，URD 標題那種
    「不帶選擇器的深色 color:」必須量得出看不見。印出對比值。

    要另開行程，是因為提示框建立之後換全域 QSS 不會回頭套到它身上。"""
    from PyQt5.QtTest import QTest
    from PyQt5.QtWidgets import QLabel as _QL
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    app.setPalette(T.palette())
    # 把全域 QSS 裡的 QToolTip 那一條換回舊版（在後面再接一條的寫法 Qt 不一定採用）。
    import re as _re
    old_qss = _re.sub(r"QToolTip \{[^}]*\}",
                      "QToolTip { background: #202124; color: #FFFFFF; border: none;"
                      " padding: 6px 9px; }", T.qss())
    assert old_qss != T.qss(), "找不到 QToolTip 那一條，負向控制換不回舊版"
    app.setStyleSheet(old_qss)
    app.setFont(T.app_font())
    probe = _QL("Background")
    probe.setStyleSheet("font-size:%dpx; font-weight:600; color:%s;" % (T.FS_MD, T.TEXT))
    probe.show()
    # 這個行程的視窗不一定馬上拿到焦點（主測試的視窗還開著），提示框就不會出現
    # —— 實測五次有一次是 None。**畫不出來就重試**，不要把「沒量到」當成「沒抓到」。
    c = None
    for _ in range(5):
        probe.raise_()
        probe.activateWindow()
        QTest.qWait(250)
        c = _tip_contrast(probe, "說明說明")
        if c is not None:
            break
    print("TIP_CONTROL", c)
    return 0


def audit_tooltips(win) -> list:
    """第 7 條：工作台每一頁、每一個有 tooltip 的元件，提示框的字都看得見。"""
    import subprocess
    from PyQt5.QtTest import QTest
    from PyQt5.QtWidgets import QWidget
    # 提示框只為螢幕上的作用中視窗出現 —— 這一條要把視窗真的放上螢幕。
    win.setAttribute(Qt.WA_DontShowOnScreen, False)
    win.hide()
    win.show()
    win.raise_()
    win.activateWindow()
    QTest.qWait(200)
    bad, n, measured = [], 0, 0
    pages = [("Intake", getattr(win, "tab_intake", None)), ("URD", win.tab_urd),
             ("Analysis", win.tab_analysis), ("Export", win.tab_export)]
    for name, tab in pages:
        if tab is None or win.tabs.indexOf(tab) < 0:
            continue
        win.tabs.setCurrentWidget(tab)
        for _ in range(3):
            QApplication.processEvents()
        keys = FIELD_SECTIONS if tab is win.tab_urd else [None]
        for k in keys:
            if k:
                win.tab_urd.outline.select(k)
                QApplication.processEvents()
            for wd in tab.findChildren(QWidget):
                tip = wd.toolTip()
                if not tip or not wd.isVisible():
                    continue
                n += 1
                res = _tip_contrast(wd, tip, with_bg=True)
                if res is None:
                    continue
                c, bgl = res
                measured += 1
                if c < TIP_MIN_CONTRAST:
                    bad.append((name, "tooltip 的字看不見",
                                "%s 對比 %d（%s）" % (wd.metaObject().className(), c,
                                                    wd.styleSheet()[:40])))
                elif bgl < TIP_MIN_BG:
                    bad.append((name, "tooltip 是深色底（應該是淺色）",
                                "%s 底色明度 %d（%s）" % (wd.metaObject().className(), bgl,
                                                      wd.styleSheet()[:40])))
    # **量到 0 個就是失敗**：提示框一個都沒畫出來時，上面那個迴圈會安靜地全部跳過。
    if measured < max(1, n // 2):
        bad.append(("tooltip", "提示框沒有畫出來，量不到東西", "%d / %d" % (measured, n)))
    bad += tip_bg_control()
    out = subprocess.run([sys.executable, os.path.abspath(__file__), "--tip-control"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace",
                         timeout=60)
    line = [l for l in out.stdout.splitlines() if l.startswith("TIP_CONTROL")]
    c = line[-1].split()[-1] if line else "None"
    if c == "None" or int(c) >= TIP_MIN_CONTRAST:
        bad.append(("負向控制", "舊版深色提示框沒有被抓到", "對比 %s" % c))
    return bad


def run_pipeline(win):
    """同步跑完 Mock pipeline，回傳 Project 或 None。"""
    worker = PipelineWorker(
        Meta(title="Offer 核准流程數位化", requestor_name="陳彥廷",
             department="HR Digital Solutions",
             transcript_file="sample_transcript.txt"),
        win.upload.transcript, MockProvider(delay=0), want_intake=True)
    win.processing.reset()
    win.stack.setCurrentIndex(PAGE_PROCESSING)
    worker.step_started.connect(win.processing.on_step_started)
    worker.step_finished.connect(win.processing.on_step_finished)
    worker.log.connect(win.processing.on_log)
    box = {}
    # 不彈確認對話框：worker 會阻塞等待 set_terms()，不回應就卡死。
    worker.terms_proposed.connect(worker.set_terms)
    worker.finished.connect(lambda p: box.__setitem__("p", p))
    worker.run()
    QApplication.processEvents()
    return box.get("p")


def sweep(app, scale: float, width: int, height: int) -> list:
    T.apply_scale(scale)
    f = QFont("Microsoft JhengHei")
    f.setPixelSize(T.FS_MD)
    app.setFont(f)
    app.setStyleSheet(T.qss())

    bad = [("body_text()", p, "") for p in test_leading()]
    bad += control_inline_titles()

    win = MainWindow("mock")
    win.setAttribute(Qt.WA_DontShowOnScreen, True)
    win.resize(width, height)
    win.show()
    QApplication.processEvents()

    win.upload.in_name.setText("陳彥廷")
    win.upload.in_title.setText("Offer 核准流程數位化")
    win.upload._load_file(SAMPLE)
    QApplication.processEvents()

    project = run_pipeline(win)
    if project is None:
        win.close()
        return bad + [("pipeline", "Mock pipeline 失敗", "")]

    win.project = project
    win._load_project()
    win.stack.setCurrentIndex(PAGE_WORKBENCH)
    win.tabs.setCurrentWidget(win.tab_urd)
    for key in FIELD_SECTIONS:
        win.tab_urd.outline.select(key)
        QApplication.processEvents()
        # 量的是**內欄**：外欄固定 READ_MAX_WIDE（那是需求表格用的），
        # 拿它來比行寬上限會永遠失敗。上限用 tab 自己算的（收起側欄會放寬）。
        bad += audit_column(win, "URD/" + key, win.tab_urd.narrow,
                            win.tab_urd.read_cap(), MAX_CHARS)
        bad += audit_inline_titles(win, "URD/" + key, win.tab_urd.narrow)

    # AI Analysis 也要看：body_text 是共用的，字級一起變成 16px，
    # 只在 URD 套上限的話這一頁反而比改之前更難讀。而沒有訪談的執行裡，
    # 這一頁的訪談大綱才是主產出（§11.6）。
    win.tabs.setCurrentWidget(win.tab_analysis)
    QApplication.processEvents()
    bad += audit_column(win, "Analysis", win.tab_analysis.column,
                        T.ANALYSIS_MAX, MAX_CHARS_WIDE)
    bad += audit_inline_titles(win, "Analysis", win.tab_analysis.column)
    if getattr(win, "tab_intake", None) is not None and win.project.intake is not None:
        win.tabs.setCurrentWidget(win.tab_intake)
        for _ in range(3):
            QApplication.processEvents()
        bad += audit_inline_titles(win, "Intake", win.tab_intake)
    else:
        bad.append(("Intake", "這一輪沒有產出 Intake Form", "量不到 Intake 的標題"))

    win.tabs.setCurrentWidget(win.tab_urd)
    QApplication.processEvents()
    bad += audit_alignment(win)

    # 使用者實際會用的另一個狀態：兩側都收起來。行寬會放寬一階，
    # 而「收起來卻沒有變寬」正是使用者回報過的問題 —— 所以要驗它真的變寬。
    # **必須在切回 URD 分頁之後量**：分頁不是當前的時候，量到的是還沒
    # layout 的幾何（標籤高度會是個位數）。
    before = win.tab_urd.read_cap()
    win.tab_urd.summary.btn_outline.setChecked(False)
    win.tab_urd.summary.btn_ev.setChecked(False)
    win.tab_urd.outline.select(FIELD_SECTIONS[0])
    for _ in range(3):
        QApplication.processEvents()
        win.grab()
        QApplication.processEvents()
    after = win.tab_urd.read_cap()
    if after <= before:
        bad.append(("兩側收起", "收起側欄之後行寬沒有變寬",
                    "%d -> %d" % (before, after)))
    bad += audit_column(win, "兩側收起", win.tab_urd.narrow,
                        win.tab_urd.read_cap(), MAX_CHARS)
    bad += audit_alignment(win)
    win.tab_urd.summary.btn_outline.setChecked(True)
    win.tab_urd.summary.btn_ev.setChecked(True)
    QApplication.processEvents()
    bad += audit_clicks(win)
    # tooltip 的顏色跟縮放無關，量一次就好（走一遍要幾秒）。
    if scale == T.SCALE_STEPS[0]:
        bad += audit_tooltips(win)

    win.close()
    win.deleteLater()
    QApplication.processEvents()
    # 不要把測試用的收合狀態留在使用者的 settings.json 裡。
    settings.set_value("outline_collapsed", False)
    settings.set_value("evidence_collapsed", False)
    return bad


def audit_palette():
    """**明確的淺色調色盤。** 這一項守的是整個 app 在深色 Windows 上的樣子。

    Qt 的 Fusion style 從系統調色盤取色。使用者的 Windows 開深色模式時，
    任何沒有被 QSS 明確蓋到的表面都會變成黑底 —— 而 QSS 蓋不到的地方比
    想像的多：QComboBox 彈出的清單（另一個 top-level 視窗）、QMessageBox、
    QInputDialog、tooltip、右鍵選單、QFileDialog。

    2026-09-02 使用者回報「優先級下拉選單是黑色的、選不到」就是這個。
    負向控制：把 `app.setPalette(T.palette())` 拿掉並塞一個深色系統調色盤，
    這一項就會叫。
    """
    from PyQt5.QtGui import QColor, QPalette
    app = QApplication.instance()
    out = []
    pal = app.palette()

    def light(role, name):
        c = pal.color(role)
        # 淺色的判準用亮度，不比對特定色碼 —— 設計 token 會改，
        # 「這個面是亮的還是暗的」不會。
        if c.lightness() < 128:
            out.append("%s 是暗的（%s）" % (name, c.name()))

    for role, name in ((QPalette.Base, "Base（輸入框／清單底色）"),
                       (QPalette.Window, "Window"),
                       (QPalette.Button, "Button"),
                       (QPalette.ToolTipBase, "ToolTipBase"),
                       (QPalette.AlternateBase, "AlternateBase")):
        light(role, name)
    for role, name in ((QPalette.Text, "Text"), (QPalette.WindowText, "WindowText"),
                       (QPalette.ButtonText, "ButtonText"),
                       (QPalette.ToolTipText, "ToolTipText")):
        if pal.color(role).lightness() > 160:
            out.append("%s 太亮，配在淺色底上會看不見（%s）"
                       % (name, pal.color(role).name()))
    # 對比度：最基本的一組（Base 底 + Text 字）要看得見
    base, text = pal.color(QPalette.Base), pal.color(QPalette.Text)
    if abs(base.lightness() - text.lightness()) < 90:
        out.append("Base 與 Text 的亮度差只有 %d，讀不了"
                   % abs(base.lightness() - text.lightness()))
    return out


def audit_antialias():
    """第 8 條：字一定有平滑，不管 Windows 的「字型平滑」有沒有開。

    遠端桌面／VDI 常把系統的字型平滑關掉，Qt 預設跟著系統走，正黑體就畫成
    鋸齒邊、看起來像新細明體（2026-10-20 公司實測）。開發機有開 ClearType，
    畫面一切正常 —— 所以這一條驗的是「要求有沒有送出去」，不是像素。
    負向控制：`app_font()` 拿掉 `setStyleStrategy`，這一項會叫三處。
    """
    from PyQt5.QtGui import QFont
    from PyQt5.QtWidgets import QLabel as _QL, QPushButton as _QB
    app = QApplication.instance()
    app.setFont(T.app_font())
    app.setStyleSheet(T.qss())
    out = []

    def smooth(f) -> bool:
        s = int(f.styleStrategy())
        return bool(s & int(QFont.PreferAntialias)) and not s & int(QFont.NoAntialias)

    if not smooth(T.app_font()):
        out.append("app_font() 沒有要求平滑（PreferAntialias）")
    # 吃全域 QSS、又自己帶 font-size 樣式的元件，是最常見的寫法
    lab = _QL("中文")
    lab.setStyleSheet("QLabel { font-size:%dpx; font-weight:600; }" % T.FS_READ)
    btn = _QB("按鈕")
    for w, name in ((lab, "QLabel（自帶 font-size）"), (btn, "QPushButton")):
        w.ensurePolished()
        if not smooth(w.font()):
            out.append("%s 的字型沒有要求平滑" % name)
    if not smooth(QFont()):
        out.append("不帶參數的 QFont()（畫布、ScoreRing 用的）沒有要求平滑")
    return out


def audit_popup():
    """下拉清單真的畫成淺色。

    **量的是畫出來的像素**，不是設定值 —— 深色 Windows 上壞掉的正是
    「設定看起來對、畫出來是黑的」。「打不打得開」由
    `tools/uitest_priority.py` 用真實滑鼠點擊驗，這裡不重複。
    """
    from PyQt5.QtGui import QColor
    from ui.widgets.priority_editor import PriorityEditor
    out = []
    ed = PriorityEditor("必要")
    ed.resize(220, 40)
    ed.show()
    QApplication.processEvents()
    combo = ed._combo
    if combo.count() < 2:
        out.append("下拉只有 %d 個選項" % combo.count())

    # 量兩件事，兩件都是深色系統上實際會壞掉的東西：
    #   1. view 自己的調色盤（Fusion 就是從這裡取色的）
    #   2. 我們有沒有再用 QSS 明確蓋一次（雙保險，因為彈出清單是另一個
    #      top-level 視窗，只靠繼承來的調色盤不夠踏實）
    from PyQt5.QtGui import QPalette
    view = combo.view()
    base = view.palette().color(QPalette.Base)
    if base.lightness() < 200:
        out.append("下拉清單的 Base 是暗的（%s）—— 深色系統上會變成一片黑"
                   % base.name())
    text = view.palette().color(QPalette.Text)
    if abs(base.lightness() - text.lightness()) < 90:
        out.append("下拉清單的底色與字色亮度差只有 %d，讀不了"
                   % abs(base.lightness() - text.lightness()))
    if T.SURFACE.lower() not in (view.styleSheet() or "").lower():
        out.append("下拉清單沒有用 QSS 明確指定底色（只靠繼承的調色盤不夠）")
    ed.close()
    return out


def main() -> int:
    if "--tip-control" in sys.argv:
        return tip_control()
    width, height = 1920, 1080
    if "--width" in sys.argv:
        width = int(sys.argv[sys.argv.index("--width") + 1])
    if "--height" in sys.argv:
        height = int(sys.argv[sys.argv.index("--height") + 1])

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setPalette(T.palette())

    families = QFontDatabase().families()
    if not families:
        print("字型庫是空的（platform=%s）。" % app.platformName())
        print("QFontMetrics 會全部失真，這支腳本量不到任何東西 ——")
        print("**不要把這個當成通過**。請在有字型的環境重跑，"
              "並且不要設 QT_QPA_PLATFORM=offscreen。")
        return 2

    print("platform=%s  字型 %d 種  視窗 %dx%d"
          % (app.platformName(), len(families), width, height))

    # 調色盤與下拉清單只跟系統主題有關，跟縮放無關 —— 驗一次就好。
    pal_bad = audit_palette() + audit_popup()
    if pal_bad:
        print("\n[NG] 調色盤 / 下拉清單：%d 處" % len(pal_bad))
        for x in pal_bad:
            print("  %s" % x)
    else:
        print("\n[OK] 調色盤是明確的淺色，下拉清單畫得出來")
    aa_bad = audit_antialias()
    if aa_bad:
        print("\n[NG] 字型平滑：%d 處" % len(aa_bad))
        for x in aa_bad:
            print("  %s" % x)
    else:
        print("\n[OK] 字型一律要求平滑（不跟著系統的字型平滑設定）")

    total = len(pal_bad) + len(aa_bad)
    for scale in T.SCALE_STEPS:
        bad = sweep(app, scale, width, height)
        name = T.SCALE_LABELS.get(scale, str(scale))
        if not bad:
            print("\n[OK] 縮放 %.2f（%s）：行距、行寬、裁切、點擊、對齊都正常"
                  "（上限 %d 字 / 欄寬 %d）" % (scale, name, MAX_CHARS, T.READ_MAX))
            continue
        total += len(bad)
        print("\n[NG] 縮放 %.2f（%s）：%d 處" % (scale, name, len(bad)))
        seen = set()
        for where, what, detail in bad:
            key = (where, what)
            if key in seen:
                continue
            seen.add(key)
            print("  %-16s %-22s %s" % (where, what, detail))

    if total:
        print("\n共 %d 處。這幾類問題都不會拋錯 —— 畫面照樣畫得出來，"
              "只是沒有人讀得下去。" % total)
        return 1
    print("\n內文的可讀、可點與對齊全部通過。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
