#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IoTScal-NALO - Placement Planner (Plan).

Builds, for one control step, the list of candidates of each class, the rates to
ask them, and the final shares x_ij^c and s_i^c once the grants are known.

Two rules of the paper drive the whole module:

* a neighbor is a candidate for class c only if its summary is fresh, its score
  is below `candidate_max_score`, it still has free capacity, and it can answer
  within the deadline of the class, R_j + d_ij <= SLA_c (Eq. 7);
* the classes are placed from the strictest deadline to the loosest, and the
  requests that find no place are refused starting from the least urgent class.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from .neighbors import NeighborEntry, NeighborTable
from .params import CLASS_ORDER, SHED_ORDER, Params


@dataclass
class Candidate:
    domain: str
    index: int
    score: float
    free: float
    rtt_ms: float
    delay_ms: float
    cost: float          # kappa_ij = L_j + gamma' d_ij, Eq. (6)

    @property
    def reachable_ms(self) -> float:
        return self.rtt_ms + self.delay_ms


class PlacementPlanner:
    def __init__(self, params: Params, table: NeighborTable):
        self.p = params
        self.table = table

    # ------------------------------------------------------------ candidates
    def candidates(self, cls: str, entries: Optional[List[NeighborEntry]] = None,
                   ignore_sla: bool = False, ignore_score: bool = False) -> List[Candidate]:
        p = self.p
        sla = p.sla_ms(cls)
        out: List[Candidate] = []
        for e in (entries if entries is not None else self.table.up_neighbors()):
            s = e.summary
            if s is None:
                continue
            if not ignore_score and s.score >= p.candidate_max_score:
                continue
            if s.free_capacity <= 0:
                continue
            if not ignore_sla and (s.rtt_ms + e.delay_ms) > sla:
                continue
            out.append(Candidate(domain=e.domain, index=e.index, score=s.score,
                                 free=s.free_capacity, rtt_ms=s.rtt_ms,
                                 delay_ms=e.delay_ms,
                                 cost=s.score + p.gamma_prime * e.delay_ms))
        out.sort(key=lambda c: (c.cost, c.domain))
        return out

    # ----------------------------------------------------------------- asks
    def round_asks(self, remaining: Dict[str, float], ranked: Dict[str, List[Candidate]],
                   already_asked: Dict[str, float], round_idx: int) -> Dict[str, List[Tuple[str, float]]]:
        """
        Rates to ask in one reservation round.

        Round 0 goes to the `candidates_per_class` best candidates, with the need
        of the class split equally between them; the next rounds go to the
        following candidates for whatever was not granted.
        """
        p = self.p
        n = max(1, p.candidates_per_class)
        asks: Dict[str, List[Tuple[str, float]]] = {}
        for cls in CLASS_ORDER:
            need = remaining.get(cls, 0.0)
            if need <= p.min_share_rate:
                continue
            pool = ranked.get(cls, [])
            start = round_idx * n
            chosen = pool[start:start + n]
            if not chosen:
                continue
            per = need / len(chosen)
            row: List[Tuple[str, float]] = []
            for cand in chosen:
                room = max(0.0, cand.free - already_asked.get(cand.domain, 0.0))
                rate = min(per, room)
                if rate > p.min_share_rate:
                    row.append((cand.domain, round(rate, 4)))
                    already_asked[cand.domain] = already_asked.get(cand.domain, 0.0) + rate
            if row:
                asks[cls] = row
        return asks

    # -------------------------------------------------------------- finalize
    def finalize(self, move: Dict[str, float], granted: Dict[str, Dict[str, float]],
                 lam_class: Dict[str, float],
                 ranked: Dict[str, List[Candidate]]) -> Tuple[Dict[Tuple[str, str], float], Dict[str, float]]:
        """
        Turn the granted rates into shares.

        `move`    : rate of each class that must leave the CSE (r_i * lambda_i^c)
        `granted` : granted[cls][domain] = rate granted for that class
        returns   : (x[(domain, cls)] in [0,1], shed[cls] in [0,1])

        Before refusing anything, a request of a strict class that found no place
        may take the place of a looser class already placed on a destination that
        is also fast enough for the strict class. This is what 'refuse starting
        from the transportation, then the industry' means once the deadline
        constraint restricts which destinations each class can use.
        """
        p = self.p
        placed = {c: sum(granted.get(c, {}).values()) for c in CLASS_ORDER}
        unplaced = {c: max(0.0, move.get(c, 0.0) - placed[c]) for c in CLASS_ORDER}

        feasible = {c: {cand.domain for cand in ranked.get(c, [])} for c in CLASS_ORDER}
        for c_urgent in CLASS_ORDER:
            if unplaced[c_urgent] <= p.min_share_rate:
                continue
            for c_loose in reversed(CLASS_ORDER):
                if p.classes[c_loose].priority <= p.classes[c_urgent].priority:
                    break
                for dom, rate in list(granted.get(c_loose, {}).items()):
                    if rate <= 0 or dom not in feasible[c_urgent]:
                        continue
                    swap = min(unplaced[c_urgent], rate)
                    if swap <= p.min_share_rate:
                        continue
                    granted[c_loose][dom] = rate - swap
                    granted.setdefault(c_urgent, {})
                    granted[c_urgent][dom] = granted[c_urgent].get(dom, 0.0) + swap
                    unplaced[c_urgent] -= swap
                    unplaced[c_loose] += swap
                    if unplaced[c_urgent] <= p.min_share_rate:
                        break
                if unplaced[c_urgent] <= p.min_share_rate:
                    break

        x: Dict[Tuple[str, str], float] = {}
        for cls, per_dom in granted.items():
            lam = lam_class.get(cls, 0.0)
            if lam <= 0:
                continue
            for dom, rate in per_dom.items():
                if rate > 0:
                    x[(dom, cls)] = min(1.0, x.get((dom, cls), 0.0) + rate / lam)

        shed = {}
        for cls in CLASS_ORDER:
            lam = lam_class.get(cls, 0.0)
            shed[cls] = min(1.0, unplaced[cls] / lam) if lam > 0 else 0.0
        return x, shed

    # --------------------------------------------------------- local shedding
    def local_shed(self, lam_class: Dict[str, float], keep_capacity: float) -> Dict[str, float]:
        """
        LOCAL state: the CSE keeps what it can serve and refuses the rest,
        least urgent class first, so that e-health is the last to suffer.
        """
        total = sum(lam_class.values())
        to_refuse = max(0.0, total - keep_capacity)
        shed = {c: 0.0 for c in CLASS_ORDER}
        for cls in SHED_ORDER:
            lam = lam_class.get(cls, 0.0)
            if lam <= 0 or to_refuse <= 0:
                continue
            take = min(to_refuse, lam)
            shed[cls] = take / lam
            to_refuse -= take
        return shed
