// Fixed-work CPU probe: N threads (pin with taskset) each run the same deterministic
// integer + floating-point loop for a fixed number of iterations; prints total Mops/s.
use std::time::Instant;
fn work(seed: u64, iters: u64) -> f64 {
    let mut x = seed | 1;
    let mut acc = 0.0f64;
    for i in 0..iters {
        x ^= x << 13; x ^= x >> 7; x ^= x << 17;
        let f = ((x >> 11) as f64) * (1.0 / 9007199254740992.0);
        acc += (f * 1.0000001 + (i as f64) * 1e-12).sqrt();
    }
    acc
}
fn main() {
    let a: Vec<String> = std::env::args().collect();
    let threads: usize = a.get(1).and_then(|s| s.parse().ok()).unwrap_or(4);
    let iters: u64 = a.get(2).and_then(|s| s.parse().ok()).unwrap_or(60_000_000);
    let t0 = Instant::now();
    let hs: Vec<_> = (0..threads).map(|k| std::thread::spawn(move || work(0x9E3779B97F4A7C15u64.wrapping_mul(k as u64 + 1), iters))).collect();
    let s: f64 = hs.into_iter().map(|h| h.join().unwrap()).sum();
    let dt = t0.elapsed().as_secs_f64();
    println!("{{\"mops\": {:.2}, \"seconds\": {:.4}, \"check\": {:.6}}}", (threads as f64 * iters as f64) / dt / 1e6, dt, s);
}
