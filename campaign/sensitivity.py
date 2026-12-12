#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IoTScal-NALO - the sensitivity and ablation studies
(Table 'Planned sensitivity and ablation studies').

Each study changes one parameter of NALO and keeps the others fixed, on the
hotspot scenario with N = 4 and two load levels. The ablations remove one part
of NALO at a time; the reservation itself is already covered by the baseline
'NALO without reservation'.

    python3 -m campaign.sensitivity --results results/full --out analysis/full
"""

from __future__ import annotations

import argparse
import os
from typing import Dict, List

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from campaign.figures import IOT_DARK, IOT_MID, _mean_ci, _setup
from campaign.metrics import collect
from campaign.stats import fmt_ci

QUESTION = {
    "gamma_prime": "near or light neighbors?",
    "lease_s": "messages or blocked capacity?",
    "summary_period_s": "freshness or messages?",
    "candidates_per_class": "is two enough?",
    "check_sla": "protection of e-health (deadline check removed)",
    "order_classes": "value of urgent-first placement (class order removed)",
}
METRICS = [("sla_pct", "SLA share of the system (%)", 1),
           ("sla_pct_ehealth", "SLA share of e-health (%)", 1),
           ("messages_per_s", "control messages per second", 2),
           ("helper_rho_peak", "peak utilization of a helper", 2),
           ("decision_ms_mean", "decision time (ms)", 2)]


def split_overrides(df: pd.DataFrame) -> pd.DataFrame:
    d = df[df["overrides"].astype(str).str.len() > 0].copy()
    if d.empty:
        return d
    d["param"] = d["overrides"].str.split("=").str[0]
    d["value"] = d["overrides"].str.split("=").str[1]
    return d


def main() -> None:
    ap = argparse.ArgumentParser(description="sensitivity and ablation studies")
    ap.add_argument("--results", required=True)
    ap.add_argument("--out", default="analysis")
    a = ap.parse_args()

    os.makedirs(os.path.join(a.out, "figures"), exist_ok=True)
    df = collect(a.results)
    if df.empty or "overrides" not in df:
        print("no sensitivity run found under", a.results)
        return
    d = split_overrides(df)
    if d.empty:
        print("no run with an override; build a plan with --campaign sensitivity")
        return

    # the reference is the same configuration without any override
    base = df[(df["overrides"].astype(str).str.len() == 0)
              & (df["approach"] == "nalo") & (df["scenario"] == "S1")]

    rows: Dict[str, Dict[str, str]] = {}
    for (param, value), g in d.groupby(["param", "value"]):
        key = f"{param} = {value}"
        rows[key] = {label: fmt_ci(g[col].values, dg)
                     for col, label, dg in METRICS if col in g}
        rows[key]["question"] = QUESTION.get(param, "")
    if not base.empty:
        rows["reference (no change)"] = {label: fmt_ci(base[col].values, dg)
                                         for col, label, dg in METRICS if col in base}
        rows["reference (no change)"]["question"] = ""
    t = pd.DataFrame(rows).T
    t.to_csv(os.path.join(a.out, "sensitivity.csv"))
    print(t.to_string())

    _setup()
    params = sorted(d["param"].unique())
    cols = min(3, len(params))
    rowsn = (len(params) + cols - 1) // cols
    fig, axes = plt.subplots(rowsn, cols, figsize=(4.0 * cols, 3.0 * rowsn), squeeze=False)
    for ax, param in zip([x for r in axes for x in r], params):
        g = d[d["param"] == param]
        vals = sorted(g["value"].unique(), key=lambda v: (len(v), v))
        for col, label, color in (("sla_pct", "system", IOT_DARK),
                                  ("sla_pct_ehealth", "e-health", IOT_MID)):
            if col not in g:
                continue
            y, e = [], []
            for v in vals:
                m, h = _mean_ci(g[g["value"] == v][col])
                y.append(m); e.append(h)
            ax.errorbar(range(len(vals)), y, yerr=e, marker="o", ms=4, capsize=2,
                        lw=1.8, color=color, label=label)
        if not base.empty and "sla_pct" in base:
            ax.axhline(float(base["sla_pct"].mean()), color="grey", ls="--", lw=1,
                       label="reference")
        ax.set_xticks(range(len(vals))); ax.set_xticklabels(vals)
        ax.set_title(f"{param}\n{QUESTION.get(param, '')}", fontsize=9)
        ax.set_ylabel("requests within SLA (%)")
    for ax in [x for r in axes for x in r][len(params):]:
        ax.set_visible(False)
    axes[0][0].legend(frameon=False, fontsize=8)
    fig.tight_layout()
    path = os.path.join(a.out, "figures", "sensitivity.png")
    fig.savefig(path, dpi=200, bbox_inches="tight")
    print("figure:", path)


if __name__ == "__main__":
    main()
