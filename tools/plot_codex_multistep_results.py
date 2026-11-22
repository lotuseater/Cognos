#!/usr/bin/env python3
"""Plot every paired cost difference, without averaging away repetitions."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metrics", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data = json.loads(args.metrics.read_text())
    scenarios = {"graph_snapshot_query": "Graph", "working_memory_batch": "Memory",
                 "field_sync": "Sync", "lease_workflows": "Leases"}
    names = {"graphify": "Graphify", "serena": "Serena", "evidence": "Evidence ledger",
             "structured": "Structured pipeline"}
    colors = ["#246aa4", "#7560a7", "#ba6b2d", "#287f71"]
    labels, tokens, seconds, row_colors = [], [], [], []
    for index, contrast in enumerate(data["paired_contrasts"]):
        assert len(contrast["pairs"]) == 4
        for pair in contrast["pairs"]:
            label = f"{names[contrast['treatment']]} · {scenarios[pair['scenario']]} {pair['replicate']}"
            if contrast["treatment"] == "serena" and pair["scenario"] == "working_memory_batch" and pair["replicate"] == 2:
                label += " *"
            labels.append(label)
            tokens.append(pair["authored_output_token_delta"])
            seconds.append(pair["elapsed_seconds_delta"])
            row_colors.append(colors[index])
    assert len(labels) == 16
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10})
    fig, axes = plt.subplots(1, 2, figsize=(12, 7.6), sharey=True,
                             gridspec_kw={"width_ratios": [1.25, 1]})
    positions = list(range(len(labels)))
    for ax, values, title, limits in zip(
            axes, (tokens, seconds), ("Recorded authored-output tokens", "Summed task seconds"),
            ((-850, 2700), (-64, 81))):
        ax.axvline(0, color="#707070", linewidth=1)
        for y, value, color in zip(positions, values, row_colors):
            ax.plot([0, value], [y, y], color=color, alpha=0.4, linewidth=2)
            ax.scatter(value, y, color=color, s=35, zorder=3)
            formatted = f"{value:+,.0f}" if ax is axes[0] else f"{value:+.1f}"
            ax.annotate(formatted, (value, y), xytext=(7 if value >= 0 else -7, 0),
                        textcoords="offset points", va="center", ha="left" if value >= 0 else "right", fontsize=9)
        for boundary in (3.5, 7.5, 11.5):
            ax.axhline(boundary, color="#dddddd", linewidth=0.8)
        ax.set_xlim(*limits)
        ax.set_title(title, loc="left", fontsize=11, pad=12)
        ax.grid(axis="x", alpha=0.14)
        ax.tick_params(axis="both", length=0)
        for spine in ax.spines.values():
            spine.set_visible(False)
        ax.set_xlabel("Treatment − comparison; negative means lower", fontsize=9, labelpad=10)
    axes[0].set_yticks(positions, labels)
    axes[0].invert_yaxis()
    fig.suptitle("Cost differences vary across tasks and repetitions", x=0.02, ha="left", fontsize=16, weight="bold", y=0.98)
    fig.text(0.02, 0.925, "Every paired result is shown. All 24 primary final implementations passed the frozen functional checks.", fontsize=10)
    fig.subplots_adjust(left=0.265, right=0.97, top=0.845, bottom=0.19, wspace=0.23)
    fig.text(0.02, 0.095, "Navigation compares each tool/workflow with ordinary Codex. Structured pipelines compare with generic continuation\nand charge draft + failed note + continuation. All eight primary note writers delivered no note; successful note benefit is untested.", fontsize=9, linespacing=1.5)
    fig.text(0.02, 0.035, "* Serena Memory 2 left an undeclared database file. Counts use tiktoken 0.12.0 / o200k_base on recorded payloads,\nnot native model usage. Four pairs per comparison come from only two distinct scenarios; no significance claim.", fontsize=8.5, color="#444444", linespacing=1.5)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(args.output, dpi=180, facecolor="white")
    fig.savefig(args.output.with_suffix(".svg"), facecolor="white")
    print(args.output)


if __name__ == "__main__":
    main()
