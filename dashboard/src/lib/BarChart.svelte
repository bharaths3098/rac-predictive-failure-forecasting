<script>
  // Bars with 95% CI whiskers and one dot per replicate, built on d3 scales and axes.
  // items: [{label, color, value, lo, hi, points: number[]}]
  import { scaleBand, scaleLinear, scaleLog } from 'd3-scale';
  import { axisLeft } from 'd3-axis';
  import { select } from 'd3-selection';

  let { items = [], height = 220, logY = false, format = (v) => String(+v.toFixed(2)), title = '', unit = '' } = $props();
  let width = $state(300);
  let gy = $state();
  const m = { l: 46, r: 8, t: 24, b: 46 };

  const short = (v) => (v >= 1e6 ? `${+(v / 1e6).toFixed(1)}M` : v >= 1000 ? `${+(v / 1000).toFixed(1)}k` : String(+Number(v).toFixed(2)));
  const ok = (v) => v != null && Number.isFinite(v) && (!logY || v > 0);
  const vals = $derived(items.flatMap((i) => [i.value, i.hi, ...(i.points ?? [])]).filter(ok));
  const top = $derived(vals.length ? Math.max(...vals) * (logY ? 1.6 : 1.15) : 1);
  const bottom = $derived(logY ? Math.max(Math.min(...vals, top) / 2, 1e-3) : 0);
  const y = $derived((logY ? scaleLog().domain([bottom, top]) : scaleLinear().domain([0, top])).range([height - m.b, m.t]).clamp(true));
  const x = $derived(scaleBand().domain(items.map((_, i) => i)).range([m.l, width - m.r]).paddingInner(0.25).paddingOuter(0.1));
  const bw = $derived(Math.min(x.bandwidth(), 56));
  const cx = (i) => (x(i) ?? 0) + x.bandwidth() / 2;

  // a few clean ticks: on a log axis only 1, 2 and 5 times a power of ten, at most four of them
  function logTicks(lo, hi) {
    const out = [];
    for (let e = Math.floor(Math.log10(lo)); e <= Math.ceil(Math.log10(hi)); e++) for (const k of [1, 2, 5]) { const v = k * 10 ** e; if (v >= lo * 0.999 && v <= hi * 1.001) out.push(v); }
    if (out.length <= 4) return out;
    const dec = out.filter((v) => Math.abs(Math.log10(v) - Math.round(Math.log10(v))) < 1e-9);
    return dec.length >= 2 ? dec : out.filter((_, i) => i % Math.ceil(out.length / 4) === 0);
  }
  $effect(() => {
    if (!gy) return;
    const ax = axisLeft(y).tickFormat(short).tickSizeOuter(0).tickSize(-(width - m.l - m.r));
    select(gy).call(logY ? ax.tickValues(logTicks(bottom, top)) : ax.ticks(4)).call((g) => g.select('.domain').remove());
  });
  // x labels: split "Rust+Svelte" over two lines; rotate when even that does not fit the band
  const lines = (l) => (l.includes('+') ? l.split('+') : [l]);
  const bandPx = $derived((width - m.l - m.r) / (items.length || 1));
  const rotate = $derived(Math.max(...items.map((i) => Math.max(...lines(i.label).map((t) => t.length)))) * 6.3 > bandPx);
  // deterministic horizontal jitter so that replicate dots do not overlap
  const jit = (k, n) => (n <= 1 ? 0 : ((k / (n - 1)) - 0.5) * Math.min(bw * 0.7, 28));
</script>

<div bind:clientWidth={width} style="width:100%;min-width:0">
  <div style="font-weight:600;font-size:13px">{title} <span class="muted" style="font-weight:400">{unit}</span></div>
  <svg {width} {height} role="img" aria-label={title}>
    <g bind:this={gy} transform={`translate(${m.l},0)`} class="ax"></g>
    {#each items as it, i}
      {#if ok(it.value)}
        <rect x={cx(i) - bw / 2} y={y(it.value)} width={bw} height={Math.max(height - m.b - y(it.value), 1)} rx="3" fill={it.color} opacity="0.88" />
        {#if ok(it.lo) && ok(it.hi)}
          <line x1={cx(i)} x2={cx(i)} y1={y(it.lo)} y2={y(it.hi)} stroke="var(--text)" stroke-width="1.4" />
          <line x1={cx(i) - 5} x2={cx(i) + 5} y1={y(it.lo)} y2={y(it.lo)} stroke="var(--text)" stroke-width="1.4" />
          <line x1={cx(i) - 5} x2={cx(i) + 5} y1={y(it.hi)} y2={y(it.hi)} stroke="var(--text)" stroke-width="1.4" />
        {/if}
        {#each (it.points ?? []).filter(ok) as p, k (k)}
          <circle cx={cx(i) + jit(k, it.points.length)} cy={y(p)} r="2.3" fill="var(--text)" opacity="0.7" />
        {/each}
        <text x={cx(i)} y={y(ok(it.hi) ? it.hi : it.value) - 6} text-anchor="middle" font-size="11" font-weight="600" fill="var(--text)">{format(it.value)}</text>
      {/if}
      {#if rotate}
        <text transform={`translate(${cx(i) + 4},${height - m.b + 14}) rotate(-35)`} text-anchor="end" font-size="11" fill="var(--muted)">{it.label.replace('+', ' + ')}</text>
      {:else}
        {#each lines(it.label) as ln, k}
          <text x={cx(i)} y={height - m.b + 15 + k * 13} text-anchor="middle" font-size="11" fill="var(--muted)">{ln}</text>
        {/each}
      {/if}
    {/each}
  </svg>
</div>

<style>
  .ax :global(text) { fill: var(--muted); font-size: 10px; }
  .ax :global(.tick line) { stroke: var(--line); }
</style>
