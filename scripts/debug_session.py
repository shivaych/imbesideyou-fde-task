"""Align predicted segments with GT for one Dataset A session and show the misses.

Usage:  PYTHONIOENCODING=utf-8 python scripts/debug_session.py <session_id> [--all]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from procmine import DATASET_A  # noqa: E402
from procmine.gt import load_gt  # noqa: E402
from procmine.loader import load_session  # noqa: E402
from procmine.scorer import match_segments  # noqa: E402
from procmine.segmenter import Params, segment_session  # noqa: E402
from procmine.signals import extract_signals  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("session")
    ap.add_argument("--all", action="store_true", help="show matched rows too")
    a = ap.parse_args()
    sdir = DATASET_A / a.session
    ses = load_session(sdir)
    gt = load_gt(sdir)
    segs = segment_session(ses, Params())
    origin = ses.events[0]["timestamp_ms"] / 1000
    pairs = match_segments(segs, gt)
    m_seg = {id(s): x for s, x in pairs}
    m_gt = {id(x): s for s, x in pairs}

    sigs = extract_signals(ses.events)
    import collections
    print("signals:", collections.Counter((s.kind, "+".join(sorted(s.sources))) for s in sigs))
    print(f"pred={len(segs)} gt={len(gt)} matched={len(pairs)}\n")
    print(f"{'GT start':>8} {'GT end':>8} code case            | {'pred st':>8} {'pred end':>8} label                  d_start  note")
    rows = []
    for x in gt:
        s = m_gt.get(id(x))
        rows.append((x.start.timestamp(), x, s))
    for s in segs:
        if id(s) not in m_seg:
            rows.append((s.start, None, s))
    rows.sort(key=lambda r: r[0])
    for t, x, s in rows:
        if x is not None and s is not None:
            if not a.all and abs(s.start - x.start.timestamp()) <= 2:
                continue
            d = s.start - x.start.timestamp()
            print(f"{x.start.timestamp() - origin:8.1f} {x.end.timestamp() - origin:8.1f} {x.code}    {x.case_id:15} | "
                  f"{s.start - origin:8.1f} {s.end - origin:8.1f} {s.label:22} {d:+7.1f}  {s.meta.get('case_id')} {s.meta.get('sources')}")
        elif x is not None:
            print(f"{x.start.timestamp() - origin:8.1f} {x.end.timestamp() - origin:8.1f} {x.code}    {x.case_id:15} | "
                  f"{'MISSED':>8}")
        else:
            print(f"{'':8} {'':8} {'':4} {'':15} | {s.start - origin:8.1f} {s.end - origin:8.1f} {s.label:22} "
                  f"EXTRA   {s.meta.get('case_id')} row_t={s.meta.get('row_t') - origin:.1f} {s.meta.get('sources')}")


if __name__ == "__main__":
    main()
