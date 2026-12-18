# Copyright 2026 Technical University of Munich
# SPDX-License-Identifier: Apache-2.0
"""Drop cameras without images from a COLMAP cameras.bin (the anchors' stay listed after they are
deregistered, and 3DGRUT's loader refuses a camera without an image). For 3DGRUT's input only:
COLMAP itself then misses the cameras its rig records name.

    python3 prune_cameras.py <sparse dir>
"""

import struct
import sys

d = sys.argv[1]
b = open(f"{d}/images.bin", "rb").read()
o, used = 8, set()
for _ in range(struct.unpack("<Q", b[:8])[0]):
    _, cid = struct.unpack("<I56xI", b[o:o + 64])  # image id, qvec, tvec, camera id
    used.add(cid)
    o += 64
    o = b.index(b"\0", o) + 1  # name
    n2d = struct.unpack("<Q", b[o:o + 8])[0]
    o += 8 + 24 * n2d  # points2D: x, y, point3D id
NPARAMS = {0: 3, 1: 4, 2: 4, 3: 5, 4: 8, 5: 8, 6: 12}
b = open(f"{d}/cameras.bin", "rb").read()
o, keep = 8, []
for _ in range(struct.unpack("<Q", b[:8])[0]):
    cid, model = struct.unpack("<ii", b[o:o + 8])
    size = 24 + 8 * NPARAMS[model]
    if cid in used:
        keep.append(b[o:o + size])
    o += size
open(f"{d}/cameras.bin", "wb").write(struct.pack("<Q", len(keep)) + b"".join(keep))
print(f"cameras: {len(keep)} with images kept")
