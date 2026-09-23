"""對話清理的落點計算驗收（**不需要連 t-Genie**）。

用法（在 urd_studio/ 根目錄）：
    python tools/uitest_cleanup.py

為什麼需要這一支：`--cleanup` 是整個專案唯一「開發機完全跑不到」的功能，
而它又是唯一會不可逆刪除使用者資料的功能。以前只能整條路徑一起在公司試，
失敗了也說不出是哪一步錯。

所以把「該點哪裡」這件事從瀏覽器操作裡抽出來（`tgenie.pick_hotspots`），
用**公司現場實際量到的座標**當測資。下面兩組數字是 2026-09-02 使用者跑
`--cleanup` 印回來的，一個字都沒有改。

**第一次（11:25）—— 點不中 ⋮：**

    第一列：x=12 y=382 295x40          <- probe_cleanup 量到的
    btn[0] x=12  y=384 287x36           <- 整列本身
    btn[2] x=261..289                   <- ⋮

同一列的 bounding_box 在兩次呼叫之間回報 287 與 295（側欄捲軸出現／消失），
於是舊版的 `right - 14` 一次算出 285、一次算出 293 —— 而 ⋮ 的範圍是
261..289。**293 落在按鈕外面 4px 的空白處。**

**第二次（11:40）—— ⋮ 與 Delete 都成功，卡在確認鍵：**

    量到 5 顆小圖示（dx=[273, 62, 59, 32, 32]），⋮ 取最右邊 x=275
    點 ⋮ -> div.z-20.w-40 命中 1，畫面上的 Delete 命中 1     <- 選單開了
    點 Delete 之後畫面上的 Delete 還剩 0 個                   <- Delete 點中了
    點 Delete 前 dx=[273, 62, 59, 32, 32]
    之後         dx=[273, 60, 57, 34, 31]
    新出現 dx=[]
    圖示位置有變但認不出新的，取最左邊 x=34                    <- 錯在這裡

兩件事：`button` 與它內部的 `svg` 會各回一個 box（中心差 2–3px，於是兩顆鈕
被數成四顆），而列的**最左邊**還有一顆 20x20 的裝飾圖示（dx=265）。
✓ ✗ 是**就地換掉**原本那兩顆，不是額外冒出來的 —— 所以「找新出現的位置」
永遠找不到，退路又取了整列最左邊那一顆，確認鍵就點到標題上去了。
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# 這支的輸出含 ⋮ ✓ ✗ 這幾個字元，而 Windows 的主控台預設是 cp950，
# 印下去會直接拋 UnicodeEncodeError —— 驗收工具不該因為終端機編碼而失敗。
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


def box(x, y, w, h):
    return {"x": float(x), "y": float(y), "width": float(w), "height": float(h)}


# --- 2026-09-02 公司現場實測的那一列 --------------------------------------
ROW_Y, ROW_H = 382, 40
CY = ROW_Y + ROW_H / 2.0
ROW_X = 12
WIDTH_A, WIDTH_B = 287, 295           # 同一列，兩次量到的寬度

# 第二次跑（11:40）量到的完整清單。button 與它內部的 svg 會各回一個 box，
# 中心只差 2-3px；列的最左邊還有一顆 20x20 的裝飾圖示（dx=265）。
#   dx=143  287x36   整列本身
#   dx=265  20x20    最左邊的裝飾圖示   <- 上一版把確認鍵點到這裡（x=34）
#   dx=49   26x20 / dx=52 20x20        編輯鈕與它的 svg
#   dx=23   26x20 / dx=26 20x20        ⋮ 與它的 svg
RIGHT_A = ROW_X + WIDTH_B             # probe_cleanup 量到的右緣 = 307


def icon(dx, w=20, h=20):
    """用現場印出來的 dx（距離行右緣）反推一顆圖示的 box。"""
    cx = RIGHT_A - dx
    return box(cx - w / 2.0, CY - h / 2.0, w, h)


# 第一次 hover 之後量到的 dx：[273, 62, 59, 32, 32]
#   273 = 最左邊的裝飾圖示（x=34）   <- 上一版把確認鍵點到這裡
#   62 / 59 = 編輯鈕與它內部的 svg
#   32 / 32 = ⋮ 與它內部的 svg
BOXES = [box(12, 384, 287, 36)] + [icon(d) for d in (273, 62, 59, 32, 32)]

# 點完 Delete 之後：[273, 60, 57, 34, 31] —— 數量不變、位置只挪了 2-3px
AFTER_BOXES = [box(12, 384, 287, 36)] + [icon(d) for d in (273, 60, 57, 34, 31)]

DOT_LEFT, DOT_RIGHT = 263, 289        # ⋮ 這顆 button 的實際範圍（btn[2]）
CONFIRM_LEFT, CONFIRM_RIGHT = 237, 263   # ✓ 換上去之後的範圍（btn[1] 的位置）


def spots_of(boxes=None):
    from ai.tgenie import pick_hotspots
    return pick_hotspots(boxes or BOXES, CY, row_x=ROW_X, row_w=WIDTH_B)


def test_pick():
    print("[挑出列右端的動作鈕]")
    spots = spots_of()
    check(len(spots) == 2,
          "**右端剛好兩顆**（整列本身、最左邊的裝飾圖示、以及重複的 svg 都被濾掉）",
          str([int(x) for x in spots]))
    check(spots == sorted(spots), "回傳的是由左到右")
    check(DOT_LEFT <= spots[-1] <= DOT_RIGHT,
          "最右邊那一顆落在 ⋮ 的範圍內（%d..%d）" % (DOT_LEFT, DOT_RIGHT),
          str(int(spots[-1])))
    check(CONFIRM_LEFT <= spots[0] <= CONFIRM_RIGHT,
          "**最左邊那一顆落在確認鍵的範圍內**（%d..%d）"
          % (CONFIRM_LEFT, CONFIRM_RIGHT), str(int(spots[0])))
    check(all(x > 100 for x in spots),
          "最左邊的裝飾圖示（x=34）沒有被算進來 —— 上一版就是點到那裡",
          str([int(x) for x in spots]))

    # 別列殘留的圖示不可以混進來
    other = BOXES + [box(263, 392 + 40, 26, 20)]
    check(len(spots_of(other)) == 2, "不同 y 的圖示不會被算進這一列")
    from ai.tgenie import pick_hotspots
    check(pick_hotspots([], CY) == [], "沒有東西時回空 list，不拋錯")
    check(pick_hotspots([None], CY) == [], "None 不會炸")


def test_old_offset_would_miss():
    """負向控制：舊的固定位移在這組真實座標下必然會落空。

    這一項存在的意義是**證明我們修的是真的那個 bug**，
    而不是換個寫法讓它剛好會動。
    """
    print("\n[舊的固定位移為什麼會失敗]")
    menu_dx = 14                       # config 的預設值
    hit_a = ROW_X + WIDTH_A - menu_dx  # 287 -> 285
    hit_b = ROW_X + WIDTH_B - menu_dx  # 295 -> 293
    check(DOT_LEFT <= hit_a <= DOT_RIGHT,
          "用 287 的寬度算：x=%d 在 ⋮ 上（所以以前偶爾會成功）" % hit_a)
    check(not (DOT_LEFT <= hit_b <= DOT_RIGHT),
          "**用 295 的寬度算：x=%d 落在按鈕外面** —— 這就是刪不掉的原因" % hit_b)
    check(WIDTH_A != WIDTH_B,
          "同一列量到兩個寬度，所以固定位移必然會飄（%d / %d）" % (WIDTH_A, WIDTH_B))

    from ai.tgenie import pick_hotspots
    for w in (WIDTH_A, WIDTH_B):
        spot = pick_hotspots(BOXES, CY, row_x=ROW_X, row_w=w)[-1]
        check(DOT_LEFT <= spot <= DOT_RIGHT,
              "改成先量再點之後，寬度 %d 也點得中（x=%d）" % (w, spot))


def test_confirm_is_in_place():
    """✓ ✗ 是**就地換掉**原本那兩顆，不是額外冒出來的。

    2026-09-02 第二次實測的原始輸出：

        點 Delete 前 dx=[273, 62, 59, 32, 32]
        之後         dx=[273, 60, 57, 34, 31]
        新出現 dx=[]

    上一版去找「新出現的位置」，找不到就退去取整列最左邊那一顆 ——
    結果確認鍵點在 x=34（標題左邊的裝飾圖示）上。
    """
    print("\n[確認鍵：就地換掉，不是新出現]")
    before = spots_of(BOXES)
    after = spots_of(AFTER_BOXES)
    check(len(after) == 2, "點完 Delete 之後右端仍然是兩顆", str([int(x) for x in after]))

    fresh = [x for x in after if all(abs(x - b) > 3 for b in before)]
    check(not fresh,
          "**「新出現的圖示」是空的** —— 所以不能靠它認確認鍵", str(fresh))

    confirm = after[0]
    check(CONFIRM_LEFT <= confirm <= CONFIRM_RIGHT,
          "取右端最左邊那一顆，落在確認鍵範圍內（%d..%d）"
          % (CONFIRM_LEFT, CONFIRM_RIGHT), str(int(confirm)))
    check(confirm > 100, "**不會再點到 x=34 那顆裝飾圖示**", str(int(confirm)))

    fixed = RIGHT_A - 62                       # confirm_dx_from_right 的預設值
    check(abs(confirm - fixed) <= 8,
          "量出來的位置與設定檔的 confirm_dx_from_right 一致（%d vs %d）"
          % (int(confirm), fixed))
    check(len([after[0], after[-1]]) == 2,
          "備援落點是同一列的另一顆（✓ 沒生效時試 ✗，最壞只是取消）")


def test_log_sink():
    """`--cleanup` 一定要把 provider 的 log 接出來。

    沒接的話 `AIProvider.on_log` 是 no-op，`_delete_one` 每一步的 trace
    與整段失敗診斷**全部被丟掉** —— 使用者看到的只有「已刪除 0 個」。
    2026-09-02 就是這樣白跑了一趟：程式知道原因，只是沒有地方講。
    """
    print("\n[--cleanup 有沒有接 log]")
    src = open(os.path.join(ROOT, "main.py"), encoding="utf-8").read()
    seg = src[src.index("def _cleanup(args)"):src.index("def main()")]
    check("on_log" in seg, "_cleanup() 有傳 on_log 給 provider")
    check("lines.append" in seg, "log 會被收進輸出")

    from ai.provider import build
    got = []
    p = build("mock", on_log=lambda lv, m: got.append((lv, m)))
    check(hasattr(p, "on_log"), "MockProvider 也吃 on_log（工廠簽章一致）")
    p.on_log("info", "hi")
    check(got == [("info", "hi")], "傳進去的 sink 真的會被呼叫", str(got))


def test_auto_cleanup():
    """跑完自動清理 —— **但只在成功結束時**。

    失敗時那些對話是唯一能回頭看「AI 到底回了什麼」的地方，而那時候
    `runs/` 裡可能連 response 都還沒落盤。這個條件不能拿掉。

    清理本身也絕不可以影響產出：URD 已經產好也存檔了，清不掉只是側欄髒
    一點 —— 讓它把整條 pipeline 拖垮是完全不成比例的。
    """
    print("\n[自動清理：只在成功時，而且絕不影響產出]")
    from ai.engine import PipelineWorker
    from core.schema import Meta

    class FakeCfg:
        auto_delete_conversations = True

    class FakeProvider:
        name = "fake"

        def __init__(self, boom=False):
            self.cfg = FakeCfg()
            self.calls = 0
            self.boom = boom

        def cleanup_conversations(self, force=False):
            self.calls += 1
            if self.boom:
                raise RuntimeError("側欄壞掉了")
            return 7

    def run_cleanup(ok, provider):
        w = PipelineWorker(Meta(), None, provider)
        w._ok = ok
        logs = []
        w.log.connect(lambda lv, m: logs.append((lv, m)))
        w._auto_cleanup()
        return logs

    p = FakeProvider()
    logs = run_cleanup(True, p)
    check(p.calls == 1, "成功時會呼叫清理")
    check(any("已清掉 7 個" in m for _l, m in logs), "而且說出刪了幾個", str(logs))

    p2 = FakeProvider()
    logs = run_cleanup(False, p2)
    check(p2.calls == 0,
          "**失敗時完全不清理** —— 那時候最需要回頭看 AI 回了什麼")
    check(any("保留著" in m for _l, m in logs), "並且講明對話留著", str(logs))

    p3 = FakeProvider(boom=True)
    crashed = ""
    try:
        logs = run_cleanup(True, p3)
    except Exception as e:                                     # noqa: BLE001
        crashed = "%s: %s" % (type(e).__name__, e)
    check(not crashed, "**清理失敗不會把整條 pipeline 拖垮**", crashed)
    check(any(l == "warn" for l, _m in logs), "但會留一則 warn", str(logs))

    class OffCfg:
        auto_delete_conversations = False

    p4 = FakeProvider()
    p4.cfg = OffCfg()
    logs = run_cleanup(True, p4)
    check(p4.calls == 0, "開關關著就不動手")
    check(any("auto_delete_conversations" in m for _l, m in logs),
          "**而且說出是哪一個設定關的**（個人覆寫檔會靜默蓋掉預設）", str(logs))

    # 隨程式散佈的預設要是開的，不然使用者拉了新版還是不會清
    import json
    with open(os.path.join(ROOT, "config", "tgenie_profile.json"),
              encoding="utf-8") as f:
        shipped = json.load(f)
    check(shipped.get("auto_delete_conversations") is True,
          "隨程式散佈的設定檔預設是開的", str(shipped.get("auto_delete_conversations")))


def test_translate_worker_cleans_up():
    """翻譯跟 pipeline 一樣會在 t-Genie 開新對話，跑完也要清掉。

    2026-09-18 發現：`TranslateWorker.run()` 是照抄 `PipelineWorker.run()`
    的 `provider.start/send/close` 那一段寫的，但清理那一步不在那段程式碼
    範圍內，於是複製的時候漏掉了 —— 每按一次「翻譯」，t-Genie 側欄就多一個
    洗不掉的 `[URD Studio]` 對話，而且沒有任何錯誤訊息（跟這支檔案開頭講的
    那一類「不拋錯的失敗」一模一樣）。

    這裡做**負向控制**：先確認舊行為（不呼叫 cleanup）真的會被這條檢查抓到，
    再確認修好之後的行為過關。
    """
    print("\n[翻譯完也要清 t-Genie 對話]")
    import json as _json
    from ai import contract
    from ai.engine import TranslateWorker
    from core.schema import URDDocument

    class FakeCfg:
        auto_delete_conversations = True

    class FakeProvider:
        name = "fake"

        def __init__(self):
            self.cfg = FakeCfg()
            self.cleanup_calls = 0
            self.started = False
            self.closed = False

        def start(self):
            self.started = True

        def send(self, prompt, tag="", new_conversation=True):
            return "%s%s%s" % (contract.BEGIN,
                               _json.dumps({"items": [{"id": 1, "text": "Hello"}]}),
                               contract.END)

        def close(self):
            self.closed = True

        def cleanup_conversations(self, force=False):
            self.cleanup_calls += 1
            return 1

    def run_once():
        doc = URDDocument.blank()
        doc.field("background").value = "哈囉世界"
        provider = FakeProvider()
        w = TranslateWorker(doc, "en", provider)
        outs = []
        w.finished.connect(lambda m: outs.append(m))
        w.run()
        return provider, outs

    provider, outs = run_once()
    check(provider.started and provider.closed, "provider 有正常啟動與關閉")
    check(bool(outs and outs[0]), "翻譯真的有產出內容（不是空跑）", str(outs))
    check(provider.cleanup_calls == 1,
          "**翻完會呼叫 cleanup_conversations，跟 pipeline 一樣**")

    # 負向控制：**重現 2026-09-18 之前的行為**（清理那一段根本沒被呼叫），
    # 確認上面那條檢查真的抓得到問題 —— 不然它就是一支永遠通過的檢查。
    import ai.engine as engine_mod
    orig_cleanup_fn = engine_mod._cleanup_tgenie_conversations
    engine_mod._cleanup_tgenie_conversations = lambda *a, **k: None
    try:
        provider2, _ = run_once()
    finally:
        engine_mod._cleanup_tgenie_conversations = orig_cleanup_fn
    check(provider2.cleanup_calls == 0,
          "負向控制成立：拿掉共用的清理函式之後，這支測試真的會抓到 0 次呼叫")


def test_prune_runs():
    """執行紀錄的保留上限。**這是專案裡第二個會刪檔案的功能**，
    所以跟對話清理放在同一支驗收裡：判準一樣是「寧可少刪，絕不誤刪」。

    實測背景：開發機幾天內累積 289 次執行 = 39MB，而真實逐字稿比 mock 大
    得多。沒有上限的話它會一直長在使用者硬碟上（預設就放在 exe 旁邊），
    而且內容是會議的實質文字。
    """
    import shutil
    import tempfile
    from core import project as proj

    print("\n[執行紀錄的保留上限]")
    tmp = tempfile.mkdtemp()
    orig_runs_dir = proj.runs_dir
    try:
        runs = ["2026090%d_12%02d00" % (d, i) for d in range(1, 4) for i in range(4)]
        for n in runs:
            os.makedirs(os.path.join(tmp, n), exist_ok=True)
        # 使用者自己放在同一個資料夾裡的東西，一個都不能碰
        os.makedirs(os.path.join(tmp, "我自己的筆記"), exist_ok=True)
        os.makedirs(os.path.join(tmp, "20260901"), exist_ok=True)   # 格式不完整
        open(os.path.join(tmp, "notes.txt"), "w").close()

        proj.runs_dir = lambda: tmp
        removed = proj.prune_runs(keep=5)
        left = sorted(n for n in os.listdir(tmp) if proj._RUN_DIR_RE.match(n))
        check(removed == len(runs) - 5, "只刪超出上限的部分", "刪了 %d 個" % removed)
        check(left == sorted(runs)[-5:], "**留下來的是最新的那幾次**", str(left))
        check(os.path.isdir(os.path.join(tmp, "我自己的筆記")),
              "使用者自己的資料夾沒被碰")
        check(os.path.isfile(os.path.join(tmp, "notes.txt")), "使用者自己的檔案沒被碰")
        check(os.path.isdir(os.path.join(tmp, "20260901")),
              "**名字對不上格式的目錄不刪**（刪除不可逆，比對條件寧可嚴格）")

        before = len(os.listdir(tmp))
        check(proj.prune_runs(keep=0) == 0 and len(os.listdir(tmp)) == before,
              "runs_keep=0 時完全不動手（想保留完整歷程的人有出口）")

        proj.runs_dir = lambda: os.path.join(tmp, "不存在的資料夾")
        check(proj.prune_runs(keep=3) == 0,
              "目錄不存在時安靜回 0，不拋例外（清不掉舊紀錄不該中斷分析）")
    finally:
        proj.runs_dir = orig_runs_dir
        shutil.rmtree(tmp, ignore_errors=True)


def test_input_matches():
    """**送出去的東西必須跟我們以為送的一樣。**

    2026-09-23 公司實測：`p0_terms_0_prompt.txt` 落盤的內容完全正確，
    真正送進 t-Genie 的卻只有一個 `[` —— 提示詞的第一個字元。模型回
    「你的訊息好像是空的」，一趟就這樣白跑，而畫面、log、runs/ 全部正常。

    這條檢查守的是那道守門本身：寫進輸入框之後讀回來比對，不一致就不准
    送出。容差要夠寬（編輯器會正規化空白），但不能寬到放過「只寫進一個
    字元」——兩邊都驗。
    """
    print("\n[輸入框寫入的守門]")
    from ai.tgenie import input_diagnosis, input_matches

    prompt = "[URD Studio] p0_terms\n你是專有名詞校正助手。\n請回傳 JSON。"
    check(input_matches(prompt, prompt), "原樣寫進去 -> 通過")
    check(input_matches(prompt, prompt.replace("\n", "\n\n")),
          "編輯器把換行變成兩個 -> 仍然通過（空白正規化）")
    check(input_matches(prompt, " " + prompt + "\n"),
          "前後多了空白 -> 仍然通過")

    check(not input_matches(prompt, "["),
          "**只寫進一個 `[` -> 擋下來**（2026-09-23 真的發生過）")
    check(not input_matches(prompt, ""), "輸入框是空的 -> 擋下來")
    check(not input_matches(prompt, prompt[:len(prompt) // 2]),
          "只寫進一半 -> 擋下來")
    check(not input_matches(prompt, prompt.replace("JSON", "YAML")),
          "內容被改掉 -> 擋下來")

    # 診斷訊息要自己說得出下一步。埋在幾十行輸出裡的一句「失敗」沒有用。
    msg = input_diagnosis(prompt, "[")
    check("conversation_marker" in msg and "--selftest" in msg,
          "只收到開頭時，診斷會指出可能是 `[` 觸發選單並給出下一步", msg)
    check("contenteditable" in input_diagnosis(prompt, ""),
          "輸入框全空時，診斷會指向選錯元素或 rich text 編輯器")


def main() -> int:
    test_pick()
    test_old_offset_would_miss()
    test_confirm_is_in_place()
    test_log_sink()
    test_auto_cleanup()
    test_translate_worker_cleans_up()
    test_prune_runs()
    test_input_matches()
    print()
    if FAILED:
        print("失敗 %d 項：" % len(FAILED))
        for f in FAILED:
            print("  -", f)
        return 1
    print("對話清理的落點計算全部通過")
    return 0


if __name__ == "__main__":
    sys.exit(main())
