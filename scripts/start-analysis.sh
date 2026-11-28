#!/bin/bash
# Start the analysis pipeline and dashboard (if not already running).
set -euo pipefail
cd "$(dirname "$0")/.."

mkdir -p analysis/data

# Ensure venv exists
if [[ ! -d analysis/.venv ]]; then
  echo "Creating Python venv..."
  python3 -m venv analysis/.venv
  analysis/.venv/bin/pip install -q -r analysis/requirements.txt
fi

# Dashboard
if pgrep -f "analysis.dashboard" &>/dev/null; then
  echo "Dashboard already running"
else
  PYTHONUNBUFFERED=1 nohup analysis/.venv/bin/python3 -m analysis.dashboard --port 8091 >> analysis/data/dashboard.log 2>&1 &
  echo "Dashboard started (PID $!) — http://localhost:8091"
fi

# Pipeline
if pgrep -f "analysis.main" &>/dev/null; then
  echo "Pipeline already running"
else
  PYTHONUNBUFFERED=1 nohup analysis/.venv/bin/python3 -m analysis.main --config analysis/config.json -v >> analysis/data/pipeline.log 2>&1 &
  echo "Pipeline started (PID $!)"
fi
