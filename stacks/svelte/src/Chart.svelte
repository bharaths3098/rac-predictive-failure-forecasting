<script>
  import { lineChart } from '../../shared/geometry';
  let { series, height = 120, yMin = null, yMax = null, threshold = null, fmt = (v) => String(+v.toFixed(2)) } = $props();
  let width = $state(300);
  const g = $derived(lineChart(series, width, height, { yMin: yMin ?? undefined, yMax: yMax ?? undefined, yFormat: fmt, threshold: threshold ?? undefined }));
</script>
<div bind:clientWidth={width}>
  <svg {width} {height}>
    {#each g.yTicks as t}<line class="grid" x1={g.left} x2={g.right} y1={t.y} y2={t.y} stroke="#29313d" /><text x={g.left - 4} y={t.y + 3} text-anchor="end">{t.label}</text>{/each}
    {#each g.xTicks as t}<text x={t.x} y={g.bottom + 14} text-anchor="middle">{t.label}</text>{/each}
    {#if g.thresholdY != null}<line x1={g.left} x2={g.right} y1={g.thresholdY} y2={g.thresholdY} stroke="#e3a008" stroke-dasharray="4 3" />{/if}
    {#each series as s, i}<path d={g.paths[i]} fill="none" stroke={s.color} stroke-width="1.6" />{/each}
  </svg>
</div>
