"""From-scratch MLP in NumPy (the 'Python algorithm' of the comparison): forward pass, backpropagation and Adam written out explicitly, float32."""
import argparse
import sys
import time

t_import0 = time.perf_counter()
import common as C

C.threads_env()
import numpy as np

import_s = time.perf_counter() - t_import0


def forward(P, x):
    (w1, b1), (w2, b2), (w3, b3) = P
    z1 = x @ w1.T + b1
    a1 = np.maximum(z1, 0)
    z2 = a1 @ w2.T + b2
    a2 = np.maximum(z2, 0)
    z3 = a2 @ w3.T + b3
    return z1, a1, z2, a2, z3[:, 0]


def sigmoid(z):
    return (1.0 / (1.0 + np.exp(-z))).astype(np.float32)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    wd = C.work_dir(a.dataset, a.seed)
    data = C.standardise(a.dataset)
    xtr, ytr = data["train"][0], data["train"][1].astype(np.float32)
    xev, sizes = C.eval_matrix(data)
    P = [[w.copy(), b.copy()] for w, b in C.load_init(wd)]
    perms = C.load_perms(wd)
    m = [[np.zeros_like(w), np.zeros_like(b)] for w, b in P]
    v = [[np.zeros_like(w), np.zeros_like(b)] for w, b in P]
    base_rss = C.rss_mb()
    clock, probs, t = C.Clock(), [], 0
    for ep in range(C.EPOCHS):
        perm = perms[ep]
        for s in range(0, len(perm), C.BATCH):
            clock.start()
            idx = perm[s : s + C.BATCH]
            x, y = xtr[idx], ytr[idx]
            B = len(idx)
            z1, a1, z2, a2, z3 = forward(P, x)
            dz3 = ((sigmoid(z3) - y) / B)[:, None].astype(np.float32)
            g = [None] * 3
            g[2] = (dz3.T @ a2, dz3.sum(0))
            dz2 = (dz3 @ P[2][0]) * (z2 > 0)
            g[1] = (dz2.T @ a1, dz2.sum(0))
            dz1 = (dz2 @ P[1][0]) * (z1 > 0)
            g[0] = (dz1.T @ x, dz1.sum(0))
            t += 1
            c1, c2 = 1.0 - C.B1**t, 1.0 - C.B2**t
            for li in range(3):
                for k in range(2):
                    gr = g[li][k]
                    m[li][k] = C.B1 * m[li][k] + (1 - C.B1) * gr
                    v[li][k] = C.B2 * v[li][k] + (1 - C.B2) * gr * gr
                    P[li][k] = P[li][k] - C.LR * (m[li][k] / c1) / (np.sqrt(v[li][k] / c2) + C.EPS)
            clock.stop()
        clock.end_epoch()
        probs.append(sigmoid(forward(P, xev)[4]))

    # serving cost of the trained network
    xt = data["test"][0]
    lat = []
    for i in range(3000):
        r = xt[i % len(xt) : i % len(xt) + 1]
        t0 = time.perf_counter(); forward(P, r); lat.append((time.perf_counter() - t0) * 1e6)
    best = 0.0
    for _ in range(5):
        t0 = time.perf_counter(); forward(P, xt[:4096]); best = max(best, 4096 / (time.perf_counter() - t0))
    timing = {"impl": "numpy", "version": np.__version__, "train_seconds": clock.total, "epoch_seconds": clock.epochs, "import_seconds": import_s,
              "peak_rss_mb": C.peak_rss_mb(), "baseline_rss_mb": base_rss, "infer_single_us_p50": C.percentile(lat, 50),
              "infer_single_us_p99": C.percentile(lat, 99), "infer_batch_rows_per_s": best, "params": 87 * 128 + 128 + 128 * 64 + 64 + 65,
              "sizes": sizes}
    C.finish(__import__("pathlib").Path(a.out), np.stack(probs), timing)


if __name__ == "__main__":
    main()
