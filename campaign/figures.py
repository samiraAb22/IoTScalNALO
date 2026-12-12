#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IoTScal-NALO - the figures marked 'to be produced' in the draft.

Colors follow the palette of the figures of the previous IoTScal paper, so that
the result figures sit beside the TikZ ones without a jump in style.
"""

from __future__ import annotations

import os
from typing import Dict, List, Optional

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

IOT_LIGHT, IOT_MID, IOT_DARK, IOT_LINE = "#DBECFD", "#B0D0FA", "#1E5991", "#243E63"
PALETTE = {
    "no_collab": "#9e9e9e", "iotscal_com": "#8C6D46", "iotscal_alo": "#D9A441",
    "central_alo": "#E07B39", "random": "#9CCB86",
    "round_robin": "#6BA368", "power_of_two": "#B0D0FA", "nalo_noresv": "#7D5BA6",
    "nalo": "#1E5991", "nalo_m": "#C0392B",
}
NICE = {"no_collab": "No collaboration", "iotscal_com": "IoTScal-CoM",
        "iotscal_alo": "IoTScal-ALO", "central_alo": "Central ALO", "random": "Random",
        "round_robin": "Round-robin", "power_of_two": "Power of two",
        "nalo_noresv": "NALO without reservation", "nalo": "NALO", "nalo_m": "NALO-M"}
CLASS_LABEL = {"ehealth": "E-health (100 ms)", "industry": "Industry (200 ms)",
               "transport": "Transportation (300 ms)"}
ORDER = ["no_collab", "iotscal_com", "iotscal_alo", "central_alo", "random",
         "round_robin", "power_of_two", "nalo_noresv", "nalo", "nalo_m"]


def _setup():
    plt.rcParams.update({
        "font.size": 9, "axes.titlesize": 10, "axes.labelsize": 9,
        "legend.fontsize": 8, "axes.grid": True, "grid.alpha": 0.25,
        "grid.linestyle": "-", "axes.axisbelow": True, "figure.dpi": 150,
        "axes.spines.top": False, "axes.spines.right": False,
    })


def _save(fig, path: str):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    fig.tight_layout()
    fig.savefig(path, dpi=200, bbox_inches="tight")
    plt.close(fig)
    print("  figure:", path)


def _present(df: pd.DataFrame) -> List[str]:
    return [a for a in ORDER if a in set(df["approach"])]


def _mean_ci(g: pd.Series):
    v = g.dropna().astype(float).values
    if v.size == 0:
        return np.nan, 0.0
    if v.size < 2:
        return float(v.mean()), 0.0
    from scipy import stats
    half = stats.t.ppf(0.975, v.size - 1) * v.std(ddof=1) / np.sqrt(v.size)
    return float(v.mean()), float(half)


# ------------------------------------------- comparison with the prior work
def prior_work(d: pd.DataFrame, path: str) -> None:
    _setup()
    order = [a for a in ("no_collab", "iotscal_com", "iotscal_alo", "nalo")
             if a in set(d["approach"])]
    ns = sorted(d["n"].dropna().unique())
    fig, axes = plt.subplots(1, len(ns), figsize=(3.6 * len(ns), 3.4), sharey=True, squeeze=False)
    for ax, n in zip(axes[0], ns):
        g = d[d["n"] == n]
        for ap in order:
            sub = g[g["approach"] == ap]
            xs = sorted(sub["level"].dropna().unique())
            y, e = [], []
            for x in xs:
                m, h = _mean_ci(sub[sub["level"] == x]["sla_pct"])
                y.append(m); e.append(h)
            ax.errorbar(xs, y, yerr=e, marker="o", ms=4, capsize=2, lw=1.8,
                        color=PALETTE.get(ap), label=NICE.get(ap, ap))
        ax.set_title(f"N = {int(n)} CSEs")
        ax.set_xlabel(r"load factor $\rho$")
        ax.set_ylim(0, 102)
    axes[0][0].set_ylabel("requests within SLA (%)")
    axes[0][-1].legend(frameon=False, fontsize=8)
    fig.suptitle("NALO against the two systems it builds on", y=1.04)
    _save(fig, path)


# ------------------------------------------------------------------ RQ1
def rq1_classes(d: pd.DataFrame, path: str) -> None:
    _setup()
    classes = ["ehealth", "industry", "transport"]
    fig, axes = plt.subplots(1, 3, figsize=(10.5, 3.2), sharey=True)
    for ax, cls in zip(axes, classes):
        col = f"sla_pct_{cls}"
        if col not in d:
            continue
        for ap in _present(d):
            g = d[d["approach"] == ap].groupby("level")[col]
            x = sorted(g.groups)
            y = [_mean_ci(g.get_group(k))[0] for k in x]
            e = [_mean_ci(g.get_group(k))[1] for k in x]
            ax.errorbar(x, y, yerr=e, marker="o", ms=4, capsize=2, lw=1.6,
                        color=PALETTE.get(ap), label=NICE.get(ap, ap))
        ax.set_title(CLASS_LABEL[cls])
        ax.set_xlabel(r"load factor $\rho$")
        ax.set_ylim(0, 102)
    axes[0].set_ylabel("requests within SLA (%)")
    axes[-1].legend(frameon=False, loc="upper right")
    fig.suptitle("RQ1 - SLA share per class, two CSEs on two nodes", y=1.04)
    _save(fig, path)


# ------------------------------------------------------------------ RQ2
def rq2_scale(d: pd.DataFrame, level: float, path: str) -> None:
    _setup()
    g = d[d["level"] == level]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10, 3.4))
    ns = sorted(g["n"].dropna().unique())
    approaches = _present(g)
    width = 0.8 / max(1, len(approaches))
    for k, ap in enumerate(approaches):
        sub = g[g["approach"] == ap]
        y, e = [], []
        for n in ns:
            m, h = _mean_ci(sub[sub["n"] == n]["sla_pct"])
            y.append(m); e.append(h)
        x = np.arange(len(ns)) + k * width - 0.4 + width / 2
        ax1.bar(x, y, width, yerr=e, capsize=2, color=PALETTE.get(ap),
                label=NICE.get(ap, ap), edgecolor="white", linewidth=0.4)
    ax1.set_xticks(np.arange(len(ns))); ax1.set_xticklabels([f"N={int(n)}" for n in ns])
    ax1.set_ylabel("requests within SLA (%)")
    ax1.set_title(f"(a) SLA share of the system, " + r"$\rho$=" + f"{level}")
    ax1.legend(frameon=False, fontsize=7, ncol=2)

    for ap in [a for a in ("central_alo", "nalo", "nalo_m", "power_of_two") if a in approaches]:
        sub = g[g["approach"] == ap]
        y, e = [], []
        for n in ns:
            m, h = _mean_ci(sub[sub["n"] == n]["decision_ms_mean"])
            y.append(m); e.append(h)
        ax2.errorbar(ns, y, yerr=e, marker="s", ms=5, capsize=3, lw=1.8,
                     color=PALETTE.get(ap), label=NICE.get(ap, ap))
    ax2.set_xlabel("number of CSEs N"); ax2.set_ylabel("decision time per step (ms)")
    ax2.set_title("(b) cost of one decision")
    ax2.legend(frameon=False)
    _save(fig, path)


# ------------------------------------------------------------------ RQ3
def rq3_herd(d: pd.DataFrame, path: str) -> None:
    _setup()
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10, 3.4))
    approaches = _present(d)
    x = np.arange(len(approaches))
    peaks = [_mean_ci(d[d["approach"] == a]["helper_rho_peak"]) for a in approaches]
    ax1.bar(x, [p[0] for p in peaks], 0.6, yerr=[p[1] for p in peaks], capsize=3,
            color=[PALETTE.get(a) for a in approaches], edgecolor="white")
    ax1.axhline(0.8, color="black", ls="--", lw=1.2, label=r"$\theta$ = 0.8")
    ax1.set_xticks(x); ax1.set_xticklabels([NICE.get(a, a) for a in approaches],
                                           rotation=20, ha="right")
    ax1.set_ylabel(r"peak utilization $\rho$ of a helping CSE")
    ax1.set_title("(a) does the helper get overloaded?")
    ax1.legend(frameon=False)

    own = [_mean_ci(d[d["approach"] == a]["sla_pct_helper"]) for a in approaches]
    ax2.bar(x, [p[0] for p in own], 0.6, yerr=[p[1] for p in own], capsize=3,
            color=[PALETTE.get(a) for a in approaches], edgecolor="white")
    ax2.set_xticks(x); ax2.set_xticklabels([NICE.get(a, a) for a in approaches],
                                           rotation=20, ha="right")
    ax2.set_ylabel("SLA share of its own traffic (%)")
    ax2.set_title("(b) what the helper pays")
    fig.suptitle("RQ3 - several CSEs overloaded at the same time (S2)", y=1.04)
    _save(fig, path)


# ------------------------------------------------------------------ RQ4
def rq4_delay(d: pd.DataFrame, path: str) -> None:
    _setup()
    classes = ["ehealth", "industry", "transport"]
    fig, axes = plt.subplots(1, 3, figsize=(10.5, 3.2), sharey=True)
    for ax, cls in zip(axes, classes):
        col = f"sla_pct_{cls}"
        if col not in d:
            continue
        for ap in [a for a in ("central_alo", "nalo", "nalo_m") if a in set(d["approach"])]:
            sub = d[d["approach"] == ap]
            xs = sorted(sub["delay_ms"].dropna().unique())
            y, e = [], []
            for x in xs:
                m, h = _mean_ci(sub[sub["delay_ms"] == x][col])
                y.append(m); e.append(h)
            ax.errorbar(xs, y, yerr=e, marker="o", ms=4, capsize=2, lw=1.8,
                        color=PALETTE.get(ap), label=NICE.get(ap, ap))
        ax.set_title(CLASS_LABEL[cls]); ax.set_xlabel("added delay (ms)")
        ax.set_ylim(0, 102)
    axes[0].set_ylabel("requests within SLA (%)")
    axes[-1].legend(frameon=False)
    fig.suptitle("RQ4 - effect of the network delay on each traffic class", y=1.04)
    _save(fig, path)


# ------------------------------------------------------------------ RQ5
def rq5_failure(d: pd.DataFrame, path: str, results_root: Optional[str] = None) -> None:
    _setup()
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.4), sharey=True)
    for ax, sc in zip(axes, ["S5", "S6"]):
        sub = d[d["scenario"] == sc]
        if sub.empty:
            ax.set_visible(False)
            continue
        for ap in _present(sub):
            runs = sub[sub["approach"] == ap]["run_dir"].tolist()
            series = _sla_over_time(runs)
            if series is None:
                continue
            ax.plot(series.index, series.values, lw=1.8, color=PALETTE.get(ap),
                    label=NICE.get(ap, ap))
        t_fail = sub["failure_t"].dropna()
        if len(t_fail):
            ax.axvline(float(t_fail.iloc[0]), color="black", ls="--", lw=1.1,
                       label="failure")
        ax.set_title(f"{sc}: " + ("a helping CSE stops" if sc == "S5"
                                  else "a decision maker stops"))
        ax.set_xlabel("time (s)")
    axes[0].set_ylabel("requests within SLA (%)")
    axes[0].legend(frameon=False, fontsize=8)
    fig.suptitle("RQ5 - behaviour around a failure", y=1.04)
    _save(fig, path)


def _sla_over_time(run_dirs: List[str], window_s: float = 2.0) -> Optional[pd.Series]:
    frames = []
    for rd in run_dirs:
        path = os.path.join(rd, "requests.csv")
        if not os.path.exists(path):
            continue
        r = pd.read_csv(path)
        if r.empty:
            continue
        r["ok"] = (r["status"] == "in_sla").astype(float)
        r["bin"] = (r["t"] // window_s) * window_s
        frames.append(r.groupby("bin")["ok"].mean() * 100.0)
    if not frames:
        return None
    return pd.concat(frames, axis=1).mean(axis=1)


# ------------------------------------------------------------------ RQ6
def rq6_parts(d: pd.DataFrame, path: str) -> None:
    _setup()
    cols = [c.replace("part_pct_", "") for c in d.columns
            if c.startswith("part_pct_") and c != "part_pct_shared_in_nalo_m"]
    if not cols:
        return
    t_vals = {k: float(d[f"part_pct_{k}"].mean()) for k in cols if f"part_pct_{k}" in d}
    c_vals = {k: float(d[f"part_cpu_pct_{k}"].mean()) for k in cols
              if f"part_cpu_pct_{k}" in d}
    names = [k for k, _ in sorted(t_vals.items(), key=lambda kv: -kv[1])]
    shared = {"neighbor_table", "score", "planner", "reservation"}
    y = np.arange(len(names))[::-1]
    fig, ax = plt.subplots(figsize=(7.6, 3.6))
    h = 0.38
    ax.barh(y + h / 2, [t_vals[n] for n in names],
            h, color=[IOT_DARK if n in shared else IOT_MID for n in names],
            edgecolor="white", label="decision time")
    if c_vals:
        ax.barh(y - h / 2, [c_vals.get(n, 0.0) for n in names], h,
                color="#E07B39", edgecolor="white", alpha=0.9, label="CPU")
    for yi, n in zip(y, names):
        ax.text(t_vals[n] + 0.8, yi + h / 2, f"{t_vals[n]:.1f}%", va="center", fontsize=7)
        if c_vals:
            ax.text(c_vals.get(n, 0.0) + 0.8, yi - h / 2, f"{c_vals.get(n, 0.0):.1f}%",
                    va="center", fontsize=7, color="#8a4a18")
    ax.set_yticks(y); ax.set_yticklabels(names)
    ax.set_xlabel("share of the total of the Local Collaboration Manager (%)")
    ax.set_title("RQ6 - cost of each part of the Local Collaboration Manager\n"
                 "(blue = time, dark blue = the four parts shared in NALO-M; orange = CPU)")
    ax.legend(frameon=False, loc="lower right")
    _save(fig, path)


def rq6_cost(d: pd.DataFrame, path: str) -> None:
    _setup()
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.5, 3.2))
    ns = sorted(d["n"].dropna().unique())
    for ax, col, label in ((ax1, "messages_per_s", "control messages per second"),
                           (ax2, "decision_ms_mean", "decision time per step (ms)")):
        y, e = [], []
        for n in ns:
            m, h = _mean_ci(d[d["n"] == n][col])
            y.append(m); e.append(h)
        ax.errorbar(ns, y, yerr=e, marker="o", ms=5, capsize=3, lw=1.8, color=IOT_DARK)
        ax.set_xlabel("number of CSEs N"); ax.set_ylabel(label)
        ax.set_ylim(bottom=0)
    fig.suptitle("RQ6 - the cost of NALO per Local Collaboration Manager", y=1.03)
    _save(fig, path)


# ------------------------------------------------------------------ RQ7
def rq7_hier(d: pd.DataFrame, path: str) -> None:
    _setup()
    metrics = [("sla_pct", "SLA share (%)"), ("decision_ms_mean", "decision time (ms)"),
               ("messages_per_s", "messages per second")]
    fig, axes = plt.subplots(1, 3, figsize=(10.5, 3.2))
    ns = sorted(d["n"].dropna().unique())
    for ax, (col, label) in zip(axes, metrics):
        width = 0.35
        for k, ap in enumerate(["nalo", "nalo_m"]):
            sub = d[d["approach"] == ap]
            y, e = [], []
            for n in ns:
                m, h = _mean_ci(sub[sub["n"] == n][col])
                y.append(m); e.append(h)
            ax.bar(np.arange(len(ns)) + (k - 0.5) * width, y, width, yerr=e, capsize=3,
                   color=PALETTE.get(ap), label=NICE.get(ap, ap), edgecolor="white")
        ax.set_xticks(np.arange(len(ns)))
        ax.set_xticklabels([f"N={int(n)}" for n in ns])
        ax.set_ylabel(label)
    axes[0].legend(frameon=False)
    fig.suptitle("RQ7 - NALO-D against NALO-M", y=1.04)
    _save(fig, path)
