"""Count browser-extension connect / disconnect events per dataset.

Backs the "extension disconnected 172 times" figure in REPORT.md §3.5.

    PYTHONIOENCODING=utf-8 python scripts/count_extension_events.py
"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TYPES = ("extension_connected", "extension_disconnected")


def main() -> None:
    counts: Counter[tuple[str, str]] = Counter()
    sessions: dict[tuple[str, str], set[str]] = {}
    for ds in ("dataset_a", "dataset_b"):
        for f in (ROOT / ds).glob("*/chunk_*/events.jsonl"):
            session = f.parent.parent.name
            with f.open(encoding="utf-8") as fh:
                for line in fh:
                    if "extension_" not in line:
                        continue
                    try:
                        e = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    t = e.get("type") or e.get("event_type") or ""
                    if t in TYPES:
                        counts[(ds, t)] += 1
                        sessions.setdefault((ds, t), set()).add(session)
    for ds in ("dataset_a", "dataset_b"):
        for t in TYPES:
            n = counts[(ds, t)]
            print(f"{ds:10} {t:24} {n:5}  in {len(sessions.get((ds, t), ())):3} sessions")


if __name__ == "__main__":
    main()
