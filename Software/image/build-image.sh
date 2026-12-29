#!/usr/bin/env bash
# Builds the PiSurround image in a container. For macOS (Colima, Docker Desktop, OrbStack) and Linux.
#   Software/image/build-image.sh             fast compression
#   Software/image/build-image.sh --release   smaller, takes longer to compress
#   Software/image/build-image.sh --fresh     fetch the Ubuntu packages again (security updates)
#   Software/image/build-image.sh --clean     delete the cache
# Result: build/PiSurround.img.xz in the repo. Cache: Docker volume "pisurround-image" and image "pisurround-image-builder".
set -euo pipefail
S=$(cd "$(dirname "$0")/.." && pwd); OUT=$(cd "$S/.." && pwd)/build; VOL=pisurround-image; MIN=3500
args=(); for a in "$@"; do case $a in
  --release|--fresh) args+=("$a");;
  --clean) docker volume rm "$VOL"; docker image rm pisurround-image-builder; exit;;
  *) sed -n '2,7s/^# \{0,1\}//p' "$0"; exit 2;; esac; done

command -v docker >/dev/null || { echo "Docker is missing. Install Docker Desktop, or: brew install colima docker"; exit 1; }
if ! docker info >/dev/null 2>&1; then
  echo "Docker isn't running. Start Docker Desktop, or with Colima: colima start --cpu 6 --memory 8"; exit 1
fi
mem=$(( $(docker info --format '{{.MemTotal}}') / 1048576 )); cpu=$(docker info --format '{{.NCPU}}'); arch=$(docker info --format '{{.Architecture}}')
echo "Docker: $arch, $cpu cores, $mem MB memory"
if [ "$mem" -lt $MIN ] && [ -z "${FORCE:-}" ]; then
  echo "Not enough memory to build the image. Docker Desktop: Settings > Resources, at least 6 GB. Colima: colima stop && colima start --cpu 6 --memory 8"
  echo "That also restarts your other containers. To build anyway: FORCE=1 $0"; exit 1
fi
case $arch in aarch64|arm64) p=linux/arm64;; *) p=linux/amd64;; esac
mkdir -p "$OUT"; VERSION=$(python3 "$S/release/release.py" dev 2>/dev/null || true); echo "Version: ${VERSION:-unknown}"
docker build --platform "$p" ${PISURROUND_BUILD_ARGS:-} -t pisurround-image-builder - < "$S/image/builder.Dockerfile"
# --privileged: the build needs chroot and mounts of its own. Of the repo, the container only sees Software (read-only) and build.
docker run --rm --privileged --platform "$p" -v "$S:/source:ro" -v "$OUT:/result" -v "$VOL:/cache" \
  -e CACHE=/cache -e DEBIAN_FRONTEND=noninteractive -e PISURROUND_VERSION="${VERSION:-0.0.0-dev}" -e PISURROUND_REPO -e OWNER="$(id -u):$(id -g)" ${PISURROUND_DOCKER_ARGS:-} pisurround-image-builder \
  bash -c 'bash /source/image/build.sh "$@" /result/PiSurround.img.xz && chown "$OWNER" /result/PiSurround.img.xz*' -- ${args[@]+"${args[@]}"}
echo; echo "Done: $OUT/PiSurround.img.xz"
echo "Write it with Raspberry Pi Imager (Use custom). Answer the question about customisation with No."
