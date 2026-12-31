import { useEffect, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { LiveStore, rank, SHOW } from '../../shared/live';
import { MetricsReporter } from '../../shared/metrics';
import Chart from './Chart.jsx';

const color = (a) => (a === 'critical' ? 'var(--crit)' : a === 'warn' ? 'var(--warn)' : 'var(--ok)');

function Card({ p, selected, onPick }) {
  return (
    <button className={'card' + (selected ? ' sel' : '')} style={{ '--c': color(p.alert) }} onClick={() => onPick(p.asset)}>
      <div className="row"><b>{p.asset}</b><span className="pill">{p.alert === 'none' ? 'healthy' : p.alert}</span></div>
      <div className="bar"><i style={{ width: `${Math.min(100, p.risk * 100)}%` }} /></div>
      <div className="row mono"><span>risk {(p.risk * 100).toFixed(1)}%</span><span className="muted">RUL {p.rul.toFixed(0)}</span></div>
    </button>
  );
}

export default function App() {
  const [fleet, setFleet] = useState([]);
  const [slow, setSlow] = useState({ stats: [], history: [], alerts: [], model: null });
  const [selected, setSelected] = useState(null);
  const storeRef = useRef(null);

  useEffect(() => {
    const store = new LiveStore();
    const rep = new MetricsReporter('react');
    storeRef.current = store;
    store.onBatch = (updates) => {
      rep.beginBatch();
      flushSync(() => setFleet(rank(store.fleet))); // apply the DOM update synchronously so that render time is measurable
      rep.endBatch(updates);
    };
    store.onSlow = () => setSlow({ stats: store.stats, history: store.history, alerts: store.alerts, model: store.model });
    store.start();
    return () => store.stop();
  }, []);

  const pick = (id) => { setSelected(id); storeRef.current.select(id); };
  const { stats, history, alerts, model } = slow;
  const nCrit = fleet.filter((p) => p.alert === 'critical').length;
  const nWarn = fleet.filter((p) => p.alert === 'warn').length;
  const mean = fleet.length ? fleet.reduce((s, p) => s + p.risk, 0) / fleet.length : 0;
  const last = stats.length ? stats[stats.length - 1] : null;

  return (
    <div className="wrap">
      <div className="head"><h1>Live fleet <span className="muted">· React frontend · {model?.runtime ?? '…'} backend</span></h1><span className="muted">{model?.dataset ?? (model?.synthetic ? 'synthetic fleet' : '')}</span></div>
      <div className="tiles">
        <div className="panel tile"><div className="l">Assets</div><div className="v">{fleet.length}</div></div>
        <div className="panel tile"><div className="l">Critical</div><div className="v" style={nCrit ? { color: 'var(--crit)' } : undefined}>{nCrit}</div></div>
        <div className="panel tile"><div className="l">Warning</div><div className="v" style={nWarn ? { color: 'var(--warn)' } : undefined}>{nWarn}</div></div>
        <div className="panel tile"><div className="l">Mean risk</div><div className="v">{(mean * 100).toFixed(1)}%</div></div>
        <div className="panel tile"><div className="l">Ingest</div><div className="v">{last ? Math.round(last.rps) : '–'}/s</div></div>
        <div className="panel tile"><div className="l">Service p99</div><div className="v">{last ? (last.p99_us / 1000).toFixed(2) : '–'} ms</div></div>
        <div className="panel tile"><div className="l">Backend RSS</div><div className="v">{last ? last.rss_mb.toFixed(0) : '–'} MB</div></div>
      </div>
      <div className="cols">
        <div className="panel">
          <div className="cards">{fleet.slice(0, SHOW).map((p) => <Card key={p.asset} p={p} selected={selected === p.asset} onPick={pick} />)}</div>
        </div>
        <div style={{ display: 'grid', gap: 12 }}>
          <div className="panel"><b>{selected ?? 'Select an asset'}</b>
            {selected && history.length > 1 && (<>
              <Chart series={[{ name: 'risk', color: '#f85149', y: history.map((h) => h.risk), x: history.map((h) => h.cycle) }]} yMin={0} yMax={1} threshold={model?.warn_threshold} />
              <Chart series={[{ name: 'rul', color: '#58a6ff', y: history.map((h) => h.rul), x: history.map((h) => h.cycle) }]} yMin={0} />
            </>)}
          </div>
          <div className="panel"><b>Throughput</b><Chart series={[{ name: 'rps', color: '#ff7a3d', y: stats.map((s) => s.rps) }]} yMin={0} height={90} /></div>
          <div className="panel"><b>Alerts</b><div className="feed">{alerts.map((a, i) => <div className="r" key={i}><span className="muted mono">{a.at}</span><b>{a.asset}</b><span>{a.type === 'clear' ? 'normal' : a.level} · {(a.risk * 100).toFixed(0)}%</span></div>)}</div></div>
        </div>
      </div>
    </div>
  );
}
