"""Motion detection via frame differencing on go2rtc RTSP streams.

Uses RTSP to grab single frames from go2rtc. RTSP only works for streams
that have an active consumer (the wall page viewing them) — go2rtc won't
lazy-start a TUTK connection for RTSP alone. We poll the go2rtc API to
discover which streams are active, and only attempt RTSP for those.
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

# How often to re-poll go2rtc API for active streams (seconds)
_ACTIVE_POLL_INTERVAL = 30


class MotionDetector:
    # Motion scores above this are almost certainly reconnect artifacts
    # (full-frame diff when stream reconnects after a gap)
    MAX_REAL_MOTION = 40.0

    def __init__(self, cfg: PipelineConfig):
        self._base = cfg.go2rtc_url.rstrip("/")
        self._rtsp_base = cfg.go2rtc_url.replace("http://", "rtsp://").replace(":1984", ":8554")
        self._prev_frames: dict[str, np.ndarray] = {}
        self._lock = threading.Lock()
        # Cached set of stream names with active consumers
        self._active: set[str] = set()
        self._active_last_poll: float = 0

    def _refresh_active(self):
        """Poll go2rtc API for streams with active consumers. Cached for _ACTIVE_POLL_INTERVAL."""
        now = time.monotonic()
        if now - self._active_last_poll < _ACTIVE_POLL_INTERVAL:
            return
        self._active_last_poll = now
        try:
            req = Request(f"{self._base}/api/streams", headers={"Cache-Control": "no-store"})
            with urlopen(req, timeout=5) as r:
                data = json.loads(r.read())
            active = set()
            for name, info in data.items():
                consumers = info.get("consumers") or []
                if len(consumers) > 0:
                    active.add(name)
            if active != self._active:
                added = active - self._active
                removed = self._active - active
                if added:
                    log.info("Streams now active: %s", ", ".join(sorted(added)))
                if removed:
                    log.info("Streams went idle: %s", ", ".join(sorted(removed)))
                # Clear stale previous frames for newly active streams
                # so the first frame after reconnect doesn't produce a
                # giant diff against a frame from before the disconnect
                if added:
                    with self._lock:
                        for name in added:
                            self._prev_frames.pop(name, None)
                self._active = active
        except Exception:
            pass  # keep previous cached set

    def is_active(self, camera: str) -> bool:
        """Check if a stream has active consumers (wall is viewing it)."""
        self._refresh_active()
        return camera in self._active

    def grab_frame(self, camera: str, w: int = 640, h: int = 360) -> np.ndarray | None:
        """Grab a single frame via RTSP. Returns None if the stream isn't available."""
        # Only attempt RTSP for streams with active consumers
        if not self.is_active(camera):
            return None

        url = f"{self._rtsp_base}/{camera}"
        try:
            # Timeouts must be set BEFORE opening — the constructor starts the
            # connection immediately, so we use the two-step open pattern.
            cap = cv2.VideoCapture()
            cap.set(cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000)
            cap.set(cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000)
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            cap.open(url, cv2.CAP_FFMPEG)
            if not cap.isOpened():
                log.debug("RTSP open failed for %s", camera)
                return None
            ret, frame = cap.read()
            cap.release()
            if not ret or frame is None:
                return None
            if w and h and (frame.shape[1] != w or frame.shape[0] != h):
                frame = cv2.resize(frame, (w, h))
            return frame
        except Exception as e:
            log.debug("RTSP grab failed for %s: %s", camera, e)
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

        if prev.shape != gray.shape:
            return 0.0, frame

        delta = cv2.absdiff(prev, gray)
        thresh = cv2.threshold(delta, 25, 255, cv2.THRESH_BINARY)[1]
        motion_pixels = np.count_nonzero(thresh)
        total_pixels = thresh.shape[0] * thresh.shape[1]
        score = (motion_pixels / total_pixels) * 100.0

        # Scores above MAX_REAL_MOTION are reconnect artifacts — treat as no motion
        if score > self.MAX_REAL_MOTION:
            log.debug("Ignoring reconnect artifact for %s: %.1f%%", camera, score)
            return 0.0, frame

        return score, frame
