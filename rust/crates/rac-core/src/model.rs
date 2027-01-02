//! Gradient-boosted tree ensemble evaluated from the JSON export produced by
//! `ml/train.py`.
//!
//! Semantics mirror XGBoost: features are cast to `f32`, a sample goes to the
//! left child when `x < threshold`, and the margin is the base margin plus the
//! sum of the leaf values of all trees.

use serde::Deserialize;

#[derive(Debug, Clone, Deserialize)]
pub struct Tree {
    pub f: Vec<i32>,
    pub t: Vec<f64>,
    pub l: Vec<i32>,
    pub r: Vec<i32>,
    pub v: Vec<f64>,
}

/// Dense layer; `wt` is stored as [input][output] so that the inner loop runs over outputs.
#[derive(Debug, Clone, Deserialize)]
pub struct Layer {
    pub n_in: usize,
    pub n_out: usize,
    pub wt: Vec<f64>,
    pub b: Vec<f64>,
}

fn one() -> f64 {
    1.0
}

/// A served model: a tree ensemble (default) or, when `layers` is present, a dense ReLU network on standardised features.
#[derive(Debug, Clone, Deserialize)]
pub struct Ensemble {
    pub objective: String,
    #[serde(default)]
    pub base_margin: f64,
    #[serde(default)]
    pub compare: String,
    #[serde(default)]
    pub trees: Vec<Tree>,
    #[serde(default)]
    pub layers: Vec<Layer>,
    #[serde(default)]
    pub mean: Vec<f64>,
    #[serde(default)]
    pub std: Vec<f64>,
    #[serde(default = "one")]
    pub out_scale: f64,
}

const MAX_WIDTH: usize = 256;

impl Ensemble {
    /// Raw margin (log-odds for `binary:logistic`, value for regression).
    pub fn margin(&self, x: &[f32]) -> f64 {
        if !self.layers.is_empty() {
            return self.mlp_margin(x);
        }
        let mut acc = self.base_margin;
        for tree in &self.trees {
            let mut node = 0usize;
            loop {
                let f = tree.f[node];
                if f < 0 {
                    acc += tree.v[node];
                    break;
                }
                let go_left = (x[f as usize] as f64) < tree.t[node];
                node = if go_left { tree.l[node] } else { tree.r[node] } as usize;
            }
        }
        acc
    }

    /// Forward pass of the dense network in float64 (inputs are the float32 features, standardised).
    fn mlp_margin(&self, x: &[f32]) -> f64 {
        let mut cur = [0f64; MAX_WIDTH];
        for i in 0..x.len() {
            cur[i] = (x[i] as f64 - self.mean[i]) / self.std[i];
        }
        let last = self.layers.len() - 1;
        for (li, l) in self.layers.iter().enumerate() {
            let mut nxt = [0f64; MAX_WIDTH];
            nxt[..l.n_out].copy_from_slice(&l.b);
            for i in 0..l.n_in {
                let xi = cur[i];
                let row = &l.wt[i * l.n_out..(i + 1) * l.n_out];
                for (o, w) in nxt[..l.n_out].iter_mut().zip(row) {
                    *o += xi * *w;
                }
            }
            if li < last {
                for v in nxt[..l.n_out].iter_mut() {
                    if *v < 0.0 {
                        *v = 0.0;
                    }
                }
            }
            cur = nxt;
        }
        cur[0] * self.out_scale + self.base_margin
    }

    pub fn is_logistic(&self) -> bool {
        self.objective == "binary:logistic"
    }

    /// Probability for classifiers, raw value for regressors.
    pub fn predict(&self, x: &[f32]) -> f64 {
        let m = self.margin(x);
        if self.is_logistic() {
            1.0 / (1.0 + (-m).exp())
        } else {
            m
        }
    }

    pub fn n_trees(&self) -> usize {
        self.trees.len()
    }

    pub fn n_nodes(&self) -> usize {
        self.trees.iter().map(|t| t.f.len()).sum()
    }
}
