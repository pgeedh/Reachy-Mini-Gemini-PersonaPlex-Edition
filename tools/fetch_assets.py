"""Download the simulation props and convert them to MuJoCo-friendly OBJ + PNG.

Sources:
  * Poly Haven (https://polyhaven.com), CC0 1.0
  * Google Scanned Objects (MuJoCo port by Kevin Zakka), CC-BY 4.0

Usage: python tools/fetch_assets.py
"""

from __future__ import annotations

import io
import json
import shutil
import tempfile
import urllib.request
from pathlib import Path

import numpy as np
import trimesh
from PIL import Image

OUT = Path(__file__).resolve().parents[1] / "reachy_social" / "assets"
AGENT = {"User-Agent": "asset-fetcher/1.0"}

# name -> (Poly Haven id, texture size, face budget)
POLYHAVEN = {
    "table": ("round_wooden_table_02", 1024, 60000),
    "apple": ("food_apple_01", 512, 3000),
    "banana": ("bananas", 512, 4000),
    "croissant": ("croissant", 512, 4000),
    "duck": ("rubber_duck_toy", 512, 5000),
    "plant": ("potted_plant_04", 1024, 30000),
    "lamp": ("desk_lamp_arm_01", 512, 60000),
    "clock": ("alarm_clock_01", 512, 20000),
    "books": ("book_encyclopedia_set_01", 512, 4000),
}
GSO = {"dinosaur": "Schleich_Allosaurus"}
GSO_RAW = "https://raw.githubusercontent.com/kevinzakka/mujoco_scanned_objects/main/models"


def get(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=120) as r:
        return r.read()


def save_texture(image: Image.Image, path: Path, size: int) -> None:
    image = image.convert("RGB")
    image.thumbnail((size, size), Image.LANCZOS)
    image.save(path, optimize=True)


def simplify(mesh: trimesh.Trimesh, budget: int) -> trimesh.Trimesh:
    """Reduce the face count while carrying UVs over from the nearest original vertex."""
    if len(mesh.faces) <= budget:
        return mesh
    import fast_simplification
    from scipy.spatial import cKDTree

    uv = mesh.visual.uv
    verts, faces = fast_simplification.simplify(
        np.asarray(mesh.vertices, np.float32), np.asarray(mesh.faces), target_count=budget
    )
    _, nearest = cKDTree(mesh.vertices).query(verts)
    out = trimesh.Trimesh(verts, faces, process=False)
    out.visual = trimesh.visual.TextureVisuals(uv=uv[nearest])
    return out


def write_obj(mesh: trimesh.Trimesh, path: Path) -> None:
    lines = [f"v {x:.5f} {y:.5f} {z:.5f}" for x, y, z in mesh.vertices]
    lines += [f"vt {u:.5f} {v:.5f}" for u, v in mesh.visual.uv]
    lines += [f"f {a}/{a} {b}/{b} {c}/{c}" for a, b, c in mesh.faces + 1]
    path.write_text("\n".join(lines) + "\n")


def fetch_polyhaven(name: str, asset: str, size: int, budget: int, tmp: Path) -> dict:
    info = json.loads(get(f"https://api.polyhaven.com/files/{asset}"))["gltf"]["1k"]["gltf"]
    work = tmp / name
    work.mkdir()
    gltf = work / "model.gltf"
    gltf.write_bytes(get(info["url"]))
    for rel, entry in info["include"].items():
        target = (work / rel).resolve()
        if not target.is_relative_to(work.resolve()):
            raise ValueError(f"unsafe path in manifest: {rel}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(get(entry["url"]))

    scene = trimesh.load(gltf, force="scene")
    groups: dict[str, list] = {}
    textures: dict[str, Image.Image] = {}
    for node in scene.graph.nodes_geometry:
        transform, geom = scene.graph[node]
        mesh = scene.geometry[geom].copy()
        mesh.apply_transform(transform)
        material = mesh.visual.material
        image = getattr(material, "baseColorTexture", None)
        if image is None or "glass" in material.name.lower():
            continue  # MuJoCo would draw glass as an opaque slab
        groups.setdefault(material.name, []).append(mesh)
        textures[material.name] = image

    # glTF is Y-up, MuJoCo is Z-up. Recentre so the origin is the middle of the base.
    y_up_to_z_up = trimesh.transformations.rotation_matrix(np.pi / 2, [1, 0, 0])
    meshes = {}
    for key, parts in groups.items():
        uv = np.vstack([p.visual.uv for p in parts])
        merged = trimesh.util.concatenate(
            [trimesh.Trimesh(p.vertices, p.faces, process=False) for p in parts]
        )
        merged.visual = trimesh.visual.TextureVisuals(uv=uv)
        merged.apply_transform(y_up_to_z_up)
        meshes[key] = merged
    bounds = np.array([m.bounds for m in meshes.values()])
    low, high = bounds[:, 0].min(0), bounds[:, 1].max(0)
    shift = -np.array([(low[0] + high[0]) / 2, (low[1] + high[1]) / 2, low[2]])

    parts = []
    total = sum(len(m.faces) for m in meshes.values())
    for i, (key, mesh) in enumerate(sorted(meshes.items())):
        mesh.apply_translation(shift)
        mesh = simplify(mesh, max(200, budget * len(mesh.faces) // total))
        stem = f"{name}_{i}"
        write_obj(mesh, OUT / f"{stem}.obj")
        save_texture(textures[key], OUT / f"{stem}.png", size)
        parts.append(stem)
    return {
        "parts": parts,
        "size": [round(float(v), 4) for v in high - low],
        "source": f"https://polyhaven.com/a/{asset}",
        "license": "CC0-1.0",
    }


def fetch_gso(name: str, asset: str) -> dict:
    mesh = trimesh.load(
        io.BytesIO(get(f"{GSO_RAW}/{asset}/model.obj")), file_type="obj", process=False
    )
    texture = Image.open(io.BytesIO(get(f"{GSO_RAW}/{asset}/texture.png")))
    low, high = mesh.bounds
    mesh.apply_translation(-np.array([(low[0] + high[0]) / 2, (low[1] + high[1]) / 2, low[2]]))
    mesh = simplify(mesh, 8000)
    stem = f"{name}_0"
    write_obj(mesh, OUT / f"{stem}.obj")
    save_texture(texture, OUT / f"{stem}.png", 1024)
    return {
        "parts": [stem],
        "size": [round(float(v), 4) for v in high - low],
        "source": f"https://github.com/kevinzakka/mujoco_scanned_objects/tree/main/models/{asset}",
        "license": "CC-BY-4.0 (Google Scanned Objects, Google Research)",
    }


def main() -> None:
    shutil.rmtree(OUT, ignore_errors=True)
    OUT.mkdir(parents=True)
    manifest = {}
    with tempfile.TemporaryDirectory() as tmp:
        for name, (asset, size, budget) in POLYHAVEN.items():
            manifest[name] = fetch_polyhaven(name, asset, size, budget, Path(tmp))
            print(name, manifest[name]["size"], manifest[name]["parts"])
    for name, asset in GSO.items():
        manifest[name] = fetch_gso(name, asset)
        print(name, manifest[name]["size"])
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    main()
