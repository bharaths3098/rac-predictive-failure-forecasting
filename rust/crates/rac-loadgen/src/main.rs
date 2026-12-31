//! Load generator and fleet replayer.
//!
//! * `steady`   – constant aggregate message rate (open loop).
//! * `burst`    – base rate with periodic multiplicative bursts (open loop).
//! * `fault`    – steady rate with malformed payloads and connection resets;
//!                server crashes/restarts are driven by the harness and show up
//!                as gaps in the success time series.
//! * `saturate` – closed loop, as fast as the service allows (capacity test).
//!
//! Open-loop profiles measure latency from the *intended* send time of every
//! message, so a stalled server cannot hide queueing delay (coordinated
//! omission).  Each asset keeps at most one request in flight, which preserves
//! the per-asset ordering that a window-based model requires.

use clap::Parser;
use hdrhistogram::Histogram;
use parking_lot::Mutex;
use rand::{rngs::StdRng, Rng, SeedableRng};
use serde_json::json;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering::Relaxed};
use std::sync::Arc;
use std::time::{Duration, Instant};
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::TcpStream;
use tokio::sync::Semaphore;

#[derive(Parser, Debug, Clone)]
#[command(version, about = "RAC load generator")]
struct Args {
    #[arg(long, default_value = "http://127.0.0.1:8080")]
    targets: String,
    #[arg(long, default_value = "data/synthetic/test.csv")]
    data: String,
    #[arg(long, default_value_t = 400)]
    assets: usize,
    #[arg(long, default_value_t = 64)]
    connections: usize,
    #[arg(long, default_value = "steady")]
    profile: String,
    /// Aggregate messages per second (open-loop profiles)
    #[arg(long, default_value_t = 2000.0)]
    rate: f64,
    /// Real-time pacing: every asset emits one cycle every this many seconds (overrides --rate; 1.0 = one reading per second)
    #[arg(long, default_value_t = 0.0)]
    cycle_seconds: f64,
    /// One asset per engine of the CSV, named E<engine id> (use with --assets 0 for "all engines")
    #[arg(long)]
    asset_from_engine: bool,
    #[arg(long, default_value_t = 30.0)]
    duration: f64,
    #[arg(long, default_value_t = 5.0)]
    warmup: f64,
    #[arg(long, default_value_t = 6.0)]
    burst_mult: f64,
    #[arg(long, default_value_t = 10.0)]
    burst_every: f64,
    #[arg(long, default_value_t = 2.0)]
    burst_len: f64,
    #[arg(long, default_value_t = 0.05)]
    bad_frac: f64,
    #[arg(long, default_value_t = 0.005)]
    reset_frac: f64,
    #[arg(long, default_value_t = 5000)]
    timeout_ms: u64,
    /// Start every asset at a random cycle (demo: fleet at mixed health)
    #[arg(long)]
    stagger: bool,
    #[arg(long, default_value = "/v1/ingest")]
    path: String,
    #[arg(long, default_value_t = 1)]
    seed: u64,
    #[arg(long, default_value = "run")]
    label: String,
    #[arg(long)]
    out: Option<String>,
    /// Wait until this Unix time (seconds) before the first message, so that several load generators start together
    #[arg(long)]
    start_at: Option<f64>,
    /// `http` (benchmark) or `mqtt` (demo: QoS 0 publish to rac/<asset>/telemetry; no latency is measured)
    #[arg(long, default_value = "http")]
    transport: String,
    #[arg(long, default_value = "127.0.0.1:1883")]
    mqtt_addr: String,
    /// Do not stop on connection errors at start (wait for the server)
    #[arg(long, default_value_t = 10.0)]
    wait_ready: f64,
}

