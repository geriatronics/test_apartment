# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "pycolmap"]
# ///
# Copyright 2026 Technical University of Munich
# SPDX-License-Identifier: Apache-2.0
"""Similarity reconstruction -> model frame from the registered anchors: their camera centres in
the reconstruction against their ARKit centres in the model frame (Umeyama inside RANSAC, 10 cm
inlier threshold). Writes sfm_to_model.json and reports the residuals per room scan.

    uv run splat/fit.py [--work .cache/splat_video]
"""

import argparse
import json

import numpy as np
import pycolmap

ap = argparse.ArgumentParser()
ap.add_argument("--work", default=".cache/splat_video")
a = ap.parse_args()
centres = json.load(open(f"{a.work}/anchors.json"))["centres"]
rec = pycolmap.Reconstruction(f"{a.work}/sparse_anchor")
names, X, Y = [], [], []
for im in rec.images.values():
    if im.name in centres and im.has_pose:
        names.append(im.name)
        X.append(im.projection_center())
        Y.append(centres[im.name])
X, Y = np.array(X), np.array(Y)


def umeyama(X, Y):
    mx, my = X.mean(0), Y.mean(0)
    U, D, Vt = np.linalg.svd((Y - my).T @ (X - mx) / len(X))
    S = np.eye(3)
    S[2, 2] = np.sign(np.linalg.det(U @ Vt))
    R = U @ S @ Vt
    s = np.trace(np.diag(D) @ S) / (X - mx).var(0).sum()
    return s, R, my - s * R @ mx


rng = np.random.default_rng(0)
best = None
for _ in range(5000):
    i = rng.choice(len(X), 4, replace=False)
    s, R, t = umeyama(X[i], Y[i])
    inl = np.linalg.norm(X @ (s * R).T + t - Y, axis=1) < 0.10
    if best is None or inl.sum() > best.sum():
        best = inl
s, R, t = umeyama(X[best], Y[best])
res = np.linalg.norm(X @ (s * R).T + t - Y, axis=1)
print(f"{len(X)} anchors registered; scale {s:.4f} m/unit, {best.sum()} inliers, "
      f"residual median {np.median(res[best]) * 100:.1f} cm, p90 {np.percentile(res[best], 90) * 100:.1f} cm")
for scan in sorted({n.split("/")[0] for n in names}):
    k = np.array([n.startswith(scan + "/") for n in names])
    print(f"  {scan}: {k.sum()} anchors, median residual {np.median(res[k]) * 100:.1f} cm")
M = np.eye(4)
M[:3, :3], M[:3, 3] = s * R, t
json.dump({"transform": M.tolist(), "scale": float(s), "anchors": len(X), "inliers": int(best.sum()),
           "residual_median_cm": float(np.median(res[best]) * 100)}, open(f"{a.work}/sfm_to_model.json", "w"), indent=1)
