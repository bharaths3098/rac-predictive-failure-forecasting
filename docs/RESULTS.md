# Results

The systems benchmark (§§2–6, 8) and the main model comparison (§7) use the synthetic fleet; §10 reports the forecasting models trained and evaluated on real NASA C-MAPSS data. Benchmarks were measured on one machine (Intel Core i7-1165G7, four cores with SMT, `powersave`
governor, Linux 7.0, Rust 1.96.0, OpenJDK 21, Python 3.12, XGBoost 3.5.0). The complete tables with intervals are in
[RESULTS_TABLES.md](RESULTS_TABLES.md) (generated from `results/summary/`); every figure referenced here is in `results/figures/`.
Protocol, controls and threats to validity are in [METHODOLOGY.md](METHODOLOGY.md). Replication instructions are in
[REPRODUCIBILITY.md](REPRODUCIBILITY.md).

Unless stated otherwise, cells are medians over five independent service starts. "4 vCPU" means the service was pinned to two physical cores and
their SMT siblings; "1 vCPU" to a single logical CPU. Latency is measured from the intended send time of each message.

## 1. Summary against the research questions

| RQ | Finding (synthetic fleet, this machine) | Strength of evidence |
|---|---|---|
| RQ1 Performance | Rust sustained 68 100 requests/s at 4 vCPU, against 57 400 for Java (Rust 1.19×) and 5 500 for Python (Rust 12.4×). Peak resident memory was 10 MB for Rust, about 290 MB for Java and 794 MB for Python. Under steady load at 60 % of Python's capacity, Rust and Java had practically the same latency (p99 2.13 ms and 2.18 ms) and Python was about twice as high (4.13 ms). | Large effects, Holm-adjusted p = 0.016 for capacity and memory (the smallest value attainable with five runs per group). Rust–Java latency differences are 1–7 % and are not a meaningful separation. |
| RQ2 Concurrency | With bursts of six times the base rate (8 400 messages/s for 2 s every 8 s) the Python service queued: p99 287 ms, back to normal about one second after each burst. Rust (p99 2.1 ms) and Java (2.3 ms) showed no queue build-up and no timeouts in any run. | The burst peaked at 10–14 % of the CPU budget of Rust and Java, so the test shows that they hold this load; it does not locate their limits (§4). |
| RQ3 Forecasting | Quality is a property of the model, not of the serving language: the Rust and Java services reproduce the reference predictions to 2×10⁻¹⁶ and Python's XGBoost path to 2×10⁻⁷. On this synthetic data logistic regression (AUROC 0.987) is as good as XGBoost (0.984). A Burn MLP trained and run in Rust reaches the same quality (0.984). On real C-MAPSS FD001 the three tree and linear models reach AUROC 0.998 and XGBoost predicts remaining life with a last-window RMSE of 13.65 cycles (§10). | Synthetic fleet plus one real benchmark (C-MAPSS FD001, with FD003 as a shifted set, §10); no claim about other equipment. |
| RQ4 Deployment | After a SIGKILL the Rust service was answering again within about 10 ms (longest interval without a successful response 0.01 s), Java after 0.60 s and Python after 0.93 s. Rust exposes Prometheus metrics at about 10 MB of memory. Maintainability was not measured. | Restart time is dominated by process start-up. State is lost in all three services. |

