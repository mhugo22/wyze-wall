/**
 * Mock VideoRTC — replaces go2rtc's video-rtc.js for testing without cameras.
 * Renders camera name + ticking timestamp on a canvas, exposes a .video-like
 * interface so the wall's watchdog sees currentTime advancing and marks tiles live.
 */

export class VideoRTC extends HTMLElement {
  constructor() {
    super();
    this._canvas = null;
    this._ctx = null;
    this._raf = null;
    this._startTime = Date.now();
    this._currentTime = 0;
    // fake video proxy so wall code can read .video.currentTime, .video.muted, etc.
    this.video = {
      currentTime: 0,
      readyState: 4,
      muted: true,
      controls: false,
      videoWidth: 640,
      videoHeight: 360,
      play: () => Promise.resolve(),
      pause: () => {},
    };
    this.visibilityCheck = true;
    this.background = false;
  }

  connectedCallback() {
    this._canvas = document.createElement('canvas');
    this._canvas.width = 640;
    this._canvas.height = 360;
    this._canvas.style.cssText = 'width:100%;height:100%;object-fit:inherit;';
    this.appendChild(this._canvas);
    this._ctx = this._canvas.getContext('2d');
    this.oninit();
    this._draw();
  }

  disconnectedCallback() {
    if (this._raf) cancelAnimationFrame(this._raf);
    this._raf = null;
  }

  oninit() {}

  get src() { return this.getAttribute('src') || ''; }
  set src(v) { this.setAttribute('src', v); this._startTime = Date.now(); }

  get mode() { return this.getAttribute('mode') || 'mse'; }
  set mode(v) { this.setAttribute('mode', v); }

  _cameraName() {
    try {
      const u = new URL(this.src, location.href);
      return decodeURIComponent(u.searchParams.get('src') || 'unknown');
    } catch { return 'unknown'; }
  }

  _draw() {
    if (!this._ctx) return;
    const ctx = this._ctx;
    const w = this._canvas.width, h = this._canvas.height;

    // dark background with subtle noise
    ctx.fillStyle = '#1a1a2e';
    ctx.fillRect(0, 0, w, h);

    // border
    ctx.strokeStyle = '#333';
    ctx.lineWidth = 2;
    ctx.strokeRect(1, 1, w - 2, h - 2);

    const name = this._cameraName();
    const elapsed = ((Date.now() - this._startTime) / 1000).toFixed(1);
    const ts = new Date().toLocaleTimeString();

    // camera name
    ctx.fillStyle = '#eee';
    ctx.font = 'bold 28px monospace';
    ctx.textAlign = 'center';
    ctx.fillText(name, w / 2, h / 2 - 20);

    // timestamp
    ctx.fillStyle = '#8f8';
    ctx.font = '20px monospace';
    ctx.fillText(ts, w / 2, h / 2 + 20);

    // elapsed
    ctx.fillStyle = '#888';
    ctx.font = '14px monospace';
    ctx.fillText(`stream: ${elapsed}s`, w / 2, h / 2 + 50);

    // "MOCK" badge
    ctx.fillStyle = 'rgba(255,100,0,0.7)';
    ctx.font = 'bold 12px monospace';
    ctx.textAlign = 'right';
    ctx.fillText('MOCK', w - 10, 20);

    // advance currentTime so the watchdog detects us as live
    this._currentTime = (Date.now() - this._startTime) / 1000;
    this.video.currentTime = this._currentTime;

    this._raf = requestAnimationFrame(() => this._draw());
  }
}
