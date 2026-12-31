<script>
  import { STACKS, METRICS } from './stacks.js';
  import LineChart from '../lib/LineChart.svelte';
  import { SERVICE, fmt } from '../lib/api.js';

  let { data } = $props();
  const STATIC = import.meta.env.VITE_STATIC === '1'; // GitHub Pages build: no backends to talk to
  let recLoad = $state('high');
  const q = new URLSearchParams(location.search);
  const host = q.get('host') || location.hostname || '127.0.0.1';
  const base = (s) => `http://${host}:${s.port}`;

  let live = $state(Object.fromEntries(STACKS.map((s) => [s.id, { up: false, stats: [], fe: [], bundle: null }])));
  let running = $state(true);
  let layout = $state('grid');
  let info = $state(null);
  const MAXFE = 90;

  async function pollBackends() {
    for (const s of STACKS) {
      try {
        const st = await (await fetch(`${base(s)}/v1/stats`, { cache: 'no-store' })).json();
        live[s.id].stats = st.slice(-30);
        live[s.id].up = true;
      } catch { live[s.id].up = false; }
    }
  }
  function onMsg(ev) {
    const m = ev.data;
    if (!m || m.type !== 'rac-metrics' || !live[m.stack]) return;
    live[m.stack].fe = [...live[m.stack].fe, m].slice(-MAXFE);
  }
  $effect(() => {
    fetch('data/stack_static.json').then((r) => (r.ok ? r.json() : null)).then((j) => (info = j)).catch(() => {});
    if (STATIC) return;
    addEventListener('message', onMsg);
    pollBackends();
    const t = setInterval(() => running && pollBackends(), 1000);
    return () => { removeEventListener('message', onMsg); clearInterval(t); };
  });

  const med = (a) => { const v = a.filter((x) => x != null && Number.isFinite(x)).sort((x, y) => x - y); return v.length ? v[Math.floor(v.length / 2)] : null; };
  const REC = { handler_p50: 'handler_p50_ms', handler_p99: 'handler_p99_ms', cpu: 'backend_cpu', rss: 'backend_rss', e2e: 'e2e_ms', render: 'render_ms', fps: 'fps' };
  function recorded(id, key) {
    const r = data?.stack_results?.summary?.find((x) => x.load === recLoad && x.stack === id && x.metric === REC[key]);
    return r ? r.median : null;
  }
  function value(id, key) {
    if (recordedMode) return recorded(id, key);
    const L = live[id];
    const st = L.stats, last = st.at(-1), prev = st.at(-4) ?? st[0];
    const fe = L.fe.slice(-8);
    switch (key) {
      case 'handler_p50': return last ? med(st.slice(-5).map((x) => x.p50_us)) / 1000 : null;
      case 'handler_p99': return last ? med(st.slice(-5).map((x) => x.p99_us)) / 1000 : null;
      case 'cpu': return last && prev && last.t > prev.t ? (last.cpu_s - prev.cpu_s) / (last.t - prev.t) : null;
      case 'rss': return last ? last.rss_mb : null;
      case 'e2e': return med(fe.map((x) => x.e2e_ms));
      case 'render': return recordedMode ? med(fe.map((x) => x.render_ms)) : med(fe.map((x) => x.render_mean_ms ?? x.render_ms));
      case 'heap': return med(fe.map((x) => x.heap_mb));
      case 'fps': { const f = med(fe.map((x) => x.fps)); return f ? f : null; } // 0 means the frame is not visible
      case 'long': return fe.length ? fe.reduce((s, x) => s + (x.long_tasks ?? 0), 0) / fe.length : null;
    }
  }
  // A stack leads a metric only when it beats the runner-up by at least 10 %; closer values are a tie, not a win.
  const TOL = 1.1;
  const ranking = (key, lower) =>
    STACKS.map((s) => ({ s, v: value(s.id, key) })).filter((x) => x.v != null).sort((a, b) => (lower ? a.v - b.v : b.v - a.v));
  function best(key, lower) {
    const r = ranking(key, lower);
    if (r.length < 2) return null;
    const [a, b] = [r[0].v, r[1].v];
    const ok = lower ? (a === 0 ? b > 0 : b / a >= TOL) : (b === 0 ? a > 0 : a / b >= TOL);
    return ok ? r[0].s.id : null;
  }
  const leaders = $derived(METRICS.map((m) => ({ m, id: best(m.key, m.lower), n: ranking(m.key, m.lower).length })).filter((x) => x.n >= 2));
  const wins = $derived(Object.fromEntries(STACKS.map((s) => [s.id, {
    backend: leaders.filter((l) => l.id === s.id && l.m.side === 'backend').length,
    frontend: leaders.filter((l) => l.id === s.id && l.m.side === 'frontend').length,
  }])));
  const total = (side) => leaders.filter((l) => l.m.side === side).length;
  const leadingStack = $derived(STACKS.map((s) => [s, wins[s.id].backend + wins[s.id].frontend]).sort((a, b) => b[1] - a[1])[0]);
  const rankLine = (key, lower, unit) => ranking(key, lower).map((x, i) => `${i + 1}. ${x.s.label} ${fmtv(x.v, unit)}`).join('  ·  ');
  const fmtv = (v, unit) => (v == null ? '–' : unit === 'cores' ? v.toFixed(2) : unit === 'MB' || unit === 'fps' ? v.toFixed(0) : v.toFixed(unit === '/s' ? 1 : 2));
  const series = (key) => STACKS.map((s) => ({ name: s.label, color: s.color, y: live[s.id].fe.map((m) => m[key] ?? m.render_ms), x: live[s.id].fe.map((_, i) => i) }));
  const up = $derived(STACKS.filter((s) => live[s.id].up).length);
  const recordedMode = $derived(STATIC || (up === 0 && !!data?.stack_results));
