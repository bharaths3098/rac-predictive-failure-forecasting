# Predictive Failure Forecasting with a Rust-native Platform and a Svelte Console

Research prototype for the PhD project *Design and Evaluation of a Rust-Native SaaS Platform for Real-Time Predictive Failure
Forecasting of Industrial Equipment* (Bharath S, Alliance University; first RAC meeting, 14 October 2026).

The repository turns the proposal into something that runs and can be measured:

* a **fleet simulator** and four **forecasting baselines** with exported, verifiable models;
* a **Rust service** (Tokio, Actix Web) that ingests telemetry over HTTP or MQTT, windows it per asset, computes features and serves failure risk and
  remaining useful life, next to **equivalent Python and Java services**;
* an **open-loop load generator** and a **benchmark harness** that run the three services under identical conditions, with statistical analysis;
* a **Svelte operations console** (live fleet, benchmarks, models, architecture) and a Grafana/Prometheus/Cassandra/MQTT deployment;
* a **Burn** (Rust) neural model, a **queueing model** of burst traffic and complete documentation;
* **five full stacks** (Rust + Svelte, Python + React, Python + Angular, Java + React, Java + Angular) compared **live** in the console's *Stack Arena* and under controlled conditions;
* a **machine-learning framework comparison**: the same network trained with Burn, PyTorch, TensorFlow and algorithms written from scratch in NumPy and in Java.

**Live console (static, recorded replay and results):** https://bharaths3098.github.io/rac-predictive-failure-forecasting/

> **Data status.** The systems benchmark and the main model comparison use a *synthetic* run-to-failure fleet. The forecasting models were also trained and evaluated on the real NASA C-MAPSS FD001 data
> (FD003 as a shifted set), and the console can replay those engines in real time. See [docs/RESULTS.md](docs/RESULTS.md) §10, [docs/DATASETS.md](docs/DATASETS.md) and [docs/LIMITATIONS.md](docs/LIMITATIONS.md).

## Contents

```
ml/              synthetic fleet, window features, four baseline models, model export, golden traces, C-MAPSS adapter
rust/            workspace: rac-core (features, trees), rac-server (Actix + MQTT), rac-loadgen, rac-broker
rust/burn/       separate crate: Burn MLP trained and compared with the XGBoost trees
python_service/  aiohttp + NumPy + XGBoost reference service
java_service/    Vert.x + Jackson reference service (Maven)
bench/           harness, experiment runner, conformance check, statistical analysis
sim/             queueing model of the burst workload
stacks/          the five stacks: Svelte, React and Angular Live frontends, shared contract and metrics, measurement harness
ml_compare/      Burn / PyTorch / TensorFlow / NumPy / Java training comparison (protocol, trainers, evaluator)
dashboard/       Svelte 5 + Vite + d3 console (also builds as a static GitHub Pages site)
deploy/          Dockerfile, docker-compose, Prometheus, Grafana, Cassandra schema
docs/            architecture, methodology, results, reproducibility, datasets, limitations, demo script, slide-to-artefact map
presentation/    slide-ready figures and tables, slide outline, expected questions
results/         raw runs, summaries, figures, model metrics
```

## Quick start

Requirements: Python 3.12, Rust (stable), Node 22, a JRE 21 and Maven. Everything else is installed by `make setup`.

```bash
make setup                 # Python venv + dashboard dependencies
make train                 # synthetic fleet, four baselines, model export, golden traces
make build java dashboard  # Rust workspace, Java service, Svelte build
make test conformance      # unit tests; Rust, Python and Java must compute the same function
make demo                  # broker + service + simulator + dashboard on http://127.0.0.1:8780
make cmapss SRC=~/Downloads/CMAPSSData.zip   # train on real NASA C-MAPSS (after downloading it)
make demo-cmapss           # replay the real engines in real time
make arena                 # live comparison of the five stacks (LOAD=high for 2 000 messages/s)
make stacks-bench          # controlled measurement of the five stacks
make mlcompare             # Burn vs PyTorch vs TensorFlow vs NumPy vs Java
```

Reproduce the evidence (about one hour of benchmarking; keep the machine otherwise idle):

