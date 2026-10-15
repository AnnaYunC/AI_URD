"""MockProvider 用的假回應資料。

情境：HRDS 與招募團隊 PM 討論「海外廠 Offer 核准流程數位化」。
與 samples/sample_transcript.txt 對應，line_ref 都是真的，可在 Transcript 頁驗證追溯。
"""

TERMS = {
    "terms": [
        {"correct": "SFSF", "wrong": ["S F S F", "SF SF"], "confidence": "high",
         "reason": "上下文在談人資核心系統，為 SuccessFactors 的縮寫",
         "line_ref": "T1-0005", "quote": "職缺跟候選人資料本來就在 SFSF 裡面"},
        {"correct": "級距", "wrong": ["及距"], "confidence": "high",
         "reason": "談論薪資上下限區間，應為級距",
         "line_ref": "T1-0032", "quote": "主要看有沒有超出該職等的級距"},
    ]
}

FACTS = [
    # chunk 0
    {
        "pain_points": [
            {"text": "Offer 核准全程走 email，主管漏信或出差就整個卡住",
             "evidence": [{"line_ref": "T1-0012", "speaker": "陳專員", "quote": "核准信一發出去就沒下文，我要一直追"}]},
            {"text": "海外廠與 HQ 時差造成核准往返被拉長",
             "evidence": [{"line_ref": "T1-0019", "speaker": "陳專員", "quote": "ESMC 那邊回信我們已經下班了"}]},
        ],
        "as_is_steps": ["招募專員在 SFSF 建立候選人 offer 資料",
                        "另開 Excel 試算薪資與加給",
                        "把試算表附在 email 寄給用人主管核准"],
        "quant": [{"text": "Offer 從送出到核准平均 5.2 天",
                   "evidence": [{"line_ref": "T1-0024", "speaker": "林PM", "quote": "我們統計過平均是 5.2 天"}]}],
        "roles": [{"role": "招募專員", "note": "HQ 與四廠共 22 人"}],
        "open_questions": [],
    },
    # chunk 1
    {
        "pain_points": [
            {"text": "薪資試算靠人工查職等表，曾發生超出薪資範圍才被退回",
             "evidence": [{"line_ref": "T1-0038", "speaker": "王薪酬", "quote": "上個月就有兩件超出級距才被我們擋下來"}]},
            {"text": "候選人回覆結果需人工回寫 SFSF，常延遲",
             "evidence": [{"line_ref": "T1-0052", "speaker": "陳專員", "quote": "候選人回覆完我還要自己回去改狀態"}]},
        ],
        "as_is_steps": ["用人主管 email 回覆核准", "HR 薪酬複核級距", "人工回寫 SFSF 狀態"],
        "to_be_wants": ["一頁式線上申請單", "職等薪資範圍自動帶入並即時警示"],
        "quant": [{"text": "每月約 60–80 件 offer，旺季破百",
                   "evidence": [{"line_ref": "T1-0044", "speaker": "林PM", "quote": "平常一個月六十到八十件"}]}],
        "open_questions": [{"text": "超出薪資範圍的例外核准層級由誰決定？"}],
    },
    # chunk 2
    {
        "pain_points": [
            {"text": "沒有集中的狀態看板，主管與招募專員都不知道案子卡在誰身上",
             "evidence": [{"line_ref": "T1-0061", "speaker": "林PM", "quote": "沒有人知道現在卡在哪一關"}]},
        ],
        "to_be_wants": ["手機可核准", "狀態看板可看到卡關節點", "多語系 offer letter"],
        "nfr_signals": [
            {"category": "access", "text": "需與公司 SSO 整合，不另建帳號",
             "evidence": [{"line_ref": "T1-0070", "speaker": "IT 張", "quote": "一定要走公司 SSO"}]},
            {"category": "security", "text": "薪資屬敏感資料，僅授權角色可見",
             "evidence": [{"line_ref": "T1-0074", "speaker": "王薪酬", "quote": "薪資欄位不能讓用人主管以外的人看到"}]},
            {"category": "performance", "text": "查詢與送出應在 5 秒內完成"},
            {"category": "availability", "text": "四廠上班時段需可用，維護排在台灣時間週末"},
        ],
        "roles": [{"role": "用人主管", "note": "約 180 人"},
                  {"role": "HR 薪酬", "note": "5 人"}],
        "open_questions": [{"text": "上線目標日期尚未確認"},
                           {"text": "是否需支援 offer 撤回與改派？"}],
    },
]

