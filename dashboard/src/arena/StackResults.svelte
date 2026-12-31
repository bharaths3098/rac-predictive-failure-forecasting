<script>
  import { STACKS } from './stacks.js';
  import BarChart from '../lib/BarChart.svelte';
  import { fmt } from '../lib/api.js';

  let { data } = $props();
  let load = $state('high');
  const R = $derived(data?.stack_results);
  const loads = $derived(R ? [...new Set(R.summary.map((s) => s.load))] : []);

  function items(metric, scale = 1) {
    return STACKS.map((s) => {
      const r = R.summary.find((x) => x.load === load && x.stack === s.id && x.metric === metric);
      return { label: s.label.replace(' + ', '+'), color: s.color, value: r ? r.median * scale : null, lo: r ? r.ci_lo * scale : null, hi: r ? r.ci_hi * scale : null, points: r ? r.values.map((v) => v * scale) : [] };
    });
  }
  const FE = [['svelte', 'Svelte', '#d9480f'], ['react', 'React', '#2563eb'], ['angular', 'Angular', '#7c3aed']];
  const feItems = (k) => FE.map(([id, label, color]) => ({ label, color, value: R.static.frontends[id][k], points: [] }));
  const label = (l) => ({ low: 'light load (100 messages/s)', high: 'heavy load (2 000 messages/s)' }[l] ?? l);
</script>

{#if !R}
  <p class="muted">No stack measurements found. Run <span class="mono">make stacks-bench</span>.</p>
{:else}
  <div class="grid" style="gap:16px">
    <section class="panel">
      <h2>Stack results — controlled measurements</h2>
      <p class="muted" style="margin:4px 0 0;max-width:920px">
        Each stack was started alone (fresh backend, fresh page), fed the same telemetry from the same load generator and observed for {R.protocol.window_s} s after a {R.protocol.warmup_s} s warm-up,
        {R.protocol.reps} times. Backend, browser and load generator were pinned to separate CPUs. Bars show medians with 95 % bootstrap intervals; dots are individual runs.
        {#if R.synthetic}<b style="color:var(--warn)">Synthetic fleet.</b>{/if}
      </p>
    </section>

    <section class="panel">
      <h3>What each frontend costs before it shows anything</h3>
      <p class="muted">Measured at build time. The frontend is the same Live view written three times against one API; the charting maths is shared.</p>
      <div class="grid three">
        <BarChart title="JavaScript download" unit="kB gzip" items={feItems('js_gzip_kb')} format={(v) => v.toFixed(1)} />
        <BarChart title="Production build time" unit="s" items={feItems('build_s')} format={(v) => v.toFixed(1)} />
        <BarChart title="Installed dependencies" unit="MB" items={feItems('node_modules_mb')} format={(v) => v.toFixed(0)} />
        <BarChart title="Application source" unit="lines" items={feItems('loc')} format={(v) => v.toFixed(0)} />
      </div>
    </section>

    <section class="panel">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px">
        <h3>Running stacks</h3>
        <div class="seg" role="group">{#each loads as l}<button class:on={load === l} onclick={() => (load = l)}>{label(l)}</button>{/each}</div>
      </div>
      <h4 style="margin-top:10px">Operator experience (browser)</h4>
      <div class="grid three">
        <BarChart title="Telemetry → screen" unit="ms" logY items={items('e2e_ms')} format={(v) => v.toFixed(0)} />
        <BarChart title="Frontend render" unit="ms" logY items={items('render_ms')} format={(v) => v.toFixed(2)} />
        <BarChart title="Browser CPU while open" unit="cores" items={items('browser_cpu')} format={(v) => v.toFixed(2)} />
        <BarChart title="Frames per second" unit="fps" items={items('fps')} format={(v) => v.toFixed(0)} />
        <BarChart title="Page load (first paint)" unit="ms" items={items('fcp_ms')} format={(v) => v.toFixed(0)} />
      </div>
      <h4 style="margin-top:14px">Service cost (backend)</h4>
      <div class="grid three">
        <BarChart title="Handler p50" unit="ms" logY items={items('handler_p50_ms')} format={(v) => v.toFixed(2)} />
        <BarChart title="Handler p99" unit="ms" logY items={items('handler_p99_ms')} format={(v) => v.toFixed(2)} />
        <BarChart title="Backend CPU" unit="cores" items={items('backend_cpu')} format={(v) => v.toFixed(2)} />
        <BarChart title="Backend memory" unit="MB" items={items('backend_rss')} format={(v) => v.toFixed(0)} />
      </div>
    </section>

    <section class="panel scroll-x">
      <h3>All numbers ({label(load)})</h3>
      <table>
        <thead><tr><th>Metric</th>{#each STACKS as s}<th style={`color:${s.color}`}>{s.label}</th>{/each}</tr></thead>
        <tbody>
          {#each [['e2e_ms', 'Telemetry → screen (ms)', 1], ['render_ms', 'Frontend render (ms)', 2], ['browser_cpu', 'Browser CPU (cores)', 2], ['fps', 'Frames per second', 0], ['fcp_ms', 'First paint (ms)', 0], ['handler_p50_ms', 'Handler p50 (ms)', 2], ['handler_p99_ms', 'Handler p99 (ms)', 2], ['backend_cpu', 'Backend CPU (cores)', 2], ['backend_rss', 'Backend memory (MB)', 0]] as [k, lab, d]}
            <tr><td>{lab}</td>{#each STACKS as s}{@const r = R.summary.find((x) => x.load === load && x.stack === s.id && x.metric === k)}<td class="mono">{r ? `${fmt.n(r.median, d)}` : '–'} {#if r}<span class="muted">[{fmt.n(r.ci_lo, d)}–{fmt.n(r.ci_hi, d)}]</span>{/if}</td>{/each}</tr>
          {/each}
        </tbody>
      </table>
    </section>

    <section class="panel">
      <h3>Reading the results</h3>
      <ul style="margin:6px 0 0;padding-left:20px">
        {#each R.notes as n}<li>{n}</li>{/each}
      </ul>
      <p class="muted" style="margin-top:8px">{R.env?.browser} · server CPUs {R.env?.server_cpus} · browser CPUs {R.env?.browser_cpus} · load generator CPUs {R.env?.loadgen_cpus} · measured {R.env?.timestamp}</p>
    </section>
  </div>
{/if}

<style>
  .three { grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); margin-top: 8px; }
  .seg { display: inline-flex; border: 1px solid var(--line); border-radius: 8px; overflow: hidden; }
  .seg button { padding: 6px 14px; background: var(--panel-2); border: none; }
  .seg button.on { background: var(--accent); color: #fff; font-weight: 600; }
</style>
