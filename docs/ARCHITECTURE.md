# System architecture

This document describes the implementation in this repository and how each part maps to the
architecture proposed at the first RAC meeting (slides 12, 13 and 15).

## 1. Data path

```
 equipment ──► MQTT broker ──► Rust ingestion ──► windowed features ──► inference ──► Actix API ──► Svelte dashboard
 (simulated)   (rac-broker /    (Tokio, per-asset     (87 features,        (XGBoost trees     (REST, SSE,       (health, RUL,
                Mosquitto)       ring buffers)         30-cycle window)     evaluated in Rust)  /metrics)         alerts, benchmarks)
                                                                                                    │
                                                                                                    └─► Prometheus ─► Grafana
```

| Stage | Where | Notes |
|---|---|---|
| Telemetry source | `ml/synth.py`, `rac-loadgen` | Synthetic run-to-failure fleet; the same CSV trace drives every benchmark. |
| Transport | `rust/crates/rac-broker`, `rac-server/src/mqtt.rs` | Topic `rac/<asset>/telemetry`; alerts published to `rac/<asset>/alert`. The benchmark itself uses HTTP so that the three runtimes can be compared on one protocol (see Methodology §3). |
| Ingestion | `rac-core::pipeline` | Validates shape, keeps the last 30 cycles of each asset in a ring buffer, resets the window when the cycle counter does not advance (asset restart). |
| Features | `rac-core::pipeline::features`, reference in `ml/features.py` | Per sensor: last, mean, population std, min, max, least-squares slope; plus the three operating settings. 14 × 6 + 3 = 87 features. |
| Inference | `rac-core::model` | Gradient-boosted tree ensembles exported from XGBoost (classifier: failure within 30 cycles; regressor: remaining useful life, capped at 125). |
| API | `rac-server` | Actix Web (75 s keep-alive). Endpoints below. |
| Dashboard | `dashboard/` | Svelte 5 + Vite with d3 modules for scales, axes and shapes (about 55 kB gzipped: 53.7 kB JavaScript, 1.7 kB CSS). Also builds as a static site for GitHub Pages (`VITE_STATIC=1`). |
| Observability | `/metrics`, `deploy/` | Prometheus text format; Grafana dashboard provisioned from `deploy/grafana`. |

## 2. Wire format

One telemetry sample is one JSON object:

```json
{"asset":"A0007","cycle":57,"op":[0.35,0.61,100.0],"s":[ ... 14 floats ... ]}
```

Response of `POST /v1/ingest`:

```json
{"asset":"A0007","cycle":57,"ready":true,"risk":0.134,"rul":88.2,"alert":"none"}
```

`ready` is `false` until the asset has delivered 30 samples. `alert` is `warn` when
`risk >= warn_threshold` (the F1-optimal threshold on the validation engines) and `critical` when
`risk >= 0.8`. Malformed payloads (invalid JSON or wrong vector length) return HTTP 400 and never
affect the asset state.

## 3. HTTP API of the Rust service

| Method and path | Purpose |
|---|---|
| `POST /v1/ingest` | Ingest one sample, return the prediction. Benchmarked path. |
| `GET /health` | Liveness and number of assets. |
| `GET /metrics` | Prometheus exposition: request counters, alert counters, latency histogram, RSS. |
| `GET /v1/model` | Model metadata (trees, nodes, thresholds, window). |
| `GET /v1/fleet` | Latest prediction of every asset (`--demo`). |
| `GET /v1/assets/{id}/history` | Last 600 predictions of an asset (`--demo`). |
| `GET /v1/stats` | Per-second throughput, p50/p99 handler latency and RSS of the last 10 minutes. |
| `GET /v1/events` | Server-Sent Events: alert transitions (`--demo`). |
| `POST /v1/reset` | Drop all asset state. |

`--demo` switches on the fleet state, history and event stream. The benchmark runs without it so that the
Rust service does exactly the work that the Python and Java services do (parse, window, features, two
inferences, serialise).

`--demo` is also available in the Python and Java services (same API, `/v1/stream` batched push with server timestamps, `/v1/stats` with CPU time) and every service can serve its own frontend with `--static-dir`; the contract is in [`stacks/CONTRACT.md`](../stacks/CONTRACT.md) and the comparison in [STACKS.md](STACKS.md).

## 4. Model export format

`ml/train.py` writes `models/export.json`. Both classifier and regressor use the same schema:

```json
{"objective":"binary:logistic","base_margin":-1.7,"compare":"lt",
 "trees":[{"f":[3,-1,-1],"t":[0.42,0,0],"l":[1,-1,-1],"r":[2,-1,-1],"v":[0,-0.31,0.18]}, ...]}
```

Node arrays are indexed by node id; `f = -1` marks a leaf and `v` holds the leaf value. Evaluation follows
XGBoost: inputs are cast to `float32`, a sample goes left when `x < t`, and the margin is
`base_margin + Σ leaf`. The classifier applies the logistic function. The export is verified against the native booster
inside `train.py` (maximum absolute difference below 1e-5 in probability) and, independently, by the
golden-trace conformance test of every service.

## 5. The three service implementations

All three expose `POST /v1/ingest`, `GET /health` and `GET /metrics` and compute the same function.

| | Rust | Python | Java |
|---|---|---|---|
| Framework | Actix Web 4 (Tokio) | aiohttp 3 (asyncio) | Vert.x 4.5 (Netty event loops) |
| JSON | serde_json | `json` (C accelerated) | Jackson databind |
| State | 64 mutex-protected shards | dict, one process per vCPU | `ConcurrentHashMap`, per-asset monitor |
| Features | scalar loops over a ring buffer | NumPy on a (30, 14) array | scalar loops over a ring buffer |
| Trees | own evaluator (`rac-core`) | XGBoost C++ predictor (`inplace_predict`) | own evaluator |
| Scaling | worker threads | one process per vCPU, assets sharded over ports by the client | event-loop threads |
| Memory model | ownership, no tracing GC | reference counting + cyclic GC | G1 (`-Xms256m -Xmx1g`) |

The Python baseline deliberately uses the library path an engineer would normally choose (NumPy and the
XGBoost predictor). The Rust and Java services evaluate the trees themselves. This is the "established
stack versus Rust stack" comparison the proposal asks for, not a language micro-benchmark; Methodology §6 lists it among the
threats to validity.

## 6. Load generator

`rac-loadgen` is an open-loop generator written for this study:

* every asset follows its own schedule (a fixed period with a random phase); latency is measured from the **intended** send time,
  so a stalled service cannot hide queueing delay (coordinated omission);
* each asset keeps at most one request in flight, which preserves the per-asset ordering that a window model needs;
* profiles: `steady`, `burst` (rate multiplied by `--burst-mult` for `--burst-len` s every `--burst-every` s),
  `fault` (malformed payloads and forced connection resets), `saturate` (closed loop for capacity);
* results are HdrHistogram summaries plus a per-second time series, written as JSON.

## 7. Deployment

`deploy/docker-compose.yml` wires the broker (Mosquitto), the service, the fleet simulator and, behind profiles,
Prometheus, Grafana and Cassandra. The Cassandra schema (`deploy/cassandra/schema.cql`) partitions telemetry and
predictions by asset and day with a 90-day TTL. The benchmarked services keep state in memory; persisting to
Cassandra is configured but not exercised by the experiments (see `LIMITATIONS.md`).
