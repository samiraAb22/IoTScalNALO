#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IoTScal-NALO - the plan file of a campaign.

One line per run: scenario, number of CSEs, load level, delay, approach, seed,
as in the pipeline figure of the paper. The runs are written in a random order
so that a slow drift of the cluster does not affect one approach more than
another.

    python3 -m campaign.plan --campaign full  --out plans/full.csv
    python3 -m campaign.plan --campaign quick --out plans/quick.csv
"""

from __future__ import annotations

import argparse
import csv
import os
import random
from dataclasses import asdict, dataclass, field
from typing import List

FIELDS = ["run_id", "campaign", "scenario", "n", "level", "delay_ms", "delay_profile",
          "approach", "seed", "duration_s", "island_size", "hotspots", "neighbors",
          "overrides"]


@dataclass
class PlanRow:
    run_id: str
    campaign: str
    scenario: str
    n: int
    level: float
    delay_ms: float
    delay_profile: str
    approach: str
    seed: int
    duration_s: float
    island_size: int = 4
    hotspots: int = 2
    neighbors: int = 0
    overrides: str = ""


# Table 'Compared approaches', with the two published systems this work builds on
ALL_APPROACHES = ["no_collab", "iotscal_com", "iotscal_alo", "central_alo", "random",
                  "round_robin", "power_of_two", "nalo_noresv", "nalo"]
SEVEN = ALL_APPROACHES


def _add(rows: List[PlanRow], campaign: str, **kw) -> None:
    kw.setdefault("delay_profile", "ring")
    kw.setdefault("island_size", 4)
    kw.setdefault("hotspots", 2)
    kw.setdefault("neighbors", 0)
    kw.setdefault("overrides", "")
    rid = (f"{campaign}_{kw['scenario']}_N{kw['n']}_r{kw['level']}_d{int(kw['delay_ms'])}"
           f"_{kw['approach']}_s{kw['seed']}")
    if kw.get("overrides"):
        rid += "_" + kw["overrides"].replace("=", "").replace(",", "_")
    rows.append(PlanRow(run_id=rid, campaign=campaign, **kw))


def build(campaign: str, reps: int, levels: List[float], short: bool = False,
          d_static: float = None, d_dynamic: float = None) -> List[PlanRow]:
    rows: List[PlanRow] = []
    d_s12 = d_static if d_static else (40.0 if short else 80.0)
    d_dyn = d_dynamic if d_dynamic else (60.0 if short else 120.0)
    seeds = list(range(1, reps + 1))

    if campaign in ("full", "s1"):
        # S1 (RQ1, RQ2): N x levels x approaches x repetitions
        for n in (2, 4, 8):
            for lv in levels:
                for ap in SEVEN:
                    for s in seeds:
                        _add(rows, "S1", scenario="S1", n=n, level=lv, delay_ms=5,
                             approach=ap, seed=s, duration_s=d_s12)
    if campaign in ("full", "s2"):
        # S2 (RQ3): the herd effect
        for n in (4, 8):
            for lv in (1.0, 1.3, 2.0):
                for ap in ("iotscal_alo", "central_alo", "power_of_two", "nalo_noresv", "nalo"):
                    for s in seeds:
                        _add(rows, "S2", scenario="S2", n=n, level=lv, delay_ms=5,
                             approach=ap, seed=s, duration_s=d_s12,
                             hotspots=max(2, n // 2))
    if campaign in ("full", "delay"):
        # Delay (RQ4)
        for d in (0, 5, 20, 50):
            for lv in (0.8, 1.3, 2.0):
                for ap in ("iotscal_com", "iotscal_alo", "central_alo", "nalo"):
                    for s in seeds:
                        _add(rows, "DELAY", scenario="S1", n=4, level=lv, delay_ms=d,
                             approach=ap, seed=s, duration_s=d_s12)
    if campaign in ("full", "dynamic"):
        # S3, S4
        for sc in ("S3", "S4"):
            for ap in ("no_collab", "iotscal_alo", "central_alo", "nalo"):
                for s in seeds:
                    _add(rows, "DYN", scenario=sc, n=4, level=2.0, delay_ms=5,
                         approach=ap, seed=s, duration_s=d_dyn)
    if campaign in ("full", "failure"):
        # S5, S6 (RQ5)
        for sc in ("S5", "S6"):
            for ap in ("iotscal_alo", "central_alo", "nalo"):
                for s in seeds:
                    _add(rows, "FAIL", scenario=sc, n=4, level=1.3, delay_ms=5,
                         approach=ap, seed=s, duration_s=d_dyn)
    if campaign in ("full", "hier"):
        # RQ7: what the Orchestration Manager brings
        for n in (4, 8):
            for lv in (1.3, 2.0):
                for ap in ("nalo", "nalo_m"):
                    for s in seeds:
                        _add(rows, "HIER", scenario="S1", n=n, level=lv, delay_ms=5,
                             approach=ap, seed=s, duration_s=d_s12,
                             island_size=n)
    if campaign in ("full", "sensitivity"):
        # Table 'Planned sensitivity and ablation studies'
        studies = (
            [f"gamma_prime={g}" for g in (0.0, 0.05, 0.1, 0.2)]
            + [f"lease_s={l}" for l in (1, 3, 6)]
            + [f"summary_period_s={p}" for p in (0.5, 1, 2)]
            + [f"candidates_per_class={c}" for c in (1, 2, 3)]
            + ["check_sla=0", "order_classes=0"]
        )
        for ov in studies:
            for lv in (1.3, 2.0):
                for s in seeds:
                    _add(rows, "SENS", scenario="S1", n=4, level=lv, delay_ms=20,
                         approach="nalo", seed=s, duration_s=d_s12, overrides=ov)

    if campaign == "quick":
        # a short campaign that still answers every research question
        for n in (2, 4, 8):
            for lv in (0.8, 1.3, 2.0):
                for ap in SEVEN:
                    for s in seeds:
                        _add(rows, "S1", scenario="S1", n=n, level=lv, delay_ms=5,
                             approach=ap, seed=s, duration_s=d_s12)
        for ap in ("iotscal_alo", "central_alo", "power_of_two", "nalo_noresv", "nalo"):
            for s in seeds:
                _add(rows, "S2", scenario="S2", n=8, level=1.3, delay_ms=5, approach=ap,
                     seed=s, duration_s=d_s12, hotspots=4)
        for d in (0, 5, 20, 50):
            for ap in ("iotscal_com", "iotscal_alo", "central_alo", "nalo"):
                for s in seeds:
                    _add(rows, "DELAY", scenario="S1", n=4, level=1.3, delay_ms=d,
                         approach=ap, seed=s, duration_s=d_s12)
        for sc in ("S3", "S4"):
            for ap in ("no_collab", "iotscal_alo", "central_alo", "nalo"):
                for s in seeds:
                    _add(rows, "DYN", scenario=sc, n=4, level=2.0, delay_ms=5,
                         approach=ap, seed=s, duration_s=d_dyn)
        for sc in ("S5", "S6"):
            for ap in ("iotscal_alo", "central_alo", "nalo"):
                for s in seeds:
                    _add(rows, "FAIL", scenario=sc, n=4, level=1.3, delay_ms=5,
                         approach=ap, seed=s, duration_s=d_dyn)
        for n in (4, 8):
            for ap in ("nalo", "nalo_m"):
                for s in seeds:
                    _add(rows, "HIER", scenario="S1", n=n, level=1.3, delay_ms=5,
                         approach=ap, seed=s, duration_s=d_s12, island_size=n)
    return rows


def write(rows: List[PlanRow], path: str, shuffle_seed: int = 42) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    rnd = random.Random(shuffle_seed)
    rnd.shuffle(rows)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow(asdict(r))


def read(path: str) -> List[dict]:
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main() -> None:
    ap = argparse.ArgumentParser(description="build the plan file of a campaign")
    ap.add_argument("--campaign", default="quick",
                    choices=["full", "quick", "s1", "s2", "delay", "dynamic",
                             "failure", "hier", "sensitivity"])
    ap.add_argument("--reps", type=int, default=8)
    ap.add_argument("--levels", type=float, nargs="*", default=[0.5, 0.8, 1.0, 1.3, 2.0])
    ap.add_argument("--short", action="store_true",
                    help="40 s / 60 s runs instead of 80 s / 120 s")
    ap.add_argument("--d-static", type=float, default=None,
                    help="duration of the S1/S2 runs, in seconds")
    ap.add_argument("--d-dynamic", type=float, default=None,
                    help="duration of the S3-S6 runs, in seconds")
    ap.add_argument("--out", default="plans/plan.csv")
    a = ap.parse_args()
    rows = build(a.campaign, a.reps, a.levels, a.short, a.d_static, a.d_dynamic)
    write(rows, a.out)
    total_s = sum(r.duration_s + 6 for r in rows)
    print(f"{len(rows)} runs written to {a.out}")
    print(f"about {total_s/3600:.1f} h of wall time in sequence, "
          f"{total_s/3600/8:.1f} h on 8 parallel workers")


if __name__ == "__main__":
    main()
