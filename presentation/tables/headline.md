# Headline results (medians of five runs; synthetic fleet)

|   vCPU | Measure                          |     Rust |     Java |   Python |
|-------:|:---------------------------------|---------:|---------:|---------:|
|      4 | Saturation throughput (req/s)    | 68137    | 57399    |  5481    |
|      4 | Peak memory (MB)                 |    10    |   302    |   794    |
|      4 | Steady-load p99 (ms)             |     2.13 |     2.18 |     4.13 |
|      4 | Steady-load CPU (cores)          |     0.19 |     0.23 |     1.98 |
|      4 | Burst p99 (ms)                   |     2.1  |     2.3  |   286.7  |
|      4 | Burst p99.9 (ms)                 |     2.3  |     4.4  |   310.5  |
|      4 | Longest outage after SIGKILL (s) |     0.01 |     0.6  |     0.93 |
|      1 | Saturation throughput (req/s)    | 39998    | 31146    |  2704    |
|      1 | Peak memory (MB)                 |    10    |   267    |   185    |
|      1 | Steady-load p99 (ms)             |     2.16 |     2.31 |     4.04 |
|      1 | Steady-load CPU (cores)          |     0.07 |     0.12 |     0.56 |
|      1 | Burst p99 (ms)                   |     2.1  |     3.5  |   316.4  |
|      1 | Burst p99.9 (ms)                 |     3    |    10.7  |   330.8  |

Source: `results/summary/summary.csv`. Intervals, ratios and p-values: `docs/RESULTS_TABLES.md`.
