#!/bin/bash
# IoTScal-NALO - build the data deposit that goes to Zenodo.
#
# Run it from a working copy that still has results/ (this repository does not
# carry it: see Data availability in the README). It writes one archive plus a
# checksum manifest, which is what the Zenodo record should contain.
#
#   bash make_data_archive.sh [output directory]

set -eu
OUT="${1:-dist}"
STAMP="$(date +%Y%m%d)"
NAME="iotscal-nalo-data-${STAMP}"

for d in results/final analysis/final plans config; do
  [ -e "$d" ] || { echo "missing: $d  (run this from a copy that has the raw logs)"; exit 1; }
done

mkdir -p "$OUT/$NAME"
cp -r results/final            "$OUT/$NAME/results_final"
cp -r analysis/final           "$OUT/$NAME/analysis_final"
[ -d results/validation ]  && cp -r results/validation  "$OUT/$NAME/results_validation"
[ -d analysis/validation ] && cp -r analysis/validation "$OUT/$NAME/analysis_validation"
cp -r plans config             "$OUT/$NAME/"

cat > "$OUT/$NAME/README.txt" <<'TXT'
IoTScal-NALO - raw campaign data
================================

results_final/        the 960 runs reported in the paper: one directory per run,
                      with the request log, the control-step log, the message
                      log, the CSE state log and run.json
analysis_final/       the tables, figures and summary computed from them
results_validation/   what remains of the 360-run pipeline check; most of its run
                      directories were cleaned after its tables were computed
analysis_validation/  its tables, figures, summary and sensitivity.csv
plans/                the plan files; plans/final.csv is the campaign of the paper
config/               the parameter file used by every run

Backend: the N domains of a run share one node, with the CSE replaced by a model
calibrated on the capacity measured with the ACME oneM2M CSE on the same nodes
(20 req/s). Runs last 60 s for S1 and S2 and 80 s for S3 to S6. Load levels are
0.8, 1.3 and 2.0 times the capacity. Eight repetitions per configuration, the
same eight seeds for every approach.

Rebuild every table and figure of the paper from these logs with the code at
https://github.com/samiraAb22/IoTScalNALO:

    python3 -m campaign.analyze --results results_final --out analysis_final

Checksums of the archive are in SHA256SUMS.
TXT

cd "$OUT"
tar -czf "${NAME}.tar.gz" "$NAME"
sha256sum "${NAME}.tar.gz" > SHA256SUMS
rm -rf "$NAME"
echo "wrote $OUT/${NAME}.tar.gz  ($(du -h "${NAME}.tar.gz" | cut -f1))"
echo "wrote $OUT/SHA256SUMS"
echo
echo "Upload both to Zenodo, then put the DOI in the README and in the"
echo "Data Availability Statement of the paper."
