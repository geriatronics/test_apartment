#!/bin/sh
# Copyright 2026 Technical University of Munich
# SPDX-License-Identifier: Apache-2.0
#
# Picks the GPU Studio renders on. With the NVIDIA container runtime the NVIDIA GL library is
# mounted in, and on a hybrid laptop GLX still defaults to the integrated GPU, so PRIME offload
# routes GL to NVIDIA. Without it Mesa serves /dev/dri; SOFTWARE_GL=1 forces Mesa's CPU renderer
# for drivers that render black (Mesa 25.0's Intel Arrow Lake driver does).
set -e
if [ -e /usr/lib/x86_64-linux-gnu/libGLX_nvidia.so.0 ]; then
    export __NV_PRIME_RENDER_OFFLOAD=1 __GLX_VENDOR_LIBRARY_NAME=nvidia
elif [ "${SOFTWARE_GL:-0}" = 1 ]; then
    export LIBGL_ALWAYS_SOFTWARE=1
fi
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/tmp/runtime-root}"
mkdir -p "$XDG_RUNTIME_DIR" && chmod 700 "$XDG_RUNTIME_DIR"
exec "$@"
