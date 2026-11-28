#!/bin/bash
# Stop the analysis pipeline and dashboard.
set -euo pipefail
echo "Stopping analysis components..."
pkill -f "analysis.main" 2>/dev/null && echo "  Pipeline stopped" || echo "  Pipeline was not running"
pkill -f "analysis.dashboard" 2>/dev/null && echo "  Dashboard stopped" || echo "  Dashboard was not running"