// ------------------------------------------------------------------ data ----
fn load_bodies(path: &str, assets: usize, from_engine: bool) -> Vec<(String, Vec<Vec<u8>>)> {
    let text = std::fs::read_to_string(path).unwrap_or_else(|e| panic!("cannot read {path}: {e}"));
    let mut lines = text.lines();
    let header: Vec<&str> = lines.next().expect("empty csv").split(',').collect();
    let col = |n: &str| header.iter().position(|h| *h == n).unwrap_or_else(|| panic!("missing column {n}"));
    let ieng = col("engine");
    let icyc = col("cycle");
    let iop: Vec<usize> = (1..=3).map(|i| col(&format!("op{i}"))).collect();
    let isn: Vec<usize> = (1..=14).map(|i| col(&format!("s{i}"))).collect();
    let mut engines: Vec<(String, Vec<(u64, String)>)> = Vec::new();
    let mut cur = String::new();
    for l in lines {
        let f: Vec<&str> = l.split(',').collect();
        if f[ieng] != cur {
            cur = f[ieng].to_string();
            engines.push((cur.clone(), Vec::new()));
        }
        let ops: Vec<&str> = iop.iter().map(|&i| f[i]).collect();
        let sens: Vec<&str> = isn.iter().map(|&i| f[i]).collect();
        let tail = format!("\"op\":[{}],\"s\":[{}]}}", ops.join(","), sens.join(","));
        engines.last_mut().unwrap().1.push((f[icyc].parse().unwrap(), tail));
    }
    let n = if assets == 0 { engines.len() } else { assets };
    (0..n)
        .map(|a| {
            let (eid, rows) = &engines[a % engines.len()];
            let name = if from_engine && a < engines.len() { format!("E{eid}") } else { format!("A{a:04}") };
            let bodies = rows
                .iter()
                .map(|(cyc, tail)| format!("{{\"asset\":\"{name}\",\"cycle\":{cyc},{tail}").into_bytes())
                .collect();
            (name, bodies)
        })
        .collect()
}

// ------------------------------------------------------------------ http ----
struct Conn {
    s: TcpStream,
    buf: Vec<u8>,
}

struct Target {
    addr: String,
    host: String,
    idle: Mutex<Vec<Conn>>,
    sem: Arc<Semaphore>,
}

async fn connect(t: &Target) -> std::io::Result<Conn> {
    let s = TcpStream::connect(&t.addr).await?;
    s.set_nodelay(true)?;
    Ok(Conn { s, buf: Vec::with_capacity(1024) })
}

#[derive(Debug)]
enum ReqErr {
    Io,
    Timeout,
}

/// Returns (status, reusable)
async fn roundtrip(c: &mut Conn, req: &[u8]) -> std::io::Result<(u16, bool)> {
    c.buf.clear();
    c.s.write_all(req).await?;
    let mut tmp = [0u8; 2048];
    let mut header_end = None;
    while header_end.is_none() {
        let n = c.s.read(&mut tmp).await?;
        if n == 0 {
            return Err(std::io::ErrorKind::UnexpectedEof.into());
        }
        c.buf.extend_from_slice(&tmp[..n]);
        header_end = c.buf.windows(4).position(|w| w == b"\r\n\r\n");
    }
    let he = header_end.unwrap() + 4;
    let head = String::from_utf8_lossy(&c.buf[..he]).to_ascii_lowercase();
    let status: u16 = head.split_whitespace().nth(1).and_then(|s| s.parse().ok()).unwrap_or(0);
    let clen: usize = head
        .lines()
        .find_map(|l| l.strip_prefix("content-length:").map(|v| v.trim().parse().unwrap_or(0)))
        .unwrap_or(0);
    let close = head.contains("connection: close");
    while c.buf.len() < he + clen {
        let n = c.s.read(&mut tmp).await?;
        if n == 0 {
            return Err(std::io::ErrorKind::UnexpectedEof.into());
        }
        c.buf.extend_from_slice(&tmp[..n]);
    }
    Ok((status, !close))
}

fn build_req(path: &str, host: &str, body: &[u8]) -> Vec<u8> {
    let mut r = format!(
        "POST {path} HTTP/1.1\r\nHost: {host}\r\nContent-Type: application/json\r\nContent-Length: {}\r\n\r\n",
        body.len()
    )
    .into_bytes();
    r.extend_from_slice(body);
    r
}

// ------------------------------------------------------------------ mqtt ----
fn mqtt_remaining(mut n: usize, out: &mut Vec<u8>) {
    loop {
        let mut b = (n % 128) as u8;
        n /= 128;
        if n > 0 {
            b |= 0x80;
        }
        out.push(b);
        if n == 0 {
            break;
        }
    }
}

