"""t-Genie（公司 Web AI）供應者 —— Playwright 實作。

沿用你既有 template 的連線常數與登入管理概念，但有三處刻意改掉，理由寫在下面，
若你堅持原作法，改回來的位置都已隔離在 ``TGenieConfig`` 與 ``_open_context``：

1. **session 不寫進 .env**。原 template 用 ``set_key(ENV_PATH, "TGENIE_STORAGE_STATE", ...)``
   把整包 storage_state JSON 塞進 .env。storage_state 是數 KB、含引號與換行的 JSON，
   dotenv 的 escape 規則會在 cookie 內含 `=`、`#`、換行時解析失敗，而且 .env 通常
   會進版控或被誤複製。這裡改成兩層：
   - 主要：``launch_persistent_context(user_data_dir=<app_dir>/.browser_profile)``
     —— SSO 常依賴 localStorage / IndexedDB / device trust，persistent profile 才留得住。
   - 備援：``storage_state`` 獨立存成 ``.tgenie_state.json``（僅 cookie 層級）。

2. **不沿用日常 Chrome 的預設 profile**。Chrome 開著時 user_data_dir 被 SingletonLock
   佔用，Playwright 會直接失敗。獨立 profile 目錄是唯一可靠作法，代價是首次要手動登入一次。

3. **完成判定不用固定 sleep**。條件是「送出鈕回到可用 / 停止生成鈕消失」**且**
   「最後一則回覆的文字連續 N 次輪詢不變」。只靠其中一個都會截斷長回覆。

selector 全部外置於 ``config/tgenie_profile.json``，公司前端改版時不必動程式。
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from typing import Callable, List, Optional

from core.project import (browser_profile_dir, resource_path, user_config_dir,
                          user_dir)
from .provider import AIProvider, ProviderError

# 設定：個人覆寫優先，沒有就用隨程式散佈的預設值
BASE_CONFIG_PATH = resource_path("config", "tgenie_profile.json")
USER_CONFIG_PATH = os.path.join(user_config_dir(), "tgenie_profile.json")
CONFIG_PATH = USER_CONFIG_PATH if os.path.exists(USER_CONFIG_PATH) else BASE_CONFIG_PATH

# 登入 session 必須是每位使用者獨立的，不能放在 exe 旁邊
PROFILE_DIR = browser_profile_dir()
STATE_FILE = os.path.join(user_dir(), ".tgenie_state.json")


@dataclass
class TGenieConfig:
    url: str = "https://tgenie3.tgenie.mlp.tw.ent.tsmc.com/"
    browser_channel: str = "chrome"
    headless: bool = False
    use_persistent_profile: bool = True

    input_box: str = 'textarea[name="chat-input-textarea"]'
    send_button: str = ""                     # 留空則用 Enter 送出
    assistant_message: str = ".assistant-message"
    # 我們自己送出去的那一則訊息。**用來分辨「寫不進去」與「送出時被截斷」**
    # ——兩者的症狀一模一樣（模型說看不到內容），但要改的地方完全不同。
    # 選不到就跳過並 log 一則 warn，不影響流程；正確的值用 --report 的
    # DOM 探測找得到。
    user_message: str = ".user-message"
    last_response: str = ".assistant-message:last-of-type .prose"
    # 停止生成鈕。**這是完成判定最可靠的訊號**，留空會退化成只靠文字穩定，
    # 而模型在開始輸出前的思考期間文字同樣「連續不變」—— 換成 Opus 之後思考
    # 時間變長，driver 會在還沒開始講話時就判定講完了。
    stop_button: str = "[data-tooltip-id='stop-tooltip']"
    new_chat_button: str = ""                 # 留空則以重新導向 url 開新對話
    login_ready: str = 'textarea[name="chat-input-textarea"]'

    login_timeout_sec: int = 600
    response_timeout_sec: int = 300
    # selftest 的 ping 專用逾時。一句「回覆 OK」不該花超過這個時間，
    # 用完整的 response_timeout_sec 等它只會把問題拖成五分鐘才浮現。
    ping_timeout_sec: int = 45
    stable_polls: int = 3                     # 文字連續幾次不變視為完成
    poll_interval_ms: int = 800
    max_retries: int = 2
    retry_delay_sec: int = 3
    max_prompt_chars: int = 20000

    # --- 模型選擇：**沒有這個功能了** ---
    # `preferred_model` / `model_button_keywords` / `model_button_max_width`
    # 三個鍵在 2026-09-02 移除。舊的個人覆寫檔裡還留著它們也沒關係：
    # `_overlay()` 用 `hasattr` 過濾，認不得的鍵會被安靜忽略。

    # --- 對話清理 ---
    # 只刪標題含 conversation_marker 的對話。座標偏移外置成設定，
    # t-Genie 改版時只要量一次新的數值，不必動程式。
    conversation_marker: str = "[URD Studio]"
    conversation_title: str = "div[data-tooltip-id^='conversation-name']"
    conversation_row: str = "div[class*='group']"
    delete_menu: str = "div.z-20.w-40"
    delete_menu_item_ratio: float = 0.75       # Delete 在選單高度的哪個比例位置
    menu_dx_from_right: int = 14               # ⋮ 距離行右緣的距離
    confirm_dx_from_right: int = 62            # 確認鍵 ✓ 距離行右緣的距離
    # 選單定位不到時的備援落點（相對於 ⋮ 的位移）。實測 t-Genie 偶爾不會渲染
    # div.z-20.w-40，硬要求它出現就會像 8/28 那樣整批刪不掉。
    # 備援落點的前置條件：畫面上必須真的有一個 Delete 項目才允許盲點。
    # 用寬鬆的子字串比對（Playwright 的 text= 不加引號即為不分大小寫的子字串）：
    # 這只是一道「畫面上到底有沒有 Delete」的守門，寧可寬鬆也不要因為
    # 大小寫或前後空白而擋掉正常的刪除。
    delete_menu_item_text: str = "text=Delete"
    delete_menu_fallback_dx: int = -70
    delete_menu_fallback_dy: int = 70
    # **預設開啟（2026-09-02 使用者要求，且刪除路徑已在公司環境驗證可行）。**
    # 一次分析會建立七到十個對話，實測跑幾次之後側欄 76 個對話裡有 63 個是
    # 本工具建立的。engine 只在**成功結束**時才呼叫清理 —— 失敗時那些對話
    # 是唯一能回頭看「AI 到底回了什麼」的地方（見 `_auto_cleanup`）。
    # 要關掉：`python main.py --reset-config` 之後改個人設定檔，或直接改它。
    auto_delete_conversations: bool = True
    # 側欄預設收合，收合時對話列不在 DOM 裡，任何定位都會命中 0 個。
    # 那顆鈕是 <div class="sidebar-bt-lg">，不是 button，而且一直在 DOM 裡。
    sidebar_toggle_button: str = ".sidebar-bt-lg, .sidebar-bt-sm"

    @staticmethod
    def _overlay(cfg: "TGenieConfig", path: str) -> None:
        if not path or not os.path.exists(path):
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError) as e:
            raise ProviderError("讀取 %s 失敗：%s" % (path, e))
        for k, v in (data or {}).items():
            if hasattr(cfg, k):
                setattr(cfg, k, v)

    @staticmethod
    def load(path: str = "") -> "TGenieConfig":
        """三層疊加：dataclass 預設 → 隨程式散佈的預設 → 個人覆寫。

        **不是「有個人檔就整份取代」。** 那樣的話使用者機器上留著的舊版覆寫檔
        會把新版程式加的鍵（例如 stop_button）蓋成空字串，而且完全不會報錯
        —— 只會讓完成判定安靜地退化成「只靠文字穩定」。

        反過來也成立：個人檔裡有而程式已經拿掉的鍵（例如舊的
        preferred_model）會被 `_overlay()` 的 `hasattr` 過濾掉，不會出事。
        """
        cfg = TGenieConfig()
        TGenieConfig._overlay(cfg, BASE_CONFIG_PATH)
        TGenieConfig._overlay(cfg, path or USER_CONFIG_PATH)
        return cfg

    @staticmethod
    def provenance(keys=("url", "stop_button", "response_timeout_sec",
                         "max_prompt_chars", "auto_delete_conversations")) -> str:
        """每個關鍵設定「最後是被哪一個檔案決定的」。

        **這一段解決的是一整類靜默失效。** 個人覆寫檔在第一次執行時就被種到
        ``%LOCALAPPDATA%\\URD Studio\\config\\``，之後隨程式散佈的預設檔怎麼改
        都蓋不過它。於是「我明明改了設定檔」與「程式行為完全沒變」可以同時
        為真，而且**沒有任何錯誤訊息** —— 看起來就只是程式沒聽話。
        2026-09-02 換模型時就是這樣浪費了一趟。

        所以 selftest 直接把兩層各自的值印出來，不必猜。
        """
        def read(p):
            if not p or not os.path.exists(p):
                return None
            try:
                with open(p, "r", encoding="utf-8") as f:
                    return json.load(f) or {}
            except (OSError, ValueError):
                return {}

        base, user = read(BASE_CONFIG_PATH), read(USER_CONFIG_PATH)
        out = ["隨程式散佈：%s" % BASE_CONFIG_PATH,
               "個人覆寫　：%s%s" % (USER_CONFIG_PATH,
                                     "" if user is not None else "（不存在）")]
        cfg = TGenieConfig.load()
        for k in keys:
            src = "程式預設"
            if base is not None and k in base:
                src = "隨程式散佈"
            if user is not None and k in user:
                src = "個人覆寫  <- 這一份說了算"
            out.append("  %-16s = %-22r 來自 %s"
                       % (k, getattr(cfg, k, None), src))
        if user is not None and base is not None:
            diff = [k for k in user if k in base and user[k] != base[k]]
            if diff:
                out.append("  個人覆寫與預設不同的鍵：%s" % "、".join(sorted(diff)))
                out.append("  想回到預設值就刪掉個人覆寫檔，下次啟動會重新種一份。")
        return "\n".join(out)

    def save(self, path: str = USER_CONFIG_PATH):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.__dict__, f, ensure_ascii=False, indent=2)


# 小圖示的尺寸範圍。實測（2026-09-02 公司環境）一列上的元件是：
#   整列本身 287x36、編輯圖示 26x20、⋮ 28x28
# 所以上限要把「整列」擋掉、下限要把裝飾用的小方塊擋掉。
HOTSPOT_MIN, HOTSPOT_MAX = 8, 40
HOTSPOT_DY = 18                      # 圖示中心與列中心的容許垂直距離
# 只看列的右半邊。實測（2026-09-02）列的最左邊還有一顆 20x20 的裝飾圖示
# （dx=265，離右緣很遠），把它算進來的話「最左邊那一顆」會指到那裡去 ——
# 上一版就是這樣把確認鍵點到 x=34。動作鈕一定聚在右端。
HOTSPOT_ZONE = 0.6
HOTSPOT_CLUSTER = 10                 # 這個距離內視為同一顆（button 與它裡面的 svg）


def _norm_input(s: str) -> str:
    """比對用的正規化：空白一律收斂。

    rich text 編輯器會把換行換成 `<br>`、把連續空白吃掉、偶爾插入
    零寬字元 —— 要求逐位元組相同只會製造假警報，而假警報在這裡的代價是
    「明明寫進去了卻不肯送出」，比沒有檢查更糟。
    """
    return re.sub(r"\s+", " ", str(s or "")).strip()


def input_matches(expected: str, got: str) -> bool:
    """輸入框裡的東西是不是我們要送的那一段。

    2026-09-23 公司實測：`p0_terms_0_prompt.txt` 的內容完全正確，而真正
    送進 t-Genie 的只有一個 `[` —— 那正好是提示詞的第一個字元（對話標記
    `[URD Studio]` 的開頭）。模型於是回「你的訊息好像是空的」，一趟就這樣
    白跑了。**寫進去之後要讀回來比對**，這是唯一能當場發現的方法。

    比對刻意有一點容差：長度差 2% 以內、而且頭尾各 120 個字相同就算過。
    編輯器正規化空白、補一個零寬字元都不該擋住送出。
    """
    exp, got = _norm_input(expected), _norm_input(got)
    if exp == got:
        return True
    if not exp or not got:
        return False
    if abs(len(got) - len(exp)) > max(8, len(exp) // 50):
        return False
    n = min(120, len(exp), len(got))
    return exp[:n] == got[:n] and exp[-n:] == got[-n:]


def input_diagnosis(expected: str, got: str) -> str:
    """寫不進去時，把「像什麼原因」直接寫進錯誤訊息。

    下一次進公司只會看到這一段文字，所以它要自己說得出下一步該做什麼。
    """
    exp, got = str(expected or ""), str(got or "")
    lines = ["提示詞 %d 字，輸入框實際只有 %d 字。" % (len(exp), len(got)),
             "輸入框開頭：%r" % got[:80]]
    if got and exp.startswith(got) and len(got) <= 4:
        lines.append(
            "只收到開頭的幾個字元。常見原因是前端把 `%s` 當成指令／提及的"
            "觸發字元而彈出選單，把後面的內容吃掉 —— 試著把 "
            "config/tgenie_profile.json 的 conversation_marker 改成不以 "
            "`[` 開頭的寫法（例如 `URD Studio ·`），再跑一次 --selftest。"
            % got[:1])
    elif not got:
        lines.append(
            "輸入框是空的。可能是 input_box 選到了別的元素，或前端換成了 "
            "contenteditable 的編輯器 —— --selftest 會印出實際的標籤名稱。")
    return "\n".join(lines)


def pick_hotspots(boxes, cy: float, row_x: float = None, row_w: float = None):
    """從一堆 bounding box 裡挑出「列右端可點的圖示」的中心 x，由左到右。

    **獨立成純函式是為了驗得到。** 這段邏輯只在公司環境跑得到真實資料，
    開發機連不到 t-Genie；抽出來之後就能拿現場量到的數字寫成回歸測試
    （見 `tools/uitest_cleanup.py`）。

    三道過濾，每一道都有現場數字支撐：

    * **只認小元件**（8–40px）。整列本身是 287x36，混進來的話
      「最右邊那一顆就是 ⋮」立刻不成立。
    * **只認右端**（列寬的後 40%）。列的最左邊有一顆 20x20 的裝飾圖示，
      它會讓「最左邊那一顆就是確認鍵」指到完全錯的地方。
    * **相近的合成一顆**。`button` 與它內部的 `svg` 會各回一個 box，
      中心只差 2–3px —— 不合併的話兩顆鈕會被數成四顆。
    """
    out = []
    limit = None
    if row_x is not None and row_w:
        limit = row_x + row_w * HOTSPOT_ZONE
    for b in boxes or []:
        if not b:
            continue
        w, h = b["width"], b["height"]
        if not (HOTSPOT_MIN <= w <= HOTSPOT_MAX and HOTSPOT_MIN <= h <= HOTSPOT_MAX):
            continue
        # 必須跟這一列在同一條水平線上，否則可能是別列殘留的。
        if abs(b["y"] + h / 2 - cy) > HOTSPOT_DY:
            continue
        cx = b["x"] + w / 2
        if limit is not None and cx < limit:
            continue
        out.append(cx)

    merged = []
    for cx in sorted(out):
        if merged and cx - merged[-1][-1] <= HOTSPOT_CLUSTER:
            merged[-1].append(cx)
        else:
            merged.append([cx])
    return [sum(g) / len(g) for g in merged]


class TGenieProvider(AIProvider):
    """Playwright sync API 必須在建立它的同一執行緒使用。

    engine 已保證整條 pipeline 在單一 worker thread 內執行（start / send / close
    都在 ``PipelineWorker.run()`` 裡），請勿把同一個 instance 跨執行緒共用。

    **不做模型選擇。**

    這裡曾經有一整套「把 t-Genie 切到指定模型」的機制（`preferred_model`
    ＋ 三個函式 ＋ 每次開新對話重選）。2026-09-02 使用者實測後整組移除，
    兩個理由：

    1. **使用者要的是預設模型。** 指定 Opus 之後一次完整 pipeline 要 20 分鐘，
       而產出品質沒有比較好。取捨順序是可用性 > UI/UX > 功能完整性。
    2. **代價不在程式，在畫面。** 開新對話會整頁重載、模型被重設，所以
       正確的實作必須在**每一次呼叫**都重選一次 —— 一次分析七到十次，
       使用者就看著瀏覽器自己開七到十次模型選單。那是很嚇人的畫面，
       而且它換來的東西我們並不想要。

    要換模型的話請在 t-Genie 網頁上自己選一次；`use_persistent_profile`
    會把那個選擇留在 `.browser_profile` 裡。**不要把這套機制加回來。**
    """
    name = "t-Genie"

    def __init__(self, config: Optional[TGenieConfig] = None,
                 on_log: Optional[Callable[[str, str], None]] = None,
                 headless: Optional[bool] = None):
        self.cfg = config or TGenieConfig.load()
        if headless is not None:
            self.cfg.headless = headless
        self.on_log = on_log or (lambda level, msg: None)
        self._pw = None
        self._browser = None
        self._context = None
        self._page = None
        # 這則對話還沒送過東西 —— 決定要不要在提示詞前面加上標記行
        self._fresh = True
        # 最近一次 probe_input() 的結論：提示詞寫不寫得進輸入框。self_test 用它下判定
        self._input_ok = False

    # ------------------------------------------------------------------
    def _log(self, level: str, msg: str):
        try:
            self.on_log(level, msg)
        except Exception:                                     # noqa: BLE001
            pass

    # -- 連線 ------------------------------------------------------------
    def start(self) -> None:
        if self._page is not None:
            return
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            raise ProviderError(
                "缺少 playwright。請執行：pip install playwright，"
                "並確認公司環境已安裝 Chrome（channel=chrome 不需另外下載瀏覽器）。")

        self._pw = sync_playwright().start()
        self._open_context()
        self._page.set_default_timeout(30000)
        self._log("info", "開啟 t-Genie：%s" % self.cfg.url)
        self._page.goto(self.cfg.url, wait_until="domcontentloaded")
        self._ensure_logged_in()
        # **這裡刻意不碰模型選擇。** 見類別 docstring 的「不做模型選擇」。

    def _open_context(self):
        # chromium_sandbox=True 是關鍵：Playwright 預設是 False，會加上 --no-sandbox，
        # Chrome 就會在頁面最上方掛一條「您使用的是不受支援的命令列旗標」黃色提示列。
        # 那條列不影響自動化，但使用者看到會以為程式壞了。開啟沙箱即可消除，
        # 同時安全性也比較好（我們用的是使用者自己的 Chrome，本來就該啟用沙箱）。
        #
        # ignore_default_args 移除 --enable-automation，避免另一條
        # 「Chrome 正受到自動測試軟體控制」的提示列。
        launch = dict(channel=self.cfg.browser_channel, headless=self.cfg.headless,
                      chromium_sandbox=True,
                      ignore_default_args=["--enable-automation"],
                      args=["--disable-blink-features=AutomationControlled",
                            "--no-default-browser-check",
                            "--no-first-run"])
        if self.cfg.use_persistent_profile:
            os.makedirs(PROFILE_DIR, exist_ok=True)
            try:
                self._context = self._pw.chromium.launch_persistent_context(
                    user_data_dir=PROFILE_DIR, **launch)
            except Exception as e:                            # noqa: BLE001
                raise ProviderError(
                    "無法開啟瀏覽器 profile（%s）。\n"
                    "常見原因：上一個工作階段的 Chrome 還沒關閉，profile 目錄被 SingletonLock 佔用。\n"
                    "請關閉由本程式開啟的 Chrome 視窗後重試；必要時刪除 %s。" % (e, PROFILE_DIR))
            self._page = self._context.pages[0] if self._context.pages else self._context.new_page()
        else:
            self._browser = self._pw.chromium.launch(**launch)
            state = STATE_FILE if os.path.exists(STATE_FILE) else None
            self._context = self._browser.new_context(storage_state=state)
            self._page = self._context.new_page()

    def _is_logged_in(self) -> bool:
        try:
            return self._page.locator(self.cfg.login_ready).first.is_visible(timeout=2000)
        except Exception:                                     # noqa: BLE001
            return False

    def _ensure_logged_in(self):
        if self._is_logged_in():
            self._log("info", "已登入，沿用既有 session")
            return
        if self.cfg.headless:
            raise ProviderError(
                "尚未登入且目前為 headless 模式，無法完成 SSO。\n"
                "請先以有畫面的模式執行一次並手動登入，之後 session 會保存在 %s。" % PROFILE_DIR)
        self._log("warn", "尚未登入，請在開啟的瀏覽器視窗完成 SSO（最長等待 %d 秒）"
                  % self.cfg.login_timeout_sec)
        deadline = time.time() + self.cfg.login_timeout_sec
        while time.time() < deadline:
            if self._is_logged_in():
                self._log("info", "登入完成")
                self._save_state()
                return
            self._page.wait_for_timeout(2000)
        raise ProviderError("等待登入逾時，請確認 SSO 是否正常後重試。")

    def _save_state(self):
        try:
            self._context.storage_state(path=STATE_FILE)
        except Exception:                                     # noqa: BLE001
            pass

    # -- 送出 ------------------------------------------------------------
    def send(self, prompt: str, tag: str = "", new_conversation: bool = True) -> str:
        if self._page is None:
            self.start()
        if len(prompt) > self.cfg.max_prompt_chars:
            raise ProviderError(
                "提示詞長度 %d 超過上限 %d，請調小 core.transcript.CHUNK_CHARS。"
                % (len(prompt), self.cfg.max_prompt_chars))

        last_err = None
        for attempt in range(self.cfg.max_retries + 1):
            try:
                if new_conversation or attempt > 0:
                    self._new_conversation()
                return self._send_once(prompt, tag)
            except ProviderError:
                raise
            except Exception as e:                            # noqa: BLE001
                last_err = e
                self._log("warn", "%s 送出失敗（第 %d 次）：%s" % (tag or "call", attempt + 1, e))
                time.sleep(self.cfg.retry_delay_sec)
        raise ProviderError("t-Genie 送出連續失敗：%s" % last_err)

    def _new_conversation(self):
        if self.cfg.new_chat_button:
            try:
                self._page.locator(self.cfg.new_chat_button).first.click(timeout=5000)
                self._page.wait_for_timeout(500)
                return
            except Exception:                                 # noqa: BLE001
                self._log("warn", "找不到新對話按鈕，改以重新載入頁面開啟新對話")
        self._page.goto(self.cfg.url, wait_until="domcontentloaded")
        self._page.wait_for_selector(self.cfg.input_box, timeout=30000)
        self._fresh = True

    def _send_once(self, prompt: str, tag: str = "") -> str:
        page = self._page
        page.wait_for_selector(self.cfg.input_box, timeout=30000)
        before = page.locator(self.cfg.assistant_message).count()

        box = page.locator(self.cfg.input_box).first
        box.click()
        # 標記加上階段 tag：t-Genie 拿第一行當對話標題，側欄就能一眼看出
        # 哪個對話對應哪個步驟，除錯時省下逐一點開的時間。也是 --cleanup
        # 精準定位的依據 —— 只刪標題「開頭為」這個標記的對話。
        if self.cfg.conversation_marker and self._fresh:
            head = ("%s %s" % (self.cfg.conversation_marker, tag)) if tag \
                else self.cfg.conversation_marker
            prompt = "%s\n%s" % (head, prompt)
            self._fresh = False
        # **寫進去之後一定要讀回來比對**（見 `input_matches`）。
        self._write_prompt(box, prompt)
        page.wait_for_timeout(150)

        if self.cfg.send_button:
            page.locator(self.cfg.send_button).first.click()
        else:
            box.press("Enter")

        self._verify_sent(prompt)

        # 等待新的一則回覆節點出現
        deadline = time.time() + self.cfg.response_timeout_sec
        while time.time() < deadline:
            if page.locator(self.cfg.assistant_message).count() > before:
                break
            page.wait_for_timeout(self.cfg.poll_interval_ms)
        else:
            raise TimeoutError("等待回覆出現逾時")

        return self._wait_stable(deadline, tag)

    # -- 把提示詞寫進輸入框 ---------------------------------------------
    def _read_input(self, box) -> str:
        """輸入框現在的內容。textarea 與 contenteditable 的讀法不同。"""
        try:
            tag = str(box.evaluate("el => el.tagName") or "").lower()
        except Exception:                                     # noqa: BLE001
            tag = ""
        try:
            if tag in ("textarea", "input"):
                return box.input_value()
            return box.inner_text()
        except Exception:                                     # noqa: BLE001
            return ""

    def _write_prompt(self, box, prompt: str) -> None:
        """把提示詞寫進輸入框，**確認寫進去了才回來**。

        三種寫法由快到慢排：`fill()` 對 textarea 最快也最穩；
        `insert_text` 走真實的 input 事件，rich text 編輯器（Lexical /
        ProseMirror 這類）通常只吃這種；最後才用 JS 直接設值並補發事件。
        每一種寫完都讀回來比對，全部失敗就**放棄送出**並說明原因 ——
        送出一段殘缺的提示詞，換回來的是一份沒有人看得懂哪裡不對的 URD，
        而一次完整 pipeline 要二十分鐘。
        """
        page = self._page
        tried = []
        for name, writer in (("fill", self._write_fill),
                             ("insert_text", self._write_insert_text),
                             ("js", self._write_js)):
            try:
                writer(box, prompt)
            except Exception as e:                            # noqa: BLE001
                tried.append("%s：拋出 %s" % (name, e))
                continue
            page.wait_for_timeout(120)
            got = self._read_input(box)
            if input_matches(prompt, got):
                if name != "fill":
                    self._log("warn",
                              "輸入框要用 %s 才寫得進去（fill 不管用，"
                              "前端很可能換成了 rich text 編輯器）" % name)
                return
            tried.append("%s：寫進 %d / %d 字" % (name, len(got), len(prompt)))
        raise ProviderError(
            "提示詞沒有完整寫進 t-Genie 的輸入框，已放棄送出。\n"
            + input_diagnosis(prompt, self._read_input(box))
            + "\n試過的寫法：" + "；".join(tried))

    @staticmethod
    def _write_fill(box, prompt: str) -> None:
        box.fill(prompt)

    def _write_insert_text(self, box, prompt: str) -> None:
        box.click()
        self._page.keyboard.press("Control+A")
        self._page.keyboard.press("Delete")
        # insert_text 發的是真的 `insertText` 事件，而且不逐字模擬按鍵 ——
        # 數千字的提示詞用 type() 會慢到不可用（而且換行會被當成送出）。
        self._page.keyboard.insert_text(prompt)

    @staticmethod
    def _write_js(box, prompt: str) -> None:
        """直接設值並補發事件。React 的受控元件不吃直接賦值，所以要走
        原生 setter，否則框裡看得到字、送出去的卻是舊的狀態。"""
        box.evaluate(
            """(el, text) => {
                if (el.tagName === 'TEXTAREA' || el.tagName === 'INPUT') {
                    const proto = el.tagName === 'TEXTAREA'
                        ? window.HTMLTextAreaElement.prototype
                        : window.HTMLInputElement.prototype;
                    const setter = Object.getOwnPropertyDescriptor(proto, 'value').set;
                    setter.call(el, text);
                } else {
                    el.textContent = text;
                }
                el.dispatchEvent(new Event('input', {bubbles: true}));
                el.dispatchEvent(new Event('change', {bubbles: true}));
            }""", prompt)

    def _verify_sent(self, prompt: str) -> None:
        """前端**真的送出去**的是不是我們寫進去的那一段。

        寫入已經比對過了（`_write_prompt`），但那只管到按下送出之前。
        前端如果在送出時截斷，症狀一模一樣（模型說看不到內容），而要改的
        地方完全不同 —— 一個是寫入方式，一個是 `max_prompt_chars`。
        只 log 不中斷：訊息已經送出去了，攔也攔不回來。
        """
        sel = (self.cfg.user_message or "").strip()
        if not sel:
            return
        try:
            loc = self._page.locator(sel)
            if loc.count() == 0:
                if not getattr(self, "_warned_user_msg", False):
                    self._warned_user_msg = True
                    self._log("warn",
                              "找不到使用者訊息節點（user_message=%s），"
                              "無法確認前端送出的內容是否完整" % sel)
                return
            sent = loc.last.inner_text()
        except Exception as e:                                # noqa: BLE001
            self._log("warn", "讀不到已送出的訊息：%s" % e)
            return
        if not input_matches(prompt, sent):
            self._log("warn",
                      "**前端送出的內容與輸入框不同**：寫進去 %d 字，"
                      "送出的只有 %d 字。輸入框那關已經驗過，所以問題出在"
                      "送出這一步（多半是前端截斷）—— 調低 max_prompt_chars。"
                      % (len(prompt), len(sent)))

    def _read_last(self) -> str:
        """最後一則回覆的純文字。讀不到就回空字串，不要讓輪詢因此中斷。"""
        try:
            return self._page.locator(self.cfg.last_response).last.inner_text()
        except Exception:                                     # noqa: BLE001
            return ""

    def _wait_stable(self, deadline: float, tag: str = "") -> str:
        """等待回覆生成完畢。**兩個條件同時成立才算完成。**

        1. 停止生成鈕消失 —— 最可靠的訊號，有它就代表還在生成。
        2. 回覆文字連續 N 次不變 —— 鈕消失的瞬間，最後一段串流可能還在渲染。

        缺一不可。只靠文字穩定的話，模型在開始輸出前的思考期間文字同樣
        「連續不變」，於是還沒開始講話就被判定講完了 —— 實測換成 Opus 之後
        思考時間變長，回傳的只有「Reasoning... Let me identify...」那幾行，
        真正的 JSON 根本還沒生成。Flash 幾乎立刻串流，所以從未暴露這個問題。
        """
        stable = 0
        last = ""
        seen_stop = False

        while time.time() < deadline:
            self._page.wait_for_timeout(self.cfg.poll_interval_ms)
            # 用 count() 而非 is_visible()：停止鈕在生成結束後是從 DOM 移除的，
            # 對已消失的元素呼叫 is_visible() 會拋例外而不是回 False。
            generating = False
            if self.cfg.stop_button:
                try:
                    generating = self._page.locator(self.cfg.stop_button).count() > 0
                except Exception:                             # noqa: BLE001
                    generating = False

            if generating:
                seen_stop = True
                stable = 0
                last = self._read_last()
                continue

            text = self._read_last()

            # 文字還是空的就不要開始倒數 —— 空白狀態也是「連續不變」
            if not text.strip():
                stable = 0
                continue

            if text == last:
                stable += 1
                if stable >= self.cfg.stable_polls:
                    break
            else:
                stable = 0
                last = text
        else:
            raise TimeoutError("等待回覆穩定逾時（%d 秒）" % self.cfg.response_timeout_sec)

        if self.cfg.stop_button and not seen_stop:
            # 從頭到尾沒看到停止鈕，代表 selector 失效或前端改版。
            # 完成判定退化成只靠文字穩定，可靠度下降，必須讓使用者知道。
            self._log("warn", "%s：未偵測到停止生成鈕，完成判定僅依文字穩定，"
                              "長回覆可能被截斷（請檢查 stop_button selector）"
                      % (tag or "回覆"))
        return last

    # -- 收尾 ------------------------------------------------------------
    # 這裡曾經有 _find_model_button / _select_model / _ensure_model 三個函式，
    # 用來把 t-Genie 切到指定的模型。2026-09-02 使用者實測後整組移除，
    # 理由與判準寫在類別 docstring 的「不做模型選擇」。
    # **不要因為「加回來很簡單」就加回來** —— 它的成本不在程式，
    # 在於每次呼叫都要在使用者眼前開一次模型選單。

    # ------------------------------------------------------------------
    # 對話清理
    # ------------------------------------------------------------------
    def _ensure_sidebar(self) -> bool:
        """確保側欄是展開的。回傳是否成功。

        t-Genie 預設收合側欄，收合時對話列根本不在 DOM 裡 ——
        先前所有的定位嘗試都掛在這一點上，症狀是「selector 全部命中 0 個」
        但看不出原因。

        那顆按鈕是**切換**不是展開，不能盲點：本來就展開的話會被關掉。
        所以先看對話列在不在，不在才點。
        """
        if not self.cfg.sidebar_toggle_button:
            return False
        try:
            if self._page.locator(self.cfg.conversation_title).count() > 0:
                return True                               # 已經展開
            btn = self._page.locator(self.cfg.sidebar_toggle_button).filter(visible=True)
            if btn.count() == 0:
                return False
            btn.first.click(timeout=3000)
            self._page.wait_for_timeout(700)              # 側欄有展開動畫
            return self._page.locator(self.cfg.conversation_title).count() > 0
        except Exception as e:                            # noqa: BLE001
            self._log("warn", "展開側欄失敗：%s" % e)
            return False

    def _marked_rows(self):
        """側欄中標題**開頭為**本工具標記的對話列。

        用 XPath 的 starts-with 而不是 Playwright 的 has_text（子字串比對）：
        刪除不可逆，使用者自己的對話若剛好在中間提到這個字串就會被誤刪。
        我們送出的提示詞第一行一定是標記，所以「開頭」是精準且安全的條件。

        從標題元素往上找最近的 group 容器 —— 那才是整列，hover 事件掛在它身上。
        不要用 Tailwind 的排版類別（flex flex-col）定位：整頁有幾十個符合，
        而且巢狀父層也都「包含」標記文字。
        """
        marker = (self.cfg.conversation_marker or "").replace("'", "")
        if not marker:
            return self._page.locator("xpath=//nonexistent")
        xpath = ("//div[starts-with(@data-tooltip-id,'conversation-name')"
                 " and starts-with(normalize-space(.), '%s')]"
                 "/ancestor::div[contains(@class,'group')][1]" % marker)
        return self._page.locator("xpath=" + xpath)

    def _delete_one(self, row, remaining_before: int = 10 ** 9) -> None:
        """刪除單一對話列。**全程用滑鼠座標，不要用 locator.click()。**

        這是實測出來的唯一可行方式：⋮ 與確認鍵都是 hover 才渲染的，
        而 page.evaluate 掃描 DOM、或 Playwright 的 locator.click()
        （它會先做 actionability 檢查）都會讓滑鼠離開該列，按鈕當場消失。
        用 page.mouse.move / click 直接操作座標則不會破壞 hover 狀態。

        流程：hover 行 -> 點 ⋮ -> 點選單裡的 Delete -> 點行內的 ✓ 確認。
        ✓ 在左、✗ 在右，兩顆都很小，位置由 confirm_dx_from_right 決定。

        **每一步都要確認前一步真的成功。** 全程盲點的話，失敗只會表現成
        「已刪除 0 個」而沒有任何線索（2026-09-02 公司實測就是這樣：
        探測數字全對，但一個都沒刪掉）。所以每一步結束時記一行 trace，
        失敗時整串交給呼叫端印出來。
        """
        cfg = self.cfg
        page = self._page
        trace = self._del_trace = []
        if not getattr(self, "_debug_stamp", ""):
            self._debug_stamp = time.strftime("%Y%m%d_%H%M%S")
        row_box = row.bounding_box()
        title_box = row.locator(cfg.conversation_title).first.bounding_box()
        if not row_box or not title_box:
            raise RuntimeError("對話列不可見")

        cy = row_box["y"] + row_box["height"] / 2
        right = row_box["x"] + row_box["width"]
        trace.append("列 x=%d y=%d %dx%d"
                     % (row_box["x"], row_box["y"], row_box["width"], row_box["height"]))

        page.mouse.move(title_box["x"] + title_box["width"] / 2, cy)
        page.wait_for_timeout(700)
        trace.append("hover 後截圖：%s" % (self._shoot("1_hover") or "（存不下來）"))

        # --- ⋮ 的位置：先量再點 --------------------------------------------
        #
        # **不要用 `right - menu_dx_from_right`。** 2026-09-02 公司實測的
        # 現場數字說明了為什麼：同一列的 bounding_box 在兩次呼叫之間回報
        # 寬度 287 與 295（側欄捲軸出現／消失），於是 `right - 14` 一次算出
        # 285、一次算出 293；而 ⋮ 這顆按鈕的實際範圍是 x=261..289。
        # **293 落在按鈕外面 4px 的空白處** —— 點下去畫面毫無反應，
        # 症狀就是「探測數字全對，卻一個都沒刪掉」。
        #
        # 列內的小圖示是量得到的（實測 26x20 與 28x28，⋮ 在最右邊），
        # 而 `bounding_box()` 不會移動滑鼠，hover 保得住。
        before = self._row_hotspots(row, cy)
        if before:
            dot_x = before[-1]                        # 最右邊那一顆就是 ⋮
            trace.append("量到 %d 顆小圖示（dx=%s），⋮ 取最右邊 x=%d"
                         % (len(before), [int(right - x) for x in before], dot_x))
        else:
            dot_x = right - cfg.menu_dx_from_right
            trace.append("量不到小圖示，退回 menu_dx_from_right=%d -> x=%d"
                         % (cfg.menu_dx_from_right, dot_x))

        page.mouse.click(dot_x, cy)
        page.wait_for_timeout(800)
        trace.append("點 ⋮ 後截圖：%s" % (self._shoot("2_menu") or "（存不下來）"))
        menu = page.locator(cfg.delete_menu)
        n_menu = menu.count()
        n_text = page.locator(cfg.delete_menu_item_text).count()
        trace.append("點 ⋮ 於 x=%d y=%d -> %s 命中 %d，畫面上的 Delete 命中 %d"
                     % (dot_x, cy, cfg.delete_menu, n_menu, n_text))
        if n_menu == 0 and n_text == 0 and before:
            # 量出來的落點也沒點開選單：把固定位移再試一次（可能是我們挑錯
            # 了那一顆圖示）。這一步仍然只點在同一列上，不會落到別列。
            alt = right - cfg.menu_dx_from_right
            if abs(alt - dot_x) > 4:
                trace.append("量出來的落點沒開選單，改試固定位移 x=%d" % alt)
                page.mouse.click(alt, cy)
                page.wait_for_timeout(800)
                dot_x = alt
                n_menu = menu.count()
                n_text = page.locator(cfg.delete_menu_item_text).count()
                trace.append("第二次嘗試 -> 選單 %d，Delete %d" % (n_menu, n_text))

        if n_menu == 0 and n_text == 0:
            # 兩種都找不到就代表 ⋮ 根本沒點中。這時候**絕對不能往下盲點**：
            # 下一步的落點會掉到別的地方，而刪除不可逆。
            raise RuntimeError(
                "點了 ⋮ 之後選單與 Delete 都不存在，代表 ⋮ 沒被點中。"
                "請調整 menu_dx_from_right（目前 %d）。" % cfg.menu_dx_from_right)

        if n_menu and menu.first.is_visible(timeout=1000):
            mb = menu.first.bounding_box()
            page.mouse.click(mb["x"] + mb["width"] / 2,
                             mb["y"] + mb["height"] * cfg.delete_menu_item_ratio)
        else:
            # 選單偶爾不渲染成 div.z-20.w-40（8/28 實測），所以要有備援。
            #
            # **但備援不能盲點。** 選單沒出現有兩種可能：渲染成別的 class
            # （往下點得到 Delete），或前一步點 ⋮ 根本沒點中（往下點會落在
            # 下一列對話上）。程式分不出是哪一種，而下一步的確認鍵也是盲點的
            # —— 兩個盲點串起來就可能刪掉使用者自己的對話，且不可逆。
            #
            # 所以先確認畫面上真的存在一個 Delete 元素，確認不了就放棄這一列。
            # 少刪幾個對話的代價，遠小於刪錯一個。
            if n_text == 0:
                raise RuntimeError(
                    "刪除選單沒有出現，且畫面上找不到 Delete 項目；"
                    "為避免誤刪，略過這一列。請跑 --cleanup 看 DOM 探測結果。")
            trace.append("選單定位不到，改用備援落點 dx=%d dy=%d"
                         % (cfg.delete_menu_fallback_dx, cfg.delete_menu_fallback_dy))
            page.mouse.click(dot_x + cfg.delete_menu_fallback_dx,
                             cy + cfg.delete_menu_fallback_dy)
        page.wait_for_timeout(800)

        # **點完 Delete 一定要確認選單真的關掉了才准按確認鍵。**
        # 選單還開著代表 Delete 沒被點中，這時候往 x=right-62 盲點，
        # 落點會在選單或下一列對話上 —— 而那一步不可逆。
        # 這道守門是「數字全對卻一個都沒刪掉」時唯一分辨得出原因的地方。
        still = page.locator(cfg.delete_menu_item_text).count()
        trace.append("點 Delete 之後畫面上的 Delete 還剩 %d 個" % still)
        if still and still >= n_text:
            raise RuntimeError(
                "點了 Delete 但選單沒有關掉（仍命中 %d 個），代表沒點中。"
                "為避免下一步的確認鍵落到別的地方，停在這裡。"
                "請調整 delete_menu_item_ratio（目前 %s）或備援落點。"
                % (still, cfg.delete_menu_item_ratio))

        # --- 確認鍵：先量，量不到才用設定裡的固定位移 ---------------------
        #
        # 舊版一律盲點 `right - confirm_dx_from_right`（62px）。那個數字是
        # 2026-08 在某一次的視窗寬度下量出來的，**只要側欄寬度、縮放或前端
        # 改版動一點，它就會落在空白處** —— 而畫面上什麼都不會發生，
        # 於是症狀就是「數字全對卻一個都沒刪掉」（2026-09-02 實測）。
        #
        # 這裡改成：滑鼠留在列上（hover 不能斷），用 bounding_box() 量出列內
        # 真正可點的小圖示 —— 它不會移動滑鼠，所以不像 locator.click() 那樣
        # 會把 hover 弄掉。✓ 在左、✗ 在右，取**最左邊**那一個。
        # 量不到就退回固定位移，行為與舊版相同。
        page.mouse.move(dot_x, cy)
        page.wait_for_timeout(250)
        trace.append("點 Delete 後截圖（確認鍵應該在這張圖裡）：%s"
                     % (self._shoot("3_confirm") or "（存不下來）"))

        # **✓ ✗ 是「就地換掉」原本那兩顆圖示，不是額外冒出來的。**
        #
        # 上一版猜錯了方向：它去找「新出現的位置」，而實測（2026-09-02）
        # 點完 Delete 之後圖示數量不變、位置只挪了 2–3px：
        #
        #     點 Delete 前 x=[245, 248, 275, 275]
        #     之後         x=[247, 250, 273, 276]
        #
        # 於是「新出現」是空的，退路又取了整列最左邊那顆裝飾圖示（x=34），
        # 結果確認鍵點在標題上。現在 `pick_hotspots()` 只看右端並把
        # button 與它內部的 svg 合成一顆，右端就穩定是**兩顆**：✓ 在左、✗ 在右。
        after = self._row_hotspots(row, cy)
        trace.append("點 Delete 前 x=%s，之後 x=%s"
                     % ([int(x) for x in before], [int(x) for x in after]))

        if len(after) >= 2:
            cands = [after[0], after[-1]]             # ✓ 在左、✗ 在右
            trace.append("右端量到 %d 顆，✓ 取最左邊 x=%d（另一顆 x=%d 當備援）"
                         % (len(after), cands[0], cands[1]))
        else:
            cands = [right - cfg.confirm_dx_from_right]
            trace.append("右端量不到兩顆圖示，退回 confirm_dx_from_right=%d -> x=%d"
                         % (cfg.confirm_dx_from_right, cands[0]))

        # 兩顆都在同一個確認元件上（一個是確認、一個是取消），所以第一顆
        # 沒生效時試第二顆是安全的 —— 最壞的情況只是取消掉這次刪除。
        # 不會有第三次，也不會點到這一列以外的任何地方。
        for i, confirm_x in enumerate(cands):
            trace.append("點確認鍵於 x=%d y=%d（第 %d 次）" % (confirm_x, cy, i + 1))
            page.mouse.click(confirm_x, cy)
            page.wait_for_timeout(900)
            if self._marked_rows().count() < remaining_before:
                trace.append("數量已減少，這一列刪掉了")
                break
            if i + 1 < len(cands):
                trace.append("數量沒有減少，改試另一顆")
                page.mouse.move(dot_x, cy)
                page.wait_for_timeout(250)

    def _row_hotspots(self, row, cy: float):
        """列內「可點的小圖示」的中心 x，由左到右。

        `bounding_box()` 不會移動滑鼠，所以 hover 狀態保得住 ——
        會弄掉 hover 的是 `page.evaluate` 與 `locator.click()`（§5.5）。
        """
        boxes = []
        try:
            box = row.bounding_box()
            els = row.locator("button, svg, [role='button']")
            for i in range(min(els.count(), 20)):
                b = els.nth(i).bounding_box()
                if b:
                    boxes.append(b)
        except Exception:                                 # noqa: BLE001
            return []
        return pick_hotspots(boxes, cy,
                             row_x=box["x"] if box else None,
                             row_w=box["width"] if box else None)

    def _shoot(self, tag: str) -> str:
        """存一張整頁截圖到 `cleanup_debug/<ts>/`（產出資料夾裡），回傳路徑。

        **這是刪除失敗時最有價值的一件事。** 座標偏移是網站與視窗尺寸的
        函數，開發機連不到 t-Genie，靠文字描述來回猜要好幾趟；
        一張圖直接看得出 ⋮ 與 ✓ 在哪裡，一次就能定案。
        """
        try:
            # 截圖是要給人看的（刪不掉時程式會直接打開那個資料夾），
            # 所以跟產出放在一起，不要埋進個人目錄。
            from core.project import debug_dir
            base = debug_dir(self._debug_stamp)
            path = os.path.join(base, "%s.png" % tag)
            self._page.screenshot(path=path)
            return path
        except Exception:                                 # noqa: BLE001
            return ""

    def _delete_diagnosis(self, row) -> str:
        """刪除失敗時，把「下一次該改哪個數字」直接算給使用者看。

        只在**已經放棄這一列之後**才呼叫：掃描 DOM 會破壞 hover 狀態
        （§5.5），在成功路徑上做會把 ⋮ 弄不見。這裡已經失敗了，無所謂。

        印的是列內每一個可點元件的實際位置，換算成「距離行右緣多少 px」——
        那正好就是 `menu_dx_from_right` / `confirm_dx_from_right` 要填的值。
        使用者只要把這幾行貼回來，我們就能給出正確的設定，不必再猜。
        """
        out = ["--- 刪除步驟 trace ---"]
        out += ["  " + t for t in getattr(self, "_del_trace", []) or ["（沒有）"]]
        out.append("--- 右端動作鈕（過濾＋合併之後，程式實際會點的） ---")
        try:
            b0 = row.bounding_box()
            if b0:
                cy0 = b0["y"] + b0["height"] / 2
                r0 = b0["x"] + b0["width"]
                spots = self._row_hotspots(row, cy0)
                out.append("  x=%s（dx=%s）"
                           % ([int(x) for x in spots], [int(r0 - x) for x in spots]))
                out.append("  ⋮ = 最右邊那一顆，確認鍵 ✓ = 最左邊那一顆")
        except Exception as e:                            # noqa: BLE001
            out.append("  取得失敗：%s" % e)
        out.append("--- 列內所有可點元件（未過濾，dx = 距離行右緣） ---")
        try:
            box = row.bounding_box()
            right = box["x"] + box["width"] if box else 0
            els = row.locator("button, svg, [role='button'], [role='menuitem']")
            n = min(els.count(), 14)
            if not n:
                out.append("  找不到任何可點元件 —— hover 狀態可能已經掉了")
            for i in range(n):
                b = els.nth(i).bounding_box()
                if not b or b["width"] <= 0:
                    continue
                cx = b["x"] + b["width"] / 2
                txt = ""
                try:
                    txt = (els.nth(i).inner_text(timeout=300) or "").strip()[:16]
                except Exception:                         # noqa: BLE001
                    pass
                out.append("  dx=%-5d 大小 %dx%d %s"
                           % (right - cx, b["width"], b["height"], txt))
        except Exception as e:                            # noqa: BLE001
            out.append("  掃描失敗：%s" % e)
        out.append("目前設定：menu_dx_from_right=%d，confirm_dx_from_right=%d"
                   % (self.cfg.menu_dx_from_right, self.cfg.confirm_dx_from_right))
        shot = self._shoot("4_failed")
        if shot:
            out.append("--- 截圖 ---")
            out.append("  " + os.path.dirname(shot))
            out.append("  裡面有 hover / 點 ⋮ / 點 Delete / 失敗當下四張圖。")
            out.append("  **把那個資料夾裡的圖附上，比任何文字描述都有用** ——")
            out.append("  座標偏移是網站與視窗尺寸的函數，看圖一次就能定案。")
        out.append("把上面幾行貼回來就能校正這兩個數字（在 tgenie_profile.json）。")
        return "\n".join(out)

    def cleanup_conversations(self, force: bool = False) -> int:
        """刪除本次執行建立的對話。

        只刪標題含 conversation_marker 的對話，使用者自己的對話不受影響。
        **每刪一次都驗證數量真的減少**，沒減少就停 —— 否則 selector 失準時
        會對著同一列無限點擊。刪除不可逆，寧可少刪也不要亂點。

        清理放在 pipeline 全部結束後：中途失敗時還能直接回 t-Genie 看 AI 回了什麼。
        """
        cfg = self.cfg
        if not (force or cfg.auto_delete_conversations):
            return 0
        if not cfg.conversation_marker:
            return 0
        if not self._ensure_sidebar():
            self._log("warn", "側欄未展開，無法清理對話")
            return 0

        self._page.wait_for_timeout(500)
        total = self._marked_rows().count()
        if not total:
            self._log("info", "沒有需要清理的對話")
            return 0
        self._log("info", "找到 %d 個由本工具建立的對話" % total)

        done = 0
        # 每一輪都重新查詢：刪掉一列之後整個側欄會重排，舊的 locator handle
        # 會指向錯的元素。上限 total + 5 是防呆，避免 selector 失準時無限點擊。
        for _ in range(total + 5):
            rows = self._marked_rows()
            remaining = rows.count()
            if remaining == 0:
                break

            row = rows.first
            # 再確認一次標題真的以標記開頭。XPath 已經限定過，這裡是第二道保險：
            # 刪除不可逆，寧可少刪也不要刪錯。
            title = ""
            try:
                title = row.locator(self.cfg.conversation_title).first.inner_text(
                    timeout=2000).strip()
            except Exception:                             # noqa: BLE001
                pass
            if title and not title.startswith(self.cfg.conversation_marker):
                self._log("warn", "標題不以標記開頭，停止清理：%s" % title[:40])
                break

            try:
                # 把「刪之前有幾列」帶進去：確認鍵有兩顆（✓ 與 ✗），
                # 第一顆沒生效時要能當場判斷並改試另一顆。
                self._delete_one(row, remaining)
            except Exception as e:                        # noqa: BLE001
                self._log("warn", "刪除失敗，停止清理：%s" % e)
                self._log("warn", self._delete_diagnosis(row))
                break

            after = self._marked_rows().count()
            if after >= remaining:                        # 沒減少就是沒刪成功
                # 三步都「看起來成功」卻沒少一列，剩下的可能性只有
                # 「確認鍵的位置不對」。把落點與列內元件的實際幾何印出來，
                # 使用者跑一次就能給我們正確的 confirm_dx_from_right。
                self._log("warn", "刪除後數量未減少（%d），停止清理" % after)
                self._log("warn", self._delete_diagnosis(row))
                break
            done += remaining - after
        if done:
            self._log("info", "已清除 %d 個對話" % done)
        return done

    def probe_cleanup(self) -> str:
        """只檢查會命中什麼，不實際刪除。

        這是唯一會不可逆刪除使用者資料的功能，
        在確認「只會動到本程式建立的對話」之前絕對不要啟用。
        """
        cfg = self.cfg
        out = ["對話標記：%s" % (cfg.conversation_marker or "(未設定)")]
        out.append("側欄展開：%s" % ("是" if self._ensure_sidebar() else "否（以下都會是 0）"))
        try:
            total = self._page.locator(cfg.conversation_title).count()
            marked = self._page.locator(cfg.conversation_title).filter(
                has_text=cfg.conversation_marker).count()
            rows = self._marked_rows().count()
            out.append("側欄對話總數：%d" % total)
            out.append("標題含標記者：%d" % marked)
            out.append("可定位的列數：%d  <- 只有這些會被刪除" % rows)
            if rows:
                box = self._marked_rows().first.bounding_box()
                if box:
                    out.append("第一列：x=%d y=%d %dx%d"
                               % (box["x"], box["y"], box["width"], box["height"]))
                    out.append("  ⋮ 預估 x=%d，確認鍵 x=%d"
                               % (box["x"] + box["width"] - cfg.menu_dx_from_right,
                                  box["x"] + box["width"] - cfg.confirm_dx_from_right))
        except Exception as e:                            # noqa: BLE001
            out.append("定位失敗：%s" % e)
        out.append("")
        out.append("標題含標記 > 0 但可定位列數 = 0 -> 行容器的 class 要調整")
        out.append("兩者相等就可以啟用 auto_delete_conversations")
        return "\n".join(out)

    def probe_dom(self) -> str:
        """側欄 DOM 快照。清理失敗時第一個該看的東西。"""
        out = []
        try:
            out.append("側欄展開：%s" % ("是" if self._ensure_sidebar() else "否"))
            page = self._page
            out.append("對話總數：%d" % page.locator(self.cfg.conversation_title).count())
            rows = self._marked_rows()
            out.append("標題以「%s」開頭：%d"
                       % (self.cfg.conversation_marker, rows.count()))
            for i in range(min(rows.count(), 5)):
                try:
                    t = rows.nth(i).locator(self.cfg.conversation_title).first.inner_text(
                        timeout=1500).strip()[:60]
                    b = rows.nth(i).bounding_box()
                    out.append("  [%d] %s  @ x=%d y=%d %dx%d"
                               % (i, t, b["x"], b["y"], b["width"], b["height"]))
                except Exception:                         # noqa: BLE001
                    out.append("  [%d] (讀取失敗)" % i)
        except Exception as e:                            # noqa: BLE001
            out.append("探測失敗：%s" % e)
        return "\n".join(out)

    def probe_buttons(self) -> str:
        """hover 第一列前後的按鈕差異。⋮ 只在 hover 後才渲染，
        這支就是用來確認它到底有沒有出現、出現在哪。"""
        out = []
        try:
            rows = self._marked_rows()
            if rows.count() == 0:
                return "沒有符合的對話列，無法探測"
            row = rows.first
            box = row.bounding_box()
            out.append("hover 前按鈕數：%d" % row.locator("button").count())
            cy = box["y"] + box["height"] / 2
            self._page.mouse.move(box["x"] + box["width"] / 2, cy)
            self._page.wait_for_timeout(700)
            btns = row.locator("button")
            out.append("hover 後按鈕數：%d" % btns.count())
            right = box["x"] + box["width"]
            for i in range(btns.count()):
                try:
                    b = btns.nth(i).bounding_box()
                    if b:
                        cx = b["x"] + b["width"] / 2
                        out.append("  btn[%d] x=%d..%d y=%d %dx%d  中心 x=%d（dx=%d）"
                                   % (i, b["x"], b["x"] + b["width"], b["y"],
                                      b["width"], b["height"], cx, right - cx))
                except Exception:                         # noqa: BLE001
                    continue
            spots = self._row_hotspots(row, cy)
            out.append("量到的小圖示中心 x=%s（dx=%s）"
                       % ([int(x) for x in spots], [int(right - x) for x in spots]))
            out.append("實際會點的 ⋮：x=%d（取最右邊那一顆）"
                       % (spots[-1] if spots else right - self.cfg.menu_dx_from_right))
            est = right - self.cfg.menu_dx_from_right
            out.append("舊版的固定落點：x=%d（行右緣內縮 %d）—— 兩者差 %d px"
                       % (est, self.cfg.menu_dx_from_right,
                          int(abs(est - (spots[-1] if spots else est)))))
            # 同一列的 bounding_box 在兩次呼叫之間會變（捲軸出現／消失），
            # 所以把兩次都印出來 —— 差很多就代表固定位移一定不可靠。
            box2 = row.bounding_box()
            if box2 and int(box2["width"]) != int(box["width"]):
                out.append("**注意：同一列量到兩個寬度 %d / %d** —— "
                           "固定位移在這種情況下必然會飄"
                           % (box["width"], box2["width"]))
        except Exception as e:                            # noqa: BLE001
            out.append("探測失敗：%s" % e)
        return "\n".join(out)

    def close(self) -> None:
        for obj, name in ((self._context, "context"), (self._browser, "browser"),
                          (self._pw, "playwright")):
            if obj is None:
                continue
            try:
                obj.stop() if name == "playwright" else obj.close()
            except Exception:                                 # noqa: BLE001
                pass
        self._pw = self._browser = self._context = self._page = None

    def probe_input(self) -> str:
        """輸入框的體質探測。**在送出任何東西之前跑，成本是零。**

        2026-09-23 公司實測：提示詞落盤的內容完全正確，送進 t-Genie 的卻只有
        一個 `[`。那一趟因此白跑，而且看不出原因 —— 畫面、log、runs/ 全都
        正常，只有模型回「你的訊息好像是空的」。這一段把「輸入框到底是什麼
        東西、哪一種寫法寫得進去」直接印出來，下一次進公司就不必再猜。

        結論放在 ``self._input_ok``：至少一種寫法可用，而且長度階梯沒有斷點。
        階梯只用 fill 量，所以「fill 不行但 insert_text 可以」會偏保守地判失敗 ——
        這裡寧可多叫一次，也不要讓使用者看到「測試成功」再白跑二十分鐘。
        「開頭沒有 `[`」那一行是對照組，不計入結論。
        """
        self._input_ok = False
        writer_ok = False
        ladder_ok = True
        out = ["--- 輸入框體質 ---"]
        try:
            box = self._page.locator(self.cfg.input_box).first
            info = box.evaluate(
                """el => ({tag: el.tagName, editable: el.isContentEditable,
                           maxlen: el.maxLength, ro: el.readOnly === true,
                           name: el.getAttribute('name') || ''})""")
            out.append("元素：%s  contentEditable=%s  maxlength=%s  readonly=%s  name=%s"
                       % (info.get("tag"), info.get("editable"),
                          info.get("maxlen"), info.get("ro"), info.get("name")))
            if info.get("tag") != "TEXTAREA":
                out.append("  ↑ 不是 textarea。fill() 對 rich text 編輯器常常只寫進一部分，"
                           "下面的寫法測試會告訴你哪一種可用。")
            if 0 < int(info.get("maxlen") or -1) < self.cfg.max_prompt_chars:
                out.append("  ↑ **maxlength 比 max_prompt_chars 小**，提示詞會被前端截斷。")
        except Exception as e:                                # noqa: BLE001
            return "\n".join(out + ["[NG] 讀不到輸入框：%s" % e])

        sample = "\n".join(["[URD Studio] probe",
                            '第二行 {"k": "v"} 含大括號與中文',
                            "第三行 ]"])
        for name, writer in (("fill", self._write_fill),
                             ("insert_text", self._write_insert_text),
                             ("js", self._write_js)):
            try:
                writer(box, sample)
                self._page.wait_for_timeout(150)
                got = self._read_input(box)
                mark = "OK" if input_matches(sample, got) else "NG"
                writer_ok = writer_ok or mark == "OK"
                out.append("[%s] %-11s 寫進 %d / %d 字　開頭：%r"
                           % (mark, name, len(got), len(sample), got[:40]))
            except Exception as e:                            # noqa: BLE001
                out.append("[NG] %-11s 拋出 %s" % (name, e))
        # **長度階梯。** 2026-09-23 公司實測：47 個字的樣本四種寫法全過，
        # 但真正的 p0_terms 提示詞是幾千字（逐字稿 chunk 就 3500 字），
        # 送進去卻只剩一個 `[`。所以斷點跟長度或內容有關，而那是量得出來的
        # —— 一次探測幾秒鐘，總比再跑一趟二十分鐘的 pipeline 便宜。
        out.append("--- 長度階梯（找出從哪個長度開始寫不進去）---")
        unit = ('第 %02d 行：停留時間不足時不允許提名，例外走 DD 簽核。'
                '{"level": "62.T", "duration": 6} [備註] <<<URD_JSON>>>')
        for size in (500, 2000, 3500, 6000, 10000, self.cfg.max_prompt_chars):
            if size > self.cfg.max_prompt_chars:
                continue
            body = []
            while sum(len(x) for x in body) < size:
                body.append(unit % (len(body) + 1))
            long_text = "[URD Studio] probe\n" + "\n".join(body)[:size]
            try:
                self._write_fill(box, long_text)
                self._page.wait_for_timeout(200)
                got = self._read_input(box)
                okk = input_matches(long_text, got)
                out.append("[%s] %6d 字　實際寫進 %d 字" %
                           ("OK" if okk else "NG", len(long_text), len(got)))
                if not okk:
                    ladder_ok = False
                    out.append("  ↑ **斷點在這裡。** 上一行的長度是可用的上限；"
                               "把 config/tgenie_profile.json 的 max_prompt_chars "
                               "調到那個值以下，pipeline 就會自動切更小的 chunk。")
                    break
            except Exception as e:                            # noqa: BLE001
                out.append("[NG] %6d 字　拋出 %s" % (size, e))
                ladder_ok = False
                break

        # **A/B：第一個字元是不是 `[` 有差嗎？** 2026-09-23 送進去的正好只有
        # 一個 `[`，而那是對話標記的開頭。若換掉開頭就寫得進去，那答案就定了
        # ——把 conversation_marker 改成不以 `[` 開頭即可，不必改程式。
        plain = sample.replace("[URD Studio] probe", "URD Studio probe", 1)
        try:
            self._write_fill(box, plain)
            self._page.wait_for_timeout(150)
            got = self._read_input(box)
            out.append("[%s] %-11s 寫進 %d / %d 字（同一段但開頭沒有 `[`）"
                       % ("OK" if input_matches(plain, got) else "NG",
                          "fill 無括號", len(got), len(plain)))
        except Exception as e:                                # noqa: BLE001
            out.append("[NG] fill 無括號  拋出 %s" % e)

        try:                                                  # 不要把探測內容留在框裡
            self._write_fill(box, "")
        except Exception:                                     # noqa: BLE001
            pass
        self._input_ok = writer_ok and ladder_ok
        return "\n".join(out)

    # -- 自我檢測 --------------------------------------------------------
    def self_test(self) -> tuple[bool, str]:
        """連線自我檢測：逐項回報，方便前端改版時定位是哪一個 selector 失效。

        **順序很重要**：先送一則訊息再檢查 selector。反過來的話畫面上還沒有
        任何回覆，回覆節點的 selector 必然命中 0 個，看起來像壞掉但其實是好的
        —— 先前就是這樣誤報了一次。

        清理與 DOM 探測必須在這個函式裡做完，不能等 main.py 呼叫：
        finally 會先把瀏覽器關掉，那時候任何 locator 都查不到東西。

        **回傳的 ok 就是使用者看到的「測試成功／失敗」**（ui/w_diagnostic）。
        只算會讓分析跑不動的項目：登入、停止鈕、提示詞寫不寫得進去、往返、
        三個 selector。對話清理與 DOM 探測是給開發者看的，壞了不影響分析，不計入。
        2026-11-04 以前這個值永遠是 False（初值 False，往返那行又要求 `ok is not
        False`），一直沒人發現，因為大家都在看每一行的 [OK]。
        """
        report: List[str] = []
        ok = False
        try:
            self.start()
            report.append("[OK] 開啟瀏覽器與登入")
            ok = True
            report.append("[--] 模型：由 t-Genie 網頁決定，本程式不去動它")
            # 設定的來源要印出來。個人覆寫檔在第一次執行時就被種下，
            # 之後改隨程式散佈的預設完全沒有效果 —— 而那是靜默的。
            report.append("--- 設定檔來源 ---")
            report.append(TGenieConfig.provenance())

            # --- 停止鈕語意探測。這一項要在送出任何東西之前做。---
            #
            # 完成判定用 count() > 0 代表「還在生成」，前提是生成結束後該元素
            # **從 DOM 移除**。若前端只是把它藏起來（display:none），count()
            # 永遠 > 0，每一次呼叫都會跑滿 response_timeout_sec 才 timeout，
            # 八到十次呼叫等於四十分鐘後才發現。現在頁面是閒置的，
            # 命中數必須是 0 —— 這是零成本且決定性的檢查。
            if self.cfg.stop_button:
                try:
                    idle_n = self._page.locator(self.cfg.stop_button).count()
                except Exception as e:                        # noqa: BLE001
                    report.append("[NG] 停止鈕 selector 失效：%s" % e)
                    ok = False
                    idle_n = 0
                if idle_n:
                    ok = False
                    report.append(
                        "[NG] 閒置時停止鈕仍命中 %d 個。代表它是被隱藏而非移除，"
                        "完成判定會永遠認為「還在生成」，每次呼叫都會跑滿 %d 秒。"
                        "請把 ai/tgenie.py 的 count() 改成 is_visible()，"
                        "或換一個生成結束後真的會消失的 selector。"
                        % (idle_n, self.cfg.response_timeout_sec))
                else:
                    report.append("[OK] 停止鈕語意正確（閒置時命中 0 個）")

            # --- 輸入框體質。送出之前先確認寫得進去（2026-09-23）---
            report.append(self.probe_input())
            if not self._input_ok:
                ok = False

            # --- 有界的往返測試 ---
            # ping 只是一句「回覆 OK」，正常幾秒內就結束。用完整的
            # response_timeout_sec（300 秒）等它，等於把「完成判定壞掉」
            # 這件事拖成五分鐘才知道。這裡縮短逾時，讓結論在半分鐘內出現。
            full_timeout = self.cfg.response_timeout_sec
            self.cfg.response_timeout_sec = min(full_timeout, self.cfg.ping_timeout_sec)
            try:
                reply = self.send("請只回覆 OK 兩個字，不要任何其他內容。", tag="ping")
                ok = "OK" in reply.upper() and ok
                report.append("[%s] 往返測試，回覆：%s"
                              % ("OK" if "OK" in reply.upper() else "NG", reply[:80]))
            except Exception as e:                            # noqa: BLE001
                ok = False
                reply = ""
                report.append(
                    "[NG] 往返測試在 %d 秒內沒有完成：%s\n"
                    "     一句「回覆 OK」不該花這麼久。最可能的原因是完成判定沒有"
                    "收斂 —— 先看上一行的停止鈕語意探測結果。"
                    % (self.cfg.ping_timeout_sec, e))
            finally:
                self.cfg.response_timeout_sec = full_timeout

            # 送完才檢查，此時畫面上至少有一則回覆
            for label, sel in (("輸入框", self.cfg.input_box),
                               ("回覆節點", self.cfg.assistant_message),
                               ("最後回覆", self.cfg.last_response)):
                if not sel:
                    report.append("[--] %s selector 未設定" % label)
                    continue
                try:
                    cnt = self._page.locator(sel).count()
                    # 命中 0 個就是壞的，不能因為沒丟例外就算通過
                    report.append("[%s] %s selector 命中 %d 個"
                                  % ("OK" if cnt else "NG", label, cnt))
                    if not cnt:
                        ok = False
                except Exception as e:                        # noqa: BLE001
                    report.append("[NG] %s selector 失效：%s" % (label, e))
                    ok = False

            if not self.cfg.stop_button:
                report.append("[--] 未設定停止生成鈕。完成判定只靠「文字連續不變」，"
                              "模型思考期間可能被誤判為完成而截斷回覆。")

            for title, fn in (("對話清理 selector 檢測", self.probe_cleanup),
                              ("側欄 DOM 探測", self.probe_dom),
                              ("按鈕探測（hover 前後差異）", self.probe_buttons)):
                report.append("")
                report.append("--- %s ---" % title)
                try:
                    report.append(fn())
                except Exception as e:                        # noqa: BLE001
                    report.append("探測失敗：%s" % e)
            return ok, "\n".join(report)
        except Exception as e:                                # noqa: BLE001
            report.append("[NG] %s" % e)
            return False, "\n".join(report)
        finally:
            self.close()
