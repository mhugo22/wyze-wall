#!/bin/bash
# Restart all Wyze Wall components: go2rtc, wall container, pipeline, dashboard.
set -euo pipefail
cd "$(dirname "$0")/.."

echo "Restarting Wyze Wall..."

# go2rtc (via LaunchAgent)
echo "  go2rtc..."
launchctl kickstart -k "gui/$(id -u)/com.mhugo22.wyzewall.go2rtc" 2>/dev/null || {
  echo "  LaunchAgent not installed, starting manually..."
  pkill -x go2rtc 2>/dev/null || true
  sleep 1
  nohup native/go2rtc -config native/go2rtc.yaml > native/go2rtc.log 2>&1 &
}
sleep 3

# Wall container
echo "  wall..."
docker compose -f docker-compose.yml -f docker-compose.mac.yml restart wall 2>/dev/null || echo "  (container not running)"

# Pipeline
echo "  pipeline..."
pkill -f "analysis.main" 2>/dev/null || true
sleep 1
PYTHONUNBUFFERED=1 nohup analysis/.venv/bin/python3 -m analysis.main --config analysis/config.json -v >> analysis/data/pipeline.log 2>&1 &
echo "  Pipeline PID: $!"

# Dashboard
echo "  dashboard..."
pkill -f "analysis.dashboard" 2>/dev/null || true
sleep 1
PYTHONUNBUFFERED=1 nohup analysis/.venv/bin/python3 -m analysis.dashboard --port 8091 >> analysis/data/dashboard.log 2>&1 &
echo "  Dashboard PID: $!"

sleep 2
echo ""
echo "Done. Run 'scripts/status.sh' to verify."
