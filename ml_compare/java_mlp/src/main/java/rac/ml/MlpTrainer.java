package rac.ml;

import java.io.IOException;
import java.lang.management.ManagementFactory;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/**
 * From-scratch MLP in plain Java (the "Java algorithm" of the comparison): forward pass, backpropagation and Adam
 * written out explicitly on float arrays, no libraries. Follows ml_compare/PROTOCOL.md.
 */
public final class MlpTrainer {
    static final int NF = 87, H1 = 128, H2 = 64, EPOCHS = 20, BATCH = 256;
    static final float LR = 3e-4f, B1 = 0.9f, B2 = 0.999f, EPS = 1e-8f;
    static final int[][] SHAPES = {{H1, NF}, {H2, H1}, {1, H2}}; // [out, in]

    static float[] readF32(Path p) throws IOException {
        ByteBuffer b = ByteBuffer.wrap(Files.readAllBytes(p)).order(ByteOrder.LITTLE_ENDIAN);
        float[] out = new float[b.remaining() / 4];
        b.asFloatBuffer().get(out);
        return out;
    }

    static int[] readI32(Path p) throws IOException {
        ByteBuffer b = ByteBuffer.wrap(Files.readAllBytes(p)).order(ByteOrder.LITTLE_ENDIAN);
        int[] out = new int[b.remaining() / 4];
        b.asIntBuffer().get(out);
        return out;
    }

    static double procKb(String key) {
        try {
            for (String l : Files.readAllLines(Path.of("/proc/self/status")))
                if (l.startsWith(key)) return Long.parseLong(l.split("\\s+")[1]) / 1024.0;
        } catch (IOException ignored) { }
        return Double.NaN;
    }

    /** out[m,n] = a[m,k] . w[n,k]^T + b[n] */
    static void affine(float[] a, int m, int k, float[] w, float[] b, int n, float[] out) {
        for (int i = 0; i < m; i++) {
            int ai = i * k;
            for (int j = 0; j < n; j++) {
                int wj = j * k;
                float s = b[j];
                for (int p = 0; p < k; p++) s += a[ai + p] * w[wj + p];
                out[i * n + j] = s;
            }
        }
    }

    static final class Net {
        final float[][] w = new float[3][], b = new float[3][];
        final float[][] mw = new float[3][], vw = new float[3][], mb = new float[3][], vb = new float[3][];
        long t = 0;

        Net(float[] init) {
            int o = 0;
            for (int l = 0; l < 3; l++) {
                int out = SHAPES[l][0], in = SHAPES[l][1];
                w[l] = Arrays.copyOfRange(init, o, o + out * in); o += out * in;
                b[l] = Arrays.copyOfRange(init, o, o + out); o += out;
                mw[l] = new float[out * in]; vw[l] = new float[out * in]; mb[l] = new float[out]; vb[l] = new float[out];
            }
        }

        /** forward pass; returns logits, fills z1,z2 (pre-activation) and a1,a2 when non-null */
        float[] forward(float[] x, int m, float[] z1, float[] a1, float[] z2, float[] a2) {
            float[] zz1 = z1 != null ? z1 : new float[m * H1];
            float[] zz2 = z2 != null ? z2 : new float[m * H2];
            float[] aa1 = a1 != null ? a1 : new float[m * H1];
            float[] aa2 = a2 != null ? a2 : new float[m * H2];
            float[] z3 = new float[m];
            affine(x, m, NF, w[0], b[0], H1, zz1);
            for (int i = 0; i < m * H1; i++) aa1[i] = zz1[i] > 0 ? zz1[i] : 0f;
            affine(aa1, m, H1, w[1], b[1], H2, zz2);
            for (int i = 0; i < m * H2; i++) aa2[i] = zz2[i] > 0 ? zz2[i] : 0f;
            affine(aa2, m, H2, w[2], b[2], 1, z3);
            return z3;
        }

        void adam(int l, float[] gw, float[] gb, float c1, float c2) {
            update(w[l], gw, mw[l], vw[l], c1, c2);
            update(b[l], gb, mb[l], vb[l], c1, c2);
        }

        static void update(float[] p, float[] g, float[] m, float[] v, float c1, float c2) {
            for (int i = 0; i < p.length; i++) {
                m[i] = B1 * m[i] + (1f - B1) * g[i];
                v[i] = B2 * v[i] + (1f - B2) * g[i] * g[i];
                p[i] = p[i] - LR * (m[i] / c1) / ((float) Math.sqrt(v[i] / c2) + EPS);
            }
        }
    }

    static float sigmoid(float z) { return (float) (1.0 / (1.0 + Math.exp(-z))); }