Outcome of the decision tree on slide 20: the result **depends on the workload**. Against Python, Rust is better on every measured axis. Against Java, Rust is better on capacity
(about 1.2×), memory (about 29×, in part a consequence of the JVM's initial heap setting, see §6) and restart time, and equivalent on latency at the loads tested.

## 2. Capacity (closed loop)

| 4 vCPU | Throughput (req/s) | CPU (cores) | Peak RSS (MB) | req/s per core |
|---|---|---|---|---|
| Rust | 68 137 | 3.96 | 10 | 17 500 |
| Java | 57 399 | 3.97 | 302 | 14 513 |
| Python | 5 481 | 4.00 | 794 | 1 372 |

At 1 vCPU the figures are 39 998 (Rust), 31 146 (Java) and 2 704 (Python) requests/s. The ratio baseline ÷ Rust for throughput is 0.84 (95 % interval 0.70–0.91) for Java and 0.08 (0.07–0.09) for Python
at 4 vCPU; at 1 vCPU 0.78 (0.63–0.85) and 0.07 (0.06–0.07). All three services saturated their CPU budget (3.96–4.00 cores), so the comparison is a comparison of CPU cost per request:
about 57 µs for Rust, 69 µs for Java and 729 µs for Python at 4 vCPU (25, 32 and 369 µs at 1 vCPU). The load generator used at most 1.57 of its four pinned cores, so it was not the bottleneck.
The per-request cost roughly doubles from 1 to 4 vCPU for every service because the extra vCPUs are SMT siblings of busy cores; this affects all three alike.

Python scales poorly beyond one worker here (5 481 requests/s with four worker processes against 2 704 with one). Each process holds its own copy of the interpreter, NumPy and XGBoost, which accounts for its memory footprint.

Figures: `results/figures/bench_capacity_c1.png`, `bench_capacity_c4.png`.

## 3. Steady load

The offered load was 60 % of the slowest service's capacity: 1 680 messages/s at 1 vCPU and 3 360 at 4 vCPU. All services answered every request.

| 4 vCPU | p50 (ms) | p99 (ms) | p99.9 (ms) | CPU (cores) | Peak RSS (MB) |
|---|---|---|---|---|---|
| Rust | 1.16 | 2.13 | 2.26 | 0.19 | 10 |
| Java | 1.18 | 2.18 | 2.35 | 0.23 | 288 |
| Python | 1.82 | 4.13 | 7.19 | 1.98 | 794 |

Rust and Java differ by 1–4 % in these percentiles (p99.9 ratio 1.04, interval 1.01–1.12). The floor of about 1.1 ms at the median is set by the measurement chain (loopback TCP, the load generator's timer resolution
and scheduling), not by the 25–60 µs the services spend on a request; the services therefore cannot be separated on latency at this load. They can on CPU: Python used 10.3 times the CPU of Rust (interval 9.9–10.8); Java used 1.17 times (0.88–1.23, p = 0.69, no difference detected).
At 1 vCPU the picture is the same (p99 2.16, 2.31 and 4.04 ms for Rust, Java and Python).

Figures: `bench_steady_latency_c*.png`, `bench_steady_resources_c*.png`.

## 4. Burst load

Base rate 700 messages/s (1 vCPU) or 1 400 (4 vCPU), multiplied by six for 2 s every 8 s. The peak rate is 150 % of the Python service's capacity and about 10–14 % of the CPU budget of Rust and Java.

| 4 vCPU | p50 (ms) | p99 (ms) | p99.9 (ms) | peak per-second p99 (ms) | drain time (s) | timeouts |
|---|---|---|---|---|---|---|
| Rust | 1.15 | 2.1 | 2.3 | 2.2 | 0.0 | 0 |
| Java | 1.17 | 2.3 | 4.4 | 2.7 | 0.0 | 0 |
| Python | 27.7 | 287 | 311 | 244 | 1.0 | 0 |

For Python the median p99 over five runs is 287 ms, but the interval is wide (271–1 124 ms) because one run queued for much longer; at 1 vCPU the five runs agree more closely (316 ms, interval 304–333 ms).
Java's tail is above Rust's, but by a small factor: p99.9 is 1.9 times Rust's at 4 vCPU (1.27–3.48) and 3.6 times at 1 vCPU (2.3–5.8), with p99 ratios of 1.06 and 1.65. This is consistent with the
garbage-collection and warm-up effect that slide 13 hypothesises, but the data cannot attribute it: no collector logs were taken and the effect is small in absolute terms (a few milliseconds).

Because the burst was set relative to the slowest service, it did not stress Rust or Java. A test above Java's capacity (offered load between 58 000 and 68 000 requests/s) is the experiment that would show where the
tail diverges; it is listed in [LIMITATIONS.md](LIMITATIONS.md).

Figures: `bench_burst_timeline_c*.png`, `bench_burst_latency_c*.png`.

## 5. Fault injection and restart (4 vCPU)

Offered load 2 240 messages/s; 5 % of messages truncated, 0.5 % of requests abandoned with a closed connection, and a SIGKILL of the service one third into the measured window followed by an immediate restart.

| | longest interval without a success (s) | service ready after restart (s)* | failed requests during the run | unexpected responses |
|---|---|---|---|---|
| Rust | 0.01 | 0.05 | 12 | 0 |
| Java | 0.60 | 0.60 | 1 169 | 0 |
| Python | 0.93 | 0.96 | 2 093 | 0 |

\* measured by polling `/health` every 50 ms, so 0.05 s is the resolution limit for Rust; the load generator's own view (first column) shows that the interruption was about 10 ms.

Across its five fault runs each service answered the malformed payloads with HTTP 400 (about 23 000 of them), survived 2 100–2 200 abandoned connections and returned no unexpected status code. Per-asset windows are lost
at a restart in all three services: an asset needs 30 new samples before it is predicted again. CPU use was not measured in the fault runs (the sampler follows the original process).

Figure: `bench_fault_timeline.png`.

## 6. How to read these results

* **Python's gap includes its stack.** The Python service spends about 370–730 µs of CPU per request, against 25–60 µs for the others. Part of this is interpreter overhead and part is the cost of two calls into the XGBoost C++ predictor per message and of NumPy on a small array. The experiment compares the stacks an engineer would build, not the language in isolation.
* **Java's memory includes its configuration.** The JVM was started with `-Xms256m`, so about 256 MB is reserved from the start. Rust's 10 MB is a property of the design (no runtime, no heap sizing); Java's figure would fall with a smaller initial heap and the latency effect of doing so was not measured.
* **Latency floor.** All services share about 1.1 ms at the median, set by the measurement setup; improvements below that would not show in these figures.
* **Same machine.** The load generator and services share the CPU package. The load generator used at most 0.1 cores in the latency stages and 1.6 in the capacity stage.
* **Synthetic data.** The message size and model size, which drive the systems results, are realistic for the 14-sensor schema; the forecasting numbers are not evidence about industrial equipment.

## 7. Forecasting models

Failure within 30 cycles; 87 window features; engine-level cluster bootstrap for the intervals.

| Model | AUROC | AUPRC | F1 | AUROC on shifted engines |
|---|---|---|---|---|
| Logistic regression | 0.987 [0.983, 0.991] | 0.930 [0.909, 0.951] | 0.851 | 0.961 |
| Random forest | 0.981 [0.970, 0.989] | 0.923 [0.889, 0.951] | 0.847 | 0.950 |
| XGBoost (served) | 0.984 [0.976, 0.990] | 0.916 [0.880, 0.949] | 0.832 | 0.945 |
| SVM (RBF) | 0.973 [0.957, 0.986] | 0.893 [0.851, 0.931] | 0.814 | 0.903 |

The intervals overlap for the first three models: on this data they cannot be ranked. Remaining useful life: RMSE 18.4 cycles (ridge), 19.3 (XGBoost), 20.6 (random forest) on the test engines and 28–36 on the shifted engines.
Forward-filled sensor dropout of up to 40 % left AUROC at 0.982 or above. The Burn MLP (87-128-64-1, selected by validation AUROC from 18 configurations) reaches AUROC 0.984 and AUPRC 0.926 and the same trees evaluated in Rust give
0.984 and 0.916, which equals the Python value and confirms the port. Serving cost in Rust: a single row takes 10.8 µs through the Burn network and 4.4 µs through the trees; for batches the multi-threaded Burn path processes 1.5 million rows/s against 0.2 million for the single-threaded tree evaluator.

Selection rule of slide 17 (the smallest model that meets the accuracy target) would pick logistic regression on this synthetic data. XGBoost is served because the proposal names it as the main tabular model and
because tree ensembles make the serving comparison informative; the decision should be revisited on real data.

## 8. Queueing model of the burst workload

A FIFO queue with as many servers as vCPUs, log-normal service times with the measured CPU cost per request as mean, one request in flight per asset and a constant client overhead (calibrated from the steady median) reproduces the
steady-load p99 for Python (4.2 against 4.0 ms at 1 vCPU) and predicts the burst p99 of Python at 970–1 070 ms against 290–320 ms measured, an overestimate of about three times. For Rust and Java the model predicts burst p99 of 1.7–1.9 ms against 2.1–3.5 ms measured:
the right order of magnitude and the right conclusion (no queueing at these utilisations), but it underestimates the measured tail, which comes from effects outside a plain queue. The model is a reasoning aid; it is not validated well enough to extrapolate.
Figure: `results/figures/queue_model.png`; table in RESULTS_TABLES.md.

## 9. Data-handling notes

* A first campaign was aborted because the Rust service closed idle keep-alive connections after Actix's default five seconds, which produced two spurious client errors per run. The server timeout was set to 75 s (aiohttp's default) and the load generator now retries once on a stale pooled connection; no retries occurred in the final capacity, steady and burst runs. The aborted campaign is kept in `results/archive/`.
* The laptop suspended for nine hours during the fault stage of the final campaign. The one run it overlapped (Python, replicate 0) was discarded (`results/archive/suspend_affected/`) and repeated with suspension blocked. Replicates 3 and 4 of the capacity and fault stages were added after the original three-replicate design to reach five runs per group; the offered loads of the open-loop stages were derived from the first three capacity replicates and left unchanged (`results/raw/plan.initial.json`).
* The statistical analysis was corrected before any result was written up: Holm's adjustment is applied within the two baseline comparisons of each metric, because adjusting across all comparisons of the campaign made every result non-significant at five runs per group.

