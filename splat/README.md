# Gaussian-splat background

A photoreal, static background of the apartment for Isaac Sim, trained from the frames of the
iPhone scan (daylight, 2026-11-27) with NVIDIA 3DGRUT and exported as a USD
`ParticleField3DGaussianSplat` in the model frame (metres, Z up) — it drops into
`usd/apartment.usda` without a transform. Visual only: collisions come from the model.

| Step | Script | Result (under `.cache/`) |
| --- | --- | --- |
| Camera poses: GPU SIFT, every frame matched with every other, incremental mapping | `sfm.sh` (COLMAP image) | `sfm_gpu/sparse/1` — the largest model |
| Into the model frame: up from the cameras (phone held upright), outdoors cropped, floor-plan search over scale and yaw against the registered iPhone scan, then ICP | `register.py` | `sfm_gpu/sfm_to_model.json` |
| Dataset in the model frame | (see `register.py`'s transform, written with `pycolmap`) | `splat_data/` |
| Undistort, train 3DGUT (MCMC, 30k iterations, at most 750k Gaussians), export with half-precision colour | `train.sh` | `splat_pinhole/<run>.usdz` |

Two export choices matter. `--no-transform` and `--up-axis z` keep the splat in the model frame
(the training's own export normalises the scene and declares Y up). And only the colours go to
half precision: half-precision geometry leaves dark blotches on large plain walls, while full
geometry with half-precision colour looks like the full-precision export at 99 MiB for 750k
Gaussians — under GitHub's 100 MiB file limit, so the repository needs no LFS. A larger splat
would be split into several files (`--max-particles-per-field`).

Image: `docker build -t test-apartment-splat splat` (CUDA 12.8, RTX 50 series included; ~30 GB).

## State of `usd/background/living_daylight.usdz`

- 539 of 706 frames registered, mainly the living room; the bedroom is barely covered, the
  bathroom not at all.
- Test views: PSNR 22.8 dB, SSIM 0.84. Static surfaces (walls, floor, lamp, doors, the hall's
  roof) are sharp; Garmi, which moved during the capture, is partly ghosted; the view through the
  windows is soft.
- It shows the furniture of the scan day, and Garmi. For a background behind a simulated table
  and robot, both have to be masked out of the frames before training (3DGRUT takes image
  masks).
