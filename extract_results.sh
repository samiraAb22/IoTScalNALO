#!/bin/bash
# IoTScal-NALO - one command to turn whatever has finished into tables and figures.
# Safe to run while the campaign is still going: a run without run.json is ignored.
#
#   bash extract_results.sh results/acme_overnight analysis/overnight

set -u
RES="${1:-results/acme_overnight}"
OUT="${2:-analysis/overnight}"
[ -n "${NALO_VENV:-}" ] && source "$NALO_VENV/bin/activate"

DONE=$(find "$RES" -name run.json 2>/dev/null | wc -l)
echo "[extract] $DONE finished runs under $RES"
[ "$DONE" -eq 0 ] && { echo "[extract] nothing to read yet"; exit 1; }

python3 -m campaign.analyze     --results "$RES" --out "$OUT" || exit 1
python3 -m campaign.sensitivity --results "$RES" --out "$OUT" 2>/dev/null

echo
echo "[extract] tables (CSV + tables.tex) and figures are in $OUT"
ls "$OUT"/*.csv 2>/dev/null | sed 's/^/   /'
echo "[extract] read $OUT/summary.md first: one paragraph per research question"
