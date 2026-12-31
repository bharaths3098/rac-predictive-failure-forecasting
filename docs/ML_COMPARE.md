# Machine-learning framework comparison

Question (RQ3, slide 17): does a model trained and run with Burn, the Rust framework, differ from the same model in the established frameworks in quality, in training cost or in serving cost?
The full tables are in [RESULTS_ML_COMPARE.md](RESULTS_ML_COMPARE.md) (generated); the protocol is in [`ml_compare/PROTOCOL.md`](../ml_compare/PROTOCOL.md). Figure: `results/figures/mlcompare_overview.png`.

## Design

Five implementations of one network (87 → 128 → 64 → 1, ReLU, sigmoid output, 19 585 parameters):

| Implementation | What it is |
|---|---|
| Burn 0.22.1 (Rust) | the Burn framework, ndarray CPU backend, autodiff optimiser |
| PyTorch 2.16 | the standard `nn.Module`, `torch.optim.Adam`, eager mode |
| TensorFlow 2.22 / Keras 3 | `Sequential` model, custom training step compiled with `tf.function` |
| NumPy 2.6 | **algorithm written for this study**: forward pass, backpropagation and Adam spelled out in float32 NumPy |
| Java 21 | **algorithm written for this study**: the same computation in plain loops over `float[]`, no libraries |

Controls that make the comparison exact rather than approximate:

* **identical initial weights and identical batch order** for every framework (generated once per seed and loaded), so the five implementations perform the same computation and can be compared number by number;
* the same standardised data, loss (mean binary cross-entropy on logits), optimiser (Adam, lr 3·10⁻⁴, ε 10⁻⁸), batch size 256 and 20 epochs;
* five seeds (the seed changes the initial weights and the batch order), on two datasets: the synthetic fleet and NASA C-MAPSS FD001 (shift: FD003);
* one logical CPU and one thread per framework, a fresh process per run, the order of frameworks shuffled per seed;
* **one evaluator for all**: each implementation only writes the predicted probabilities of the validation, test and shifted sets after every epoch; a framework-independent script picks the epoch by validation AUROC and computes AUROC, AUPRC, F1 and Brier score identically for all.

Timing covers the training steps only (batch construction, forward, backward, optimiser step), including first-call overheads (TensorFlow graph tracing, JVM warm-up); per-epoch evaluation is excluded. Serving cost is measured on the trained network: single-row latency over 3 000 calls and the throughput of a 4 096-row batch.

## Results

* **Quality is the same.** Test AUROC is 0.9859 ± 0.0012 (mean ± standard deviation over seeds) in all five implementations on the synthetic fleet and 0.9967 ± 0.0001 on C-MAPSS FD001; the paired differences between implementations are at most 3·10⁻⁵. The predicted probabilities agree with the NumPy reference to at most 2.7·10⁻⁴ after the first epoch for PyTorch and Java, 5.6·10⁻⁴ for Burn and 1.4·10⁻³ for TensorFlow on the synthetic data (smaller on C-MAPSS); Burn and Keras place Adam's ε slightly differently from the NumPy, Java and PyTorch formulas and the kernels sum in different orders, which is a plausible but untested source of the residual. The same set of weights, the same order and the same maths give the same model; the comparison is therefore about cost.
* **Training time** (20 epochs, one thread, median of five seeds, synthetic fleet): NumPy 1.7 s, Burn 2.5 s, PyTorch 2.5 s, TensorFlow 2.9 s, Java 17.4 s. Burn matches PyTorch and TensorFlow on this network. NumPy is fastest because its matrix products go through a tuned BLAS for these small matrices; the Java implementation uses naive loops and is about seven times slower than the others. On C-MAPSS (fewer rows) the ordering is the same (0.8, 1.2, 1.3, 1.6 and 8.4 s).
* **Memory and footprint.** Peak resident memory: Burn 44 MB, NumPy 89 MB, Java 212 MB, PyTorch 367 MB, TensorFlow 616 MB. The Burn training program is one 6 MB binary that needs only the C library; the other programs need their runtimes: about 0.9 GB (PyTorch) and 1.4 GB (TensorFlow) of installed packages with the Python standard library, 0.2 GB of JRE for Java.
* **Serving one prediction** (p50 / p99): Burn 12.6 / 16.0 µs, NumPy 12.4 / 22.2 µs, Java 15.3 / 24.1 µs, PyTorch 29.6 / 45.5 µs, TensorFlow 270 / 445 µs. The TensorFlow value is dominated by the overhead of calling a compiled graph from Python for a single row.
* **Serving a batch of 4 096 rows**: TensorFlow 1.84 and PyTorch 1.78 million rows/s, NumPy 1.43, Burn 1.29, Java 0.07. For large batches the multi-threaded or heavily tuned kernels of the Python frameworks are faster than Burn's ndarray backend at one thread.
* **Distribution shift.** On C-MAPSS every neural implementation reaches AUROC 0.351 on the FD003 engines, below chance, as logistic regression does (0.428), while the tree models transfer (XGBoost 0.995; see `RESULTS.md` §10). The failure belongs to the model class and the data, not to a framework.

## What this does and does not show

* Burn is competitive for a small dense network on a CPU: the same accuracy, training time equal to PyTorch and TensorFlow, the lowest memory and the smallest deployable artefact, and the lowest single-row latency of the three frameworks. That supports its use inside the Rust service.
* The result does not extend to what was not tested: GPUs or Burn's other backends (WGPU, CUDA), larger networks, convolutional and recurrent layers, multi-threaded training, or mixed precision. TensorFlow and PyTorch are expected to pull ahead where their GPU and fused kernels matter.
* The NumPy and Java implementations are written for this study and are not tuned; the Java timing in particular measures naive code, not the ceiling of the JVM (libraries such as DJL or Deeplearning4j were not evaluated).
* Timing noise is visible in the individual seeds (dots in the figure): one PyTorch seed on the synthetic fleet took 4.0 s against 2.3–2.5 s for the others. Medians are reported for that reason.
* Everything ran on one laptop CPU under a power-saving governor.

## Reproduce

```bash
python -m venv ~/.cache/rac-venv-tf && ~/.cache/rac-venv-tf/bin/pip install tensorflow-cpu "numpy<2.4"   # TensorFlow 2.22 needs a NumPy below 2.4
~/.cache/rac-venv/bin/pip install torch --index-url https://download.pytorch.org/whl/cpu
cd rust/burn && cargo build --release --bin protocol && cd ../../ml_compare/java_mlp && mvn -q -DskipTests package && cd ../..
make mlcompare
```
