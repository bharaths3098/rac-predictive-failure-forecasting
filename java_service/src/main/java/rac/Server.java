package rac;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import io.vertx.core.AbstractVerticle;
import io.vertx.core.Context;
import io.vertx.core.DeploymentOptions;
import io.vertx.core.Promise;
import io.vertx.core.Vertx;
import io.vertx.core.VertxOptions;
import io.vertx.core.buffer.Buffer;
import io.vertx.core.http.HttpMethod;
import io.vertx.core.http.HttpServer;
import io.vertx.core.http.HttpServerOptions;
import io.vertx.core.http.HttpServerRequest;
import io.vertx.core.http.HttpServerResponse;

import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.atomic.LongAdder;

/**
 * Java reference service (Vert.x event loops + Jackson): the "established JVM stack" baseline.
 * Without --demo it does exactly the benchmarked work; with --demo it also serves the dashboard API of stacks/CONTRACT.md.
 */
public final class Server {
    @JsonIgnoreProperties(ignoreUnknown = false)
    public static class Msg {
        public String asset;
        public long cycle;
        public double[] op;
        public double[] s;
    }

    static final ObjectMapper MAPPER = new ObjectMapper();

    record Client(Context ctx, HttpServerResponse resp) { }

    static final class Shared {
        final Pipeline pipe;
        final Model model;
        final boolean demo;
        final Path staticDir;
        final ConcurrentHashMap<String, Pipeline.State> assets = new ConcurrentHashMap<>();
        final LongAdder ok = new LongAdder(), bad = new LongAdder();
        // demo state
        final ConcurrentHashMap<String, Pipeline.Result> fleet = new ConcurrentHashMap<>();
        final ConcurrentHashMap<String, ArrayDeque<double[]>> history = new ConcurrentHashMap<>();
        final ConcurrentLinkedQueue<ObjectNode> pending = new ConcurrentLinkedQueue<>();
        final ConcurrentLinkedQueue<Long> latNanos = new ConcurrentLinkedQueue<>();
        final CopyOnWriteArrayList<Client> streamClients = new CopyOnWriteArrayList<>(), eventClients = new CopyOnWriteArrayList<>();
        final ArrayDeque<ObjectNode> stats = new ArrayDeque<>();
        long ok0, bad0;

        Shared(Pipeline p, Model m, boolean demo, Path staticDir) { pipe = p; model = m; this.demo = demo; this.staticDir = staticDir; }
    }

    static double nowMs() {
        Instant n = Instant.now();
        return n.getEpochSecond() * 1000.0 + n.getNano() / 1e6;
    }

    static double procKb(String key) {
        try {
            for (String l : Files.readAllLines(Path.of("/proc/self/status")))
                if (l.startsWith(key)) return Long.parseLong(l.split("\\s+")[1]) / 1024.0;
        } catch (Exception ignored) { }
        return 0;
    }

    static double cpuSeconds() {
        try {
            String f = Files.readString(Path.of("/proc/self/stat"));
            String[] r = f.substring(f.lastIndexOf(')') + 2).split(" ");
            return (Long.parseLong(r[11]) + Long.parseLong(r[12])) / 100.0;
        } catch (Exception e) { return 0; }
    }

    static String contentType(String name) {
        String n = name.toLowerCase();
        if (n.endsWith(".html")) return "text/html; charset=utf-8";
        if (n.endsWith(".js") || n.endsWith(".mjs")) return "text/javascript; charset=utf-8";
        if (n.endsWith(".css")) return "text/css; charset=utf-8";
        if (n.endsWith(".json")) return "application/json";
        if (n.endsWith(".svg")) return "image/svg+xml";
        if (n.endsWith(".png")) return "image/png";
        if (n.endsWith(".ico")) return "image/x-icon";
        if (n.endsWith(".woff2")) return "font/woff2";
        return "application/octet-stream";
    }

    static final class Ingest extends AbstractVerticle {
        final Shared sh;
        final String host;
        final int port;
        final double[] f64;
        final float[] f32;

