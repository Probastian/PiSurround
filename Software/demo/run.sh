#!/usr/bin/env bash
# Try PiSurround without a Raspberry Pi: the real web interface, wizard, display and decoder, with simulated Wi-Fi and no sound output.
#   Software/demo/run.sh           start, then open http://localhost:8086   (Ctrl+C stops it)
#   Software/demo/run.sh --keep    keep the settings for the next start
set -euo pipefail
S=$(cd "$(dirname "$0")/.." && pwd); keep=()
case ${1:-} in "") ;; --keep) keep=(-v pisurround-demo:/data);; *) sed -n '2,4s/^# \{0,1\}//p' "$0"; exit 2;; esac
docker info >/dev/null 2>&1 || { echo "Docker isn't running. Start Docker Desktop first."; exit 1; }
docker build -q -t pisurround-demo - < "$S/demo/Dockerfile" >/dev/null
echo "Open http://localhost:8086"
t=(); [ -t 0 ] && t=(-t)
# Reachable from this computer only
exec docker run --rm --init -i ${t[@]+"${t[@]}"} -p 127.0.0.1:8085:8085 -p 127.0.0.1:8086:8086 -v "$S:/source:ro" ${keep[@]+"${keep[@]}"} pisurround-demo python3 /source/demo/demo.py
