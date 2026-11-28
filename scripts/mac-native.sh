#!/bin/bash
# Run the cameras on a Mac.
# Docker Desktop's VM sits behind NAT and drops the Wyze cams' UDP dial-back ("discovery timeout"),
# so go2rtc (which speaks Wyze's P2P protocol natively since v1.9.14) runs directly on macOS
# and only the wall page runs in Docker.
set -euo pipefail
SETUP_ONLY=0; [ "${1:-}" = "--setup-only" ] && SETUP_ONLY=1
cd "$(dirname "$0")/.."
mkdir -p native

# 1. go2rtc binary
if [ ! -x native/go2rtc ]; then
  [ "$(uname -m)" = arm64 ] && f=go2rtc_mac_arm64.zip || f=go2rtc_mac_amd64.zip
  echo "Downloading $f ..."
  curl -fsSL -o native/go2rtc.zip "https://github.com/AlexxIT/go2rtc/releases/latest/download/$f"
  unzip -o -q native/go2rtc.zip -d native && rm native/go2rtc.zip
  chmod +x native/go2rtc
  xattr -d com.apple.quarantine native/go2rtc 2>/dev/null || true
fi

# 2. camera config: reuse what the Docker bridge already generated, if there is one
if [ ! -f native/go2rtc.yaml ] && [ -f bridge/config/go2rtc.yaml ]; then
  cp bridge/config/go2rtc.yaml native/go2rtc.yaml
  echo "Copied camera streams from the bridge's config."
fi
touch native/go2rtc.yaml

# 3. stop the Docker bridge (it can't reach the cams on a Mac anyway) and start the wall
docker compose stop wyze-bridge >/dev/null 2>&1 || true
docker compose -f docker-compose.yml -f docker-compose.mac.yml up -d wall

[ $SETUP_ONLY = 1 ] && exit 0

echo
echo "Wall:    http://localhost:${WALL_PORT:-8090}"
echo "go2rtc:  http://localhost:1984   (no cameras? Add > Wyze, log in, add them)"
echo "If macOS asks whether go2rtc may accept incoming connections: Allow."
echo
cd native
exec ./go2rtc -config go2rtc.yaml \
  -config '{"api":{"listen":":1984"},"rtsp":{"listen":":8554"},"webrtc":{"listen":":8555"}}'
