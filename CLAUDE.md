# Wyze Wall — context for Claude Code

Fullscreen grid of Matt's Wyze cameras, running on his **Mac Mini** (macOS, Apple Silicon, user `sloth`, repo at `~/wyze-wall`).
Repo: github.com/mhugo22/wyze-wall (private). Commit and push every change.

## How it runs on the Mac (current, working)
- **wyze-bridge runs natively on macOS** (IDisposable/docker-wyze-bridge v4.7.0-dev, built from Go source).
  It manages go2rtc as a subprocess and handles camera discovery, TUTK connections, IP resolution, and
  TUTK→WebRTC auto-fallback. This replaced the standalone go2rtc LaunchAgent which had persistent TUTK
  reliability issues (OOO packet loss, discovery timeouts, zombie sessions).
  - Binary at `~/wyze-bridge-native/wyze-bridge`, go2rtc symlinked from `native/go2rtc`.
  - Config: `~/wyze-bridge-native/.env` (Wyze creds + BRIDGE_IP). go2rtc config auto-generated at
    `~/wyze-bridge-native/local/config/go2rtc.yaml` from Wyze API camera discovery.
  - Installed as LaunchAgent `com.mhugo22.wyzewall.bridge` by `scripts/install-bridge.sh`
    (RunAtLoad + KeepAlive). Restart: `launchctl kickstart -k gui/$(id -u)/com.mhugo22.wyzewall.bridge`.
  - Bridge WebUI: http://localhost:5080. go2rtc API: http://localhost:1984.
  - Logs: `~/wyze-bridge-native/local/wyze-bridge.log`.
  - `TUTK_FALLBACK_THRESHOLD=5` — after 5 TUTK failures, auto-switches camera to WebRTC (cloud relay).
  - Camera IPs auto-discovered from Wyze API (no manual go2rtc.yaml maintenance).
  - Old standalone go2rtc: `native/go2rtc.yaml` still exists but is no longer used. The bridge generates
    its own config. Old LaunchAgent `com.mhugo22.wyzewall.go2rtc` should be unloaded.
- **The wall** = nginx container (`docker compose -f docker-compose.yml -f docker-compose.mac.yml up -d wall`)
  serving `wall/` on :8090 and proxying `/go2rtc/` → `host.docker.internal:1984`.
  `nginx.conf` is an envsubst template (`${WALL_PORT}`, `${GO2RTC_UPSTREAM}`).

## The page (`wall/index.html`, single file, no build)
- Loads go2rtc's `video-rtc.js` through the proxy, wraps it as `<cam-video>` (MSE then WebRTC).
- Camera list from `GET /go2rtc/api/streams`, filtered/ordered/renamed by `wall/config.json`
  (edit + refresh, no restart).
