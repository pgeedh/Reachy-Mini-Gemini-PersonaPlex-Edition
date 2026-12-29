"""A small, robot-agnostic description of what the head and antennas should do."""

from __future__ import annotations

from dataclasses import astuple, dataclass

import numpy as np

CONTROL_DT = 0.02  # s: 50 Hz, the rate the real daemon uses

# Conservative limits for the real robot, in degrees and metres.
LIMITS = {
    "yaw": (-80, 80),
    "pitch": (-30, 30),
    "roll": (-25, 25),
    "z": (-0.02, 0.02),
    "left": (-170, 170),
    "right": (-170, 170),
    "body": (-90, 90),
}


@dataclass(frozen=True)
class Pose:
    """Head orientation (deg), height (m), antennas (deg) and body yaw (deg).

    Positive yaw looks to the robot's left, positive pitch looks down.
    """

    yaw: float = 0.0
    pitch: float = 0.0
    roll: float = 0.0
    z: float = 0.0
    left: float = 0.0
    right: float = 0.0
    body: float = 0.0

    def __add__(self, other: Pose) -> Pose:
        return Pose(*(a + b for a, b in zip(astuple(self), astuple(other))))

    def scaled(self, k: float) -> Pose:
        return Pose(*(a * k for a in astuple(self)))

    def clipped(self) -> Pose:
        return Pose(**{k: float(np.clip(getattr(self, k), *v)) for k, v in LIMITS.items()})

    def head_matrix(self) -> np.ndarray:
        from reachy_mini.utils import create_head_pose

        return create_head_pose(z=self.z, roll=self.roll, pitch=self.pitch, yaw=self.yaw)
