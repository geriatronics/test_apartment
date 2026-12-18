# Copyright 2026 Technical University of Munich
# SPDX-License-Identifier: Apache-2.0
"""The placeholder furniture of layout/apartment.yaml, as boxes.

tools/build_layer.py (USD) and tools/usd_to_mjcf.py (MJCF) both build placeholders from here, so
the two versions of the apartment cannot drift apart. Everything is in the item's own frame:
x along its width, y along its depth, z up from its base; a box is (centre, half size, colour, yaw
in degrees). A colour is an sRGB rgba list or a finish: a dict with `rgba` and optionally
`roughness`, `metallic` and `texture` (an image path from the repository root, `texsize` metres per
tile, wood grain along u), which `box_mesh` maps onto the box.

`placeholder_boxes` gives the boxes of a rigid placeholder. `kitchen_parts` gives a kitchen run as
parts: one static carcass and the drawers and doors that move on it, each with its joint.
"""

HANDLE_RGBA = [0.06, 0.06, 0.06, 1]  # black T-bar handles


def rgba_of(color) -> list:
    """The plain rgba of a colour (a finish's own, for what cannot show the rest)."""
    return list(color["rgba"]) if isinstance(color, dict) else list(color)


def box_mesh(c, half, texsize: float):
    """A box as 24 vertices (4 per face, so each face has its own UVs) and 12 triangles, with UVs
    in metres / `texsize` from the item frame's origin, so neighbouring boxes continue the pattern.
    u runs along x on the top, bottom, front and back faces and along y on the ends."""
    import itertools

    verts, uvs, tris = [], [], []
    for axis, sign in itertools.product(range(3), (-1, 1)):
        a, b = (axis + 1) % 3, (axis + 2) % 3  # in-face axes, right-handed with the normal
        if sign < 0:
            a, b = b, a
        base = len(verts)
        for sa, sb in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            p = [0.0, 0.0, 0.0]
            p[axis], p[a], p[b] = sign * half[axis], sa * half[a], sb * half[b]
            verts.append(p)
            w = [c[i] + p[i] for i in range(3)]
            uv = (w[0], w[1]) if axis == 2 else (w[0], w[2]) if axis == 1 else (w[1], w[2])
            uvs.append((uv[0] / texsize, uv[1] / texsize))
        tris += [(base, base + 1, base + 2), (base, base + 2, base + 3)]
    return verts, uvs, tris


def placeholder_boxes(item: dict):
    """The boxes of a rigid placeholder (shapes box, kallax, table, bed)."""
    shape, rgba = item["shape"], item.get("rgba", [0.8, 0.8, 0.8, 1])
    out = []

    def box(c, half, color=rgba, yaw=0.0):
        out.append((c, half, color, yaw))

    if shape == "box":
        w, d, h = item["size"]
        box([0, 0, h / 2], [w / 2, d / 2, h / 2])
    elif shape == "kallax":  # IKEA Kallax: 33.5 cm cells, 39 mm outer and 16 mm inner boards, 39 cm deep
        cols, rows = item.get("cells", [4, 4])
        cell, outer, inner, d = 0.335, 0.039, 0.016, 0.39
        w = cols * cell + (cols - 1) * inner + 2 * outer
        h = rows * cell + (rows - 1) * inner + 2 * outer
        for sx in (-1, 1):
            box([sx * (w - outer) / 2, 0, h / 2], [outer / 2, d / 2, h / 2])
        for z in (outer / 2, h - outer / 2):
            box([0, 0, z], [w / 2 - outer, d / 2, outer / 2])
        for i in range(1, cols):
            box([-w / 2 + outer + i * cell + (i - 0.5) * inner, 0, h / 2], [inner / 2, d / 2, h / 2 - outer])
        for i in range(1, rows):
            box([0, 0, outer + i * cell + (i - 0.5) * inner], [w / 2 - outer, d / 2, inner / 2])
    elif shape == "table":
        w, d, h = item["size"]
        top = 0.025
        box([0, 0, h - top / 2], [w / 2, d / 2, top / 2])
        if item.get("foot") == "star":
            box([0, 0, (h - top) / 2], [0.03, 0.03, (h - top) / 2])
            for yaw in (45, 135):
                box([0, 0, 0.015], [0.35 * min(w, d), 0.025, 0.015], yaw=yaw)
        else:  # two side legs on floor bars, as a standing desk's frame
            for sx in (-1, 1):
                x = sx * (w / 2 - 0.12)
                box([x, 0, (h - top) / 2], [0.035, 0.035, (h - top) / 2])
                box([x, 0, 0.015], [0.035, d * 0.45, 0.015])
    elif shape == "bed":
        length, width, h = item["size"]
        frame, mattress = item.get("frame_rgba", rgba), item.get("mattress_rgba", [0.9, 0.9, 0.9, 1])
        base = h - 0.14
        box([0, 0, base / 2 + 0.05], [length / 2 - 0.05, width / 2 - 0.03, base / 2 - 0.05], frame)
        box([0, 0, base + 0.07], [length / 2 - 0.06, width / 2 - 0.04, 0.07], mattress)
        for sx in (-1, 1):
            box([sx * (length / 2 - 0.02), 0, 0.45], [0.02, width / 2, 0.45], frame)
    else:
        raise SystemExit(f"layout: unknown shape {shape!r}")
    return out


