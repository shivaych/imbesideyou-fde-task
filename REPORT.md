# From Operation Logs to an Automation Proposal — Final Report

*Intern selection task (FDE). Repository: this folder. Work log: `WORKLOG.md`.
Plan and task understanding: `Task_Understanding_and_Plan.docx`.*

---

## 0. Summary

- **Step 1.** A rule-based segmenter recovers business-process executions from the raw
  event stream using three physical actions that every portal case has in common —
  *row click → note-box click → OK click* — plus the portal page (hash route) they
  happen on. On the 60 usable Dataset A sessions it reaches **start-boundary F1 = 0.989
  (±2 s) / 0.992 (±5 s)**, segment F1 (IoU ≥ 0.5) = 0.974 and label purity 0.996 with
  exactly 15 labels for 15 processes. Three A sessions have unusable ground truth or
  recordings (documented). `segments.jsonl` holds 691 executions of 13 processes for
  Dataset B.
- **Step 2.** In Dataset B, 94 % of recorded time is inside process executions. Four
  operators on four machines perform 13 processes with no specialisation. The three
  biggest time consumers — invoice approval (14 %), new-hire verification (12 %),
  contract management (11 %) — all involve looking things up in Word documents. Four
  processes (invoice approval, expense settlement, purchase-order management, inventory
  entry; **41 % of processing time**) share one deterministic skeleton: *look up a
  reference → compare → write a templated note → submit*, with exceptions merely
  *flagged* for a human rather than decided.
- **Step 3.** Built a **definition-driven case runner** (Python + Playwright) that
  processes one portal page end-to-end from a per-process JSON definition, with invoice
  approval implemented fully (reference list, comparison rule, note template, review
  queue for flagged cases, audit log) and purchase-order management as a second
  definition to demonstrate the shared foundation. Because the client portal is not
  reachable from the logs, the runner is demonstrated against a mock portal that
  reproduces the DOM contract observed in the logs (same hash routes, element ids and
  placeholder texts).

---

## 1. Step 1 — recovering units of work

### 1.1 What the logs turned out to contain
(Full detail in `WORKLOG.md`, 17 Sep.)

- Workers use three internal SPAs (HR / Finance / Order-and-inventory, on local ports)
  that share five page templates. In Dataset A the pair *(portal, page)* identifies the
  process exactly (15 codes). In Dataset B the same pages host different work, and the
  real process is named by the batch id on the OK button (`P6-…`), the note text and the
  clicked row's category.
- Every case is processed with the same three clicks. The L3 browser extension records
  them with exact URLs and DOM ids, but it is absent in 7/63 A sessions and drops out
  mid-session elsewhere; the same clicks are visible in L2 (`target_element`) with the
  cell text, the note placeholder and the note value. The segmenter merges both layers.
- Ground truth starts 4.6 s (median) before the row click, at the beginning of the
  navigation gesture; executions are contiguous (end = next start) except for 2 % of
  pairs where an idle after OK is left unassigned.
- Three A sessions are defective (GT from another run; recording truncated; all click
  events missing for 27 minutes). They are scored but excluded from tuning.

### 1.2 Method
`procmine/signals.py` → `procmine/segmenter.py` (rule-based, 178 lines, no training):

1. **Anchors** = row clicks (L3 selector `#xx-row-…` / `#xx-table > tbody > tr`, or L2
   `DataItem` click in the browser). Re-clicks of the open case and quick double clicks
   are folded; an anchor with no OK click before the next anchor is a *peek* and is
   folded into the running execution. Where clicks are not being recorded, page
   navigations become fallback anchors.
2. **Start** = row click − 4.0 s, or the start of the app-switch burst that precedes it,
   never earlier than the previous OK + 1 s. **End** = next start; the last one ends at
   OK + 3 s.
3. **Label** = majority vote over all page evidence in the execution (L3 URLs,
   address-bar text, note-box id prefix, window title) → `(portal, page)`; for B this is
   mapped to the process via note-text marker → row vocabulary → OK-button batch id →
   page default (`procmine/labels.py`).

### 1.3 Accuracy and what "good enough" means here

| Dataset A | all 63 sessions | 60 usable sessions |
|---|---|---|
| start-boundary F1 @ ±2 s | 0.955 | **0.989** |
| start-boundary F1 @ ±5 s | 0.971 | **0.992** |
| segment F1, IoU ≥ 0.5 | 0.957 | **0.974** |
| label purity / completeness | 0.993 | **0.996** |
| labels used | 15 | 15 |

