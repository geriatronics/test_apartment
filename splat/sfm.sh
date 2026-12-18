#!/bin/bash
# Copyright 2026 Technical University of Munich
# SPDX-License-Identifier: Apache-2.0
#
# Camera poses of the video stills (COLMAP image, GPU): one shared OPENCV camera for all clips
# (same lens and settings), sequential matching with vocabulary-tree loop closure, incremental
# mapping. COLMAP's global mapper scattered these stills (white walls, few features) — keep the
# incremental one. Run from the repository root on the docker host (HOST: its path there).
set -e
HOST=${HOST:-$PWD}
docker run --rm --gpus all -v $HOST/.cache/splat_video:/w colmap/colmap:latest bash -c "
  set -e; cd /w
  colmap feature_extractor --database_path db.db --image_path images \
    --ImageReader.single_camera 1 --ImageReader.camera_model OPENCV \
    --FeatureExtraction.use_gpu 1 --SiftExtraction.max_num_features 8192
  colmap sequential_matcher --database_path db.db --FeatureMatching.use_gpu 1 \
    --SequentialMatching.overlap 20 --SequentialMatching.loop_detection 1
  mkdir -p sparse && colmap mapper --database_path db.db --image_path images --output_path sparse
  colmap model_analyzer --path sparse/0 2>&1 | grep -E 'Registered images|Points:|Mean reprojection'
  chown -R $(id -u):$(id -g) /w"
