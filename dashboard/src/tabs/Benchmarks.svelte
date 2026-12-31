<script>
  import { SERVICE, SERVICES, pick, compare, fmt } from '../lib/api.js';
  import BarChart from '../lib/BarChart.svelte';
  import LineChart from '../lib/LineChart.svelte';

  let { data } = $props();
  let vcpus = $state(4);

  const plan = $derived(data?.plan?.rates?.[String(vcpus)]);

  function items(stage, metric, scale = 1) {
    return SERVICES.map((s) => {
      const r = pick(data, stage, vcpus, metric, s);
      const pts = data.runs.filter((x) => x.stage === stage && x.vcpus === vcpus && x.service === s).map((x) => x[metric] * scale);
      return {
        label: SERVICE[s].short, color: SERVICE[s].color,
        value: r ? r.median * scale : null, lo: r ? r.ci95_lo * scale : null, hi: r ? r.ci95_hi * scale : null, points: pts,
      };
    });
  }
  function series(key) {
    const d = data?.series?.[`${key}_c${vcpus}`];
    if (!d) return [];
    return SERVICES.filter((s) => d[s]).map((s) => ({ name: SERVICE[s].short, color: SERVICE[s].color, y: d[s][key === 'fault' ? 'ok' : 'p99'] }));
  }
  const rows = (stage) =>
    (data?.comparisons ?? []).filter((c) => c.stage === stage && c.vcpus === vcpus);
  const nRuns = (stage) => data.runs.filter((r) => r.stage === stage && r.vcpus === vcpus && r.service === 'rust').length;
  const burstBands = $derived([0, 8, 16, 24].map((x) => ({ x0: x, x1: x + 2 })));
  const kill = $derived(data?.runs?.some((r) => r.stage === 'fault') ? [{ x: 12, label: 'SIGKILL' }] : []);
</script>