# ------------------------------------------------------------------------------------------------
# Kitchen run. Frame: origin at the run's left end, on the floor, in the plane of the fronts; x along
# the run, y from the fronts back to the wall (fronts face -y), z up.

BOARD = 0.018  # carcass boards
FRONT = 0.019  # front panels
GAP = 0.003  # between neighbouring fronts
DRAWER_DEPTH = 0.47
DRAWER_TRAVEL = 0.42
DRAWER_DAMPING = 20.0  # N s/m: 10 N holds a drawer at 0.5 m/s
DOOR_DAMPING = 0.03  # N m s/deg (PhysX angular drive units): 5 N m swings a door 90 deg in 0.5 s
DRAWER_MASS, DOOR_MASS = 6.0, 4.0


def _handle(boxes, cx, cz, length, vertical=False, rgba=HANDLE_RGBA):
    """A T-bar handle on a front whose face is the plane y = 0: the bar 30 mm out, on two posts."""
    bar = [0.006, 0.006, length / 2] if vertical else [length / 2, 0.006, 0.006]
    boxes.append(([cx, -0.030, cz], bar, rgba, 0.0))
    for s in (-1, 1):
        off = s * (length / 2 - 0.012)
        c = [cx, -0.0135, cz + off] if vertical else [cx + off, -0.0135, cz]
        boxes.append((c, [0.005, 0.0105, 0.005], rgba, 0.0))


def _front(boxes, x0, x1, z0, z1, rgba, shaker):
    """A front panel over x0..x1, z0..z1, face in the plane y = 0 (the panel lies behind it).

    A shaker front is drawn as a flat panel recessed 5 mm behind a 60 mm frame."""
    w, h = x1 - x0, z1 - z0
    if not shaker:
        boxes.append(([(x0 + x1) / 2, FRONT / 2, (z0 + z1) / 2], [w / 2, FRONT / 2, h / 2], rgba, 0.0))
        return
    rail = _rail(w, h)
    inner = FRONT - 0.005
    boxes.append(([(x0 + x1) / 2, 0.005 + inner / 2, (z0 + z1) / 2], [w / 2 - rail, inner / 2, h / 2 - rail], rgba, 0.0))
    for z in (z0 + rail / 2, z1 - rail / 2):  # rails
        boxes.append(([(x0 + x1) / 2, FRONT / 2, z], [w / 2, FRONT / 2, rail / 2], rgba, 0.0))
    for x in (x0 + rail / 2, x1 - rail / 2):  # stiles
        boxes.append(([x, FRONT / 2, (z0 + z1) / 2], [rail / 2, FRONT / 2, h / 2 - rail], rgba, 0.0))


