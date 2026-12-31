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

#[derive(Debug, Clone, Deserialize)]
pub struct Ensemble {
    pub objective: String,
    pub base_margin: f64,
    pub compare: String,
    pub trees: Vec<Tree>,
}

impl Ensemble {
    /// Raw margin (log-odds for `binary:logistic`, value for regression).
    pub fn margin(&self, x: &[f32]) -> f64 {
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
