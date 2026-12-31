# The five stacks and the live comparison

The proposal (slides 9–13) compares a **Rust + Svelte** system with the conventional **Python or Java backend with a React or Angular front end**. This part of the repository builds all five complete stacks and compares them, live and under controlled conditions.

| Stack | Backend | Frontend | Backend port in the Arena |
|---|---|---|---|
| Rust + Svelte | `rust/crates/rac-server` (Actix Web) | `stacks/svelte` (Svelte 5) | 9101 |
| Python + React | `python_service/server.py` (aiohttp, NumPy, XGBoost) | `stacks/react` (React 19) | 9102 |
| Python + Angular | the same Python service | `stacks/angular` (Angular 22, zoneless, signals) | 9103 |
| Java + React | `java_service` (Vert.x, Jackson) | the same React app | 9104 |
| Java + Angular | the same Java service | the same Angular app | 9105 |

## What makes the comparison fair

* **One task.** Every backend loads the same exported model and passes the golden-trace conformance test; every frontend renders the same Live view against the same API ([`stacks/CONTRACT.md`](../stacks/CONTRACT.md)): KPI tiles, the fleet ranked by risk (top 60), asset detail with risk and remaining-life charts, throughput chart, alert feed.
* **One data path.** The backend pushes batched updates over Server-Sent Events every 100 ms; each update carries the time at which the sample reached the service.
* **One charting maths.** Scales, ticks and line paths come from one framework-neutral module (`stacks/shared/geometry.ts`, built on d3); each framework only renders the result with its own templating. The data layer (stream, polling, ranking) is also shared (`stacks/shared/live.ts`), so the frameworks differ in what they are meant to differ in: how they apply updates to the page.
* **Idiomatic, not tuned.** React uses hooks and no memoisation; Angular uses standalone components, signals and `OnPush` (the CLI default is zoneless); Svelte 5 uses runes. A tuned version of each could change the gaps.
* **Same measurement code.** Each frontend reports the same metrics through one reporter (`stacks/shared/metrics.ts`).

## Metrics

| Metric | Definition | Side |
|---|---|---|
| Handler p50, p99 | time the service spends on one telemetry message (parse, window, features, two inferences, response), per-second quantiles | backend |
| CPU | CPU cores used by the backend process (`/proc`) | backend |
| Memory | resident set size of the backend | backend |
| Telemetry → screen | median over a batch of *time the framework finished updating the DOM − time the sample reached the service*; includes the 100 ms push batching shared by all stacks (mean 50 ms) | frontend |
| Render | scripting time from receiving a batch to the end of the framework's synchronous DOM flush (`flushSync` in Svelte and React, `ApplicationRef.tick()` in Angular) | frontend |
| Frames per second, long tasks, JS heap | animation frames per second, main-thread tasks over 50 ms, JavaScript heap (long tasks and heap: Chromium only) | frontend |
| First paint, page transfer | navigation timing of the first load | frontend |
| JavaScript size, build time, dependencies, source lines | measured at build time (`stacks/static_metrics.py`) | static |

## Two ways to look at the stacks

1. **Stack Arena** (dashboard tab `#arena`, `make arena`): all five stacks run at once, each fed the same telemetry from its own load generator started at the same instant, and each real dashboard is embedded and reports its own metrics. The Arena includes a "Who is winning" panel: a stack wins a metric only when it beats the runner-up by at least 10 %, closer values are shown as a tie, and wins are counted separately for backend and frontend metrics. It is built to be watched; the five stacks and the page that hosts them share the CPU, so it is not for quoting.
2. **Stack results** (`#stacks`, `make stacks-bench`): one stack at a time, fresh backend and fresh page, backend / browser / load generator pinned to separate CPUs, a warm-up and a 40 s window, five repetitions at two loads (100 and 2 000 messages/s), medians with bootstrap intervals and Mann–Whitney tests. Results: [RESULTS_STACKS.md](RESULTS_STACKS.md).

## Threats to validity

* One browser engine (headless Firefox) in the controlled runs; Chromium-only counters (heap, long tasks) appear only in the live Arena.
* Loopback networking, one machine, one browser session for all runs of a campaign.
* Frameworks are measured as a user of each would write the Live view; tuned code, other component libraries or server-side rendering are not covered.
* The 100 ms batching window of the push stream puts a floor under "telemetry → screen" for every stack; differences smaller than about 10 ms are not meaningful.
* The workload is a small dashboard (60 cards, three charts); heavier pages would change the framework effect.