def _carcass(boxes, x0, x1, z0, z1, depth, rgba, shelves=()):
    """An open carcass behind the fronts: sides, bottom, back, optional top and shelves."""
    w = x1 - x0
    y0, y1 = FRONT, depth
    yc, dh = (y0 + y1) / 2, (y1 - y0) / 2
    for x in (x0 + BOARD / 2, x1 - BOARD / 2):
        boxes.append(([x, yc, (z0 + z1) / 2], [BOARD / 2, dh, (z1 - z0) / 2], rgba, 0.0))
    boxes.append(([(x0 + x1) / 2, y1 - BOARD / 2, (z0 + z1) / 2], [w / 2 - BOARD, BOARD / 2, (z1 - z0) / 2], rgba, 0.0))
    for z in (z0 + BOARD / 2, *shelves):
        boxes.append(([(x0 + x1) / 2, yc - BOARD / 2, z], [w / 2 - BOARD, dh - BOARD / 2, BOARD / 2], rgba, 0.0))


def _rail(w, h):
    """The frame width of a shaker front of this size."""
    return min(0.06, w / 5, h / 5)


def _drawer(x0, x1, z0, z1, rgba, shaker, handle, name, hcol=HANDLE_RGBA, handle_len=None):
    """A drawer: its front (face at y = 0) and an open box behind it, sliding out along -y.
    A `top` handle sits on a shaker front's top rail, 60 mm below the top of a plain one."""
    boxes = []
    _front(boxes, x0 + GAP, x1 - GAP, z0 + GAP, z1 - GAP, rgba, shaker)
    if handle == "top":
        hz = z1 - GAP - (_rail(x1 - x0 - 2 * GAP, z1 - z0 - 2 * GAP) / 2 if shaker else 0.06)
    else:
        hz = (z0 + z1) / 2
    if handle_len is None:
        handle_len = min(0.32, 0.4 * (x1 - x0)) if x1 - x0 > 0.6 else 0.16
    _handle(boxes, (x0 + x1) / 2, hz, handle_len, rgba=hcol)
    bx0, bx1 = x0 + BOARD + 0.012, x1 - BOARD - 0.012  # runners between box and carcass
    bz0, bz1 = z0 + 0.02, max(z0 + 0.06, z1 - 0.04)
    y0, y1 = FRONT, FRONT + DRAWER_DEPTH
    t = 0.012
    for x in (bx0 + t / 2, bx1 - t / 2):
        boxes.append(([x, (y0 + y1) / 2, (bz0 + bz1) / 2], [t / 2, (y1 - y0) / 2, (bz1 - bz0) / 2], rgba, 0.0))
    boxes.append((([(bx0 + bx1) / 2, y1 - t / 2, (bz0 + bz1) / 2]), [(bx1 - bx0) / 2 - t, t / 2, (bz1 - bz0) / 2], rgba, 0.0))
    boxes.append(([(bx0 + bx1) / 2, (y0 + y1) / 2, bz0 + t / 2], [(bx1 - bx0) / 2 - t, (y1 - y0) / 2, t / 2], rgba, 0.0))
    anchor = [(x0 + x1) / 2, FRONT, (z0 + z1) / 2]
    return dict(name=name, boxes=boxes, mass=DRAWER_MASS,
                joint=dict(type="slide", anchor=anchor, axis="Y", range=(-DRAWER_TRAVEL, 0.0), damping=DRAWER_DAMPING))


def _door(x0, x1, z0, z1, rgba, hinge, handle_len, handle_z, name, shaker=True, hcol=HANDLE_RGBA):
    """A door on a vertical hinge at its left or right edge, in the front plane; it opens outward."""
    boxes = []
    _front(boxes, x0 + GAP, x1 - GAP, z0 + GAP, z1 - GAP, rgba, shaker)
    hx = x0 + 0.045 if hinge == "right" else x1 - 0.045
    _handle(boxes, hx, handle_z, handle_len, vertical=True, rgba=hcol)
    ax = x1 - GAP if hinge == "right" else x0 + GAP
    rng = (0.0, 90.0) if hinge == "right" else (-90.0, 0.0)
    return dict(name=name, boxes=boxes, mass=DOOR_MASS,
                joint=dict(type="hinge", anchor=[ax, 0.0, (z0 + z1) / 2], axis="Z", range=rng, damping=DOOR_DAMPING))


