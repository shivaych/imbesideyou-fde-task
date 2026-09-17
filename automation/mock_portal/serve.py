"""Mock of the client's 財務会計システム portal, reproducing the DOM contract observed in
the operation logs (hash routes, `#pi-table` rows, `#pi-note`, `#btn-pi-ok`, placeholder
texts).  Serves index.html and a tiny JSON API; submissions are appended to
`submissions.jsonl` and the case status flips to 処理済.

Usage:  python automation/mock_portal/serve.py [--port 5133] [--reset]
"""
from __future__ import annotations

import argparse
import json
import threading
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATE = HERE / "state.json"
SUBMISSIONS = HERE / "submissions.jsonl"
_lock = threading.Lock()


def seed() -> dict:
    """Cases per page.  Invoice suppliers / amounts follow the Word reference list seen in
    the logs (月次定額取引先一覧); some match, some differ, some suppliers are not listed."""
    inv = [
        ("INV-2026-7344", "株式会社山田製作所", "製造委託費", 385000),
        ("INV-2026-7345", "大和商事株式会社", "原材料仕入", 455128),
        ("INV-2026-7346", "東京電子工業株式会社", "保守費", 562800),
        ("INV-2026-7347", "グローバルテック合同会社", "SaaS利用料", 745000),
        ("INV-2026-7348", "北陸電子部品", "部品供給", 420000),
        ("INV-2026-7349", "株式会社山田製作所", "製造委託費", 385000),
        ("INV-2026-7350", "大和商事株式会社", "原材料仕入", 1993825),
        ("INV-2026-7351", "東京電子工業株式会社", "保守費", 562800),
        ("INV-2026-7352", "関西物流サービス", "運送費", 437452),
        ("INV-2026-7353", "グローバルテック合同会社", "SaaS利用料", 745000),
        ("INV-2026-7354", "北陸電子部品", "部品供給", 3037210),
        ("INV-2026-7355", "沖縄物流センター", "倉庫使用料", 128000),
    ]
    po = [
        ("PO-2026-0451", "サーバー保守部品", "年間契約", 425, 19877675),
        ("PO-2026-0452", "事務用品", "年間契約", 437, 10640513),
        ("PO-2026-0453", "サーバー保守部品", "年間契約", 55, 2057110),
        ("PO-2026-0454", "工場設備部品", "年間契約", 120, 9840000),
        ("PO-2026-0455", "包装資材", "年間契約", 900, 1350000),
        ("PO-2026-0456", "事務用品", "年間契約", 60, 1500000),
        ("PO-2026-0457", "工場設備部品", "スポット", 10, 820000),
        ("PO-2026-0458", "サーバー保守部品", "年間契約", 200, 9354200),
    ]
    return {
        "payroll-items": [
            {"id": i, "status": "未処理", "note": "",
             "cells": [i, s, k, f"{a:,}円"],
             "detail": {"請求書番号": i, "取引先": s, "区分": k, "請求金額": f"{a:,}円", "請求日": "2026-07-01"}}
            for i, s, k, a in inv],
        "resident-tax": [
            {"id": i, "status": "未処理", "note": "",
             "cells": [i, item, kind, str(q), f"{t:,}円"],
             "detail": {"発注番号": i, "品目": item, "契約区分": kind, "数量": str(q), "合計金額": f"{t:,}円", "納期": "2026-07-22"}}
            for i, item, kind, q, t in po],
        "leave-applications": [], "onboarding": [], "social-insurance": [],
    }


def load_state() -> dict:
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8"))
    st = seed()
    STATE.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    return st


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(HERE), **kw)

    def log_message(self, fmt, *args):  # quieter
        pass

    def do_GET(self):
        if self.path.startswith("/api/cases"):
            with _lock:
                body = json.dumps(load_state(), ensure_ascii=False).encode("utf-8")
            self._json(body)
        else:
            if self.path == "/":
                self.path = "/index.html"
            super().do_GET()

    def do_POST(self):
        if self.path != "/api/submit":
            self.send_error(404)
            return
        n = int(self.headers.get("Content-Length", 0))
        req = json.loads(self.rfile.read(n))
        with _lock:
            st = load_state()
            case = next((c for c in st.get(req["page"], []) if c["id"] == req["id"]), None)
            if case is None or case["status"] != "未処理":
                self._json(json.dumps({"ok": False, "message": "対象案件がありません"}, ensure_ascii=False).encode()); return
            case["status"] = "処理済"
            case["note"] = req["note"]
            STATE.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
            with SUBMISSIONS.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"ts": datetime.now(timezone.utc).isoformat(), **req}, ensure_ascii=False) + "\n")
        self._json(json.dumps({"ok": True, "message": "照合完了しました"}, ensure_ascii=False).encode())

    def _json(self, body: bytes):
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=5133)
    ap.add_argument("--reset", action="store_true", help="reset cases to the seed")
    a = ap.parse_args()
    if a.reset:
        STATE.unlink(missing_ok=True)
        SUBMISSIONS.unlink(missing_ok=True)
    load_state()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), Handler)
    print(f"mock portal on http://127.0.0.1:{a.port}/  (Ctrl+C to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
