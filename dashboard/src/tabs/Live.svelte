<script>
  import { getJSON, BASE, fmt } from '../lib/api.js';
  import Tile from '../lib/Tile.svelte';
  import LineChart from '../lib/LineChart.svelte';
  import Sparkline from '../lib/Sparkline.svelte';

  const STATIC = import.meta.env.VITE_STATIC === '1'; // GitHub Pages build: no backend, recorded replay only
  let mode = $state('connecting'); // live | replay | connecting | idle
  let fleet = $state([]);
  let selected = $state(null);
  let history = $state([]);
  let stats = $state([]);
  let model = $state(null);
  let alerts = $state([]);
  let replay = null;
  let tick = 0;
  let fails = 0;
  let es = null;

  const warn = $derived(model?.warn_threshold ?? replay?.warn ?? 0.2);
  const crit = $derived(model?.critical_threshold ?? replay?.critical ?? 0.8);
  const ranked = $derived([...fleet].filter((a) => a.ready).sort((a, b) => b.risk - a.risk));
  const SHOW = 60; // a hundred-engine fleet stays readable: the highest-risk assets are listed
  const sorted = $derived(ranked.slice(0, SHOW));
  const warming = $derived(fleet.filter((a) => !a.ready).length);
  const nCrit = $derived(fleet.filter((a) => a.alert === 'critical').length);
  const nWarn = $derived(fleet.filter((a) => a.alert === 'warn').length);
  const meanRisk = $derived(ranked.length ? ranked.reduce((s, a) => s + a.risk, 0) / ranked.length : 0);
  const last = $derived(stats.length ? stats[stats.length - 1] : null);

  function alertOf(r) {
    return r >= crit ? 'critical' : r >= warn ? 'warn' : 'none';
  }

  function pushAlert(ev) {
    alerts = [{ ...ev, at: new Date().toLocaleTimeString() }, ...alerts].slice(0, 40);
  }

  async function startReplay() {
    if (!replay) {
      try {
        replay = await (await fetch('data/replay.json')).json();
      } catch {
        mode = 'idle';
        return;
      }
    }
    mode = 'replay';
  }

  function stepReplay() {
    tick += 1;
    const next = [];
    for (const e of replay.engines) {
      const n = e.risk.length;
      const i = (tick + e.offset) % n;
      const risk = e.risk[i];
      const a = { asset: e.id, cycle: e.cycle[i], ready: true, risk, rul: e.rul[i], alert: alertOf(risk) };
      const prev = fleet.find((f) => f.asset === e.id);
      if (prev && prev.alert === 'none' && a.alert !== 'none' && i > 0) {
        pushAlert({ type: 'alert', asset: e.id, cycle: a.cycle, risk, rul: a.rul, level: a.alert });
      }
      next.push(a);
    }
    fleet = next;
    stats = [...stats.slice(-120), { rps: 0, p99_us: 0, rss_mb: 0, errors: 0 }];
    if (selected) {
      const e = replay.engines.find((x) => x.id === selected);
      if (e) {
        const i = (tick + e.offset) % e.risk.length;
        const from = Math.max(0, i - 120);
        history = e.risk.slice(from, i + 1).map((r, k) => ({ cycle: e.cycle[from + k], risk: r, rul: e.rul[from + k] }));
      }
    }
  }

  async function poll() {
    if (mode === 'replay') return stepReplay();
    if (STATIC) return;
    try {
      if (!model) model = await getJSON('/v1/model');
      const f = await getJSON('/v1/fleet');
      fails = 0;
      fleet = f;
      mode = f.length ? 'live' : 'idle';
      getJSON('/v1/stats').then((s) => (stats = s.slice(-120))).catch(() => {});
      if (selected) getJSON(`/v1/assets/${encodeURIComponent(selected)}/history`).then((h) => (history = h)).catch(() => {});
      if (!es && f.length) {
        es = new EventSource(BASE + '/v1/events');
        es.onmessage = (m) => pushAlert(JSON.parse(m.data));
      }
    } catch {
      fails += 1;
      if (fails >= 2) startReplay();
    }
  }

  $effect(() => {
    if (STATIC) startReplay();
    poll();
    const t = setInterval(poll, mode === 'replay' ? 500 : 1000);
    return () => {
      clearInterval(t);
      es?.close();
    };
  });

  const color = (a) => (a === 'critical' ? 'var(--crit)' : a === 'warn' ? 'var(--warn)' : 'var(--ok)');
  const selFleet = $derived(fleet.find((a) => a.asset === selected));
