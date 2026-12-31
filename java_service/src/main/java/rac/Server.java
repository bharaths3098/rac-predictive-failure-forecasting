package rac;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.databind.ObjectMapper;
import io.vertx.core.AbstractVerticle;
import io.vertx.core.DeploymentOptions;
import io.vertx.core.Promise;
import io.vertx.core.Vertx;
import io.vertx.core.VertxOptions;
import io.vertx.core.buffer.Buffer;
import io.vertx.core.http.HttpMethod;
import io.vertx.core.http.HttpServer;
import io.vertx.core.http.HttpServerOptions;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.LongAdder;

/** Java reference service (Vert.x event loops + Jackson): the "established JVM stack" baseline. */
public final class Server {
    @JsonIgnoreProperties(ignoreUnknown = false)
    public static class Msg {
        public String asset;
        public long cycle;
        public double[] op;
        public double[] s;
    }

    static final ObjectMapper MAPPER = new ObjectMapper();

    static final class Shared {
        final Pipeline pipe;
        final ConcurrentHashMap<String, Pipeline.State> assets = new ConcurrentHashMap<>();
        final LongAdder ok = new LongAdder(), bad = new LongAdder();
        Shared(Pipeline p) { pipe = p; }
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
            srv.requestHandler(req -> {
                String p = req.path();
                if (req.method() == HttpMethod.POST && p.equals("/v1/ingest")) {
                    req.body().onSuccess(b -> handleIngest(req, b)).onFailure(e -> req.response().setStatusCode(400).end());
                } else if (p.equals("/health")) {
                    req.response().putHeader("content-type", "application/json")
                        .end("{\"status\":\"ok\",\"assets\":" + sh.assets.size() + "}");
                } else if (p.equals("/metrics")) {
                    req.response().putHeader("content-type", "text/plain").end(metrics());
                } else {
                    req.response().setStatusCode(404).end();
                }
            });
            srv.listen().onSuccess(s -> done.complete()).onFailure(done::fail);
        }

        void handleIngest(io.vertx.core.http.HttpServerRequest req, Buffer body) {
            Msg m;
            try {
                m = MAPPER.readValue(body.getBytes(), Msg.class);
            } catch (Exception e) {
                sh.bad.increment();
                req.response().setStatusCode(400).putHeader("content-type", "application/json")
                    .end("{\"error\":\"invalid json\"}");
                return;
            }
            Pipeline.State st = sh.assets.computeIfAbsent(m.asset, k -> sh.pipe.newState());
            Pipeline.Result r;
            synchronized (st) {
                r = sh.pipe.ingest(st, m.asset, m.cycle, m.op, m.s, f64, f32);
            }
            if (r == null) {
                sh.bad.increment();
                req.response().setStatusCode(400).putHeader("content-type", "application/json")
                    .end("{\"error\":\"bad shape\"}");
                return;
            }
            sh.ok.increment();
            try {
                req.response().putHeader("content-type", "application/json").end(Buffer.buffer(MAPPER.writeValueAsBytes(r)));
            } catch (Exception e) {
                req.response().setStatusCode(500).end();
            }
        }

        String metrics() {
            double rss = 0;
            try {
                for (String l : Files.readAllLines(Path.of("/proc/self/status")))
                    if (l.startsWith("VmRSS:")) rss = Long.parseLong(l.split("\\s+")[1]) / 1024.0;
            } catch (Exception ignored) { }
            return "rac_ingest_total{status=\"ok\"} " + sh.ok.sum() + "\nrac_ingest_total{status=\"bad_request\"} "
                + sh.bad.sum() + "\nrac_assets " + sh.assets.size() + "\nrac_process_resident_memory_mb "
                + String.format("%.2f", rss) + "\n";
        }
    }

    public static void main(String[] args) throws Exception {
        String bind = "127.0.0.1:8082", model = "models/export.json";
        int workers = Runtime.getRuntime().availableProcessors();
        for (int i = 0; i < args.length - 1; i++) {
            switch (args[i]) {
                case "--bind" -> bind = args[i + 1];
                case "--model" -> model = args[i + 1];
                case "--workers" -> workers = Integer.parseInt(args[i + 1]);
                default -> { }
            }
        }
        Model m = MAPPER.readValue(Files.readAllBytes(Path.of(model)), Model.class);
        Shared sh = new Shared(new Pipeline(m));
        String host = bind.substring(0, bind.lastIndexOf(':'));
        int port = Integer.parseInt(bind.substring(bind.lastIndexOf(':') + 1));
        Vertx vertx = Vertx.vertx(new VertxOptions().setEventLoopPoolSize(workers).setPreferNativeTransport(false));
        final String h = host;
        final int pt = port;
        final int nw = workers;
        vertx.deployVerticle(() -> new Ingest(sh, h, pt), new DeploymentOptions().setInstances(workers))
            .onSuccess(id -> System.err.println("rac-java listening on http://" + h + ":" + pt + " (event loops=" + nw + ")"))
            .onFailure(e -> { e.printStackTrace(); System.exit(1); });
    }
}
