# Work log

Daily diary: what I was thinking, what I tried, what did not work, and how I used AI.
(Plan and task understanding: `Task_Understanding_and_Plan.docx`.)

## How AI was used (running note)

- Claude Code (Anthropic) used as a pair-programmer throughout: writing the exploration
  scripts, loader and GT cleaner, drafting this log. All findings below were checked
  by running code against the data, not taken on trust from the model.
- Translation of Japanese process/page names: LLM-assisted, spot-checked against the
  screen text (`context.extracted_text`).

---

## Day 1 — 2026-09-17 — Understand the task, get the data into shape

### Thinking
The task is judged on judgment, not sophistication. Step 1 (segmentation) is the only
automatically graded artifact and feeds everything else, so it gets ~2.5 days. Before any
modelling I want (a) the data in one place, (b) a loader, (c) a *clean* ground truth,
and (d) the key assumption "process = (portal, page)" verified on all 63 sessions.

### Done
- Wrote the task-understanding / plan document (`Task_Understanding_and_Plan.docx`).
- **Merged the split Google-Drive download.** Dataset A arrived as five zips.
  The plan doc assumed all `events.jsonl` were in `-001`; that was wrong — three
  `events.jsonl` (two sessions) were only in `-002`. `scripts/merge_split_downloads.py`
  moves everything into `dataset_a/` + `dataset_b/`, aborting on any conflicting
  duplicate (there were none). Verified: 34,923 + 4,786 files, 63 + 15 sessions,
  117 + 20 chunks with events.
- `procmine/loader.py` — loads a session across chunks, re-sorted by timestamp;
  helper accessors (`portal_page`, `extracted_text`, ...).
- `procmine/gt.py` — ground-truth cleaner (see findings).
- `scripts/sanity_check_a.py` — per-session table + verification of the
  (port, page) ↔ process-code assumption.
- `git init`, `.gitignore` excludes the ~10 GB datasets.

### Findings (all measured, not assumed)
1. **Stray chunk dirs.** 16 sessions in A contain extra `chunk_<HHMM>/` dirs holding
   only screenshots. Real chunks = the 117 with `events.jsonl`. Loader skips the rest.
2. **Ground truth.** `gt_manifest.json` lists 2,009 executions and its start times match
   `gt.jsonl` exactly (0 mismatches), so the manifest is the primary GT source.
   257 executions (12.8 %) have `end_ts = null`; in *every* case the next GT boundary
   after the start is another `process_started`/`process_resumed`, so
   `end := next boundary` is the cleaning rule. 190 executions are phase 2 of a
   suspended/resumed case (99 suspensions) — kept as separate executions tagged with
   `split_id`/`phase`.
3. **Browser-extension (L3) coverage is not universal.** 7/63 sessions in A (all from
   machine `LAPTOP-R36BQBTE`) have zero L3 events; B has L3 in 14/15 sessions.
   Conversely, L2 `active_browser_tab` is rich in A (29k app_switch events carry a URL)
   but sparse in B (370). The segmenter must not depend on either layer alone.
4. **The page is a hash route** (`http://127.0.0.1:5122/#/resident-tax`). L2
   `active_browser_tab.url` strips the hash (port only) and is sometimes stale.
   Reliable page sources: L3 `payload.url`; and the address bar text inside
   `context.extracted_text` on `app_switch` events — this works even in L3-less sessions.
5. **Process = (portal port, page) confirmed on all of A.** Each of the 15 codes has a
   unique dominant (port, page): A..E = 5122 × {resident-tax, payroll-items,
   leave-applications, social-insurance, onboarding}, F..J the same pages on 5123,
   K..O on 5124. Dominant share of URL-bearing events inside an execution is 67–86 %;
   the remainder is on other pages — to be investigated on Day 2 (stale context vs.
   genuine cross-portal look-ups vs. GT end-time slop, especially for null-end cases).
6. **Case IDs are in the DOM.** Row clicks look like `#la-row-SUP-181750-001 > td:nth-of-type(4)`;
   the id prefix (`rt`, `pi`, `la`, `si`, `ob`) encodes the page and the suffix is the
   case id. This is a direct execution-boundary signal where L3 exists.
   `css_selector` sits under `payload.element`, not `payload.element.selector`.
7. `extracted_text` is a *stringified Python dict*, not JSON — parse with `ast.literal_eval`.
8. Windows: must set `PYTHONIOENCODING=utf-8` or any print of Japanese text crashes.

### Afternoon — Phase 1 exploration (timelines next to GT, all 63 sessions)
Tools: `scripts/explore_timeline.py` (GT boundaries interleaved with events),
`scripts/boundary_stats.py`, `scripts/boundary_stats2.py`.

9. **GT is a contiguous partition.** End of execution *i* == start of *i+1* in 97 % of
   pairs (gap 0.00 s); "noise blocks" listed in gt_manifest (SSO re-login, Teams,
   email, OneNote — 122 of them) sit *inside* the surrounding execution in 118 cases.
   A suspended/resumed case is simply two consecutive executions with different case
   ids. => The problem is **detect starts + label**; ends follow.
10. **Execution skeleton** (both datasets): [switch/navigate to page] → click a table
    row → optional side-app work (Word manual / Excel / Notepad memo, copy) → click the
    note box → paste → click OK → idle until next. Median 25–40 s (I = 74 s).