```bash
make bench analyze
python scripts/verify_repro.py     # data, models and analysis reproduce byte-for-byte
```

`make help` lists all targets. The build directories can be redirected with `CARGO_TARGET_DIR` and `VENV`.

## Screenshots

| Stack Arena (live: five stacks, same data) | Stack results (controlled measurements) |
|---|---|
| ![Stack Arena](docs/screenshots/02_stack_arena_live.png) | ![Stack results](docs/screenshots/03_stack_results.png) |
| **ML frameworks (Burn, PyTorch, TensorFlow, NumPy, Java)** | **Live fleet** |
| ![ML frameworks](docs/screenshots/04_ml_frameworks.png) | ![Live fleet](docs/screenshots/01_live_fleet.png) |

More, with captions and caveats, in [docs/SCREENSHOTS.md](docs/SCREENSHOTS.md): service benchmarks, models on synthetic and real NASA C-MAPSS data, and the five stacks' own dashboards.

## Results at a glance

Medians of five independent runs on the synthetic fleet, one laptop CPU, headline campaign of the second revision (correctly rounded number parsing in Rust; details, intervals and the earlier campaigns in [docs/RESULTS.md](docs/RESULTS.md) §12). The dashboard tabs and the tables of [docs/RESULTS_TABLES.md](docs/RESULTS_TABLES.md) still show the first campaign.

| 4 vCPU | Rust (Actix) | Java (Vert.x) | Python (aiohttp + XGBoost) | Python, tuned |
|---|---|---|---|---|
| Saturation throughput (requests/s) | **55 115** | 45 807 | 4 238 | 14 007 |
| CPU cost per request (thousand cycles) | **110** | 134 | 1 781 | 500 |
| Peak memory (MB) | **11** | 296 | 334 | 186 |
| Steady-load p99 latency (ms) | 2.23 | 2.38 | 4.60 | 2.92 |
| Burst p99 / p99.9 latency (ms) | 2.3 / 2.7 | 2.6 / 10.3 | 23.0 / 31.9 | 3.2 / 4.9 |
| Longest outage after SIGKILL (s) | **0.01** | 0.64 | 0.73 | 0.28 |

* Rust has the lowest cost on every measured axis except one tie: at 4 vCPU and steady load Java used the same CPU (0.33 and 0.31 cores, not significant). Against Java it wins on capacity (1.20×), tail latency under bursts (p99.9 3.9×), memory and restart time and nearly ties on latency at moderate load (p99 2.23 against 2.38 ms). Tuning the Python service with its own packages gives 3.3× (4 vCPU) to 4.3× (1 vCPU) its throughput; the gap to Rust is then 3.9×. With dense networks instead of trees the gap to untuned Python is 5.7× and to Java 1.4× (`results/mlp_service`).
* The laptop's clock varies between 1.2 and 2.4 GHz and throughput with it (2.8× range in a pilot), while the CPU cost of a request in cycles stays within 2 %; ratios between services agree across three sessions (first campaign: Rust 1.19× Java, 12.4× Python; repeat: 1.29×, 14.2×; headline: 1.20×, 13.0×).
* All services compute the same function for every model (tree ensembles on the synthetic fleet and on C-MAPSS, dense networks; `scripts/conformance.sh` checks 4 services × 3 models), so the comparison is about the stacks, not the models.
* On the synthetic data logistic regression, random forest and XGBoost cannot be ranked (AUROC 0.981–0.987); a Burn MLP written in Rust reaches 0.984.
* On real NASA C-MAPSS FD001 the models reach AUROC 0.996–0.998 and XGBoost predicts remaining life with a last-window RMSE of 13.65 cycles; on the FD003 engines (a second fault mode) XGBoost keeps AUROC 0.995 while logistic regression falls to 0.428.
* Five full stacks (Rust + Svelte, Python/Java + React/Angular) measured end to end: operator-visible latency is the same for all (49–56 ms, mostly the shared 100 ms batching); Rust's backend has up to 11× lower tail latency than Python and 5× lower than Java at light load (not significantly different from Java at heavy load) and 15–21× less memory; Svelte ships 32 kB of JavaScript against 56 kB (Angular) and 83 kB (React), but Angular renders fastest. See [docs/STACKS.md](docs/STACKS.md).
* The same neural network trained with Burn, PyTorch, TensorFlow, NumPy and Java gives identical accuracy; Burn matches PyTorch's training time on one thread at one eighth of its memory. See [docs/ML_COMPARE.md](docs/ML_COMPARE.md).
* Supplementary experiments ([docs/RESULTS.md](docs/RESULTS.md) §11): with the C-MAPSS model the service ranking is unchanged (Rust 13.1× Python, 1.20× Java); near saturation Java queues from about 87 % of its capacity while Rust keeps a low median to about 95 %, with garbage collection ruled out as the cause; correctly rounded JSON float parsing in Rust costs about 2 %, and a full repeat of the campaign with the exact build reproduced the ratios (that session was 17–27 % slower overall).
* What the experiment does not show: Cassandra or MQTT cost, cloud numbers, a dedicated-machine repeat. See [docs/LIMITATIONS.md](docs/LIMITATIONS.md).

