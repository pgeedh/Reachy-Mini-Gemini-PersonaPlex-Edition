"""Turn the raw trial CSVs into tables and figures.

    python research/analyze.py
"""

from __future__ import annotations

import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = Path(__file__).parent
RESULTS = HERE / "results"
FIGURES = HERE / "figures"
NAMES = {
    "still": ("Stay still (baseline)", "#7f7f7f", "x"),
    "naive": ("Naive (ignores latency)", "#d62728", "o"),
    "stamped": ("Pose-stamped", "#1f77b4", "s"),
    "smoothed": ("Pose-stamped + smoothing", "#2ca02c", "^"),
    "predictive": ("Pose-stamped + Kalman prediction", "#9467bd", "D"),
}
SCENARIOS = {"smooth": "Smoothly moving person", "jumps": "Person who jumps between spots"}


def load(name: str) -> list[dict]:
    with (RESULTS / name).open() as f:
        return list(csv.DictReader(f))


def interval(values, rng) -> tuple[float, float, float]:
    """Mean and 95% bootstrap confidence interval."""
    values = np.asarray(values)
    means = rng.choice(values, (4000, len(values))).mean(axis=1)
    return values.mean(), *np.percentile(means, [2.5, 97.5])


def pick(rows, metric, **where) -> list[float]:
    """Values of ``metric`` for matching rows, ordered by seed so they can be paired."""
    matched = [r for r in rows if all(r[k] == str(v) for k, v in where.items())]
    return [float(r[metric]) for r in sorted(matched, key=lambda r: int(r["seed"]))]


def plot(rows, metric, ylabel, filename, log=False):
    rng = np.random.default_rng(0)
    latencies = sorted({float(r["latency"]) for r in rows})
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), sharey=True)
    for ax, (scenario, title) in zip(axes, SCENARIOS.items()):
        for name, (label, colour, marker) in NAMES.items():
            stats = np.array(
                [
                    interval(
                        pick(rows, metric, controller=name, scenario=scenario, latency=latency), rng
                    )
                    for latency in latencies
                ]
            )
            x = np.array(latencies) * 1000
            ax.plot(x, stats[:, 0], marker=marker, color=colour, label=label, markersize=5)
            ax.fill_between(x, stats[:, 1], stats[:, 2], color=colour, alpha=0.18)
        ax.set_title(title)
        ax.set_xlabel("Perception latency (ms)")
        ax.set_xscale("symlog", linthresh=50)
        ax.set_xticks([0, 50, 100, 200, 400, 800, 1600], [0, 50, 100, 200, 400, 800, 1600])
        ax.grid(alpha=0.3)
        if log:
            ax.set_yscale("log")
    axes[0].set_ylabel(ylabel)
    axes[0].legend(frameon=False, fontsize=8)
    fig.tight_layout()
    FIGURES.mkdir(exist_ok=True)
    fig.savefig(FIGURES / filename, dpi=160)
    plt.close(fig)


def table(rows, metric, scenario) -> str:
    rng = np.random.default_rng(0)
    latencies = sorted({float(r["latency"]) for r in rows})
    lines = [
        "| Latency (ms) | " + " | ".join(label for label, _, _ in NAMES.values()) + " |",
        "|---:|" + "---:|" * len(NAMES),
    ]
    for latency in latencies:
        cells = []
        for name in NAMES:
            mean, low, high = interval(
                pick(rows, metric, controller=name, scenario=scenario, latency=latency), rng
            )
            cells.append(f"{mean:.1f} [{low:.1f}, {high:.1f}]")
        lines.append(f"| {latency * 1000:.0f} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def paired(rows, a: str, b: str) -> str:
    """Per-seed difference in mean error, a minus b (negative means a is better)."""
    rng = np.random.default_rng(0)
    lines = [
        "| Latency (ms) | Scenario | Difference (deg) | 95% CI | Seeds where first wins |",
        "|---:|---|---:|---:|---:|",
    ]
    for latency in sorted({float(r["latency"]) for r in rows}):
        for scenario in SCENARIOS:
            where = {"scenario": scenario, "latency": latency}
            diff = np.subtract(
                pick(rows, "mean_error_deg", controller=a, **where),
                pick(rows, "mean_error_deg", controller=b, **where),
            )
            mean, low, high = interval(diff, rng)
            lines.append(
                f"| {latency * 1000:.0f} | {scenario} | {mean:+.2f} | "
                f"[{low:+.2f}, {high:+.2f}] | {(diff < 0).sum()}/{len(diff)} |"
            )
    return "\n".join(lines)


def main() -> None:
    rows = load("trials.csv")
    plot(rows, "mean_error_deg", "Mean gaze error (deg)", "gaze_error.png")
    plot(rows, "on_target_pct", "Time within 10 deg of the person (%)", "on_target.png")
    plot(rows, "rms_jerk", "RMS head jerk (deg/s^3, log scale)", "jerk.png", log=True)

    out = ["# Result tables", "", "Mean over 30 held-out seeds with 95% bootstrap intervals.", ""]
    for metric, title in (
        ("mean_error_deg", "Mean gaze error (deg)"),
        ("on_target_pct", "Time on target (%)"),
    ):
        for scenario, label in SCENARIOS.items():
            out += [f"## {title}: {label.lower()}", "", table(rows, metric, scenario), ""]
    for a, b in (("stamped", "naive"), ("predictive", "stamped"), ("predictive", "smoothed")):
        out += [f"## Paired difference: {a} minus {b}", "", paired(rows, a, b), ""]

    if (RESULTS / "robustness.csv").exists():
        robust = load("robustness.csv")
        rng = np.random.default_rng(0)
        out += ["## Robustness: mean gaze error (deg), both scenarios pooled", ""]
        out += ["| Variant | Latency (ms) | " + " | ".join(NAMES) + " |"]
        out += ["|---|---:|" + "---:|" * len(NAMES)]
        for variant in sorted({r["variant"] for r in robust}):
            for latency in (0.1, 0.4, 0.8):
                cells = [
                    f"{interval(pick(robust, 'mean_error_deg', variant=variant, latency=latency, controller=c), rng)[0]:.1f}"
                    for c in NAMES
                ]
                out.append(f"| {variant} | {latency * 1000:.0f} | " + " | ".join(cells) + " |")
    (RESULTS / "TABLES.md").write_text("\n".join(out) + "\n")
    print("\n".join(out))


if __name__ == "__main__":
    main()
