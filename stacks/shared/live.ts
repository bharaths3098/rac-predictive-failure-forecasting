// Framework-neutral data layer of the Live view (contract: stacks/CONTRACT.md).
// Connects to /v1/stream (Server-Sent Events), keeps the fleet, polls stats and history and reports metrics.

export interface Pred { asset: string; cycle: number; ready: boolean; risk: number; rul: number; alert: 'none' | 'warn' | 'critical'; ingest_ms?: number }
export interface Stat { t: number; rps: number; errors: number; p50_us: number; p99_us: number; rss_mb: number; cpu_s: number; assets: number }
export interface Hist { cycle: number; risk: number; rul: number }
export interface Model { dataset?: string; synthetic?: boolean; warn_threshold: number; critical_threshold: number; runtime?: string }

export const SHOW = 60;
export const rank = (m: Map<string, Pred>): Pred[] => [...m.values()].filter((p) => p.ready).sort((a, b) => b.risk - a.risk);

export class LiveStore {
  fleet = new Map<string, Pred>();
  model: Model | null = null;
  stats: Stat[] = [];
  history: Hist[] = [];
  alerts: { at: string; type: string; asset: string; level: string; risk: number }[] = [];
  selected: string | null = null;
  onBatch: (updates: Pred[], recvPerf: number) => void = () => {};
  onSlow: () => void = () => {};
  private es: EventSource | null = null;
  private timers: number[] = [];

  constructor(private base = '') {}

  async start() {
    try { this.model = await (await fetch(this.base + '/v1/model')).json(); } catch { /* backend not ready yet */ }
    this.es = new EventSource(this.base + '/v1/stream');
    this.es.onmessage = (m) => {
      const recv = performance.now();
      const msg = JSON.parse(m.data) as { t: number; updates: Pred[] };
      for (const u of msg.updates) this.fleet.set(u.asset, u);
      this.onBatch(msg.updates, recv);
    };
    const ev = new EventSource(this.base + '/v1/events');
    ev.onmessage = (m) => {
      const e = JSON.parse(m.data);
      this.alerts = [{ at: new Date().toLocaleTimeString(), type: e.type, asset: e.asset, level: e.level, risk: e.risk }, ...this.alerts].slice(0, 30);
      this.onSlow();
    };
    const poll = async () => {
      try {
        this.stats = (await (await fetch(this.base + '/v1/stats')).json()).slice(-120);
        if (this.selected) this.history = await (await fetch(`${this.base}/v1/assets/${encodeURIComponent(this.selected)}/history`)).json();
      } catch { /* ignore */ }
      this.onSlow();
    };
    poll();
    this.timers.push(window.setInterval(poll, 1000));
  }

  select(id: string) { this.selected = id; this.history = []; this.onSlow(); }
  stop() { this.es?.close(); this.timers.forEach(clearInterval); }
}
