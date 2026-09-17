"""AI 回傳的形狀不合約時，畫面與四種匯出都不可以炸。

用法（在 urd_studio/ 根目錄）：
    QT_QPA_PLATFORM=offscreen python tools/uitest_shapes.py

**這一支守的是「提示詞寫了，但模型沒照做」。**

2026-09-14 公司實測：`ai/prompts/p3c_roles_nfr.md` 明寫 `roles` 要回
`[[Role, User Group, Headcount, Sites, Permission]]`，真實模型回的不是
那個形狀，於是 `ui/tab_urd.py` 的

    val = str(row[c]) if c < len(row) else ""

當場炸開，User Roles 那一節整個打不開 —— pipeline 明明跑完了，
URD 也存了，使用者卻只拿到一段 traceback。

危險的地方在於**同一個假設有五個消費端**：UI 表格、Markdown、HTML、
Qt 預覽（PDF 走它）、DOCX。五個都假設 row 是可索引的序列，而其中四個
不會拋錯，只會靜默把表格畫成空的或畫歪。所以修的位置是
`schema.coerce_value()` 這**一個點**，而這支工具驗的就是那一點真的擋住了
全部五個出口。

檢查分三層：
  1. `coerce_value()` 本身把各種方言收斂成 `list[list[str]]`，**而且不掉內容**。
  2. engine 吃到不合約的值時會留一則 warn（唯一會發現模型換方言的管道）。
  3. 五個消費端拿著收斂後的值都畫得出來，內容還在。
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:                                          # noqa: BLE001
    pass

FAILED = []


def check(ok: bool, what: str, detail: str = ""):
    if ok:
        print("  OK  %s" % what)
    else:
        FAILED.append(what)
        print("  NG  %s %s" % (what, detail))


# 公司那次的真實形狀未知（traceback 被截斷在 row[c] 那一行），所以把所有
# 「會讓 row[c] 出事」的方言都列進來。每一種都真的見過或合理可預期：
# 物件列是 LLM 產表格最常見的形狀，字串列則是它把整列寫成一句話。
DIALECTS = {
    # 欄位是 `User Role / Group / Permission Levels / Notes`
    # （2026-09-17 對齊公司官方 template，見 docs/公司URD_Template.md）。
    "每列一個物件": [
        {"User Role": "招募專員", "Group": "HR", "Permission Levels": "Edit",
         "Notes": "HQ 與四個海外廠區"},
        {"User Role": "用人主管", "Group": "各部門", "Permission Levels": "Approve",
         "Notes": "依部門層級"},
    ],
    "物件但欄位名大小寫底線不同": [
        {"user_role": "薪酬專員", "group": "C&B", "permission_levels": "Admin",
         "notes": "HQ"},
    ],
    "物件多帶了表頭沒有的欄位": [
        {"User Role": "IT", "Group": "資訊部", "Permission Levels": "Admin",
         "Notes": "HQ", "Extra": "負責 SSO 串接"},
    ],
    "整個欄位是一個物件": {
        "User Role": "系統管理員", "Group": "IT", "Permission Levels": "Admin",
        "Notes": "HQ"},
    "每列一個字串": ["招募專員／HR／Edit／HQ"],
    # 這一列同時是「一種角色可以隸屬多個 group」的正路 —— 提示詞要求多個
    # group 回陣列，由程式依文件語言挑分隔符（§_punct）。
    "欄位裡還有陣列": [
        ["稽核", ["稽核室", "風控"], "View", "HQ"],
    ],
    "列數比表頭多": [
        ["法務", "法務室", "View", "HQ", "只看不改"],
    ],
}


def test_coerce():
    """收斂之後一定是 `list[list[str]]`，欄數對齊，而且內容沒有掉。"""
    print("\n[形狀收斂]")
    from core.schema import FIELD_SPEC_BY_KEY, coerce_value
    spec = FIELD_SPEC_BY_KEY["roles"]
    ncol = len(spec.columns)
    for name, raw in DIALECTS.items():
        out = coerce_value(spec, raw)
        shaped = (isinstance(out, list) and out
                  and all(isinstance(r, list) and len(r) == ncol
                          and all(isinstance(c, str) for c in r) for r in out))
        check(bool(shaped), "收斂：%s" % name, "得到 %r" % (out,))

    # 不掉內容：表頭沒有的 key、巢狀陣列、以及多出來的那一欄都要留在輸出裡。
    out = coerce_value(spec, DIALECTS["物件多帶了表頭沒有的欄位"])
    check("SSO" in "".join(out[0]), "表頭外的欄位沒有被丟掉", "得到 %r" % (out,))
    out = coerce_value(spec, DIALECTS["欄位裡還有陣列"])
    check("風控" in "".join(out[0]),
          "**多個 group 被攤平而不是丟掉**（一種角色可以多 group）",
          "得到 %r" % (out,))
    out = coerce_value(spec, DIALECTS["列數比表頭多"])
    check("只看不改" in "".join(out[0]), "多出來的欄位併進最後一欄",
          "得到 %r" % (out,))

    # 欄位名對得上就照欄序放，不可以照物件自己的順序。
    out = coerce_value(spec, [{"Permission Levels": "View", "User Role": "訪客"}])
    check(out and out[0][0] == "訪客" and out[0][2] == "View",
          "照欄位名對位，不是照物件順序", "得到 %r" % (out,))

    # list 與 text 欄位同一套規則。
    out = coerce_value(FIELD_SPEC_BY_KEY["in_scope"], "只做正職")
    check(out == ["只做正職"], "list 欄位收到字串會包成一項", "得到 %r" % (out,))
    out = coerce_value(FIELD_SPEC_BY_KEY["in_scope"],
                       [{"text": "線上訂會議室"}, "取消通知"])
    check(out == ["線上訂會議室", "取消通知"], "list 欄位吃得下物件項目",
          "得到 %r" % (out,))
    out = coerce_value(FIELD_SPEC_BY_KEY["background"], ["第一段", "第二段"])
    check(isinstance(out, str) and "第二段" in out,
          "text 欄位收到陣列會併成字串", "得到 %r" % (out,))
    # 空值不可以變成一列空白 —— 那會讓 is_empty() 說謊，完整度跟著錯。
    check(coerce_value(spec, []) == [] and coerce_value(spec, None) == [],
          "空值仍然是空的")

    # --- 攤平用的標點不可以固定是中文的 -------------------------------
    #
    # 2026-09-17 審視一份 output_lang=en 的 URD 時發現：NFR 四欄的三句英文
    # 之間印著**全角頓號**（`...local hires.、Contracted workers...`）。
    # 那個中文標點是**我們自己的程式**加上去的 —— 模型回的是陣列、欄位的
    # kind 是 text，`coerce_value()` 就用頓號把它串起來。跟 Emma EN-06／
    # EN-07 完全同一類：不是模型翻譯失敗，是我們把中文寫死在輸出路徑上。
    nfr = FIELD_SPEC_BY_KEY["nfr_access"]
    three = ["Access is limited to official employees.",
             "Contractors are denied access.", "RBAC must be supported."]
    en = coerce_value(nfr, three, "en")
    check("、" not in en, "**英文文件的 text 欄位不出現全角頓號**", repr(en))
    check(en.count("\n") == 2,
          "三句話變三行（換行是語言中立的，而且那就是它原本的結構）", repr(en))
    check(all(x in en for x in three), "一句都沒有掉", repr(en))

    # 表格儲存格裡的巢狀清單也要跟著語言。
    roles = FIELD_SPEC_BY_KEY["roles"]
    multi = [{"User Role": "Manager", "Group": ["Recruiting", "TA"],
              "Permission Levels": "Approve"}]
    cell_en = coerce_value(roles, multi, "en")
    cell_zh = coerce_value(roles, multi, "zh-TW")
    flat_en, flat_zh = str(cell_en), str(cell_zh)
    check("、" not in flat_en and "Recruiting; TA" in flat_en,
          "英文表格儲存格用半角分號", flat_en)
    check("Recruiting、TA" in flat_zh,
          "**中文照樣用頓號**（負向控制：不是把頓號一律拿掉）", flat_zh)
    # 順帶釘住「用欄位名對位」：Group 一定落在第 2 欄，不是照物件順序。
    check(cell_en and cell_en[0][0] == "Manager" and "Recruiting" in cell_en[0][1],
          "多值的 Group 落在 Group 那一欄", repr(cell_en))


def test_roles_migration():
    """舊 `.urdproj` 的 User Roles 五欄要被**對位**搬到新的四欄。

    2026-09-17 欄位改成 `User Role / Group / Permission Levels / Notes`
    （對齊公司官方 template，Headcount 與 Sites 不在 template 裡）。

    **不能就這樣交給 `coerce_value()`**：它對「格數多於表頭」的處理是把多的
    併進最後一欄，於是 Headcount 落到 `Permission Levels`、Permission 跟
    Sites 一起擠進 `Notes` —— 整列錯位，而且不拋錯。使用者打開舊專案只會
    看到一張亂掉的表，不知道發生什麼事。

    而且 Headcount / Sites **不可以丟掉**：那是使用者真的填過的內容，
    併進 Notes（降級可以，掉內容不行）。
    """
    print("\n[舊 roles 五欄的遷移]")
    from core.schema import URDDocument
    old = {"meta": {"title": "舊專案"},
           "fields": {"roles": {"value": [
               ["招募專員", "Recruiting", "22", "HQ / AZ / JASM", "Edit"],
               ["HRDS", "HR Digital Solutions", "4", "HQ", "Admin"]],
               "source": "extracted", "confidence": "high", "evidence": []}}}
    rows = URDDocument.from_dict(old).field("roles").value
    check(all(len(r) == 4 for r in rows), "變成四欄", repr(rows))
    check(rows[0][0] == "招募專員" and rows[0][1] == "Recruiting",
          "角色與 group 對得上", repr(rows[0]))
    check(rows[0][2] == "Edit",
          "**Permission 落在 Permission Levels，不是被擠到 Notes**", repr(rows[0]))
    check("22" in rows[0][3] and "AZ" in rows[0][3],
          "Headcount 與 Sites 併進 Notes 而不是被丟掉", repr(rows[0]))

    # 新格式（四欄）不可以被這段遷移動到。
    fresh = {"meta": {}, "fields": {"roles": {"value": [
        ["Manager", "各部門", "Approve", "依部門層級"]],
        "source": "extracted", "confidence": "high", "evidence": []}}}
    got = URDDocument.from_dict(fresh).field("roles").value
    check(got == [["Manager", "各部門", "Approve", "依部門層級"]],
          "新格式原樣載入", repr(got))

    # 負向控制：拿掉遷移，整列必須錯位（證明上面那幾條不是白驗的）。
    from core import schema as _schema
    orig = _schema._migrate_roles
    try:
        _schema._migrate_roles = lambda v: v
        bad = URDDocument.from_dict(old).field("roles").value
        check(bad and bad[0][2] != "Edit",
              "**負向控制**：少了遷移，Permission 就不在 Permission Levels 了",
              repr(bad[0] if bad else bad))
    finally:
        _schema._migrate_roles = orig


def test_engine_warns():
    """形狀不合約時 engine 一定要留一則 warn，合約內的值則不吵。"""
    print("\n[不合約時會出聲]")
    from ai.engine import _shape_note
    from core.schema import FIELD_SPEC_BY_KEY
    spec = FIELD_SPEC_BY_KEY["roles"]
    check(bool(_shape_note(spec, DIALECTS["每列一個物件"])),
          "物件列會被指出來")
    check(bool(_shape_note(spec, DIALECTS["整個欄位是一個物件"])),
          "整個欄位是物件會被指出來")
    check(not _shape_note(spec, [["招募專員", "HR", 22, "五據點", "Edit"]]),
          "合約內的值不出聲（數字儲存格不算違規）")


def test_five_consumers(app):
    """五個消費端拿著同一份不合約的 AI 輸出，都要畫得出來且內容還在。

    直接走 `_apply_fields()`，不是自己塞好資料 —— 要驗的正是「AI 回來的東西
    經過 engine 之後，五個出口都活得下來」。
    """
    print("\n[五個消費端]")
    import json
    import tempfile
    from ai.engine import PipelineWorker
    from ai.provider import MockProvider
    from core import transcript as tr
    from core.schema import Meta, URDDocument
    from export import render

    t = tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt"))
    box = {}
    w = PipelineWorker(Meta(title="形狀測試", date="2026-09-14"), t,
                       MockProvider(delay=0))
    w.terms_proposed.connect(w.set_terms)
    w.finished.connect(lambda p: box.__setitem__("p", p))
    w.run()
    project = box.get("p")
    if project is None:
        check(False, "pipeline 跑得完")
        return
    doc = project.doc

    # 把公司實測那種形狀灌回去，走的是真正的套用路徑。
    w._apply_fields(doc, {"roles": {
        "value": DIALECTS["每列一個物件"],
        "source": "extracted", "confidence": "high", "evidence": [],
    }}, ["roles"])
    rows = doc.field("roles").value
    check(all(isinstance(r, list) for r in rows),
          "_apply_fields 之後是列的陣列", "得到 %r" % (rows,))

    # 1. UI 表格 —— 原本就是在這裡炸的那一行。
    try:
        from ui.tab_urd import FieldCard
        from core.schema import FIELD_SPEC_BY_KEY
        card = FieldCard(FIELD_SPEC_BY_KEY["roles"], doc.field("roles"), doc=doc)
        app.processEvents()
        from PyQt5.QtWidgets import QTableWidget
        tb = card.findChild(QTableWidget)
        seen = " ".join(tb.item(r, c).text()
                        for r in range(tb.rowCount())
                        for c in range(tb.columnCount())
                        if tb.item(r, c))
        check("招募專員" in seen and "用人主管" in seen, "UI 表格畫得出內容",
              "看到 %r" % seen[:80])
    except Exception as e:                                 # noqa: BLE001
        check(False, "UI 表格畫得出內容", "%s: %s" % (type(e).__name__, e))

    # 2–4. Markdown / HTML / Qt 預覽（PDF 走它）
    for label, fn in (("Markdown", render.to_markdown),
                      ("HTML", render.to_html),
                      ("Qt 預覽（PDF）", render.to_qt_preview)):
        try:
            out = fn(doc)
            check("招募專員" in out, "%s 匯出含內容" % label)
        except Exception as e:                             # noqa: BLE001
            check(False, "%s 匯出含內容" % label, "%s: %s" % (type(e).__name__, e))

    # 5. DOCX
    try:
        from export.docx_writer import write as write_docx
        p = os.path.join(tempfile.mkdtemp(), "shape.docx")
        write_docx(doc, p)
        check(os.path.getsize(p) > 0, "DOCX 匯出寫得出檔案")
    except ImportError:
        print("  --  DOCX 略過（沒有 python-docx）")
    except Exception as e:                                 # noqa: BLE001
        check(False, "DOCX 匯出寫得出檔案", "%s: %s" % (type(e).__name__, e))

    # 6. 存了再讀回來 —— 2026-09-14 之前存下的 .urdproj 裡就是壞形狀，
    #    載入路徑不收斂的話，舊檔一打開還是會在 row[c] 炸開。
    raw = json.loads(doc.to_json())
    raw["fields"]["roles"]["value"] = DIALECTS["每列一個物件"]
    back = URDDocument.from_dict(raw)
    val = back.field("roles").value
    check(all(isinstance(r, list) for r in val) and "招募專員" in "".join(val[0]),
          "舊專案檔載入時就地收斂", "得到 %r" % (val,))


def _negative_control(app):
    """把收斂改回「照收不誤」，確認上面那些檢查真的會叫。

    這類 bug 不拋錯，所以一支寫錯的驗收工具會永遠通過 —— 那比沒有工具
    更危險。不落檔，只在記憶體裡換掉再換回來。
    """
    print("\n[負向控制：把 coerce_value 拿掉]")
    from core import schema
    orig = schema.coerce_value
    schema.coerce_value = lambda spec, value: value
    saved, FAILED[:] = list(FAILED), []
    try:
        test_five_consumers(app)
        fired = len(FAILED)
    finally:
        schema.coerce_value = orig
        FAILED[:] = saved
    print("  -> 拿掉之後有 %d 項失敗" % fired)
    check(fired > 0, "負向控制：沒有收斂時檢查真的會叫")



def test_export_language(app):
    """`output_lang=en` 的文件裡，**我們的版面標籤**不可以是中文。

    2026-09-14 Emma 回報英文版 URD 的品質問題，其中 EN-06 / EN-07 的原文
    佐證寫著「英文：Requirement Detail：**「未取得」**」—— 那不是模型翻譯
    失敗，是 `export/` 把中文標籤寫死了。一份要寄給 ESMC 的英文文件，
    每個空欄位都印著兩個中文字。

    這裡量的是**我們印的字**，不是 AI 產的內容：mock 的欄位內容本來就是
    中文，那是另一回事（真實執行時它會跟著 output_lang）。所以比對的是
    標籤表本身有沒有被繞過。
    """
    print("\n[匯出標籤跟著文件語言]")
    import re
    from core.schema import Meta, URDDocument
    from export import labels, render

    zh = URDDocument.blank(Meta(title="T", date="2026-09-14", output_lang="zh-TW"))
    en = URDDocument.blank(Meta(title="T", date="2026-09-14", output_lang="en"))
    CJK = re.compile(r"[一-鿿]")

    check(CJK.search(render.footer_text(zh)) is not None, "中文版頁尾是中文")
    check(CJK.search(render.footer_text(en)) is None,
          "英文版頁尾沒有中文", render.footer_text(en)[:40])

    for fn, name in ((render.to_markdown, "Markdown"), (render.to_html, "HTML")):
        out_en = fn(en)
        # 空白文件裡除了標題與日期之外全是我們印的 chrome，所以整份掃中文
        # 就等於掃標籤。有內容的文件不能這樣掃 —— 那會掃到 AI 的產出。
        hits = sorted({m for m in CJK.findall(out_en)})
        check(not hits, "英文版 %s 沒有殘留中文標籤" % name,
              "出現 %s" % "".join(hits[:12]))

    # 每一個 key 兩種語言都要有，否則會靜默回退成中文
    missing = [k for k, row in labels.LABELS.items() if not row.get("en")]
    check(not missing, "每個標籤都有英文版", "缺 %s" % missing[:5])

    # 負向控制：把英文那一欄拿掉，上面那幾條必須會叫。
    #
    # **不要動 FAILED。** 第一版在 finally 裡寫了 `FAILED[:] = []`，把前面
    # 真正的失敗一起清掉了 —— 那一輪明明驗出「無」洩漏到英文版，返回碼
    # 卻是 0。負向控制本身就是在防「寫錯的驗收工具永遠會過」，結果它自己
    # 就是那種工具。這裡只還原被 monkeypatch 的東西，不碰任何結果。
    saved = dict(labels.LABELS["not_obtained"])
    labels.LABELS["not_obtained"] = {"zh-TW": saved["zh-TW"]}
    try:
        fired = bool(CJK.search(render.to_markdown(en)))
    finally:
        labels.LABELS["not_obtained"] = saved
    check(fired, "負向控制：抽掉英文標籤時真的會冒出中文")


def main() -> int:
    from PyQt5.QtWidgets import QApplication
    from ui import theme
    app = QApplication.instance() or QApplication(sys.argv)
    # 每一個建立 QApplication 的地方都要設調色盤，不然量到的東西跟使用者
    # 看到的不一樣（AI_CONTEXT §6.1a）。
    app.setPalette(theme.palette())

    test_coerce()
    test_roles_migration()
    test_engine_warns()
    test_five_consumers(app)
    test_export_language(app)
    if "--negative" in sys.argv:
        _negative_control(app)

    print()
    if FAILED:
        print("失敗 %d 項：" % len(FAILED))
        for f in FAILED:
            print("  -", f)
        return 1
    print("形狀收斂全部通過")
    return 0


if __name__ == "__main__":
    sys.exit(main())
