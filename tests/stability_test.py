#!/usr/bin/env python3
"""30-minute stability test for go2rtc camera streams.

Polls /api/streams and /api/frame.jpeg at configurable intervals, tracks
per-camera uptime and frame production, and reports PASS/FAIL per camera.

Usage:
    # Quick test against mock server:
    python3 tests/stability_test.py --url http://localhost:1984 --duration 1

    # Full 30-minute test against live go2rtc:
    python3 tests/stability_test.py --duration 30
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen, Request


def ts():
    return datetime.now().strftime("%H:%M:%S")


class CameraStats:
    def __init__(self, name):
        self.name = name
        self.stream_checks = 0
        self.stream_ok = 0
        self.frame_checks = 0
        self.frame_ok = 0
        self.stalls = 0
        self.last_stream_ok = False
        self.ever_online = False

    @property
    def stream_pct(self):
        return (self.stream_ok / self.stream_checks * 100) if self.stream_checks else 0

    @property
    def frame_pct(self):
        return (self.frame_ok / self.frame_checks * 100) if self.frame_checks else 0


def fetch_json(url, timeout=10):
    try:
        req = Request(url, headers={"Cache-Control": "no-store"})
        with urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except Exception:
        return None


def fetch_frame(url, timeout=15):
    """Fetch a JPEG frame, return True if we got valid image data."""
    try:
        req = Request(url, headers={"Cache-Control": "no-store"})
        with urlopen(req, timeout=timeout) as r:
            data = r.read()
            # Minimal check: JPEG starts with FF D8
            return len(data) > 100 and data[:2] == b'\xff\xd8'
    except Exception:
        return False


def run_test(base_url, duration_min, stream_interval, frame_interval, threshold, cameras_filter, log_path):
    base = base_url.rstrip("/")
    log_lines = []

    def log(msg):
        line = f"[{ts()}] {msg}"
        print(line)
        log_lines.append(line)

    log(f"Stability test starting: {base}, duration={duration_min}m, threshold={threshold}%")

    # Initial stream discovery
    streams = fetch_json(f"{base}/api/streams")
    if not streams:
        log("FATAL: Cannot reach go2rtc at " + base)
        return False

    cam_names = sorted(streams.keys())
    if cameras_filter:
        cam_names = [c for c in cam_names if c in cameras_filter]

    if not cam_names:
        log("FATAL: No cameras found (or none matched --cameras filter)")
        return False

    log(f"Monitoring {len(cam_names)} cameras: {', '.join(cam_names)}")
    stats = {name: CameraStats(name) for name in cam_names}

    start = time.monotonic()
    end = start + duration_min * 60
    last_stream_check = 0
    last_frame_check = 0
    last_progress_log = 0

    try:
        while time.monotonic() < end:
            now = time.monotonic()

            # Stream check
            if now - last_stream_check >= stream_interval:
                last_stream_check = now
                data = fetch_json(f"{base}/api/streams")
                for name, st in stats.items():
                    st.stream_checks += 1
                    if data and name in data:
                        producers = data[name].get("producers", [])
                        ok = len(producers) > 0
                    else:
                        ok = False
                    if ok:
                        st.stream_ok += 1
                        st.ever_online = True
                        if not st.last_stream_ok:
                            log(f"  {name}: stream UP")
                    else:
                        if st.last_stream_ok:
                            st.stalls += 1
                            log(f"  {name}: stream DOWN (stall #{st.stalls})")
                    st.last_stream_ok = ok

            # Frame check
            if now - last_frame_check >= frame_interval:
                last_frame_check = now
                for name, st in stats.items():
                    if not st.ever_online:
                        continue
                    st.frame_checks += 1
                    url = f"{base}/api/frame.jpeg?src={name}&w=320&h=180"
                    if fetch_frame(url):
                        st.frame_ok += 1
                    elif st.frame_ok > 0:
                        # Only log failures after at least one success (endpoint works but frame dropped)
                        log(f"  {name}: frame grab FAILED")
                    elif st.frame_checks == 1:
                        log(f"  {name}: frame grab not available (won't count toward pass/fail)")

            # Progress (once per minute)
            elapsed = now - start
            remaining = end - now
            if now - last_progress_log >= 60:
                last_progress_log = now
                mins_left = int(remaining / 60)
                live = sum(1 for s in stats.values() if s.last_stream_ok)
                log(f"  progress: {int(elapsed/60)}m elapsed, {mins_left}m remaining, {live}/{len(stats)} live")

            time.sleep(min(1, stream_interval / 2))

    except KeyboardInterrupt:
        log("Interrupted by user")

    # Report
    log("")
    log("=" * 72)
    log("STABILITY TEST RESULTS")
    log("=" * 72)
    log(f"{'Camera':<25} {'Stream%':>8} {'Frame%':>8} {'Stalls':>7} {'Result':>8}")
    log("-" * 72)

    overall_pass = True
    tested = 0

    for name in cam_names:
        st = stats[name]
        if not st.ever_online:
            result = "SKIP"
            log(f"{name:<25} {'—':>8} {'—':>8} {'—':>7} {result:>8}")
            continue

        tested += 1
        s_pct = st.stream_pct
        f_pct = st.frame_pct
        # Frame grabs only count if at least one succeeded (endpoint may not work for all stream types)
        frame_relevant = st.frame_ok > 0
        passed = s_pct >= threshold and (f_pct >= threshold or not frame_relevant)
        if not passed:
            overall_pass = False
        result = "PASS" if passed else "FAIL"
        log(f"{name:<25} {s_pct:>7.1f}% {f_pct:>7.1f}% {st.stalls:>7} {result:>8}")

    log("-" * 72)
    if tested == 0:
        log("No cameras came online during the test.")
        overall_pass = False
    else:
        log(f"Overall: {'PASS' if overall_pass else 'FAIL'} ({tested} tested, {len(cam_names)-tested} skipped)")
    log("=" * 72)

    # Write log
    if log_path:
        Path(log_path).parent.mkdir(parents=True, exist_ok=True)
        Path(log_path).write_text("\n".join(log_lines) + "\n")
        print(f"Log written to {log_path}")

    return overall_pass


def main():
    parser = argparse.ArgumentParser(description="go2rtc camera stability test")
    parser.add_argument("--url", default="http://localhost:1984",
                        help="go2rtc base URL (default: http://localhost:1984)")
    parser.add_argument("--duration", type=float, default=30,
                        help="Test duration in minutes (default: 30)")
    parser.add_argument("--stream-interval", type=float, default=5,
                        help="Seconds between stream checks (default: 5)")
    parser.add_argument("--frame-interval", type=float, default=30,
                        help="Seconds between frame grabs (default: 30)")
    parser.add_argument("--threshold", type=float, default=95,
                        help="Pass threshold percentage (default: 95)")
    parser.add_argument("--cameras", default="",
                        help="Comma-separated camera names to test (default: all)")
    args = parser.parse_args()

    cameras_filter = set(c.strip() for c in args.cameras.split(",") if c.strip()) if args.cameras else None
    log_name = f"stability-{datetime.now().strftime('%Y%m%d-%H%M%S')}.log"
    log_path = str(Path(__file__).resolve().parent / log_name)

    passed = run_test(args.url, args.duration, args.stream_interval,
                      args.frame_interval, args.threshold, cameras_filter, log_path)
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
