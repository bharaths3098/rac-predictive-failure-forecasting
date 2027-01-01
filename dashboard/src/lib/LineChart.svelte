<script>
  // Line chart built on d3 (scales, axes, line generator, bisector, formats).
  // series: [{name, color, y: number[], x?: number[]}]
  import { scaleLinear, scaleLog } from 'd3-scale';
  import { line } from 'd3-shape';
  import { axisBottom, axisLeft } from 'd3-axis';
  import { select, pointer } from 'd3-selection';
  import { bisector, extent } from 'd3-array';

  let {
    series = [],
    height = 230,
    logY = false,
    yLabel = '',
    xLabel = '',
    yFormat = (v) => String(+v.toFixed(2)),
    markers = [], // [{x, label}]
    bands = [], // [{x0, x1}] shaded x ranges
    threshold = null, // {y, label}
    yMin = null,
    yMax = null,
  } = $props();

  let width = $state(640);
  let hover = $state(null); // x value under the pointer
  let gx = $state();
  let gy = $state();
  const m = { l: 54, r: 14, t: 12, b: 36 };

  const ok = (v) => v != null && Number.isFinite(v) && (!logY || v > 0);
  const xsOf = (s) => s.x ?? s.y.map((_, i) => i);
  const allY = $derived(series.flatMap((s) => s.y.filter(ok)));
  const [x0, x1] = $derived(extent(series.flatMap(xsOf)));
  const xDomain = $derived([x0 ?? 0, x1 != null && x1 > (x0 ?? 0) ? x1 : (x0 ?? 0) + 1]);
  const lo = $derived(yMin ?? (logY ? Math.min(...allY, 1) : Math.min(0, ...allY)));
  const hi = $derived(yMax ?? (allY.length ? Math.max(...allY) * (logY ? 1.3 : 1.08) : 1));
  const x = $derived(scaleLinear().domain(xDomain).range([m.l, width - m.r]));
  const y = $derived(
    (logY ? scaleLog().domain([Math.max(lo, 1e-3), Math.max(hi, lo * 1.01)]) : scaleLinear().domain([lo, hi]))
      .range([height - m.b, m.t])
      .clamp(true),
  );
  const gen = $derived(
    line()
      .defined((d) => ok(d[1]))
      .x((d) => x(d[0]))
      .y((d) => y(d[1])),
  );
  const paths = $derived(series.map((s) => gen(xsOf(s).map((xv, i) => [xv, s.y[i]]))));

  // clean log-axis ticks: only 1, 2 and 5 times a power of ten, thinned to at most five
  function logTicks(lo, hi) {
    const out = [];
    for (let e = Math.floor(Math.log10(lo)); e <= Math.ceil(Math.log10(hi)); e++) for (const k of [1, 2, 5]) { const v = k * 10 ** e; if (v >= lo * 0.999 && v <= hi * 1.001) out.push(v); }
    if (out.length <= 5) return out;
    const dec = out.filter((v) => Math.abs(Math.log10(v) - Math.round(Math.log10(v))) < 1e-9);
    return dec.length >= 2 ? dec : out.filter((_, i) => i % Math.ceil(out.length / 5) === 0);
  }

  $effect(() => {
    if (!gx || !gy) return;
    select(gx).call(axisBottom(x).ticks(Math.max(2, Math.floor(width / 90))).tickSizeOuter(0));
    select(gy)
      .call(axisLeft(y).ticks(5).tickValues(logY ? logTicks(y.domain()[0], y.domain()[1]) : null).tickFormat((v) => yFormat(+v)).tickSize(-(width - m.l - m.r)).tickSizeOuter(0))
      .call((g) => g.select('.domain').remove())
      .call((g) => g.selectAll('.tick line').attr('stroke', 'var(--line)'));
  });

  function onMove(e) {
    const [px] = pointer(e);
    const v = x.invert(px);
    const first = xsOf(series[0] ?? { y: [] });
    if (!first.length) return;
    const b = bisector((d) => d).center;
    hover = first[Math.max(0, Math.min(first.length - 1, b(first, v)))];
  }
  const at = (s) => (hover == null ? -1 : xsOf(s).indexOf(hover));
</script>

<div bind:clientWidth={width} style="width:100%;min-width:0">
  <svg {width} {height} role="img" aria-label={yLabel || 'line chart'} onpointermove={onMove} onpointerleave={() => (hover = null)}>
    {#each bands as b}
      <rect x={x(b.x0)} y={m.t} width={Math.max(x(b.x1) - x(b.x0), 1)} height={height - m.t - m.b} fill="var(--accent)" opacity="0.1" />
    {/each}
    <g bind:this={gy} transform={`translate(${m.l},0)`} class="ax"></g>
    <g bind:this={gx} transform={`translate(0,${height - m.b})`} class="ax"></g>
    {#if threshold}
      <line x1={m.l} x2={width - m.r} y1={y(threshold.y)} y2={y(threshold.y)} stroke="var(--warn)" stroke-dasharray="5 4" />
      <text x={width - m.r - 4} y={y(threshold.y) - 4} text-anchor="end" font-size="11" fill="var(--warn)">{threshold.label}</text>
    {/if}
    {#each markers as mk}
      <line x1={x(mk.x)} x2={x(mk.x)} y1={m.t} y2={height - m.b} stroke="var(--crit)" stroke-dasharray="4 3" />
      <text x={x(mk.x) + 4} y={m.t + 11} font-size="11" fill="var(--crit)">{mk.label}</text>
    {/each}
    {#each series as s, i}
      <path d={paths[i]} fill="none" stroke={s.color} stroke-width="1.8" stroke-linejoin="round" />
    {/each}
    {#if hover != null}
      <line x1={x(hover)} x2={x(hover)} y1={m.t} y2={height - m.b} stroke="var(--muted)" stroke-dasharray="2 3" />
      {#each series as s}
        {#if at(s) >= 0 && ok(s.y[at(s)])}
          <circle cx={x(hover)} cy={y(s.y[at(s)])} r="3.5" fill={s.color} />
        {/if}
      {/each}
    {/if}
    <text x={m.l} y={height - 3} font-size="11" fill="var(--muted)">{xLabel}</text>
    <text x={12} y={m.t + 4} font-size="11" fill="var(--muted)" transform={`rotate(-90 12 ${m.t + 4})`} text-anchor="end">{yLabel}</text>
  </svg>
  <div style="display:flex;gap:16px;flex-wrap:wrap;font-size:12px;margin-top:2px;min-height:18px">
    {#each series as s}
      <span style="display:inline-flex;align-items:center;gap:6px">
        <i style={`width:14px;height:3px;border-radius:2px;background:${s.color};display:inline-block`}></i>
        {s.name}
        {#if at(s) >= 0 && ok(s.y[at(s)])}<b class="mono">{yFormat(s.y[at(s)])}</b>{/if}
      </span>
    {/each}
  </div>
</div>

<style>
  .ax :global(text) { fill: var(--muted); font-size: 11px; }
  .ax :global(path.domain) { stroke: var(--line); }
  .ax :global(.tick line) { stroke: var(--line); }
</style>
