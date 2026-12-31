"""Discrete-event queueing model of burst traffic (slide 13: "Burst Traffic and Alert Delay").

The model is a FIFO queue with ``c`` identical servers (the vCPU budget).  Arrivals
follow exactly the open-loop schedule used by the load generator (400 assets with
random phases, rate multiplied by ``burst_mult`` for ``burst_len`` s every
``burst_every`` s).  Service times are log-normal with

    mean  = measured CPU-seconds per request  (saturation test: cpu_cores / throughput)
    cv    = one free parameter per service, calibrated on the *steady* workload p99

The calibrated model is then validated out-of-sample against the measured *burst*
p99.  Two features of the load generator are part of the model because they shape the result: every asset keeps at most one
request in flight (the next message of an asset is sent at the later of its schedule and the previous completion, while
latency is still counted from the scheduled time), and a constant client-side overhead (timer and scheduling
resolution) is calibrated from the measured steady p50.  It is a tool for reasoning about the mechanism (queue build-up during bursts
and drain afterwards); it does not model garbage-collection pauses, GIL handoffs
or kernel scheduling explicitly, so any discrepancy from the measurements points
at effects the simple queue does not capture.
"""
from __future__ import annotations

import heapq
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "results" / "raw"
OUT = ROOT / "results" / "summary"
SERVICES = ["rust", "python", "java"]


def schedules(rate, duration, warmup, burst_mult, burst_every, burst_len, assets, rng):
    """Per-asset scheduled send times of the open-loop generator (burst only after warm-up)."""
    period = assets / rate
    out = []
    for _ in range(assets):
        t, ts = rng.random() * period, []
        while t < duration + warmup:
            ts.append(t)
            rel = t - warmup
            m = burst_mult if (rel >= 0 and (rel % burst_every) < burst_len and burst_mult > 1) else 1.0
            t += period / m
        out.append(ts)
    return out


def simulate(sched, c, mean_s, cv, overhead_s, rng, timeout_s=5.0):
    """FIFO c-server queue; one outstanding request per asset. Returns (scheduled time, latency) arrays."""
    sigma2 = np.log(1 + cv**2)
    mu = np.log(mean_s) - sigma2 / 2
    sd = np.sqrt(sigma2)
    free = [0.0] * c
    heapq.heapify(free)
    ev = [(ts[0], a, 0) for a, ts in enumerate(sched) if ts]
    heapq.heapify(ev)
    t_out, lat = [], []
    while ev:
        t, a, k = heapq.heappop(ev)
        f = heapq.heappop(free)
        done = max(t, f) + rng.lognormal(mu, sd)
        heapq.heappush(free, done)
        ts = sched[a]
        t_out.append(ts[k])
        lat.append(min(done - ts[k], timeout_s) + overhead_s)
        if k + 1 < len(ts):
            heapq.heappush(ev, (max(ts[k + 1], done), a, k + 1))
    return np.array(t_out), np.array(lat)


def pct(lat, arr, warmup, q):
    m = arr >= warmup
    return float(np.percentile(lat[m], q)) if m.any() else float("nan")


def load():
    runs = pd.read_csv(OUT / "runs.csv")
    plan = json.loads((RAW / "plan.json").read_text())
    return runs, plan


def cpu_per_request(runs, s, v):
    g = runs[(runs.stage == "capacity") & (runs.service == s) & (runs.vcpus == v)]
    return float((g.cpu_cores / g.throughput_rps).median())


def sim_cell(rate, mean_s, cv, c, burst, overhead_s, reps=4, duration=20.0, warmup=6.0, mult=1.0, seed=0):
    rng = np.random.default_rng(seed)
    p = {"p50": [], "p99": [], "p999": []}
    for _ in range(reps):
        sched = schedules(rate, duration, warmup, mult, 8.0, 2.0, 400, rng)
        arr, lat = simulate(sched, c, mean_s, cv, overhead_s, rng)
        for k, q in (("p50", 50), ("p99", 99), ("p999", 99.9)):
            p[k].append(pct(lat, arr, warmup, q))
    return {k: float(np.median(v)) * 1e3 for k, v in p.items()}  # ms


