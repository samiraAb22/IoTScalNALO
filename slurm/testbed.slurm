#!/bin/bash
# IoTScal-NALO - the testbed of the paper: one node per domain.
#
# On each node: one ACME oneM2M CSE, the traffic injectors of that domain, and
# its Local Collaboration Manager. The managers talk to each other over the
# cluster network, and the network delay of a pair is added on top by the
# Redirection Controller.
#
#   sbatch --nodes=4 slurm/testbed.slurm plans/full.csv results/full_acme
#   sbatch --nodes=8 slurm/testbed.slurm plans/full.csv results/full_acme 0 4
#
# The last two arguments are a shard and a number of shards: with them the same
# plan can be split over several jobs that run at the same time on different
# groups of nodes. A job skips the runs already finished, so resubmitting the
# same command continues where the previous job stopped when its time ran out.
#
# ACME_DIR must point at the Eclipse ACME install (default ~/ACME-oneM2M-CSE).
# NALO_VENV, if set, is activated on every node.
#
#SBATCH --job-name=nalo_testbed
#SBATCH --output=logs/testbed_%j.log
#SBATCH --time=24:00:00
#SBATCH --mem=8G
#SBATCH --cpus-per-task=4
#SBATCH --nodes=4
#SBATCH --ntasks-per-node=1

set -u
PLAN="${1:-plans/full.csv}"
OUT="${2:-results/testbed}"
SHARD="${3:-0}"
SHARDS="${4:-1}"
ACME_DIR="${ACME_DIR:-$HOME/ACME-oneM2M-CSE}"
CSE_PORT="${NALO_CSE_PORT:-7579}"
LCM_PORT="${NALO_LCM_PORT:-8100}"

module load python/3.11.7 2>/dev/null
[ -n "${NALO_VENV:-}" ] && source "$NALO_VENV/bin/activate"

ROOT="${SLURM_SUBMIT_DIR:-$PWD}"
[ -f "$ROOT/nalo_run.py" ] || ROOT="$(dirname "$ROOT")"
if [ ! -f "$ROOT/nalo_run.py" ]; then
    echo "cannot find the project root; submit from the IoTScalNALO directory"
    exit 1
fi
cd "$ROOT"
mkdir -p logs "$OUT" acme_conf

