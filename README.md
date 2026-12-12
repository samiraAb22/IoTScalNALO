# IoTScal-NALO — implementation

Implementation of *IoTScal-NALO: Collaborative and Adaptive Load Orchestration within Multi-oneM2M
Environments*. It runs the campaign reported in that paper, computes every number, table and figure
of its evaluation, and compares NALO against the two systems this work builds on,
**IoTScal-CoM** and **IoTScal-ALO**, ported from their own reference implementations.

```
nalo/              the system
  params.py        all the constants of Table "Parameters of NALO"
  scoring.py       Load Score Engine, Eq. (1); local need, Eq. (5); start/stop rules; smoothing
  neighbors.py     Neighbor Table, summaries, heartbeat, 3 missed summaries = down
  reservation.py   Reservation Manager (provider side) and grant book (holder side), leases
  placement.py     Placement Planner: candidates per class, cost kappa, class order, shedding
  strategies.py    the compared approaches, including IoTScal-CoM and IoTScal-ALO
  manager.py       Central ALO, and the Orchestration Manager of NALO-M
  lcm.py           Local Collaboration Manager: MAPE-K loop + HTTP interface
  cse.py           the CSE behind a domain: real ACME, or simulated
  acme_ctl.py      starting, stopping and cleaning a real ACME between runs
  injector.py      open-loop injectors, policy, Redirection Controller, gateway queue
  scenarios.py     S1 to S6
  run.py           one run: build, execute, log (all domains, or one per node)
  logs.py          the five logs of Table "Main fields of the logs"
campaign/
  plan.py          the plan file of a campaign (Table "Planned campaigns")
  controller.py    the campaign controller (figure "Steps of one run")
  metrics.py       every metric of Section "Metrics"
  stats.py         paired differences, 95% interval, paired t-test (Eq. 10)
  figures.py       the figures of RQ1 to RQ7
  analyze.py       step 6: tables, figures, summary
  sensitivity.py   the sensitivity and ablation studies
calibrate.py       capacity mu of a CSE (Section "Calibration of the Capacity")
nalo_run.py        one run from the command line
config/            the parameter file
slurm/             job array, multi-node campaign, and the one-node-per-domain testbed
tools/             cost of carrying the NALO messages through the oneM2M layer
```

## Which campaign produced the paper

One command rebuilds every table and figure of the evaluation from the raw logs:

```bash
python3 -m campaign.analyze --results results/final --out analysis/final
```

The chain is `plans/final.csv` -> `results/final` -> `analysis/final`. Of the plan files in
`plans/`, it is the only one the paper reports:

| | plan | runs | run duration | load levels | results |
|---|---|---|---|---|---|
| **the paper** | `plans/final.csv` | 960 | 60 s (S1, S2), 80 s (S3-S6) | 0.8, 1.3, 2.0 | `results/final` |
| full factorial design, not run | `plans/full.csv` | 2120 | 80 s, 120 s | 0.5, 0.8, 1.0, 1.3, 2.0 | - |
| pipeline check and sweeps | `plans/validation.csv` | 360 | 22 s, 34 s | 0.8, 1.3, 2.0 | `results/validation` |

In the campaign of the paper the `N` domains of a run share one node, and the CSE is replaced by a
model calibrated on the capacity measured with the ACME oneM2M CSE on the same nodes, 20 req/s. The paper
states this and its consequences in its Threats to Validity section: the response times are those of
the calibrated backend and are comparable between approaches rather than with the absolute values of
the earlier papers. The `acme` backend and the one-domain-per-node testbed are part of this
repository (`nalo/cse.py`, `nalo/acme_ctl.py`, `slurm/testbed.slurm`), so the same plan can be run
against live ACME CSEs on dedicated nodes.

An earlier run of the same three-level plan at the longer durations of `plans/overnight.csv` was kept
locally as a pilot. It is not reported in the paper and is not part of the data deposit.

## Quick start

```bash
pip install numpy scipy pandas matplotlib psutil requests

# one run
python3 nalo_run.py --approach nalo --scenario S1 --n 4 --level 1.3 \
                    --delay-ms 20 --seed 1 --duration 40 --out results/demo

# a small campaign that answers every research question
python3 -m campaign.plan --campaign quick --reps 3 --d-static 22 --d-dynamic 34 \
                         --out plans/quick.csv
python3 -m campaign.controller --plan plans/quick.csv --out results/quick --workers 3
python3 -m campaign.analyze   --results results/quick --out analysis/quick

# the full campaign of the paper
python3 -m campaign.plan --campaign full --reps 8 --out plans/full.csv
sbatch --nodes=4 slurm/testbed.slurm plans/full.csv results/full_acme
python3 -m campaign.analyze --results results/full_acme --out analysis/full
```

## The compared approaches

