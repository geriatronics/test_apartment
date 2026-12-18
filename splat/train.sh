#!/bin/bash
# Copyright 2026 Technical University of Munich
# SPDX-License-Identifier: Apache-2.0
#
# Undistort the model-frame dataset (3DGRUT's OPENCV-camera path is broken at the pinned commit)
# and train a 3DGUT splat (MCMC, 30k iterations); export with half-precision colour, split into
# partitions of at most 700k Gaussians — each file under GitHub's 100 MiB limit. Run from the
# repository root on the docker host (HOST: its path there); then splat/publish.py.
set -e
HOST=${HOST:-$PWD}
RUN=${1:-apartment}
GAUSSIANS=${GAUSSIANS:-1500000}
docker run --rm --gpus all -v $HOST/.cache:/c colmap/colmap:latest bash -c "
  rm -rf /c/splat_pinhole && colmap image_undistorter --image_path /c/splat_data/images \
    --input_path /c/splat_data/sparse/0 --output_path /c/splat_pinhole --output_type COLMAP &&
  cd /c/splat_pinhole && mkdir -p sparse/0 && mv sparse/*.bin sparse/0/ && chown -R $(id -u):$(id -g) /c/splat_pinhole"
# the kernels are compiled at first use into /opt/3dgrut, so training runs as root
docker run --rm --gpus all --ipc=host -v $HOST/.cache/splat_pinhole:/data -v $HOST/splat:/splat:ro test-apartment-splat bash -c "
  python /splat/prune_cameras.py /data/sparse/0 && cd /opt/3dgrut && python train.py --config-name apps/colmap_3dgut_mcmc.yaml path=/data out_dir=/data/runs \
    experiment_name=$RUN strategy.add.max_n_gaussians=$GAUSSIANS export_usd.enabled=false;
  ckpt=\$(ls -d /data/runs/$RUN/*/ | tail -1)ckpt_last.pt
  # half precision for colour only: half-precision geometry blotches large plain walls
  python -m threedgrut.export.scripts.export_usd --checkpoint \$ckpt --output /data/$RUN.usdz \
    --dataset /data --no-transform --up-axis z --half-features \
    --max-particles-per-field 700000 --separate-partition-files;
  chown -R $(id -u):$(id -g) /data"