async fn mqtt_connect(addr: &str) -> std::io::Result<TcpStream> {
    let mut s = TcpStream::connect(addr).await?;
    s.set_nodelay(true)?;
    let id = b"rac-loadgen";
    let mut body = vec![0, 4, b'M', b'Q', b'T', b'T', 4, 0x02, 0, 60];
    body.extend_from_slice(&(id.len() as u16).to_be_bytes());
    body.extend_from_slice(id);
    let mut pkt = vec![0x10];
    mqtt_remaining(body.len(), &mut pkt);
    pkt.extend_from_slice(&body);
    s.write_all(&pkt).await?;
    let mut ack = [0u8; 4];
    s.read_exact(&mut ack).await?;
    Ok(s)
}

fn mqtt_publish_packet(asset: &str, payload: &[u8]) -> Vec<u8> {
    let topic = format!("rac/{asset}/telemetry");
    let mut pkt = vec![0x30];
    mqtt_remaining(2 + topic.len() + payload.len(), &mut pkt);
    pkt.extend_from_slice(&(topic.len() as u16).to_be_bytes());
    pkt.extend_from_slice(topic.as_bytes());
    pkt.extend_from_slice(payload);
    pkt
}

// ----------------------------------------------------------------- stats ----
struct Bin {
    sent: u64,
    ok: u64,
    err: u64,
    hist: Option<Histogram<u64>>, // created on first sample: long demo runs would otherwise reserve GBs
}

struct Stats {
    hist_intended: Histogram<u64>,
    hist_service: Histogram<u64>,
    bins: Vec<Bin>,
    last_ok: Option<f64>,
    gaps: Vec<(f64, f64)>,
    max_gap: f64,
}

fn new_hist() -> Histogram<u64> {
    Histogram::new_with_bounds(1, 120_000_000, 3).unwrap()
}

fn new_bin_hist() -> Histogram<u64> {
    Histogram::new_with_bounds(1, 120_000_000, 2).unwrap()
}

#[derive(Default)]
struct Counters {
    sent: AtomicU64,
    ok: AtomicU64,
    expected_reject: AtomicU64,
    bad_status: AtomicU64,
    conn_err: AtomicU64,
    timeouts: AtomicU64,
    resets: AtomicU64,
    stale_retries: AtomicU64,
    ok_total_incl_warmup: AtomicU64,
}

struct Shared {
    n_assets: usize,
    mqtt: Option<tokio::sync::Mutex<TcpStream>>,
    args: Args,
    targets: Vec<Target>,
    counters: Counters,
    stats: Mutex<Stats>,
    start: Instant,
    stop: AtomicBool,
}

impl Shared {
    fn bin(&self, rel: f64) -> usize {
        rel.max(0.0) as usize
    }
    fn record_ok(&self, rel_due: f64, rel_send: f64, rel_done: f64) {
        let lat_i = ((rel_done - rel_due) * 1e6).max(1.0) as u64;
        let lat_s = ((rel_done - rel_send) * 1e6).max(1.0) as u64;
        let mut s = self.stats.lock();
        let b = self.bin(rel_done);
        if b < s.bins.len() {
            s.bins[b].ok += 1;
            let _ = s.bins[b].hist.get_or_insert_with(new_bin_hist).record(lat_i.min(119_000_000));
        }
        if rel_due >= self.args.warmup {
            let _ = s.hist_intended.record(lat_i.min(119_000_000));
            let _ = s.hist_service.record(lat_s.min(119_000_000));
            self.counters.ok.fetch_add(1, Relaxed);
        }
        if let Some(l) = s.last_ok {
            let gap = rel_done - l;
            if gap > 0.5 {
                s.gaps.push((l, rel_done));
            }
            if gap > s.max_gap {
                s.max_gap = gap;
            }
        }
        s.last_ok = Some(rel_done);
        self.counters.ok_total_incl_warmup.fetch_add(1, Relaxed);
    }
    fn record_err(&self, rel: f64) {
        let mut s = self.stats.lock();
        let b = self.bin(rel);
        if b < s.bins.len() {
            s.bins[b].err += 1;
        }
    }
    fn record_sent(&self, rel: f64) {
        let mut s = self.stats.lock();
        let b = self.bin(rel);
        if b < s.bins.len() {
            s.bins[b].sent += 1;
        }
        if rel >= self.args.warmup {
            self.counters.sent.fetch_add(1, Relaxed);
        }
    }
}

enum Outcome {
    Ok,
    Rejected,
}

