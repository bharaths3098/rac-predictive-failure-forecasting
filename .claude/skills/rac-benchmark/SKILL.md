---
name: rac-benchmark
description: Run or verify the RAC controlled benchmarks (service stacks, ML frameworks) so readings are accurate and reproducible. Use before measuring anything or when a result looks odd.
---

# Running accurate benchmarks in this repository

1. Machine state: keep it idle and awake (`systemd-inhibit --what=sleep:idle`), no builds in parallel; record `results/raw/env.json` (governor, versions).
2. Same function first: `make conformance` for services; for ML, the common evaluator in `ml_compare/evaluate.py` scores every framework from saved probabilities.
3. Fixed seeds, fresh process per run, pinned CPUs (`taskset`), warm-up excluded, interleaved/shuffled order, at least 5 runs per cell.
4. Analyse with `bench/analyze.py` (Mann-Whitney, Cliff's delta, Holm within the two-baseline family, bootstrap CIs). Never report a single run.
5. Archive contaminated runs (suspend, crash) under `results/archive/` and say so in docs/RESULTS.md.
6. After changes: `python scripts/make_manifest.py && python scripts/verify_repro.py`.
