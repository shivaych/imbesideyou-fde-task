"""Definition-driven portal case runner (Step 3 prototype).

One shared engine; one JSON definition per business process (process_defs/*.json).
For every pending row on the process's page it:

    open row -> read the detail fields -> look up the reference table -> apply the
    rule -> write the templated note -> click OK          (approve)
                                     -> park it on the review queue      (flag)

Everything it does is written to an audit log (output/runs/<name>_<timestamp>.jsonl)
and flagged cases to output/runs/review_queue_<name>.csv.  `--dry-run` evaluates every
case and writes the audit log without touching the portal.

Two policies for a flagged case (definition key `on_flag`, overridable with --on-flag):
  park         leave the row untouched (still 未処理) and list it for a person   [default]
  submit_hold  submit the 要確認 note exactly as the workers do today, and list it

Usage:
  python automation/case_runner.py process_defs/fin_invoice_approval.json
         [--base-url http://127.0.0.1:5133] [--dry-run] [--headed] [--limit N]
         [--on-flag park|submit_hold]
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = HERE.parent / "output" / "runs"


# ---------------------------------------------------------------- definitions

def load_def(path: Path) -> dict:
    d = json.loads(path.read_text(encoding="utf-8"))
    ref = d.get("reference")
    if ref:
        rows = list(csv.DictReader((HERE / ref["file"]).open(encoding="utf-8")))
        d["_reference"] = {r[ref["key"]].strip(): r for r in rows}
    return d


def parse_value(raw: str, kind: str | None):
    s = (raw or "").strip()
    if kind == "yen":
        m = re.search(r"-?[\d,]+", s)
        return int(m.group(0).replace(",", "")) if m else None
    if kind == "int":
        m = re.search(r"-?\d+", s.replace(",", ""))
        return int(m.group(0)) if m else None
    if kind == "float":
        m = re.search(r"-?[\d,]*\.?\d+", s)
        return float(m.group(0).replace(",", "")) if m else None
    return s


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def evaluate(d: dict, fields: dict) -> tuple[str, str, dict]:
    """Return (decision, note, evidence).  decision in {approve, flag}."""
    ev: dict = {}
    for pc in d.get("preconditions", []):
        if fields.get(pc["field"]) != pc["equals"]:
            ev["precondition"] = f"{pc['field']}={fields.get(pc['field'])!r} != {pc['equals']!r}"
            return pc.get("else", "flag"), pc.get("note", d["notes"]["flag"]).format(**fields), ev
    ref_row = None
    if d.get("reference"):
        key = str(fields.get(d["reference"]["lookup_field"]) or "").strip()
        ref_row = d["_reference"].get(key)
        ev["reference_key"] = key
        if ref_row is None:
            ev["reference"] = "not found"
            return d["rule"].get("missing_reference", "flag"), d["notes"]["missing_reference"].format(**fields), ev
        ev["reference"] = dict(ref_row)
    rule = d["rule"]
    scope = {**fields, "ref": _Ref(ref_row or {})}
    left = _num(eval(rule["left"], {"__builtins__": {}}, scope))      # noqa: S307 — definitions are trusted config
    right = _num(eval(rule["right"], {"__builtins__": {}}, scope))    # noqa: S307
    ev["left"], ev["right"] = left, right
    if left is None or right is None:
        ev["error"] = "unparseable value"
        return "flag", d["notes"]["flag"].format(**fields), ev
    tol = rule.get("tolerance", 0)
    if rule.get("tolerance_kind") == "relative":
        ok = abs(left - right) <= tol * max(abs(right), 1)
    else:
        ok = abs(left - right) <= tol
    ev["difference"] = left - right
    if ok:
        return "approve", d["notes"]["approve"].format(**fields), ev
    return "flag", d["notes"]["flag"].format(**fields), ev


class _Ref(dict):
    """Attribute access to the reference row with numeric coercion (ref.unit_price)."""
    def __getattr__(self, name):
        v = self.get(name)
        n = _num(v)
        return n if n is not None else v


# ---------------------------------------------------------------- browser driving

def run(d: dict, base_url: str, dry_run: bool, headed: bool, limit: int | None, log) -> dict:
    from playwright.sync_api import sync_playwright

    sel = d["selectors"]
    counts = {"approve": 0, "flag": 0, "skipped": 0, "error": 0}
    review_rows = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=not headed, slow_mo=250 if headed else 0)
        page = browser.new_page()
        page.goto(f"{base_url}/#/{d['page']}")
        page.wait_for_selector(sel["table"])
        processed = 0
        seen: set[str] = set()          # rows already evaluated in this run (parked / dry-run)
        while limit is None or processed < limit:
            rows = page.query_selector_all(sel["rows"])
            pending = [r for r in rows if r.get_attribute(sel["row_status_attr"]) == sel["pending_status"]
                       and r.get_attribute("id") not in seen]
            if not pending:
                break
            row = pending[0]
            row_id = row.get_attribute("id")
            seen.add(row_id)
            row.click()
            page.wait_for_selector(sel["note"])
            fields = {}
            for name, spec in d["fields"].items():
                el = page.query_selector(f"{sel['detail']} {spec['selector']}")
                fields[name] = parse_value(el.inner_text() if el else "", spec.get("type"))
            decision, note, ev = evaluate(d, fields)
            entry = {"ts": datetime.now(timezone.utc).isoformat(), "process": d["name"], "row": row_id,
                     "fields": fields, "decision": decision, "note": note, "evidence": ev, "action": None}
            submit_hold = d.get("on_flag") == "submit_hold"
            if dry_run:
                entry["action"] = "dry-run"
            elif decision == "approve" or submit_hold:
                page.fill(sel["note"], note)
                page.click(sel["ok"])
                # the row must leave the pending state before we continue (idempotency guard)
                page.wait_for_function(
                    "(a) => { const r = document.getElementById(a.id); return !r || r.getAttribute(a.attr) !== a.pending; }",
                    arg={"id": row_id, "attr": sel["row_status_attr"], "pending": sel["pending_status"]}, timeout=5000)
                entry["action"] = "submitted" if decision == "approve" else "submitted (hold note)"
            else:
                entry["action"] = "parked for review"   # untouched on the portal, listed for a person
            if decision != "approve" and not dry_run:
                # either policy: a person must still look at it, so it goes on the queue
                review_rows.append({"process": d["name"], "row": row_id, "action": entry["action"], **fields,
                                    "reason": note, "evidence": json.dumps(ev, ensure_ascii=False)})
            counts[decision] += 1
            log(entry)
            processed += 1
        browser.close()
    return _finish(counts, review_rows)


def _finish(counts, review_rows):
    if review_rows:
        RUNS.mkdir(parents=True, exist_ok=True)
        path = RUNS / f"review_queue_{review_rows[0]['process']}.csv"   # one queue per process (own columns)
        fields = list(review_rows[0].keys())
        existing = []
        if path.exists():
            with path.open(encoding="utf-8", newline="") as fh:
                r = csv.DictReader(fh)
                existing = list(r) if r.fieldnames == fields else []   # older column layout: start over
        # a case is on the queue once, however many runs see it (the demo re-seeds the portal)
        by_row = {r["row"]: r for r in existing}
        for r in review_rows:
            by_row[r["row"]] = r
        with path.open("w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=fields)
            w.writeheader()
            w.writerows(by_row.values())
    return counts


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("definition")
    ap.add_argument("--base-url", default="http://127.0.0.1:5133")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--on-flag", choices=["park", "submit_hold"], help="override the definition's on_flag policy")
    a = ap.parse_args()
    path = Path(a.definition)
    if not path.is_absolute() and not path.exists():
        path = HERE / a.definition
    d = load_def(path)
    if a.on_flag:
        d["on_flag"] = a.on_flag
    RUNS.mkdir(parents=True, exist_ok=True)
    audit = RUNS / f"{d['name']}_{datetime.now().strftime('%Y%m%d-%H%M%S')}.jsonl"
    fh = audit.open("w", encoding="utf-8")

    def log(entry):
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
        print(f"  {entry['row']:22} {entry['decision']:8} {entry['action']:18} {entry['note']}", flush=True)

    print(f"{d['title']}\n  page {d['page']}  base {a.base_url}  {'DRY RUN' if a.dry_run else 'LIVE'}", flush=True)
    t0 = time.time()
    counts = run(d, a.base_url, a.dry_run, a.headed, a.limit, log)
    fh.close()
    print(f"done in {time.time() - t0:.1f}s: {counts}  audit -> {audit.relative_to(HERE.parent)}", flush=True)


if __name__ == "__main__":
    sys.exit(main())
