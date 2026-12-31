# Screenshots of the dashboard

Full-page captures of the console (dark theme), taken with `scripts/capture_screenshots.py` against the running Stack Arena (`bash scripts/arena.sh`) on the development laptop. All data are from the synthetic fleet unless a caption says NASA C-MAPSS. The numbers in the images are the ones in the documents; the controlled results, not the live Arena, are the ones to quote.

| Image | What it shows |
|---|---|
| [01_live_fleet.png](screenshots/01_live_fleet.png) | **Live fleet.** 100 assets replayed by the load generator; ranked failure risk, alert levels, asset detail (risk and remaining-life curves), throughput and alert feed. |
| [02_stack_arena_live.png](screenshots/02_stack_arena_live.png) | **Stack Arena (live).** Five stacks fed the same telemetry; "who is winning" panel with the 10 % tie rule, live scoreboard, time series. All five dashboards were rendered in one headless Firefox page at about 12 frames per second, so the *frontend* readings are inflated compared with the controlled runs. The backend rows are representative. |
| [03_stack_results.png](screenshots/03_stack_results.png) | **Stack results (controlled).** One stack at a time, five runs each, heavy load shown: frontend build metrics, operator-experience and backend-cost charts with 95 % intervals, full table, reading notes. |
| [04_ml_frameworks.png](screenshots/04_ml_frameworks.png) | **ML frameworks.** The same network in Burn, PyTorch, TensorFlow, NumPy and Java: identical accuracy, training time, memory, installed size, serving latency. |
| [05_service_benchmarks.png](screenshots/05_service_benchmarks.png) | **Service benchmarks.** Rust, Python and Java services: capacity, steady load, burst traffic, fault and restart, statistical comparison, queueing model. |
| [06_models_synthetic.png](screenshots/06_models_synthetic.png) | **Models, synthetic fleet.** Four baseline classifiers, remaining-life models, dropout robustness, feature importance, Burn MLP against the XGBoost trees. |
| [07_models_cmapss.png](screenshots/07_models_cmapss.png) | **Models, real NASA C-MAPSS FD001** (shift: FD003). |
| [08_system_and_evidence.png](screenshots/08_system_and_evidence.png) | **System and evidence.** Architecture, implementation status, research questions, limits. |
| [09_stack_rust_svelte.png](screenshots/09_stack_rust_svelte.png) ... [13_stack_java_angular.png](screenshots/13_stack_java_angular.png) | **The five stacks' own dashboards**, each served by its backend (ports 9101–9105): the same Live view in Svelte, React and Angular over Rust, Python and Java services. |
