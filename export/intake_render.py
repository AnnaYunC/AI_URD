"""Intake Form 的匯出渲染。

## 四種格式，一份組裝邏輯

Markdown / HTML / Qt 預覽（＝PDF）/ DOCX 全部走 `content()` 產生的同一份
中間表示，各自只負責「把這五種區塊畫出來」。

**為什麼要這樣繞一層**：§8 記著一條「PDF 與 Export 預覽少了需求層級的
流程圖」——根因是 `to_qt_preview()` 根本沒處理那個欄位，而 Markdown /
HTML / DOCX 三種都有。典型的「四份輸出漏一份」，不拋錯、不留 log，
使用者只會拿到一份少了一段的檔案。各自組裝就一定會再發生一次。

現在漏掉一種區塊會怎樣：`_render_*` 的分派拿不到對應的分支，會**明確
丟出 KeyError**，而不是安靜地少印一段。
"""

from __future__ import annotations

from typing import List, Tuple

from core.intake import IntakeForm

# 空欄位的寫法。**匯出用「未填寫」，不用「訪談中沒有談到」**：
# 收到單子的 IT 只需要知道這裡沒有內容；「為什麼沒有」是填單者要處理的事，
# 那句話在 Intake Form 分頁上（ui/tab_intake.py）。
EMPTY = "（未填寫）"

# (kind, title, payload)
#   meta      payload = [(k, v)]
#   bullets   payload = [str]
#   inline    payload = str
#   numbered  payload = [str]
#   table     payload = [(k, v)]
Block = Tuple[str, str, object]


def content(form: IntakeForm) -> List[Block]:
    """這份表單的完整內容，與格式無關。四種輸出的**唯一**資料來源。"""
    m = form.meta
    return [
        ("meta", "", [
            ("Intake ID", m.intake_id),
            ("Requestor", m.requestor_name.strip() or "-"),
            ("Team", m.team.strip() or "-"),
            ("Date", m.date),
        ]),
        ("bullets", "Background", list(form.background)),
        ("numbered", "Request", list(form.request)),
        ("inline", "Scope", "、".join(form.scope)),
        ("inline", "Pain-Point", "、".join(form.pain_points)),
        ("numbered", "Benefit (KPI)", list(form.benefit_kpi)),
        ("table", "System Wish Date", [
            ("HRIS Integration", form.wish_hris_integration.strip() or "-"),
            ("Life Cycle Implementation",
             form.wish_lifecycle_implementation.strip() or "-"),
            ("Priority", form.wish_priority.strip() or "-"),
            ("Approving Manager", form.approving_manager.strip() or "-"),
        ]),
    ]


def title_of(form: IntakeForm) -> str:
    t = form.meta.title.strip()
    return "Intake Form" + ("：" + t if t else "")


def _h(s) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


# --------------------------------------------------------------------------
# Markdown
# --------------------------------------------------------------------------
def to_markdown(form: IntakeForm) -> str:
    L = ["# " + title_of(form), ""]
    for kind, title, payload in content(form):
        if kind == "meta":
            L += ["| | |", "|---|---|"]
            L += ["| %s | %s |" % (k, v) for k, v in payload]
            L.append("")
            continue
        L.append("## " + title)
        if kind == "bullets":
            L += ["- %s" % b for b in payload] if payload else [_it(EMPTY)]
        elif kind == "inline":
            L.append(payload if payload else _it(EMPTY))
        elif kind == "numbered":
            L += (["%d. %s" % (i, k) for i, k in enumerate(payload, 1)]
                  if payload else [_it(EMPTY)])
        elif kind == "table":
            L += ["| | |", "|---|---|"]
            L += ["| %s | %s |" % (k, v) for k, v in payload]
        else:
            raise KeyError("Markdown 沒有處理 %r 這種區塊" % kind)
        L.append("")
    return "\n".join(L).rstrip() + "\n"


def _it(s: str) -> str:
    return "_%s_" % s