## 10. Real data: NASA C-MAPSS FD001

Source: the NASA turbofan degradation data (`CMAPSSData.zip`, SHA-256 `74bef434…5a34f`, files unmodified). FD001 has one operating condition and one fault mode (high-pressure compressor degradation); FD003 has one operating condition and two fault modes
(compressor and fan), according to the readme in the download. The 100 official training engines were split 80/20 by engine into training and validation; the 100 official test engines (histories that end before failure, with the published final remaining life) are the test set;
the 100 FD003 test engines are the shifted set. Same 14 sensors, 30-cycle window and 87 features as before; failure means remaining life of 30 cycles or less. All training choices were made on the 20 validation engines. Full tables: [RESULTS_TABLES.md](RESULTS_TABLES.md).

| Model | AUROC FD001 test [95 % CI] | AUPRC | F1 | AUROC on FD003 | AUPRC on FD003 |
|---|---|---|---|---|---|
| Logistic regression | 0.998 [0.996, 0.999] | 0.937 | 0.851 | 0.428 | 0.061 |
| Random forest | 0.998 [0.996, 0.999] | 0.937 | 0.828 | 0.983 | 0.729 |
| XGBoost (served in the C-MAPSS demo) | 0.998 [0.996, 0.999] | 0.939 | 0.840 | 0.995 | 0.818 |
| SVM (RBF) | 0.996 [0.993, 0.998] | 0.930 | 0.823 | 0.914 | 0.261 |

