//! MQTT ingestion bridge: subscribes to `rac/+/telemetry`, runs every payload through the
//! same pipeline as the HTTP endpoint and publishes alert transitions to `rac/<asset>/alert`.

use crate::{process, AppState};
use rac_core::Alert;
use rumqttc::{AsyncClient, Event, MqttOptions, Packet, QoS};
use std::collections::HashMap;
use std::sync::Arc;
use std::time::Duration;

pub async fn run(state: Arc<AppState>, addr: String) {
    let (host, port) = match addr.rsplit_once(':') {
        Some((h, p)) => (h.to_string(), p.parse::<u16>().unwrap_or(1883)),
        None => (addr.clone(), 1883),
    };
    let mut opts = MqttOptions::new("rac-server", host, port);
    opts.set_keep_alive(Duration::from_secs(30));
    opts.set_max_packet_size(1 << 20, 1 << 20);
    let (client, mut eventloop) = AsyncClient::new(opts, 8192);
    let mut last_alert: HashMap<String, Alert> = HashMap::new();
    eprintln!("mqtt: connecting to {addr}");
    loop {
        match eventloop.poll().await {
            Ok(Event::Incoming(Packet::ConnAck(_))) => {
                eprintln!("mqtt: connected, subscribing to rac/+/telemetry");
                let _ = client.subscribe("rac/+/telemetry", QoS::AtMostOnce).await;
            }
            Ok(Event::Incoming(Packet::Publish(p))) => {
                if let Ok(pred) = process(&state, &p.payload) {
                    let prev = last_alert.insert(pred.asset.clone(), pred.alert).unwrap_or(Alert::None);
                    if pred.ready && prev != pred.alert {
                        let body = serde_json::json!({
                            "asset": pred.asset, "cycle": pred.cycle, "level": pred.alert,
                            "risk": pred.risk, "rul": pred.rul
                        });
                        let _ = client
                            .try_publish(format!("rac/{}/alert", pred.asset), QoS::AtMostOnce, false, body.to_string());
                    }
                }
            }
            Ok(_) => {}
            Err(e) => {
                eprintln!("mqtt: connection error: {e}; retrying in 1 s");
                tokio::time::sleep(Duration::from_secs(1)).await;
            }
        }
    }
}
