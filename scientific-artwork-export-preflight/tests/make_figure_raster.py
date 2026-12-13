"""Figure with a deliberately small native raster array for DPI truthfulness tests."""

import matplotlib.pyplot as plt
import numpy as np


def make_figure():
    figure, axis = plt.subplots(figsize=(5.0, 3.5))
    samples = np.linspace(0.0, 1.0, 64)
    image = np.outer(samples, samples[::-1])
    axis.imshow(image, cmap="viridis", origin="lower", interpolation="nearest")
    axis.set_title("Native raster: 64 × 64 samples")
    axis.set_xlabel("x coordinate")
    axis.set_ylabel("y coordinate")
    return figure
