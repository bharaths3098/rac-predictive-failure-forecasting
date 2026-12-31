import { useEffect, useMemo, useRef, useState } from 'react';
import { lineChart } from '../../shared/geometry';

export default function Chart({ series, height = 120, yMin, yMax, threshold, fmt }) {
  const ref = useRef(null);
  const [width, setWidth] = useState(300);
  useEffect(() => {
    const ro = new ResizeObserver(([e]) => setWidth(Math.round(e.contentRect.width)));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  const g = useMemo(() => lineChart(series, width, height, { yMin, yMax, yFormat: fmt, threshold }), [series, width, height, yMin, yMax, threshold, fmt]);
  return (
    <div ref={ref}>
      <svg width={width} height={height}>
        {g.yTicks.map((t, i) => (
          <g key={i}><line className="grid" x1={g.left} x2={g.right} y1={t.y} y2={t.y} stroke="#29313d" /><text x={g.left - 4} y={t.y + 3} textAnchor="end">{t.label}</text></g>
        ))}
        {g.xTicks.map((t, i) => <text key={i} x={t.x} y={g.bottom + 14} textAnchor="middle">{t.label}</text>)}
        {g.thresholdY != null && <line x1={g.left} x2={g.right} y1={g.thresholdY} y2={g.thresholdY} stroke="#e3a008" strokeDasharray="4 3" />}
        {series.map((s, i) => <path key={i} d={g.paths[i]} fill="none" stroke={s.color} strokeWidth="1.6" />)}
      </svg>
    </div>
  );
}
