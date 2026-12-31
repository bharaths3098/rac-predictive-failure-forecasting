---
name: rac-add-stack
description: How to add a new backend/frontend stack or ML framework to the RAC comparison so it is measured under the same protocol.
---

# Adding a stack or framework

* Backend: implement `POST /v1/ingest`, `GET /health`, `/metrics` and the dashboard API (`/v1/fleet`, `/v1/assets/{id}/history`, `/v1/stats`, `/v1/events`) exactly as in `rust/crates/rac-server`; load `models/export.json`; pass `bench/conformance.py`.
* Frontend: implement the Live view from the shared contract in `stacks/CONTRACT.md`, report render metrics through the `rac-metrics` message, build with a pinned lockfile.
* ML framework: same architecture, hyper-parameters, data files and seeds as `ml_compare/PROTOCOL.md`; write probabilities for val/test/shift in the common format; never compute metrics inside the framework.
* Register it in the harness, add it to the Arena dashboard, update docs/RESULTS.md and the manifest.
