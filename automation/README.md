# Case runner — definition-driven portal automation (Step 3 prototype)

```
automation/
  case_runner.py            the engine: open row -> read fields -> look up reference -> rule -> note -> OK / park
  process_defs/             one JSON definition per business process
    fin_invoice_approval.json     請求書承認  (fully implemented target)
    fin_purchase_order_mgmt.json  発注管理    (second definition: proves the shared foundation)
  reference/                reference tables (converted from the Word documents the workers consult)
  mock_portal/              stand-in for the client's 財務会計システム (DOM contract taken from the logs)
  demo.py                   one-command demo
```

## Run the demo

```
pip install playwright && python -m playwright install chromium
python automation/demo.py                        # headless, flagged cases are parked
python automation/demo.py --headed               # watch the browser click through the cases
python automation/demo.py --on-flag submit_hold  # flagged cases get the 要確認 note submitted instead
```

`demo.py` resets the mock portal to its seed data, empties the review queues, runs both
definitions, prints the portal state afterwards and the review queues. Every decision is
written to `output/runs/<process>_<timestamp>.jsonl` (fields read, reference row,
difference, note, action). A case appears on a review queue once, however many runs
saw it.

To run one definition against a portal yourself:

```
python automation/mock_portal/serve.py --reset          # terminal 1
python automation/case_runner.py process_defs/fin_invoice_approval.json --dry-run   # evaluate only
python automation/case_runner.py process_defs/fin_invoice_approval.json             # submit approvals
```

## What a definition contains

| key | meaning |
|---|---|
| `page`, `selectors` | hash route and DOM ids of the page (`#pi-table`, `#pi-note`, `#btn-pi-ok` — exactly as recorded in the logs) |
| `fields` | detail fields to read, with a parser (`yen`, `int`, text) |
| `reference` | CSV table and the field used to look a case up |
| `preconditions` | cheap guards (e.g. only 年間契約 orders are checked automatically) |
| `rule` | `compare` left vs right expression with absolute/relative tolerance |
| `notes` | note templates for approve / flag / missing reference — the same wording the workers use today |
| `on_flag` | what to do with a flagged case: `park` (default; leave the row 未処理 and list it for a person) or `submit_hold` (submit the 要確認 note as workers do now, and list it). `--on-flag` on the command line overrides the definition. |

## What is deliberately *not* automated

- Any case whose rule fails, whose reference is missing, or whose precondition fails
  is **never approved**. Under `park` it stays untouched on the portal; under
  `submit_hold` it is submitted with the hold note the workers write today. Either way
  it goes on the review queue, which is the human's inbox.
- The reference tables are inputs, not outputs: someone owns
  `monthly_fixed_suppliers.csv` (today it is a Word document).
- Login/SSO is out of scope of the prototype (the mock has none); see the report for
  the service-account requirement.

## Mock portal

`mock_portal/serve.py` serves a single-page app with the same hash routes, table/row
ids, note textarea placeholder and OK button ids that appear in the recorded
`browser_click` selectors, and a JSON API that flips a case to 処理済 on submit
(`state.json`, `submissions.jsonl`). It exists only because the real portal is not
reachable from the logs; the definitions' `selectors` block is the part that must be
re-verified against the real portal (see risks in `REPORT.md`).