NODES=($(scontrol show hostnames "$SLURM_JOB_NODELIST"))
N=${#NODES[@]}
echo "[testbed] $N nodes: ${NODES[*]}"

# --- 1) one ACME CSE per node -------------------------------------------------
# The entry point changed across ACME versions, so it is detected, never guessed.
# ACME_DIRS lists one install per node ("dir1,dir2,..."), which is how the
# previous projects are laid out (System_1/acme_onem2m, System_2/acme_onem2m, ...).
# Without it every node uses ACME_DIR, with its own data directory.
IFS=',' read -r -a ACME_DIRS_ARR <<< "${ACME_DIRS:-}"
acme_dir_for() {   # $1 = index of the node, 0 based
    local k="$1"
    if [ "${#ACME_DIRS_ARR[@]}" -gt "$k" ] && [ -n "${ACME_DIRS_ARR[$k]}" ]; then
        echo "${ACME_DIRS_ARR[$k]}"
    else
        echo "$ACME_DIR"
    fi
}

ENTRY=$(python3 -m nalo.acme_ctl entry --acme-dir "$(acme_dir_for 0)")
echo "[testbed] ACME entry point: python3 $ENTRY"

CSE_URLS=""; LCM_URLS=""
for i in "${!NODES[@]}"; do
    node="${NODES[$i]}"
    if [ "$i" -eq 0 ]; then TYPE=IN; NAME=cse-in; else TYPE=MN; NAME="cse-mn$i"; fi
    cat > "acme_conf/acme_${NAME}.ini" <<EOF
[basic.config]
cseType=${TYPE}
cseID=id-${NAME}
cseName=${NAME}
adminID=CAdmin
networkInterface=0.0.0.0
cseHost=${node}
httpPort=${CSE_PORT}
dataDirectory=\${baseDirectory}/data_${NAME}
databaseType=memory
logLevel=warning
EOF
    DIR="$(acme_dir_for $i)"
    srun --nodes=1 --ntasks=1 --nodelist="$node" --exclusive=user \
         bash -c "cd '$DIR' && python3 $ENTRY --headless --db-reset \
                  --config '$PWD/acme_conf/acme_${NAME}.ini'" \
         > "logs/acme_${NAME}.log" 2>&1 &
    CSE_URLS="${CSE_URLS}${CSE_URLS:+,}http://${node}:${CSE_PORT}/${NAME}"
    LCM_URLS="${LCM_URLS}${LCM_URLS:+,}D$((i + 1))=http://${node}:${LCM_PORT}"
    [ "$i" -eq 0 ] && sleep 10 || sleep 2
done
sleep 15
echo "[testbed] CSE: $CSE_URLS"
echo "[testbed] LCM: $LCM_URLS"
for u in ${CSE_URLS//,/ }; do
    python3 -m nalo.acme_ctl probe --cse-url "$u" | sed "s|^|[testbed] $u : |"
done

# --- 2) the campaign, run by run, every node taking its own domain ------------
# Each line of the plan becomes N processes started together, one per node.
python3 - "$PLAN" "$OUT" "$CSE_URLS" "$LCM_URLS" "$LCM_PORT" "${NODES[@]}" <<'PY'
import csv, os, subprocess, sys, time
plan, out, cse_urls, lcm_urls, lcm_port = sys.argv[1:6]
shard, shards = int(sys.argv[6]), max(1, int(sys.argv[7]))
nodes = sys.argv[8:]
rows = list(csv.DictReader(open(plan)))
if shards > 1:
    rows = [r for i, r in enumerate(rows) if i % shards == shard]
    print(f"[testbed] shard {shard}/{shards}: {len(rows)} runs")
root = os.getcwd()
done = failed = 0
for k, row in enumerate(rows, 1):
    n = int(row["n"])
    if n > len(nodes):
        print(f"[{k}/{len(rows)}] skip {row['run_id']}: needs {n} nodes, {len(nodes)} reserved")
        continue
    out_dir = os.path.join(out, row["campaign"], row["run_id"])
    if os.path.exists(os.path.join(out_dir, "run.json")):
        continue
    urls = ",".join(cse_urls.split(",")[:n])
    procs = []
    for i in range(n):
        cmd = ["srun", "--nodes=1", "--ntasks=1", "--nodelist", nodes[i], "--exclusive=user",
               sys.executable, os.path.join(root, "nalo_run.py"),
               "--backend", "acme", "--cse-urls", urls,
               "--domains", f"D{i+1}", "--lcm-urls", lcm_urls, "--base-port", lcm_port,
               "--approach", row["approach"], "--scenario", row["scenario"],
               "--n", str(n), "--level", row["level"], "--delay-ms", row["delay_ms"],
               "--delay-profile", row.get("delay_profile", "ring"),
               "--seed", row["seed"], "--duration", row["duration_s"],
               "--island-size", row.get("island_size", "4"),
               "--hotspots", row.get("hotspots", "2"),
               "--out", out_dir if i == 0 else f"{out_dir}__D{i+1}"]
        if row.get("overrides"):
            cmd += ["--overrides", row["overrides"]]
        procs.append(subprocess.Popen(cmd, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.STDOUT))
    rc = [p.wait(timeout=float(row["duration_s"]) + 180) for p in procs]
    ok = all(c == 0 for c in rc)
    done += ok; failed += (not ok)
    print(f"[{k}/{len(rows)}] {'ok ' if ok else 'ERR'} {row['run_id']}", flush=True)
    time.sleep(3)
print(f"[testbed] {done} runs ok, {failed} failed")
PY

# --- 3) stop everything -------------------------------------------------------
kill $(jobs -p) 2>/dev/null
echo "[testbed] finished"
