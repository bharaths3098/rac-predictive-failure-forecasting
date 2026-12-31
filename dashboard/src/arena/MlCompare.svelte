<script>
  import BarChart from '../lib/BarChart.svelte';
  import { fmt } from '../lib/api.js';

  let { data } = $props();
  let ds = $state('synthetic');
  const M = $derived(data?.ml_compare);
  const IMPL = [['numpy', 'NumPy', '#4b8bbe'], ['pytorch', 'PyTorch', '#ee4c2c'], ['tensorflow', 'TensorFlow', '#ff9800'], ['java', 'Java', '#15803d'], ['burn', 'Burn', '#d9480f']];
  const items = (key, scale = 1) => IMPL.map(([id, label, color]) => {
    const v = M.datasets[ds].implementations[id][key];
    return { label, color, value: v.median * scale, lo: v.min * scale, hi: v.max * scale, points: v.values.map((x) => x * scale) };
  });
  const fp = $derived(IMPL.map(([id, label, color]) => ({ label, color, value: M.footprint_mb[id], points: [] })));
</script>

{#if !M}
  <p class="muted">No framework comparison found. Run <span class="mono">make mlcompare</span>.</p>
{:else}
  {@const I = M.datasets[ds].implementations}
  <div class="grid" style="gap:16px">
    <section class="panel">
      <h2>Burn versus PyTorch, TensorFlow and hand-written algorithms</h2>
      <p class="muted" style="margin:4px 0 0;max-width:920px">
        The same small neural network (87 → 128 → 64 → 1) is trained five times: with <b>Burn</b> (Rust), <b>PyTorch</b>, <b>TensorFlow</b>, and with a training algorithm written from scratch in <b>NumPy</b> and in plain <b>Java</b>.
        All five start from <b>identical initial weights</b>, see the <b>identical batch order</b>, use the same data and optimiser and run on one CPU thread, so any difference is the framework and not luck.
        Five seeds each; quality is scored by one evaluator that none of the frameworks touches.
      </p>
      <div class="seg" style="margin-top:10px" role="group">
        <button class:on={ds === 'synthetic'} onclick={() => (ds = 'synthetic')}>Synthetic fleet</button>
        <button class:on={ds === 'cmapss'} onclick={() => (ds = 'cmapss')}>NASA C-MAPSS FD001</button>
      </div>
    </section>

    <section class="panel scroll-x">
      <h3>Do they learn the same thing?</h3>
      <p class="muted">Yes, to the fourth decimal: with the same start and the same data order, the five implementations perform the same computation, so the models are equivalent. That is the check that makes the cost comparison below meaningful.</p>
      <table>
        <thead><tr><th>Framework</th><th>Version</th><th>Test AUROC (mean ± sd, 5 seeds)</th><th>Test AUPRC</th><th>AUROC on shifted data</th><th>Max difference in predicted probability after epoch 1</th></tr></thead>
        <tbody>
          {#each IMPL as [id, label, color]}
            <tr>
              <td style={`color:${color};font-weight:600`}>{label}</td><td class="mono muted">{I[id].version}</td>
              <td class="mono">{I[id].test_auroc.mean.toFixed(4)} ± {I[id].test_auroc.sd.toFixed(4)}</td><td class="mono">{I[id].test_auprc.mean.toFixed(3)}</td><td class="mono">{I[id].shift_auroc.mean.toFixed(3)}</td>
              <td class="mono">{id === 'numpy' ? 'reference' : M.datasets[ds].agreement[id].max_abs_prob_diff_epoch1_vs_numpy.toExponential(1)}</td>
            </tr>
          {/each}
        </tbody>
      </table>
      {#if ds === 'cmapss'}<p class="muted" style="margin-top:8px">On the second C-MAPSS fault mode (FD003) every neural implementation scores about 0.35, below chance, as the linear model did; the tree models transfer (see Models). The failure belongs to the model class and the data, not to any framework.</p>{/if}
    </section>

    <section class="panel">
      <h3>What each framework costs</h3>
      <p class="muted">Median of five seeds on one CPU thread; dots are the individual seeds.</p>
      <div class="grid three">
        <BarChart title="Training time, 20 epochs" unit="s" items={items('train_seconds')} format={(v) => v.toFixed(2)} />
        <BarChart title="Peak memory" unit="MB" items={items('peak_rss_mb')} format={(v) => v.toFixed(0)} />
        <BarChart title="Installed size" unit="MB" logY items={fp} format={(v) => v.toFixed(v < 100 ? 1 : 0)} />
        <BarChart title="One prediction, p50" unit="µs" logY items={items('infer_single_us_p50')} format={(v) => v.toFixed(1)} />
        <BarChart title="One prediction, p99" unit="µs" logY items={items('infer_single_us_p99')} format={(v) => v.toFixed(1)} />
        <BarChart title="Batch of 4 096 rows" unit="rows/s" items={items('infer_batch_rows_per_s')} format={(v) => fmt.n(v)} />
      </div>
    </section>

    <section class="panel">
      <h3>How to read this</h3>
      <ul style="margin:6px 0 0;padding-left:20px">
        {#each M.notes as n}<li>{n}</li>{/each}
      </ul>
    </section>
  </div>
{/if}

<style>
  .three { grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); margin-top: 8px; }
  .seg { display: inline-flex; border: 1px solid var(--line); border-radius: 8px; overflow: hidden; }
  .seg button { padding: 6px 14px; background: var(--panel-2); border: none; }
  .seg button.on { background: var(--accent); color: #fff; font-weight: 600; }
</style>