CONSOLIDATE = {
    "requirements": [
        {"id": "REQ-01", "item": "線上 Offer 申請單",
         "description": "身為招募專員，我希望在單一線上表單完成 offer 申請，不必再另開 Excel 與 email，"
                        "以便縮短送件時間並避免版本錯亂。",
         "priority": "Must Have", "expected_completion_date": "",
         "source": "extracted", "confidence": "high",
         "evidence": [{"line_ref": "T1-0012", "speaker": "陳專員", "quote": "核准信一發出去就沒下文，我要一直追"}]},
        {"id": "REQ-02", "item": "職等薪資範圍自動帶入與超範圍警示",
         "description": "身為招募專員，我希望系統依職缺職等自動帶出薪資範圍並在超出時即時警示，"
                        "以便在送出前就修正，不必等薪酬端退件。",
         "priority": "Must Have", "expected_completion_date": "",
         "source": "extracted", "confidence": "high",
         "evidence": [{"line_ref": "T1-0038", "speaker": "王薪酬", "quote": "上個月就有兩件超出級距才被我們擋下來"}]},
        {"id": "REQ-03", "item": "多層級行動裝置核准",
         "description": "身為用人主管，我希望能在手機上完成 offer 核准，以便出差或跨時差時不會成為流程瓶頸。",
         "priority": "Must Have", "expected_completion_date": "",
         "source": "extracted", "confidence": "high",
         "evidence": [{"line_ref": "T1-0019", "speaker": "陳專員", "quote": "ESMC 那邊回信我們已經下班了"}]},
        {"id": "REQ-04", "item": "Offer 狀態追蹤看板",
         "description": "身為招募專員與用人主管，我希望有一個集中看板顯示每筆 offer 目前卡在哪一關與已等待天數，"
                        "以便主動催辦而不是逐一詢問。",
         "priority": "Should Have", "expected_completion_date": "",
         "source": "extracted", "confidence": "high",
         "evidence": [{"line_ref": "T1-0061", "speaker": "林PM", "quote": "沒有人知道現在卡在哪一關"}]},
        {"id": "REQ-05", "item": "候選人回覆自動回寫 SFSF",
         "description": "身為招募專員，我希望候選人接受或婉拒後系統自動更新 SFSF 狀態，以便消除人工回寫的遺漏與延遲。",
         "priority": "Should Have", "expected_completion_date": "",
         "source": "extracted", "confidence": "medium",
         "evidence": [{"line_ref": "T1-0052", "speaker": "陳專員", "quote": "候選人回覆完我還要自己回去改狀態"}]},
        {"id": "REQ-06", "item": "多語系 Offer Letter 範本",
         "description": "身為海外廠招募專員，我希望系統依廠區自動套用當地語言的 offer letter 範本，"
                        "以便減少人工翻譯與格式調整。",
         "priority": "Nice to Have", "expected_completion_date": "",
         "source": "inferred", "confidence": "medium",
         "evidence": [{"line_ref": "T1-0066", "speaker": "林PM", "quote": "日本那邊還要日文版"}]},
    ]
}

