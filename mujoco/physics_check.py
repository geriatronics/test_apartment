# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["mujoco==4.1.0", "numpy>=2"]
# ///
# Copyright 2026 Technical University of Munich
# SPDX-License-Identifier: Apache-2.0
"""Check that the MuJoCo apartment is stable: simulate it at rest, report what moves.

Furniture, doors and drawers should stay where the model puts them; one that drifts or jumps
points at overlapping colliders or a bad joint. The counterpart of isaac/physics_check.py.

    uv run mujoco/physics_check.py

Exit status 1 when a body moves more than --tolerance or MuJoCo reports a warning.
"""

import argparse
import sys
from pathlib import Path

import mujoco
import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument("--model", default=str(Path(__file__).parent / "scene.xml"))
ap.add_argument("--seconds", type=float, default=10.0)
ap.add_argument("--tolerance", type=float, default=0.01, help="metres a body may move")
a = ap.parse_args()

model = mujoco.MjModel.from_xml_path(a.model)
data = mujoco.MjData(model)
mujoco.mj_forward(model, data)
start = data.xipos.copy()  # centres of mass, so that a swinging door counts as moving
while data.time < a.seconds:
    mujoco.mj_step(model, data)
moved = np.linalg.norm(data.xipos - start, axis=1)
warnings = sum(int(w.number) for w in data.warning)
for i in np.argsort(-moved)[:5]:
    print(f"{moved[i] * 1000:7.1f} mm  {model.body(i).name}")
bad = int((moved > a.tolerance).sum())
print(f"{a.seconds:g} s at rest: {bad} bodies moved more than {a.tolerance * 1000:g} mm, {warnings} warnings")
sys.exit(bool(bad or warnings))
