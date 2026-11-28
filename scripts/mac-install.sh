#!/bin/bash
# Make Wyze Wall permanent on this Mac:
#  - go2rtc runs as a LaunchAgent: starts at login, restarts if it dies
#  - the wall container restarts with Docker (restart: unless-stopped)
#  - optionally opens the wall fullscreen at login
# Undo with scripts/mac-uninstall.sh
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
UID_NUM="$(id -u)"
LA="$HOME/Library/LaunchAgents"
G2R_LABEL="com.mhugo22.wyzewall.go2rtc"
OPEN_LABEL="com.mhugo22.wyzewall.open"
mkdir -p "$LA"

# Stop a manually started copy, then download go2rtc / copy config / start the wall container
pkill -f "$ROOT/native/go2rtc" 2>/dev/null || pkill -x go2rtc 2>/dev/null || true
./scripts/mac-native.sh --setup-only

cat > "$LA/$G2R_LABEL.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$G2R_LABEL</string>
  <key>ProgramArguments</key><array>
    <string>$ROOT/native/go2rtc</string>
    <string>-config</string><string>$ROOT/native/go2rtc.yaml</string>
    <string>-config</string><string>{"api":{"listen":":1984"},"rtsp":{"listen":":8554"},"webrtc":{"listen":":8555"}}</string>
  </array>
  <key>WorkingDirectory</key><string>$ROOT/native</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>10</integer>
  <key>StandardOutPath</key><string>$ROOT/native/go2rtc.log</string>
  <key>StandardErrorPath</key><string>$ROOT/native/go2rtc.log</string>
</dict></plist>
PLIST

launchctl bootout "gui/$UID_NUM/$G2R_LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$UID_NUM" "$LA/$G2R_LABEL.plist"
echo "✔ go2rtc installed as a login service (log: native/go2rtc.log)"

read -r -p "Open the wall fullscreen every time you log in? [y/N] " ans
if [[ "$ans" =~ ^[Yy] ]]; then
  cat > "$LA/$OPEN_LABEL.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$OPEN_LABEL</string>
  <key>ProgramArguments</key><array><string>$ROOT/scripts/open-wall.sh</string></array>
  <key>RunAtLoad</key><true/>
</dict></plist>
PLIST
  launchctl bootout "gui/$UID_NUM/$OPEN_LABEL" 2>/dev/null || true
  launchctl bootstrap "gui/$UID_NUM" "$LA/$OPEN_LABEL.plist" || true
  echo "✔ wall will open at login"
fi

echo
echo "Two things to set once, by hand:"
echo "  1. Docker Desktop > Settings > General > 'Start Docker Desktop when you sign in'  (runs the wall page)"
echo "  2. For a true unattended boot: System Settings > Users & Groups > Automatically log in as $(whoami)"
echo "     (login services only start once someone is logged in)"
echo
echo "Wall: http://localhost:${WALL_PORT:-8090}"
