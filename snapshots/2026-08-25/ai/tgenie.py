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
    last_response: str = ".assistant-message:last-of-type .prose"
    stop_button: str = ""                     # 停止生成鈕；留空則只靠文字穩定判定
    new_chat_button: str = ""                 # 留空則以重新導向 url 開新對話
    login_ready: str = 'textarea[name="chat-input-textarea"]'

    login_timeout_sec: int = 600
    response_timeout_sec: int = 300
    stable_polls: int = 3                     # 文字連續幾次不變視為完成
    poll_interval_ms: int = 800
    max_retries: int = 2
    retry_delay_sec: int = 3
    max_prompt_chars: int = 20000

    # --- 模型選擇 ---
    # 預設模型是 Flash 等級（輕量快速），適合問答但不適合長逐字稿 + 嚴格 JSON 契約
    # + 逐字精確引文這種吃能力的任務。找不到指定的模型時沿用預設，絕不中斷。
    preferred_model: str = ""
    model_button_keywords: tuple = ("gemini", "claude", "gpt", "model")
    model_button_max_width: int = 400          # 模型鈕比一般按鈕窄，用來排除誤判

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
    auto_delete_conversations: bool = False
    # 側欄預設收合，收合時對話列不在 DOM 裡，任何定位都會命中 0 個。
    # 那顆鈕是 <div class="sidebar-bt-lg">，不是 button，而且一直在 DOM 裡。
    sidebar_toggle_button: str = ".sidebar-bt-lg, .sidebar-bt-sm"

    @staticmethod
    def load(path: str = CONFIG_PATH) -> "TGenieConfig":
        cfg = TGenieConfig()
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                for k, v in data.items():
                    if hasattr(cfg, k):
                        setattr(cfg, k, v)
            except (OSError, ValueError) as e:
                raise ProviderError("讀取 %s 失敗：%s" % (path, e))
        return cfg

    def save(self, path: str = CONFIG_PATH):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.__dict__, f, ensure_ascii=False, indent=2)


