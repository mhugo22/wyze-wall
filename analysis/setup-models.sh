#!/usr/bin/env bash
# setup-models.sh — Set up venv, install deps, install Ollama, pull LLaVA 7B,
# and export YOLO to CoreML for Apple Neural Engine.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(dirname "$SCRIPT_DIR")"
VENV="$SCRIPT_DIR/.venv"
PIP="$VENV/bin/pip"
PY="$VENV/bin/python3"

echo "=== Wyze Wall AI Model Setup ==="

# 1. Python venv + deps
if [[ ! -d "$VENV" ]]; then
  echo "Creating Python venv..."
  python3 -m venv "$VENV"
fi
echo "Installing Python dependencies..."
"$PIP" install -q -r "$SCRIPT_DIR/requirements.txt"

# 2. Ollama
if command -v ollama &>/dev/null; then
  echo "Ollama already installed: $(ollama --version 2>&1 || echo 'unknown version')"
else
  echo "Installing Ollama..."
  if [[ "$(uname)" == "Darwin" ]]; then
    brew install ollama
  else
    curl -fsSL https://ollama.com/install.sh | sh
  fi
fi

# Make sure Ollama is running
if ! curl -sf http://localhost:11434/api/tags &>/dev/null; then
  echo "Starting Ollama..."
  brew services start ollama 2>/dev/null || ollama serve &
  sleep 3
fi

# 3. Pull LLaVA 7B
echo ""
echo "Pulling LLaVA 7B model (this may take a while on first run)..."
ollama pull llava:7b

# 4. YOLO CoreML export
echo ""
echo "Exporting YOLOv8n to CoreML for Apple Neural Engine..."
"$PIP" install -q coremltools
"$PY" -c "
from ultralytics import YOLO
model = YOLO('yolov8n.pt')
model.export(format='coreml', nms=True)
print('CoreML export complete: yolov8n.mlpackage')
"

echo ""
echo "=== Setup complete ==="
echo "Run the pipeline with:"
echo "  $PY -m analysis.main --config analysis/config.json -v"
echo "Run the dashboard with:"
echo "  $PY -m analysis.dashboard"