</script>

<div class="grid" style="gap:16px">
  <section class="panel">
    <div style="display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;align-items:center">
      <div>
        <h2>Stack Arena — five full stacks, the same live data</h2>
        <p class="muted" style="margin:4px 0 0;max-width:900px">
          Every stack (a backend that predicts failures plus a browser dashboard) receives the <b>same telemetry at the same moment</b>.
          Each dashboard below is the real application of that stack, and each one reports how long it took to show the data.
          {#if recordedMode}Showing <b>recorded readings</b> from the controlled campaign.{:else}{up}/5 stacks are running.{/if}
        </p>
      </div>
      <div style="display:flex;gap:8px">
        {#if !recordedMode}
          <button class="btn" onclick={() => (running = !running)}>{running ? 'Pause readings' : 'Resume readings'}</button>
          <button class="btn" onclick={() => (layout = layout === 'grid' ? 'table' : 'grid')}>{layout === 'grid' ? 'Hide dashboards' : 'Show dashboards'}</button>
        {/if}
      </div>
    </div>
    {#if recordedMode}
      <div class="rec">
        <p style="margin:0 0 6px"><b>Recorded readings, not a live feed.</b>
          {#if STATIC}This is the static website: it cannot run the five backends, so the scoreboard below shows the medians of the controlled measurement campaign (five runs per stack, synthetic fleet).{:else}No stack is running on this machine, so the scoreboard shows the medians of the controlled measurement campaign.{/if}
          For the live version run <span class="mono">make arena</span> on your own computer and open <span class="mono">http://127.0.0.1:8780/#arena</span>.</p>
        <div class="seg" role="group">
          <button class:on={recLoad === 'low'} onclick={() => (recLoad = 'low')}>light load (100 messages/s)</button>
          <button class:on={recLoad === 'high'} onclick={() => (recLoad = 'high')}>heavy load (2 000 messages/s)</button>
        </div>
      </div>
    {/if}
  </section>

  <section class="panel">
    <h3>Who is winning {recordedMode ? '(recorded readings)' : 'right now'}?</h3>
    <p class="muted" style="max-width:900px">A stack <b>wins a metric</b> when it beats the runner-up by at least 10 %; closer values count as a tie, because differences inside measurement noise are not wins. Lower is better except for frames per second.</p>
    <div class="chips">
      {#each STACKS as s}
        <div class="chip" class:lead={leadingStack && leadingStack[1] > 0 && leadingStack[0].id === s.id} style={`border-color:${s.color}`}>
          <b style={`color:${s.color}`}>{s.label}</b>
          <span class="big">{wins[s.id].backend + wins[s.id].frontend}</span>
          <span class="muted">wins: {wins[s.id].backend} of {total('backend')} backend · {wins[s.id].frontend} of {total('frontend')} frontend</span>
        </div>
      {/each}
    </div>
    <p style="margin-top:10px">
      {#if leadingStack && leadingStack[1] > 0}
        <b>Overall: {leadingStack[0].label}</b> leads on {leadingStack[1]} of {leaders.length} metrics.
      {:else}No clear leader yet.{/if}
      {#each ['backend', 'frontend'] as side}
        {@const top = STACKS.map((s) => [s, wins[s.id][side]]).sort((a, b) => b[1] - a[1])[0]}
        {#if total(side)}
          <br /><b>{side === 'backend' ? 'Backend (the prediction service)' : 'Frontend (the browser dashboard)'}:</b>
          {#if top[1] > 0}{top[0].label} leads on {top[1]} of {total(side)} metrics;{:else}no clear leader;{/if}
          {leaders.filter((l) => l.m.side === side && !l.id).length} of {total(side)} are ties.
        {/if}
      {/each}
    </p>
  </section>

  <section class="panel scroll-x">
    <h3>{recordedMode ? 'Scoreboard (recorded)' : 'Live scoreboard'}</h3>
    <p class="muted">{recordedMode ? 'Medians of five controlled runs;' : 'Medians of the last few seconds;'} the best value in each row is highlighted. Hover a metric name to see what it means.</p>
    <table>
      <thead><tr><th>Metric</th>{#each STACKS as s}<th style={`color:${s.color}`}>{s.label}</th>{/each}</tr></thead>
      <tbody>
        {#each ['backend', 'frontend'] as side}
          <tr><td colspan="6" class="muted" style="text-align:left;text-transform:uppercase;font-size:11px;letter-spacing:.06em;padding-top:12px">{side === 'backend' ? 'Backend — the prediction service' : 'Frontend — the browser dashboard'}</td></tr>
          {#each METRICS.filter((m) => m.side === side) as m}
            {@const b = leaders.find((l) => l.m.key === m.key)?.id ?? null}
            <tr>
              <td title={m.what + ' ' + m.why} style="cursor:help">{m.label} <span class="muted">{m.unit}</span>{#if leaders.find((l) => l.m.key === m.key) && !b} <span class="tie">≈ tie</span>{/if}</td>
              {#each STACKS as s}
                <td class="mono" style={b === s.id ? 'color:var(--ok);font-weight:700' : ''}>{fmtv(value(s.id, m.key), m.unit)}</td>
              {/each}
            </tr>
          {/each}
        {/each}
        {#if info}
          <tr><td colspan="6" class="muted" style="text-align:left;text-transform:uppercase;font-size:11px;letter-spacing:.06em;padding-top:12px">Static — measured at build time</td></tr>
          <tr><td title="Size of the JavaScript the browser must download, compressed.">Frontend JavaScript <span class="muted">kB gzip</span></td>{#each STACKS as s}<td class="mono">{info.frontends?.[s.id.split('-')[1]]?.js_gzip_kb?.toFixed(1) ?? '–'}</td>{/each}</tr>
        {/if}
      </tbody>
    </table>
  </section>

  {#if !recordedMode}
  <div class="grid two">
    <section class="panel">
      <h3>Telemetry → screen over time</h3>
      <p class="muted">Lower is better. Each point is one second.</p>
      <p class="rank">{rankLine('e2e', true, 'ms')}</p>
      <LineChart series={series('e2e_ms')} yMin={0} yLabel="ms" xLabel="seconds" height={230} />
    </section>
    <section class="panel">
      <h3>Frontend render time over time</h3>
      <p class="muted">Average time per second the framework needs to apply a batch of updates.</p>
      <p class="rank">{rankLine('render', true, 'ms')}</p>
      <LineChart series={series('render_mean_ms')} yMin={0} yLabel="ms" xLabel="seconds" height={230} />
    </section>
  </div>
  {/if}

  {#if layout === 'grid' && !recordedMode}
    <section class="panel">
      <h3>The five dashboards, side by side</h3>
      <div class="frames">
        {#each STACKS as s}
          <div class="frame">
            <div class="ft" style={`border-color:${s.color}`}><b style={`color:${s.color}`}>{s.label}</b><span class="muted">{s.backend} · {s.frontend}</span></div>
            <iframe title={s.label} src={`${base(s)}/?metrics=1&stack=${s.id}`} loading="eager"></iframe>
          </div>
        {/each}
      </div>
    </section>
  {/if}

  <section class="panel">
    <h3>How to read the Arena</h3>
    <div class="grid two" style="margin-top:8px">
      <div>
        <p><b>What is being compared.</b> A stack is the backend that ingests telemetry and predicts failure, plus the web dashboard that shows it. The proposal compares the <b>Rust + Svelte</b> stack with the conventional
        <b>Python/Java + React/Angular</b> stacks. Each backend runs the same trained model; each dashboard shows the same fleet.</p>
        <p><b>Why the numbers differ.</b> The backend rows reflect the language runtime: Rust has no garbage collector and no interpreter, the JVM warms up and collects garbage, CPython executes one bytecode thread at a time.
        The frontend rows reflect the framework: Svelte compiles the update into direct DOM writes, React re-evaluates components and diffs a virtual tree, Angular runs change detection over the component tree.</p>
      </div>
      <div>
        <p><b>How fair is this?</b> The live Arena runs everything on one machine in one browser, so the five stacks compete for the same CPU and the page that hosts the Arena also costs CPU. It is built to be seen, not to be quoted.
        The controlled readings (one stack at a time, pinned CPUs, five repetitions, confidence intervals) are in <b>Stack results</b>.</p>
        <p><b>What to watch for.</b> A stack that falls behind shows a rising "telemetry → screen" line. If the backend is the slow part, its handler p99 rises first; if the framework is, the render time rises while the backend stays flat.</p>
      </div>
    </div>
    <h4 style="margin-top:12px">Glossary</h4>
    <div class="grid three">
      {#each METRICS as m}<div class="gl"><b>{m.label}</b><div class="muted">{m.what}</div><div>{m.why}</div></div>{/each}
    </div>
  </section>
</div>

<style>
  .two { grid-template-columns: repeat(auto-fit, minmax(340px, 1fr)); }
  .three { grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); margin-top: 8px; gap: 10px; }
  .gl { background: var(--panel-2); border-radius: 8px; padding: 8px 10px; font-size: 12px; }
  .chips { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 10px; margin-top: 8px; }
  .chip { border: 2px solid; border-radius: 10px; padding: 8px 12px; display: grid; gap: 2px; background: var(--panel-2); }
  .chip.lead { box-shadow: 0 0 0 2px var(--ok); }
  .chip .big { font-size: 26px; font-weight: 700; }
  .tie { font-size: 11px; color: var(--muted); border: 1px solid var(--line); border-radius: 8px; padding: 0 6px; }
  .rank { font-size: 12px; margin: 2px 0 6px; font-variant-numeric: tabular-nums; }
  .rec { margin-top: 12px; padding: 10px 12px; border: 1px solid var(--warn); border-radius: 8px; background: var(--panel-2); }
  .seg { display: inline-flex; border: 1px solid var(--line); border-radius: 8px; overflow: hidden; }
  .seg button { padding: 5px 12px; background: var(--panel); border: none; }
  .seg button.on { background: var(--accent); color: #fff; font-weight: 600; }
  .btn { background: var(--panel-2); border: 1px solid var(--line); border-radius: 8px; padding: 6px 12px; }
  .frames { display: grid; grid-template-columns: repeat(auto-fit, minmax(420px, 1fr)); gap: 12px; margin-top: 8px; }
  .frame { border: 1px solid var(--line); border-radius: 10px; overflow: hidden; background: var(--bg); }
  .ft { display: flex; justify-content: space-between; padding: 6px 10px; border-bottom: 2px solid; font-size: 12px; }
  iframe { width: 100%; height: 520px; border: 0; display: block; }
</style>
