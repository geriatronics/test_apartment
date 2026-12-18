#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = [
#     "usd-core>=25.5",
#     "numpy>=2",
#     "coacd>=1.0.5",
#     "pillow>=11",
#     "pymeshlab>=2023.12",
#     "mujoco==4.2.0",
#     "pyyaml>=6",
#     "scipy>=1.13",
# ]
# ///
# Copyright 2026 Technical University of Munich
# SPDX-License-Identifier: Apache-2.0
"""Convert the apartment's USD scene into a MuJoCo model.

The USD (usd/world.usda) stays the source; this script writes mujoco/apartment.xml and its
meshes under mujoco/assets/, and is rerun whenever the source or the rules below change.

Rules:
- Every rigid body of the USD becomes a body. Kinematic bodies are static (no joint); dynamic
  bodies attached by a revolute or prismatic joint become a child of the joint's other body with a
  hinge or slide joint; the remaining dynamic bodies (chairs, books) get a free joint.
- Visual meshes are written per material (one OBJ per mesh and material subset), in the body's
  frame, with their UVs. Heavy parts are simplified (quadric edge collapse that keeps the UVs),
  so the whole apartment stays in the hundreds of thousands of triangles. MuJoCo reads PNG (and KTX) only, so the JPEG textures are converted to
  PNG under mujoco/assets/textures/.
- Colliders: the USD's box and cylinder proxies become boxes and cylinders; mesh colliders become
  convex hulls (convexHull) or a convex decomposition (convexDecomposition, meshSimplification,
  sdf, none, every moving part, and any object whose hull would fill free space around it). An object with box or cylinder proxies collides with those
  only. Flat meshes (the wall faces) become thin boxes behind the face, cut around openings. The
  floor, which has no collider in the USD, gets one box.
- Bodies joined by a joint do not collide (UsdPhysics' default), nor do the moving parts of one
  piece of furniture; a moving part that overlaps static geometry in the USD's rest pose does not
  collide with that geometry either.
- Masses come from the USD; the inertia follows from the collision geometry.
- Visual meshes face outward: Coohom's stock meshes are partly inside out, which Omniverse hides
  by drawing both sides; Filament draws front faces only, so each closed part of a visual mesh
  whose volume comes out negative is turned around.
- The apartment stands in a hall: its ceiling is left out, and the hall's lights above it stand
  in for Coohom's ceiling lights.
- layout/apartment.yaml carries the real furnishing on top of Coohom's design: actors removed,
  moved or made movable (free joint), and furniture Coohom lacks as primitive placeholders.

    uv run tools/usd_to_mjcf.py            # from the repository root
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET

import coacd
import numpy as np
from layout_shapes import box_mesh, kitchen_parts, placeholder_boxes
from pxr import Gf, Usd, UsdGeom, UsdPhysics, UsdShade

ROOT = Path(__file__).resolve().parents[1]
FLAT = 1e-4  # a collider thinner than this (m) is a face, not a volume
WALL_THICKNESS = 0.02  # thickness of the box that stands in for a flat collider face (m)
DECIMATE_ABOVE = 4000  # visual meshes with more triangles are simplified ...
DECIMATE_STEPS = (0.1, 0.2, 0.35, 0.6)  # ... to the smallest of these shares of their triangles ...
DECIMATE_ERROR = 0.002  # ... that keeps the surface within this distance (m) ...
DECIMATE_MAX = 120000  # ... and no more than this many
TEXTURE_MAX = 1024  # textures are scaled down to at most this many pixels per side
CEILING_PATH = "/Root/Meshes/Base/Ceiling"  # left out: the apartment has no ceiling of its own
LAYOUT = ROOT / "layout" / "apartment.yaml"
# Lighting, in Filament's photometric units. Omniverse's light intensities are relative to its
# auto-exposure and do not carry over; these are chosen for a lit interior instead.
EXPOSURE = 7  # stops above Filament's daylight camera (f/16, 1/125 s, ISO 100): an interior
HALL_HEIGHT = 8.0  # m, the hall's lights above the apartment (an estimate, to be measured)
HALL_LIGHT_SPACING = 4.0  # m between hall lights over the apartment
HALL_LIGHT_INTENSITY = 4000  # cd per hall light: some 150-200 lx on the floor, as the photos' exposure suggests
ENVIRONMENT_INTENSITY = 500  # the hall's ambient light, balanced by eye against its lamps at this exposure
SKY_FACE = 128  # pixels per side of the environment's cube faces
HALL_SKY = (0.45, 0.7, 0.95)  # sRGB grey of the hall below, at and above the horizon (floor, walls, skylit roof)
HULL_EXCESS = 0.1  # m a collider's convex hull may stand off the object before it is decomposed instead
COACD = {"threshold": 0.02, "max_convex_hull": 64, "seed": 0}  # convex decomposition settings


# ------------------------------------------------------------------------------------------------
# Geometry helpers
# ------------------------------------------------------------------------------------------------


def to_np(m: Gf.Matrix4d) -> np.ndarray:
    """USD's row-vector 4x4 as a column-vector numpy matrix."""
    return np.array(m, dtype=float).T


