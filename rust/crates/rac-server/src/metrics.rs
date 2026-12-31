//! Lock-free service metrics: counters, a log-linear latency histogram,
//! a per-second time series for the dashboard and a Prometheus text exposition.

use parking_lot::Mutex;
use rac_core::Alert;
use serde::Serialize;
use std::collections::VecDeque;
use std::sync::atomic::{AtomicU64, Ordering::Relaxed};
use std::time::Duration;

const BUCKETS: usize = 96; // 4 sub-buckets per octave, up to ~16 s in microseconds

#[derive(Serialize, Clone)]
pub struct Sample {
    pub t: u64,
    pub rps: f64,
    pub errors: u64,
    pub p50_us: f64,
    pub p99_us: f64,
    pub rss_mb: f64,
    pub cpu_s: f64,
    pub assets: usize,
}

pub struct Metrics {
    ok: AtomicU64,
    bad: AtomicU64,
    warn: AtomicU64,
    critical: AtomicU64,
    lat_sum_us: AtomicU64,
    buckets: Vec<AtomicU64>,
    last: Mutex<(Vec<u64>, u64, u64)>, // bucket snapshot, ok, bad
    series: Mutex<VecDeque<Sample>>,
}

fn bucket_of(us: u64) -> usize {
    let v = us.max(1);
    let o = 63 - v.leading_zeros() as usize;
    let frac = if o >= 2 { ((v >> (o - 2)) & 3) as usize } else { ((v << (2 - o)) & 3) as usize };
    (o * 4 + frac).min(BUCKETS - 1)
}

fn bucket_upper(i: usize) -> f64 {
    let o = i / 4;
    let f = i % 4;
    (1u64 << o) as f64 * (1.0 + (f as f64 + 1.0) / 4.0)
}

pub fn rss_mb() -> f64 {
    std::fs::read_to_string("/proc/self/status")
        .ok()
        .and_then(|s| {
            s.lines().find(|l| l.starts_with("VmRSS:")).and_then(|l| {
                l.split_whitespace().nth(1).and_then(|v| v.parse::<f64>().ok())
            })
        })
        .map(|kb| kb / 1024.0)
        .unwrap_or(0.0)
}

/// CPU time (user + system) of this process in seconds.
pub fn cpu_seconds() -> f64 {
    std::fs::read_to_string("/proc/self/stat")
        .ok()
        .and_then(|s| {
            let rest = &s[s.rfind(')')? + 2..];
            let f: Vec<&str> = rest.split_whitespace().collect();
            Some((f.get(11)?.parse::<f64>().ok()? + f.get(12)?.parse::<f64>().ok()?) / 100.0)
        })
        .unwrap_or(0.0)
}

fn quantile(delta: &[u64], q: f64) -> f64 {
    let total: u64 = delta.iter().sum();
    if total == 0 {
        return 0.0;
    }
    let target = (total as f64 * q).ceil() as u64;
    let mut acc = 0;
    for (i, c) in delta.iter().enumerate() {
        acc += c;
        if acc >= target {
            return bucket_upper(i);
        }
    }
    bucket_upper(BUCKETS - 1)
}

impl Metrics {
    pub fn new() -> Self {
        Self {
            ok: AtomicU64::new(0),
            bad: AtomicU64::new(0),
            warn: AtomicU64::new(0),
            critical: AtomicU64::new(0),
            lat_sum_us: AtomicU64::new(0),
            buckets: (0..BUCKETS).map(|_| AtomicU64::new(0)).collect(),
            last: Mutex::new((vec![0; BUCKETS], 0, 0)),
            series: Mutex::new(VecDeque::new()),
        }
    }

    pub fn ok(&self, a: Alert, d: Duration) {
        self.ok.fetch_add(1, Relaxed);
        match a {
            Alert::Warn => { self.warn.fetch_add(1, Relaxed); }
            Alert::Critical => { self.critical.fetch_add(1, Relaxed); }
            Alert::None => {}
        }
        let us = d.as_micros() as u64;
        self.lat_sum_us.fetch_add(us, Relaxed);
        self.buckets[bucket_of(us)].fetch_add(1, Relaxed);
    }

    pub fn bad_request(&self) {
        self.bad.fetch_add(1, Relaxed);
    }

    /// Called once per second: derive per-interval throughput and latency quantiles.
    pub fn sample(&self, assets: usize) {
        let snap: Vec<u64> = self.buckets.iter().map(|b| b.load(Relaxed)).collect();
        let (ok, bad) = (self.ok.load(Relaxed), self.bad.load(Relaxed));
        let mut last = self.last.lock();
        let delta: Vec<u64> = snap.iter().zip(last.0.iter()).map(|(a, b)| a - b).collect();
        let s = Sample {
            t: std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .map(|d| d.as_secs())
                .unwrap_or(0),
            rps: (ok - last.1) as f64,
            errors: bad - last.2,
            p50_us: quantile(&delta, 0.50),
            p99_us: quantile(&delta, 0.99),
            rss_mb: rss_mb(),
            cpu_s: cpu_seconds(),
            assets,
        };
        *last = (snap, ok, bad);
        let mut ser = self.series.lock();
        ser.push_back(s);
        if ser.len() > 600 {
            ser.pop_front();
        }
    }

    pub fn series(&self) -> Vec<Sample> {
        self.series.lock().iter().cloned().collect()
    }

    pub fn render(&self, assets: usize) -> String {
        let mut o = String::new();
        let ok = self.ok.load(Relaxed);
        o.push_str("# TYPE rac_ingest_total counter\n");
        o.push_str(&format!("rac_ingest_total{{status=\"ok\"}} {ok}\n"));
        o.push_str(&format!("rac_ingest_total{{status=\"bad_request\"}} {}\n", self.bad.load(Relaxed)));
        o.push_str("# TYPE rac_alerts_total counter\n");
        o.push_str(&format!("rac_alerts_total{{level=\"warn\"}} {}\n", self.warn.load(Relaxed)));
        o.push_str(&format!("rac_alerts_total{{level=\"critical\"}} {}\n", self.critical.load(Relaxed)));
        o.push_str("# TYPE rac_assets gauge\n");
        o.push_str(&format!("rac_assets {assets}\n"));
        o.push_str("# TYPE rac_process_resident_memory_mb gauge\n");
        o.push_str(&format!("rac_process_resident_memory_mb {:.2}\n", rss_mb()));
        o.push_str("# TYPE rac_ingest_latency_seconds histogram\n");
        let mut cum = 0u64;
        for (i, b) in self.buckets.iter().enumerate() {
            cum += b.load(Relaxed);
            if i % 4 == 3 || i == BUCKETS - 1 {
                o.push_str(&format!(
                    "rac_ingest_latency_seconds_bucket{{le=\"{:.6}\"}} {cum}\n",
                    bucket_upper(i) / 1e6
                ));
            }
        }
        o.push_str(&format!("rac_ingest_latency_seconds_bucket{{le=\"+Inf\"}} {cum}\n"));
        o.push_str(&format!("rac_ingest_latency_seconds_sum {:.6}\n", self.lat_sum_us.load(Relaxed) as f64 / 1e6));
        o.push_str(&format!("rac_ingest_latency_seconds_count {ok}\n"));
        o
    }
}
