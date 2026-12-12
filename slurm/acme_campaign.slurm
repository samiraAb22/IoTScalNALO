#!/bin/bash
# IoTScal-NALO - a campaign against real ACME CSEs, one CSE per node.
#
# A single batch job reserves the N nodes of a campaign at the same time, so that
# all domains of a run start together and use the same type of hardware.
#
#   sbatch --nodes=8 slurm/acme_campaign.slurm plans/full.csv results/full_acme
#
#SBATCH --job-name=nalo_acme
#SBATCH --output=logs/nalo_acme_%j.log
#SBATCH --time=24:00:00
#SBATCH --mem=8G
#SBATCH --cpus-per-task=4
#SBATCH --nodes=8
#SBATCH --ntasks-per-node=1

PLAN="${1:-plans/full.csv}"
OUT="${2:-results/full_acme}"
ACME_DIR="${ACME_DIR:-$HOME/ACME-oneM2M-CSE}"
PORT="${NALO_CSE_PORT:-7579}"

module load python/3.11.7 2>/dev/null
[ -n "${NALO_VENV:-}" ] && source "$NALO_VENV/bin/activate"
cd "${SLURM_SUBMIT_DIR:-$PWD}"
mkdir -p logs "$OUT" acme_conf

NODES=($(scontrol show hostnames "$SLURM_JOB_NODELIST"))
echo "nodes: ${NODES[*]}"
# the ACME entry point changed across versions: detect it instead of guessing
ENTRY=$(python3 -m nalo.acme_ctl entry --acme-dir "$ACME_DIR")
echo "ACME entry point: python3 $ENTRY"

# 1) one ACME CSE per node, the first one as IN-CSE and the others as MN-CSE
URLS=""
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
httpPort=${PORT}
dataDirectory=\${baseDirectory}/data_${NAME}
databaseType=memory
logLevel=warning
EOF
    srun --nodes=1 --ntasks=1 --nodelist="$node" \
         bash -c "cd '$ACME_DIR' && python3 $ENTRY --headless --db-reset --config '$PWD/acme_conf/acme_${NAME}.ini'" \
         > "logs/acme_${NAME}.log" 2>&1 &
    URLS="${URLS}${URLS:+,}http://${node}:${PORT}/${NAME}"
done
sleep 20
echo "CSE urls: $URLS"

# 2) the campaign; every run points its domains at these CSEs
# --acme-dir makes the controller restart every CSE with an empty database
# before each run, which is what the campaign protocol requires.
python3 -m campaign.controller --plan "$PLAN" --out "$OUT" --backend acme --resume \
        --cse-urls "$URLS" --acme-dir "$ACME_DIR" \
        --acme-configs "$(ls -d $PWD/acme_conf/acme_cse-in.ini $PWD/acme_conf/acme_cse-mn*.ini 2>/dev/null | paste -sd,)" \
        --params config/nalo_params.json

# 3) stop the CSEs
kill $(jobs -p) 2>/dev/null
echo "campaign finished"