DETAILS = {
    "REQ-01": {
        "scenario_description":
            "招募專員在候選人完成面談並取得口頭共識後，於系統開立 Offer 申請單。申請單一頁涵蓋候選人基本資料、"
            "職缺與職等、薪資組成、報到日與特殊條件，其中候選人與職缺資料由 SFSF 帶入、不需重複輸入。"
            "送出前系統即時檢核必填與薪資範圍，通過後直接進入核准流程，取代現行「Excel 試算表 + email 附件」"
            "的作法。此需求是整個流程數位化的入口，其餘需求皆依附於此單據。",
        "roles": ["招募專員", "用人主管"],
        "preconditions": ["候選人已存在於 SFSF", "職缺已核准並有職等設定"],
        "main_flow": [
            "招募專員選擇候選人與職缺，系統自動帶入基本資料",
            "填寫薪資組成、報到日與特殊條件",
            "系統即時檢核必填欄位與薪資範圍",
            "送出後自動產生核准案並通知第一關核准者",
        ],
        "exception_flow": [
            "SFSF 資料缺漏時提示補齊並允許暫存草稿",
            "薪資超出範圍時鎖定送出，需改走例外核准路徑",
        ],
        "acceptance_criteria": [
            "Given 候選人已在 SFSF、When 招募專員選取該候選人、Then 姓名、應徵職缺、面談結果自動帶入且不可手動竄改",
            "Given 必填欄位未完成、When 按下送出、Then 系統標示缺漏欄位且不建立核准案",
            "Given 表單完整、When 送出、Then 3 秒內產生核准案並發出通知給第一關核准者",
        ],
        "data_fields": ["候選人編號", "職缺代碼", "職等", "月薪", "加給項目", "報到日", "特殊條件備註"],
        "dependencies": ["SFSF 候選人與職缺主檔介面"],
        "flow_mermaid": "flowchart LR\n  A[選擇候選人] --> B[自動帶入資料]\n  B --> C[填寫薪資與報到日]\n  C --> D{檢核通過?}\n  D -- 是 --> E[建立核准案]\n  D -- 否 --> C",
    },
    "REQ-02": {
        "scenario_description":
            "系統依職缺職等自動查詢薪資級距主檔，在招募專員輸入薪資時即時比對並顯示所屬區間位置。"
            "落在範圍內以一般樣式顯示；接近上下限時顯示提醒；超出範圍時直接鎖定送出並提示需走例外核准。"
            "此設計把原本落在薪酬端的把關前移到填寫當下，目的是消除「送出後才被退件」造成的整輪重工。",
        "roles": ["招募專員", "HR 薪酬"],
        "preconditions": ["職等薪資級距主檔已維護且與職缺對應"],
        "main_flow": [
            "系統依職等取得薪資上下限",
            "招募專員輸入薪資時即時比對",
            "顯示區間位置與警示層級",
        ],
        "exception_flow": ["超出範圍時導向例外核准路徑，需加填理由"],
        "acceptance_criteria": [
            "Given 職等有對應級距、When 輸入薪資超出上限、Then 送出鈕停用並顯示超出幅度",
            "Given 薪資落在級距 90% 以上、When 輸入完成、Then 顯示接近上限之提醒但仍可送出",
        ],
        "data_fields": ["職等", "薪資下限", "薪資上限", "輸入薪資", "例外理由"],
        "dependencies": ["職等薪資級距主檔", "REQ-01 申請單"],
        "flow_mermaid": "",
    },
    "REQ-03": {
        "scenario_description":
            "核准流程依金額與職等決定關卡數，核准者可於行動裝置收到推播並直接於手機完成核准或退回。"
            "行動介面僅顯示核准決策所需的最小資訊集，敏感薪資欄位依角色權限決定是否揭露。"
            "退回時必須填寫理由並回到招募專員的待辦，形成可追溯的往返紀錄。",
        "roles": ["用人主管", "上層主管", "招募專員"],
        "preconditions": ["核准層級規則已設定", "使用者已完成 SSO 登入"],
        "main_flow": [
            "系統依規則決定核准關卡",
            "推播通知當前核准者",
            "核准者於手機檢視摘要並核准或退回",
            "全數核准後通知招募專員發出 offer",
        ],
        "exception_flow": [
            "核准者逾 48 小時未處理時升級提醒其代理人",
            "退回時必填理由並回到申請人待辦",
        ],
        "acceptance_criteria": [
            "Given 核准者收到通知、When 於手機開啟、Then 可在不安裝額外 App 的情況下完成核准",
            "Given 核准者退回、When 提交、Then 必須含理由且申請單狀態回到草稿",
        ],
        "data_fields": ["核准關卡", "核准者", "核准時間", "退回理由"],
        "dependencies": ["公司 SSO", "推播 / 郵件通知服務"],
        "flow_mermaid": "",
    },
    "REQ-04": {
        "scenario_description":
            "提供集中式看板列出所有進行中的 offer 案件，顯示目前關卡、等待天數與負責人，並可依廠區、"
            "職缺與狀態篩選。等待超過門檻的案件以顏色標示，讓招募專員能主動催辦。"
            "看板同時作為流程改善的量測基礎，可導出各關卡平均耗時。",
        "roles": ["招募專員", "用人主管", "HRDS"],
        "preconditions": ["核准流程已數位化並產生關卡時間戳"],
        "main_flow": ["進入看板", "依條件篩選", "檢視卡關案件並催辦"],
        "exception_flow": [],
        "acceptance_criteria": [
            "Given 案件停留於同一關卡超過 3 天、When 開啟看板、Then 該案件以警示色標示",
            "Given 使用者為廠區 HR、When 開啟看板、Then 僅顯示其所屬廠區案件",
        ],
        "data_fields": ["案件編號", "目前關卡", "等待天數", "廠區", "職缺"],
        "dependencies": ["REQ-03 核准流程時間戳"],
        "flow_mermaid": "",
    },
    "REQ-05": {
        "scenario_description":
            "候選人於 offer letter 回覆連結接受或婉拒後，系統自動將結果與回覆時間回寫 SFSF 候選人狀態，"
            "並通知招募專員。婉拒時要求選擇原因分類，作為後續分析依據。此需求消除目前完全依賴人工回寫的斷點。",
        "roles": ["候選人", "招募專員"],
        "preconditions": ["offer letter 已發出且含回覆連結"],
        "main_flow": ["候選人開啟連結", "選擇接受或婉拒", "系統回寫 SFSF 並通知招募專員"],
        "exception_flow": ["回寫失敗時進入重試佇列並通知 HRDS"],
        "acceptance_criteria": [
            "Given 候選人點選接受、When 提交、Then SFSF 狀態於 10 分鐘內更新為已接受",
            "Given 回寫失敗、When 重試三次仍失敗、Then 通知 HRDS 並保留人工處理入口",
        ],
        "data_fields": ["候選人編號", "回覆結果", "回覆時間", "婉拒原因"],
        "dependencies": ["SFSF 寫入介面"],
        "flow_mermaid": "",
    },
    "REQ-06": {
        "scenario_description":
            "依候選人所屬廠區自動套用對應語言的 offer letter 範本（繁中 / 英文 / 日文 / 德文），"
            "薪資與條件欄位以變數帶入。範本由 HR 維護，不需 IT 改版即可調整文字。"
            "此項於逐字稿中僅被簡短提及，範圍與語言清單尚需與各廠確認。",
        "roles": ["招募專員", "HR 薪酬"],
        "preconditions": ["各語言範本已由 HR 建立"],
        "main_flow": ["依廠區選定範本", "帶入變數", "產生 PDF offer letter"],
        "exception_flow": ["該語言範本不存在時退回英文版並提示"],
        "acceptance_criteria": [
            "Given 候選人屬 JASM、When 產生 offer letter、Then 使用日文範本",
        ],
        "data_fields": ["廠區", "語言", "範本版本"],
        "dependencies": ["REQ-01 申請單資料"],
        "flow_mermaid": "",
    },
}

