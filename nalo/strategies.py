#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IoTScal-NALO - the compared approaches (Table 'Compared approaches').

All of them receive exactly the same local measures and the same need r_i; the
only difference is how the destination of the extra load is chosen:

    no_collab    : no destination at all, the extra requests are refused
    central_alo  : a central orchestrator decides for everybody (see manager.py)
    random       : one neighbor drawn at random
    round_robin  : the neighbors in turn
    power_of_two : the less loaded of two random neighbors
    nalo_noresv  : the two cheapest candidates (load and distance), sent directly
    nalo         : the same two candidates, but after a Reserve/Grant exchange
    nalo_m       : the same decision, taken once per island (see manager.py)

A strategy returns the shares x_ij^c, the refused shares s_i^c, and the state of
the Local Collaboration Manager.
"""

from __future__ import annotations

import random
from typing import Dict, List, Tuple

from .params import CLASS_ORDER, LOCAL, NORMAL, OFFLOAD, SHED_ORDER, Params, SHED

Shares = Dict[str, List[Tuple[str, float]]]
Shed = Dict[str, float]
Decision = Tuple[Shares, Shed, str]


def _empty(p: Params) -> Tuple[Shares, Shed]:
    return {c: [] for c in CLASS_ORDER}, {c: 0.0 for c in CLASS_ORDER}


def _shares_from_rates(rates: Dict[str, Dict[str, float]], lam: Dict[str, float]) -> Shares:
    out: Shares = {c: [] for c in CLASS_ORDER}
    for cls, per_dom in rates.items():
        l = lam.get(cls, 0.0)
        if l <= 0:
            continue
        for dom, rate in per_dom.items():
            if rate > 0:
                out[cls].append((dom, min(1.0, rate / l)))
    return out


class Strategy:
    name = "base"
    external = False
    uses_reservation = False

    def decide(self, lcm, timer, lam: Dict[str, float], move: Dict[str, float],
               r: float, ups) -> Decision:
        raise NotImplementedError


class NoCollaboration(Strategy):
    """
    Each CSE works alone. Nothing is sent and nothing is refused in advance:
    every request goes to the local CSE and is lost there if the CSE cannot
    answer it before the timeout. This is the behaviour of the reference
    implementation without collaboration, where the router always returns the
    local CSE; refusing the least urgent requests would be admission control,
    which this baseline does not have.
    """
    name = "no_collab"

    def decide(self, lcm, timer, lam, move, r, ups) -> Decision:
        shares, shed = _empty(lcm.p)
        return shares, shed, (SHED if r > 0 else NORMAL)


class IoTScalCom(Strategy):
    """
    IoTScal-CoM, Algorithm 1, ported from the reference implementation.

      01 MONITOR  mean response time of the last `rtt_window` requests, and the
                  share of them that were lost
      02 DETECT   response time above `rtt_overload_ms` OR losses above
                  `loss_overload` -> the CSE is declared overloaded
      03 VERIFY   a neighbor may help when its CPU, its RAM and its response
                  time are all under their limits
      04 REDIRECT a fixed share of the traffic is sent away, 25, 50 or 75 %
                  according to how high the response time is; when no neighbor
                  passes the check the requests wait in the gateway queue and an
                  alert is raised

    The share is the same for every traffic class: this middleware does not know
    about classes, which is what the deadline results are meant to show. With
    more than two CSEs the first neighbor that passes the capacity check is used,
    since the algorithm ranks no destination.
    """
    name = "iotscal_com"

    def classify(self, p: Params, rtt):
        levels = p.com.get("redirect_levels", [[5000, "LOW", 0.25], [6000, "MEDIUM", 0.50],
                                               [None, "HIGH", 0.75]])
        if rtt is None or rtt <= p.com.get("rtt_overload_ms", 4000):
            return levels[0][1], float(levels[0][2])
        for upper, name, ratio in levels:
            if upper is None or rtt <= float(upper):
                return name, float(ratio)
        return levels[-1][1], float(levels[-1][2])

    def verify(self, p: Params, entry) -> bool:
        s = entry.summary
        if s is None:
            return False
        return (s.cpu_pct < p.com.get("verify_cpu_max", 70.0)
                and s.ram_pct < p.com.get("verify_ram_max", 80.0)
                and s.rtt_ms < p.com.get("verify_rtt_max_ms", 3000))

    def decide(self, lcm, timer, lam, move, r, ups) -> Decision:
        p: Params = lcm.p
        shares, shed = _empty(p)
        queued = {c: 0.0 for c in CLASS_ORDER}
        with timer("monitor"):
            w = lcm.cse.recent()
        with timer("planner"):
            overload = w["n"] > 0 and (
                (w["rtt"] is not None and w["rtt"] > p.com.get("rtt_overload_ms", 4000))
                or w["loss"] > p.com.get("loss_overload", 0.30))
            if not overload:
                return shares, shed, NORMAL, queued, ""
            level, ratio = self.classify(p, w["rtt"])
            lcm.com_level = level
            available = [e for e in sorted(ups, key=lambda e: e.domain) if self.verify(p, e)]
            if available:
                dest = available[0].domain
                for cls in CLASS_ORDER:
                    if lam.get(cls, 0.0) > 0:
                        shares[cls].append((dest, ratio))
                return shares, shed, OFFLOAD, queued, dest
            # both overloaded: hold the requests and raise an alert
            for cls in CLASS_ORDER:
                if lam.get(cls, 0.0) > 0:
                    queued[cls] = ratio
            lcm.com_alerts += 1
            return shares, shed, SHED, queued, None


class IoTScalAlo(Strategy):
    """
    IoTScal-ALO extended to N CSEs, kept faithful to the published orchestrator.

    It uses the same load score and the same local need as NALO, picks the single
    CSE with the lowest score, sends there only what that CSE can still take
    without passing theta, and refuses the rest starting from the least urgent
    class, as the paper states for the case where every CSE is overloaded.

    What it does not have, and NALO does: the network distance in the choice, the
    deadline of each class, several destinations, and the reservation.
    """
    name = "iotscal_alo"

    def decide(self, lcm, timer, lam, move, r, ups) -> Decision:
        p: Params = lcm.p
        shares, shed = _empty(p)
        if r <= 0:
            return shares, shed, NORMAL
        if not ups:
            with timer("planner"):
                return shares, lcm.planner.local_shed(lam, p.u_target * lcm.mu), LOCAL
        with timer("planner"):
            best = min(ups, key=lambda e: (e.summary.score if e.summary else 100.0, e.domain))
            room = float(best.summary.free_capacity) if (best.summary and p.alo.get(
                "respect_theta", True)) else float("inf")
            want = sum(move.values())
            sendable = min(want, max(0.0, room))
            if want > 0 and sendable > p.min_share_rate:
                for cls in CLASS_ORDER:
                    l = lam.get(cls, 0.0)
                    if l <= 0:
                        continue
                    part = sendable * move.get(cls, 0.0) / want
                    if part > p.min_share_rate:
                        shares[cls].append((best.domain, min(1.0, part / l)))
            # what no CSE can take is refused, least urgent class first
            left = max(0.0, want - sendable)
            for cls in SHED_ORDER:
                if left <= p.min_share_rate:
                    break
                l = lam.get(cls, 0.0)
                if l <= 0:
                    continue
                already = sum(f for _, f in shares[cls])
                room_cls = l * max(0.0, 1.0 - already)
                take = min(left, room_cls)
                if take > 0:
                    shed[cls] = take / l
                    left -= take
        state = SHED if any(v > 0.01 for v in shed.values()) else OFFLOAD
        return shares, shed, state


class _BlindStrategy(Strategy):
    """
    Common part of random, round-robin and power of two: they choose one
    destination per class, with no deadline check and no reservation, and send
    the whole need of the class there.
    """

    def pick(self, lcm, cls: str, ups) -> str:
        raise NotImplementedError

    def decide(self, lcm, timer, lam, move, r, ups) -> Decision:
        shares, shed = _empty(lcm.p)
        if r <= 0:
            return shares, shed, NORMAL
        if not ups:
            with timer("planner"):
                return shares, lcm.planner.local_shed(lam, lcm.p.u_target * lcm.mu), LOCAL
        with timer("planner"):
            rates: Dict[str, Dict[str, float]] = {}
            for cls in CLASS_ORDER:
                need = move.get(cls, 0.0)
                if need <= lcm.p.min_share_rate:
                    continue
                dom = self.pick(lcm, cls, ups)
                if dom:
                    rates.setdefault(cls, {})[dom] = need
            shares = _shares_from_rates(rates, lam)
        return shares, shed, OFFLOAD


class RandomChoice(_BlindStrategy):
    name = "random"

    def __init__(self, seed: int = 0):
        self.rng = random.Random(seed)

    def pick(self, lcm, cls, ups) -> str:
        return self.rng.choice(ups).domain


class RoundRobin(_BlindStrategy):
    name = "round_robin"

    def __init__(self):
        self._n = 0

    def pick(self, lcm, cls, ups) -> str:
        self._n += 1
        return ups[self._n % len(ups)].domain


class PowerOfTwo(_BlindStrategy):
    """Two neighbors drawn at random, the less loaded one wins."""
    name = "power_of_two"

    def __init__(self, seed: int = 0):
        self.rng = random.Random(seed)

    def pick(self, lcm, cls, ups) -> str:
        if len(ups) == 1:
            return ups[0].domain
        a, b = self.rng.sample(ups, 2)
        sa = a.summary.score if a.summary else 100.0
        sb = b.summary.score if b.summary else 100.0
        return a.domain if sa <= sb else b.domain


class Nalo(Strategy):
    """
    The approach of the paper.

    The classes are placed from the strictest deadline to the loosest. For each
    class the two cheapest candidates are asked for capacity (kappa = L_j +
    gamma' d_ij), and a second round asks the next candidates for whatever was
    not granted. What still finds no place is refused, least urgent class first.

    `use_reservation=False` gives the ablation baseline 'NALO without
    reservation': the same destinations, but the load is sent directly, bounded
    only by the free capacity the neighbor announced in its last summary.
    """
    name = "nalo"

    def __init__(self, use_reservation: bool = True, rounds: int = 2,
                 check_sla: bool = True, order_classes: bool = True):
        self.use_reservation = use_reservation
        self.uses_reservation = use_reservation
        self.rounds = rounds
        self.check_sla = check_sla
        self.order_classes = order_classes
        self.name = "nalo" if use_reservation else "nalo_noresv"

    def decide(self, lcm, timer, lam, move, r, ups) -> Decision:
        p: Params = lcm.p
        shares, shed = _empty(p)
        if r <= 0:
            with timer("reservation"):
                lcm.release_all_grants()
            return shares, shed, NORMAL
        if not ups:
            with timer("planner"):
                return shares, lcm.planner.local_shed(lam, p.u_target * lcm.mu), LOCAL

        with timer("planner"):
            ranked = {c: lcm.planner.candidates(c, ups, ignore_sla=not self.check_sla)
                      for c in CLASS_ORDER}
            if not self.order_classes:
                merged = ranked[CLASS_ORDER[-1]]
                ranked = {c: list(merged) for c in CLASS_ORDER}
            remaining = {c: move.get(c, 0.0) for c in CLASS_ORDER}
            granted: Dict[str, Dict[str, float]] = {c: {} for c in CLASS_ORDER}
            asked_total: Dict[str, float] = {}

        for rnd in range(self.rounds):
            with timer("planner"):
                asks = lcm.planner.round_asks(remaining, ranked, asked_total, rnd)
            if not asks:
                break
            with timer("reservation"):
                flat = [(dom, cls, rate) for cls, row in asks.items() for dom, rate in row]
                if self.use_reservation:
                    results = lcm.ask_many(flat)
                else:
                    # sent without asking: nothing stops two senders from
                    # choosing the same neighbor in the same step
                    results = [(dom, cls, rate) for dom, cls, rate in flat]
                for dom, cls, got in results:
                    if got > 0:
                        granted[cls][dom] = granted[cls].get(dom, 0.0) + got
                        remaining[cls] = max(0.0, remaining[cls] - got)

        with timer("planner"):
            x, shed = lcm.planner.finalize(move, granted, lam, ranked)
            for (dom, cls), frac in x.items():
                shares[cls].append((dom, frac))
        state = SHED if any(v > 0.01 for v in shed.values()) else OFFLOAD
        return shares, shed, state


class ExternalDecider(Strategy):
    """
    Central ALO and NALO-M: the Local Collaboration Manager only measures and
    executes. If the manager misses three answers, the domain falls back: NALO-M
    returns to the direct collaboration of NALO-D, and central ALO has nothing to
    fall back to, so the domain works alone.
    """
    external = True

    def __init__(self, name: str, fallback: Strategy = None):
        self.name = name
        self.fallback = fallback

    def decide(self, lcm, timer, lam, move, r, ups) -> Decision:
        pushed = lcm.take_pushed_policy()
        if pushed is not None:
            shares, shed, state = pushed
            full_shares = {c: shares.get(c, []) for c in CLASS_ORDER}
            full_shed = {c: shed.get(c, 0.0) for c in CLASS_ORDER}
            return full_shares, full_shed, state

        lcm.external_misses += 1
        if lcm.external_misses < lcm.p.missed_summaries_down:
            keep = lcm.get_policy()
            return keep.shares, keep.shed, keep.state

        lcm.fallback_active = True
        if self.fallback is not None:
            return self.fallback.decide(lcm, timer, lam, move, r, ups)
        shares, shed = _empty(lcm.p)
        if r <= 0:
            return shares, shed, NORMAL
        with timer("planner"):
            return shares, lcm.planner.local_shed(lam, lcm.p.u_target * lcm.mu), LOCAL


def make_strategy(name: str, seed: int = 0, **kw) -> Strategy:
    name = name.lower()
    if name == "no_collab":
        return NoCollaboration()
    if name == "iotscal_com":
        return IoTScalCom()
    if name == "iotscal_alo":
        return IoTScalAlo()
    if name == "random":
        return RandomChoice(seed)
    if name == "round_robin":
        return RoundRobin()
    if name == "power_of_two":
        return PowerOfTwo(seed)
    if name == "nalo":
        return Nalo(use_reservation=True, **kw)
    if name == "nalo_noresv":
        return Nalo(use_reservation=False, **kw)
    if name == "central_alo":
        return ExternalDecider("central_alo", fallback=None)
    if name == "nalo_m":
        return ExternalDecider("nalo_m", fallback=Nalo(use_reservation=True))
    raise KeyError(f"unknown approach '{name}'")


APPROACHES = ["no_collab", "iotscal_com", "iotscal_alo", "central_alo", "random",
              "round_robin", "power_of_two", "nalo_noresv", "nalo", "nalo_m"]

# the two published systems this work builds on, used as the reference baselines
PRIOR_WORK = ["iotscal_com", "iotscal_alo"]
