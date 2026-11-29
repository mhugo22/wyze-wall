"""Entry point for the camera analysis pipeline.

Usage:
    # Motion only (no YOLO/LLaVA):
    python3 -m analysis.main --config analysis/config.json --no-detect --no-describe -v

    # Full pipeline:
    python3 -m analysis.main --config analysis/config.json -v
"""

import argparse
import logging
import os
import signal
import sys
import threading

# Suppress noisy ffmpeg/OpenCV warnings BEFORE cv2 is imported
# (the ffmpeg backend reads these at load time)
os.environ["OPENCV_LOG_LEVEL"] = "ERROR"
os.environ["OPENCV_FFMPEG_LOGLEVEL"] = "-8"  # AV_LOG_QUIET

from .config import PipelineConfig
from .describer import SceneDescriber
from .detector import ObjectDetector
from .motion import MotionDetector
from .pipeline import CameraPipeline
from .storage import EventStore

log = logging.getLogger("analysis")


def main():
    parser = argparse.ArgumentParser(description="Wyze Wall camera analysis pipeline")
    parser.add_argument("--config", default="analysis/config.json",
                        help="Path to config JSON (default: analysis/config.json)")
    parser.add_argument("--no-detect", action="store_true",
                        help="Skip YOLO object detection")
    parser.add_argument("--no-describe", action="store_true",
                        help="Skip LLaVA scene description")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="Verbose logging")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )

    cfg = PipelineConfig.from_file(args.config)
    log.info("Loaded config: %d cameras, go2rtc at %s", len(cfg.cameras), cfg.go2rtc_url)

    # Shared components
    motion = MotionDetector(cfg)
    store = EventStore(cfg)

    detector = None
    if not args.no_detect:
        try:
            detector = ObjectDetector(cfg.yolo_model, cfg.yolo_confidence)
            log.info("YOLO detector ready (%s, conf=%.2f)", cfg.yolo_model, cfg.yolo_confidence)
        except Exception as e:
            log.warning("YOLO not available: %s (run with --no-detect to skip)", e)

    describer = None
    if not args.no_describe:
        describer = SceneDescriber(cfg)
        if describer.available():
            log.info("Ollama LLaVA ready (%s)", cfg.ollama_model)
        else:
            log.warning("Ollama not reachable at %s (run with --no-describe to skip)", cfg.ollama_url)
            describer = None

    # Spawn per-camera pipelines
    pipelines: list[CameraPipeline] = []
    for cam_cfg in cfg.cameras.values():
        p = CameraPipeline(cam_cfg, cfg, motion, detector, describer, store)
        pipelines.append(p)
        p.start()

    log.info("All %d pipelines running. Ctrl+C to stop.", len(pipelines))

    # Run initial prune, then daily
    store.prune()

    # Graceful shutdown
    stop_event = threading.Event()

    def shutdown(sig, frame):
        log.info("Shutting down...")
        stop_event.set()
        for p in pipelines:
            p.stop()
        for p in pipelines:
            p.join(timeout=5)
        log.info("Done.")
        sys.exit(0)

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    # Main thread: run daily prune + watchdog
    try:
        while not stop_event.is_set():
            stop_event.wait(3600)  # check hourly
            if stop_event.is_set():
                break
            # Daily prune
            store.prune()
            # Watchdog: restart dead pipeline threads
            for i, p in enumerate(pipelines):
                if not p.is_alive():
                    cam_cfg = list(cfg.cameras.values())[i]
                    log.warning("[%s] Pipeline thread died, restarting", cam_cfg.name)
                    new_p = CameraPipeline(cam_cfg, cfg, motion, detector, describer, store)
                    new_p.start()
                    pipelines[i] = new_p
    except KeyboardInterrupt:
        shutdown(None, None)


if __name__ == "__main__":
    main()
