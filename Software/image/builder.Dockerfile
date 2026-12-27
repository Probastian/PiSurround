# Tools for building the SD card image. Kept as a local Docker image, so only the first build has to install them.
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update -q \
 && apt-get install -y -q --no-install-recommends mmdebstrap gcc libc6-dev gcc-aarch64-linux-gnu libc6-dev-arm64-cross make pkg-config git ca-certificates python3 \
      dosfstools mtools e2fsprogs fdisk xz-utils kmod systemd rustc-1.89 cargo-1.89 clang cmake \
 && if [ "$(uname -m)" != aarch64 ]; then apt-get install -y -q --no-install-recommends qemu-user-static binfmt-support; fi \
 && rm -rf /var/lib/apt/lists/*
