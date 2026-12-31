<script>
  import { pick, compare, fmt } from '../lib/api.js';
  let { data } = $props();

  // implementation status of each box in the proposed architecture (kept honest)
  const components = [
    { name: 'Equipment / sensors', slide: 'Factory edge', status: 'simulated', note: 'Stochastic degradation simulator (ml/synth.py) and CSV replayer (rac-loadgen).' },
    { name: 'MQTT broker', slide: 'Factory edge', status: 'implemented', note: 'Embedded broker binary (rac-broker) and rumqttc bridge in the service; Mosquitto in docker-compose.' },
    { name: 'Rust ingestion (Tokio)', slide: 'Cloud', status: 'implemented', note: 'Windowing, feature extraction, validation; per-asset state in a sharded map.' },
    { name: 'Inference', slide: 'Cloud', status: 'partial', note: 'XGBoost trees evaluated natively in Rust. Burn MLP trained and served from the rac-burn crate.' },
    { name: 'Actix Web API', slide: 'Cloud', status: 'implemented', note: 'REST, Server-Sent Events, Prometheus /metrics, static dashboard hosting.' },
    { name: 'Cassandra', slide: 'Cloud', status: 'configured', note: 'CQL schema and compose profile; the benchmarked service uses in-memory state (see limitations).' },
    { name: 'Svelte dashboard', slide: 'Operations', status: 'implemented', note: 'This application.' },
    { name: 'Grafana', slide: 'Operations', status: 'configured', note: 'Provisioned data source and dashboard reading the service /metrics.' },
  ];
  const tone = { implemented: 'ok', simulated: 'warn', partial: 'warn', configured: 'muted' };

  function rq1() {
    const c = (m, o) => compare(data, 'capacity', 4, m, o);
    const a = c('throughput_rps', 'python'), b = c('throughput_rps', 'java');
    if (!a || !b) return 'Benchmark data not loaded.';
    return `Saturation throughput at 4 vCPU: Rust ${fmt.n(a.rust_median)} req/s; Python ${fmt.ratio(a.ratio_other_over_rust ? 1 / a.ratio_other_over_rust : null)} and Java ${fmt.ratio(b.ratio_other_over_rust ? 1 / b.ratio_other_over_rust : null)} of that.`;
  }
</script>

