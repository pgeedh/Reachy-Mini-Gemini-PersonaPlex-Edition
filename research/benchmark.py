"""Gaze-latency benchmark: tune on development seeds, score on held-out seeds.

    python research/benchmark.py            # full study
    python research/benchmark.py --quick    # small smoke run
"""

from __future__ import annotations

import argparse
import csv
import json
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from itertools import product
from pathlib import Path

import numpy as np

from reachy_social.sim import SimRobot
from reachy_social.study import Condition, run_trial

HERE = Path(__file__).parent
LATENCIES = [0.0, 0.05, 0.1, 0.2, 0.4, 0.8, 1.6]
SCENARIOS = ["smooth", "jumps"]
DEV_SEEDS = range(1000, 1006)
TEST_SEEDS = range(30)

GRIDS = {
    "still": [{}],
    "naive": [{"gain": g} for g in (0.01, 0.02, 0.05, 0.1, 0.2, 0.35, 0.6, 1.0, 1.3)],
    "stamped": [{}],
    "smoothed": [{"alpha": a} for a in (0.2, 0.35, 0.5, 0.7, 1.0)],
    "predictive": [
        {"accel": a, "lead": k} for a, k in product((1.0, 5.0, 20.0, 80.0, 320.0, 1280.0), (0.0, 0.25, 0.5, 1.0, 1.5))
    ],
}

_robot: SimRobot | None = None


def _trial(job):
    global _robot
    if _robot is None:
        _robot = SimRobot(furnished=False)
    condition, params = job
    return run_trial(condition, _robot, params)


def tune(pool, latencies, seeds, duration) -> dict:
    """Pick, for each controller at each latency, the setting with the lowest dev error."""
    best = {}
    for name, grid in GRIDS.items():
        for latency in latencies:
            scores = []
            for params in grid:
                jobs = [
                    (Condition(name, latency, scenario, seed, duration=duration), params)
                    for scenario, seed in product(SCENARIOS, seeds)
                ]
                rows = list(pool.map(_trial, jobs))
                scores.append(np.mean([r["mean_error_deg"] for r in rows]))
            best[f"{name}@{latency}"] = grid[int(np.argmin(scores))]
        print(f"tuned {name}")
    return best


def evaluate(pool, params, latencies, seeds, duration, **overrides) -> list[dict]:
    jobs = []
    for name, latency, scenario, seed in product(GRIDS, latencies, SCENARIOS, seeds):
        condition = Condition(name, latency, scenario, seed, duration=duration)
        jobs.append((replace(condition, **overrides), params[f"{name}@{latency}"]))
    rows = pool.map(_trial, jobs, chunksize=4)
    return [asdict(c) | r for (c, _), r in zip(jobs, rows)]


def write_csv(rows: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--quick", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    out = args.out or HERE / ("results-quick" if args.quick else "results")
    latencies = [0.0, 0.4] if args.quick else LATENCIES
    dev, test = (DEV_SEEDS[:1], TEST_SEEDS[:2]) if args.quick else (DEV_SEEDS, TEST_SEEDS)
    duration = 6.0 if args.quick else 20.0

    with ProcessPoolExecutor(max_workers=max(1, (os.cpu_count() or 2) - 2)) as pool:
        params = tune(pool, latencies, dev, duration)
        out.mkdir(parents=True, exist_ok=True)
        (out / "tuned_params.json").write_text(json.dumps(params, indent=2) + "\n")
        write_csv(evaluate(pool, params, latencies, test, duration), out / "trials.csv")

        # Robustness: does the ranking survive noisier, slower detectors?
        if not args.quick:
            rows = []
            for label, override in {
                "noise_3deg": {"noise": 3.0},
                "frame_rate_3hz": {"frame_rate": 3.0},
                "dropout_30pct": {"dropout": 0.3},
            }.items():
                for row in evaluate(pool, params, [0.1, 0.4, 0.8], test, duration, **override):
                    rows.append({"variant": label} | row)
            write_csv(rows, out / "robustness.csv")
    print(f"results written to {out}")


if __name__ == "__main__":
    main()
