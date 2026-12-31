# Slide outline for the demonstration (about 18 slides, 20 minutes)

Each entry names the figure or table to show, the points to make and the file that holds the evidence. Numbers are medians of five
runs on the synthetic fleet; the exact source of every number is in [`docs/RESULTS_TABLES.md`](../docs/RESULTS_TABLES.md).
Say which dataset every result comes from (synthetic fleet or NASA C-MAPSS).

| # | Slide | Show | Say | Evidence |
|---|---|---|---|---|
| 1 | Where we left off | RAC-1 research questions RQ1–RQ4 | The first RAC asked whether a Rust-native stack can match Python and Java on accuracy and beat them on cost. This talk reports the first complete experiment. | `docs/RAC_MAPPING.md` |
| 2 | What was built | list: simulator, models, three services, load generator, console | One pipeline, three runtimes, one protocol, one load generator. | `README.md` |
| 3 | Architecture | `figures/03_architecture.svg` | Edge → MQTT → Rust ingestion → trees → Actix → Svelte. Cassandra is configured, not benchmarked. | `docs/ARCHITECTURE.md` |
| 4 | Data | text: synthetic generator; NASA C-MAPSS FD001 and FD003 | Systems benchmark: synthetic. Forecasting: synthetic and real C-MAPSS. XJTU-SY and cement not yet integrated. | `docs/DATASETS.md` |
| 5 | Four baselines | `figures/04_models_roc_pr_calibration.png`, `tables/models.md` | Logistic regression, random forest and XGBoost cannot be ranked (intervals overlap); SVM is lower. | `results/ml_metrics.json` |
| 5b | Real data: NASA C-MAPSS | `tables/models_cmapss.md` | FD001 AUROC 0.996–0.998 for all four models; under the FD003 shift XGBoost keeps 0.995 while logistic regression falls to 0.428. RUL last-window RMSE 13.65 cycles (XGBoost). Cause of the linear failure not diagnosed. | `docs/RESULTS.md` §10 |
| 6 | Features and RUL | `figures/05_…`, `figures/06_…` | 87 window features; RUL RMSE about 19 cycles; robust to 40 % sensor dropout (`figures/07_…`). | `docs/RESULTS.md` §7 |
| 7 | Burn | table in `docs/RESULTS_TABLES.md` ("Burn MLP versus XGBoost") | A Rust-trained MLP reaches the same AUROC (0.984). Single row: 10.8 µs Burn, 4.4 µs trees. Burn is not in the serving path. | `results/burn_metrics.json` |
| 8 | Same function | `make conformance` output | All three services reproduce the reference to 2×10⁻¹⁶ (Rust, Java) and 2×10⁻⁷ (Python) on 498 predictions. The comparison is valid because they compute the same thing. | `bench/conformance.py` |
| 9 | The experiment | controls table from `docs/METHODOLOGY.md` §3 | Same trace, same model, pinned CPUs, cold start per run, open-loop load measured from intended send time, five runs per cell. | `docs/METHODOLOGY.md` |
| 10 | Capacity | `figures/08_capacity_4vcpu.png` | 4 vCPU: Rust 68 137, Java 57 399, Python 5 481 req/s. Rust 12× Python, 1.19× Java. CPU per request 57, 69 and 729 µs. | `docs/RESULTS.md` §2 |
| 11 | Memory and CPU | `figures/09b_steady_resources_4vcpu.png` | Peak memory 10, 288 and 794 MB. Under steady load Python uses 10× the CPU of Rust. Java's figure includes a 256 MB initial heap. | `docs/RESULTS.md` §3, §6 |
| 12 | Steady latency | `figures/09_steady_latency_4vcpu.png` | Rust and Java are the same (p99 2.13 and 2.18 ms) at about 1.1 ms median set by the measurement chain; Python is twice as high. Latency does not separate Rust from Java at this load. | `docs/RESULTS.md` §3 |
| 13 | Burst | `figures/10_burst_timeline_4vcpu.png` | Python queues for about a second after each burst (p99 287 ms). Rust and Java do not queue. The burst reached only 10–14 % of their budget; a stress test above Java's capacity is the next experiment. | `docs/RESULTS.md` §4 |
| 14 | Recovery | `figures/11_fault_restart_timeline.png` | After SIGKILL: Rust interruption about 10 ms, Java 0.6 s, Python 0.9 s. All reject malformed input and survive reset connections. | `docs/RESULTS.md` §5 |
| 15 | Queueing model | `figures/12_queueing_model.png` | A queue with measured service times explains steady latency and the Python burst qualitatively; it overestimates Python's burst by about 3× and underestimates the tails of Rust and Java. | `docs/RESULTS.md` §8 |
| 15b | Five full stacks | dashboard `#stacks` (or `docs/RESULTS_STACKS.md`) | Same task on Rust+Svelte, Python/Java+React/Angular. Operator-visible latency is the same (49–56 ms, mostly the shared 100 ms batching). Backend: Rust tail latency 5–11× lower than Python (and 5× lower than Java at light load), memory 15–21× lower. Frontend: Svelte ships 32 kB of JavaScript against 56 (Angular) and 83 kB (React), but Angular renders fastest. | `docs/STACKS.md` |
| 15c | Burn vs PyTorch vs TensorFlow | `figures/13_ml_framework_comparison.png` | Same network, initial weights and batch order in five implementations: identical accuracy; Burn matches PyTorch's training time at one eighth of the memory, lowest single-row latency of the frameworks; Python frameworks win on large batches. One small CPU network only. | `docs/ML_COMPARE.md` |
| 16 | Verdict | table: RQ → finding | Slide-20 outcome: it depends on the workload. Rust beats Python everywhere measured; against Java it wins on capacity (1.2×), memory and restart, and ties on latency. | `docs/RESULTS.md` §1 |
| 17 | Live demo | the console: `make arena` (five stacks on the same live data), `make demo-cmapss`, or the GitHub Pages site (replay only) | Real C-MAPSS engines replayed in real time over MQTT, ranked by risk; alert transitions; benchmark and model tabs with d3 charts. | `docs/DEMO_SCRIPT.md` |
| 18 | Limits and next steps | bullets from `docs/LIMITATIONS.md` | Real datasets; ten runs on a cloud instance; a test that discriminates Rust from Java; Cassandra and MQTT under the same protocol; React counterpart for the Svelte claim. Everything reproduces from `docs/REPRODUCIBILITY.md`. | `docs/LIMITATIONS.md` |

The **Stack Arena** (`make arena`, then `http://127.0.0.1:8780/#arena`) runs all five stacks at once on the same telemetry; use `LOAD=high` for 2 000 messages/s. It is for watching: the stacks share the CPU, so quote the controlled results instead.

## Timing

Slides 1–4 three minutes; 5–8 four minutes; 9–16 eight minutes; demo three minutes; limits and questions two minutes.
Keep slides 10, 12, 13 and 14 if time is short: they carry the argument.

## Wording to avoid

* "Rust is faster than Java": at these loads latency is equal; the supported claims are capacity (1.2×), memory and restart time.
* "Python is slow": the Python figure is for an aiohttp, NumPy and XGBoost stack, including two calls into XGBoost per message.
* Any forecasting figure without its dataset (synthetic fleet or NASA C-MAPSS FD001).
