# Dashboard contract shared by all five stacks

Every backend (Rust, Python, Java) exposes the same API and every frontend (Svelte, React, Angular) implements the same Live view against it, so the stacks differ only in the technology.

## Backend API (demo mode, `--demo`)

| Endpoint | Content |
|---|---|
| `POST /v1/ingest` | one telemetry sample (see `docs/ARCHITECTURE.md` §2); the benchmarked path, unchanged |
| `GET /v1/model` | model metadata: `dataset`, `synthetic`, `window`, `warn_threshold`, `critical_threshold`, `runtime` |
| `GET /v1/fleet` | latest prediction of every asset |
| `GET /v1/assets/{id}/history` | last 600 predictions `{cycle, risk, rul}` |
| `GET /v1/stats` | per-second samples `{t, rps, errors, p50_us, p99_us, rss_mb, cpu_s, assets}` |
| `GET /v1/stream` | Server-Sent Events: `data: {"t": <emit time, epoch ms>, "updates": [{asset, cycle, ready, risk, rul, alert, ingest_ms}]}` batched every 100 ms; `ingest_ms` is the epoch time (ms, fractional) at which the sample reached the service |
| `GET /v1/events` | Server-Sent Events: alert transitions |
| `GET /` | the stack's own frontend (static files) |

## Frontend behaviour (Live view)

KPI tiles (assets, critical, warning, mean risk, ingest rate, service p99, memory); fleet cards ranked by risk (top 60); asset detail with risk and RUL charts;
alert feed. Charts are drawn with d3 scales and shapes in all three frameworks so that the charting maths is identical.

## Metrics reported by every frontend

When embedded in the Stack Arena (or with `?metrics=1`) a frontend posts to `window.parent` messages
`{type: "rac-metrics", stack, e2e_ms, paint_ms, render_ms, render_mean_ms, updates, heap_mb, long_tasks, fps}` after every applied batch (once per second):

* `e2e_ms` — median over the batch of `now − ingest_ms` taken when the framework has flushed its DOM update (telemetry arrival at the service → screen content updated; works in hidden frames);
* `paint_ms` — the same measured after the next painted frame (absent when the frame is never painted, e.g. off-screen);
* `render_ms` — JavaScript time from receiving the batch to the end of the framework's DOM update;
* `heap_mb` — `performance.memory.usedJSHeapSize` where available;
* `long_tasks` — count of main-thread tasks > 50 ms in the window; `fps` — animation frames per second.
