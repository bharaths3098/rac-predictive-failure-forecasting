<script>
  let { label, value, sub = '', tone = '' } = $props();
</script>

<div class="panel tile">
  <div class="muted" style="font-size:12px;text-transform:uppercase;letter-spacing:.05em">{label}</div>
  <div class="v mono" style={tone ? `color:var(--${tone})` : ''}>{value}</div>
  {#if sub}<div class="muted" style="font-size:12px">{sub}</div>{/if}
</div>

<style>
  .tile { padding: 14px 16px; min-width: 0; }
  .v { font-size: 26px; font-weight: 650; line-height: 1.2; margin-top: 2px; }
</style>
