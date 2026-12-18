# Copyright 2026 Technical University of Munich
# SPDX-License-Identifier: Apache-2.0
"""Unpack the trained splat (a .usdz over GitHub's 100 MiB file limit) into the repository: its
partition files as they are, under a root layer without the training cameras.

    python3 splat/publish.py [.cache/splat_pinhole/apartment.usdz] [usd/background/apartment_daylight]
"""

import os
import re
import sys
import zipfile

src = sys.argv[1] if len(sys.argv) > 1 else ".cache/splat_pinhole/apartment.usdz"
out = sys.argv[2] if len(sys.argv) > 2 else "usd/background/apartment_daylight"
name = os.path.basename(out)
z = zipfile.ZipFile(src)
parts = sorted(n for n in z.namelist() if re.fullmatch(r"gaussians_\d+\.usdc", n))
os.makedirs(out, exist_ok=True)
for f in os.listdir(out):
    if re.fullmatch(r"gaussians_\d+\.usdc", f) and f not in parts:
        os.remove(f"{out}/{f}")
for n in parts:
    with open(f"{out}/{n}", "wb") as f:
        f.write(z.read(n))
    print(f"{out}/{n}: {os.path.getsize(f'{out}/{n}') / 2**20:.1f} MiB")
refs = "\n".join(f'    over "{os.path.splitext(n)[0]}" (\n        prepend references = @{n}@\n    )\n    {{\n    }}\n'
                 for n in parts)
with open(f"{out}/{name}.usda", "w") as f:
    f.write(f'''#usda 1.0
(
    "Gaussian splat of the apartment (NVIDIA 3DGRUT), model frame: metres, Z up; see splat/README.md."
    customLayerData = {{
        dictionary renderSettings = {{
            int "rtx:post:tonemap:op" = 2
        }}
    }}
    defaultPrim = "World"
    metersPerUnit = 1
    upAxis = "Z"
)

def Xform "World"
{{
{refs}}}
''')
print(f"{out}/{name}.usda: {len(parts)} partitions")
