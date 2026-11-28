#!/usr/bin/env bash
# gen-sd-streams.sh — For each HD stream in native/go2rtc.yaml, add a _sd
# counterpart with subtype=sd. Idempotent: skips streams that already have _sd.
# Backs up the original to .bak before modifying.
#
# Usage: bash scripts/gen-sd-streams.sh [path/to/go2rtc.yaml]

set -euo pipefail

YAML="${1:-native/go2rtc.yaml}"

if [[ ! -f "$YAML" ]]; then
  echo "Error: $YAML not found"
  exit 1
fi

# Back up
cp "$YAML" "${YAML}.bak"
echo "Backed up to ${YAML}.bak"

added=0
# Read the YAML looking for stream definitions.
# go2rtc.yaml format:
#   streams:
#     camera_name: wyze://...
# or multi-source:
#     camera_name:
#       - wyze://...

in_streams=false
current_name=""
while IFS= read -r line; do
  # Detect the streams: section
  if [[ "$line" =~ ^streams: ]]; then
    in_streams=true
    continue
  fi

  # Exit streams section on another top-level key
  if $in_streams && [[ "$line" =~ ^[a-z] ]] && [[ ! "$line" =~ ^[[:space:]] ]]; then
    in_streams=false
    continue
  fi

  if ! $in_streams; then continue; fi

  # Match a stream name (indented, no leading dash)
  if [[ "$line" =~ ^[[:space:]]{2}([a-zA-Z0-9_-]+): ]]; then
    current_name="${BASH_REMATCH[1]}"

    # Skip if this is already an _sd stream
    if [[ "$current_name" == *_sd ]]; then continue; fi

    sd_name="${current_name}_sd"

    # Check if _sd already exists in file
    if grep -qP "^  ${sd_name}:" "$YAML"; then
      echo "  skip: ${sd_name} already exists"
      continue
    fi

    # Extract the URL from this line or the next (single-line format: name: url)
    url=""
    if [[ "$line" =~ ^[[:space:]]{2}[a-zA-Z0-9_-]+:[[:space:]]+(.+)$ ]]; then
      url="${BASH_REMATCH[1]}"
    fi

    if [[ -z "$url" ]]; then
      echo "  skip: ${current_name} (multi-line or empty — add _sd manually)"
      continue
    fi

    # Only process wyze:// URLs
    if [[ ! "$url" == wyze://* ]]; then
      echo "  skip: ${current_name} (not a wyze:// URL)"
      continue
    fi

    # Build the SD URL: replace subtype=hd or add subtype=sd
    sd_url="$url"
    if [[ "$sd_url" == *"subtype="* ]]; then
      sd_url=$(echo "$sd_url" | sed 's/subtype=[a-zA-Z]*/subtype=sd/')
    elif [[ "$sd_url" == *"?"* ]]; then
      sd_url="${sd_url}&subtype=sd"
    else
      sd_url="${sd_url}?subtype=sd"
    fi

    # Append the _sd stream after the current stream's line
    sed -i '' "/^  ${current_name}:.*$/a\\
\\  ${sd_name}: ${sd_url}
" "$YAML"
    echo "  added: ${sd_name}"
    ((added++))
  fi
done < "${YAML}.bak"

echo ""
echo "Done. Added ${added} SD stream(s)."
if (( added > 0 )); then
  echo "Restart go2rtc to pick up changes:"
  echo "  launchctl kickstart -k gui/\$(id -u)/com.mhugo22.wyzewall.go2rtc"
fi
