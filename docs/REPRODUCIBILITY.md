# Reproducibility

Three kinds of result need different standards of reproduction.

| Artefact | Standard | How it is checked |
|---|---|---|
| Synthetic data, trained models, golden traces, forecasting metrics | **bit-for-bit** | `python scripts/verify_repro.py` |
| Statistical analysis and tables from the raw benchmark runs | **bit-for-bit** (fixed bootstrap seeds) | `python scripts/verify_repro.py --skip-train` |
| Benchmark timings | **statistical**: same conclusions, ratios within tolerance (timings depend on hardware) | `bench/check_reproduction.py` |

## 1. Environment

| Component | Pinned by |
|---|---|
| Rust 1.96.0 | `rust/rust-toolchain.toml`, `rust/Cargo.lock`, `rust/burn/Cargo.lock` |
| Python 3.12 packages | `requirements.lock.txt` (exact versions of the environment used), `requirements.txt` (minimum versions) |
| Node 22 packages | `dashboard/.nvmrc`, `dashboard/package-lock.json` |
| Java 21, Maven 3.9.9, Vert.x 4.5.10, Jackson 2.17.2, plugin versions | `java_service/pom.xml` |
| Random seeds | generator 2026 (`ml/synth.py`), models 7 (`ml/train.py`), load generator `1000 + replicate`, bootstrap seeds in `bench/analyze.py` |
| Machine and software versions of the campaign | `results/raw/env.json` |
| Offered loads | `results/raw/plan.json` (and the frozen `plan.initial.json`) |
| Every input and output | `results/MANIFEST.sha256` (SHA-256 of 126 files) |

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.lock.txt
python scripts/make_manifest.py --check    # the working tree matches the manifest
```

## 2. Deterministic parts

```bash
python scripts/verify_repro.py
```

1. regenerates the synthetic fleet from its seed and compares the SHA-256 of all four CSV files;
2. retrains the four classifiers and three regressors from scratch and requires identical metrics (tolerance 1e-6) and **identical** `export.json`, `xgb_clf.json`, `xgb_rul.json` and golden trace;
3. re-runs `bench/analyze.py` on a copy of `results/raw` and requires the same `summary.csv`, `comparisons.csv` and `runs.csv`;
4. checks the manifest.

Result on the development machine (Python 3.12, XGBoost 3.5.0): all checks pass, including byte-identical model files. A different XGBoost or scikit-learn
version may change tree construction; in that case step 2 reports the difference and the metrics tolerance shows how large it is.

## 3. The benchmark campaign

```bash
make build java                         # Rust and Java binaries
make conformance                        # the three services must compute the same function
RAC_RESULTS_DIR=/tmp/repro python bench/run_experiments.py --stage all --reps 5   # about 1.5 h, machine idle and awake
RAC_RESULTS_DIR=/tmp/repro python bench/analyze.py
python bench/check_reproduction.py --candidate /tmp/repro/summary/comparisons.csv
```

`RAC_RESULTS_DIR` keeps a reproduction apart from the stored results. The check compares **ratios between services** (baseline median ÷ Rust median) for
capacity, memory, steady and burst tail latency and recovery. A ratio reproduces when it is on the same side of 1 and within a factor of 1.5 of the stored one, or inside the stored bootstrap
interval. Absolute values are not compared because they depend on the CPU, its frequency governor and thermal state.

To keep a run comparable:

* use the same vCPU sets (`bench/harness.py`: server on logical CPUs `0` or `0,4,1,5`, load generator on `2,3,6,7`; adjust to the topology of your machine so that the 4-vCPU set is two physical cores and their SMT siblings);
* keep the machine idle and prevent suspend (`systemd-inhibit --what=sleep:idle ...`); a nine-hour suspend invalidated one run in the original campaign;
* record `governor`, kernel and versions (written automatically to `env.json`).

### Reproduction on the development machine

A shorter campaign (two runs per group, 16 s windows) was run in a separate directory and compared with the stored results: see the table at the end of this file.

Command used (candidate results in a separate directory, two runs per group, 16 s measured windows, offered loads re-derived from that campaign's own capacity test):

```bash
RAC_RESULTS_DIR=/tmp/repro python bench/run_experiments.py --stage all --reps 2 --duration 16 --warmup 5
RAC_RESULTS_DIR=/tmp/repro python bench/analyze.py
python bench/check_reproduction.py --candidate /tmp/repro/summary/comparisons.csv
```

**27 of 30 key ratios reproduced.** All capacity and memory ratios (16 of 16) reproduced, as did the steady and burst tail-latency ratios against Python at 4 vCPU. The three that did not:

| Comparison | Stored ratio | New ratio | Reading |
|---|---|---|---|
| Burst p99, Java ÷ Rust, 4 vCPU | 1.06 | 1.82 | Same direction (Java's tail is above Rust's). Java's burst tail varied between runs (stored interval 1.02–1.07 from five runs; two runs here). |
| Fault longest outage, Java ÷ Rust, 4 vCPU | 84.6 | 133.3 | Same direction. The Rust interruption is about 10 ms, so the ratio is sensitive to a few milliseconds. |
| Steady p99, Python ÷ Rust, 1 vCPU | 1.88 | 4.65 | Same direction (Python higher). With two runs, one slow Python run moves the median; the 4 vCPU ratio reproduced (1.94 against 2.21). |

No qualitative conclusion changed: the ordering of the services was the same on every metric. The candidate campaign used two runs per group, so it is a weaker sample than the stored five; with five or more runs the tolerance check is the appropriate test.

## 4. Real data (NASA C-MAPSS)

The NASA files are not redistributed here. To reproduce the C-MAPSS results, download the zip from NASA and check it against the checksum recorded in `docs/RESULTS.md` §10 (`sha256sum CMAPSSData.zip`), then:

```bash
make cmapss SRC=~/Downloads/CMAPSSData.zip
python scripts/make_manifest.py --check     # runs/cmapss_fd001/models and results/ml_metrics.json must match
```

The split of the training engines into training and validation uses a fixed seed (`ml/real_data.py`), so the converted data and the trained models are deterministic given the same package versions.

## 5. Other real datasets

Results on the real benchmarks must be added as new, separately labelled result sets (`runs/<dataset>/`), never over the synthetic ones. `docs/DATASETS.md` lists the adapter commands.

## 6. Supplementary experiments

```bash
# since the second revision exact-floats is a default feature of rac-server; the fast parser of the first campaign is
#   cargo build --release -p rac-server --no-default-features --features mqtt --target-dir ~/.cache/rac-target-fast
scripts/extra_experiments.sh        # parse cost, services with the C-MAPSS model, overload ramp (about 70 min; machine idle)
python bench/analyze_extra.py       # results/summary/extra*.csv|json, results/figures/overload.png, paper/tables/{parse,cmapss_service,overload}.tex
```

`bench/harness.py` accepts `RAC_MODEL_DIR`, `RAC_DATA_CSV`, `RAC_JAVA_EXTRA`, `RAC_RUST_SERVER` and `RAC_MAX_BUSY` (wait until the machine is that idle before each run); defaults reproduce the main campaign. Quiet-machine readings are stored as `cpu_busy_before` in every run file.

`scripts/rerun_exact.sh` repeats the complete 4 vCPU campaign with the exact-float Rust build into `results/campaign_exact/` (about 1 hour); analyse with `RAC_RESULTS_DIR=$PWD/results/campaign_exact python bench/analyze.py`.

## 7. Headline campaign and revision experiments (second revision)

Build and check everything first (Rust builds with correctly rounded number parsing by default; Java: `~/.cache/maven/apache-maven-3.9.9/bin/mvn -q -o -Dmaven.repo.local=$HOME/.cache/m2 -DskipTests package` or `make java`):

```bash
python ml/train_mlp_serving.py --data data/synthetic --out .    # second model family: models_mlp/export.json, data/golden_mlp/ (about 5 min, multi-threaded)
scripts/conformance.sh                                        # 4 services x 3 models (XGBoost synthetic, XGBoost C-MAPSS, dense networks) must all PASS
```

`scripts/campaign_v2.sh` runs the headline campaign (about 3.5 hours): four services (Rust, Python, Python tuned, Java), capacity at 1, 2 and 4 vCPU, steady and burst at 1 and 4 vCPU, the fault test at 4 vCPU, five runs per cell, then capacity, steady and burst with the dense networks at 4 vCPU. Results go to `results/campaign_v2/` and `results/mlp_service/`. `scripts/start_after.sh 01:00 scripts/campaign_v2.sh` starts it at a given time.

What the harness adds (all optional, enabled by environment variables, recorded in every run file):

| variable | effect |
|---|---|
| `RAC_CALIBRATE=1` | fixed-work CPU probe (`bench/tools/calib.rs`, compiled to `~/.cache/rac-calib`) before every run, package temperature, throttle counters, and the clock of the server's CPUs at 4 Hz during the run (`clock_khz`) |
| `RAC_PROBE_GATE=0.8` | wait until the probe reaches 80 % of the recent 90th percentile before starting a run |
| `RAC_WAIT_IDLE_S=90` | start a run only after the user has not touched keyboard or mouse for 90 s (GNOME idle monitor); a run during which input occurred is repeated up to three times and flagged `user_touched` |
| `RAC_MAX_BUSY`, `RAC_QUIET_TIMEOUT_S` | wait until less than this fraction of CPU time is busy (up to the timeout) |
| `RAC_MAX_TEMP_C=88` | no run starts while the package is hotter than this |
| `RAC_SERVICES`, `RAC_VCPUS`, `RAC_VCPUS_OPEN` | services and CPU budgets (2 vCPU = cpus 0,1: two physical cores without SMT siblings) |

Host-variation experiments: `bench/run_drift.py` (two series of Rust capacity runs with probe), `bench/run_profile_test.py` (balanced against performance power profile; needs `powerprofilesctl`), analysis `bench/analyze_drift.py` -> `results/drift*/analysis.json` and `paper/figures/drift.png`.

Analysis of the headline campaign: `RAC_RESULTS_DIR=$PWD/results/campaign_v2 python bench/analyze.py`, and the same for `results/mlp_service`; then `python paper/make_paper_assets.py`.
