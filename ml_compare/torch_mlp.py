"""PyTorch MLP trained with the shared protocol."""
import argparse
import time
from pathlib import Path

t_import0 = time.perf_counter()
import common as C

C.threads_env()
import numpy as np
import torch
import torch.nn.functional as F

torch.set_num_threads(1)
torch.set_num_interop_threads(1)
import_s = time.perf_counter() - t_import0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    wd = C.work_dir(a.dataset, a.seed)
    data = C.standardise(a.dataset)
    xtr = torch.from_numpy(data["train"][0]); ytr = torch.from_numpy(data["train"][1].astype(np.float32))
    xev_np, sizes = C.eval_matrix(data)
    xev = torch.from_numpy(xev_np)
    model = torch.nn.Sequential(torch.nn.Linear(C.NF, C.H1), torch.nn.ReLU(), torch.nn.Linear(C.H1, C.H2), torch.nn.ReLU(), torch.nn.Linear(C.H2, 1))
    with torch.no_grad():
        for lin, (w, b) in zip([model[0], model[2], model[4]], C.load_init(wd)):
            lin.weight.copy_(torch.from_numpy(w)); lin.bias.copy_(torch.from_numpy(b))
    opt = torch.optim.Adam(model.parameters(), lr=C.LR, betas=(C.B1, C.B2), eps=C.EPS)
    perms = C.load_perms(wd)
    base_rss = C.rss_mb()
    clock, probs = C.Clock(), []
    for ep in range(C.EPOCHS):
        model.train()
        perm = torch.from_numpy(perms[ep].astype(np.int64))
        for s in range(0, len(perm), C.BATCH):
            clock.start()
            idx = perm[s : s + C.BATCH]
            loss = F.binary_cross_entropy_with_logits(model(xtr[idx])[:, 0], ytr[idx])
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
            clock.stop()
        clock.end_epoch()
        model.eval()
        with torch.inference_mode():
            probs.append(torch.sigmoid(model(xev)[:, 0]).numpy().copy())

    xt = torch.from_numpy(data["test"][0])
    lat = []
    with torch.inference_mode():
        for i in range(3000):
            r = xt[i % len(xt) : i % len(xt) + 1]
            t0 = time.perf_counter(); model(r); lat.append((time.perf_counter() - t0) * 1e6)
        best = 0.0
        for _ in range(5):
            t0 = time.perf_counter(); model(xt[:4096]); best = max(best, 4096 / (time.perf_counter() - t0))
    timing = {"impl": "pytorch", "version": torch.__version__, "train_seconds": clock.total, "epoch_seconds": clock.epochs, "import_seconds": import_s,
              "peak_rss_mb": C.peak_rss_mb(), "baseline_rss_mb": base_rss, "infer_single_us_p50": C.percentile(lat, 50),
              "infer_single_us_p99": C.percentile(lat, 99), "infer_batch_rows_per_s": best, "params": sum(p.numel() for p in model.parameters()), "sizes": sizes}
    C.finish(Path(a.out), np.stack(probs), timing)


if __name__ == "__main__":
    main()
