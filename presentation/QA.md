# Questions to expect, and the supported answers

| Question | Answer | Where |
|---|---|---|
| Is the Python baseline fair? | It is the stack an engineer would normally build (aiohttp, NumPy, XGBoost's C++ predictor), one process per vCPU, one thread per process. It computes the same function (conformance test). Its CPU cost per request is 370–730 µs against 25–70 µs for the others; part of that is two XGBoost calls per message, so the result is about the stack, not the language alone. | `docs/METHODOLOGY.md` §6 |
| Why does Rust not win on latency against Java? | At 10–20 % CPU load both are limited by the measurement chain (about 1.1 ms median). Capacity, CPU, memory and restart separate them. The test that would separate their tails (offered load 58 000–68 000 req/s with GC logs) has not been run. | `docs/RESULTS.md` §3, §4 |
| Is 10 MB against 290 MB a fair memory comparison? | Partly a configuration effect: the JVM starts with a 256 MB heap. The Python figure is four worker processes of about 200 MB. The result stands as the footprint of each deployment as configured. | `docs/RESULTS.md` §6 |
| Does Rust change forecast accuracy? | No. Same trees, parity 2×10⁻¹⁶ against the reference. Accuracy is a property of the model and the data. | `docs/RESULTS.md` §7 |
| Why XGBoost if logistic regression is as good? | On the synthetic data the generator is near-linear. XGBoost is the proposal's main tabular model and the case where serving cost matters; the choice is to be revisited on real data using the slide-17 rule. | `docs/LIMITATIONS.md` |
| Where is Burn? | Trained and evaluated in `rust/burn`; same AUROC as the trees; not in the serving path (the services evaluate exported XGBoost trees). | `results/burn_metrics.json` |
| Why synthetic data for the benchmark? | To make the pipeline and the systems benchmark reproducible and independent of dataset access; the message size and model size that drive the systems results are the same for the real data. The forecasting models were also run on real NASA C-MAPSS FD001/FD003. | `docs/DATASETS.md`, `docs/RESULTS.md` §10 |
| Do the real-data results beat the literature? | Not compared: published C-MAPSS numbers have not been verified against their sources here. Last-window RMSE of XGBoost is 13.65 cycles, NASA score 271 (FD001 test, 100 engines). | `docs/RESULTS.md` §10 |
| Why does logistic regression fail on FD003? | Not diagnosed. It is 0.998 AUROC on FD001 and 0.428 on FD003, while the tree models transfer. | `docs/RESULTS.md` §10 |
| How many runs? Is it significant? | Five independent service starts per cell; Mann–Whitney with Holm within the two baseline comparisons of each metric (smallest attainable p 0.016). Effect sizes and ratio intervals are reported; ten runs recommended. | `docs/METHODOLOGY.md` §5 |
| Can I reproduce it? | Data, models and analysis reproduce byte-for-byte (`scripts/verify_repro.py`); a fresh campaign is checked by ratios (`bench/check_reproduction.py`). | `docs/REPRODUCIBILITY.md` |
| Was anything discarded? | A first campaign (idle-connection timeout artefact) and one fault run that overlapped a laptop suspend; both archived and documented. | `docs/RESULTS.md` §9 |
| Is this deployable on AWS or Azure? | A Dockerfile and compose file exist but were not run or deployed. | `docs/LIMITATIONS.md` |
