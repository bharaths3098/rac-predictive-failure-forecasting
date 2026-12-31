# Datasets

Slide 16 proposes a mixed dataset strategy: two cement-process datasets for domain evidence and two established
benchmarks for method comparison. This file records what the repository does with each of them today.

| Dataset | Role in the study | Status in this repository |
|---|---|---|
| Synthetic fleet (`ml/synth.py`) | Drives every systems experiment and the end-to-end demonstration | **Used for all reported results.** Deterministic (seed 2026), 240 engines in four asset-disjoint splits. |
| NASA C-MAPSS | RUL benchmark for model comparison | **Used for FD001 (train, validation, test) with FD003 as the shifted set**; results in RESULTS.md §10. The data files are not redistributed in this repository (download them from NASA; `make cmapss`). FD002 and FD004 not run. |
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

1. Download the *Turbofan Engine Degradation Simulation Data Set* from the NASA Prognostics Data Repository
   (https://www.nasa.gov/ames/intelligent-systems/pcoe-2/pcoe-data-set-repository/; check the current download link and the data terms).
   The converter accepts the downloaded zip as it is, including a zip that contains `CMAPSSData.zip`, or the extracted folder.
2. Convert, train and export in one step (the synthetic models and results are not touched; output goes to `data/cmapss_fd001/` and `runs/cmapss_fd001/`):

```bash
make cmapss SRC=~/Downloads/<downloaded file>.zip
```

   which runs `ml/real_data.py cmapss --subset FD001 --shift-subset FD003`, then `ml/train.py` on the converted data, then the analysis, so that the Models tab of the console
   gets a second dataset switch.

The adapter keeps the 14 sensors that carry signal in FD001 (2, 3, 4, 7, 8, 9, 11, 12, 13, 14, 15, 17, 20, 21), maps the three operating
settings to `op1`–`op3`, splits the official training engines 80/20 into train and validation by engine, and rebuilds window-level RUL
labels for the official test engines from the published final-RUL file. Because the schema (14 sensors, 3 settings) is unchanged,
the services and the load generator need no modification. The official test engines end before failure, so their windows contain few positive labels; the validation engines run to failure.

## Real-time replay

The load generator paces every engine on its own clock, so the dataset behaves like a live fleet:

```bash
bash scripts/demo_cmapss.sh                                   # one reading per engine per second (real time)
CYCLE_SECONDS=0.2 bash scripts/demo_cmapss.sh                 # five times faster
SPLIT=test bash scripts/demo_cmapss.sh                        # official test engines instead of the run-to-failure validation engines
```

Each C-MAPSS engine becomes one asset named `E<engine id>` and publishes its cycles in order over MQTT (`rac/E<id>/telemetry`), starting at a random point of its life; the service windows the samples, predicts risk and remaining life,
and the console ranks the fleet. A C-MAPSS cycle is a flight, not a time interval, so "real time" means one cycle per `CYCLE_SECONDS` of wall-clock time. The same flags work with HTTP:
`rac-loadgen --data data/cmapss_fd001/val.csv --assets 0 --asset-from-engine --cycle-seconds 1`.

To stream from a physical sensor instead, publish the same JSON message to `rac/<asset>/telemetry` on the broker (see `docs/ARCHITECTURE.md` §2). The model must be trained on the sensors you actually have: replace the converter step by a loader for your data in the same CSV schema.

Reference for the benchmark (as given in the readme of the NASA download): A. Saxena, K. Goebel, D. Simon and N. Eklund, "Damage Propagation Modeling for Aircraft Engine Run-to-Failure Simulation",
Proceedings of the 1st International Conference on Prognostics and Health Management (PHM08), Denver CO, October 2008.

## Ethics and governance

Only synthetic and public data are used (NASA C-MAPSS is a public NASA dataset; check its current terms before redistributing it). Industrial partner data must not be added before access, ethics and governance requirements
are satisfied (as stated in the speaker notes of slide 16).
