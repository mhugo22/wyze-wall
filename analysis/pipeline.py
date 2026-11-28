"""Per-camera analysis pipeline thread."""

import logging
import threading
import time
from datetime import datetime

from .config import CameraConfig, PipelineConfig
from .describer import SceneDescriber
from .detector import ObjectDetector
from .motion import MotionDetector
from .storage import EventStore

log = logging.getLogger(__name__)


class CameraPipeline(threading.Thread):
    """Runs the motion → detect → describe loop for one camera."""

    def __init__(self, cam_cfg: CameraConfig, pipeline_cfg: PipelineConfig,
                 motion: MotionDetector, detector: ObjectDetector | None,
                 describer: SceneDescriber | None, store: EventStore):
        super().__init__(daemon=True, name=f"pipeline-{cam_cfg.name}")
        self.cam = cam_cfg
        self.cfg = pipeline_cfg
        self.motion = motion
        self.detector = detector
        self.describer = describer
        self.store = store
        self._stop = threading.Event()
        self._last_detect = 0.0
        self._stream_logged = ""
        self._tick_count = 0
        self._last_heartbeat = 0.0

    def stop(self):
        self._stop.set()

    def run(self):
        log.info("[%s] Pipeline started (threshold=%.1f%%, cooldown=%ds)",
                 self.cam.name, self.cam.motion_threshold, self.cam.cooldown_seconds)

        # Use SD stream for motion detection if available
        sd_name = self.cam.name + "_sd"
        hd_name = self.cam.name

        while not self._stop.is_set():
            try:
                self._tick(sd_name, hd_name)
            except Exception as e:
                log.error("[%s] Pipeline error: %s", self.cam.name, e)
            self._stop.wait(self.cfg.poll_interval)

        log.info("[%s] Pipeline stopped", self.cam.name)

    def _tick(self, sd_name: str, hd_name: str):
        # Motion detection on SD frame
        score, frame = self.motion.detect(sd_name)

        if frame is None:
            # Try base name if SD isn't available
            score, frame = self.motion.detect(hd_name)
            if frame is None:
                if self._stream_logged != "waiting":
                    log.info("[%s] Waiting for stream (wall must be viewing this camera)", self.cam.name)
                    self._stream_logged = "waiting"
                return

        if self._stream_logged and self._stream_logged == "waiting":
            log.info("[%s] Stream available, monitoring", self.cam.name)
            self._stream_logged = "active"

        self._tick_count += 1
        now_mono = time.monotonic()
        # Heartbeat every 5 minutes so we know the pipeline is alive
        if now_mono - self._last_heartbeat >= 300:
            self._last_heartbeat = now_mono
            log.info("[%s] heartbeat: %d ticks, motion=%.2f%%", self.cam.name, self._tick_count, score)

        if score < self.cam.motion_threshold:
            return

        now = time.monotonic()
        if now - self._last_detect < self.cam.cooldown_seconds:
            return
        self._last_detect = now

        ts = datetime.now()
        log.info("[%s] Motion detected: %.1f%%", self.cam.name, score)

        # Grab HD frame for detection
        hd_frame = self.motion.grab_frame(hd_name, 1920, 1080)
        if hd_frame is None:
            hd_frame = frame  # fall back to SD

        # Save snapshot (use the frame we already have if JPEG grab fails)
        jpeg = self.motion.grab_jpeg(hd_name, 1920, 1080)
        if jpeg is None:
            # Encode the detection frame as JPEG
            ok, buf = __import__("cv2").imencode(".jpg", hd_frame, [__import__("cv2").IMWRITE_JPEG_QUALITY, 85])
            jpeg = buf.tobytes() if ok else None

        snap_path = None
        if jpeg:
            snap_path = self.store.save_snapshot(self.cam.name, jpeg, ts)

        # Object detection
        detections = []
        if self.detector:
            detections = self.detector.detect(hd_frame, self.cam.detect_classes)
            if detections:
                log.info("[%s] Detected: %s", self.cam.name,
                         ", ".join(f"{d['class']}({d['confidence']})" for d in detections))

        # Scene description (only if interesting detections and describer available)
        description = None
        if self.describer and self.cam.describe and detections:
            description = self.describer.describe(hd_frame)
            if description:
                log.info("[%s] Scene: %s", self.cam.name, description)

        # Store event
        event_type = "detection" if detections else "motion"
        self.store.add_event(
            camera=self.cam.name,
            event_type=event_type,
            detections=detections or None,
            description=description,
            snapshot_path=snap_path,
            motion_score=score,
            ts=ts,
        )
