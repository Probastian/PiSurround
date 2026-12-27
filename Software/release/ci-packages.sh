#!/bin/sh
# What the tests need on Ubuntu 24.04
set -e; sudo=; [ "$(id -u)" = 0 ] || sudo=sudo
$sudo apt-get update -q; $sudo apt-get install -y -q --no-install-recommends build-essential pkg-config libasound2-dev libavcodec-dev libavutil-dev git openssh-client xz-utils dosfstools mtools \
  python3-venv python3-pytest python3-numpy python3-aiohttp python3-paho-mqtt python3-evdev python3-pil python3-luma.oled fonts-dejavu-core ffmpeg
