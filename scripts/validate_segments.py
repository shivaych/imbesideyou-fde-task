"""Check segments.jsonl against the README format before submission.

- one JSON object per line with exactly session_id / start / end / label
- session_id is a dataset_b session directory
- ISO-8601 UTC timestamps ending in Z, start < end, inside the session's recording
- no overlapping segments within a session

Usage:  python scripts/validate_segments.py [segments.jsonl]
"""
from __future__ import annotations

import collections
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from procmine import DATASET_B, ROOT  # noqa: E402
from procmine.loader import list_chunks, read_jsonl  # noqa: E402


def main() -> None:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "segments.jsonl"
    have_data = DATASET_B.is_dir()
    sessions: set[str] = set()
    spans = {}
    if have_data:
        sessions = {p.name for p in DATASET_B.iterdir() if p.is_dir() and p.name.startswith("ses_")}
        for s in sessions:
            evs = [e for c in list_chunks(DATASET_B / s) for e in read_jsonl(c / "events.jsonl")]
            spans[s] = (min(e["timestamp_ms"] for e in evs) / 1000, max(e["timestamp_ms"] for e in evs) / 1000)
    else:
        print("dataset_b/ not present: format and overlap checks only (session coverage and recording spans skipped)")
    errors = []
    by_ses = collections.defaultdict(list)
    n = 0
    for i, line in enumerate(path.open(encoding="utf-8"), 1):
        line = line.strip()
        if not line:
            continue
        n += 1
        o = json.loads(line)
        if set(o) != {"session_id", "start", "end", "label"}:
            errors.append(f"line {i}: keys {sorted(o)}")
            continue
        if have_data and o["session_id"] not in sessions:
            errors.append(f"line {i}: unknown session {o['session_id']}")
            continue
        for k in ("start", "end"):
            if not o[k].endswith("Z"):
                errors.append(f"line {i}: {k} not UTC Z")
        t0 = datetime.fromisoformat(o["start"].replace("Z", "+00:00")).timestamp()
        t1 = datetime.fromisoformat(o["end"].replace("Z", "+00:00")).timestamp()
        if not t0 < t1:
            errors.append(f"line {i}: start >= end")
        if have_data:
            lo, hi = spans[o["session_id"]]
            if t0 < lo - 5 or t1 > hi + 5:
                errors.append(f"line {i}: outside recording span")
        if not o["label"] or not isinstance(o["label"], str):
            errors.append(f"line {i}: empty label")
        by_ses[o["session_id"]].append((t0, t1, o["label"]))
    for s, segs in by_ses.items():
        segs.sort()
        for (a0, a1, _), (b0, b1, _) in zip(segs, segs[1:]):
            if b0 < a1 - 0.001:
                errors.append(f"{s}: overlap at {a1:.1f}/{b0:.1f}")
    labels = collections.Counter(l for segs in by_ses.values() for _, _, l in segs)
    covered = f"{len(by_ses)}/{len(sessions)} sessions covered" if have_data else f"{len(by_ses)} sessions"
    print(f"{n} segments, {covered}, {len(labels)} labels")
    missing = sessions - set(by_ses)
    if missing:
        print("sessions without segments:", sorted(missing))
    if errors:
        print(f"{len(errors)} problems:")
        for e in errors[:30]:
            print("  ", e)
        sys.exit(1)
    print("OK")


if __name__ == "__main__":
    main()
