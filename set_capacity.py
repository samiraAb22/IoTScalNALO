#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
IoTScal-NALO - put the measured capacity into the parameter file.

    python3 set_capacity.py                       # reads results/calibration/calibration.json
    python3 set_capacity.py --value 19            # or set it by hand
"""
import argparse, json, os, sys

ap = argparse.ArgumentParser()
ap.add_argument("--from-json", default="results/calibration/calibration.json")
ap.add_argument("--value", type=float, default=None)
ap.add_argument("--params", default="config/nalo_params.json")
a = ap.parse_args()

value = a.value
if value is None:
    if not os.path.exists(a.from_json):
        sys.exit(f"{a.from_json} not found: run the check job first, or pass --value")
    cal = json.load(open(a.from_json))
    value = cal.get("capacity_req_s")
    if not value:
        sys.exit(f"{a.from_json} has no capacity; look at the curve inside it")
    print(f"capacity read from {a.from_json}: {value} req/s "
          f"(knee {cal.get('capacity_knee_req_s')}, deadline {cal.get('capacity_sla_req_s')})")

cfg = json.load(open(a.params))
old = cfg["cse"]["capacity_req_s"]
cfg["cse"]["capacity_req_s"] = float(value)
json.dump(cfg, open(a.params, "w"), indent=2, ensure_ascii=False)
print(f"{a.params}: cse.capacity_req_s {old} -> {value}")