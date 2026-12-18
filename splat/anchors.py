# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless"]
# ///
# Copyright 2026 Technical University of Munich
# SPDX-License-Identifier: Apache-2.0
"""Anchor frames that place the reconstruction in the model frame: every 4th RGB still of the
LiDAR room scans (3D Scanner App "All Data" exports), with its camera centre in the model frame —
the ARKit pose carried over by the scan's solved ARKit->model transform. Written without the EXIF
rotation, so the pixels match the stored intrinsics. Also writes, for splat/anchor.sh, one pinhole
camera per scan and the pairs to match (each anchor with every 3rd video still: vocabulary-tree
retrieval pairs anchors mostly with each other).

The floor-plan search used for the 2026-11 scan fails on this footage: most of its sparse points
lie in the lab hall seen through the apartment's glass walls.

    uv run splat/anchors.py [--scans .cache/scan_2026-12-16] [--work .cache/splat_video]
"""

import argparse
import json
import os
import re
import zipfile

import cv2
import numpy as np

# the room scans whose registration holds; the full scan drifts, the mirror take is distorted
SCANS = {"bed": "bed/bed_alldata_15_44_59.zip", "couch": "couch/couch_alldata_15_48_28.zip",
         "counter": "counter/counter_alldata_15_46_17.zip", "table": "table/table_alldata_15_47_30.zip",
         "toilet": "toilet/toilet_alldata_14_52_48.zip"}
ap = argparse.ArgumentParser()
ap.add_argument("--scans", default=".cache/scan_2026-12-16")
ap.add_argument("--work", default=".cache/splat_video")
a = ap.parse_args()
T = json.load(open(f"{a.scans}/pointcloud_to_model.json"))  # p_model = T @ p_arkit, per scan
video = sorted(f for f in os.listdir(f"{a.work}/images") if f.endswith(".jpg"))
centres, cams = {}, {}
for scan, zp in SCANS.items():
    z = zipfile.ZipFile(f"{a.scans}/room_scan_2026-12-16/lidar/{zp}")
    jpgs = sorted(n for n in z.namelist() if re.search(r"frame_\d+\.jpg$", n))[::4]
    Tm = np.array(T[scan]["T_arkit_to_model"])
    os.makedirs(f"{a.work}/images/anchor_{scan}", exist_ok=True)
    K = []
    for n in jpgs:
        meta = json.loads(z.read(n.replace(".jpg", ".json")))
        im = cv2.imdecode(np.frombuffer(z.read(n), np.uint8), cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
        name = f"anchor_{scan}/{os.path.basename(n)}"
        cv2.imwrite(f"{a.work}/images/{name}", im, [cv2.IMWRITE_JPEG_QUALITY, 95])
        pose = np.array(meta["cameraPoseARFrame"]).reshape(4, 4)  # camera to ARKit world
        centres[name] = (Tm @ pose[:, 3])[:3].tolist()
        k = meta["intrinsics"]
        K.append([k[0], k[4], k[2], k[5]])
    cams[scan] = np.median(K, 0).tolist()
    with open(f"{a.work}/anchor_list_{scan}.txt", "w") as f:
        f.writelines(f"anchor_{scan}/{os.path.basename(n)}\n" for n in jpgs)
    print(f"{scan}: {len(jpgs)} anchors")
json.dump({"centres": centres, "cameras": cams}, open(f"{a.work}/anchors.json", "w"), indent=1)
with open(f"{a.work}/anchor_cameras.txt", "w") as f:
    f.writelines(f"{s} {','.join('%.3f' % v for v in k)}\n" for s, k in cams.items())
with open(f"{a.work}/anchor_pairs.txt", "w") as f:
    f.writelines(f"{n} {v}\n" for n in sorted(centres) for v in video[::3])
