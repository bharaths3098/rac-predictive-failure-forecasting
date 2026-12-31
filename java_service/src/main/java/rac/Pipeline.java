package rac;

/** Per-asset windowing, feature extraction and inference (mirrors rac-core / ml/features.py). */
public final class Pipeline {
    static final int N_STATS = 6;

    public static final class State {
        final double[] buf;
        final double[] ops;
        int len, head;
        long lastCycle;
        State(int w, int s, int o) { buf = new double[w * s]; ops = new double[o]; }
    }

    public static final class Result {
        public String asset;
        public long cycle;
        public boolean ready;
        public double risk, rul;
        public String alert;
    }

    final Model m;
    final int w, s, o, nf;
    final double stt, tm;

    public Pipeline(Model m) {
        this.m = m; w = m.window; s = m.n_sensors; o = m.n_ops; nf = s * N_STATS + o;
        tm = (w - 1) / 2.0;
        double acc = 0;
        for (int i = 0; i < w; i++) acc += (i - tm) * (i - tm);
        stt = acc;
    }

    public State newState() { return new State(w, s, o); }

    /** Returns null when the payload has the wrong shape. Caller must hold the state's monitor. */
    public Result ingest(State st, String asset, long cycle, double[] op, double[] sens, double[] f64, float[] f32) {
        if (sens == null || op == null || sens.length != s || op.length != o) return null;
        if (cycle <= st.lastCycle) { st.len = 0; st.head = 0; }
        st.lastCycle = cycle;
        System.arraycopy(sens, 0, st.buf, st.head * s, s);
        System.arraycopy(op, 0, st.ops, 0, o);
        st.head = (st.head + 1) % w;
        if (st.len < w) st.len++;
        Result r = new Result();
        r.asset = asset; r.cycle = cycle;
        if (st.len < w) { r.ready = false; r.alert = "none"; return r; }
        features(st, f64, f32);
        r.ready = true;
        r.risk = m.classifier.predict(f32);
        r.rul = Math.min(Math.max(m.rul.predict(f32), 0.0), m.rul_cap);
        r.alert = r.risk >= m.critical_threshold ? "critical" : (r.risk >= m.warn_threshold ? "warn" : "none");
        return r;
    }

    void features(State st, double[] f, float[] out) {
        for (int j = 0; j < s; j++) {
            double sum = 0, mn = Double.POSITIVE_INFINITY, mx = Double.NEGATIVE_INFINITY;
            for (int k = 0; k < w; k++) {
                double v = st.buf[((st.head + k) % w) * s + j];
                sum += v;
                if (v < mn) mn = v;
                if (v > mx) mx = v;
            }
            double mean = sum / w, ss = 0, cov = 0;
            for (int k = 0; k < w; k++) {
                double d = st.buf[((st.head + k) % w) * s + j] - mean;
                ss += d * d;
                cov += (k - tm) * d;
            }
            int b = j * N_STATS;
            f[b] = st.buf[((st.head + w - 1) % w) * s + j];
            f[b + 1] = mean;
            f[b + 2] = Math.sqrt(ss / w);
            f[b + 3] = mn;
            f[b + 4] = mx;
            f[b + 5] = cov / stt;
        }
        for (int i = 0; i < o; i++) f[s * N_STATS + i] = st.ops[i];
        for (int i = 0; i < nf; i++) out[i] = (float) f[i];
    }
}
