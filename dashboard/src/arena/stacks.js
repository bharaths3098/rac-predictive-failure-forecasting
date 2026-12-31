// The five full stacks compared in the Stack Arena (backend + frontend), and what each metric means.
export const STACKS = [
  { id: 'rust-svelte', label: 'Rust + Svelte', backend: 'Rust (Actix)', frontend: 'Svelte 5', port: 9101, color: '#d9480f' },
  { id: 'python-react', label: 'Python + React', backend: 'Python (aiohttp)', frontend: 'React 19', port: 9102, color: '#2563eb' },
  { id: 'python-angular', label: 'Python + Angular', backend: 'Python (aiohttp)', frontend: 'Angular 22', port: 9103, color: '#7c3aed' },
  { id: 'java-react', label: 'Java + React', backend: 'Java (Vert.x)', frontend: 'React 19', port: 9104, color: '#15803d' },
  { id: 'java-angular', label: 'Java + Angular', backend: 'Java (Vert.x)', frontend: 'Angular 22', port: 9105, color: '#b45309' },
];

export const METRICS = [
  { key: 'handler_p50', label: 'Backend handler p50', unit: 'ms', side: 'backend', lower: true,
    what: 'Median time the service spends on one telemetry message: parse, window, features, two model inferences, response.',
    why: 'This is the cost of the "brain". It decides how many assets one server can follow and how fast an alert can be raised.' },
  { key: 'handler_p99', label: 'Backend handler p99', unit: 'ms', side: 'backend', lower: true,
    what: 'The time that 99 % of messages stay under: the slow tail.', why: 'Tail latency is what delays a critical alert. Garbage collection, queueing and GIL contention show up here.' },
  { key: 'cpu', label: 'Backend CPU', unit: 'cores', side: 'backend', lower: true,
    what: 'CPU cores the backend process used over the last seconds.', why: 'CPU is the main running cost of a cloud service: less CPU means a smaller or fewer machines.' },
  { key: 'rss', label: 'Backend memory', unit: 'MB', side: 'backend', lower: true,
    what: 'Resident memory of the backend process.', why: 'Memory sets the size of the container or VM and how many tenants share one machine.' },
  { key: 'e2e', label: 'Telemetry → screen', unit: 'ms', side: 'frontend', lower: true,
    what: 'Median time from a sample reaching the service until the dashboard\'s content has been updated in the page (framework flush done). It includes the 100 ms batching of the push stream, which is the same for every stack.', why: 'This is what an operator experiences: how stale the screen is. It includes the backend, the push stream and the framework.' },
  { key: 'render', label: 'Frontend render', unit: 'ms', side: 'frontend', lower: true,
    what: 'Scripting time the framework needs to apply one batch of updates and flush its DOM changes.', why: 'The part of the delay that depends on the front-end framework (Svelte compiles updates; React diffs a virtual tree; Angular runs change detection).' },
  { key: 'heap', label: 'Page JS heap', unit: 'MB', side: 'frontend', lower: true,
    what: 'JavaScript heap in use in the page (Chromium-based browsers only).', why: 'Memory the operator\'s browser must spend to keep the dashboard open all day.' },
  { key: 'fps', label: 'Frames per second', unit: 'fps', side: 'frontend', lower: false,
    what: 'Animation frames the page managed per second.', why: 'A busy framework steals frames from the browser and makes the page feel sluggish.' },
  { key: 'long', label: 'Long tasks', unit: '/s', side: 'frontend', lower: true,
    what: 'Main-thread tasks longer than 50 ms per second (Chromium only).', why: 'Long tasks freeze clicks and scrolling.' },
];
