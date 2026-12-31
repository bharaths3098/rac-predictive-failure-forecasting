<script>
  import { line } from 'd3-shape';
  import { scaleLinear } from 'd3-scale';
  let { values = [], color = 'var(--accent)', width = 120, height = 28, max = null, min = 0 } = $props();
  const hi = $derived(max ?? Math.max(...values, 1e-9));
  const d = $derived(
    line()
      .x((_, i) => scaleLinear().domain([0, Math.max(values.length - 1, 1)]).range([1, width - 1])(i))
      .y((v) => scaleLinear().domain([min, hi]).range([height - 2, 2])(v))(values),
  );
</script>

<svg {width} {height} aria-hidden="true"><path {d} fill="none" stroke={color} stroke-width="1.6" stroke-linejoin="round" /></svg>
