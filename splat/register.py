# Similarity SfM -> model: floor plane for "up", then a global floor-plan search over scale and yaw
# (FFT cross-correlation of wall images against the registered scan), then rigid 3D ICP.
import json, numpy as np, open3d as o3d, pycolmap
from scipy import ndimage
rec = pycolmap.Reconstruction(".cache/sfm_gpu/sparse/1")
P = np.array([p.xyz for p in rec.points3D.values()])
C = np.array([im.projection_center() for im in rec.images.values()])
# keep the room: points near the cameras, not the outdoors seen through the windows
ax0 = np.array([im.cam_from_world().rotation.matrix()[0] for im in rec.images.values()]).mean(0); ax0 /= np.linalg.norm(ax0)
cc = np.median(C, 0)
horiz = lambda v: (v - cc) - np.outer((v - cc) @ ax0, ax0)
rad = np.percentile(np.linalg.norm(horiz(C), axis=1), 98) + 1.5
keep = (np.linalg.norm(horiz(P), axis=1) < rad) & (np.abs((P - cc) @ ax0) < 4)
print(f"room crop: {keep.sum()} of {len(P)} points (radius {rad:.1f} units)")
P = P[keep]
pc = o3d.geometry.PointCloud(o3d.utility.Vector3dVector(P)); pc, _ = pc.remove_statistical_outlier(20, 2.0); P = np.asarray(pc.points)
# up: the phone was held upright and the frames are stored turned by 90 deg, so every camera's
# image x-axis is (nearly) vertical; its sign puts most points below the cameras (floor > roof)
ax = np.array([im.cam_from_world().rotation.matrix()[0] for im in rec.images.values()]).mean(0)
up = ax / np.linalg.norm(ax)
h = (P - C.mean(0)) @ up
if (h < 0).mean() < 0.5: up = -up
# floor: among planes within 15 deg of up, the lowest one with many points
z = up; rest = pc
best_plane = None
for _ in range(10):
    plane, inl = rest.segment_plane(0.01 * np.ptp(P, 0).max(), 3, 2000)
    nn = np.array(plane[:3]); nn /= np.linalg.norm(nn)
    pts = np.asarray(rest.points)[inl]
    if abs(nn @ up) > np.cos(np.radians(15)):
        lvl = np.median(pts @ up)
        below = lvl < np.median(C @ up) - 0.1 * np.ptp(C @ up)
        if below and (best_plane is None or len(inl) > best_plane[2]):  # the largest: reflections are sparser
            best_plane = (lvl, nn if nn @ up > 0 else -nn, len(inl))
    rest = rest.select_by_index(inl, invert=True)
lvl, z, nfloor = best_plane
print(f"floor plane: {nfloor} points, {np.degrees(np.arccos(abs(z @ up))):.1f} deg from the camera up")
d = -lvl
x = np.cross([0, 1, 0], z); x /= np.linalg.norm(x); y = np.cross(z, x)
R0 = np.stack([x, y, z]); t0 = np.array([0, 0, -lvl])
Q = P @ R0.T + t0
S = np.load(".cache/analysis/scan_points.npy").astype(float)
S = S[(S[:, 0] > -5.5) & (S[:, 0] < 2.5) & (S[:, 1] > 1.1) & (S[:, 1] < 8.5) & (S[:, 2] < 3.3)]
cell, N = 0.05, 512
def raster(xy, centre):
    i = np.floor((xy - centre) / cell + N / 2).astype(int); k = (i >= 0).all(1) & (i < N).all(1)
    im = np.zeros((N, N)); np.add.at(im, (i[k, 1], i[k, 0]), 1); return np.minimum(im, 3)
sc = np.median(S, 0)[:2]
B = raster(S[(S[:, 2] > 0.3) & (S[:, 2] < 2.5), :2], sc)
B = ndimage.gaussian_filter(B, 1.5); FB = np.conj(np.fft.rfft2(B))
cam_h = np.median((C @ R0.T + t0)[:, 2]); s0 = 1.45 / cam_h
best = (-1,)
qz = Q[:, 2]
for s in np.geomspace(0.3, 1.2, 61):
    mid = (qz * s > 0.3) & (qz * s < 2.5)
    for yaw in range(0, 360, 3):
        a = np.radians(yaw); R = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
        xy = (Q[mid, :2] * s) @ R.T
        c = np.median(xy, 0)
        A = raster(xy, c)
        corr = np.fft.irfft2(np.fft.rfft2(A) * FB, s=(N, N))
        j, i = np.unravel_index(np.argmax(corr), corr.shape)
        score = corr[j, i] / max(A.sum(), 1)
        if score > best[0]:
            dj, di = (j + N // 2) % N - N // 2, (i + N // 2) % N - N // 2
            best = (score, s, yaw, c, (di, dj))
score, s, yaw, c, (di, dj) = best
# xy_model = R (s q) - c - shift*cell + sc   (A pixel = B pixel - shift)
a = np.radians(yaw); Rz = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
T = np.eye(4); T[:3, :3] = s * Rz; T[:2, 3] = sc - c - np.array([di, dj]) * cell
print(f"floor-plan search: scale {s:.4f} (guess {s0:.4f}), yaw {yaw}, score {score:.3f}")
src = o3d.geometry.PointCloud(o3d.utility.Vector3dVector(Q))
tgt = o3d.geometry.PointCloud(o3d.utility.Vector3dVector(S)).voxel_down_sample(0.03); tgt.estimate_normals()
icp = o3d.pipelines.registration
for thr in (0.2, 0.08, 0.04):
    r = icp.registration_icp(src, tgt, thr, T, icp.TransformationEstimationPointToPoint(with_scaling=False)); T = r.transformation
print(f"rigid ICP: fitness {r.fitness:.3f} rmse {r.inlier_rmse*100:.1f} cm")
r2 = icp.registration_icp(src, tgt, 0.04, T, icp.TransformationEstimationPointToPoint(with_scaling=True))
s2 = np.cbrt(np.linalg.det(r2.transformation[:3, :3]))
print(f"with scale refinement: fitness {r2.fitness:.3f} rmse {r2.inlier_rmse*100:.1f} cm scale {s2:.4f}")
if r2.fitness >= r.fitness * 0.98: T = r2.transformation
full = np.eye(4); full[:3, :3] = R0; full[:3, 3] = t0
M = T @ full
json.dump({"transform": M.tolist(), "scale": float(np.cbrt(np.linalg.det(M[:3, :3]))), "fitness": r.fitness}, open(".cache/sfm_gpu/sfm_to_model.json", "w"), indent=1)
Cm = C @ M[:3, :3].T + M[:3, 3]
print("cameras in model frame: x %.2f..%.2f  y %.2f..%.2f  z %.2f..%.2f" % (*np.percentile(Cm[:, 0], [2, 98]), *np.percentile(Cm[:, 1], [2, 98]), *np.percentile(Cm[:, 2], [2, 98])))
