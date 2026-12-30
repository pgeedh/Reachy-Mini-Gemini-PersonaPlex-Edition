"""Build the MuJoCo scene: the official Reachy Mini model plus a furnished desk.

The robot comes from the installed ``reachy_mini`` package, so nothing inside
site-packages is edited and the scene is fully reproducible from this repo.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    import mujoco

ASSETS = Path(__file__).parent / "assets"

# name -> (x, y, scale, yaw in degrees). The robot sits at the origin facing +x.
LAYOUT = {
    "dinosaur": (0.25, 0.15, 1.0, 200),
    "apple": (0.27, -0.05, 0.75, 0),
    "banana": (0.22, -0.20, 0.28, 60),
    "croissant": (0.31, 0.05, 0.60, 100),
    "duck": (0.12, 0.27, 0.34, 130),
    "books": (-0.07, -0.30, 0.45, 20),
    "plant": (0.07, -0.36, 0.85, 0),
    "lamp": (-0.16, 0.27, 0.45, -60),
    "clock": (0.02, 0.36, 0.75, -110),
}
HEAD_HEIGHT = 0.177  # neutral head site above the robot base, metres
TABLE_SCALE = 1.15


@lru_cache(maxsize=1)
def manifest() -> dict:
    return json.loads((ASSETS / "manifest.json").read_text())


def object_position(name: str) -> np.ndarray:
    """Approximate centre of a prop, used as a gaze target."""
    x, y, scale, _ = LAYOUT[name]
    return np.array([x, y, manifest()[name]["size"][2] * scale / 2])


def _add_prop(spec, name: str, pos, scale: float, yaw: float) -> None:
    import mujoco

    body = spec.worldbody.add_body(name=f"prop_{name}", pos=pos)
    half = np.deg2rad(yaw) / 2
    body.quat = [np.cos(half), 0, 0, np.sin(half)]
    for stem in manifest()[name]["parts"]:
        spec.add_texture(
            name=stem, type=mujoco.mjtTexture.mjTEXTURE_2D, file=str(ASSETS / f"{stem}.png")
        )
        material = spec.add_material(name=stem, specular=0.25, shininess=0.4)
        if name == "table":
            material.rgba = [1.7, 1.55, 1.4, 1]
        textures = list(material.textures)
        textures[mujoco.mjtTextureRole.mjTEXROLE_RGB] = stem
        material.textures = textures
        spec.add_mesh(name=stem, file=str(ASSETS / f"{stem}.obj"), scale=[scale] * 3)
        body.add_geom(
            type=mujoco.mjtGeom.mjGEOM_MESH,
            meshname=stem,
            material=stem,
            contype=0,
            conaffinity=0,
            group=1,
        )


def build_model(furnished: bool = True) -> mujoco.MjModel:
    """Compile the robot model, with the desk scene unless ``furnished`` is False."""
    import mujoco
    import reachy_mini

    robot_mjcf = Path(reachy_mini.__file__).parent / "descriptions/reachy_mini/mjcf"
    spec = mujoco.MjSpec.from_file(str(robot_mjcf / "reachy_mini.xml"))
    # The robot's own mesh paths are relative to its asset folder. Make them
    # absolute so that our prop files can live somewhere else.
    for mesh in spec.meshes:
        if mesh.file:
            mesh.file = str(robot_mjcf / "assets" / mesh.file)
    spec.meshdir = ""
    spec.visual.global_.offwidth = 1920
    spec.visual.global_.offheight = 1080
    spec.visual.quality.offsamples = 8
    spec.visual.quality.shadowsize = 4096
    spec.visual.headlight.ambient = [0.28, 0.27, 0.26]
    spec.visual.headlight.diffuse = [0.25, 0.25, 0.25]
    spec.visual.headlight.specular = [0, 0, 0]

    if furnished:
        spec.add_texture(
            name="sky",
            type=mujoco.mjtTexture.mjTEXTURE_SKYBOX,
            builtin=mujoco.mjtBuiltin.mjBUILTIN_GRADIENT,
            rgb1=[0.93, 0.90, 0.85],
            rgb2=[0.55, 0.58, 0.64],
            width=512,
            height=3072,
        )
        world = spec.worldbody
        table_height = manifest()["table"]["size"][2] * TABLE_SCALE
        _add_prop(spec, "table", [0.08, 0, -table_height], TABLE_SCALE, 0)
        for name, (x, y, scale, yaw) in LAYOUT.items():
            _add_prop(spec, name, [x, y, 0.0], scale, yaw)
        world.add_geom(
            type=mujoco.mjtGeom.mjGEOM_PLANE,
            size=[3, 3, 0.1],
            pos=[0, 0, -table_height],
            rgba=[0.72, 0.66, 0.58, 1],
            contype=0,
            conaffinity=0,
        )
        world.add_light(pos=[0.9, 0.7, 1.3], dir=[-0.55, -0.45, -0.7], diffuse=[0.55, 0.50, 0.44])
        world.add_light(
            pos=[0.5, -1.0, 0.8],
            dir=[-0.35, 0.75, -0.5],
            diffuse=[0.22, 0.25, 0.32],
            castshadow=False,
        )
        visitor = world.add_body(name="visitor", mocap=True, pos=[0.8, 0, 0.35])
        visitor.add_geom(
            type=mujoco.mjtGeom.mjGEOM_SPHERE,
            size=[0.018, 0, 0],
            rgba=[1.0, 0.55, 0.2, 0.9],
            contype=0,
            conaffinity=0,
            group=2,
        )

    model = spec.compile()
    model.opt.timestep = 0.002
    # Nothing in this project depends on contact forces; the head is position controlled.
    model.opt.disableflags |= mujoco.mjtDisableBit.mjDSBL_CONTACT
    return model
