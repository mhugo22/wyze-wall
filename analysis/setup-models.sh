#!/usr/bin/env bash
# setup-models.sh — Install Ollama (if missing), pull LLaVA 7B,
# and export YOLO to CoreML for Apple Neural Engine.
set -euo pipefail

echo "=== Wyze Wall AI Model Setup ==="

# 1. Ollama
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
  ollama serve &
  sleep 3
fi

# 2. Pull LLaVA 7B
echo ""
echo "Pulling LLaVA 7B model (this may take a while on first run)..."
ollama pull llava:7b

# 3. YOLO CoreML export
echo ""
echo "Exporting YOLOv8n to CoreML for Apple Neural Engine..."
pip3 install -q ultralytics coremltools
python3 -c "
from ultralytics import YOLO
model = YOLO('yolov8n.pt')
model.export(format='coreml', nms=True)
print('CoreML export complete: yolov8n.mlpackage')
"

echo ""
echo "=== Setup complete ==="
echo "Run the pipeline with:"
echo "  python3 -m analysis.main --config analysis/config.json -v"
