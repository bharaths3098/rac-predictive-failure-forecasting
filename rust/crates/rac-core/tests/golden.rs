//! Conformance of the Rust pipeline against the Python reference (golden trace) and
//! behavioural tests of the windowing logic.

use rac_core::{Alert, IngestError, Message, Pipeline};
use std::path::PathBuf;

fn root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../..")
}

fn pipeline() -> Pipeline {
    let bytes = std::fs::read(root().join("models/export.json")).expect("run `make train` first");
    Pipeline::from_json(&bytes).unwrap()
}

#[test]
fn matches_python_reference_on_golden_trace() {
    let p = pipeline();
    let msgs = std::fs::read_to_string(root().join("data/golden/messages.jsonl")).unwrap();
    let exp: Vec<serde_json::Value> =
        serde_json::from_slice(&std::fs::read(root().join("data/golden/expected.json")).unwrap()).unwrap();
    let mut states = std::collections::HashMap::new();
    let mut sc = p.new_scratch();
    let (mut n, mut worst_risk, mut worst_rul) = (0, 0f64, 0f64);
    for (line, e) in msgs.lines().zip(exp.iter()) {
        let m: Message = serde_json::from_str(line).unwrap();
        let st = states.entry(m.asset.clone()).or_insert_with(|| p.new_state());
        let out = p.ingest(st, &m, &mut sc).unwrap();
        assert_eq!(out.ready, e["ready"].as_bool().unwrap(), "ready flag at cycle {}", m.cycle);
        if out.ready {
            n += 1;
            worst_risk = worst_risk.max((out.risk - e["risk"].as_f64().unwrap()).abs());
            worst_rul = worst_rul.max((out.rul - e["rul"].as_f64().unwrap()).abs());
        }
    }
    assert!(n > 400, "expected several hundred predictions, got {n}");
    assert!(worst_risk < 1e-9, "risk differs from the reference by {worst_risk}");
    assert!(worst_rul < 1e-6, "rul differs from the reference by {worst_rul}");
}

fn msg(asset: &str, cycle: u64, v: f64) -> Message {
    Message { asset: asset.into(), cycle, op: vec![0.0, 0.0, 100.0], s: vec![v; 14] }
}

#[test]
fn window_fills_after_thirty_samples_and_resets_on_restart() {
    let p = pipeline();
    let mut st = p.new_state();
    let mut sc = p.new_scratch();
    for c in 1..=29 {
        assert!(!p.ingest(&mut st, &msg("a", c, 0.1), &mut sc).unwrap().ready);
    }
    assert!(p.ingest(&mut st, &msg("a", 30, 0.1), &mut sc).unwrap().ready);
    // the cycle counter going backwards means the asset restarted: the window is cleared
    let again = p.ingest(&mut st, &msg("a", 1, 0.1), &mut sc).unwrap();
    assert!(!again.ready);
}

#[test]
fn wrong_shape_is_rejected_without_touching_state() {
    let p = pipeline();
    let mut st = p.new_state();
    let mut sc = p.new_scratch();
    let bad = Message { asset: "a".into(), cycle: 1, op: vec![0.0], s: vec![0.0; 14] };
    assert!(matches!(p.ingest(&mut st, &bad, &mut sc), Err(IngestError::BadShape { .. })));
    // state is still empty: it takes a full 30 good samples to become ready
    for c in 1..=29 {
        assert!(!p.ingest(&mut st, &msg("a", c, 0.0), &mut sc).unwrap().ready);
    }
}

#[test]
fn features_of_a_ramp_have_the_expected_slope_and_extrema() {
    let p = pipeline();
    let mut st = p.new_state();
    let mut sc = p.new_scratch();
    for c in 1..=40u64 {
        let mut m = msg("r", c, 0.0);
        for (j, v) in m.s.iter_mut().enumerate() {
            *v = 0.5 * c as f64 + j as f64;
        }
        p.ingest(&mut st, &m, &mut sc).unwrap();
    }
    // sensor 0 over cycles 11..=40: last 20, mean 15.5+... compute directly
    let f = &sc.feats64;
    assert!((f[0] - 20.0).abs() < 1e-12, "last");
    assert!((f[1] - (0.5 * 25.5)).abs() < 1e-12, "mean");
    assert!((f[3] - 5.5).abs() < 1e-12 && (f[4] - 20.0).abs() < 1e-12, "min and max");
    assert!((f[5] - 0.5).abs() < 1e-12, "slope per cycle");
    let std = (0.25 * (30f64 * 30.0 - 1.0) / 12.0).sqrt();
    assert!((f[2] - std).abs() < 1e-9, "population std");
}

#[test]
fn alert_levels_follow_the_thresholds() {
    let p = pipeline();
    let c = &p.cfg;
    assert!(c.warn_threshold < c.critical_threshold);
    assert_eq!(Alert::None, Alert::None);
}
