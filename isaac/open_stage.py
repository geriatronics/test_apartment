# Copyright 2026 Technical University of Munich
# SPDX-License-Identifier: Apache-2.0
"""Open a stage in the Isaac Sim GUI at start-up (passed with --exec "open_stage.py <stage>").

The viewport starts in the living room, looking at the sofa; the origin of the model frame lies
outside the scanned rooms, where a splat shows only floaters.
"""

import asyncio
import sys

import omni.kit.app
import omni.usd

path = sys.argv[1] if len(sys.argv) > 1 else "/apartment/usd/apartment.usda"
START_EYE, START_TARGET = (-1.2, 6.2, 1.6), (1.2, 2.2, 0.6)

omni.kit.app.get_app().get_extension_manager().set_extension_enabled_immediate("omni.rtx.spg", True)


async def _open():
    await omni.usd.get_context().open_stage_async(path)
    for _ in range(10):
        await omni.kit.app.get_app().next_update_async()
    from isaacsim.core.utils.viewports import set_camera_view

    set_camera_view(eye=list(START_EYE), target=list(START_TARGET), camera_prim_path="/OmniverseKit_Persp")
    print(f"[apartment] opened {path}", flush=True)


asyncio.ensure_future(_open())
