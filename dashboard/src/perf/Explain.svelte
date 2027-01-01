<script>
  // Plain-language caption under a chart: what is on screen right now, and how to read it.
  let { now = '', plain = '', how = '', why = '' } = $props();
</script>

<div class="explain">
  {#if now}<p><span class="tag now">Right now</span>{@html now}</p>{/if}
  {#if plain}<p class="plain"><span class="tag pl">In plain words</span>{@html plain}</p>{/if}
  {#if how}<p><span class="tag how">How to read it</span>{@html how}</p>{/if}
  {#if why}<p><span class="tag why">Why it matters</span>{@html why}</p>{/if}
</div>

<style>
  .explain { border-top: 1px solid var(--line); margin-top: 12px; padding-top: 10px; display: grid; gap: 6px; font-size: 13px; line-height: 1.5; }
  p { margin: 0; color: var(--text); }
  .tag { display: inline-block; font-size: 10.5px; font-weight: 700; letter-spacing: .06em; text-transform: uppercase; padding: 1px 7px; margin-right: 8px; border-radius: 4px; vertical-align: 1px; }
  .plain { background: color-mix(in srgb, var(--accent) 7%, transparent); border-radius: 8px; padding: 7px 10px; }
  .pl { background: var(--accent); color: #fff; }
  .explain :global(abbr.term) { text-decoration: underline dotted var(--muted); text-underline-offset: 3px; cursor: help; }
  .now { background: color-mix(in srgb, var(--accent) 16%, transparent); color: var(--accent); }
  .how { background: var(--panel-2); color: var(--muted); }
  .why { background: color-mix(in srgb, var(--ok) 14%, transparent); color: var(--ok); }
</style>
