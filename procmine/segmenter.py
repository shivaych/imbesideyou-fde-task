"""Rule-based segmenter v0.

Model (from Day 1 findings):
  * one execution = one table-row click on a portal page, followed by note + OK;
  * GT start is ~3.5 s before the row click, or at the start of the app_switch burst
    that immediately precedes it;
  * executions are contiguous: end_i = start_{i+1}; the last one ends at its OK click
    (+ tail) or the session end;
  * label = (port, page) of the execution, resolved by voting over all page evidence
    between this row click and the next.

Parameters are exposed so they can be tuned against the scorer.
"""
from __future__ import annotations

import collections
from dataclasses import dataclass

from .loader import Event, Session
from .scorer import Segment
from .signals import (PORT_PORTAL, Signal, app_switch_bursts, extract_signals,
                      page_context)


@dataclass
class Params:
    start_lead: float = 4.0        # s before the row click when no burst is found (GT median 4.6, tuned 4.0)
    burst_max_gap: float = 6.0     # burst must end within this many s before the row click
    burst_min_n: int = 5
    same_case_window: float = 20.0 # a 2nd row click of the same case within this window is a re-click
    reclick_no_note: float = 8.0   # a row click this soon after another, with no note in between, is a re-click
    tail_after_ok: float = 3.0     # last execution: end = OK click + tail
    max_exec: float = 600.0        # cap on a single execution (safety)
    # click-less fallback: a page navigation counts as an anchor when no row click follows it
    # within nav_orphan_window s and no other navigation follows within nav_min_spacing s
    nav_fallback: bool = True
    nav_orphan_window: float = 25.0
    nav_min_spacing: float = 12.0
    nav_lead: float = 1.5
    # peek handling
    drop_no_ok: bool = True
    ok_alive_window: float = 60.0
    min_after_ok: float = 1.0      # a start is never earlier than the previous OK + this


def _portal_of(port: str | None) -> str | None:
    return PORT_PORTAL.get(port or "")


def _resolve_page(rows: list[Signal], i: int, sigs: list[Signal], ctx: list[tuple[float, str, str]],
                  t_end: float) -> tuple[str | None, str | None, str | None]:
    """Vote for (port, page) of execution i using evidence in [row.t - 1, t_end].
    Returns (port, page, portal); portal is known from the window title even when no
    URL was ever seen (L3-less sessions)."""
    r = rows[i]
    t0 = r.t - 1.0
    votes = collections.Counter()
    if r.port and r.page:
        votes[(r.port, r.page)] += 10        # exact L3 URL on the row click itself
    for s in sigs:
        if t0 <= s.t <= t_end and s.port and s.page:
            votes[(s.port, s.page)] += 3     # other L3 signals in the window
    for t, port, page in ctx:
        if t0 <= t <= t_end:
            votes[(port, page)] += 2         # address-bar text / tab context
    if votes:
        port, page = votes.most_common(1)[0][0]
        return (port, page, _portal_of(port))
    # weak evidence: page from note prefix, portal from window title
    page = next((s.page for s in sigs if t0 <= s.t <= t_end and s.page), None) or r.page
    portal = r.portal or next((s.portal for s in sigs if t0 <= s.t <= t_end and s.portal), None)
    port = None
    if portal:
        # pick the port of this portal that this session actually uses
        ports = {p for _, p, _ in ctx if _portal_of(p) == portal} | \
                {s.port for s in sigs if s.port and _portal_of(s.port) == portal}
        port = sorted(ports)[0] if ports else None
    return (port, page, portal)


