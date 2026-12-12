#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IoTScal-NALO - the five messages exchanged by the Local Collaboration Managers
(Table 'Messages exchanged by the Local Collaboration Managers').
"""

from __future__ import annotations

import itertools
import time
from dataclasses import asdict, dataclass, field
from typing import Optional

SUMMARY, RESERVE, GRANT, RENEW, RELEASE = "SUMMARY", "RESERVE", "GRANT", "RENEW", "RELEASE"

_ids = itertools.count(1)


def new_id(prefix: str) -> str:
    return f"{prefix}-{next(_ids)}"


@dataclass
class Summary:
    """Sent to every neighbor once per summary period; also acts as the heartbeat."""
    domain: str
    score: float
    free_capacity: float      # f_j, req/s offered to the neighbors
    rtt_ms: float             # R_j
    rho: float
    seq: int
    ts: float = field(default_factory=time.time)
    state: str = "NORMAL"
    cpu_pct: float = 0.0       # read by the capacity check of IoTScal-CoM
    ram_pct: float = 0.0

    def to_json(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_json(d: dict) -> "Summary":
        return Summary(**{k: d[k] for k in Summary.__dataclass_fields__ if k in d})


@dataclass
class Reserve:
    """Asks a neighbor for part of its free capacity, for one traffic class."""
    sender: str
    cls: str
    rate: float
    ts: float = field(default_factory=time.time)
    req_id: str = field(default_factory=lambda: new_id("rsv"))

    def to_json(self) -> dict:
        return asdict(self)


@dataclass
class Grant:
    """Answer to a Reserve: a rate the sender may move, valid until `expires`."""
    grant_id: str
    holder: str               # the Local Collaboration Manager that may use it
    provider: str             # the Local Collaboration Manager that offers it
    cls: str
    rate: float
    expires: float
    asked: float = 0.0

    @property
    def alive(self) -> bool:
        return self.rate > 0.0 and time.time() < self.expires

    def to_json(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_json(d: dict) -> "Grant":
        return Grant(**{k: d[k] for k in Grant.__dataclass_fields__ if k in d})


@dataclass
class MessageRecord:
    """One line of the message log (Table 'Main fields of the logs')."""
    t: float
    sender: str
    receiver: str
    kind: str
    size_bytes: int
    granted_rate: Optional[float] = None
