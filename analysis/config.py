"""Configuration dataclasses for the analysis pipeline."""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


@dataclass
class CameraConfig:
    name: str
    motion_threshold: float = 3.0
    cooldown_seconds: int = 30
    detect_classes: list[str] = field(default_factory=lambda: ["person", "car"])
    describe: bool = True


@dataclass
class PipelineConfig:
    go2rtc_url: str = "http://localhost:1984"
    db_path: str = "analysis/data/events.db"
    snapshot_dir: str = "analysis/data/snapshots"
    yolo_model: str = "yolov8n"
    yolo_confidence: float = 0.4
    ollama_url: str = "http://localhost:11434"
    ollama_model: str = "llava:7b"
    poll_interval: float = 2.0
    cameras: dict[str, CameraConfig] = field(default_factory=dict)

    @classmethod
    def from_file(cls, path: str) -> "PipelineConfig":
        raw = json.loads(Path(path).read_text())
        cam_cfgs = {}
        for name, cam_raw in raw.pop("cameras", {}).items():
            cam_cfgs[name] = CameraConfig(name=name, **cam_raw)
        return cls(cameras=cam_cfgs, **raw)
