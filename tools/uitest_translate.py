"""翻譯視圖驗收：**英文版就是中文版，不是另一份文件。**

這支守的是三件事，每一件都不會拋錯：

1. **結構不可能被動到。** 視圖是拿 canonical 逐 path 換字做出來的，所以
   模型沒有機會增刪一條需求、改掉 REQ-ID、或動到引文。2026-09-15 Emma
   回報的 25 項裡，有 13 項的根因就是「兩次獨立生成必然不對齊」。
2. **過期要看得見。** 使用者改了一段中文之後，對應的英文就過期了。
   沒有這個判斷的話，匯出的英文版會理直氣壯地印著舊內容 —— 那是這個
   工具最不能犯的錯，而且完全沒有徵兆。
3. **數字與術語不可以在翻譯中蒸發。** 「翻得對不對」本地驗不了，
   但「有沒有保住數字與專有名詞」百分之百驗得出來（鐵則 6）。

每一條檢查都做過負向控制：把被檢查的東西弄壞，它必須會叫。
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:                                          # noqa: BLE001
    pass

FAILED = []


def check(ok: bool, what: str, detail: str = ""):
    print("  %s  %s%s" % ("OK " if ok else "NG ", what,
                          "" if ok else "  <- " + detail))
    if not ok:
        FAILED.append(what)


def _doc():
    from core.schema import Evidence, Meta, Requirement, URDDocument
    d = URDDocument.blank(Meta(title="T", date="2026-09-15", output_lang="zh-TW"))
    d.fields["background"].value = "目前借用會議室要在群組喊一聲，一個月約 30 次。"
    d.fields["background"].evidence = [
        Evidence(line_ref="L0001", speaker="陳總務", quote="現在都是在群組裡面喊一聲",
                 verified=True)]
    d.fields["as_is_flow"].value = (
        "flowchart LR\n  A([提出需求]) --> B[群組喊一聲]\n  B -- 有衝突 --> C[猜拳]\n")
    d.requirements = [
        Requirement(id="REQ-01", item="線上預訂", description="身為同仁…",
                    priority="必要", scenario_description="同仁要能在 SAP 上看到空檔。",
                    main_flow=["開啟頁面", "選擇 62.1 會議室", "送出"],
                    acceptance_criteria=["Given 有空檔、When 送出、Then 3 秒內完成"]),
    ]
    return d


def test_paths():
    print("\n[path 定址]")
    from core import translate as TR
    d = _doc()
    paths = dict(TR.iter_paths(d))
    check("background" in paths, "欄位")
    check("req:REQ-01.item" in paths, "需求屬性")
    check("req:REQ-01.main_flow[1]" in paths, "需求清單的第 n 項",
          str([p for p in paths if "main_flow" in p]))
    check("as_is_flow#n:A" in paths, "流程圖節點文字",
          str([p for p in paths if "as_is_flow" in p]))
    # 沒有標籤的邊不給 path（沒有東西可翻）。測資裡 A-->B 無標籤、
    # B--有衝突-->C 有，所以有標籤的是 index 1。
    check("as_is_flow#e:1" in paths, "流程圖邊的標籤",
          str([p for p in paths if "#e:" in p]))
    check("as_is_flow#e:0" not in paths, "沒有標籤的邊不佔一個 path")

    # **不可以出現的路徑** —— 開放了就等於允許模型動它
    for bad in ("req:REQ-01.id", "req:REQ-01.priority", "req:REQ-01.source"):
        check(bad not in paths, "%s 不開放翻譯" % bad,
              "識別碼與列舉值一旦可翻，追溯鏈就斷了")
    joined = " ".join(paths.values())
    check("現在都是在群組裡面喊一聲" not in joined,
          "**引文不在可翻譯清單裡**",
          "引文翻了之後每一則都會變成「查無此句」，追溯鏈當場全毀")


def test_view_preserves_structure():
    print("\n[視圖不可能動到結構]")
    from core import translate as TR
    d = _doc()
    texts = {p: "EN::" + t for p, t in TR.iter_paths(d)}
    TR.record(d, "en", texts, when="2026-09-15")
    v = TR.apply_view(d, "en")

    check(len(v.requirements) == len(d.requirements), "需求條數一樣")
    check([r.id for r in v.requirements] == [r.id for r in d.requirements],
          "REQ-ID 一樣")
    check(v.requirements[0].source == d.requirements[0].source
          and v.fields["background"].source == d.fields["background"].source,
          "source 追溯屬性一樣")
    check(v.fields["background"].evidence[0].quote
          == d.fields["background"].evidence[0].quote,
          "**引文逐字相同**")
    check(v.fields["background"].value.startswith("EN::"), "欄位有換成譯文")
    check(v.requirements[0].main_flow[1].startswith("EN::"), "清單的每一項都有換")
    check(v.meta.output_lang == "en",
          "視圖的 output_lang 跟著換（版面標籤與優先級才會跟上）")
    check(d.fields["background"].value.startswith("目前"),
          "**canonical 沒有被動到**", "apply_view 必須是深拷貝")

    from core import mermaid
    fa = mermaid.parse(d.fields["as_is_flow"].value)
    fb = mermaid.parse(v.fields["as_is_flow"].value)
    check(fb is not None and len(fa.nodes) == len(fb.nodes)
          and {n.id for n in fa.nodes} == {n.id for n in fb.nodes},
          "流程圖的節點數與 ID 不變")
    check(any(n.text.startswith("EN::") for n in (fb.nodes if fb else [])),
          "流程圖的節點文字有換成譯文")


def test_stale():
    print("\n[過期偵測]")
    from core import translate as TR
    d = _doc()
    TR.record(d, "en", {p: "EN::" + t for p, t in TR.iter_paths(d)})
    check(TR.is_usable(d, "en"), "剛翻完是可用的")

    d.fields["background"].value = "使用者改了這一段中文。"
    st = TR.status(d, "en")
    check("background" in st["stale"], "**改過原文的段落會被標成過期**",
          "沒有這個判斷的話，匯出的英文版會印著舊內容而且沒有徵兆")
    check(not TR.is_usable(d, "en"), "有過期就不算可用")

    v = TR.apply_view(d, "en")
    check(v.fields["background"].value == "使用者改了這一段中文。",
          "**過期的段落保留原文**，不是留白也不是印舊譯文",
          "降級可以，掉內容不行")

    # 負向控制：把雜湊機制拿掉（假裝只存譯文），過期就偵測不到了
    d.translations["en"].src_hash["background"] = TR.digest(
        d.fields["background"].value)
    check("background" not in TR.status(d, "en")["stale"],
          "負向控制：雜湊對得上就不算過期（證明判斷真的來自雜湊）")


def test_missing_and_orphan():
    print("\n[缺漏與孤兒]")
    from core import translate as TR
    d = _doc()
    all_paths = dict(TR.iter_paths(d))
    partial = {p: "EN::" + t for p, t in list(all_paths.items())[:2]}
    TR.record(d, "en", partial)
    st = TR.status(d, "en")
    check(len(st["missing"]) == len(all_paths) - 2, "沒翻到的段落會列出來",
          str(len(st["missing"])))
    check(not TR.is_usable(d, "en"), "有缺漏就不算可用")

    d.translations["en"].texts["req:REQ-99.item"] = "EN::ghost"
    check("req:REQ-99.item" in TR.status(d, "en")["orphan"],
          "canonical 已經沒有的段落會被標成孤兒")


def _fake_en(doc, text):
    """一段「翻得合格」的假譯文：沒有中文，但數字與術語原樣留著。

    刻意不用「EN:: ＋ 原文」—— 那裡面還有中文，殘留檢查會正確地叫，
    於是永遠測不到「通過」那條路徑。
    """
    from core import translate as TR
    keep = TR._NUM_RE.findall(text) + TR._ACRONYM_RE.findall(text)
    keep += [t for t in TR.protected_terms(doc) if t in text]
    return ("English text " + " ".join(dict.fromkeys(keep))).strip()


def test_verify_numbers_terms_residual():
    print("\n[數字／術語／殘留原文]")
    from core import translate as TR
    d = _doc()
    good = {p: _fake_en(d, t) for p, t in TR.iter_paths(d)}
    TR.record(d, "en", good)
    r = TR.verify(d, "en")
    check(not r["numbers"] and not r["terms"] and not r["residual"],
          "原樣保留數字與術語時完全不吵",
          str(r))

    # 數字蒸發（Emma #20）
    d2 = _doc()
    t2 = {p: _fake_en(d2, t) for p, t in TR.iter_paths(d2)}
    t2["background"] = "Booking is done in the group chat, dozens of times a month."
    TR.record(d2, "en", t2)
    check(any("background" in x for x in TR.verify(d2, "en")["numbers"]),
          "**原文的 30 在譯文裡不見了 -> 會叫**",
          "具體數字被概括掉，英文版的可驗收性就沒了")

    # 術語蒸發（Emma #10 #19 #25）
    d3 = _doc()
    t3 = {p: _fake_en(d3, t) for p, t in TR.iter_paths(d3)}
    t3["req:REQ-01.scenario_description"] = "Staff must see availability in the system."
    TR.record(d3, "en", t3)
    check(any("scenario" in x for x in TR.verify(d3, "en")["terms"]),
          "**SAP 被泛稱成 the system -> 會叫**",
          "系統名稱翻掉之後，讀的人對不回原本的系統")

    # 殘留原文（Emma #15）
    d4 = _doc()
    t4 = {p: _fake_en(d4, t) for p, t in TR.iter_paths(d4)}
    t4["req:REQ-01.item"] = "線上預訂"
    TR.record(d4, "en", t4)
    check(any("item" in x for x in TR.verify(d4, "en")["residual"]),
          "**英文視圖裡還有中文 -> 會叫**")


def test_glossary_terms_protected():
    """**詞表裡的專有名詞要真的被保護，不是只有全大寫縮寫。**

    2026-09-22 之前這一半從來沒有生效過：`Glossary.load()` 少了路徑參數，
    每次都拋 TypeError 被 `except` 吞掉；就算讀得到，也取成了聽錯的那個字。
    上面那條「SAP 被泛稱」的檢查照樣會過 —— SAP 是縮寫，走的是另一條規則
    —— 所以這個洞一直沒有人看到。`point TE step` 不是縮寫，它才是試金石。
    """
    print("\n[詞表專有名詞]")
    from core import translate as TR
    from core import glossary as G
    gl = G.Glossary(rules=[{"correct": "point TE step", "wrong": ["pointy step"]},
                           {"correct": "秤重台", "wrong": ["陳仲台"]}])
    d = _doc()
    terms = TR.protected_terms(d, gl)
    check("point TE step" in terms, "詞表的正確寫法會被保護", repr(terms))
    check("pointy step" not in terms, "**聽錯的那個字不會被當成要保護的詞**", repr(terms))
    check("秤重台" not in terms,
          "中文詞不列入（它在英文譯文裡本來就不該出現）", repr(terms))

    # 走真的讀檔路徑：verify() 不帶詞表時自己去讀，而且要讀得到。
    orig = TR._load_glossary
    try:
        TR._load_glossary = lambda: gl
        d.requirements[0].main_flow.append("Advance one point TE step")
        t = {p: _fake_en(d, x) for p, x in TR.iter_paths(d)}
        # 保留 TE 這個縮寫、丟掉整個詞 —— 只靠縮寫規則的話這一句會過。
        t["req:REQ-01.main_flow[3]"] = "Advance one TE level"
        TR.record(d, "en", t)
        check(any("main_flow[3]" in x for x in TR.verify(d, "en")["terms"]),
              "**point TE step 被翻成 TE level -> 會叫**")

        # 負向控制：詞表讀不到（= 修好之前的行為），同一個錯就抓不到。
        def boom():
            raise TypeError("load() missing 1 required positional argument")
        TR._load_glossary = boom
        check(not any("main_flow[3]" in x for x in TR.verify(d, "en")["terms"]),
              "**負向控制**：詞表讀不到時，這一類錯誤確實會漏掉")
    finally:
        TR._load_glossary = orig

    # 真的讀檔一次：簽章錯了會在這裡拋，而不是被 except 吞掉。
    TR._load_glossary()
    check(True, "預設詞表讀得起來（Glossary.load 的參數對得上）")


def test_roundtrip():
    print("\n[存檔再開啟]")
    import shutil
    import tempfile
    from core import translate as TR
    from core.project import Project

    d = _doc()
    TR.record(d, "en", {p: "EN::" + t for p, t in TR.iter_paths(d)},
              when="2026-09-15")
    tmp = tempfile.mkdtemp()
    try:
        p = os.path.join(tmp, "x.urdproj")
        Project(doc=d, path=p).save(p)
        back = Project.load(p).doc
        check("en" in back.translations, "翻譯跟著專案檔存下來")
        check(back.translations["en"].texts.get("background", "").startswith("EN::"),
              "譯文讀得回來")
        check(back.translations["en"].src_hash.get("background")
              == d.translations["en"].src_hash.get("background"),
              "**雜湊也讀得回來**（不然一開啟就會全部誤判成過期）")
        check(TR.is_usable(back, "en"), "讀回來之後仍然是可用的")

        old = {"kind": "urd_studio_project", "document": _doc().to_dict()}
        old["document"].pop("translations", None)
        import json
        p2 = os.path.join(tmp, "old.urdproj")
        with open(p2, "w", encoding="utf-8") as f:
            json.dump(old, f, ensure_ascii=False)
        check(Project.load(p2).doc.translations == {},
              "舊專案檔沒有這個鍵也讀得開，行為不變")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_no_chinese_left_in_english():
    """英文視圖匯出時，**我們自己的標籤一個中文字都不該剩**。

    這是 Emma 那 25 項裡 EN-06／EN-07／EN-15 的通則版本：翻譯視圖只換得掉
    AI 產出的內容，換不掉版面標籤 —— 標籤是我們自己印上去的。2026-09-15
    逐一掃出來的有：完整度摘要的「待訪談確認」、缺口說明、追問表裡的面向
    名稱（config/aspect_scheme.json）、來源種類（Source.kind_label），
    以及必問題目的「請說明「X」：」句型。

    這條檢查掃的是**成品**而不是某一個函式，所以日後任何人再寫死一句中文
    進匯出路徑，它都會叫。
    """
    print("\n[英文成品不得殘留我們自己的中文]")
    import re
    import shutil
    import tempfile
    from core import translate as TR
    from core.schema import Meta, Requirement, URDDocument
    from export import docx_writer, render

    CJK = re.compile(r"[一-鿿]+")
    d = URDDocument.blank(Meta(title="T", date="2026-09-15", output_lang="zh-TW"))
    d.fields["background"].value = "目前借用會議室要在群組喊一聲。"
    d.requirements = [Requirement(id="REQ-01", item="線上預訂", description="身為同仁…",
                                  priority="必要", scenario_description="同仁要能看到空檔。",
                                  main_flow=["開啟頁面"],
                                  acceptance_criteria=["Given 有空檔、When 送出、Then 完成"])]
    TR.record(d, "en", {p: "English text" for p, _t in TR.iter_paths(d)})
    v = TR.apply_view(d, "en")

    md = render.to_markdown(v, with_evidence=False)
    left = sorted(set(CJK.findall(md)))
    check(not left, "英文 URD（Markdown）沒有殘留中文", str(left[:6]))

    tmp = tempfile.mkdtemp()
    try:
        f = os.path.join(tmp, "qa.docx")
        docx_writer.write_qa_sheet(v, f)
        import docx as _docx
        doc2 = _docx.Document(f)
        txt = " ".join([x.text for x in doc2.paragraphs]
                       + [c.text for t in doc2.tables for r in t.rows for c in r.cells])
        left2 = sorted(set(CJK.findall(txt)))
        check(not left2, "英文追問表沒有殘留中文", str(left2[:6]))
    except ImportError:
        print("     （跳過 docx：沒有 python-docx）")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # 負向控制：中文版本來就該有中文，這條檢查不可以反過來誤判
    md_zh = render.to_markdown(d, with_evidence=False)
    check(bool(CJK.findall(md_zh)),
          "負向控制：中文版照樣有中文（檢查不是把所有中文都當錯）")


def test_both_directions():
    """翻譯是雙向的：中文訪談要英文版、ESMC 的英文訪談要中文版。

    方向由 canonical 的語言決定，不寫死。寫死成「翻成英文」的話，一份
    英文 canonical 的 URD 就永遠拿不到中文版，而那是台灣這邊要讀的。
    """
    print("\n[中翻英與英翻中]")
    # **這一支其餘的檢查都是純邏輯，沒有 QApplication。** 建 widget 之前
    # 一定要先有一個，否則不是測試失敗而是整個行程當掉
    # （rc=0xC0000409，看起來像程式壞了而不像少了一行 setup）。
    from PyQt5.QtWidgets import QApplication
    from core.project import Project
    from core.schema import Meta, Requirement, URDDocument
    from ui import theme as T
    from ui.w_export import ExportPage

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setPalette(T.palette())         # 每個建立 QApplication 的地方都要設

    def page_for(lang):
        d = URDDocument.blank(Meta(title="T", output_lang=lang))
        d.requirements = [Requirement(id="REQ-01", item="X", description="d")]
        p = ExportPage()
        p.set_project(Project(doc=d))
        return p

    zh = page_for("zh-TW")
    en = page_for("en")
    check(zh._target_lang() == "en", "中文 canonical -> 翻成英文",
          zh._target_lang())
    check(en._target_lang() == "zh-TW", "**英文 canonical -> 翻成中文**",
          "寫死成英文的話，ESMC 的訪談就永遠拿不到中文版")
    check("英文" in zh.btn_translate.text()
          and "中文" in en.btn_translate.text(),
          "按鈕文字跟著方向",
          "%r / %r" % (zh.btn_translate.text(), en.btn_translate.text()))


def test_off_language():
    """**產生路徑**也要抓得到「內容不是目標語言」。

    上面那條 `test_no_chinese_left_in_english` 掃的是我們自己印上去的標籤。
    這一條掃的是另一半：**AI 產出的內容本身**。2026-09-17 審視一份真實的
    英文 URD 時發現，有整段欄位是中文（當時是 Appendix，已移除），而畫面、統計、頁尾全部顯示
    正常 —— 七份提示詞每一份都寫著「內文一律使用 {output_lang}」，但提示詞
    不是保證（§4.3）。使用者會直接把那份檔案寄給 ESMC。

    三件事一起驗，因為漏掉任何一件這條檢查就沒有價值：

    1. 整段中文的欄位**要**抓到。
    2. 英文句子裡夾一個中文人名／專有名詞**不可以**抓到 —— 那是合理的，
       假警報會讓人學會忽略這個訊號。
    3. 中文文件**一段都不可以**抓到（否則每一份中文 URD 都會跳警告）。
    """
    print("\n[產生路徑的語言一致性]")
    from core import translate as TR
    from core.schema import Meta, URDDocument

    doc = URDDocument.blank(Meta(output_lang="en"))
    doc.field("background").value = "招募團隊目前的核准流程橫跨三套工具，需要人工回寫。"
    doc.field("purpose_objective").value = (
        "Streamline the progression lifecycle for 陳子立's team at HQ.")
    doc.field("out_of_scope").value = ["各組織自定義最低年資的上限由誰治理？"]
    got = {p for p, _t in TR.off_language(doc)}
    check("background" in got, "整段中文的欄位會被抓到", str(got))
    check("out_of_scope[0]" in got, "清單欄位裡的中文也會被抓到", str(got))
    check("purpose_objective" not in got,
          "**英文句子裡夾中文專有名詞不算違規**（否則全是假警報）", str(got))

    zh = URDDocument.blank(Meta(output_lang="zh-TW"))
    zh.field("background").value = "全中文的文件不該被抓"
    check(not TR.off_language(zh), "中文文件一段都不會被抓")

    # 引文必須保留受訪者原話，中文引文出現在英文 URD 裡是正確的。
    # `off_language` 走 `iter_paths()`，而它本來就排除 quote —— 這裡把那個
    # 保證釘住，免得日後有人為了「掃得更乾淨」另外寫一套列舉。
    from core.schema import Evidence
    ev = URDDocument.blank(Meta(output_lang="en"))
    ev.field("background").value = "All approvals are handled in the SSP system."
    ev.field("background").evidence = [
        Evidence(source_id="T1", line_ref="T1-0030", speaker="Ethan",
                 quote="我們現在還是要走核准流程", verified=True)]
    check(not TR.off_language(ev),
          "**佐證引文不算違規**（引文必須維持原話）",
          str(TR.off_language(ev)))

    # 負向控制：門檻拿掉（改成「有中文就算」）之後，第 2 項必須開始誤報。
    orig = TR.OFF_LANG_RATIO
    try:
        TR.OFF_LANG_RATIO = 0.0
        loose = {p for p, _t in TR.off_language(doc)}
        check("purpose_objective" in loose,
              "**負向控制**：門檻歸零時夾中文的英文句子會被誤報", str(loose))
    finally:
        TR.OFF_LANG_RATIO = orig


def main() -> int:
    test_paths()
    test_view_preserves_structure()
    test_stale()
    test_missing_and_orphan()
    test_verify_numbers_terms_residual()
    test_glossary_terms_protected()
    test_roundtrip()
    test_no_chinese_left_in_english()
    test_off_language()
    test_both_directions()
    print()
    if FAILED:
        print("失敗 %d 項：" % len(FAILED))
        for f in FAILED:
            print("  -", f)
        return 1
    print("翻譯視圖全部通過")
    return 0


if __name__ == "__main__":
    sys.exit(main())
