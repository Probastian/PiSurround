# Everything the demo needs. The source itself is mounted when it runs.
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive PYTHONDONTWRITEBYTECODE=1
RUN apt-get update -q \
 && apt-get install -y -q --no-install-recommends gcc libc6-dev make pkg-config libasound2-dev libasound2-data libavcodec-dev libavutil-dev \
      python3 python3-aiohttp python3-pil python3-numpy python3-pytest fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*
