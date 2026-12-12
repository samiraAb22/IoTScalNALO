#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IoTScal-NALO - Load Score Engine (Analyze) and local need.

Both formulas come unchanged from IoTScal-ALO, as stated in the implementation
section of the paper: only the way they are used changes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .params import LOCAL, NORMAL, OFFLOAD, Params, SHED


def clip01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


@dataclass
class Kpi:
    """One reading of the state of a CSE (output of the Local Monitor)."""
    rtt_ms: float = 0.0           # mean response time over the last step
    success_ratio: float = 1.0    # S_j, share of requests answered in time
    cpu_pct: float = 0.0          # CPU of the node
    ram_pct: float = 0.0          # RAM of the node
    rho: float = 0.0              # utilization Lambda_j / mu_j
    lam_total: float = 0.0        # total arrival rate at the CSE (req/s)
    lam_class: Dict[str, float] = field(default_factory=dict)
    served: int = 0
    in_sla: int = 0

    def as_dict(self) -> dict:
        return {"rtt_ms": round(self.rtt_ms, 2), "success_ratio": round(self.success_ratio, 4),
                "cpu_pct": round(self.cpu_pct, 2), "ram_pct": round(self.ram_pct, 2),
                "rho": round(self.rho, 4), "lam_total": round(self.lam_total, 3),
                "lam_class": {k: round(v, 3) for k, v in self.lam_class.items()}}


def load_score(kpi: Kpi, p: Params, cls: Optional[str] = None) -> float:
    """
    Eq. (1) of the paper, returned on a 0-100 scale:

        L = 100 * w_c * ( k1 RTT_norm + k2 (1 - S) + k3 UTIL_norm + k4 RAM_norm )

    The third term is the utilization of the CSE. On a real node it can be read
    from the CPU; in the simulated backend the CPU of the host says nothing about
    the CSE, so `utilization_source` selects cpu, rho, or the larger of the two.
    """
    rtt_n = clip01(kpi.rtt_ms / p.rtt_max_ms)
    loss_n = clip01(1.0 - kpi.success_ratio)
    cpu_n = clip01(kpi.cpu_pct / 100.0)
    rho_n = clip01(kpi.rho)
    if p.utilization_source == "cpu":
        util_n = cpu_n
    elif p.utilization_source == "rho":
        util_n = rho_n
    else:
        util_n = max(cpu_n, rho_n)
    ram_n = clip01(kpi.ram_pct / p.ram_max_pct)

    w = p.weight(cls) if cls else 1.0
    score = 100.0 * w * (p.k_latency * rtt_n + p.k_loss * loss_n
                         + p.k_util * util_n + p.k_ram * ram_n)
    return round(min(score, 100.0), 3)


def local_need(lam_total: float, mu: float, p: Params) -> float:
    """
    Eq. (5): r_i = max(0, (lambda_i - u mu_i) / lambda_i).

    Computed on the arriving load and not on the load the CSE keeps, so that the
    value does not collapse as soon as some requests leave (no on/off cycling).
    """
    if lam_total <= 0.0:
        return 0.0
    return max(0.0, (lam_total - p.u_target * mu) / lam_total)


class NeedController:
    """
    Start and stop rules plus smoothing, as described in 'Local Need':
    start offloading when the score goes above `score_start`, stop only after
    `stop_steps` consecutive steps below `score_stop`, and move the share with
    r <- r + alpha (r_target - r).
    """

    def __init__(self, p: Params):
        self.p = p
        self.active = False
        self.below_stop = 0
        self.r = 0.0
        self.state = NORMAL

    def update(self, score: float, r_target: float) -> float:
        p = self.p
        if not self.active:
            if score > p.score_start and r_target > 0.0:
                self.active = True
                self.below_stop = 0
        else:
            if score < p.score_stop:
                self.below_stop += 1
                if self.below_stop >= p.stop_steps:
                    self.active = False
                    self.below_stop = 0
            else:
                self.below_stop = 0

        target = r_target if self.active else 0.0
        self.r += p.alpha * (target - self.r)
        if self.r < 1e-3:
            self.r = 0.0
        return self.r

    def set_state(self, state: str) -> bool:
        """Store the new state; returns True when it changed (counted for RQ6)."""
        changed = state != self.state
        self.state = state
        return changed


def split_by_class(rate: float, lam_class: Dict[str, float]) -> Dict[str, float]:
    """Spread a total rate over the classes in proportion to their arrivals."""
    total = sum(lam_class.values())
    if total <= 0:
        return {c: 0.0 for c in lam_class}
    return {c: rate * v / total for c, v in lam_class.items()}


def jain_index(values: List[float]) -> float:
    """Eq. (9): equals 1 when every CSE is equally busy, 1/N in the worst case."""
    vals = [max(0.0, v) for v in values]
    s = sum(vals)
    sq = sum(v * v for v in vals)
    if sq <= 0:
        return 1.0
    return (s * s) / (len(vals) * sq)


__all__ = ["Kpi", "load_score", "local_need", "NeedController", "split_by_class",
           "jain_index", "clip01", "NORMAL", "OFFLOAD", "SHED", "LOCAL"]
