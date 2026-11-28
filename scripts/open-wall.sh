#!/bin/bash
# Opens the wall as a chromeless fullscreen window on the Mac Mini.
# Add to System Settings > General > Login Items to have it come up at boot.
URL="${1:-http://localhost:8090}"
if [ -d "/Applications/Google Chrome.app" ]; then
  open -na "Google Chrome" --args --app="$URL" --start-fullscreen --autoplay-policy=no-user-gesture-required
else
  open -a Safari "$URL"
fi
