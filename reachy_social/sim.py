"""Physics simulation of Reachy Mini driven through its official inverse kinematics."""

from __future__ import annotations

import mujoco
import numpy as np
from reachy_mini.kinematics.analytical_kinematics import AnalyticalKinematics

from .pose import Pose
from .scene import build_model

CONTROL_DT = 0.02  # 50 Hz, the rate the real daemon uses


class SimRobot:
    """The same ``apply`` / ``step`` interface as the hardware backend."""

    def __init__(self, furnished: bool = True, model: mujoco.MjModel | None = None):
        self.model = model if model is not None else build_model(furnished)
        self.data = mujoco.MjData(self.model)
        self.kinematics = AnalyticalKinematics()
        self._head_site = self.model.site("head").id
        self._renderers: dict[tuple[int, int], mujoco.Renderer] = {}
        self.apply(Pose())
        for _ in range(25):
            self.step()

    def apply(self, pose: Pose) -> None:
        pose = pose.clipped()
        joints = self.kinematics.ik(pose.head_matrix(), body_yaw=np.deg2rad(pose.body))
        if np.all(np.isfinite(joints)):
            self.data.ctrl[:7] = joints
        # Actuator order in the model is (right, left) with flipped sign.
        self.data.ctrl[7:9] = -np.deg2rad([pose.right, pose.left])

    def step(self, dt: float = CONTROL_DT) -> None:
        for _ in range(round(dt / self.model.opt.timestep)):
            mujoco.mj_step(self.model, self.data)

    @property
    def time(self) -> float:
        return float(self.data.time)

    def gaze(self) -> np.ndarray:
        """Where the head is actually pointing, as (yaw, pitch) in degrees."""
        forward = self.data.site_xmat[self._head_site].reshape(3, 3)[:, 0]
        return np.rad2deg(
            [np.arctan2(forward[1], forward[0]), -np.arcsin(np.clip(forward[2], -1, 1))]
        )

    def set_visitor(self, position) -> None:
        body = self.model.body("visitor").mocapid[0]
        self.data.mocap_pos[body] = position

    def render(self, width: int = 960, height: int = 540, camera=None) -> np.ndarray:
        """Return an RGB frame. ``camera`` is a name, an MjvCamera or None for the hero view."""
        key = (width, height)
        if key not in self._renderers:
            self._renderers[key] = mujoco.Renderer(self.model, height=height, width=width)
        renderer = self._renderers[key]
        renderer.update_scene(self.data, camera if camera is not None else hero_camera())
        return renderer.render()

    def close(self) -> None:
        for renderer in self._renderers.values():
            renderer.close()
        self._renderers.clear()


def hero_camera(azimuth: float = 165, elevation: float = -20, distance: float = 0.95):
    camera = mujoco.MjvCamera()
    camera.lookat[:] = [0.06, 0.0, 0.09]
    camera.azimuth, camera.elevation, camera.distance = azimuth, elevation, distance
    return camera
