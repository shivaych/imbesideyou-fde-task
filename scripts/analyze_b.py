"""Step 2: analyse the Dataset B segments — what is done, how often, how long, by whom,
with which side applications, and with what handling variants.

Reads segments.jsonl + output/segments_b_detail.jsonl and the raw events; writes
output/analysis_b.md (tables) and output/analysis_b.json (numbers for the report).

Usage:  PYTHONIOENCODING=utf-8 python scripts/analyze_b.py
"""
from __future__ import annotations

import collections
import json
import re
import statistics
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from procmine import DATASET_B, ROOT  # noqa: E402
from procmine.labels import B_PROCESS  # noqa: E402
from procmine.loader import active_app, extracted_text, list_sessions, load_session, window_title  # noqa: E402

OUT = ROOT / "output"
SIDE_APPS = {"WINWORD.EXE": "word", "EXCEL.EXE": "excel", "Notepad.exe": "notepad",
             "OpenWith.exe": "openwith", "explorer.exe": "explorer", "ms-teams.exe": "teams",
             "WindowsTerminal.exe": "terminal"}
NAME_OF_LABEL = {v[0]: (k, v[1]) for k, v in B_PROCESS.items()}


def ts(s: str) -> float:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def doc_name(title: str | None) -> str | None:
    if not title:
        return None
    t = re.sub(r"\s*-\s*(Word|Excel|Notepad|Microsoft.*)$", "", title).strip()
    t = re.sub(r"\s*\[.*?\]|\s*-\s*Compatibility Mode", "", t).strip()
    return t or None