NARRATIVE = {
    "background": {
        "value": "招募團隊目前的 Offer 核准流程橫跨三套工具：候選人與職缺資料在 SFSF，薪資試算以 Excel 個別維護，"
                 "核准則透過 email 往返。三者之間沒有介接，資料靠人工搬運，版本以附件形式散落在信件中。"
                 "由於 HQ 與 USA、Japan、Germany、China 四個廠區存在時差，email 核准的一次往返經常耗去一個工作天，"
                 "整體 offer 從送出到完成核准平均需要 5.2 天。旺季每月案件量超過一百件時，招募專員有相當比例的"
                 "工時消耗在追蹤核准進度而非招募本身。",
        "source": "extracted", "confidence": "high",
        "evidence": [{"line_ref": "T1-0024", "speaker": "林PM", "quote": "我們統計過平均是 5.2 天"},
                     {"line_ref": "T1-0019", "speaker": "陳專員", "quote": "ESMC 那邊回信我們已經下班了"}],
    },
    "purpose_objective": {
        "value": "將 Offer 申請與核准流程整合為單一線上作業，消除跨工具的人工搬運與 email 往返，"
                 "縮短核准週期並降低薪資超出級距造成的重工。同時建立可量測的流程資料，"
                 "讓 HRDS 能持續追蹤各關卡耗時並針對瓶頸改善。",
        "source": "extracted", "confidence": "high",
        "evidence": [{"line_ref": "T1-0028", "speaker": "林PM", "quote": "目標是把 5.2 天壓到兩天以內"}],
    },
    "business_kpi": {
        "value": [["Offer 核准平均天數", "5.2 天", "≤ 2 天"],
                  ["薪資超範圍退件率", "約 3%", "< 0.5%"],
                  ["人工回寫 SFSF 件數", "100%", "0%"]],
        "source": "extracted", "confidence": "medium",
        "evidence": [{"line_ref": "T1-0028", "speaker": "林PM", "quote": "目標是把 5.2 天壓到兩天以內"}],
    },
    "as_is_narrative": {
        "value": "招募專員完成面談後，先於 SFSF 建立候選人 offer 資料，再另開 Excel 依職等表人工試算薪資與加給，"
                 "將試算表以附件形式 email 給用人主管請求核准。用人主管以回信方式表示同意，HR 薪酬再行複核級距，"
                 "若發現超出範圍則整輪退回重來。核准完成後，招募專員手動製作 offer letter 寄給候選人，"
                 "並在候選人回覆後人工回到 SFSF 更新狀態。全程沒有集中的狀態視圖，卡關時只能逐一詢問。",
        "source": "extracted", "confidence": "high",
        "evidence": [{"line_ref": "T1-0008", "speaker": "陳專員", "quote": "我先在 SFSF 建好，再開 Excel 算薪"},
                     {"line_ref": "T1-0052", "speaker": "陳專員", "quote": "候選人回覆完我還要自己回去改狀態"}],
    },
    "as_is_flow": {
        "value": "flowchart LR\n  A[SFSF 建立候選人] --> B[Excel 人工試算薪資]\n  B --> C[Email 寄給用人主管]\n"
                 "  C --> D{主管回信同意?}\n  D -- 否 --> B\n  D -- 是 --> E[HR 薪酬複核級距]\n"
                 "  E --> F{在級距內?}\n  F -- 否 --> B\n  F -- 是 --> G[人工製作 Offer Letter]\n"
                 "  G --> H[候選人回覆]\n  H --> I[人工回寫 SFSF]",
        "source": "inferred", "confidence": "medium", "evidence": [],
    },
    "to_be_narrative": {
        "value": "招募專員於單一線上申請單完成 offer 送件，候選人與職缺資料由 SFSF 自動帶入，"
                 "薪資級距於輸入當下即時檢核，超出範圍即無法送出並導向例外核准路徑。"
                 "送出後系統依規則決定核准關卡並推播通知，核准者可於行動裝置直接處理。"
                 "所有案件狀態集中呈現於看板，卡關超過門檻自動標示。候選人回覆結果經由回覆連結自動回寫 SFSF，"
                 "全程不再有人工搬運資料的環節。",
        "source": "extracted", "confidence": "high",
        "evidence": [{"line_ref": "T1-0057", "speaker": "林PM", "quote": "理想是一頁填完、手機就能核"}],
    },
    "to_be_flow": {
        "value": "flowchart LR\n  A[線上 Offer 申請單] --> B[自動帶入 SFSF 資料]\n  B --> C[薪資級距即時檢核]\n"
                 "  C --> D[依規則產生核准關卡]\n  D --> E[行動裝置核准]\n  E --> F[狀態看板追蹤]\n"
                 "  F --> G[產生多語 Offer Letter]\n  G --> H[候選人線上回覆]\n  H --> I[自動回寫 SFSF]",
        "source": "inferred", "confidence": "medium", "evidence": [],
    },
    "gap_summary": {
        "value": "關鍵落差有三：其一，資料在 SFSF、Excel、email 之間靠人工搬運，缺少單一入口；"
                 "其二，薪資級距把關發生在流程末端，造成整輪重工；其三，核准以 email 進行，"
                 "既無關卡定義也無狀態視圖，跨時差時無法收斂。",
        "source": "inferred", "confidence": "high", "evidence": [],
    },
}

