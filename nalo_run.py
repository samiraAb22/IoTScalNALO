#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IoTScal-NALO - one run, from the command line.

The campaign controller starts this script once per line of the plan file, so
that every run begins with fresh CSEs and fresh Local Collaboration Managers.

    python3 nalo_run.py --approach nalo --scenario S1 --n 4 --level 1.3 \
                        --delay-ms 20 --seed 1 --duration 80 --out results/one
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from nalo import scenarios
from nalo.params import Params
from nalo.run import RunConfig, run_one
from nalo.strategies import APPROACHES

# overrides accepted on the command line and in the plan file
CAST = {"gamma_prime": float, "lease_s": float, "summary_period_s": float,
        "candidates_per_class": int, "alpha": float, "u_target": float,
        "theta": float, "score_start": float, "score_stop": float,
        "candidate_max_score": float, "step_s": float, "rtt_max_ms": float,
        "capacity_req_s": float, "missed_summaries_down": int, "lam_alpha": float}
# ablations handled by the strategy rather than by a parameter
STRATEGY_FLAGS = {"check_sla", "order_classes"}


def parse_overrides(text: str):
    """`gamma_prime=0.2,lease_s=6` -> ({params}, {strategy flags})."""
    par, flags = {}, {}
    for part in (text or "").split(","):
        part = part.strip()
        if not part or "=" not in part:
            continue
        key, val = part.split("=", 1)
        key = key.strip()
        if key in STRATEGY_FLAGS:
            flags[key] = val.strip() not in ("0", "false", "False")
        elif key in CAST:
            par[key] = CAST[key](val)
        else:
            raise KeyError(f"override '{key}' is not allowed")
    return par, flags


def main() -> None:
    ap = argparse.ArgumentParser(description="IoTScal-NALO: one run")
    ap.add_argument("--approach", default="nalo", choices=APPROACHES)
    ap.add_argument("--scenario", default="S1", choices=scenarios.SCENARIOS)
    ap.add_argument("--n", type=int, default=4)
    ap.add_argument("--level", type=float, default=1.3)
    ap.add_argument("--delay-ms", type=float, default=5.0)
    ap.add_argument("--delay-profile", default="ring", choices=["uniform", "ring"])
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--duration", type=float, default=None)
    ap.add_argument("--neighbors", type=int, default=0)
    ap.add_argument("--island-size", type=int, default=4)
    ap.add_argument("--hotspots", type=int, default=2)
    ap.add_argument("--mu", type=float, default=None)
    ap.add_argument("--params", default=None)
    ap.add_argument("--backend", default=None, choices=["sim", "acme"])
    ap.add_argument("--cse-urls", default=None,
                    help="comma separated CSE base URLs, one per domain (acme backend)")
    ap.add_argument("--base-port", type=int, default=0)
    ap.add_argument("--domains", default=None,
                    help="domains hosted by THIS process, e.g. D3 (default: all of them). "
                         "One process per node is what the testbed of the paper describes.")
    ap.add_argument("--lcm-urls", default=None,
                    help="comma separated D1=http://node1:8001,D2=http://node2:8001 for the "
                         "Local Collaboration Managers that run on the other nodes")
    ap.add_argument("--overrides", default="")
    ap.add_argument("--no-requests-log", action="store_true")
    ap.add_argument("--out", default="results/one")
    a = ap.parse_args()

    par_over, flags = parse_overrides(a.overrides)
    p = Params.load(a.params, overrides=par_over)
    if a.backend:
        p.cse_backend = a.backend
    if a.mu:
        p.capacity_req_s = a.mu

    domains = [f"D{i+1}" for i in range(a.n)]
    # the events of the dynamic scenarios are placed relative to the run, so a
    # shorter run still contains its burst, its moves and its failure
    dur = a.duration if a.duration else p.duration_s
    sc = scenarios.build(a.scenario, a.level, a.n, domains,
                         background=p.background_rho, hotspots=a.hotspots,
                         move_period_s=min(30.0, max(8.0, dur / 4.0)),
                         burst_at_s=min(20.0, max(5.0, dur * 0.30)),
                         failure_at_s=min(40.0, max(8.0, dur * 0.45)),
                         central=(a.approach in ("central_alo", "nalo_m")))

    cfg = RunConfig(approach=a.approach, scenario=a.scenario, n=a.n, level=a.level,
                    delay_ms=a.delay_ms, delay_profile=a.delay_profile, seed=a.seed,
                    duration_s=a.duration, neighbors=a.neighbors,
                    island_size=a.island_size, hotspots=a.hotspots, mu=a.mu,
                    out_dir=a.out, keep_requests=not a.no_requests_log,
                    cse_urls=a.cse_urls.split(",") if a.cse_urls else None,
                    base_port=a.base_port, overrides=a.overrides,
                    local_domains=[d.strip() for d in a.domains.split(",")] if a.domains else None,
                    lcm_urls=dict(kv.split("=", 1) for kv in a.lcm_urls.split(",")) if a.lcm_urls else None)

    # the ablations of the sensitivity table act on the strategy itself
    if flags:
        import nalo.strategies as st
        original = st.make_strategy

        def patched(name, seed=0, **kw):
            if name in ("nalo", "nalo_noresv"):
                kw.update(flags)
            return original(name, seed=seed, **kw)
        st.make_strategy = patched

    summary = run_one(p, cfg, sc)
    print(json.dumps({"run": cfg.label(), "out": a.out,
                      "injected": summary.get("injected")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
