//! Burn (Rust) MLP for failure forecasting (RQ3).
//!
//! Trains a small MLP on the same 87 window features the services compute, evaluates it on the
//! same held-out engines as the XGBoost model and compares the serving cost of both models inside
//! Rust: single-row latency and batch throughput.  Everything runs on Burn's CPU (ndarray) backend.

use burn::module::Module;
use burn::nn::{Linear, LinearConfig};
use burn::optim::decay::WeightDecayConfig;
use burn::optim::{AdamConfig, GradientsParams};
use burn::tensor::activation::relu;
use burn::tensor::{Device, Tensor, TensorData};
use clap::Parser;
use rac_core::pipeline::Export;
use rand::seq::SliceRandom;
use rand::{rngs::StdRng, SeedableRng};
use serde_json::json;
use std::path::Path;
use std::time::Instant;

#[derive(Parser)]
struct Args {
    #[arg(long, default_value = "../../data/features")]
    features: String,
    #[arg(long, default_value = "../../models/export.json")]
    xgb_export: String,
    #[arg(long, default_value = "../../results/burn_metrics.json")]
    out: String,
    #[arg(long, default_value_t = 40)]
    epochs: usize,
    #[arg(long, default_value_t = 256)]
    batch: usize,
    #[arg(long, default_value_t = 1e-3)]
    lr: f64,
    #[arg(long, default_value_t = 128)]
    hidden: usize,
    #[arg(long, default_value_t = 0.0)]
    weight_decay: f32,
    /// Search hidden size, learning rate and weight decay on the validation AUROC
    #[arg(long)]
    grid: bool,
    #[arg(long, default_value_t = 7)]
    seed: u64,
}

#[derive(Module, Debug)]
struct Mlp {
    l1: Linear,
    l2: Linear,
    l3: Linear,
}

impl Mlp {
    fn new(n_in: usize, hidden: usize, device: &Device) -> Self {
        Self {
            l1: LinearConfig::new(n_in, hidden).init(device),
            l2: LinearConfig::new(hidden, hidden / 2).init(device),
            l3: LinearConfig::new(hidden / 2, 1).init(device),
        }
    }
    fn forward(&self, x: Tensor<2>) -> Tensor<2> {
        let x = relu(self.l1.forward(x));
        let x = relu(self.l2.forward(x));
        self.l3.forward(x)
    }
}

struct Split {
    x: Vec<f32>,
    y: Vec<u8>,
    n: usize,
}

fn load(dir: &Path, name: &str, nf: usize) -> Split {
    let bytes = std::fs::read(dir.join(format!("{name}_X.f32"))).expect("features file");
    let x: Vec<f32> = bytes.chunks_exact(4).map(|b| f32::from_le_bytes([b[0], b[1], b[2], b[3]])).collect();
    let y = std::fs::read(dir.join(format!("{name}_y.u8"))).expect("label file");
    let n = y.len();
    assert_eq!(x.len(), n * nf, "feature matrix shape mismatch");
    Split { x, y, n }
}

fn standardise(x: &[f32], mean: &[f32], std: &[f32], nf: usize) -> Vec<f32> {
    x.iter().enumerate().map(|(i, v)| (v - mean[i % nf]) / std[i % nf]).collect()
}

fn predict(model: &Mlp, x: &[f32], nf: usize, device: &Device) -> Vec<f32> {
    let n = x.len() / nf;
    let mut out = Vec::with_capacity(n);
    for chunk in x.chunks(4096 * nf) {
        let rows = chunk.len() / nf;
        let t = Tensor::<2>::from_data(TensorData::new(chunk.to_vec(), [rows, nf]), device);
        let z = model.forward(t).into_data().try_to_vec::<f32>().unwrap();
        out.extend(z.into_iter().map(|z| 1.0 / (1.0 + (-z).exp())));
    }
    out
}

