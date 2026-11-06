"""證據集自足性驗收：**一份 `.urdproj` 打得開就查得回每一則引文的原文。**

用法（在 urd_studio/ 根目錄）：
    QT_QPA_PLATFORM=offscreen python tools/uitest_sources.py

守的是鐵則 13 的後半句 ——「一份 URD ＝ 一次執行 ＝ **一組自足的證據集**」。

這一支存在的理由是一個潛伏很久、而且完全不拋錯的洞（2026-09-09 發現）：

* `Project` 只存得下**一份**逐字稿，參考附件的正典文字**根本沒有寫進
  `.urdproj`**。所以存檔再開啟之後，一則標著 `D1-0042` 的引文已經沒有
  原文可以對回去了 —— 那份檔案並沒有兌現「自足」兩個字。
* `TranscriptDoc.to_dict()` 走 `asdict()`，所以 `kind` 與 `source_id`
  一直有寫出去，但 `from_dict()` **漏了讀回來**。單一逐字稿的年代那兩個值
  剛好都是 `interview` / `T1`，於是完全看不出來；一旦同一份專案檔裡有
  兩份以上的來源，佐證就會靜默掛到別的來源上。

兩件事的共同點跟這個專案其他的坑一樣：**程式一切正常、畫面看起來也正常**，
只是某個功能安靜地不見了。所以只能靠工具攔。

每一條檢查都做過負向控制（把修好的地方改回壞掉的樣子，確認它真的會叫）。
"""

import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:                                          # noqa: BLE001
    pass

FAILED = []




def _qa_text(doc) -> str:
    """匯出的追問表（Word）裡的全部文字 —— 段落與表格儲存格都要收。

    2026-09-14 之前這裡比對的是 `to_outline_markdown()` 的字串。訪談大綱
    與追問表的題目本來就完全相同，只留一份之後大綱那個函式就沒有了
    （使用者要求只留 `追問表.docx`）。守的東西不變：**畫面上看到的缺口，
    匯出的檔案裡一定也要有**。
    """
    import tempfile
    from export import docx_writer
    p = docx_writer.write_qa_sheet(
        doc, os.path.join(tempfile.mkdtemp(), "qa.docx"))
    import docx                                              # type: ignore
    d = docx.Document(p)
    parts = [x.text for x in d.paragraphs]
    for tb in d.tables:
        for row in tb.rows:
            parts += [c.text for c in row.cells]
    return " ".join(parts)

def check(ok: bool, what: str, detail: str = ""):
    if ok:
        print("  OK  %s" % what)
    else:
        FAILED.append(what)
        print("  NG  %s%s" % (what, ("　—— " + detail) if detail else ""))


# 與 `tools/uitest_attachment.py` 用同一份 fixture，而它的行號與
# `ai/mockdata.py` 的附件佐證（D1-0008 / D1-0014）對齊 —— 換一份更短的
# 會讓那些引用落在檔案外面，測到的就不是「查不查得回原文」而是
# 「fixture 夠不夠長」。踩過一次，記在這裡。
MD_DOC = """# Offer 核准作業辦法

招募專員填寫 Offer 申請單並附上薪資試算表。
用人主管應於三個工作天內完成核准。

| 姓名 | 員工編號 | 分機 | 角色 | 權責 |
| --- | --- | --- | --- | --- |
| 陳彥廷 | A123456 | 2317 | 招募專員 | 填寫申請單 |
| 林小美 | A123457 | 2318 | HR 薪酬 | 複核薪資級距 |
| 王大明 | A123458 | 2319 | 用人主管 | 核准 |

薪資相關欄位僅限 HR 薪酬與用人主管檢視。
核准紀錄應保存五年，供內部稽核查閱。
"""


# --------------------------------------------------------------------------
def _sample_project(tmp: str):
    """做一份「一份逐字稿 ＋ 一份附件」的專案，兩邊都有真的行號。"""
    from core import attachment as A, transcript as tr
    from core.project import Project

    md = os.path.join(tmp, "sop.md")
    open(md, "w", encoding="utf-8").write(MD_DOC)
    att, _info = A.parse_file(md, "D1")
    t = tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt"))
    return Project(transcript=t, others=[att]), t, att


def test_roundtrip():
    """存檔再開啟，每一份來源的原文都還在，而且掛在正確的 source_id 上。"""
    print("\n[.urdproj 往返]")
    from core.project import Project

    tmp = tempfile.mkdtemp(prefix="urd_src_")
    try:
        p, t, att = _sample_project(tmp)
        ref = att.lines[0].ref
        check(ref.startswith("D1-"), "附件的行號自帶來源前綴", ref)

        path = os.path.join(tmp, "x.urdproj")
        p.save(path)
        q = Project.load(path)

        check(sorted(q.docs()) == ["D1", "T1"],
              "docs() 涵蓋每一份來源",
              "實際：%s" % sorted(q.docs()))
        check(len(q.others) == 1 and q.others[0].lines,
              "附件的正典文字真的存進了 .urdproj",
              "少了它，重新開啟之後 D1-xxxx 的引文就對不回原文")
        check(q.others[0].kind == "document" and q.others[0].source_id == "D1",
              "kind 與 source_id 讀得回來",
              "實際：kind=%s source_id=%s" % (q.others[0].kind, q.others[0].source_id))
        line = q.docs().get("D1").line(ref)
        check(line is not None and line.text == att.lines[0].text,
              "用行號查得回附件的原文")
        check(len(q.transcript.lines) == len(t.lines),
              "主逐字稿不受影響（欄位名沒動，舊呼叫端一行都不用改）")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_negative_control():
    """把 from_dict 改回「不讀 kind/source_id」，上面那條檢查必須會叫。

    這一段是**負向控制**，不是額外功能。這類 bug 不拋錯，所以一支寫錯的
    驗收工具會永遠通過 —— 那比沒有工具更危險。
    """
    print("\n[負向控制]")
    from core import transcript as tr
    from core.project import Project

    tmp = tempfile.mkdtemp(prefix="urd_src_neg_")
    orig = tr.TranscriptDoc.from_dict
    try:
        p, _t, _att = _sample_project(tmp)
        path = os.path.join(tmp, "x.urdproj")
        p.save(path)

        def broken(d):
            doc = orig(d)
            doc.kind, doc.source_id = "interview", "T1"     # 修好之前的行為
            return doc

        tr.TranscriptDoc.from_dict = staticmethod(broken)
        q = Project.load(path)
        # 壞掉的版本會把附件也當成 T1，於是 docs() 只剩一個 key，
        # 而附件的引文就查不到原文了。
        check(sorted(q.docs()) != ["D1", "T1"],
              "負向控制：不讀回 source_id 時，docs() 會少一份來源",
              "如果這條沒叫，代表 test_roundtrip 的檢查是假的")
    finally:
        tr.TranscriptDoc.from_dict = staticmethod(orig)
        shutil.rmtree(tmp, ignore_errors=True)