class TGenieProvider(AIProvider):
    """Playwright sync API 必須在建立它的同一執行緒使用。

    engine 已保證整條 pipeline 在單一 worker thread 內執行（start / send / close
    都在 ``PipelineWorker.run()`` 裡），請勿把同一個 instance 跨執行緒共用。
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
                return self._send_once(prompt)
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

    def _send_once(self, prompt: str) -> str:
        page = self._page
        page.wait_for_selector(self.cfg.input_box, timeout=30000)
        before = page.locator(self.cfg.assistant_message).count()

        box = page.locator(self.cfg.input_box).first
        box.click()
        # fill() 一次寫入並觸發 input 事件；type() 對數千字的提示詞會慢到不可用，
        # 且換行會被前端當成送出。
        box.fill(prompt)
        page.wait_for_timeout(150)

        if self.cfg.send_button:
            page.locator(self.cfg.send_button).first.click()
        else:
            box.press("Enter")

        # 等待新的一則回覆節點出現
        deadline = time.time() + self.cfg.response_timeout_sec
        while time.time() < deadline:
            if page.locator(self.cfg.assistant_message).count() > before:
                break
            page.wait_for_timeout(self.cfg.poll_interval_ms)
        else:
            raise TimeoutError("等待回覆出現逾時")

        return self._wait_stable(deadline)

    def _wait_stable(self, deadline: float) -> str:
        """完成判定：停止生成鈕消失 且 回覆文字連續 N 次輪詢不變。"""
        page = self._page
        prev, stable = None, 0
        while time.time() < deadline:
            page.wait_for_timeout(self.cfg.poll_interval_ms)
            try:
                text = page.locator(self.cfg.last_response).last.inner_text()
            except Exception:                                 # noqa: BLE001
                continue
            generating = False
            if self.cfg.stop_button:
                try:
                    generating = page.locator(self.cfg.stop_button).first.is_visible(timeout=300)
                except Exception:                             # noqa: BLE001
                    generating = False
            if text == prev and not generating and text.strip():
                stable += 1
                if stable >= self.cfg.stable_polls:
                    return text
            else:
                stable = 0
                prev = text
        raise TimeoutError("等待回覆完成逾時（%d 秒）" % self.cfg.response_timeout_sec)

    # -- 收尾 ------------------------------------------------------------
    # ------------------------------------------------------------------
    # 模型選擇
    # ------------------------------------------------------------------
    def _find_model_button(self):
        """找出模型切換鈕。

        t-Genie 沒給它穩定的 id 或 data-*，只能靠特徵：
        文字含模型名（gemini / claude / gpt）且寬度明顯小於一般容器。
        模型清單用 locator 掃描是安全的 —— 不像側欄的 ⋮ 會因為掃描而消失。
        """
        btns = self._page.locator("button")
        for i in range(btns.count()):
            try:
                b = btns.nth(i)
                if not b.is_visible(timeout=500):
                    continue
                box = b.bounding_box()
                if not box or box["width"] >= self.cfg.model_button_max_width:
                    continue
                txt = b.inner_text().lower()
                if any(k in txt for k in self.cfg.model_button_keywords):
                    return b
            except Exception:                             # noqa: BLE001
                continue
        return None

    def _select_model(self) -> str:
        """切換到 preferred_model，回傳最終使用中的模型名稱。

        **找不到指定的模型時沿用預設，絕不中斷**：模型清單會隨時間變動，
        寫死名稱又沒有退路的話，哪天下架就整條 pipeline 掛掉。
        使用的模型會寫進 log 與 runs/，事後比較兩份報告時才知道差異來自哪裡。
        """
        btn = self._find_model_button()
        if btn is None:
            self._log("warn", "找不到模型切換鈕，沿用預設模型")
            return ""
        try:
            current = btn.inner_text().strip().splitlines()[0]
        except Exception:                                 # noqa: BLE001
            current = ""

        want = (self.cfg.preferred_model or "").strip()
        if not want or want.lower() in current.lower():
            return current

        page = self._page
        try:
            box = btn.bounding_box()
            page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            page.wait_for_timeout(1000)

            options = page.locator("button, div[role='option'], div[role='menuitem']")
            for i in range(options.count()):
                try:
                    opt = options.nth(i)
                    if not opt.is_visible(timeout=300):
                        continue
                    if want.lower() not in opt.inner_text().lower():
                        continue
                    ob = opt.bounding_box()
                    page.mouse.click(ob["x"] + ob["width"] / 2, ob["y"] + ob["height"] / 2)
                    page.wait_for_timeout(1000)
                    now = ""
                    nb = self._find_model_button()
                    if nb is not None:
                        now = nb.inner_text().strip().splitlines()[0]
                    self._log("info", "已切換模型：%s -> %s" % (current or "?", now or want))
                    return now or want
                except Exception:                         # noqa: BLE001
                    continue
            raise LookupError("清單中沒有「%s」" % want)
        except Exception as e:                            # noqa: BLE001
            self._log("warn", "無法切換到「%s」，沿用 %s：%s" % (want, current or "預設", e))
            try:
                page.keyboard.press("Escape")
            except Exception:                             # noqa: BLE001
                pass
            return current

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
        """側欄中標題含本工具標記的對話列。

        從標題元素往上找最近的 group 容器 —— 那才是整列，hover 事件掛在它身上。
        不要用 Tailwind 的排版類別（flex flex-col）定位：整頁有幾十個符合，
        而且巢狀父層也都「包含」標記文字。
        """
        cfg = self.cfg
        return self._page.locator(cfg.conversation_title).filter(
            has_text=cfg.conversation_marker).locator(
            "xpath=ancestor::%s[1]" % cfg.conversation_row.replace(
                "div[class*='group']", "div[contains(@class,'group')]"))

    def _delete_one(self, row) -> None:
        """刪除單一對話列。**全程用滑鼠座標，不要用 locator.click()。**

        這是實測出來的唯一可行方式：⋮ 與確認鍵都是 hover 才渲染的，
        而 page.evaluate 掃描 DOM、或 Playwright 的 locator.click()
        （它會先做 actionability 檢查）都會讓滑鼠離開該列，按鈕當場消失。
        用 page.mouse.move / click 直接操作座標則不會破壞 hover 狀態。

        流程：hover 行 -> 點 ⋮ -> 點選單裡的 Delete -> 點行內的 ✓ 確認。
        ✓ 在左、✗ 在右，兩顆都很小，位置由 confirm_dx_from_right 決定。
        """
        cfg = self.cfg
        page = self._page
        row_box = row.bounding_box()
        title_box = row.locator(cfg.conversation_title).first.bounding_box()
        if not row_box or not title_box:
            raise RuntimeError("對話列不可見")

        cy = row_box["y"] + row_box["height"] / 2
        right = row_box["x"] + row_box["width"]

        page.mouse.move(title_box["x"] + title_box["width"] / 2, cy)
        page.wait_for_timeout(700)

        page.mouse.click(right - cfg.menu_dx_from_right, cy)
        page.wait_for_timeout(800)

        menu = page.locator(cfg.delete_menu)
        if menu.count() and menu.first.is_visible(timeout=1000):
            mb = menu.first.bounding_box()
            page.mouse.click(mb["x"] + mb["width"] / 2,
                             mb["y"] + mb["height"] * cfg.delete_menu_item_ratio)
        else:
            raise RuntimeError("刪除選單沒有出現")
        page.wait_for_timeout(800)

        page.mouse.click(right - cfg.confirm_dx_from_right, cy)
        page.wait_for_timeout(800)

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

        done = 0
        remaining = self._marked_rows().count()
        if not remaining:
            self._log("info", "沒有需要清理的對話")
            return 0
        self._log("info", "找到 %d 個由本工具建立的對話" % remaining)

        while remaining:
            try:
                self._delete_one(self._marked_rows().first)
            except Exception as e:                        # noqa: BLE001
                self._log("warn", "刪除失敗，停止清理：%s" % e)
                break
            after = self._marked_rows().count()
            if after >= remaining:                        # 沒減少就是沒刪成功
                self._log("warn", "刪除後數量未減少（%d），停止清理" % after)
                break
            done += remaining - after
            remaining = after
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

    # -- 自我檢測 --------------------------------------------------------
    def self_test(self) -> tuple[bool, str]:
        """連線自我檢測：逐項回報，方便前端改版時定位是哪一個 selector 失效。"""
        report: List[str] = []
        try:
            self.start()
            report.append("[OK] 開啟瀏覽器與登入")
            for label, sel in (("輸入框", self.cfg.input_box),
                               ("回覆節點", self.cfg.assistant_message)):
                try:
                    n = self._page.locator(sel).count()
                    report.append("[OK] %s selector 命中（%d 個）" % (label, n))
                except Exception as e:                        # noqa: BLE001
                    report.append("[NG] %s selector 失效：%s" % (label, e))
            reply = self.send("請只回覆 OK 兩個字，不要任何其他內容。", tag="ping")
            ok = "OK" in reply.upper()
            report.append("[%s] 往返測試，回覆：%s" % ("OK" if ok else "NG", reply[:80]))
            return ok, "\n".join(report)
        except Exception as e:                                # noqa: BLE001
            report.append("[NG] %s" % e)
            return False, "\n".join(report)
        finally:
            self.close()
