<script>
  import { onMount, untrack } from 'svelte';
  import Tile from '../lib/Tile.svelte';
  import LineChart from '../lib/LineChart.svelte';
  import BarChart from '../lib/BarChart.svelte';
  import Explain from './Explain.svelte';
  import { fmt, SERVICE } from '../lib/api.js';
  import { createEngine, SERVICES, STACKS, PHASES, PHASE_TICKS } from './engine.js';

  let { data } = $props();

  const KEEP = 90; // ticks kept on screen (45 s)
  const PHASE_INFO = {
    steady: { name: 'Steady load', text: 'a constant rate that every service can hold (60 % of the slowest service’s capacity)' },
    burst: { name: 'Burst traffic', text: 'a quiet base rate with a six-fold spike for 1 s out of every 4 s, which builds and drains a queue' },
    capacity: { name: 'Capacity ramp', text: 'the offered rate climbs until the fastest service saturates, to find the most each one can sustain' },
    fault: { name: 'Fault injection', text: 'malformed payloads, forced resets and a kill-and-restart of the service' },
  };
  const STACK_LABEL = { 'rust-svelte': 'Rust + Svelte', 'java-react': 'Java + React', 'java-angular': 'Java + Angular', 'python-react': 'Python + React', 'python-angular': 'Python + Angular' };
  const STACK_COLOR = { 'rust-svelte': 'var(--c-rust)', 'java-react': 'var(--c-java)', 'java-angular': '#2f9e6f', 'python-react': 'var(--c-python)', 'python-angular': '#7c8cf8' };

  let running = $state(true);
  let speed = $state(1);
  let scenario = $state('auto'); // auto cycles the four phases; otherwise one phase on repeat
  let vcpus = $state(4);
  let replay = $state(null);
  let frames = $state([]);
  let engine = $state.raw(null); // reactive so the timer starts once the data has loaded
  let total = 0;
  let alerts = $state([]);
  let prevLevel = {};

  const phaseAt = (n) => (scenario === 'auto' ? PHASES[Math.floor((n - 1) / PHASE_TICKS) % PHASES.length] : scenario);
  const last = $derived(frames.length ? frames[frames.length - 1] : null);
  const xs = $derived(frames.map((f) => f.tick));
  const markers = $derived(frames.filter((f, i) => i > 0 && f.phase !== frames[i - 1].phase).map((f) => ({ x: f.tick, label: PHASE_INFO[f.phase].name })));

  function boot() {
    engine = createEngine(data, replay, vcpus);
    frames = [];
    alerts = [];
    prevLevel = {};
    total = 0;
  }

  function advance() {
    total += 1;
    const f = engine.step(phaseAt(total));
    for (const a of f.fleet ?? []) {
      if (prevLevel[a.id] && prevLevel[a.id] !== a.level && a.level !== 'ok') alerts = [{ ...a, at: total }, ...alerts].slice(0, 6);
      prevLevel[a.id] = a.level;
    }
    frames = [...frames.slice(-(KEEP - 1)), f];
  }

  onMount(() => {
    fetch('data/replay.json').then((r) => (r.ok ? r.json() : null)).then((j) => { replay = j; }).catch(() => {});
  });
  $effect(() => {
    if (!data) return;
    void vcpus; void replay; void scenario;
    untrack(() => {
      boot();
      for (let i = 0; i < 12; i++) advance(); // start with a little history instead of an empty chart
    });
  });
  $effect(() => {
    if (!running || !engine) return;
    const id = setInterval(() => untrack(advance), 500 / speed);
    return () => clearInterval(id);
  });

  const ser = (pick) => SERVICES.map((s) => ({ name: SERVICE[s].short, color: SERVICE[s].color, x: xs, y: frames.map((f) => pick(f.svc[s])) }));
  const thr = $derived([...ser((v) => v.rps), { name: 'Offered', color: 'var(--muted)', x: xs, y: frames.map((f) => f.offered) }]);
  const p99 = $derived(ser((v) => v.p99));
  const item = (s, v, f) => ({ label: SERVICE[s].short, color: SERVICE[s].color, value: v, points: [] });
  const cpuItems = $derived(last ? SERVICES.map((s) => item(s, last.svc[s].cpu)) : []);
  const memItems = $derived(last ? SERVICES.map((s) => item(s, last.svc[s].rss)) : []);

  const fleetCounts = $derived(last?.fleet ? { crit: last.fleet.filter((e) => e.level === 'critical').length, warn: last.fleet.filter((e) => e.level === 'warn').length, n: last.fleet.length } : null);
  const meanRisk = $derived(last?.fleet ? last.fleet.reduce((a, e) => a + e.risk, 0) / last.fleet.length : 0);

  const MODELS = { logreg: 'Logistic regression', random_forest: 'Random forest', xgboost: 'XGBoost', svm_rbf: 'SVM (RBF)' };
  const METRICS = {
    auroc: { label: 'AUROC', better: 'higher', how: 'how well the model ranks failing engines above healthy ones (1.0 is perfect, 0.5 is guessing)' },
    f1: { label: 'F1', better: 'higher', how: 'a single score that balances missed failures against false alarms at the chosen alert threshold' },
    recall: { label: 'Recall', better: 'higher', how: 'the share of real failures that were flagged in time' },
    precision: { label: 'Precision', better: 'higher', how: 'the share of alerts that were real failures' },
    brier: { label: 'Brier score', better: 'lower', how: 'how honest the predicted probabilities are (0 is perfect); it matters when risk is shown as a percentage' },
  };
  let metric = $state('auroc');
  const modelItems = (blk) =>
    Object.entries(MODELS).map(([k, label]) => {
      const t = blk?.classification?.[k]?.test;
      const ci = metric === 'auroc' ? t?.ci95?.auroc : null;
      return { label, color: k === 'xgboost' ? 'var(--accent)' : 'var(--muted)', value: t?.[metric], lo: ci?.[0], hi: ci?.[1], points: [] };
    }).filter((i) => i.value != null);
  const synth = $derived(modelItems(data?.ml));
  const real = $derived(modelItems(data?.ml_real));
  const spread = (items) => (items.length ? Math.max(...items.map((i) => i.value)) - Math.min(...items.map((i) => i.value)) : 0);
  const leader = (items) => {
    const best = METRICS[metric].better === 'lower' ? Math.min(...items.map((i) => i.value)) : Math.max(...items.map((i) => i.value));
    return items.find((i) => i.value === best)?.label ?? '–';
  };

  const stackItems = $derived(last ? STACKS.map((s) => ({ label: STACK_LABEL[s].replace(' + ', '\n'), color: STACK_COLOR[s], value: last.stacks[s], points: [] })).filter((i) => i.value != null) : []);

  const ratio = (a, b) => (a && b ? a / b : null);
  const pyVsRust = $derived(last ? ratio(last.svc.python.p99, last.svc.rust.p99) : null);
  const share = $derived(last?.share ?? {});
  const bold = (t) => `<b>${t}</b>`;
