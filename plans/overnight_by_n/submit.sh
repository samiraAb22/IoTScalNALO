#!/bin/bash
# Submit every part of the campaign. Each part asks for exactly the
# nodes its runs need. Rerun this script to continue after a time limit:
# a run that already has its run.json is skipped.
set -u

sbatch --nodes=2 --time=24:00:00 slurm/testbed.slurm plans/overnight_by_n/overnight_N2.csv results/acme_overnight 0 4
sbatch --nodes=2 --time=24:00:00 slurm/testbed.slurm plans/overnight_by_n/overnight_N2.csv results/acme_overnight 1 4
sbatch --nodes=2 --time=24:00:00 slurm/testbed.slurm plans/overnight_by_n/overnight_N2.csv results/acme_overnight 2 4
sbatch --nodes=2 --time=24:00:00 slurm/testbed.slurm plans/overnight_by_n/overnight_N2.csv results/acme_overnight 3 4
sbatch --nodes=4 --time=24:00:00 slurm/testbed.slurm plans/overnight_by_n/overnight_N4.csv results/acme_overnight 0 4
sbatch --nodes=4 --time=24:00:00 slurm/testbed.slurm plans/overnight_by_n/overnight_N4.csv results/acme_overnight 1 4
sbatch --nodes=4 --time=24:00:00 slurm/testbed.slurm plans/overnight_by_n/overnight_N4.csv results/acme_overnight 2 4
sbatch --nodes=4 --time=24:00:00 slurm/testbed.slurm plans/overnight_by_n/overnight_N4.csv results/acme_overnight 3 4
sbatch --nodes=8 --time=24:00:00 slurm/testbed.slurm plans/overnight_by_n/overnight_N8.csv results/acme_overnight 0 4
sbatch --nodes=8 --time=24:00:00 slurm/testbed.slurm plans/overnight_by_n/overnight_N8.csv results/acme_overnight 1 4
sbatch --nodes=8 --time=24:00:00 slurm/testbed.slurm plans/overnight_by_n/overnight_N8.csv results/acme_overnight 2 4
sbatch --nodes=8 --time=24:00:00 slurm/testbed.slurm plans/overnight_by_n/overnight_N8.csv results/acme_overnight 3 4
