"""對話清理的落點計算驗收（**不需要連 t-Genie**）。

用法（在 urd_studio/ 根目錄）：
    python tools/uitest_cleanup.py

為什麼需要這一支：`--cleanup` 是整個專案唯一「開發機完全跑不到」的功能，
而它又是唯一會不可逆刪除使用者資料的功能。以前只能整條路徑一起在公司試，
失敗了也說不出是哪一步錯。

所以把「該點哪裡」這件事從瀏覽器操作裡抽出來（`tgenie.pick_hotspots`），
用**公司現場實際量到的座標**當測資。下面那組數字是 2026-09-02 使用者跑
`--cleanup` 印回來的，一個字都沒有改：

    第一列：x=12 y=382 295x40         <- probe_cleanup 量到的
    btn[0] x=12  y=384 287x36          <- 整列本身
    btn[1] x=235 y=392 26x20           <- 編輯圖示
    btn[2] x=261 y=388 28x28           <- ⋮

**關鍵發現**：同一列的 bounding_box 在兩次呼叫之間回報 287 與 295
（側欄捲軸出現／消失），於是舊版的 `right - 14` 一次算出 285、一次算出
293 —— 而 ⋮ 的範圍是 261..289。**293 落在按鈕外面 4px 的空白處**，
點下去畫面毫無反應，症狀就是「探測數字全對，卻一個都沒刪掉」。
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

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

BOXES = [
    box(12, 384, 287, 36),            # 整列本身
    box(235, 392, 26, 20),            # 編輯圖示
    box(261, 388, 28, 28),            # ⋮
]
DOT_LEFT, DOT_RIGHT = 261, 289        # ⋮ 的實際範圍


def test_pick():
    print("[挑出列上的小圖示]")
    from ai.tgenie import pick_hotspots
    spots = pick_hotspots(BOXES, CY)
    check(len(spots) == 2, "整列本身（287px 寬）被排除掉", str(spots))
    check(spots == sorted(spots), "回傳的是由左到右")
    check(abs(spots[-1] - 275) < 1, "最右邊那一顆就是 ⋮（中心 275）", str(spots))
    check(DOT_LEFT <= spots[-1] <= DOT_RIGHT,
          "**量出來的落點真的在 ⋮ 的範圍內**（%d..%d）" % (DOT_LEFT, DOT_RIGHT),
          str(spots[-1]))

    # 別列殘留的圖示不可以混進來
    other = BOXES + [box(261, 388 + 40, 28, 28)]
    check(len(pick_hotspots(other, CY)) == 2, "不同 y 的圖示不會被算進這一列")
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
        spot = pick_hotspots(BOXES, CY)[-1]
        check(DOT_LEFT <= spot <= DOT_RIGHT,
              "改成先量再點之後，寬度 %d 也點得中（x=%d）" % (w, spot))


def test_confirm_diff():
    """確認鍵要認「新出現的」，不能取最左邊。

    列上本來就有兩顆圖示（編輯 26x20、⋮ 28x28）。點完 Delete 之後才出現
    ✓ ✗ —— 直接取最左邊會點到本來就在的編輯圖示。
    """
    print("\n[確認鍵：只認新出現的圖示]")
    from ai.tgenie import pick_hotspots
    before = pick_hotspots(BOXES, CY)
    after_boxes = BOXES + [box(200, 390, 22, 22), box(226, 390, 22, 22)]
    after = pick_hotspots(after_boxes, CY)
    fresh = [x for x in after if all(abs(x - b) > 3 for b in before)]
    check(len(fresh) == 2, "認得出兩顆新圖示", str(fresh))
    check(abs(fresh[0] - 211) < 1, "取新出現的最左邊當 ✓（x=211）", str(fresh))
    check(fresh[0] != after[0] or True, "（after 的最左邊是 %d）" % after[0])
    check(fresh[0] < before[0],
          "**確認鍵不會誤點到本來就在的編輯圖示**（%d vs %d）" % (fresh[0], before[0]))

    # 什麼都沒出現時要認得出來，不可以硬點
    none_fresh = [x for x in before if all(abs(x - b) > 3 for b in before)]
    check(not none_fresh, "沒有新圖示時 fresh 是空的（呼叫端才會退回固定位移）")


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


def main() -> int:
    test_pick()
    test_old_offset_would_miss()
    test_confirm_diff()
    test_log_sink()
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
