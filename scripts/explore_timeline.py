"""Print a compact timeline of one Dataset A session: GT boundaries interleaved
with the events that matter for segmentation.

Usage:
  PYTHONIOENCODING=utf-8 python scripts/explore_timeline.py <session_id> [--from SEC] [--to SEC]

Seconds are relative to the first event of the session.
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from procmine import DATASET_A, DATASET_B  # noqa: E402
from procmine.gt import load_gt  # noqa: E402
from procmine.loader import (active_app, extracted_text, load_session, portal_page,  # noqa: E402
                             window_title)

SHOW = {"app_switch", "browser_click", "browser_navigation", "browser_form_input",
        "clipboard_change", "mouse_click", "mouse_double_click", "dialog_opened",
        "dialog_closed", "window_title_change", "shortcut", "session_start", "session_end"}


def describe(ev) -> str:
    et = ev["event_type"]
    p = ev.get("payload", {})
    app = (active_app(ev) or "?").replace(".exe", "")
    pp = portal_page(ev)
    where = f"{pp[0]}/{pp[1]}" if pp else ""
    if et == "app_switch":
        return f"app_switch -> {app:12} {where:24} {window_title(ev) or ''}"[:120]
    if et == "browser_click":
        el = p.get("element") or {}
        return f"  click   {where:24} {el.get('css_selector') or el.get('xpath')}"
    if et == "browser_navigation":
        return f"  nav     {where:24} ({p.get('navigation_type')})"
    if et == "browser_form_input":
        f = p.get("field") or {}
        return f"  input   {where:24} {f.get('css_selector')} via {p.get('input_method')}"
    if et == "clipboard_change":
        return f"  clip    {app:12} len={p.get('text_length')}"
    if et in ("mouse_click", "mouse_double_click"):
        tf = p.get("target_field") or p.get("target_element") or {}
        return f"  {et:12} {app:12} {where:24} {tf.get('name') or tf.get('class_name') or ''}"[:120]
    if et == "shortcut":
        return f"  shortcut {app:12} {p.get('shortcut') or p.get('keys') or p}"[:100]
    if et in ("dialog_opened", "dialog_closed"):
        return f"  {et:14} {app:12} {p.get('title') or p.get('dialog_title') or ''}"[:100]
    if et == "window_title_change":
        return f"  title   {app:12} {p.get('new_title')}"[:100]
    return f"  {et}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("session")
    ap.add_argument("--from", dest="t0", type=float, default=0)
    ap.add_argument("--to", dest="t1", type=float, default=1e9)
    ap.add_argument("--keys", action="store_true", help="also show keystrokes (condensed)")
    ap.add_argument("--dataset", default="a", choices=("a", "b"))
    a = ap.parse_args()

    sdir = (DATASET_A if a.dataset == "a" else DATASET_B) / a.session
    ses = load_session(sdir)
    gt = load_gt(sdir) if (sdir / "gt_manifest.json").exists() else []
    origin = ses.events[0]["timestamp_ms"] / 1000

    rows: list[tuple[float, int, str]] = []
    for x in gt:
        rows.append((x.start.timestamp() - origin, 0,
                     f"▶ GT START {x.code} {x.name} case={x.case_id} var={x.variant} phase={x.phase}"))
        rows.append((x.end.timestamp() - origin, 2,
                     f"■ GT END   {x.code} case={x.case_id}{'  (end was null)' if x.end_was_null else ''}"))
    key_run = 0
    for ev in ses.events:
        t = ev["timestamp_ms"] / 1000 - origin
        if ev["event_type"] == "keystroke":
            key_run += 1
            continue
        if key_run and a.keys:
            rows.append((t - 0.0005, 1, f"  ... {key_run} keystrokes"))
        key_run = 0
        if ev["event_type"] in SHOW:
            rows.append((t, 1, describe(ev)))
        elif extracted_text(ev) and ev["event_type"] != "screenshot_smart":
            rows.append((t, 1, f"  [{ev['event_type']}] text: {extracted_text(ev)[:80]!r}"))
    rows.sort()
    for t, _, s in rows:
        if a.t0 <= t <= a.t1:
            print(f"{t:8.1f}  {s}")


if __name__ == "__main__":
    main()