ROLES_NFR = {
    "roles": {
        # 欄位是 `User Role / Group / Permission Levels / Notes`。
        # **第一列刻意讓 Group 回一個陣列** —— 一種角色可以隸屬多個 group，
        # 而那條路徑（陣列 -> 依文件語言選分隔符）只有這裡驗得到。
        # 第三列刻意留空 Notes：真實逐字稿多數時候不會講限制條件，
        # mock 全部填滿的話，開發機永遠看不到空格長什麼樣子。
        "value": [
            ["招募專員", ["Recruiting", "TA"], "Edit", "HQ 與四個海外廠區"],
            ["用人主管", "各事業單位", "Approve", "依部門層級決定可視範圍"],
            ["HR 薪酬", "C&B", "Approve", ""],
            ["HRDS", "HR Digital Solutions", "Admin", "IT only"],
        ],
        "source": "extracted", "confidence": "high",
        "evidence": [{"line_ref": "T1-0046", "speaker": "林PM", "quote": "招募這邊加起來二十二個人"}],
    },
    "in_scope": {
        "value": ["正職人員之 Offer 申請、核准與發出",
                  "HQ 與四個海外廠區",
                  "與 SFSF 的候選人 / 職缺資料介接"],
        "source": "extracted", "confidence": "high", "evidence": []},
    "out_of_scope": {
        "value": ["派遣與實習生 offer 流程",
                  "薪資級距主檔本身的維護作業",
                  "報到後的到職手續"],
        "source": "extracted", "confidence": "medium",
        "evidence": [{"line_ref": "T1-0079", "speaker": "林PM", "quote": "派遣先不要放進來"}]},
    "nfr_access": {
        "value": "使用者以公司 SSO 登入，不另建帳號密碼。權限依角色與廠區決定可視範圍，"
                 "廠區 HR 僅能看到所屬廠區案件。",
        "source": "extracted", "confidence": "high",
        "evidence": [{"line_ref": "T1-0070", "speaker": "IT 張", "quote": "一定要走公司 SSO"}]},
    "nfr_security": {
        "value": "薪資與候選人個資屬敏感資料，僅授權角色可見，且需留存存取紀錄。"
                 "資料處理須符合各廠區當地個資法規，歐洲廠區需符合 GDPR。",
        "source": "extracted", "confidence": "medium",
        "evidence": [{"line_ref": "T1-0074", "speaker": "王薪酬", "quote": "薪資欄位不能讓用人主管以外的人看到"}]},
    "nfr_performance": {
        "value": "一般查詢與表單送出應於 5 秒內完成；看板於 200 筆進行中案件下載入時間不超過 3 秒。",
        "source": "inferred", "confidence": "low", "evidence": []},
    # 這一欄刻意只有文件佐證（D1-）：示範模式必須示範得出「待訪談確認」
    # 的樣子，否則離屏驗收永遠看不到那條路徑。內容取自 samples/sample_sop.md。
    "nfr_availability": {
        "value": "核准紀錄應保存五年供內部稽核查閱；薪資欄位僅限 HR 薪酬與用人主管檢視。",
        "source": "extracted", "confidence": "medium",
        "evidence": [
            {"source_id": "D1", "line_ref": "D1-0014", "speaker": "",
             "quote": "核准紀錄應保存五年，供內部稽核查閱"},
            {"source_id": "D1", "line_ref": "D1-0008", "speaker": "",
             "quote": "薪資相關欄位僅限 HR 薪酬與用人主管檢視"},
        ]},
}

