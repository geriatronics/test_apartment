#!/bin/bash
# Undistort the registered reconstruction (3DGRUT's OPENCV-camera path is broken at the pinned
# commit) and train a 3DGUT splat in the model frame; run from the repository root on the host's
# docker. HOST is this repository's path on the docker host (bind mounts resolve there; run from
# the repository root on the host and it is the current directory).
set -e
HOST=${HOST:-$PWD}
RUN=${1:-living}
GAUSSIANS=${GAUSSIANS:-750000}  # exported with half-precision colour: 99 MiB, under GitHub's 100 MiB file limit
docker run --rm --gpus all -v $HOST/.cache:/c colmap/colmap:latest bash -c "
  rm -rf /c/splat_pinhole && colmap image_undistorter --image_path /c/splat_data/images \
    --input_path /c/splat_data/sparse/0 --output_path /c/splat_pinhole --output_type COLMAP &&
  cd /c/splat_pinhole && mkdir -p sparse/0 && mv sparse/*.bin sparse/0/ && chown -R $(id -u):$(id -g) /c/splat_pinhole"
# the kernels are compiled at first use into /opt/3dgrut, so training runs as root
docker run --rm --gpus all --ipc=host -v $HOST/.cache/splat_pinhole:/data test-apartment-splat bash -c "
  cd /opt/3dgrut && python train.py --config-name apps/colmap_3dgut_mcmc.yaml path=/data out_dir=/data/runs \
    experiment_name=$RUN strategy.add.max_n_gaussians=$GAUSSIANS \
    export_usd.enabled=false;
  ckpt=\$(ls -d /data/runs/$RUN/*/ | tail -1)ckpt_last.pt
  # half precision for colour only: half-precision geometry blotches large plain walls
  python -m threedgrut.export.scripts.export_usd --checkpoint \$ckpt --output /data/$RUN.usdz \
    --dataset /data --no-transform --up-axis z --half-features;
  chown -R $(id -u):$(id -g) /data"