def kitchen_parts(item: dict, name: str = "kitchen"):
    """A kitchen run: [carcass (static), moving parts...], each a dict of name, boxes, joint, mass.

    Units follow each other from x = 0 (see layout/apartment.yaml for the keys). The worktop rests
    on the base units; the sink is a hole in it with a steel basin hanging below."""
    finishes = item.get("finishes", {})
    rgba = finishes.get("body", item.get("rgba", [0.9, 0.89, 0.85, 1]))
    hcol = finishes.get("handle", HANDLE_RGBA)
    legs, top, depth = item.get("legs", 0.04), item.get("top", 0.87), item["depth"]
    carcass = []
    parts = []
    x = 0.0
    counts: dict[str, int] = {}

    def nm(kind):
        counts[kind] = counts.get(kind, 0) + 1
        return f"{name}_{kind}_{counts[kind]}"

    for unit in item["units"]:
        kind, w = unit["kind"], unit["width"]
        x0, x1 = x, x + w
        if kind == "drawers":  # fronts from the bottom up: heights, `shaker` per front, handle top/middle
            _carcass(carcass, x0, x1, legs, top, depth, rgba)
            z = legs
            for i, h in enumerate(unit["fronts"]):
                shaker = unit.get("shaker", [True] * len(unit["fronts"]))[i]
                handle = unit.get("handles", ["middle"] * len(unit["fronts"]))[i]
                parts.append(_drawer(x0, x1, z, z + h, rgba, shaker, handle, nm("drawer"), hcol, unit.get("handle_length")))
                z += h
        elif kind == "door":
            _carcass(carcass, x0, x1, legs, top, depth, rgba, shelves=[legs + (top - legs) * 0.5])
            parts.append(_door(x0, x1, legs, top, rgba, unit.get("hinge", "right"), 0.16, top - 0.12, nm("door"), hcol=hcol))
        elif kind == "dishwasher":  # an appliance behind a flat front, set back by `recess`
            r = unit.get("recess", 0.0)
            carcass.append(([(x0 + x1) / 2, r + FRONT + (depth - FRONT - r) / 2, (legs + top) / 2],
                            [w / 2 - GAP, (depth - FRONT - r) / 2, (top - legs) / 2], finishes.get("appliance", [0.75, 0.75, 0.76, 1]), 0.0))
            fb = []
            _front(fb, x0 + GAP, x1 - GAP, legs + GAP, top - GAP, rgba, False)
            _handle(fb, (x0 + x1) / 2, top - 0.05, 0.22, rgba=finishes.get("appliance_handle", [0.8, 0.8, 0.82, 1]))
            carcass += [([c[0], c[1] + r, c[2]], h, col, yaw) for c, h, col, yaw in fb]
        elif kind == "tall":  # floor-to-`height` cabinet, doors from the bottom up
            height = unit["height"]
            splits = unit["doors"]
            shelves = [legs + (height - legs) * f for f in (0.25, 0.45, 0.65, 0.85)]
            _carcass(carcass, x0, x1, legs, height, depth, rgba, shelves=shelves)
            carcass.append(([(x0 + x1) / 2, (FRONT + depth) / 2, height - BOARD / 2], [w / 2, (depth - FRONT) / 2, BOARD / 2], rgba, 0.0))
            z = legs
            hl = unit.get("handle_length", 0.40)
            for i, h in enumerate(splits):  # the handles near the split, 15 mm off the doors' meeting edges
                hz = z + h - 0.015 - hl / 2 if i == 0 else z + 0.015 + hl / 2
                parts.append(_door(x0, x1, z, z + h, rgba, unit.get("hinge", "right"), hl, hz, nm("door"), hcol=hcol))
                z += h
        elif kind != "gap":
            raise SystemExit(f"layout: {name}: unknown kitchen unit {kind!r}")
        x = x1

    wt = item["worktop"]
    wrgba, wz1 = finishes.get("worktop", [0.43, 0.32, 0.23, 1]), wt["top"]
    wz0 = wz1 - wt.get("thickness", 0.038)
    wx0, wx1, wy0, wy1 = 0.0, wt["length"], wt["front"], wt["back"]
    sink = item.get("sink")
    if sink:  # hole of the basin's size, rim on top, basin below
        sx, sy = sink["xy"]
        hw, hd = sink["size"][0] / 2, sink["size"][1] / 2
        steel = finishes.get("steel", [0.62, 0.63, 0.64, 1])
        zc, zh = (wz0 + wz1) / 2, (wz1 - wz0) / 2
        carcass.append(([(wx0 + sx - hw) / 2, (wy0 + wy1) / 2, zc], [(sx - hw - wx0) / 2, (wy1 - wy0) / 2, zh], wrgba, 0.0))
        carcass.append(([(sx + hw + wx1) / 2, (wy0 + wy1) / 2, zc], [(wx1 - sx - hw) / 2, (wy1 - wy0) / 2, zh], wrgba, 0.0))
        carcass.append(([sx, (wy0 + sy - hd) / 2, zc], [hw, (sy - hd - wy0) / 2, zh], wrgba, 0.0))
        carcass.append(([sx, (sy + hd + wy1) / 2, zc], [hw, (wy1 - sy - hd) / 2, zh], wrgba, 0.0))
        rim, t, deep = 0.02, 0.002, sink.get("depth", 0.15)
        carcass.append(([sx, sy - hd - rim / 2 + 0.005, wz1 + t / 2], [hw + rim, rim / 2 + 0.005, t / 2], steel, 0.0))
        carcass.append(([sx, sy + hd + rim / 2 - 0.005, wz1 + t / 2], [hw + rim, rim / 2 + 0.005, t / 2], steel, 0.0))
        for s in (-1, 1):
            carcass.append(([sx + s * (hw + rim / 2 - 0.005), sy, wz1 + t / 2], [rim / 2 + 0.005, hd - 0.01, t / 2], steel, 0.0))
        bz0 = wz1 - deep
        carcass.append(([sx, sy, bz0 + 0.001], [hw, hd, 0.001], steel, 0.0))
        for s in (-1, 1):
            carcass.append(([sx + s * (hw - 0.001), sy, (bz0 + wz1) / 2], [0.001, hd, deep / 2], steel, 0.0))
            carcass.append(([sx, sy + s * (hd - 0.001), (bz0 + wz1) / 2], [hw, 0.001, deep / 2], steel, 0.0))
        tap = finishes.get("chrome", [0.8, 0.81, 0.82, 1])
        ty = sy + hd + rim + 0.03
        carcass.append(([sx, ty, wz1 + 0.045], [0.022, 0.022, 0.045], tap, 0.0))  # low mixer body
        carcass.append(([sx, ty - 0.1, wz1 + 0.065], [0.01, 0.08, 0.01], tap, 0.0))  # swivel spout
        carcass.append(([sx, ty + 0.015, wz1 + 0.1], [0.008, 0.035, 0.006], tap, 0.0))  # lever on top
    else:
        carcass.append((([(wx0 + wx1) / 2, (wy0 + wy1) / 2, (wz0 + wz1) / 2]), [(wx1 - wx0) / 2, (wy1 - wy0) / 2, (wz1 - wz0) / 2], wrgba, 0.0))
    # legs under every base unit's corners would add many tiny colliders; the carcass starts at
    # `legs` height and the gap below stays open, as the real kitchen's does
    return [dict(name=name, boxes=carcass, mass=None, joint=None), *parts]