// ---- metrics ----------------------------------------------------------------------------------
fn auroc(y: &[u8], p: &[f32]) -> f64 {
    let mut idx: Vec<usize> = (0..p.len()).collect();
    idx.sort_by(|&a, &b| p[a].partial_cmp(&p[b]).unwrap());
    let (mut rank_sum, mut i) = (0.0f64, 0usize);
    while i < idx.len() {
        let mut j = i;
        while j + 1 < idx.len() && p[idx[j + 1]] == p[idx[i]] {
            j += 1;
        }
        let avg = (i + j) as f64 / 2.0 + 1.0;
        for k in i..=j {
            if y[idx[k]] == 1 {
                rank_sum += avg;
            }
        }
        i = j + 1;
    }
    let npos = y.iter().filter(|&&v| v == 1).count() as f64;
    let nneg = y.len() as f64 - npos;
    (rank_sum - npos * (npos + 1.0) / 2.0) / (npos * nneg)
}

fn average_precision(y: &[u8], p: &[f32]) -> f64 {
    let mut idx: Vec<usize> = (0..p.len()).collect();
    idx.sort_by(|&a, &b| p[b].partial_cmp(&p[a]).unwrap());
    let npos = y.iter().filter(|&&v| v == 1).count() as f64;
    let (mut tp, mut ap) = (0.0, 0.0);
    for (rank, &i) in idx.iter().enumerate() {
        if y[i] == 1 {
            tp += 1.0;
            ap += tp / (rank as f64 + 1.0);
        }
    }
    ap / npos
}

fn f1_at(y: &[u8], p: &[f32], thr: f32) -> f64 {
    let (mut tp, mut fp, mut fneg) = (0.0, 0.0, 0.0);
    for (yy, pp) in y.iter().zip(p) {
        match (*yy == 1, *pp >= thr) {
            (true, true) => tp += 1.0,
            (false, true) => fp += 1.0,
            (true, false) => fneg += 1.0,
            _ => {}
        }
    }
    if tp == 0.0 { 0.0 } else { 2.0 * tp / (2.0 * tp + fp + fneg) }
}

fn best_threshold(y: &[u8], p: &[f32]) -> f32 {
    (2..=98).map(|k| k as f32 / 100.0).max_by(|a, b| f1_at(y, p, *a).partial_cmp(&f1_at(y, p, *b)).unwrap()).unwrap()
}

fn brier(y: &[u8], p: &[f32]) -> f64 {
    y.iter().zip(p).map(|(y, p)| (*p as f64 - *y as f64).powi(2)).sum::<f64>() / y.len() as f64
}

fn quantile(v: &mut [f64], q: f64) -> f64 {
    v.sort_by(|a, b| a.partial_cmp(b).unwrap());
    v[((v.len() - 1) as f64 * q) as usize]
}