REVIEW = {
    # 沒有 coverage：它由 completeness.local_coverage() 在本地算。
    "subscores": {"specificity": 74, "quantification": 68, "to_be_clarity": 79},
    "summary": "這場訪談對現況流程與痛點的掌握相當扎實，且取得了平均核准天數與案件量等關鍵量化資訊。"
               "主要缺口在於非功能性需求多為推導而非受訪者明確表述，以及上線時程與例外核准層級尚未釐清。",
    # 補齊清單（2026-10-15）：每一則都帶 action。ask 的那幾則**不在 strategy 裡
    # 再出現一次** —— 那是提示詞的要求，示範資料也要是真的照做的樣子。
    "suggestions": [
        {"severity": "high", "action": "ask", "title": "上線目標時程完全未討論",
         "detail": "六條需求的 Expected Completion Date 全為空白。沒有時程就無法排優先序，"
                   "也無法讓 IT 評估資源。建議下次會議前先與 PM 確認是否有法遵或組織調整的硬期限。",
         "impact": "IT 無法排進開發時程，需求會一直停在評估階段。",
         "remedy": "每條需求補一個期望完成的月份或季度，例如「2027 Q1」；有法規期限的要註明。",
         "question": "這個專案有沒有法遵或組織調整的硬期限？各條需求希望何時上線？",
         "aspect": "business",
         "target_section": "req_list", "target_field": "",
         "target_subscore": "To-Be Clarity"},
        {"severity": "high", "action": "ask", "title": "例外核准路徑未定義",
         "detail": "REQ-02 提到薪資超出級距要走例外核准，但由誰核准、要幾關、是否需要 HR 主管以上層級，"
                   "逐字稿中沒有任何線索。這會直接影響核准引擎的設計。",
         "impact": "核准引擎的關卡數與權限設計無從決定。",
         "remedy": "問清楚：超出級距時由誰核准、要幾關、各關的權限上限。",
         "question": "薪資超出級距時，實務上目前是誰拍板？需要幾個層級？",
         "aspect": "角色權限",
         "target_section": "req_detail", "target_field": "",
         "target_subscore": "specificity"},
        {"severity": "medium", "action": "edit", "title": "目標沒有寫成可驗收的數字",
         "detail": "訪談已經講到「把 5.2 天壓到兩天以內」（T1-0028），但 Purpose & Objective "
                   "只寫「縮短核准週期」，讀的人看不出改善到什麼程度才算達成。",
         "impact": "上線後無法判斷專案是否達成目標。",
         "remedy": "把目標寫成「Offer 核准平均天數從 5.2 天縮短到 2 天以內」。",
         "target_section": "background", "target_field": "purpose_objective",
         "target_subscore": "to_be_clarity"},
        {"severity": "medium", "action": "ask", "title": "Performance 與 Availability 為 AI 推導",
         "detail": "這兩項受訪者並未表述，目前數值是依同類系統慣例推導而來，已標為 Inferred。",
         "impact": "上線後沒有依據判斷系統夠不夠快、可不可以停機維護。",
         "remedy": "寫成可驗收的數字，格式如「送出後 N 秒內看到結果」「每月維護時窗 X 小時」。",
         "question": "核准者從收到通知到能開啟畫面，可接受的等待時間是多久？",
         "target_section": "nfr", "target_field": "nfr_performance",
         "target_subscore": "quantification"},
        {"severity": "medium", "action": "ask", "title": "多語 Offer Letter 需求僅一句帶過",
         "detail": "REQ-06 僅來自「日本那邊還要日文版」一句，其他廠區語言需求、範本維護者、"
                   "法律用語審核流程都未觸及，目前信心度為中。",
         "question": "除了日文，其他廠區需要哪些語言？範本由誰維護、誰審法律用語？",
         "aspect": "data",
         "target_section": "req_detail", "target_field": "",
         "target_subscore": "specificity"},
        {"severity": "low", "action": "edit", "title": "REQ-04 沒有寫例外流程",
         "detail": "狀態追蹤看板的 Exception Flow 是空的，但逐字稿已經講到廠區 HR 只能看自己廠區的案件。",
         "remedy": "補上「使用者沒有其他廠區的權限」時看板顯示什麼。",
         "target_section": "req_detail", "target_field": "",
         "target_subscore": "specificity"},
        {"severity": "low", "action": "ask", "title": "缺少現行 Excel 試算表的欄位清單",
         "detail": "薪資組成的實際欄位只有口頭概述，取得現行試算表可讓 Requirement Detail 的 Data Fields 更精確。",
         "question": "可以提供一份現行的薪資試算 Excel 嗎？",
         "aspect": "data",
         "target_section": "req_detail", "target_field": "",
         "target_subscore": "specificity"},
    ],
    "strategy": [
        {"section": "Background & Objective", "aspect": "business", "severity": "medium",
         "question": "這個專案有沒有對應的年度 KPI 或高階主管承諾的時程？",
         "rationale": "決定優先序與是否需要分階段上線。"},
        {"section": "Requirement List", "aspect": "process", "severity": "low",
         "question": "六條需求中，哪一條若沒做到會讓整個專案被視為失敗？",
         "rationale": "驗證 MoSCoW 分級是否與受訪者認知一致。"},
        {"section": "User Roles & Scope", "aspect": "role", "severity": "low",
         "target_subscore": "specificity",
         "question": "廠區 HR 是否需要看到其他廠區的案件？有沒有跨廠調動的情境？",
         "rationale": "決定權限模型是單純廠區隔離還是需要例外授權。"},
        {"section": "Non-Functional Requirements", "severity": "medium",
         "target_subscore": "quantification",
         "question": "四個廠區可接受的系統維護時窗分別是什麼時候？",
         "rationale": "Availability 目前完全是推導值。"},
    ],
}


