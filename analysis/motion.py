"""Motion detection via frame differencing on go2rtc snapshots."""

import io
from urllib.request import urlopen, Request

import cv2
import numpy as np

from .config import PipelineConfig


class MotionDetector:
    def __init__(self, cfg: PipelineConfig):
        self._base = cfg.go2rtc_url.rstrip("/")
        self._prev_frames: dict[str, np.ndarray] = {}

    def grab_frame(self, camera: str, w: int = 640, h: int = 360) -> np.ndarray | None:
        """Fetch a JPEG from go2rtc's snapshot API, decode to numpy BGR array."""
        url = f"{self._base}/api/frame.jpeg?src={camera}&w={w}&h={h}"
        try:
            req = Request(url, headers={"Cache-Control": "no-store"})
            with urlopen(req, timeout=10) as r:
                data = np.frombuffer(r.read(), dtype=np.uint8)
            return cv2.imdecode(data, cv2.IMREAD_COLOR)
        except Exception:
            return None

    def grab_jpeg(self, camera: str, w: int = 640, h: int = 360) -> bytes | None:
        """Fetch raw JPEG bytes (for snapshots)."""
        url = f"{self._base}/api/frame.jpeg?src={camera}&w={w}&h={h}"
        try:
            req = Request(url, headers={"Cache-Control": "no-store"})
            with urlopen(req, timeout=10) as r:
                return r.read()
        except Exception:
            return None

    def detect(self, camera: str, w: int = 640, h: int = 360) -> tuple[float, np.ndarray | None]:
        """Frame differencing: returns (motion_score_pct, current_frame).

        motion_score_pct is the percentage of pixels that changed significantly.
        Returns (0.0, frame) on the first call for a camera (no previous frame to compare).
        Returns (-1.0, None) if the frame grab failed.
        """
        frame = self.grab_frame(camera, w, h)
        if frame is None:
            return -1.0, None

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (21, 21), 0)

        prev = self._prev_frames.get(camera)
        self._prev_frames[camera] = gray

        if prev is None:
            return 0.0, frame

        # Frame difference
        delta = cv2.absdiff(prev, gray)
        thresh = cv2.threshold(delta, 25, 255, cv2.THRESH_BINARY)[1]
        motion_pixels = np.count_nonzero(thresh)
        total_pixels = thresh.shape[0] * thresh.shape[1]
        score = (motion_pixels / total_pixels) * 100.0

        return score, frame
