"""Self-test figure with Unicode labels, math, fine strokes, and edge labels."""

import matplotlib.pyplot as plt
import numpy as np


def make_figure():
    x = np.linspace(0.0, 2.0 * np.pi, 240)
    figure, axes = plt.subplots(1, 2, figsize=(7.0, 4.5))
    figure.suptitle("Spectral response: α β γ, ±0.2 µm", fontsize=12)
    left, right = axes
    left.plot(x, np.sin(x), label="sin(θ)", linewidth=0.35)
    left.plot(x, np.cos(x), label="cos(θ)", linewidth=0.55)
    left.set_title("Trigonometric curves ≤ 1")
    left.set_xlabel("Angle θ (rad)")
    left.set_ylabel("Normalized intensity (a.u.)")
    left.legend(fontsize=8)
    left.grid(True, linewidth=0.25, alpha=0.35)
    right.plot(x, np.exp(-0.25 * x) * np.sin(3 * x), color="#c43c39", linewidth=0.45)
    right.set_title("Damped oscillation")
    right.set_xlabel("Time t (s)")
    right.set_ylabel("Amplitude $A e^{-t}$")
    right.text(0.03, 0.04, "near-edge annotation: Ω °C →", transform=right.transAxes, fontsize=9)
    figure.text(0.008, 0.985, "A", va="top", fontsize=9)
    return figure
