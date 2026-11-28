#!/bin/bash
# Remove the Wyze Wall login services and stop the wall container.
cd "$(dirname "$0")/.."
for l in com.mhugo22.wyzewall.go2rtc com.mhugo22.wyzewall.open; do
  launchctl bootout "gui/$(id -u)/$l" 2>/dev/null
  rm -f "$HOME/Library/LaunchAgents/$l.plist"
done
docker compose -f docker-compose.yml -f docker-compose.mac.yml stop wall 2>/dev/null
echo "Removed. (native/ and your config are left in place.)"
