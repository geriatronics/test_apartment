#!/bin/bash
# Copyright 2026 Technical University of Munich
# SPDX-License-Identifier: Apache-2.0
#
# Register the anchor frames (splat/anchors.py) into the reconstruction: features with each
# scan's fixed pinhole camera, matching against the video stills, registration without touching
# the video camera's intrinsics. Run from the repository root on the docker host.
set -e
HOST=${HOST:-$PWD}
docker run --rm --gpus all -v $HOST/.cache/splat_video:/w colmap/colmap:latest bash -c "
  set -e; cd /w
  cp db.db db_anchor.db
  while read scan params; do
    colmap feature_extractor --database_path db_anchor.db --image_path images \
      --image_list_path anchor_list_\$scan.txt --ImageReader.single_camera 1 \
      --ImageReader.camera_model PINHOLE --ImageReader.camera_params \$params \
      --FeatureExtraction.use_gpu 1 --SiftExtraction.max_num_features 8192
  done < anchor_cameras.txt
  colmap matches_importer --database_path db_anchor.db --match_list_path anchor_pairs.txt \
    --match_type pairs --FeatureMatching.use_gpu 1
  rm -rf sparse_anchor && mkdir sparse_anchor
  colmap image_registrator --database_path db_anchor.db --input_path sparse/0 --output_path sparse_anchor \
    --Mapper.ba_refine_focal_length 0 --Mapper.ba_refine_extra_params 0 --Mapper.ba_refine_principal_point 0
  colmap model_analyzer --path sparse_anchor 2>&1 | grep -E 'Registered images|Mean reprojection'
  chown -R $(id -u):$(id -g) /w"
