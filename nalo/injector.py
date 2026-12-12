#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IoTScal-NALO - open-loop traffic injectors, policy, and Redirection Controller.

An injector sends a request at its planned time whether or not the previous one
has been answered, which is how devices behave. Before sending, it reads the
current policy of its Local Collaboration Manager to know where the request
goes: kept on its own CSE, moved to a neighbor, or refused.

The Redirection Controller is the `DelayLine`: a moved request waits for the
network delay d_ij before it reaches the destination CSE, which is how the paper
adds distance without needing administrator rights on the cluster.
"""

from __future__ import annotations

import heapq
import itertools
import random
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

from .cse import BaseCse, Served
from .params import CLASS_ORDER, Params

STATUS_IN_SLA, STATUS_LATE, STATUS_LOST, STATUS_REFUSED = "in_sla", "late", "lost", "refused"
QUEUE = "QUEUE"          # sentinel: hold the request in the gateway queue (IoTScal-CoM)
LOCAL = ""               # sentinel: keep the request on the local CSE


@dataclass
class Policy:
    """Shares published by a Local Collaboration Manager at the end of a step."""
    t: float = 0.0
    state: str = "NORMAL"
    shares: Dict[str, List[Tuple[str, float]]] = field(default_factory=dict)  # cls -> [(domain, fraction)]
    shed: Dict[str, float] = field(default_factory=dict)                      # cls -> fraction refused
    queued: Dict[str, float] = field(default_factory=dict)                    # cls -> fraction put in the queue
    drain_target: Optional[str] = None     # where the queue may send, None = hold

    def pick(self, cls: str, rng: random.Random) -> Optional[str]:
        """
        Where one request goes: None when it is refused, QUEUE when it waits in
        the gateway queue, LOCAL when it stays on its own CSE, or a domain name.
        """
        u = rng.random()
        acc = self.shed.get(cls, 0.0)
        if u < acc:
            return None
        acc += self.queued.get(cls, 0.0)
        if u < acc:
            return QUEUE
        for dom, frac in self.shares.get(cls, ()):  # type: ignore[arg-type]
            acc += frac
            if u < acc:
                return dom
        return LOCAL

    def as_dict(self) -> dict:
        return {"t": round(self.t, 3), "state": self.state,
                "shares": {c: [(d, round(f, 4)) for d, f in v] for c, v in self.shares.items()},
                "shed": {c: round(v, 4) for c, v in self.shed.items()},
                "queued": {c: round(v, 4) for c, v in self.queued.items()},
                "drain_target": self.drain_target}


class DelayLine:
    """Holds redirected requests for d_ij milliseconds before forwarding them."""

    def __init__(self):
        self._heap: List[Tuple[float, int, Callable[[], None]]] = []
        self._cv = threading.Condition()
        self._seq = itertools.count()
        self._running = False
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        with self._cv:
            self._running = False
            self._cv.notify_all()

    def call_later(self, delay_s: float, fn: Callable[[], None]) -> None:
        if delay_s <= 0:
            fn()
            return
        with self._cv:
            heapq.heappush(self._heap, (time.time() + delay_s, next(self._seq), fn))
            self._cv.notify()

    def _loop(self) -> None:
        while True:
            with self._cv:
                if not self._running:
                    return
                if not self._heap:
                    self._cv.wait(0.2)
                    continue
                due, _, fn = self._heap[0]
                now = time.time()
                if due > now:
                    self._cv.wait(min(due - now, 0.2))
                    continue
                heapq.heappop(self._heap)
            try:
                fn()
            except Exception:
                pass


class Router:
    """Maps a domain name to its CSE and applies the delay of each pair."""

    def __init__(self, params: Params):
        self.p = params
        self.cses: Dict[str, BaseCse] = {}
        self.index: Dict[str, int] = {}
        self.delay_line = DelayLine()

    def register(self, domain: str, index: int, cse: BaseCse) -> None:
        self.cses[domain] = cse
        self.index[domain] = index

    def start(self) -> None:
        self.delay_line.start()

    def stop(self) -> None:
        self.delay_line.stop()

    def delay_ms(self, src: str, dst: str) -> float:
        if src == dst:
            return 0.0
        return self.p.delay_ms(self.index[src], self.index[dst])

    def send(self, src: str, dst: str, cls: str, payload: bytes,
             on_done: Callable[[Served, float], None]) -> None:
        """
        Deliver one request. `on_done` receives the result and the one-way delay
        that was added, so the injector can report the full time seen by a device.
        """
        d_ms = self.delay_ms(src, dst)
        cse = self.cses.get(dst)
        if cse is None:
            on_done(Served(False, 0.0, False, "no_route"), d_ms)
            return
        if d_ms <= 0:
            cse.submit(cls, payload, lambda s: on_done(s, 0.0))
            return
        # one way out, one way back
        half = d_ms / 1000.0
        self.delay_line.call_later(
            half, lambda: cse.submit(cls, payload,
                                     lambda s: self.delay_line.call_later(
                                         half, lambda: on_done(s, d_ms))))


@dataclass
class RequestRecord:
    t: float
    rid: int
    cls: str
    origin: str
    destination: str
    status: str
    rtt_ms: float
    reason: str = ""
    queued: int = 0


class GatewayQueue(threading.Thread):
    """
    The waiting line of step 04 of IoTScal-CoM.

    When the local CSE is overloaded and no neighbor passes the capacity check,
    Algorithm 1 neither sends nor refuses: it holds the requests and raises an
    alert, then sends them as soon as a CSE becomes available again. A request
    that waits longer than `max_wait_s` is lost, and the queue holds at most
    `max_len` requests.

    The time spent in the queue counts in the response time seen by the device,
    exactly as in the reference implementation.
    """

    def __init__(self, domain: str, params: Params, router: "Router",
                 policy_fn: Callable[[], Policy], sink: Callable[[RequestRecord], None]):
        super().__init__(daemon=True, name=f"gw-{domain}")
        self.domain, self.p = domain, params
        self.router, self.policy_fn, self.sink = router, policy_fn, sink
        cfg = params.com_queue
        self.max_len = int(cfg.get("max_len", 5000))
        self.max_wait_s = float(cfg.get("max_wait_s", 10.0))
        self.drain_rate = float(cfg.get("drain_rate", 50.0))
        self._q: List[tuple] = []
        self._lock = threading.Lock()
        self.running = True
        self.enqueued = 0
        self.dropped = 0

    def offer(self, item: tuple) -> bool:
        """item = (t_sched, rid, cls, payload, sla, t_in). False when the queue is full."""
        with self._lock:
            if len(self._q) >= self.max_len:
                return False
            self._q.append(item)
            self.enqueued += 1
            return True

    def run(self) -> None:
        tick, credit = 0.1, 0.0
        while self.running:
            time.sleep(tick)
            now = time.time()
            with self._lock:
                while self._q and now - self._q[0][5] > self.max_wait_s:
                    t_sched, rid, cls, payload, sla, t_in = self._q.pop(0)
                    self.dropped += 1
                    self.sink(RequestRecord(t_sched, rid, cls, self.domain, "GW",
                                            STATUS_LOST, (now - t_in) * 1000.0,
                                            "queue_timeout", queued=1))
            dest = self.policy_fn().drain_target
            if dest is None:
                credit = 0.0
                continue
            credit += self.drain_rate * tick
            while credit >= 1:
                with self._lock:
                    if not self._q:
                        break
                    item = self._q.pop(0)
                credit -= 1
                self._send(item, dest)

    def _send(self, item: tuple, dest: str) -> None:
        t_sched, rid, cls, payload, sla, t_in = item
        target = dest or self.domain

        def done(s: Served, d_ms: float) -> None:
            total = (time.time() - t_in) * 1000.0      # the wait counts
            if not s.ok:
                status, reason = STATUS_LOST, (s.reason or "lost")
            elif total <= sla:
                status, reason = STATUS_IN_SLA, ""
            else:
                status, reason = STATUS_LATE, ""
            self.sink(RequestRecord(t_sched, rid, cls, self.domain, target,
                                    status, total, reason, queued=1))

        self.router.send(self.domain, target, cls, payload, done)

    def length(self) -> int:
        with self._lock:
            return len(self._q)

    def stop(self) -> None:
        self.running = False


class Injector(threading.Thread):
    """One injector per traffic class and per domain."""

    def __init__(self, domain: str, cls: str, params: Params, router: Router,
                 policy_fn: Callable[[], Policy], rate_fn: Callable[[float], float],
                 sink: Callable[[RequestRecord], None], seed: int,
                 clock0: float, duration_s: float,
                 gateway: Optional["GatewayQueue"] = None):
        super().__init__(daemon=True, name=f"inj-{domain}-{cls}")
        self.gateway = gateway
        self.domain, self.cls, self.p = domain, cls, params
        self.router, self.policy_fn, self.rate_fn = router, policy_fn, rate_fn
        self.sink = sink
        self.rng = random.Random(seed)
        self.clock0, self.duration = clock0, duration_s
        self.payload = b"x" * params.classes[cls].payload_bytes
        self.arrivals = "periodic" if params.classes[cls].arrivals == "periodic" else "poisson"
        self.sla = params.sla_ms(cls)
        self._ids = itertools.count(1)
        self.sent = 0
        self.running = True
        self._win_lock = threading.Lock()
        self._win_sent = 0
        self._win_t0 = time.time()

    def take_demand(self) -> Tuple[int, float]:
        """Requests offered since the last call, with the elapsed time: this is
        lambda_i^c, the demand of the domain, which Eq. (5) needs."""
        with self._win_lock:
            n, dt = self._win_sent, max(1e-6, time.time() - self._win_t0)
            self._win_sent, self._win_t0 = 0, time.time()
            return n, dt

    def _next_gap(self, rate: float) -> float:
        if rate <= 0:
            return 0.2
        return (1.0 / rate) if self.arrivals == "periodic" else self.rng.expovariate(rate)

    def run(self) -> None:
        end = self.clock0 + self.duration
        next_at = time.time()
        while self.running and time.time() < end:
            now = time.time()
            if next_at > now:
                time.sleep(min(next_at - now, 0.05))
                continue
            rate = self.rate_fn(now - self.clock0)
            next_at = now + self._next_gap(rate)
            if rate <= 0:
                continue
            self._fire(now)

    def _fire(self, now: float) -> None:
        rid = next(self._ids)
        self.sent += 1
        with self._win_lock:
            self._win_sent += 1
        policy = self.policy_fn()
        dest = policy.pick(self.cls, self.rng)
        if dest is None:
            self.sink(RequestRecord(now, rid, self.cls, self.domain, "-",
                                    STATUS_REFUSED, 0.0, "refused"))
            return
        if dest == QUEUE:
            t_in = time.time()
            if self.gateway is None or not self.gateway.offer(
                    (now, rid, self.cls, self.payload, self.sla, t_in)):
                self.sink(RequestRecord(now, rid, self.cls, self.domain, "GW",
                                        STATUS_LOST, 0.0, "queue_full", queued=1))
            return
        target = dest or self.domain
        t0 = time.time()

        def done(s: Served, d_ms: float) -> None:
            total = (time.time() - t0) * 1000.0
            if not s.ok:
                status, reason = STATUS_LOST, (s.reason or "lost")
            elif total <= self.sla:
                status, reason = STATUS_IN_SLA, ""
            else:
                status, reason = STATUS_LATE, ""
            self.sink(RequestRecord(now, rid, self.cls, self.domain, target,
                                    status, total, reason))

        self.router.send(self.domain, target, self.cls, self.payload, done)

    def stop(self) -> None:
        self.running = False


def class_rates(total_rate: float, params: Params) -> Dict[str, float]:
    """Split a total request rate over the classes with the shares of Table 'Traffic classes'."""
    return {c: total_rate * params.classes[c].share for c in CLASS_ORDER}
