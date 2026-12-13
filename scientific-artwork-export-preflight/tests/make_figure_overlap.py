"""Negative control: introduce an unresolved Figure/axis-label collision."""

from make_figure_demo import make_figure as make_base_figure


def make_figure():
    figure = make_base_figure()
    figure.text(0.008, 0.50, "Extended vertical label", rotation=90, va="center", fontsize=9)
    return figure
