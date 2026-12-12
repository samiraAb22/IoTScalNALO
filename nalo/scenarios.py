#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IoTScal-NALO - the six test scenarios (Table 'Test scenarios').

A scenario says, for every domain and every instant, the load factor rho of its
CSE, and when a component is stopped. In every scenario the CSEs that are not
overloaded receive a light load, so that they have free capacity to offer.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, List, Optional, Tuple

Event = Tuple[float, str, str]      # (time, action, target)

STOP_CSE, STOP_LCM, STOP_MANAGER = "stop_cse", "stop_lcm", "stop_manager"


@dataclass
class Scenario:
    name: str
    rho_fn: Callable[[int, float], float]
    events: List[Event] = field(default_factory=list)
    description: str = ""

    def rho(self, domain_index: int, t: float) -> float:
        return self.rho_fn(domain_index, t)


def _flat(hot: List[int], level: float, background: float):
    def fn(i: int, t: float) -> float:
        return level if i in hot else background
    return fn


def s1_single_hotspot(level: float, background: float = 0.5, n: int = 2) -> Scenario:
    return Scenario("S1", _flat([0], level, background),
                    description="one CSE overloaded, the others light")


def s2_several_hotspots(level: float, hotspots: int = 2, background: float = 0.5,
                        n: int = 4) -> Scenario:
    hot = list(range(min(hotspots, max(1, n - 1))))
    return Scenario("S2", _flat(hot, level, background),
                    description=f"{len(hot)} CSEs overloaded at the same time")


def s3_moving_hotspot(level: float, period_s: float = 30.0, background: float = 0.5,
                      n: int = 4) -> Scenario:
    movers = max(1, n - 1)

    def fn(i: int, t: float) -> float:
        hot = int(t // period_s) % movers
        return level if i == hot else background
    return Scenario("S3", fn, description=f"the hotspot changes CSE every {period_s:g} s")


def s4_burst(level: float, at_s: float = 20.0, background: float = 0.5, n: int = 4) -> Scenario:
    def fn(i: int, t: float) -> float:
        if i != 0:
            return background
        return level if t >= at_s else background
    return Scenario("S4", fn, description=f"the load of one CSE jumps at t={at_s:g} s")


def s5_cse_failure(level: float, at_s: float = 40.0, background: float = 0.5,
                   n: int = 4, victim: int = 1, domains: Optional[List[str]] = None) -> Scenario:
    target = domains[victim] if domains else f"D{victim + 1}"
    return Scenario("S5", _flat([0], level, background),
                    events=[(at_s, STOP_CSE, target)],
                    description=f"a helping CSE stops at t={at_s:g} s")


def s6_manager_failure(level: float, at_s: float = 40.0, background: float = 0.5,
                       n: int = 4, victim: int = 1, domains: Optional[List[str]] = None,
                       central: bool = False) -> Scenario:
    if central:
        return Scenario("S6", _flat([0], level, background),
                        events=[(at_s, STOP_MANAGER, "")],
                        description=f"the central decision maker stops at t={at_s:g} s")
    target = domains[victim] if domains else f"D{victim + 1}"
    return Scenario("S6", _flat([0], level, background),
                    events=[(at_s, STOP_LCM, target)],
                    description=f"one Local Collaboration Manager stops at t={at_s:g} s")


def build(name: str, level: float, n: int, domains: List[str], *, background: float = 0.5,
          hotspots: int = 2, move_period_s: float = 30.0, burst_at_s: float = 20.0,
          failure_at_s: float = 40.0, central: bool = False) -> Scenario:
    name = name.upper()
    if name == "S1":
        return s1_single_hotspot(level, background, n)
    if name == "S2":
        return s2_several_hotspots(level, hotspots, background, n)
    if name == "S3":
        return s3_moving_hotspot(level, move_period_s, background, n)
    if name == "S4":
        return s4_burst(level, burst_at_s, background, n)
    if name == "S5":
        return s5_cse_failure(level, failure_at_s, background, n, 1, domains)
    if name == "S6":
        return s6_manager_failure(level, failure_at_s, background, n, 1, domains, central)
    raise KeyError(f"unknown scenario '{name}'")


SCENARIOS = ["S1", "S2", "S3", "S4", "S5", "S6"]