    static double pct(List<Double> v, double q) {
        List<Double> s = new ArrayList<>(v);
        s.sort(Double::compare);
        double pos = (s.size() - 1) * q / 100.0;
        int lo = (int) Math.floor(pos), hi = (int) Math.ceil(pos);
        return s.get(lo) + (s.get(hi) - s.get(lo)) * (pos - lo);
    }

    public static void main(String[] args) throws Exception {
        double importS = (System.currentTimeMillis() - ManagementFactory.getRuntimeMXBean().getStartTime()) / 1000.0;
        Path feat = null, work = null, out = null;
        for (int i = 0; i < args.length - 1; i++) {
            switch (args[i]) {
                case "--features" -> feat = Path.of(args[i + 1]);
                case "--work" -> work = Path.of(args[i + 1]);
                case "--out" -> out = Path.of(args[i + 1]);
                default -> { }
            }
        }
        float[] xtrRaw = readF32(feat.resolve("train_X.f32"));
        byte[] ytrB = Files.readAllBytes(feat.resolve("train_y.u8"));
        int n = ytrB.length;
        double[] mean = new double[NF], std = new double[NF];
        for (int j = 0; j < NF; j++) {
            double s = 0;
            for (int i = 0; i < n; i++) s += xtrRaw[i * NF + j];
            mean[j] = s / n;
            double q = 0;
            for (int i = 0; i < n; i++) { double d = xtrRaw[i * NF + j] - mean[j]; q += d * d; }
            std[j] = Math.max(Math.sqrt(q / n), 1e-6);
        }
        float[] mf = new float[NF], sf = new float[NF];
        for (int j = 0; j < NF; j++) { mf[j] = (float) mean[j]; sf[j] = (float) std[j]; }
        float[] xtr = norm(xtrRaw, mf, sf);
        float[] ytr = new float[n];
        for (int i = 0; i < n; i++) ytr[i] = ytrB[i];

        String[] evalSplits = {"val", "test", "test_shift"};
        int[] sizes = new int[3];
        float[][] parts = new float[3][];
        int total = 0;
        for (int s = 0; s < 3; s++) {
            parts[s] = norm(readF32(feat.resolve(evalSplits[s] + "_X.f32")), mf, sf);
            sizes[s] = parts[s].length / NF;
            total += sizes[s];
        }
        float[] xev = new float[total * NF];
        int off = 0;
        for (float[] p : parts) { System.arraycopy(p, 0, xev, off, p.length); off += p.length; }

        Net net = new Net(readF32(work.resolve("init.f32")));
        int[] perms = readI32(work.resolve("perm.i32"));
        double baseRss = procKb("VmRSS:");

        float[] probs = new float[EPOCHS * total];
        double trainTotal = 0;
        List<Double> epochSecs = new ArrayList<>();
        float[] xb = new float[BATCH * NF], yb = new float[BATCH];
        float[] z1 = new float[BATCH * H1], a1 = new float[BATCH * H1], z2 = new float[BATCH * H2], a2 = new float[BATCH * H2];
        float[] dz2 = new float[BATCH * H2], dz1 = new float[BATCH * H1];
        float[][] gw = {new float[H1 * NF], new float[H2 * H1], new float[H2]};
        float[][] gb = {new float[H1], new float[H2], new float[1]};
        for (int ep = 0; ep < EPOCHS; ep++) {
            long e0 = System.nanoTime();
            for (int s = 0; s < n; s += BATCH) {
                int m = Math.min(BATCH, n - s);
                for (int r = 0; r < m; r++) {
                    int idx = perms[ep * n + s + r];
                    System.arraycopy(xtr, idx * NF, xb, r * NF, NF);
                    yb[r] = ytr[idx];
                }
                float[] z3 = net.forward(xb, m, z1, a1, z2, a2);
                float[] dz3 = new float[m];
                for (int r = 0; r < m; r++) dz3[r] = (sigmoid(z3[r]) - yb[r]) / m;
                // layer 3: dW3[1,64] = dz3^T a2 ; db3 = sum dz3
                Arrays.fill(gw[2], 0f); gb[2][0] = 0f;
                for (int r = 0; r < m; r++) {
                    gb[2][0] += dz3[r];
                    for (int k = 0; k < H2; k++) gw[2][k] += dz3[r] * a2[r * H2 + k];
                }
                // dz2 = (dz3 W3) * (z2 > 0)
                for (int r = 0; r < m; r++)
                    for (int k = 0; k < H2; k++) dz2[r * H2 + k] = z2[r * H2 + k] > 0 ? dz3[r] * net.w[2][k] : 0f;
                Arrays.fill(gw[1], 0f); Arrays.fill(gb[1], 0f);
                for (int r = 0; r < m; r++)
                    for (int o = 0; o < H2; o++) {
                        float d = dz2[r * H2 + o];
                        gb[1][o] += d;
                        int wo = o * H1, ar = r * H1;
                        for (int k = 0; k < H1; k++) gw[1][wo + k] += d * a1[ar + k];
                    }
                // dz1 = (dz2 W2) * (z1 > 0)
                Arrays.fill(dz1, 0, m * H1, 0f);
                for (int r = 0; r < m; r++)
                    for (int o = 0; o < H2; o++) {
                        float d = dz2[r * H2 + o];
                        if (d == 0f) continue;
                        int wo = o * H1, dr = r * H1;
                        for (int k = 0; k < H1; k++) dz1[dr + k] += d * net.w[1][wo + k];
                    }
                for (int i = 0; i < m * H1; i++) if (!(z1[i] > 0)) dz1[i] = 0f;
                Arrays.fill(gw[0], 0f); Arrays.fill(gb[0], 0f);
                for (int r = 0; r < m; r++)
                    for (int o = 0; o < H1; o++) {
                        float d = dz1[r * H1 + o];
                        if (d == 0f) continue;
                        gb[0][o] += d;
                        int wo = o * NF, xr = r * NF;
                        for (int k = 0; k < NF; k++) gw[0][wo + k] += d * xb[xr + k];
                    }
                net.t++;
                float c1 = (float) (1.0 - Math.pow(B1, net.t)), c2 = (float) (1.0 - Math.pow(B2, net.t));
                for (int l = 0; l < 3; l++) net.adam(l, gw[l], gb[l], c1, c2);
            }
            double es = (System.nanoTime() - e0) / 1e9;
            epochSecs.add(es);
            trainTotal += es;
            // evaluation of the three sets (not part of the training time)
            for (int s = 0, base = 0; s < 3; s++) {
                float[] xs = Arrays.copyOfRange(xev, base * NF, (base + sizes[s]) * NF);
                float[] z = net.forward(xs, sizes[s], null, null, null, null);
                for (int r = 0; r < sizes[s]; r++) probs[ep * total + base + r] = sigmoid(z[r]);
                base += sizes[s];
            }
        }

        // serving cost
        int testStart = sizes[0];
        List<Double> lat = new ArrayList<>();
        for (int r = 0; r < 3000; r++) {
            int i = testStart + (r % sizes[1]);
            float[] row = Arrays.copyOfRange(xev, i * NF, (i + 1) * NF);
            long t0 = System.nanoTime();
            float[] z = net.forward(row, 1, null, null, null, null);
            sigmoid(z[0]);
            lat.add((System.nanoTime() - t0) / 1e3);
        }
        double best = 0;
        float[] big = Arrays.copyOfRange(xev, testStart * NF, (testStart + 4096) * NF);
        for (int r = 0; r < 5; r++) {
            long t0 = System.nanoTime();
            net.forward(big, 4096, null, null, null, null);
            best = Math.max(best, 4096 / ((System.nanoTime() - t0) / 1e9));
        }

        Files.createDirectories(out);
        ByteBuffer bb = ByteBuffer.allocate(probs.length * 4).order(ByteOrder.LITTLE_ENDIAN);
        bb.asFloatBuffer().put(probs);
        Files.write(out.resolve("probs.f32"), bb.array());
        StringBuilder sb = new StringBuilder("{\n");
        sb.append("\"impl\": \"java\", \"version\": \"").append(System.getProperty("java.version")).append(" (from scratch)\",\n");
        sb.append("\"train_seconds\": ").append(trainTotal).append(",\n\"epoch_seconds\": ").append(epochSecs).append(",\n");
        sb.append("\"import_seconds\": ").append(importS).append(",\n\"peak_rss_mb\": ").append(procKb("VmHWM:")).append(",\n");
        sb.append("\"baseline_rss_mb\": ").append(baseRss).append(",\n\"infer_single_us_p50\": ").append(pct(lat, 50)).append(",\n");
        sb.append("\"infer_single_us_p99\": ").append(pct(lat, 99)).append(",\n\"infer_batch_rows_per_s\": ").append(best).append(",\n");
        sb.append("\"params\": 19585,\n\"sizes\": ").append(Arrays.toString(sizes)).append("\n}\n");
        Files.writeString(out.resolve("timing.json"), sb.toString());
    }

    static float[] norm(float[] x, float[] mean, float[] std) {
        float[] o = new float[x.length];
        for (int i = 0; i < x.length; i++) o[i] = (x[i] - mean[i % NF]) / std[i % NF];
        return o;
    }
}