        Ingest(Shared sh, String host, int port) {
            this.sh = sh; this.host = host; this.port = port;
            f64 = new double[sh.pipe.nf]; f32 = new float[sh.pipe.nf];
        }

        @Override
        public void start(Promise<Void> done) {
            HttpServerOptions opt = new HttpServerOptions().setHost(host).setPort(port)
                .setTcpNoDelay(true).setAcceptBacklog(2048).setCompressionSupported(false);
            HttpServer srv = vertx.createHttpServer(opt);
            srv.requestHandler(this::route);
            srv.listen().onSuccess(s -> done.complete()).onFailure(done::fail);
        }

        void route(HttpServerRequest req) {
            String p = req.path();
            if (req.method() == HttpMethod.POST && p.equals("/v1/ingest")) {
                req.body().onSuccess(b -> handleIngest(req, b)).onFailure(e -> req.response().setStatusCode(400).end());
            } else if (p.equals("/health")) {
                json(req, "{\"status\":\"ok\",\"assets\":" + sh.assets.size() + ",\"demo\":" + sh.demo + "}");
            } else if (p.equals("/metrics")) {
                cors(req).putHeader("content-type", "text/plain").end(metrics());
            } else if (p.equals("/v1/model")) {
                model(req);
            } else if (sh.demo && p.equals("/v1/fleet")) {
                List<Pipeline.Result> l = new ArrayList<>(sh.fleet.values());
                l.sort(Comparator.comparing(r -> r.asset));
                try { json(req, MAPPER.writeValueAsString(l)); } catch (Exception e) { req.response().setStatusCode(500).end(); }
            } else if (sh.demo && p.startsWith("/v1/assets/") && p.endsWith("/history")) {
                history(req, p.substring("/v1/assets/".length(), p.length() - "/history".length()));
            } else if (sh.demo && p.equals("/v1/stats")) {
                synchronized (sh.stats) {
                    ArrayNode a = MAPPER.createArrayNode();
                    sh.stats.forEach(a::add);
                    json(req, a.toString());
                }
            } else if (sh.demo && p.equals("/v1/stream")) {
                sse(req, sh.streamClients);
            } else if (sh.demo && p.equals("/v1/events")) {
                sse(req, sh.eventClients);
            } else if (req.method() == HttpMethod.POST && p.equals("/v1/reset")) {
                sh.assets.clear(); sh.fleet.clear(); sh.history.clear();
                json(req, "{\"status\":\"reset\"}");
            } else if (sh.staticDir != null && req.method() == HttpMethod.GET) {
                serveStatic(req, p);
            } else {
                req.response().setStatusCode(404).end();
            }
        }

        static HttpServerResponse cors(HttpServerRequest req) {
            return req.response().putHeader("Access-Control-Allow-Origin", "*");
        }

        static void json(HttpServerRequest req, String body) {
            cors(req).putHeader("content-type", "application/json").end(body);
        }

        void model(HttpServerRequest req) {
            ObjectNode n = MAPPER.createObjectNode();
            n.put("runtime", "java").put("window", sh.model.window).put("n_features", sh.pipe.nf)
                .put("warn_threshold", sh.model.warn_threshold).put("critical_threshold", sh.model.critical_threshold).put("rul_cap", sh.model.rul_cap)
                .put("synthetic", sh.model.synthetic == null ? true : sh.model.synthetic);
            if (sh.model.dataset != null) n.put("dataset", sh.model.dataset);
            n.putObject("classifier").put("trees", sh.model.classifier.trees.length);
            n.putObject("rul").put("trees", sh.model.rul.trees.length);
            json(req, n.toString());
        }

        void history(HttpServerRequest req, String id) {
            ArrayDeque<double[]> h = sh.history.get(id);
            if (h == null) { req.response().setStatusCode(404).putHeader("Access-Control-Allow-Origin", "*").end("{\"error\":\"unknown asset\"}"); return; }
            ArrayNode a = MAPPER.createArrayNode();
            synchronized (h) { for (double[] r : h) a.addObject().put("cycle", (long) r[0]).put("risk", r[1]).put("rul", r[2]); }
            json(req, a.toString());
        }