/// One request/response; handles pooling, timeout and error accounting.
async fn send_one(sh: &Shared, ti: usize, body: &[u8], expect_bad: bool, reset: bool) -> Result<Outcome, ReqErr> {
    let t = &sh.targets[ti];
    let _permit = t.sem.clone().acquire_owned().await.unwrap();
    let pooled = t.idle.lock().pop();
    let reused = pooled.is_some();
    let mut conn = match pooled {
        Some(c) => c,
        None => match tokio::time::timeout(Duration::from_millis(sh.args.timeout_ms), connect(t)).await {
            Ok(Ok(c)) => c,
            Ok(Err(_)) => return Err(ReqErr::Io),
            Err(_) => return Err(ReqErr::Timeout),
        },
    };
    let req = build_req(&sh.args.path, &t.host, body);
    if reset {
        // abandon the connection mid-flight: write then drop without reading
        let _ = conn.s.write_all(&req).await;
        sh.counters.resets.fetch_add(1, Relaxed);
        return Ok(Outcome::Rejected);
    }
    let dur = Duration::from_millis(sh.args.timeout_ms);
    let mut res = tokio::time::timeout(dur, roundtrip(&mut conn, &req)).await;
    // A pooled connection that the server closed while idle fails before any response byte arrives.
    // Like every HTTP client, retry once on a fresh connection instead of reporting a service error.
    if reused && matches!(res, Ok(Err(_))) && conn.buf.is_empty() {
        sh.counters.stale_retries.fetch_add(1, Relaxed);
        conn = match tokio::time::timeout(dur, connect(t)).await {
            Ok(Ok(c)) => c,
            Ok(Err(_)) => return Err(ReqErr::Io),
            Err(_) => return Err(ReqErr::Timeout),
        };
        res = tokio::time::timeout(dur, roundtrip(&mut conn, &req)).await;
    }
    match res {
        Err(_) => Err(ReqErr::Timeout),
        Ok(Err(_)) => Err(ReqErr::Io),
        Ok(Ok((status, reusable))) => {
            if reusable {
                t.idle.lock().push(conn);
            }
            if (200..300).contains(&status) && !expect_bad {
                Ok(Outcome::Ok)
            } else if status == 400 && expect_bad {
                Ok(Outcome::Rejected)
            } else {
                sh.counters.bad_status.fetch_add(1, Relaxed);
                Err(ReqErr::Io)
            }
        }
    }
}

fn rate_mult(a: &Args, rel: f64) -> f64 {
    if a.profile == "burst" {
        // bursts start after the warm-up, so every burst lies inside the measured window
        let t = rel - a.warmup;
        if t >= 0.0 && (t % a.burst_every) < a.burst_len {
            return a.burst_mult;
        }
    }
    1.0
}

async fn asset_task(sh: Arc<Shared>, idx: usize, name: String, bodies: Arc<Vec<Vec<u8>>>, start_cycle: usize, seed: u64) {
    let a = &sh.args;
    let mut rng = StdRng::seed_from_u64(seed);
    let period = sh.n_assets as f64 / a.rate;
    let mut due = rng.gen::<f64>() * period; // phase spread over one period
    let mut k = start_cycle % bodies.len();
    let ti = idx % sh.targets.len();
    let end = a.duration + a.warmup;
    loop {
        if sh.stop.load(Relaxed) || due >= end {
            break;
        }
        let now = sh.start.elapsed().as_secs_f64();
        if due > now {
            tokio::time::sleep(Duration::from_secs_f64(due - now)).await;
        }
        let rel_send = sh.start.elapsed().as_secs_f64();
        let mut body = bodies[k].clone();
        let mut expect_bad = false;
        let mut reset = false;
        if a.profile == "fault" {
            let r: f64 = rng.gen();
            if r < a.bad_frac {
                body.truncate(body.len() / 2);
                expect_bad = true;
            } else if r < a.bad_frac + a.reset_frac {
                reset = true;
            }
        }
        sh.record_sent(due);
        if let Some(m) = &sh.mqtt {
            let _ = m.lock().await.write_all(&mqtt_publish_packet(&name, &body)).await;
            k = (k + 1) % bodies.len();
            due += period / rate_mult(a, due);
            continue;
        }
        let res = send_one(&sh, ti, &body, expect_bad, reset).await;
        let rel_done = sh.start.elapsed().as_secs_f64();
        match res {
            Ok(Outcome::Ok) => sh.record_ok(due, rel_send, rel_done),
            Ok(Outcome::Rejected) => {
                if !reset {
                    sh.counters.expected_reject.fetch_add(1, Relaxed);
                }
            }
            Err(ReqErr::Io) => {
                sh.counters.conn_err.fetch_add(1, Relaxed);
                sh.record_err(rel_done);
                tokio::time::sleep(Duration::from_millis(20)).await;
            }
            Err(ReqErr::Timeout) => {
                sh.counters.timeouts.fetch_add(1, Relaxed);
                sh.record_err(rel_done);
            }
        }
        // a failed request is not retried: the next sample is simply sent (the model treats
        // gaps in the window as ordinary samples; sensor streams do not stop for the server)
        k = (k + 1) % bodies.len();
        due += period / rate_mult(a, due);
    }
}

