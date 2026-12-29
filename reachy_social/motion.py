"""Expressions and idle behaviour, layered on top of wherever the robot is looking.

Every expression is a list of (seconds, offset) keyframes blended with
minimum-jerk easing. Offsets are *added* to the gaze pose, so the robot can
nod or giggle without looking away from you.
"""

from __future__ import annotations

import math
import random

from .pose import Pose

P = Pose


def _wiggle(period: float, count: int, **amplitude) -> list[tuple[float, Pose]]:
    frames = []
    for i in range(count):
        sign = 1 if i % 2 == 0 else -1
        # Antennas mirror each other on the real robot, so opposite signs look symmetric.
        frames.append((period, P(**{k: v * sign for k, v in amplitude.items()})))
    return frames + [(period, P())]


EXPRESSIONS: dict[str, list[tuple[float, Pose]]] = {
    "nod": _wiggle(0.22, 4, pitch=11),
    "shake": _wiggle(0.22, 4, yaw=14),
    "happy": [(0.3, P(z=0.01, pitch=-10, left=45, right=-45)), (0.5, P(z=0.01, pitch=-8, left=30, right=-30)), (0.4, P())],
    "giggle": _wiggle(0.14, 6, roll=10, left=20, right=20),
    "dance": _wiggle(0.34, 8, roll=14, yaw=16, z=0.008, left=55, right=55, body=18),
    "wiggle": _wiggle(0.18, 6, body=14, left=30, right=30),
    "greet": [(0.35, P(pitch=-8, left=60, right=-60)), (0.2, P(pitch=8, left=20, right=-60)), (0.2, P(left=60, right=-20)), (0.4, P())],
    "curious": [(0.5, P(roll=16, pitch=-6, z=0.008, left=10, right=-45)), (0.9, P(roll=16, pitch=-6, z=0.008, left=10, right=-45)), (0.5, P())],
    "thinking": [(0.6, P(pitch=-13, roll=10, yaw=12, left=30, right=30)), (1.0, P(pitch=-13, roll=10, yaw=-6, left=45, right=15)), (0.6, P())],
    "listening": [(0.35, P(z=0.008, roll=6, left=-18, right=18)), (1.2, P(z=0.008, roll=6, left=-18, right=18)), (0.4, P())],
    "surprised": [(0.14, P(pitch=-18, z=0.016, left=20, right=-20)), (0.9, P(pitch=-15, z=0.014, left=10, right=-10)), (0.6, P())],
    "sad": [(1.0, P(pitch=22, z=-0.012, left=145, right=-145)), (1.3, P(pitch=24, roll=6, z=-0.012, left=150, right=-150)), (1.0, P())],
    "shy": [(0.6, P(yaw=-22, pitch=14, roll=-15, left=105, right=-105)), (0.5, P(yaw=-8, pitch=6, roll=-10, left=100, right=-100)), (0.5, P(yaw=-22, pitch=14, roll=-15, left=105, right=-105)), (0.7, P())],
    "proud": [(0.5, P(pitch=-16, z=0.015, left=25, right=-25)), (1.0, P(pitch=-16, z=0.015, yaw=10, left=25, right=-25)), (0.5, P())],
    "confused": [(0.4, P(roll=17, pitch=-5, left=40)), (0.5, P(roll=17, pitch=-5, left=40)), (0.5, P(roll=-17, pitch=-5, right=-40)), (0.5, P())],
    "sympathy": [(0.8, P(pitch=8, roll=13, z=-0.004, left=70, right=-70)), (1.4, P(pitch=10, roll=13, left=70, right=-70)), (0.8, P())],
    "no_idea": [(0.3, P(z=0.012, roll=12, left=75, right=-75)), (0.6, P(z=0.012, roll=12, left=75, right=-75)), (0.4, P())],
    "yawn": [(1.2, P(pitch=-22, z=0.012, left=120, right=-120)), (0.8, P(pitch=-22, roll=8, z=0.012, left=130, right=-130)), (1.0, P())],
}

MAX_ANTENNA_SPEED = 500.0  # deg/s average over a move
SLEEP = P(pitch=26, z=-0.018, left=160, right=-160)


def min_jerk(u: float) -> float:
    u = min(max(u, 0.0), 1.0)
    return u**3 * (10 - 15 * u + 6 * u**2)


def blend(a: Pose, b: Pose, u: float) -> Pose:
    s = min_jerk(u)
    return a.scaled(1 - s) + b.scaled(s)


class Animator:
    """Plays one expression at a time over a gentle breathing motion."""

    def __init__(self, seed: int | None = None):
        self.rng = random.Random(seed)
        self.current: str | None = None
        self.asleep = False
        self._frames: list[tuple[float, Pose]] = []
        self._origin = Pose()
        self._elapsed = 0.0
        self._offset = Pose()
        self._clock = 0.0
        self._rest = 0.0  # 0 awake, 1 fully asleep
        self._next_flick = 3.0

    def play(self, name: str) -> bool:
        if name not in EXPRESSIONS:
            return False
        self.current = name
        self._frames = list(EXPRESSIONS[name])
        self._origin = self._offset  # start from where we are, so interrupts stay smooth
        # Stretch the first move if the interrupted pose is far away.
        length, goal = self._frames[0]
        swing = max(abs(goal.left - self._origin.left), abs(goal.right - self._origin.right))
        self._frames[0] = (max(length, swing / MAX_ANTENNA_SPEED), goal)
        self._elapsed = 0.0
        return True

    def duration(self, name: str) -> float:
        return sum(t for t, _ in EXPRESSIONS[name])

    def step(self, dt: float, gaze: Pose) -> Pose:
        self._clock += dt
        if self._frames:
            length, goal = self._frames[0]
            self._elapsed += dt
            self._offset = blend(self._origin, goal, self._elapsed / length)
            if self._elapsed >= length:
                self._origin, self._offset, self._elapsed = goal, goal, 0.0
                self._frames.pop(0)
        else:
            self.current = None

        self._rest += (float(self.asleep) - self._rest) * min(1.0, 2.0 * dt)
        slow = 0.25 if not self.asleep else 0.15
        breath = math.sin(2 * math.pi * slow * self._clock)
        idle = Pose(z=0.0025 * breath, pitch=1.2 * breath, left=4 * breath, right=-4 * breath)
        if not self.asleep and self._clock >= self._next_flick:
            self._next_flick = self._clock + self.rng.uniform(4, 9)
            if not self._frames:
                side = self.rng.choice([{"left": 25.0}, {"right": -25.0}])
                self._frames = [(0.12, Pose(**side)), (0.25, Pose())]
                self._origin, self._elapsed = self._offset, 0.0

        awake = gaze + self._offset
        pose = awake.scaled(1 - self._rest) + SLEEP.scaled(self._rest)
        return (pose + idle).clipped()