        void sse(HttpServerRequest req, CopyOnWriteArrayList<Client> clients) {
            HttpServerResponse r = req.response().setChunked(true).putHeader("Content-Type", "text/event-stream")
                .putHeader("Cache-Control", "no-cache").putHeader("Access-Control-Allow-Origin", "*");
            Client c = new Client(vertx.getOrCreateContext(), r);
            clients.add(c);
            r.closeHandler(v -> clients.remove(c));
            r.write(": connected\n\n");
        }

        void serveStatic(HttpServerRequest req, String p) {
            String rel = p.equals("/") ? "index.html" : p.substring(1);
            Path f = sh.staticDir.resolve(rel).normalize();
            if (!f.startsWith(sh.staticDir) || !Files.isRegularFile(f)) { req.response().setStatusCode(404).end(); return; }
            vertx.fileSystem().readFile(f.toString()).onSuccess(b -> req.response().putHeader("content-type", contentType(f.getFileName().toString())).end(b))
                .onFailure(e -> req.response().setStatusCode(500).end());
        }

        void handleIngest(HttpServerRequest req, Buffer body) {
            double tIn = sh.demo ? nowMs() : 0;
            long t0 = sh.demo ? System.nanoTime() : 0;
            Msg m;
            try {
                m = MAPPER.readValue(body.getBytes(), Msg.class);
            } catch (Exception e) {
                sh.bad.increment();
                req.response().setStatusCode(400).putHeader("content-type", "application/json").end("{\"error\":\"invalid json\"}");
                return;
            }
            Pipeline.State st = sh.assets.computeIfAbsent(m.asset, k -> sh.pipe.newState());
            Pipeline.Result r;
            synchronized (st) {
                r = sh.pipe.ingest(st, m.asset, m.cycle, m.op, m.s, f64, f32);
            }
            if (r == null) {
                sh.bad.increment();
                req.response().setStatusCode(400).putHeader("content-type", "application/json").end("{\"error\":\"bad shape\"}");
                return;
            }
            sh.ok.increment();
            if (sh.demo) record(r, tIn);
            try {
                req.response().putHeader("content-type", "application/json").end(Buffer.buffer(MAPPER.writeValueAsBytes(r)));
            } catch (Exception e) {
                req.response().setStatusCode(500).end();
            }
            if (sh.demo) sh.latNanos.add(System.nanoTime() - t0);
        }

        void record(Pipeline.Result r, double tIn) {
            sh.fleet.put(r.asset, r);
            if (!sh.streamClients.isEmpty()) {
                ObjectNode u = MAPPER.createObjectNode();
                u.put("asset", r.asset).put("cycle", r.cycle).put("ready", r.ready).put("risk", r.risk).put("rul", r.rul).put("alert", r.alert).put("ingest_ms", tIn);
                sh.pending.add(u);
            }
            if (r.ready) {
                ArrayDeque<double[]> h = sh.history.computeIfAbsent(r.asset, k -> new ArrayDeque<>());
                boolean was, now = !"none".equals(r.alert);
                synchronized (h) {
                    if (!h.isEmpty() && r.cycle <= (long) h.peekLast()[0]) h.clear();
                    was = !h.isEmpty() && h.peekLast()[1] >= sh.model.warn_threshold;
                    h.addLast(new double[]{r.cycle, r.risk, r.rul});
                    if (h.size() > 600) h.pollFirst();
                }
                if (now != was && !sh.eventClients.isEmpty()) {
                    ObjectNode e = MAPPER.createObjectNode();
                    e.put("type", now ? "alert" : "clear").put("asset", r.asset).put("cycle", r.cycle).put("risk", r.risk).put("rul", r.rul).put("level", r.alert);
                    push(sh.eventClients, "data: " + e + "\n\n");
                }
            }
        }

