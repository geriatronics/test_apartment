# Gaussian-splat background

A photoreal, static background of the apartment for Isaac Sim, trained with NVIDIA 3DGRUT from a
walk-through video of 2026-12-16 (daylight; table and robot moved out) and exported as USD
`ParticleField3DGaussianSplat`s in the model frame (metres, Z up) — `usd/apartment_splat.usda`
drops it in without a transform. Visual only: collisions come from the model.

Inputs, under `.cache/scan_2026-12-16/room_scan_2026-12-16/` (not in the repository): the clips
`splat/*.mov` (iPhone 16 Pro, 0.5x ultra-wide, 4K ProRes, fixed exposure and white balance) and
the LiDAR room scans `lidar/*/*_alldata_*.zip`, whose ARKit->model transforms are in
`.cache/scan_2026-12-16/pointcloud_to_model.json`. Run from the repository root; the shell scripts
run COLMAP and 3DGRUT in docker (`HOST` is the repository's path on the docker host).

| Step | Script | Result (under `.cache/`) |
| --- | --- | --- |
| Stills: the sharpest of every 10 frames, 1920x1080, per clip (prefixes `p1`, `p2`, `t`) | `frames.py` | `splat_video/images/` |
| Camera poses: one shared OPENCV camera, sequential matching with loop closure, incremental mapping | `sfm.sh` | `splat_video/sparse/0` |
| Anchors: RGB stills of the LiDAR room scans with their camera centres in the model frame | `anchors.py`, `anchor.sh` | `splat_video/sparse_anchor` |
| Into the model frame: similarity from the anchors' centres (RANSAC) | `fit.py` | `splat_video/sfm_to_model.json` |
| Dataset: moved into the model frame, anchors dropped, white-balanced from the walls | `dataset.py` | `splat_data/` |
| Undistort, train 3DGUT (MCMC, 30k iterations, at most 1.5M Gaussians), export in 4 partitions | `train.sh` | `splat_pinhole/apartment.usdz` |
| Into the repository: the partitions under a root layer | `publish.py` | `usd/background/apartment_daylight/` |

Choices that matter:

- COLMAP's global mapper scatters these stills (white walls give few features); the incremental
  mapper holds them together.
- The model frame comes from the LiDAR scans, not from the reconstruction's geometry: most of its
  sparse points lie in the lab hall seen through the apartment's glass walls, so matching them to
  the floor plan fails.
- Only the colours go to half precision: half-precision geometry leaves dark blotches on large
  plain walls. A partition of 375k Gaussians is 49 MiB, under GitHub's 100 MiB file limit, so the
  repository needs no LFS; the exporter's single `.usdz` (207 MB) is not committed.

Image: `docker build -t test-apartment-splat splat` (CUDA 12.8, RTX 50 series included; ~30 GB).

## State of `usd/background/apartment_daylight/`

- 1,602 of 1,661 stills registered; placed in the model frame to 6.6 cm (median over the anchors;
  12–16 cm at the bedroom and bathroom ends).
- Test views: PSNR 27.9 dB, SSIM 0.94.
- Sharp in the living room, kitchen and dining area and on the roof (beams, trusses, lamps).
- Soft where the camera did not go: the bedroom's outer corner and the bathroom — the toilet
  clip was filmed from the door, and only 36 of its stills registered.
