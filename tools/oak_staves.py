# Copyright 2026 Technical University of Munich
# SPDX-License-Identifier: Apache-2.0
"""Writes usd/textures/oak_staves.jpg: the kitchen worktop's butcher-block oak, 1 m x 1 m, tiling.

Staves 40 mm wide run along u (the worktop's length), each 0.3-0.9 m long, cut from the asset's
own fine oak grain and lit a little lighter or darker per stave, as the photo of 2026-12-01
(163827) shows. The mean is set to the worktop's sRGB colour picked from that photo, so neither
engine needs a tint. Seeded: the same file on every run.

    python3 tools/oak_staves.py
"""

from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
GRAIN = ROOT / "usd/Assets/cabinet_A71cf8c99Bd8a4ab0847b101e3f6f9fa4/Materials/Textures/T_64464fcbd7c7aa0001b0787a_color_front.jpg"
OUT = ROOT / "usd/textures/oak_staves.jpg"
PX = 1024  # pixels per metre and per side
STAVE = 0.040  # m
MEAN = np.array([0.43, 0.32, 0.23])  # sRGB: worktop/floor ratio of photo 163827, matched in a render


def main() -> None:
    rng = np.random.default_rng(31061)
    grain = np.asarray(Image.open(GRAIN).convert("RGB").resize((PX, PX), Image.Resampling.LANCZOS), dtype=float) / 255
    out = np.zeros((PX, PX, 3))
    rows = round(1.0 / STAVE)
    edges = np.linspace(0, PX, rows + 1).round().astype(int)
    for r in range(rows):
        y0, y1 = edges[r], edges[r + 1]
        u = rng.integers(PX)  # segments wrap around, so the tile repeats seamlessly along u
        end = u + PX
        while u < end:
            n = min(int(rng.uniform(0.3, 0.9) * PX), end - u)
            sy, sx = rng.integers(PX - (y1 - y0)), rng.integers(PX)
            piece = np.roll(grain[sy:sy + y1 - y0], -sx, axis=1)[:, :n]
            piece = piece * rng.normal(1.0, 0.06) * (1 + rng.normal(0, 0.006, 3))  # per stave tone
            cols = np.arange(u, u + n) % PX
            out[y0:y1, cols] = piece
            out[y0:y1, cols[0]] *= 0.8  # the glued joint at the stave's end
            u += n
        out[y0] *= 0.9  # and along the stave
    out *= MEAN / out.reshape(-1, 3).mean(0)
    Image.fromarray((np.clip(out, 0, 1) * 255).round().astype(np.uint8)).save(OUT, quality=90)
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
