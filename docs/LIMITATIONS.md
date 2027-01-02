# Limitations and status

This file states plainly what the artefact does and does not establish.

## What is measured, and what is not

* **The systems results and the main model comparison come from a synthetic fleet.** They demonstrate the pipeline and the
  measurement method and are not evidence about real equipment. Real-data results exist only for NASA C-MAPSS FD001 (with FD003 as a shifted set, RESULTS.md §10);
  XJTU-SY and the cement datasets are not integrated, FD002 and FD004 were not run. The services were also measured with the C-MAPSS model (RESULTS §11).
* **The model that wins on the synthetic data is the simplest one.** Logistic regression matches or beats the tree models
  because the generator's degradation is close to linear in the window features. The served model is XGBoost because the proposal names it as the
  main tabular model and because tree ensembles are the case where a serving-stack comparison is most informative. On real data the ranking may differ;
  the selection rule of slide 17 ("smallest model that meets the accuracy target") is a decision to take once real data are in.
* **Hardware.** The benchmark ran on one laptop CPU (i7-1165G7) under a power-saving governor, with the load generator on the same
  machine. Relative comparisons between services are meaningful under that protocol; absolute numbers will differ on a cloud instance.
* **Replicates.** Five independent runs per cell. With five runs the smallest attainable p-value is 0.0079; intervals for some burst cells are wide (one slow Python run). Use `--reps 10` for the thesis.
* **Loads that discriminate Rust from Java.** The burst and steady loads were set relative to the slowest service (Python), so Rust and Java ran at 10–14 % of their CPU budget and their latencies are indistinguishable from the measurement floor (about 1.1 ms median). The experiment that would locate their limits, an open-loop ramp between 58 000 and 68 000 requests/s with GC logging, has not been run.
* **JVM memory.** The Java figure includes the 256 MB initial heap (`-Xms256m`); a smaller initial heap was not tried.
* **Fault stage.** CPU use is not reported (the sampler follows the killed process) and the readiness time of Rust is limited by the 50 ms polling interval.
* **Machine suspend.** One fault run overlapped a nine-hour laptop suspend and was repeated (see RESULTS.md §9).

## Component status

| Component (slides 12, 15) | Status |
|---|---|
| Rust ingestion, features, tree inference, Actix API | Implemented, tested, benchmarked |
| MQTT ingestion | Implemented with a minimal in-repo broker (QoS 0) and a rumqttc client; exercised end to end in the demo. **Not** part of the Rust/Python/Java comparison (HTTP is). Mosquitto is configured in docker-compose but was not started in the development environment. |
| Burn | An MLP is trained and evaluated in Burn 0.22 on the CPU backend (`rust/burn`) and compared with the XGBoost trees on quality and serving cost. **Burn is not in the serving path**; the services evaluate exported XGBoost trees. Training XGBoost itself in Rust is not attempted. |
| WGPU / GPU | Not evaluated. |
| Cassandra | Schema and compose profile only. The benchmarked services hold state in memory; no experiment measures Cassandra writes. |
| Grafana | Dashboard and data source are provisioned from files and read the service's Prometheus metrics (request rate, in-handler latency, memory, alerts, assets). Not started in the development environment (images not pulled). The MQTT-lag and model-drift panels mentioned in the slide notes are **not** implemented. |
| Svelte dashboard | Implemented with d3; verified in a browser against the live service, in the recorded-replay mode and as the static GitHub Pages build served from a sub-path. A React or Angular counterpart for the Svelte comparison (slides 9–11) is **not** built, so no front-end performance claim is made. |
| Cloud deployment (AWS or Azure) | Dockerfile and compose file only; not deployed. |
| Multi-tenancy, authentication, TLS | Not implemented. |

## Stack and framework comparisons

* The controlled stack measurements use headless Firefox only; heap and long-task figures exist only in the live Arena (Chromium-based browsers). All stacks share a 100 ms push-batching window, which floors "telemetry → screen".
* The Svelte, React and Angular frontends are one small view (fleet cards and three charts) written idiomatically and not tuned; results do not carry over to large applications or to tuned code.
* The Java ML algorithm is plain loops without vectorisation or a numerical library, so its training time says how costly naive code is, not what the JVM can do (DJL, Deeplearning4j or the Vector API were not evaluated).
* The ML comparison uses one small network (19 585 parameters), CPU only, one thread. It says nothing about GPUs, larger models, convolutional or recurrent layers, or Burn's other backends. PyTorch and TensorFlow were installed as CPU wheels; TensorFlow runs in its own environment because 2.22 does not import with NumPy 2.6.
* The live Arena runs five stacks and their five dashboards on one machine and is for demonstration, not for quotation.

## Known simplifications

* One HTTP request per sample, no batching.
* Per-asset state is lost when a service restarts; assets need 30 samples to become ready again. The fault experiment measures that gap.
* The Python baseline uses one process per vCPU with client-side sharding of assets over ports, standing in for consistent-hash routing in front of the workers.
* JVM and Python tuning is fixed and modest (documented in `METHODOLOGY.md` §6).

## Suggested next steps for the thesis

1. Repeat the campaign on a cloud instance with a fixed CPU frequency and at least ten replicates.
2. Add C-MAPSS FD001–FD004 results using the existing adapter, then XJTU-SY and the cement datasets.
3. Add a Spring Boot or FastAPI variant to test sensitivity to the framework choice.
4. Measure the Cassandra write path and the MQTT path under the same open-loop protocol.
5. Build the equivalent React dashboard and measure the front end (bundle size, time to interactive, update cost).

## Added in the second revision

* **Host variation.** The host is a laptop whose clock falls from about 2.4 GHz to 1.2–1.6 GHz under sustained load on all eight threads; throughput is comparable only within a session, and the headline campaign reports the CPU cost per request in cycles next to requests per second. The performance power profile did not help in a pilot that was partly shared with other work. No campaign was run on a second machine or a cloud instance.
* **SMT.** The 4 vCPU budget is two physical cores with both hardware threads; the speed-up from 2 to 4 vCPU mixes a doubling of threads with SMT sharing.
* **Tuned Python.** Only the packages the untuned service already uses were used (no uvloop, orjson, compiled tree evaluators or ONNX runtime). Rust and Java were not tuned beyond their defaults.
* **Python memory.** The peak memory of the untuned Python service at 4 vCPU differs between sessions (795 MB in the first two, 334 MB in the headline campaign) with the same code; cause not identified.
* **Models.** Two model families (tree ensembles, small dense networks) on CPU; no larger or recurrent networks and no accelerators.