| name | what decides | load | distance | class deadline | reservation |
|---|---|---|---|---|---|
| `no_collab` | nothing; every request stays local and is lost if the CSE cannot answer | – | – | – | – |
| `iotscal_com` | Algorithm 1: detect, verify, redirect 25/50/75 %, else queue | gate only | – | – | – |
| `iotscal_alo` | load score, one destination, bounded by theta, least urgent refused | yes | – | – | – |
| `central_alo` | one orchestrator, the whole surplus to the lowest score | yes | – | – | – |
| `random`, `round_robin` | a neighbor picked blindly | – | – | – | – |
| `power_of_two` | the less loaded of two random neighbors | yes | – | – | – |
| `nalo_noresv` | the two cheapest candidates, sent without asking | yes | yes | yes | – |
| `nalo` | the two cheapest candidates, after Reserve/Grant | yes | yes | yes | yes |
| `nalo_m` | the same decision, taken once per island | yes | yes | yes | yes |

`iotscal_com` and `iotscal_alo` are not reconstructions from the text of the paper: the constants
come from the reference implementation (`vm1_sla_with_collaboration.py`), including the detection
limits of 4000 ms and 30 % losses, the capacity check CPU < 70 %, RAM < 80 %, response time <
3000 ms, the three redirection levels, and the gateway queue with its drain rate of 50 req/s, its
10 s limit and its 5000 places. With more than two CSEs, IoTScal-CoM uses the first neighbor that
passes the capacity check, since the algorithm ranks no destination.

## What each part of the paper maps to

| Paper | Code |
|---|---|
| Eq. (1) load score | `scoring.load_score` |
| Eq. (5) local need `r_i` | `scoring.local_need` + `NeedController` |
| Eq. (6) cost `kappa_ij = L_j + gamma' d_ij` | `placement.PlacementPlanner.candidates` |
| Eq. (7) deadline `R_j + d_ij <= SLA_c` | same, filter of the candidates |
| Eq. (8) `Q_c` | `metrics.run_metrics` → `sla_pct`, `sla_pct_<class>` |
| Eq. (9) Jain | `metrics.jain` |
| Eq. (10) confidence interval | `stats.mean_ci`, `stats.paired` |
| Reservation, proportional sharing | `reservation.ReservationManager.resolve` |
| Capacity safety / fair sharing / bounded blocking | `resolve`, `_drop_expired`, leases |
| States NORMAL / OFFLOAD / SHED / LOCAL | `strategies`, `scoring.NeedController` |
| Algorithm 1 of this paper, one control step | `lcm.LocalCollaborationManager.control_step` |
| Algorithm 1 of IoTScal-CoM | `strategies.IoTScalCom` + `injector.GatewayQueue` |
| Five messages | `messages.py`, HTTP endpoints of `lcm.py` |
| Three clocks (0.5 s, 1 s, lease) | the three loops of `lcm.py` |
| NALO-M, four shared parts | `manager.OrchestrationManager` |
| Fallback to NALO-D | `strategies.ExternalDecider` |
| Cost breakdown per part | `lcm._Timer` → `metrics._parts_share` |

The worked example of the paper is reproduced exactly: with the three neighbors of its table,
domain 1 asks CSE 3 for 8 req/s, CSE 4 for 6.4 and CSE 2 for 1.6; and when two senders ask the same
neighbor for 8 req/s with 12 free, each is granted 6.0.

## The two CSE backends

`cse.backend` in the parameter file, or `--backend`:

* **`acme`** — a real ACME oneM2M CSE, the backend of the paper. The resource tree is the one of
  the reference implementation, because that is the tree known to work on this ACME: one AE
  `TempSensor` created with `admin:admin`, then one container per traffic class, and the
  contentInstances posted with `Cmyself`.
* **`sim`** — the CSE simulated inside the process, so the whole campaign, the analysis and the
  figures can be produced and checked without a cluster. It is one service centre of capacity `mu`
  req/s with a gamma service time.

**The absolute numbers of the two backends are not comparable.** At rho = 1.3 the simulated CSE
still answers about 70 % of the requests before the 10 s timeout, where the ACME of the previous
work answered 0.9 %. Any comparison with the published figures of IoTScal-CoM and IoTScal-ALO must
be made on the `acme` backend. The simulated backend is for checking the pipeline and for the
relative ordering of the approaches, which is paired by seed and therefore sound.

## Capacity

```bash
python3 calibrate.py --backend acme --cse-url http://node01:7579/cse-in \
                     --from-rate 4 --to-rate 40 --step 2 --seconds 30
```

Three readings are reported: the knee of the SLA curve, used as `capacity_req_s` so that rho = 1
means saturation; the saturation of the throughput; and the much lower rate at which almost every
request is still inside its deadline. The previous campaigns of this project measured 18 to 21
req/s on the cluster nodes.

