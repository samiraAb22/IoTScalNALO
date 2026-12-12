#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IoTScal-NALO - step 6 of the pipeline: the tables and figures of the paper.

    python3 -m campaign.analyze --results results/quick --out analysis/quick

Produces, under --out:
  metrics.csv            one row per run, every metric
  rq1_n2.csv ... rq7.csv the tables of Section 'Experimental Results'
  tables.tex             the same tables as LaTeX bodies, ready to paste
  figures/*.png          the figures marked 'to be produced' in the draft
  summary.md             one short paragraph per research question, with numbers
"""

from __future__ import annotations

import argparse
import json
import os
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from campaign import figures as figs
from campaign.metrics import collect
from campaign.stats import fmt_ci, paired, table

CLASSES = ["ehealth", "industry", "transport"]
NICE = {"no_collab": "No collaboration", "iotscal_com": "IoTScal-CoM",
        "iotscal_alo": "IoTScal-ALO", "central_alo": "Central ALO",
        "random": "Random", "round_robin": "Round-robin",
        "power_of_two": "Power of two", "nalo_noresv": "NALO without reservation",
        "nalo": "NALO", "nalo_m": "NALO-M"}
ORDER = ["no_collab", "iotscal_com", "iotscal_alo", "central_alo", "random",
         "round_robin", "power_of_two", "nalo_noresv", "nalo", "nalo_m"]


def _order(df: pd.DataFrame) -> List[str]:
    return [a for a in ORDER if a in set(df["approach"])]


def _save(df: pd.DataFrame, out: str, name: str) -> None:
    df.to_csv(os.path.join(out, f"{name}.csv"))


def _latex(df: pd.DataFrame, caption: str) -> str:
    body = df.copy()
    body.index = [NICE.get(str(i), str(i)) for i in body.index]
    cols = " ".join(str(c) for c in body.columns)
    lines = [f"% {caption}", "\\toprule",
             " & " + " & ".join(str(c) for c in body.columns) + " \\\\", "\\midrule"]
    for idx, row in body.iterrows():
        lines.append(f"{idx} & " + " & ".join(str(v) for v in row.values) + " \\\\")
    lines.append("\\botrule")
    return "\n".join(lines) + "\n\n"


# --------------------------------------------------------------------- RQ 1-7
def _camp(df, name):
    """Rows of one campaign; falls back to the scenario when the tag is absent."""
    if "campaign" in df and (df["campaign"] == name).any():
        return df[df["campaign"] == name]
    return df


PRIOR = ["no_collab", "iotscal_com", "iotscal_alo", "nalo"]


def prior_work(df: pd.DataFrame, out: str, tex: List[str]) -> dict:
    """
    NALO against the two systems it builds on.

    N = 2 is the case the two previous papers were published on, so it is the one
    that answers 'does this improve on IoTScal-CoM and IoTScal-ALO'; the table
    also carries N = 4 and N = 8, where only NALO was designed to work.
    """
    d = _camp(df, "S1")
    d = d[(d["scenario"] == "S1") & (d["approach"].isin(PRIOR))]
    if d.empty:
        return {}
    cols = [("sla_pct", "SLA share (%)", 1), ("success_pct", "answered (%)", 1),
            ("sla_pct_ehealth", "e-health (%)", 1), ("sla_pct_hot", "overloaded CSE (%)", 1),
            ("rtt_p95_ms", "p95 response (ms)", 0)]
    rows = {}
    for (ap, n), g in d.groupby(["approach", "n"]):
        rows.setdefault(NICE.get(ap, ap), {}).update(
            {f"N={int(n)} {lab}": fmt_ci(g[c].values, dg) for c, lab, dg in cols if c in g})
    t = pd.DataFrame(rows).T.reindex([NICE.get(a, a) for a in PRIOR if a in set(d["approach"])])
    _save(t, out, "rq0_prior_work")
    tex.append(_latex(t, "NALO against the two systems it builds on, scenario S1"))
    figs.prior_work(d, os.path.join(out, "figures", "prior_work.png"))

    note = {}
    for n in sorted(d["n"].unique()):
        g = d[d["n"] == n]
        for base in ("no_collab", "iotscal_com", "iotscal_alo"):
            p = paired(g, "sla_pct", "nalo", base, keys=["level", "delay_ms"])
            if p:
                note[f"nalo_vs_{base}_N{int(n)}"] = p.text(" pts")
    # averaged over every load level, a gain is diluted by the levels where
    # nothing has to move; the comparison that matters is level by level
    for lv in sorted(d["level"].unique()):
        g = d[d["level"] == lv]
        for base in ("iotscal_alo", "iotscal_com"):
            p = paired(g, "sla_pct", "nalo", base, keys=["n"])
            if p:
                note[f"rho{lv}_nalo_vs_{base}"] = p.text(" pts")
        p = paired(g, "sla_pct_hot", "nalo", "iotscal_alo", keys=["n"])
        if p:
            note[f"rho{lv}_overloaded_CSE_nalo_vs_iotscal_alo"] = p.text(" pts")
    for ap, gg in d[d["n"] == 2].groupby("approach"):
        note[f"sla_N2_{ap}"] = fmt_ci(gg["sla_pct"].values)
    return note


def rq1(df: pd.DataFrame, out: str, tex: List[str]) -> dict:
    d = _camp(df, "S1")
    d = d[(d["scenario"] == "S1") & (d["n"] == 2)]
    if d.empty:
        return {}
    t = table(d, "sla_pct", "approach", "level")
    t = t.reindex([a for a in _order(d) if a in t.index])
    _save(t, out, "rq1_n2")
    tex.append(_latex(t, "RQ1, S1 with N=2: share of requests within their SLA (%)"))
    if "sla_pct_hot" in d:
        th = table(d, "sla_pct_hot", "approach", "level")
        th = th.reindex([a for a in _order(d) if a in th.index])
        _save(th, out, "rq1_n2_hot")
        tex.append(_latex(th, "RQ1, S1 with N=2: SLA share of the overloaded CSE (%)"))
    note = {}
    for lv in sorted(d["level"].unique()):
        g = d[d["level"] == lv]
        p = paired(g, "sla_pct", "nalo", "no_collab")
        if p:
            note[f"gain_vs_no_collab_rho{lv}"] = p.text(" pts")
        p2 = paired(g, "sla_pct", "nalo", "central_alo")
        if p2:
            note[f"vs_central_rho{lv}"] = p2.text(" pts")
        p3 = paired(g, "sla_pct_hot", "nalo", "no_collab")
        if p3:
            note[f"overloaded_CSE_gain_rho{lv}"] = p3.text(" pts")
    figs.rq1_classes(d, os.path.join(out, "figures", "rq1_classes.png"))
    return note


def rq2(df: pd.DataFrame, out: str, tex: List[str]) -> dict:
    d = _camp(df, "S1")
    d = d[d["scenario"] == "S1"]
    if d.empty:
        return {}
    target = 1.3 if 1.3 in set(d["level"]) else sorted(d["level"])[-1]
    g = d[d["level"] == target]
    sla = table(g, "sla_pct", "approach", "n")
    dec = table(g, "decision_ms_mean", "approach", "n", digits=2)
    sla = sla.reindex([a for a in _order(g) if a in sla.index])
    dec = dec.reindex([a for a in _order(g) if a in dec.index])
    both = sla.join(dec, lsuffix=" SLA%", rsuffix=" ms")
    if "sla_pct_hot" in g:
        hot = table(g, "sla_pct_hot", "approach", "n")
        hot = hot.reindex([a for a in _order(g) if a in hot.index])
        hot.columns = [f"hot N={c}" for c in hot.columns]
        both = both.join(hot)
    _save(both, out, "rq2_scale")
    tex.append(_latex(both, f"RQ2, S1 at rho={target}: SLA share (%) and decision time (ms)"))
    figs.rq2_scale(d, target, os.path.join(out, "figures", "rq2_scale.png"))
    note = {"level": target}
    for n in sorted(g["n"].unique()):
        gg = g[g["n"] == n]
        p = paired(gg, "sla_pct", "nalo", "central_alo", keys=["delay_ms"])
        if p:
            note[f"nalo_vs_central_N{n}"] = p.text(" pts")
        p2 = paired(gg, "decision_ms_mean", "nalo", "central_alo", keys=["delay_ms"])
        if p2:
            note[f"decision_N{n}"] = p2.text(" ms")
        p3 = paired(gg, "sla_pct_hot", "nalo", "no_collab", keys=["delay_ms"])
        if p3:
            note[f"overloaded_CSE_gain_N{n}"] = p3.text(" pts")
    return note


def rq3(df: pd.DataFrame, out: str, tex: List[str]) -> dict:
    d = _camp(df, "S2")
    d = d[d["scenario"] == "S2"]
    if d.empty:
        return {}
    cols = ["helper_rho_peak", "helper_over_theta_pct", "sla_pct_helper", "sla_pct"]
    rows = {}
    for ap, g in d.groupby("approach"):
        rows[NICE.get(ap, ap)] = {c: fmt_ci(g[c].values, 2 if "rho" in c else 1)
                                  for c in cols if c in g}
    t = pd.DataFrame(rows).T
    t = t.reindex([NICE.get(a, a) for a in _order(d)])
    _save(t, out, "rq3_herd")
    tex.append(_latex(t, "RQ3, S2: peak utilization of a helping CSE and SLA share of its own traffic"))
    figs.rq3_herd(d, os.path.join(out, "figures", "rq3_herd.png"))
    note = {}
    p = paired(d, "helper_rho_peak", "nalo", "nalo_noresv", keys=["n", "level"])
    if p:
        note["peak_rho_nalo_vs_noresv"] = p.text()
    p = paired(d, "sla_pct_helper", "nalo", "nalo_noresv", keys=["n", "level"])
    if p:
        note["helper_sla_nalo_vs_noresv"] = p.text(" pts")
    for ap, g in d.groupby("approach"):
        note[f"peak_rho_{ap}"] = fmt_ci(g["helper_rho_peak"].values, 2)
    return note


def rq4(df: pd.DataFrame, out: str, tex: List[str]) -> dict:
    d = _camp(df, "DELAY")
    d = d[(d["scenario"] == "S1") & (d["delay_ms"].notna())]
    if d.empty or d["delay_ms"].nunique() < 2:
        return {}
    rows = {}
    for (ap, dly), g in d.groupby(["approach", "delay_ms"]):
        for cls in CLASSES:
            col = f"sla_pct_{cls}"
            if col in g:
                rows.setdefault(NICE.get(ap, ap), {})[f"{cls} @{int(dly)}ms"] = \
                    fmt_ci(g[col].values)
    t = pd.DataFrame(rows).T
    _save(t, out, "rq4_delay")
    tex.append(_latex(t, "RQ4: SLA share of each class against the added delay"))
    figs.rq4_delay(d, os.path.join(out, "figures", "rq4_delay.png"))
    note = {}
    for dly in sorted(d["delay_ms"].unique()):
        g = d[d["delay_ms"] == dly]
        p = paired(g, "sla_pct_ehealth", "nalo", "central_alo", keys=["level", "n"])
        if p:
            note[f"ehealth_nalo_vs_central_d{int(dly)}"] = p.text(" pts")
    return note


def rq5(df: pd.DataFrame, out: str, tex: List[str]) -> dict:
    d = _camp(df, "FAIL")
    d = d[d["scenario"].isin(["S5", "S6"])]
    if d.empty:
        return {}
    rows = {}
    for ap, g in d.groupby("approach"):
        row = {}
        for sc, gg in g.groupby("scenario"):
            # absolute, and therefore comparable between approaches
            row[f"{sc} after (%)"] = fmt_ci(gg["sla_after_failure_pct"].values)
            row[f"{sc} drop (pts)"] = fmt_ci(gg["sla_drop_pts"].values)
            val = fmt_ci(gg["recovery_s"].values, 2)
            if "recovered" in gg:
                share = 100.0 * float(gg["recovered"].fillna(False).mean())
                row[f"{sc} back (s)"] = ("not within the run" if share == 0
                                         else val if share >= 99.9
                                         else f"{val} ({share:.0f}%)")
            else:
                row[f"{sc} back (s)"] = val
        rows[NICE.get(ap, ap)] = row
    t = pd.DataFrame(rows).T
    t = t.reindex([NICE.get(a, a) for a in _order(d) if NICE.get(a, a) in t.index])
    _save(t, out, "rq5_failure")
    tex.append(_latex(t, "RQ5: behaviour around a failure. 'after' is the SLA share of the "
                         "system in the 20 s following the failure and compares approaches; "
                         "'back' is the time to return within 5 points of that approach's own "
                         "level before the failure, which compares an approach with itself."))
    figs.rq5_failure(d, os.path.join(out, "figures", "rq5_failure.png"))

    note = {}
    for sc, g in d.groupby("scenario"):
        for ap, gg in g.groupby("approach"):
            note[f"sla_after_{sc}_{ap}"] = fmt_ci(gg["sla_after_failure_pct"].values) + " %"
        for base in ("iotscal_alo", "central_alo"):
            p = paired(g, "sla_after_failure_pct", "nalo", base)
            if p:
                note[f"{sc}_nalo_vs_{base}_after"] = p.text(" pts")
    return note


def rq6(df: pd.DataFrame, out: str, tex: List[str]) -> dict:
    d = _camp(df, "S1")
    d = d[(d["approach"] == "nalo") & (d["scenario"] == "S1")]
    if d.empty:
        return {}
    metrics = [("messages_per_s", "Control messages per second", 2),
               ("decision_ms_mean", "Decision time per step (ms)", 2),
               ("state_changes_per_min", "State changes per minute", 2),
               ("cpu_mean_pct", "CPU of the node (%)", 1)]
    rows = {}
    for label, name, dg in [(m, n, g) for m, n, g in metrics]:
        rows[name] = {int(n): fmt_ci(g[label].values, dg)
                      for n, g in d.groupby("n") if label in g}
    t = pd.DataFrame(rows).T
    _save(t, out, "rq6_cost")
    tex.append(_latex(t, "RQ6: cost and stability of NALO (mean per Local Collaboration Manager)"))

    big = d[d["n"] == d["n"].max()]
    parts = [c.replace("part_pct_", "") for c in d.columns
             if c.startswith("part_pct_") and c != "part_pct_shared_in_nalo_m"]
    pt = pd.DataFrame({
        "Decision time (%)": {k: fmt_ci(big[f"part_pct_{k}"].values, 1)
                              for k in parts if f"part_pct_{k}" in big},
        "CPU (%)": {k: fmt_ci(big[f"part_cpu_pct_{k}"].values, 1)
                    for k in parts if f"part_cpu_pct_{k}" in big},
        "Time per step (ms)": {k: fmt_ci(big[f"part_ms_{k}"].values, 3)
                               for k in parts if f"part_ms_{k}" in big},
    }).sort_index()
    if "part_pct_shared_in_nalo_m" in big:
        pt.loc["shared in NALO-M (four parts)"] = [
            fmt_ci(big["part_pct_shared_in_nalo_m"].values, 1),
            fmt_ci(big.get("part_cpu_pct_shared_in_nalo_m", pd.Series(dtype=float)).values, 1),
            "-"]
    _save(pt, out, "rq6_parts")
    tex.append(_latex(pt, "Share of each part of the Local Collaboration Manager"))
    figs.rq6_parts(big, os.path.join(out, "figures", "rq6_parts.png"))
    figs.rq6_cost(d, os.path.join(out, "figures", "rq6_cost.png"))
    note = {f"messages_per_s_N{int(n)}": fmt_ci(g["messages_per_s"].values, 2)
            for n, g in d.groupby("n")}
    note.update({f"decision_ms_N{int(n)}": fmt_ci(g["decision_ms_mean"].values, 2)
                 for n, g in d.groupby("n")})
    if "part_pct_shared_in_nalo_m" in big:
        note["shared_parts_pct"] = fmt_ci(big["part_pct_shared_in_nalo_m"].values, 1)
    return note


def rq7(df: pd.DataFrame, out: str, tex: List[str]) -> dict:
    d = _camp(df, "HIER")
    d = d[d["approach"].isin(["nalo", "nalo_m"])]
    if d.empty or d["approach"].nunique() < 2:
        return {}
    cols = ["sla_pct", "decision_ms_mean", "messages_per_s", "cpu_mean_pct"]
    rows = {}
    for (ap, n), g in d.groupby(["approach", "n"]):
        rows.setdefault(NICE.get(ap, ap), {}).update(
            {f"N={int(n)} {c}": fmt_ci(g[c].values, 2) for c in cols if c in g})
    t = pd.DataFrame(rows).T
    _save(t, out, "rq7_hier")
    tex.append(_latex(t, "RQ7: NALO-D against NALO-M"))
    figs.rq7_hier(d, os.path.join(out, "figures", "rq7_hier.png"))
    note = {}
    for n in sorted(d["n"].unique()):
        g = d[d["n"] == n]
        for m in ("sla_pct", "decision_ms_mean", "messages_per_s"):
            p = paired(g, m, "nalo_m", "nalo", keys=["level"])
            if p:
                note[f"{m}_N{int(n)}"] = p.text()
    return note


# ------------------------------------------------------------------- summary
def write_summary(out: str, notes: Dict[str, dict], df: pd.DataFrame) -> None:
    lines = ["# IoTScal-NALO - results of the campaign", "",
             f"{len(df)} runs, {df['approach'].nunique()} approaches, "
             f"N in {sorted(set(int(x) for x in df['n'].dropna()))}.", ""]
    titles = {
        "PRIOR": "Comparison with IoTScal-CoM and IoTScal-ALO",
        "RQ1": "RQ1 - two CSEs on two nodes",
        "RQ2": "RQ2 - scaling to four and eight CSEs",
        "RQ3": "RQ3 - several hotspots and the herd effect",
        "RQ4": "RQ4 - effect of the network delay",
        "RQ5": "RQ5 - failures",
        "RQ6": "RQ6 - cost and stability of the orchestration",
        "RQ7": "RQ7 - what the Orchestration Manager brings",
    }
    for key, title in titles.items():
        note = notes.get(key) or {}
        lines.append(f"## {title}")
        if not note:
            lines.append("_no run of this campaign in the results._")
        else:
            for k, v in note.items():
                lines.append(f"- **{k}**: {v}")
        lines.append("")
    lines.append("Differences are paired by repetition; a value reads "
                 "`mean [low, high] (p, n)` with a 95% confidence interval and "
                 "`*` when the paired t-test gives p < 0.05.")
    with open(os.path.join(out, "summary.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def main() -> None:
    ap = argparse.ArgumentParser(description="IoTScal-NALO: tables and figures")
    ap.add_argument("--results", required=True)
    ap.add_argument("--out", default="analysis")
    ap.add_argument("--warmup", type=float, default=None)
    a = ap.parse_args()

    os.makedirs(os.path.join(a.out, "figures"), exist_ok=True)
    df = collect(a.results, a.warmup)
    if df.empty:
        print("no run found under", a.results)
        return
    df.to_csv(os.path.join(a.out, "metrics.csv"), index=False)
    print(f"{len(df)} runs read")

    tex: List[str] = []
    notes = {}
    for key, fn in (("PRIOR", prior_work), ("RQ1", rq1), ("RQ2", rq2), ("RQ3", rq3), ("RQ4", rq4),
                    ("RQ5", rq5), ("RQ6", rq6), ("RQ7", rq7)):
        try:
            notes[key] = fn(df, a.out, tex)
        except Exception as e:
            print(f"[warn] {key}: {e}")
            notes[key] = {}
    with open(os.path.join(a.out, "tables.tex"), "w", encoding="utf-8") as f:
        f.writelines(tex)
    write_summary(a.out, notes, df)
    print("tables, figures and summary written to", a.out)


if __name__ == "__main__":
    main()