<script>
  import { flushSync } from 'svelte';
  import { LiveStore, rank, SHOW } from '../../shared/live';
  import { MetricsReporter } from '../../shared/metrics';
  import Chart from './Chart.svelte';

  const store = new LiveStore();
  const rep = new MetricsReporter('svelte');
  let fleet = $state([]);
  let stats = $state([]);
  let history = $state([]);
  let alerts = $state([]);
  let selected = $state(null);
  let model = $state(null);

  const color = (a) => (a === 'critical' ? 'var(--crit)' : a === 'warn' ? 'var(--warn)' : 'var(--ok)');
  const nCrit = $derived(fleet.filter((p) => p.alert === 'critical').length);
  const nWarn = $derived(fleet.filter((p) => p.alert === 'warn').length);
  const mean = $derived(fleet.length ? fleet.reduce((s, p) => s + p.risk, 0) / fleet.length : 0);
  const last = $derived(stats.length ? stats[stats.length - 1] : null);

  store.onBatch = (updates) => {
    rep.beginBatch();
    fleet = rank(store.fleet);
    flushSync(); // apply the DOM update synchronously so that render time is measurable
    rep.endBatch(updates);
  };
  store.onSlow = () => { stats = store.stats; history = store.history; alerts = store.alerts; model = store.model; };
  $effect(() => { store.start(); return () => store.stop(); });
  const pick = (id) => { selected = id; store.select(id); };
</script>

<div class="wrap">
  <div class="head"><h1>Live fleet <span class="muted">· Svelte frontend · {model?.runtime ?? '…'} backend</span></h1><span class="muted">{model?.dataset ?? (model?.synthetic ? 'synthetic fleet' : '')}</span></div>
  <div class="tiles">
    <div class="panel tile"><div class="l">Assets</div><div class="v">{fleet.length}</div></div>
    <div class="panel tile"><div class="l">Critical</div><div class="v" style={nCrit ? 'color:var(--crit)' : ''}>{nCrit}</div></div>
    <div class="panel tile"><div class="l">Warning</div><div class="v" style={nWarn ? 'color:var(--warn)' : ''}>{nWarn}</div></div>
    <div class="panel tile"><div class="l">Mean risk</div><div class="v">{(mean * 100).toFixed(1)}%</div></div>
    <div class="panel tile"><div class="l">Ingest</div><div class="v">{last ? Math.round(last.rps) : '–'}/s</div></div>
    <div class="panel tile"><div class="l">Service p99</div><div class="v">{last ? (last.p99_us / 1000).toFixed(2) : '–'} ms</div></div>
    <div class="panel tile"><div class="l">Backend RSS</div><div class="v">{last ? last.rss_mb.toFixed(0) : '–'} MB</div></div>
  </div>
  <div class="cols">
    <div class="panel">
      <div class="cards">
        {#each fleet.slice(0, SHOW) as p (p.asset)}
          <button class="card" class:sel={selected === p.asset} style={`--c:${color(p.alert)}`} onclick={() => pick(p.asset)}>
            <div class="row"><b>{p.asset}</b><span class="pill">{p.alert === 'none' ? 'healthy' : p.alert}</span></div>
            <div class="bar"><i style={`width:${Math.min(100, p.risk * 100)}%`}></i></div>
            <div class="row mono"><span>risk {(p.risk * 100).toFixed(1)}%</span><span class="muted">RUL {p.rul.toFixed(0)}</span></div>
          </button>
        {/each}
      </div>
    </div>
    <div style="display:grid;gap:12px">
      <div class="panel"><b>{selected ?? 'Select an asset'}</b>
        {#if selected && history.length > 1}
          <Chart series={[{ name: 'risk', color: '#f85149', y: history.map((h) => h.risk), x: history.map((h) => h.cycle) }]} yMin={0} yMax={1} threshold={model?.warn_threshold} />
          <Chart series={[{ name: 'rul', color: '#58a6ff', y: history.map((h) => h.rul), x: history.map((h) => h.cycle) }]} yMin={0} />
        {/if}
      </div>
      <div class="panel"><b>Throughput</b><Chart series={[{ name: 'rps', color: '#ff7a3d', y: stats.map((s) => s.rps) }]} yMin={0} height={90} /></div>
      <div class="panel"><b>Alerts</b><div class="feed">{#each alerts as a}<div class="r"><span class="muted mono">{a.at}</span><b>{a.asset}</b><span>{a.type === 'clear' ? 'normal' : a.level} · {(a.risk * 100).toFixed(0)}%</span></div>{/each}</div></div>
    </div>
  </div>
</div>
