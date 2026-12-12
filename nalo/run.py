#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IoTScal-NALO - one run.

Builds N domains (CSE + injectors + Local Collaboration Manager), the manager of
the approaches that need one, applies the scenario, waits for the end, and
writes the five logs. This is step 2 to 5 of the campaign pipeline.

The Local Collaboration Managers talk to each other over real HTTP, so the
protocol is exercised exactly as it would be across nodes; the delay of the
cluster network is added by the Redirection Controller of each domain.
"""

from __future__ import annotations

import json
import math
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .cse import make_cse
from .injector import GatewayQueue, Injector, Router, class_rates
from .lcm import LocalCollaborationManager
from .logs import RunLogger
from .manager import CentralAlo, OrchestrationManager
from .params import CLASS_ORDER, Params
from .scenarios import STOP_CSE, STOP_LCM, STOP_MANAGER, Scenario


@dataclass
class RunConfig:
    approach: str = "nalo"
    scenario: str = "S1"
    n: int = 4
    level: float = 1.3
    delay_ms: float = 0.0
    delay_profile: str = "uniform"      # uniform | ring
    seed: int = 1
    duration_s: Optional[float] = None
    neighbors: int = 0                  # 0 = every other domain
    island_size: int = 4                # NALO-M
    hotspots: int = 2
    mu: Optional[float] = None
    out_dir: str = "results/run"
    keep_requests: bool = True
    cse_urls: Optional[List[str]] = None
    base_port: int = 0
    overrides: str = ""
    local_domains: Optional[List[str]] = None   # None = every domain in this process
    lcm_urls: Optional[Dict[str, str]] = None   # URLs of the Local Collaboration Managers elsewhere
    quiet: bool = True

    def label(self) -> str:
        return (f"{self.scenario}_N{self.n}_rho{self.level}_d{int(self.delay_ms)}"
                f"_{self.approach}_s{self.seed}")


def build_delay_matrix(n: int, base_ms: float, profile: str) -> List[List[float]]:
    """
    `uniform` is the testbed of the paper: the same added delay on every
    redirected request. `ring` places the domains on a ring, so that the delay
    grows with the distance and the cost kappa = L_j + gamma' d_ij really
    separates a near neighbor from a far one.
    """
    m = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(n):
            if i == j:
                continue
            if profile == "ring":
                hops = min(abs(i - j), n - abs(i - j))
                m[i][j] = base_ms * hops
            else:
                m[i][j] = base_ms
    return m


class Run:
    def __init__(self, params: Params, cfg: RunConfig, scenario: Scenario):
        self.p = params
        self.cfg = cfg
        self.scenario = scenario
        self.domains = [f"D{i + 1}" for i in range(cfg.n)]
        # one process may host only part of the domains: on the cluster each node
        # runs its own CSE, its injectors and its Local Collaboration Manager
        self.local = list(cfg.local_domains) if cfg.local_domains else list(self.domains)
        self.remote_lcm_urls = dict(cfg.lcm_urls or {})
        self.mu = cfg.mu if cfg.mu else params.capacity_req_s
        self.duration = cfg.duration_s if cfg.duration_s else params.duration_s
        self.router = Router(params)
        self.lcms: Dict[str, LocalCollaborationManager] = {}
        self.cses = {}
        self.injectors: List[Injector] = []
        self.gateways: Dict[str, GatewayQueue] = {}
        self.manager = None
        self.logger: Optional[RunLogger] = None
        self._timers: List[threading.Timer] = []

    # ------------------------------------------------------------------ build
    def build(self) -> None:
        cfg, p = self.cfg, self.p
        p.delay_matrix_ms = build_delay_matrix(cfg.n, cfg.delay_ms, cfg.delay_profile)

        meta = {"approach": cfg.approach, "scenario": cfg.scenario, "n": cfg.n,
                "level": cfg.level, "delay_ms": cfg.delay_ms,
                "delay_profile": cfg.delay_profile, "seed": cfg.seed,
                "duration_s": self.duration, "mu": self.mu,
                "backend": p.cse_backend, "warmup_s": p.warmup_s,
                "island_size": cfg.island_size, "hotspots": cfg.hotspots,
                "overrides": cfg.overrides, "local_domains": self.local,
                "scenario_desc": self.scenario.description}
        self.logger = RunLogger(cfg.out_dir, meta, keep_requests=cfg.keep_requests)

        from .strategies import make_strategy
        external = cfg.approach in ("central_alo", "nalo_m")

        for i, dom in enumerate(self.domains):
            url = cfg.cse_urls[i] if cfg.cse_urls else None
            # every domain needs a way to reach its CSE, because a redirected
            # request crosses the network; only the local ones get a manager
            cse = make_cse(p, dom, self.mu, cse_url=url, seed=cfg.seed * 1000 + i)
            cse.start()
            self.cses[dom] = cse
            self.router.register(dom, i, cse)
            if dom not in self.local:
                continue

            strategy = make_strategy(cfg.approach, seed=cfg.seed * 100 + i)
            port = (cfg.base_port + i) if cfg.base_port else 0
            lcm = LocalCollaborationManager(
                dom, i, p, cse, self.mu, strategy, port=port,
                log_step=self.logger.step,
                log_msg=lambda s, r, k, sz, g: self.logger.message(s, r, k, sz, g))
            lcm.start()
            self.lcms[dom] = lcm

        # --- neighbor lists V_i ----------------------------------------------
        for i, dom in enumerate(self.domains):
            if dom not in self.lcms:
                continue
            others = [(p.delay_ms(i, j), self.domains[j], j)
                      for j in range(cfg.n) if j != i]
            others.sort()
            if cfg.neighbors > 0:
                others = others[:cfg.neighbors]
            for d_ms, other, j in others:
                url = (self.lcms[other].url if other in self.lcms
                       else self.remote_lcm_urls.get(other))
                if not url:
                    continue       # that manager runs elsewhere and was not given
                self.lcms[dom].add_neighbor(other, j, url, d_ms)

        # --- injectors --------------------------------------------------------
        self.clock0 = time.time()
        for i, dom in enumerate(self.domains):
            if dom not in self.lcms:
                continue
            # the gateway queue of IoTScal-CoM; the other approaches never use it
            gw = GatewayQueue(dom, p, self.router, self.lcms[dom].get_policy,
                              self.logger.request)
            self.gateways[dom] = gw
            self.lcms[dom].gateway = gw

            for cls in CLASS_ORDER:
                share = p.classes[cls].share

                def make_rate(idx=i, share=share):
                    def f(t: float) -> float:
                        return self.scenario.rho(idx, t) * self.mu * share
                    return f

                inj = Injector(dom, cls, p, self.router,
                               policy_fn=self.lcms[dom].get_policy,
                               rate_fn=make_rate(),
                               sink=self.logger.request,
                               seed=cfg.seed * 10000 + i * 10 + CLASS_ORDER.index(cls),
                               clock0=self.clock0, duration_s=self.duration, gateway=gw)
                self.lcms[dom].attach_injector(cls, inj)
                self.injectors.append(inj)

        # --- central decision maker ------------------------------------------
        if external:
            endpoints = {d: self.lcms[d].url for d in self.domains if d in self.lcms}
            endpoints.update({d: u for d, u in self.remote_lcm_urls.items()
                              if d not in endpoints})
            index = {d: i for i, d in enumerate(self.domains)}
            mus = {d: self.mu for d in self.domains}
            if cfg.approach == "central_alo":
                self.manager = CentralAlo(p, endpoints, index, mus)
            else:
                island = [d for d in self.domains[:max(1, cfg.island_size)] if d in endpoints]
                sub = {d: endpoints[d] for d in island}
                self.manager = OrchestrationManager(p, sub, index, mus, island=island)
            # with one process per node, only the first node runs the manager
            if cfg.local_domains and self.domains[0] not in self.local:
                self.manager = None

    # -------------------------------------------------------------------- run
    def execute(self) -> dict:
        cfg = self.cfg
        self.router.start()
        for lcm in self.lcms.values():
            lcm.run_loops()
        if self.manager:
            self.manager.start()

        self.clock0 = time.time()
        for gw in self.gateways.values():
            gw.start()
        for inj in self.injectors:
            inj.clock0 = self.clock0
            inj.start()
        self.logger.event("run_start", cfg.label())

        self._schedule_events()
        sampler = threading.Thread(target=self._sample_cse, daemon=True)
        sampler.start()

        end = self.clock0 + self.duration
        while time.time() < end:
            time.sleep(0.2)

        for inj in self.injectors:
            inj.stop()
        self.logger.event("injectors_stopped", "")
        # let the gateway queue finish draining before the run is closed
        deadline = time.time() + min(self.p.request_timeout_s, 12.0)
        while time.time() < deadline and any(g.length() for g in self.gateways.values()):
            time.sleep(0.2)
        for gw in self.gateways.values():
            gw.stop()
        # let the requests still in flight finish
        time.sleep(min(3.0, self.p.request_timeout_s / 3))
        self._teardown()
        summary = self._summary()
        self.logger.event("run_end", "")
        self.logger.finish(summary)
        return summary

    def _schedule_events(self) -> None:
        for t, action, target in self.scenario.events:
            def fire(action=action, target=target):
                if action == STOP_CSE and target in self.cses:
                    self.cses[target].stop()
                    self.logger.event("stop_cse", target)
                elif action == STOP_LCM and target in self.lcms:
                    self.lcms[target].fail()
                    self.logger.event("stop_lcm", target)
                elif action == STOP_MANAGER and self.manager:
                    self.manager.fail()
                    self.logger.event("stop_manager", self.manager.name)
            tm = threading.Timer(t, fire)
            tm.daemon = True
            tm.start()
            self._timers.append(tm)

    def _sample_cse(self) -> None:
        end = self.clock0 + self.duration
        while time.time() < end:
            for dom, lcm in self.lcms.items():
                self.logger.cse_state(dom, lcm.kpi, self.cses[dom].backlog())
            time.sleep(1.0)

    def _teardown(self) -> None:
        for tm in self._timers:
            tm.cancel()
        if self.manager:
            self.manager.stop()
        for lcm in self.lcms.values():
            lcm.stop()
        for cse in self.cses.values():
            cse.stop()
        self.router.stop()

    def _summary(self) -> dict:
        out = {"lcm": {d: l.stats() for d, l in self.lcms.items()},
               "injected": {d: sum(i.sent for i in self.injectors if i.domain == d)
                            for d in self.local}}
        if self.manager:
            out["manager"] = self.manager.stats()
        return out


def run_one(params: Params, cfg: RunConfig, scenario: Scenario) -> dict:
    r = Run(params, cfg, scenario)
    r.build()
    return r.execute()
