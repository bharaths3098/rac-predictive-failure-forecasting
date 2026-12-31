# Protocol of the ML framework comparison

Question: do Burn (Rust), PyTorch, TensorFlow and hand-written algorithms in Python (NumPy) and Java give the same model quality, and what do they cost to train and to serve?

## What is held constant

| Item | Value |
|---|---|
| Task | failure within 30 cycles, binary classification on 87 window features (`ml/features.py`) |
| Datasets | synthetic fleet (`data/features`), NASA C-MAPSS FD001 test and FD003 shift (`data/features_cmapss`) |
| Architecture | 87 → 128 → 64 → 1, ReLU, sigmoid output, float32 |
| Loss | mean binary cross-entropy on logits |
| Optimiser | Adam, lr 3·10⁻⁴, β = (0.9, 0.999), ε = 10⁻⁸, no weight decay |
| Batch size, epochs | 256, 20 (fixed; no framework-specific early stopping) |
| Standardisation | z-score with training mean and population standard deviation (floor 10⁻⁶) |
| **Initial weights** | identical in every framework: drawn once per seed by `prepare.py` from U(−1/√fan_in, 1/√fan_in) for weights and biases, written to a file, loaded by each implementation |
| **Batch order** | identical in every framework: one permutation per epoch and seed, written to a file |
| Seeds | 0–4 (the seed changes the initial weights and the batch order) |
| CPU | one logical CPU (`taskset -c 0`), one thread per framework; fresh process per run |
| Threads | `OMP/MKL/OPENBLAS=1`, `torch.set_num_threads(1)`, TensorFlow intra/inter-op 1, Burn ndarray single-thread, JVM `-XX:ActiveProcessorCount=1 -XX:+UseSerialGC` |

Because initial weights and batch order are shared, the five implementations perform the same algorithm and should agree up to floating-point noise; any larger disagreement indicates a semantic difference (for example in the optimiser) and is reported.

## What is measured

* **Quality** – an evaluator independent of all frameworks (`evaluate.py`) reads the probabilities each implementation writes after **every** epoch for the validation, test and shifted sets; the epoch with the best validation AUROC is selected identically for all; AUROC, AUPRC, F1 (threshold maximising validation F1), Brier score on test and shifted sets.
* **Training cost** – wall-clock time of the training steps only (batch construction, forward, backward, optimiser step); per-epoch evaluation is excluded. Peak resident memory of the process (including the framework) and import time.
* **Serving cost** – single-row inference latency (p50, p99 over 3 000 calls) and batch throughput (4 096 rows) of the trained network; model size.
* **Footprint** – size of the installed framework or of the compiled binary.

## Not controlled

Kernels and memory layout differ between frameworks (BLAS, matrixmultiply, hand-written loops); that difference is part of what is measured.
Burn's ndarray backend, NumPy's OpenBLAS, PyTorch's MKL/oneDNN and TensorFlow's Eigen use different libraries. The Java and NumPy implementations are written for this study and are not tuned.
