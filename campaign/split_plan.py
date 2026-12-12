#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IoTScal-NALO - split a plan by the number of CSEs it needs.

A run with N CSEs needs N nodes at the same time. A single job reserving eight
nodes would leave six of them idle during every run with two CSEs, so the plan
is split by N and each part is submitted with exactly the nodes it needs.

    python3 -m campaign.split_plan --plan plans/full.csv --out-dir plans/by_n
    # -> plans/by_n/full_N2.csv, full_N4.csv, full_N8.csv and a submit.sh
"""

from __future__ import annotations

import argparse
import csv
import os
from collections import defaultdict

from campaign.plan import FIELDS


def main() -> None:
    ap = argparse.ArgumentParser(description="split a plan by number of CSEs")
    ap.add_argument("--plan", required=True)
    ap.add_argument("--out-dir", default="plans/by_n")
    ap.add_argument("--results", default="results/full_acme")
    ap.add_argument("--shards", type=int, default=1,
                    help="how many jobs to run at the same time for each part")
    a = ap.parse_args()

    os.makedirs(a.out_dir, exist_ok=True)
    rows = list(csv.DictReader(open(a.plan, encoding="utf-8")))
    groups = defaultdict(list)
    for r in rows:
        groups[int(r["n"])].append(r)

    base = os.path.splitext(os.path.basename(a.plan))[0]
    lines = ["#!/bin/bash",
             "# Submit every part of the campaign. Each part asks for exactly the",
             "# nodes its runs need. Rerun this script to continue after a time limit:",
             "# a run that already has its run.json is skipped.",
             "set -u", ""]
    print(f"{'N':>3} {'runs':>6} {'hours':>7}  file")
    for n in sorted(groups):
        part = groups[n]
        path = os.path.join(a.out_dir, f"{base}_N{n}.csv")
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            w.writeheader()
            w.writerows(part)
        hours = sum(float(r["duration_s"]) + 8 for r in part) / 3600
        print(f"{n:>3} {len(part):>6} {hours:>7.1f}  {path}")
        for s in range(a.shards):
            shard = f" {s} {a.shards}" if a.shards > 1 else ""
            lines.append(f"sbatch --nodes={n} --time=24:00:00 slurm/testbed.slurm "
                         f"{path} {a.results}{shard}")
    lines.append("")
    sh = os.path.join(a.out_dir, "submit.sh")
    with open(sh, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    os.chmod(sh, 0o755)
    total = sum(float(r["duration_s"]) + 8 for r in rows) / 3600
    print(f"\n{len(rows)} runs, {total:.0f} h in all; with the parts submitted together the "
          f"longest part sets the time")
    print(f"submit with: bash {sh}")


if __name__ == "__main__":
    main()
