#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IoTScal-NALO - parameters.

All the constants of the paper live in config/nalo_params.json and are read here.
Nothing else in the code hard-codes a threshold, so a sensitivity study only has
to override one field (see Params.override).
"""

from __future__ import annotations

import copy
import json
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT_PARAMS = os.path.join(ROOT, "config", "nalo_params.json")

# Traffic classes, from the strictest deadline to the loosest.
CLASS_ORDER: List[str] = ["ehealth", "industry", "transport"]
# Order in which requests are refused: the least urgent class goes first.
SHED_ORDER: List[str] = ["transport", "industry", "ehealth"]

# States of a Local Collaboration Manager (Fig. "States of a Local Collaboration Manager").
NORMAL, OFFLOAD, SHED, LOCAL = "NORMAL", "OFFLOAD", "SHED", "LOCAL"


@dataclass
class TrafficClass:
    name: str
    share: float
    sla_ms: float
    arrivals: str
    payload_bytes: int
    priority: int


@dataclass
class Params:
    raw: Dict[str, Any] = field(default_factory=dict)

    # --- score, Eq. (1) ------------------------------------------------------
    k_latency: float = 0.35
    k_loss: float = 0.20
    k_util: float = 0.35
    k_ram: float = 0.10
    rtt_max_ms: float = 4000.0
    ram_max_pct: float = 100.0
    utilization_source: str = "max"
    class_weight: Dict[str, float] = field(default_factory=dict)

    # --- clocks --------------------------------------------------------------
    step_s: float = 0.5
    summary_period_s: float = 1.0
    missed_summaries_down: int = 3
    reserve_resolution_s: float = 0.25
    reserve_wait_s: float = 0.4
    lease_s: float = 3.0
    renew_fraction: float = 0.5

    # --- decision ------------------------------------------------------------
    u_target: float = 0.70
    theta: float = 0.80
    score_start: float = 50.0
    score_stop: float = 30.0
    stop_steps: int = 4
    alpha: float = 0.50
    candidate_max_score: float = 60.0
    gamma_prime: float = 0.10
    candidates_per_class: int = 2
    min_share_rate: float = 0.05
    lam_alpha: float = 0.5

    # --- traffic -------------------------------------------------------------
    classes: Dict[str, TrafficClass] = field(default_factory=dict)
    request_timeout_s: float = 10.0
    load_levels: List[float] = field(default_factory=list)
    background_rho: float = 0.5

    # --- network -------------------------------------------------------------
    added_delay_ms: float = 0.0
    delay_matrix_ms: Optional[List[List[float]]] = None

    # --- CSE -----------------------------------------------------------------
    cse_backend: str = "sim"
    capacity_req_s: float = 20.0
    sim_servers: int = 4
    sim_service_cv: float = 1.0
    sim_queue_max: int = 2000
    acme: Dict[str, Any] = field(default_factory=dict)

    # --- messages ------------------------------------------------------------
    transport_mode: str = "http"

    # --- baselines -----------------------------------------------------------
    com: Dict[str, Any] = field(default_factory=dict)
    alo: Dict[str, Any] = field(default_factory=dict)

    # --- run -----------------------------------------------------------------
    duration_s: float = 80.0
    warmup_s: float = 5.0
    repetitions: int = 8

    # ------------------------------------------------------------------ build
    @classmethod
    def load(cls, path: Optional[str] = None, overrides: Optional[Dict[str, Any]] = None) -> "Params":
        path = path or os.environ.get("NALO_PARAMS", DEFAULT_PARAMS)
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
        p = cls.from_dict(raw)
        if overrides:
            p = p.override(**overrides)
        return p

    @classmethod
    def from_dict(cls, raw: Dict[str, Any]) -> "Params":
        raw = copy.deepcopy(raw)
        sc, ct, de = raw["score"], raw["control"], raw["decision"]
        tr, net, cse = raw["traffic"], raw["network"], raw["cse"]
        run = raw["run"]
        classes = {
            name: TrafficClass(name=name, share=c["share"], sla_ms=float(c["sla_ms"]),
                               arrivals=c["arrivals"], payload_bytes=int(c["payload_bytes"]),
                               priority=int(c["priority"]))
            for name, c in raw["classes"].items() if not name.startswith("_")
        }
        return cls(
            raw=raw,
            k_latency=sc["k_latency"], k_loss=sc["k_loss"], k_util=sc["k_util"], k_ram=sc["k_ram"],
            rtt_max_ms=float(sc["rtt_max_ms"]), ram_max_pct=float(sc["ram_max_pct"]),
            utilization_source=sc["utilization_source"], class_weight=dict(sc["class_weight"]),
            step_s=ct["step_s"], summary_period_s=ct["summary_period_s"],
            missed_summaries_down=int(ct["missed_summaries_down"]),
            reserve_resolution_s=ct["reserve_resolution_s"], reserve_wait_s=ct["reserve_wait_s"],
            lease_s=ct["lease_s"], renew_fraction=ct["renew_fraction"],
            u_target=de["u_target"], theta=de["theta"],
            score_start=de["score_start"], score_stop=de["score_stop"],
            stop_steps=int(de["stop_steps"]), alpha=de["alpha"],
            candidate_max_score=de["candidate_max_score"], gamma_prime=de["gamma_prime"],
            candidates_per_class=int(de["candidates_per_class"]), min_share_rate=de["min_share_rate"],
            lam_alpha=float(de.get("lam_alpha", 0.5)),
            classes=classes,
            request_timeout_s=tr["request_timeout_s"], load_levels=list(tr["load_levels"]),
            background_rho=tr["background_rho"],
            added_delay_ms=float(net["added_delay_ms"]), delay_matrix_ms=net.get("delay_matrix_ms"),
            cse_backend=cse["backend"], capacity_req_s=float(cse["capacity_req_s"]),
            sim_servers=int(cse["sim_servers"]), sim_service_cv=float(cse["sim_service_cv"]),
            sim_queue_max=int(cse["sim_queue_max"]), acme=dict(cse["acme"]),
            transport_mode=raw["transport_layer"]["mode"],
            com=dict(raw.get("iotscal_com", {})), alo=dict(raw.get("iotscal_alo", {})),
            duration_s=float(run["duration_s"]), warmup_s=float(run["warmup_s"]),
            repetitions=int(run["repetitions"]),
        )

    def override(self, **kwargs) -> "Params":
        """Return a copy with some fields replaced (used by the sensitivity studies)."""
        p = copy.deepcopy(self)
        for key, value in kwargs.items():
            if value is None:
                continue
            if not hasattr(p, key):
                raise KeyError(f"unknown parameter '{key}'")
            setattr(p, key, value)
        return p

    # --------------------------------------------------------------- helpers
    def class_list(self) -> List[TrafficClass]:
        """Classes from the strictest SLA to the loosest."""
        return [self.classes[c] for c in CLASS_ORDER if c in self.classes]

    def sla_ms(self, cls: str) -> float:
        return self.classes[cls].sla_ms

    def weight(self, cls: str) -> float:
        return float(self.class_weight.get(cls, 1.0))

    @property
    def com_queue(self) -> Dict[str, Any]:
        return dict(self.com.get("queue", {}))

    def delay_ms(self, i: int, j: int) -> float:
        """Network delay between domain i and domain j (0-based indices), d_ii = 0."""
        if i == j:
            return 0.0
        if self.delay_matrix_ms:
            return float(self.delay_matrix_ms[i][j])
        return float(self.added_delay_ms)