- Watchdog every 2s with **soft + hard reconnect**: a live tile that stalls `stallSeconds` (45s) gets a
  yellow dot (soft reconnect — lets VideoRTC's built-in 15s reconnect handle it); if still stalled after
  2× `stallSeconds` (90s) it hard-reconnects (destroys element, new TUTK session). A cam that produces
  nothing for `offlineAfterSeconds` (120s) drops to the **Offline strip** at the bottom (no video element =
  no connection attempts) and is re-probed every `offlineRetryMinutes` (3 min). Click a chip to probe now.
  Offline list persists in localStorage so reloads don't hammer dead cams.
- Keys: 1–9 / click focus, ←/→, Esc, M sound, F fullscreen, C fill/fit, R reconnect all, ? help.

## Cameras (from Wyze API, Nov 2026)
front_door (V3 Pro .74), street (V3 .75), office_pan (Pan .62), living_room_cam (V2 .51),
pan_camera (Pan V3 .73), front_porch_cam (V3 .73 — duplicate IP reported by Wyze).
Three are old/offline — that's expected; they belong in the offline strip, not the grid.
LAN is 192.168.68.x (mesh Wi-Fi).

## SD/HD stream switching
- The wall uses SD streams (`{name}_sd`) in the grid to reduce stutter from Wi-Fi UDP packet loss,
  and switches to HD (the base stream name) when a tile is focused.
- `scripts/gen-sd-streams.sh` reads `native/go2rtc.yaml` and appends `_sd` entries with `subtype=sd`
  for each existing stream. Idempotent, backs up to `.bak`.
- `wall/config.json` has `sdSuffix: "_sd"` and `hidePattern` no longer hides `_sd` (the wall filters
  them internally). The `sdStreams` Set tracks which cameras have SD counterparts.
- Focus shows an **HD** badge; unfocus switches back to SD.

## Mock testing (`tests/`)
- `python3 tests/mock_go2rtc.py --cameras name1,name2` — stdlib HTTP server that fakes go2rtc's API
  (`/api/streams`, `/api/frame.jpeg`, `/api/health`, `/api/ws`) and serves `tests/mock-video-rtc.js`
  (animated canvas with camera name + timestamp, advances `currentTime` so the watchdog goes live).
- `python3 tests/stability_test.py --url http://localhost:1984 --duration 30` — polls streams and
  frame grabs, reports per-camera uptime %, stalls, PASS/FAIL. Writes `tests/stability-*.log`.

## AI analysis pipeline (`analysis/`)
- Local pipeline: motion detection (HTTP frame differencing) → YOLO object detection → LLaVA scene description.
- **Frame grabs via HTTP**: Uses go2rtc's `/api/frame.jpeg` endpoint instead of RTSP. Requires ffmpeg in
  go2rtc's PATH (set via LaunchAgent EnvironmentVariables). Only works for streams with active consumers
  (the wall page viewing them). Polls `GET /api/streams` every 30s to discover active streams.
- **Resilience**: Exponential backoff per camera (30s → 60s → 120s → 300s cap) after 3 consecutive frame
  grab failures. If ALL cameras fail for 5+ minutes, automatically restarts go2rtc via launchctl to clear
  OOO packet loss state (10-minute cooldown between restarts). Backoff resets when streams cycle or after
  restart. Reconnect artifacts (>40% motion score) are filtered out.
- **Night mode**: Skips YOLO when mean frame brightness < 40 (IR/dark frames).
- **Bbox burn-in**: YOLO bounding boxes are drawn on saved snapshots.
- **Live indicators**: Pipeline writes `analysis/data/live_status.json` after each event; wall page polls
  `/api/live` every 10s to show colored badges (blue=motion, orange=detection) on tiles.
- **Retention**: Auto-prunes events and snapshots older than 30 days (hourly check).
- **Watchdog**: Main thread restarts dead pipeline threads (hourly check).
- Runs on Apple Silicon: YOLO uses MPS GPU (~23ms inference). CoreML export fails on Python 3.14
  (coremltools `BlobWriter not loaded`). LLaVA 7B via Ollama.
- `analysis/.venv/bin/python -m analysis.main --config analysis/config.json -v` — spawns a thread per camera.
- `--no-detect` skips YOLO, `--no-describe` skips LLaVA (motion-only mode).
- Events stored in SQLite (`analysis/data/events.db`), snapshots in `analysis/data/snapshots/`.
- `bash analysis/setup-models.sh` — creates venv, installs deps, installs Ollama, pulls LLaVA 7B.
- `analysis/data/`, `analysis/.venv/`, and `*.mlpackage` are gitignored.

## Event dashboard (`analysis/dashboard.py`)
- `python3 -m analysis.dashboard --port 8091` — stdlib HTTP server on :8091.
- Dark-themed SPA: card-based event timeline with camera color badges, motion score bars, YOLO detection
  confidence bars, LLaVA descriptions, snapshot thumbnails with lightbox.
- Lightbox: canvas overlay draws YOLO bounding boxes (scaled to displayed image). Delete button removes
  event + snapshot. Info panel shows all event metadata.
- Filters: camera, event type (motion/detection), date, free-text class search. Pagination (30/page).
- Stats bar: total events, today's count, active cameras.
- API: `GET /api/events`, `GET /api/events/stats`, `GET /api/events/:id`, `DELETE /api/events/:id`,
  `GET /api/snapshots/...`, `GET /api/live` (live detection status).
- Proxied through nginx at `/events/` and `/api/events`, `/api/live`, `/api/snapshots/`.
- Auto-creates the DB table on startup, works before the pipeline has run.

## LaunchAgents
- go2rtc: `com.mhugo22.wyzewall.go2rtc` (installed by `scripts/mac-install.sh`)
- Pipeline: `com.mhugo22.wyzewall.pipeline` (installed by `scripts/install-analysis.sh`)
- Dashboard: `com.mhugo22.wyzewall.dashboard` (installed by `scripts/install-analysis.sh`)
- Uninstall analysis: `scripts/uninstall-analysis.sh`
- Restart: `launchctl kickstart -k gui/$(id -u)/com.mhugo22.wyzewall.<name>`

## Known issues / ideas
- go2rtc logs lots of `[OOO] … expected pkt 0, got N - reset`: HD keyframes (~150 UDP packets) lose
  packets over Wi-Fi and get dropped → stutter. SD/HD switching (above) mitigates this by using SD
  in the grid and HD only on focus.
- YOLO detection is poor on nighttime images (headlight glare, low contrast). Works well in daytime.
- CoreML export for YOLO fails on Python 3.14 — need Python 3.12 for ANE acceleration.

## Matt's preferences
- Code always lives in git (this repo), pushed to GitHub; never leave changes uncommitted.
- Prefers plain scripts + OS schedulers (launchd here) over anything LLM-driven for automation.
