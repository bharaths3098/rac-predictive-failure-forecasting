# Datasets

Slide 16 proposes a mixed dataset strategy: two cement-process datasets for domain evidence and two established
benchmarks for method comparison. This file records what the repository does with each of them today.

| Dataset | Role in the study | Status in this repository |
|---|---|---|
| Synthetic fleet (`ml/synth.py`) | Drives every systems experiment and the end-to-end demonstration | **Used for all reported results.** Deterministic (seed 2026), 240 engines in four asset-disjoint splits. |
| NASA C-MAPSS | RUL benchmark for model comparison | Adapter written and unit-tested on the file layout (`ml/real_data.py cmapss`); the data files are not in the repository and no C-MAPSS result is reported. |
| XJTU-SY bearings | Cross-condition RUL and robustness | Not integrated. Raw vibration needs a feature-extraction stage (spectral and time-domain statistics per snapshot) before it fits the window schema. |
| Cement kiln head temperature (public DOI, CC BY 4.0) | Primary domain data | Not integrated. The task there is soft-sensor regression rather than failure forecasting, so it needs its own target definition. |
| Cement calcination time series | Secondary domain data | Not integrated. Publication pending according to the slide; access and governance have to be settled first. |

## Synthetic generator

Each engine has a random life between 150 and 330 cycles and a degradation onset at 25–50 % of its life.
A latent health index rises from 0 to 1 along a convex curve; every sensor is a base level plus operating-regime effects,
unit-to-unit offsets, a signed multiple of the health index and AR(1) noise. Of the 14 sensors, four are strongly informative,
six moderately, two weakly and two carry no degradation signal. Operating regimes persist for 20–60 cycles.
The generator exists to make the pipeline reproducible and to give the services realistic message shapes; it is not a model of any
real machine and results on it say nothing about industrial accuracy.

Splits (all by engine, never by window):

| Split | Engines | Windows | Purpose |
|---|---|---|---|
| train | 140 | 29 445 | model fitting |
| val | 30 | 6 181 | early stopping, alert threshold |
| test | 40 | 8 550 | reported quality and the load-test message trace |
| test_shift | 30 | 6 516 | 1.5× sensor noise, 2× unit-to-unit spread (robustness) |

## Using the real C-MAPSS data

1. Download `CMAPSSData.zip` from the NASA Prognostics Data Repository (check the current download page and the data terms).
2. Convert, train and serve:

```bash
python ml/real_data.py cmapss --src ~/Downloads/CMAPSSData.zip --subset FD001 --shift-subset FD003 --out data/cmapss_fd001
python ml/train.py --data data/cmapss_fd001 --out runs/cmapss_fd001
cp runs/cmapss_fd001/models/*.json models/        # serve the new model; restart the services
```

The adapter keeps the 14 sensors that carry signal in FD001 (2, 3, 4, 7, 8, 9, 11, 12, 13, 14, 15, 17, 20, 21), maps the three operating
settings to `op1`–`op3`, splits the official training engines 80/20 into train and validation by engine, and rebuilds window-level RUL
labels for the official test engines from the published final-RUL file. Because the schema (14 sensors, 3 settings) is unchanged,
the services and the load generator need no modification.

Reference for the benchmark: A. Saxena, K. Goebel, D. Simon and N. Eklund, "Damage propagation modeling for aircraft engine run-to-failure simulation",
International Conference on Prognostics and Health Management, 2008. (Verify the details against the original before citing.)

## Ethics and governance

Only synthetic and public data are used. Industrial partner data must not be added before access, ethics and governance requirements
are satisfied (as stated in the speaker notes of slide 16).
