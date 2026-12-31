// Per-frontend metrics reporter (contract: stacks/CONTRACT.md). Frameworks call beginBatch() when a batch arrives and
// endBatch() once their DOM update has been flushed synchronously; the reporter measures the rest (next paint) itself.
import type { Pred } from './live';

export class MetricsReporter {
  private updates = 0; private e2e: number[] = []; private paint: number[] = []; private render: number[] = []; private longTasks = 0; private frames = 0;
  private lastPost = performance.now(); private t0 = 0;
  private enabled: boolean;

  constructor(private stack: string) {
    const q = new URLSearchParams(location.search);
    this.stack = q.get('stack') ?? stack; // the Arena names the stack (backend + frontend) so that two React apps on different backends stay apart
    this.enabled = window.parent !== window || q.get('metrics') === '1';
    (window as any).__racMetrics = [];
    if (!this.enabled) return;
    try { new PerformanceObserver((l) => (this.longTasks += l.getEntries().length)).observe({ entryTypes: ['longtask'] }); } catch { /* not supported */ }
    const raf = () => { this.frames++; requestAnimationFrame(raf); };
    requestAnimationFrame(raf);
  }

  beginBatch() { this.t0 = performance.now(); }

  /** call after the framework flushed the DOM; renderMs is the scripting time from beginBatch to this call */
  endBatch(updates: Pred[]) {
    if (!this.enabled) return;
    const renderMs = performance.now() - this.t0;
    this.render.push(renderMs);
    this.updates += updates.length;
    const ingest = updates.map((u) => u.ingest_ms).filter((v): v is number => typeof v === 'number');
    // end-to-end: telemetry arrival at the service -> DOM updated (framework flush done). Measured here, so it also works in
    // hidden or off-screen frames, which the browser never paints. The paint time is added when a frame does get painted.
    const now = performance.timeOrigin + performance.now();
    if (ingest.length) { const l = ingest.map((v) => now - v).sort((a, b) => a - b); this.e2e.push(l[Math.floor(l.length / 2)]); }
    requestAnimationFrame(() => setTimeout(() => {
      if (ingest.length) { const n2 = performance.timeOrigin + performance.now(); const l = ingest.map((v) => n2 - v).sort((a, b) => a - b); this.paint.push(l[Math.floor(l.length / 2)]); }
    }, 0));
    const t = performance.now();
    if (t - this.lastPost >= 1000) this.post(t);
  }

  private post(t: number) {
    const med = (a: number[]) => (a.length ? [...a].sort((x, y) => x - y)[Math.floor(a.length / 2)] : null);
    const mem = (performance as any).memory?.usedJSHeapSize;
    const mean = (a: number[]) => (a.length ? a.reduce((s, x) => s + x, 0) / a.length : null); // browsers with 1 ms timers report 0 or 1: the mean recovers the fraction
    const msg = { type: 'rac-metrics', stack: this.stack, e2e_ms: med(this.e2e), paint_ms: med(this.paint), render_ms: med(this.render), render_mean_ms: mean(this.render), updates: this.updates,
                  heap_mb: mem ? mem / 1048576 : null, long_tasks: this.longTasks, fps: this.frames / ((t - this.lastPost) / 1000), t: Date.now() };
    (window as any).__racMetrics.push(msg);
    if (window.parent !== window) window.parent.postMessage(msg, '*');
    this.e2e = []; this.paint = []; this.render = []; this.updates = 0; this.longTasks = 0; this.frames = 0; this.lastPost = t;
  }
}
