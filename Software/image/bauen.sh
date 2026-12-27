#!/usr/bin/env bash
# Baut das PiSurround-Image in einem Container. Für macOS (Colima, Docker Desktop, OrbStack) und Linux.
#   Software/image/bauen.sh             schnell gepackt
#   Software/image/bauen.sh --release   kleiner, packt länger
#   Software/image/bauen.sh --fresh     Ubuntu-Pakete neu holen (Sicherheitsupdates)
#   Software/image/bauen.sh --clean     Zwischenspeicher löschen
# Ergebnis: build/PiSurround.img.xz im Repo. Der Zwischenspeicher liegt im Docker-Volume "pisurround-image".
set -euo pipefail
S=$(cd "$(dirname "$0")/.." && pwd); OUT=$(cd "$S/.." && pwd)/build; VOL=pisurround-image; MIN=3500
args=(); for a in "$@"; do case $a in
  --release|--fresh) args+=("$a");;
  --clean) docker volume rm "$VOL"; docker image rm pisurround-image-builder; exit;;
  *) sed -n '2,7s/^# \{0,1\}//p' "$0"; exit 2;; esac; done

command -v docker >/dev/null || { echo "Docker fehlt. Zum Beispiel: brew install colima docker"; exit 1; }
if ! docker info >/dev/null 2>&1; then
  echo "Docker läuft nicht. Mit Colima: colima start --cpu 6 --memory 8"; exit 1
fi
mem=$(( $(docker info --format '{{.MemTotal}}') / 1048576 )); cpu=$(docker info --format '{{.NCPU}}'); arch=$(docker info --format '{{.Architecture}}')
echo "Docker: $arch, $cpu Kerne, $mem MB Speicher"
if [ "$mem" -lt $MIN ] && [ -z "${FORCE:-}" ]; then
  echo "Zu wenig Speicher für den Bau von librespot. Mit Colima: colima stop && colima start --cpu 6 --memory 8"
  echo "Das startet auch deine anderen Container neu. Trotzdem bauen: FORCE=1 $0"; exit 1
fi
case $arch in aarch64|arm64) p=linux/arm64;; *) p=linux/amd64;; esac
mkdir -p "$OUT"
docker build --platform "$p" ${PISURROUND_BUILD_ARGS:-} -t pisurround-image-builder - < "$S/image/builder.Dockerfile"
# --privileged: der Bau braucht chroot und eigene Mounts. Aus dem Repo sieht der Container nur Software (nur lesend) und build.
docker run --rm --privileged --platform "$p" -v "$S:/quelle:ro" -v "$OUT:/ergebnis" -v "$VOL:/cache" \
  -e CACHE=/cache -e DEBIAN_FRONTEND=noninteractive -e OWNER="$(id -u):$(id -g)" ${PISURROUND_DOCKER_ARGS:-} pisurround-image-builder \
  bash -c 'bash /quelle/image/build.sh "$@" /ergebnis/PiSurround.img.xz && chown "$OWNER" /ergebnis/PiSurround.img.xz*' -- ${args[@]+"${args[@]}"}
echo; echo "Fertig: $OUT/PiSurround.img.xz"
echo "Mit dem Raspberry Pi Imager schreiben (Eigenes Image). Die Frage nach Anpassungen mit Nein beantworten."
