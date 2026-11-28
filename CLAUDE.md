# Wyze Wall — context for Claude Code

Fullscreen grid of Matt's Wyze cameras, running on his **Mac Mini** (macOS, Apple Silicon, user `sloth`, repo at `~/wyze-wall`).
Repo: github.com/mhugo22/wyze-wall (private). Commit and push every change.

## How it runs on the Mac (current, working)
- **go2rtc runs natively on macOS**, not in Docker. Docker Desktop's VM sits behind NAT and drops the
  cameras' UDP dial-back, so every TUTK stream failed with `discovery timeout` — even with Docker Desktop
  host networking turned on. go2rtc ≥ v1.9.14 speaks Wyze P2P natively (`wyze://IP?uid=…&enr=…` streams).
  - Binary + config + log live in `native/` (gitignored — contains camera keys): `native/go2rtc`,
    `native/go2rtc.yaml`, `native/go2rtc.log`.
  - Installed as a LaunchAgent `com.mhugo22.wyzewall.go2rtc` by `scripts/mac-install.sh`
    (RunAtLoad + KeepAlive). Restart: `launchctl kickstart -k gui/$(id -u)/com.mhugo22.wyzewall.go2rtc`.
  - Optional LaunchAgent `com.mhugo22.wyzewall.open` runs `scripts/open-wall.sh` at login.
  - `scripts/mac-uninstall.sh` removes both. `scripts/mac-native.sh` runs go2rtc in the foreground instead.
  - go2rtc UI/API: http://localhost:1984 (Add → Wyze to (re)load cameras).
- **The wall** = nginx container (`docker compose -f docker-compose.yml -f docker-compose.mac.yml up -d wall`)
  serving `wall/` on :8090 and proxying `/go2rtc/` → `host.docker.internal:1984`.
  `nginx.conf` is an envsubst template (`${WALL_PORT}`, `${GO2RTC_UPSTREAM}`).
- The `wyze-bridge` service (IDisposable/docker-wyze-bridge) in docker-compose.yml is only useful on real Linux
  with host networking. On the Mac it is stopped; it was used once to log in and generate the camera config
  that `mac-native.sh` copied from `bridge/config/go2rtc.yaml`. `.env` holds Wyze creds (gitignored).

## The page (`wall/index.html`, single file, no build)
- Loads go2rtc's `video-rtc.js` through the proxy, wraps it as `<cam-video>` (MSE then WebRTC).
- Camera list from `GET /go2rtc/api/streams`, filtered/ordered/renamed by `wall/config.json`
  (edit + refresh, no restart).
- Watchdog every 2s: tile goes live when `currentTime` advances; a live tile that stalls `stallSeconds`
  reconnects; a cam that produces nothing for `offlineAfterSeconds` drops to the small **Offline strip** at
  the bottom (no video element = no connection attempts) and is re-probed every `offlineRetryMinutes`
  (click a chip to probe now). Offline list persists in localStorage so reloads don't hammer dead cams.
- Keys: 1–9 / click focus, ←/→, Esc, M sound, F fullscreen, C fill/fit, R reconnect all, ? help.

## Cameras (from Wyze API, Nov 2026)
front_door (V3 Pro .74), street (V3 .75), office_pan (Pan .62), living_room_cam (V2 .51),
pan_camera (Pan V3 .73), front_porch_cam (V3 .73 — duplicate IP reported by Wyze).
Three are old/offline — that's expected; they belong in the offline strip, not the grid.
LAN is 192.168.68.x (mesh Wi-Fi).

## Known issues / ideas
- go2rtc logs lots of `[OOO] … expected pkt 0, got N - reset`: HD keyframes (~150 UDP packets) lose
  packets over Wi-Fi and get dropped → stutter. Idea not yet built: add `<name>_sd` streams
  (`subtype=sd`) to go2rtc.yaml, use SD in the grid and HD only when a tile is focused
  (`hidePattern` already hides `_sd` names from the list).
- Testing without cameras: serve `wall/` with a mock `/go2rtc/api/streams` + a stub `video-rtc.js`
  that plays local mp4s (that's how the UI was tested).

## Matt's preferences
- Code always lives in git (this repo), pushed to GitHub; never leave changes uncommitted.
- Prefers plain scripts + OS schedulers (launchd here) over anything LLM-driven for automation.
