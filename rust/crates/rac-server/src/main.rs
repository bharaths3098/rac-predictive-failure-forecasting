//! RAC predictive failure forecasting service (Rust + Tokio + Actix Web).
//!
//! Benchmark mode (default) does exactly the work shared with the Python and
//! Java reference services: parse JSON -> update the asset window -> features ->
//! risk + RUL inference -> JSON response.  `--demo` additionally keeps fleet
//! state, history and an alert event stream for the dashboard.

mod metrics;
#[cfg(feature = "mqtt")]
mod mqtt;

use actix_cors::Cors;
use actix_web::{web, App, HttpResponse, HttpServer};
use clap::Parser;
use metrics::Metrics;
use parking_lot::Mutex;
use rac_core::{Alert, AssetState, Message, Pipeline, Prediction, Scratch};
use serde::Serialize;
use std::cell::RefCell;
use std::collections::{HashMap, VecDeque};
use std::hash::{Hash, Hasher};
use std::time::Instant;
use tokio::sync::broadcast;

const SHARDS: usize = 64;
const HISTORY: usize = 600;

#[derive(Parser, Debug)]
#[command(version, about = "RAC predictive failure forecasting service")]
struct Args {
    /// Path to the exported model (models/export.json)
    #[arg(long, default_value = "models/export.json")]
    model: String,
    #[arg(long, default_value = "127.0.0.1:8080")]
    bind: String,
    /// Actix worker threads (0 = number of logical CPUs)
    #[arg(long, default_value_t = 0)]
    workers: usize,
    /// Keep fleet state, history and event stream for the dashboard
    #[arg(long)]
    demo: bool,
    /// Serve a built dashboard from this directory
    #[arg(long)]
    static_dir: Option<String>,
    /// Optional path to the benchmark/ML results folder served under /results
    #[arg(long)]
    results_dir: Option<String>,
    /// Subscribe to `rac/+/telemetry` on this MQTT broker (host:port) and publish alerts to `rac/<asset>/alert`
    #[arg(long)]
    mqtt: Option<String>,
}

#[derive(Serialize, Clone)]
struct HistPoint {
    cycle: u64,
    risk: f64,
    rul: f64,
}

pub(crate) struct AppState {
    pub(crate) pipe: Pipeline,
    shards: Vec<Mutex<HashMap<String, AssetState>>>,
    history: Mutex<HashMap<String, VecDeque<HistPoint>>>,
    demo: bool,
    metrics: Metrics,
    events: broadcast::Sender<String>,
    updates: broadcast::Sender<String>,
    model_bytes: usize,
}

thread_local! {
    static SCRATCH: RefCell<Option<Scratch>> = const { RefCell::new(None) };
}

fn shard_of(asset: &str) -> usize {
    let mut h = std::collections::hash_map::DefaultHasher::new();
    asset.hash(&mut h);
    (h.finish() as usize) % SHARDS
}

/// Transport-independent ingestion: parse -> window -> features -> inference.
/// Shared by the HTTP endpoint and the MQTT subscriber.
pub(crate) fn process(state: &AppState, body: &[u8]) -> Result<Prediction, String> {
    let t0 = Instant::now();
    let msg: Message = match serde_json::from_slice(body) {
        Ok(m) => m,
        Err(e) => {
            state.metrics.bad_request();
            return Err(format!("invalid json: {}", e.to_string().replace('"', "'")));
        }
    };
    let result = {
        let mut shard = state.shards[shard_of(&msg.asset)].lock();
        let st = shard.entry(msg.asset.clone()).or_insert_with(|| state.pipe.new_state());
        SCRATCH.with(|cell| {
            let mut slot = cell.borrow_mut();
            let sc = slot.get_or_insert_with(|| state.pipe.new_scratch());
            let r = state.pipe.ingest(st, &msg, sc);
            if state.demo {
                if let Ok(p) = &r {
                    st.last = Some(p.clone());
                }
            }
            r
        })
    };
    match result {
        Ok(pred) => {
            if state.demo && pred.ready {
                record_demo(state, &pred);
            }
            if state.demo && state.updates.receiver_count() > 0 {
                let ingest_ms = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs_f64() * 1000.0).unwrap_or(0.0);
                let _ = state.updates.send(serde_json::json!({
                    "asset": pred.asset, "cycle": pred.cycle, "ready": pred.ready, "risk": pred.risk,
                    "rul": pred.rul, "alert": pred.alert, "ingest_ms": ingest_ms,
                }).to_string());
            }
            state.metrics.ok(pred.alert, t0.elapsed());
            Ok(pred)
        }
        Err(e) => {
            state.metrics.bad_request();
            Err(e.to_string())
        }
    }
}

