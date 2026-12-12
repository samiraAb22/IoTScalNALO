#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IoTScal-NALO - the five logs of Table 'Main fields of the logs'.

Everything reported in the paper is computed from these files only, by the same
scripts for every approach.
"""

from __future__ import annotations

import csv
import json
import os
import threading
import time
from typing import Dict, List, Optional

REQUEST_FIELDS = ["t", "rid", "cls", "origin", "destination", "status", "rtt_ms",
                  "reason", "queued"]
STEP_FIELDS = ["t", "domain", "state", "score", "need", "rho", "rtt_ms", "lam_total",
               "free_capacity", "shares", "shed", "decision_ms", "parts_ms",
               "parts_cpu_ms", "neighbors_up", "granted_in", "granted_out"]
MESSAGE_FIELDS = ["t", "sender", "receiver", "kind", "size_bytes", "granted_rate"]
CSE_FIELDS = ["t", "domain", "cpu_pct", "ram_pct", "rtt_ms", "success_ratio", "rho", "backlog"]
EVENT_FIELDS = ["t", "event", "detail"]


class _Writer:
    def __init__(self, path: str, fields: List[str], buffer: int = 2000):
        self.path, self.fields = path, fields
        self._rows: List[list] = []
        self._lock = threading.Lock()
        self._buffer = buffer
        self._fh = open(path, "w", newline="", encoding="utf-8")
        self._csv = csv.writer(self._fh)
        self._csv.writerow(fields)

    def write(self, row: list) -> None:
        with self._lock:
            self._rows.append(row)
            if len(self._rows) >= self._buffer:
                self._flush_locked()

    def _flush_locked(self) -> None:
        if self._rows:
            self._csv.writerows(self._rows)
            self._rows.clear()

    def close(self) -> None:
        with self._lock:
            self._flush_locked()
            self._fh.flush()
            self._fh.close()


class RunLogger:
    """One directory per run, with the five logs and the metadata."""

    def __init__(self, out_dir: str, meta: Optional[dict] = None, keep_requests: bool = True):
        os.makedirs(out_dir, exist_ok=True)
        self.dir = out_dir
        self.t0 = time.time()
        self.meta = dict(meta or {})
        self.keep_requests = keep_requests
        self.requests = _Writer(os.path.join(out_dir, "requests.csv"), REQUEST_FIELDS) \
            if keep_requests else None
        self.steps = _Writer(os.path.join(out_dir, "lcm_steps.csv"), STEP_FIELDS, buffer=200)
        self.messages = _Writer(os.path.join(out_dir, "messages.csv"), MESSAGE_FIELDS)
        self.cse = _Writer(os.path.join(out_dir, "cse_state.csv"), CSE_FIELDS, buffer=200)
        self.events = _Writer(os.path.join(out_dir, "events.csv"), EVENT_FIELDS, buffer=1)

    # ------------------------------------------------------------------ sinks
    def request(self, rec) -> None:
        if self.requests is None:
            return
        self.requests.write([round(rec.t - self.t0, 4), rec.rid, rec.cls, rec.origin,
                             rec.destination, rec.status, round(rec.rtt_ms, 2), rec.reason,
                             getattr(rec, "queued", 0)])

    def step(self, rec) -> None:
        self.steps.write([round(rec.t, 3), rec.domain, rec.state, rec.score, rec.need,
                          rec.rho, rec.rtt_ms, rec.lam_total, rec.free_capacity,
                          json.dumps(rec.shares), json.dumps(rec.shed), rec.decision_ms,
                          json.dumps(rec.parts_ms), json.dumps(rec.parts_cpu_ms), rec.neighbors_up,
                          rec.granted_in, rec.granted_out])

    def message(self, sender: str, receiver: str, kind: str, size: int,
                granted: Optional[float] = None) -> None:
        self.messages.write([round(time.time() - self.t0, 4), sender, receiver,
                             kind, size, granted if granted is not None else ""])

    def cse_state(self, domain: str, kpi, backlog: int = 0) -> None:
        self.cse.write([round(time.time() - self.t0, 3), domain, round(kpi.cpu_pct, 2),
                        round(kpi.ram_pct, 2), round(kpi.rtt_ms, 2),
                        round(kpi.success_ratio, 4), round(kpi.rho, 4), backlog])

    def event(self, event: str, detail: str = "") -> None:
        self.events.write([round(time.time() - self.t0, 3), event, detail])

    # ------------------------------------------------------------------ close
    def finish(self, summary: Optional[dict] = None) -> None:
        for w in (self.requests, self.steps, self.messages, self.cse, self.events):
            if w is not None:
                w.close()
        meta = dict(self.meta)
        meta["wall_time_s"] = round(time.time() - self.t0, 2)
        if summary:
            meta["summary"] = summary
        with open(os.path.join(self.dir, "run.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2, ensure_ascii=False)