## Running on the cluster

The testbed of the paper puts one node per domain: one ACME CSE, the injectors of that domain, and
its Local Collaboration Manager, with the managers talking over the cluster network.

```bash
# 1) the code and an environment, once
python3 -m venv ~/venv-nalo && source ~/venv-nalo/bin/activate
pip install numpy scipy pandas matplotlib psutil requests

# 2) check ACME by hand on one node before anything else
python3 -m nalo.acme_ctl entry --acme-dir ~/ACME-oneM2M-CSE     # which entry point
python3 -m nalo.acme_ctl probe --cse-url http://node01:7579/cse-in

# 3) measure the capacity on a cluster node, not on a laptop
python3 calibrate.py --backend acme --cse-url http://node01:7579/cse-in

# 4) one run against the real CSEs, before any campaign
python3 nalo_run.py --backend acme --n 2 \
        --cse-urls http://node01:7579/cse-in,http://node02:7579/cse-mn1 \
        --approach nalo --level 1.3 --duration 80 --out results/smoke
#    then check that results/smoke/requests.csv is not full of http_4xx

# 5) the campaign, split so that each part asks for the nodes its runs need
python3 -m campaign.plan --campaign full --reps 8 --out plans/full.csv
python3 -m campaign.split_plan --plan plans/full.csv --out-dir plans/by_n \
        --results results/full_acme --shards 2
export ACME_DIR=~/ACME-oneM2M-CSE NALO_VENV=~/venv-nalo
bash plans/by_n/submit.sh          # rerun it to continue after a time limit

# 6) the tables and figures
python3 -m campaign.analyze     --results results/full_acme --out analysis/full
python3 -m campaign.sensitivity --results results/full_acme --out analysis/full
```

The full plan is 2120 runs, about 53 h if they were run one after the other. A run with N CSEs
holds N nodes for its whole duration, so `campaign/split_plan.py` splits the plan by N and writes a
`submit.sh` that asks for 2, 4 and 8 nodes separately; `--shards` then cuts each part into jobs that
run at the same time. A job skips every run that already has its `run.json`, so resubmitting the
same command continues after a time limit.

`slurm/testbed.slurm` starts one ACME per node with the entry point detected rather than guessed,
then runs each line of the plan as N processes started together, one per node, each hosting its own
domain with `--domains Dk --lcm-urls ...`. `slurm/acme_campaign.slurm` is the simpler variant where
the CSEs are distributed but the injectors and managers all run on the first node; it is lighter to
set up, and enough for the quality-of-service results, but not for the cost of the orchestration.
`slurm/campaign.slurm` is the job array for the simulated backend.

Between two runs every CSE is restarted with an empty database (`--acme-dir` on the controller, or
the testbed script), as the protocol requires.

For the cost metrics of RQ6, run with `--workers 1`: parallel runs share the machine and inflate
the measured times.

## Choices that the draft leaves open

1. **`rtt_max_ms = 1000`** in the score. IoTScal-CoM used a platform bound of 4000 ms, but with
   class deadlines of 100–300 ms the latency term then moves by 2 points while the response time
   triples, and the orchestrator starts offloading far too late. It is in the sensitivity table.
2. **Third term of Eq. (1)**: written as CPU in the equation and as utilization in the parameter
   table. `score.utilization_source` selects `cpu`, `rho`, or `max` of the two (the default).
3. **The demand `lambda_i^c` is smoothed** with the same factor alpha as the shares.
4. **Two reservation rounds per step**, resolved every 0.1 s, with the messages of one round sent in
   parallel, which keeps the control step at 0.5 s.
5. **Refusing least urgent first under a deadline constraint**: a strict class that finds no place
   takes the place of a looser class already placed on a destination fast enough for it, before
   anything is refused.
6. **`delay_profile`**: `uniform` is the testbed of the paper; `ring` places the domains on a ring so
   the delay grows with the distance, which makes the distance term of `kappa` visible. The
   campaigns use `ring`.
7. **Central ALO** sends the whole surplus of each overloaded CSE to the lowest-score CSE without
   capping it at theta. This is the naive extension of the two-CSE orchestrator and is what RQ3 is
   meant to expose; `iotscal_alo`, which does cap it, is the faithful baseline.
8. **IoTScal-CoM with more than two CSEs** uses the first neighbor that passes the capacity check,
   because Algorithm 1 ranks no destination.

## Reproducibility

A run is fully determined by its line in the plan file: scenario, N, load level, delay, approach and
seed. The seeds drive the injectors and the random approaches, the runs of a campaign are written in
a random order, every run is a separate process, every CSE is emptied between runs, and the analysis
reads nothing but the logs. The campaign ran under Python 3.13.9, and the exact package
versions of its environment are pinned in `requirements.txt`. The capacity of 20 req/s on which it is
calibrated was measured on version 2025.11 of the ACME oneM2M CSE. Keep `plans/` and
`config/nalo_params.json` beside the results, and any table or figure can be produced again with one
command.