<div class="grid" style="gap:18px">
  <section class="panel">
    <h2>Proposed system</h2>
    <p class="muted">Design from the first RAC presentation: factory edge → cloud services → operations. Hypotheses, not conclusions — the benchmark tab holds the evidence.</p>
    <svg viewBox="0 0 980 250" style="width:100%;height:auto" role="img" aria-label="Architecture diagram">
      <defs><marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="var(--muted)" /></marker></defs>
      <g font-size="13" text-anchor="middle">
        <rect x="6" y="14" width="150" height="222" rx="12" fill="none" stroke="var(--line)" stroke-dasharray="5 4" /><text x="81" y="34" fill="var(--muted)" font-size="11">FACTORY EDGE</text>
        <rect x="170" y="14" width="570" height="222" rx="12" fill="none" stroke="var(--line)" stroke-dasharray="5 4" /><text x="455" y="34" fill="var(--muted)" font-size="11">AWS / AZURE CLOUD (containers)</text>
        <rect x="754" y="14" width="220" height="222" rx="12" fill="none" stroke="var(--line)" stroke-dasharray="5 4" /><text x="864" y="34" fill="var(--muted)" font-size="11">OPERATIONS</text>
        {#each [[20, 60, 'Equipment', 'vibration · temp · current'], [20, 150, 'MQTT broker', 'rac/+/telemetry']] as b}
          <rect x={b[0]} y={b[1]} width="122" height="62" rx="9" fill="var(--panel-2)" stroke="var(--line)" /><text x={b[0] + 61} y={b[1] + 27} fill="var(--text)" font-weight="600">{b[2]}</text><text x={b[0] + 61} y={b[1] + 45} fill="var(--muted)" font-size="10.5">{b[3]}</text>
        {/each}
        {#each [[190, 60, 'Rust ingestion', 'Tokio · windows · features'], [350, 60, 'Inference', 'tree ensemble · Burn MLP'], [510, 60, 'Actix Web API', 'REST · SSE · /metrics'], [350, 150, 'Cassandra', 'telemetry + predictions'], [190, 150, 'State', 'sharded in-memory windows']] as b}
          <rect x={b[0]} y={b[1]} width="140" height="62" rx="9" fill="var(--panel-2)" stroke={b[2] === 'Cassandra' ? 'var(--muted)' : 'var(--accent)'} /><text x={b[0] + 70} y={b[1] + 27} fill="var(--text)" font-weight="600">{b[2]}</text><text x={b[0] + 70} y={b[1] + 45} fill="var(--muted)" font-size="10.5">{b[3]}</text>
        {/each}
        {#each [[770, 60, 'Svelte dashboard', 'health · RUL · alerts'], [770, 150, 'Grafana', 'latency · memory · lag']] as b}
          <rect x={b[0]} y={b[1]} width="188" height="62" rx="9" fill="var(--panel-2)" stroke="var(--line)" /><text x={b[0] + 94} y={b[1] + 27} fill="var(--text)" font-weight="600">{b[2]}</text><text x={b[0] + 94} y={b[1] + 45} fill="var(--muted)" font-size="10.5">{b[3]}</text>
        {/each}
      </g>
      <g stroke="var(--muted)" stroke-width="1.6" fill="none" marker-end="url(#ar)">
        <path d="M81 122 V148" /><path d="M142 181 H168 V91 H188" /><path d="M330 91 H348" /><path d="M490 91 H508" /><path d="M650 91 H768" />
        <path d="M260 122 V148" /><path d="M420 122 V148" /><path d="M650 100 Q710 190 768 181" />
      </g>
    </svg>
  </section>

  <section class="panel scroll-x">
    <h3>Implementation status</h3>
    <table>
      <thead><tr><th>Component</th><th>Zone</th><th>Status</th><th style="text-align:left">Notes</th></tr></thead>
      <tbody>
        {#each components as c}
          <tr>
            <td>{c.name}</td><td>{c.slide}</td>
            <td><span class="pill" style={`background:color-mix(in srgb, var(--${tone[c.status]}) 16%, transparent);color:var(--${tone[c.status]})`}>{c.status}</span></td>
            <td style="text-align:left;white-space:normal">{c.note}</td>
          </tr>
        {/each}
      </tbody>
    </table>
  </section>

  <section class="panel">
    <h3>Research questions and where the evidence lives</h3>
    <div class="grid rq" style="margin-top:10px">
      <div class="rqc"><b>RQ1 Performance</b><p class="muted">Latency, memory and CPU of Rust vs Python and Java under identical steady and burst loads.</p><p>{rq1()}</p></div>
      <div class="rqc"><b>RQ2 Concurrency</b><p class="muted">Sustained parallel ingestion without queue growth, message loss or unstable tail latency.</p><p>Burst timeline and timeouts in the Benchmarks tab.</p></div>
      <div class="rqc"><b>RQ3 Forecasting</b><p class="muted">Forecast quality and serving cost; the Rust path must reproduce the reference model.</p><p>Models tab: four baselines, parity check, robustness.</p></div>
      <div class="rqc"><b>RQ4 Deployment</b><p class="muted">Recovery, observability, cost and maintainability for multi-tenant SaaS.</p><p>Fault stage (restart), Prometheus metrics, container build; maintainability is assessed qualitatively in the docs.</p></div>
    </div>
  </section>

  <section class="panel">
    <h3>Limits of the current evidence</h3>
    <ul style="margin:6px 0 0;padding-left:20px">
      <li>The systems benchmark and the main model comparison use a <b>synthetic</b> degradation generator. The Models tab also shows models trained and tested on real NASA C-MAPSS FD001 (FD003 as a shifted set); XJTU-SY and the cement datasets are not integrated.</li>
      <li>Benchmarks ran on a single laptop-class CPU with a power-saving governor; services and load generator share the machine (disjoint, pinned CPUs). Absolute numbers are not cloud numbers.</li>
      <li>The Python baseline uses XGBoost's C++ predictor; the Rust and Java services evaluate the same trees themselves. This is a deliberate "idiomatic stack" comparison, not a language micro-benchmark.</li>
    </ul>
  </section>
</div>

<style>
  .rq { grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); }
  .rqc { background: var(--panel-2); border-radius: 10px; padding: 12px 14px; border: 1px solid var(--line); }
</style>
