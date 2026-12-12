#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IoTScal-NALO - the two decision makers that are not inside a domain.

* `CentralAlo` is IoTScal-ALO extended to N CSEs: one component reads the state
  of every CSE and sends the extra load of each overloaded CSE to the CSE with
  the lowest score. It looks at the load, not at the distance, and it reserves
  nothing, so two overloaded CSEs may pick the same neighbor in the same step.

* `OrchestrationManager` is the manager of one island in NALO-M. It runs the four
  shared parts of the loop - Neighbor Table, Load Score Engine, Placement Planner
  and Reservation Manager - once for its m domains. Because the single
  reservation manager sees every demand of the island before granting anything,
  the herd effect cannot happen inside an island.

Both push the shares to the Local Collaboration Managers, which keep only the
Local Monitor and the Redirection Controller. If either stops, the managers stop
receiving answers and fall back after three missed answers.
"""

from __future__ import annotations

import threading
import time
from typing import Dict, List, Optional, Tuple

import requests

from .params import CLASS_ORDER, OFFLOAD, Params, SHED


class _BaseManager(threading.Thread):
    def __init__(self, params: Params, endpoints: Dict[str, str], index: Dict[str, int],
                 mus: Dict[str, float], name: str):
        super().__init__(daemon=True, name=name)
        self.p = params
        self.endpoints = dict(endpoints)      # domain -> LCM url
        self.index = dict(index)
        self.mus = dict(mus)
        self.alive = True
        self.running = False
        self.session = requests.Session()
        self.steps = 0
        self.decision_ms_sum = 0.0
        self.msg_out = 0
        self.msg_in = 0
        self.clock0 = time.time()
        self.history: List[dict] = []

    # ------------------------------------------------------------------ loop
    def run(self) -> None:
        self.running = True
        self.clock0 = time.time()
        nxt = time.time()
        while self.running:
            nxt += self.p.step_s
            if self.alive:
                try:
                    self.step()
                except Exception as e:
                    print(f"[{self.name}] step error: {e}")
            sleep = nxt - time.time()
            time.sleep(sleep if sleep > 0 else 0.0)

    def stop(self) -> None:
        self.running = False

    def fail(self) -> None:
        """Scenario S6: the central component stops."""
        self.alive = False

    # --------------------------------------------------------------- helpers
    def collect(self) -> Dict[str, dict]:
        out: Dict[str, dict] = {}
        for dom, url in self.endpoints.items():
            try:
                r = self.session.get(f"{url}/kpi", timeout=0.4)
                self.msg_in += 1
                if r.status_code == 200:
                    out[dom] = r.json()
            except Exception:
                pass
        return out

    def push(self, dom: str, shares, shed, state: str) -> None:
        url = self.endpoints.get(dom)
        if not url:
            return
        body = {"shares": {c: [[d, f] for d, f in v] for c, v in shares.items()},
                "shed": shed, "state": state}
        try:
            self.session.post(f"{url}/policy", json=body, timeout=0.4)
            self.msg_out += 1
        except Exception:
            pass

    def delay_ms(self, a: str, b: str) -> float:
        return self.p.delay_ms(self.index[a], self.index[b])

    def stats(self) -> dict:
        return {"manager": self.name, "steps": self.steps,
                "decision_ms_mean": round(self.decision_ms_sum / self.steps, 4) if self.steps else 0.0,
                "messages_out": self.msg_out, "messages_in": self.msg_in}

    def step(self) -> None:
        raise NotImplementedError


class CentralAlo(_BaseManager):
    """One orchestrator for every CSE: a single destination, the lowest score."""

    def __init__(self, params, endpoints, index, mus):
        super().__init__(params, endpoints, index, mus, name="central_alo")

    def step(self) -> None:
        t0 = time.perf_counter()
        kpis = self.collect()
        if not kpis:
            return
        # the orchestrator has to look at every CSE and at every pair (i, j)
        scores = {d: float(k.get("score", 100.0)) for d, k in kpis.items()}
        plans: Dict[str, Tuple[dict, dict, str]] = {}
        for dom, k in kpis.items():
            need = float(k.get("need", 0.0))
            lam = {c: float(v) for c, v in (k.get("lam_class") or {}).items()}
            shares = {c: [] for c in CLASS_ORDER}
            shed = {c: 0.0 for c in CLASS_ORDER}
            if need <= 0:
                plans[dom] = (shares, shed, "NORMAL")
                continue
            others = [d for d in kpis if d != dom]
            if not others:
                plans[dom] = (shares, shed, "LOCAL")
                continue
            # the whole surplus goes to the CSE with the lowest score
            best = min(others, key=lambda d: (scores[d], d))
            for cls in CLASS_ORDER:
                if lam.get(cls, 0.0) > 0:
                    shares[cls].append((best, need))
            plans[dom] = (shares, shed, OFFLOAD)

        for dom, (shares, shed, state) in plans.items():
            self.push(dom, shares, shed, state)
        self.steps += 1
        self.decision_ms_sum += (time.perf_counter() - t0) * 1000.0
        self.history.append({"t": round(time.time() - self.clock0, 3), "scores": scores})


class OrchestrationManager(_BaseManager):
    """NALO-M: the four shared parts, run once for an island of m domains."""

    def __init__(self, params, endpoints, index, mus, island: Optional[List[str]] = None):
        super().__init__(params, endpoints, index, mus, name="orchestration_manager")
        self.island = island or list(endpoints)

    def step(self) -> None:
        t0 = time.perf_counter()
        kpis = self.collect()
        if not kpis:
            return
        p = self.p

        # --- Load Score Engine: one normalization for the whole island --------
        score = {d: float(k.get("score", 100.0)) for d, k in kpis.items()}
        rtt = {d: float(k.get("rtt_ms", 0.0)) for d, k in kpis.items()}
        free = {d: max(0.0, float(k.get("free_capacity", 0.0))) for d, k in kpis.items()}
        lam = {d: {c: float(v) for c, v in (k.get("lam_class") or {}).items()}
               for d, k in kpis.items()}
        need = {d: float(k.get("need", 0.0)) for d, k in kpis.items()}

        move = {d: {c: need[d] * lam[d].get(c, 0.0) for c in CLASS_ORDER} for d in kpis}
        granted: Dict[str, Dict[str, Dict[str, float]]] = {d: {c: {} for c in CLASS_ORDER} for d in kpis}
        pool = dict(free)                       # the single Reservation Manager

        senders = [d for d in kpis if need[d] > 0]

        # --- Placement Planner, strictest class first -------------------------
        for cls in CLASS_ORDER:
            sla = p.sla_ms(cls)
            # every sender asks its two cheapest candidates, as in NALO-D
            asks: Dict[str, Dict[str, float]] = {}
            for src in senders:
                want = move[src][cls]
                if want <= p.min_share_rate:
                    continue
                cands = []
                for dst in kpis:
                    if dst == src or pool.get(dst, 0.0) <= 0:
                        continue
                    if score[dst] >= p.candidate_max_score:
                        continue
                    d_ms = self.delay_ms(src, dst)
                    if rtt[dst] + d_ms > sla:
                        continue
                    cands.append((score[dst] + p.gamma_prime * d_ms, dst))
                cands.sort()
                chosen = cands[:max(1, p.candidates_per_class)]
                if not chosen:
                    continue
                per = want / len(chosen)
                for _, dst in chosen:
                    asks.setdefault(dst, {})[src] = asks.setdefault(dst, {}).get(src, 0.0) + per

            # the shared Reservation Manager answers every demand at once
            for dst, per_src in asks.items():
                total = sum(per_src.values())
                available = pool.get(dst, 0.0)
                ratio = 1.0 if total <= available else (available / total if total > 0 else 0.0)
                for src, want in per_src.items():
                    g = want * ratio
                    if g <= p.min_share_rate:
                        continue
                    granted[src][cls][dst] = granted[src][cls].get(dst, 0.0) + g
                    pool[dst] = max(0.0, pool.get(dst, 0.0) - g)

        # --- shares and refusals ---------------------------------------------
        for src in kpis:
            shares = {c: [] for c in CLASS_ORDER}
            shed = {c: 0.0 for c in CLASS_ORDER}
            if need[src] <= 0:
                self.push(src, shares, shed, "NORMAL")
                continue
            unplaced = 0.0
            for cls in CLASS_ORDER:
                l = lam[src].get(cls, 0.0)
                placed = sum(granted[src][cls].values())
                if l > 0:
                    for dst, rate in granted[src][cls].items():
                        shares[cls].append((dst, min(1.0, rate / l)))
                unplaced += max(0.0, move[src][cls] - placed)
            # refuse the least urgent classes first
            for cls in reversed(CLASS_ORDER):
                if unplaced <= p.min_share_rate:
                    break
                l = lam[src].get(cls, 0.0)
                if l <= 0:
                    continue
                room = l * (1.0 - sum(f for _, f in shares[cls]))
                take = min(unplaced, room)
                if take > 0:
                    shed[cls] = take / l
                    unplaced -= take
            state = SHED if any(v > 0.01 for v in shed.values()) else OFFLOAD
            self.push(src, shares, shed, state)

        self.steps += 1
        self.decision_ms_sum += (time.perf_counter() - t0) * 1000.0