# 參考附件的擷取結果（示範模式）。行號用 D1- 前綴，對應
# samples/sample_sop.md 的行序；pain_points 與 to_be_wants 刻意留空 ——
# 文件產不出需求，這一點在示範資料裡也必須是真的。
DOC_FACTS = [
    {
        "pain_points": [],
        "as_is_steps": [
            {"text": "招募專員填寫 Offer 申請單並附薪資試算表",
             "evidence": [{"line_ref": "D1-0004", "speaker": "",
                           "quote": "招募專員填寫 Offer 申請單並附上薪資試算表"}]},
            {"text": "用人主管於三個工作天內完成核准",
             "evidence": [{"line_ref": "D1-0005", "speaker": "",
                           "quote": "用人主管應於三個工作天內完成核准"}]},
        ],
        "to_be_wants": [],
        "quant": [
            {"text": "核准時限三個工作天",
             "evidence": [{"line_ref": "D1-0005", "speaker": "",
                           "quote": "用人主管應於三個工作天內完成核准"}]},
        ],
        "roles": [{"role": "用人主管", "note": "核准者"}],
        "nfr_signals": [
            {"category": "security", "text": "薪資資料僅限 HR 薪酬與用人主管檢視",
             "evidence": [{"line_ref": "D1-0008", "speaker": "",
                           "quote": "薪資相關欄位僅限 HR 薪酬與用人主管檢視"}]},
        ],
        "constraints": [
            {"text": "超出級距須經處長級以上核准",
             "evidence": [{"line_ref": "D1-0006", "speaker": "",
                           "quote": "薪資超出級距者須另經處長級以上核准"}]},
        ],
        "decisions": [],
        "open_questions": [{"text": "文件未載明派遣人員是否適用同一流程"}],
    },
]


# --------------------------------------------------------------------------
# P6 Intake Form
#
# **刻意留兩個空欄位**（`wish_lifecycle_implementation` 與清單之外的
# Others），理由與 `nfr_availability` 只給文件佐證是同一個：離屏驗收要看得到
# 「訪談中沒有談到」那條路徑長什麼樣，不然那段程式碼永遠沒有人跑過。
#
# `wish_priority` 與 `approving_manager` **故意寫在這裡**，用來驗證
# `engine._build_intake()` 真的會把它們清掉——它們是人要填的欄位，
# 提示詞已經禁止，但提示詞不是保證（§4.3）。mock 在這裡扮演「不聽話的模型」。
# `scope` 的第二項也是故意的：詞彙表裡沒有 "Taiwan Region"，
# 它應該被歸到 Others 而不是被丟掉。
INTAKE = {
    "background": [
        "Offer 核准目前走紙本簽核，跨三個單位平均要五個工作日。",
        "候選人在等待期間接受其他公司 Offer 的情況每季都會發生。",
    ],
    "request": [
        "將 Offer 核准改為線上簽核，取代紙本流程",
        "核准進度可以即時查詢，不必再逐一詢問各單位",
    ],
    "scope": ["Taiwan", "Taiwan Region", "All HR"],
    "pain_points": ["Manual Work", "Unintegrated System"],
    "benefit_kpi": [
        "Offer 核准時間從 5 個工作日縮短至 2 個工作日",
        "候選人流失率從每季 3 人降至 1 人以下",
    ],
    "wish_hris_integration": "Q4 2026",
    "wish_lifecycle_implementation": "",
    "wish_priority": "High",
    "approving_manager": "陳協理",
    # 來源標示（2026-10-14）。四條路徑各走一次，離屏驗收才看得到每一種長相：
    # background / pain_points / benefit_kpi -> 引文對得回原文 -> Extracted
    # request / wish_hris_integration         -> 自稱 inferred            -> Inferred
    # scope                                    -> **自稱 extracted 但引文是掰的**
    #                                             -> 本地降成 Inferred 並 log warn
    # wish_lifecycle_implementation           -> 空的                     -> Missing
    "sources": {
        "background": {"source": "extracted", "evidence": [
            {"line_ref": "T1-0012", "quote": "核准信一發出去就沒下文，我要一直追，追到後來很像在催債"},
            {"line_ref": "T1-0024", "quote": "我們統計過平均是 5.2 天，最久的一件拖了兩個禮拜"}]},
        "request": {"source": "inferred", "evidence": []},
        "scope": {"source": "extracted", "evidence": [
            {"line_ref": "T1-0003", "quote": "台灣所有 HR 都會用到這套流程"}]},
        "pain_points": {"source": "extracted", "evidence": [
            {"line_ref": "T1-0008", "quote": "我先在 SFSF 建好，再開 Excel 算薪，兩邊資料要自己對"}]},
        "benefit_kpi": {"source": "extracted", "evidence": [
            {"line_ref": "T1-0028", "quote": "目標是把 5.2 天壓到兩天以內，這是今年的重點"}]},
        "wish_hris_integration": {"source": "inferred", "evidence": []},
    },
}


