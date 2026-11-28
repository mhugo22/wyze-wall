#!/bin/bash
# Install the AI analysis pipeline and dashboard as LaunchAgents.
# They start at login and restart if they crash.
# Undo with: scripts/uninstall-analysis.sh
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
UID_NUM="$(id -u)"
LA="$HOME/Library/LaunchAgents"
VENV="$ROOT/analysis/.venv"
PY="$VENV/bin/python3"

PIPELINE_LABEL="com.mhugo22.wyzewall.pipeline"
DASHBOARD_LABEL="com.mhugo22.wyzewall.dashboard"
mkdir -p "$LA" "$ROOT/analysis/data"

# Ensure venv exists
if [[ ! -d "$VENV" ]]; then
  echo "Creating Python venv..."
  python3 -m venv "$VENV"
  "$VENV/bin/pip" install -q -r "$ROOT/analysis/requirements.txt"
fi

# Stop existing
pkill -f "analysis.main" 2>/dev/null || true
pkill -f "analysis.dashboard" 2>/dev/null || true
sleep 1

# Pipeline LaunchAgent
cat > "$LA/$PIPELINE_LABEL.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$PIPELINE_LABEL</string>
  <key>ProgramArguments</key><array>
    <string>$PY</string>
    <string>-u</string>
    <string>-m</string><string>analysis.main</string>
    <string>--config</string><string>$ROOT/analysis/config.json</string>
    <string>-v</string>
  </array>
  <key>WorkingDirectory</key><string>$ROOT</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>30</integer>
  <key>StandardOutPath</key><string>$ROOT/analysis/data/pipeline.log</string>
  <key>StandardErrorPath</key><string>$ROOT/analysis/data/pipeline.log</string>
  <key>EnvironmentVariables</key><dict>
    <key>PYTHONUNBUFFERED</key><string>1</string>
  </dict>
</dict></plist>
PLIST

launchctl bootout "gui/$UID_NUM/$PIPELINE_LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$UID_NUM" "$LA/$PIPELINE_LABEL.plist"
echo "✔ Analysis pipeline installed (log: analysis/data/pipeline.log)"

# Dashboard LaunchAgent
cat > "$LA/$DASHBOARD_LABEL.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$DASHBOARD_LABEL</string>
  <key>ProgramArguments</key><array>
    <string>$PY</string>
    <string>-u</string>
    <string>-m</string><string>analysis.dashboard</string>
    <string>--port</string><string>8091</string>
    <string>--db</string><string>$ROOT/analysis/data/events.db</string>
  </array>
  <key>WorkingDirectory</key><string>$ROOT</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>10</integer>
  <key>StandardOutPath</key><string>$ROOT/analysis/data/dashboard.log</string>
  <key>StandardErrorPath</key><string>$ROOT/analysis/data/dashboard.log</string>
  <key>EnvironmentVariables</key><dict>
    <key>PYTHONUNBUFFERED</key><string>1</string>
  </dict>
</dict></plist>
PLIST

launchctl bootout "gui/$UID_NUM/$DASHBOARD_LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$UID_NUM" "$LA/$DASHBOARD_LABEL.plist"
echo "✔ Dashboard installed on port 8091 (log: analysis/data/dashboard.log)"

echo ""
echo "Dashboard: http://localhost:8091"
echo "Pipeline log: tail -f analysis/data/pipeline.log"
echo ""
echo "Restart pipeline: launchctl kickstart -k gui/\$(id -u)/$PIPELINE_LABEL"
echo "Restart dashboard: launchctl kickstart -k gui/\$(id -u)/$DASHBOARD_LABEL"
echo "Uninstall: scripts/uninstall-analysis.sh"
