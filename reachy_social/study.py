"""One trial of the gaze-latency study, run in MuJoCo physics."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np

from .gaze import CONTROLLERS
from .pose import Pose
from .sim import CONTROL_DT, SimRobot


@dataclass(frozen=True)
class Condition:
    controller: str
    latency: float  # s, from frame capture to detection available
    scenario: str  # "smooth" or "jumps"
    seed: int
    noise: float = 1.0  # deg, detection noise (standard deviation)
    frame_rate: float = 10.0  # Hz
    dropout: float = 0.05  # probability a frame yields no detection
    duration: float = 20.0  # s
    fov: tuple[float, float] = (35.0, 25.0)  # camera half-angles, deg


def trajectory(scenario: str, seed: int, duration: float) -> np.ndarray:
    """Ground-truth (yaw, pitch) of the person at every control tick, in degrees."""
    rng = np.random.default_rng([seed, 1])
    t = np.arange(0, duration + CONTROL_DT, CONTROL_DT)
    out = np.zeros((len(t), 2))
    limits = np.array([35.0, 12.0])
    if scenario == "smooth":
        for axis in range(2):
            weights = rng.dirichlet(np.ones(3))
            freq = rng.uniform(0.05, 0.4, 3)
            phase = rng.uniform(0, 2 * np.pi, 3)
            waves = np.sin(2 * np.pi * freq * t[:, None] + phase)
            out[:, axis] = limits[axis] * (waves @ weights)
        # Start in front of the robot and ease into the motion.
        out *= np.clip(t / 2.0, 0, 1)[:, None]
    elif scenario == "jumps":
        current, next_jump = np.zeros(2), 1.0
        for i, now in enumerate(t):
            if now >= next_jump:
                current = rng.uniform(-limits, limits)
                next_jump = now + rng.uniform(2.0, 4.0)
            out[i] = current
    else:
        raise ValueError(f"unknown scenario: {scenario}")
    return out


def run_trial(condition: Condition, robot: SimRobot, params: dict | None = None) -> dict:
    """Run one trial on ``robot`` (which is reset first) and return its metrics."""
    import mujoco

    mujoco.mj_resetData(robot.model, robot.data)
    robot.apply(Pose())
    for _ in range(25):
        robot.step()

    truth = trajectory(condition.scenario, condition.seed, condition.duration)
    # Noise is indexed by frame so that every controller sees the same draws.
    rng = np.random.default_rng([condition.seed, 2])
    frames = int(condition.duration * condition.frame_rate) + 2
    noise = rng.normal(0, condition.noise, (frames, 2))
    dropped = rng.random(frames) < condition.dropout

    controller = CONTROLLERS[condition.controller](**(params or {}))
    pending: deque = deque()  # (arrival time, capture time, error)
    frame, next_frame = 0, 0.0
    measured = np.zeros((len(truth), 2))

    for i, target in enumerate(truth):
        now = i * CONTROL_DT
        angle = robot.gaze()
        measured[i] = angle
        controller.sense(now, angle)

        if now >= next_frame - 1e-9:
            error = target - angle
            if np.all(np.abs(error) <= condition.fov) and not dropped[frame]:
                pending.append((now + condition.latency, now, error + noise[frame]))
            frame += 1
            next_frame = frame / condition.frame_rate

        while pending and pending[0][0] <= now + 1e-9:
            _, captured_at, error = pending.popleft()
            controller.observe(error, captured_at, now)

        yaw, pitch = controller.command(now, CONTROL_DT)
        robot.apply(Pose(yaw=yaw, pitch=pitch))
        robot.step()

    skip = int(2.0 / CONTROL_DT)  # ignore the initial acquisition
    diff = measured[skip:] - truth[skip:]
    distance = np.hypot(diff[:, 0], diff[:, 1])
    jerk = np.diff(measured[skip:], n=3, axis=0) / CONTROL_DT**3
    return {
        "mean_error_deg": float(distance.mean()),
        "p95_error_deg": float(np.percentile(distance, 95)),
        "on_target_pct": float(100 * (distance < 10).mean()),
        "in_view_pct": float(100 * np.all(np.abs(diff) <= condition.fov, axis=1).mean()),
        "rms_jerk": float(np.sqrt((jerk**2).sum(axis=1).mean())),
    }
