<script>
  import { onMount, untrack } from 'svelte';
  import Tile from '../lib/Tile.svelte';
  import LineChart from '../lib/LineChart.svelte';
  import BarChart from '../lib/BarChart.svelte';
  import Explain from './Explain.svelte';
  import { fmt, SERVICE } from '../lib/api.js';
  import { GLOSSARY, term } from './glossary.js';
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
  // open the first time so a new reader sees it; the choice is remembered afterwards
  let guideOpen = $state((() => { try { return localStorage.getItem('rac-guide') !== 'closed'; } catch { return true; } })());
  $effect(() => { try { localStorage.setItem('rac-guide', guideOpen ? 'open' : 'closed'); } catch {} });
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
      <Tile label="Offered load" value={`${fmt.n(last.offered)} msg/s`} sub={last.pulse ? 'rush in progress: orders per second arriving' : 'orders (messages) arriving per second'} />
      <Tile label="Rust serves" value={`${fmt.n(last.svc.rust.rps)} msg/s`} sub={`orders finished per second · ${fmt.pct(last.svc.rust.util, 0)} of its limit`} tone={last.svc.rust.util > 1 ? 'warn' : 'ok'} />
      <Tile label="Python tail vs Rust" value={pyVsRust ? fmt.ratio(pyVsRust) : 'not recorded'} sub="how many times longer Python’s slowest waits are" tone={pyVsRust > 3 ? 'crit' : ''} />
      <Tile label="Fleet at risk" value={fleetCounts ? `${fleetCounts.crit + fleetCounts.warn} of ${fleetCounts.n}` : '–'} sub={fleetCounts ? `${fleetCounts.crit} critical · ${fleetCounts.warn} warning` : 'replay not loaded'} tone={fleetCounts?.crit ? 'crit' : ''} />
    </div>

    <div class="banner panel"><b>{PHASE_INFO[last.phase].name}:</b> {PHASE_INFO[last.phase].text}.</div>

    <section class="panel guide">
      <button class="gh" onclick={() => (guideOpen = !guideOpen)} aria-expanded={guideOpen}>
        <span><b>New to these terms? Start here.</b> <span class="muted">A plain-English guide to everything on this page</span></span>
        <span class="muted">{guideOpen ? 'Hide ▴' : 'Show ▾'}</span>
      </button>
      {#if guideOpen}
        <p class="story">
          Picture each service as a <b>café kitchen</b>. Every reading a machine sends is an <b>order</b>. The dashboard shows how fast three different kitchens
          (Rust, Java and Python) cook the same orders, how long customers wait, how much kitchen they use up, and what the predictions say about the machines.
          All three kitchens get the same number of cooks so the race is fair. Hover over any <abbr class="term" title="Like this: a dotted underline means a plain-English definition appears on hover.">dotted-underlined word</abbr> for a quick definition.
        </p>
        <dl class="terms">
          {#each GLOSSARY as [name, text]}<div><dt>{name}</dt><dd>{text}</dd></div>{/each}
        </dl>
      {/if}
    </section>

    <div class="grid two">
      <section class="panel">
        <header class="ch"><h3>Throughput against offered load</h3></header>
        <LineChart series={thr} {markers} height={240} yLabel="messages per second" yFormat={(v) => fmt.n(v)} />
        <Explain
          now={`The ${term('offered', 'offered load')} is ${bold(fmt.n(last.offered) + ' msg/s')}. Rust finishes ${bold(fmt.n(last.svc.rust.rps))}, Java ${bold(fmt.n(last.svc.java.rps))} and Python ${bold(fmt.n(last.svc.python.rps))} per second. ${last.svc.python.util > 1 ? 'Python is being asked for more than it can do, so its line drops below the grey one.' : 'All three keep up, so every line sits on the grey one.'}`}
          plain={last.svc.python.util > 1
            ? 'Orders are arriving faster than the Python kitchen can cook them, so a queue is building there while Rust and Java still cope.'
            : last.phase === 'capacity' ? 'The number of orders keeps rising to find out when each kitchen gives up. Each coloured line peels away from the grey line at that kitchen’s limit.'
            : 'Orders come in at the grey rate and each kitchen serves them as they arrive. Nobody is struggling yet.'}
          how={`The grey line is the ${term('offered', 'offered load')} (orders arriving). Each coloured line is the ${term('throughput', 'throughput')} (orders finished). When a coloured line falls below grey, that service is falling behind. The dashed red lines mark where the scenario changed.`}
          why="Throughput at a fixed number of cooks is the capacity question: how many servers a fleet of this size would need, and therefore what it costs." />
      </section>

      <section class="panel">
        <header class="ch"><h3>Tail latency (p99)</h3></header>
        <LineChart series={p99} {markers} logY height={240} yLabel="p99 latency, ms (log scale)" yFormat={(v) => fmt.ms(v)} />
        <Explain
          now={last.svc.rust.p99 == null ? 'The capacity test only recorded how many orders were finished, not the waits, so these lines are left blank during the ramp.' : `The slowest 1 in 100 customers waits ${bold(fmt.ms(last.svc.rust.p99))} at Rust, ${bold(fmt.ms(last.svc.java.p99))} at Java and ${bold(fmt.ms(last.svc.python.p99))} at Python${pyVsRust ? `, so Python’s slow tail is ${bold(fmt.ratio(pyVsRust))} Rust’s` : ''}.`}
          plain={last.svc.rust.p99 == null ? 'The ramp pushes each kitchen to its limit, so a “wait time” would not mean much here.' : (pyVsRust ?? 0) > 5 ? 'Most customers are fine, but a few at the Python kitchen are waiting far longer than at the other two. That long wait is what this chart is built to expose.' : 'All three kitchens keep their slowest customers waiting only a few milliseconds, so nobody notices a delay.'}
          how={`${term('latency', 'Latency')} is the wait for one answer. ${term('p99', 'p99')} is the wait of the unluckiest 1 customer in 100, so it shows the slow tail people actually notice. Lower is better. The axis is a ${term('log', 'log scale')}: each gridline is ten times the one below it, which is why 1 ms and 300 ms fit on one chart.`}
          why="An average hides the rush-hour and restart delays. The burst and fault scenarios are where the three languages differ most." />
      </section>

      <section class="panel">
        <header class="ch"><h3>CPU and memory in use</h3></header>
        <div class="split">
          <div><div class="muted sub">CPU cores busy</div><BarChart items={cpuItems} height={190} format={(v) => v.toFixed(2)} /></div>
          <div><div class="muted sub">Resident memory, MB</div><BarChart items={memItems} height={190} logY format={(v) => fmt.n(v)} /></div>
        </div>
        <Explain
          now={`To do the same work, Python keeps ${bold(last.svc.python.cpu.toFixed(2) + ' cores')} busy and holds ${bold(fmt.n(last.svc.python.rss) + ' MB')}; Rust needs ${bold(last.svc.rust.cpu.toFixed(2) + ' cores')} and ${bold(fmt.n(last.svc.rust.rss, 0) + ' MB')}.`}
          plain="Think of cooks and counter space: the shorter the bar, the less of the kitchen that service needs for the same orders."
          how={`Left: how many ${term('cpu', 'CPU cores')} (cooks) are busy. Right: how much ${term('memory', 'memory')} (counter space) is held, in megabytes, on a ${term('log', 'log scale')} because the values are so far apart. Shorter bars are better.`}
          why="A service that needs fewer cooks and less counter space lets one machine host more customers, which is what makes a shared platform cheaper to run." />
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
          now={`The current orders use ${bold(fmt.pct(last.svc.python.util, 0))} of the Python kitchen’s ${term('capacity', 'capacity')} but only ${bold(fmt.pct(last.svc.rust.util, 0))} of Rust’s. So far, Rust or Java gave the quickest slow-tail wait in ${bold(fmt.pct((share.rust ?? 0) + (share.java ?? 0), 0))} of the moments measured.`}
          plain="Each bar says how full that kitchen is right now. A nearly empty bar means it can absorb a sudden rush. A full bar means the next extra order has to wait."
          how={`${term('headroom', 'Headroom')}: the bar is the current load as a share of what that service can handle. Green is comfortable, amber is above 80 %, red is over 100 % (overloaded). The grey text on the right is how often that service had the best ${term('p99', 'p99')} wait; anything within 10 % counts as a tie.`}
          why="Headroom decides what happens when a rush hits. A service already near its limit has nowhere to put the extra work." />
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
          now={`${fleetCounts.crit} engine(s) are in the red and ${fleetCounts.warn} in the amber. Across the whole fleet the average ${term('risk', 'failure risk')} is ${bold((meanRisk * 100).toFixed(0) + '%')}.`}
          plain={fleetCounts.crit ? 'A maintenance team would look at the red engines first: the model thinks they are close to breaking down.' : 'No engine looks close to failing at the moment. The bars at the top are the ones to keep an eye on.'}
          how={`Each bar is the model’s estimate of the ${term('risk', 'chance that the engine fails')} in the next 30 operating cycles, highest first. Amber is past the warning level, red past the critical level. Hover a bar to see the ${term('RUL', 'remaining useful life')}.`}
          why="This is what the platform is for: turning raw sensor readings into a ranked list of what to fix first. The speed charts above show what it costs to do that for a whole fleet." />
        {/if}
      </section>

      <section class="panel">
        <header class="ch"><h3>Five stacks, screen-to-screen latency</h3></header>
        <BarChart items={stackItems} height={220} format={(v) => fmt.ms(v)} />
        <Explain
          now={`Under ${last.load} load, the quickest ${term('stack', 'stack')} gets a reading onto the screen in ${bold(fmt.ms(Math.min(...stackItems.map((i) => i.value))))} and the slowest in ${bold(fmt.ms(Math.max(...stackItems.map((i) => i.value))))}.`}
          plain="This is the wait between a machine sending a reading and you seeing it change on the screen. About 50 ms of it is a deliberate pause, so small gaps between bars are not real differences."
          how={`${term('e2e', 'Screen-to-screen latency')}, in milliseconds, for five combinations of server and screen technology, taken from the five recorded runs of each. Shorter is better.`}
          why="It shows what the choice of server language changes and what the choice of screen framework changes. At light load the fixed pause dominates, so the choice barely matters to the user." />
      </section>
    </div>

    <div class="grid two">
      <section class="panel">
        <header class="ch"><h3>Model quality · synthetic fleet</h3>
          <label class="inl">Metric <select bind:value={metric}>{#each Object.entries(METRICS) as [k, v]}<option value={k}>{v.label}</option>{/each}</select></label></header>
        <BarChart items={synth} height={210} format={(v) => v.toFixed(3)} />
        <Explain
          now={`${bold(METRICS[metric].label)}: ${bold(leader(synth))} is ${METRICS[metric].better === 'lower' ? 'lowest' : 'highest'}, and the gap between best and worst model is only ${bold(spread(synth).toFixed(3))}.`}
          plain={`How good is each prediction method at spotting failing machines? Pick a score above: ${METRICS[metric].how}.`}
          how={`${term(metric === 'auroc' ? 'AUROC' : metric === 'f1' ? 'F1' : metric === 'recall' ? 'recall' : metric === 'precision' ? 'precision' : 'Brier', METRICS[metric].label)} measures ${METRICS[metric].how}; ${METRICS[metric].better} is better. Orange is XGBoost, the method the Rust service runs. Thin whiskers (AUROC only) show the 95 % range of uncertainty.`}
          why="The four models are close on these data, so the choice between them rests on cost and interpretability as much as on accuracy. The synthetic fleet is a controlled test bed and shows the ceiling, not real-world performance." />
      </section>
      <section class="panel">
        <header class="ch"><h3>Model quality · NASA C-MAPSS FD001</h3></header>
        <BarChart items={real} height={210} format={(v) => v.toFixed(3)} />
        <Explain
          now={`Real turbofan data, ${bold(METRICS[metric].label)}: ${bold(leader(real))} is ${METRICS[metric].better === 'lower' ? 'lowest' : 'highest'}; XGBoost scores ${bold(real.find((i) => i.label === 'XGBoost')?.value?.toFixed(3) ?? '–')}. Best-to-worst gap ${bold(spread(real).toFixed(3))}.`}
          plain={`The same test on real jet-engine records instead of simulated ones. If a method scores much lower here, it works better on simulated data than on the real thing.`}
          how={`Same four methods and same protocol on ${term('C-MAPSS', 'NASA’s real engine data')}, using the score chosen on the left. Compare the two panels to see whether a method holds up outside simulation.`}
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
  .guide { display: grid; gap: 12px; }
  .gh { display: flex; justify-content: space-between; gap: 12px; background: none; border: none; color: var(--text); font: inherit; padding: 0; text-align: left; cursor: pointer; }
  .story { margin: 0; font-size: 14px; line-height: 1.6; max-width: 90ch; }
  .terms { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 10px 22px; margin: 0; }
  .terms dt { font-weight: 650; font-size: 13px; }
  .terms dd { margin: 2px 0 0; font-size: 12.5px; color: var(--muted); line-height: 1.5; }
  .guide :global(abbr.term) { text-decoration: underline dotted var(--muted); text-underline-offset: 3px; cursor: help; }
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
