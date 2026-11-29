#!/usr/bin/env bash
# Install wyze-bridge as a LaunchAgent (replaces standalone go2rtc).
# wyze-bridge manages go2rtc as a subprocess, auto-discovers cameras from
# the Wyze API, handles TUTK→WebRTC fallback, and auto-resolves IP changes.
set -euo pipefail

LABEL="com.mhugo22.wyzewall.bridge"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
BRIDGE_DIR="$HOME/wyze-bridge-native"
BRIDGE_BIN="$BRIDGE_DIR/wyze-bridge"
ENV_FILE="$BRIDGE_DIR/.env"
LOG_FILE="$BRIDGE_DIR/local/wyze-bridge.log"

if [[ ! -x "$BRIDGE_BIN" ]]; then
    echo "ERROR: $BRIDGE_BIN not found. Build it first:"
    echo "  cd $BRIDGE_DIR && go build -o wyze-bridge ./cmd/wyze-bridge"
    exit 1
fi

if [[ ! -f "$ENV_FILE" ]]; then
    echo "ERROR: $ENV_FILE not found. Create it with WYZE_EMAIL, WYZE_PASSWORD, etc."
    exit 1
fi

# Parse .env into EnvironmentVariables plist entries
ENV_DICT=""
while IFS='=' read -r key value; do
    [[ -z "$key" || "$key" == \#* ]] && continue
    # Strip surrounding quotes if any
    value="${value%\"}"
    value="${value#\"}"
    ENV_DICT+="      <key>$key</key><string>$value</string>"$'\n'
done < "$ENV_FILE"

# Stop old standalone go2rtc LaunchAgent if still loaded
OLD_LABEL="com.mhugo22.wyzewall.go2rtc"
if launchctl print "gui/$(id -u)/$OLD_LABEL" &>/dev/null; then
    echo "Stopping old standalone go2rtc..."
    launchctl bootout "gui/$(id -u)/$OLD_LABEL" 2>/dev/null || true
fi

mkdir -p "$(dirname "$LOG_FILE")"

cat > "$PLIST" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key><string>$LABEL</string>
    <key>ProgramArguments</key>
    <array>
        <string>$BRIDGE_BIN</string>
    </array>
    <key>WorkingDirectory</key><string>$BRIDGE_DIR</string>
    <key>EnvironmentVariables</key>
    <dict>
      <key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string>
$ENV_DICT    </dict>
    <key>RunAtLoad</key><true/>
    <key>KeepAlive</key><true/>
    <key>StandardOutPath</key><string>$LOG_FILE</string>
    <key>StandardErrorPath</key><string>$LOG_FILE</string>
</dict>
</plist>
PLIST

launchctl bootstrap "gui/$(id -u)" "$PLIST"
echo "Installed and started: $LABEL"
echo "Logs: $LOG_FILE"
echo "Restart: launchctl kickstart -k gui/\$(id -u)/$LABEL"
echo "Bridge WebUI: http://localhost:5080"
echo "go2rtc API: http://localhost:1984"
