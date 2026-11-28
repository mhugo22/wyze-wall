"""Scene description via Ollama + LLaVA multimodal model."""

import base64
import json
import logging
from urllib.request import urlopen, Request

import cv2
import numpy as np

from .config import PipelineConfig

log = logging.getLogger(__name__)


class SceneDescriber:
    def __init__(self, cfg: PipelineConfig):
        self._url = cfg.ollama_url.rstrip("/") + "/api/generate"
        self._model = cfg.ollama_model
        self._prompt = "Describe what is happening in this security camera image in one sentence."

    def describe(self, frame: np.ndarray, timeout: int = 30) -> str | None:
        """Send frame to Ollama LLaVA, return one-sentence description or None."""
        # Encode frame as JPEG, then base64
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        if not ok:
            return None
        b64 = base64.b64encode(buf.tobytes()).decode("ascii")

        payload = json.dumps({
            "model": self._model,
            "prompt": self._prompt,
            "images": [b64],
            "stream": False,
        }).encode()

        try:
            req = Request(self._url, data=payload,
                          headers={"Content-Type": "application/json"})
            with urlopen(req, timeout=timeout) as r:
                resp = json.loads(r.read())
            return resp.get("response", "").strip() or None
        except Exception as e:
            log.warning("LLaVA describe failed: %s", e)
            return None

    def available(self) -> bool:
        """Check if Ollama is reachable."""
        try:
            with urlopen(self._url.replace("/api/generate", "/api/tags"), timeout=5) as r:
                return r.status == 200
        except Exception:
            return False
