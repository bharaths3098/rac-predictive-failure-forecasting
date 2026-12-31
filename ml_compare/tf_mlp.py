"""TensorFlow / Keras MLP trained with the shared protocol (custom training step, graph mode).
Graph tracing and optimiser-variable creation happen inside the first timed step and are part of the measured training time (as JIT warm-up is for Java)."""
import argparse
import os
import time
from pathlib import Path

t_import0 = time.perf_counter()
import common as C

C.threads_env()
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
os.environ["TF_ENABLE_ONEDNN_OPTS"] = "0"
import numpy as np
import tensorflow as tf

tf.config.threading.set_intra_op_parallelism_threads(1)
tf.config.threading.set_inter_op_parallelism_threads(1)
import_s = time.perf_counter() - t_import0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    wd = C.work_dir(a.dataset, a.seed)
    data = C.standardise(a.dataset)
    xtr = tf.constant(data["train"][0]); ytr = tf.constant(data["train"][1].astype(np.float32))
    xev_np, sizes = C.eval_matrix(data)
    K = tf.keras
    model = K.Sequential([K.layers.Input((C.NF,)), K.layers.Dense(C.H1, activation="relu"), K.layers.Dense(C.H2, activation="relu"), K.layers.Dense(1)])
    ws = []
    for w, b in C.load_init(wd):
        ws += [w.T.copy(), b]
    model.set_weights(ws)
    opt = K.optimizers.Adam(learning_rate=C.LR, beta_1=C.B1, beta_2=C.B2, epsilon=C.EPS)

    @tf.function(input_signature=[tf.TensorSpec([None], tf.int64)])
    def step(idx):
        x, y = tf.gather(xtr, idx), tf.gather(ytr, idx)
        with tf.GradientTape() as tape:
            z = model(x, training=True)[:, 0]
            loss = tf.reduce_mean(tf.nn.sigmoid_cross_entropy_with_logits(labels=y, logits=z))
        grads = tape.gradient(loss, model.trainable_variables)
        opt.apply_gradients(zip(grads, model.trainable_variables))
        return loss

    @tf.function(input_signature=[tf.TensorSpec([None, C.NF], tf.float32)])
    def predict(x):
        return tf.sigmoid(model(x, training=False)[:, 0])

    perms = C.load_perms(wd)
    base_rss = C.rss_mb()
    clock, probs = C.Clock(), []
    for ep in range(C.EPOCHS):
        perm = perms[ep].astype(np.int64)
        for s in range(0, len(perm), C.BATCH):
            clock.start()
            step(tf.constant(perm[s : s + C.BATCH]))
            clock.stop()
        clock.end_epoch()
        out = [predict(tf.constant(xev_np[i : i + 4096])).numpy() for i in range(0, len(xev_np), 4096)]
        probs.append(np.concatenate(out))

    xt = data["test"][0]
    lat = []
    for i in range(3000):
        r = tf.constant(xt[i % len(xt) : i % len(xt) + 1])
        t0 = time.perf_counter(); predict(r).numpy(); lat.append((time.perf_counter() - t0) * 1e6)
    xb = tf.constant(xt[:4096]); best = 0.0
    for _ in range(5):
        t0 = time.perf_counter(); predict(xb).numpy(); best = max(best, 4096 / (time.perf_counter() - t0))
    timing = {"impl": "tensorflow", "version": tf.__version__, "train_seconds": clock.total, "epoch_seconds": clock.epochs, "import_seconds": import_s,
              "peak_rss_mb": C.peak_rss_mb(), "baseline_rss_mb": base_rss, "infer_single_us_p50": C.percentile(lat, 50),
              "infer_single_us_p99": C.percentile(lat, 99), "infer_batch_rows_per_s": best, "params": int(model.count_params()), "sizes": sizes}
    C.finish(Path(a.out), np.stack(probs), timing)


if __name__ == "__main__":
    main()
