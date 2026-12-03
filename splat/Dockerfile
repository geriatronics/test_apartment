# Gaussian-splat training for the apartment's scan frames: NVIDIA 3DGRUT (3DGUT / 3DGRT), which
# exports a USD ParticleField that Isaac Sim renders as the scene's background.
# CUDA 12.8 is the oldest toolkit that targets the RTX 50 series (sm_120); a docker build sees no
# GPU, so the architectures to compile for are named here.
ARG CUDA_VERSION=12.8.1
FROM nvidia/cuda:${CUDA_VERSION}-devel-ubuntu24.04

ARG THREEDGRUT_COMMIT=dfd3d54c8c612003fb7948443edf7778f2bcd5ec
ARG TORCH_CUDA_ARCH_LIST="8.6;8.9;12.0"
ENV DEBIAN_FRONTEND=noninteractive \
    NVIDIA_DRIVER_CAPABILITIES=graphics,compute,utility \
    EGL_PLATFORM=surfaceless \
    XDG_DATA_HOME=/usr/local/share/uv \
    XDG_BIN_HOME=/usr/local/bin \
    UV_INSTALL_DIR=/usr/local/bin \
    UV_SYSTEM_PYTHON=1 \
    FORCE_CUDA=1 \
    TORCH_CUDA_ARCH_LIST=${TORCH_CUDA_ARCH_LIST}

RUN apt-get update && apt-get install -y -qq --no-install-recommends \
        build-essential ca-certificates curl git wget libgl1-mesa-dev libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/* \
    && curl -LsSf https://astral.sh/uv/install.sh | sh

WORKDIR /opt/3dgrut
RUN git clone https://github.com/nv-tlabs/3dgrut.git . && git checkout ${THREEDGRUT_COMMIT} \
    && bash ./install_env_uv.sh
ENV PATH=/opt/3dgrut/.venv/bin:${PATH}

WORKDIR /data