# --------------------------------------------------------------------------
# HTML（自包含單檔，可以直接寄出或貼進 Wiki）
# --------------------------------------------------------------------------
_CSS = """
body{font-family:'Noto Sans TC','Microsoft JhengHei','PingFang TC',sans-serif;
 color:#1F2328;max-width:820px;margin:40px auto;padding:0 24px;line-height:1.65;}
h1{font-size:26px;margin:0 0 4px;}
h2{font-size:16px;margin:28px 0 8px;padding-bottom:6px;border-bottom:1px solid #E0E3E7;
 letter-spacing:.04em;text-transform:uppercase;color:#5F6368;}
table{border-collapse:collapse;width:100%;margin:8px 0;}
td{border:1px solid #E0E3E7;padding:8px 12px;vertical-align:top;}
td.k{width:220px;color:#5F6368;background:#F8F9FA;}
ul,ol{margin:8px 0;padding-left:22px;}
li{margin:4px 0;}
.empty{color:#6E7378;font-style:italic;}
"""


def to_html(form: IntakeForm) -> str:
    P = ["<!DOCTYPE html><html lang='zh-Hant'><head><meta charset='utf-8'>",
         "<title>%s</title><style>%s</style></head><body>" % (
             _h(title_of(form)), _CSS),
         "<h1>%s</h1>" % _h(title_of(form))]
    for kind, title, payload in content(form):
        if kind == "meta":
            P.append(_html_table(payload))
            continue
        P.append("<h2>%s</h2>" % _h(title))
        if kind == "bullets":
            P.append("<ul>%s</ul>" % "".join("<li>%s</li>" % _h(b) for b in payload)
                     if payload else _html_empty())
        elif kind == "inline":
            P.append("<p>%s</p>" % _h(payload) if payload else _html_empty())
        elif kind == "numbered":
            P.append("<ol>%s</ol>" % "".join("<li>%s</li>" % _h(k) for k in payload)
                     if payload else _html_empty())
        elif kind == "table":
            P.append(_html_table(payload))
        else:
            raise KeyError("HTML 沒有處理 %r 這種區塊" % kind)
    P.append("</body></html>")
    return "\n".join(P)


def _html_empty() -> str:
    return "<p class='empty'>%s</p>" % _h(EMPTY)


def _html_table(rows) -> str:
    return "<table>%s</table>" % "".join(
        "<tr><td class='k'>%s</td><td>%s</td></tr>" % (_h(k), _h(v)) for k, v in rows)


# --------------------------------------------------------------------------
# Qt 預覽（＝PDF 的來源）
#
# QTextBrowser / QTextDocument 只吃有限的 rich-text 子集：**不支援** flex、
# grid、border-radius、letter-spacing，所以版面一律用 table 排（與
# export/render.to_qt_preview 同一條限制，改其中一個要想到另一個）。
# --------------------------------------------------------------------------
def to_qt_preview(form: IntakeForm) -> str:
    P = ["<body style=\"font-family:'Noto Sans TC','Microsoft JhengHei',"
         "'PingFang TC',sans-serif; color:#1F2328;\">",
         "<h1 style='font-size:22px;'>%s</h1>" % _h(title_of(form))]
    for kind, title, payload in content(form):
        if kind == "meta":
            P.append(_qt_table(payload))
            continue
        P.append("<p style='font-size:13px; color:#5F6368; margin-top:18px;'>"
                 "<b>%s</b></p>" % _h(title))
        if kind == "bullets":
            P.append(_qt_list(payload, ordered=False))
        elif kind == "inline":
            P.append("<p>%s</p>" % (_h(payload) if payload else _qt_empty()))
        elif kind == "numbered":
            P.append(_qt_list(payload, ordered=True))
        elif kind == "table":
            P.append(_qt_table(payload))
        else:
            raise KeyError("Qt 預覽沒有處理 %r 這種區塊" % kind)
    P.append("</body>")
    return "\n".join(P)


def _qt_empty() -> str:
    return "<span style='color:#6E7378;'><i>%s</i></span>" % _h(EMPTY)


def _qt_list(items, *, ordered: bool) -> str:
    if not items:
        return "<p>%s</p>" % _qt_empty()
    tag = "ol" if ordered else "ul"
    return "<%s>%s</%s>" % (tag, "".join("<li>%s</li>" % _h(x) for x in items), tag)


def _qt_table(rows) -> str:
    cells = "".join(
        "<tr>"
        "<td width='220' bgcolor='#F8F9FA' style='padding:6px 10px; color:#5F6368;'>%s</td>"
        "<td style='padding:6px 10px;'>%s</td></tr>" % (_h(k), _h(v))
        for k, v in rows)
    return ("<table width='100%%' cellspacing='0' cellpadding='0' border='1' "
            "bordercolor='#E0E3E7' style='border-collapse:collapse;'>%s</table>" % cells)
