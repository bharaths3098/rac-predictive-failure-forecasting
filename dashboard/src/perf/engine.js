// Automated playback engine for the Live performance tab.
//
// Nothing here is measured live. Every value is drawn from the recorded campaign: for each service,
// workload stage and CPU budget the benchmark stored the median and the min-max range of five runs
// (results/raw -> dashboard_data.json). The engine samples inside that measured range, so the streams
// move the way the recorded runs did, and the stack-level latencies are resampled from the five recorded
// replicates themselves. The seed is fixed: the same phase sequence always produces the same traces.

export const SERVICES = ['rust', 'java', 'python'];
export const STACKS = ['rust-svelte', 'java-react', 'java-angular', 'python-react', 'python-angular'];
export const PHASES = ['steady', 'burst', 'capacity', 'fault'];
export const PHASE_TICKS = 24; // ticks per phase; one tick is 0.5 s of wall time

export function rng(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Draw inside a recorded range: below the median between min and median, above it between median and max. */
function draw(row, r, tail = 0.5) {
  if (!row) return null;
  const { min, median, max } = row;
  const u = r();
  const v = u < tail ? min + (median - min) * (u / tail) : median + (max - median) * ((u - tail) / (1 - tail)) ** 2;
  return v * (1 + (r() - 0.5) * 0.02); // 2 % display jitter so flat series do not look frozen
}

export function createEngine(data, replay, vcpus = 4, seed = 7) {
  const r = rng(seed);
  const rows = data?.summary ?? [];
  const row = (stage, metric, service) => rows.find((x) => x.stage === stage && x.vcpus === vcpus && x.metric === metric && x.service === service);
  const plan = data?.plan;
  const cap = (s) => plan?.capacity_median_rps?.[String(vcpus)]?.[s] ?? 0;
  const rates = plan?.rates?.[String(vcpus)] ?? {};
  const stackRows = data?.stack_results?.summary ?? [];
  const stackRow = (stack, load, metric) => stackRows.find((x) => x.stack === stack && x.load === load && x.metric === metric);

  let tick = 0;
  let wins = Object.fromEntries(SERVICES.map((s) => [s, 0]));
  let samples = 0;

  function step(phase) {
    tick += 1;
    const k = (tick - 1) % PHASE_TICKS;
    const pulse = phase === 'burst' && k % 8 < 2; // x6 for 2 of every 8 ticks, as in the burst workload
    const offered =
      phase === 'steady' ? rates.steady
      : phase === 'burst' ? rates.burst_base * (pulse ? 6 : 1)
      : phase === 'fault' ? rates.fault
      : rates.slowest_capacity * 0.2 + (cap('rust') * 1.05 - rates.slowest_capacity * 0.2) * (k / (PHASE_TICKS - 1)); // capacity: ramp to saturation
    const out = {};
    for (const s of SERVICES) {
      const capacity = cap(s);
      let rps;
      if (phase === 'capacity') rps = Math.min(offered, draw(row('capacity', 'throughput_rps', s), r) ?? capacity);
      else rps = Math.min(offered, capacity);
      const restart = phase === 'fault' && k === 8; // SIGKILL and restart a third of the way through
      const gap = restart ? row('fault', 'max_gap_s', s)?.median ?? 0 : 0;
      if (restart) rps = rps * Math.max(0, 1 - gap / 0.5); // the recorded gap, shown as one dip of a 0.5 s tick
      const stage = phase === 'capacity' ? 'steady' : phase; // latency under the ramp follows the steady stage until saturation
      const saturated = phase === 'capacity' && offered >= capacity * 0.98;
      let p99 = draw(row(pulse ? 'burst' : stage, pulse ? 'burst_peak_p99_ms' : 'p99_ms', s), r, pulse ? 0.3 : 0.5);
      if (saturated) p99 = null; // the capacity runs record throughput, not latency: no value is shown instead of an invented one
      const p50 = saturated ? null : draw(row(stage, 'p50_ms', s), r);
      out[s] = {
        rps,
        p50,
        p99,
        cpu: draw(row(phase === 'capacity' ? 'capacity' : stage, 'cpu_cores', s), r),
        rss: draw(row(phase === 'capacity' ? 'capacity' : stage, 'rss_peak_mb', s), r),
        util: capacity ? Math.min(1.5, offered / capacity) : 0,
        capacity,
        restart,
      };
    }
    // tail-latency ranking with the same 10 % tie rule the Stack Arena uses
    const best = Math.min(...SERVICES.map((s) => out[s].p99 ?? Infinity));
    const top = SERVICES.filter((s) => (out[s].p99 ?? Infinity) <= best * 1.1);
    for (const s of top) wins[s] += 1 / top.length;
    samples += 1;

    // fleet risk from the recorded test predictions
    let fleet = null;
    if (replay?.engines?.length) {
      const warn = replay.warn ?? 0.2, crit = replay.critical ?? 0.8;
      fleet = replay.engines.map((e) => {
        const i = (tick + e.offset) % e.risk.length;
        const risk = e.risk[i];
        return { id: e.id, risk, rul: e.rul[i], cycle: e.cycle[i], level: risk >= crit ? 'critical' : risk >= warn ? 'warn' : 'ok' };
      });
    }

    // end-to-end latency of the five stacks: resample the recorded replicates
    const load = phase === 'burst' || phase === 'capacity' ? 'high' : 'low';
    const stacks = {};
    for (const st of STACKS) {
      const vals = stackRow(st, load, 'e2e_ms')?.values;
      stacks[st] = vals?.length ? vals[Math.floor(r() * vals.length)] * (1 + (r() - 0.5) * 0.04) : null;
    }
    return { tick, phase, k, pulse, offered, svc: out, fleet, stacks, load, share: Object.fromEntries(SERVICES.map((s) => [s, samples ? wins[s] / samples : 0])) };
  }

  function reset() { tick = 0; samples = 0; wins = Object.fromEntries(SERVICES.map((s) => [s, 0])); }
  return { step, reset };
}
