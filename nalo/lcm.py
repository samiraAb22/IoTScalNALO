#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IoTScal-NALO - Local Collaboration Manager.

One per domain. It runs the MAPE-K loop of IoTScal-ALO on its own CSE only, and
collaborates with the Local Collaboration Managers of its neighbors through the
five messages of the paper.

Components, in the order of the architecture figure:
  Local Monitor -> Load Score Engine -> Placement Planner -> Reservation Manager
  -> Redirection Controller, with the Neighbor Table and the Knowledge Base beside
  them. Each one is timed separately, which is the measurement behind the
  cost breakdown of Table 'Share of each part of the Local Collaboration Manager'.

Three clocks run in parallel: the control step (0.5 s), the summary and heartbeat
(1 s), and the resolution of the reservation window (half a control step).
"""

from __future__ import annotations

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable, Dict, List, Optional, Tuple

import requests

from .cse import BaseCse
from .injector import Injector, Policy
from .messages import Grant, Reserve, Summary
from .neighbors import NeighborTable
from .params import CLASS_ORDER, LOCAL, NORMAL, OFFLOAD, Params, SHED
from .placement import PlacementPlanner
from .reservation import GrantBook, ReservationManager
from .scoring import Kpi, NeedController, load_score, local_need

PARTS = ["monitor", "score", "neighbor_table", "planner", "reservation", "redirection", "knowledge"]


@dataclass
class StepRecord:
    """One line of the Local Collaboration Manager log."""
    t: float
    domain: str
    state: str
    score: float
    need: float
    rho: float
    rtt_ms: float
    lam_total: float
    free_capacity: float
    shares: Dict[str, List[Tuple[str, float]]]
    shed: Dict[str, float]
    decision_ms: float
    parts_ms: Dict[str, float]
    parts_cpu_ms: Dict[str, float]
    neighbors_up: int
    granted_in: float
    granted_out: float


class _Timer:
    """
    Accumulates, for each part of the loop, the time of one control step and the
    CPU it used. The two are reported separately because a part can be cheap in
    CPU and still cost much in time: the Reservation Manager waits for the
    answers of the neighbors.
    """

    def __init__(self):
        self.parts: Dict[str, float] = {k: 0.0 for k in PARTS}
        self.cpu: Dict[str, float] = {k: 0.0 for k in PARTS}
        self._t0 = 0.0
        self._c0 = 0.0
        self._name = ""

    def __call__(self, name: str) -> "_Timer":
        self._name = name
        return self

    def __enter__(self):
        self._t0 = time.perf_counter()
        self._c0 = time.process_time()
        return self

    def __exit__(self, *exc):
        name = self._name
        self.parts[name] = self.parts.get(name, 0.0) + (time.perf_counter() - self._t0) * 1000.0
        self.cpu[name] = self.cpu.get(name, 0.0) + (time.process_time() - self._c0) * 1000.0
        return False

    def total(self) -> float:
        return sum(self.parts.values())


class LocalCollaborationManager:
    def __init__(self, domain: str, index: int, params: Params, cse: BaseCse,
                 mu: float, strategy, host: str = "127.0.0.1", port: int = 0,
                 log_step: Optional[Callable[[StepRecord], None]] = None,
                 log_msg: Optional[Callable[[str, str, str, int, Optional[float]], None]] = None):
        self.domain, self.index, self.p = domain, index, params
        self.cse, self.mu = cse, mu
        self.strategy = strategy
        self.host, self.port = host, port

        self.table = NeighborTable(params, domain)
        self.planner = PlacementPlanner(params, self.table)
        self.resv = ReservationManager(params, domain)
        self.grants = GrantBook(params)
        self.need_ctrl = NeedController(params)

        self.injectors: Dict[str, Injector] = {}
        self._lam_ewma: Dict[str, float] = {}
        self._ask_pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix=f"ask-{domain}")
        self.kpi = Kpi()
        self.score = 0.0
        self.free_capacity = 0.0
        self.policy = Policy(t=time.time(), state=NORMAL,
                             shares={c: [] for c in CLASS_ORDER},
                             shed={c: 0.0 for c in CLASS_ORDER})
        self._policy_lock = threading.Lock()

        self.history: List[StepRecord] = []     # Knowledge Base
        self.log_step = log_step
        self.log_msg = log_msg

        self.alive = True
        self.running = False
        self.seq = 0
        self.state_changes = 0
        self.msg_out = 0
        self.msg_in = 0
        self.steps = 0
        self.com_alerts = 0          # IoTScal-CoM: both CSEs overloaded
        self.com_level = ""
        self.gateway = None
        self.decision_ms_sum = 0.0
        self.parts_ms_sum: Dict[str, float] = {k: 0.0 for k in PARTS}

        # NALO-M / central ALO: shares pushed by an external manager
        self.external_decider = getattr(strategy, "external", False)
        self.external_misses = 0
        self.fallback_active = False
        self._pushed_policy: Optional[Tuple[Dict[str, List[Tuple[str, float]]], Dict[str, float], str]] = None

        self._server: Optional[ThreadingHTTPServer] = None
        self._threads: List[threading.Thread] = []
        self._session = requests.Session()
        self.clock0 = time.time()

    # ------------------------------------------------------------------ setup
    def add_neighbor(self, domain: str, index: int, url: str, delay_ms: float) -> None:
        self.table.add(domain, index, url, delay_ms)

    def attach_injector(self, cls: str, inj: Injector) -> None:
        self.injectors[cls] = inj

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"

    # ------------------------------------------------------------------ server
    def start(self) -> None:
        handler = _make_handler(self)
        self._server = ThreadingHTTPServer((self.host, self.port), handler)
        self._server.daemon_threads = True
        self.port = self._server.server_address[1]
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def run_loops(self) -> None:
        self.running = True
        self.clock0 = time.time()
        for target in (self._control_loop, self._summary_loop, self._resolve_loop):
            th = threading.Thread(target=target, daemon=True)
            th.start()
            self._threads.append(th)

    def stop(self) -> None:
        self.running = False
        if self._server:
            self._server.shutdown()

    def fail(self) -> None:
        """Scenario S6: the Local Collaboration Manager stops without warning."""
        self.alive = False
        self.running = False

    # ------------------------------------------------------------------ loops
    def _control_loop(self) -> None:
        step = self.p.step_s
        nxt = time.time()
        while self.running:
            nxt += step
            try:
                self.control_step()
            except Exception as e:  # a failing manager must not kill the run
                print(f"[{self.domain}] control step error: {e}")
            sleep = nxt - time.time()
            if sleep > 0:
                time.sleep(sleep)
            else:
                nxt = time.time()

    def _summary_loop(self) -> None:
        period = self.p.summary_period_s
        nxt = time.time()
        while self.running:
            nxt += period
            try:
                self.send_summaries()
                self.renew_grants()
            except Exception:
                pass
            sleep = nxt - time.time()
            time.sleep(sleep if sleep > 0 else 0.01)

    def _resolve_loop(self) -> None:
        while self.running:
            time.sleep(self.p.reserve_resolution_s)
            try:
                for g in self.resv.resolve():
                    self.msg_out += 1
                    if self.log_msg:
                        self.log_msg(self.domain, g.holder, "GRANT", 180, g.rate)
            except Exception:
                pass

    # ------------------------------------------------------------- monitoring
    def read_demand(self) -> Dict[str, float]:
        """
        lambda_i^c: what the devices of this domain ask, per class.

        One control step is short and the arrivals are random, so the raw count
        of a 0.5 s window swings by tens of percent. The paper assumes the
        measured values vary slowly, so the demand is smoothed with the same
        factor as the shares.
        """
        a = self.p.lam_alpha
        for cls in CLASS_ORDER:
            inj = self.injectors.get(cls)
            raw = 0.0
            if inj is not None:
                n, dt = inj.take_demand()
                raw = n / dt
            prev = self._lam_ewma.get(cls)
            self._lam_ewma[cls] = raw if prev is None else prev + a * (raw - prev)
        return dict(self._lam_ewma)

    def summary(self) -> Summary:
        return Summary(domain=self.domain, score=self.score,
                       free_capacity=round(self.free_capacity, 4),
                       rtt_ms=round(self.kpi.rtt_ms, 2), rho=round(self.kpi.rho, 4),
                       seq=self.seq, state=self.need_ctrl.state,
                       cpu_pct=round(self.kpi.cpu_pct, 2), ram_pct=round(self.kpi.ram_pct, 2))

    def send_summaries(self) -> None:
        if not self.alive:
            return
        self.seq += 1
        body = json.dumps(self.summary().to_json()).encode()
        for dom, url in self.table.urls().items():
            try:
                self._session.post(f"{url}/summary", data=body,
                                   headers={"Content-Type": "application/json"}, timeout=0.5)
                self.msg_out += 1
                if self.log_msg:
                    self.log_msg(self.domain, dom, "SUMMARY", len(body), None)
            except Exception:
                pass

    def renew_grants(self) -> None:
        if not self.alive:
            return
        for g in self.grants.due_for_renew():
            e = self.table.entry(g.provider)
            if not e:
                continue
            try:
                r = self._session.post(f"{e.url}/renew", json={"grant_id": g.grant_id}, timeout=0.5)
                self.msg_out += 1
                if self.log_msg:
                    self.log_msg(self.domain, g.provider, "RENEW", 90, None)
                if r.status_code == 200 and r.json().get("ok"):
                    g.expires = time.time() + self.p.lease_s
            except Exception:
                pass

    def release_all_grants(self) -> None:
        for g in self.grants.release_all():
            e = self.table.entry(g.provider)
            if not e:
                continue
            try:
                self._session.post(f"{e.url}/release", json={"grant_id": g.grant_id}, timeout=0.5)
                self.msg_out += 1
                if self.log_msg:
                    self.log_msg(self.domain, g.provider, "RELEASE", 90, None)
            except Exception:
                pass

    # ------------------------------------------------------------ control step
    def control_step(self) -> None:
        if not self.alive:
            return
        t_step = time.perf_counter()
        timer = _Timer()

        with timer("monitor"):
            self.kpi = self.cse.read_kpi()
            lam_class = self.read_demand()
            self.kpi.lam_class = lam_class
            lam_total = sum(lam_class.values())

        with timer("score"):
            self.score = load_score(self.kpi, self.p)

        with timer("neighbor_table"):
            for gone in self.table.mark_down_if_stale():
                self.grants.drop_provider(gone)
                self.resv.release_holder(gone)
            ups = self.table.up_neighbors()

        with timer("planner"):
            r_target = local_need(lam_total, self.mu, self.p)
            r = self.need_ctrl.update(self.score, r_target)
            move = {c: r * lam_class.get(c, 0.0) for c in CLASS_ORDER}
            kept = lam_total - sum(move.values())
            self.free_capacity = max(0.0, self.p.theta * self.mu - kept)
            self.resv.set_free_capacity(self.free_capacity)

        decision = self.strategy.decide(self, timer, lam_class, move, r, ups)
        if len(decision) == 5:
            shares, shed, state, queued, drain = decision
        else:
            shares, shed, state = decision
            queued, drain = {c: 0.0 for c in CLASS_ORDER}, ""

        with timer("redirection"):
            with self._policy_lock:
                self.policy = Policy(t=time.time(), state=state, shares=shares, shed=shed,
                                     queued=queued, drain_target=drain)

        with timer("knowledge"):
            if self.need_ctrl.set_state(state):
                self.state_changes += 1
            decision_ms = (time.perf_counter() - t_step) * 1000.0
            rec = StepRecord(
                t=time.time() - self.clock0, domain=self.domain, state=state,
                score=self.score, need=round(r, 4), rho=round(self.kpi.rho, 4),
                rtt_ms=round(self.kpi.rtt_ms, 2), lam_total=round(lam_total, 3),
                free_capacity=round(self.free_capacity, 3),
                shares={c: [(d, round(f, 4)) for d, f in v] for c, v in shares.items()},
                shed={c: round(v, 4) for c, v in shed.items()},
                decision_ms=round(decision_ms, 4),
                parts_ms={k: round(v, 4) for k, v in timer.parts.items()},
                parts_cpu_ms={k: round(v, 5) for k, v in timer.cpu.items()},
                neighbors_up=len(ups),
                granted_in=round(sum(self.grants.rates().values()), 3),
                granted_out=round(self.resv.promised(), 3),
            )
            self.steps += 1
            self.decision_ms_sum += decision_ms
            for k, v in timer.parts.items():
                self.parts_ms_sum[k] = self.parts_ms_sum.get(k, 0.0) + v
            self.history.append(rec)
            if self.log_step:
                self.log_step(rec)

    # ------------------------------------------------------- reservation calls
    def ask(self, dom: str, cls: str, rate: float) -> float:
        """Send a Reserve to a neighbor and store the Grant. Returns the granted rate."""
        e = self.table.entry(dom)
        if not e:
            return 0.0
        body = {"sender": self.domain, "cls": cls, "rate": rate}
        try:
            r = self._session.post(f"{e.url}/reserve", json=body,
                                   timeout=self.p.reserve_wait_s + 0.5)
            self.msg_out += 1
            if self.log_msg:
                self.log_msg(self.domain, dom, "RESERVE", 120, None)
            if r.status_code != 200:
                return 0.0
            g = Grant.from_json(r.json())
            self.grants.store(g)
            return g.rate
        except Exception:
            self.table.mark_down(dom)
            return 0.0

    def ask_many(self, requests_list: List[Tuple[str, str, float]]) -> List[Tuple[str, str, float]]:
        """
        Send the Reserve messages of one round in parallel.

        The two candidates of a class, and the classes themselves, are asked at
        the same time: one round then costs one reservation window instead of one
        window per message, which is what keeps the control step at 0.5 s.
        """
        if not requests_list:
            return []
        futures = [(dom, cls, self._ask_pool.submit(self.ask, dom, cls, rate))
                   for dom, cls, rate in requests_list]
        out = []
        for dom, cls, fut in futures:
            try:
                out.append((dom, cls, fut.result(timeout=self.p.reserve_wait_s + 1.0)))
            except Exception:
                out.append((dom, cls, 0.0))
        return out

    # --------------------------------------------------------- HTTP endpoints
    def on_summary(self, data: dict) -> dict:
        self.msg_in += 1
        self.table.update(Summary.from_json(data))
        return {"ok": True}

    def on_reserve(self, data: dict) -> dict:
        self.msg_in += 1
        if not self.alive:
            raise RuntimeError("manager down")
        g = self.resv.submit(Reserve(sender=data["sender"], cls=data["cls"],
                                     rate=float(data["rate"])))
        return g.to_json()

    def on_renew(self, data: dict) -> dict:
        self.msg_in += 1
        return {"ok": self.resv.renew(data.get("grant_id", ""))}

    def on_release(self, data: dict) -> dict:
        self.msg_in += 1
        return {"ok": self.resv.release(data.get("grant_id", ""))}

    def on_kpi(self) -> dict:
        return {"domain": self.domain, "score": self.score, "mu": self.mu,
                "free_capacity": self.free_capacity, "state": self.need_ctrl.state,
                "need": self.need_ctrl.r, **self.kpi.as_dict()}

    def on_policy_push(self, data: dict) -> dict:
        """Used by the central ALO and by the Orchestration Manager of NALO-M."""
        self.msg_in += 1
        shares = {c: [(d, float(f)) for d, f in v] for c, v in data.get("shares", {}).items()}
        shed = {c: float(v) for c, v in data.get("shed", {}).items()}
        self._pushed_policy = (shares, shed, data.get("state", OFFLOAD))
        self.external_misses = 0
        self.fallback_active = False
        return {"ok": True}

    def take_pushed_policy(self):
        p, self._pushed_policy = self._pushed_policy, None
        return p

    def get_policy(self) -> Policy:
        with self._policy_lock:
            return self.policy

    def stats(self) -> dict:
        return {
            "domain": self.domain, "steps": self.steps,
            "decision_ms_mean": round(self.decision_ms_sum / self.steps, 4) if self.steps else 0.0,
            "parts_ms_mean": {k: round(v / self.steps, 5) for k, v in self.parts_ms_sum.items()} if self.steps else {},
            "neighbor_table_bytes": self.table.size_bytes(),
            "messages_out": self.msg_out, "messages_in": self.msg_in,
            "state_changes": self.state_changes,
            "com_alerts": self.com_alerts,
            "queue_dropped": self.gateway.dropped if self.gateway else 0,
            "queue_enqueued": self.gateway.enqueued if self.gateway else 0,
            "reservation": dict(self.resv.stats),
            "fallback_used": self.fallback_active,
        }


# ------------------------------------------------------------------ HTTP glue
def _make_handler(lcm: "LocalCollaborationManager"):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):  # silence the default stderr logging
            pass

        def _send(self, code: int, obj) -> None:
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length", 0) or 0)
            return json.loads(self.rfile.read(n) or b"{}")

        def do_GET(self):
            if not lcm.alive:
                self._send(503, {"error": "down"})
                return
            try:
                if self.path == "/kpi":
                    self._send(200, lcm.on_kpi())
                elif self.path == "/summary":
                    self._send(200, lcm.summary().to_json())
                elif self.path == "/policy":
                    self._send(200, lcm.get_policy().as_dict())
                elif self.path == "/stats":
                    self._send(200, lcm.stats())
                else:
                    self._send(404, {"error": "unknown"})
            except Exception as e:
                self._send(500, {"error": str(e)})

        def do_POST(self):
            try:
                data = self._body()
            except Exception:
                data = {}
            if not lcm.alive:
                self._send(503, {"error": "down"})
                return
            try:
                if self.path == "/summary":
                    self._send(200, lcm.on_summary(data))
                elif self.path == "/reserve":
                    self._send(200, lcm.on_reserve(data))
                elif self.path == "/renew":
                    self._send(200, lcm.on_renew(data))
                elif self.path == "/release":
                    self._send(200, lcm.on_release(data))
                elif self.path == "/policy":
                    self._send(200, lcm.on_policy_push(data))
                elif self.path == "/stop":
                    lcm.fail()
                    self._send(200, {"ok": True})
                else:
                    self._send(404, {"error": "unknown"})
            except Exception as e:
                self._send(500, {"error": str(e)})

    return Handler
