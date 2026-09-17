# 公司官方 URD Template（原文存查）

> **這一份是權威來源，不要改它的內容。**
> 2026-09-17 由使用者提供（原件是公司的表單，只拿得到純文字，表格依語意還原）。
> 存在這裡的理由：`core/schema.py` 的 `SECTIONS` 宣稱「對齊公司 template」，
> 而在這份檔案出現之前，那個宣稱**沒有任何東西可以核對** —— 於是
> `User Roles` 的 `Headcount` / `Sites` 兩個欄位在工具裡活了很久，
> 沒有人能回答「這是 template 要求的，還是我們自己加的」。
> 下面第二節是我們的 schema 與它的逐項差異，改 schema 之前先看那一節。

---

## 一、原文

**使用時機**：當各部門要開需求給 IT 時，可以使用 URD 描述需求。

**When to use**: When the business unit needs to submit requirements to IT,
URD can be used to describe the requirements.

### 📄 Basic Information

| | Description |
|---|---|
| Requestor Name | |
| Department | |
| Date of Request | |

### 🎯 Background & Objective

**Background:**
Provide context for this request. What business process or challenge does it
relate to?

**Purpose / Business Objective:**
What is the goal of this system/feature? What problems does it solve or what
efficiency does it create?

**Business KPI (Optional):**
Make KPIs specific, measurable, and tied to a clear business goal.
e.g. Increase average customer satisfaction rating from 3.5 to 4.5 stars
within 6 months

### 🧭 Overview

Before detailing features, describe the current and desired business flow.
This helps developers understand the broader use case.

**As-Is (Current process flow)**
e.g. Currently, email and Teams are used to manage what needs to be done every
day, as well as to ask the corresponding person to do things.

**To-Be**
e.g. Use a task management system to let users submit requests on it, and all
progress and assignments can be directly tracked on the system.

### 📝 Requirement List

| ID | Item | Description ( User Story / Scenario ) | Priority | Expected completion date |
|---|---|---|---|---|
| # | Business Scope | Role + Through what method + Achieve what effect<br>(As a \_\_\_\_\_\_, I want to \_\_\_\_\_\_, so that \_\_\_\_\_\_\_.) | Must Have / Should Have / Nice to Have | Date & Reason |
| #1 | Online contract request form | As an employee, I want to submit a contract request online, so that I can avoid paperwork and speed up the approval process. | Must Have | 2025/12/E，The new regulation takes effect. |
| #2 | Approval status notification via email | As a requester, I want to be notified about approval updates, so that I stay informed about the status of my request without needing to follow up manually. | Should Have | |
| #3 | Editable drafts for unsubmitted requests | As a user, I want to save drafts before submitting, so that I can complete the request at my own pace without losing progress. | Nice to Have | |

### 💡 Requirement Detail

Provide detailed descriptions for each item in the "Requirements List".
(scenario description, image, flow chart, ...)

**#1 Item Name**
(scenario description, image, flow chart, ...)

**#2 Item Name**
(scenario description, image, flow chart, ...)

### 👥 User Roles and Scope

List all user groups, their roles, and permission levels.

| User Role | Description | Functions / Permissions | Notes |
|---|---|---|---|
| Admin | Manages the space setting and permission. | Manage, Edit, View | IT only |
| Editor | Users with space edit permission can create/edit/view document. | Edit, View | Based on department hierarchy |
| Viewer | Users with space permission can view document | View | |

### ⚙️ Non-Functional Requirements

Describe other issues that users may be concerned about.

| Area | Detail |
|---|---|
| Access | Web-based, works in Chrome or mobile app? |
| Security / Compliance | Any specific policies or standards to follow? |
| Performance | Pages should load in under 2 seconds |
| Availability | Available 24/7 except for planned maintenance |

---

## 二、我們的 schema 與它的差異

對照 `core/schema.py` 的 `SECTIONS`。**差異本身不一定是錯的** —— 這個工具
的產出要餵給下游 AI 產 PRD，多帶一些結構是有理由的。但每一項都應該要能
回答「為什麼我們跟 template 不一樣」，而不是「沒有人記得為什麼」。

### 完全一致

| Template | 我們 |
|---|---|
| Background / Purpose / Business KPI（Optional）| `background` / `purpose_objective` / `business_kpi`（`optional=True`）✓ |
| As-Is / To-Be | `as_is_narrative` / `to_be_narrative` |
| Requirement List 的 ID / Item / Description / Priority | `id` / `item` / `description` / `priority` |
| Priority 的三級 Must / Should / Nice | `config/priority_scheme.json` 的 rank 1/2/3（label 可換成中文，aliases 對得回來）|
| NFR 的四個 Area | `nfr_access` / `nfr_security` / `nfr_performance` / `nfr_availability` ✓ 一字不差 |

### 我們多做的（都有理由，但要知道那是我們加的）

| 我們有、template 沒有 | 為什麼 |
|---|---|
| `as_is_flow` / `to_be_flow`（Mermaid 流程圖）| template 的 Requirement Detail 寫著「image, flow chart」，所以圖是被期待的，只是它沒有規定放哪裡 |
| `gap_summary` | As-Is 與 To-Be 之間的落差，是產 PRD 時最常被追問的一段 |
| `in_scope` / `out_of_scope` | 「明確寫出不做什麼」可避免下游 PRD 擴張 |
| Requirement Detail 的七個子欄位（roles / preconditions / main_flow / exception_flow / acceptance_criteria / data_fields / dependencies）| template 這一節是自由格式。結構化才有辦法讓 AI 逐項填、讓完整度算得出來 |
| 整個 Appendix（Open Questions / Assumptions / Glossary）| 給下游 AI 產 PRD 時避免把推測當事實（§3.2）。**template 沒有這一節**，所以匯出時它是可以關掉的選項 |
| 每個欄位的 source / confidence / evidence / status | 這是整個工具的核心價值，template 當然不會有 |

### 我們與它不一致的地方（**這幾項要處理**）

| 項目 | Template | 我們 | 判斷 |
|---|---|---|---|
| **Basic Information** | Requestor Name **／ Department ／** Date of Request | `requestor_name` ／ **`location`（廠區）** ／ `date` | **我們缺 Department，而 template 沒有 Location。** 送件給 IT 時「哪個部門開的需求」是分派與追蹤的鍵，廠區不能代替它 |
| **User Roles 的欄位** | User Role ／ **Description** ／ Functions / Permissions ／ **Notes** | Role ／ User Group ／ **Headcount** ／ **Sites** ／ Permission | **2026-09-17 使用者確認 Headcount / Sites 不在 template 裡。** 另外我們的 `User Group` 也不是 template 的欄位 —— template 要的是 `Description`（這個角色是做什麼的）與 `Notes`（例如「IT only」「Based on department hierarchy」）|
| **Expected completion date** | **Date & Reason**（範例：`2025/12/E，The new regulation takes effect.`）| 只有日期 | template 要的是「日期**加上為什麼是這個日期**」。只有日期的話，IT 無法判斷這個時程是硬性法規要求還是隨口說的 |

> Requirement List 的 `Item` 欄位，template 的說明寫的是 **Business Scope**，
> 我們填的是需求名稱（「線上 Offer 申請單」）。實際範例列（`Online contract
> request form`）也是需求名稱，所以照現況做是對的，記在這裡免得下次有人
> 看到 `Business Scope` 又改一次。
