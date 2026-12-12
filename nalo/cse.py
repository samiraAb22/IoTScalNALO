#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IoTScal-NALO - the CSE behind a domain, and the Local Monitor that reads it.

Two backends share one interface, so that the rest of the code is identical in
both cases:

* `AcmeCse` - a real Eclipse ACME CSE. One request is a oneM2M contentInstance
  creation sent with HTTP POST; 201 Created counts as served.
* `SimCse`  - a CSE simulated inside the process, so that a complete campaign
  can be run and checked without a cluster. It is a queue with `sim_servers`
  servers and a total capacity of mu req/s: the response time and the losses
  grow sharply as the utilization approaches 1, which is the behaviour measured
  on ACME in the previous work.

Both are asynchronous: the injector hands over a request and never waits for the
answer, which is what an open-loop injector does.
"""

from __future__ import annotations

import collections
import queue
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Callable, Dict, Optional

import psutil
import requests

from .params import CLASS_ORDER, Params
from .scoring import Kpi


@dataclass
class Served:
    ok: bool
    rtt_ms: float
    in_sla: bool
    reason: str = ""          # "", "timeout", "queue_full", "cse_down", "http_<code>"


OnDone = Callable[[Served], None]


class _Window:
    """Counters of the current control step, read and reset by the Local Monitor."""

    def __init__(self, recent: int = 5):
        self.lock = threading.Lock()
        self.recent = collections.deque(maxlen=max(1, recent))
        self.reset()

    def reset(self) -> None:
        self.rtt_sum = 0.0
        self.n = 0
        self.ok = 0
        self.in_sla = 0
        self.arrivals: Dict[str, int] = {c: 0 for c in CLASS_ORDER}
        self.t0 = time.time()

    def arrival(self, cls: str) -> None:
        with self.lock:
            self.arrivals[cls] = self.arrivals.get(cls, 0) + 1

    def done(self, s: Served) -> None:
        with self.lock:
            self.recent.append((s.rtt_ms, s.ok))
            self.n += 1
            self.rtt_sum += s.rtt_ms
            if s.ok:
                self.ok += 1
            if s.in_sla:
                self.in_sla += 1

    def last(self):
        """Mean response time and loss ratio over the last requests, which is what
        step 01 of Algorithm 1 of IoTScal-CoM reads."""
        with self.lock:
            w = list(self.recent)
        if not w:
            return {"n": 0, "rtt": None, "loss": 0.0}
        return {"n": len(w), "rtt": sum(r for r, _ in w) / len(w),
                "loss": sum(1 for _, ok in w if not ok) / len(w)}

    def take(self):
        with self.lock:
            dt = max(1e-6, time.time() - self.t0)
            data = (self.rtt_sum, self.n, self.ok, self.in_sla, dict(self.arrivals), dt)
            self.reset()
            return data


class BaseCse:
    def __init__(self, params: Params, domain: str, mu: float):
        self.p = params
        self.domain = domain
        self.mu = mu
        self.window = _Window(recent=int(params.com.get("rtt_window", 5)))
        self.alive = True
        self._rho_ewma = 0.0
        self.total_served = 0
        self.total_in = 0

    # ------------------------------------------------------------- interface
    def submit(self, cls: str, payload: bytes, on_done: OnDone) -> None:
        raise NotImplementedError

    def start(self) -> None:
        pass

    def stop(self) -> None:
        self.alive = False

    def backlog(self) -> int:
        return 0

    def recent(self) -> dict:
        return self.window.last()

    # --------------------------------------------------------- local monitor
    def read_kpi(self) -> Kpi:
        rtt_sum, n, ok, in_sla, arrivals, dt = self.window.take()
        lam_class = {c: arrivals.get(c, 0) / dt for c in CLASS_ORDER}
        lam_total = sum(lam_class.values())
        rho_inst = lam_total / self.mu if self.mu > 0 else 0.0
        # one step is short and the arrivals are random, so the utilization is smoothed
        self._rho_ewma = 0.5 * self._rho_ewma + 0.5 * rho_inst
        return Kpi(
            rtt_ms=(rtt_sum / n) if n else 0.0,
            success_ratio=(ok / n) if n else 1.0,
            cpu_pct=psutil.cpu_percent(interval=None),
            ram_pct=psutil.virtual_memory().percent,
            rho=self._rho_ewma,
            lam_total=lam_total,
            lam_class=lam_class,
            served=n,
            in_sla=in_sla,
        )


class SimCse(BaseCse):
    """Multi-server queue of total capacity mu req/s."""

    def __init__(self, params: Params, domain: str, mu: float, seed: int = 0):
        super().__init__(params, domain, mu)
        self.c = max(1, params.sim_servers)
        self.mean_service = (self.c / mu) if mu > 0 else 0.0
        self._rng = random.Random(seed)
        self._rng_lock = threading.Lock()
        self._q: "queue.Queue" = queue.Queue()
        self._threads = []
        self._running = False

    def start(self) -> None:
        self._running = True
        for _ in range(self.c):
            th = threading.Thread(target=self._server_loop, daemon=True)
            th.start()
            self._threads.append(th)

    def stop(self) -> None:
        self.alive = False
        self._running = False
        for _ in self._threads:
            self._q.put(None)

    def backlog(self) -> int:
        return self._q.qsize()

    def _service_time(self, payload_len: int) -> float:
        with self._rng_lock:
            cv = self.p.sim_service_cv
            if cv <= 0:
                base = self.mean_service
            elif abs(cv - 1.0) < 1e-6:
                base = self._rng.expovariate(1.0 / self.mean_service)
            else:
                k = 1.0 / (cv * cv)
                base = self._rng.gammavariate(k, self.mean_service / k)
        return base * (1.0 + payload_len / 20000.0)

    def submit(self, cls: str, payload: bytes, on_done: OnDone) -> None:
        self.total_in += 1
        self.window.arrival(cls)
        if not self.alive:
            self._finish(cls, Served(False, 0.0, False, "cse_down"), on_done)
            return
        if self._q.qsize() >= self.p.sim_queue_max:
            self._finish(cls, Served(False, 0.0, False, "queue_full"), on_done)
            return
        self._q.put((time.time(), cls, payload, on_done))

    def _server_loop(self) -> None:
        timeout = self.p.request_timeout_s
        while self._running:
            item = self._q.get()
            if item is None:
                break
            t_in, cls, payload, on_done = item
            waited = time.time() - t_in
            if not self.alive:
                self._finish(cls, Served(False, min(waited, timeout) * 1000, False, "cse_down"), on_done)
                continue
            if waited >= timeout:
                self._finish(cls, Served(False, timeout * 1000, False, "timeout"), on_done)
                continue
            svc = self._service_time(len(payload))
            if waited + svc > timeout:
                time.sleep(max(0.0, timeout - waited))
                self._finish(cls, Served(False, timeout * 1000, False, "timeout"), on_done)
                continue
            time.sleep(svc)
            rtt_ms = (time.time() - t_in) * 1000.0
            self.total_served += 1
            self._finish(cls, Served(True, rtt_ms, rtt_ms <= self.p.sla_ms(cls)), on_done)

    def _finish(self, cls: str, s: Served, on_done: OnDone) -> None:
        self.window.done(s)
        try:
            on_done(s)
        except Exception:
            pass


class AcmeCse(BaseCse):
    """
    Real Eclipse ACME CSE reached over HTTP.

    The resource tree is the one of the reference implementation of IoTScal-CoM,
    because that is the tree that is known to work on this ACME: one AE, created
    with the administrator originator, then one container per traffic class, and
    the contentInstances posted with the application originator.

        <CSEBase>/TempSensor/ehealth
        <CSEBase>/TempSensor/industry
        <CSEBase>/TempSensor/transport
    """

    def __init__(self, params: Params, domain: str, mu: float, cse_url: str,
                 workers: int = 256):
        super().__init__(params, domain, mu)
        self.cse_url = cse_url.rstrip("/")
        cfg = params.acme
        self.ae = cfg.get("ae", "TempSensor")
        self.ae_api = cfg.get("ae_api", "Norg.example.tempsensor")
        self.mni = int(cfg.get("container_mni", 200))
        self.origin = cfg.get("origin", "Cmyself")
        self.create_origin = cfg.get("create_origin", "admin:admin")
        self.rvi = cfg.get("rvi", "3")
        self.ready = False
        self._pool = ThreadPoolExecutor(max_workers=workers,
                                        thread_name_prefix=f"acme-{domain}")
        self._session = requests.Session()
        self._session.mount("http://", requests.adapters.HTTPAdapter(
            pool_connections=workers, pool_maxsize=workers))
        self._headers_cin = self._headers(4, self.origin)

    def _headers(self, ty: Optional[int], origin: str) -> dict:
        h = {"Accept": "application/json", "X-M2M-Origin": origin,
             "X-M2M-RI": f"{self.domain}-{int(time.time() * 1000) % 10 ** 9}",
             "X-M2M-RVI": self.rvi}
        if ty is not None:
            h["Content-Type"] = f"application/json;ty={ty}"
        return h

    def _exists(self, url: str) -> bool:
        try:
            return self._session.get(url, headers=self._headers(None, self.origin),
                                     timeout=10).status_code == 200
        except requests.exceptions.RequestException:
            return False

    def start(self) -> None:
        """Create the AE and one container per class, without effect if they exist."""
        timeout = self.p.acme.get("http_timeout_s", 10)
        ae_url = f"{self.cse_url}/{self.ae}"
        if not self._exists(ae_url):
            body = {"m2m:ae": {"rn": self.ae, "api": self.ae_api, "rr": True,
                               "srv": [self.rvi]}}
            created = False
            # the administrator originator first, then the application one
            for origin in dict.fromkeys([self.create_origin, self.origin]):
                try:
                    r = self._session.post(self.cse_url, headers=self._headers(2, origin),
                                           json=body, timeout=timeout)
                    if r.status_code in (201, 409):
                        created = True
                        break
                except requests.exceptions.RequestException:
                    pass
            if not created:
                print(f"[{self.domain}] [WARN] AE {self.ae} could not be created on "
                      f"{self.cse_url}; the requests of this run will fail.")
                return
        ok = True
        for cls in CLASS_ORDER:
            if self._exists(f"{ae_url}/{cls}"):
                continue
            try:
                r = self._session.post(ae_url, headers=self._headers(3, self.origin),
                                       json={"m2m:cnt": {"rn": cls, "mni": self.mni}},
                                       timeout=timeout)
                if r.status_code not in (201, 409):
                    ok = False
                    print(f"[{self.domain}] [WARN] container {cls}: HTTP {r.status_code} "
                          f"{r.text[:160]}")
            except requests.exceptions.RequestException as e:
                ok = False
                print(f"[{self.domain}] [WARN] container {cls}: {e}")
        self.ready = ok

    def stop(self) -> None:
        self.alive = False
        self._pool.shutdown(wait=False, cancel_futures=True)

    def submit(self, cls: str, payload: bytes, on_done: OnDone) -> None:
        self.total_in += 1
        self.window.arrival(cls)
        if not self.alive:
            self._finish(Served(False, 0.0, False, "cse_down"), on_done)
            return
        try:
            self._pool.submit(self._post, cls, payload, on_done, time.time())
        except RuntimeError:
            self._finish(Served(False, 0.0, False, "cse_down"), on_done)

    def _post(self, cls: str, payload: bytes, on_done: OnDone, t0: float) -> None:
        url = f"{self.cse_url}/{self.ae}/{cls}"
        body = {"m2m:cin": {"con": payload.decode("latin-1"), "cnf": "application/json:0"}}
        try:
            r = self._session.post(url, headers=self._headers_cin, json=body,
                                   timeout=self.p.request_timeout_s)
            rtt_ms = (time.time() - t0) * 1000.0
            ok = r.status_code in (200, 201)
            s = Served(ok, rtt_ms, ok and rtt_ms <= self.p.sla_ms(cls),
                       "" if ok else f"http_{r.status_code}")
            if ok:
                self.total_served += 1
        except requests.exceptions.Timeout:
            s = Served(False, self.p.request_timeout_s * 1000, False, "timeout")
        except Exception as e:
            s = Served(False, (time.time() - t0) * 1000, False, type(e).__name__)
        self._finish(s, on_done)

    def _finish(self, s: Served, on_done: OnDone) -> None:
        self.window.done(s)
        try:
            on_done(s)
        except Exception:
            pass


def make_cse(params: Params, domain: str, mu: float, cse_url: Optional[str] = None,
             seed: int = 0) -> BaseCse:
    if params.cse_backend == "acme":
        if not cse_url:
            raise ValueError(f"domain {domain}: the acme backend needs a cse_url")
        return AcmeCse(params, domain, mu, cse_url)
    return SimCse(params, domain, mu, seed=seed)