Residual errors: the 2 % of GT gaps (idle after OK) and 3 executions with no row
click. I stopped here because the remaining error is smaller than the uncertainty of
the ground truth itself (duplicated `process_started` lines, 12.8 % null `end_ts`,
three unusable sessions), and because Step 2 needs per-process *totals*, which are
insensitive to ±2 s boundary noise. On B, 98 % of segments contain exactly one row,
one note and one OK click, which is the structural check available without GT.

---

## 2. Step 2 — what the work is, and what to automate first

Source: `scripts/analyze_b.py` → `output/analysis_b.md` / `.json`.

### 2.1 What is performed, how often, by whom
15 sessions, 176 min recorded, 691 executions, **94 % of time inside executions**.
4 operators (username hashes) on 4 machines; every operator performs 5–7 different
processes per session — there is no specialisation by person.

| process (label) | JP | n | share of time | median s | operators | Word | Excel | Notepad | flagged notes |
|---|---|---|---|---|---|---|---|---|---|
| fin_invoice_approval | 請求書承認 | 74 | 14 % | 15.7 | 4 | 66 % | 31 % | 1 % | 11 / 26 |
| hr_new_hire_verification | 入社手続き | 61 | 12 % | 16.5 | 4 | 82 % | 3 % | 0 % | 0 / 29 |
| ops_contract_management | 契約管理 | 58 | 11 % | 19.4 | 4 | 91 % | 3 % | 5 % | 0 / 21 |
| hr_expense_settlement | 経費精算 | 81 | 10 % | 11.1 | 3 | 14 % | 0 % | 31 % | 0 / 38 |
| fin_purchase_order_mgmt | 発注管理 | 77 | 9 % | 10.0 | 4 | 23 % | 0 % | 1 % | 0 / 26 |
| ops_inventory_management | 在庫管理 | 66 | 8 % | 10.3 | 4 | 0 % | 2 % | 44 % | 0 / 31 |
| hr_attendance_leave_approval | 勤怠・休暇申請 | 67 | 7 % | 9.6 | 3 | 1 % | 0 % | 1 % | 0 / 23 |
| fin_payment_processing | 支払処理 | 37 | 7 % | 19.6 | 3 | 78 % | 0 % | 3 % | 0 / 21 |
| fin_manager_expense_approval | 経費承認（管理職） | 32 | 6 % | 17.7 | 2 | 81 % | 0 % | 3 % | 0 / 10 |
| hr_payroll_change | 給与変更 | 49 | 5 % | 9.7 | 3 | 8 % | 0 % | 2 % | 0 / 22 |
| ops_it_request | IT申請 | 40 | 5 % | 10.6 | 4 | 15 % | 0 % | 35 % | 0 / 20 |
| hr_benefits_application | 福利厚生申請 | 34 | 5 % | 12.5 | 3 | 47 % | 0 % | 9 % | 0 / 16 |
| fin_budget_variance_analysis | 予算差異分析 | 15 | 3 % | 20.4 | 2 | 0 % | 53 % | 0 % | 0 / 5 |

(Word/Excel/Notepad = share of executions in which that application was used;
"flagged" = notes containing 差異あり / 要確認 among notes captured. Absolute seconds are
test-environment values — only the relative ordering is meaningful.)

### 2.2 Handling patterns inside the same process
Notes and consulted documents reveal the variants (full lists in `output/analysis_b.md`):

- **Invoice approval**: two outcomes only — `差異なし承認` (approve) or `差異あり要確認`
  (hold for review); 42 % of captured notes are holds. The reference is the Word file
  *月次定額取引先一覧* (five fixed-price suppliers with monthly amounts, plus the written
  rule "compare INV number, amount and supplier; if different, hold as 要確認"); Excel
  `expense_calc` is opened in 31 % of executions to do the arithmetic.
- **New-hire verification**: four hire categories (新卒 / 新卒家族持 / 中途 / 契約社員), each
  with its own checklist document; the note is always "all items confirmed".
- **Contract management**: five contract types × (new / renewal / change / termination),
  each routed to a different procedure document (契約解除手続き, 新規契約手続き, …).
- **Expense settlement**: five expense categories; a Notepad memo (精算確認メモ) with the
  case id, category and amount is written for each case; the note says "within policy".
- **Inventory**: per part number, adjustment ±n taken from a Notepad memo (在庫調整メモ).
- **Attendance / payroll change / IT request / benefits**: one row → one confirmation,
  almost no side application (attendance: 0.1 app switches per execution).

### 2.3 Prioritised automation candidates

