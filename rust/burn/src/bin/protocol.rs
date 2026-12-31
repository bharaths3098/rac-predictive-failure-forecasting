//! Burn implementation of the shared ML-comparison protocol (ml_compare/PROTOCOL.md).
//!
//! Loads the shared initial weights and batch order, trains the 87-128-64-1 MLP with Adam on one CPU thread,
//! writes the probabilities of the validation, test and shifted sets after every epoch and the timing record.

use burn::module::{Module, Param};
use burn::nn::Linear;
use burn::optim::{AdamConfig, GradientsParams};
use burn::tensor::activation::relu;
use burn::tensor::{Device, Tensor, TensorData};
use clap::Parser;
use serde_json::json;
use std::io::Write;
use std::path::Path;
use std::time::Instant;

const NF: usize = 87;
const H1: usize = 128;
const H2: usize = 64;
const EPOCHS: usize = 20;
const BATCH: usize = 256;
const LR: f64 = 3e-4;
const EPS: f32 = 1e-8;

#[derive(Parser)]
struct Args {
    #[arg(long)]
    features: String,
    #[arg(long)]
    work: String,
    #[arg(long)]
    out: String,
}

#[derive(Module, Debug)]
struct Mlp {
    l1: Linear,
    l2: Linear,
    l3: Linear,
}

impl Mlp {
    fn forward(&self, x: Tensor<2>) -> Tensor<2> {
        let x = relu(self.l1.forward(x));
        let x = relu(self.l2.forward(x));
        self.l3.forward(x)
    }
}

fn read_f32(p: &Path) -> Vec<f32> {
    std::fs::read(p).unwrap().chunks_exact(4).map(|b| f32::from_le_bytes([b[0], b[1], b[2], b[3]])).collect()
}

fn peak_rss_mb() -> f64 {
    std::fs::read_to_string("/proc/self/status")
        .ok()
        .and_then(|s| s.lines().find(|l| l.starts_with("VmHWM:")).and_then(|l| l.split_whitespace().nth(1).and_then(|v| v.parse::<f64>().ok())))
        .map(|kb| kb / 1024.0)
        .unwrap_or(f64::NAN)
}

fn rss_mb() -> f64 {
    std::fs::read_to_string("/proc/self/status")
        .ok()
        .and_then(|s| s.lines().find(|l| l.starts_with("VmRSS:")).and_then(|l| l.split_whitespace().nth(1).and_then(|v| v.parse::<f64>().ok())))
        .map(|kb| kb / 1024.0)
        .unwrap_or(f64::NAN)
}

fn pct(v: &mut Vec<f64>, q: f64) -> f64 {
    v.sort_by(|a, b| a.partial_cmp(b).unwrap());
    let pos = (v.len() - 1) as f64 * q / 100.0;
    let (lo, hi) = (pos.floor() as usize, pos.ceil() as usize);
    v[lo] + (v[hi] - v[lo]) * (pos - lo as f64)
}

fn linear(w_out_in: &[f32], b: &[f32], n_in: usize, n_out: usize, device: &Device) -> Linear {
    // shared file layout is [out, in]; Burn stores [in, out]
    let mut wt = vec![0f32; n_in * n_out];
    for o in 0..n_out {
        for i in 0..n_in {
            wt[i * n_out + o] = w_out_in[o * n_in + i];
        }
    }
    Linear {
        weight: Param::from_data(TensorData::new(wt, [n_in, n_out]), device),
        bias: Some(Param::from_data(TensorData::new(b.to_vec(), [n_out]), device)),
    }
}