| Remaining useful life (standard protocol: one prediction per test engine at its last cycle) | RMSE | MAE | NASA score | RMSE on FD003 |
|---|---|---|---|---|
| Ridge | 16.52 | 13.45 | 425 | 49.99 |
| Random forest | 14.21 | 10.25 | 293 | 22.22 |
| XGBoost | 13.65 | 10.20 | 271 | 22.76 |

* **In distribution the models cannot be ranked.** AUROC is 0.996–0.998 for all four with overlapping intervals; the tree models and the linear model are equivalent for classification on FD001.
* **They separate under shift.** On the FD003 engines, whose second fault mode the models never saw, XGBoost keeps AUROC 0.995 and AUPRC 0.818, the random forest 0.983 and 0.729 and the SVM 0.914 and 0.261, while logistic regression falls to 0.428, below chance. The cause was not investigated; a linear model fitted to the sensor patterns of one fault mode is one possible explanation that has not been tested. The same shift raises the ridge RUL error from 16.5 to 50.0 cycles, against 22–23 for the tree models.
* **RUL.** XGBoost has the lowest error (13.65 cycles, NASA score 271 over 100 engines). Eleven of the 100 test engines have a true remaining life above 125 cycles at their last observed cycle, the cap used for training, so a model trained on capped targets cannot reach them and the error includes that structural part. No comparison with published C-MAPSS results was made; the published numbers have not been verified against their sources for this write-up.
* **Dropout.** Forward-filled sensor dropout up to 40 % leaves AUROC at 0.996 and lowers AUPRC from 0.939 to 0.901.
* **Serving.** The Rust, Python and Java services load the C-MAPSS model without changes (177 + 199 trees, 4 259 + 6 097 nodes; `runs/cmapss_fd001/models/`). The systems benchmark of §§2–6 was run with the model trained on the synthetic fleet; a repeat with this model is in §11.
* **Real-time replay.** `bash scripts/demo_cmapss.sh` replays the engines through MQTT at one cycle per second per engine (a C-MAPSS cycle is one flight, so the pacing is a choice of the demonstration) and the console ranks them live. In a test run on the 20 validation engines one engine was flagged critical with a predicted remaining life of 2 cycles.

