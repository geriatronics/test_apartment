# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["mujoco==4.2.0", "pillow>=11", "numpy>=2"]
# ///
# Copyright 2026 Technical University of Munich
# SPDX-License-Identifier: Apache-2.0
"""Render the MuJoCo apartment with Studio's Filament renderer, headless.

Usage: uv run mujoco/render_views.py [--model mujoco/scene.xml] [--out .cache/mujoco_renders]
       [--size 1600x1000] [--hide-group 4] [VIEW ...]
A view is a built-in name (see VIEWS) or name=x,y,z:lookx,looky,lookz[:fovy]; without views
all built-in ones are rendered.
"""
import argparse
import pathlib

import mujoco
import numpy as np
from mujoco import mjrf
from mujoco.rendering.filament import renderer
from mujoco.studio._studio import native_viewer_cc as _viewer
from mujoco.studio import window
from PIL import Image

# name: (eye, target, vertical field of view in degrees)
VIEWS = {
    "overview": ((-1.5, -1.5, 9.0), (-1.5, 4.8, 0.0), 55),
    "bedroom": ((-2.4, 4.2, 1.7), (-4.6, 2.0, 0.5), 70),
    "living": ((-0.1, 4.4, 1.7), (1.3, 1.9, 0.5), 70),
    "kitchen": ((0.2, 5.3, 1.7), (1.0, 7.4, 0.8), 70),
    "bath": ((-3.3, 6.2, 1.7), (-5.0, 7.3, 0.6), 75),
    "bed": ((-3.3, 3.2, 1.3), (-4.6, 2.1, 0.4), 55),
    "sofa": ((0.4, 3.5, 1.2), (1.3, 1.9, 0.3), 55),
    "radiator": ((-1.3, 7.1, 0.9), (-1.35, 8.04, 0.3), 50),
}


def look(model, data, pos, target, fovy):
    cam = mujoco.MjvCamera()
    cam.type = mujoco.mjtCamera.mjCAMERA_FREE
    d = np.subtract(target, pos)
    cam.lookat[:] = target
    cam.distance = float(np.linalg.norm(d))
    cam.azimuth = float(np.degrees(np.arctan2(d[1], d[0])))
    cam.elevation = float(np.degrees(np.arcsin(d[2] / cam.distance)))
    model.vis.global_.fovy = fovy
    return cam


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="mujoco/scene.xml")
    ap.add_argument("--out", default=".cache/mujoco_renders")
    ap.add_argument("--size", default="1600x1000")
    ap.add_argument("--settle", type=float, default=0.0, help="seconds to simulate first")
    ap.add_argument("--hide-group", type=int, action="append", default=[])
    ap.add_argument("--show-group", type=int, action="append", default=[], help="e.g. 4 for the ceiling")
    ap.add_argument("views", nargs="*")
    a = ap.parse_args()
    w, h = map(int, a.size.split("x"))
    views = {v: VIEWS[v] for v in a.views if "=" not in v} if a.views else dict(VIEWS)
    for v in a.views:
        if "=" not in v:
            continue
        name, spec = v.split("=", 1)
        parts = spec.split(":")
        pos = [float(x) for x in parts[0].split(",")]
        tgt = [float(x) for x in parts[1].split(",")]
        fov = float(parts[2]) if len(parts) > 2 else 60.0
        views[name] = (pos, tgt, fov)

    model = mujoco.MjModel.from_xml_path(a.model)
    model.vis.global_.offwidth, model.vis.global_.offheight = w, h
    data = mujoco.MjData(model)
    while data.time < a.settle:
        mujoco.mj_step(model, data)
    mujoco.mj_forward(model, data)

    win = window.Window("render", w, h, "opengl_headless")
    ctx = mjrf.Context(mjrf.ContextConfig(graphics_api=mjrf.GraphicsApi.GRAPHICS_API_OPENGL))
    rend = renderer.Renderer(ctx)
    scene = _viewer.BatchedModelScene(rend.context, rend.scene("scn"), model)
    opt = mujoco.MjvOption()
    for g in a.hide_group:
        opt.geomgroup[g] = 0
    for g in a.show_group:
        opt.geomgroup[g] = 1
    pert = mujoco.MjvPerturb()
    out = pathlib.Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    pixels = np.empty((h, w, 3), dtype=np.uint8)
    rend.target("out", pixels)
    for name, (pos, tgt, fov) in views.items():
        cam = look(model, data, pos, tgt, fov)
        for _ in range(3):  # let Filament settle (shadows, IBL, temporal effects)
            win.NewFrame()
            scene.sync(w, h, model, data, pert, cam, opt, [])
            view = renderer.View(
                scene="scn", target="out",
                camera=mujoco.mjv_camera2GLCamera(model, data, cam),
                headlight=model.vis.headlight.active != 0,
                headlight_color=tuple(model.vis.headlight.diffuse),
                headlight_intensity=scene.get_headlight_intensity(),
            )
            rend.render([view])
        Image.fromarray(pixels.copy()).save(out / f"{name}.png")
        print("wrote", out / f"{name}.png")


if __name__ == "__main__":
    main()
