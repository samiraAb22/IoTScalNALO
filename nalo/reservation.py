#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IoTScal-NALO - Reservation Manager.

Two sides of the same component:

* provider side (`ReservationManager`) - collects the Reserve messages that
  arrive during one window, then shares the free capacity f_j between them in
  proportion to what they asked. This is what prevents the herd effect: whatever
  the number of senders, the sum of the grants never exceeds f_j
  (Proposition 'Capacity safety'), and when the demand exceeds f_j each sender
  receives the same fraction of its demand (Proposition 'Fair sharing').

* holder side (`GrantBook`) - keeps the grants received, renews them while the
  need lasts, and lets them expire otherwise, so that the capacity of a sender
  that stopped is free again after one lease (Proposition 'Bounded blocking').
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .messages import Grant, Reserve, new_id
from .params import Params


@dataclass
class _Pending:
    reserve: Reserve
    event: threading.Event = field(default_factory=threading.Event)
    grant: Optional[Grant] = None


class ReservationManager:
    """Provider side: answers the Reserve messages of the neighbors."""

    def __init__(self, params: Params, domain: str):
        self.p = params
        self.domain = domain
        self._lock = threading.Lock()
        self._pending: List[_Pending] = []
        self._granted: Dict[Tuple[str, str], Grant] = {}   # (holder, class) -> grant
        self.free_capacity = 0.0
        self.stats = {"reserve_in": 0, "grant_out": 0, "renew_in": 0, "release_in": 0}

    # ------------------------------------------------------------- provider
    def submit(self, reserve: Reserve, wait_s: Optional[float] = None) -> Grant:
        """Called when a Reserve arrives. Blocks until the next resolution tick."""
        with self._lock:
            self.stats["reserve_in"] += 1
            pending = _Pending(reserve=reserve)
            self._pending.append(pending)
        pending.event.wait(wait_s if wait_s is not None else self.p.reserve_wait_s)
        if pending.grant is not None:
            return pending.grant
        # No resolution in time: the sender will ask its next candidate.
        with self._lock:
            if pending in self._pending:
                self._pending.remove(pending)
        return Grant(grant_id=new_id("g"), holder=reserve.sender, provider=self.domain,
                     cls=reserve.cls, rate=0.0, expires=time.time(), asked=reserve.rate)

    def set_free_capacity(self, free: float) -> None:
        with self._lock:
            self.free_capacity = max(0.0, free)

    def resolve(self) -> List[Grant]:
        """
        Share the free capacity between the Reserve messages of the window.

        A new Reserve from a sender replaces the grant this sender already holds
        for the same class, so the capacity it had is put back in the pot first.
        """
        now = time.time()
        with self._lock:
            self._drop_expired(now)
            pending, self._pending = self._pending, []
            if not pending:
                return []

            senders = {(pr.reserve.sender, pr.reserve.cls) for pr in pending}
            held_by_others = sum(g.rate for key, g in self._granted.items()
                                 if key not in senders)
            available = max(0.0, self.free_capacity - held_by_others)

            asked = [max(0.0, pr.reserve.rate) for pr in pending]
            total_asked = sum(asked)
            ratio = 1.0 if total_asked <= available else (
                available / total_asked if total_asked > 0 else 0.0)

            grants: List[Grant] = []
            for pr, a in zip(pending, asked):
                rate = round(a * ratio, 4)
                key = (pr.reserve.sender, pr.reserve.cls)
                if rate <= 0.0:
                    self._granted.pop(key, None)
                    g = Grant(grant_id=new_id("g"), holder=pr.reserve.sender,
                              provider=self.domain, cls=pr.reserve.cls, rate=0.0,
                              expires=now, asked=a)
                else:
                    g = Grant(grant_id=new_id("g"), holder=pr.reserve.sender,
                              provider=self.domain, cls=pr.reserve.cls, rate=rate,
                              expires=now + self.p.lease_s, asked=a)
                    self._granted[key] = g
                pr.grant = g
                pr.event.set()
                grants.append(g)
                self.stats["grant_out"] += 1
            return grants

    def renew(self, grant_id: str) -> bool:
        with self._lock:
            self.stats["renew_in"] += 1
            for g in self._granted.values():
                if g.grant_id == grant_id:
                    g.expires = time.time() + self.p.lease_s
                    return True
        return False

    def release(self, grant_id: str) -> bool:
        with self._lock:
            self.stats["release_in"] += 1
            for key, g in list(self._granted.items()):
                if g.grant_id == grant_id:
                    del self._granted[key]
                    return True
        return False

    def release_holder(self, holder: str) -> None:
        """Used when a neighbor is marked down: its grants are not renewed."""
        with self._lock:
            for key in [k for k in self._granted if k[0] == holder]:
                del self._granted[key]

    def promised(self) -> float:
        now = time.time()
        with self._lock:
            self._drop_expired(now)
            return sum(g.rate for g in self._granted.values())

    def _drop_expired(self, now: float) -> None:
        for key, g in list(self._granted.items()):
            if g.expires <= now:
                del self._granted[key]


class GrantBook:
    """Holder side: the grants this Local Collaboration Manager may use."""

    def __init__(self, params: Params):
        self.p = params
        self._lock = threading.Lock()
        self._grants: Dict[Tuple[str, str], Grant] = {}   # (provider, class) -> grant

    def store(self, grant: Grant) -> None:
        key = (grant.provider, grant.cls)
        with self._lock:
            if grant.rate > 0:
                self._grants[key] = grant
            else:
                self._grants.pop(key, None)

    def rates(self) -> Dict[Tuple[str, str], float]:
        """Live grants as {(provider, class): rate}."""
        now = time.time()
        with self._lock:
            self._drop_expired(now)
            return {k: g.rate for k, g in self._grants.items()}

    def rate_for(self, provider: str, cls: str) -> float:
        return self.rates().get((provider, cls), 0.0)

    def due_for_renew(self) -> List[Grant]:
        now = time.time()
        horizon = self.p.lease_s * self.p.renew_fraction
        with self._lock:
            self._drop_expired(now)
            return [g for g in self._grants.values() if g.expires - now <= horizon]

    def drop_provider(self, provider: str) -> List[Grant]:
        with self._lock:
            gone = [g for k, g in self._grants.items() if k[0] == provider]
            for k in [k for k in self._grants if k[0] == provider]:
                del self._grants[k]
            return gone

    def release_all(self) -> List[Grant]:
        with self._lock:
            gone = list(self._grants.values())
            self._grants.clear()
            return gone

    def _drop_expired(self, now: float) -> None:
        for key, g in list(self._grants.items()):
            if g.expires <= now:
                del self._grants[key]
