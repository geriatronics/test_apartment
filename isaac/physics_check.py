# Copyright 2026 Technical University of Munich
# SPDX-License-Identifier: Apache-2.0
"""Check that an apartment stage is physically stable: simulate it at rest, report what moves.

Every dynamic rigid body (movable furniture, doors, drawers) should stay where the stage puts
it; a body that drifts or jumps points at overlapping colliders or a bad joint. Runs headless in
the Isaac Sim container:

    ./python.sh /apartment/isaac/physics_check.py --stage /apartment/usd/apartment.usda

Exit status 1 when a body moves more than --tolerance.
"""

import argparse
import sys

from isaacsim import SimulationApp

ap = argparse.ArgumentParser()
ap.add_argument("--stage", required=True)
ap.add_argument("--seconds", type=float, default=5.0)
ap.add_argument("--tolerance", type=float, default=0.01, help="metres a body may move")
a, _ = ap.parse_known_args()
app = SimulationApp({"headless": True})

import numpy as np  # noqa: E402
import omni.physx  # noqa: E402
import omni.timeline  # noqa: E402
import omni.usd  # noqa: E402
from pxr import Usd, UsdGeom, UsdPhysics  # noqa: E402

omni.usd.get_context().open_stage(a.stage)
for _ in range(10):
    app.update()
stage = omni.usd.get_context().get_stage()
bodies = []
for prim in stage.Traverse():
    if prim.HasAPI(UsdPhysics.RigidBodyAPI):
        kin = prim.GetAttribute("physics:kinematicEnabled").Get()
        if not kin and UsdPhysics.RigidBodyAPI(prim).GetRigidBodyEnabledAttr().Get() is not False:
            bodies.append(str(prim.GetPath()))
xc = UsdGeom.XformCache(Usd.TimeCode.Default())
start = {b: np.array(xc.GetLocalToWorldTransform(stage.GetPrimAtPath(b)).ExtractTranslation()) for b in bodies}

physx = omni.physx.get_physx_interface()
timeline = omni.timeline.get_timeline_interface()
timeline.play()
steps = int(a.seconds * 60)
for _ in range(steps):
    app.update()
moved = []
for b in bodies:
    t = physx.get_rigidbody_transformation(b)
    if not t or not t.get("ret_val", True):
        continue
    d = float(np.linalg.norm(np.array(t["position"]) - start[b]))
    moved.append((d, b))
timeline.stop()
moved.sort(reverse=True)
bad = [(d, b) for d, b in moved if d > a.tolerance]
print(f"[physics_check] {len(moved)} dynamic bodies, {a.seconds:.0f} s at rest; moved more than {a.tolerance * 100:.0f} cm: {len(bad)}", flush=True)
for d, b in moved[:25]:
    print(f"[physics_check] {d * 100:8.1f} cm  {b}", flush=True)
app.close()
sys.exit(1 if bad else 0)