async fn ingest(state: web::Data<AppState>, body: web::Bytes) -> HttpResponse {
    match process(&state, &body) {
        Ok(pred) => HttpResponse::Ok()
            .content_type("application/json")
            .body(serde_json::to_vec(&pred).unwrap()),
        Err(e) => HttpResponse::BadRequest()
            .content_type("application/json")
            .body(format!("{{\"error\":\"{}\"}}", e.replace('"', "'"))),
    }
}

fn record_demo(state: &AppState, p: &Prediction) {
    let mut hist = state.history.lock();
    let h = hist.entry(p.asset.clone()).or_default();
    // a cycle counter that goes backwards is a new run of the asset: start a fresh trajectory
    if h.back().map(|x| p.cycle <= x.cycle).unwrap_or(false) {
        h.clear();
    }
    let prev_alert = h.back().map(|x| x.risk);
    h.push_back(HistPoint { cycle: p.cycle, risk: p.risk, rul: p.rul });
    if h.len() > HISTORY {
        h.pop_front();
    }
    let was = prev_alert.map(|r| r >= state.pipe.cfg.warn_threshold).unwrap_or(false);
    let now = p.alert != Alert::None;
    if now != was {
        let ev = serde_json::json!({
            "type": if now { "alert" } else { "clear" },
            "asset": p.asset, "cycle": p.cycle, "risk": p.risk, "rul": p.rul, "level": p.alert,
        });
        let _ = state.events.send(ev.to_string());
    }
}

async fn health(state: web::Data<AppState>) -> HttpResponse {
    HttpResponse::Ok().json(serde_json::json!({
        "status": "ok",
        "assets": state.shards.iter().map(|s| s.lock().len()).sum::<usize>(),
        "demo": state.demo,
    }))
}

async fn prometheus(state: web::Data<AppState>) -> HttpResponse {
    let assets: usize = state.shards.iter().map(|s| s.lock().len()).sum();
    HttpResponse::Ok()
        .content_type("text/plain; version=0.0.4")
        .body(state.metrics.render(assets))
}

async fn model_info(state: web::Data<AppState>) -> HttpResponse {
    let c = &state.pipe.cfg;
    HttpResponse::Ok().json(serde_json::json!({
        "synthetic": c.synthetic, "window": c.window, "n_features": state.pipe.n_features(),
        "horizon_cycles": c.horizon_cycles, "warn_threshold": c.warn_threshold,
        "critical_threshold": c.critical_threshold, "rul_cap": c.rul_cap,
        "classifier": {"trees": c.classifier.n_trees(), "nodes": c.classifier.n_nodes()},
        "rul": {"trees": c.rul.n_trees(), "nodes": c.rul.n_nodes()},
        "model_file_bytes": state.model_bytes,
        "dataset": (!c.dataset.is_empty()).then(|| c.dataset.clone()), "runtime": "rust", "version": env!("CARGO_PKG_VERSION"),
    }))
}

async fn fleet(state: web::Data<AppState>) -> HttpResponse {
    let mut out: Vec<Prediction> = Vec::new();
    for s in &state.shards {
        for st in s.lock().values() {
            if let Some(p) = &st.last {
                out.push(p.clone());
            }
        }
    }
    out.sort_by(|a, b| a.asset.cmp(&b.asset));
    HttpResponse::Ok().json(out)
}

async fn asset_history(state: web::Data<AppState>, path: web::Path<String>) -> HttpResponse {
    let id = path.into_inner();
    let h = state.history.lock();
    match h.get(&id) {
        Some(v) => HttpResponse::Ok().json(v),
        None => HttpResponse::NotFound().json(serde_json::json!({"error": "unknown asset"})),
    }
}

async fn stats_series(state: web::Data<AppState>) -> HttpResponse {
    HttpResponse::Ok().json(state.metrics.series())
}

async fn events(state: web::Data<AppState>) -> HttpResponse {
    use futures_util::StreamExt;
    use tokio_stream::wrappers::BroadcastStream;
    let rx = state.events.subscribe();
    let stream = BroadcastStream::new(rx).filter_map(|m| async move {
        m.ok().map(|s| Ok::<_, actix_web::Error>(web::Bytes::from(format!("data: {s}\n\n"))))
    });
    HttpResponse::Ok()
        .content_type("text/event-stream")
        .insert_header(("Cache-Control", "no-cache"))
        .streaming(stream)
}

