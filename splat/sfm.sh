#!/bin/bash
# GPU SfM of the iPhone scan frames: one shared OPENCV camera, every frame matched with every other.
set -e
cd /w/.cache/sfm_gpu
IMG=/w/.cache/frames/test_wohnung_frames_1920x1440
date
colmap feature_extractor --database_path db.db --image_path $IMG \
  --ImageReader.single_camera 1 --ImageReader.camera_model OPENCV \
  --FeatureExtraction.use_gpu 1 --SiftExtraction.max_num_features 8192
date
colmap exhaustive_matcher --database_path db.db --FeatureMatching.use_gpu 1 --ExhaustiveMatching.block_size 100
date
mkdir -p sparse
colmap mapper --database_path db.db --image_path $IMG --output_path sparse
date
for d in sparse/*/; do echo $d; colmap model_analyzer --path $d 2>&1 | grep -E "Registered|Points|Mean reprojection"; done