</script>

<div class="grid" style="gap:16px">
  <div class="banner panel" class:replay={mode === 'replay'}>
    {#if mode === 'live'}
      <b style="color:var(--ok)">● LIVE</b> Streaming from the Rust service.
      {#if model && model.synthetic === false}Telemetry is the real dataset <b>{model.dataset}</b>, replayed in real time by <span class="mono">rac-loadgen</span> (one reading per engine per cycle).
      {:else}Telemetry comes from the <b>synthetic</b> test fleet replayed by <span class="mono">rac-loadgen</span>.{/if}
    {:else if mode === 'replay'}
      <b style="color:var(--warn)">● RECORDED REPLAY</b>
      {#if STATIC}Static site: playing back the model's recorded outputs on the synthetic test fleet. Clone the repository and run <span class="mono">make demo</span> for the live service.
      {:else}No service reachable — playing back the model's recorded outputs on the synthetic test fleet. Start the service with <span class="mono">make demo</span> for live data.{/if}
    {:else if mode === 'idle'}
      Service is up but no telemetry has arrived yet. Run <span class="mono">make demo</span> (or <span class="mono">rac-loadgen --profile steady --stagger</span>), or
      <button class="link" onclick={startReplay}>play the recorded replay</button>.
    {:else}
      Connecting to the service…
    {/if}
  </div>

  <div class="grid" style="grid-template-columns:repeat(auto-fit,minmax(150px,1fr))">
    <Tile label="Assets monitored" value={fleet.length} sub={warming ? `${warming} warming up` : 'all windows full'} />
    <Tile label="Critical" value={nCrit} tone={nCrit ? 'crit' : ''} sub={`risk ≥ ${crit}`} />
    <Tile label="Warning" value={nWarn} tone={nWarn ? 'warn' : ''} sub={`risk ≥ ${warn}`} />
    <Tile label="Mean fleet risk" value={fmt.pct(meanRisk, 1)} sub="P(failure within horizon)" />
    <Tile label="Ingest rate" value={last ? fmt.n(last.rps) + '/s' : '–'} sub={last ? `${last.errors} rejected/s` : 'live mode only'} />
    <Tile label="Service p99" value={last && last.p99_us ? fmt.ms(last.p99_us / 1000) : '–'} sub="in-handler latency" />
    <Tile label="Service RSS" value={last && last.rss_mb ? last.rss_mb.toFixed(1) + ' MB' : '–'} sub="resident memory" />
  </div>

  <div class="grid cols">
    <section class="panel">
      <div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:10px">
        <h2>Fleet health</h2>
        <span class="muted">ranked by failure risk{ranked.length > SHOW ? ` · top ${SHOW} of ${ranked.length}` : ''} · click an asset</span>
      </div>
      <div class="cards">
        {#each sorted as a (a.asset)}
          <button class="card" class:sel={selected === a.asset} onclick={() => (selected = a.asset)} style={`--c:${color(a.alert)}`}>
            <div style="display:flex;justify-content:space-between;align-items:center">
              <b>{a.asset}</b>
              <span class="pill" style={`background:color-mix(in srgb, ${color(a.alert)} 18%, transparent);color:${color(a.alert)}`}>
                {a.alert === 'none' ? 'healthy' : a.alert}
              </span>
            </div>
            <div class="bar"><i style={`width:${Math.min(100, a.risk * 100)}%;background:${color(a.alert)}`}></i></div>
            <div style="display:flex;justify-content:space-between" class="mono">
              <span>risk {(a.risk * 100).toFixed(1)}%</span>
              <span class="muted">RUL ≈ {a.rul.toFixed(0)} cyc</span>
            </div>
            <div class="muted" style="font-size:12px">cycle {a.cycle}</div>
          </button>
        {:else}
          <p class="muted">No assets with a full window yet.</p>
        {/each}
      </div>
    </section>

    <aside class="grid" style="align-content:start">
      <section class="panel">
        <h2>{selected ? `Asset ${selected}` : 'Asset detail'}</h2>
        {#if selected && history.length > 1}
          <p class="muted">
            {#if selFleet}Latest: risk {(selFleet.risk * 100).toFixed(1)}%, predicted RUL {selFleet.rul.toFixed(0)} cycles.{/if}
          </p>
          <LineChart
            series={[{ name: 'Failure risk', color: 'var(--crit)', y: history.map((h) => h.risk), x: history.map((h) => h.cycle) }]}
            height={150} yMin={0} yMax={1} yFormat={(v) => v.toFixed(1)} xLabel="cycle" threshold={{ y: warn, label: 'warn threshold' }} />
          <LineChart
            series={[{ name: 'Predicted RUL (cycles)', color: 'var(--c-python)', y: history.map((h) => h.rul), x: history.map((h) => h.cycle) }]}
            height={150} yMin={0} yFormat={(v) => v.toFixed(0)} xLabel="cycle" />
        {:else}
          <p class="muted">Select an asset to see its risk and remaining-useful-life trajectory.</p>
        {/if}
      </section>
      <section class="panel">
        <h2>Service throughput</h2>
        {#if stats.length > 2 && mode === 'live'}
          <LineChart series={[{ name: 'requests / s', color: 'var(--accent)', y: stats.map((s) => s.rps) }]} height={120} yMin={0} yFormat={(v) => fmt.n(v)} />
        {:else}
          <p class="muted">Available when connected to the live service.</p>
        {/if}
      </section>
      <section class="panel">
        <h2>Alert feed</h2>
        <div class="feed">
          {#each alerts as al}
            <div class="row" style={`border-left:3px solid ${al.type === 'clear' ? 'var(--ok)' : color(al.level)}`}>
              <span class="mono muted">{al.at}</span>
              <b>{al.asset}</b>
              <span>{al.type === 'clear' ? 'back to normal' : `${al.level} · risk ${(al.risk * 100).toFixed(0)}%`}</span>
            </div>
          {:else}
            <p class="muted">No alert transitions yet.</p>
          {/each}
        </div>
      </section>
    </aside>
  </div>
</div>

<style>
  .banner { padding: 10px 16px; }
  .banner.replay { border-color: var(--warn); }
  .link { background: none; border: none; color: var(--accent); text-decoration: underline; padding: 0; }
  .cols { grid-template-columns: minmax(0, 1.6fr) minmax(300px, 1fr); align-items: start; }
  @media (max-width: 980px) { .cols { grid-template-columns: 1fr; } }
  .cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 10px; }
  .card { text-align: left; background: var(--panel-2); border: 1px solid var(--line); border-top: 3px solid var(--c); border-radius: 10px; padding: 10px 12px; display: grid; gap: 6px; }
  .card.sel { outline: 2px solid var(--accent); }
  .bar { height: 6px; border-radius: 4px; background: var(--line); overflow: hidden; }
  .bar i { display: block; height: 100%; transition: width 0.4s; }
  .feed { max-height: 240px; overflow: auto; display: grid; gap: 6px; }
  .row { display: flex; gap: 10px; padding: 3px 8px; font-size: 13px; background: var(--panel-2); border-radius: 4px; }
</style>