{#if !data}
  <p class="muted">No benchmark data found. Run <span class="mono">make bench && make analyze</span>.</p>
{:else}
  <div class="grid" style="gap:18px">
    <div class="panel" style="display:flex;gap:16px;flex-wrap:wrap;justify-content:space-between;align-items:center">
      <div>
        <h2>Rust vs Python vs Java — controlled benchmark</h2>
        <p class="muted" style="margin:4px 0 0">
          Same message trace, model, load generator and CPU budget for every service. Latency is measured from the intended send time
          (open loop). Workload: <b>synthetic</b> turbofan-like fleet, 400 assets. Medians, 95 % bootstrap CIs, one dot per independent run.
        </p>
      </div>
      <div class="seg" role="group" aria-label="CPU budget">
        {#each [1, 4] as v}
          <button class:on={vcpus === v} onclick={() => (vcpus = v)}>{v} vCPU</button>
        {/each}
      </div>
    </div>

    <section class="panel">
      <h3>1 · Capacity (closed loop, saturation)</h3>
      <p class="muted">Highest sustained throughput with the CPU budget pinned. {nRuns('capacity')} runs per service.</p>
      <div class="grid three">
        <BarChart title="Throughput" unit="req/s" items={items('capacity', 'throughput_rps')} format={(v) => fmt.n(v)} />
        <BarChart title="CPU efficiency" unit="req/s per core" items={items('capacity', 'efficiency_rps_per_core')} format={(v) => fmt.n(v)} />
        <BarChart title="Peak resident memory" unit="MB" items={items('capacity', 'rss_peak_mb')} format={(v) => fmt.n(v)} />
      </div>
    </section>

    <section class="panel">
      <h3>2 · Steady load {plan ? `(${fmt.n(plan.steady)} msg/s offered to every service)` : ''}</h3>
      <div class="grid three">
        <BarChart title="p50 latency" unit="ms" logY items={items('steady', 'p50_ms')} format={(v) => v.toFixed(2)} />
        <BarChart title="p99 latency" unit="ms" logY items={items('steady', 'p99_ms')} format={(v) => v.toFixed(2)} />
        <BarChart title="p99.9 latency" unit="ms" logY items={items('steady', 'p999_ms')} format={(v) => v.toFixed(2)} />
        <BarChart title="CPU used" unit="cores" items={items('steady', 'cpu_cores')} format={(v) => v.toFixed(2)} />
        <BarChart title="Peak resident memory" unit="MB" items={items('steady', 'rss_peak_mb')} format={(v) => fmt.n(v)} />
        <BarChart title="Max latency" unit="ms" logY items={items('steady', 'max_ms')} format={(v) => v.toFixed(1)} />
      </div>
    </section>

    <section class="panel">
      <h3>3 · Burst traffic {plan ? `(base ${fmt.n(plan.burst_base)} msg/s, ×6 for 2 s every 8 s)` : ''}</h3>
      <p class="muted">Shaded bands mark the bursts. Log scale. Per-second p99, median over replicates.</p>
      <LineChart series={series('burst')} bands={burstBands} logY yLabel="p99 (ms)" xLabel="seconds into measured window" yFormat={(v) => (v >= 10 ? v.toFixed(0) : v.toFixed(1))} height={250} />
      <div class="grid three" style="margin-top:12px">
        <BarChart title="p99 latency" unit="ms" logY items={items('burst', 'p99_ms')} format={(v) => v.toFixed(1)} />
        <BarChart title="p99.9 latency" unit="ms" logY items={items('burst', 'p999_ms')} format={(v) => v.toFixed(1)} />
        <BarChart title="Peak per-second p99 in a burst" unit="ms" logY items={items('burst', 'burst_peak_p99_ms')} format={(v) => v.toFixed(1)} />
        <BarChart title="Drain time after a burst (6 = not drained)" unit="s" items={items('burst', 'burst_drain_s')} format={(v) => v.toFixed(1)} />
        <BarChart title="Timeouts" unit="count" items={items('burst', 'timeouts')} format={(v) => fmt.n(v)} />
      </div>
    </section>

    {#if vcpus === 4}
      <section class="panel">
        <h3>4 · Fault injection and recovery</h3>
        <p class="muted">Malformed payloads (5 %), forced connection resets (0.5 %) and a hard SIGKILL of the service followed by an immediate restart.</p>
        <LineChart series={series('fault')} markers={kill} yLabel="successful responses / s" xLabel="seconds into measured window" yMin={0} yFormat={(v) => fmt.n(v)} height={230} />
        <div class="grid three" style="margin-top:12px">
          <BarChart title="Longest outage (no success)" unit="s" items={items('fault', 'max_gap_s')} format={(v) => v.toFixed(2)} />
          <BarChart title="Service ready after restart" unit="s" items={items('fault', 'restart_ready_s')} format={(v) => v.toFixed(2)} />
          <BarChart title="Connection errors" unit="count" items={items('fault', 'conn_errors')} format={(v) => fmt.n(v)} />
        </div>
      </section>
    {/if}

    <section class="panel scroll-x">
      <h3>Statistical comparison — Rust vs the baselines ({vcpus} vCPU)</h3>
      <p class="muted">Ratio = baseline median ÷ Rust median. p = Mann–Whitney U, Holm-adjusted across all comparisons. δ = Cliff's delta (Rust − baseline).</p>
      <table>
        <thead><tr><th>Stage</th><th>Metric</th><th>Baseline</th><th>Rust median</th><th>Baseline median</th><th>Ratio</th><th>p (Holm)</th><th>δ</th></tr></thead>
        <tbody>
          {#each ['capacity', 'steady', 'burst', 'fault'] as st}
            {#each rows(st).filter((r) => ['throughput_rps', 'p99_ms', 'p999_ms', 'burst_peak_p99_ms', 'burst_drain_s', 'rss_peak_mb', 'efficiency_rps_per_core', 'max_gap_s'].includes(r.metric)) as r}
              <tr>
                <td>{st}</td><td>{r.metric}</td><td>{r.other}</td>
                <td class="mono">{fmt.n(r.rust_median, 2)}</td><td class="mono">{fmt.n(r.other_median, 2)}</td>
                <td class="mono">{fmt.ratio(r.ratio_other_over_rust)}</td>
                <td class="mono" style={r.p_holm < 0.05 ? 'color:var(--ok);font-weight:600' : 'color:var(--muted)'}>{r.p_holm < 0.001 ? '<0.001' : r.p_holm.toFixed(3)}</td>
                <td class="mono">{r.cliffs_delta_rust_minus_other.toFixed(2)}</td>
              </tr>
            {/each}
          {/each}
        </tbody>
      </table>
    </section>

    {#if data.queue_model?.services}
      <section class="panel scroll-x">
        <h3>Queueing model of the burst workload (slide 13)</h3>
        <p class="muted">
          FIFO queue with {vcpus} servers, log-normal service times whose mean is the measured CPU cost per request; the one free parameter (CV) is calibrated on the steady p99
          and the burst p99 is then predicted. Differences from the measurements point at effects a plain queue does not contain.
        </p>
        <table>
          <thead><tr><th>Service</th><th>CPU / request</th><th>CV</th><th>Peak utilisation</th><th>Steady p99 measured / model</th><th>Burst p99 measured / model</th></tr></thead>
          <tbody>
            {#each SERVICES as s}
              {@const q = data.queue_model.services[`${s}_c${vcpus}`]}
              {#if q}
                <tr>
                  <td>{SERVICE[s].short}</td><td class="mono">{(q.cpu_seconds_per_request * 1e6).toFixed(0)} µs</td><td class="mono">{q.calibrated_cv}</td>
                  <td class="mono">{(q.utilisation_burst_peak * 100).toFixed(0)} %</td>
                  <td class="mono">{fmt.ms(q.steady.measured_p99_ms)} / {fmt.ms(q.steady.model_p99_ms)}</td>
                  <td class="mono">{fmt.ms(q.burst.measured_p99_ms)} / {fmt.ms(q.burst.model_p99_ms)}</td>
                </tr>
              {/if}
            {/each}
          </tbody>
        </table>
      </section>
    {/if}

    <section class="panel">
      <h3>Experimental conditions</h3>
      <div class="mono muted" style="font-size:12px;white-space:pre-wrap">{data.env?.cpu} · {data.env?.logical_cpus} logical CPUs · governor {data.env?.governor} · {data.env?.kernel}
{data.env?.rustc} · {data.env?.java} · {data.env?.python} · xgboost {data.env?.xgboost}
Server pinned to logical CPUs {JSON.stringify(data.env?.server_cpu_sets)} · load generator on {data.env?.loadgen_cpus}
Measured {data.env?.timestamp}</div>
    </section>
  </div>
{/if}

<style>
  .three { grid-template-columns: repeat(auto-fit, minmax(290px, 1fr)); margin-top: 8px; }
  .seg { display: inline-flex; border: 1px solid var(--line); border-radius: 8px; overflow: hidden; }
  .seg button { padding: 6px 16px; background: var(--panel-2); border: none; }
  .seg button.on { background: var(--accent); color: #fff; font-weight: 600; }
</style>