def main() -> None:
    detail = [json.loads(l) for l in (OUT / "segments_b_detail.jsonl").open(encoding="utf-8")]
    by_ses = collections.defaultdict(list)
    for d in detail:
        by_ses[d["session_id"]].append(d)

    per_proc = collections.defaultdict(lambda: {
        "n": 0, "durations": [], "sessions": set(), "operators": set(), "machines": set(),
        "apps": collections.Counter(), "docs": collections.Counter(), "excel": 0, "word": 0, "notepad": 0,
        "clip": [], "keys": [], "switches": [], "row_names": collections.Counter(),
        "note_kinds": collections.Counter(), "flags": collections.Counter(), "l3": 0,
    })
    session_info = {}
    unsegmented_s = 0.0
    total_span = 0.0

    for sdir in list_sessions(DATASET_B):
        ses = load_session(sdir)
        evs = ses.events
        src = evs[0]["source"]
        span = (evs[-1]["timestamp_ms"] - evs[0]["timestamp_ms"]) / 1000
        total_span += span
        segs = sorted(by_ses[ses.session_id], key=lambda d: d["start"])
        covered = sum(d["duration_s"] for d in segs)
        unsegmented_s += span - covered
        session_info[ses.session_id] = {
            "machine": src.get("machine_id"), "user": (src.get("username_hash") or "")[:8],
            "span_s": round(span), "n_segments": len(segs), "covered_s": round(covered),
            "processes": sorted({d["label"] for d in segs}),
        }
        for d in segs:
            p = per_proc[d["label"]]
            t0, t1 = ts(d["start"]), ts(d["end"]) + 1
            inside = [e for e in evs if t0 <= e["timestamp_ms"] / 1000 <= t1]
            p["n"] += 1
            p["durations"].append(d["duration_s"])
            p["sessions"].add(ses.session_id)
            p["operators"].add((src.get("username_hash") or "")[:8])
            p["machines"].add(src.get("machine_id"))
            apps = collections.Counter()
            docs = set()
            for e in inside:
                a = active_app(e)
                if a in SIDE_APPS:
                    apps[SIDE_APPS[a]] += 1
                    if a in ("WINWORD.EXE", "EXCEL.EXE"):
                        dn = doc_name(window_title(e))
                        if dn and dn not in ("Word", "Excel", "Opening"):
                            docs.add(dn)
            for k in ("word", "excel", "notepad"):
                if apps[k]:
                    p[k] += 1
            p["apps"].update({k: 1 for k in apps})
            p["docs"].update(docs)
            p["clip"].append(sum(1 for e in inside if e["event_type"] == "clipboard_change"))
            p["keys"].append(sum(1 for e in inside if e["event_type"] == "keystroke"))
            p["switches"].append(sum(1 for e in inside if e["event_type"] == "app_switch"
                                     and (e["payload"].get("new_app") or {}).get("process_name")
                                     != (e["payload"].get("previous_app") or {}).get("process_name")))
            p["l3"] += any(e["layer"] == "L3" for e in inside)
            note = d.get("note") or ""
            if "差異あり" in note or "要確認" in note:
                p["flags"]["flagged (差異あり/要確認)"] += 1
            elif note:
                p["flags"]["normal"] += 1
            # variant = the kind mentioned in the note (種別/費目/変更種別/採用区分/申請種別/工程)
            m = re.search(r"(?:種別|費目|変更種別|採用区分|申請種別|年間契約|品名|部)[：:]\s*([^。　]+)", note)
            if m:
                p["note_kinds"][m.group(1).strip()[:20]] += 1

    # ---- write markdown ---------------------------------------------------
    lines = ["# Dataset B — process analysis (Step 2)", ""]
    lines.append(f"Sessions: {len(session_info)}; recorded time: {total_span / 60:.1f} min; "
                 f"segments: {len(detail)}; time inside segments: {(total_span - unsegmented_s) / 60:.1f} min "
                 f"({(total_span - unsegmented_s) / total_span:.0%}).")
    lines.append("")
    lines.append("## Per process")
    lines.append("")
    lines.append("| label | JP | n | share of time | median s | mean s | sessions | operators | word | excel | notepad | switches/exec | clip/exec | flagged |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    total_time = sum(sum(p["durations"]) for p in per_proc.values())
    summary = {}
    for lab, p in sorted(per_proc.items(), key=lambda kv: -sum(kv[1]["durations"])):
        code, jp = NAME_OF_LABEL.get(lab, ("?", "?"))
        tot = sum(p["durations"])
        fl = p["flags"]["flagged (差異あり/要確認)"]
        nn = p["flags"]["normal"] + fl
        row = {
            "code": code, "jp": jp, "n": p["n"], "total_s": round(tot), "share": round(tot / total_time, 3),
            "median_s": round(statistics.median(p["durations"]), 1), "mean_s": round(statistics.mean(p["durations"]), 1),
            "sessions": len(p["sessions"]), "operators": len(p["operators"]), "machines": len(p["machines"]),
            "word_share": round(p["word"] / p["n"], 2), "excel_share": round(p["excel"] / p["n"], 2),
            "notepad_share": round(p["notepad"] / p["n"], 2),
            "switches_per_exec": round(statistics.mean(p["switches"]), 1),
            "clip_per_exec": round(statistics.mean(p["clip"]), 1),
            "keys_per_exec": round(statistics.mean(p["keys"]), 1),
            "flagged": fl, "notes_seen": nn,
            "docs": dict(p["docs"].most_common(6)),
            "variants": dict(p["note_kinds"].most_common(8)),
            "row_names": dict(p["row_names"].most_common(8)),
        }
        summary[lab] = row
        lines.append(f"| {lab} | {jp} | {p['n']} | {tot / total_time:.0%} | {row['median_s']} | {row['mean_s']} | "
                     f"{row['sessions']} | {row['operators']} | {row['word_share']:.0%} | {row['excel_share']:.0%} | "
                     f"{row['notepad_share']:.0%} | {row['switches_per_exec']} | {row['clip_per_exec']} | "
                     f"{fl}/{nn} |")
    lines.append("")
    lines.append("## Documents consulted (Word / Excel window titles inside executions)")
    lines.append("")
    for lab, row in summary.items():
        if row["docs"]:
            lines.append(f"- **{lab}**: " + ", ".join(f"{d} ({n})" for d, n in row["docs"].items()))
    lines.append("")
    lines.append("## Handling variants (kind named in the note text)")
    lines.append("")
    for lab, row in summary.items():
        if row["variants"]:
            lines.append(f"- **{lab}**: " + ", ".join(f"{d} ({n})" for d, n in row["variants"].items()))
    lines.append("")
    lines.append("## Sessions")
    lines.append("")
    lines.append("| session | machine | user | span s | segments | covered s | processes |")
    lines.append("|---|---|---|---|---|---|---|")
    for sid, si in session_info.items():
        lines.append(f"| {sid} | {si['machine']} | {si['user']} | {si['span_s']} | {si['n_segments']} | "
                     f"{si['covered_s']} | {', '.join(si['processes'])} |")
    (OUT / "analysis_b.md").write_text("\n".join(lines), encoding="utf-8")
    (OUT / "analysis_b.json").write_text(json.dumps({"processes": summary, "sessions": session_info,
                                                      "total_span_s": round(total_span),
                                                      "unsegmented_s": round(unsegmented_s)},
                                                     ensure_ascii=False, indent=1), encoding="utf-8")
    print("\n".join(lines[:40]))


if __name__ == "__main__":
    main()
