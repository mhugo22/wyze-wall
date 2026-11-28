#!/bin/bash
# Quick status check for all Wyze Wall components.
set -euo pipefail
cd "$(dirname "$0")/.."

echo "=== Wyze Wall Status ==="
echo ""

# go2rtc
if pgrep -x go2rtc &>/dev/null; then
  PID=$(pgrep -x go2rtc)
  STREAMS=$(curl -sf http://localhost:1984/api/streams 2>/dev/null | python3 -c "
import sys,json
d=json.load(sys.stdin)
active=[n for n,i in d.items() if (i.get('consumers') or [])]
print(f'{len(d)} streams ({len(active)} active)')
" 2>/dev/null || echo "API unreachable")
  echo "go2rtc:    ✔ running (PID $PID) — $STREAMS"
else
  echo "go2rtc:    ✘ not running"
fi

# Wall (nginx container)
if docker ps --format '{{.Names}}' 2>/dev/null | grep -q wyze-wall; then
  echo "Wall:      ✔ running (http://localhost:${WALL_PORT:-8090})"
else
  echo "Wall:      ✘ not running"
fi

# Pipeline
if pgrep -f "analysis.main" &>/dev/null; then
  PID=$(pgrep -f "analysis.main" | head -1)
  ELAPSED=$(ps -p "$PID" -o etime= 2>/dev/null | xargs)
  EVENTS=$(sqlite3 analysis/data/events.db "SELECT COUNT(*) FROM events;" 2>/dev/null || echo "?")
  TODAY=$(sqlite3 analysis/data/events.db "SELECT COUNT(*) FROM events WHERE timestamp LIKE '$(date +%Y-%m-%d)%';" 2>/dev/null || echo "?")
  echo "Pipeline:  ✔ running (PID $PID, uptime $ELAPSED) — $EVENTS total events, $TODAY today"
else
  echo "Pipeline:  ✘ not running"
fi

# Dashboard
if pgrep -f "analysis.dashboard" &>/dev/null; then
  PID=$(pgrep -f "analysis.dashboard" | head -1)
  echo "Dashboard: ✔ running (PID $PID) — http://localhost:8091 or http://localhost:${WALL_PORT:-8090}/events/"
else
  echo "Dashboard: ✘ not running"
fi

# Ollama
if curl -sf http://localhost:11434/api/tags &>/dev/null; then
  MODELS=$(curl -sf http://localhost:11434/api/tags | python3 -c "import sys,json; print(', '.join(m['name'] for m in json.load(sys.stdin).get('models',[])))" 2>/dev/null)
  echo "Ollama:    ✔ running — models: $MODELS"
else
  echo "Ollama:    ✘ not running"
fi

echo ""

# Recent events
RECENT=$(sqlite3 analysis/data/events.db "
  SELECT camera || ' ' || type || ' (' || printf('%.1f', motion_score) || '%) ' || substr(timestamp,12,8) ||
    CASE WHEN description IS NOT NULL THEN ' — ' || substr(description,1,60) ELSE '' END
  FROM events ORDER BY timestamp DESC LIMIT 5;
" 2>/dev/null)
if [[ -n "$RECENT" ]]; then
  echo "=== Recent Events ==="
  echo "$RECENT"
fi

echo ""
echo "Logs:"
echo "  Pipeline:  tail -f analysis/data/pipeline.log"
echo "  Dashboard: tail -f analysis/data/dashboard.log"
echo "  go2rtc:    tail -f native/go2rtc.log"
