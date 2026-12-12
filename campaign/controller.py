#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IoTScal-NALO - campaign controller.

Reads a plan file and performs, for each line, the steps of the pipeline figure:
start the CSEs and the Local Collaboration Managers, set the network delays, run
the injectors, collect the logs, then stop and clean everything. Each run is a
separate process, so no run influences the next one.

    python3 -m campaign.controller --plan plans/quick.csv --out results/quick
    python3 -m campaign.controller --plan plans/full.csv  --out results/full --workers 4
    python3 -m campaign.controller --plan plans/full.csv  --out results/full \
            --shard 3 --shards 16            # one SLURM array task

The controller takes no part in the decisions.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import List

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from campaign.plan import read as read_plan  # noqa: E402
from nalo.acme_ctl import AcmeFarm, wait_cse  # noqa: E402


def run_cmd(row: dict, out_root: str, params: str = None, backend: str = None,
            keep_requests: bool = True, cse_urls: str = None) -> List[str]:
    out_dir = os.path.join(out_root, row["campaign"], row["run_id"])
    cmd = [sys.executable, os.path.join(ROOT, "nalo_run.py"),
           "--approach", row["approach"], "--scenario", row["scenario"],
           "--n", str(row["n"]), "--level", str(row["level"]),
           "--delay-ms", str(row["delay_ms"]),
           "--delay-profile", row.get("delay_profile", "ring"),
           "--seed", str(row["seed"]), "--duration", str(row["duration_s"]),
           "--island-size", str(row.get("island_size", 4)),
           "--hotspots", str(row.get("hotspots", 2)),
           "--neighbors", str(row.get("neighbors", 0)),
           "--out", out_dir]
    if row.get("overrides"):
        cmd += ["--overrides", row["overrides"]]
    if params:
        cmd += ["--params", params]
    if backend:
        cmd += ["--backend", backend]
    if cse_urls:
        # a run uses the first n CSEs of the reservation
        urls = [u for u in cse_urls.split(",") if u][:int(row["n"])]
        if len(urls) < int(row["n"]):
            raise ValueError(f"{row['run_id']}: {len(urls)} CSE urls for n={row['n']}")
        cmd += ["--cse-urls", ",".join(urls)]
    if not keep_requests:
        cmd += ["--no-requests-log"]
    return cmd


def already_done(row: dict, out_root: str) -> bool:
    return os.path.exists(os.path.join(out_root, row["campaign"], row["run_id"], "run.json"))


def execute(row: dict, out_root: str, params=None, backend=None, keep_requests=True,
            cse_urls=None, timeout_pad: float = 120.0) -> dict:
    cmd = run_cmd(row, out_root, params, backend, keep_requests, cse_urls)
    t0 = time.time()
    try:
        r = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=float(row["duration_s"]) + timeout_pad)
        ok = r.returncode == 0
        err = (r.stderr or "")[-500:] if not ok else ""
    except subprocess.TimeoutExpired:
        ok, err = False, "timeout"
    return {"run_id": row["run_id"], "ok": ok, "s": round(time.time() - t0, 1), "err": err}


def main() -> None:
    ap = argparse.ArgumentParser(description="IoTScal-NALO campaign controller")
    ap.add_argument("--plan", required=True)
    ap.add_argument("--out", default="results/campaign")
    ap.add_argument("--workers", type=int, default=1,
                    help="runs in parallel; keep 1 when the timings must be clean")
    ap.add_argument("--shard", type=int, default=0)
    ap.add_argument("--shards", type=int, default=1)
    ap.add_argument("--params", default=None)
    ap.add_argument("--backend", default=None, choices=["sim", "acme"])
    ap.add_argument("--cse-urls", default=os.environ.get("NALO_CSE_URLS"),
                    help="comma separated CSE base URLs (acme backend); "
                         "a run uses the first n of them")
    ap.add_argument("--acme-dir", default=os.environ.get("ACME_DIR"),
                    help="ACME install directory; with it, the controller restarts every CSE "
                         "with an empty database before each run, as the protocol requires")
    ap.add_argument("--acme-configs", default=None,
                    help="comma separated .ini files, one per CSE, in the order of --cse-urls")
    ap.add_argument("--resume", action="store_true", help="skip the runs already done")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--no-requests-log", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    rows = read_plan(a.plan)
    if a.shards > 1:
        rows = [r for i, r in enumerate(rows) if i % a.shards == a.shard]
    if a.resume:
        rows = [r for r in rows if not already_done(r, a.out)]
    if a.limit:
        rows = rows[:a.limit]
    os.makedirs(a.out, exist_ok=True)

    total_s = sum(float(r["duration_s"]) + 6 for r in rows)
    print(f"[controller] {len(rows)} runs, about {total_s/3600:.2f} h sequentially, "
          f"{a.workers} worker(s)")
    if a.dry_run:
        for r in rows[:10]:
            print("   ", " ".join(run_cmd(r, a.out, a.params, a.backend, True, a.cse_urls)))
        return

    farm = None
    if a.acme_dir and a.cse_urls:
        cfgs = a.acme_configs.split(",") if a.acme_configs else None
        farm = AcmeFarm(a.acme_dir, [u for u in a.cse_urls.split(",") if u], cfgs)
        print("[controller] starting the ACME instances")
        farm.start()
        if a.workers > 1:
            print("[controller] note: with --acme-dir the runs share the CSEs, "
                  "so --workers is forced to 1")
            a.workers = 1

    t0 = time.time()
    results = []
    if a.workers <= 1:
        for i, row in enumerate(rows, 1):
            if farm is not None:
                farm.restart()      # empty CSEs: one run never influences the next
            res = execute(row, a.out, a.params, a.backend, not a.no_requests_log, a.cse_urls)
            results.append(res)
            flag = "ok " if res["ok"] else "ERR"
            print(f"[{i}/{len(rows)}] {flag} {res['run_id']} ({res['s']}s)"
                  + (f"  {res['err']}" if not res["ok"] else ""), flush=True)
    else:
        with ThreadPoolExecutor(max_workers=a.workers) as pool:
            futs = {pool.submit(execute, row, a.out, a.params, a.backend,
                                not a.no_requests_log, a.cse_urls): row for row in rows}
            for i, fut in enumerate(as_completed(futs), 1):
                res = fut.result()
                results.append(res)
                flag = "ok " if res["ok"] else "ERR"
                print(f"[{i}/{len(rows)}] {flag} {res['run_id']} ({res['s']}s)"
                      + (f"  {res['err']}" if not res["ok"] else ""), flush=True)

    if farm is not None:
        farm.stop()

    bad = [r for r in results if not r["ok"]]
    report = {"plan": a.plan, "runs": len(results), "failed": len(bad),
              "wall_time_s": round(time.time() - t0, 1),
              "failures": bad[:50]}
    name = f"controller_report_shard{a.shard}.json" if a.shards > 1 else "controller_report.json"
    with open(os.path.join(a.out, name), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(f"[controller] done in {report['wall_time_s']}s, {len(bad)} failure(s)")


if __name__ == "__main__":
    main()