Limits: one dataset, one operating condition for the in-distribution test, and FD002 and FD004 (six operating conditions) were not run.

## 11. Supplementary service experiments (generated: `bench/analyze_extra.py`, `results/summary/extra.json`)

Run after the main campaign, in a separate session (the machine's capacity drifted by about 12 %, so only ratios inside one experiment are compared). Every run started with the machine below 8 % busy.

* **Cost of correctly rounded float parsing (Rust).** The default Rust build deviated by 0.31 cycles in one remaining-life prediction on the C-MAPSS golden trace (JSON library float parsing); the `exact-floats` build passes both golden traces exactly. Capacity at 4 vCPU, five alternating runs: default 59 802 req/s (59 351–60 559), exact 58 648 (49 745–59 137); ratio 0.98 (0.83–0.99), 0.98 (0.97–0.99) without the first run of the session. The cost is about 2 %. The main campaign used the default build.
* **Services with the C-MAPSS model (4 vCPU, 5 runs).** Rust / Java / Python: capacity 76 441 / 63 834 / 5 849 req/s (Rust 13.1× Python, 1.20× Java), peak memory 11 / 292 / 796 MB, steady p99 2.12 / 2.15 / 4.62 ms, burst p99 2.2 / 2.2 / 292 ms. The ranking and ratios equal those of the synthetic model.
* **Rust and Java near saturation (4 vCPU, offered 20 000–65 000 msg/s, 5 runs per cell, 256 connections).** Both have a median latency of 1.2–1.4 ms up to 40 000 msg/s; Rust's p99.9 is 1.6–1.8× lower (not significant after Holm correction over seven levels, smallest attainable p 0.056). Java queues from about 50 000 msg/s (87 % of its capacity; median latency 111 ms, 1.5 s at 55 000, 3.3 s at 60 000); Rust keeps a median ≤ 1.7 ms at 65 000 (95 % of capacity), with p99 of 125–138 ms at 60 000–65 000 from short stalls. Java's garbage collector paused 26–81 times per run for 73–161 ms in total (longest pause 5.4–17.6 ms) and does not explain the queueing. Isolated stalls of hundreds of milliseconds in single runs of both services (Java 40 000 msg/s: 519 ms p99; Rust 50 000: 205 ms) have no identified cause. No request was lost or timed out in any of the 70 runs.
* **Repeat of the 4 vCPU campaign with the exact-float Rust build** (`scripts/rerun_exact.sh`, `results/campaign_exact/`, same offered loads, 5 runs per cell). Ratios reproduce: Rust 1.29× Java (1.07–1.50) and 14.2× Python (11.8–16.5) in capacity, memory 10.6 / 299.7 / 797.4 MB, steady p99 2.14 / 2.18 ms (Rust / Java), burst p99 2.18 / 2.24 ms, longest outage 0.006 / 0.61 / 1.13 s (Rust / Java / Python). The machine was 17–27 % slower in that session (cause not found; same governor), so capacities are 56 509 / 43 788 / 3 981 req/s, and the unchanged offered load was 84 % of Python's capacity (61 % in the first campaign): its steady and burst p99 (36 ms, 2 093 ms) are not comparable with the first campaign.

## 12. Headline campaign and revision experiments (second revision)

Generated from `results/campaign_v2/`, `results/mlp_service/`, `results/drift*/` with `bench/analyze.py`, `bench/key_numbers.py` and `paper/make_paper_assets.py`. Correctly rounded number parsing in Rust (the `exact-floats` feature, now the default), four services (Rust, Java, Python, Python tuned), balanced power profile, kernel 7.0.0-56, every run guarded (no keyboard or mouse input, CPU busy < 12 %, probe within 80 % of its recent 90th percentile); 0 of 220 runs touched, busy fraction before a run at most 0.09.

| 4 vCPU (tree models) | Rust | Java | Python | Python tuned |
|---|---|---|---|---|
| Capacity (requests/s) | 55 115 | 45 807 | 4 238 | 14 007 |
| Capacity at 1 vCPU | 33 045 | 27 047 | 2 289 | 9 814 |
| CPU cost (thousand cycles per request) | 110 | 134 | 1 781 | 500 |
| Peak memory (MB) | 11 | 296 | 334 | 186 |
| Steady p99 (ms) at 2 540 msg/s | 2.23 | 2.38 | 4.60 | 2.92 |
| Burst p99 (ms), base 1 060 msg/s ×6 | 2.33 | 2.58 | 23.0 | 3.24 |
| Burst p99.9 (ms) | 2.65 | 10.3 | 31.9 | 4.93 |
| Longest outage after SIGKILL (s) | 0.011 | 0.64 | 0.73 | 0.28 |

Ratios (other ÷ Rust, 4 vCPU capacity; 95 % bootstrap interval): Java 0.83 (0.81–0.86), Python 0.077 (0.076–0.079), Python tuned 0.25 (0.25–0.26); Holm-adjusted p = 0.024 for all (Cliff's δ = 1).

* **Tuned Python** (`python_service/server_tuned.py`): 4.3 / 3.9 / 3.3× the throughput of the untuned service at 1 / 2 / 4 vCPU (every tuned run above every untuned run). In-process, one message takes 156 µs untuned and 42 µs tuned; model evaluation 117 µs against 19 µs (`results/python_breakdown.json`).
* **CPU budget** (1 / 2 / 4 vCPU, Rust): 33 045 / 44 552 / 55 115 requests/s; divided by the mean clock the speed-ups are 1.90 (two cores) and 2.70 (four vCPU = two cores with SMT).
* **Second model family** (dense networks 87–128–64–1, test AUROC 0.977, RUL MAE 15.3 cycles, `models_mlp/`), 4 vCPU: Rust 47 305, Java 33 421, Python 8 261, Python tuned 13 693 requests/s (Rust 1.42× Java, 5.7× Python, 3.5× tuned).
* **Host variation** (`results/drift_profile`, `results/drift`): in a pilot of 19 capacity runs the Rust capacity ranged 31 216–86 159 requests/s (CV 29 %), the mean clock 1.18–2.39 GHz (Spearman ρ = 0.93); the CPU cost per request was 114 thousand cycles (range 109–117, CV 2 %). The performance power profile did not raise the sustained clock (pilot, weak: median 1.27 GHz in 7 runs against 1.41 GHz in 12 balanced runs, machine partly shared). The fixed-work probe before a run predicted capacity only weakly (ρ = 0.38 in the second series of 16 runs).
* **Sessions** (Rust ÷ Java, Rust ÷ Python): first campaign 1.19, 12.4; repeat with exact parser 1.29, 14.2; headline 1.20, 13.0. The peak memory of the untuned Python service was 795 MB in the first two and 334 MB in the headline campaign with unchanged code and packages (after a reboot into a newer kernel); the cause is unidentified.
