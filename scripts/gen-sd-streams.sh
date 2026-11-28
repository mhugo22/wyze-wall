#!/usr/bin/env bash
# gen-sd-streams.sh — For each HD stream in native/go2rtc.yaml, add a _sd
# counterpart with subtype=sd. Idempotent: skips streams that already have _sd.
# Backs up the original to .bak before modifying.
#
# Handles both YAML formats:
#   name: wyze://...           (single-line)
#   name:                      (multi-line)
#     - wyze://...
#
# Usage: bash scripts/gen-sd-streams.sh [path/to/go2rtc.yaml]

set -euo pipefail

YAML="${1:-native/go2rtc.yaml}"

if [[ ! -f "$YAML" ]]; then
  echo "Error: $YAML not found"
  exit 1
fi

cp "$YAML" "${YAML}.bak"
echo "Backed up to ${YAML}.bak"

added=0
in_streams=false
current_name=""
current_url=""

process_stream() {
  local name="$1" url="$2"
  [[ "$name" == *_sd ]] && return
  local sd_name="${name}_sd"

  if grep -q "^  ${sd_name}:" "$YAML"; then
    echo "  skip: ${sd_name} already exists"
    return
  fi

  if [[ ! "$url" == *wyze://* ]]; then
    echo "  skip: ${name} (not a wyze:// URL)"
    return
  fi

  # Build SD URL
  local sd_url="$url"
  if [[ "$sd_url" == *"subtype="* ]]; then
    sd_url=$(echo "$sd_url" | sed 's/subtype=[a-zA-Z]*/subtype=sd/')
  elif [[ "$sd_url" == *"?"* ]]; then
    sd_url="${sd_url}&subtype=sd"
  else
    sd_url="${sd_url}?subtype=sd"
  fi

  # Find the line number of the URL and insert the _sd block after it
  local url_line
  url_line=$(grep -nF "$url" "$YAML" | head -1 | cut -d: -f1)
  if [[ -z "$url_line" ]]; then
    echo "  skip: ${name} (could not locate URL in file)"
    return
  fi

  sed -i '' "${url_line}a\\
\\  ${sd_name}:\\
\\    - ${sd_url}
" "$YAML"
  echo "  added: ${sd_name}"
  ((added++))
}

while IFS= read -r line; do
  if [[ "$line" =~ ^streams: ]]; then
    in_streams=true
    continue
  fi

  # Exit streams section on another top-level key
  if $in_streams && [[ "$line" =~ ^[a-z] ]] && [[ ! "$line" =~ ^[[:space:]] ]]; then
    # Process any pending stream
    [[ -n "$current_name" && -n "$current_url" ]] && process_stream "$current_name" "$current_url"
    in_streams=false
    current_name=""
    current_url=""
    continue
  fi

  if ! $in_streams; then continue; fi

  # Match a stream name line
  if [[ "$line" =~ ^[[:space:]]{2}([a-zA-Z0-9_-]+):[[:space:]]*(.*) ]]; then
    # Process previous stream if any
    [[ -n "$current_name" && -n "$current_url" ]] && process_stream "$current_name" "$current_url"

    current_name="${BASH_REMATCH[1]}"
    local_val="${BASH_REMATCH[2]}"
    current_url=""

    # Single-line format: name: wyze://...
    if [[ -n "$local_val" && "$local_val" != "" ]]; then
      current_url="$local_val"
    fi
    continue
  fi

  # Multi-line format: pick up the URL from "    - wyze://..."
  if [[ -n "$current_name" && -z "$current_url" ]]; then
    if [[ "$line" =~ ^[[:space:]]+-[[:space:]]+(.+) ]]; then
      current_url="${BASH_REMATCH[1]}"
    fi
  fi
done < "${YAML}.bak"

# Process last stream
[[ -n "$current_name" && -n "$current_url" ]] && process_stream "$current_name" "$current_url"

echo ""
echo "Done. Added ${added} SD stream(s)."
if (( added > 0 )); then
  echo "Restart go2rtc to pick up changes:"
  echo "  launchctl kickstart -k gui/\$(id -u)/com.mhugo22.wyzewall.go2rtc"
fi
