# Work log

What I was thinking each day, what I tried, what didn't work. The plan and my reading
of the task are in `Task_Understanding_and_Plan.docx`; the numbers all live in
`REPORT.md`. This file is the messy version.

## How I used AI (the brief asks for this)

I used Claude Code (Anthropic, Fable 5.1) as a pair-programmer for basically the whole
build. It wrote the exploration scripts, the loader, the GT cleaner, the segmenter and
scorer, the analysis script, the mock portal and the case runner, and it drafted the
report and this log from my notes and corrections. I decided what to measure, read the
output, and told it when it was wrong — which it was a few times, and those are in here
as dead ends (page in `urlparse().path`, "everything is in -001", the `Group/content`
click in B being the OK button, the P-id rule firing on A's payment rows).

Japanese process names, page names and notes: translated with the model, then I
spot-checked against the actual screen text in `context.extracted_text` so I wasn't
trusting a translation of a translation.

There is no LLM inside the automation tool. Deterministic rules only. That was a
choice, not a limitation — see `REPORT.md` §3.3.

---

## 16 Sep (Tue) — lost day

Brief and the data links arrived. Downloaded the five Google Drive zips (took a while,
~10 GB) and then did nothing with them. Fever, spent the day in bed. Read the README on
my phone twice and that's it. Annoying start given the whole task is about how you
spend seven days, but not much to be done about it.

One thing I did decide while lying there: Step 1 is the only thing that gets scored
automatically and everything else is built on top of it, so it gets the most time.
Tool only needs to be a prototype. Report carries the judgement.

## 17 Sep (Wed) — nearly everything

Woke up around 1 am feeling ok-ish and couldn't sleep, so I started.

### 01:00–02:20 — reading, plan doc
Read the brief properly, opened a few `events.jsonl` by hand, wrote the
task-understanding / plan document. Things I noticed just from looking:

- the portal pages are hash routes (`http://127.0.0.1:5122/#/resident-tax`) so the L2
  tab URL loses the page — it only shows the port
- the L2 tab URL also looks stale sometimes (lags behind the click)
- IDs in B start with `P1-`, `P4-`, `P6-` … something to figure out
- the zips are a split download and the plan doc says "everything important is in
  -001". That turned out to be wrong, see below.

Slept.

### 23:10 — Phase 0, getting the data into one place
Back at it in the evening. Went in the order I'd planned: merge → loader → clean GT →
check the one big assumption ("process = (portal, page)") on all 63 sessions.

- `scripts/merge_split_downloads.py`. Three `events.jsonl` (two sessions) were only in
  `-002`, so "just use -001" would have silently dropped two sessions. The merge aborts
  on any conflicting duplicate; there were none. 34,923 + 4,786 files, 63 + 15
  sessions, 117 + 20 chunks with events.
- 16 sessions in A have extra `chunk_<HHMM>/` dirs that contain only screenshots. Real
  chunks = the ones with an `events.jsonl`. Loader skips the rest.
- `procmine/loader.py` — loads a session across chunks, re-sorts by timestamp.
- GT: `gt_manifest.json` has 2,009 executions and its start times match `gt.jsonl`
  exactly (0 mismatches), so I use the manifest as primary. 257 executions (12.8 %)
  have `end_ts = null`. In every single one of those the next thing in the GT is
  another `process_started` / `process_resumed`, so `end := next boundary` is safe.
  190 are phase 2 of a suspended case (99 suspensions); kept as separate executions
  with a `split_id`/`phase` tag. That's `procmine/gt.py`.
- 7/63 A sessions (all from `LAPTOP-R36BQBTE`) have zero L3 (browser extension)
  events. B has L3 in 14/15. The other way round, L2 `active_browser_tab` is rich in A
  (29k app_switch events carry a URL) and nearly empty in B (370). So the segmenter
  can't lean on either layer alone. This shaped the whole design.
- The address bar text is inside `context.extracted_text` on `app_switch` events, so
  the page is recoverable even in the L3-less sessions. `extracted_text` is a
  stringified Python dict, not JSON — `ast.literal_eval`.
- `scripts/sanity_check_a.py`: (port, page) ↔ process code holds on all of A. 15 codes
  = 5 pages × 3 ports. Dominant share of URL-bearing events inside an execution is
  67–86 %, the rest is on other pages. Wasn't sure yet if that's stale context, real
  cross-portal look-ups, or GT end-time slop.
- Row clicks look like `#la-row-SUP-181750-001 > td:nth-of-type(4)`. The prefix (`rt`,
  `pi`, `la`, `si`, `ob`) is the page and the suffix is the case id. `css_selector`
  sits under `payload.element`, not `payload.element.selector` — cost me a few minutes.
- Windows: `PYTHONIOENCODING=utf-8` or any print with Japanese in it crashes. Put it
  in every command.
- `git init`, datasets in `.gitignore`.

Dead end: first page detector used `urlparse().path`, which is always `/` because the
route is in the fragment. ~20 minutes. Regex on `#/<page>` instead.

### ~23:20 — Phase 1, timelines next to the GT
`scripts/explore_timeline.py` prints GT boundaries interleaved with events;
`boundary_stats.py` / `boundary_stats2.py` for the numbers. Went through all 63.

- GT is basically a contiguous partition. End of execution *i* == start of *i+1* in
  97 % of pairs, gap 0.00 s. The "noise blocks" in the manifest (SSO re-login, Teams,
  email, OneNote — 122 of them) sit *inside* the surrounding execution in 118 cases.
  A suspend/resume is just two consecutive executions with different case ids.
  So the problem is really "detect starts + label"; ends follow.
- Skeleton in both datasets: [switch/navigate to page] → click a row → maybe Word /
  Excel / Notepad → click the note box → paste → OK → idle. Median 25–40 s (I = 74 s).
- GT start is 3–5 s *before* the row click (median 4.6, never within 2 s). 59 % of
  starts have a burst of ~13 `app_switch` events within <1 s beginning 0.17 s after the
  GT start. But 2,220 similar bursts happen mid-execution (going to Word), so a burst
  on its own isn't a boundary.
- GT end vs OK click is loose (median −3 s, p10 −159 s). Long idles after OK belong to
  the current execution. Consistent with the partition thing.
- L2 `mouse_click.payload.target_element` carries the skeleton without the extension:
  `DataItem` + `name`=cell text is the row click (in B the name is the case id
  `P6-07010448-012`), `Edit` + `automation_id=xx-note` is the note box (`value` = the
  typed note), `class_name=content` is the OK area. L3 and L2 fire for the same click
  ~50 ms apart → merge, prefer L3 fields.
- B: same three portals on 5132/5133/5134, Edge not Chrome, 12 (port, page) combos,
  `#btn-xx-ok` buttons, row selectors are positional
  (`#pi-table > tbody > tr:nth-of-type(n)`) so the case id has to come from L2.
  `extracted_text` shows Word manuals (契約解除手続き, 入社チェックリスト,
  業務委託報酬支払規程 …), Notepad memos with `P1-…` ids, and completion toasts
  (入社照合完了, 福利厚生申請処理完了 …) that literally name the process. That's the
  labelling signal for B.
- Only 32 L2 events in B carry an address-bar URL (thousands in A). B has to use L3
  URLs + the note-box prefix + window title.

### ~23:30 — Phase 2, scorer then segmenter (Step 1 on A)
Built the scorer first so I'd have a number before touching the segmenter.
`procmine/signals.py` (row / note / OK / nav merged from L3 and L2),
`procmine/segmenter.py`, `procmine/scorer.py`, `scripts/evaluate_a.py`,
`scripts/debug_session.py` for pred-vs-GT per session.

No tolerance is given so I report a few: start-boundary P/R/F1 at ±2/5/10 s, segment
F1 at IoU ≥ 0.5, label purity/completeness.

| version | change | clean-60 F1@2s | F1@5s | seg-IoU F1 | purity |
|---|---|---|---|---|---|
| v0 | row click − 3.5 s or burst start; end = next start; label = vote on (port, page) | 0.983 | 0.985 | 0.968 | 0.996 |
| v0, lead 4.0 | GT start is 4.6 s before the row click (p10 3.0, p90 5.6) | 0.983 | 0.987 | 0.968 | 0.996 |
| v1 | + nav fallback anchors, + peek rule, + same-case re-click rule, + L2 OK merge | **0.989** | **0.992** | **0.974** | **0.996** |

All 63 (including the three broken ones below): F1@2s 0.956, F1@5s 0.971, seg-IoU
0.956, purity 0.993, 15 labels ↔ 15 codes.

- Three sessions are unusable (`procmine.gt.KNOWN_DEFECTS`). `054901`: the GT file is
  from a different run — the code sequence never aligns at any time shift, and no
  other session's GT matches it either. `152030`: recording stops after 569 s, 21/32
  executions are outside it. `043922`: every click event is missing for ~1,640 s while
  keys and app switches carry on. Kept in the "all 63" number, excluded from tuning.
  Filed this away for the Step 3 risks — the agent drops whole layers silently.
- Peeks: 32 predicted segments were a row click (± note click) with no OK. The worker
  re-opens the case after side-app work, or opens a row and abandons it. GT folds
  26/32 into the running execution → rule: an anchor with no OK before the next anchor
  is not an execution (only where OK clicks are being recorded at all). Worst case a
  170 s "peek" of an order row inside a 249 s inventory execution.
- GT gaps: 43 pairs (2 %) have > 3 s between executions. Almost all pure idle after OK
  where GT ends the execution at OK + 1.6 s, while the same idle after other OKs is
  inside the execution (end − OK up to 28 s at p90). Can't tell those apart from the
  events. Accepted as the residual error on ends.
- Only 3 GT executions in the 60 clean sessions have no detectable row click.
- B's OK button is recorded by L2 as a `DataItem` whose name is the batch id, at the
  same instant as the L3 `#btn-pi-ok` click. Not a row. B executions are
  row → note → OK in ~12 s median, ~45 per session.

Stopped tuning here. Remaining error is smaller than the noise in the GT itself.

### ~23:40 — Phases 3 + 4, B segments and the Step 2 analysis
- Labelling B: the OK button's batch id gives the process for 11 of 13. On
  hr/payroll-items it's always `P4` even for expense cases — 38 segments had a P4 id
  with an expense note. Resolution order ended up: note-text marker → clicked-row
  vocabulary (expense categories vs payroll-change types, disjoint) → OK id → page
  default. Also: the L2 `Group/content` click in B is the note-box area, not the OK.
  I'd assumed the opposite for a bit.
- Note text is empty in 58 % of segments — the box value is read before the paste
  lands. The screen text captured on the note click recovers some. Enough for
  labelling because the row vocabulary covers the rest; a real limitation for anything
  content-based.
- 691 segments, 13 processes, 98 % with exactly one row / note / OK click.
  `scripts/validate_segments.py`: 15/15 sessions, no overlaps, timestamps inside the
  recordings.
- Step 2 (`scripts/analyze_b.py` → `output/analysis_b.md`): 94 % of time inside
  executions; 4 operators, no specialisation; invoice approval / new-hire verification
  / contract management are the top three by time and all lean on Word documents;
  invoice approval has a 42 % hold rate (差異あり要確認); four processes share
  look-up → compare → note → submit (41 % of time).
- Picked invoice approval for Step 3, as a definition on a shared runner so PO /
  expense / inventory can follow. Reasoning in `REPORT.md` §2.3.
- Uncomfortable find: the test harness leaks into the logs. PowerShell windows with
  the generator's script path, and worse, SSO passwords typed in clear text in
  `text_input_complete` on the SSO page. Went into the report as a governance point.

### ~23:45 — Phase 5, the prototype
Read the invoice executions click by click: row → Word (月次定額取引先一覧, five suppliers
with monthly amounts and the written rule "compare INV no., amount and supplier; hold
as 要確認 if different") → sometimes Excel `expense_calc` for the arithmetic → paste one
of exactly two note templates → OK. Purchase orders are the same shape (quantity ×
contract price). So: shared runner + per-process JSON definitions, deterministic,
with a review queue for anything that doesn't pass.

`automation/`: mock portal (DOM contract copied from the recorded selectors),
`case_runner.py` on Playwright, two definitions, reference CSVs converted from the
Word docs, `demo.py`. Playwright + Chromium installed in about a minute. First runner
loop was a mess around parked rows — rewrote it with a "seen" set. One review queue
file per process because the columns differ. Demo: 7/12 invoices approved, 5 parked;
5/8 POs approved, 3 parked; audit logs in `output/runs/`.

Wrote `REPORT.md` §0–§5 and committed everything just before midnight. Six commits,
all within about 45 minutes, because I only started committing once things worked —
in hindsight I should have committed the plan doc in the morning.

Honest note: the whole build was one evening. The signals were much stronger than
the brief made them sound (three fixed clicks per case, stable DOM ids, page in the
hash route). I'd budgeted 2.5 days for Step 1.

Left for tomorrow: read the report cold, try the other flag policy, think about
whether an "assist" definition is worth anything.

## 18 Sep (Thu) — reading it cold

Didn't touch code. Printed the report and read it against the numbers, marking every
sentence that wasn't backed by something I'd actually run.

Cuts and corrections found:
- Summary says "per-process YAML definition". They're JSON. Sloppy.
- §3.3: "DOM ids are stable across all 78 sessions". Not true — 7 A sessions have no
  extension at all, so I never saw a DOM id there. Should be 56/63 and 14/15.
- §3.4 impact: the 58 % / 42 % split is measured, but "review time halves" is a guess
  and it's written as if it were a number. Needs to say so.
- §3.5 quotes "extension disconnected 172 times" and I couldn't find where that came
  from — no script in the repo computes it. Need to recount before it stays.
- §4 still says "will be updated at submission". Obviously.
- §3.2 mentions an "assist mode" for the attestation processes as if it exists. It
  doesn't. Either build it or say clearly it's phase 2.
- The `submit_hold` policy exists in the definition and the runner, but only `park`
  is described anywhere. Untested = doesn't exist.

Decided not to build assist mode. It would be a third definition with no rule and a
document-per-category table, and it doesn't demonstrate anything the two existing
definitions don't. Phase 2, one sentence in the report.

Also decided not to chase the 2 % GT gaps. I can't tell the idle-after-OK cases apart
from the events, and Step 2 only needs totals, so unless the graders' tolerance is
very tight it's wasted effort.

## 19 Sep (Fri) — fixes, second policy, finalising

- Recounted the extension events: `extension_disconnected` 172 in A, 42 in B
  (`extension_connected` 54 / 42). The 172 was right, it just wasn't reproducible.
  Now it is: `scripts/count_extension_events.py`.
- `case_runner.py`: `--on-flag park|submit_hold` overrides the definition. Under
  `submit_hold` a flagged case is submitted with the workers' 要確認 note *and* still
  goes on the review queue — someone still has to look at it, whichever policy.
  `demo.py --on-flag submit_hold`.
- Ran both. `park`: 7/12 + 5/8 processed, 8 rows still 未処理 on the portal, 8 on the
  queues. `submit_hold`: 20/20 processed, same 8 on the queues, same decisions. Which
  one is right depends on whether a hold note actually routes anywhere in the real
  portal — a question for site, not something I can get from the logs. Default stays
  `park` because it changes nothing a person hasn't signed off.
- Found a bug while doing that: the review-queue CSV was appended on every run, so
  re-running the demo listed every parked case twice. The portal was being re-seeded
  but the queue wasn't. Fixed both ways: the demo empties the queues before it starts,
  and the runner now keys the queue by row so a case appears once no matter how many
  runs saw it. Small, but exactly the kind of thing that would bite on the second day
  of a real rollout.
- Report: all the 18 Sep cuts applied. §3.1 describes both policies with the numbers
  above. §3.2 says assist mode is not built. §3.4 separates measured from assumed.
  §4 rewritten with the real timeline including the lost day.
- Re-ran `validate_segments.py` (691 segments, 15/15 sessions, 13 labels, OK) and the
  demo from a clean state. Committing.

What's left is not doable from the logs: the on-site checks in §3.5 (selectors,
detail fields, whether there's an API, who owns the supplier list, what a hold note
does downstream) and a headed walkthrough with the client. I'd rather submit with
those listed as questions than spend the remaining days polishing a mock.
