# Copyright 2026 Technical University of Munich
# SPDX-License-Identifier: Apache-2.0
"""Render fixed views of an apartment stage headless with Isaac Sim's RTX renderer.

Runs inside the Isaac Sim container (see docker-compose.yml, service `isaac-render`):

    ./python.sh /apartment/isaac/render_views.py --stage /apartment/usd/apartment_splat.usda \
        --out /apartment/.cache/isaac_renders

A view is name=x,y,z:lookx,looky,lookz in the model frame (metres, Z up); without views a set
covering the rooms is rendered. --views-file takes the `views` of a YAML file instead (as in
survey/figures.yaml: name: {eye, look, fov, hide, pose}), each with its own field of view; `hide`
lists prims (e.g. movable furniture in the way) left out of that view only, `pose` turns prims about a
vertical axis and/or moves them for that view only ({prim: {hinge: [x, y], angle: degrees, move:
[dx, dy, dz]}}, world frame: a door leaf opened, a drawer pulled out).
Both are authored in the session layer and undone after the view; the stage file is never touched.
"""

import argparse
import math
import os
import sys

from isaacsim import SimulationApp

VIEWS = {
    "overview": ((-1.5, -1.5, 9.0), (-1.5, 4.8, 0.0)),
    "living": ((-0.1, 4.4, 1.7), (1.3, 1.9, 0.5)),
    "sofa": ((1.1, 4.4, 1.45), (1.0, 2.1, 0.4)),
    "kitchen": ((0.2, 5.3, 1.7), (1.0, 7.4, 0.8)),
    "dining": ((-0.6, 4.6, 1.7), (-2.4, 6.8, 0.5)),
    "door": ((1.0, 5.5, 1.5), (-1.7, 4.5, 1.0)),
}

ap = argparse.ArgumentParser()
ap.add_argument("--stage", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--size", default="1280x720")
ap.add_argument("--fov", type=float, default=70.0, help="horizontal field of view, degrees")
ap.add_argument("--jpg", action="store_true", help="write JPEG (quality 90) instead of PNG")
ap.add_argument("--views-file", help="YAML file whose `views` map names to {eye, look, fov}")
ap.add_argument("views", nargs="*")
a, _ = ap.parse_known_args()
w, h = (int(v) for v in a.size.split("x"))

app = SimulationApp({"headless": True, "renderer": "RaytracedLighting", "width": w, "height": h})

import numpy as np  # noqa: E402
import omni.kit.app  # noqa: E402
import omni.replicator.core as rep  # noqa: E402
import omni.usd  # noqa: E402
from PIL import Image  # noqa: E402
from pxr import Gf, Usd, UsdGeom  # noqa: E402

omni.kit.app.get_app().get_extension_manager().set_extension_enabled_immediate("omni.rtx.spg", True)  # Gaussian splats (ParticleField)

omni.usd.get_context().open_stage(a.stage)
for _ in range(20):
    app.update()
stage = omni.usd.get_context().get_stage()
import omni.timeline  # noqa: E402

omni.timeline.get_timeline_interface().stop()  # render the stage as authored: no physics stepping

views = {}  # name -> (eye, look, horizontal field of view, prims to hide)
if a.views_file:
    import yaml

    for name, v in yaml.safe_load(open(a.views_file))["views"].items():
        views[name] = (v["eye"], v["look"], v.get("fov", a.fov), v.get("hide", []), v.get("pose", {}))
if a.views_file and a.views:  # names select from the file
    views = {n: v for n, v in views.items() if n in a.views}
for v in a.views or ([] if a.views_file else VIEWS):
    if v in views:
        continue
    if "=" in v:
        name, spec = v.split("=", 1)
        eye, look = (tuple(float(c) for c in part.split(",")) for part in spec.split(":")[:2])
        views[name] = (eye, look, a.fov, [], {})
    else:
        views[v] = (*VIEWS[v], a.fov, [], {})

os.makedirs(a.out, exist_ok=True)
cam_path = "/Render/ViewCamera"
cam = UsdGeom.Camera.Define(stage, cam_path)
aperture = 20.955
cam.CreateHorizontalApertureAttr(aperture)
cam.CreateVerticalApertureAttr(aperture * h / w)
focal = cam.CreateFocalLengthAttr(aperture / 2 / math.tan(math.radians(a.fov) / 2))
cam.CreateClippingRangeAttr(Gf.Vec2f(0.05, 1000))
xf = UsdGeom.Xformable(cam)
xf.ClearXformOpOrder()
op = xf.AddTransformOp()
rp = rep.create.render_product(cam_path, (w, h))
rgb = rep.AnnotatorRegistry.get_annotator("rgb")
rgb.attach(rp)

session = stage.GetSessionLayer()
pristine = session.ExportToString()
for name, (eye, look, fov, hide, pose) in views.items():
    with Usd.EditContext(stage, session):  # per-view changes, undone below
        for p in hide:
            UsdGeom.Imageable(stage.GetPrimAtPath(p)).MakeInvisible()
        for p, turn in pose.items():  # turn about a vertical axis through the hinge, then move; world frame
            xf = UsdGeom.Xformable(stage.GetPrimAtPath(p))
            local = xf.GetLocalTransformation()
            parent = xf.ComputeParentToWorldTransform(Usd.TimeCode.Default())
            hx, hy = turn.get("hinge", (0.0, 0.0))
            rot = (Gf.Matrix4d().SetTranslate(Gf.Vec3d(-hx, -hy, 0))
                   * Gf.Matrix4d().SetRotate(Gf.Rotation(Gf.Vec3d(0, 0, 1), turn.get("angle", 0.0)))
                   * Gf.Matrix4d().SetTranslate(Gf.Vec3d(hx, hy, 0))
                   * Gf.Matrix4d().SetTranslate(Gf.Vec3d(*turn.get("move", (0.0, 0.0, 0.0)))))
            xf.MakeMatrixXform().Set(local * parent * rot * parent.GetInverse())
    focal.Set(aperture / 2 / math.tan(math.radians(fov) / 2))
    eye, look = np.array(eye, float), np.array(look, float)
    fwd = (look - eye) / np.linalg.norm(look - eye)
    up_hint = np.array([0, 0, 1.0]) if abs(fwd[2]) < 0.99 else np.array([0, 1.0, 0])
    right = np.cross(fwd, up_hint); right /= np.linalg.norm(right)
    up = np.cross(right, fwd)
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = right, up, -fwd, eye  # USD cameras look down -Z
    op.Set(Gf.Matrix4d(m.T.tolist()))
    for _ in range(600):  # the renderer may still be warming up: wait for a first image ...
        rep.orchestrator.step(rt_subframes=1, delta_time=0.0, pause_timeline=True)
        if np.asarray(rgb.get_data()).size:
            break
    for _ in range(40):  # ... then let the path tracer / denoiser settle
        rep.orchestrator.step(rt_subframes=1, delta_time=0.0, pause_timeline=True)
    data = rgb.get_data()
    if not np.asarray(data).size:
        print(f"no image for view {name}", flush=True)
        app.close()
        os._exit(1)
    path = f"{a.out}/{name}.{'jpg' if a.jpg else 'png'}"
    Image.fromarray(np.asarray(data)[..., :3]).save(path, quality=90)
    try:
        os.chmod(path, 0o666)  # the container may run as root; the files stay the user's to replace
    except PermissionError:
        pass
    session.ImportFromString(pristine)
    print(f"wrote {path}", flush=True)

app.close()
sys.exit(0)