def decompose(m: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Split a column-vector affine matrix into translation, rotation matrix and scale."""
    t = m[:3, 3].copy()
    a = m[:3, :3]
    s = np.linalg.norm(a, axis=0)
    r = a / s
    if np.linalg.det(r) < 0:
        s[0] = -s[0]
        r[:, 0] = -r[:, 0]
    return t, r, s


def rigid(m: np.ndarray) -> np.ndarray:
    """The same transform without scale."""
    t, r, _ = decompose(m)
    out = np.eye(4)
    out[:3, :3] = r
    out[:3, 3] = t
    return out


def quat(r: np.ndarray) -> np.ndarray:
    """Rotation matrix to a (w, x, y, z) quaternion."""
    w = math.sqrt(max(0.0, 1 + r[0, 0] + r[1, 1] + r[2, 2])) / 2
    x = math.copysign(math.sqrt(max(0.0, 1 + r[0, 0] - r[1, 1] - r[2, 2])) / 2, r[2, 1] - r[1, 2])
    y = math.copysign(math.sqrt(max(0.0, 1 - r[0, 0] + r[1, 1] - r[2, 2])) / 2, r[0, 2] - r[2, 0])
    z = math.copysign(math.sqrt(max(0.0, 1 - r[0, 0] - r[1, 1] + r[2, 2])) / 2, r[1, 0] - r[0, 1])
    q = np.array([w, x, y, z])
    return q / np.linalg.norm(q)


def srgb(rgb) -> list[float]:
    """Linear colour (OmniPBR's constants) as sRGB, which MuJoCo's material rgba is read as."""
    c = np.clip(np.asarray(rgb, dtype=float), 0, 1)
    return list(np.where(c <= 0.0031308, 12.92 * c, 1.055 * c ** (1 / 2.4) - 0.055))


def fmt(v, digits: int = 6) -> str:
    return " ".join(f"{x:.{digits}f}".rstrip("0").rstrip(".").replace("-0", "0") if abs(x) < 10 ** -digits else f"{x:.{digits}f}".rstrip("0").rstrip(".") for x in np.ravel(v))


def pose_attrs(m: np.ndarray) -> dict[str, str]:
    t, r, _ = decompose(m)
    attrs = {}
    if np.linalg.norm(t) > 1e-9:
        attrs["pos"] = fmt(t)
    q = quat(r)
    if abs(abs(q[0]) - 1) > 1e-9:
        attrs["quat"] = fmt(q, 7)
    return attrs


def slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")


# ------------------------------------------------------------------------------------------------
# Scene model
# ------------------------------------------------------------------------------------------------


@dataclass
class Body:
    prim: Usd.Prim
    name: str
    world: np.ndarray  # rigid world pose
    dynamic: bool
    mass: float | None
    parent: "Body | None" = None
    joint: dict | None = None
    children: list = field(default_factory=list)
    geoms: list = field(default_factory=list)
    parts: dict = field(default_factory=dict)  # material -> visual mesh pieces, merged on flush


class Converter:
    def __init__(self, usd: Path, out: Path, decompose_cache: Path, layout: dict | None = None):
        self.stage = Usd.Stage.Open(str(usd))
        self.layout = layout or {}
        self.movable: dict[str, float] = {}  # actor path -> mass, for actors the layout frees
        self.usd_dir = usd.parent
        self.out = out
        self.assets = out / "assets"
        self.assets.mkdir(parents=True, exist_ok=True)
        (self.assets / "textures").mkdir(exist_ok=True)
        self.xc = UsdGeom.XformCache(Usd.TimeCode.Default())
        self.materials: dict[str, dict] = {}
        self.finishes: dict[str, str] = {}  # placeholder finish -> its material
        self.textures: dict[str, str] = {}
        self.meshes: dict[str, str] = {}  # mesh name -> file
        self.names: set[str] = set()
        self.cache_dir = decompose_cache
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.report: dict[str, int] = {}
        self.proxied: set[str] = set()  # bodies whose collision shape is box/cylinder proxies
        self.apply_layout()
        self.xc = UsdGeom.XformCache(Usd.TimeCode.Default())  # after the layout moved actors

    # --------------------------------------------------------------------------------------------
    def unique(self, base: str) -> str:
        name, i = base, 1
        while name in self.names:
            i += 1
            name = f"{base}_{i}"
        self.names.add(name)
        return name

    def count(self, key: str, n: int = 1) -> None:
        self.report[key] = self.report.get(key, 0) + n

    def world(self, prim: Usd.Prim) -> np.ndarray:
        return to_np(self.xc.GetLocalToWorldTransform(prim))

    def body_name(self, prim: Usd.Prim) -> str:
        parts = str(prim.GetPath()).split("/")
        # /Root/Meshes/<Assets|Base>/<asset>/Actor_000N/<part...>
        asset = parts[4] if len(parts) > 4 else parts[-1]
        actor = parts[5].replace("Actor_", "") if len(parts) > 5 else "0"
        rest = [p for p in parts[6:] if p not in ("Geom", "body", "geom")]
        name = slug("_".join([asset.split("_")[0].lower(), str(int(actor)) if actor.isdigit() else actor, *rest]))
        return self.unique(name)

    # --------------------------------------------------------------------------------------------
    def collect_bodies(self) -> list[Body]:
        bodies: dict[str, Body] = {}
        for prim in self.stage.Traverse():
            if not prim.HasAPI(UsdPhysics.RigidBodyAPI):
                continue
            kin = prim.GetAttribute("physics:kinematicEnabled")
            mass = prim.GetAttribute("physics:mass")
            freed = self.movable.get(self.actor(prim))
            bodies[str(prim.GetPath())] = Body(
                prim=prim,
                name=self.body_name(prim),
                world=rigid(self.world(prim)),
                dynamic=freed is not None or not (kin and kin.Get()),
                mass=freed or (mass.Get() if mass and mass.HasAuthoredValue() else None),
            )
        for prim in self.stage.Traverse():
            if not prim.IsA(UsdPhysics.Joint):
                continue
            j = UsdPhysics.Joint(prim)
            b0 = bodies[str(j.GetBody0Rel().GetTargets()[0])]
            b1 = bodies[str(j.GetBody1Rel().GetTargets()[0])]
            child, parent = (b1, b0) if b1.dynamic else (b0, b1)
            child.parent = parent
            child.joint = self.joint(prim, child, b0 if child is b1 else b1)
            parent.children.append(child)
        return list(bodies.values())

    def joint(self, prim: Usd.Prim, child: Body, other: Body) -> dict:
        """The joint in the child's frame: anchor, axis, limits, damping."""
        j = UsdPhysics.Joint(prim)
        child_is_1 = str(j.GetBody1Rel().GetTargets()[0]) == str(child.prim.GetPath())
        local_pos = (j.GetLocalPos1Attr() if child_is_1 else j.GetLocalPos0Attr()).Get()
        local_rot = (j.GetLocalRot1Attr() if child_is_1 else j.GetLocalRot0Attr()).Get()
        other_pos = (j.GetLocalPos0Attr() if child_is_1 else j.GetLocalPos1Attr()).Get()
        m_child = self.world(child.prim)
        anchor_w = (m_child @ np.array([*local_pos, 1.0]))[:3]
        other_w = (self.world(other.prim) @ np.array([*other_pos, 1.0]))[:3]
        axis_name = UsdPhysics.RevoluteJoint(prim).GetAxisAttr().Get() if prim.IsA(UsdPhysics.RevoluteJoint) else UsdPhysics.PrismaticJoint(prim).GetAxisAttr().Get()
        axis_local = {"X": [1, 0, 0], "Y": [0, 1, 0], "Z": [0, 0, 1]}[axis_name]
        rot = np.array(Gf.Matrix3d(Gf.Rotation(local_rot)), dtype=float).T if local_rot is not None else np.eye(3)
        _, r_child, _ = decompose(m_child)
        axis_w = r_child @ (rot @ np.array(axis_local, dtype=float))
        inv = np.linalg.inv(child.world)
        revolute = prim.IsA(UsdPhysics.RevoluteJoint)
        lo = prim.GetAttribute("physics:lowerLimit").Get()
        hi = prim.GetAttribute("physics:upperLimit").Get()
        if revolute:
            lo, hi = math.radians(lo), math.radians(hi)
        kind = "angular" if revolute else "linear"
        damping = prim.GetAttribute(f"drive:{kind}:physics:damping")
        damping = damping.Get() if damping and damping.HasAuthoredValue() else 0.0
        if revolute:
            damping *= 180 / math.pi  # PhysX angular drive gains are per degree
        gap = float(np.linalg.norm(anchor_w - other_w))
        if gap > 1e-3:
            self.count(f"joint anchors apart > 1 mm ({prim.GetName()}: {gap * 1000:.1f} mm)")
        return {
            "name": self.unique(slug(f"{child.name}_{prim.GetName()}")),
            "type": "hinge" if revolute else "slide",
            "pos": (inv @ np.array([*anchor_w, 1.0]))[:3],
            "axis": inv[:3, :3] @ axis_w,
            "range": (lo, hi),
            "damping": damping,
        }

    # --------------------------------------------------------------------------------------------
    @staticmethod
    def actor(prim: Usd.Prim) -> str:
        """The object a prim belongs to: /Root/Meshes/<Assets|Base>/<asset>/Actor_000N."""
        return "/".join(str(prim.GetPath()).split("/")[:6])

    def owner(self, prim: Usd.Prim, bodies: dict[str, Body]) -> Body | None:
        p = prim
        while p and p.IsValid():
            b = bodies.get(str(p.GetPath()))
            if b:
                return b
            p = p.GetParent()
        return None

    def mesh_data(self, prim: Usd.Prim):
        mesh = UsdGeom.Mesh(prim)
        pts = np.array(mesh.GetPointsAttr().Get() or [], dtype=float)
        counts = np.array(mesh.GetFaceVertexCountsAttr().Get() or [], dtype=int)
        idx = np.array(mesh.GetFaceVertexIndicesAttr().Get() or [], dtype=int)
        return mesh, pts, counts, idx

    @staticmethod
    def triangulate(counts: np.ndarray):
        """Fan-triangulate: per triangle, the face index and the three corner (face-vertex) indices."""
        starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
        faces, corners = [], []
        for f, (s, n) in enumerate(zip(starts, counts)):
            for k in range(1, n - 1):
                faces.append(f)
                corners.append((s, s + k, s + k + 1))
        return np.array(faces, dtype=int), np.array(corners, dtype=int).reshape(-1, 3)

    def material_of(self, prim: Usd.Prim) -> Usd.Prim | None:
        rel = prim.GetRelationship("material:binding")
        if rel and rel.GetTargets():
            return self.stage.GetPrimAtPath(rel.GetTargets()[0])
        return None

    # --------------------------------------------------------------------------------------------
    def material(self, mat_prim: Usd.Prim | None) -> tuple[str | None, tuple[float, float], tuple[float, float]]:
        """Register the MuJoCo material for a USD material; returns name and its UV scale/offset."""
        if mat_prim is None:
            return None, (1.0, 1.0), (0.0, 0.0)
        shader = next((c for c in mat_prim.GetChildren() if c.IsA(UsdShade.Shader)), None)

        def val(name, default=None):
            a = shader.GetAttribute("inputs:" + name) if shader else None
            if a and a.HasAuthoredValue():
                v = a.Get()
                return v.resolvedPath if hasattr(v, "resolvedPath") else v
            return default

        scale = tuple(val("texture_scale", (1.0, 1.0)))
        offset = tuple(val("texture_translate", (0.0, 0.0)))
        name = slug(mat_prim.GetName())
        if name not in self.materials:
            kind = shader.GetAttribute("info:mdl:sourceAsset:subIdentifier").Get() if shader else None
            if kind == "OmniGlass":
                spec = {
                    "kind": "glass",
                    "rgb": tuple(val("glass_color", (1, 1, 1))),
                    "roughness": val("frosting_roughness", 0.0),
                    "ior": val("glass_ior", 1.5),
                }
            else:
                spec = {
                    "kind": "pbr",
                    "rgb": tuple(val("diffuse_color_constant", (0.2, 0.2, 0.2))),
                    "rgb_tex": val("diffuse_texture"),
                    "roughness": val("reflection_roughness_constant", 0.5),
                    "rough_tex": val("reflectionroughness_texture") if val("reflection_roughness_texture_influence", 0.0) > 0 else None,
                    "metallic": val("metallic_constant", 0.0),
                    "metal_tex": val("metallic_texture") if val("metallic_texture_influence", 0.0) > 0 else None,
                    "normal_tex": val("normalmap_texture") or val("normal_map_texture"),
                    "specular": val("specular_level", 0.5),
                    "opacity": val("opacity_constant", 1.0) if val("enable_opacity", False) else 1.0,
                }
            self.materials[name] = spec
        return name, scale, offset

    @staticmethod
    def parts(v, t):
        """The connected parts of a mesh, per triangle, and whether each part is open.

        Parts are triangles joined across edges that exactly two triangles share (positions
        welded): shells that only touch, at a vertex or along a seam, stay apart. Coohom mirrors
        copies of a part, so touching neighbours can be oriented oppositely, and measured as one
        their volumes cancel (the sofa's middle and right seat cushions). A part with an edge of
        only one triangle is open: a sheet, or a shell like a bin's."""
        from scipy.sparse import coo_matrix
        from scipy.sparse.csgraph import connected_components

        _, weld = np.unique(np.round(v, 5), axis=0, return_inverse=True)
        w = weld.ravel()[t]
        e = np.sort(np.concatenate([w[:, [0, 1]], w[:, [1, 2]], w[:, [2, 0]]]), axis=1)
        tri = np.tile(np.arange(len(t)), 3)
        _, key, count = np.unique(e, axis=0, return_inverse=True, return_counts=True)
        key = key.ravel()
        order = np.argsort(key, kind="stable")
        pair = count[key[order]] == 2
        first, second = order[pair][0::2], order[pair][1::2]
        n_parts, comp = connected_components(coo_matrix((np.ones(len(first)), (tri[first], tri[second])), shape=(len(t), len(t))), directed=False)
        is_open = np.zeros(n_parts, bool)
        is_open[comp[tri[count[key] == 1]]] = True
        return comp, is_open

    def outward(self, v, t, tuv, n, tn):
        """Turn around the connected parts of a mesh that are inside out (negative volume)."""
        comp, _ = self.parts(v, t)
        # Measured about each part's own centre: about the origin, a wall's single face would have the
        # volume of the pyramid between the two, and be turned by where it stands.
        a, b, c = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
        size = np.bincount(comp)
        centre = np.stack([np.bincount(comp, (a + b + c)[:, k] / 3) / size for k in range(3)], axis=1)[comp]
        vol = np.bincount(comp, np.einsum("ij,ij->i", a - centre, np.cross(b - centre, c - centre)) / 6)
        flip_part = np.zeros(len(vol), bool)
        for i in np.flatnonzero(vol < 0):
            pts = v[t[comp == i]].reshape(-1, 3)
            box = np.prod(np.maximum(pts.max(0) - pts.min(0), 1e-4))
            flip_part[i] = -vol[i] > 0.05 * box  # clearly closed and inside out, not a sheet
        flip = flip_part[comp]
        if not flip.any():
            return t, tuv, n, tn
        t = t.copy()
        t[flip] = t[flip][:, [0, 2, 1]]
        if tuv is not None:
            tuv = tuv.copy()
            tuv[flip] = tuv[flip][:, [0, 2, 1]]
        if tn is not None:
            tn = tn.copy()
            tn[flip] = tn[flip][:, [0, 2, 1]]
            n = n.copy()
            n[np.unique(tn[flip])] *= -1
        self.count("visual parts turned outward", int(flip_part.sum()))
        return t, tuv, n, tn

    def double_sided(self, v, t, uv, tuv, n, tn):
        """Open parts get their faces a second time, turned around, on vertices of their own.

        MuJoCo draws a triangle from its front only and has no double-sided material, so the
        inside of a bin or the back of a leaf would be missing. Closed shells need no back. Only
        for the actors of the layout's `double_sided`: for all open parts it would cost 29 % more
        triangles, for backs that are rarely in view."""
        comp, is_open = self.parts(v, t)
        back = is_open[comp]
        if not back.any():
            return v, t, uv, tuv, n, tn
        used, inv = np.unique(t[back], return_inverse=True)
        t2 = (inv.reshape(-1, 3) + len(v))[:, [0, 2, 1]]
        v = np.concatenate([v, v[used]])
        t = np.concatenate([t, t2])
        if tuv is not None:
            tuv = np.concatenate([tuv, tuv[back][:, [0, 2, 1]]])
        if tn is not None:
            tn = np.concatenate([tn, tn[back][:, [0, 2, 1]] + len(n)])
            n = np.concatenate([n, -n])
        self.count("visual triangles given a back", int(back.sum()))
        return v, t, uv, tuv, n, tn

    def decimate(self, v, tris, uv, tuv):
        """Quadric edge collapse keeping the UVs, as far as the shape allows; None keeps the mesh.

        Vertices are shared only where position and UV agree, so a UV seam is a mesh boundary,
        which the simplification keeps in place; the UVs ride along as vertex attributes. The
        steps of DECIMATE_STEPS are tried from the strongest; the first whose surface stays within
        DECIMATE_ERROR of the original (Hausdorff distance, sampled on the original) is taken.
        """
        import pymeshlab

        # weld by value: corners with the same position (and UV) become one vertex
        key = np.round(v[tris.ravel()], 6)
        if uv is not None:
            key = np.concatenate([key, np.round(uv[tuv.ravel()], 5)], axis=1)
        uniq, inv = np.unique(key, axis=0, return_inverse=True)
        faces = inv.reshape(-1, 3).astype(np.int32)
        faces = faces[(faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 0] != faces[:, 2])]
        if uv is not None:
            mesh = pymeshlab.Mesh(vertex_matrix=uniq[:, :3].astype(np.float64), face_matrix=faces, v_tex_coords_matrix=uniq[:, 3:].astype(np.float64))
        else:
            mesh = pymeshlab.Mesh(vertex_matrix=uniq.astype(np.float64), face_matrix=faces)
        diag = float(np.linalg.norm(uniq[:, :3].max(0) - uniq[:, :3].min(0)))
        for ratio in DECIMATE_STEPS:
            target = int(min(DECIMATE_MAX, len(faces) * ratio))
            if target < DECIMATE_ABOVE // 2 or target >= len(faces):
                continue
            ms = pymeshlab.MeshSet()
            ms.add_mesh(mesh)
            ms.add_mesh(mesh)
            ms.meshing_decimation_quadric_edge_collapse(targetfacenum=target, qualitythr=0.5, preserveboundary=True, boundaryweight=2.0,
                                                        preservenormal=True, preservetopology=True, planarquadric=True, autoclean=True)
            dist = ms.get_hausdorff_distance(sampledmesh=0, targetmesh=1, samplevert=True, sampleface=True,
                                             samplenum=max(20000, len(faces)), maxdist=pymeshlab.PercentageValue(50))
            if dist["max"] <= DECIMATE_ERROR or dist["max"] <= 1e-3 * diag:
                self.count(f"decimated to {ratio:.0%}")
                out = ms.current_mesh()
                nv, nf = out.vertex_matrix(), out.face_matrix()
                if uv is None:
                    return nv, nf, None, None
                return nv, nf, out.vertex_tex_coord_matrix(), nf
        self.count("kept at full detail")
        return None

    def write_obj(self, name: str, v: np.ndarray, uv: np.ndarray | None, n: np.ndarray | None, tris: np.ndarray, tuv, tn) -> str:
        path = self.assets / f"{name}.obj"
        # each UV and normal once, at the precision written: the USD repeats them for every corner
        if uv is not None:
            uv, inv = np.unique(np.round(uv, 6), axis=0, return_inverse=True)
            tuv = inv.ravel()[tuv]
        if n is not None:
            n, inv = np.unique(np.round(n, 5) + 0.0, axis=0, return_inverse=True)
            tn = inv.ravel()[tn]
        lines = [f"# {name}: converted from the apartment's USD source"]
        lines += [f"v {a:.6f} {b:.6f} {c:.6f}" for a, b, c in v]
        if uv is not None:
            lines += [f"vt {a:.6f} {b:.6f}" for a, b in uv]
        if n is not None:
            lines += [f"vn {a:.5f} {b:.5f} {c:.5f}" for a, b, c in n]
        for i in range(len(tris)):
            corner = []
            for k in range(3):
                s = str(tris[i, k] + 1)
                if uv is not None or n is not None:
                    s += "/" + (str(tuv[i, k] + 1) if uv is not None else "")
                if n is not None:
                    s += "/" + str(tn[i, k] + 1)
                corner.append(s)
            lines.append("f " + " ".join(corner))
        path.write_text("\n".join(lines) + "\n")
        self.meshes[name] = path.name
        return name

    def visual(self, prim: Usd.Prim, body: Body) -> None:
        mesh, pts, counts, idx = self.mesh_data(prim)
        if len(pts) == 0 or len(counts) == 0:
            return
        local = np.linalg.inv(body.world) @ self.world(prim)
        v = (local[:3, :3] @ pts.T).T + local[:3, 3]
        faces, corners = self.triangulate(counts)
        tri_v = idx[corners]
        pv = UsdGeom.PrimvarsAPI(prim)
        st = pv.GetPrimvar("st")
        uv = tri_uv = None
        if st and st.HasValue():
            vals = np.array(st.Get(), dtype=float)
            interp = st.GetInterpolation()
            ind = st.GetIndices()
            if interp == UsdGeom.Tokens.faceVarying:
                tri_uv = np.array(ind)[corners] if ind else corners
            elif interp in (UsdGeom.Tokens.vertex, UsdGeom.Tokens.varying):
                tri_uv = np.array(ind)[tri_v] if ind else tri_v
            if tri_uv is not None:
                uv = vals
        normals = mesh.GetNormalsAttr().Get()
        n = tri_n = None
        if normals is not None and len(normals):
            nv = np.array(normals, dtype=float)
            rot = local[:3, :3]
            nv = (np.linalg.inv(rot).T @ nv.T).T
            nv /= np.maximum(np.linalg.norm(nv, axis=1, keepdims=True), 1e-12)
            interp = mesh.GetNormalsInterpolation()
            if interp == UsdGeom.Tokens.faceVarying and len(nv) == len(idx):
                n, tri_n = nv, corners
            elif interp in (UsdGeom.Tokens.vertex, UsdGeom.Tokens.varying) and len(nv) == len(pts):
                n, tri_n = nv, tri_v
        # Split the triangles by material subset
        groups = []
        assigned = np.zeros(len(counts), dtype=bool)
        for subset in UsdGeom.Subset.GetAllGeomSubsets(UsdGeom.Imageable(prim)):
            fidx = np.array(subset.GetIndicesAttr().Get() or [], dtype=int)
            fidx = fidx[fidx < len(counts)]
            if len(fidx) == 0:
                continue
            mask = np.zeros(len(counts), dtype=bool)
            mask[fidx] = True
            mask &= ~assigned
            assigned |= mask
            groups.append((subset.GetPrim().GetName(), mask, self.material_of(subset.GetPrim())))
        if not assigned.all():
            groups.append(("rest", ~assigned, self.material_of(prim)))
        for gname, fmask, mat_prim in groups:
            sel = fmask[faces]
            if not sel.any():
                continue
            mat, scale, offset = self.material(mat_prim)
            t_v = tri_v[sel]
            used_v, t_v = np.unique(t_v, return_inverse=True)
            t_v = t_v.reshape(-1, 3)
            out_uv = t_uv = out_n = t_n = None
            if uv is not None:
                used_uv, t_uv = np.unique(tri_uv[sel], return_inverse=True)
                t_uv = t_uv.reshape(-1, 3)
                out_uv = uv[used_uv] * np.array(scale) + np.array(offset)
            if n is not None:
                used_n, t_n = np.unique(tri_n[sel], return_inverse=True)
                t_n = t_n.reshape(-1, 3)
                out_n = n[used_n]
            spec = self.materials.get(mat) if mat else None
            if out_uv is not None and not (spec and any(spec.get(k) for k in ("rgb_tex", "normal_tex", "rough_tex", "metal_tex"))):
                out_uv = t_uv = None  # no texture on this material: UVs would only block simplification
            body.parts.setdefault(mat, []).append((v[used_v], t_v, out_uv, t_uv, out_n, t_n))
            self.count("visual triangles", int(sel.sum()))

    def flush_visuals(self, body: Body) -> None:
        """Write one OBJ per body and material: merged, and simplified where that costs little."""
        for mat, parts in body.parts.items():
            with_uv = any(p[2] is not None for p in parts)
            with_n = all(p[4] is not None for p in parts)
            vs, ts, uvs, tuvs, ns, tns = [], [], [], [], [], []
            nv = nuv = nn = 0
            for v, t, uv, tuv, n, tn in parts:
                vs.append(v)
                ts.append(t + nv)
                if with_uv:
                    if uv is None:  # an untextured part of a textured material: one dummy UV
                        uv, tuv = np.zeros((1, 2)), np.zeros_like(t)
                    uvs.append(uv)
                    tuvs.append(tuv + nuv)
                    nuv += len(uv)
                if with_n:
                    ns.append(n)
                    tns.append(tn + nn)
                    nn += len(n)
                nv += len(v)
            v, t = np.concatenate(vs), np.concatenate(ts)
            uv = np.concatenate(uvs) if with_uv else None
            tuv = np.concatenate(tuvs) if with_uv else None
            n = np.concatenate(ns) if with_n else None
            tn = np.concatenate(tns) if with_n else None
            t, tuv, n, tn = self.outward(v, t, tuv, n, tn)
            if len(t) > DECIMATE_ABOVE:
                reduced = self.decimate(v, t, uv, tuv)
                if reduced is not None:
                    v, t, uv, tuv = reduced
                    n = tn = None  # MuJoCo recomputes them, keeping hard edges
            actor = self.actor(body.prim)
            if any(actor.startswith(f"/Root/Meshes/{k}") for k in self.layout.get("double_sided", [])):
                v, t, uv, tuv, n, tn = self.double_sided(v, t, uv, tuv, n, tn)
            name = self.unique(slug(f"{body.name}_{mat or 'default'}"))
            self.write_obj(name, v, uv, n, t, tuv, tn)
            self.count("visual triangles written", len(t))
            mat = self.painted(body, mat)
            body.geoms.append({"class": "visual", "type": "mesh", "mesh": name, **({"material": mat} if mat else {})})
            self.count("visual geoms")
        body.parts.clear()

    # --------------------------------------------------------------------------------------------
    def collider(self, prim: Usd.Prim, body: Body) -> None:
        local = np.linalg.inv(body.world) @ self.world(prim)
        t, r, s = decompose(local)
        frame = np.eye(4)
        frame[:3, :3] = r
        frame[:3, 3] = t
        kind = prim.GetTypeName()
        if kind == "Cube":
            size = UsdGeom.Cube(prim).GetSizeAttr().Get()
            body.geoms.append({"class": "collision", "type": "box", "size": fmt(np.abs(s) * size / 2), **pose_attrs(frame)})
            self.count("collision boxes")
            return
        if kind == "Cylinder":
            cyl = UsdGeom.Cylinder(prim)
            axis = cyl.GetAxisAttr().Get()
            perm = {"X": [1, 2, 0], "Y": [2, 0, 1], "Z": [0, 1, 2]}[axis]
            align = np.eye(3)[:, perm]  # MuJoCo's cylinder runs along local z
            f2 = frame.copy()
            f2[:3, :3] = r @ align
            sc = np.abs(s)[perm]
            radius = cyl.GetRadiusAttr().Get() * max(sc[0], sc[1])
            half = cyl.GetHeightAttr().Get() * sc[2] / 2
            body.geoms.append({"class": "collision", "type": "cylinder", "size": fmt([radius, half]), **pose_attrs(f2)})
            self.count("collision cylinders")
            return
        if kind != "Mesh":
            self.count(f"colliders skipped ({kind})")
            return
        _, pts, counts, idx = self.mesh_data(prim)
        if len(pts) < 4:
            return
        v = (local[:3, :3] @ pts.T).T + local[:3, 3]
        approx = prim.GetAttribute("physics:approximation").Get() if prim.HasAPI(UsdPhysics.MeshCollisionAPI) else "none"
        if (v.max(0) - v.min(0)).min() < FLAT or np.linalg.svd(v - v.mean(0), compute_uv=False)[-1] < FLAT:
            self.flat_box(v, counts, idx, body)
            return
        if self.actor(prim) in self.proxied and body.joint is None:
            self.count("mesh colliders dropped (body has box/cylinder proxies)")
            return
        # A moving part's hull would fill its handles' gaps (a door leaf as thick as its handles), so
        # moving parts are decomposed whatever the USD asks for; so is a shape whose hull would close
        # off free space, as it does the corner of an L-shaped sofa and the air around a lamp.
        _, tris = self.triangulate(counts)
        whole = approx in ("convexHull", "boundingCube", "boundingSphere") and body.joint is None
        if whole and self.hull_excess(v, idx[tris]) <= HULL_EXCESS:
            name = self.unique(slug(f"{body.name}_{prim.GetName()}_hull"))
            self.write_obj(name, v, None, None, np.zeros((0, 3), int), None, None)
            body.geoms.append({"class": "collision", "type": "mesh", "mesh": name})
            self.count("collision hulls")
            return
        if whole:
            self.count("collision hulls decomposed: they would fill free space")
        # convexDecomposition, meshSimplification, sdf, none: decompose
        tri_v = idx[tris]
        parts = self.decompose(v, tri_v)
        for i, (pv, pf) in enumerate(parts):
            name = self.unique(slug(f"{body.name}_{prim.GetName()}_part{i}"))
            self.write_obj(name, pv, None, None, pf, None, None)
            body.geoms.append({"class": "collision", "type": "mesh", "mesh": name})
        self.count("collision decomposition parts", len(parts))
        self.count("collision decompositions")

    @staticmethod
    def hull_excess(v: np.ndarray, tris: np.ndarray) -> float:
        """How far the convex hull of a mesh stands off its surface at most (m), by sampling both."""
        from scipy.spatial import ConvexHull, cKDTree

        rng = np.random.default_rng(0)

        def sample(points, faces, n=40000):
            a, b, c = (points[faces[:, k]] for k in range(3))
            area = np.linalg.norm(np.cross(b - a, c - a), axis=1)
            pick = rng.choice(len(faces), n, p=area / area.sum())
            s, t = rng.random((2, n, 1))
            over = s + t > 1
            s, t = np.where(over, 1 - s, s), np.where(over, 1 - t, t)
            return a[pick] + s * (b - a)[pick] + t * (c - a)[pick]

        return float(cKDTree(sample(v, tris)).query(sample(v, ConvexHull(v).simplices))[0].max())

    def decompose(self, v: np.ndarray, f: np.ndarray):
        key = hashlib.sha1(np.round(v, 6).tobytes() + f.tobytes() + json.dumps(COACD).encode()).hexdigest()[:16]
        cache = self.cache_dir / f"{key}.json"
        if cache.exists():
            data = json.loads(cache.read_text())
        else:
            mesh = coacd.Mesh(v.astype(np.float64), f.astype(np.int32))
            parts = coacd.run_coacd(mesh, **COACD)
            data = [[p[0].tolist(), p[1].tolist()] for p in parts]
            cache.write_text(json.dumps(data))
        return [(np.array(a), np.array(b, dtype=int)) for a, b in data]

    def flat_box(self, v: np.ndarray, counts, idx, body: Body) -> None:
        """A flat collider face becomes a thin box behind it (on the side its normal points away from)."""
        c = v.mean(0)
        _, _, vt = np.linalg.svd(v - c)
        e1, e2, nrm = vt[0], vt[1], vt[2]
        _, tris = self.triangulate(counts)
        e1 = self.outline_axis(v, idx[tris], e1, e2)
        # the face's normal from its winding decides which side is solid
        tv = v[idx[tris]]
        wn = np.cross(tv[:, 1] - tv[:, 0], tv[:, 2] - tv[:, 0]).sum(0)
        if np.dot(wn, nrm) < 0:
            nrm = -nrm
        e2 = np.cross(nrm, e1)
        # Cover exactly the face's area (walls have rectangular openings): grid the face along the
        # vertex coordinates, keep the cells inside a triangle, merge them into rectangles.
        t2 = np.stack([(tv - c) @ e1, (tv - c) @ e2], axis=-1)  # (n, 3, 2)
        xs = np.unique(np.round(t2[..., 0].ravel(), 4))
        ys = np.unique(np.round(t2[..., 1].ravel(), 4))
        cx, cy = (xs[:-1] + xs[1:]) / 2, (ys[:-1] + ys[1:]) / 2
        gx, gy = np.meshgrid(cx, cy, indexing="ij")
        pts = np.stack([gx.ravel(), gy.ravel()], axis=1)
        filled = np.zeros(len(pts), dtype=bool)
        for a, b, d in t2:
            m = np.array([[b[0] - a[0], d[0] - a[0]], [b[1] - a[1], d[1] - a[1]]])
            if abs(np.linalg.det(m)) < 1e-12:
                continue
            uv = np.linalg.solve(m, (pts - a).T).T
            filled |= (uv[:, 0] >= -1e-6) & (uv[:, 1] >= -1e-6) & (uv.sum(1) <= 1 + 1e-6)
        filled = filled.reshape(len(cx), len(cy))
        rects = []  # (x0, x1, y0, y1) in grid indices, merged along x then y
        open_runs: dict[tuple[int, int], list] = {}
        for j in range(len(cy)):
            runs, i = [], 0
            while i < len(cx):
                if filled[i, j]:
                    k = i
                    while k + 1 < len(cx) and filled[k + 1, j]:
                        k += 1
                    runs.append((i, k))
                    i = k + 1
                else:
                    i += 1
            nxt = {}
            for r in runs:
                if r in open_runs:
                    open_runs[r][3] = j
                    nxt[r] = open_runs.pop(r)
                else:
                    nxt[r] = [r[0], r[1], j, j]
            rects += list(open_runs.values())
            open_runs = nxt
        rects += list(open_runs.values())
        if len(rects) > 1:
            self.count("flat colliders with openings")
        for i0, i1, j0, j1 in rects:
            corners = np.array([[xs[i0], ys[j0]], [xs[i1 + 1], ys[j1 + 1]]])
            pts3 = c + np.outer(corners[:, 0], e1) + np.outer(corners[:, 1], e2)
            self.flat_rect(pts3, c, e1, e2, nrm, body)

    @staticmethod
    def outline_axis(v: np.ndarray, tris: np.ndarray, e1: np.ndarray, e2: np.ndarray) -> np.ndarray:
        """The direction in the plane of e1 and e2 that most of a flat face's outline runs along or across.

        The principal axes of the corners do not serve: they tilt as soon as corners are repeated or
        openings lie off centre, and boxes along tilted axes miss parts of the face.
        """
        _, weld = np.unique(np.round(v, 5), axis=0, return_inverse=True)
        w = weld.ravel()[tris]
        ends = np.concatenate([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]])
        keys = np.sort(np.concatenate([w[:, [0, 1]], w[:, [1, 2]], w[:, [2, 0]]]), axis=1)
        _, first, uses = np.unique(keys, axis=0, return_index=True, return_counts=True)
        edge = v[ends[first[uses == 1], 1]] - v[ends[first[uses == 1], 0]]  # an edge of one triangle only is outline
        x, y = edge @ e1, edge @ e2
        length = np.hypot(x, y)
        if not length.sum():
            return e1
        quarter = np.round(np.arctan2(y, x) % (math.pi / 2), 4) % round(math.pi / 2, 4)
        angles, which = np.unique(quarter, return_inverse=True)
        angle = angles[np.argmax(np.bincount(which.ravel(), length))]
        return math.cos(angle) * e1 + math.sin(angle) * e2

    def flat_rect(self, v, c, e1, e2, nrm, body):
        p1, p2 = (v - c) @ e1, (v - c) @ e2
        half = np.array([(p1.max() - p1.min()) / 2, (p2.max() - p2.min()) / 2, WALL_THICKNESS / 2])
        if half[0] < 1e-4 or half[1] < 1e-4:
            return
        center = c + e1 * (p1.max() + p1.min()) / 2 + e2 * (p2.max() + p2.min()) / 2 - nrm * WALL_THICKNESS / 2
        frame = np.eye(4)
        frame[:3, :3] = np.column_stack([e1, e2, nrm])
        frame[:3, 3] = center
        body.geoms.append({"class": "collision", "type": "box", "size": fmt(half), **pose_attrs(frame)})
        self.count("collision boxes from flat faces")

    # --------------------------------------------------------------------------------------------
    def run(self) -> ET.Element:
        bodies = self.collect_bodies()
        by_path = {str(b.prim.GetPath()): b for b in bodies}
        # static parts without a rigid body (walls, floor, ...) hang off one world body per asset
        for prim in self.stage.Traverse():
            if prim.HasAPI(UsdPhysics.CollisionAPI) and prim.GetTypeName() in ("Cube", "Cylinder"):
                self.proxied.add(self.actor(prim))
        loose: dict[str, Body] = {}
        for prim in self.stage.Traverse():
            if not prim.IsA(UsdGeom.Gprim):
                continue
            img = UsdGeom.Imageable(prim)
            if img.ComputeVisibility() == UsdGeom.Tokens.invisible:
                continue
            body = self.owner(prim, by_path)
            if body is None:
                parts = str(prim.GetPath()).split("/")
                key = "/".join(parts[:6])
                if key not in loose:
                    actor = self.stage.GetPrimAtPath(key)
                    freed = self.movable.get(key)
                    loose[key] = Body(prim=actor, name=self.body_name(actor), world=self.footprint_frame(actor) if freed else np.eye(4),
                                      dynamic=freed is not None, mass=freed)
                body = loose[key]
            purpose = img.GetPurposeAttr().Get()
            if prim.HasAPI(UsdPhysics.CollisionAPI):
                self.collider(prim, body)
            if prim.IsA(UsdGeom.Mesh) and purpose in (UsdGeom.Tokens.default_, UsdGeom.Tokens.render):
                self.visual(prim, body)
        for b in [*bodies, *loose.values()]:
            self.flush_visuals(b)
        roots = [b for b in bodies if b.parent is None] + list(loose.values())
        self.pairs = [(b.parent.name, b.name) for b in bodies if b.parent is not None]
        siblings = {}
        for b in bodies:
            if b.parent is not None:
                siblings.setdefault(b.parent.name, []).append(b.name)
        for kids in siblings.values():
            self.pairs += [(a, c) for i, a in enumerate(kids) for c in kids[i + 1:]]
        return self.mjcf(roots)

    # --------------------------------------------------------------------------------------------
    def mjcf(self, roots: list[Body]) -> ET.Element:
        model = ET.Element("mujoco", model="test_apartment")
        ET.SubElement(model, "compiler", angle="radian", meshdir="assets", texturedir="assets/textures", autolimits="true")
        default = ET.SubElement(model, "default")
        dvis = ET.SubElement(default, "default", {"class": "visual"})
        ET.SubElement(dvis, "geom", contype="0", conaffinity="0", group="2", density="0")
        dcol = ET.SubElement(default, "default", {"class": "collision"})
        ET.SubElement(dcol, "geom", group="3", rgba="0.5 0.6 0.7 0.4")
        asset = ET.SubElement(model, "asset")
        self.asset = asset  # placeholders add their finishes and textured boxes to it
        for name, spec in sorted(self.materials.items()):
            self.write_material(asset, name, spec)
        for name, file in sorted(self.meshes.items()):
            ET.SubElement(asset, "mesh", name=name, file=file, inertia="shell")
        world = ET.SubElement(model, "worldbody")
        lo, hi = self.extent
        floor = ET.SubElement(world, "geom", {"name": "floor_collision", "class": "collision", "type": "box",
                                               "size": fmt([(hi[0] - lo[0]) / 2, (hi[1] - lo[1]) / 2, 0.05]),
                                               "pos": fmt([(hi[0] + lo[0]) / 2, (hi[1] + lo[1]) / 2, -0.05])})
        del floor
        for b in roots:
            self.write_body(world, b, np.eye(4))
        # The hall's lights, a grid of downlights high above the apartment. Coohom's ceiling lights
        # (USD rect lights) are not in the real apartment, which has no ceiling.
        nx, ny = (max(1, round((hi[k] - lo[k]) / HALL_LIGHT_SPACING)) for k in (0, 1))
        for ix in range(nx):
            for iy in range(ny):
                x = lo[0] + (ix + 0.5) * (hi[0] - lo[0]) / nx
                y = lo[1] + (iy + 0.5) * (hi[1] - lo[1]) / ny
                ET.SubElement(world, "light", name=f"hall_light_{ix}_{iy}", type="spot", pos=fmt([x, y, HALL_HEIGHT]),
                              dir="0 0 -1", cutoff="70", intensity=fmt([HALL_LIGHT_INTENSITY]), range=fmt([3 * HALL_HEIGHT]),
                              bulbradius="0.5", castshadow="true")
                self.count("lights")
        for name, item in self.layout.get("add", {}).items():
            self.write_placeholder(world, name, item)
        # The hall around the apartment is the sky and the image light that lights the scene.
        # Coohom's dome light (a stock golf-course HDR) would tint every surface green.
        self.environment(asset)
        ET.SubElement(world, "light", name="hall_ambient", type="image", texture="sky", intensity=fmt([ENVIRONMENT_INTENSITY]))
        self.count("environment lights")
        custom = ET.SubElement(model, "custom")
        ET.SubElement(custom, "numeric", name="filament.cg.exposure", data=fmt([EXPOSURE]))
        # Material colours are written as sRGB, which the classic renderer shows as they are;
        # since MuJoCo 4.1 Filament takes them for linear light unless told otherwise.
        ET.SubElement(custom, "text", name="filament.material.base_color_type", data="srgb")
        # Bodies joined by a joint do not collide (UsdPhysics: collisionEnabled defaults to false),
        # nor do the moving parts of one piece of furniture with each other.
        contact = ET.SubElement(model, "contact")
        for a, c in self.pairs:
            ET.SubElement(contact, "exclude", body1=a, body2=c)

        return model

    @property
    def extent(self):
        box = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_]).ComputeWorldBound(self.stage.GetPseudoRoot()).ComputeAlignedRange()
        return np.array(box.GetMin()), np.array(box.GetMax())

    def environment(self, asset: ET.Element) -> None:
        """The hall as the six faces of a neutral skybox: floor, walls and the skylit roof.

        Grey by elevation (HALL_SKY: below, at and above the horizon), so the environment light
        adds no colour of its own. Faces follow the usual Y-up cube map layout, which MuJoCo
        turns Z-up for skyboxes.
        """
        from PIL import Image

        files = {side: self.assets / "textures" / f"sky_{side}.png" for side in ("right", "left", "up", "down", "front", "back")}
        t = (np.arange(SKY_FACE) + 0.5) / SKY_FACE * 2 - 1
        u, v = np.meshgrid(t, t)
        one = np.ones_like(u)
        dirs = {"right": (one, -v, -u), "left": (-one, -v, u), "up": (u, one, v), "down": (u, -one, -v),
                "front": (u, -v, one), "back": (-u, -v, -one)}
        ground, horizon, roof = HALL_SKY
        for side, (x, y, z) in dirs.items():
            elevation = y / np.sqrt(x * x + y * y + z * z)  # sine of the elevation (Y up)
            grey = np.where(elevation < 0, horizon + (ground - horizon) * np.clip(-elevation * 4, 0, 1),
                            horizon + (roof - horizon) * np.clip(elevation, 0, 1) ** 0.7)
            Image.fromarray((np.repeat(grey[..., None], 3, -1) * 255 + 0.5).astype(np.uint8)).save(files[side])
        ET.SubElement(asset, "texture", name="sky", type="skybox", colorspace="sRGB",
                      **{f"file{side}": f.name for side, f in files.items()})

    def texture(self, asset: ET.Element, path: str | None, colorspace: str) -> str | None:
        if not path:
            return None
        key = (path, colorspace)
        if key not in self.textures:
            from PIL import Image

            src = Path(path)
            png = self.assets / "textures" / f"{src.stem}.png"
            if not png.exists() or png.stat().st_mtime < src.stat().st_mtime:
                img = Image.open(src)
                img.thumbnail((TEXTURE_MAX, TEXTURE_MAX), Image.Resampling.LANCZOS)
                img.save(png, optimize=True)
            name = slug(f"{src.stem}_{colorspace}")
            ET.SubElement(asset, "texture", name=name, type="2d", file=png.name, colorspace=colorspace)
            self.textures[key] = name
            self.count("textures")
        return self.textures[key]

    def write_material(self, asset: ET.Element, name: str, spec: dict) -> None:
        if spec["kind"] == "glass":
            ET.SubElement(asset, "material", name=name, rgba=fmt([*srgb(spec["rgb"]), 0.25], 4), roughness=fmt([spec["roughness"]], 3), metallic="0")
            return
        # OmniPBR's specular_level scales the dielectric reflectance (0.5 is the usual 4 %). Coohom
        # marks matte cloth with specular_level 0 and roughness 0; Filament ignores the specular
        # level, so roughness 0 would turn the cloth into a mirror. The reflection the source
        # switches off becomes full roughness instead.
        roughness = spec["roughness"] if spec["specular"] > 0.05 or spec["metallic"] > 0 else 1.0
        attrs = {"name": name, "roughness": fmt([roughness], 3), "metallic": fmt([spec["metallic"]], 3)}
        attrs["specular"] = fmt([min(1.0, spec["specular"])], 3)
        rgb_tex = self.texture(asset, spec["rgb_tex"], "sRGB")
        # Written as sRGB (see base_color_type in mjcf()); OmniPBR's constants are linear.
        attrs["rgba"] = "1 1 1 " + fmt([spec["opacity"]], 3) if rgb_tex else fmt([*srgb(spec["rgb"]), spec["opacity"]], 4)
        mat = ET.SubElement(asset, "material", attrs)
        for role, path, cs in (("rgb", spec["rgb_tex"], "sRGB"), ("normal", spec["normal_tex"], "linear"),
                               ("roughness", spec["rough_tex"], "linear"), ("metallic", spec["metal_tex"], "linear")):
            tex = self.texture(asset, path, cs)
            if tex:
                ET.SubElement(mat, "layer", texture=tex, role=role)

    # --------------------------------------------------------------------------------------------
    def apply_layout(self) -> None:
        """Apply layout/apartment.yaml's removals and moves to the stage, in its session layer."""
        stage = self.stage
        stage.SetEditTarget(stage.GetSessionLayer())
        stage.GetPrimAtPath(CEILING_PATH).SetActive(False)

        def actor(path: str) -> Usd.Prim:
            prim = stage.GetPrimAtPath(f"/Root/Meshes/{path}")
            if not prim.IsValid():
                raise SystemExit(f"layout: no actor /Root/Meshes/{path}")
            return prim

        for path in self.layout.get("remove", []):
            # everything but the materials, which `paint: like:` may still borrow
            for child in actor(path).GetChildren():
                if child.GetName() != "Materials":
                    child.SetActive(False)
        xc = UsdGeom.XformCache(Usd.TimeCode.Default())
        for path, spec in self.layout.get("place", {}).items():
            prim = actor(path)
            if "xy" in spec or "yaw" in spec or "lift" in spec:
                lo, hi = self.bounds(prim)
                c = (lo + hi) / 2
                x, y = spec.get("xy", c[:2])
                a = math.radians(spec.get("yaw", 0))
                to, rot, back = np.eye(4), np.eye(4), np.eye(4)
                to[:3, 3], back[:2, 3] = (x, y, spec.get("lift", 0.0)), -c[:2]
                rot[:2, :2] = [[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]]
                local = np.linalg.inv(to_np(xc.GetLocalToWorldTransform(prim.GetParent()))) @ to @ rot @ back @ to_np(xc.GetLocalToWorldTransform(prim))
                xf = UsdGeom.Xformable(prim)
                xf.ClearXformOpOrder()
                xf.AddTransformOp().Set(Gf.Matrix4d(local.T.tolist()))
                self.count("layout: actors moved")
            if "movable" in spec:
                self.movable[str(prim.GetPath())] = float(spec["movable"])
        self.count("layout: actors removed", len(self.layout.get("remove", [])))

    def painted(self, body: Body, mat: str | None) -> str | None:
        """The material a body's geom gets after layout/apartment.yaml's `paint` section."""
        actor = self.actor(body.prim)
        for key, spec in self.layout.get("paint", {}).items():
            if not actor.startswith(f"/Root/Meshes/{key}") or spec.get("material", mat) != mat:
                continue
            name = slug(f"paint_{key}_{mat}")
            if name not in self.materials:
                base = self.materials[mat] if mat else {"kind": "pbr", "rgb": (1, 1, 1), "rgb_tex": None, "roughness": 0.5,
                                                         "rough_tex": None, "metallic": 0.0, "metal_tex": None,
                                                         "normal_tex": None, "specular": 0.5, "opacity": 1.0}
                if "like" in spec:
                    like = next((p for p in self.stage.Traverse() if p.IsA(UsdShade.Material) and p.GetName() == spec["like"]), None)
                    if like is None:
                        raise SystemExit(f"layout: paint {key}: no material {spec['like']}")
                    base = self.materials[self.material(like)[0]]
                new = dict(base)
                if "rgb" in spec:  # an sRGB pick, stored linear like OmniPBR's constants
                    c = np.asarray(spec["rgb"], dtype=float)
                    new["rgb"] = tuple(np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4))
                    new["rgb_tex"] = None
                for k in ("roughness", "metallic"):
                    if k in spec:
                        new[k] = spec[k]
                        new[f"{k[:5]}_tex"] = None
                if "roughness" in spec:
                    new["specular"] = 0.5  # an explicit roughness is meant as such (see write_material)
                self.materials[name] = new
                self.count("layout: materials painted")
            return name
        return mat

    @staticmethod
    def bounds(prim: Usd.Prim) -> tuple[np.ndarray, np.ndarray]:
        r = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_, UsdGeom.Tokens.render]).ComputeWorldBound(prim).ComputeAlignedRange()
        return np.array(r.GetMin()), np.array(r.GetMax())

    def footprint_frame(self, prim: Usd.Prim) -> np.ndarray:
        """A movable actor's body frame: the centre of its footprint, on its lowest point."""
        lo, hi = self.bounds(prim)
        frame = np.eye(4)
        frame[:3, 3] = [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]]
        return frame

    def write_placeholder(self, world: ET.Element, name: str, item: dict) -> None:
        """Furniture Coohom lacks, as boxes (tools/layout_shapes.py): each one drawn in the item's
        colour and colliding. A kitchen run is a static carcass with its drawers and doors on joints."""
        x, y = item["xy"]
        el = ET.SubElement(world, "body", name=name, pos=fmt([x, y, item.get("z", 0.0)]), euler=fmt([0, 0, math.radians(item.get("yaw", 0))]))
        if item["shape"] == "kitchen":
            parts = kitchen_parts(item, name)
            self.write_boxes(el, name, parts[0]["boxes"])
            for part in parts[1:]:
                j = part["joint"]
                child = ET.SubElement(el, "body", name=part["name"])
                axis = {"X": [1, 0, 0], "Y": [0, 1, 0], "Z": [0, 0, 1]}[j["axis"]]
                hinge = j["type"] == "hinge"
                rng = [math.radians(v) for v in j["range"]] if hinge else list(j["range"])
                damping = j["damping"] * 180 / math.pi if hinge else j["damping"]  # PhysX angular gains are per degree
                ET.SubElement(child, "joint", name=f"{part['name']}_{j['type']}", type=j["type"], pos=fmt(j["anchor"]),
                              axis=fmt(axis), range=fmt(rng), damping=fmt([damping], 4))
                child.set("_mass", str(float(part["mass"])))
                self.write_boxes(child, part["name"], part["boxes"])
                self.pairs.append((name, part["name"]))
            names = [p["name"] for p in parts[1:]]
            self.pairs += [(a, c) for i, a in enumerate(names) for c in names[i + 1:]]
            self.count("layout: placeholders added")
            return
        if "movable" in item:
            ET.SubElement(el, "freejoint", name=f"{name}_free")
            el.set("_mass", str(float(item["movable"])))
        self.write_boxes(el, name, placeholder_boxes(item))
        self.count("layout: placeholders added")

    def write_boxes(self, el: ET.Element, name: str, boxes) -> None:
        for i, (c, half, color, yaw) in enumerate(boxes):
            pose = {"pos": fmt(c), **({"euler": fmt([0, 0, math.radians(yaw)])} if yaw else {})}
            if isinstance(color, dict):
                look = {"material": self.finish(color)}
                if "texture" in color:  # a mesh, for its UVs (tools/layout_shapes.py box_mesh)
                    verts, uvs, tris = box_mesh(c, half, color.get("texsize", 1.0))
                    ET.SubElement(self.asset, "mesh", name=f"{name}_{i}", vertex=fmt([v for p in verts for v in p], 5),
                                  texcoord=fmt([v for uv in uvs for v in uv], 5), face=" ".join(str(k) for t in tris for k in t))
                    look.update(type="mesh", mesh=f"{name}_{i}")
                else:
                    look.update(type="box", size=fmt(half))
            else:
                look = {"type": "box", "size": fmt(half), "rgba": fmt(color, 3)}
            ET.SubElement(el, "geom", {"name": f"{name}_{i}", "class": "visual", **look, **pose})
            ET.SubElement(el, "geom", {"name": f"{name}_{i}_collision", "class": "collision", "type": "box", "size": fmt(half), **pose})

    def finish(self, color: dict) -> str:
        """The MuJoCo material of a placeholder finish (sRGB rgba, roughness, metallic, texture)."""
        key = repr(sorted(color.items()))
        if key not in self.finishes:
            name = f"finish_{len(self.finishes)}"
            c = np.clip(np.asarray(color["rgba"][:3], dtype=float), 0, 1)  # stored linear, like OmniPBR's
            spec = {"kind": "pbr", "rgb": tuple(np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)),
                    "rgb_tex": str(ROOT / color["texture"]) if "texture" in color else None,
                    "roughness": color.get("roughness", 0.6), "rough_tex": None, "metallic": color.get("metallic", 0.0),
                    "metal_tex": None, "normal_tex": None, "specular": 0.5, "opacity": 1.0}
            self.write_material(self.asset, name, spec)
            self.finishes[key] = name
        return self.finishes[key]

    def write_body(self, parent: ET.Element, b: Body, parent_world: np.ndarray) -> None:
        rel = np.linalg.inv(parent_world) @ b.world
        el = ET.SubElement(parent, "body", {"name": b.name, **pose_attrs(rel)})
        if b.joint:
            j = b.joint
            ET.SubElement(el, "joint", name=j["name"], type=j["type"], pos=fmt(j["pos"]), axis=fmt(j["axis"] / np.linalg.norm(j["axis"])),
                          range=fmt(j["range"]), damping=fmt([j["damping"]], 4))
        elif b.dynamic:
            ET.SubElement(el, "freejoint", name=f"{b.name}_free")
        if b.dynamic and b.mass:
            el.set("_mass", str(b.mass))  # resolved to an <inertial> in a second pass
        for g in b.geoms:
            ET.SubElement(el, "geom", {k: str(v) for k, v in g.items()})
        for c in b.children:
            self.write_body(el, c, b.world)


