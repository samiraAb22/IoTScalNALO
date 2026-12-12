#!/bin/bash
# IoTScal-NALO - all the checks before the campaign, in one batch job.
#
# It reserves two nodes, starts one ACME CSE on each, runs the checks of
# tonight.sh, measures the capacity, and stops everything. Nothing to do by
# hand: read the log when the job is over.
#
#   export ACME_DIR=~/ACME-oneM2M-CSE NALO_VENV=~/venv-nalo
#   sbatch slurm/check.slurm
#   tail -f logs/check_<jobid>.log
#
#SBATCH --job-name=nalo_check
#SBATCH --output=logs/check_%j.log
#SBATCH --time=00:40:00
#SBATCH --mem=8G
#SBATCH --cpus-per-task=4
#SBATCH --nodes=2
#SBATCH --ntasks-per-node=1

set -u
ACME_DIR="${ACME_DIR:-$HOME/ACME-oneM2M-CSE}"
CSE_PORT="${NALO_CSE_PORT:-7579}"

module load python/3.11.7 2>/dev/null
[ -n "${NALO_VENV:-}" ] && source "$NALO_VENV/bin/activate"

ROOT="${SLURM_SUBMIT_DIR:-$PWD}"
# sbatch may have been run from slurm/ : find the project root either way
[ -f "$ROOT/tonight.sh" ] || ROOT="$(dirname "$ROOT")"
if [ ! -f "$ROOT/tonight.sh" ]; then
    echo "cannot find the project root (tonight.sh not found); submit from the"
    echo "IoTScalNALO directory: sbatch slurm/check.slurm"
    exit 1
fi
cd "$ROOT"
echo "== project root: $ROOT"
mkdir -p logs acme_conf

NODES=($(scontrol show hostnames "$SLURM_JOB_NODELIST"))
A="${NODES[0]}"; B="${NODES[1]}"
echo "== nodes: $A and $B"
echo "== ACME_DIR: $ACME_DIR"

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

ENTRY=$(python3 -m nalo.acme_ctl entry --acme-dir "$(acme_dir_for 0)") || exit 1
echo "== ACME entry point: python3 $ENTRY"

# --- one CSE per node ---------------------------------------------------------
i=0
for node in "$A" "$B"; do
    if [ "$i" -eq 0 ]; then TYPE=IN; NAME=cse-in; else TYPE=MN; NAME=cse-mn1; fi
    cat > "acme_conf/check_${NAME}.ini" <<EOF
[basic.config]
cseType=${TYPE}
cseID=id-${NAME}
cseName=${NAME}
adminID=CAdmin
networkInterface=0.0.0.0
cseHost=${node}
httpPort=${CSE_PORT}
dataDirectory=\${baseDirectory}/data_check_${NAME}
databaseType=memory
logLevel=warning
EOF
    DIR="$(acme_dir_for $i)"
    srun --nodes=1 --ntasks=1 --nodelist="$node" --exclusive=user \
         bash -c "cd '$DIR' && python3 $ENTRY --headless --db-reset \
                  --config '$PWD/acme_conf/check_${NAME}.ini'" \
         > "logs/check_acme_${NAME}.log" 2>&1 &
    echo "== ACME ${NAME} starting on ${node} from ${DIR}"
    i=$((i + 1))
    sleep 8
done
sleep 20

# --- the checks ---------------------------------------------------------------
echo
if bash tonight.sh "$A" "$B"; then
    echo
    echo "== capacity of one CSE (this takes a few minutes)"
    python3 calibrate.py --backend acme --cse-url "http://$A:${CSE_PORT}/cse-in" \
            --from-rate 4 --to-rate 40 --step 4 --seconds 20 \
            --out results/calibration || true
    echo
    echo "=============================================================="
    echo " ALL CHECKS PASSED."
    echo " 1. put the capacity above into cse.capacity_req_s"
    echo "    of config/nalo_params.json"
    echo " 2. then submit the campaign:"
    echo "       bash plans/overnight_by_n/submit.sh"
    echo "=============================================================="
else
    echo
    echo "=============================================================="
    echo " A CHECK FAILED. Read the message above, and"
    echo " logs/check_acme_cse-in.log / logs/check_acme_cse-mn1.log."
    echo " Do not submit the campaign yet."
    echo "=============================================================="
fi

kill $(jobs -p) 2>/dev/null
echo "== done"