</script>

<div class="grid" style="gap:16px">
  <section class="panel hero">
    <div>
      <h2 style="margin:0 0 2px">Live performance</h2>
      <div class="muted" style="font-size:13px;max-width:70ch">
        An automated replay of the recorded benchmark. Values move every half second and are drawn from the measured range of each service, so the
        shapes match what the campaign recorded; nothing on this tab is a new measurement.
        {vcpus} vCPU budget · {data?.env?.cpu ?? 'test machine'}.
      </div>
    </div>
    <div class="controls">
      <button class="primary" onclick={() => (running = !running)}>{running ? '❚❚ Pause' : '▶ Play'}</button>
      <label>Speed
        <select bind:value={speed}><option value={0.5}>0.5×</option><option value={1}>1×</option><option value={2}>2×</option><option value={4}>4×</option></select>
      </label>
      <label>Scenario
        <select bind:value={scenario}><option value="auto">Auto (cycle all four)</option>{#each PHASES as p}<option value={p}>{PHASE_INFO[p].name}</option>{/each}</select>
      </label>
      <label>CPU budget
        <select bind:value={vcpus}><option value={1}>1 vCPU</option><option value={4}>4 vCPU</option></select>
      </label>
    </div>
  </section>

  {#if !data}
    <section class="panel muted">Loading the recorded results…</section>
  {:else if last}
    <div class="grid kpis">
      <Tile label="Scenario" value={PHASE_INFO[last.phase].name} sub={`${Math.max(PHASE_TICKS - last.k - 1, 0) * 0.5 | 0} s left in this phase`} tone="accent" />
      <Tile label="Offered load" value={`${fmt.n(last.offered)} msg/s`} sub={last.pulse ? 'spike in progress' : 'what the load generator sends'} />
      <Tile label="Rust serves" value={`${fmt.n(last.svc.rust.rps)} msg/s`} sub={`${fmt.pct(last.svc.rust.util, 0)} of its capacity`} tone={last.svc.rust.util > 1 ? 'warn' : 'ok'} />
      <Tile label="Python tail vs Rust" value={pyVsRust ? fmt.ratio(pyVsRust) : 'not recorded'} sub="p99 latency, Python ÷ Rust" tone={pyVsRust > 3 ? 'crit' : ''} />
      <Tile label="Fleet at risk" value={fleetCounts ? `${fleetCounts.crit + fleetCounts.warn} of ${fleetCounts.n}` : '–'} sub={fleetCounts ? `${fleetCounts.crit} critical · ${fleetCounts.warn} warning` : 'replay not loaded'} tone={fleetCounts?.crit ? 'crit' : ''} />
    </div>

    <div class="banner panel"><b>{PHASE_INFO[last.phase].name}:</b> {PHASE_INFO[last.phase].text}.</div>

    <div class="grid two">
      <section class="panel">
        <header class="ch"><h3>Throughput against offered load</h3></header>
        <LineChart series={thr} {markers} height={240} yLabel="messages per second" yFormat={(v) => fmt.n(v)} />
        <Explain
          now={`Offered ${bold(fmt.n(last.offered) + ' msg/s')}; Rust serves ${bold(fmt.n(last.svc.rust.rps))}, Java ${bold(fmt.n(last.svc.java.rps))}, Python ${bold(fmt.n(last.svc.python.rps))}. ${last.svc.python.util > 1 ? 'Python is being asked for more than its recorded capacity, so its line flattens below the offered line.' : 'All three keep up: every line sits on the grey offered line.'}`}
          how="Grey is what is sent; coloured lines are what each service manages to process. A coloured line that falls below grey is a service that cannot keep up."
          why="Throughput at a fixed CPU budget is the capacity side of the research question: how many machines a fleet of this size needs." />
      </section>

      <section class="panel">
        <header class="ch"><h3>Tail latency (p99)</h3></header>
        <LineChart series={p99} {markers} logY height={240} yLabel="p99 latency, ms (log scale)" yFormat={(v) => fmt.ms(v)} />
        <Explain
          now={last.svc.rust.p99 == null ? 'The capacity runs record throughput only, so the latency lines are left blank while the ramp saturates the services.' : `Rust ${bold(fmt.ms(last.svc.rust.p99))}, Java ${bold(fmt.ms(last.svc.java.p99))}, Python ${bold(fmt.ms(last.svc.python.p99))}${pyVsRust ? `, a gap of ${bold(fmt.ratio(pyVsRust))} between Python and Rust` : ''}.`}
          how="p99 is the latency that 99 of 100 requests beat, so it shows the slow tail that users actually notice. The axis is logarithmic: each gridline is a multiple, not a fixed step."
          why="Averages hide the burst and restart behaviour. Spikes during the burst and fault scenarios are where the three runtimes differ most." />
      </section>

      <section class="panel">
        <header class="ch"><h3>CPU and memory in use</h3></header>
        <div class="split">
          <div><div class="muted sub">CPU cores busy</div><BarChart items={cpuItems} height={190} format={(v) => v.toFixed(2)} /></div>
          <div><div class="muted sub">Resident memory, MB</div><BarChart items={memItems} height={190} logY format={(v) => fmt.n(v)} /></div>
        </div>
        <Explain
          now={`Python is using ${bold(last.svc.python.cpu.toFixed(2) + ' cores')} and ${bold(fmt.n(last.svc.python.rss) + ' MB')}; Rust ${bold(last.svc.rust.cpu.toFixed(2) + ' cores')} and ${bold(fmt.n(last.svc.rust.rss, 0) + ' MB')}.`}
          how="Left: CPU cores consumed of the budget. Right: peak memory on a log scale, because Rust’s footprint is a few megabytes while Python’s is hundreds."
          why="Lower resource use per message is what lets a multi-tenant platform host more customers per node." />
      </section>

      <section class="panel">
        <header class="ch"><h3>Headroom and who is ahead</h3></header>
        <div class="rows">
          {#each SERVICES as s}
            <div class="row">
              <span class="nm">{SERVICE[s].short}</span>
              <div class="track" title="offered load as a share of recorded capacity"><i style={`width:${Math.min(100, last.svc[s].util * 100)}%;background:${last.svc[s].util > 1 ? 'var(--crit)' : last.svc[s].util > 0.8 ? 'var(--warn)' : SERVICE[s].color}`}></i></div>
              <span class="mono">{fmt.pct(last.svc[s].util, 0)}</span>
              <span class="mono muted">{fmt.pct(share[s] ?? 0, 0)} lowest tail</span>
            </div>
          {/each}
        </div>
        <Explain
          now={`Load is ${bold(fmt.pct(last.svc.python.util, 0))} of Python’s capacity but ${bold(fmt.pct(last.svc.rust.util, 0))} of Rust’s. Over this run Rust or Java had the lowest p99 in ${bold(fmt.pct((share.rust ?? 0) + (share.java ?? 0), 0))} of ticks.`}
          how="The bar is offered load divided by the service’s recorded capacity: green is comfortable, amber above 80 %, red above 100 % (overloaded). The right-hand figure is the share of ticks in which that service had the lowest p99, counting anything within 10 % as a tie."
          why="Headroom decides how a service behaves when a burst arrives; a service already near its limit has nowhere to absorb it." />
      </section>

      <section class="panel">
        <header class="ch"><h3>Fleet failure risk (replayed predictions)</h3></header>
        {#if !last.fleet}<p class="muted">Loading the recorded predictions…</p>{:else}
        <div class="fleet">
          {#each [...last.fleet].sort((a, b) => b.risk - a.risk) as e}
            <div class="eng" title={`engine ${e.id}, cycle ${e.cycle}, remaining life ≈ ${e.rul.toFixed(0)} cycles`}>
              <span class="mono">#{e.id}</span>
              <div class="track"><i style={`width:${Math.min(100, e.risk * 100)}%;background:${e.level === 'critical' ? 'var(--crit)' : e.level === 'warn' ? 'var(--warn)' : 'var(--ok)'}`}></i></div>
              <span class="mono">{(e.risk * 100).toFixed(0)}%</span>
            </div>
          {/each}
        </div>
        {#if alerts.length}<div class="alerts">{#each alerts as a}<span class="pill" style={`background:color-mix(in srgb, ${a.level === 'critical' ? 'var(--crit)' : 'var(--warn)'} 18%, transparent)`}>engine #{a.id} → {a.level}</span>{/each}</div>{/if}
        <Explain
          now={`${fleetCounts.crit} engine(s) critical, ${fleetCounts.warn} on warning; fleet mean risk ${bold((meanRisk * 100).toFixed(0) + '%')}.`}
          how="Each bar is the model’s probability that the engine fails within 30 cycles, ranked highest first. Amber crosses the warning threshold, red the critical one. Remaining useful life is in the tooltip."
          why="This is the product output: the service turns raw telemetry into a ranked maintenance list, and the speed charts above are what it costs to do that at fleet scale." />
        {/if}
      </section>

      <section class="panel">
        <header class="ch"><h3>Five stacks, screen-to-screen latency</h3></header>
        <BarChart items={stackItems} height={220} format={(v) => fmt.ms(v)} />
        <Explain
          now={`With ${last.load} load, the fastest stack shows ${bold(fmt.ms(Math.min(...stackItems.map((i) => i.value))))} and the slowest ${bold(fmt.ms(Math.max(...stackItems.map((i) => i.value))))}.`}
          how="Time from telemetry reaching the server to the updated screen, resampled from the five recorded runs of each stack. Differences of a few milliseconds sit inside the 100 ms batching window and are not meaningful on their own."
          why="It separates what the backend language changes from what the frontend changes: at light load the screen delay is dominated by the fixed batching window." />
      </section>
    </div>

    <div class="grid two">
      <section class="panel">
        <header class="ch"><h3>Model quality · synthetic fleet</h3>
          <label class="inl">Metric <select bind:value={metric}>{#each Object.entries(METRICS) as [k, v]}<option value={k}>{v.label}</option>{/each}</select></label></header>
        <BarChart items={synth} height={210} format={(v) => v.toFixed(3)} />
        <Explain
          now={`${bold(METRICS[metric].label)}: ${bold(leader(synth))} is ${METRICS[metric].better === 'lower' ? 'lowest' : 'highest'}, and the gap between best and worst model is only ${bold(spread(synth).toFixed(3))}.`}
          how={`${METRICS[metric].label} measures ${METRICS[metric].how}; ${METRICS[metric].better} is better. Orange is XGBoost, the model the Rust service evaluates. Whiskers (AUROC only) are 95 % intervals.`}
          why="The four models are close on these data, so the choice between them rests on cost and interpretability as much as on accuracy. The synthetic fleet is a controlled test bed and shows the ceiling, not real-world performance." />
      </section>
      <section class="panel">
        <header class="ch"><h3>Model quality · NASA C-MAPSS FD001</h3></header>
        <BarChart items={real} height={210} format={(v) => v.toFixed(3)} />
        <Explain
          now={`Real turbofan data, ${bold(METRICS[metric].label)}: ${bold(leader(real))} is ${METRICS[metric].better === 'lower' ? 'lowest' : 'highest'}; XGBoost scores ${bold(real.find((i) => i.label === 'XGBoost')?.value?.toFixed(3) ?? '–')}. Best-to-worst gap ${bold(spread(real).toFixed(3))}.`}
          how="Same four models, same protocol, on the public dataset, with the metric chosen on the left. Compare the two panels: a model that moves up or down here transfers differently from simulation to real engines."
          why="Real data is what makes the prediction claim credible; the systems results above then show what it costs to serve that model." />
      </section>
    </div>
  {/if}
</div>

<style>
  .hero { display: flex; gap: 20px; justify-content: space-between; align-items: flex-end; flex-wrap: wrap; }
  .controls { display: flex; gap: 12px; align-items: flex-end; flex-wrap: wrap; }
  .controls label { display: grid; gap: 3px; font-size: 11px; color: var(--muted); text-transform: uppercase; letter-spacing: .05em; }
  select, .primary { background: var(--panel-2); color: var(--text); border: 1px solid var(--line); border-radius: 8px; padding: 7px 10px; font: inherit; }
  .primary { font-weight: 650; background: var(--accent); color: #fff; border-color: transparent; min-width: 96px; }
  .kpis { grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); }
  .two { grid-template-columns: repeat(auto-fit, minmax(460px, 1fr)); }
  .banner { font-size: 13.5px; border-left: 4px solid var(--accent); }
  .ch { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; margin-bottom: 6px; }
  h3 { margin: 0; font-size: 15px; }
  .inl { display: flex; gap: 6px; align-items: center; font-size: 12px; color: var(--muted); }
  .inl select { padding: 3px 8px; }
  .legend { display: flex; gap: 12px; font-size: 12px; color: var(--muted); }
  .legend i { display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: 5px; }
  .split { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  .sub { font-size: 12px; margin-bottom: 2px; }
  .rows { display: grid; gap: 12px; padding: 8px 0 4px; }
  .row { display: grid; grid-template-columns: 56px 1fr 48px 132px; gap: 12px; align-items: center; font-size: 13px; }
  .nm { font-weight: 600; }
  .row .muted { white-space: nowrap; font-size: 12px; }
  .track { height: 10px; background: var(--panel-2); border-radius: 99px; overflow: hidden; }
  .track i { display: block; height: 100%; border-radius: 99px; transition: width .4s ease; }
  .fleet { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 8px 16px; padding: 4px 0; }
  .eng { display: grid; grid-template-columns: 34px 1fr 40px; gap: 8px; align-items: center; font-size: 12.5px; }
  .alerts { display: flex; gap: 6px; flex-wrap: wrap; margin-top: 8px; }
  @media (max-width: 640px) { .two { grid-template-columns: 1fr; } .split { grid-template-columns: 1fr; } .row { grid-template-columns: 52px 1fr 44px; } .row :last-child { display: none; } }
</style>
