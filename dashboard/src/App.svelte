<script>
  import Live from './tabs/Live.svelte';
  import Perf from './perf/Perf.svelte';
  import Benchmarks from './tabs/Benchmarks.svelte';
  import Models from './tabs/Models.svelte';
  import Architecture from './tabs/Architecture.svelte';
  import Arena from './arena/Arena.svelte';
  import StackResults from './arena/StackResults.svelte';
  import MlCompare from './arena/MlCompare.svelte';

  const tabs = [
    ['perf', 'Live performance'],
    ['live', 'Live fleet'],
    ['arena', 'Stack Arena'],
    ['stacks', 'Stack results'],
    ['ml', 'ML frameworks'],
    ['bench', 'Service benchmarks'],
    ['models', 'Models'],
    ['arch', 'System & evidence'],
  ];
  let tab = $state(location.hash.slice(1) || 'perf');
  let data = $state(null);
  let theme = $state(localStorage.getItem('rac-theme') || '');

  $effect(() => {
    fetch('data/dashboard_data.json').then((r) => (r.ok ? r.json() : null)).then((d) => (data = d)).catch(() => {});
  });
  $effect(() => {
    if (location.hash.slice(1) !== tab) location.hash = tab;
  });
  $effect(() => {
    // deep links such as #models or #bench (useful when presenting) switch tabs without a reload
    const onHash = () => {
      const h = location.hash.slice(1);
      if (['perf', 'live', 'arena', 'stacks', 'ml', 'bench', 'models', 'arch'].includes(h)) tab = h;
    };
    addEventListener('hashchange', onHash);
    return () => removeEventListener('hashchange', onHash);
  });
  $effect(() => {
    if (theme) document.documentElement.dataset.theme = theme;
    else delete document.documentElement.dataset.theme;
    try { localStorage.setItem('rac-theme', theme); } catch {}
  });
</script>

<header>
  <div class="brand">
    <svg width="30" height="30" viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="7" fill="var(--accent)" /><path d="M6 20 L12 12 L17 18 L26 8" stroke="#fff" stroke-width="3" fill="none" stroke-linecap="round" stroke-linejoin="round" /></svg>
    <div>
      <div style="font-weight:700;line-height:1.1">Predictive Failure Forecasting</div>
      <div class="muted" style="font-size:12px">Rust + Svelte platform · PhD research prototype · Alliance University</div>
    </div>
  </div>
  <nav>
    {#each tabs as [id, label]}
      <button class:on={tab === id} onclick={() => (tab = id)}>{label}</button>
    {/each}
  </nav>
  <button class="theme" title="Toggle theme" onclick={() => (theme = theme === 'dark' ? 'light' : 'dark')}>◐</button>
</header>

<main>
  {#if tab === 'perf'}<Perf {data} />
  {:else if tab === 'live'}<Live />
  {:else if tab === 'arena'}<Arena {data} />
  {:else if tab === 'stacks'}<StackResults {data} />
  {:else if tab === 'ml'}<MlCompare {data} />
  {:else if tab === 'bench'}<Benchmarks {data} />
  {:else if tab === 'models'}<Models {data} />
  {:else}<Architecture {data} />{/if}
</main>

<footer class="muted">
  Results are from a synthetic fleet unless stated otherwise · Bharath S · Supervisor: Dr. A. Sai Charan
</footer>

<style>
  header { display: flex; align-items: center; gap: 20px; padding: 12px 24px; background: var(--panel); border-bottom: 1px solid var(--line); position: sticky; top: 0; z-index: 5; flex-wrap: wrap; }
  .brand { display: flex; align-items: center; gap: 12px; margin-right: auto; }
  nav { display: flex; gap: 4px; flex-wrap: wrap; }
  nav button { background: none; border: none; padding: 7px 14px; border-radius: 8px; color: var(--muted); font-weight: 550; }
  nav button.on { background: var(--panel-2); color: var(--text); box-shadow: inset 0 -2px 0 var(--accent); }
  .theme { background: var(--panel-2); border: 1px solid var(--line); border-radius: 8px; width: 34px; height: 34px; }
  main { max-width: 1320px; margin: 0 auto; padding: 20px 24px 40px; }
  footer { text-align: center; padding: 16px; font-size: 12px; border-top: 1px solid var(--line); }
  @media (max-width: 640px) { header, main { padding-left: 14px; padding-right: 14px; } }
</style>
