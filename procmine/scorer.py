"""Score predicted segments against the cleaned Dataset A ground truth.

The README says boundaries and label consistency are evaluated but gives no tolerance,
so we report several views:

- boundary_f1@tol : predicted segment *starts* vs GT starts, matched 1:1 within ±tol s
                    (ends follow from starts because GT is a contiguous partition)
- segment_f1      : 1:1 matching by temporal IoU >= 0.5 (tolerance-free)
- label_purity    : over matched segments, map each predicted label to its majority GT
                    code; purity = share of matched segments whose GT code equals that
                    majority. label_count = number of distinct predicted labels used.
                    (The label text itself is not evaluated, only consistency.)
"""
from __future__ import annotations

import collections
from dataclasses import dataclass

from .gt import Execution


@dataclass
class Segment:
    session_id: str
    start: float   # epoch seconds
    end: float
    label: str
    meta: dict | None = None


def _match_1to1(pred: list[float], gt: list[float], tol: float) -> int:
    """Greedy 1:1 matching of sorted timestamps within tol."""
    i = j = hits = 0
    pred, gt = sorted(pred), sorted(gt)
    while i < len(pred) and j < len(gt):
        d = pred[i] - gt[j]
        if abs(d) <= tol:
            hits += 1; i += 1; j += 1
        elif d < 0:
            i += 1
        else:
            j += 1
    return hits


def _iou(a0, a1, b0, b1) -> float:
    inter = max(0.0, min(a1, b1) - max(a0, b0))
    union = max(a1, b1) - min(a0, b0)
    return inter / union if union > 0 else 0.0


def match_segments(segs: list[Segment], gt: list[Execution], min_iou: float = 0.5) -> list[tuple[Segment, Execution]]:
    """Greedy 1:1 matching by IoU, highest first."""
    cands = []
    for s in segs:
        for x in gt:
            v = _iou(s.start, s.end, x.start.timestamp(), x.end.timestamp())
            if v >= min_iou:
                cands.append((v, id(s), id(x), s, x))
    cands.sort(key=lambda c: -c[0])
    used_s, used_x, pairs = set(), set(), []
    for v, sid, xid, s, x in cands:
        if sid in used_s or xid in used_x:
            continue
        used_s.add(sid); used_x.add(xid); pairs.append((s, x))
    return pairs


def prf(hits: int, n_pred: int, n_gt: int) -> tuple[float, float, float]:
    p = hits / n_pred if n_pred else 0.0
    r = hits / n_gt if n_gt else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f


class Scorer:
    def __init__(self, tolerances=(2.0, 5.0, 10.0)):
        self.tol = tolerances
        self.b_hits = collections.Counter()
        self.n_pred = self.n_gt = self.seg_hits = 0
        self.pairs: list[tuple[str, str]] = []   # (pred label, gt code) over IoU-matched
        self.per_session: dict[str, dict] = {}

    def add(self, session_id: str, segs: list[Segment], gt: list[Execution]) -> None:
        ps = [s.start for s in segs]
        gs = [x.start.timestamp() for x in gt]
        row = {"n_pred": len(segs), "n_gt": len(gt)}
        for tol in self.tol:
            h = _match_1to1(ps, gs, tol)
            self.b_hits[tol] += h
            row[f"b@{tol:g}"] = h
        pairs = match_segments(segs, gt)
        self.seg_hits += len(pairs)
        row["seg_hits"] = len(pairs)
        self.pairs += [(s.label, x.code) for s, x in pairs]
        self.n_pred += len(segs); self.n_gt += len(gt)
        self.per_session[session_id] = row

    def summary(self) -> dict:
        out = {"n_pred": self.n_pred, "n_gt": self.n_gt}
        for tol in self.tol:
            p, r, f = prf(self.b_hits[tol], self.n_pred, self.n_gt)
            out[f"boundary_f1@{tol:g}s"] = round(f, 4)
            out[f"boundary_p@{tol:g}s"] = round(p, 4)
            out[f"boundary_r@{tol:g}s"] = round(r, 4)
        p, r, f = prf(self.seg_hits, self.n_pred, self.n_gt)
        out["segment_f1_iou50"] = round(f, 4)
        # label purity
        by_label = collections.defaultdict(collections.Counter)
        for lab, code in self.pairs:
            by_label[lab][code] += 1
        pure = sum(c.most_common(1)[0][1] for c in by_label.values())
        out["label_purity"] = round(pure / len(self.pairs), 4) if self.pairs else 0.0
        out["label_count"] = len(by_label)
        # inverse: does each GT code map to one predicted label? (completeness)
        by_code = collections.defaultdict(collections.Counter)
        for lab, code in self.pairs:
            by_code[code][lab] += 1
        comp = sum(c.most_common(1)[0][1] for c in by_code.values())
        out["label_completeness"] = round(comp / len(self.pairs), 4) if self.pairs else 0.0
        return out

    def confusion(self) -> dict[str, collections.Counter]:
        by_label = collections.defaultdict(collections.Counter)
        for lab, code in self.pairs:
            by_label[lab][code] += 1
        return by_label
