"""Export the MuJoCo desk scene to web/scene.glb and web/rig.json for the browser playground.

    python tools/export_web.py      (needs the "sim" and "assets" extras)

Meshes are heavily simplified. Stewart rods are left out and redrawn by the page.
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import fast_simplification
import mujoco
import numpy as np
import trimesh
from PIL import Image

from reachy_social.scene import ASSETS
from reachy_social.sim import SimRobot

OUT = Path(__file__).resolve().parents[1] / "web"
MAX_FACES = 14000  # per visible part; the outer shells must stay smooth
# Motors, screws and electronics sit inside the shells and are never seen.
HIDDEN = ("dc15_", "bts2_", "phs_", "b3b_", "stewart_", "mp01062", "5w_speaker", "bearing_", "arducam", "pp01102")


def group_of(model, body: int) -> str | None:
    name = model.body(body).name
    if name.startswith("stewart_link_rod"):
        return None
    if name == "xl_330":
        return "head"
    if name == "dc15_a01_horn_dummy_7":
        return "antR"
    if name == "dc15_a01_horn_dummy_8":
        return "antL"
    if name == "body_foot_3dprint" or name.startswith("prop_"):
        return "static"
    if name in ("visitor", "world"):
        return None
    return "yaw"


def mesh_in_world(model, data, geom: int) -> trimesh.Trimesh:
    mesh_id = model.geom_dataid[geom]
    v0, nv = model.mesh_vertadr[mesh_id], model.mesh_vertnum[mesh_id]
    f0, nf = model.mesh_faceadr[mesh_id], model.mesh_facenum[mesh_id]
    vertices = model.mesh_vert[v0 : v0 + nv] @ data.geom_xmat[geom].reshape(3, 3).T + data.geom_xpos[geom]
    return trimesh.Trimesh(vertices, model.mesh_face[f0 : f0 + nf], process=False)


def textured(model, data, geom: int, stem: str) -> trimesh.Trimesh:
    """Props keep their UVs, so read them from the converted OBJ and apply the geom transform."""
    source = trimesh.load(ASSETS / f"{stem}.obj", process=False)
    scale = float(np.ptp(mesh_in_world(model, data, geom).vertices, axis=0).max())
    body = model.geom_bodyid[geom]
    rotation = data.xmat[body].reshape(3, 3)
    factor = scale / float(np.ptp(source.vertices @ rotation.T, axis=0).max())
    mesh = trimesh.Trimesh(source.vertices * factor @ rotation.T + data.xpos[body], source.faces, process=False)
    image = Image.open(ASSETS / f"{stem}.png").convert("RGB")
    image.thumbnail((1024 if stem.startswith(("table", "dinosaur")) else 512,) * 2)
    if stem.startswith("table"):
        image = Image.eval(image, lambda p: min(255, int(p * 1.6)))
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=82)
    material = trimesh.visual.material.PBRMaterial(
        baseColorTexture=Image.open(buffer), metallicFactor=0.0, roughnessFactor=0.75, name=stem
    )
    mesh.visual = trimesh.visual.TextureVisuals(uv=source.visual.uv, material=material)
    return mesh


def main() -> None:
    robot = SimRobot()
    model, data = robot.model, robot.data
    mujoco.mj_forward(model, data)
    scene = trimesh.Scene()
    colours: dict[tuple, list] = {}
    for geom in range(model.ngeom):
        if model.geom_type[geom] != mujoco.mjtGeom.mjGEOM_MESH or model.geom_group[geom] == 3:
            continue
        group = group_of(model, model.geom_bodyid[geom])
        if group is None:
            continue
        body = model.body(model.geom_bodyid[geom]).name
        if body.startswith("prop_"):
            stem = model.mesh(model.geom_dataid[geom]).name
            scene.add_geometry(textured(model, data, geom, stem), node_name=f"static_{stem}", geom_name=stem)
            continue
        if model.mesh(model.geom_dataid[geom]).name.startswith(HIDDEN):
            continue
        material = model.geom_matid[geom]
        rgba = model.mat_rgba[material] if material >= 0 else model.geom_rgba[geom]
        mesh = mesh_in_world(model, data, geom)
        colours.setdefault((group, tuple(np.round(rgba, 2))), []).append(mesh)

    for i, ((group, rgba), parts) in enumerate(colours.items()):
        meshes = []
        for part in parts:
            part.merge_vertices()
            if len(part.faces) > MAX_FACES:
                v, f = fast_simplification.simplify(
                    np.asarray(part.vertices, np.float32), np.asarray(part.faces), target_count=MAX_FACES
                )
                part = trimesh.Trimesh(v, f, process=False)
            meshes.append(part)
        merged = trimesh.util.concatenate(meshes)
        merged.visual = trimesh.visual.TextureVisuals(
            material=trimesh.visual.material.PBRMaterial(
                baseColorFactor=(np.array(rgba) * 255).astype(np.uint8), metallicFactor=0.1, roughnessFactor=0.55, alphaMode="BLEND" if rgba[3] < 1 else "OPAQUE"
            )
        )
        scene.add_geometry(merged, node_name=f"{group}_{i}", geom_name=f"{group}_{i}")

    def pivot(joint: str) -> dict:
        j = model.joint(joint).id
        return {"anchor": data.xanchor[j].tolist(), "axis": data.xaxis[j].tolist()}

    rods = []
    for i in range(1, 7):
        rod_body = model.joint(f"passive_{i}").bodyid[0]
        upper = data.site_xpos[model.site(f"closing_{i}_2").id] if i < 6 else data.xanchor[model.joint("passive_7").id]
        rods.append({"lower": data.xpos[rod_body].tolist(), "upper": upper.tolist()})
    rig = {
        "head": data.site_xpos[model.site("head").id].tolist(),
        "antR": pivot("right_antenna"),
        "antL": pivot("left_antenna"),
        "rods": rods,
    }
    OUT.mkdir(exist_ok=True)
    scene.export(OUT / "scene.glb")
    (OUT / "rig.json").write_text(json.dumps(rig, indent=1) + "\n")
    faces = sum(len(g.faces) for g in scene.geometry.values())
    print(f"{faces} triangles, {(OUT / 'scene.glb').stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