## Getting results overnight

The full plan is 53 h of machine time. A shorter campaign keeps the eight repetitions of the paper
and every research question, and trims the load levels from five to three; it is 960 runs, about
25 h of machine time, which the splitter turns into parts short enough to finish in one night.

```bash
export ACME_DIR=~/ACME-oneM2M-CSE NALO_VENV=~/venv-nalo

bash tonight.sh node01 node02        # the checks; stops at the first failure
bash plans/overnight_by_n/submit.sh  # 12 jobs: 3 sizes of N, 4 shards each

# the next morning, whatever has finished
bash extract_results.sh results/acme_overnight analysis/overnight
```

If ACME will not come up, the same plan runs on the simulated backend on ordinary nodes and is
finished in two to three hours:

```bash
sbatch --array=0-7 slurm/campaign.slurm plans/overnight.csv results/sim_overnight
bash extract_results.sh results/sim_overnight analysis/overnight_sim
```

`extract_results.sh` can be run while the campaign is still going: a run without its `run.json` is
simply ignored, so a partial campaign still gives complete tables for the parts that finished.

## Validation campaign included

`analysis/validation/` holds a campaign of 360 runs (3 repetitions, 22 s runs for S1/S2 and 34 s for
S3–S6, calibrated CSE backend, 3 parallel workers) run to check the whole pipeline end to end. It is
not the campaign of the paper, whose numbers come from `results/final`. It is also where the
sensitivity and ablation sweeps of `analysis/validation/sensitivity.csv` were run: at three
repetitions their confidence intervals are too wide to conclude from, and the paper reports them as
such. The main readings:

* **against the two systems this work builds on**, scenario S1, SLA share of the system, paired by
  repetition: NALO is +14.1 points over IoTScal-CoM at N=2 (p=0.006), +10.6 at N=4 (p=0.005) and
  +6.4 at N=8 (p=0.008); against IoTScal-ALO the gain is +3.1, +2.8 and +1.1 points and is not
  significant at three repetitions;
* **IoTScal-CoM falls below no collaboration** at high load, because its detector fires at 4000 ms
  while the class deadlines are 100 to 300 ms;
* **the reservation prevents the herd effect**: with several hotspots, the peak utilization of a
  helping CSE is 2.52 with central ALO, 1.84 with IoTScal-ALO, 1.76 without reservation, 1.66 with
  power of two, and 1.08 with NALO, and the helper keeps 31.6 points more of its own traffic inside
  its SLA (p=0.014);
* **the overloaded CSE gains** 31.5 points at N=2, 51.9 at N=4 and 43.7 at N=8 over no
  collaboration (all p<0.03);
* **e-health is protected under delay**: 6 to 9 points more than central ALO at every added delay,
  all significant;
* **NALO-M** removes 21 ms of decision time and 5.5 messages per second from each domain at N=4,
  with no loss of SLA share.

Reproduce with:

```bash
python3 -m campaign.plan --campaign quick --reps 3 --d-static 22 --d-dynamic 34 \
                         --out plans/validation.csv
python3 -m campaign.controller --plan plans/validation.csv --out results/validation --workers 3
python3 -m campaign.analyze     --results results/validation --out analysis/validation
python3 -m campaign.sensitivity --results results/validation --out analysis/validation
```

## Data availability

The code, the plan files, the parameter file and the computed tables, figures and summaries are in
this repository. The raw logs of the campaign of the paper -- one line per request, one line per
control step, 530 MB over about 5800 files -- are archived on Zenodo with a DOI:

The deposit is published together with the article, and its DOI is recorded here and in the paper.

Build the archive from a working copy that still has `results/`:

```bash
bash make_data_archive.sh
```

It writes one `.tar.gz` and a `SHA256SUMS` file, which is what the Zenodo record should contain.

Two limits of the deposit, stated here rather than left to be discovered. The 960 runs of
`results/final` are complete, so every table and figure of the paper can be recomputed from them.
The raw logs of the 360-run pipeline check were cleaned after the tables were computed, so only part
of `results/validation` remains and `analysis/validation/` is kept as a computed output rather than
something the deposit lets you reproduce; the same holds for the sensitivity and ablation sweeps in
`analysis/validation/sensitivity.csv`, whose runs are planned by `plans/sensitivity.csv` and can be
run again from it.

## License

MIT, see [LICENSE](LICENSE). The ACME oneM2M CSE used by the `acme` backend is a separate project by
Andreas Kraft, under the BSD 3-Clause license, and is not redistributed here.

## Citing

See [CITATION.cff](CITATION.cff) for the software and the paper.
