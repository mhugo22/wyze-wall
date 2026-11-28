"""YOLO object detection, with CoreML export for Apple Neural Engine."""

import logging
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)


class ObjectDetector:
    def __init__(self, model_name: str = "yolov8n", confidence: float = 0.4):
        self._model_name = model_name
        self._confidence = confidence
        self._model = None

    def _load(self):
        if self._model is not None:
            return
        from ultralytics import YOLO

        # Prefer CoreML export if available (runs on Apple Neural Engine)
        coreml_path = Path(f"{self._model_name}.mlpackage")
        if coreml_path.exists():
            log.info("Loading CoreML model from %s", coreml_path)
            self._model = YOLO(str(coreml_path))
        else:
            log.info("Loading YOLO model: %s", self._model_name)
            self._model = YOLO(f"{self._model_name}.pt")

    def detect(self, frame: np.ndarray, classes: list[str] | None = None) -> list[dict]:
        """Run YOLO inference, return list of {class, confidence, bbox}."""
        self._load()

        results = self._model(frame, conf=self._confidence, verbose=False)
        detections = []
        for r in results:
            for box in r.boxes:
                cls_id = int(box.cls[0])
                cls_name = r.names[cls_id]
                if classes and cls_name not in classes:
                    continue
                detections.append({
                    "class": cls_name,
                    "confidence": round(float(box.conf[0]), 3),
                    "bbox": [round(float(c), 1) for c in box.xyxy[0].tolist()],
                })
        return detections

    def export_coreml(self):
        """One-time CoreML export for Apple Neural Engine (~7ms vs ~23ms MPS)."""
        from ultralytics import YOLO

        log.info("Exporting %s to CoreML...", self._model_name)
        model = YOLO(f"{self._model_name}.pt")
        model.export(format="coreml", nms=True)
        log.info("CoreML export complete: %s.mlpackage", self._model_name)
