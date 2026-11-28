#!/bin/bash
# Opens the wall fullscreen. Waits for Docker + go2rtc to come up first (useful at login).
URL="${1:-http://localhost:8090}"
for i in $(seq 1 90); do
  curl -fs -o /dev/null "$URL/go2rtc/api/streams" && break
  sleep 2
done
if [ -d "/Applications/Google Chrome.app" ]; then
  open -na "Google Chrome" --args --app="$URL" --start-fullscreen --autoplay-policy=no-user-gesture-required
elif [ -d "/Applications/Firefox.app" ]; then
  open -na Firefox --args --kiosk "$URL"
else
  open -a Safari "$URL"
fi
