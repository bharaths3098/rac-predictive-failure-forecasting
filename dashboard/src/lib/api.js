// Thin helpers around the service API. The dashboard talks to the Rust service
// (same origin in production, proxied by Vite in development).
export const BASE = new URLSearchParams(location.search).get('api') || '';

export async function getJSON(path, timeout = 2500) {
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), timeout);
  try {
    const r = await fetch(BASE + path, { signal: ctl.signal });
    if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`);
    return await r.json();
  } finally {
    clearTimeout(t);
  }
}

export const fmt = {
  n(x, d = 0) {
    if (x == null || Number.isNaN(x)) return '–';
    return Number(x).toLocaleString(undefined, { maximumFractionDigits: d, minimumFractionDigits: d });
  },
  ms(x) {
    if (x == null || Number.isNaN(x)) return '–';
    if (x >= 1000) return (x / 1000).toFixed(2) + ' s';
    if (x >= 100) return x.toFixed(0) + ' ms';
    if (x >= 10) return x.toFixed(1) + ' ms';
    return x.toFixed(2) + ' ms';
  },
  pct(x, d = 1) {
    return x == null ? '–' : (100 * x).toFixed(d) + '%';
  },
  ratio(x) {
    if (x == null || !Number.isFinite(x)) return '–';
    return x >= 10 ? x.toFixed(0) + '×' : x.toFixed(1) + '×';
  },
};

export const SERVICE = {
  rust: { label: 'Rust · Actix', short: 'Rust', color: 'var(--c-rust)' },
  python: { label: 'Python · aiohttp + XGBoost', short: 'Python', color: 'var(--c-python)' },
  java: { label: 'Java · Vert.x', short: 'Java', color: 'var(--c-java)' },
};
export const SERVICES = ['rust', 'python', 'java'];

/** Pick one summary row out of dashboard_data.summary. */
export function pick(data, stage, vcpus, metric, service) {
  return data?.summary?.find(
    (r) => r.stage === stage && r.vcpus === vcpus && r.metric === metric && r.service === service,
  );
}

export function compare(data, stage, vcpus, metric, other) {
  return data?.comparisons?.find(
    (r) => r.stage === stage && r.vcpus === vcpus && r.metric === metric && r.other === other,
  );
}
