"""The interaction loop shared by the simulator, the web dashboard and the robot."""

from __future__ import annotations

import threading
from collections import deque

import numpy as np

from .dialogue import Brain, Reply
from .gaze import CONTROLLERS
from .motion import Animator
from .pose import CONTROL_DT, Pose
from .scene import HEAD_HEIGHT, object_position

FOV = np.array([35.0, 25.0])


def angles_to(position) -> np.ndarray:
    """(yaw, pitch) in degrees from the neutral head to a point in the robot frame."""
    x, y, z = np.asarray(position, float) - [0, 0, HEAD_HEIGHT]
    return np.rad2deg([np.arctan2(y, x), np.arctan2(-z, np.hypot(x, y))])


class Companion:
    """Decides the robot's pose every tick.

    The person ("you") is tracked through a gaze controller that receives
    detections, late and at a limited rate, exactly as in the study. Looking at
    a desk object overrides tracking for a few seconds.
    """

    def __init__(self, brain: Brain | None = None, controller: str = "stamped", seed=None):
        self.brain = brain or Brain(seed=seed)
        self.animator = Animator(seed)
        self.lock = threading.RLock()
        self.time = 0.0
        self.latency = 0.2
        self.frame_rate = 10.0
        self.fov = FOV  # half-angles the simulated camera can see, deg
        self.focus = "you"
        self.focus_until = 0.0
        self.set_controller(controller)
        self._pending: deque = deque()
        self._next_frame = 0.0
        self.transcript: deque = deque(maxlen=50)

    def set_controller(self, name: str) -> None:
        if name not in CONTROLLERS:
            raise ValueError(f"unknown controller: {name}")
        with self.lock:
            self.controller = CONTROLLERS[name]()
            self.controller_name = name

    def hear(self, text: str, frame=None) -> Reply:
        # A slow model call must not freeze the motion loop, so think first, lock after.
        with self.lock:
            self.animator.play("listening")
        reply = self.brain.respond(text, frame)
        with self.lock:
            self.apply(reply)
            self.transcript.append({"you": text[:500], "reachy": reply.say})
        return reply

    def apply(self, reply: Reply) -> None:
        if reply.action == "sleep":
            self.animator.asleep = True
        elif reply.action == "wake" or self.animator.asleep:
            self.animator.asleep = False
        self.animator.play(reply.expression)
        if reply.look_at and reply.look_at != "you":
            self.look_at(reply.look_at)
        else:
            self.focus = "you"

    def look_at(self, name: str, seconds: float = 4.0) -> None:
        object_position(name)  # raises KeyError for unknown props
        self.focus, self.focus_until = name, self.time + seconds

    def detect(self, offset, captured_at: float) -> None:
        """Queue a detection: ``offset`` is the person's (yaw, pitch) from the view centre."""
        self._pending.append((captured_at + self.latency, captured_at, np.asarray(offset, float)))

    def tick(self, gaze, person=None, dt: float = CONTROL_DT) -> Pose:
        """Advance one control step.

        ``gaze`` is the measured head (yaw, pitch). ``person`` is the simulated
        visitor's position; leave it None when a real camera calls ``detect``.
        """
        with self.lock:
            self.time += dt
            now = self.time
            self.controller.sense(now, gaze)
            if person is not None and now >= self._next_frame:
                self._next_frame = now + 1.0 / self.frame_rate
                offset = angles_to(person) - gaze
                if np.all(np.abs(offset) <= self.fov):
                    self.detect(offset, now)
            while self._pending and self._pending[0][0] <= now:
                _, captured_at, offset = self._pending.popleft()
                if self.focus == "you" and not self.animator.asleep:
                    self.controller.observe(offset, captured_at, now)

            if self.focus != "you" and now >= self.focus_until:
                self.focus = "you"
            if self.focus == "you":
                yaw, pitch = self.controller.command(now, dt)
            else:
                goal = angles_to(object_position(self.focus))
                output = self.controller.output
                output += np.clip(goal - output, -120 * dt, 120 * dt)
                self.controller.goal = output.copy()
                self.controller.state = None  # forget the old motion estimate
                yaw, pitch = output
            body = float(np.clip(yaw * 0.35, -60, 60))
            return self.animator.step(dt, Pose(yaw=yaw, pitch=pitch, body=body))
