# Copyright 2026 Technical University of Munich
# SPDX-License-Identifier: Apache-2.0

# MuJoCo Studio for the apartment model: the desktop viewer (X11) and the web viewer.
FROM python:3.12-slim

ENV DEBIAN_FRONTEND=noninteractive

# Runtime libraries for Studio's windowed (GLFW + OpenGL/Vulkan) and headless rendering
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libegl1 \
    libglfw3 \
    libvulkan1 \
    libx11-6 \
    libxcursor1 \
    libxi6 \
    libxinerama1 \
    libxrandr2 \
    libxkbcommon0 \
    && rm -rf /var/lib/apt/lists/*

# Pinned: Studio and the model's material layers are MuJoCo 4 features
RUN pip install --no-cache-dir mujoco==4.1.0

COPY entrypoint.sh /usr/local/bin/entrypoint.sh
WORKDIR /model
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
# The windowed modes "opengl" and "vulkan" crash in Studio 4.0.1 (the viewer hands the renderer
# a window target it never registered); "opengl_software" renders on the GPU all the same and
# copies the frame into the window.
CMD ["mujoco-studio", "scene.xml", "--gfx", "opengl_software"]
