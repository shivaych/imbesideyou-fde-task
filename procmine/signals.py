"""Turn the raw event stream into the few *signals* that segmentation needs.

A "signal" is one physical user action on a portal page (row click, note-box click,
OK click) or a navigation, with the best-known (port, page) and case id attached.
Signals are extracted from both layers and merged:

  L3 browser_click  — exact URL (port + hash page), css selector (#pi-note, #btn-pi-ok,
                      #pi-row-<case> in A, positional tr:nth-of-type in B)
  L2 mouse_click    — target_element: control_type DataItem (row, name = cell text /
                      case id), Edit with automation_id xx-note (note box, value = note
                      text), class_name 'content' (the OK area)

L3 and L2 fire for the same click ~50 ms apart; they are merged (prefer L3 fields).
Page/port context is tracked from L3 URLs and from the address bar text in
`context.extracted_text`; where only the page prefix is known (xx-note), the port is
inferred from the browser window title (portal name).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .loader import Event, active_app, extracted_text, portal_page, window_title

BROWSERS = {"chrome.exe", "msedge.exe"}
PAGE_OF_PREFIX = {"rt": "resident-tax", "pi": "payroll-items", "la": "leave-applications",
                  "si": "social-insurance", "ob": "onboarding"}
PORTAL_TITLE = {"HR人事給与システム": "hr", "財務会計システム": "fin", "受発注在庫管理システム": "ops"}
PORT_PORTAL = {"5122": "hr", "5123": "fin", "5124": "ops",
               "5132": "hr", "5133": "fin", "5134": "ops"}

_SEL_ROW_CASE = re.compile(r"#(\w\w)-row-([\w-]+)")
_SEL_ROW_POS = re.compile(r"#(\w\w)-table > tbody > tr")
_SEL_NOTE = re.compile(r"#(\w\w)-note")
_SEL_OK = re.compile(r"#btn-(\w\w)-(\w+)")
_CASE_LIKE = re.compile(r"^[A-Z]{1,4}\d{0,2}-\d{5,}-\d{3}$")


@dataclass
class Signal:
    t: float                      # seconds (epoch)
    kind: str                     # row | note | ok | nav | burst
    port: str | None = None
    page: str | None = None
    portal: str | None = None     # hr | fin | ops (from port or window title)
    case_id: str | None = None
    text: str | None = None       # cell text (row) or note value (note)
    sources: set[str] = field(default_factory=set)
    ev_index: int = -1

    @property
    def key(self) -> tuple[str | None, str | None]:
        return (self.port, self.page)


def _l3_signal(ev: Event, i: int) -> Signal | None:
    p = ev["payload"]
    el = p.get("element") or {}
    sel = el.get("css_selector") or ""
    pp = portal_page(ev)
    port, page = (pp if pp else (None, None))
    portal = PORT_PORTAL.get(port or "")
    m = _SEL_ROW_CASE.search(sel)
    if m:
        return Signal(ev["timestamp_ms"] / 1000, "row", port, page or PAGE_OF_PREFIX.get(m.group(1)),
                      portal, case_id=m.group(2), sources={"L3"}, ev_index=i)
    m = _SEL_ROW_POS.search(sel)
    if m:
        return Signal(ev["timestamp_ms"] / 1000, "row", port, page or PAGE_OF_PREFIX.get(m.group(1)),
                      portal, sources={"L3"}, ev_index=i)
    m = _SEL_NOTE.search(sel)
    if m:
        return Signal(ev["timestamp_ms"] / 1000, "note", port, page or PAGE_OF_PREFIX.get(m.group(1)),
                      portal, sources={"L3"}, ev_index=i)
    m = _SEL_OK.search(sel)
    if m:
        return Signal(ev["timestamp_ms"] / 1000, "ok", port, page or PAGE_OF_PREFIX.get(m.group(1)),
                      portal, sources={"L3"}, ev_index=i)
    return None


def _l2_signal(ev: Event, i: int) -> Signal | None:
    if active_app(ev) not in BROWSERS:
        return None
    te = ev["payload"].get("target_element") or {}
    ct = te.get("control_type")
    aid = te.get("automation_id") or ""
    name = (te.get("name") or "").strip()
    title = window_title(ev) or ""
    portal = next((v for k, v in PORTAL_TITLE.items() if k in title), None)
    t = ev["timestamp_ms"] / 1000
    if ct == "DataItem":
        case = name if _CASE_LIKE.match(name) else None
        return Signal(t, "row", portal=portal, case_id=case, text=name, sources={"L2"}, ev_index=i)
    m = _SEL_NOTE.match("#" + aid)
    if ct == "Edit" and m:
        # the box value is read at click time (often before the paste); the screen text
        # captured on the same click frequently holds the note that was just pasted
        text = te.get("value") or extracted_text(ev)
        return Signal(t, "note", page=PAGE_OF_PREFIX.get(m.group(1)), portal=portal,
                      text=text, sources={"L2"}, ev_index=i)
    if ct == "Group" and te.get("class_name") == "content":
        return Signal(t, "ok", portal=portal, sources={"L2"}, ev_index=i)
    return None


def _merge(into: Signal, other: Signal) -> None:
    into.sources |= other.sources
    for attr in ("port", "page", "portal", "case_id", "text"):
        if getattr(into, attr) is None and getattr(other, attr) is not None:
            setattr(into, attr, getattr(other, attr))


def extract_signals(events: list[Event], merge_window: float = 0.5,
                    ok_after_note_window: float = 8.0) -> list[Signal]:
    """Merged, time-ordered list of row/note/ok/nav signals."""
    out: list[Signal] = []
    for i, ev in enumerate(events):
        et = ev["event_type"]
        sig = None
        if et == "browser_click":
            sig = _l3_signal(ev, i)
        elif et == "mouse_click":
            sig = _l2_signal(ev, i)
        elif et == "browser_navigation":
            pp = portal_page(ev)
            if pp and pp[1] and pp[1] != "dashboard":
                sig = Signal(ev["timestamp_ms"] / 1000, "nav", pp[0], pp[1], PORT_PORTAL.get(pp[0]),
                             sources={"L3"}, ev_index=i)
        if sig is None:
            continue
        # merge with a recent signal if it is the same click seen by the other layer
        merged = False
        for j in range(len(out) - 1, -1, -1):
            prev = out[j]
            if sig.t - prev.t > merge_window:
                break
            if prev.sources & sig.sources:
                continue
            if prev.kind == sig.kind:
                _merge(prev, sig)
                merged = True
                break
            # the OK button is seen by L2 as a DataItem whose name is the case/batch id
            # (Dataset B): L2 'row' + L3 'ok' at the same instant is one OK click
            if {prev.kind, sig.kind} == {"row", "ok"}:
                ok, row = (prev, sig) if prev.kind == "ok" else (sig, prev)
                _merge(ok, row)
                out[j] = ok
                merged = True
                break
        if not merged:
            out.append(sig)
    # An L2-only DataItem click whose name is a batch/case id, coming shortly after the
    # note click with no OK in between, is the OK button seen without the extension
    # (Dataset B: 56 of 687 P-id clicks happen while L3 is down).  The note-first
    # condition keeps Dataset A's payment rows (cell text "PM-…-001") as row clicks:
    # there the note click comes *after* the row.
    last_note = None
    for s in out:
        if s.kind == "note":
            last_note = s.t
        elif s.kind == "ok":
            last_note = None
        elif s.kind == "row" and s.sources == {"L2"} and s.case_id and _CASE_LIKE.match(s.case_id) \
                and last_note is not None and s.t - last_note <= ok_after_note_window:
            s.kind = "ok"
            last_note = None
    # In Dataset B the L2 'Group/content' click is the note-box area a few seconds
    # *before* the real OK (in A it is the OK itself).  An L2-only 'ok' followed by
    # another OK within ok_after_note_window is therefore a note click.
    for i, s in enumerate(out):
        if s.kind == "ok" and s.sources == {"L2"} and not s.case_id:
            nxt = next((x for x in out[i + 1:] if x.t - s.t > ok_after_note_window or x.kind == "ok"), None)
            if nxt is not None and nxt.kind == "ok" and nxt.t - s.t <= ok_after_note_window:
                s.kind = "note"
    return out


def page_context(events: list[Event]) -> list[tuple[float, str, str]]:
    """Time-ordered (t, port, page) observations from any source that knows both."""
    obs = []
    for ev in events:
        pp = portal_page(ev)
        if pp and pp[1] and pp[1] != "dashboard":
            obs.append((ev["timestamp_ms"] / 1000, pp[0], pp[1]))
    return obs


def app_switch_bursts(events: list[Event], min_n: int = 5, max_gap: float = 0.4) -> list[tuple[float, float, int]]:
    """Runs of >= min_n app_switch events each <= max_gap s apart: (start, end, n)."""
    ts = [e["timestamp_ms"] / 1000 for e in events if e["event_type"] == "app_switch"]
    out, i = [], 0
    while i < len(ts):
        j = i
        while j + 1 < len(ts) and ts[j + 1] - ts[j] <= max_gap:
            j += 1
        if j - i + 1 >= min_n:
            out.append((ts[i], ts[j], j - i + 1))
        i = j + 1
    return out


def note_text_from_keys(events: list[Event], t0: float, t1: float) -> str | None:
    """Fallback for the typed note: clipboard text or printable keystrokes in [t0, t1]."""
    chars = []
    for ev in events:
        t = ev["timestamp_ms"] / 1000
        if t < t0 or t > t1:
            continue
        if ev["event_type"] == "keystroke":
            p = ev["payload"]
            if p.get("is_printable") and p.get("character") and p["character"] not in ("\r", "\n"):
                chars.append(p["character"])
        elif ev["event_type"] == "clipboard_change" and ev["payload"].get("text_content"):
            chars.append(ev["payload"]["text_content"])
    return "".join(chars) or None
