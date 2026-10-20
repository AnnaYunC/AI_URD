"""字型診斷：這台電腦上，工具的中文**實際**是用哪一個字型畫出來的。

2026-10-20 公司回報「工具的中文看起來像新細明體，匯出的字很好」。開發機上
模擬不出來（字型清單會正確退回微軟正黑體），而公司那台的字型平滑是開著的
（ClearType、不是遠端桌面），所以「沒有平滑」那個推論不成立。

這支工具不靠 `QFontInfo`：它回報的是「解析到的家族名稱」，但缺字時中文字形
可能是 Windows 從別的字型借來的，名稱照樣寫著正黑體。這裡改成**像素比對**——
同一串字分別用候選字型單獨畫一次，再跟工具實際的畫法逐點比對，差 0 的那個
才是真正畫出來的字型。

用法（程式資料夾裡）::

    python tools/font_check.py

整段輸出貼回來即可。不連 t-Genie、不開工具主畫面、不寫任何檔案。

    python tools/font_check.py --samples

另外在程式資料夾產生 `font_samples.png` 並打開它：同一段字、**用這台電腦的字型**，
畫成工具現在的樣子與三種替代畫法，讓人直接挑。開發機畫不出公司那台的樣子 ——
那台的 Noto Sans TC 是系統另外裝的，跟隨程式散佈的字型檔不是同一份（2026-10-20）。
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from PyQt5.QtCore import QT_VERSION_STR, Qt  # noqa: E402
from PyQt5.QtGui import QFont, QFontDatabase, QFontInfo  # noqa: E402
from PyQt5.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

TEXT = "身為用人主管我希望帳號開通"
# 候選：Windows 上中文最可能落到的幾個字型。名稱寫英文，Qt 認得中文別名。
CANDIDATES = ["Microsoft JhengHei", "Microsoft JhengHei UI", "PMingLiU", "MingLiU",
              "Microsoft YaHei", "SimSun", "DFKai-SB", "Noto Sans TC", "Segoe UI"]


SAMPLE = "身為用人主管，我希望新人的系統帳號在報到前 3 個工作天就開通完成（SFSF / e-Learning）。"
SAMPLE_TITLE = "REQ-03　新人報到前完成系統帳號開通"


def _strip(cases):
    """把幾種畫法畫成一張圖。cases: [(編號, 說明, 字型清單, 字型提示偏好或 None)]。"""
    from PyQt5.QtWidgets import QFrame, QVBoxLayout, QWidget
    w = QWidget()
    w.setStyleSheet("QWidget { background:#F8F9FA; }")
    lay = QVBoxLayout(w)
    lay.setContentsMargins(16, 8, 16, 8)
    lay.setSpacing(10)
    for key, name, fams, hint in cases:
        box = QFrame()
        box.setObjectName("B")
        box.setStyleSheet("QFrame#B { background:#FFFFFF; border:1px solid #E0E3E7; border-radius:8px; }"
                          "QFrame#B QLabel { background: transparent; border: none; }")
        bl = QVBoxLayout(box)
        bl.setContentsMargins(16, 10, 16, 12)
        bl.setSpacing(6)
        h = QLabel("%s　%s" % (key, name))
        hf = QFont("Microsoft JhengHei")
        hf.setPixelSize(13)
        hf.setBold(True)
        h.setFont(hf)
        h.setStyleSheet("color:#1A73E8;")
        bl.addWidget(h)
        for px, weight, text in ((14, QFont.Normal, SAMPLE), (16, QFont.Normal, SAMPLE),
                                 (20, QFont.DemiBold, SAMPLE_TITLE)):
            t = QLabel(text)
            f = QFont()
            f.setFamilies(fams)
            f.setPixelSize(px)
            f.setWeight(weight)
            f.setStyleStrategy(QFont.PreferAntialias)
            if hint is not None:
                f.setHintingPreference(hint)
            t.setFont(f)
            t.setTextFormat(Qt.PlainText)
            t.setStyleSheet("color:#1F2328;")
            bl.addWidget(t)
        lay.addWidget(box)
    w.setFixedWidth(820)
    w.setAttribute(Qt.WA_DontShowOnScreen, True)
    w.adjustSize()
    w.show()
    for _ in range(5):
        QApplication.processEvents()
    return w.grab()


def samples(T) -> int:
    """產生 font_samples.png。FreeType 那一張要另開一個行程（畫字引擎是啟動時決定的）。"""
    import subprocess
    import tempfile
    from PyQt5.QtCore import QUrl
    from PyQt5.QtGui import QDesktopServices, QPainter, QPixmap
    fams = list(T.FONT_UI_FAMILIES)
    # 全域 QSS 的 `* { font-family; font-size }` 會蓋掉每個樣本自己的字型 —— 不清掉的話
    # 五種畫法全部長得一樣（第一版就是這樣，14 與 16px 也一樣大）。
    QApplication.instance().setStyleSheet("")
    top = _strip([
        ("1", "工具現在的樣子（Windows 舊式畫法 GDI）", fams, None),
        ("2", "同一個字型，改用新式畫法（DirectWrite，Word／瀏覽器用的那種）", fams, QFont.PreferNoHinting),
    ])
    tmp = os.path.join(tempfile.gettempdir(), "urd_font_ft.png")
    env = dict(os.environ, QT_QPA_PLATFORM="windows:fontengine=freetype")
    subprocess.run([sys.executable, os.path.abspath(__file__), "--ft-strip", tmp], env=env, check=False)
    ft = QPixmap(tmp) if os.path.isfile(tmp) else QPixmap()
    bottom = _strip([("4", "改成微軟正黑體（舊式畫法 GDI）", ["Microsoft JhengHei"], None),
                     ("5", "改成微軟正黑體，新式畫法（DirectWrite）", ["Microsoft JhengHei"],
                      QFont.PreferNoHinting)])
    parts = [p for p in (top, ft, bottom) if not p.isNull()]
    out = QPixmap(max(p.width() for p in parts), sum(p.height() for p in parts))
    out.setDevicePixelRatio(top.devicePixelRatio())
    out.fill(Qt.white)
    painter = QPainter(out)
    y = 0
    for p in parts:
        painter.drawPixmap(0, y, p)
        y += int(p.height() / max(p.devicePixelRatio(), 1))
    painter.end()
    path = os.path.join(ROOT, "font_samples.png")
    out.save(path)
    print("比較圖：%s" % path)
    QDesktopServices.openUrl(QUrl.fromLocalFile(path))
    return 0


def main() -> int:
    if hasattr(QApplication, "setHighDpiScaleFactorRoundingPolicy"):
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    from ui import theme as T
    from core.version import stamp
    app.setPalette(T.palette())
    loaded = T.load_fonts()
    app.setFont(T.app_font())
    app.setStyleSheet(T.qss())

    if "--ft-strip" in sys.argv:
        app.setStyleSheet("")
        _strip([("3", "同一個字型，FreeType 畫法（不看 Windows 設定）", list(T.FONT_UI_FAMILIES), None)]
               ).save(sys.argv[sys.argv.index("--ft-strip") + 1])
        return 0

    print(stamp())
    print("Qt %s　·　platform=%s　·　螢幕縮放 %.2f"
          % (QT_VERSION_STR, app.platformName(), app.primaryScreen().devicePixelRatio()))
    print(T.font_smoothing_status() or "字型平滑：讀不到")
    font_file = os.path.join(ROOT, "fonts", T.FONT_FILES[0])
    print("隨程式散佈的字型檔：%s（%s）" % (
        "有" if os.path.isfile(font_file) else "沒有", "已載入 " + "、".join(loaded) if loaded else "沒有載入"))
    print("theme.FONT_UI = %s" % T.FONT_UI)
    print("app_font 要求平滑：%s" % ("是" if T.app_font().styleStrategy() & QFont.PreferAntialias else "否"))
    print()

    db = set(QFontDatabase().families())
    fallback = QFontInfo(QFont("No Such Font ZZ")).family()
    print("--- 這台裝了哪些候選字型（找不到時 Windows 會改用「%s」）---" % fallback)
    for name in CANDIDATES + [x for x in T.FONT_UI_FAMILIES if x not in CANDIDATES]:
        # `QFont(name)` 而不是 `QFont()` + `setFamily()`：後者會繼承 app 字型的
        # families 清單，而 Qt 5.15 裡 families 優先於 family，名字等於沒換。
        got = QFontInfo(QFont(name)).family()
        if name in db or got != fallback:
            state = "有"
        else:
            state = "沒有，或它就是後備字型本身"
        print("  %-24s %s（Qt 對到：%s）" % (name, state, got))
    print()

    def shot(w):
        w.setAttribute(Qt.WA_DontShowOnScreen, True)
        w.setFixedSize(420, 40)
        w.show()
        for _ in range(3):
            app.processEvents()
        return w.grab().toImage()

    def ref(family):
        q = QLabel(TEXT)
        q.setStyleSheet("QLabel { background:white; color:black; font-size:16px;"
                        " font-weight:400; font-family:'%s'; }" % family)
        return shot(q)

    def diff(a, b):
        if a.size() != b.size():
            return 10 ** 9
        return sum(1 for y in range(a.height()) for x in range(a.width())
                   if a.pixel(x, y) != b.pixel(x, y))

    refs = {}
    for name in CANDIDATES:
        try:
            refs[name] = ref(name)
        except Exception:                                  # noqa: BLE001
            pass

    print("--- 工具實際畫出來的中文（像素比對，差 0 才是同一個字型）---")
    probes = []
    lab = QLabel(TEXT)
    lab.setStyleSheet("QLabel { background:white; color:black; font-size:16px; font-weight:400; }")
    probes.append(("一般標籤（吃全域 QSS）", lab))
    btn = QPushButton(TEXT)
    btn.setFlat(True)
    btn.setStyleSheet("QPushButton { background:white; color:black; font-size:16px;"
                      " font-weight:400; border:none; padding:0; text-align:left; }")
    probes.append(("按鈕", btn))

    verdicts = []
    for title, w in probes:
        img = shot(w)
        scores = sorted((diff(img, v), k) for k, v in refs.items())
        best_d, best = scores[0]
        name = QFontInfo(w.font()).family()
        tag = best if best_d == 0 else "都不完全一樣，最接近 %s" % best
        verdicts.append(tag)
        print("  %-28s Qt 回報=%-14s 實際=%s" % (title, name, tag))
        print("      差異：%s" % "　".join("%s %d" % (k, d) for d, k in scores[:4]))
    print()
    print("結論：工具的中文是用「%s」畫的。" % verdicts[0])
    if "--samples" in sys.argv:
        print()
        return samples(T)
    return 0


if __name__ == "__main__":
    sys.exit(main())
