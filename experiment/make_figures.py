#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_figures.py -- figures for the individual report.

Reads results/benchmark.json and draws two figures:

  fig1_coverage.png   amount coverage by report and method (bar), showing
                      where the inherited column structure collapses
  fig2_integrity.png  row integrity by report and method (bar, log-ish),
                      showing where a recovered column structure costs rows

Both are derived from measured output only; nothing is entered by hand.
"""

from __future__ import annotations

import argparse
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

METHOD_LABEL = {
    "inherited": "M0 inherited (lines)",
    "text-only": "M0b text/text",
    "adaptive": "M1 adaptive",
    "adaptive+derived": "M2 adaptive+derived",
}
COLORS = {
    "inherited": "#c0392b",
    "text-only": "#e08b3c",
    "adaptive": "#2980b9",
    "adaptive+derived": "#27ae60",
}


def load(results_dir):
    with open(os.path.join(results_dir, "benchmark.json"), encoding="utf-8") as fh:
        return json.load(fh)


def draw(rep, key, ylabel, title, path, reference_line=None, ylim=None):
    reports = [r for r in rep["reports"] if not r.get("missing")]
    labels = [r["label"].replace(" (in-domain)", "*") for r in reports]
    methods = rep["methods"]
    n = len(methods)
    width = 0.8 / n
    fig, ax = plt.subplots(figsize=(8.4, 4.0))
    for i, m in enumerate(methods):
        vals = [r["methods"][m][key] or 0 for r in reports]
        xs = [j + (i - (n - 1) / 2) * width for j in range(len(reports))]
        ax.bar(xs, vals, width=width, label=METHOD_LABEL[m],
               color=COLORS[m], edgecolor="white", linewidth=0.6)
    if reference_line is not None:
        ax.axhline(reference_line, color="#555", linestyle="--", linewidth=1)
    ax.set_xticks(range(len(reports)))
    ax.set_xticklabels(labels, fontsize=8.5)
    ax.set_ylabel(ylabel, fontsize=9)
    ax.set_title(title, fontsize=10, loc="left")
    ax.legend(fontsize=8, ncol=4, frameon=False, loc="upper center",
              bbox_to_anchor=(0.5, -0.13))
    ax.spines[["top", "right"]].set_visible(False)
    if ylim:
        ax.set_ylim(*ylim)
    ax.grid(axis="y", alpha=0.25, linewidth=0.6)
    ax.set_axisbelow(True)
    fig.tight_layout()
    fig.savefig(path, dpi=200)
    plt.close(fig)
    return path


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default="results")
    ap.add_argument("--out", default="figures")
    args = ap.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    rep = load(args.results)

    p1 = draw(rep, "coverage_mean",
              "share of page amounts inside the grid",
              "Figure 1. Amount coverage by report and method (1.0 = every amount captured)",
              os.path.join(args.out, "fig1_coverage.png"),
              reference_line=0.98, ylim=(0, 1.08))
    p2 = draw(rep, "row_integrity_mean",
              "rows / printed text lines",
              "Figure 2. Row integrity by report and method (1.0 = one row per printed line)",
              os.path.join(args.out, "fig2_integrity.png"),
              reference_line=1.0, ylim=(0, 2.2))
    print("wrote", p1)
    print("wrote", p2)


if __name__ == "__main__":
    main()
