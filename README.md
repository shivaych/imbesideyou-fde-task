# From Operation Logs to an Automation Proposal

Submission for the I'm Beside You FDE intern selection task.

| | |
|---|---|
| **Name** | Shivansh Chaudhary |
| **University** | Indian Institute of Technology Kharagpur |
| **Department / major** | Architecture and Regional Planning |
| **Email (as on the application)** | shvnsharya@kgpian.iitkgp.ac.in |

The original assignment text is in [`TASK_BRIEF.md`](TASK_BRIEF.md); the data
specification is in [`DATA_SCHEMA.md`](DATA_SCHEMA.md).

## What is in here

| deliverable | file |
|---|---|
| Final report (Step 2 analysis, priorities, Step 3 choices, risks, time allocation) | [`REPORT.md`](REPORT.md) |
| Work log, day by day, including how AI was used | [`WORKLOG.md`](WORKLOG.md) |
| Step 1 output for Dataset B (691 segments, 13 process labels) | [`segments.jsonl`](segments.jsonl) |
| Step 3 prototype: definition-driven case runner + mock portal | [`automation/`](automation/) |
| Plan and task understanding written before starting | `Task_Understanding_and_Plan.docx` |

## In one paragraph

Every portal case in the logs is done with the same three clicks: a table row, the
note box, OK. A rule-based segmenter (`procmine/`) anchors on those clicks, merged
from the browser-extension and Windows layers so it survives when one layer drops
out, and labels each segment from the portal page, the note text and the OK button's
batch id. On the 60 usable Dataset A sessions it reaches start-boundary F1 0.989
(±2 s) with label purity 0.996. Applied to Dataset B it shows four operators doing
thirteen processes, of which four share one shape (look up a reference, compare,
write a templated note, submit) and take 41 % of processing time. Invoice approval
is the first target; the prototype is a Python + Playwright runner driven by one
JSON definition per process, with purchase orders as the second definition, a review
queue for every case it does not approve, and an audit log.

## Layout

```
procmine/          loader, ground-truth cleaner, signals, segmenter, scorer, B labelling
scripts/           evaluate_a.py (Step 1 accuracy), segment_b.py, analyze_b.py, validate_segments.py, ...
output/            analysis_b.md / .json (Step 2 tables), audit logs and review queues from the demo
automation/        case_runner.py, process_defs/*.json, reference/*.csv, mock_portal/, demo.py
segments.jsonl     Step 1 deliverable
```

## Running it

```
pip install -r requirements.txt
python -m playwright install chromium

python automation/demo.py                        # Step 3 demo against the mock portal (headless)
python automation/demo.py --headed               # watch the browser
python automation/demo.py --on-flag submit_hold  # alternative policy for flagged cases

python scripts/validate_segments.py              # checks segments.jsonl
python scripts/evaluate_a.py                     # Step 1 accuracy on Dataset A (needs the data)
python scripts/analyze_b.py                      # Step 2 tables (needs the data)
```

The datasets (~10 GB) are not committed. The scripts expect `dataset_a/` and
`dataset_b/` in the repo root; `scripts/merge_split_downloads.py` assembles them from
the split zips. On Windows run Python with `PYTHONIOENCODING=utf-8`.
