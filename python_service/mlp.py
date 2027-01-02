"""Dense ReLU network on standardised features (the second model family), evaluated with NumPy in float64.

The export stores the weights as [input][output] matrices, the same layout the Rust and Java services use."""
import math

import numpy as np


class MlpNet:
    def __init__(self, net: dict):
        self.mean = np.array(net["mean"], dtype=np.float64)
        self.std = np.array(net["std"], dtype=np.float64)
        self.layers = [(np.array(L["wt"], dtype=np.float64).reshape(L["n_in"], L["n_out"]), np.array(L["b"], dtype=np.float64)) for L in net["layers"]]
        self.out_scale = float(net["out_scale"])
        self.logistic = net["objective"] == "binary:logistic"

    def __call__(self, x: np.ndarray) -> float:
        """x: (1, n_features) float32 -> probability (classifier) or value (regressor)."""
        a = (x.astype(np.float64) - self.mean) / self.std
        last = len(self.layers) - 1
        for i, (wt, b) in enumerate(self.layers):
            a = a @ wt + b
            if i < last:
                np.maximum(a, 0.0, out=a)
        m = float(a[0, 0]) * self.out_scale
        return 1.0 / (1.0 + math.exp(-m)) if self.logistic else m
