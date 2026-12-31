"""Build-time metrics of the three frontends: JavaScript size, build time, installed dependencies, source lines.

    python stacks/static_metrics.py            # writes results/stacks/static.json and dashboard/public/data/stack_static.json
"""
import gzip
import json
import statistics
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
S = ROOT / "stacks"
APPS = {"svelte": ("npm run build", S / "svelte/dist"), "react": ("npm run build", S / "react/dist"), "angular": ("npx ng build", S / "angular/dist/browser")}
SRC_EXT = {".svelte", ".jsx", ".js", ".ts", ".html", ".css", ".tsx"}


def du_mb(p):
    return float(subprocess.run(["du", "-sm", str(p)], capture_output=True, text=True).stdout.split()[0])


def loc(p):
    n = 0
    for f in p.rglob("*"):
        if f.is_file() and f.suffix in SRC_EXT and "node_modules" not in f.parts and "dist" not in f.parts and ".angular" not in f.parts:
            n += sum(1 for line in f.read_text(errors="ignore").splitlines() if line.strip())
    return n


def main(reps=3):
    out = {"frontends": {}, "shared": {"loc": loc(S / "shared"), "node_modules_mb": du_mb(S / "node_modules")}}
    for app, (cmd, dist) in APPS.items():
        times = []
        for _ in range(reps):
            t0 = time.perf_counter()
            subprocess.run(cmd, shell=True, cwd=S / app, capture_output=True, check=True)
            times.append(time.perf_counter() - t0)
        files = [f for f in dist.rglob("*") if f.is_file()]
        gz = lambda ext: sum(len(gzip.compress(f.read_bytes(), 9)) for f in files if f.suffix == ext) / 1024
        raw = lambda ext: sum(f.stat().st_size for f in files if f.suffix == ext) / 1024
        out["frontends"][app] = {"js_gzip_kb": gz(".js"), "css_gzip_kb": gz(".css"), "js_raw_kb": raw(".js"), "build_s": statistics.median(times), "build_s_all": times,
                                 "node_modules_mb": du_mb(S / app / "node_modules"), "loc": loc(S / app / "src") + (loc(S / app / "src") == 0) * 0}
    (ROOT / "results/stacks").mkdir(parents=True, exist_ok=True)
    (ROOT / "results/stacks/static.json").write_text(json.dumps(out, indent=1))
    pub = ROOT / "dashboard/public/data"
    pub.mkdir(parents=True, exist_ok=True)
    (pub / "stack_static.json").write_text(json.dumps(out))
    for k, v in out["frontends"].items():
        print(f"{k:8s} js {v['js_gzip_kb']:6.1f} kB gz  css {v['css_gzip_kb']:4.1f} kB  build {v['build_s']:5.1f}s  node_modules {v['node_modules_mb']:5.0f} MB  source {v['loc']} lines")
    print("shared:", out["shared"])


if __name__ == "__main__":
    main()
