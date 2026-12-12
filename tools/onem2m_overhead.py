#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IoTScal-NALO - cost of carrying the NALO messages through the oneM2M layer.

Section 'Mapping to oneM2M Resources' offers two ways of exchanging the
summaries and the reservations: the own HTTP interface of the Local
Collaboration Manager, which is simple and fast, and the oneM2M service layer
itself, where a message is a contentInstance in a container of the neighbor.
The second costs more, because each message goes through the full oneM2M
processing, but it needs no extra interface and it uses the access control
policies of the platform.

This script measures that extra cost on a real ACME CSE, so that the paper can
say which option the campaigns use and what the other one would cost.

    python3 tools/onem2m_overhead.py --cse-url http://127.0.0.1:7579/cse-in --n 200

The campaigns themselves use the HTTP interface.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from nalo.messages import Summary  # noqa: E402

CONTAINERS = ["summary", "reserve", "grant"]


def headers(origin: str, rvi: str, ty: int = None) -> dict:
    h = {"Accept": "application/json", "X-M2M-Origin": origin,
         "X-M2M-RI": f"nalo-{int(time.time()*1000)}", "X-M2M-RVI": rvi}
    if ty:
        h["Content-Type"] = f"application/json; ty={ty}"
    return h


def setup(cse_url: str, origin: str, rvi: str, timeout: float) -> None:
    """Create nalo and nalo/<message type>, as in Table 'Possible mapping'."""
    s = requests.Session()
    s.post(cse_url, headers=headers(origin, rvi, 3),
           json={"m2m:cnt": {"rn": "nalo", "mni": 10}}, timeout=timeout)
    for name in CONTAINERS:
        s.post(f"{cse_url}/nalo", headers=headers(origin, rvi, 3),
               json={"m2m:cnt": {"rn": name, "mni": 20}}, timeout=timeout)


def one_onem2m(session, cse_url, origin, rvi, timeout, payload: dict) -> float:
    """Write one summary as a contentInstance and read it back with /la."""
    t0 = time.perf_counter()
    session.post(f"{cse_url}/nalo/summary", headers=headers(origin, rvi, 4),
                 json={"m2m:cin": {"con": json.dumps(payload), "cnf": "application/json:0"}},
                 timeout=timeout)
    session.get(f"{cse_url}/nalo/summary/la", headers=headers(origin, rvi), timeout=timeout)
    return (time.perf_counter() - t0) * 1000.0


def one_http(session, url: str, payload: dict, timeout: float) -> float:
    t0 = time.perf_counter()
    session.post(f"{url}/summary", json=payload, timeout=timeout)
    session.get(f"{url}/summary", timeout=timeout)
    return (time.perf_counter() - t0) * 1000.0


def stats(name: str, vals) -> dict:
    vals = sorted(vals)
    if not vals:
        return {"transport": name, "n": 0}
    return {"transport": name, "n": len(vals),
            "mean_ms": round(statistics.mean(vals), 3),
            "median_ms": round(statistics.median(vals), 3),
            "p95_ms": round(vals[int(0.95 * (len(vals) - 1))], 3)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cse-url", required=True, help="base URL of an ACME CSE")
    ap.add_argument("--lcm-url", default=None,
                    help="URL of a running Local Collaboration Manager, for the comparison")
    ap.add_argument("--n", type=int, default=200)
    ap.add_argument("--origin", default="CAdmin")
    ap.add_argument("--rvi", default="3")
    ap.add_argument("--timeout", type=float, default=10.0)
    ap.add_argument("--out", default="results/onem2m_overhead.json")
    a = ap.parse_args()

    payload = Summary(domain="D1", score=42.0, free_capacity=6.0, rtt_ms=35.0,
                      rho=0.5, seq=1).to_json()
    s = requests.Session()
    setup(a.cse_url, a.origin, a.rvi, a.timeout)

    onem2m, http = [], []
    for i in range(a.n):
        payload["seq"] = i
        try:
            onem2m.append(one_onem2m(s, a.cse_url, a.origin, a.rvi, a.timeout, payload))
        except Exception as e:
            print("oneM2M error:", e)
            break
        if a.lcm_url:
            try:
                http.append(one_http(s, a.lcm_url, payload, a.timeout))
            except Exception:
                pass

    rows = [stats("oneM2M contentInstance", onem2m)]
    if http:
        rows.append(stats("Local Collaboration Manager HTTP", http))
        extra = rows[0]["mean_ms"] - rows[1]["mean_ms"]
        rows.append({"transport": "extra cost of the oneM2M layer",
                     "mean_ms": round(extra, 3),
                     "factor": round(rows[0]["mean_ms"] / max(1e-9, rows[1]["mean_ms"]), 2)})
    for r in rows:
        print(r)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)) or ".", exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump({"cse_url": a.cse_url, "samples": a.n, "results": rows}, f, indent=2)
    print("written to", a.out)


if __name__ == "__main__":
    main()
