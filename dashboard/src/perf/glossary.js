// Plain-language definitions for every technical term on the Live performance tab.
// One running picture is used throughout: the service is a café kitchen and each telemetry message is an order.

export const GLOSSARY = [
  ['Message (msg)', 'One reading sent by a machine, for example its temperature and vibration at one moment. In the café picture, one order.', 'msg'],
  ['Offered load', 'How many messages per second are being sent to the service. The number of orders walking in.', 'offered'],
  ['Throughput', 'How many messages per second the service actually finishes. Orders served per second. If it is lower than the offered load, a queue is forming.', 'throughput'],
  ['Capacity', 'The most messages per second a service can finish before it falls behind. How many orders the kitchen can handle at full speed.', 'capacity'],
  ['Latency', 'How long one message waits for its answer, in milliseconds (1 ms = one thousandth of a second). A customer’s wait for their order.', 'latency'],
  ['p50 and p99', 'p50 is the typical wait: half of all requests are faster. p99 is the wait of the unluckiest 1 customer in 100, the slow tail. A kitchen can look fine on average and still keep a few customers waiting a long time.', 'p99'],
  ['Log scale', 'An axis where each gridline is ten times the one below it (1, 10, 100 ms) instead of adding a fixed step. It lets a tiny number and a huge number share one chart.', 'log'],
  ['CPU core / vCPU', 'A core is one worker inside the processor, a cook. The vCPU budget (1 or 4) is how many cooks each service is allowed to use, the same for all three so the comparison is fair.', 'cpu'],
  ['Memory (RSS)', 'How much of the computer’s memory the service is holding. The counter space the kitchen takes up. Smaller means more services fit on one machine.', 'memory'],
  ['Headroom', 'The spare room left before a service hits its capacity. Offered load divided by capacity: 25 % means a quarter busy, 100 % means it cannot take any more.', 'headroom'],
  ['Burst', 'Sudden traffic that is several times the normal rate for a short time. The lunch rush.', 'burst'],
  ['Fault injection', 'Deliberately sending bad data and killing the service to see how it recovers. A power cut in the kitchen.', 'fault'],
  ['Failure risk', 'The model’s estimate, as a percentage, that a machine will fail within its next 30 operating cycles. Amber means warning, red means critical.', 'risk'],
  ['RUL', 'Remaining useful life: the number of operating cycles a machine is predicted to have left before it fails.', 'RUL'],
  ['AUROC', 'How well a model ranks machines that will fail above machines that will not. 1.0 is a perfect ranking, 0.5 is a coin toss.', 'AUROC'],
  ['Recall', 'Of all the machines that really failed, the share the model warned about. It is the “did we miss any?” score.', 'recall'],
  ['Precision', 'Of all the warnings the model raised, the share that were real failures. It is the “how many false alarms?” score.', 'precision'],
  ['F1', 'One number that balances recall and precision, so it drops if the model misses failures or cries wolf.', 'F1'],
  ['Brier score', 'How honest the model’s percentages are. If it says 80 % a hundred times, about 80 of them should fail. Lower is better; 0 is perfect.', 'Brier'],
  ['Synthetic vs C-MAPSS', 'Synthetic is a simulated fleet the project generates. C-MAPSS is NASA’s public record of real jet-engine wear, used to check that results hold on real data.', 'C-MAPSS'],
  ['Screen-to-screen latency', 'The time from a reading arriving at the server to the updated value appearing on the dashboard. It includes a fixed 100 ms wait used to batch updates, so small differences between stacks do not matter.', 'e2e'],
  ['Stack', 'The full set of technologies behind one version of the system, for example Rust for the server and Svelte for the screen.', 'stack'],
];

const BY_KEY = Object.fromEntries(GLOSSARY.map(([name, text, key]) => [key, { name, text }]));

/** A hover definition for use inside the HTML captions: dotted underline, plain explanation on hover or long-press. */
export function term(key, label) {
  const g = BY_KEY[key];
  if (!g) return label ?? key;
  return `<abbr class="term" title="${g.text.replace(/"/g, '&quot;')}">${label ?? key}</abbr>`;
}