async fn saturate_conn(sh: Arc<Shared>, ci: usize, all: Arc<Vec<Arc<Vec<Vec<u8>>>>>, nconn: usize) {
    let a = &sh.args;
    let mine: Vec<usize> = (0..all.len()).filter(|i| i % nconn == ci).collect();
    if mine.is_empty() {
        return;
    }
    let mut pos: Vec<usize> = mine.iter().map(|_| 0).collect();
    let end = a.duration + a.warmup;
    let ti = ci % sh.targets.len();
    let mut j = 0usize;
    loop {
        let now = sh.start.elapsed().as_secs_f64();
        if now >= end || sh.stop.load(Relaxed) {
            break;
        }
        let m = j % mine.len();
        let bodies = &all[mine[m]];
        let body = &bodies[pos[m] % bodies.len()];
        pos[m] += 1;
        j += 1;
        let rel_send = now;
        sh.record_sent(now);
        match send_one(&sh, ti, body, false, false).await {
            Ok(Outcome::Ok) => sh.record_ok(rel_send, rel_send, sh.start.elapsed().as_secs_f64()),
            Ok(Outcome::Rejected) => {}
            Err(ReqErr::Io) => {
                sh.counters.conn_err.fetch_add(1, Relaxed);
                tokio::time::sleep(Duration::from_millis(20)).await;
            }
            Err(ReqErr::Timeout) => {
                sh.counters.timeouts.fetch_add(1, Relaxed);
            }
        }
    }
}

fn hist_summary(h: &Histogram<u64>) -> serde_json::Value {
    if h.len() == 0 {
        return json!({"count": 0});
    }
    json!({
        "count": h.len(), "mean_us": h.mean(), "min_us": h.min(),
        "p50_us": h.value_at_quantile(0.50), "p90_us": h.value_at_quantile(0.90),
        "p95_us": h.value_at_quantile(0.95), "p99_us": h.value_at_quantile(0.99),
        "p999_us": h.value_at_quantile(0.999), "max_us": h.max(),
    })
}