Ranking criterion (relative, as the brief asks): **time consumed × repetitiveness ÷
implementation risk**, where risk is judged from what the logs show about data access,
decision branches and governance.

| rank | process | why |
|---|---|---|
| 1 | **fin_invoice_approval** | Largest time share; done by all 4 operators; the decision is a crisp rule against a 5-row reference table; exceptions are *flagged, not decided* (a human review queue is the natural safety net); the Word reference and Excel arithmetic are pure overhead that disappears. Risk: the reference lives in a Word document, so it must be turned into a maintained table first. |
| 2 | fin_purchase_order_mgmt | Same skeleton (annual-contract item, quantity × contract price → total), 2nd-highest execution count, no document look-up in 77 %. |
| 3 | hr_expense_settlement | Highest execution count; the check is "amount within policy for category" (業務委託経費規程); the Notepad memo the worker writes per case is itself a sign of a missing system field. |
| 4 | ops_inventory_management | Pure transcription from a memo into the portal; trivially automatable **if** the memo's source (count sheet) can be captured upstream — otherwise the memo remains manual. |
| 5 | hr_attendance_leave_approval, hr_payroll_change, ops_it_request | One-click confirmations — cheap to automate, but they are *approvals*; auto-approval needs an explicit policy (e.g. leave within balance) and sign-off, so they are phase 2. |
| 6 | hr_new_hire_verification, ops_contract_management, hr_benefits_application | Large time share but the value is a person *attesting* that documents were checked; the checklist documents are unstructured; what was actually verified is not visible in the logs. Assist (open the right document automatically, pre-fill the note) rather than automate. |
| 7 | fin_payment_processing, fin_manager_expense_approval, fin_budget_variance_analysis | Money movement / managerial judgement / analysis — highest governance risk, lowest volume. Not candidates now. |

Why one *foundation* rather than one tool: ranks 1–4 (41 % of processing time) share
the same page template (`#xx-table` row → `#xx-note` → `#btn-xx-ok`) and the same
decision shape (look up → compare → note → submit / flag). A per-process definition on
a shared runner therefore has a much higher ceiling than a bespoke script, at almost no
extra cost — *provided* the first process is finished end-to-end. That is the scope
chosen in Step 3.

---

## 3. Step 3 — what was built

### 3.1 The tool
`automation/` — a **definition-driven case runner** (Python + Playwright, 222 lines)
plus one JSON definition per process. For every pending row on a portal page it opens
the row, reads the detail fields, looks the case up in a reference table, applies the
rule, writes the note in the workers' own wording and clicks OK. When the rule fails,
the reference is missing or a precondition is not met the case is **never approved**;
what happens instead is a per-definition policy (`on_flag`), and both were run against
the mock:

- `park` (default): the row is left untouched, still 未処理 on the portal, and listed in
  a review queue with the evidence (values read, reference row, difference). The
  portal shows exactly which cases a person still owes. Chosen as the default because
  it changes nothing a person has not signed off on.
- `submit_hold`: the runner does what the workers do today — submits the 差異あり要確認
  note — and still lists the case on the queue. The portal ends fully processed. This
  is the right policy only if a hold note already routes the case to someone
  downstream; on site that is a question, not an assumption.

Every decision goes to an audit log; `--dry-run` evaluates without touching the
portal.

