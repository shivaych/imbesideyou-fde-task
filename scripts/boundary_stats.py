"""Where do GT boundaries fall relative to observable events?  (Dataset A, all sessions)

For every GT execution start we measure the signed offset (seconds) to:
  - the nearest L3 row click (css_selector like '#xx-row-<case>')  [L3 sessions only]
  - the nearest app_switch into the browser
  - the first event of any kind whose case id (from a row-click selector) equals the
    execution's case id
For every GT execution end: offset to the nearest OK/submit click and to the next
execution's start (gap between cases).
Also summarises what happens in the gaps that the GT assigns to no process (noise).

Usage:  PYTHONIOENCODING=utf-8 python scripts/boundary_stats.py
"""
from __future__ import annotations

import bisect
import collections
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from procmine import DATASET_A  # noqa: E402
from procmine.gt import load_gt  # noqa: E402
from procmine.loader import active_app, list_sessions, load_session, window_title  # noqa: E402

ROW_RE = re.compile(r"#(\w+)-row-([A-Z]+-\d+-\d+)")
BROWSERS = {"chrome.exe", "msedge.exe"}


def nearest(sorted_ts: list[float], t: float) -> float | None:
    if not sorted_ts:
        return None
    i = bisect.bisect_left(sorted_ts, t)
    cands = [sorted_ts[j] for j in (i - 1, i) if 0 <= j < len(sorted_ts)]
    return min(cands, key=lambda c: abs(c - t)) - t


def q(xs, label):
    xs = [x for x in xs if x is not None]
    if not xs:
        print(f"  {label}: n=0")
        return
    xs.sort()
    p = lambda f: xs[min(len(xs) - 1, int(f * len(xs)))]
    print(f"  {label}: n={len(xs)} median={statistics.median(xs):.2f}s  p10={p(.1):.2f} p90={p(.9):.2f}  "
          f"|off|<=2s: {sum(abs(x) <= 2 for x in xs) / len(xs):.0%}  |off|<=5s: {sum(abs(x) <= 5 for x in xs) / len(xs):.0%}")


def main() -> None:
    off_row, off_row_before, off_appsw, off_case_first = [], [], [], []
    off_end_ok, gap_next, gap_next_null = [], [], []
    noise_apps = collections.Counter()
    noise_total = 0.0
    dur_by_code = collections.defaultdict(list)
    n_l3_sessions = 0
    row_clicks_per_exec = []

    for sdir in list_sessions(DATASET_A):
        ses = load_session(sdir)
        gt = load_gt(sdir)
        has_l3 = any(e["layer"] == "L3" for e in ses.events)
        n_l3_sessions += has_l3

        row_ts, ok_ts, appsw_ts = [], [], []
        case_first: dict[str, float] = {}
        for ev in ses.events:
            t = ev["timestamp_ms"] / 1000
            et = ev["event_type"]
            if et == "browser_click":
                sel = (ev["payload"].get("element") or {}).get("css_selector") or ""
                m = ROW_RE.search(sel)
                if m:
                    row_ts.append(t)
                    case_first.setdefault(m.group(2), t)
                if "-ok" in sel or "submit" in sel or "approve" in sel:
                    ok_ts.append(t)
            elif et == "app_switch" and (ev["payload"].get("new_app") or {}).get("process_name") in BROWSERS:
                appsw_ts.append(t)

        for i, x in enumerate(gt):
            s, e = x.start.timestamp(), x.end.timestamp()
            dur_by_code[x.code].append(e - s)
            if has_l3:
                off_row.append(nearest(row_ts, s))
                after = [r for r in row_ts if r >= s - 1]
                off_row_before.append((after[0] - s) if after else None)
                off_end_ok.append(nearest(ok_ts, e))
                if x.case_id in case_first:
                    off_case_first.append(case_first[x.case_id] - s)
                row_clicks_per_exec.append(sum(1 for r in row_ts if s <= r <= e))
            off_appsw.append(nearest(appsw_ts, s))
            if i + 1 < len(gt):
                g = gt[i + 1].start.timestamp() - e
                (gap_next_null if x.end_was_null else gap_next).append(g)
                if g > 3:  # a real gap -> what apps are used in it?
                    noise_total += g
                    for ev in ses.events:
                        t = ev["timestamp_ms"] / 1000
                        if e < t < gt[i + 1].start.timestamp() and ev["event_type"] == "app_switch":
                            noise_apps[(active_app(ev) or "?").replace(".exe", "")] += 1

    print(f"L3 sessions: {n_l3_sessions}/63\n")
    print("Offset of GT START relative to ... (negative = event before GT start)")
    q(off_row, "nearest row click (L3)")
    q(off_row_before, "first row click at/after start (L3)")
    q(off_case_first, "first click on the exec's own case id (L3)")
    q(off_appsw, "nearest app_switch into browser (all)")
    print("\nOffset of GT END relative to ...")
    q(off_end_ok, "nearest OK/submit click (L3)")
    print("\nGap from GT END to next GT START")
    q(gap_next, "end_ts present")
    q(gap_next_null, "end_ts was null (filled)")
    print(f"\nRow clicks per execution (L3): {collections.Counter(row_clicks_per_exec).most_common(8)}")
    print(f"\nApps switched to inside gaps >3s (noise): total gap time {noise_total / 60:.1f} min")
    for app, n in noise_apps.most_common(15):
        print(f"  {app:24} {n}")
    print("\nMedian duration per code (s):",
          {c: round(statistics.median(v)) for c, v in sorted(dur_by_code.items())})


if __name__ == "__main__":
    main()