def main():
    runs, plan = load()
    res = {"model": "FIFO c-server queue, log-normal service time", "services": {}, "whatif": {}}
    for v in (1, 4):
        r = plan["rates"][str(v)]
        for s in SERVICES:
            mean_s = cpu_per_request(runs, s, v)
            steady = runs[(runs.stage == "steady") & (runs.service == s) & (runs.vcpus == v)]
            burst = runs[(runs.stage == "burst") & (runs.service == s) & (runs.vcpus == v)]
            if steady.empty or burst.empty:
                continue
            target = float(steady.p99_ms.median())
            # client-side overhead: what the steady median shows beyond the pure service time
            overhead = max(float(steady.p50_ms.median()) / 1e3 - mean_s, 1e-4)
            best = None
            for cv in (0.2, 0.35, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0):
                pred = sim_cell(r["steady"], mean_s, cv, v, False, overhead, reps=3, duration=12.0)
                err = abs(np.log(pred["p99"]) - np.log(target))
                if best is None or err < best[0]:
                    best = (err, cv, pred)
            _, cv, pred_steady = best
            pred_burst = sim_cell(r["burst_base"], mean_s, cv, v, True, overhead, mult=6.0, duration=32.0)
            res["services"][f"{s}_c{v}"] = {
                "service": s, "vcpus": v, "cpu_seconds_per_request": mean_s, "calibrated_cv": cv, "client_overhead_ms": overhead * 1e3,
                "utilisation_steady": r["steady"] * mean_s / v, "utilisation_burst_peak": r["burst_base"] * 6 * mean_s / v,
                "steady": {"measured_p99_ms": target, "model_p99_ms": pred_steady["p99"]},
                "burst": {"measured_p50_ms": float(burst.p50_ms.median()), "measured_p99_ms": float(burst.p99_ms.median()),
                          "measured_p999_ms": float(burst.p999_ms.median()),
                          "model_p50_ms": pred_burst["p50"], "model_p99_ms": pred_burst["p99"], "model_p999_ms": pred_burst["p999"]},
            }
            print(f"{s:6s} c={v} cpu/req={mean_s*1e6:7.1f}us cv={cv} rho_burst={r['burst_base']*6*mean_s/v:5.2f} "
                  f"steady p99 meas {target:8.2f} model {pred_steady['p99']:8.2f} | burst p99 meas {burst.p99_ms.median():9.2f} model {pred_burst['p99']:9.2f} ms")
    # what-if: burst intensity sweep at the 4 vCPU budget and a fixed base load
    base = plan["rates"]["4"]["burst_base"]
    for s in SERVICES:
        key = f"{s}_c4"
        if key not in res["services"]:
            continue
        sv = res["services"][key]
        sweep = []
        for mult in (1, 2, 3, 4, 6, 8, 10, 12):
            pr = sim_cell(base, sv["cpu_seconds_per_request"], sv["calibrated_cv"], 4, True, sv["client_overhead_ms"] / 1e3, mult=float(mult), reps=3, duration=24.0)
            sweep.append({"burst_mult": mult, **pr})
        res["whatif"][s] = {"base_rate": base, "sweep": sweep}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "queue_model.json").write_text(json.dumps(res, indent=2))

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    col = {"rust": "#d9480f", "python": "#2563eb", "java": "#15803d"}
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    for k, sv in res["services"].items():
        ax[0].scatter(sv["burst"]["measured_p99_ms"], sv["burst"]["model_p99_ms"], color=col[sv["service"]], marker="o" if sv["vcpus"] == 4 else "^", s=60, label=f"{sv['service']} {sv['vcpus']} vCPU")
    lim = [0.3, 3e5]
    ax[0].plot(lim, lim, "k--", lw=0.8); ax[0].set(xscale="log", yscale="log", xlabel="measured burst p99 (ms)", ylabel="queue-model p99 (ms)", title="Out-of-sample validation")
    ax[0].legend(fontsize=8); ax[0].grid(alpha=0.3, which="both")
    for s, w in res["whatif"].items():
        ax[1].plot([x["burst_mult"] for x in w["sweep"]], [x["p99"] for x in w["sweep"]], marker="o", color=col[s], label=s)
    ax[1].set(yscale="log", xlabel="burst multiplier (2 s every 8 s)", ylabel="model p99 (ms)", title=f"What-if at 4 vCPU, base {base:.0f} msg/s")
    ax[1].legend(); ax[1].grid(alpha=0.3, which="both")
    fig.tight_layout(); fig.savefig(ROOT / "results" / "figures" / "queue_model.png", dpi=150)


if __name__ == "__main__":
    main()
