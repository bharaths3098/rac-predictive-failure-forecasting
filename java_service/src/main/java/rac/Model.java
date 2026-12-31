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
    public static class Ensemble {
        public String objective;
        public double base_margin;
        public Tree[] trees;

        /** XGBoost semantics: float32 features, go left when x &lt; threshold. */
        public double predict(float[] x) {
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