def test_legacy_project():
    """舊的 .urdproj 沒有 `others` 鍵，必須照樣讀得開、行為不變。"""
    print("\n[舊專案檔相容]")
    import json
    from core.project import Project

    tmp = tempfile.mkdtemp(prefix="urd_src_old_")
    try:
        p, _t, _att = _sample_project(tmp)
        path = os.path.join(tmp, "old.urdproj")
        p.save(path)
        d = json.load(open(path, encoding="utf-8"))
        d.pop("others", None)                              # 模擬 2026-09-09 之前的檔
        json.dump(d, open(path, "w", encoding="utf-8"), ensure_ascii=False)

        q = Project.load(path)
        check(q.others == [], "沒有 others 鍵時讀成空的，不拋例外")
        check(sorted(q.docs()) == ["T1"], "舊檔的行為與改動前完全相同")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_engine_persists_sources():
    """跑完一條真的 pipeline，附件的正典文字要跟著存進專案檔。"""
    print("\n[pipeline 落檔]")
    from ai.engine import PipelineWorker
    from ai.provider import MockProvider
    from core import attachment as A, transcript as tr
    from core.project import Project
    from core.schema import Meta

    tmp = tempfile.mkdtemp(prefix="urd_src_eng_")
    try:
        md = os.path.join(tmp, "sop.md")
        open(md, "w", encoding="utf-8").write(MD_DOC)
        att, _ = A.parse_file(md, "D1")
        t = tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt"))

        box = {}
        w = PipelineWorker(Meta(title="來源持久化"), t, MockProvider(delay=0),
                           attachments=[att])
        w.terms_proposed.connect(w.set_terms)
        w.finished.connect(lambda p: box.__setitem__("p", p))
        w.failed.connect(lambda m: box.__setitem__("e", m))
        w.run()
        if "p" not in box:
            check(False, "帶附件跑得完整條 pipeline", box.get("e", ""))
            return
        p = box["p"]
        check(sorted(p.docs()) == ["D1", "T1"],
              "跑完的 Project 帶著全部來源")
        check(os.path.exists(p.path or ""), "專案檔有落地")

        q = Project.load(p.path)
        docev = [e for f in q.doc.fields.values() for e in f.evidence
                 if e.source_id != "T1"]
        check(bool(docev), "最終文件裡真的有文件佐證")
        # **只要求通過本地比對的那些查得回原文。** 「查無此句」本來就查不到，
        # 那是它的定義（§4.2a）—— 把它們一起要求，測到的就不是持久化，
        # 而是 mock 資料的行號準不準。
        cited = [e for e in docev if e.verified]
        resolved = [e for e in cited
                    if (q.docs().get(e.source_id) is not None
                        and q.docs()[e.source_id].line(e.line_ref) is not None)]
        check(bool(cited), "文件佐證裡有通過本地比對的")
        check(len(resolved) == len(cited),
              "重新開啟之後，每一則成立的文件佐證都查得回原文",
              "%d / %d 查得到" % (len(resolved), len(cited)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_evidence_panel_resolves_all_sources():
    """佐證面板的「查無此句」要貼得出原文 —— 附件的行號也要查得到。

    以前 `_line_text()` 只查訪談逐字稿，附件的引用永遠貼不出原文，
    而那正是使用者要判斷「這則引用能不能信」時最需要看到的東西。
    """
    print("\n[佐證面板回查原文]")
    from PyQt5.QtWidgets import QApplication
    from core import attachment as A, transcript as tr
    from ui import theme as T
    from ui.tab_urd import EvidencePanel, as_docs

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setPalette(T.palette())                # 每個建立 QApplication 的地方都要設

    tmp = tempfile.mkdtemp(prefix="urd_src_ui_")
    try:
        md = os.path.join(tmp, "sop.md")
        open(md, "w", encoding="utf-8").write(MD_DOC)
        att, _ = A.parse_file(md, "D1")
        t = tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt"))

        panel = EvidencePanel()
        panel.set_document(None, {"T1": t, "D1": att})
        check(bool(panel._line_text(att.lines[0].ref)),
              "附件的行號查得到原文",
              "傳進去的是 Project.docs()，不再只有逐字稿")
        check(bool(panel._line_text(t.lines[0].ref)),
              "逐字稿的行號照樣查得到（沒有為了新功能弄壞舊的）")
        check(panel._line_text("D9-9999") == "",
              "查不到就回空字串，不硬湊")

        # 只傳單一逐字稿的舊寫法也要收得下 —— 傳錯型別不會拋錯，
        # 只會讓這個功能安靜消失，所以在入口收斂一次。
        panel2 = EvidencePanel()
        panel2.set_document(None, t)
        check(bool(panel2._line_text(t.lines[0].ref)),
              "只傳一份逐字稿的舊呼叫法仍然有效")
        check(as_docs(None) == {} and as_docs(t) == {"T1": t},
              "as_docs() 收斂三種輸入")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_assign_source():
    """行號的來源前綴：**每一份都帶**，而舊的裸行號仍然查得回去。

    2026-09-15 之前 T1 刻意是裸行號 `L0001`，理由是加前綴會把舊的
    `.urdproj`、mockdata 與提示詞範例一次切斷。使用者回報「一份是 L 開頭、
    第二份是 T2 開頭」很難理解 —— 一份文件裡兩種行號格式確實沒有道理。

    切斷追溯鏈的風險改用 `TranscriptDoc.line()` 的查找容錯解決，所以這裡
    **兩件事都要驗**：新格式統一了，舊格式也還查得到。少驗後者的話，
    一整份舊專案的佐證會集體變成「查無此句」，而且不拋錯。
    """
    print("\n[來源代號與行號]")
    from core import transcript as tr
    from core.schema import source_of_ref

    t1 = tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt"))
    t2 = tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt"))

    tr.assign_source(t1, "T1")
    tr.assign_source(t2, "T2")

    check(t1.lines[0].ref == "T1-0001",
          "**T1 的行號也帶前綴**（不再是裸的 L0001）", t1.lines[0].ref)
    check(t2.lines[0].ref == "T2-0001", "T2 的行號帶前綴", t2.lines[0].ref)
    # **舊格式的容錯**：2026-09-15 之前存的專案檔、以及模型照舊習慣回的
    # `L0042`，都必須還查得回去。
    check(t1.line("L0001") is t1.lines[0],
          "**舊的裸行號 L0001 仍然查得回同一行**",
          "查不到的話，舊專案的佐證會集體變成「查無此句」")
    check(t1.line("D1-0001") is None,
          "**帶別的來源前綴就不可以查到**",
          "容錯只能對裸行號做，否則 D1 的引文會在 T1 裡找到「第 1 行」")
    check(source_of_ref(t1.lines[5].ref) == "T1"
          and source_of_ref(t2.lines[5].ref) == "T2",
          "兩種行號都還原得回正確的來源")
    check(len({l.ref for l in t1.lines} & {l.ref for l in t2.lines}) == 0,
          "兩份逐字稿的行號完全不重疊",
          "撞號的話兩份不同的文字共用一組行號，佐證會指到錯的那一份")


def test_multi_transcript_pipeline():
    """兩份逐字稿跑同一條 pipeline：來源、輪次、落檔都要對。"""
    print("\n[多份逐字稿]")
    from ai.engine import PipelineWorker
    from ai.provider import MockProvider
    from core import transcript as tr
    from core.project import Project
    from core.schema import Meta

    t1 = tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt"))
    t2 = tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt"))
    t2.filename = "round2.txt"
    t2.round_no = 2

    w = PipelineWorker(Meta(title="第二輪"), [t1, t2], MockProvider(delay=0))
    check([t.source_id for t in w.transcripts] == ["T1", "T2"],
          "來源代號由 engine 權威指派",
          "第二輪是新解析出來的，source_id 預設也是 T1 —— 不重新指派就會撞號")
    check(len(w.all_chunks()) == len(t1.chunks()) + len(t2.chunks()),
          "兩份的 chunk 都進了 Extract")
    check(sorted(w.docs) == ["T1", "T2"], "驗證用的正典文字兩份都在")

    box = {}
    w.terms_proposed.connect(w.set_terms)
    w.finished.connect(lambda p: box.__setitem__("p", p))
    w.failed.connect(lambda m: box.__setitem__("e", m))
    w.run()
    if "p" not in box:
        check(False, "兩份逐字稿跑得完整條 pipeline", box.get("e", ""))
        return
    p = box["p"]
    ids = [s.id for s in p.doc.sources]
    check(ids == ["T1", "T2"], "sources 兩份都記錄了", "實際：%s" % ids)
    rounds = {s.id: s.round_no for s in p.doc.sources}
    check(rounds == {"T1": 1, "T2": 2}, "輪次跟著記下來", "實際：%s" % rounds)
    check(sorted(p.docs()) == ["T1", "T2"], "跑完的 Project 帶著兩份正典文字")

    q = Project.load(p.path)
    check(sorted(q.docs()) == ["T1", "T2"], "存檔再開啟，兩份都還在")
    check(q.docs()["T2"].line("T2-0001") is not None,
          "第二輪的行號查得回原文")
    kinds = {s.id: s.kind for s in q.doc.sources}
    check(set(kinds.values()) == {"interview"},
          "兩份都是 interview —— 輪次不改變 kind，也就不影響任何判定")


def test_round_is_label_only():
    """輪次只是標籤：它不可以改變完整度或「未經訪談確認」的判定。

    這條看起來像廢話，但它守的正是 §11.6 的底線 —— 一旦有人把
    「第二輪」拿來當成某種加權或降級的依據，`n/n Sections Filled`
    就會變成一個沒有人算得出來的數字。
    """
    print("\n[輪次只是標籤]")
    from core import completeness as C
    from core.schema import Meta, Source, URDDocument

    doc = URDDocument.blank(Meta(title="X"))
    doc.sources = [Source(id="T1", kind="interview", title="r1.txt", round_no=1)]
    before = C.compute(doc)
    doc.sources.append(Source(id="T2", kind="interview", title="r2.txt", round_no=2))
    after = C.compute(doc)
    check((before.sections_filled, before.unconfirmed, before.extracted)
          == (after.sections_filled, after.unconfirmed, after.extracted),
          "多一輪訪談不會改變完整度統計")
    check(doc.source("T2").is_interview,
          "第二輪照樣是 interview，能單獨支撐一條需求")


def test_terms_sample_is_shared():
    """詞表樣本的額度要分給每一份逐字稿。

    第二輪是另一次錄音，有它自己的新誤植。全部接起來再截斷的話，
    第一輪夠長就會把第二輪整個擠掉，而且不會有任何訊號。
    """
    print("\n[詞表樣本]")
    from ai.engine import PipelineWorker, TERMS_SAMPLE_CHARS
    from ai.provider import MockProvider
    from core import transcript as tr
    from core.schema import Meta

    t1 = tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt"))
    t2 = tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt"))
    t2.lines[0].text = "獨有的第二輪句子ZZZ"

    w = PipelineWorker(Meta(), [t1, t2], MockProvider(delay=0))
    sample = w._terms_sample()
    check("獨有的第二輪句子ZZZ" in sample,
          "第二輪的內容有出現在送給 AI 的樣本裡")
    check(len(sample) <= TERMS_SAMPLE_CHARS + 64,
          "樣本總長度仍在預算內", "實際 %d 字" % len(sample))


def test_upload_page_multi():
    """Upload 頁收得下多份逐字稿，而且輪次是**看得見、改得動**的。"""
    print("\n[Upload 頁]")
    from PyQt5.QtWidgets import QApplication, QComboBox
    from ui import theme as T
    from ui.w_upload import UploadPage

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setPalette(T.palette())

    sample = os.path.join(ROOT, "samples", "sample_transcript.txt")
    sample_en = os.path.join(ROOT, "samples", "sample_transcript_en.txt")

    page = UploadPage()
    check(page.transcript is None, "一開始沒有逐字稿")
    page._load_file(sample)
    check(len(page.transcripts) == 1 and page.transcript is not None,
          "載入第一份")
    # **用 isHidden() 不是 isVisible()。** 後者會受祖先影響 —— 這一頁根本
    # 沒有 show() 過，isVisible() 對每一個子 widget 都回 False，寫成
    # `not drop.isVisible()` 就變成一條永遠通過的檢查（§6.4 踩過同一個坑）。
    check(page.drop.isHidden(), "投放區在有檔之後收起")
    check(not page.btn_add_tr.isHidden(), "「加入逐字稿」一直都在")
    combos1 = page.tr_box.itemAt(0).widget().findChildren(QComboBox)
    check(not combos1,
          "只有一份時不顯示輪次下拉",
          "單一逐字稿沒有「第幾輪」的問題，多一個下拉只是噪音")

    est1 = page.estimate.text()
    page._load_file(sample_en)
    check(len(page.transcripts) == 2, "載入第二份")
    check(page.estimate.text() != est1,
          "預估跟著兩份一起變",
          "只算第一份的話，加了第二輪畫面上的數字會原地不動")
    check(page._load_file(sample) is None and len(page.transcripts) == 2,
          "同一個檔案不會被加兩次")

    row0 = page.tr_box.itemAt(0).widget()
    combos = row0.findChildren(QComboBox)
    check(bool(combos), "兩份以上時每一列都有輪次下拉")
    if combos:
        cb = combos[0]
        cb.setCurrentIndex(1)                       # 第 2 輪
        check(page.transcripts[0][0].round_no == 2,
              "改下拉真的寫回資料，不是只有畫面在動")

    # 移除之後不可以留下孤兒狀態
    page._remove_transcript(page.transcripts[0][1])
    check(len(page.transcripts) == 1, "移除得掉")
    check(page.path == page.transcripts[0][1],
          "移除第一份之後 path 跟著換，不會指向已經不在清單裡的檔案")
    page._clear_file()
    check(page.transcripts == [] and page.transcript is None, "全部清得掉")
    check(page.estimate.text() == "尚未選擇逐字稿" or "尚未" in page.estimate.text(),
          "清空之後預估也回到初始狀態")


def _mock_round1():
    """跑一次 mock pipeline 拿到一份 R1 的 URD。"""
    from ai.engine import PipelineWorker
    from ai.provider import MockProvider
    from core import transcript as tr
    from core.schema import Meta

    t = tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt"))
    box = {}
    w = PipelineWorker(Meta(title="第一輪"), t, MockProvider(delay=0))
    w.terms_proposed.connect(w.set_terms)
    w.finished.connect(lambda p: box.__setitem__("p", p))
    w.failed.connect(lambda m: box.__setitem__("e", m))
    w.run()
    return box.get("p"), t


def _sheet(doc, path: str, *, answer: str = "一個月大約 30 件，尖峰 50 件",
           who: str = "林小美", only_first: int = -1) -> str:
    """做一份追問表（Word），並在答案欄填字。`only_first=0` 就是空白表。

    2026-09-14 之前這裡填的是 Markdown 字串。匯出只剩 Word 之後，測試也
    跟著走使用者真正拿到的那個檔案 —— 填在 Markdown 裡測不到「Word 表格
    的格子邊界有沒有保住」，而那正好是當時壞掉的地方。
    """
    from export import docx_writer
    docx_writer.write_qa_sheet(doc, path)
    import docx                                              # type: ignore
    wd = docx.Document(path)
    n = 0
    for tb in wd.tables:
        for r in tb.rows[1:]:
            if not r.cells[0].text.strip().startswith("Q-"):
                continue
            if only_first >= 0 and n >= only_first:
                continue
            r.cells[3].text = answer
            r.cells[4].text = who
            n += 1
    wd.save(path)
    return path


def test_qa_sheet_docx():
    """Word 版追問表：填得下去，而且讀得回來。

    2026-09-14 使用者回報「md 格式不便於 user 操作」。改出 Word 版的時候
    才發現**讀回來那條路本來就是斷的**：`ACCEPT` 收 `.docx`，但當時走的是
    逐字稿的 `_parse_docx()`，它把一列併成「第一格：其餘格連在一起」，
    於是答案與回答人黏成同一串、`_split_row()` 只看得到一格，整份表格
    讀出來是「0 題有答案」—— 不拋錯，使用者只會覺得追問表沒有用。

    所以這裡驗的是**往返**，不是「檔案產得出來」：在真正的 Word 表格
    儲存格裡填字，再讀回來看答案、回答人、行號、closure 都對。
    """
    print("\n[Word 版追問表]")
    import tempfile

    from core import qa
    from export import docx_writer, render

    p, _t = _mock_round1()
    if p is None:
        check(False, "pipeline 跑得完")
        return
    doc = p.doc
    path = docx_writer.write_qa_sheet(doc, os.path.join(tempfile.mkdtemp(), "qa.docx"))
    check(os.path.getsize(path) > 0, "Word 版產得出來")

    try:
        import docx                                          # type: ignore
    except ImportError:
        print("  --  略過（沒有 python-docx）")
        return

    # 題號必須就是 `outline_questions()` 排出來的那一批 —— 畫面上的大綱、
    # 本地的 field_map、以及這份表格三者靠它對齊。
    wd = docx.Document(path)
    qids = [r.cells[0].text.strip() for tb in wd.tables for r in tb.rows[1:]
            if r.cells[0].text.strip().startswith("Q-")]
    want_qids = [q["qid"] for q in render.outline_questions(doc)]
    check(qids == want_qids and len(qids) > 1, "題號與畫面上的大綱完全一致",
          "word=%s 應為=%s" % (qids[:3], want_qids[:3]))
    # 只看題目表格：文件末尾的「本次使用的來源」只有三欄，一起走會越界。
    qrows = [r for tb in wd.tables for r in tb.rows[1:]
             if r.cells[0].text.strip().startswith("Q-")]
    check(bool(qrows) and all(r.cells[3].text.strip() == "" for r in qrows),
          "答案欄留白給人填")

    # 在真的儲存格裡填字（使用者會做的事），再讀回來。
    want = "一個月六十到八十件，旺季破一百"
    n = 0
    for r in qrows:
        if n < 3:
            r.cells[3].text = want
            r.cells[4].text = "陳總務"
            n += 1
    wd.save(path)

    sheet = qa.parse_file(path, field_map=qa.field_map_of(doc))
    check(len(sheet.items) == len(want_qids), "題目全部讀得回來",
          "讀到 %d 題，應該有 %d 題" % (len(sheet.items), len(want_qids)))
    check(len(sheet.answered) == n, "填了幾題就讀回幾題",
          "讀到 %d 題有答案" % len(sheet.answered))
    got = sheet.answered[0] if sheet.answered else None
    check(bool(got) and want in got.answer, "答案欄的文字沒有黏到別欄",
          "得到 %r" % (got.answer if got else None,))
    check(bool(got) and got.respondent == "陳總務", "回答人讀得到",
          "得到 %r" % (got.respondent if got else None,))
    check(bool(sheet.doc) and sheet.doc.lines
          and sheet.doc.lines[0].ref.startswith("Q1-"),
          "答案編得到行號（引文才查得回去）")
    check(qa.closure(sheet, doc)[0] == n, "closure 算得出這一輪回了幾題")

    # 負向控制：換回舊的讀法，確認上面那幾條真的會叫。
    from core.transcript import _parse_docx
    old_rows = [t for _sp, t, _ts in _parse_docx(path)]
    old_answers = sum(1 for r in old_rows
                      for c in [qa._split_row(r)]
                      if len(c) >= 4 and c[3].strip())
    check(old_answers == 0 and len(sheet.answered) > 0,
          "負向控制：舊的 docx 讀法確實一題都讀不到",
          "舊讀法讀到 %d 題" % old_answers)


def test_qa_custom_and_unnumbered():
    """**自己加的題目**與**填表的人自己加的列**（2026-11-06）。兩件事都不拋錯：

    1. 補齊清單裡自己加的題目：Q-ID 排在 AI 題目後面（插在中間的話，已經
       寄出去的追問表題號會整串錯位，答案對到別的欄位），在 Word 版自成
       一組，填了答案讀得回來，算進 closure。
    2. 填表的人在 Word 表格裡自己插一列、Q-ID 空著：以前整列被略過，
       答案就不見了。現在照樣讀進正典文字，但不算 closure（它不是上一輪
       問的題目），而「本次使用的來源」那張表不會被誤收。
    """
    print("\n[自己加的題目／填表的人自己加的列]")
    import tempfile

    from core import qa
    from export import docx_writer, render
    from export.render import LBL

    p, _t = _mock_round1()
    if p is None:
        check(False, "pipeline 跑得完")
        return
    doc = p.doc
    before = [q["qid"] for q in render.outline_questions(doc)]
    mine = "新系統上線後，舊系統裡進行中的案件要不要搬過去？"
    # 重要性選 high、面向選第一個：舊的排序規則會把它排到最前面。
    from core import aspect as asp
    first_aspect = next(iter(asp.scheme().keys()))
    doc.add_custom_question(mine, aspect=first_aspect, severity="high")
    qs = render.outline_questions(doc)
    check([q["qid"] for q in qs[:len(before)]] == before,
          "加一題之後，AI 題目的 Q-ID 一個都沒變")
    check(qs[-1]["ask"] == mine and qs[-1]["kind"] == "user" and qs[-1]["custom"],
          "自己加的題目排在最後，算「自行新增」不算 AI 建議", str(qs[-1]))

    # 負向控制：自己加的題目跟 AI 題目一起排序（舊規則）時，上面那條真的會叫。
    from core import checklist as cl
    orig = cl._assign_qids

    def _old(items):
        order = {k: i for i, k in enumerate(asp.scheme().keys())}
        asks = [it for it in items if it.is_ask]
        asks.sort(key=lambda it: (order.get(it.aspect, len(order)), cl.SEV_ORDER[it.severity],
                                  0 if it.origin == cl.ORIGIN_GAP else 1))
        for n, it in enumerate(asks, 1):
            it.qid = "Q-%02d" % n
    cl._assign_qids = _old
    try:
        shifted = [q["qid"] for q in render.outline_questions(doc)[:len(before)]] != before \
            or render.outline_questions(doc)[-1]["ask"] != mine
    finally:
        cl._assign_qids = orig
    check(shifted, "負向控制：照舊規則排序時，AI 題目的題號真的會被推動")

    total, _gap, _ai, user = render.qa_sheet_counts(doc)
    check(user == 1 and total == len(before) + 1, "題數另計「自行新增」")

    path = docx_writer.write_qa_sheet(doc, os.path.join(tempfile.mkdtemp(), "qa.docx"))
    try:
        import docx                                          # type: ignore
    except ImportError:
        print("  --  略過（沒有 python-docx）")
        return
    wd = docx.Document(path)
    heads = [pp.text.strip() for pp in wd.paragraphs if pp.text.strip()]
    check(LBL(doc, "qa_group_custom") in heads, "Word 版有「自行新增的題目」那一組", str(heads))
    qtables = [tb for tb in wd.tables if tb.rows[0].cells[0].text.strip() == "Q-ID"]
    last = qtables[-1].rows[-1]
    check(last.cells[1].text.strip() == mine and last.cells[0].text.strip() == qs[-1]["qid"],
          "自己加的題目在最後一張表、題號跟畫面一樣")
    last.cells[3].text = "要，只搬還沒核准的"
    last.cells[4].text = "陳總務"
    # 填表的人在第一張題目表格裡自己插一列，Q-ID 空著。
    extra_q, extra_a = "月底結帳日會不會卡件？", "會，25 號之後的件下個月才處理"
    row = qtables[0].add_row()
    for i, v in enumerate(["", extra_q, "", extra_a, "林小美"]):
        row.cells[i].text = v
    wd.save(path)

    sheet = qa.parse_file(path, field_map=qa.field_map_of(doc))
    got = next((i for i in sheet.items if i.qid == qs[-1]["qid"]), None)
    check(got is not None and "只搬還沒核准" in got.answer, "自己加的題目，答案讀得回來")
    check(len(sheet.unnumbered) == 1 and sheet.unnumbered[0].answer == extra_a,
          "**填表的人自己加的列讀得到**（而且只有那一列，來源表不會被誤收）",
          str([(i.question, i.answer) for i in sheet.unnumbered]))
    check(any(extra_q in ln.text and extra_a in ln.text for ln in sheet.doc.lines),
          "那一列進了正典文字（之後才引用得到）")
    check(qa.closure(sheet, doc) == (1, total),
          "closure 只算有 Q-ID 的題目", str(qa.closure(sheet, doc)))

    # 負向控制：拿掉這條路（舊行為），上面那條真的會叫。
    orig_extra = qa._extra_row
    qa._extra_row = lambda cells: None
    try:
        bad = qa.parse_file(path)
    finally:
        qa._extra_row = orig_extra
    check(len(bad.unnumbered) == 0, "負向控制：舊讀法確實把那一列丟掉")

    # 存檔再開：題目跟著專案檔走；JSON 匯出（那是 URD）不帶它。
    from core.project import Project
    sp = os.path.join(tempfile.mkdtemp(), "x.urdproj")
    p.save(sp)
    back = Project.load(sp)
    check([q.question for q in back.doc.custom_questions] == [mine],
          "存檔再開，自己加的題目還在")
    check("custom_questions" not in back.doc.to_json(), "JSON 匯出不帶自己加的題目")


def test_qa_sheet_numbering():
    """追問表的編號必須跟畫面上的大綱**完全一致**。"""
    print("\n[追問表編號]")
    from export import render

    p, _t = _mock_round1()
    if p is None:
        check(False, "跑得完 R1")
        return
    doc = p.doc
    qs = render.outline_questions(doc)
    check(bool(qs), "產得出題目")
    check([q["qid"] for q in qs] == ["Q-%02d" % n for n in range(1, len(qs) + 1)],
          "編號連續且從 Q-01 開始")
    check(len(render.outline_questions(doc)) == len(qs)
          and [q["qid"] for q in render.outline_questions(doc)]
          == [q["qid"] for q in qs],
          "同一份 URD 連跑兩次，編號完全一樣",
          "編號會飄的話，使用者手上那份表格就對不回來了")

    sheet = _qa_text(doc)
    for q in qs:
        if q["qid"] not in sheet:
            check(False, "每一題的編號在追問表都印得出來", q["qid"])
            break
    else:
        check(True, "每一題的編號在追問表都印得出來")
    check(render.QA_SHEET_HINT in sheet, "追問表寫了填法")
    check(all(c in sheet for c in render.QA_SHEET_COLUMNS),
          "追問表是可以直接填的表格（五個欄位標題都在）")


def test_qa_roundtrip():
    """匯出 -> 填答案 -> 讀回來。"""
    print("\n[追問表往返]")
    from core import qa
    from export import render

    p, _t = _mock_round1()
    if p is None:
        check(False, "跑得完 R1")
        return
    doc = p.doc
    tmp = tempfile.mkdtemp(prefix="urd_qa_")
    try:
        total = len(render.outline_questions(doc))
        path = _sheet(doc, os.path.join(tmp, "qa.docx"), only_first=2)
        sheet = qa.parse_file(path, "Q1", field_map=qa.field_map_of(doc))

        check(len(sheet.items) == total, "每一題都讀得回來",
              "%d / %d" % (len(sheet.items), total))
        check(len(sheet.answered) == 2, "只有填了答案的算作已回答",
              "實際 %d" % len(sheet.answered))
        check(len(sheet.doc.lines) == 2,
              "沒有答案的題目**不會**變成正典文字",
              "空白題目寫成一行的話，AI 會把問題本身當成事實擷取出來")
        check(sheet.doc.kind == "qa" and sheet.doc.source_id == "Q1",
              "產出的正典文字掛在 Q1 上")
        check(sheet.doc.lines[0].ref == "Q1-0001", "行號帶 Q1 前綴")
        check("Q-01" in sheet.doc.lines[0].text,
              "編號留在行內文字裡，引用時看得到出處")
        check(sheet.doc.lines[0].speaker == "林小美",
              "回答人變成 speaker，追溯鏈不缺人")
        check(qa.closure(sheet, doc) == (2, total),
              "closure 本地算得出「上一輪 N 題、這一輪回了 M 題」",
              "實際 %s" % (qa.closure(sheet, doc),))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_qa_parsing_edge_cases():
    """解析的邊角：跳脫的直線、CSV、少一欄、完全沒答案。"""
    print("\n[追問表解析]")
    from core import qa

    tmp = tempfile.mkdtemp(prefix="urd_qa_edge_")
    try:
        md = ("| Q-ID | 問題 | 會補進 | 答案 | 回答人 |\n"
              "|---|---|---|---|---|\n"
              "| Q-01 | 核准層級 A \\| B 怎麼分？ | roles | 兩層 | 王大明 |\n"
              "| Q-02 | 一個月幾件？ | kpi | | |\n")
        p1 = os.path.join(tmp, "a.md")
        open(p1, "w", encoding="utf-8").write(md)
        s1 = qa.parse_file(p1, "Q1")
        check(len(s1.items) == 2 and len(s1.answered) == 1, "表頭與分隔列不會被當成題目")
        check("A | B" in s1.items[0].question,
              "跳脫過的直線還原成字面的直線，不會留下反斜線",
              s1.items[0].question)

        csv = "Q-01,一個月幾件？,kpi,30 件,林小美\n"
        p2 = os.path.join(tmp, "b.csv")
        open(p2, "w", encoding="utf-8").write(csv)
        s2 = qa.parse_file(p2, "Q1")
        check(len(s2.answered) == 1, "從 Excel 另存的 CSV 也讀得懂")

        # 使用者刪掉「會補進」那一欄（對填表的人沒用）
        short = "| Q-01 | 一個月幾件？ | 30 件 |\n"
        p3 = os.path.join(tmp, "c.md")
        open(p3, "w", encoding="utf-8").write(short)
        s3 = qa.parse_file(p3, "Q1")
        check(len(s3.answered) == 1, "少一欄也讀得懂（使用者常把不需要的欄刪掉）")

        p4 = os.path.join(tmp, "d.md")
        open(p4, "w", encoding="utf-8").write(
            "| Q-01 | 一個月幾件？ | kpi | | |\n")
        s4 = qa.parse_file(p4, "Q1")
        check(s4.answered == [] and s4.doc is not None and not s4.doc.lines,
              "一題都沒填時產出空的正典文字，不拋例外")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_qa_is_interview_grade():
    """追問表算訪談級佐證 —— 但顯示上必須看得出它是追問表。"""
    print("\n[追問表的來源等級]")
    from core.schema import (SRC_KIND_DOCUMENT, SRC_KIND_QA, Evidence, Meta,
                             Source, URDDocument)

    doc = URDDocument.blank(Meta(title="X"))
    doc.sources = [Source(id="Q1", kind=SRC_KIND_QA, title="qa.md"),
                   Source(id="D1", kind=SRC_KIND_DOCUMENT, title="sop.md")]
    ev_qa = [Evidence(source_id="Q1", line_ref="Q1-0001", quote="兩層")]
    ev_doc = [Evidence(source_id="D1", line_ref="D1-0001", quote="規定")]
    check(not doc.is_document_only(ev_qa),
          "有人回答過的欄位不會被標成「未經訪談確認」",
          "把追問表當文件是反過來說謊 —— 那些答案確實是人回答的")
    check(doc.is_document_only(ev_doc), "純文件佐證照樣標未經訪談確認")
    check(doc.has_interview(), "只有追問表也算「有人講過」")
    check(doc.source("Q1").kind_label == "追問表"
          and doc.source("D1").kind_label == "參考文件",
          "三種來源在畫面與匯出上看得出差別",
          "追問表沒有語境、沒有發言者輪替，讀的人有權知道是寫的還是說的")


def test_qa_pipeline_round2():
    """Round 2：R1 逐字稿 ＋ 回填的追問表，跑同一條 pipeline。"""
    print("\n[Round 2 全流程]")
    from ai.engine import PipelineWorker
    from ai.provider import MockProvider
    from core import qa
    from core.project import Project
    from core.schema import Meta
    from export import render

    p1, t = _mock_round1()
    if p1 is None:
        check(False, "跑得完 R1")
        return
    tmp = tempfile.mkdtemp(prefix="urd_r2_")
    try:
        path = _sheet(p1.doc, os.path.join(tmp, "qa.docx"))
        sheet = qa.parse_file(path, "Q1", field_map=qa.field_map_of(p1.doc))

        box = {}
        w = PipelineWorker(Meta(title="第二輪"), [t], MockProvider(delay=0),
                           qa_docs=[sheet.doc])
        w.terms_proposed.connect(w.set_terms)
        w.finished.connect(lambda p: box.__setitem__("p", p))
        w.failed.connect(lambda m: box.__setitem__("e", m))
        w.run()
        if "p" not in box:
            check(False, "第二輪跑得完", box.get("e", ""))
            return
        p2 = box["p"]
        kinds = {s.id: s.kind for s in p2.doc.sources}
        check(kinds == {"T1": "interview", "Q1": "qa"},
              "來源分成逐字稿與追問表兩種", "實際：%s" % kinds)
        check(sorted(p2.docs()) == ["Q1", "T1"], "兩份正典文字都在")
        check(p2.doc.has_interview(), "第二輪照樣是正式 URD，不是草稿")

        q = Project.load(p2.path)
        check(q.docs().get("Q1") is not None
              and q.docs()["Q1"].line("Q1-0001") is not None,
              "存檔再開啟，追問表的行號查得回原文")
        check(q.doc.source("Q1").kind == "qa",
              "kind 存得住，重開之後仍然標示成追問表")
        md = _qa_text(q.doc)
        check("追問表" in md, "匯出的來源附錄標明哪一份是追問表")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_upload_page_qa():
    """Upload 頁收得下追問表，而且擋得住一題都沒填的表。"""
    print("\n[Upload 頁的追問表]")
    from PyQt5.QtWidgets import QApplication
    from core import qa
    from export import render
    from ui import theme as T
    from ui.w_upload import UploadPage

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setPalette(T.palette())

    p1, _t = _mock_round1()
    if p1 is None:
        check(False, "跑得完 R1")
        return
    tmp = tempfile.mkdtemp(prefix="urd_up_qa_")
    try:
        blank = _sheet(p1.doc, os.path.join(tmp, "blank.docx"), only_first=0)
        filled = _sheet(p1.doc, os.path.join(tmp, "filled.docx"))

        page = UploadPage()
        page.prev_doc = p1.doc
        page._add_qa(blank)
        check(page.qa_sheets == [], "一題都沒填的追問表會被擋下來")
        check(not page.file_err.isHidden(),
              "而且說得出為什麼，不是安靜地什麼都沒發生")

        page._add_qa(filled)
        check(len(page.qa_sheets) == 1, "填過的追問表加得進來")
        check(page.qa_sheets[0][0].source_id == "Q1", "第一份是 Q1")
        check(page._qa_field_map(), "有上一輪的 URD 時算得出 Q-ID 對欄位的表")

        page.in_name.setText("陳彥廷")
        page._refresh()
        check(page.btn_start.isEnabled(),
              "只有追問表也跑得起來",
              "第二輪常常就是把問題 email 出去請對方書面回覆")
        check("追問表" in page.estimate.text(),
              "而且畫面上講清楚人的說法來自追問表")

        page2 = UploadPage()                     # 沒有上一輪也要收得下
        page2._add_qa(filled)
        check(len(page2.qa_sheets) == 1,
              "拿不到上一輪的 URD 時照樣讀得進來",
              "使用者可能換了電腦、或手上只剩那份表格 —— 不能整份拒收")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_transcript_tab_shows_all_sources():
    """Transcript 分頁要看得到**每一份**來源，不是只有第一份。

    2026-09-15 使用者回報「第一段 transcript 沒有三段 input 內容」。根因是
    `ui/app.py` 把 `project.transcript`（**只有主逐字稿**）傳給分頁，而
    `Project.docs()` 的 docstring 正好寫著「Transcript 分頁的追溯落點都該
    走這裡，不要各自去摸 `transcript` 或 `others`」—— 這個 bug 就是那句話
    預言的那一種。

    它**不拋錯**：第二、三輪的行就是不在畫面上，而使用者點一則 `T2-0001`
    的佐證時，`goto()` 在一份沒有那一行的文件裡找不到東西，也只是安靜地
    不動。所以只能靠這條檢查攔。
    """
    print("\n[Transcript 分頁：每一份來源都看得到]")
    from PyQt5.QtWidgets import QApplication
    from core import transcript as tr
    from core.schema import Meta, Source, URDDocument
    from ui import theme as T
    from ui.tab_transcript import TranscriptTab

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setPalette(T.palette())

    docs = {}
    for n, rnd in ((1, 1), (2, 2), (3, 3)):
        d = tr.parse_file(os.path.join(ROOT, "samples",
                                       "round_test_en_r%d.txt" % n))
        d.round_no = rnd
        d = tr.assign_source(d, "T%d" % n)
        docs[d.source_id] = d

    doc = URDDocument.blank(Meta(title="X"))
    doc.sources = [Source(id="T%d" % n, kind="interview",
                          title="round_test_en_r%d.txt" % n, round_no=n)
                   for n in (1, 2, 3)]

    tab = TranscriptTab()
    tab.set_data(docs, doc)
    html = tab.view.toHtml()

    total = sum(len(d.lines) for d in docs.values())
    for sid in ("T1", "T2", "T3"):
        first = docs[sid].lines[0].ref
        check(first in html, "%s 的內容在畫面上（%s）" % (sid, first),
              "只傳主逐字稿的話，T2／T3 整段都不在")
    check(("%d" % total) in tab.meta.text(),
          "抬頭的行數是三份加總（%d 行）" % total,
          "實際：%s" % tab.meta.text())

    # 落點：第二、三輪的行號要真的找得到，不然佐證點過去是空的
    for sid in ("T2", "T3"):
        ref = docs[sid].lines[1].ref
        tab.goto(ref)
        cur = tab.view.textCursor()
        check(cur.hasSelection() or not cur.isNull(),
              "%s 的行號 %s 在分頁裡定位得到" % (sid, ref))


def test_teams_cue_blocks():
    """**Teams 匯出的 Word 逐字稿是「三行一組」，而它以前壞得無聲無息。**

        00:13:48.382 --> 00:13:51.822
        Elaine Chen 陳怡芳
        Okay, since it sounds that we have the conclusion...

    2026-09-17 拿真實檔案實測，三件事一起壞，一件都不拋錯：

    1. 整行時間碼被 `_TS_PREFIX_RE` 剝掉開頭，留下 `.382 --> 00:13:51.822`
       **當成一行內容**（使用者回報的就是這個畫面）。
    2. 發言者自己佔一行、後面沒有冒號，`_SPEAKER_RE` 完全配不到 ——
       `doc.speakers` 是空的。
    3. 於是 `evidence.py` 的 `if line and line.speaker:` 永遠不成立，
       **AI 自己填的 speaker 原樣留下來** —— §4.2 承諾的「speaker 以逐字稿
       為準，不採信 AI」整條失效。公司用 Teams，這條路徑一定會走到。

    最後一項是這條檢查真正在守的東西：**佐證的 speaker 必須來自逐字稿。**
    """
    print("\n[Teams 的 cue 區塊格式]")
    from core import transcript as tr

    tmp = tempfile.mkdtemp(prefix="urd_cue_")
    try:
        raw = ("00:13:48.382 --> 00:13:51.822\nElaine Chen 陳怡芳\n"
               "Okay, since it sounds that we have the conclusion.\n\n"
               "00:13:35.702 --> 00:13:37.742\nEthan Chen 陳子立\n"
               "How about you?\n\n"
               "00:13:38.262 --> 00:13:39.662\nEthan Chen 陳子立\nPlay.\n")
        p = os.path.join(tmp, "teams.txt")
        open(p, "w", encoding="utf-8").write(raw)
        d = tr.parse_file(p)

        check(len(d.lines) == 3, "三個 cue 只佔三個行號（時間碼不是內容）",
              "得到 %d 行：%r" % (len(d.lines), [l.text[:20] for l in d.lines]))
        check(not any("-->" in l.text for l in d.lines),
              "**沒有任何一行是壞掉的時間碼**",
              repr([l.text for l in d.lines if "-->" in l.text]))
        check(sorted(d.speakers) == ["Elaine Chen 陳怡芳", "Ethan Chen 陳子立"],
              "發言者認得出來", repr(d.speakers))
        check(all(l.speaker for l in d.lines), "每一行都掛得上發言者",
              repr([(l.ref, l.speaker) for l in d.lines]))
        check(d.lines[0].ts == "00:13:48",
              "時間碼保留成 metadata（Line.ts）", repr(d.lines[0].ts))

        # **不可以吃掉內容**：沒有發言者行的 cue，那一句話要留著。
        raw2 = ("00:01:00.000 --> 00:01:02.000\nYes exactly\n\n"
                "00:01:03.000 --> 00:01:05.000\nWe need a new system\n")
        p2 = os.path.join(tmp, "nospk.txt")
        open(p2, "w", encoding="utf-8").write(raw2)
        d2 = tr.parse_file(p2)
        check([l.text for l in d2.lines] == ["Yes exactly", "We need a new system"],
              "**沒有發言者行的 cue，唯一那句話不會被當成名字吃掉**",
              repr([l.text for l in d2.lines]))

        # 舊格式不可以被這次改動弄壞。
        p3 = os.path.join(tmp, "classic.txt")
        open(p3, "w", encoding="utf-8").write(
            "林PM：今天想請 HRDS 幫忙看流程\n陳專員：好的\n")
        d3 = tr.parse_file(p3)
        check([l.speaker for l in d3.lines] == ["林PM", "陳專員"],
              "傳統「名字：內容」格式照舊", repr([l.speaker for l in d3.lines]))

        # 負向控制：讓 _TS_LINE_RE 永不匹配（= 修好之前的行為），必須壞回去。
        import re as _re
        orig = tr._TS_LINE_RE
        try:
            tr._TS_LINE_RE = _re.compile(r"(?!x)x")
            bad = tr.parse_file(p)
            check(len(bad.lines) != 3 or not bad.speakers,
                  "**負向控制**：認不出時間碼行時，行數與發言者會壞回去",
                  "得到 %d 行、發言者 %r" % (len(bad.lines), bad.speakers))
        finally:
            tr._TS_LINE_RE = orig

        # **同樣的內容存成 .vtt**（2026-09-22 真實 SSP 會議逐字稿：.txt 是
        # 169 行 6 位發言者，.vtt 是 338 行 0 位發言者）。有檔頭、有 cue 編號
        # 的標準 VTT 外殼也要吃得下。
        for name, body in (("bare.vtt", raw),
                           ("hdr.vtt", "WEBVTT\n\n1\n" + raw.replace(
                               "\n\n00:13:35", "\n\n2\n00:13:35"))):
            pv = os.path.join(tmp, name)
            open(pv, "w", encoding="utf-8").write(body)
            dv = tr.parse_file(pv)
            check(len(dv.lines) == 3 and all(l.speaker for l in dv.lines),
                  "cue 區塊存成 %s：三行、每行都有發言者" % name,
                  repr([(l.speaker, l.text[:20]) for l in dv.lines]))

        # 有 voice span 的 VTT 走原本的路，不可以被這次改動弄壞。
        pvv = os.path.join(tmp, "voice.vtt")
        open(pvv, "w", encoding="utf-8").write(
            "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Karen Chen>We need it</v>\n")
        dvv = tr.parse_file(pvv)
        check([(l.speaker, l.text) for l in dvv.lines] == [("Karen Chen", "We need it")],
              "`<v Speaker>` 格式的 VTT 照舊", repr([(l.speaker, l.text) for l in dvv.lines]))

        # 負向控制：讓「有沒有 voice span」永遠判定為有（= 修好之前的行為）。
        orig_v = tr._VTT_VOICE_ANY_RE
        try:
            tr._VTT_VOICE_ANY_RE = _re.compile(r"")
            bad = tr.parse_file(os.path.join(tmp, "bare.vtt"))
            check(not bad.speakers or len(bad.lines) != 3,
                  "**負向控制**：cue 區塊不交給 _parse_plain 時，發言者會壞回去",
                  "得到 %d 行、發言者 %r" % (len(bad.lines), bad.speakers))
        finally:
            tr._VTT_VOICE_ANY_RE = orig_v
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_latin_terms_guard():
    """**英文逐字稿的專有名詞守門不可以擋掉系統名稱本身。**

    2026-09-22 拿一份真實的 SSP 會議逐字稿跑 `screen()`：SSP 被聽成
    SFP / SSB、DD 被聽成 DT，全部以「拉丁文字少於 4 個字元」駁回；
    `session manager -> section manager` 以「超過 12 字」駁回（那是中文
    的門檻）。詞表修不了這份逐字稿裡最重要的幾個詞，而使用者在確認畫面上
    只會看到「AI 沒提這幾個」—— 駁回的候選詞不顯示。

    放寬的只有「兩邊都是全大寫縮寫」，而它們用詞邊界＋大小寫敏感比對。
    這條檢查同時守著放寬**沒有**開到的地方：小寫短詞照樣擋、縮寫不會改到
    一般英文裡的小寫字、短詞不會被預設勾選。
    """
    print("\n[英文專有名詞守門]")
    from core import glossary as G
    from core.transcript import Line, TranscriptDoc

    doc = TranscriptDoc(filename="t.txt")
    for i, t in enumerate(["you can still submit the SFP approval",
                           "in SSB system they only can",
                           "invite the DT level, dt is not it",
                           "the session manager level triggers it",
                           "goo is a good goal"], 1):
        doc.lines.append(Line(ref="T1-%04d" % i, speaker="A", text=t))
    gl = G.Glossary(rules=[])

    cands = [G.Candidate("SSP", ["SFP", "SSB"], "high"),
             G.Candidate("DD", ["DT"], "high"),
             G.Candidate("section manager", ["session manager"], "high"),
             G.Candidate("global", ["goo"], "high")]
    G.screen(cands, doc, gl)
    by = {c.correct: c for c in cands}
    check(not by["SSP"].reject_reason and by["SSP"].hits == 2,
          "SFP / SSB -> SSP 不再被駁回，命中 2 處", by["SSP"].reject_reason)
    check(not by["DD"].reject_reason and by["DD"].hits == 1,
          "DT -> DD 只算大寫的那一處（小寫 dt 不算）",
          "hits=%d %s" % (by["DD"].hits, by["DD"].reject_reason))
    check(not by["section manager"].reject_reason,
          "英文片語不再套用中文的 12 字上限", by["section manager"].reject_reason)
    check(bool(by["global"].reject_reason),
          "**小寫短詞照樣擋**（goo -> global 會把 good 改壞）")
    check(not by["SSP"].accepted and not by["DD"].accepted,
          "短縮寫一律要人勾，不預設套用")

    text = G._replace("invite the DT level, dt is not it", "DT", "DD")
    check(text == "invite the DD level, dt is not it",
          "縮寫取代大小寫敏感：小寫的 dt 不會被改掉", text)

    kept = G.Glossary(rules=[{"correct": "SSP", "wrong": ["SFP"]}])
    kept.sanitize()
    check(kept.rules and kept.rules[0]["wrong"] == ["SFP"],
          "**確認過的縮寫規則不會在下次載入時被 sanitize() 刪掉**", repr(kept.rules))

    # 負向控制：縮寫判定永遠為否（= 修好之前的行為），SFP 必須被駁回回去。
    orig = G._is_acronym
    try:
        G._is_acronym = lambda s: False
        again = [G.Candidate("SSP", ["SFP"], "high")]
        G.screen(again, doc, gl)
        check(bool(again[0].reject_reason),
              "**負向控制**：沒有縮寫例外時，SFP -> SSP 會被駁回")
    finally:
        G._is_acronym = orig


def test_evidence_speaker_comes_from_transcript():
    """佐證的 speaker **必須被逐字稿覆寫**，AI 填的不算。

    `core/evidence.py` 的規則是 `if line and line.speaker:` —— 逐字稿沒有
    speaker 時這一行不執行，AI 宣稱的值就留下來了。在 Teams cue 格式修好
    之前，整份逐字稿的 speaker 都是空的，所以**每一則佐證的發言者都是 AI
    說的**，而它看起來完全正常（名字就在上一行，模型抄得到）。
    """
    print("\n[佐證的發言者來自逐字稿]")
    from core import evidence as evcheck, transcript as tr
    from core.schema import Evidence

    tmp = tempfile.mkdtemp(prefix="urd_spk_")
    try:
        p = os.path.join(tmp, "teams.txt")
        open(p, "w", encoding="utf-8").write(
            "00:13:48.382 --> 00:13:51.822\nEthan Chen 陳子立\n"
            "SSP level for 61, 62, 63 each level we have a Trainee level.\n")
        d = tr.parse_file(p)
        ref = d.lines[0].ref
        # AI 亂填一個發言者（§4.3 實測它會填 "missing" 這種字串）
        ev = [Evidence(source_id="T1", line_ref=ref, speaker="missing",
                       quote="SSP level for 61, 62, 63 each level we have a Trainee level.")]
        out, _stats = evcheck.verify_all(ev, {"T1": d})
        check(out[0].speaker == "Ethan Chen 陳子立",
              "AI 填的 speaker 被逐字稿覆寫掉", repr(out[0].speaker))
        check(out[0].verified, "引文本身仍然驗得過", repr(out[0].line_ref))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_no_version_field():
    """**`Meta` 沒有 `version` 欄位，不管補幾輪訪談。**

    2026-09-17 曾經做過「版本號跟著輪次走」（R1=0.1、R2=0.2…），
    2026-09-18 使用者直接拿掉：「一個需求只需要一個 URD，不管匯入幾份
    逐字稿」。重跑、補訪談產出的都還是同一份文件，不是第二個版本 ——
    「這一輪補了什麼」該問 `doc.sources` 各自的 `round_no`，不該假裝整份
    文件有一個遞增的版本號。這裡驗證拿掉之後三輪跑起來還是正常的，
    而且 `Meta` 真的沒有這個屬性了（不是留著沒人填的殭屍欄位）。
    """
    print("\n[Meta 沒有 version 欄位]")
    from ai.engine import PipelineWorker
    from ai.provider import MockProvider
    from core import transcript as tr
    from core.schema import Meta

    check(not hasattr(Meta(), "version"),
          "Meta 本身沒有 version 屬性")

    for n in (1, 2, 3):
        docs = []
        for i in range(n):
            d = tr.parse_file(os.path.join(ROOT, "samples", "sample_transcript.txt"))
            d.round_no = i + 1
            docs.append(d)
        box = {}
        w = PipelineWorker(Meta(title="x"), docs, MockProvider(delay=0))
        w.terms_proposed.connect(w.set_terms)
        w.finished.connect(lambda p: box.__setitem__("p", p))
        w.run()
        check("p" in box, "%d 輪訪談的 pipeline 正常跑完" % n)
        if "p" in box:
            check(not hasattr(box["p"].doc.meta, "version"),
                  "%d 輪之後 meta 上還是沒有 version" % n)


def test_export_maps_line_prefixes():
    """**匯出的文件要說得出 `T1` 是哪一份檔案。**

    匯出裡每一則佐證都寫著 `T1-0030`，而收到這份 URD 的人沒有工具可以查證 ——
    他唯一能做的事是回頭翻那份逐字稿，前提是他知道那是哪一份。舊版的 meta
    表只有一列 `Source Transcript`，值是 `m.transcript_file`（單一字串）：
    只有一份來源時剛好夠用，**第二輪（T2）或帶參考資料（D1）時就完全對不
    回去了**。2026-09-17 審視一份真實輸出時發現這個洞。

    這件事比它看起來重要：逐行可追溯是 AI 分析可信的前提（§11.1），
    而一個解析不了的行號前綴等於沒有出處。

    四種格式都要驗 —— 各自組一次 meta 表的話遲早有一份會漏掉（§4.2a）。
    """
    print("\n[匯出說得出行號前綴是哪一份來源]")
    import tempfile
    from core.schema import (Meta, Source, URDDocument, SRC_KIND_DOCUMENT,
                             SRC_KIND_INTERVIEW)
    from export import docx_writer, render

    doc = URDDocument.blank(Meta(title="SSP", output_lang="en",
                                 transcript_file="r1.docx"))
    doc.sources = [
        Source(id="T1", kind=SRC_KIND_INTERVIEW, title="r1.docx", round_no=1),
        Source(id="T2", kind=SRC_KIND_INTERVIEW, title="r2.vtt", round_no=2),
        Source(id="D1", kind=SRC_KIND_DOCUMENT, title="old_sop.pdf", round_no=1),
    ]
    rows = dict(render.source_rows(doc))
    for sid, fname in (("T1", "r1.docx"), ("T2", "r2.vtt"), ("D1", "old_sop.pdf")):
        check(sid in rows and fname in rows[sid],
              "%s 對得回 %s" % (sid, fname), "得到 %r" % rows.get(sid))
    check("Round 2" in rows.get("T2", ""), "第二輪標得出輪次",
          "得到 %r" % rows.get("T2"))
    check("、" not in "".join(rows.values()),
          "**英文文件裡不出現全角頓號**", str(rows))

    md = render.to_markdown(doc)
    html = render.to_html(doc)
    qt = render.to_qt_preview(doc)
    path = docx_writer.write(doc, os.path.join(tempfile.mkdtemp(), "u.docx"))
    import docx                                              # type: ignore
    dx = " ".join(c.text for tb in docx.Document(path).tables
                  for row in tb.rows for c in row.cells)
    for name, body in (("Markdown", md), ("HTML", html),
                       ("Qt 預覽", qt), ("DOCX", dx)):
        missing = [s for s in ("T2", "r2.vtt", "D1", "old_sop.pdf")
                   if s not in body]
        check(not missing, "%s 印得出來源對照" % name, "少了 %r" % missing)

    # 舊 .urdproj 沒有 sources，行為必須完全不變。
    legacy = URDDocument.blank(Meta(transcript_file="legacy.txt"))
    check(render.source_rows(legacy) == [("Source Transcript", "legacy.txt")],
          "**舊專案檔（沒有 sources）退回原本那一列**",
          str(render.source_rows(legacy)))


def main() -> int:
    test_roundtrip()
    test_negative_control()
    test_legacy_project()
    test_engine_persists_sources()
    test_evidence_panel_resolves_all_sources()
    test_assign_source()
    test_multi_transcript_pipeline()
    test_round_is_label_only()
    test_terms_sample_is_shared()
    test_upload_page_multi()
    test_qa_sheet_numbering()
    test_qa_sheet_docx()
    test_qa_roundtrip()
    test_qa_parsing_edge_cases()
    test_qa_custom_and_unnumbered()
    test_qa_is_interview_grade()
    test_qa_pipeline_round2()
    test_upload_page_qa()
    test_transcript_tab_shows_all_sources()
    test_teams_cue_blocks()
    test_latin_terms_guard()
    test_evidence_speaker_comes_from_transcript()
    test_no_version_field()
    test_export_maps_line_prefixes()
    print()
    if FAILED:
        print("失敗 %d 項：" % len(FAILED))
        for f in FAILED:
            print("  -", f)
        return 1
    print("證據集自足性全部通過")
    return 0


if __name__ == "__main__":
    sys.exit(main())
