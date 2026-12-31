# Demonstration script (about 12 minutes)

Preparation (once, before the meeting):

```bash
make setup train build java dashboard
make conformance        # all three services must print PASS
ls results/summary      # benchmark results from `make bench && make analyze`
make demo               # check that http://127.0.0.1:8780 shows live assets, then stop it
```

## 1. Problem and architecture (2 min) — tab *System & evidence*

* Show the data path: equipment → MQTT → Rust ingestion → inference → API → Svelte, with Grafana beside it.
* Point at the implementation-status table. Say which parts are implemented, which are configured only, and that all data are synthetic.

## 2. Live fleet (3 min) — `make demo`, tab *Live fleet*

* The simulator replays 12 held-out engines over MQTT at about 5 cycles per second each, starting at random points of their life.
* Assets appear as their 30-sample window fills; cards are ranked by failure risk. Wait for a *warning* to appear and click the asset:
  the risk curve crosses the warning threshold before the predicted RUL reaches zero.
* Show the throughput tile and the service p99 and RSS tiles: these come from the Rust service itself.
* In a second terminal: `curl -s localhost:8780/metrics | head` and `curl -s localhost:8780/v1/model`.
* Fallback without the service: open `dashboard/dist/index.html` through any static server; the page switches to the recorded replay and says so.

## 2b. Real data in real time (after `make cmapss`)

* `bash scripts/demo_cmapss.sh` replays the real C-MAPSS engines, one reading per engine per second; the banner of the Live tab names the dataset.
* Use `CYCLE_SECONDS=0.2` to watch an engine reach failure within a minute.

## 3. Forecasting models (2 min) — tab *Models*

* Four baselines on identical splits; confidence intervals come from an engine-level bootstrap.
* Be explicit that logistic regression is competitive on this synthetic data and what that means for the model-selection rule.
* Show the parity line: the Rust and Java trees reproduce the native XGBoost predictions.

## 4. Controlled benchmark (4 min) — tab *Benchmarks*

* Explain the control rule: same model, same trace, same load generator, same CPU budget.
* Capacity, then steady-load tail latency, then the burst timeline (shaded bursts), then the fault run with the SIGKILL marker.
* Read the statistics table: ratio, Holm-adjusted p, Cliff's δ. State which outcome of slide 20 each workload falls into, including any workload where Rust is not better.
* Show the *Experimental conditions* block and name the hardware limitation.

## 5. Close (1 min)

* Next steps from `LIMITATIONS.md`: real datasets, cloud repeat, more replicates, MQTT and Cassandra under the same protocol.

## Questions to expect

| Question | Where the answer is |
|---|---|
| Why is Python so much slower — is the test fair? | `ARCHITECTURE.md` §5, `METHODOLOGY.md` §6; the conformance test; per-run CPU use is recorded. |
| Does Rust change the forecast quality? | No: same trees, parity error below 1e-5; quality is a property of the model. |
| Why XGBoost if logistic regression is as good? | `LIMITATIONS.md`; the decision belongs to the real-data stage. |
| Where is Burn? | `rust/burn`, results in `results/burn_metrics.json`; not in the serving path. |
| Why not the real datasets? | `DATASETS.md`; adapter ready, data not yet downloaded. |
