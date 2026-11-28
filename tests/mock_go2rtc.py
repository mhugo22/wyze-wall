#!/usr/bin/env python3
"""Mock go2rtc server for testing the Wyze Wall UI without live cameras.

Serves wall/ static files at root, fakes the go2rtc API endpoints, and
serves a mock video-rtc.js that renders animated canvases instead of real
video streams.

Usage:
    python3 tests/mock_go2rtc.py --cameras front_door,street,pan_camera
    # Then open http://localhost:1984 (or point the wall at this port)
"""

import argparse
import io
import json
import os
import struct
import time
import zlib
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlparse

DEFAULT_CAMERAS = "front_door,street,office_pan,living_room_cam,pan_camera,front_porch_cam"
REPO_ROOT = Path(__file__).resolve().parent.parent


def make_jpeg(text, width=640, height=360):
    """Generate a JPEG with text. Uses PIL if available, else a minimal solid JPEG."""
    try:
        from PIL import Image, ImageDraw, ImageFont

        img = Image.new("RGB", (width, height), (26, 26, 46))
        draw = ImageDraw.Draw(img)
        try:
            font = ImageFont.truetype("/System/Library/Fonts/Menlo.ttc", 24)
            font_sm = ImageFont.truetype("/System/Library/Fonts/Menlo.ttc", 16)
        except Exception:
            font = ImageFont.load_default()
            font_sm = font
        draw.text((width // 2, height // 2 - 20), text, fill=(238, 238, 238),
                   font=font, anchor="mm")
        ts = time.strftime("%H:%M:%S")
        draw.text((width // 2, height // 2 + 20), ts, fill=(136, 255, 136),
                   font=font_sm, anchor="mm")
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=70)
        return buf.getvalue()
    except ImportError:
        return _minimal_jpeg(width, height)


def _minimal_jpeg(w=640, h=360):
    """Generate a tiny valid JPEG (solid dark frame) without PIL."""
    # Minimal 1x1 JPEG, then let the browser scale it.
    # This is a valid JPEG of a single dark-blue pixel.
    return bytes([
        0xFF, 0xD8, 0xFF, 0xE0, 0x00, 0x10, 0x4A, 0x46, 0x49, 0x46, 0x00,
        0x01, 0x01, 0x00, 0x00, 0x01, 0x00, 0x01, 0x00, 0x00, 0xFF, 0xDB,
        0x00, 0x43, 0x00, 0x08, 0x06, 0x06, 0x07, 0x06, 0x05, 0x08, 0x07,
        0x07, 0x07, 0x09, 0x09, 0x08, 0x0A, 0x0C, 0x14, 0x0D, 0x0C, 0x0B,
        0x0B, 0x0C, 0x19, 0x12, 0x13, 0x0F, 0x14, 0x1D, 0x1A, 0x1F, 0x1E,
        0x1D, 0x1A, 0x1C, 0x1C, 0x20, 0x24, 0x2E, 0x27, 0x20, 0x22, 0x2C,
        0x23, 0x1C, 0x1C, 0x28, 0x37, 0x29, 0x2C, 0x30, 0x31, 0x34, 0x34,
        0x34, 0x1F, 0x27, 0x39, 0x3D, 0x38, 0x32, 0x3C, 0x2E, 0x33, 0x34,
        0x32, 0xFF, 0xC0, 0x00, 0x0B, 0x08, 0x00, 0x01, 0x00, 0x01, 0x01,
        0x01, 0x11, 0x00, 0xFF, 0xC4, 0x00, 0x1F, 0x00, 0x00, 0x01, 0x05,
        0x01, 0x01, 0x01, 0x01, 0x01, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00,
        0x00, 0x00, 0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08,
        0x09, 0x0A, 0x0B, 0xFF, 0xC4, 0x00, 0xB5, 0x10, 0x00, 0x02, 0x01,
        0x03, 0x03, 0x02, 0x04, 0x03, 0x05, 0x05, 0x04, 0x04, 0x00, 0x00,
        0x01, 0x7D, 0x01, 0x02, 0x03, 0x00, 0x04, 0x11, 0x05, 0x12, 0x21,
        0x31, 0x41, 0x06, 0x13, 0x51, 0x61, 0x07, 0x22, 0x71, 0x14, 0x32,
        0x81, 0x91, 0xA1, 0x08, 0x23, 0x42, 0xB1, 0xC1, 0x15, 0x52, 0xD1,
        0xF0, 0x24, 0x33, 0x62, 0x72, 0x82, 0x09, 0x0A, 0x16, 0x17, 0x18,
        0x19, 0x1A, 0x25, 0x26, 0x27, 0x28, 0x29, 0x2A, 0x34, 0x35, 0x36,
        0x37, 0x38, 0x39, 0x3A, 0x43, 0x44, 0x45, 0x46, 0x47, 0x48, 0x49,
        0x4A, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59, 0x5A, 0x63, 0x64,
        0x65, 0x66, 0x67, 0x68, 0x69, 0x6A, 0x73, 0x74, 0x75, 0x76, 0x77,
        0x78, 0x79, 0x7A, 0x83, 0x84, 0x85, 0x86, 0x87, 0x88, 0x89, 0x8A,
        0x92, 0x93, 0x94, 0x95, 0x96, 0x97, 0x98, 0x99, 0x9A, 0xA2, 0xA3,
        0xA4, 0xA5, 0xA6, 0xA7, 0xA8, 0xA9, 0xAA, 0xB2, 0xB3, 0xB4, 0xB5,
        0xB6, 0xB7, 0xB8, 0xB9, 0xBA, 0xC2, 0xC3, 0xC4, 0xC5, 0xC6, 0xC7,
        0xC8, 0xC9, 0xCA, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xD7, 0xD8, 0xD9,
        0xDA, 0xE1, 0xE2, 0xE3, 0xE4, 0xE5, 0xE6, 0xE7, 0xE8, 0xE9, 0xEA,
        0xF1, 0xF2, 0xF3, 0xF4, 0xF5, 0xF6, 0xF7, 0xF8, 0xF9, 0xFA, 0xFF,
        0xDA, 0x00, 0x08, 0x01, 0x01, 0x00, 0x00, 0x3F, 0x00, 0x7B, 0x94,
        0x11, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0xFF, 0xD9,
    ])


class MockGo2rtcHandler(SimpleHTTPRequestHandler):
    """Handles go2rtc-compatible API + serves wall/ static files."""

    def __init__(self, *args, cameras=None, wall_dir=None, mock_js_path=None, **kwargs):
        self._cameras = cameras or []
        self._wall_dir = wall_dir
        self._mock_js_path = mock_js_path
        super().__init__(*args, directory=str(wall_dir), **kwargs)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/")
        qs = parse_qs(parsed.query)

        # API: stream list
        if path == "/api/streams":
            streams = {}
            for cam in self._cameras:
                streams[cam] = {"producers": [{"url": f"mock://{cam}"}]}
            self._json_response(streams)
            return

        # API: frame grab
        if path == "/api/frame.jpeg":
            name = qs.get("src", ["unknown"])[0]
            w = int(qs.get("w", [640])[0])
            h = int(qs.get("h", [360])[0])
            jpeg = make_jpeg(name, w, h)
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(jpeg)))
            self.end_headers()
            self.wfile.write(jpeg)
            return

        # API: health check
        if path == "/api/health":
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"Healthy")
            return

        # API: WebSocket upgrade (mock — just reject with 426)
        if path == "/api/ws":
            self.send_response(426)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"WebSocket not supported in mock mode")
            return

        # Serve mock video-rtc.js
        if path == "/video-rtc.js":
            js = self._mock_js_path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript")
            self.send_header("Content-Length", str(len(js)))
            self.end_headers()
            self.wfile.write(js)
            return

        # Everything else: static files from wall/
        super().do_GET()

    def _json_response(self, data):
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        # Prefix with [mock] for clarity
        print(f"[mock] {args[0]}" if args else fmt)


