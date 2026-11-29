"""Per-camera analysis pipeline thread."""

import logging
import threading
import time
from datetime import datetime

import cv2
import numpy as np

from .config import CameraConfig, PipelineConfig
from .describer import SceneDescriber
from .detector import ObjectDetector
from .motion import MotionDetector
from .storage import EventStore

# Mean brightness below this → too dark for YOLO (IR night mode)
_NIGHT_BRIGHTNESS_THRESHOLD = 40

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

        # Check brightness — skip YOLO on dark frames (night/IR mode)
        brightness = np.mean(cv2.cvtColor(hd_frame, cv2.COLOR_BGR2GRAY))
        is_dark = brightness < _NIGHT_BRIGHTNESS_THRESHOLD

        # Object detection (skip if too dark — YOLO can't see anything useful)
        detections = []
        if self.detector and not is_dark:
            detections = self.detector.detect(hd_frame, self.cam.detect_classes)
            if detections:
                log.info("[%s] Detected: %s", self.cam.name,
                         ", ".join(f"{d['class']}({d['confidence']})" for d in detections))
        elif is_dark and self.detector:
            log.debug("[%s] Skipping YOLO (dark frame, brightness=%.0f)", self.cam.name, brightness)

        # Burn bounding boxes into the frame before saving snapshot
        annotated = hd_frame.copy() if detections else hd_frame
        if detections:
            self._draw_boxes(annotated, detections)

        # Save snapshot
        ok, buf = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 85])
        jpeg = buf.tobytes() if ok else None

        snap_path = None
        if jpeg:
            snap_path = self.store.save_snapshot(self.cam.name, jpeg, ts)

        # Scene description (only if interesting detections and describer available)
        description = None
        if self.describer and self.cam.describe and detections:
            description = self.describer.describe(hd_frame)  # use clean frame for LLaVA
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

    @staticmethod
    def _draw_boxes(frame: np.ndarray, detections: list[dict]):
        """Burn YOLO bounding boxes + labels into the frame."""
        colors = [
            (67, 97, 238), (247, 127, 0), (6, 214, 160),
            (255, 209, 102), (239, 71, 111), (230, 57, 70),
        ]
        for i, d in enumerate(detections):
            bbox = d.get("bbox")
            if not bbox:
                continue
            x1, y1, x2, y2 = [int(v) for v in bbox]
            color = colors[i % len(colors)]
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
            label = f"{d.get('class', '?')} {d.get('confidence', 0):.0%}"
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 1)
            cv2.rectangle(frame, (x1, y1 - th - 8), (x1 + tw + 4, y1), color, -1)
            cv2.putText(frame, label, (x1 + 2, y1 - 4),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1, cv2.LINE_AA)
