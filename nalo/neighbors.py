#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IoTScal-NALO - Neighbor Table.

Keeps the last summary of each neighbor with its age and the measured delay
d_ij. A neighbor that misses `missed_summaries_down` consecutive summaries is
marked down, which is the only failure detector of the system.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Dict, List, Optional

from .messages import Summary
from .params import Params


@dataclass
class NeighborEntry:
    domain: str
    index: int
    url: str
    delay_ms: float
    summary: Optional[Summary] = None
    last_seen: float = 0.0
    up: bool = False

    def age(self, now: Optional[float] = None) -> float:
        now = now if now is not None else time.time()
        return now - self.last_seen if self.last_seen else float("inf")


class NeighborTable:
    def __init__(self, params: Params, own_domain: str):
        self.p = params
        self.own = own_domain
        self._lock = threading.Lock()
        self._entries: Dict[str, NeighborEntry] = {}

    # ------------------------------------------------------------------ setup
    def add(self, domain: str, index: int, url: str, delay_ms: float) -> None:
        with self._lock:
            self._entries[domain] = NeighborEntry(domain=domain, index=index,
                                                  url=url, delay_ms=delay_ms)

    def urls(self) -> Dict[str, str]:
        with self._lock:
            return {d: e.url for d, e in self._entries.items()}

    def entry(self, domain: str) -> Optional[NeighborEntry]:
        with self._lock:
            return self._entries.get(domain)

    def delay_ms(self, domain: str) -> float:
        e = self.entry(domain)
        return e.delay_ms if e else 0.0

    # ------------------------------------------------------------ maintenance
    def update(self, summary: Summary, rtt_sample_ms: float = 0.0) -> None:
        """Store a summary received from a neighbor and refresh its heartbeat."""
        with self._lock:
            e = self._entries.get(summary.domain)
            if e is None:
                return
            if e.summary is not None and summary.seq < e.summary.seq:
                return  # an older summary overtook a newer one
            e.summary = summary
            e.last_seen = time.time()
            e.up = True
            if rtt_sample_ms > 0:
                # exponential smoothing of the measured one-way delay
                e.delay_ms = 0.7 * e.delay_ms + 0.3 * (rtt_sample_ms / 2.0) \
                    if e.delay_ms > 0 else rtt_sample_ms / 2.0

    def mark_down_if_stale(self) -> List[str]:
        """Mark as down every neighbor that missed 3 summaries. Returns their names."""
        limit = self.p.missed_summaries_down * self.p.summary_period_s
        now = time.time()
        fallen = []
        with self._lock:
            for e in self._entries.values():
                if e.up and e.age(now) > limit:
                    e.up = False
                    fallen.append(e.domain)
        return fallen

    def mark_down(self, domain: str) -> None:
        with self._lock:
            e = self._entries.get(domain)
            if e:
                e.up = False

    # ---------------------------------------------------------------- queries
    def all(self) -> List[NeighborEntry]:
        with self._lock:
            return list(self._entries.values())

    def up_neighbors(self) -> List[NeighborEntry]:
        limit = self.p.missed_summaries_down * self.p.summary_period_s
        now = time.time()
        with self._lock:
            return [e for e in self._entries.values()
                    if e.up and e.summary is not None and e.age(now) <= limit]

    def any_up(self) -> bool:
        return len(self.up_neighbors()) > 0

    def size_bytes(self) -> int:
        """Rough RAM footprint of the table, reported in the cost breakdown."""
        with self._lock:
            return sum(220 + len(e.domain) + len(e.url) for e in self._entries.values())