11. **GT start is 3–5 s *before* the row click** (median 4.6 s, never within 2 s).
    In 59 % of starts a burst of ~13 `app_switch` events within <1 s begins 0.17 s
    after the GT start; but 2,220 similar bursts happen mid-execution (switching to
    Word/Notepad), so a burst alone is not a boundary. Row click − ~3.5 s (no burst) or
    burst start (burst directly before the row click) are the candidates to tune.
12. **GT end vs. OK click is loose** (median −3 s, p10 −159 s): long idles after OK
    belong to the current execution, consistent with (9).
13. **L2 `mouse_click.payload.target_element`** carries the skeleton without the
    extension: `control_type=DataItem` + `name`=cell text (row click; in B the name is
    the case id `P6-07010448-012`), `control_type=Edit` + `automation_id=xx-note`
    (note box; `value` = the typed note), `class_name=content` (OK area). L3 and L2
    fire for the same physical click ~50 ms apart → merge, prefer L3 fields.
14. **Dataset B**: same three portals on ports 5132/5133/5134, Edge instead of Chrome,
    12 (port,page) combos seen, `#btn-xx-ok` buttons, row selectors are positional
    (`#pi-table > tbody > tr:nth-of-type(n)`) so the case id must come from the L2 name.
    `extracted_text` shows Word manuals (契約解除手続き, 入社チェックリスト, 業務委託報酬支払規程 …),
    Notepad memos with `P1-…` case ids, and completion toasts (入社照合完了, 福利厚生申請処理完了 …)
    that name the real process — the labelling signal for B.
15. Only 32 L2 events in B carry an address-bar URL in `extracted_text` (vs. thousands
    in A) — B must rely on L3 URLs + note-box prefix + window title for the page.

### Evening — Phase 2: scorer + rule-based segmenter (Step 1 on A)
Code: `procmine/signals.py` (row / note / OK / nav signals merged from L3 and L2),
`procmine/segmenter.py`, `procmine/scorer.py`, `scripts/evaluate_a.py`,
`scripts/debug_session.py` (pred-vs-GT alignment per session).

Scorer views (no tolerance is given, so several are reported): start-boundary P/R/F1
at ±2/5/10 s, segment F1 with IoU ≥ 0.5, and label purity/completeness (predicted
label ↔ GT code majority mapping).

| version | change | clean-60 F1@2s | F1@5s | seg-IoU F1 | purity |
|---|---|---|---|---|---|
| v0 | row click − 3.5 s or burst start; end = next start; label = vote on (port,page) | 0.983 | 0.985 | 0.968 | 0.996 |
| v0 + lead 4.0 | GT start precedes the row click by 4.6 s median (p10 3.0, p90 5.6) | 0.983 | 0.987 | 0.968 | 0.996 |
| v1 | + nav fallback anchors, + peek rule, + same-case re-click rule, + L2 OK merge | **0.989** | **0.992** | **0.974** | **0.996** |

All 63 sessions (including the three defective ones below): F1@2s 0.956, F1@5s 0.971,
seg-IoU 0.956, purity 0.993, 15 labels ↔ 15 codes.

16. **Three sessions have unusable ground truth or recordings** (`procmine.gt.KNOWN_DEFECTS`):
    `054901`: the GT file is from another run (code sequence never aligns at any
    time shift; no other session's GT matches it either). `152030`: recording stops
    after 569 s, 21/32 executions lie outside it. `043922`: every click event is missing
    for ~1,640 s while keystrokes/app switches continue. They stay in the "all 63" score
    but are excluded from tuning. This is exactly the kind of production risk the
    Step 3 report must anticipate: the agent drops layers silently.
17. **Peeks.** 32 predicted segments were a row click (± note click) with no OK: the
    worker re-opens the case in progress after side-app work, or opens another row and
    abandons it. GT folds 26/32 into the running execution → rule: an anchor with no OK
    before the next anchor is not an execution (only where OK clicks are being recorded).
    The extreme case is a 170 s "peek" of an order row inside a 249 s inventory execution.
18. **GT gaps.** 43 pairs (2 %) have a gap > 3 s between executions; they are almost all
    pure idle after the OK, and GT ends the execution at OK + 1.6 s there, whereas the
    same idle after other OKs is inside the execution (end − OK up to 28 s at p90).
    Indistinguishable from the events; accepted as the residual error on ends.
19. **Only 3 GT executions in the 60 clean sessions have no detectable row click.**
20. **Dataset B's OK button** is recorded by L2 as a `DataItem` whose name is the batch
    id (`P6-07010448-012`) at the same instant as the L3 `#btn-pi-ok` click — it is not
    a row. B executions are row → note → OK in ~12 s (median), ~45 per session.

### Did not work / dead ends
- First version of the page detector used `urlparse().path` — always `/` because the
  route is in the fragment. Cost ~20 minutes; fixed with a regex on `#/<page>`.
- The plan doc's "everything important is in -001" was a wrong shortcut; only a full
  merge with conflict detection is safe.

### Next (Day 2)
- Study 2–3 sessions by hand next to the GT: where exactly is the boundary relative to
  the first row click / app switch? What does a noise block look like in the events?
- Build the scorer first (boundary hits within ±N s, label consistency), then the
  rule-based segmenter v0: segment = row click → OK click on the same (port, page).
