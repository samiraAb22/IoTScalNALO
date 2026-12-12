#!/bin/bash
# IoTScal-NALO - checks to run before submitting the overnight campaign.
# Stops at the first failure, so nothing is submitted on a broken setup.
#
#   export ACME_DIR=~/ACME-oneM2M-CSE NALO_VENV=~/venv-nalo
#   bash tonight.sh node01 node02

set -eu
A="${1:-}"; B="${2:-}"
[ -z "$A" ] && { echo "usage: bash tonight.sh <node1> <node2>"; exit 1; }
[ -n "${NALO_VENV:-}" ] && source "$NALO_VENV/bin/activate"
ACME_DIR="${ACME_DIR:-$HOME/ACME-oneM2M-CSE}"

echo "== 1. python packages"
python3 -c "import numpy,scipy,pandas,matplotlib,psutil,requests; print('   ok')"

echo "== 2. ACME entry point"
ENTRY=$(python3 -m nalo.acme_ctl entry --acme-dir "$ACME_DIR")
echo "   python3 $ENTRY   (from $ACME_DIR)"

echo "== 3. the two CSEs answer"
python3 -m nalo.acme_ctl probe --cse-url "http://$A:7579/cse-in"  | sed 's/^/   '"$A"': /'
python3 -m nalo.acme_ctl probe --cse-url "http://$B:7579/cse-mn1" | sed 's/^/   '"$B"': /'

echo "== 4. one real run, 40 s"
rm -rf results/smoke
python3 nalo_run.py --backend acme --n 2 \
    --cse-urls "http://$A:7579/cse-in,http://$B:7579/cse-mn1" \
    --approach nalo --level 1.3 --duration 40 --out results/smoke >/dev/null

python3 - <<'PY'
import csv, collections, sys
rows = list(csv.DictReader(open("results/smoke/requests.csv")))
if not rows:
    sys.exit("   no request logged: the injectors could not reach the CSEs")
c = collections.Counter(r["status"] for r in rows)
bad = collections.Counter(r["reason"] for r in rows if r["reason"].startswith("http_"))
ok = 100.0 * (c["in_sla"] + c["late"]) / len(rows)
print(f"   {len(rows)} requests, {ok:.1f}% answered, statuses {dict(c)}")
if bad:
    sys.exit(f"   HTTP errors from the CSE: {dict(bad)}\n"
             "   -> check the cse.acme section of config/nalo_params.json against "
             "your create_resources.py")
if ok < 50:
    sys.exit("   fewer than half the requests were answered: check the ACME logs")
print("   ok")
PY

echo
echo "== everything checks out. Submit with:"
echo "   bash plans/overnight_by_n/submit.sh"
