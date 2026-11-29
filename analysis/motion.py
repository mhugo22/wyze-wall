"""Motion detection via frame differencing on go2rtc HTTP snapshots.

Uses go2rtc's /api/frame.jpeg endpoint to grab frames over HTTP instead of
RTSP. This avoids all OpenCV ffmpeg RTSP timeout issues and is simpler.
Frames are only available for streams with active consumers (the wall page
viewing them) — we poll /api/streams to discover which are active.

Resilience: exponential backoff per camera on frame grab failures, plus a
global health tracker that detects when ALL cameras are failing (OOO packet
loss state) and signals that go2rtc needs a restart.
"""

import json
import logging
import subprocess
import threading
import time
from urllib.request import urlopen, Request
from urllib.error import URLError

import cv2
import numpy as np

from .config import PipelineConfig

log = logging.getLogger(__name__)

# How often to re-poll go2rtc API for active streams (seconds)
_ACTIVE_POLL_INTERVAL = 30


class MotionDetector:
    # Motion scores above this are almost certainly reconnect artifacts
    MAX_REAL_MOTION = 40.0
    # Backoff: start at 30s, double each cycle, cap at 5 minutes
    _FAIL_BACKOFF_AFTER = 3
    _BACKOFF_INITIAL = 30
    _BACKOFF_MAX = 300
    # If all active cameras fail for this long, trigger go2rtc restart
    _GLOBAL_FAIL_RESTART_SECS = 300  # 5 minutes of total failure
    # Minimum time between go2rtc restarts
    _RESTART_COOLDOWN = 600  # 10 minutes

    def __init__(self, cfg: PipelineConfig):
        self._base = cfg.go2rtc_url.rstrip("/")
        self._prev_frames: dict[str, np.ndarray] = {}
        self._lock = threading.Lock()
        self._active: set[str] = set()
        self._active_last_poll: float = 0
        self._fail_count: dict[str, int] = {}
        self._fail_until: dict[str, float] = {}
        self._backoff_level: dict[str, int] = {}  # for exponential backoff
        self._last_success: dict[str, float] = {}
        # Global health tracking
        self._last_any_success: float = time.monotonic()
        self._last_restart: float = 0
        self._restart_lock = threading.Lock()

    def _refresh_active(self):
        """Poll go2rtc API for streams with active consumers."""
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
                # Clear stale state for newly active streams
                if added:
                    with self._lock:
                        for name in added:
                            self._prev_frames.pop(name, None)
                            self._fail_count.pop(name, None)
                            self._fail_until.pop(name, None)
                            self._backoff_level.pop(name, None)
                self._active = active
        except Exception:
            pass

    def is_active(self, camera: str) -> bool:
        """Check if a stream has active consumers (wall is viewing it)."""
        self._refresh_active()
        return camera in self._active

    def grab_frame(self, camera: str, w: int = 640, h: int = 360) -> np.ndarray | None:
        """Grab a single frame via go2rtc HTTP API. Returns None if unavailable."""
        if not self.is_active(camera):
            return None

        # Back off from cameras with persistent frame grab failures
        now = time.monotonic()
        if now < self._fail_until.get(camera, 0):
            return None

        url = f"{self._base}/api/frame.jpeg?src={camera}&w={w}&h={h}"
        try:
            req = Request(url)
            with urlopen(req, timeout=8) as r:
                jpeg_bytes = r.read()
            if not jpeg_bytes:
                self._record_fail(camera)
                return None
            arr = np.frombuffer(jpeg_bytes, dtype=np.uint8)
            frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if frame is not None:
                self._record_success(camera)
            return frame
        except (URLError, Exception):
            self._record_fail(camera)
            return None

    def _record_success(self, camera: str):
        self._fail_count[camera] = 0
        self._backoff_level[camera] = 0
        self._last_success[camera] = time.monotonic()
        self._last_any_success = time.monotonic()

    def _record_fail(self, camera: str):
        count = self._fail_count.get(camera, 0) + 1
        self._fail_count[camera] = count
        if count >= self._FAIL_BACKOFF_AFTER:
            level = self._backoff_level.get(camera, 0)
            backoff = min(self._BACKOFF_INITIAL * (2 ** level), self._BACKOFF_MAX)
            self._fail_until[camera] = time.monotonic() + backoff
            self._backoff_level[camera] = level + 1
            log.info("Backing off %s for %ds (level %d) after %d consecutive failures",
                     camera, backoff, level + 1, count)
            self._fail_count[camera] = 0
        # Check global health
        self._check_global_health()

    def _check_global_health(self):
        """If all cameras have been failing for too long, restart go2rtc."""
        now = time.monotonic()
        time_since_success = now - self._last_any_success
        if time_since_success < self._GLOBAL_FAIL_RESTART_SECS:
            return
        if not self._active:
            return
        with self._restart_lock:
            if now - self._last_restart < self._RESTART_COOLDOWN:
                return
            self._last_restart = now
        log.warning("No successful frame grabs in %.0fs across all cameras — restarting go2rtc",
                    time_since_success)
        self._restart_go2rtc()

    def _restart_go2rtc(self):
        """Restart go2rtc via launchctl to clear OOO packet loss state."""
        try:
            result = subprocess.run(
                ["launchctl", "kickstart", "-k",
                 f"gui/{subprocess.check_output(['id', '-u']).decode().strip()}"
                 "/com.mhugo22.wyzewall.go2rtc"],
                capture_output=True, text=True, timeout=10,
            )
            if result.returncode == 0:
                log.info("go2rtc restarted successfully")
            else:
                log.warning("go2rtc restart failed: %s", result.stderr.strip())
            # Reset all backoff state — fresh start after restart
            self._fail_count.clear()
            self._fail_until.clear()
            self._backoff_level.clear()
            self._last_any_success = time.monotonic()
            # Force re-poll of active streams after restart settles
            self._active_last_poll = 0
            self._active.clear()
        except Exception as e:
            log.warning("Failed to restart go2rtc: %s", e)

    def grab_jpeg(self, camera: str, w: int = 640, h: int = 360) -> bytes | None:
        """Grab a JPEG frame via go2rtc HTTP API."""
        if not self.is_active(camera):
            return None

        url = f"{self._base}/api/frame.jpeg?src={camera}&w={w}&h={h}"
        try:
            req = Request(url)
            with urlopen(req, timeout=8) as r:
                return r.read() or None
        except (URLError, Exception) as e:
            log.debug("JPEG grab failed for %s: %s", camera, e)
            return None

    def detect(self, camera: str, w: int = 640, h: int = 360) -> tuple[float, np.ndarray | None]:
        """Frame differencing: returns (motion_score_pct, current_frame).

        Returns (0.0, frame) on the first call for a camera (no previous frame).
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

        if score > self.MAX_REAL_MOTION:
            log.debug("Ignoring reconnect artifact for %s: %.1f%%", camera, score)
            return 0.0, frame

        return score, frame
