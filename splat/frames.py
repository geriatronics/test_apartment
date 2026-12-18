# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "opencv-python-headless"]
# ///
# Copyright 2026 Technical University of Munich
# SPDX-License-Identifier: Apache-2.0
"""Stills from a video clip: decoded at 1920x1080, the sharpest frame (variance of the Laplacian)
of every WINDOW frames kept — at 30 fps and 10 frames, 3 stills a second, ~15 cm apart at walking
pace, which leaves the overlap structure-from-motion needs and drops most motion blur.

    uv run splat/frames.py <clip.mov> <prefix> [--window 10] [--work .cache/splat_video]
"""

import argparse
import os
import subprocess

import cv2
import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument("clip")
ap.add_argument("prefix")
ap.add_argument("--window", type=int, default=10)
ap.add_argument("--work", default=".cache/splat_video")
a = ap.parse_args()
W, H = 1920, 1080
out = f"{a.work}/images"
os.makedirs(out, exist_ok=True)
p = subprocess.Popen(["ffmpeg", "-v", "error", "-threads", "16", "-i", a.clip, "-map", "0:v:0",
                      "-vf", f"scale={W}:{H}:flags=lanczos", "-pix_fmt", "bgr24", "-f", "rawvideo", "-"],
                     stdout=subprocess.PIPE, bufsize=W * H * 3 * 4)
n, best, kept = 0, None, 0


def keep(b):
    cv2.imwrite(f"{out}/{a.prefix}_{b[1]:05d}.jpg", b[2], [cv2.IMWRITE_JPEG_QUALITY, 95])


while True:
    buf = p.stdout.read(W * H * 3)
    if len(buf) < W * H * 3:
        break
    img = np.frombuffer(buf, np.uint8).reshape(H, W, 3)
    s = cv2.Laplacian(cv2.cvtColor(cv2.resize(img, (960, 540)), cv2.COLOR_BGR2GRAY), cv2.CV_32F).var()
    if best is None or s > best[0]:
        best = (s, n, img.copy())
    n += 1
    if n % a.window == 0:
        keep(best)
        kept, best = kept + 1, None
if best:
    keep(best)
    kept += 1
print(f"{a.prefix}: {n} frames, {kept} stills")
