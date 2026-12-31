//! Per-asset windowing, feature extraction and risk/RUL inference.
//!
//! The feature definition is documented in `ml/features.py` and must stay in
//! lock-step with it (and with the Python and Java services).

use crate::model::Ensemble;
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Deserialize)]
pub struct Export {
    pub version: u32,
    pub synthetic: bool,
    #[serde(default)]
    pub dataset: String,
    pub window: usize,
    pub n_sensors: usize,
    pub n_ops: usize,
    pub feature_names: Vec<String>,
    pub horizon_cycles: u32,
    pub rul_cap: f64,
    pub warn_threshold: f64,
    pub critical_threshold: f64,
    pub classifier: Ensemble,
    pub rul: Ensemble,
}

pub const N_STATS: usize = 6;

/// Wire message of one telemetry sample.
#[derive(Debug, Deserialize)]
pub struct Message {
    pub asset: String,
    pub cycle: u64,
    pub op: Vec<f64>,
    pub s: Vec<f64>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Alert {
    None,
    Warn,
    Critical,
}

#[derive(Debug, Clone, Serialize)]
pub struct Prediction {
    pub asset: String,
    pub cycle: u64,
    pub ready: bool,
    pub risk: f64,
    pub rul: f64,
    pub alert: Alert,
}

#[derive(Debug)]
pub enum IngestError {
    BadShape { want_s: usize, want_op: usize },
}

impl std::fmt::Display for IngestError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            IngestError::BadShape { want_s, want_op } => {
                write!(f, "expected {want_s} sensors and {want_op} operating settings")
            }
        }
    }
}

/// Ring buffer of the last `window` samples of one asset.
#[derive(Debug, Clone)]
pub struct AssetState {
    buf: Vec<f64>, // window * n_sensors, row-major by time
    ops_last: Vec<f64>,
    len: usize,
    head: usize, // index where the next sample is written
    last_cycle: u64,
    pub last: Option<Prediction>,
}

impl AssetState {
    pub fn new(window: usize, n_sensors: usize, n_ops: usize) -> Self {
        Self {
            buf: vec![0.0; window * n_sensors],
            ops_last: vec![0.0; n_ops],
            len: 0,
            head: 0,
            last_cycle: 0,
            last: None,
        }
    }
}

/// Scratch space reused across calls (avoids per-message allocation).
pub struct Scratch {
    pub feats64: Vec<f64>,
    pub feats32: Vec<f32>,
}

pub struct Pipeline {
    pub cfg: Export,
}

impl Pipeline {
    pub fn from_json(bytes: &[u8]) -> Result<Self, serde_json::Error> {
        Ok(Self { cfg: serde_json::from_slice(bytes)? })
    }

    pub fn n_features(&self) -> usize {
        self.cfg.n_sensors * N_STATS + self.cfg.n_ops
    }

    pub fn new_state(&self) -> AssetState {
        AssetState::new(self.cfg.window, self.cfg.n_sensors, self.cfg.n_ops)
    }

    pub fn new_scratch(&self) -> Scratch {
        Scratch { feats64: vec![0.0; self.n_features()], feats32: vec![0.0; self.n_features()] }
    }

    /// Ingest one message, update the asset window and (once warm) predict.
    pub fn ingest(
        &self,
        st: &mut AssetState,
        msg: &Message,
        sc: &mut Scratch,
    ) -> Result<Prediction, IngestError> {
        let c = &self.cfg;
        if msg.s.len() != c.n_sensors || msg.op.len() != c.n_ops {
            return Err(IngestError::BadShape { want_s: c.n_sensors, want_op: c.n_ops });
        }
        // a cycle counter that does not advance means the asset restarted
        if msg.cycle <= st.last_cycle {
            st.len = 0;
            st.head = 0;
        }
        st.last_cycle = msg.cycle;
        let base = st.head * c.n_sensors;
        st.buf[base..base + c.n_sensors].copy_from_slice(&msg.s);
        st.ops_last.copy_from_slice(&msg.op);
        st.head = (st.head + 1) % c.window;
        if st.len < c.window {
            st.len += 1;
        }

        let pred = if st.len < c.window {
            Prediction { asset: msg.asset.clone(), cycle: msg.cycle, ready: false, risk: 0.0, rul: 0.0, alert: Alert::None }
        } else {
            self.features(st, sc);
            let risk = c.classifier.predict(&sc.feats32);
            let rul = c.rul.predict(&sc.feats32).clamp(0.0, c.rul_cap);
            let alert = if risk >= c.critical_threshold {
                Alert::Critical
            } else if risk >= c.warn_threshold {
                Alert::Warn
            } else {
                Alert::None
            };
            Prediction { asset: msg.asset.clone(), cycle: msg.cycle, ready: true, risk, rul, alert }
        };
        Ok(pred)
    }

    /// Fill `sc.feats64/32` for a full window (oldest sample first).
    pub fn features(&self, st: &AssetState, sc: &mut Scratch) {
        let c = &self.cfg;
        let w = c.window;
        let s = c.n_sensors;
        let wf = w as f64;
        let tm = (wf - 1.0) / 2.0;
        let stt: f64 = (0..w).map(|i| (i as f64 - tm).powi(2)).sum();
        // oldest sample sits at `head` once the ring is full
        for j in 0..s {
            let at = |k: usize| st.buf[((st.head + k) % w) * s + j];
            let mut sum = 0.0;
            let mut mn = f64::INFINITY;
            let mut mx = f64::NEG_INFINITY;
            for k in 0..w {
                let v = at(k);
                sum += v;
                if v < mn { mn = v; }
                if v > mx { mx = v; }
            }
            let mean = sum / wf;
            let mut ss = 0.0;
            let mut cov = 0.0;
            for k in 0..w {
                let d = at(k) - mean;
                ss += d * d;
                cov += (k as f64 - tm) * d;
            }
            let o = j * N_STATS;
            sc.feats64[o] = at(w - 1);
            sc.feats64[o + 1] = mean;
            sc.feats64[o + 2] = (ss / wf).sqrt();
            sc.feats64[o + 3] = mn;
            sc.feats64[o + 4] = mx;
            sc.feats64[o + 5] = cov / stt;
        }
        let base = s * N_STATS;
        for (i, v) in st.ops_last.iter().enumerate() {
            sc.feats64[base + i] = *v;
        }
        for (d, v) in sc.feats32.iter_mut().zip(sc.feats64.iter()) {
            *d = *v as f32;
        }
    }
}
