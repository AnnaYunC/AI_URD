"""Intake Form 的匯出渲染。

v1 只有 Markdown：War Room Team 要的是「今天就能貼進信件或 Ticket 系統」，
一份純文字格式已經滿足這件事，不需要先做 DOCX/PDF 才算完成（可用性 >
UI/UX > 功能完整性）。純函式、不碰 GUI，方便之後要加別種格式時直接複用
同一份組裝邏輯。
"""

from __future__ import annotations

from core.intake import IntakeForm


def to_markdown(form: IntakeForm) -> str:
    m = form.meta
    lines = [
        "# Intake Form" + ("：" + m.title if m.title.strip() else ""),
        "",
        "| | |",
        "|---|---|",
        "| Intake ID | %s |" % m.intake_id,
        "| Requestor | %s |" % (m.requestor_name.strip() or "-"),
        "| Team | %s |" % (m.team.strip() or "-"),
        "| Date | %s |" % m.date,
        "",
        "## Background & Request",
    ]
    if form.background:
        lines += ["- %s" % b for b in form.background]
    else:
        lines.append("_(未填寫)_")
    lines += [
        "",
        "## Scope",
        "、".join(form.scope) if form.scope else "_(未選擇)_",
        "",
        "## Pain-Point",
        "、".join(form.pain_points) if form.pain_points else "_(未選擇)_",
        "",
        "## Benefit (KPI)",
    ]
    if form.benefit_kpi:
        lines += ["%d. %s" % (i, k) for i, k in enumerate(form.benefit_kpi, 1)]
    else:
        lines.append("_(未填寫)_")
    lines += [
        "",
        "## System Wish Date",
        "| | |",
        "|---|---|",
        "| HRIS Integration | %s |" % (form.wish_hris_integration.strip() or "-"),
        "| Life Cycle Implementation | %s |" % (form.wish_lifecycle_implementation.strip() or "-"),
        "| Priority | %s |" % (form.wish_priority.strip() or "-"),
        "| Approving Manager | %s |" % (form.approving_manager.strip() or "-"),
    ]
    return "\n".join(lines)
