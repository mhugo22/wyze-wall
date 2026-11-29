"""Event storage: SQLite database + snapshot file management."""

import json
import logging
import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from .config import PipelineConfig

# Live status file polled by the wall page for detection indicators
_STATUS_FILE = "analysis/data/live_status.json"

log = logging.getLogger(__name__)

# Auto-prune events older than this many days
DEFAULT_RETENTION_DAYS = 30


class EventStore:
    def __init__(self, cfg: PipelineConfig):
        self._db_path = Path(cfg.db_path)
        self._snapshot_dir = Path(cfg.snapshot_dir)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._snapshot_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    def _init_db(self):
        with self._connect() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    camera TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    type TEXT NOT NULL,
                    detections TEXT,
                    description TEXT,
                    snapshot_path TEXT,
                    motion_score REAL
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_events_camera_ts
                ON events (camera, timestamp)
            """)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(str(self._db_path))

    def save_snapshot(self, camera: str, jpeg_bytes: bytes, ts: Optional[datetime] = None) -> str:
        """Write JPEG to disk, return relative path."""
        ts = ts or datetime.now()
        day_dir = self._snapshot_dir / camera / ts.strftime("%Y-%m-%d")
        day_dir.mkdir(parents=True, exist_ok=True)
        fname = ts.strftime("%H%M%S_%f") + ".jpg"
        path = day_dir / fname
        path.write_bytes(jpeg_bytes)
        return str(path)

    def add_event(self, camera: str, event_type: str, detections: Optional[list] = None,
                  description: Optional[str] = None, snapshot_path: Optional[str] = None,
                  motion_score: Optional[float] = None, ts: Optional[datetime] = None) -> int:
        """Insert an event row, return the event ID."""
        ts = ts or datetime.now()
        det_json = json.dumps(detections) if detections else None
        with self._lock:
            with self._connect() as conn:
                cur = conn.execute(
                    """INSERT INTO events (camera, timestamp, type, detections, description,
                       snapshot_path, motion_score)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (camera, ts.isoformat(), event_type, det_json, description,
                     snapshot_path, motion_score)
                )
                event_id = cur.lastrowid

        # Update live status file for wall page indicators
        self._update_live_status(camera, event_type, detections, motion_score, ts)
        return event_id

    def _update_live_status(self, camera: str, event_type: str,
                            detections: Optional[list], motion_score: Optional[float],
                            ts: datetime):
        """Write per-camera latest event info to a JSON file for the wall page."""
        status_path = Path(_STATUS_FILE)
        try:
            existing = json.loads(status_path.read_text()) if status_path.exists() else {}
        except Exception:
            existing = {}

        classes = []
        if detections:
            classes = [d.get("class", "") for d in detections if d.get("class")]

        existing[camera] = {
            "type": event_type,
            "motion": round(motion_score or 0, 1),
            "classes": classes,
            "ts": ts.isoformat(),
        }

        try:
            status_path.write_text(json.dumps(existing))
        except Exception:
            pass

    def recent_events(self, camera: Optional[str] = None, limit: int = 20) -> list[dict]:
        """Fetch recent events, newest first."""
        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            if camera:
                rows = conn.execute(
                    "SELECT * FROM events WHERE camera = ? ORDER BY timestamp DESC LIMIT ?",
                    (camera, limit)
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM events ORDER BY timestamp DESC LIMIT ?",
                    (limit,)
                ).fetchall()
            return [dict(r) for r in rows]

    def prune(self, retention_days: int = DEFAULT_RETENTION_DAYS) -> int:
        """Delete events and snapshots older than retention_days. Returns count deleted."""
        cutoff = (datetime.now() - timedelta(days=retention_days)).isoformat()
        with self._lock:
            with self._connect() as conn:
                # Get snapshot paths before deleting
                rows = conn.execute(
                    "SELECT snapshot_path FROM events WHERE timestamp < ? AND snapshot_path IS NOT NULL",
                    (cutoff,)
                ).fetchall()
                # Delete snapshot files
                deleted_files = 0
                for (snap_path,) in rows:
                    p = Path(snap_path)
                    if p.is_file():
                        p.unlink(missing_ok=True)
                        deleted_files += 1
                # Delete DB rows
                cur = conn.execute("DELETE FROM events WHERE timestamp < ?", (cutoff,))
                count = cur.rowcount

        if count > 0:
            log.info("Pruned %d events and %d snapshots older than %d days", count, deleted_files, retention_days)
            # Clean up empty date directories
            for cam_dir in self._snapshot_dir.iterdir():
                if cam_dir.is_dir():
                    for day_dir in cam_dir.iterdir():
                        if day_dir.is_dir() and not any(day_dir.iterdir()):
                            day_dir.rmdir()

        return count