## Results (controlled measurements, synthetic fleet)

Five repetitions per stack and load; medians; full tables with intervals and tests in [RESULTS_STACKS.md](RESULTS_STACKS.md); figures in the dashboard (`#stacks`). Holm-adjusted Mann–Whitney p-values are within the four comparisons of Rust + Svelte against the other stacks for each metric (with five runs per group the smallest attainable value is 0.032 after adjustment).

| | Rust + Svelte | Python + React | Python + Angular | Java + React | Java + Angular |
|---|---|---|---|---|---|
| Telemetry → screen, light / heavy load (ms) | 55.6 / 56.0 | 55.9 / 56.3 | 55.2 / 55.3 | 55.0 / 53.5 | 48.9 / 51.9 |
| Frontend render, light / heavy (ms) | 0.88 / 1.88 | 1.00 / 1.94 | 0.44 / 1.08 | 0.98 / 1.62 | 0.42 / 0.88 |
| Backend handler p99, light / heavy (ms) | 0.064 / 0.056 | 0.72 / 0.52 | 0.65 / 0.51 | 0.33 / 0.082 | 0.32 / 0.074 |
| Backend CPU, heavy load (cores) | 0.11 | 0.85 | 0.83 | 0.14 | 0.14 |
| Backend memory, heavy load (MB) | 13 | 197 | 197 | 271 | 271 |

| Frontend | JavaScript (kB gzip) | production build (s) | installed dependencies (MB) | application source (lines) |
|---|---|---|---|---|
| Svelte 5 | 32.4 | 1.1 | 52 | 81 |
| React 19 | 82.5 | 1.2 | 70 | 97 |
| Angular 22 | 56.5 | 3.6 | 341 | 150 |

What the measurements support:

1. **The operator sees the same thing on every stack.** Telemetry reaches the screen in 49–56 ms at both loads. About 50 ms of that is the 100 ms batching window of the push stream, which all stacks share, so the stacks are not separable on this metric (no Holm-adjusted p below 0.38). All five hold 60 frames per second and the browser uses the same CPU (about 0.11 cores at 100 messages/s; 0.32–0.45 cores at 2 000 messages/s, no significant difference).
2. **Angular, not Svelte, has the shortest render time.** Applying one batch took 0.42–0.44 ms in Angular (zoneless, signals, `OnPush`), 0.88 ms in Svelte and 0.98–1.00 ms in React at light load, and 0.88–1.08, 1.88 and 1.62–1.94 ms at heavy load. Svelte against Angular is significant (Holm p 0.032–0.048). Svelte against React is not significant at light load (p 0.11) and mixed at heavy load (against Python + React p 0.22; against Java + React p 0.048, where React was faster). The same React app also differed between its two backends (1.94 ms on Python, 1.62 ms on Java at heavy load), which suggests that the size and timing of the update batches, not only the framework, enter the render time. The differences are about one millisecond of a 100 ms update interval and do not reach the operator. Render time here includes a forced synchronous flush in all three frameworks (`flushSync`, `ApplicationRef.tick()`).
3. **Svelte ships the least code.** 32 kB of JavaScript against 56 kB (Angular) and 83 kB (React), gzipped, and the fewest lines of application code (81 against 97 and 150). Angular needs 341 MB of dependencies against 52 MB for Svelte and 70 MB for React, and builds about three times slower.
4. **The backend is where the stacks differ most.** The Rust handler's p99 is 0.06 ms; Python's is 0.5–0.7 ms (9–11× higher, Holm p 0.044) and Java's is 0.32 ms at light load (5×, p 0.044) but 0.07–0.08 ms at heavy load, where the difference from Rust is not significant (1.3–1.5×, p 0.18). At 2 000 messages/s Python used 0.83–0.85 CPU cores against 0.11 for Rust and 0.14 for Java. Java's lower tail at heavy load than at light load is consistent with JIT warm-up in the 50 s runs; this was not tested. Memory: 9–13 MB (Rust), 185–197 MB (Python), 151–271 MB (Java).
5. **Which stack wins depends on the criterion.** Rust + Svelte has the smallest backend footprint (CPU, memory, tail latency against Python) and the smallest download; it does not have the fastest renderer, and the operator-visible latency is equal for all five.

Not measured: Chromium-based browsers in the controlled runs (heap, long tasks), tuned variants of each framework, larger pages, and first paint for Rust + Svelte at heavy load (not recorded in those runs). In the live Arena the stacks share the CPU and the results differ from these.
