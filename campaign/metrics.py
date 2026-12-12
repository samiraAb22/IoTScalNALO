#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IoTScal-NALO - the metrics of Section 'Metrics', computed from the logs only.

Three families:
  * quality of service : Q_c (Eq. 8), success rate, mean and 95th percentile
    response time, shares of redirected and refused requests;
  * resources and balance : CPU, peak RAM, Jain index (Eq. 9), and the highest
    utilization reached by a helping CSE;
  * cost and stability of the orchestration : decision time, messages per
    second, state changes per minute, recovery time after a failure, and the
    share of each part of the loop.

The same functions are used for every approach, as the paper requires.
"""

from __future__ import annotations

import json
import os
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

IN_SLA, LATE, LOST, REFUSED = "in_sla", "late", "lost", "refused"


def _read(path: str) -> pd.DataFrame:
    if not os.path.exists(path) or os.path.getsize(path) < 5:
        return pd.DataFrame()
    return pd.read_csv(path)


def jain(values) -> float:
    v = np.asarray([max(0.0, float(x)) for x in values], dtype=float)
    if v.size == 0 or float((v * v).sum()) <= 0:
        return 1.0
    return float(v.sum() ** 2 / (v.size * (v * v).sum()))


def run_metrics(run_dir: str, warmup_s: Optional[float] = None) -> dict:
    """All the metrics of one run, as a flat record."""
    meta = {}
    meta_path = os.path.join(run_dir, "run.json")
    if os.path.exists(meta_path):
        with open(meta_path, encoding="utf-8") as f:
            meta = json.load(f)
    warm = warmup_s if warmup_s is not None else float(meta.get("warmup_s", 0.0))

    req = _read(os.path.join(run_dir, "requests.csv"))
    steps = _read(os.path.join(run_dir, "lcm_steps.csv"))
    msgs = _read(os.path.join(run_dir, "messages.csv"))
    cse = _read(os.path.join(run_dir, "cse_state.csv"))
    events = _read(os.path.join(run_dir, "events.csv"))

    rec: Dict[str, object] = {
        "run_dir": run_dir,
        # the controller writes <out>/<campaign>/<run_id>, so the campaign of a
        # run is its parent directory; it separates runs that share a scenario.
        "campaign": meta.get("campaign") or os.path.basename(os.path.dirname(run_dir)),
        "approach": meta.get("approach"), "scenario": meta.get("scenario"),
        "n": meta.get("n"), "level": meta.get("level"), "delay_ms": meta.get("delay_ms"),
        "seed": meta.get("seed"), "duration_s": meta.get("duration_s"),
        "mu": meta.get("mu"), "island_size": meta.get("island_size"),
        "hotspots": meta.get("hotspots"), "overrides": meta.get("overrides", ""),
    }

    # ------------------------------------------------- quality of service
    if not req.empty:
        r = req[req["t"] >= warm]
        total = len(r)
        rec["requests"] = total
        rec["sla_pct"] = 100.0 * (r["status"] == IN_SLA).sum() / total if total else 0.0
        rec["success_pct"] = 100.0 * r["status"].isin([IN_SLA, LATE]).sum() / total if total else 0.0
        rec["refused_pct"] = 100.0 * (r["status"] == REFUSED).sum() / total if total else 0.0
        rec["lost_pct"] = 100.0 * (r["status"] == LOST).sum() / total if total else 0.0
        moved = r[(r["destination"] != r["origin"]) & (r["destination"] != "-")]
        rec["redirected_pct"] = 100.0 * len(moved) / total if total else 0.0
        answered = r[r["status"].isin([IN_SLA, LATE])]
        rec["rtt_mean_ms"] = float(answered["rtt_ms"].mean()) if len(answered) else float("nan")
        rec["rtt_p95_ms"] = float(answered["rtt_ms"].quantile(0.95)) if len(answered) else float("nan")

        for cls, g in r.groupby("cls"):
            n = len(g)
            rec[f"sla_pct_{cls}"] = 100.0 * (g["status"] == IN_SLA).sum() / n if n else 0.0
            ga = g[g["status"].isin([IN_SLA, LATE])]
            rec[f"rtt_mean_ms_{cls}"] = float(ga["rtt_ms"].mean()) if len(ga) else float("nan")
            rec[f"rtt_p95_ms_{cls}"] = float(ga["rtt_ms"].quantile(0.95)) if len(ga) else float("nan")

        # the overloaded domain and the domains that help it
        hot = _hot_domains(steps, meta)
        for tag, doms in (("hot", hot), ("helper", [d for d in r["origin"].unique() if d not in hot])):
            g = r[r["origin"].isin(doms)]
            if len(g):
                rec[f"sla_pct_{tag}"] = 100.0 * (g["status"] == IN_SLA).sum() / len(g)
                for cls, gc in g.groupby("cls"):
                    rec[f"sla_pct_{tag}_{cls}"] = 100.0 * (gc["status"] == IN_SLA).sum() / len(gc)

    # --------------------------------------------- resources and balance
    if not cse.empty:
        c = cse[cse["t"] >= warm]
        rec["cpu_mean_pct"] = float(c["cpu_pct"].mean())
        rec["ram_peak_pct"] = float(c["ram_pct"].max())
        rho_by_dom = c.groupby("domain")["rho"].mean()
        rec["jain"] = jain(rho_by_dom.values)
        hot = _hot_domains(steps, meta)
        helpers = [d for d in rho_by_dom.index if d not in hot]
        if helpers:
            peaks = c[c["domain"].isin(helpers)].groupby("domain")["rho"].max()
            rec["helper_rho_peak"] = float(peaks.max())
            rec["helper_rho_mean"] = float(c[c["domain"].isin(helpers)]["rho"].mean())
            rec["helper_over_theta_pct"] = 100.0 * float(
                (c[c["domain"].isin(helpers)]["rho"] > 0.8).mean())

    # ------------------------------------- cost and stability of NALO
    if not steps.empty:
        s = steps[steps["t"] >= warm]
        rec["decision_ms_mean"] = float(s["decision_ms"].mean())
        rec["decision_ms_p95"] = float(s["decision_ms"].quantile(0.95))
        n_dom = max(1, s["domain"].nunique())
        rec["steps_per_domain"] = len(s) / n_dom
        changes = 0
        for _, g in s.sort_values("t").groupby("domain"):
            changes += int((g["state"] != g["state"].shift()).sum()) - 1
        dur = max(1e-6, float(s["t"].max() - s["t"].min()))
        rec["state_changes_per_min"] = 60.0 * changes / n_dom / dur
        parts = _parts_share(s)
        rec.update(parts)
    if not msgs.empty:
        m = msgs[msgs["t"] >= warm]
        dur = max(1e-6, float(m["t"].max() - m["t"].min()))
        n_dom = max(1, steps["domain"].nunique() if not steps.empty else 1)
        rec["messages_per_s"] = len(m) / dur / n_dom
        rec["messages_bytes_per_s"] = float(m["size_bytes"].sum()) / dur / n_dom
        for kind, g in m.groupby("kind"):
            rec[f"msg_{kind.lower()}_per_s"] = len(g) / dur / n_dom

    summary = meta.get("summary", {})
    lcms = summary.get("lcm", {})
    if lcms:
        rec["lcm_ram_bytes_mean"] = float(np.mean([v.get("neighbor_table_bytes", 0)
                                                   for v in lcms.values()]))
        rec["fallback_used"] = any(v.get("fallback_used") for v in lcms.values())
    if "manager" in summary:
        rec["manager_decision_ms_mean"] = summary["manager"].get("decision_ms_mean")
        rec["manager_messages"] = (summary["manager"].get("messages_in", 0)
                                   + summary["manager"].get("messages_out", 0))

    # ---------------------------------------------------- recovery time
    rec.update(_failure_window(req, events))
    rec["recovery_s"] = _recovery_time(req, events)
    if np.isinf(rec["recovery_s"]):
        rec["recovered"] = False
        rec["recovery_s"] = float("nan")
    elif np.isfinite(rec["recovery_s"]):
        rec["recovered"] = True
    if not events.empty:
        f = events[events["event"].isin(["stop_cse", "stop_lcm", "stop_manager"])]
        rec["failure_t"] = float(f["t"].iloc[0]) if len(f) else float("nan")
    return rec


def _hot_domains(steps: pd.DataFrame, meta: dict) -> List[str]:
    """The overloaded domains of the run, read back from the scenario."""
    scenario = str(meta.get("scenario", "S1")).upper()
    n = int(meta.get("n", 2) or 2)
    if scenario == "S2":
        return [f"D{i+1}" for i in range(min(int(meta.get("hotspots", 2) or 2), max(1, n - 1)))]
    if scenario == "S3":
        return [f"D{i+1}" for i in range(max(1, n - 1))]
    return ["D1"]


def _parts_share(steps: pd.DataFrame) -> dict:
    """
    Share of the decision time and of the CPU taken by each part of the loop.
    The two differ: the Reservation Manager waits for the neighbors, so it is
    expensive in time and almost free in CPU.
    """
    out: Dict[str, float] = {}
    shared = ["neighbor_table", "score", "planner", "reservation"]
    for col_name, tag in (("parts_ms", "pct"), ("parts_cpu_ms", "cpu_pct")):
        if col_name not in steps.columns:
            continue
        try:
            rows = [json.loads(x) for x in steps[col_name].dropna()]
        except Exception:
            continue
        if not rows:
            continue
        df = pd.DataFrame(rows).fillna(0.0)
        total = float(df.sum().sum())
        if total <= 0:
            continue
        for col in df.columns:
            out[f"part_{tag}_{col}"] = 100.0 * float(df[col].sum()) / total
            if tag == "pct":
                out[f"part_ms_{col}"] = float(df[col].mean())
            else:
                out[f"part_cpu_ms_{col}"] = float(df[col].mean())
        out[f"part_{tag}_shared_in_nalo_m"] = sum(out.get(f"part_{tag}_{c}", 0.0) for c in shared)
    return out


def _failure_window(req: pd.DataFrame, events: pd.DataFrame,
                    window_s: float = 20.0) -> dict:
    """
    What each approach actually delivers around a failure, on an absolute scale.

    The recovery time below is measured against the level each approach held
    before the failure, so an approach that was doing well has a higher bar to
    clear than one that was already poor. These three figures do not have that
    problem and are the ones to compare between approaches: the SLA share in the
    20 s before the failure, the share in the 20 s after it, and the drop.
    """
    out = {"sla_before_failure_pct": float("nan"),
           "sla_after_failure_pct": float("nan"),
           "sla_drop_pts": float("nan")}
    if req.empty or events.empty:
        return out
    f = events[events["event"].isin(["stop_cse", "stop_lcm", "stop_manager"])]
    if not len(f):
        return out
    t_fail = float(f["t"].iloc[0])
    r = req.copy()
    r["ok"] = (r["status"] == IN_SLA).astype(float)
    before = r[(r["t"] >= max(0.0, t_fail - window_s)) & (r["t"] < t_fail)]
    after = r[(r["t"] >= t_fail) & (r["t"] < t_fail + window_s)]
    if len(before):
        out["sla_before_failure_pct"] = 100.0 * float(before["ok"].mean())
    if len(after):
        out["sla_after_failure_pct"] = 100.0 * float(after["ok"].mean())
    if len(before) and len(after):
        out["sla_drop_pts"] = out["sla_before_failure_pct"] - out["sla_after_failure_pct"]
    return out


def _recovery_time(req: pd.DataFrame, events: pd.DataFrame,
                   window_s: float = 2.0, tolerance: float = 5.0,
                   hold_s: float = 5.0) -> float:
    """
    Time between the failure and the moment the SLA share of the system comes
    back within 5 points of its level before the failure and stays there for 5 s.

    Read it beside `sla_after_failure_pct`: the target is each approach's own
    level before the failure, so this number compares an approach with itself,
    never two approaches with each other.
    """
    if req.empty or events.empty:
        return float("nan")
    f = events[events["event"].isin(["stop_cse", "stop_lcm", "stop_manager"])]
    if not len(f):
        return float("nan")
    t_fail = float(f["t"].iloc[0])
    r = req.copy()
    r["ok"] = (r["status"] == IN_SLA).astype(float)
    r["bin"] = (r["t"] // window_s) * window_s
    series = r.groupby("bin")["ok"].mean() * 100.0
    before = series[(series.index >= max(0.0, t_fail - 20.0)) & (series.index < t_fail)]
    if before.empty:
        return float("nan")
    target = float(before.mean()) - tolerance
    after = series[series.index >= t_fail]
    need = int(np.ceil(hold_s / window_s))
    vals = after.values
    idx = after.index.values
    for i in range(len(vals)):
        if vals[i] >= target and all(vals[j] >= target for j in range(i, min(i + need, len(vals)))):
            if i + need <= len(vals):
                return float(idx[i] - t_fail)
    # a failure happened and the system never came back inside the run: the value
    # is censored, not missing. It is reported as the time left after the failure.
    return float("inf") if len(vals) else float("nan")


def collect(results_root: str, warmup_s: Optional[float] = None) -> pd.DataFrame:
    """Walk a results tree and build one row per run."""
    rows = []
    for dirpath, _dirs, files in os.walk(results_root):
        if "run.json" in files:
            try:
                rows.append(run_metrics(dirpath, warmup_s))
            except Exception as e:
                print(f"[warn] {dirpath}: {e}")
    return pd.DataFrame(rows)