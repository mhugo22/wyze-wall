# Wyze Wall

A fullscreen grid of every Wyze camera, served from the Mac Mini. No Wyze web page, no app.

```
Wyze cams ──P2P──▶ wyze-bridge (Docker) ──go2rtc──▶ nginx "wall" :8090 ──▶ any browser
```

- **wyze-bridge** — [IDisposable/docker-wyze-bridge](https://github.com/IDisposable/docker-wyze-bridge), the maintained fork of mrlt8's bridge. Logs into Wyze once, then pulls video straight from the cams on your LAN and re-serves it as RTSP / WebRTC / HLS.
- **wall** — a single static page (`wall/index.html`) behind nginx. It asks the bridge's go2rtc for the camera list and plays each one with go2rtc's own low-latency player (MSE, falling back to WebRTC).

## Setup (on the Mac Mini)

1. Get a Wyze API key: <https://developer-api-console.wyze.com> → create key → note the **ID** and **Key**.
2. Clone and configure:
   ```bash
   git clone https://github.com/mhugo22/wyze-wall.git ~/wyze-wall && cd ~/wyze-wall
   cp .env.example .env && nano .env      # email, password, API ID/key, Mac Mini LAN IP
   ```
3. Start it:
   ```bash
   docker compose pull && docker compose up -d
   docker compose logs -f wyze-bridge     # watch it log in and find the cams
   ```
4. Open **http://localhost:8090** (or `http://<mac-mini-ip>:8090` from any device on the LAN / Tailscale).

To make it feel like an app: in Safari, **File → Add to Dock**; or run `scripts/open-wall.sh` (Chrome app-mode, fullscreen) and add it to Login Items so it comes up on boot. Docker Desktop's "Start when you sign in" + `restart: unless-stopped` keeps the containers up.

## Using it

| Key | Does |
|---|---|
| click / `1`–`9` | focus one camera (click again or `Esc` for the grid) |
| `←` `→` | next / previous camera while focused |
| `M` | toggle sound on the focused camera |
| `F` | fullscreen |
| `C` | toggle fill (crop) vs fit (letterbox) |
| `R` | reconnect everything |

Link straight to one camera with `http://<host>:8090/#front_door`.

Each tile shows a green / yellow / red dot. A watchdog reconnects any feed that stops advancing for `stallSeconds`, and shows the last snapshot meanwhile.

## Tweaking — `wall/config.json`

Edit and refresh the browser; no restart needed.

| Key | Meaning |
|---|---|
| `order` | camera names in the order you want, e.g. `["front_door","driveway"]`; unlisted ones go after, A–Z |
| `hide` | camera names to leave off the wall |
| `rename` | `{"cam_3": "Garage"}` display names |
| `hidePattern` | regex of stream names to skip (default hides `_sub`/`_hd`/`_sd` variants) |
| `mode` | player order, default `mse,webrtc` |
| `fit` | `cover` (fill) or `contain` (whole frame) |
| `rotateSeconds` | when focused, auto-cycle cameras every N seconds (0 = off) |

Camera names are the Wyze names lower-cased with `_` for spaces — the bridge UI at `:5080` lists them.

## Troubleshooting

- **"Can't reach the bridge's go2rtc API"** — `docker compose ps`; check `docker compose logs wyze-bridge` for login errors (wrong API key, or 2FA on the account).
- **Some cams stay yellow** — newer firmware on some models (e.g. Cam v4 ≥ 4.52) goes through Wyze's WebRTC path instead of local P2P; check the bridge's supported-camera table. Battery Cam Pro and Floodlight Pro aren't supported by the bridge at all.
- **Streams drop under Docker Desktop NAT** — the bridge README suggests `network_mode: host` for TUTK/doorbell cams; on macOS that requires Docker Desktop 4.34+ with host networking enabled in Settings → Resources → Network.
- **Port clash** — change `WALL_PORT` in `.env`, or the left side of the bridge port mappings.

Don't port-forward any of this to the internet; use Tailscale to watch from away.