## Publishing the console (GitHub Pages)

`.github/workflows/pages.yml` builds the dashboard as a static site (recorded replay and the benchmark, model and architecture tabs; no backend) and deploys it on every push to `main`.
One-off setting: repository *Settings → Pages → Source: GitHub Actions* (already set for this repository). GitHub Pages from a private repository needs a paid plan; otherwise the repository must be public.

## How the pieces fit

```
simulator ──MQTT──► rac-broker ──► rac-server ──► /v1/* , /metrics ──► Svelte console
 (rac-loadgen)     (or Mosquitto)   windows → 87 features → XGBoost trees (risk, RUL)   └─► Prometheus ─► Grafana
```

The same message trace, model export and load generator drive the Rust, Python and Java services in the benchmark; a golden-trace
conformance test checks that they compute the same function before any measurement counts.
Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Protocol and threats to validity: [docs/METHODOLOGY.md](docs/METHODOLOGY.md).

## Documentation

| Document | Content |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | data path, wire format, API, model export, the three service implementations |
| [docs/METHODOLOGY.md](docs/METHODOLOGY.md) | hypotheses, workloads, controls, metrics, statistics, threats to validity |
| [docs/RESULTS.md](docs/RESULTS.md) | measured results and what they do and do not show |
| [docs/REPRODUCIBILITY.md](docs/REPRODUCIBILITY.md) | pinned environment, manifest, verification commands, how to reproduce a campaign |
| [presentation/](presentation/README.md) | slide outline, figures, tables, questions to expect |
| [docs/STACKS.md](docs/STACKS.md) | the five stacks, the shared contract, metrics, fairness, threats |
| [docs/RESULTS_STACKS.md](docs/RESULTS_STACKS.md) | controlled stack measurements (generated) |
| [docs/ML_COMPARE.md](docs/ML_COMPARE.md) | ML framework comparison: protocol, results, interpretation |
| [docs/DATASETS.md](docs/DATASETS.md) | dataset strategy, synthetic generator, how to run C-MAPSS |
| [docs/LIMITATIONS.md](docs/LIMITATIONS.md) | component status, simplifications, next steps |
| [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) | twelve-minute demonstration plan and expected questions |
| [docs/RAC_MAPPING.md](docs/RAC_MAPPING.md) | where each slide of the RAC-1 presentation lives in the repository |
| [docs/LITERATURE_MATRIX.md](docs/LITERATURE_MATRIX.md) | working literature matrix (to be verified against full texts) |

## Paper

A full draft of the manuscript in a Q1 review layout is in [paper/](paper/): `main.tex` (compiled `main.pdf`, 29 pages, double-spaced with line numbers), `submission/` (highlights, cover letter, declarations to confirm), `AUTONOMOUS_LOG.md`, `references.bib` (only verified or standard references) and `author_review.md`, the list of what is verified, what is not and what only the author can decide. Tables and figures are generated from `results/` (`make paper`).

## License

MIT, see [LICENSE](LICENSE). The synthetic data and results are provided for reproduction of the study.

## Author

Bharath S, supervisor Dr. A. Sai Charan, Alliance University, Bengaluru.
