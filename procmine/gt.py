"""Ground truth (Dataset A) reader and cleaner.

What we found in the raw GT (census over all 63 sessions, see WORKLOG Day 1):
- gt_manifest.json `processes[].executions[]` lists 2,009 executions; their start_ts
  match gt.jsonl `process_started`/`process_resumed` timestamps exactly (0 mismatches),
  so the manifest is the primary source and gt.jsonl is used only to fill gaps.
- 257 executions (12.8%) have end_ts = null.  In every such case the next GT boundary
  after the start is a `process_started` or `process_resumed` of another execution,
  i.e. the worker moved straight on and no `process_switched_out` was written.
  -> end_ts := timestamp of the next boundary (or session end if none).
- 190 executions are phase 2 of a split (suspended + resumed) case.  Each phase is kept
  as its own execution (own start/end) but tagged with split_id/phase so that a
  segmenter can be scored either per-phase or per-case.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


# Sessions whose recording and ground truth cannot be reconciled (found Day 1, see WORKLOG).
# They are kept in the "all 63" score but excluded from tuning / the "clean" score.
KNOWN_DEFECTS = {
    "ses_20260701-054901-LAPTOP-R36BQBTE":
        "gt.jsonl is from a different run (run 111912 / 購買部): the code sequence never "
        "aligns with the recording at any time shift; no other session's GT matches either",
    "ses_20260701-152030-CHAITANYA0BCF":
        "recording stops after 569 s (no session_end): 21 of 32 GT executions lie outside it",
    "ses_20260701-043922-SIDDHIGUPTAB00B":
        "all mouse/browser click events are missing between t≈496 s and t≈2137 s while "
        "keystrokes and app switches continue (30 of 41 executions have no click)",
}


@dataclass(frozen=True)
class Execution:
    session_id: str
    code: str            # process code A..O
    name: str            # Japanese family_name
    domain: str
    variant: str | None
    case_id: str
    start: datetime
    end: datetime
    end_was_null: bool
    split_id: str | None
    phase: int
    exec_id: str

    @property
    def duration_s(self) -> float:
        return (self.end - self.start).total_seconds()


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s).astimezone(timezone.utc)


def load_gt(session_dir: Path) -> list[Execution]:
    manifest = json.loads((session_dir / "gt_manifest.json").read_text(encoding="utf-8"))
    session_end = _ts(manifest["session"]["end_ts"])

    raw = []
    for proc in manifest["processes"]:
        for e in proc["executions"]:
            raw.append((proc, e))
    raw.sort(key=lambda pe: pe[1]["start_ts"])

    # boundaries = every execution start, used to close executions with null end_ts
    starts = sorted(_ts(e["start_ts"]) for _, e in raw)

    out: list[Execution] = []
    for proc, e in raw:
        start = _ts(e["start_ts"])
        if e["end_ts"] is not None:
            end, was_null = _ts(e["end_ts"]), False
        else:
            later = [t for t in starts if t > start]
            end, was_null = (later[0] if later else session_end), True
        out.append(Execution(
            session_id=session_dir.name,
            code=proc["code"],
            name=proc["family_name"],
            domain=proc["domain"],
            variant=e.get("variant"),
            case_id=e["case_id"],
            start=start,
            end=end,
            end_was_null=was_null,
            split_id=e.get("split_id"),
            phase=e.get("phase", 1),
            exec_id=e["exec_id"],
        ))
    out.sort(key=lambda x: x.start)
    return out


def load_gt_meta(session_dir: Path) -> dict:
    """Operator / department / noise info from the run_config line of gt.jsonl."""
    with (session_dir / "gt.jsonl").open(encoding="utf-8") as fh:
        first = json.loads(fh.readline())
    assert first["event"] == "run_config", session_dir
    return {k: first.get(k) for k in ("operator", "operator_dept", "machine_id", "n_procs",
                                       "noise_rate", "noise_blocks", "dwell_scale")}
