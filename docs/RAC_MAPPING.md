# From the RAC-1 slides to this repository

| Slide | Content | Artefact |
|---|---|---|
| 3 | Title and domain | `README.md` |
| 4 | Problem statement | `METHODOLOGY.md` §1 (hypotheses, decision rules) |
| 5 | Research gap | `METHODOLOGY.md`, `ARCHITECTURE.md` (one pipeline, three runtimes, one protocol) |
| 6–8 | Rust, why Rust | `rust/` workspace; ownership-based state in `rac-core` and the 64-shard state map in `rac-server` |
| 9–11 | Svelte | `dashboard/` (Svelte 5, no chart library); front-end comparison not built (`LIMITATIONS.md`) |
| 12 | Stack comparison | `rust/`, `python_service/`, `java_service/` |
| 13 | Burst traffic and alert delay | `bench/` burst workload, `sim/queue_sim.py` queueing model, burst timeline in the dashboard |
| 14 | RQ1–RQ4 | experiments in `bench/run_experiments.py`; evidence in `RESULTS.md` |
| 15 | Cloud deployment and monitoring | `deploy/` (Dockerfile, compose, Prometheus, Grafana, Cassandra schema) |
| 16 | Datasets | `ml/synth.py`, `ml/real_data.py`, `DATASETS.md` |
| 17 | Four baseline models | `ml/train.py` (logistic regression, random forest, XGBoost, SVM) |
| 18 | Rust literature (ownership, Tokio, Burn, WGPU) | Tokio and Actix in the service; Burn in `rust/burn`; WGPU not evaluated |
| 19 | Seven-step methodology | steps 1–4 `ml/`; steps 5–7 `bench/` and `RESULTS.md` |
| 20 | Possible outcomes | decision rules in `METHODOLOGY.md` §1, applied in `RESULTS.md` |
| 21 | Roadmap | milestones M12 *baseline ready* and M18 *Rust prototype* are met by this artefact for the synthetic setting |
| 22 | Base papers | `LITERATURE_MATRIX.md` |
