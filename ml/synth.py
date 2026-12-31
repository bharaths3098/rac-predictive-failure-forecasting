"""Synthetic run-to-failure fleet generator (C-MAPSS-like).

The generator produces multivariate degradation trajectories for a fleet of
machines.  It exists so that the whole pipeline (training, serving, load
testing, dashboards) is reproducible without external downloads.  It is NOT a
substitute for the public benchmarks named in the research proposal
(NASA C-MAPSS, XJTU-SY, the cement-kiln datasets).  All reported numbers that
originate from this generator must be labelled "synthetic".  Loaders for the
real benchmarks live in ``ml/real_data.py``.

Degradation model
-----------------
Each engine has a random useful life ``L`` and a degradation onset ``o``.  A
latent health index ``g(t)`` rises from 0 (healthy) to 1 (failure) after the
onset following a convex (exponential-like) curve.  Sensor ``j`` is

    s_j(t) = base_j + regime_effect_j[r(t)] + unit_offset_j
             + sign_j * amp_j * g(t) + AR(1) noise_j(t)

where ``r(t)`` is the operating regime (persisting for tens of cycles),
``unit_offset`` models unit-to-unit variation, and the amplitudes ``amp_j``
are zero for a subset of sensors (uninformative channels).
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

N_SENSORS = 14
N_OPS = 3
N_REGIMES = 3
SENSOR_NAMES = [f"s{i + 1}" for i in range(N_SENSORS)]
OP_NAMES = [f"op{i + 1}" for i in range(N_OPS)]
RUL_CAP = 125  # piece-wise linear RUL cap commonly used with C-MAPSS


@dataclass(frozen=True)
class FleetSpec:
    """Global (fleet-level) parameters, fixed by the master seed."""

    base: np.ndarray
    regime_effect: np.ndarray  # (N_REGIMES, N_SENSORS)
    regime_ops: np.ndarray  # (N_REGIMES, N_OPS)
    sign: np.ndarray
    amp: np.ndarray
    noise_sd: np.ndarray
    noise_ar: np.ndarray


def make_fleet_spec(seed: int) -> FleetSpec:
    rng = np.random.default_rng(seed)
    base = rng.uniform(-2.0, 2.0, N_SENSORS)
    noise_sd = rng.uniform(0.25, 0.7, N_SENSORS)
    noise_ar = rng.uniform(0.2, 0.7, N_SENSORS)
    # amplitude in units of the noise sd: 4 strong, 6 medium, 2 weak, 2 inert
    snr = np.array([6.0, 5.0, 5.5, 4.5, 3.5, 3.0, 3.0, 2.5, 2.5, 2.0, 1.0, 0.7, 0.0, 0.0])
    rng.shuffle(snr)
    amp = snr * noise_sd
    sign = rng.choice([-1.0, 1.0], N_SENSORS)
    regime_effect = rng.normal(0.0, 1.0, (N_REGIMES, N_SENSORS)) * noise_sd * 1.5
    regime_ops = np.array(
        [[0.0, 0.0, 100.0], [0.35, 0.62, 100.0], [0.70, 0.84, 60.0]]
    ) + rng.normal(0, 0.003, (N_REGIMES, N_OPS))
    return FleetSpec(base, regime_effect, regime_ops, sign, amp, noise_sd, noise_ar)


def simulate_engine(
    spec: FleetSpec,
    rng: np.random.Generator,
    engine_id: int,
    *,
    noise_scale: float = 1.0,
    offset_scale: float = 1.0,
    life_range: tuple[int, int] = (150, 330),
) -> pd.DataFrame:
    life = int(rng.integers(*life_range))
    onset = int(life * rng.uniform(0.25, 0.5))
    t = np.arange(1, life + 1)
    x = np.clip((t - onset) / (life - onset), 0.0, 1.0)
    k = rng.uniform(2.0, 4.0)
    g = (np.exp(k * x) - 1.0) / (np.exp(k) - 1.0)

    # operating regime persists for 20-60 cycles
    regime = np.empty(life, dtype=int)
    i = 0
    while i < life:
        dwell = int(rng.integers(20, 61))
        regime[i : i + dwell] = rng.integers(0, N_REGIMES)
        i += dwell

    unit_offset = rng.normal(0.0, 0.8, N_SENSORS) * spec.noise_sd * offset_scale
    sens_scale = rng.uniform(0.85, 1.15, N_SENSORS)  # per-unit degradation sensitivity

    noise = np.zeros((life, N_SENSORS))
    eps = rng.normal(0.0, 1.0, (life, N_SENSORS))
    for j in range(N_SENSORS):
        a = spec.noise_ar[j]
        sd = spec.noise_sd[j] * noise_scale
        e = eps[:, j] * sd * np.sqrt(1 - a * a)
        for n in range(life):
            noise[n, j] = (a * noise[n - 1, j] if n else 0.0) + e[n]

    sensors = (
        spec.base[None, :]
        + spec.regime_effect[regime]
        + unit_offset[None, :]
        + spec.sign[None, :] * spec.amp[None, :] * sens_scale[None, :] * g[:, None]
        + noise
    )
    ops = spec.regime_ops[regime] + rng.normal(0.0, 0.002, (life, N_OPS))

    df = pd.DataFrame(sensors, columns=SENSOR_NAMES)
    for j, name in enumerate(OP_NAMES):
        df.insert(j, name, ops[:, j])
    df.insert(0, "cycle", t)
    df.insert(0, "engine", engine_id)
    df["rul"] = life - t
    df["health"] = g
    return df


def make_split(
    spec: FleetSpec, seed: int, n: int, first_id: int, **kw
) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    return pd.concat(
        [simulate_engine(spec, rng, first_id + i, **kw) for i in range(n)],
        ignore_index=True,
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default="data/synthetic")
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--train", type=int, default=140)
    ap.add_argument("--val", type=int, default=30)
    ap.add_argument("--test", type=int, default=40)
    ap.add_argument("--shift", type=int, default=30)
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    spec = make_fleet_spec(args.seed)
    nid = 1
    splits = {}
    for name, n, sd, kw in [
        ("train", args.train, args.seed + 1, {}),
        ("val", args.val, args.seed + 2, {}),
        ("test", args.test, args.seed + 3, {}),
        # distribution shift: noisier sensors and larger unit-to-unit spread
        ("test_shift", args.shift, args.seed + 4, {"noise_scale": 1.5, "offset_scale": 2.0}),
    ]:
        df = make_split(spec, sd, n, nid, **kw)
        nid += n
        df.to_csv(out / f"{name}.csv", index=False, float_format="%.6f")
        splits[name] = {"engines": n, "rows": int(len(df))}
        print(f"{name}: {n} engines, {len(df)} rows")
    meta = {
        "generator": "ml/synth.py",
        "seed": args.seed,
        "synthetic": True,
        "n_sensors": N_SENSORS,
        "n_ops": N_OPS,
        "rul_cap": RUL_CAP,
        "splits": splits,
        "note": "Synthetic C-MAPSS-like data. Do not report as real benchmark results.",
    }
    (out / "meta.json").write_text(json.dumps(meta, indent=2))


if __name__ == "__main__":
    main()
