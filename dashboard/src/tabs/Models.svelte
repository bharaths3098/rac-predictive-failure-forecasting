<script>
  import { fmt } from '../lib/api.js';
  import LineChart from '../lib/LineChart.svelte';

  let { data } = $props();
  let ds = $state('synthetic');
  const ml = $derived(ds === 'real' && data?.ml_real ? data.ml_real : data?.ml);
  const NAMES = { logreg: 'Logistic regression', random_forest: 'Random forest', xgboost: 'XGBoost (served)', svm_rbf: 'SVM (RBF)' };
  const ci = (m, k) => (m.test.ci95?.[k] ? `${m.test.ci95[k][0].toFixed(3)}–${m.test.ci95[k][1].toFixed(3)}` : '');
  const rob = $derived(
    ml?.robustness ? Object.entries(ml.robustness).map(([k, v]) => ({ p: parseFloat(k.split('_')[1]), ...v })) : [],
  );
  const maxGain = $derived(ml?.top_features_xgboost_gain?.[0]?.gain ?? 1);
</script>

{#if !ml?.classification}
  <p class="muted">No model results found. Run <span class="mono">make train</span>.</p>
{:else}
  <div class="grid" style="gap:18px">
    {#if data.ml_real}
      <div class="seg" role="group" aria-label="Dataset" style="width:fit-content">
        <button class:on={ds === 'synthetic'} onclick={() => (ds = 'synthetic')}>Synthetic fleet</button>
        <button class:on={ds === 'real'} onclick={() => (ds = 'real')}>{data.ml_real.dataset ?? 'Real dataset'}</button>
      </div>
    {/if}
    <div class="panel">
      <h2>Forecasting models (RQ3)</h2>
      <p class="muted" style="margin:4px 0 0">
        Failure label: remaining useful life ≤ {ml.horizon_cycles} cycles. Features: {ml.n_features} window statistics over the last {ml.window} cycles.
        Splits are by <b>asset</b> (no engine appears in two splits). CIs are engine-level cluster bootstrap (500 resamples).
        {#if ml.synthetic}<b style="color:var(--warn)">Synthetic fleet — not a real benchmark result.</b>{:else}<b style="color:var(--ok)">Real dataset: {ml.dataset}.</b>{/if}
      </p>
    </div>

    <section class="panel scroll-x">
      <h3>Failure classification</h3>
      <table>
        <thead><tr><th>Model</th><th>AUROC (95 % CI)</th><th>AUPRC</th><th>F1</th><th>Recall</th><th>Brier</th><th>ECE</th><th>AUROC shifted</th><th>Fit (s)</th><th>1-row inference</th></tr></thead>
        <tbody>
          {#each Object.entries(ml.classification) as [k, m]}
            <tr style={k === 'xgboost' ? 'background:var(--panel-2)' : ''}>
              <td>{NAMES[k] ?? k}</td>
              <td class="mono">{m.test.auroc.toFixed(3)} <span class="muted">({ci(m, 'auroc')})</span></td>
              <td class="mono">{m.test.auprc.toFixed(3)}</td><td class="mono">{m.test.f1.toFixed(3)}</td>
              <td class="mono">{m.test.recall.toFixed(3)}</td><td class="mono">{m.test.brier.toFixed(3)}</td><td class="mono">{m.test.ece.toFixed(3)}</td>
              <td class="mono">{m.test_shift.auroc.toFixed(3)}</td><td class="mono">{m.fit_seconds.toFixed(1)}</td>
              <td class="mono">{m.python_single_inference_us_p50.toFixed(0)} µs</td>
            </tr>
          {/each}
        </tbody>
      </table>
      <p class="muted" style="margin-top:8px">
        {#if ml.synthetic}"Shifted" = held-out engines with 1.5× sensor noise and 2× unit-to-unit spread.{:else}"Shifted" = the 100 FD003 test engines, which contain a second fault mode (fan degradation) that the FD001 models never saw.{/if}
        1-row inference is the scikit-learn / XGBoost Python call, not the Rust path.
      </p>
    </section>

    <div class="grid two">
      <section class="panel scroll-x">
        <h3>Remaining useful life</h3>
        <table>
          <thead><tr><th>Model</th><th>RMSE (all)</th><th>RMSE (last)</th><th>NASA score (last)</th><th>RMSE shifted</th></tr></thead>
          <tbody>
            {#each Object.entries(ml.regression) as [k, m]}
              <tr><td>{NAMES[k] ?? k}</td><td class="mono">{m.test.rmse.toFixed(2)}</td><td class="mono">{m.test.last_window?.rmse.toFixed(2) ?? '–'}</td><td class="mono">{m.test.last_window ? fmt.n(m.test.last_window.nasa_score) : '–'}</td><td class="mono">{m.test_shift.last_window?.rmse.toFixed(2) ?? '–'}</td></tr>
            {/each}
          </tbody>
        </table>
        <p class="muted" style="margin-top:8px">Cycles; targets capped at 125. "All windows" averages over every full window of every test engine; "last window" is the standard C-MAPSS protocol (one prediction per engine at its last cycle, against the true remaining life; NASA score lower is better).</p>
      </section>
      <section class="panel">
        <h3>Robustness to sensor dropout</h3>
        <LineChart
          series={[
            { name: 'AUROC', color: 'var(--c-python)', y: rob.map((r) => r.auroc), x: rob.map((r) => r.p * 100) },
            { name: 'AUPRC', color: 'var(--c-rust)', y: rob.map((r) => r.auprc), x: rob.map((r) => r.p * 100) },
          ]}
          height={190} yMin={0.5} yMax={1} xLabel="% of readings dropped (forward-filled)" yFormat={(v) => v.toFixed(2)} />
      </section>
    </div>

    <section class="panel">
      <h3>What the served XGBoost model uses</h3>
      <div class="grid" style="gap:6px;margin-top:8px">
        {#each ml.top_features_xgboost_gain ?? [] as f}
          <div style="display:grid;grid-template-columns:130px 1fr 60px;gap:10px;align-items:center">
            <span class="mono">{f.feature}</span>
            <div style="height:10px;background:var(--line);border-radius:4px"><i style={`display:block;height:100%;border-radius:4px;background:var(--accent);width:${(100 * f.gain) / maxGain}%`}></i></div>
            <span class="mono muted">{f.gain.toFixed(1)}</span>
          </div>
        {/each}
      </div>
    </section>

    {#if data.burn && ds === 'synthetic'}
      {@const b = data.burn}
      <section class="panel scroll-x">
        <h3>Burn MLP versus XGBoost trees, both in Rust</h3>
        <p class="muted">{b.architecture}. Selection: {b.selection}. Burn {b.burn_version}, {b.backend}. Synthetic fleet.</p>
        <table>
          <thead><tr><th>Model</th><th>AUROC</th><th>AUPRC</th><th>F1</th><th>AUROC shifted</th><th>AUPRC shifted</th><th>Single-row p50</th><th>Single-row p99</th><th>Batch rows/s</th></tr></thead>
          <tbody>
            <tr>
              <td>Burn MLP ({b.parameters.toLocaleString()} parameters)</td>
              <td class="mono">{b.burn_mlp.test.auroc.toFixed(3)}</td><td class="mono">{b.burn_mlp.test.auprc.toFixed(3)}</td><td class="mono">{b.burn_mlp.test.f1.toFixed(3)}</td>
              <td class="mono">{b.burn_mlp.test_shift.auroc.toFixed(3)}</td><td class="mono">{b.burn_mlp.test_shift.auprc.toFixed(3)}</td>
              <td class="mono">{b.serving_cost.single_row_us.burn_p50.toFixed(1)} µs</td><td class="mono">{b.serving_cost.single_row_us.burn_p99.toFixed(1)} µs</td>
              <td class="mono">{fmt.n(b.serving_cost.batch_rows_per_s.burn)}</td>
            </tr>
            <tr>
              <td>XGBoost ({b.xgboost_rust_evaluator.trees} trees, Rust evaluator)</td>
              <td class="mono">{b.xgboost_rust_evaluator.test.auroc.toFixed(3)}</td><td class="mono">{b.xgboost_rust_evaluator.test.auprc.toFixed(3)}</td><td class="mono">{b.xgboost_rust_evaluator.test.f1.toFixed(3)}</td>
              <td class="mono">{b.xgboost_rust_evaluator.test_shift.auroc.toFixed(3)}</td><td class="mono">{b.xgboost_rust_evaluator.test_shift.auprc.toFixed(3)}</td>
              <td class="mono">{b.serving_cost.single_row_us.xgboost_p50.toFixed(1)} µs</td><td class="mono">{b.serving_cost.single_row_us.xgboost_p99.toFixed(1)} µs</td>
              <td class="mono">{fmt.n(b.serving_cost.batch_rows_per_s.xgboost_single_thread)}</td>
            </tr>
          </tbody>
        </table>
        <p class="muted" style="margin-top:8px">
          The XGBoost row is the Rust evaluator that the services use; its AUROC equals the Python value, which checks the port. Burn's batch path is multi-threaded;
          the tree evaluator is single-threaded. Burn is not in the serving path of the benchmarked services.
        </p>
      </section>
    {/if}

    <section class="panel">
      <h3>Serving parity</h3>
      <p>
        The trees evaluated by the Rust and Java services reproduce the native XGBoost predictions to
        <b class="mono">{ml.export_parity?.clf_max_abs_diff?.toExponential(1)}</b> (risk) and
        <b class="mono">{ml.export_parity?.rul_max_abs_diff?.toExponential(1)}</b> cycles (RUL) — {ml.export_parity?.n_trees_clf} + {ml.export_parity?.n_trees_rul} trees.
        All three services additionally pass a golden-trace conformance test before any benchmark run.
      </p>
    </section>
  </div>
{/if}

<style>
  .seg { display: inline-flex; border: 1px solid var(--line); border-radius: 8px; overflow: hidden; }
  .seg button { padding: 6px 16px; background: var(--panel-2); border: none; }
  .seg button.on { background: var(--accent); color: #fff; font-weight: 600; }
  .two { grid-template-columns: repeat(auto-fit, minmax(480px, 1fr)); }
</style>
