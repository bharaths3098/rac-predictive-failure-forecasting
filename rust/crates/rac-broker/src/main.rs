//! A deliberately small MQTT 3.1.1 broker for the demo and for CI: no persistence, no
//! authentication, QoS 0 delivery (publishes with QoS 1 are acknowledged), topic filters with
//! `+` and `#`.  Production deployments use Mosquitto / EMQX (see deploy/docker-compose.yml);
//! the service only needs a standard MQTT endpoint.

use clap::Parser;
use parking_lot::Mutex;
use std::sync::Arc;
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::{TcpListener, TcpStream};
use tokio::sync::mpsc;

#[derive(Parser)]
struct Args {
    #[arg(long, default_value = "127.0.0.1:1883")]
    bind: String,
}

struct Sub {
    id: u64,
    filters: Vec<String>,
    tx: mpsc::Sender<Vec<u8>>,
}

type Subs = Arc<Mutex<Vec<Sub>>>;

fn matches(filter: &str, topic: &str) -> bool {
    let mut f = filter.split('/');
    let mut t = topic.split('/');
    loop {
        match (f.next(), t.next()) {
            (Some("#"), _) => return true,
            (Some("+"), Some(_)) => {}
            (Some(a), Some(b)) if a == b => {}
            (None, None) => return true,
            _ => return false,
        }
    }
}

fn encode_remaining(mut n: usize, out: &mut Vec<u8>) {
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

async fn read_packet(r: &mut (impl AsyncReadExt + Unpin)) -> std::io::Result<(u8, Vec<u8>)> {
    let first = r.read_u8().await?;
    let (mut mult, mut len) = (1usize, 0usize);
    loop {
        let b = r.read_u8().await?;
        len += (b & 0x7f) as usize * mult;
        if b & 0x80 == 0 {
            break;
        }
        mult *= 128;
        if mult > 128 * 128 * 128 {
            return Err(std::io::ErrorKind::InvalidData.into());
        }
    }
    let mut body = vec![0u8; len];
    r.read_exact(&mut body).await?;
    Ok((first, body))
}

fn read_str(b: &[u8]) -> Option<(&str, &[u8])> {
    if b.len() < 2 {
        return None;
    }
    let n = u16::from_be_bytes([b[0], b[1]]) as usize;
    if b.len() < 2 + n {
        return None;
    }
    Some((std::str::from_utf8(&b[2..2 + n]).ok()?, &b[2 + n..]))
}

async fn handle(stream: TcpStream, subs: Subs, id: u64) {
    let _ = stream.set_nodelay(true);
    let (mut rd, mut wr) = stream.into_split();
    let (tx, mut rx) = mpsc::channel::<Vec<u8>>(16384);
    let writer = tokio::spawn(async move {
        while let Some(pkt) = rx.recv().await {
            if wr.write_all(&pkt).await.is_err() {
                break;
            }
        }
    });
    subs.lock().push(Sub { id, filters: Vec::new(), tx: tx.clone() });
    while let Ok((first, body)) = read_packet(&mut rd).await {
        match first >> 4 {
            1 => {
                let _ = tx.send(vec![0x20, 0x02, 0x00, 0x00]).await;
            }
            3 => {
                let qos = (first >> 1) & 3;
                let Some((topic, rest)) = read_str(&body) else { break };
                let (payload, pid) = if qos > 0 && rest.len() >= 2 {
                    (&rest[2..], Some([rest[0], rest[1]]))
                } else {
                    (rest, None)
                };
                if let Some(p) = pid {
                    let _ = tx.send(vec![0x40, 0x02, p[0], p[1]]).await;
                }
                let mut pkt = vec![0x30];
                encode_remaining(2 + topic.len() + payload.len(), &mut pkt);
                pkt.extend_from_slice(&(topic.len() as u16).to_be_bytes());
                pkt.extend_from_slice(topic.as_bytes());
                pkt.extend_from_slice(payload);
                for s in subs.lock().iter() {
                    if s.id != id && s.filters.iter().any(|f| matches(f, topic)) {
                        let _ = s.tx.try_send(pkt.clone()); // QoS 0: drop when the subscriber is slow
                    }
                }
            }
            8 => {
                if body.len() < 2 {
                    break;
                }
                let pid = [body[0], body[1]];
                let mut rest = &body[2..];
                let mut granted = Vec::new();
                while let Some((f, r)) = read_str(rest) {
                    if r.is_empty() {
                        break;
                    }
                    if let Some(s) = subs.lock().iter_mut().find(|s| s.id == id) {
                        s.filters.push(f.to_string());
                    }
                    granted.push(0u8);
                    rest = &r[1..];
                }
                let mut pkt = vec![0x90];
                encode_remaining(2 + granted.len(), &mut pkt);
                pkt.extend_from_slice(&pid);
                pkt.extend_from_slice(&granted);
                let _ = tx.send(pkt).await;
            }
            12 => {
                let _ = tx.send(vec![0xD0, 0x00]).await;
            }
            14 => break,
            _ => {}
        }
    }
    subs.lock().retain(|s| s.id != id);
    drop(tx);
    writer.abort();
}

#[tokio::main]
async fn main() {
    let args = Args::parse();
    let l = TcpListener::bind(&args.bind).await.expect("bind");
    eprintln!("rac-broker (MQTT 3.1.1, QoS0) listening on {}", args.bind);
    let subs: Subs = Arc::new(Mutex::new(Vec::new()));
    let mut next = 0u64;
    loop {
        if let Ok((s, _)) = l.accept().await {
            next += 1;
            tokio::spawn(handle(s, subs.clone(), next));
        }
    }
}
