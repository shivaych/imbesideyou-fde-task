"""Load raw operation logs.

Layout quirks handled here (see WORKLOG Day 1):
- a session has one or more chunk_<date>-<time>-<machine>/ dirs with events.jsonl;
- 16 sessions in Dataset A also contain stray chunk_<HHMM>/ dirs holding only
  screenshots — these are skipped (no events.jsonl);
- events must be re-sorted by timestamp across chunks; sequence_number restarts per chunk.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

Event = dict[str, Any]


@dataclass
class Session:
    session_id: str
    path: Path
    events: list[Event] = field(default_factory=list)
    chunk_ids: list[str] = field(default_factory=list)

    @property
    def start_iso(self) -> str:
        return self.events[0]["timestamp_iso"]

    @property
    def end_iso(self) -> str:
        return self.events[-1]["timestamp_iso"]

    def __len__(self) -> int:
        return len(self.events)


def list_sessions(dataset_dir: Path) -> list[Path]:
    return sorted(p for p in dataset_dir.iterdir() if p.is_dir() and p.name.startswith("ses_"))


def list_chunks(session_dir: Path) -> list[Path]:
    """Real chunks only — those with an events.jsonl."""
    return sorted(p for p in session_dir.glob("chunk_*") if (p / "events.jsonl").is_file())


def read_jsonl(path: Path) -> Iterator[Event]:
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                yield json.loads(line)


def load_session(session_dir: Path) -> Session:
    ses = Session(session_id=session_dir.name, path=session_dir)
    for chunk in list_chunks(session_dir):
        ses.chunk_ids.append(chunk.name)
        for ev in read_jsonl(chunk / "events.jsonl"):
            ev["_chunk_dir"] = chunk.name  # so screenshots can be resolved later
            ses.events.append(ev)
    ses.events.sort(key=lambda e: (e["timestamp_ms"], e["correlation"].get("sequence_number", 0)))
    return ses


def load_dataset(dataset_dir: Path) -> Iterator[Session]:
    for sdir in list_sessions(dataset_dir):
        yield load_session(sdir)


# --- convenience accessors -------------------------------------------------

def active_app(ev: Event) -> str | None:
    app = ev.get("context", {}).get("active_app") or {}
    return app.get("process_name")


def window_title(ev: Event) -> str | None:
    app = ev.get("context", {}).get("active_app") or {}
    return app.get("window_title")


def tab_url(ev: Event) -> str | None:
    """URL of the active browser tab from L2 context (may be stale — prefer payload.url on L3)."""
    tab = ev.get("context", {}).get("active_browser_tab") or {}
    return tab.get("url")


def event_url(ev: Event) -> str | None:
    """Best-known URL for this event: L3 payload URL first, else L2 active tab."""
    if ev.get("layer") == "L3":
        url = ev.get("payload", {}).get("url")
        if url:
            return url
    return tab_url(ev)


def extracted_text(ev: Event) -> str | None:
    """context.extracted_text is a *stringified* Python dict ("{'text': ..., 'source': ...}").
    Return just the text part."""
    raw = ev.get("context", {}).get("extracted_text")
    if not raw:
        return None
    if isinstance(raw, dict):
        return raw.get("text")
    try:
        import ast
        parsed = ast.literal_eval(raw)
        return parsed.get("text") if isinstance(parsed, dict) else str(raw)
    except (ValueError, SyntaxError):
        return str(raw)


_ADDR_RE = re.compile(r"127\.0\.0\.1:(\d{4})/(?:#/([\w-]+))?")


def portal_page(ev: Event) -> tuple[str, str | None] | None:
    """(port, page) of the portal this event is on, or None if not on a portal.

    The portals are SPAs: the page is a hash route (http://127.0.0.1:5122/#/resident-tax).
    Sources, most reliable first:
      1. L3 payload.url          — exact, but only when the browser extension is connected;
      2. context.extracted_text  — the address bar as read from screen (app_switch events);
      3. context.active_browser_tab.url — port only, the hash is stripped and it may be stale.
    """
    if ev.get("layer") == "L3":
        url = ev.get("payload", {}).get("url") or ""
        m = _ADDR_RE.search(url)
        if m:
            return (m.group(1), m.group(2))
    txt = extracted_text(ev)
    if txt:
        m = _ADDR_RE.search(txt)
        if m:
            return (m.group(1), m.group(2))
    m = _ADDR_RE.search(tab_url(ev) or "")
    if m:
        return (m.group(1), m.group(2))
    return None


def to_dataframe(ses: Session):
    """Flat pandas view with the columns that matter for segmentation."""
    import pandas as pd

    rows = []
    for ev in ses.events:
        rows.append({
            "ts": ev["timestamp_ms"],
            "iso": ev["timestamp_iso"],
            "layer": ev["layer"],
            "type": ev["event_type"],
            "app": active_app(ev),
            "title": window_title(ev),
            "url": event_url(ev),
            "chunk": ev["_chunk_dir"],
            "seq": ev["correlation"].get("sequence_number"),
        })
    df = pd.DataFrame(rows)
    df["ts"] = pd.to_datetime(df["ts"], unit="ms", utc=True)
    return df
