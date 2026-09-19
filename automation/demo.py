"""One-command demo: start the mock portal (reset to seed), run the case runner for
both process definitions, print what happened.

Usage:  python automation/demo.py [--headed] [--on-flag park|submit_hold]
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
PORT = 5133


def wait_up(url: str, timeout: float = 15) -> None:
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            urllib.request.urlopen(url, timeout=1).read()
            return
        except Exception:
            time.sleep(0.3)
    raise SystemExit("mock portal did not start")


def main() -> None:
    headed = "--headed" in sys.argv
    on_flag = sys.argv[sys.argv.index("--on-flag") + 1] if "--on-flag" in sys.argv else None
    for rq in (HERE.parent / "output" / "runs").glob("review_queue_*.csv"):
        rq.unlink()                      # the portal is re-seeded, so the queues start empty too
    srv = subprocess.Popen([sys.executable, str(HERE / "mock_portal" / "serve.py"), "--port", str(PORT), "--reset"])
    try:
        wait_up(f"http://127.0.0.1:{PORT}/api/cases")
        for name in ("fin_invoice_approval", "fin_purchase_order_mgmt"):
            print("\n" + "=" * 78, flush=True)
            cmd = [sys.executable, str(HERE / "case_runner.py"), f"process_defs/{name}.json",
                   "--base-url", f"http://127.0.0.1:{PORT}"]
            if headed:
                cmd.append("--headed")
            if on_flag:
                cmd += ["--on-flag", on_flag]
            subprocess.run(cmd, check=True)
        state = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/api/cases").read())
        print("\n" + "=" * 78 + "\nportal state after the run:", flush=True)
        for page, cases in state.items():
            if cases:
                done = sum(1 for c in cases if c["status"] == "処理済")
                print(f"  {page:18} {done}/{len(cases)} processed; pending: "
                      + ", ".join(c["id"] for c in cases if c["status"] == "未処理"))
        for rq in sorted((HERE.parent / "output" / "runs").glob("review_queue_*.csv")):
            print(f"\nreview queue ({rq.relative_to(HERE.parent)}):")
            print(rq.read_text(encoding="utf-8"))
    finally:
        srv.terminate()


if __name__ == "__main__":
    main()