def segment_session(ses: Session, params: Params = Params()) -> list[Segment]:
    events: list[Event] = ses.events
    sigs = extract_signals(events)
    ctx = page_context(events)
    bursts = app_switch_bursts(events, min_n=params.burst_min_n)
    burst_starts = [b[0] for b in bursts]
    burst_ends = [b[1] for b in bursts]

    # 1. execution anchors = row clicks, dropping re-clicks
    #    - a row click of the case that is currently open (no OK since) is a re-click
    #    - a quick second click with no note click in between is a re-click (B: id cell + name cell)
    rows: list[Signal] = []
    last_note_t = -1.0
    last_ok_t = -1.0
    for s in sigs:
        if s.kind == "note":
            last_note_t = s.t
        if s.kind == "ok":
            last_ok_t = s.t
        if s.kind != "row":
            continue
        if rows:
            prev = rows[-1]
            same_case = s.case_id and s.case_id == prev.case_id and last_ok_t < prev.t
            quick = s.t - prev.t <= params.reclick_no_note and last_note_t < prev.t
            if same_case or quick:
                continue
        rows.append(s)

    # 1b. click-less fallback: navigations with no row click after them (recording dropouts,
    #     extension-only stretches) become anchors of their own
    if params.nav_fallback:
        row_ts = [r.t for r in rows]
        navs = [s for s in sigs if s.kind == "nav"]
        for k, nv in enumerate(navs):
            if any(nv.t - 2 <= t <= nv.t + params.nav_orphan_window for t in row_ts):
                continue
            nxt = navs[k + 1].t if k + 1 < len(navs) else None
            if nxt is not None and nxt - nv.t < params.nav_min_spacing:
                continue
            anchor = Signal(nv.t + params.nav_lead - params.start_lead, "row", nv.port, nv.page, nv.portal,
                            sources={"nav"}, ev_index=nv.ev_index)
            rows.append(anchor)
        rows.sort(key=lambda r: r.t)

    # 1c. an anchor with no OK click before the next anchor is a "peek" (row opened and
    #     abandoned) — GT folds it into the running execution.  Only applied where OK
    #     clicks are being recorded at all (within ok_alive_window), so that recording
    #     dropouts (session 043922) keep their nav anchors.
    if params.drop_no_ok:
        ok_ts = [s.t for s in sigs if s.kind == "ok"]
        kept: list[Signal] = []
        for i, r in enumerate(rows):
            nxt = rows[i + 1].t if i + 1 < len(rows) else float("inf")
            has_ok = any(r.t <= t < nxt for t in ok_ts)
            alive = any(r.t - params.ok_alive_window <= t <= nxt + params.ok_alive_window for t in ok_ts)
            if has_ok or not alive or i == len(rows) - 1:
                kept.append(r)
        rows = kept
    if not rows:
        return []

    # 2. start times
    starts = []
    for r in rows:
        st = r.t - params.start_lead
        # burst that ends shortly before the row click -> start at burst start
        for bs, be in zip(burst_starts, burst_ends):
            if be <= r.t and r.t - be <= params.burst_max_gap and bs >= r.t - 15:
                st = min(st, bs) if r.t - bs <= 15 else st
        starts.append(st)
    # keep starts monotonic, after the previous row click and after the previous OK click
    # (an execution cannot begin before the previous one was submitted; B's cadence is
    # OK -> next row in ~4 s, shorter than the lead)
    ok_ts = [s.t for s in sigs if s.kind == "ok"]
    for i in range(len(starts)):
        prev_ok = max((t for t in ok_ts if t < rows[i].t), default=None)
        if prev_ok is not None:
            starts[i] = max(starts[i], prev_ok + params.min_after_ok)
        if i:
            starts[i] = max(starts[i], rows[i - 1].t + 0.5, starts[i - 1] + 1.0)

    # 3. ends: next start; last: OK click + tail or session end
    ends = starts[1:] + [None]
    last_ok = max((s.t for s in sigs if s.kind == "ok" and s.t > rows[-1].t), default=None)
    sess_end = events[-1]["timestamp_ms"] / 1000
    ends[-1] = min(sess_end, (last_ok + params.tail_after_ok) if last_ok else sess_end)
    ends[-1] = max(ends[-1], rows[-1].t + 1.0)

    # 4. labels
    segs = []
    for i, r in enumerate(rows):
        port, page, portal = _resolve_page(rows, i, sigs, ctx, ends[i])
        label = f"{portal or port or 'unk'}:{page or 'unk'}"
        segs.append(Segment(ses.session_id, starts[i], min(ends[i], starts[i] + params.max_exec), label,
                            meta={"case_id": r.case_id, "row_t": r.t, "port": port, "page": page,
                                  "sources": sorted(r.sources)}))
    return segs
