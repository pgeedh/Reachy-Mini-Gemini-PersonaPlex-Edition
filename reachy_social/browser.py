"""The companion as it runs inside a web page (Pyodide): no MuJoCo, no robot SDK.

The same dialogue, gaze and expression code as on the robot, with the motors
replaced by a first-order lag. It is a behaviour demo, not a physics simulation.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict

import numpy as np

from .companion import Companion
from .dialogue import Brain
from .gaze import CONTROLLERS
from .motion import EXPRESSIONS
from .pose import CONTROL_DT, Pose

SERVO_TAU = 0.08  # s, roughly how quickly the simulated head follows a command
VISITOR_DISTANCE = 0.55  # m
VISITOR_HEIGHT = 0.36  # m


class Playground:
    def __init__(self, seed: int | None = None):
        self.companion = Companion(Brain(seed=seed), seed=seed)
        self.companion.latency = 0.2
        # Wide-angle on purpose, so a visitor moved quickly is not simply lost.
        self.companion.fov = np.array([90.0, 45.0])
        self.pose = Pose()

    def step(self, visitor_yaw: float) -> str:
        """One 50 Hz tick. Returns the pose and status as JSON."""
        yaw = math.radians(visitor_yaw)
        person = np.array(
            [VISITOR_DISTANCE * math.cos(yaw), VISITOR_DISTANCE * math.sin(yaw), VISITOR_HEIGHT]
        )
        gaze = np.array([self.pose.yaw, self.pose.pitch])
        goal = self.companion.tick(gaze, person)
        k = 1 - math.exp(-CONTROL_DT / SERVO_TAU)
        self.pose = self.pose.scaled(1 - k) + goal.scaled(k)
        return json.dumps(
            asdict(self.pose) | {"focus": self.companion.focus, "asleep": self.companion.animator.asleep}
        )

    def say(self, text: str) -> str:
        return json.dumps(asdict(self.companion.hear(text)))

    def express(self, name: str) -> None:
        self.companion.animator.play(name)

    def configure(self, controller: str, latency_ms: float) -> None:
        if controller != self.companion.controller_name:
            self.companion.set_controller(controller)
        self.companion.latency = latency_ms / 1000

    def options(self) -> str:
        return json.dumps(
            {"expressions": list(EXPRESSIONS), "controllers": {k: v.label for k, v in CONTROLLERS.items()}}
        )