# --------------------------------------------------------------------------
# P7 Solution Preview
#
# 這一份 mock **刻意扮演不聽話的模型**，每一道本地守門各踩一次，
# 讓 `engine._build_solution()` 在離屏驗收裡真的被跑到：
#
# 1. **分流**：第 2 題答「是」卻沒有點名任何 AI 工具 -> 本地改判為「否」
#    （`sol.gate_answers()`）；第 3 題答「是」並點名「流程自動化」-> 路線是
#    「使用既有工具」；第 4 題也是「是」-> 變成彈性補位的備選。
# 2. **AI 自己挑的 `route` 跟它的回答不一致**（挑了客製開發）-> 照順序改正並 log。
# 3. `options` 有一個清單外的工具 -> 丟掉。
# 4. `approach` 的第二點寫了行號 `T1-0024` -> 被 `strip_refs()` 清掉。
# 5. `constraints` 的第二條是 AI 自己編的公司規定 -> 整條丟棄，**不歸到 Others**。
SOLUTION = {
    "triage": [
        {"step": 1, "answer": "no",
         "reason": "SFSF 的欄位與權限都不用改，要解決的是三份資料之間的人工對照與流轉。"},
        {"step": 2, "answer": "yes",
         "reason": "可以請 AI 幫忙整理核准信的內容。"},
        {"step": 3, "answer": "yes",
         "reason": "HRDS 的流程自動化工具本來就在做「把兩份資料對起來、依規則流轉」這類事，"
                   "套用設定即可。"},
        {"step": 4, "answer": "yes",
         "reason": "每個月都要跑、跨三個單位，若既有工具套不上，價值足以客製。"},
    ],
    "options": ["process_automation", "RPA 機器人平台"],
    "route": "hrds_tool",
    "route_reason": "SFSF 本身不用改，AI 自助也做不到每月跨單位的固定流轉；"
                    "HRDS 的流程自動化工具已經在做同類的資料比對與流轉，先套用它。",
    "approach": [
        "先用 HRDS 的流程自動化工具把薪資試算的級距檢核自動跑完，這一段規則固定、"
        "錯誤成本高，是最值得先自動化的一塊。",
        "核准狀態用一份共用檔案集中管理，取代現在追 email 的做法（T1-0024）。",
        "與 SFSF 的資料交換先用匯出檔對接，確認流程跑得順之後再談系統串接。",
    ],
    "practices": [
        "同類的簽核流程數位化，業界常見的做法是先把「誰在等誰」變成看得到的"
        "狀態，再談自動化 —— 多數延遲來自不知道卡在哪裡，而不是簽核本身慢。",
        "薪資這類有級距上下限的欄位，通常在送出前就做即時檢核，"
        "而不是等到核准階段才退件。",
    ],
    "ai_opportunities": [
        {"part": "把核准信的內容整理成結構化欄位", "level": "high",
         "reason": "輸入格式不固定、輸出格式固定，正是規則寫不完的那類工作。"},
        {"part": "核准進度的週報摘要", "level": "medium",
         "reason": "可以省時間，但要人看過再寄，數字錯了會誤導主管。"},
        {"part": "薪資級距檢核", "level": "low",
         "reason": "規則是固定的數字比較，程式做得又快又不會錯，用 AI 反而多一層不確定性。"},
    ],
    "constraints": [
        "公司的 AI 只有 t-Genie 網頁版，沒有 API。任何要讓程式自動呼叫 AI 的"
        "解法，都得走瀏覽器自動化，不是接一個 endpoint 就好。",
        "公司規定所有 HR 系統都必須在 SAP 上開發。",
        "桌機工具以 .exe 散佈，使用者的機器不保證裝了 Python、Node 或任何開發環境。",
    ],
}