fn main() {
    let a = Args::parse();
    let dir = Path::new(&a.features);
    let meta: serde_json::Value = serde_json::from_slice(&std::fs::read(dir.join("meta.json")).unwrap()).unwrap();
    let nf = meta["n_features"].as_u64().unwrap() as usize;
    let tr = load(dir, "train", nf);
    let va = load(dir, "val", nf);
    let te = load(dir, "test", nf);
    let sh = load(dir, "test_shift", nf);

    // standardisation statistics from the training windows only
    let mut mean = vec![0f32; nf];
    let mut std = vec![0f32; nf];
    for j in 0..nf {
        let m = (0..tr.n).map(|i| tr.x[i * nf + j] as f64).sum::<f64>() / tr.n as f64;
        let v = (0..tr.n).map(|i| (tr.x[i * nf + j] as f64 - m).powi(2)).sum::<f64>() / tr.n as f64;
        mean[j] = m as f32;
        std[j] = (v.sqrt() as f32).max(1e-6);
    }
    let (xtr, xva, xte, xsh) = (
        standardise(&tr.x, &mean, &std, nf), standardise(&va.x, &mean, &std, nf),
        standardise(&te.x, &mean, &std, nf), standardise(&sh.x, &mean, &std, nf),
    );

    let train_device = Device::default().autodiff();
    let infer_device = Device::default();
    println!("backend device: {:?}", infer_device);

    struct Cfg { hidden: usize, lr: f64, wd: f32 }
    let grid: Vec<Cfg> = if a.grid {
        let mut g = Vec::new();
        for &hidden in &[32usize, 64, 128] {
            for &lr in &[1e-3, 3e-4] {
                for &wd in &[0.0f32, 1e-2, 1e-1] {
                    g.push(Cfg { hidden, lr, wd });
                }
            }
        }
        g
    } else {
        vec![Cfg { hidden: a.hidden, lr: a.lr, wd: a.weight_decay }]
    };

    let t_train = Instant::now();
    let mut search = Vec::new();
    let (mut best_auc, mut best_model, mut best_epoch, mut best_cfg) = (0.0, None::<Mlp>, 0, 0usize);
    for (ci, cfg) in grid.iter().enumerate() {
        let mut model = Mlp::new(nf, cfg.hidden, &train_device);
        let mut optim = if cfg.wd > 0.0 {
            AdamConfig::new().with_weight_decay(Some(WeightDecayConfig::new(cfg.wd))).init()
        } else {
            AdamConfig::new().init()
        };
        let mut rng = StdRng::seed_from_u64(a.seed);
        let mut order: Vec<usize> = (0..tr.n).collect();
        let (mut cfg_best, mut cfg_epoch, mut cfg_model) = (0.0, 0, model.clone());
        for epoch in 1..=a.epochs {
            order.shuffle(&mut rng);
            let mut loss_sum = 0.0;
            let mut batches = 0;
            for b in order.chunks(a.batch) {
                let mut xb = Vec::with_capacity(b.len() * nf);
                let mut yb = Vec::with_capacity(b.len());
                for &i in b {
                    xb.extend_from_slice(&xtr[i * nf..(i + 1) * nf]);
                    yb.push(tr.y[i] as f32);
                }
                let x = Tensor::<2>::from_data(TensorData::new(xb, [b.len(), nf]), &train_device);
                let y = Tensor::<2>::from_data(TensorData::new(yb, [b.len(), 1]), &train_device);
                let z = model.forward(x);
                // numerically stable binary cross-entropy with logits
                let loss = (z.clone().clamp_min(0.0) - z.clone() * y + (z.abs().neg().exp() + 1.0).log()).mean();
                loss_sum += loss.clone().into_data().try_to_vec::<f32>().unwrap()[0] as f64;
                batches += 1;
                let grads = GradientsParams::from_grads(loss.backward(), &model);
                model = optim.step(cfg.lr, model, grads);
            }
            let valid = model.valid();
            let auc = auroc(&va.y, &predict(&valid, &xva, nf, &infer_device));
            if auc > cfg_best {
                cfg_best = auc;
                cfg_model = model.clone();
                cfg_epoch = epoch;
            }
            if !a.grid && (epoch % 5 == 0 || epoch == 1) {
                println!("epoch {epoch:3}  train loss {:.4}  val AUROC {auc:.4}", loss_sum / batches as f64);
            }
        }
        println!("config hidden={:3} lr={:.0e} wd={:.0e}: best val AUROC {cfg_best:.4} at epoch {cfg_epoch}", cfg.hidden, cfg.lr, cfg.wd);
        search.push(json!({"hidden": cfg.hidden, "lr": cfg.lr, "weight_decay": cfg.wd, "val_auroc": cfg_best, "best_epoch": cfg_epoch}));
        if cfg_best > best_auc {
            best_auc = cfg_best;
            best_model = Some(cfg_model);
            best_epoch = cfg_epoch;
            best_cfg = ci;
        }
    }
    let train_seconds = t_train.elapsed().as_secs_f64();
    let chosen = &grid[best_cfg];
    let best_model = best_model.unwrap();
    let model = best_model.valid();

    // ---- evaluation ----------------------------------------------------------------------------
    let pva = predict(&model, &xva, nf, &infer_device);
    let thr = best_threshold(&va.y, &pva);
    let eval = |x: &[f32], s: &Split| {
        let p = predict(&model, x, nf, &infer_device);
        json!({"auroc": auroc(&s.y, &p), "auprc": average_precision(&s.y, &p), "f1": f1_at(&s.y, &p, thr), "brier": brier(&s.y, &p)})
    };
    let burn_test = eval(&xte, &te);
    let burn_shift = eval(&xsh, &sh);

    // XGBoost trees evaluated by the Rust service code on the same rows
    let exp: Export = serde_json::from_slice(&std::fs::read(&a.xgb_export).unwrap()).unwrap();
    let xgb_p = |s: &Split| -> Vec<f32> {
        (0..s.n).map(|i| exp.classifier.predict(&s.x[i * nf..(i + 1) * nf]) as f32).collect()
    };
    let pxv = xgb_p(&va);
    let xthr = best_threshold(&va.y, &pxv);
    let xe = |s: &Split| {
        let p = xgb_p(s);
        json!({"auroc": auroc(&s.y, &p), "auprc": average_precision(&s.y, &p), "f1": f1_at(&s.y, &p, xthr), "brier": brier(&s.y, &p)})
    };

    // ---- serving cost --------------------------------------------------------------------------
    let reps = 3000;
    let mut burn_us = Vec::with_capacity(reps);
    for r in 0..reps {
        let i = r % te.n;
        let t0 = Instant::now();
        let t = Tensor::<2>::from_data(TensorData::new(xte[i * nf..(i + 1) * nf].to_vec(), [1, nf]), &infer_device);
        let z = model.forward(t).into_data().try_to_vec::<f32>().unwrap()[0];
        std::hint::black_box(z);
        burn_us.push(t0.elapsed().as_secs_f64() * 1e6);
    }
    let mut xgb_us = Vec::with_capacity(reps);
    for r in 0..reps {
        let i = r % te.n;
        let t0 = Instant::now();
        std::hint::black_box(exp.classifier.predict(&te.x[i * nf..(i + 1) * nf]));
        xgb_us.push(t0.elapsed().as_secs_f64() * 1e6);
    }
    let t0 = Instant::now();
    let _ = predict(&model, &xte, nf, &infer_device);
    let burn_batch_rows_s = te.n as f64 / t0.elapsed().as_secs_f64();
    let t0 = Instant::now();
    for i in 0..te.n {
        std::hint::black_box(exp.classifier.predict(&te.x[i * nf..(i + 1) * nf]));
    }
    let xgb_batch_rows_s = te.n as f64 / t0.elapsed().as_secs_f64();

    let out = json!({
        "burn_version": "0.22.1", "backend": "ndarray (CPU)", "synthetic": true,
        "architecture": format!("MLP {nf}-{}-{}-1, ReLU, Adam lr={}, weight decay={}, batch={}, <= {} epochs (best on validation AUROC: epoch {best_epoch})", chosen.hidden, chosen.hidden / 2, chosen.lr, chosen.wd, a.batch, a.epochs),
        "selection": if a.grid { "grid search on validation AUROC (18 configurations)" } else { "single configuration" },
        "search": search,
        "train_seconds_all_configs": train_seconds,
        "parameters": nf * chosen.hidden + chosen.hidden + chosen.hidden * (chosen.hidden / 2) + chosen.hidden / 2 + chosen.hidden / 2 + 1, "threshold": thr,
        "burn_mlp": {"test": burn_test, "test_shift": burn_shift},
        "xgboost_rust_evaluator": {"test": xe(&te), "test_shift": xe(&sh), "threshold": xthr,
                                   "trees": exp.classifier.n_trees(), "nodes": exp.classifier.n_nodes()},
        "serving_cost": {
            "single_row_us": {"burn_p50": quantile(&mut burn_us.clone(), 0.5), "burn_p99": quantile(&mut burn_us, 0.99),
                              "xgboost_p50": quantile(&mut xgb_us.clone(), 0.5), "xgboost_p99": quantile(&mut xgb_us, 0.99)},
            "batch_rows_per_s": {"burn": burn_batch_rows_s, "xgboost_single_thread": xgb_batch_rows_s},
        },
    });
    std::fs::write(&a.out, serde_json::to_string_pretty(&out).unwrap()).unwrap();
    println!("{}", serde_json::to_string_pretty(&out).unwrap());
}
