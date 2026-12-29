"""Gaze controllers that turn late, noisy detections into head commands.

A detection says "the face was (dyaw, dpitch) away from where you were looking
when the frame was captured". By the time it arrives, the head and the person
have both moved. The four controllers differ only in how they deal with that.
"""

from __future__ import annotations

from collections import deque

import numpy as np

MAX_SPEED = 200.0  # deg/s, shared safety limit


class PoseHistory:
    """Time-stamped head angles, so a detection can be matched to its frame."""

    def __init__(self, seconds: float = 3.0):
        self.seconds = seconds
        self._items: deque[tuple[float, np.ndarray]] = deque()

    def add(self, t: float, angle: np.ndarray) -> None:
        self._items.append((t, np.array(angle, float)))
        while self._items and t - self._items[0][0] > self.seconds:
            self._items.popleft()

    def at(self, t: float) -> np.ndarray:
        if not self._items:
            return np.zeros(2)
        times = [item[0] for item in self._items]
        return np.array(
            [np.interp(t, times, [item[1][axis] for item in self._items]) for axis in (0, 1)]
        )


class GazeController:
    name = "base"
    label = "base"

    def __init__(self):
        self.history = PoseHistory()
        self.goal = np.zeros(2)
        self.output = np.zeros(2)

    def sense(self, t: float, measured_angle: np.ndarray) -> None:
        """Feed proprioception every control tick."""
        self.history.add(t, measured_angle)

    def observe(self, error: np.ndarray, captured_at: float, now: float) -> None:
        raise NotImplementedError

    def target(self, now: float) -> np.ndarray:
        return self.goal

    def command(self, now: float, dt: float) -> np.ndarray:
        step = np.clip(self.target(now) - self.output, -MAX_SPEED * dt, MAX_SPEED * dt)
        self.output = self.output + step
        return self.output


class Still(GazeController):
    """Never move. The floor any tracker has to beat to be worth running."""

    name = "still"
    label = "Stay still (baseline)"

    def observe(self, error, captured_at, now):
        pass


class Naive(GazeController):
    """Add the detected offset to wherever the head is now (ignores latency)."""

    name = "naive"
    label = "Naive (ignores latency)"

    def __init__(self, gain: float = 1.0):
        super().__init__()
        self.gain = gain

    def observe(self, error, captured_at, now):
        self.goal = self.history.at(now) + self.gain * np.asarray(error)


class Stamped(GazeController):
    """Add the offset to where the head was when the frame was captured."""

    name = "stamped"
    label = "Pose-stamped"

    def observe(self, error, captured_at, now):
        self.goal = self.history.at(captured_at) + np.asarray(error)


class Smoothed(GazeController):
    """Pose-stamped, followed by an exponential low-pass filter."""

    name = "smoothed"
    label = "Pose-stamped + smoothing"

    def __init__(self, alpha: float = 0.5):
        super().__init__()
        self.alpha = alpha

    def observe(self, error, captured_at, now):
        world = self.history.at(captured_at) + np.asarray(error)
        self.goal = self.goal + self.alpha * (world - self.goal)


class Predictive(GazeController):
    """Pose-stamped, plus a constant-velocity Kalman filter that looks ahead."""

    name = "predictive"
    label = "Pose-stamped + Kalman prediction"

    def __init__(self, accel: float = 320.0, lead: float = 1.0, noise: float = 1.0):
        super().__init__()
        self.accel = accel  # process noise: how hard the person may accelerate, deg/s^2
        self.lead = lead  # fraction of the observed delay to extrapolate over
        self.noise = noise
        self.state = None  # [[yaw, pitch], [yaw rate, pitch rate]]
        self.cov = np.diag([25.0, 400.0])
        self.stamp = 0.0
        self.delay = 0.0

    def observe(self, error, captured_at, now):
        z = self.history.at(captured_at) + np.asarray(error)
        self.delay = now - captured_at
        if self.state is None or captured_at - self.stamp > 1.0:
            self.state = np.array([z, [0.0, 0.0]])
            self.cov = np.diag([self.noise**2, 400.0])
            self.stamp = captured_at
            return
        dt = max(captured_at - self.stamp, 1e-3)
        f = np.array([[1.0, dt], [0.0, 1.0]])
        q = self.accel**2 * np.array([[dt**4 / 4, dt**3 / 2], [dt**3 / 2, dt**2]])
        state = f @ self.state
        cov = f @ self.cov @ f.T + q
        gain = cov[:, 0] / (cov[0, 0] + self.noise**2)
        self.state = state + np.outer(gain, z - state[0])
        self.cov = cov - np.outer(gain, cov[0])
        self.stamp = captured_at

    def target(self, now):
        if self.state is None:
            return self.goal
        # Stop extrapolating if the detections dry up.
        horizon = min(self.lead * self.delay + (now - self.stamp - self.delay), 1.0)
        return self.state[0] + self.state[1] * max(horizon, 0.0)


CONTROLLERS = {c.name: c for c in (Still, Naive, Stamped, Smoothed, Predictive)}
