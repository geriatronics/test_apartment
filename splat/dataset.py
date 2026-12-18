# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless", "pycolmap"]
# ///
# Copyright 2026 Technical University of Munich
# SPDX-License-Identifier: Apache-2.0
"""Training dataset in the model frame: the reconstruction moved by sfm_to_model.json, the anchors
dropped (they only placed it), the stills white-balanced with one gain per channel in linear light
— taken from the white walls (bright, unsaturated pixels) — because the camera's fixed 3700 K
left the daylight scene blue.

    uv run splat/dataset.py [--work .cache/splat_video] [--out .cache/splat_data]
"""

import argparse
import glob
import json
import os

import cv2
import numpy as np
import pycolmap

ap = argparse.ArgumentParser()
ap.add_argument("--work", default=".cache/splat_video")
ap.add_argument("--out", default=".cache/splat_data")
a = ap.parse_args()
lut = np.arange(256) / 255.0
lin = np.where(lut <= 0.04045, lut / 12.92, ((lut + 0.055) / 1.055) ** 2.4)


def srgb(x):
    x = np.clip(x, 0, 1)
    return np.round(255 * np.where(x <= 0.0031308, x * 12.92, 1.055 * x ** (1 / 2.4) - 0.055)).astype(np.uint8)


# white balance from the walls of every 25th still
walls = []
for f in sorted(glob.glob(f"{a.work}/images/*.jpg"))[::25]:
    im = cv2.imread(f)
    hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)
    m = (hsv[..., 2] > 150) & (hsv[..., 2] < 250) & (hsv[..., 1] < 70)
    walls.append(lin[im[m]])
wall = np.median(np.concatenate(walls), 0)  # BGR, linear
gain = wall[1] / wall
print(f"white balance gains (R, G, B): {gain[2]:.3f} {gain[1]:.3f} {gain[0]:.3f}")
luts = [srgb(lin * g) for g in gain]

M = np.array(json.load(open(f"{a.work}/sfm_to_model.json"))["transform"])
s = np.cbrt(np.linalg.det(M[:3, :3]))
rec = pycolmap.Reconstruction(f"{a.work}/sparse_anchor")
for f in {im.frame_id for im in rec.images.values() if im.name.startswith("anchor") and im.has_pose}:
    rec.deregister_frame(f)
rec.transform(pycolmap.Sim3d(s, pycolmap.Rotation3d(M[:3, :3] / s), M[:3, 3]))
os.makedirs(f"{a.out}/sparse/0", exist_ok=True)
os.makedirs(f"{a.out}/images", exist_ok=True)
rec.write(f"{a.out}/sparse/0")
n = 0
for im in rec.images.values():
    if im.has_pose:
        src = cv2.imread(f"{a.work}/images/{im.name}")
        cv2.imwrite(f"{a.out}/images/{im.name}", np.dstack([luts[k][src[:, :, k]] for k in range(3)]),
                    [cv2.IMWRITE_JPEG_QUALITY, 95])
        n += 1
print(f"{n} stills in {a.out}")
