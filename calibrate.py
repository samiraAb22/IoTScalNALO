#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IoTScal-NALO - calibration of the capacity mu of a CSE.

As in the previous work, the request rate of one CSE is raised step by step and
the capacity is the highest rate at which the CSE still answers almost all
requests in time. The same measurement is done on every node type used in a
campaign, and all the approaches of a campaign then use the same value.

    python3 calibrate.py --backend sim                       # the simulated CSE
    python3 calibrate.py --backend acme --cse-url http://127.0.0.1:7579/cse-in
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from nalo.cse import make_cse
from nalo.params import CLASS_ORDER, Params


def measure(params: Params, rate: float, seconds: float, cse_url=None, seed=1) -> dict:
    # the CSE keeps its own service rate; only the arrival rate is raised
    cse = make_cse(params, "CAL", params.capacity_req_s, cse_url=cse_url, seed=seed)
    cse.start()
    done = []
    rng = random.Random(seed)
    shares = [(c, params.classes[c].share) for c in CLASS_ORDER]
    end = time.time() + seconds
    sent = 0
    while time.time() < end:
        u, acc, cls = rng.random(), 0.0, CLASS_ORDER[-1]
        for c, s in shares:
            acc += s
            if u < acc:
                cls = c
                break
        cse.submit(cls, b"x" * params.classes[cls].payload_bytes,
                   (lambda c: lambda s: done.append((c, s)))(cls))
        sent += 1
        time.sleep(rng.expovariate(rate))
    time.sleep(min(params.request_timeout_s, 3.0))
    cse.stop()
    time.sleep(0.2)

    n = len(done) or 1
    in_sla = sum(1 for _, s in done if s.in_sla)
    ok = sum(1 for _, s in done if s.ok)
    rtt = [s.rtt_ms for _, s in done if s.ok]
    per_class = {}
    for c in CLASS_ORDER:
        g = [s for cc, s in done if cc == c]
        per_class[c] = round(100.0 * sum(1 for s in g if s.in_sla) / len(g), 1) if g else 0.0
    return {"rate": rate, "sent": sent, "answered": n,
            "sla_pct": round(100.0 * in_sla / n, 2),
            "success_pct": round(100.0 * ok / n, 2),
            "rtt_mean_ms": round(sum(rtt) / len(rtt), 1) if rtt else None,
            "sla_pct_by_class": per_class}


def main() -> None:
    ap = argparse.ArgumentParser(description="measure the capacity of a CSE")
    ap.add_argument("--params", default=None)
    ap.add_argument("--backend", default=None, choices=["sim", "acme"])
    ap.add_argument("--cse-url", default=None)
    ap.add_argument("--from-rate", type=float, default=4.0)
    ap.add_argument("--to-rate", type=float, default=40.0)
    ap.add_argument("--step", type=float, default=2.0)
    ap.add_argument("--seconds", type=float, default=20.0)
    ap.add_argument("--target-sla", type=float, default=95.0,
                    help="'almost all requests in time', in percent")
    ap.add_argument("--target-answered", type=float, default=99.0,
                    help="'almost all requests answered before the timeout', in percent")
    ap.add_argument("--out", default="results/calibration")
    a = ap.parse_args()

    p = Params.load(a.params)
    if a.backend:
        p.cse_backend = a.backend
    os.makedirs(a.out, exist_ok=True)

    rows, cap_sla, cap_thr = [], None, None
    rate = a.from_rate
    print(f"{'rate':>6} {'SLA%':>7} {'answer%':>8} {'rtt mean':>9}   per class")
    while rate <= a.to_rate + 1e-9:
        r = measure(p, rate, a.seconds, a.cse_url)
        rows.append(r)
        print(f"{rate:6.1f} {r['sla_pct']:7.1f} {r['success_pct']:8.1f} "
              f"{str(r['rtt_mean_ms']):>9}   {r['sla_pct_by_class']}")
        if r["sla_pct"] >= a.target_sla:
            cap_sla = rate
        if r["success_pct"] >= a.target_answered:
            cap_thr = rate
        rate += a.step

    # knee of the curve: the rate at which the SLA share falls below half of its
    # value at low load. It is the most robust reading on a short calibration,
    # because the 10 s timeout needs a long run before it starts to bite.
    cap_knee = None
    if rows:
        base = max(r["sla_pct"] for r in rows)
        for r in rows:
            if r["sla_pct"] >= base / 2:
                cap_knee = r["rate"]
    capacity = cap_knee or cap_thr or cap_sla
    out = {"capacity_req_s": capacity,
           "capacity_knee_req_s": cap_knee,
           "capacity_throughput_req_s": cap_thr,
           "capacity_sla_req_s": cap_sla,
           "target_sla_pct": a.target_sla, "target_answered_pct": a.target_answered,
           "backend": p.cse_backend, "curve": rows,
           "note": ("capacity_throughput = highest rate at which the CSE still answers "
                    "almost every request before the timeout; this is the saturation "
                    "point, so rho = 1 means saturation and the load levels of the paper "
                    "keep their meaning. capacity_sla = highest rate at which almost "
                    "every request is also inside its deadline; it is lower, because the "
                    "e-health deadline of 100 ms is only a few service times.")}
    with open(os.path.join(a.out, "calibration.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)

    fig, ax = plt.subplots(figsize=(6.5, 3.6))
    ax.plot([r["rate"] for r in rows], [r["sla_pct"] for r in rows], "o-",
            color="#1E5991", label="within SLA")
    ax.plot([r["rate"] for r in rows], [r["success_pct"] for r in rows], "s--",
            color="#B0D0FA", label="answered")
    ax.axhline(a.target_sla, color="black", ls=":", lw=1, label=f"{a.target_sla:g}%")
    if cap_knee:
        ax.axvline(cap_knee, color="#C0392B", ls="--", lw=1.2,
                   label=f"capacity = {cap_knee:g} req/s")
    if cap_sla:
        ax.axvline(cap_sla, color="#1E5991", ls=":", lw=1.2,
                   label=f"deadline = {cap_sla:g} req/s")
    ax.set_xlabel("request rate (req/s)"); ax.set_ylabel("requests (%)")
    ax.set_title("Calibration of the capacity of a CSE")
    ax.legend(frameon=False); ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(os.path.join(a.out, "calibration.png"), dpi=200)

    print(f"\ncapacity (knee of the SLA curve)                  = {cap_knee} req/s")
    print(f"capacity (saturation, >= {a.target_answered:g}% answered) = {cap_thr} req/s")
    print(f"capacity (deadline,   >= {a.target_sla:g}% within SLA)  = {cap_sla} req/s")
    print(f"written to {a.out}/calibration.json and calibration.png")
    if capacity:
        print(f"set cse.capacity_req_s = {capacity} in the parameter file "
              f"(the knee of the curve, so that rho = 1 means saturation).")


if __name__ == "__main__":
    main()