/// Batched push of prediction updates (contract: stacks/CONTRACT.md).
async fn stream(state: web::Data<AppState>) -> HttpResponse {
    let rx = state.updates.subscribe();
    let tick = actix_web::rt::time::interval(std::time::Duration::from_millis(100));
    let s = futures_util::stream::unfold((rx, tick), |(mut rx, mut tick)| async move {
        let mut batch: Vec<String> = Vec::new();
        loop {
            tokio::select! {
                r = rx.recv() => match r {
                    Ok(m) => batch.push(m),
                    Err(broadcast::error::RecvError::Lagged(_)) => {}
                    Err(_) => return None,
                },
                _ = tick.tick() => {
                    if !batch.is_empty() { break; }
                }
            }
        }
        let now = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs_f64() * 1000.0).unwrap_or(0.0);
        let body = format!("data: {{\"t\":{now},\"updates\":[{}]}}\n\n", batch.join(","));
        Some((Ok::<_, actix_web::Error>(web::Bytes::from(body)), (rx, tick)))
    });
    HttpResponse::Ok()
        .content_type("text/event-stream")
        .insert_header(("Cache-Control", "no-cache"))
        .streaming(s)
}

async fn reset(state: web::Data<AppState>) -> HttpResponse {
    for s in &state.shards {
        s.lock().clear();
    }
    state.history.lock().clear();
    HttpResponse::Ok().json(serde_json::json!({"status": "reset"}))
}

#[actix_web::main]
async fn main() -> std::io::Result<()> {
    let args = Args::parse();
    let bytes = std::fs::read(&args.model)
        .unwrap_or_else(|e| panic!("cannot read model {}: {e}", args.model));
    let pipe = Pipeline::from_json(&bytes).expect("invalid model export");
    let workers = if args.workers == 0 {
        std::thread::available_parallelism().map(|n| n.get()).unwrap_or(1)
    } else {
        args.workers
    };
    let (tx, _) = broadcast::channel(1024);
    let (utx, _) = broadcast::channel(8192);
    let state = web::Data::new(AppState {
        pipe,
        shards: (0..SHARDS).map(|_| Mutex::new(HashMap::new())).collect(),
        history: Mutex::new(HashMap::new()),
        demo: args.demo,
        metrics: Metrics::new(),
        events: tx,
        updates: utx,
        model_bytes: bytes.len(),
    });

    let st2 = state.clone();
    actix_web::rt::spawn(async move {
        let mut tick = actix_web::rt::time::interval(std::time::Duration::from_secs(1));
        loop {
            tick.tick().await;
            let assets: usize = st2.shards.iter().map(|s| s.lock().len()).sum();
            st2.metrics.sample(assets);
        }
    });

    #[cfg(feature = "mqtt")]
    if let Some(addr) = args.mqtt.clone() {
        let st = state.clone().into_inner();
        actix_web::rt::spawn(mqtt::run(st, addr));
    }
    #[cfg(not(feature = "mqtt"))]
    if args.mqtt.is_some() {
        eprintln!("built without the `mqtt` feature; ignoring --mqtt");
    }
    eprintln!(
        "rac-server listening on http://{} (workers={}, demo={}, trees={}+{})",
        args.bind, workers, args.demo,
        state.pipe.cfg.classifier.n_trees(), state.pipe.cfg.rul.n_trees()
    );
    let static_dir = args.static_dir.clone();
    let results_dir = args.results_dir.clone();
    HttpServer::new(move || {
        let mut app = App::new()
            .app_data(state.clone())
            .app_data(web::PayloadConfig::new(1 << 20))
            .wrap(Cors::permissive())
            .route("/v1/ingest", web::post().to(ingest))
            .route("/health", web::get().to(health))
            .route("/metrics", web::get().to(prometheus))
            .route("/v1/model", web::get().to(model_info))
            .route("/v1/fleet", web::get().to(fleet))
            .route("/v1/assets/{id}/history", web::get().to(asset_history))
            .route("/v1/stats", web::get().to(stats_series))
            .route("/v1/events", web::get().to(events))
            .route("/v1/stream", web::get().to(stream))
            .route("/v1/reset", web::post().to(reset));
        if let Some(r) = &results_dir {
            app = app.service(actix_files::Files::new("/results", r.clone()));
        }
        if let Some(d) = &static_dir {
            app = app.service(actix_files::Files::new("/", d.clone()).index_file("index.html"));
        }
        app
    })
    .workers(workers)
    .backlog(2048)
    // same idle-connection timeout as aiohttp's default (75 s); Actix's own default is 5 s
    .keep_alive(std::time::Duration::from_secs(75))
    .bind(&args.bind)?
    .run()
    .await
}