        String metrics() {
            return "rac_ingest_total{status=\"ok\"} " + sh.ok.sum() + "\nrac_ingest_total{status=\"bad_request\"} "
                + sh.bad.sum() + "\nrac_assets " + sh.assets.size() + "\nrac_process_resident_memory_mb "
                + String.format(java.util.Locale.ROOT, "%.2f", procKb("VmRSS:")) + "\n";
        }
    }

    static void push(List<Client> clients, String data) {
        for (Client c : clients) c.ctx().runOnContext(v -> { if (!c.resp().closed()) c.resp().write(data); });
    }

    static void startDemoTimers(Vertx vertx, Shared sh) {
        vertx.setPeriodic(100, id -> {
            if (sh.pending.isEmpty()) return;
            ArrayNode a = MAPPER.createArrayNode();
            ObjectNode u;
            while ((u = sh.pending.poll()) != null) a.add(u);
            if (sh.streamClients.isEmpty()) return;
            push(sh.streamClients, "data: {\"t\":" + String.format(java.util.Locale.ROOT, "%.3f", nowMs()) + ",\"updates\":" + a + "}\n\n");
        });
        vertx.setPeriodic(1000, id -> {
            List<Long> lat = new ArrayList<>();
            Long x;
            while ((x = sh.latNanos.poll()) != null) lat.add(x);
            lat.sort(Long::compare);
            long ok = sh.ok.sum(), bad = sh.bad.sum();
            ObjectNode s = MAPPER.createObjectNode();
            s.put("t", System.currentTimeMillis() / 1000).put("rps", (double) (ok - sh.ok0)).put("errors", bad - sh.bad0)
                .put("p50_us", lat.isEmpty() ? 0.0 : lat.get(lat.size() / 2) / 1e3).put("p99_us", lat.isEmpty() ? 0.0 : lat.get(Math.min(lat.size() - 1, (int) (lat.size() * 0.99))) / 1e3)
                .put("rss_mb", procKb("VmRSS:")).put("cpu_s", cpuSeconds()).put("assets", sh.assets.size());
            sh.ok0 = ok; sh.bad0 = bad;
            synchronized (sh.stats) { sh.stats.addLast(s); if (sh.stats.size() > 600) sh.stats.pollFirst(); }
        });
    }

    public static void main(String[] args) throws Exception {
        String bind = "127.0.0.1:8082", model = "models/export.json", staticDir = null;
        boolean demo = false;
        int workers = Runtime.getRuntime().availableProcessors();
        for (int i = 0; i < args.length; i++) {
            switch (args[i]) {
                case "--bind" -> bind = args[i + 1];
                case "--model" -> model = args[i + 1];
                case "--workers" -> workers = Integer.parseInt(args[i + 1]);
                case "--static-dir" -> staticDir = args[i + 1];
                case "--demo" -> demo = true;
                default -> { }
            }
        }
        Model m = MAPPER.readValue(Files.readAllBytes(Path.of(model)), Model.class);
        Shared sh = new Shared(new Pipeline(m), m, demo, staticDir == null ? null : Path.of(staticDir).toAbsolutePath().normalize());
        String host = bind.substring(0, bind.lastIndexOf(':'));
        int port = Integer.parseInt(bind.substring(bind.lastIndexOf(':') + 1));
        Vertx vertx = Vertx.vertx(new VertxOptions().setEventLoopPoolSize(workers).setPreferNativeTransport(false));
        final String h = host;
        final int pt = port;
        final int nw = workers;
        vertx.deployVerticle(() -> new Ingest(sh, h, pt), new DeploymentOptions().setInstances(workers))
            .onSuccess(id -> {
                if (sh.demo) startDemoTimers(vertx, sh);
                System.err.println("rac-java listening on http://" + h + ":" + pt + " (event loops=" + nw + ", demo=" + sh.demo + ")");
            })
            .onFailure(e -> { e.printStackTrace(); System.exit(1); });
    }
}
