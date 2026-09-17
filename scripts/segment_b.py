"""Step 1 deliverable: apply the segmenter to Dataset B and write segments.jsonl.

Labels for B are resolved per segment from, in priority order:
  1. the process marker in the note text (L2 note-box value / screen text),
  2. the row-name vocabulary (only needed on hr/payroll-items, shared by P1 and P4),
  3. the batch-id prefix (P2..P13) on the OK click,
  4. the (portal, page) default.

Also writes output/segments_b_detail.jsonl with the evidence used (for Step 2).

Usage:  PYTHONIOENCODING=utf-8 python scripts/segment_b.py
"""
from __future__ import annotations

import collections
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from procmine import DATASET_B, ROOT  # noqa: E402
from procmine.labels import b_label, b_prefix_of_case, b_prefix_of_note, b_prefix_of_row  # noqa: E402
from procmine.loader import list_sessions, load_session  # noqa: E402
from procmine.segmenter import Params, segment_session  # noqa: E402
from procmine.signals import extract_signals  # noqa: E402

OUT = ROOT / "output"


def iso(t: float) -> str:
    return datetime.fromtimestamp(t, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main() -> None:
    OUT.mkdir(exist_ok=True)
    f_seg = (ROOT / "segments.jsonl").open("w", encoding="utf-8")
    f_det = (OUT / "segments_b_detail.jsonl").open("w", encoding="utf-8")
    counts = collections.Counter()
    evidence = collections.Counter()
    per_session = {}
    for sdir in list_sessions(DATASET_B):
        ses = load_session(sdir)
        segs = segment_session(ses, Params())
        sigs = extract_signals(ses.events)
        per_session[ses.session_id] = len(segs)
        for s in segs:
            inside = [x for x in sigs if s.start <= x.t <= s.end]
            prefix = next((b_prefix_of_note(x.text) for x in inside if x.kind == "note" and b_prefix_of_note(x.text)), None)
            how = "note_text"
            portal, page = s.label.split(":")
            if prefix is None and (portal, page) == ("hr", "payroll-items"):
                prefix = next((b_prefix_of_row(x.text) for x in inside if x.kind == "row" and b_prefix_of_row(x.text)), None)
                how = "row_vocab"
            if prefix is None:
                prefix = next((b_prefix_of_case(x.case_id) for x in inside if b_prefix_of_case(x.case_id)), None)
                how = "case_id" if prefix else "page_default"
            label = b_label(prefix, portal, page)
            evidence[how] += 1
            counts[label] += 1
            f_seg.write(json.dumps({"session_id": s.session_id, "start": iso(s.start), "end": iso(s.end),
                                    "label": label}, ensure_ascii=False) + "\n")
            f_det.write(json.dumps({
                "session_id": s.session_id, "start": iso(s.start), "end": iso(s.end), "label": label,
                "duration_s": round(s.end - s.start, 1), "prefix": prefix, "evidence": how,
                "portal": portal, "page": page,
                "case_ids": sorted({x.case_id for x in inside if x.case_id}),
                "note": next((x.text for x in inside if x.kind == "note" and x.text), None),
                "n_row": sum(1 for x in inside if x.kind == "row"),
                "n_note": sum(1 for x in inside if x.kind == "note"),
                "n_ok": sum(1 for x in inside if x.kind == "ok"),
            }, ensure_ascii=False) + "\n")
    f_seg.close(); f_det.close()
    print("segments per session:", per_session)
    print("total segments:", sum(per_session.values()))
    print("label evidence:", dict(evidence))
    print("labels:")
    for lab, n in counts.most_common():
        print(f"  {n:4}  {lab}")


if __name__ == "__main__":
    main()
