#!/bin/bash
# Remove the analysis pipeline and dashboard LaunchAgents.
set -euo pipefail
UID_NUM="$(id -u)"
PIPELINE_LABEL="com.mhugo22.wyzewall.pipeline"
DASHBOARD_LABEL="com.mhugo22.wyzewall.dashboard"
LA="$HOME/Library/LaunchAgents"

launchctl bootout "gui/$UID_NUM/$PIPELINE_LABEL" 2>/dev/null || true
launchctl bootout "gui/$UID_NUM/$DASHBOARD_LABEL" 2>/dev/null || true
rm -f "$LA/$PIPELINE_LABEL.plist" "$LA/$DASHBOARD_LABEL.plist"
echo "✔ Analysis pipeline and dashboard uninstalled"
echo "  Data preserved in analysis/data/"
