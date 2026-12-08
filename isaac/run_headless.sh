#!/bin/bash
# Copyright 2026 Technical University of Munich
# SPDX-License-Identifier: Apache-2.0
#
# Run a headless Isaac Sim script as the image's own user: run as root, the RTX renderer hands
# back empty images. The compose services start as root (the GUI needs it for the host's X
# authority), so this hands the caches to that user first, and any outputs (OUT_DIR) back to the
# owner of the repository afterwards.
#   run_headless.sh /apartment/isaac/render_views.py --stage ... --out /renders
set -u
for d in /isaac-sim/.cache /isaac-sim/.nv /isaac-sim/.local/share/ov /isaac-sim/.nvidia-omniverse; do
    mkdir -p "$d" && chown -R isaac-sim:isaac-sim "$d"
done
if [ -n "${OUT_DIR:-}" ]; then
    mkdir -p "$OUT_DIR" && chown -R isaac-sim:isaac-sim "$OUT_DIR"
fi
status=0
runuser -u isaac-sim -- env HOME=/isaac-sim ACCEPT_EULA="${ACCEPT_EULA:-}" PRIVACY_CONSENT="${PRIVACY_CONSENT:-}" \
    /isaac-sim/python.sh "$@" || status=$?
if [ -n "${OUT_DIR:-}" ]; then
    chown -R --reference=/apartment "$OUT_DIR"
fi
exit $status
