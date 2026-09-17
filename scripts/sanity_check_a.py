"""Phase 0/1 sanity check on Dataset A.

For every session: chunks, events, whether L3 (browser extension) events exist,
GT executions (and how many had null end_ts), and the number of distinct portal
pages visited.  Then verifies the key modelling assumption:

    process code  <=>  (portal port, page path)

by attributing every event that carries a URL to the GT execution active at its
timestamp and counting (port, page) -> code co-occurrences.

Usage:  PYTHONIOENCODING=utf-8 python scripts/sanity_check_a.py
"""
from __future__ import annotations

import collections
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from procmine import DATASET_A  # noqa: E402
from procmine.gt import load_gt  # noqa: E402
from procmine.loader import list_sessions, load_session, portal_page  # noqa: E402


def main() -> None:
    co = collections.Counter()          # (port, page, code) -> events
    per_code_pages = collections.defaultdict(collections.Counter)
    print(f"{'session':42} {'chk':>3} {'events':>6} {'L3':>5} {'gt':>3} {'null':>4} {'pages':>5}")
    tot_ev = tot_gt = tot_null = 0
    for sdir in list_sessions(DATASET_A):
        ses = load_session(sdir)
        gt = load_gt(sdir)
        n_l3 = sum(1 for e in ses.events if e["layer"] == "L3")
        pages = set()
        for ev in ses.events:
            pp = portal_page(ev)
            if pp is None or pp[1] is None:   # need the page, not just the port
                continue
            pages.add(pp)
            t = datetime.fromtimestamp(ev["timestamp_ms"] / 1000, tz=timezone.utc)
            active = [x for x in gt if x.start <= t <= x.end]
            if len(active) == 1:
                co[(pp[0], pp[1], active[0].code)] += 1
                per_code_pages[active[0].code][pp] += 1
        n_null = sum(1 for x in gt if x.end_was_null)
        tot_ev += len(ses); tot_gt += len(gt); tot_null += n_null
        print(f"{ses.session_id:42} {len(ses.chunk_ids):>3} {len(ses):>6} {n_l3:>5} {len(gt):>3} {n_null:>4} {len(pages):>5}")
    print(f"\nTOTAL events={tot_ev} gt_executions={tot_gt} null_end={tot_null}")

    print("\n(port, page) -> process code, from URL-bearing events inside GT executions")
    print("code  dominant (port,page)                 share   other pages seen")
    for code in sorted(per_code_pages):
        c = per_code_pages[code]
        (port, page), n = c.most_common(1)[0]
        share = n / sum(c.values())
        others = ", ".join(f"{p[1]}@{p[0]}:{k}" for p, k in c.most_common()[1:4])
        print(f"{code:4}  {page + '@' + port:32} {share:6.1%}   {others}")


if __name__ == "__main__":
    main()
