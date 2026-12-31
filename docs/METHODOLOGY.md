# Experimental methodology

This protocol turns the research questions of the first RAC presentation into measurable experiments.
It follows the control rule of slide 19: *every pipeline uses the same data, model settings, cloud resources and workload.*

## 1. Hypotheses and decision rules

| RQ | Hypothesis tested | Primary metrics | Supported when |
|---|---|---|---|
| RQ1 Performance | At equal CPU budget Rust sustains higher throughput with lower tail latency and memory than Python and Java. | saturation throughput, p99 and p99.9 latency, peak RSS, CPU per request | Holm-adjusted Mann–Whitney p < 0.05 **and** |Cliff's δ| ≥ 0.47 (large) in the stated direction for the metric. |
| RQ2 Concurrency | Under bursts the Rust service shows no queue growth, no loss and a stable tail. | per-second p99 during and after bursts, timeouts, errors | no timeouts and the post-burst p99 returns to its steady value within one burst period. |
| RQ3 Forecasting | The served model keeps forecast quality; the Rust path reproduces the reference model. | AUROC, AUPRC, F1, Brier, ECE, RUL RMSE, NASA score; parity error | parity error below 1e-5 and metrics equal to the reference by construction; quality claims are made on the *model*, not on the language. |
| RQ4 Deployment | The Rust service recovers quickly and is observable at no extra cost. | time without a successful response after SIGKILL, readiness time, /metrics availability | reported with intervals; maintainability is qualitative. |

The outcome tree on slide 20 is applied to the evidence per workload: *Rust clearly better*, *depends on workload*
or *Rust not better*. The analysis script prints the comparisons the decision needs; the discussion in `RESULTS.md` states
which branch each result falls into, including negative outcomes.

## 2. Workloads

| Workload | Offered load | Duration (measured) | Purpose |
|---|---|---|---|
| `capacity` | closed loop, 64 connections per target | 15 s after 6 s warm-up, 5 runs | maximum sustainable rate |
| `steady` | 60 % of the **slowest** service's median capacity at that vCPU budget | 20 s after 6 s warm-up, 5 runs | latency at an operating point all services can hold |
| `burst` | base 25 % of the slowest capacity, ×6 for 2 s every 8 s (peak 150 %) | 32 s after 6 s warm-up, 5 runs | queue build-up and drain |
| `fault` | 40 % of the slowest capacity, 5 % malformed payloads, 0.5 % forced resets, SIGKILL and restart at one third of the run | 36 s after 6 s warm-up, 5 runs | resilience and recovery |

Rates are derived from the measured capacities (`results/raw/plan.json`), not chosen by hand, so that the offered load
is identical for the three services at each vCPU budget. They were computed from the first three capacity replicates; replicates four and five were added afterwards to reach five runs per group and the offered loads were left unchanged (`plan.initial.json` is the frozen copy).

## 3. Controls

* **Same function.** Golden-trace conformance (585 messages, 498 predictions) must pass for each service before a campaign;
  tolerances are 2e-5 on risk and 2e-3 cycles on RUL.
* **Same input.** One message trace (40 held-out engines replayed over 400 assets), one load generator binary.
* **Same CPU budget.** The server is pinned with `taskset` to 1 or 4 logical CPUs; the load generator runs on disjoint CPUs.
  The 4-vCPU set is two physical cores with their SMT siblings, which is how a cloud vCPU is allocated.
* **Same protocol.** HTTP/1.1 with keep-alive. MQTT is demonstrated end to end but is not part of the comparison, because the
  Python and Java services would then be measured on their MQTT client libraries rather than on the application path.
* **Idle connections.** Both Actix and the load generator are configured so that pooled connections are not closed by the server between requests (75 s keep-alive, aiohttp's default); the load generator retries once on a stale pooled connection and counts the retries (none occurred in the final capacity, steady and burst runs).
* **Cold start per run.** A fresh service process for every run; JIT and caches warm up in the unmeasured first 6 s.
* **Interleaving.** Within each replicate the order of services is shuffled (fixed seeds) to spread thermal and background drift.
* **Resource sampling.** `/proc` is sampled at 4 Hz for the whole process group: CPU seconds, resident memory, thread count. In the fault stage the process is replaced mid-run, so CPU figures of that stage are not reported.

## 4. Metrics

* **Latency** is taken from the intended send time (open loop) and stored in an HdrHistogram with three significant digits.
  The service-time variant (from the actual send) is also stored.
* **Throughput** counts successful responses in the measured window.
* **CPU** is the process-group CPU-seconds divided by the window length (cores). **Memory** is peak resident set size.
* **Efficiency** is throughput per CPU core and throughput per GB of peak RSS.
* **Recovery** is the longest interval without any successful response and the time until the restarted service answers `/health`.

## 5. Statistical analysis

The unit of replication is a run (an independent service start). For every cell the analysis reports the median, the mean, the
standard deviation and a 95 % percentile-bootstrap interval of the median (4 000 resamples). Rust is compared with each baseline with a
two-sided Mann–Whitney U test and Cliff's δ as the effect size; Holm's correction is applied within the family of the two baseline comparisons of each metric at each CPU budget (a correction across all comparisons of the campaign would make every result non-significant at this sample size). The ratio of medians (baseline ÷ Rust) is reported with a bootstrap interval obtained by resampling both groups independently.
With five runs per group the smallest attainable exact two-sided p is 0.0079 (0.016 after Holm over two baselines). With three runs per group it is 0.1, so no result could be significant; this is why the capacity and fault stages use five runs. `--reps 10` is the recommended setting for the thesis; the code is unchanged.

## 6. Threats to validity

| Threat | Handling |
|---|---|
| Synthetic data | The generator exercises the pipeline; it is not evidence about industrial equipment. Real benchmarks plug in through `ml/real_data.py`. Systems results (RQ1, RQ2, RQ4) depend on message size and model size, not on the physics of the data; RQ3 results do depend on it and are labelled synthetic. |
| Hardware | One laptop CPU (Core i7-1165G7, power-saving governor, turbo and thermal throttling). Absolute numbers are not cloud numbers; run-to-run drift is visible in the replicate spread. The repeat on a cloud instance with a fixed frequency is listed as future work. |
| Library asymmetry | Python uses the XGBoost C++ predictor, Rust and Java evaluate the trees themselves. A Python variant that walks the trees in pure Python would be slower and a fully native variant would be faster; neither is the engineering default. |
| Framework choice | Actix Web, aiohttp and Vert.x are one representative per ecosystem. Spring Boot or FastAPI results may differ. The harness runs any HTTP service that implements the three endpoints. |
| Client on the same machine | The load generator shares the physical CPU. Its CPU use is recorded per run (`loadgen_avg_cpu_cores`) and stays below the capacity of its pinned cores. |
| Single-sample HTTP | Real deployments batch or use MQTT. The conclusions concern the application path; batching shifts the balance toward model cost. |
| Tuning | JVM flags are fixed (`-Xms256m -Xmx1g`, G1); Python workers set one thread for NumPy and OpenMP. A tuned configuration search per runtime is outside this study and noted as such. |

## 7. Reproducing the campaign

See [REPRODUCIBILITY.md](REPRODUCIBILITY.md) for the exact commands, the pinned toolchain, the file manifest and the checks
that confirm a reproduction. In short:

```bash
make setup train build java dashboard   # one-off
make conformance                        # all services must pass
make bench                              # about 1.5 hours; keep the machine idle and awake
make analyze                            # tables, figures, dashboard data
python scripts/verify_repro.py          # deterministic parts reproduce byte-for-byte
```