Implemented: `fin_invoice_approval` (target) and `fin_purchase_order_mgmt` (second
definition, ~40 lines of JSON, no engine change). The reference tables are the Word
documents the workers open today, converted to CSV (`月次定額取引先一覧` → 5 suppliers with
monthly amounts and the written rule "compare INV no., amount, supplier; hold as 要確認
if different").

Demo: `python automation/demo.py` starts a mock portal, runs both definitions and
prints the result — 7/12 invoices approved and submitted, 5 parked (3 amount
differences, 2 suppliers not on the list); 5/8 purchase orders approved, 3 parked
(2 unit-price differences, 1 spot order). With `--on-flag submit_hold` the same 8
cases are submitted with the hold note and the portal shows 20/20 processed; the
decisions and the review queue are identical. The mock reproduces the DOM contract seen in
the logs (`#/payroll-items`, `#pi-table > tbody > tr`, `#pi-note` with the recorded
placeholder text, `#btn-pi-ok`) because the real portal is not reachable from the logs.

### 3.2 Why this process and this scope
- Invoice approval is the largest time consumer (14 %), done by all four operators,
  and its decision is arithmetic against a five-row table — the only judgement is
  "flag or approve", and flagging is already how workers handle exceptions (42 % of
  captured notes). Nothing is *decided* by the machine that a person does not decide
  today by the same rule.
- Scope = one process end-to-end + a second definition, not a bespoke script and not
  a general RPA platform. The four look-up-compare-note-submit processes share one
  page template and one decision shape (41 % of time), so the marginal cost of the
  second, third and fourth definition is small — but only if the first one is finished
  and trusted. Expense settlement and inventory entry are deferred to phase 2 because
  their inputs (policy limits in a Word 規程; the count memo) must first be captured
  upstream; approvals (leave, payroll change, IT requests) are deferred because
  auto-approval needs an explicit policy and sign-off; the attestation processes
  (new-hire checks, contracts) would get an *assist* mode (open the right procedure
  document for the row's category, prefill the note, leave the click to the person),
  not automation. Assist mode is phase-2 material and is not built; the definition
  format would need one more block (document per category) and no rule.

### 3.3 Why this implementation form — and why not the others
| option | verdict | reason grounded in the logs |
|---|---|---|
| **Deterministic script + per-process definitions (chosen)** | ✔ | Decisions are crisp arithmetic; the same DOM ids appear in every session where the extension recorded (56/63 in A, 14/15 in B: `#pi-note`, `#btn-pi-ok`, `#pi-row-<case>`), so selectors are deterministic; the definition format is independent of the driver, so the browser can be swapped for an API later; dry-run, audit log and version control come for free. |
| API / database integration | later, if it exists | Zero evidence of any API in 182 k events — every interaction is through the SPA. First question on site; the definitions (fields, rule, notes) survive the swap. |
| RPA tool (Power Automate Desktop / UiPath) | rejected for now | Same capability as Playwright here but coordinate/recording-based flows are brittle, harder to test and diff; licence cost; and the exception handling (park + evidence) is easier to express in code. |
| AI agent (LLM + procedure documents) | rejected for this process | Non-deterministic where the rule is a comparison of two numbers; harder to audit; money-adjacent. Useful later for turning the Word 規程 into tables and for drafting notes in the judgement processes. |
| Browser extension in the worker's session | rejected | An extension already exists (the recorder's L3 layer) and is *disconnected* in 7/63 sessions and drops mid-session — attended, in-session automation inherits that fragility and cannot run unattended. |

### 3.4 What remains manual, and the impact realistically expected
Remains manual: (1) the review queue — every flagged invoice (42 % of notes today);
(2) ownership and maintenance of the reference table (today a Word file); (3) new or
unlisted suppliers (the fixed-price list has five entries, while the payment records
visible in the screen text name suppliers that are not on it — 関西物流サービス,
沖縄物流センター, 北陸部品工業);
(4) periodic sampling of auto-approvals; (5) the approval *authority* — whether an
auto-approved invoice still needs a manager's sign-off is a policy decision, not a
technical one.

Impact (relative, because absolute test-environment timings are compressed): invoice
approval is 14 % of observed processing time. Measured: 58 % of captured notes are
approvals, so that share of cases goes through with zero human time. Assumed: for the
flagged 42 % the look-up (Word, opened in 66 % of executions) and the arithmetic
(Excel, 31 %) are done by the tool, and the person only reads the evidence line, so
review time roughly halves — this is the one number here not measured from the logs.
Together ≈ 75–80 % of invoice-approval time removed ≈ **10 % of observed back-office
processing time** from one definition; ≈ 17 % with purchase orders (9 % share); up to
≈ 30 % if expense settlement (10 %) and inventory (8 %) follow in phase 2. The first
weeks of the audit log will replace the assumed half with a measured review time and
the 42 % with a measured hold rate.

### 3.5 Risks anticipated, the evidence, and the mitigation
| risk | evidence in the logs | mitigation |
|---|---|---|
| The real portal differs from the recorded one (selectors, auth, hostnames) | Portals were served on `127.0.0.1:51xx` during recording — a test bed; page structure is inferred from selectors only | Day-1 on-site check of the `selectors` block per definition; keep the mock as a regression fixture; dry-run first. |
| Reference data lives in Word | 66 % of invoice executions open `月次定額取引先一覧`; the list has 5 suppliers, but payment records in the screen text name at least 3 others | Convert once, assign an owner, version the CSV; unknown supplier → park, never approve. |
| The invoice page's detail fields are inferred, not observed | Recorded table headers are `ID / 社員ID / 氏名 / 区分 / 金額`; the supplier and invoice number are only seen in the notes | The `fields` block of the definition is the second thing to verify on site; if the supplier is not on the page, the reference key becomes the invoice/claimant id instead. |
| Hold rate higher than expected → less benefit | 42 % of captured invoice notes are 差異あり | Audit log measures the rate from day one; if > 60 %, shift effort to why amounts differ (upstream). |
| Credentials and SSO | SSO re-login blocks appear mid-session; **passwords typed on the SSO page are recorded in clear text** in `text_input_complete` | Service account for the runner; and a governance finding for the client: mask password fields in the recording agent. |
| Double submission / re-processing | Workers re-open processed rows (32 "peek" clicks); recorder drops clicks for minutes | Runner submits only rows in 未処理 state and waits for the state change before continuing; idempotent audit keyed by case id. |
| Same page template, different meaning per portal/department | hr/payroll-items hosts both expense settlement and payroll change; Dataset A uses the same pages for 15 other processes | Definitions are keyed by (portal, page) and check the page title; never by template alone. |
| Measuring the benefit with the same recorder | 3 of 63 sessions unusable; extension disconnected 172 times in A (`scripts/count_extension_events.py`) | Use the runner's audit log and portal counts as the source of truth, not the desktop recorder. |
| Compressed test timings | warning in the brief (`TASK_BRIEF.md`); median execution 12–20 s | All estimates are relative shares; re-baseline on production logs before quoting hours. |
| Change management with no specialists | 4 operators each run 5–7 processes per session | Roll out per page, not per person; the review queue is the only new UI anyone learns. |

---

## 4. How the time was allocated

The plan (`Task_Understanding_and_Plan.docx` §5) budgeted ~2.5 days for Step 1, ~1.5
for Step 2, ~2 for Step 3 and 1 for the report, on the principle that Step 1 feeds
everything and is the only automatically graded artifact, while the tool only needs to
be a prototype and the report carries the judgement.

What actually happened (dates from git history and file times; detail in `WORKLOG.md`):

| day | what | outcome |
|---|---|---|
| 16 Sep | fever; nothing beyond downloading the data | one day lost |
| 17 Sep, small hours | read the brief and the data by hand; task-understanding / plan document | data-layout quirks found (split download, hash routes, stale tab URLs, P-prefix ids) |
| 17 Sep, evening | Phase 0: merge, loader, GT cleaner, sanity check | 3 `events.jsonl` were only in split -002; 117 real chunks; (port, page) ↔ code confirmed |
| 17 Sep, evening | Phase 1–2: timelines next to GT, boundary statistics, scorer, segmenter v0 → v1 | clean-60 F1@2 s 0.983 → 0.989; three defective sessions identified |
| 17 Sep, night | Phase 3–4: Dataset B labelling, `segments.jsonl`, analysis | 691 segments, 13 processes, prioritised list |
| 17 Sep, night | Phase 5: mock portal, runner, two definitions, demo, first draft of this report | end-to-end demo running |
| 18 Sep | cold re-read of the report against the numbers; list of cuts and open checks | YAML/JSON slip, "all 78 sessions" overclaim, impact estimate mixing measured and assumed, §4 placeholder |
| 19 Sep | second flag policy run against the mock; review-queue duplication bug fixed; report and log finalised | both policies documented in §3.1; demo idempotent |

The build itself compressed into one long evening because the signals turned out to
be much stronger than the brief implies (three fixed clicks per case, stable DOM ids,
the page in the hash route), and because an AI pair-programmer (Claude Code) wrote the
exploration scripts while I decided what to measure next — every number above comes
from running code on the data, not from the model's guesses. Four of the seven days
were used, one of them lost to illness. The remaining days are deliberately not spent
on the prototype: what is left cannot be done from the logs — the on-site questions in
§3.5 (portal selectors, the detail fields, API existence, reference-table ownership,
whether a hold note routes anywhere), a headed walkthrough with the client, and a
second pass on the 2 % of GT gaps only if the graders' tolerance turns out to be
tight.

## 5. Deliverables map

| deliverable | where |
|---|---|
| Step 1 output | `segments.jsonl` (validated by `scripts/validate_segments.py`) |
| Step 1 method + accuracy | `procmine/`, `scripts/evaluate_a.py`, §1 |
| Step 2 analysis | `scripts/analyze_b.py` → `output/analysis_b.md`, §2 |
| Step 3 tool | `automation/` (`python automation/demo.py`), §3 |
| Work log | `WORKLOG.md` |
| Plan and task understanding | `Task_Understanding_and_Plan.docx` |
