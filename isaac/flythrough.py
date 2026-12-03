# Copyright 2026 Technical University of Munich
# SPDX-License-Identifier: Apache-2.0
"""Render a fly-through of an apartment stage to PNG frames, headless (Isaac Sim's python.sh).

The camera glides through WAYPOINTS (eye, look-at; model frame, metres) on a Catmull-Rom curve.

    ./python.sh /apartment/isaac/flythrough.py --stage /apartment/usd/apartment_splat.usda --out /out/frames
    ffmpeg -framerate 30 -i frames/%05d.png -c:v libx264 -pix_fmt yuv420p -crf 18 flythrough.mp4
"""

import argparse
import math
import os
import sys

from isaacsim import SimulationApp

WAYPOINTS = [
    ((-1.6, 6.4, 1.55), (1.0, 2.3, 0.6)),   # from the dining corner towards the sofa
    ((-0.6, 5.0, 1.5), (1.4, 2.0, 0.5)),    # closer, the sofa and the side table
    ((0.4, 4.9, 1.5), (1.0, 7.6, 0.9)),     # turning to the kitchen
    ((0.8, 5.8, 1.5), (2.3, 6.0, 0.9)),     # the Kallax on the east wall
    ((0.2, 6.2, 1.5), (-2.6, 6.8, 0.7)),    # the dining table at the bathroom door
    ((-0.6, 5.2, 1.5), (-2.2, 3.2, 1.0)),   # the door to the bedroom
    ((-1.3, 5.6, 2.4), (0.8, 3.0, 0.3)),    # rising for a look over the living room
]

ap = argparse.ArgumentParser()
ap.add_argument("--stage", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--size", default="1280x720")
ap.add_argument("--seconds", type=float, default=24)
ap.add_argument("--fps", type=int, default=30)
ap.add_argument("--fov", type=float, default=75.0)
ap.add_argument("--subframes", type=int, default=4)
a, _ = ap.parse_known_args()
w, h = (int(v) for v in a.size.split("x"))
app = SimulationApp({"headless": True, "renderer": "RaytracedLighting", "width": w, "height": h})

import numpy as np  # noqa: E402
import omni.kit.app  # noqa: E402
import omni.replicator.core as rep  # noqa: E402
import omni.usd  # noqa: E402
from PIL import Image  # noqa: E402
from pxr import Gf, UsdGeom  # noqa: E402

omni.kit.app.get_app().get_extension_manager().set_extension_enabled_immediate("omni.rtx.spg", True)
omni.usd.get_context().open_stage(a.stage)
for _ in range(20):
    app.update()
stage = omni.usd.get_context().get_stage()
import omni.timeline  # noqa: E402

omni.timeline.get_timeline_interface().stop()  # render the stage as authored: no physics stepping
os.makedirs(a.out, exist_ok=True)

cam = UsdGeom.Camera.Define(stage, "/Render/FlyCamera")
ap_w = 20.955
cam.CreateHorizontalApertureAttr(ap_w)
cam.CreateVerticalApertureAttr(ap_w * h / w)
cam.CreateFocalLengthAttr(ap_w / 2 / math.tan(math.radians(a.fov) / 2))
cam.CreateClippingRangeAttr(Gf.Vec2f(0.05, 1000))
op = UsdGeom.Xformable(cam).AddTransformOp()
rp = rep.create.render_product("/Render/FlyCamera", (w, h))
rgb = rep.AnnotatorRegistry.get_annotator("rgb")
rgb.attach(rp)


def catmull(p, t):
    """Catmull-Rom through points p at global parameter t in [0, 1]."""
    n = len(p) - 1
    s = min(t * n, n - 1e-9)
    i = int(s)
    u = s - i
    p0, p1, p2, p3 = p[max(i - 1, 0)], p[i], p[i + 1], p[min(i + 2, n)]
    return 0.5 * ((2 * p1) + (-p0 + p2) * u + (2 * p0 - 5 * p1 + 4 * p2 - p3) * u * u + (-p0 + 3 * p1 - 3 * p2 + p3) * u ** 3)


eyes = np.array([e for e, _ in WAYPOINTS], float)
looks = np.array([l for _, l in WAYPOINTS], float)
frames = int(a.seconds * a.fps)
for f in range(frames):
    t = 0.5 - 0.5 * math.cos(math.pi * f / (frames - 1))  # ease in and out
    eye, look = catmull(eyes, t), catmull(looks, t)
    fwd = (look - eye) / np.linalg.norm(look - eye)
    right = np.cross(fwd, [0, 0, 1.0]); right /= np.linalg.norm(right)
    up = np.cross(right, fwd)
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = right, up, -fwd, eye
    op.Set(Gf.Matrix4d(m.T.tolist()))
    rep.orchestrator.step(rt_subframes=a.subframes, delta_time=0.0, pause_timeline=True)
    Image.fromarray(np.asarray(rgb.get_data())[..., :3]).save(f"{a.out}/{f:05d}.png")
    if f % 60 == 0:
        print(f"frame {f}/{frames}", flush=True)
app.close()
sys.exit(0)
