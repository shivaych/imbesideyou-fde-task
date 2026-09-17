"""Follow-up boundary analysis (Dataset A):

1. app_switch *bursts* (>=5 app_switch events within 1.5 s) — how well does the first
   event of a burst mark a GT start?
2. Where do gt_manifest noise_blocks sit — inside an execution or in a gap?
3. L2-only skeleton: the sequence of browser mouse_click target names around a GT
   start, and the placeholder text -> (port,page) table.
4. Executions with 0 row clicks (L3 sessions) — what are they?

Usage:  PYTHONIOENCODING=utf-8 python scripts/boundary_stats2.py
"""
from __future__ import annotations

import bisect
import collections
import json
import re
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from procmine import DATASET_A  # noqa: E402
from procmine.gt import load_gt  # noqa: E402
from procmine.loader import active_app, list_sessions, load_session, portal_page  # noqa: E402

ROW_RE = re.compile(r"#(\w+)-row-([A-Z]+-\d+-\d+)")
BROWSERS = {"chrome.exe", "msedge.exe"}
CODE_OF = {}  # (port,page) -> code, filled from GT dominant mapping (Day 1 finding)
for i, port in enumerate(("5122", "5123", "5124")):
    for j, page in enumerate(("resident-tax", "payroll-items", "leave-applications",
                              "social-insurance", "onboarding")):
        CODE_OF[(port, page)] = "ABCDEFGHIJKLMNO"[i * 5 + j]


def bursts(events, min_n=5, window=1.5):
    ts = [e["timestamp_ms"] / 1000 for e in events if e["event_type"] == "app_switch"]
    out, i = [], 0
    while i < len(ts):
        j = i
        while j + 1 < len(ts) and ts[j + 1] - ts[j] <= 0.4:
            j += 1
        if j - i + 1 >= min_n and ts[j] - ts[i] <= window:
            out.append((ts[i], ts[j], j - i + 1))
        i = j + 1
    return out


def main() -> None:
    off_burst, starts_with_burst = [], 0
    burst_not_at_start = 0
    noise_pos = collections.Counter()
    placeholder_code = collections.defaultdict(collections.Counter)
    l2_seq = collections.Counter()
    zero_row = collections.Counter()
    n_starts = 0

    for sdir in list_sessions(DATASET_A):
        ses = load_session(sdir)
        gt = load_gt(sdir)
        has_l3 = any(e["layer"] == "L3" for e in ses.events)
        starts = [x.start.timestamp() for x in gt]
        n_starts += len(starts)

        # 1. bursts
        bs = bursts(ses.events)
        b_starts = [b[0] for b in bs]
        for s in starts:
            i = bisect.bisect_left(b_starts, s - 1.0)
            if i < len(b_starts) and b_starts[i] - s <= 1.0:
                starts_with_burst += 1
                off_burst.append(b_starts[i] - s)
        for b in b_starts:
            i = bisect.bisect_left(starts, b - 1.0)
            if not (i < len(starts) and abs(starts[i] - b) <= 1.0):
                burst_not_at_start += 1

        # 2. noise blocks
        man = json.loads((sdir / "gt_manifest.json").read_text(encoding="utf-8"))
        for nb in man.get("noise_blocks", []):
            t = datetime.fromisoformat(nb["ts"]).astimezone(timezone.utc)
            inside = [x for x in gt if x.start <= t <= x.end]
            noise_pos[(nb["type"], "inside" if inside else "gap")] += 1

        # 3. L2 click skeleton + placeholders
        clicks = [(e["timestamp_ms"] / 1000, ((e["payload"].get("target_field") or {}).get("name") or "").strip())
                  for e in ses.events
                  if e["event_type"] == "mouse_click" and active_app(e) in BROWSERS]
        for x in gt:
            s, e = x.start.timestamp(), x.end.timestamp()
            names = [n for t, n in clicks if s <= t <= e]
            kinds = []
            for n in names:
                if n.endswith("…") or "入力してください" in n:
                    kinds.append("NOTE")
                    placeholder_code[n][x.code] += 1
                elif n == "content":
                    kinds.append("OK")
                elif n:
                    kinds.append("row")
                else:
                    kinds.append("?")
            l2_seq[" ".join(kinds)] += 1

        # 4. zero-row-click executions
        if has_l3:
            row_ts = [e["timestamp_ms"] / 1000 for e in ses.events if e["event_type"] == "browser_click"
                      and ROW_RE.search((e["payload"].get("element") or {}).get("css_selector") or "")]
            for x in gt:
                n = sum(1 for r in row_ts if x.start.timestamp() <= r <= x.end.timestamp())
                if n == 0:
                    zero_row[f"phase={x.phase} dur={'<10s' if x.duration_s < 10 else '>=10s'}"] += 1

    print(f"GT starts: {n_starts}; with an app_switch burst starting within [-1,+1]s: "
          f"{starts_with_burst} ({starts_with_burst / n_starts:.0%})")
    if off_burst:
        print(f"  offset burst_start - gt_start: median={statistics.median(off_burst):.2f}s "
              f"p10={sorted(off_burst)[len(off_burst)//10]:.2f} p90={sorted(off_burst)[9*len(off_burst)//10]:.2f}")
    print(f"  bursts NOT within 1s of a GT start: {burst_not_at_start}")
    print(f"\nNoise blocks position: {dict(noise_pos)}")
    print("\nL2 browser-click skeleton per execution (top 12):")
    for k, v in l2_seq.most_common(12):
        print(f"  {v:5}  {k}")
    print("\nPlaceholder -> process code (L2 target_field.name of the note click):")
    for ph, c in sorted(placeholder_code.items(), key=lambda kv: -sum(kv[1].values())):
        print(f"  {sum(c.values()):4}  {dict(c.most_common(3))}  {ph[:40]}")
    print(f"\nExecutions with 0 row clicks in L3 sessions: {dict(zero_row)}")


if __name__ == "__main__":
    main()