def make_handler(cameras, wall_dir, mock_js_path):
    """Create a handler class with the given cameras and paths bound."""
    class BoundHandler(MockGo2rtcHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, cameras=cameras, wall_dir=wall_dir,
                             mock_js_path=mock_js_path, **kwargs)
    return BoundHandler


def main():
    parser = argparse.ArgumentParser(description="Mock go2rtc server for Wyze Wall testing")
    parser.add_argument("--port", type=int, default=1984, help="Port to listen on (default: 1984)")
    parser.add_argument("--cameras", default=DEFAULT_CAMERAS,
                        help=f"Comma-separated camera names (default: {DEFAULT_CAMERAS})")
    parser.add_argument("--wall-dir", default=str(REPO_ROOT / "wall"),
                        help="Path to wall/ directory (default: wall/)")
    args = parser.parse_args()

    cameras = [c.strip() for c in args.cameras.split(",") if c.strip()]
    wall_dir = Path(args.wall_dir).resolve()
    mock_js = REPO_ROOT / "tests" / "mock-video-rtc.js"

    if not wall_dir.is_dir():
        print(f"Error: wall directory not found at {wall_dir}")
        raise SystemExit(1)
    if not mock_js.is_file():
        print(f"Error: mock-video-rtc.js not found at {mock_js}")
        raise SystemExit(1)

    handler = make_handler(cameras, wall_dir, mock_js)
    server = HTTPServer(("0.0.0.0", args.port), handler)
    print(f"Mock go2rtc serving {len(cameras)} cameras on http://localhost:{args.port}")
    print(f"Cameras: {', '.join(cameras)}")
    print(f"Wall dir: {wall_dir}")
    print(f"Open http://localhost:{args.port} to see the wall")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
        server.server_close()


if __name__ == "__main__":
    main()