fn main() {
    let a = Args::parse();
    let feat = Path::new(&a.features);
    let work = Path::new(&a.work);
    let load = |s: &str| -> (Vec<f32>, Vec<u8>) {
        (read_f32(&feat.join(format!("{s}_X.f32"))), std::fs::read(feat.join(format!("{s}_y.u8"))).unwrap())
    };
    let (xtr_raw, ytr_u8) = load("train");
    let n = ytr_u8.len();
    // standardisation: training mean and population std in f64, applied in f32 like the other implementations
    let mut mean = vec![0f64; NF];
    let mut std = vec![0f64; NF];
    for j in 0..NF {
        mean[j] = (0..n).map(|i| xtr_raw[i * NF + j] as f64).sum::<f64>() / n as f64;
        std[j] = ((0..n).map(|i| (xtr_raw[i * NF + j] as f64 - mean[j]).powi(2)).sum::<f64>() / n as f64).sqrt().max(1e-6);
    }
    let norm = |x: &[f32]| -> Vec<f32> { x.iter().enumerate().map(|(i, v)| (v - mean[i % NF] as f32) / std[i % NF] as f32).collect() };
    let xtr = norm(&xtr_raw);
    let ytr: Vec<f32> = ytr_u8.iter().map(|&v| v as f32).collect();
    let mut xev: Vec<f32> = Vec::new();
    let mut sizes = Vec::new();
    for s in ["val", "test", "test_shift"] {
        let (x, y) = load(s);
        sizes.push(y.len());
        xev.extend(norm(&x));
    }
    let n_eval = xev.len() / NF;
    let xtest_start = sizes[0] * NF;

    let init = read_f32(&work.join("init.f32"));
    let perms: Vec<i32> = std::fs::read(work.join("perm.i32")).unwrap().chunks_exact(4).map(|b| i32::from_le_bytes([b[0], b[1], b[2], b[3]])).collect();

    let train_dev = Device::default().autodiff();
    let infer_dev = Device::default();
    let mut o = 0usize;
    let mut take = |len: usize| -> &[f32] {
        let s = &init[o..o + len];
        o += len;
        s
    };
    let (w1, b1) = (take(H1 * NF), take(H1));
    let (w2, b2) = (take(H2 * H1), take(H2));
    let (w3, b3) = (take(H2), take(1));
    let mut model = Mlp {
        l1: linear(w1, b1, NF, H1, &train_dev),
        l2: linear(w2, b2, H1, H2, &train_dev),
        l3: linear(w3, b3, H2, 1, &train_dev),
    };
    let mut optim = AdamConfig::new().with_epsilon(EPS).init();

    let base_rss = rss_mb();
    let predict = |m: &Mlp, x: &[f32]| -> Vec<f32> {
        let mut out = Vec::with_capacity(x.len() / NF);
        for chunk in x.chunks(4096 * NF) {
            let rows = chunk.len() / NF;
            let t = Tensor::<2>::from_data(TensorData::new(chunk.to_vec(), [rows, NF]), &infer_dev);
            out.extend(m.forward(t).into_data().try_to_vec::<f32>().unwrap().into_iter().map(|z| 1.0 / (1.0 + (-z).exp())));
        }
        out
    };

    let mut total = 0f64;
    let mut epoch_secs = Vec::new();
    let mut probs: Vec<f32> = Vec::with_capacity(EPOCHS * n_eval);
    for ep in 0..EPOCHS {
        let perm = &perms[ep * n..(ep + 1) * n];
        let mut e_secs = 0f64;
        for chunk in perm.chunks(BATCH) {
            let t0 = Instant::now();
            let mut xb = Vec::with_capacity(chunk.len() * NF);
            let mut yb = Vec::with_capacity(chunk.len());
            for &i in chunk {
                let i = i as usize;
                xb.extend_from_slice(&xtr[i * NF..(i + 1) * NF]);
                yb.push(ytr[i]);
            }
            let x = Tensor::<2>::from_data(TensorData::new(xb, [chunk.len(), NF]), &train_dev);
            let y = Tensor::<2>::from_data(TensorData::new(yb, [chunk.len(), 1]), &train_dev);
            let z = model.forward(x);
            // numerically stable binary cross-entropy with logits
            let loss = (z.clone().clamp_min(0.0) - z.clone() * y + (z.abs().neg().exp() + 1.0).log()).mean();
            let grads = GradientsParams::from_grads(loss.backward(), &model);
            model = optim.step(LR, model, grads);
            e_secs += t0.elapsed().as_secs_f64();
        }
        total += e_secs;
        epoch_secs.push(e_secs);
        probs.extend(predict(&model.valid(), &xev));
    }

    // serving cost
    let valid = model.valid();
    let xt = &xev[xtest_start..xtest_start + sizes[1] * NF];
    let n_test = sizes[1];
    let mut lat = Vec::with_capacity(3000);
    for r in 0..3000 {
        let i = r % n_test;
        let t0 = Instant::now();
        let t = Tensor::<2>::from_data(TensorData::new(xt[i * NF..(i + 1) * NF].to_vec(), [1, NF]), &infer_dev);
        let z = valid.forward(t).into_data().try_to_vec::<f32>().unwrap()[0];
        std::hint::black_box(z);
        lat.push(t0.elapsed().as_secs_f64() * 1e6);
    }
    let mut best = 0f64;
    for _ in 0..5 {
        let t0 = Instant::now();
        let t = Tensor::<2>::from_data(TensorData::new(xt[..4096 * NF].to_vec(), [4096, NF]), &infer_dev);
        std::hint::black_box(valid.forward(t).into_data());
        best = best.max(4096.0 / t0.elapsed().as_secs_f64());
    }
    let (p50, p99) = (pct(&mut lat.clone(), 50.0), pct(&mut lat, 99.0));

    std::fs::create_dir_all(&a.out).unwrap();
    let mut f = std::fs::File::create(Path::new(&a.out).join("probs.f32")).unwrap();
    let bytes: Vec<u8> = probs.iter().flat_map(|v| v.to_le_bytes()).collect();
    f.write_all(&bytes).unwrap();
    let timing = json!({
        "impl": "burn", "version": "0.22.1 (ndarray)", "train_seconds": total, "epoch_seconds": epoch_secs, "import_seconds": 0.0,
        "peak_rss_mb": peak_rss_mb(), "baseline_rss_mb": base_rss, "infer_single_us_p50": p50, "infer_single_us_p99": p99,
        "infer_batch_rows_per_s": best, "params": 19585, "sizes": sizes,
    });
    std::fs::write(Path::new(&a.out).join("timing.json"), serde_json::to_string_pretty(&timing).unwrap()).unwrap();
}
