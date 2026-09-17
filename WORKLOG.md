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
