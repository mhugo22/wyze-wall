"""Motion detection via frame differencing on go2rtc RTSP streams.

Uses RTSP to grab single frames from go2rtc. RTSP only works for streams
that have an active consumer (the wall page viewing them) — go2rtc won't
lazy-start a TUTK connection for RTSP alone. We check the go2rtc API
first and cache failures to avoid repeated timeouts.
"""

import json
import logging
import threading
import time
from urllib.request import urlopen, Request

import cv2
import numpy as np

from .config import PipelineConfig

log = logging.getLogger(__name__)

# After an RTSP failure, don't retry for this many seconds
_FAIL_BACKOFF = 60


class MotionDetector:
    def __init__(self, cfg: PipelineConfig):
        self._base = cfg.go2rtc_url.rstrip("/")
        # RTSP port derived from go2rtc config (default 8554)
        self._rtsp_base = cfg.go2rtc_url.replace("http://", "rtsp://").replace(":1984", ":8554")
        self._prev_frames: dict[str, np.ndarray] = {}
        self._lock = threading.Lock()
        # camera_name → timestamp of last failure (avoid repeated slow timeouts)
        self._fail_cache: dict[str, float] = {}

    def active_streams(self) -> set[str]:
        """Return set of stream names that have active consumers (wall is viewing them)."""
        try:
            req = Request(f"{self._base}/api/streams", headers={"Cache-Control": "no-store"})
            with urlopen(req, timeout=5) as r:
                data = json.loads(r.read())
            active = set()
            for name, info in data.items():
                consumers = info.get("consumers") or []
                if len(consumers) > 0:
                    active.add(name)
            return active
        except Exception:
            return set()

    def grab_frame(self, camera: str, w: int = 640, h: int = 360) -> np.ndarray | None:
        """Grab a single frame via RTSP. Returns None if the stream isn't available."""
        # Check fail cache — skip cameras that recently failed to avoid blocking on RTSP timeout
        now = time.monotonic()
        with self._lock:
            last_fail = self._fail_cache.get(camera, 0)
        if now - last_fail < _FAIL_BACKOFF:
            return None

        url = f"{self._rtsp_base}/{camera}"
        try:
            cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            cap.set(cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 3000)
            cap.set(cv2.CAP_PROP_READ_TIMEOUT_MSEC, 3000)
            if not cap.isOpened():
                log.debug("RTSP open failed for %s", camera)
                with self._lock:
                    self._fail_cache[camera] = now
                return None
            ret, frame = cap.read()
            cap.release()
            if not ret or frame is None:
                with self._lock:
                    self._fail_cache[camera] = now
                return None
            # Clear fail cache on success
            with self._lock:
                self._fail_cache.pop(camera, None)
            # Resize if needed
            if w and h and (frame.shape[1] != w or frame.shape[0] != h):
                frame = cv2.resize(frame, (w, h))
            return frame
        except Exception as e:
            log.debug("RTSP grab failed for %s: %s", camera, e)
            with self._lock:
                self._fail_cache[camera] = now
            return None

    def grab_jpeg(self, camera: str, w: int = 640, h: int = 360) -> bytes | None:
        """Grab a frame via RTSP and encode as JPEG bytes."""
        frame = self.grab_frame(camera, w, h)
        if frame is None:
            return None
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
        return buf.tobytes() if ok else None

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

        with self._lock:
            prev = self._prev_frames.get(camera)
            self._prev_frames[camera] = gray

        if prev is None:
            return 0.0, frame

        # Ensure same dimensions for comparison
        if prev.shape != gray.shape:
            return 0.0, frame

        # Frame difference
        delta = cv2.absdiff(prev, gray)
        thresh = cv2.threshold(delta, 25, 255, cv2.THRESH_BINARY)[1]
        motion_pixels = np.count_nonzero(thresh)
        total_pixels = thresh.shape[0] * thresh.shape[1]
        score = (motion_pixels / total_pixels) * 100.0

        return score, frame