#[tokio::main]
async fn main() {
    let mut args = Args::parse();
    let targets: Vec<Target> = args
        .targets
        .split(',')
        .map(|u| {
            let host = u.trim().trim_start_matches("http://").trim_end_matches('/').to_string();
            Target {
                addr: host.clone(),
                host,
                idle: Mutex::new(Vec::new()),
                sem: Arc::new(Semaphore::new(args.connections)),
            }
        })
        .collect();

    // wait until every target answers (so that launching order does not matter)
    let t_wait = Instant::now();
    for t in targets.iter().filter(|_| args.transport == "http") {
        loop {
            if TcpStream::connect(&t.addr).await.is_ok() {
                break;
            }
            if t_wait.elapsed().as_secs_f64() > args.wait_ready {
                eprintln!("target {} not reachable after {}s", t.addr, args.wait_ready);
                std::process::exit(2);
            }
            tokio::time::sleep(Duration::from_millis(100)).await;
        }
    }

    let loaded = load_bodies(&args.data, args.assets, args.asset_from_engine);
    let n_assets = loaded.len();
    if args.cycle_seconds > 0.0 {
        args.rate = n_assets as f64 / args.cycle_seconds;
        args.assets = n_assets;
    }
    let names: Vec<String> = loaded.iter().map(|(n, _)| n.clone()).collect();
    let bodies: Vec<Arc<Vec<Vec<u8>>>> = loaded.into_iter().map(|(_, b)| Arc::new(b)).collect();
    let n_bins = ((args.duration + args.warmup).ceil() as usize + 15).min(7200);
    let mqtt = if args.transport == "mqtt" {
        Some(tokio::sync::Mutex::new(mqtt_connect(&args.mqtt_addr).await.expect("cannot connect to the MQTT broker")))
    } else {
        None
    };
    if let Some(t) = args.start_at {
        let now = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs_f64()).unwrap_or(0.0);
        if t > now {
            tokio::time::sleep(Duration::from_secs_f64(t - now)).await;
        }
    }
    let sh = Arc::new(Shared {
        n_assets,
        mqtt,
        args: args.clone(),
        targets,
        counters: Counters::default(),
        stats: Mutex::new(Stats {
            hist_intended: new_hist(),
            hist_service: new_hist(),
            bins: (0..n_bins).map(|_| Bin { sent: 0, ok: 0, err: 0, hist: None }).collect(),
            last_ok: None,
            gaps: Vec::new(),
            max_gap: 0.0,
        }),
        start: Instant::now(),
        stop: AtomicBool::new(false),
    });

    let start_unix = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs_f64())
        .unwrap_or(0.0);
    eprintln!("LOADGEN_START {start_unix:.3}");
    let mut rng = StdRng::seed_from_u64(args.seed);
    let mut handles = Vec::new();
    if args.profile == "saturate" {
        let all = Arc::new(bodies);
        let nconn = args.connections * sh.targets.len();
        for ci in 0..nconn {
            handles.push(tokio::spawn(saturate_conn(sh.clone(), ci, all.clone(), nconn)));
        }
    } else {
        for (i, b) in bodies.into_iter().enumerate() {
            let start_cycle = if args.stagger { rng.gen_range(0..b.len().max(1)) } else { 0 };
            handles.push(tokio::spawn(asset_task(sh.clone(), i, names[i].clone(), b, start_cycle, args.seed * 1_000_003 + i as u64)));
        }
    }
    for h in handles {
        let _ = h.await;
    }
    let total_secs = sh.start.elapsed().as_secs_f64();

    let st = sh.stats.lock();
    let c = &sh.counters;
    let ok = c.ok.load(Relaxed);
    let series: Vec<_> = st
        .bins
        .iter()
        .enumerate()
        .take_while(|(i, _)| (*i as f64) < total_secs.ceil())
        .map(|(i, b)| {
            json!({
                "t": i, "sent": b.sent, "ok": b.ok, "err": b.err,
                "p50_us": b.hist.as_ref().map(|h| h.value_at_quantile(0.5)).unwrap_or(0),
                "p99_us": b.hist.as_ref().map(|h| h.value_at_quantile(0.99)).unwrap_or(0),
                "max_us": b.hist.as_ref().map(|h| h.max()).unwrap_or(0),
            })
        })
        .collect();
    let out = json!({
        "label": args.label,
        "start_unix": start_unix,
        "config": {
            "targets": args.targets, "profile": args.profile, "assets": args.assets,
            "connections": args.connections, "rate": args.rate, "duration_s": args.duration,
            "warmup_s": args.warmup, "burst_mult": args.burst_mult, "burst_every_s": args.burst_every,
            "burst_len_s": args.burst_len, "bad_frac": args.bad_frac, "reset_frac": args.reset_frac,
            "seed": args.seed, "data": args.data,
        },
        "summary": {
            "measured_seconds": args.duration,
            "sent": c.sent.load(Relaxed), "ok": ok,
            "throughput_rps": ok as f64 / args.duration,
            "offered_rps": if args.profile == "saturate" { serde_json::Value::Null } else { json!(args.rate) },
            "expected_rejects": c.expected_reject.load(Relaxed),
            "unexpected_status": c.bad_status.load(Relaxed),
            "connection_errors": c.conn_err.load(Relaxed),
            "timeouts": c.timeouts.load(Relaxed),
            "forced_resets": c.resets.load(Relaxed),
            "stale_connection_retries": c.stale_retries.load(Relaxed),
            "max_success_gap_s": st.max_gap,
            "outage_gaps_s": st.gaps.iter().map(|(a, b)| json!({"from": a, "to": b, "len": b - a})).collect::<Vec<_>>(),
            "latency_from_intended_send": hist_summary(&st.hist_intended),
            "latency_service": hist_summary(&st.hist_service),
        },
        "series": series,
    });
    let s = serde_json::to_string_pretty(&out).unwrap();
    match &args.out {
        Some(p) => std::fs::write(p, s).unwrap(),
        None => println!("{s}"),
    }
}