def set_inertia(xml_path: Path) -> None:
    """Second pass: compile once, then give every dynamic body its USD mass with the inertia of its colliders."""
    import mujoco

    tree = ET.parse(xml_path)
    root = tree.getroot()
    marked = {b.get("name"): float(b.get("_mass")) for b in root.iter("body") if b.get("_mass")}
    for b in root.iter("body"):
        b.attrib.pop("_mass", None)
    tree.write(xml_path)
    model = mujoco.MjModel.from_xml_path(str(xml_path))
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    contact = root.find("contact")
    excluded = set()
    for i in range(data.ncon):
        c = data.contact[i]
        b1, b2 = model.geom_bodyid[c.geom1], model.geom_bodyid[c.geom2]
        hinged = [b for b in (b1, b2) if model.jnt_type[model.body_jntadr[b]] in (2, 3) and model.body_jntnum[b] > 0]
        static = [b for b in (b1, b2) if model.body_weldid[b] == 0]
        if c.dist < -1e-3 and hinged and static:
            pair = (model.body(static[0]).name, model.body(hinged[0]).name)
            if pair not in excluded:
                excluded.add(pair)
                ET.SubElement(contact, "exclude", body1=pair[0], body2=pair[1])
    print(f"  excluded rest-pose overlaps of moving parts with static geometry: {len(excluded)}")
    for b in root.iter("body"):
        name = b.get("name")
        if name not in marked:
            continue
        i = model.body(name).id
        m0 = model.body_mass[i]
        if m0 <= 0:
            continue
        k = marked[name] / m0
        inertial = ET.Element("inertial", pos=fmt(model.body_ipos[i]), quat=fmt(model.body_iquat[i], 7),
                              mass=fmt([marked[name]], 4), diaginertia=fmt(model.body_inertia[i] * k, 8))
        b.insert(0, inertial)
    ET.indent(tree, space="  ")
    tree.write(xml_path, encoding="unicode")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--usd", type=Path, default=ROOT / "usd" / "world.usda")
    ap.add_argument("--out", type=Path, default=ROOT / "mujoco")
    ap.add_argument("--cache", type=Path, default=ROOT / ".cache" / "decomposition")
    ap.add_argument("--layout", type=Path, default=LAYOUT, help="the furnishing on top of the USD (default: %(default)s)")
    a = ap.parse_args()
    t0 = time.monotonic()
    import yaml

    layout = yaml.safe_load(a.layout.read_text()) if a.layout and a.layout.exists() else None
    conv = Converter(a.usd, a.out, a.cache, layout)
    model = conv.run()
    xml = a.out / "apartment.xml"
    ET.indent(model, space="  ")
    xml.write_text(ET.tostring(model, encoding="unicode") + "\n")
    for stale in set((conv.assets).glob("*.obj")) - {conv.assets / f for f in conv.meshes.values()}:
        stale.unlink()  # meshes of an earlier run that this one no longer writes
    set_inertia(xml)
    print(f"wrote {xml.relative_to(ROOT)} in {time.monotonic() - t0:.0f} s")
    for k, v in sorted(conv.report.items()):
        print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
