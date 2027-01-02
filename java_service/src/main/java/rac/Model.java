package rac;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;

/** Tree-ensemble export produced by ml/train.py (same schema as the Rust service). */
@JsonIgnoreProperties(ignoreUnknown = true)
public class Model {
    @JsonIgnoreProperties(ignoreUnknown = true)
    public static class Tree {
        public int[] f;
        public double[] t;
        public int[] l;
        public int[] r;
        public double[] v;
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    public static class Layer {
        public int n_in, n_out;
        public double[] wt;   // [input][output]
        public double[] b;
    }

    @JsonIgnoreProperties(ignoreUnknown = true)
    public static class Ensemble {
        public String objective;
        public double base_margin;
        public Tree[] trees = new Tree[0];
        public Layer[] layers;
        public double[] mean, std;
        public double out_scale = 1.0;

        /** Dense ReLU network on standardised features, float64 arithmetic. */
        private double mlp(float[] x) {
            double[] cur = new double[x.length];
            for (int i = 0; i < x.length; i++) cur[i] = ((double) x[i] - mean[i]) / std[i];
            int last = layers.length - 1;
            for (int li = 0; li <= last; li++) {
                Layer l = layers[li];
                double[] nxt = l.b.clone();
                int no = l.n_out;
                for (int i = 0; i < l.n_in; i++) {
                    double xi = cur[i];
                    int base = i * no;
                    for (int j = 0; j < no; j++) nxt[j] += xi * l.wt[base + j];
                }
                if (li < last) for (int j = 0; j < no; j++) if (nxt[j] < 0.0) nxt[j] = 0.0;
                cur = nxt;
            }
            return cur[0] * out_scale + base_margin;
        }

        /** XGBoost semantics: float32 features, go left when x &lt; threshold. */
        public double predict(float[] x) {
            if (layers != null && layers.length > 0) {
                double m = mlp(x);
                return "binary:logistic".equals(objective) ? 1.0 / (1.0 + Math.exp(-m)) : m;
            }
            double acc = base_margin;
            for (Tree tr : trees) {
                int node = 0;
                while (true) {
                    int f = tr.f[node];
                    if (f < 0) { acc += tr.v[node]; break; }
                    node = ((double) x[f]) < tr.t[node] ? tr.l[node] : tr.r[node];
                }
            }
            return "binary:logistic".equals(objective) ? 1.0 / (1.0 + Math.exp(-acc)) : acc;
        }
    }

    public Boolean synthetic;
    public String dataset;
    public int window;
    public int n_sensors;
    public int n_ops;
    public double rul_cap;
    public double warn_threshold;
    public double critical_threshold;
    public Ensemble classifier;
    public Ensemble rul;
}
