// Framework-neutral chart geometry (d3 scales and line generator). Every frontend renders the returned
// paths and ticks with its own templating, so the charting maths is identical across Svelte, React and Angular.
import { scaleLinear } from 'd3-scale';
import { line } from 'd3-shape';
import { extent } from 'd3-array';

export interface Series { name: string; color: string; y: number[]; x?: number[] }
export interface ChartGeom {
  width: number; height: number; left: number; right: number; top: number; bottom: number;
  paths: string[]; xTicks: { x: number; label: string }[]; yTicks: { y: number; label: string }[]; thresholdY: number | null;
}

export function lineChart(series: Series[], width: number, height: number, o: { yMin?: number; yMax?: number; yFormat?: (v: number) => string; threshold?: number } = {}): ChartGeom {
  const m = { l: 40, r: 10, t: 8, b: 22 };
  const xs = (s: Series) => s.x ?? s.y.map((_, i) => i);
  const [x0, x1] = extent(series.flatMap(xs)) as [number, number];
  const ys = series.flatMap((s) => s.y).filter((v) => Number.isFinite(v));
  const lo = o.yMin ?? Math.min(0, ...ys);
  const hi = o.yMax ?? (ys.length ? Math.max(...ys) * 1.08 : 1);
  const sx = scaleLinear().domain([x0 ?? 0, x1 != null && x1 > (x0 ?? 0) ? x1 : (x0 ?? 0) + 1]).range([m.l, width - m.r]);
  const sy = scaleLinear().domain([lo, hi || 1]).range([height - m.b, m.t]);
  const gen = line<[number, number]>().x((d) => sx(d[0])).y((d) => sy(d[1])).defined((d) => Number.isFinite(d[1]));
  const fmt = o.yFormat ?? ((v: number) => String(+v.toFixed(2)));
  return {
    width, height, left: m.l, right: width - m.r, top: m.t, bottom: height - m.b,
    paths: series.map((s) => gen(xs(s).map((x, i) => [x, s.y[i]] as [number, number])) ?? ''),
    xTicks: sx.ticks(5).map((v) => ({ x: sx(v), label: String(Math.round(v)) })),
    yTicks: sy.ticks(4).map((v) => ({ y: sy(v), label: fmt(v) })),
    thresholdY: o.threshold != null ? sy(o.threshold) : null,
  };
}
