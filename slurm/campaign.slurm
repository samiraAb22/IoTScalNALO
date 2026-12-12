#!/bin/bash
# IoTScal-NALO - one campaign as a SLURM job array.
# Each array task takes one shard of the plan file, so the runs of a campaign
# are spread over the nodes while keeping one run per process.
#
#   sbatch --array=0-15 slurm/campaign.slurm plans/full.csv results/full
#
#SBATCH --job-name=nalo
#SBATCH --output=logs/nalo_%A_%a.log
#SBATCH --time=12:00:00
#SBATCH --mem=8G
#SBATCH --cpus-per-task=4
#SBATCH --ntasks=1

PLAN="${1:-plans/full.csv}"
OUT="${2:-results/full}"
SHARDS="${SLURM_ARRAY_TASK_COUNT:-1}"
SHARD="${SLURM_ARRAY_TASK_ID:-0}"

module load python/3.11.7 2>/dev/null

cd "${SLURM_SUBMIT_DIR:-$PWD}"
mkdir -p logs "$OUT"

echo "shard ${SHARD}/${SHARDS} on $(hostname)"
python3 -m campaign.controller \
        --plan "$PLAN" --out "$OUT" \
        --shard "$SHARD" --shards "$SHARDS" \
        --resume
echo "shard ${SHARD} done"
