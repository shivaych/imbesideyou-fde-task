"""Run the segmenter on all of Dataset A and score it against the cleaned GT.

Usage:  PYTHONIOENCODING=utf-8 python scripts/evaluate_a.py [--verbose] [--session SES]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from procmine import DATASET_A  # noqa: E402
from procmine.gt import KNOWN_DEFECTS, load_gt  # noqa: E402
from procmine.loader import list_sessions, load_session  # noqa: E402
from procmine.scorer import Scorer  # noqa: E402
from procmine.segmenter import Params, segment_session  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--session")
    a = ap.parse_args()

    sc_all, sc_clean = Scorer(), Scorer()
    params = Params()
    for sdir in list_sessions(DATASET_A):
        if a.session and sdir.name != a.session:
            continue
        ses = load_session(sdir)
        gt = load_gt(sdir)
        segs = segment_session(ses, params)
        sc_all.add(ses.session_id, segs, gt)
        if ses.session_id not in KNOWN_DEFECTS:
            sc_clean.add(ses.session_id, segs, gt)
        if a.verbose:
            r = sc_all.per_session[ses.session_id]
            flag = "" if abs(r["n_pred"] - r["n_gt"]) <= 1 else "  <-- count mismatch"
            if ses.session_id in KNOWN_DEFECTS:
                flag += "  [known data defect]"
            print(f"{ses.session_id:42} pred={r['n_pred']:3} gt={r['n_gt']:3} "
                  f"b@2={r['b@2']:3} b@5={r['b@5']:3} iou={r['seg_hits']:3}{flag}")
    print(f"\nSUMMARY  {'all 63':>10} {'clean 60':>10}")
    s_all, s_clean = sc_all.summary(), sc_clean.summary()
    for k in s_all:
        print(f"  {k:24} {s_all[k]:>10} {s_clean.get(k, ''):>10}")
    print("\nLabel -> GT code confusion (clean sessions, top codes per label):")
    for lab, c in sorted(sc_clean.confusion().items()):
        print(f"  {lab:24} {dict(c.most_common(4))}")


if __name__ == "__main__":
    main()
