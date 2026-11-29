"""Event dashboard: stdlib HTTP server + embedded single-page app.

Run:  python3 -m analysis.dashboard [--port 8091] [--db analysis/data/events.db]
"""

import argparse
import json
import mimetypes
import re
import sqlite3
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import HTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse, parse_qs

DEFAULT_PORT = 8091
DEFAULT_DB = "analysis/data/events.db"
SNAPSHOT_ROOT = Path("analysis/data/snapshots")

# ---------------------------------------------------------------------------
# HTML dashboard — single-page app inlined as a constant
# ---------------------------------------------------------------------------

DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Wyze Wall — Detection Events</title>
<style>
*,*::before,*::after{box-sizing:border-box;margin:0;padding:0}
:root{
  --bg:#0a0a0a;--surface:#1a1a2e;--surface2:#16213e;--border:#1e2a4a;
  --text:#e0e0e0;--text2:#8892a4;--accent:#0f3460;--blue:#4361ee;
  --orange:#f77f00;--green:#06d6a0;--yellow:#ffd166;--red:#ef476f;
  --mono:'SF Mono','Fira Code','Cascadia Code',Consolas,monospace;
  --sans:system-ui,-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;
}
html{font-size:14px}
body{background:var(--bg);color:var(--text);font-family:var(--sans);line-height:1.5;min-height:100vh}

/* ---- Header ---- */
header{background:var(--surface);border-bottom:1px solid var(--border);padding:.75rem 1.5rem;
  display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:.5rem;
  position:sticky;top:0;z-index:100}
header h1{font-family:var(--mono);font-size:1.1rem;letter-spacing:.04em;white-space:nowrap}
header h1 span{color:var(--blue)}
.stats-bar{display:flex;gap:1.25rem;font-size:.8rem;color:var(--text2)}
.stats-bar b{color:var(--text);font-family:var(--mono)}

/* ---- Filters ---- */
.filters{background:var(--surface2);border-bottom:1px solid var(--border);padding:.6rem 1.5rem;
  display:flex;gap:.6rem;flex-wrap:wrap;align-items:center}
.filters select,.filters input{background:#111;border:1px solid var(--border);color:var(--text);
  padding:.35rem .55rem;border-radius:4px;font-size:.8rem;font-family:var(--sans)}
.filters select:focus,.filters input:focus{outline:none;border-color:var(--blue)}
.filters input[type=date]{font-family:var(--mono)}

/* ---- Main grid ---- */
main{max-width:960px;margin:0 auto;padding:1.25rem 1rem}

/* ---- Cards ---- */
.card{background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:1rem;
  margin-bottom:.85rem;animation:fadeUp .3s ease;display:grid;gap:.7rem;
  grid-template-columns:1fr;position:relative}
@keyframes fadeUp{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:translateY(0)}}
.card-head{display:flex;align-items:center;gap:.6rem;flex-wrap:wrap}
.cam-badge{font-family:var(--mono);font-size:.72rem;padding:.15rem .5rem;border-radius:3px;
  color:#fff;font-weight:600;letter-spacing:.03em}
.type-badge{font-size:.68rem;padding:.12rem .45rem;border-radius:3px;font-weight:600;text-transform:uppercase;letter-spacing:.04em}
.type-motion{background:var(--blue);color:#fff}
.type-detection{background:var(--orange);color:#fff}
.ts{font-family:var(--mono);font-size:.72rem;color:var(--text2);margin-left:auto;white-space:nowrap}
.ts-rel{color:var(--text)}

/* motion bar */
.motion-row{display:flex;align-items:center;gap:.5rem;font-size:.75rem}
.motion-bar-bg{flex:1;max-width:200px;height:6px;background:#222;border-radius:3px;overflow:hidden}
.motion-bar{height:100%;border-radius:3px;transition:width .3s}
.motion-label{font-family:var(--mono);min-width:3.5em;text-align:right}

/* detections */
.det-list{display:flex;flex-direction:column;gap:.3rem}
.det-item{display:flex;align-items:center;gap:.5rem;font-size:.78rem}
.det-class{font-family:var(--mono);min-width:5.5em;text-transform:capitalize}
.conf-bar-bg{flex:1;max-width:140px;height:5px;background:#222;border-radius:3px;overflow:hidden}
.conf-bar{height:100%;border-radius:3px}
.conf-num{font-family:var(--mono);font-size:.7rem;color:var(--text2);min-width:3em}

.description{font-size:.82rem;color:var(--text2);line-height:1.5;border-left:2px solid var(--border);padding-left:.6rem}

/* snapshot thumbnail */
.snap-thumb{width:160px;height:100px;object-fit:cover;border-radius:4px;cursor:pointer;border:1px solid var(--border);transition:border-color .2s}
.snap-thumb:hover{border-color:var(--blue)}

/* card body layout: info + thumbnail side by side on wider screens */
.card-body{display:flex;gap:1rem}
.card-info{flex:1;display:flex;flex-direction:column;gap:.5rem}

/* ---- Load more ---- */
.load-more{display:block;width:100%;padding:.6rem;border:1px solid var(--border);background:var(--surface);
  color:var(--text);border-radius:6px;cursor:pointer;font-size:.82rem;text-align:center;margin-top:.5rem}
.load-more:hover{background:var(--surface2)}
.load-more:disabled{opacity:.4;cursor:default}

/* ---- Empty state ---- */
.empty{text-align:center;padding:4rem 1rem;color:var(--text2)}
.empty h2{font-size:1.1rem;margin-bottom:.4rem}

/* ---- Lightbox ---- */
.lightbox{position:fixed;inset:0;background:rgba(0,0,0,.88);z-index:200;display:none;
  align-items:center;justify-content:center;padding:1rem;cursor:pointer}
.lightbox.active{display:flex}
.lightbox-inner{display:flex;gap:1.5rem;max-width:95vw;max-height:92vh;align-items:flex-start;cursor:default}
.lightbox-img-wrap{position:relative;display:inline-block}
.lightbox img{max-width:70vw;max-height:90vh;border-radius:6px;object-fit:contain}
.lightbox canvas{position:absolute;top:0;left:0;width:100%;height:100%;pointer-events:none;border-radius:6px}
.lightbox-info{background:var(--surface);border-radius:6px;padding:1rem;min-width:220px;max-width:280px;
  max-height:90vh;overflow-y:auto;font-size:.82rem;display:flex;flex-direction:column;gap:.6rem;border:1px solid var(--border)}
.lightbox-info h3{font-family:var(--mono);font-size:.9rem}
.lightbox-close{position:absolute;top:.8rem;right:1.2rem;color:#fff;font-size:1.6rem;cursor:pointer;
  background:none;border:none;opacity:.6}
.lightbox-close:hover{opacity:1}

/* ---- Responsive ---- */
@media(max-width:600px){
  header{padding:.6rem .8rem}
  .filters{padding:.5rem .8rem}
  main{padding:.8rem .5rem}
  .card-body{flex-direction:column-reverse}
  .snap-thumb{width:100%;height:auto;max-height:200px}
  .lightbox-inner{flex-direction:column;align-items:center}
  .lightbox-info{min-width:unset;max-width:90vw}
}
</style>
</head>
<body>

<header>
  <h1><span>Wyze Wall</span> — Detection Events</h1>
  <div class="stats-bar">
    <span>Total: <b id="st-total">—</b></span>
    <span>Today: <b id="st-today">—</b></span>
    <span>Cameras: <b id="st-cams">—</b></span>
  </div>
</header>

<div class="filters">
  <select id="f-camera"><option value="">All cameras</option></select>
  <select id="f-type">
    <option value="">All types</option>
    <option value="motion">Motion</option>
    <option value="detection">Detection</option>
  </select>
  <input id="f-date" type="date">
  <input id="f-search" type="text" placeholder="Search classes…" style="min-width:140px">
</div>

<div id="timeline-section" style="max-width:960px;margin:1rem auto;padding:0 1rem">
  <div style="background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:.8rem 1rem">
    <div style="font-size:.8rem;color:var(--text2);margin-bottom:.5rem">Events — last 24 hours</div>
    <canvas id="timeline-chart" height="80" style="width:100%"></canvas>
  </div>
</div>

<main id="event-list"></main>

<div class="lightbox" id="lightbox">
  <button class="lightbox-close" id="lb-close">&times;</button>
  <div class="lightbox-inner">
    <div class="lightbox-img-wrap"><img id="lb-img" src="" alt="snapshot"><canvas id="lb-canvas"></canvas></div>
    <div class="lightbox-info" id="lb-info"></div>
  </div>
</div>

<script>
(function(){
"use strict";

const PAGE=30;
let offset=0, loading=false, noMore=false, currentFilters={};

/* ---- Color hash for camera names ---- */
const CAM_COLORS=["#e63946","#457b9d","#2a9d8f","#e9c46a","#f4a261","#264653","#6a4c93","#1982c4","#8ac926","#ff595e"];
const colorMap={};
function camColor(name){
  if(!colorMap[name]){
    let h=0; for(let i=0;i<name.length;i++) h=name.charCodeAt(i)+((h<<5)-h);
    colorMap[name]=CAM_COLORS[Math.abs(h)%CAM_COLORS.length];
  }
  return colorMap[name];
}

/* ---- Relative time ---- */
function relTime(iso){
  const d=new Date(iso), now=Date.now(), diff=now-d.getTime();
  if(diff<0) return "just now";
  const s=diff/1000;
  if(s<60) return Math.floor(s)+"s ago";
  const m=s/60; if(m<60) return Math.floor(m)+" min ago";
  const h=m/60; if(h<24) return Math.floor(h)+"h ago";
  const dy=h/24; if(dy<30) return Math.floor(dy)+"d ago";
  return d.toLocaleDateString();
}
function fmtTs(iso){
  const d=new Date(iso);
  return d.toLocaleString(undefined,{month:"short",day:"numeric",hour:"2-digit",minute:"2-digit",second:"2-digit"});
}

/* ---- Confidence color ---- */
function confColor(c){return c>=0.7?"var(--green)":c>=0.4?"var(--yellow)":"var(--red)"}
function motionColor(s){return s>=10?"var(--red)":s>=5?"var(--yellow)":"var(--green)"}

/* ---- Build a card ---- */
function makeCard(ev){
  const dets=ev.detections?JSON.parse(ev.detections):[];
  const card=document.createElement("div");
  card.className="card";

  /* head */
  let head=`<div class="card-head">
    <span class="cam-badge" style="background:${camColor(ev.camera)}">${ev.camera.replace(/_/g," ")}</span>
    <span class="type-badge type-${ev.type}">${ev.type}</span>
    <span class="ts"><span class="ts-rel">${relTime(ev.timestamp)}</span> · ${fmtTs(ev.timestamp)}</span>
  </div>`;

  /* body: info + optional thumbnail */
  let info="";

  /* motion score */
  if(ev.motion_score!=null){
    const pct=Math.min(ev.motion_score,100);
    info+=`<div class="motion-row">
      <span>Motion</span>
      <div class="motion-bar-bg"><div class="motion-bar" style="width:${pct}%;background:${motionColor(ev.motion_score)}"></div></div>
      <span class="motion-label">${ev.motion_score.toFixed(1)}%</span>
    </div>`;
  }

  /* detections */
  if(dets.length){
    info+=`<div class="det-list">${dets.map(d=>{
      const c=d.confidence!=null?d.confidence:0;
      return `<div class="det-item">
        <span class="det-class">${d.class||d.label||"?"}</span>
        <div class="conf-bar-bg"><div class="conf-bar" style="width:${(c*100).toFixed(0)}%;background:${confColor(c)}"></div></div>
        <span class="conf-num">${(c*100).toFixed(0)}%</span>
      </div>`;
    }).join("")}</div>`;
  }

  /* description */
  if(ev.description) info+=`<div class="description">${esc(ev.description)}</div>`;

  let thumb="";
  if(ev.snapshot_path){
    const src="/api/snapshots/"+encodeURIComponent(ev.snapshot_path);
    thumb=`<img class="snap-thumb" src="${src}" alt="snapshot" data-ev='${esc(JSON.stringify(ev))}' loading="lazy">`;
  }

  card.innerHTML=head+`<div class="card-body"><div class="card-info">${info}</div>${thumb}</div>`;

  /* lightbox click */
  const img=card.querySelector(".snap-thumb");
  if(img) img.addEventListener("click",()=>openLightbox(ev));

  return card;
}

function esc(s){return s.replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;")}

/* ---- Lightbox ---- */
const lb=document.getElementById("lightbox");
const lbImg=document.getElementById("lb-img");
const lbInfo=document.getElementById("lb-info");

const lbCanvas=document.getElementById("lb-canvas");

function drawBboxes(dets){
  const img=lbImg;
  const c=lbCanvas;
  if(!img.naturalWidth||!dets.length){c.width=0;c.height=0;return;}
  // Match canvas to displayed image size (CSS pixels)
  const r=img.getBoundingClientRect();
  const dpr=window.devicePixelRatio||1;
  c.width=r.width*dpr; c.height=r.height*dpr;
  c.style.width=r.width+"px"; c.style.height=r.height+"px";
  const ctx=c.getContext("2d");
  ctx.scale(dpr,dpr);
  // Scale factor: bbox coords are in original image pixel space
  const sx=r.width/img.naturalWidth, sy=r.height/img.naturalHeight;
  const COLORS=["#4361ee","#f77f00","#06d6a0","#ffd166","#ef476f","#e63946"];
  dets.forEach((d,i)=>{
    if(!d.bbox) return;
    const [x1,y1,x2,y2]=d.bbox;
    const bx=x1*sx, by=y1*sy, bw=(x2-x1)*sx, bh=(y2-y1)*sy;
    const col=COLORS[i%COLORS.length];
    ctx.strokeStyle=col; ctx.lineWidth=2; ctx.strokeRect(bx,by,bw,bh);
    // Label
    const label=`${d.class||"?"} ${((d.confidence||0)*100).toFixed(0)}%`;
    ctx.font="bold 12px system-ui"; const tw=ctx.measureText(label).width;
    ctx.fillStyle=col; ctx.fillRect(bx,by-18,tw+8,18);
    ctx.fillStyle="#fff"; ctx.fillText(label,bx+4,by-5);
  });
}

function openLightbox(ev){
  const dets=ev.detections?JSON.parse(ev.detections):[];
  lbImg.onload=()=>drawBboxes(dets);
  lbImg.src="/api/snapshots/"+encodeURIComponent(ev.snapshot_path);
  let html=`<h3>${ev.camera.replace(/_/g," ")}</h3>
    <div style="color:var(--text2);font-family:var(--mono);font-size:.72rem">${fmtTs(ev.timestamp)}</div>
    <div><span class="type-badge type-${ev.type}" style="display:inline-block">${ev.type}</span></div>`;
  if(ev.motion_score!=null) html+=`<div>Motion: <b style="font-family:var(--mono)">${ev.motion_score.toFixed(1)}%</b></div>`;
  if(dets.length){
    html+=`<div style="font-weight:600">Detections</div>`;
    dets.forEach(d=>{
      const c=d.confidence||0;
      html+=`<div class="det-item">
        <span class="det-class">${d.class||d.label||"?"}</span>
        <div class="conf-bar-bg"><div class="conf-bar" style="width:${(c*100).toFixed(0)}%;background:${confColor(c)}"></div></div>
        <span class="conf-num">${(c*100).toFixed(0)}%</span>
      </div>`;
    });
  }
  if(ev.description) html+=`<div class="description" style="margin-top:.4rem">${esc(ev.description)}</div>`;
  html+=`<button class="del-btn" data-id="${ev.id}" style="margin-top:.5rem;padding:.3rem .6rem;background:var(--red);color:#fff;border:none;border-radius:4px;cursor:pointer;font-size:.75rem">Delete event</button>`;
  lbInfo.innerHTML=html;
  lbInfo.querySelector(".del-btn").addEventListener("click",async function(){
    if(!confirm("Delete this event?")) return;
    try{
      const r=await fetch("/api/events/"+ev.id,{method:"DELETE"});
      if(r.ok){closeLightbox();loadEvents(false);loadStats();loadTimeline();}
    }catch(e){console.error("delete",e)}
  });
  lb.classList.add("active");
  // If image already cached, draw immediately
  if(lbImg.complete && lbImg.naturalWidth) drawBboxes(dets);
}
function closeLightbox(){lb.classList.remove("active")}
lb.addEventListener("click",e=>{if(e.target===lb) closeLightbox()});
document.getElementById("lb-close").addEventListener("click",closeLightbox);
document.addEventListener("keydown",e=>{if(e.key==="Escape") closeLightbox()});

/* ---- API calls ---- */
async function fetchJSON(url){
  const r=await fetch(url);
  if(!r.ok) throw new Error(r.status);
  return r.json();
}

async function loadStats(){
  try{
    const s=await fetchJSON("/api/events/stats");
    document.getElementById("st-total").textContent=s.total_events.toLocaleString();
    document.getElementById("st-today").textContent=(s.events_today||0).toLocaleString();
    document.getElementById("st-cams").textContent=s.cameras?s.cameras.length:0;
    /* populate camera filter */
    const sel=document.getElementById("f-camera");
    if(s.cameras){
      s.cameras.forEach(c=>{
        const o=document.createElement("option"); o.value=c.camera; o.textContent=c.camera.replace(/_/g," ")+" ("+c.count+")";
        sel.appendChild(o);
      });
    }
  }catch(e){console.error("stats",e)}
}

function buildQuery(){
  const p=new URLSearchParams();
  const cam=document.getElementById("f-camera").value;
  const type=document.getElementById("f-type").value;
  const date=document.getElementById("f-date").value;
  const search=document.getElementById("f-search").value.trim();
  if(cam) p.set("camera",cam);
  if(type) p.set("type",type);
  if(date) p.set("date",date);
  if(search) p.set("search",search);
  return p;
}

async function loadEvents(append){
  if(loading) return;
  loading=true;
  const list=document.getElementById("event-list");
  if(!append){offset=0;noMore=false;list.innerHTML="";}

  const p=buildQuery();
  p.set("limit",PAGE);
  p.set("offset",offset);

  try{
    const events=await fetchJSON("/api/events?"+p.toString());
    if(events.length<PAGE) noMore=true;

    if(events.length===0 && offset===0){
      list.innerHTML=`<div class="empty"><h2>No events found</h2><p>Waiting for the analysis pipeline to detect something…</p></div>`;
      removeLoadMore();
      loading=false;
      return;
    }

    events.forEach(ev=>list.appendChild(makeCard(ev)));
    offset+=events.length;

    removeLoadMore();
    if(!noMore){
      const btn=document.createElement("button");
      btn.className="load-more";btn.id="load-more-btn";
      btn.textContent="Load more";
      btn.addEventListener("click",()=>loadEvents(true));
      list.appendChild(btn);
    }
  }catch(e){
    console.error("load",e);
    if(!append) list.innerHTML=`<div class="empty"><h2>Error loading events</h2><p>${esc(e.message)}</p></div>`;
  }
  loading=false;
}

function removeLoadMore(){const b=document.getElementById("load-more-btn");if(b)b.remove();}

/* ---- Filter events ---- */
let debounce;
function onFilterChange(){clearTimeout(debounce);debounce=setTimeout(()=>loadEvents(false),200);}
["f-camera","f-type","f-date","f-search"].forEach(id=>
  document.getElementById(id).addEventListener(id==="f-search"?"input":"change",onFilterChange));

/* ---- Timeline chart ---- */
async function loadTimeline(){
  try{
    const data=await fetchJSON("/api/events/timeline");
    const canvas=document.getElementById("timeline-chart");
    if(!canvas||!data.length) return;
    const ctx=canvas.getContext("2d");
    const W=canvas.width=canvas.offsetWidth*2;
    const H=canvas.height=160;
    ctx.clearRect(0,0,W,H);

    // Build hour buckets for last 24h
    const now=new Date();
    const hours=[];
    for(let i=23;i>=0;i--){
      const d=new Date(now);d.setHours(d.getHours()-i,0,0,0);
      hours.push(d.toISOString().slice(0,13)+":00");
    }

    // Aggregate per hour
    const counts={};
    let maxCount=1;
    hours.forEach(h=>counts[h]=0);
    data.forEach(d=>{
      const h=d.hour;
      if(counts[h]!==undefined) counts[h]+=d.count;
    });
    Object.values(counts).forEach(c=>{if(c>maxCount) maxCount=c;});

    const barW=Math.floor((W-60)/24)-2;
    const baseY=H-25;
    const maxH=baseY-15;

    // Bars
    hours.forEach((h,i)=>{
      const c=counts[h]||0;
      const x=30+i*(barW+2);
      const bh=Math.max(c>0?2:0, (c/maxCount)*maxH);
      const det=data.filter(d=>d.hour===h).reduce((s,d)=>s+(d.detections||0),0);

      // Motion bar (blue)
      ctx.fillStyle=det>0?"#f77f00":"#4361ee";
      ctx.fillRect(x,baseY-bh,barW,bh);

      // Hour label every 3 hours
      if(i%3===0){
        ctx.fillStyle="#8892a4";
        ctx.font="18px system-ui";
        ctx.textAlign="center";
        ctx.fillText(h.slice(11,16),x+barW/2,H-4);
      }
    });

    // Y axis
    ctx.fillStyle="#8892a4";
    ctx.font="18px system-ui";
    ctx.textAlign="right";
    ctx.fillText(maxCount,25,20);
    ctx.fillText("0",25,baseY);

  }catch(e){console.error("timeline",e)}
}

/* ---- Auto-refresh ---- */
let autoRefresh=true;
function refresh(){
  if(!autoRefresh) return;
  loadStats();
  loadTimeline();
  // Only refresh event list if user hasn't scrolled/paged deep
  if(offset<=PAGE) loadEvents(false);
}
setInterval(refresh, 15000);

/* pause auto-refresh while lightbox is open */
const origOpen=openLightbox;
openLightbox=function(ev){autoRefresh=false; origOpen(ev)};
const origClose=closeLightbox;
closeLightbox=function(){origClose(); autoRefresh=true};

/* ---- Init ---- */
loadStats();
loadTimeline();
loadEvents(false);

})();
</script>
</body>
</html>"""


# ---------------------------------------------------------------------------
# Request handler
# ---------------------------------------------------------------------------

class DashboardHandler(BaseHTTPRequestHandler):
    db_path: str = DEFAULT_DB

    def log_message(self, fmt, *args):
        # Quieter than default — one-line log
        ts = datetime.now().strftime("%H:%M:%S")
        print(f"[{ts}] {args[0] if args else fmt}")

    # ---------- routing ----------

    def do_DELETE(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        if m := re.match(r"^/api/events/(\d+)$", path):
            self._delete_event(int(m.group(1)))
        else:
            self._send_error(HTTPStatus.NOT_FOUND, "Not found")

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        qs = parse_qs(parsed.query)

        if path == "/":
            self._serve_html()
        elif path == "/api/events/stats":
            self._serve_stats()
        elif path == "/api/events":
            self._serve_events(qs)
        elif m := re.match(r"^/api/events/(\d+)$", path):
            self._serve_event(int(m.group(1)))
        elif path.startswith("/api/snapshots/"):
            self._serve_snapshot(path)
        elif path == "/api/events/timeline":
            self._serve_timeline(qs)
        elif path == "/api/live":
            self._serve_live_status()
        else:
            self._send_error(HTTPStatus.NOT_FOUND, "Not found")

    # ---------- endpoints ----------

    def _serve_html(self):
        body = DASHBOARD_HTML.encode()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", len(body))
        self.end_headers()
        self.wfile.write(body)

    def _serve_stats(self):
        with self._db() as conn:
            conn.row_factory = sqlite3.Row
            total = conn.execute("SELECT COUNT(*) AS c FROM events").fetchone()["c"]

            today = datetime.now().strftime("%Y-%m-%d")
            today_count = conn.execute(
                "SELECT COUNT(*) AS c FROM events WHERE timestamp LIKE ?",
                (today + "%",),
            ).fetchone()["c"]

            cameras = [
                dict(r)
                for r in conn.execute(
                    "SELECT camera, COUNT(*) AS count FROM events GROUP BY camera ORDER BY count DESC"
                ).fetchall()
            ]

            date_range = conn.execute(
                "SELECT MIN(timestamp) AS earliest, MAX(timestamp) AS latest FROM events"
            ).fetchone()

        self._send_json({
            "total_events": total,
            "events_today": today_count,
            "cameras": cameras,
            "earliest": date_range["earliest"],
            "latest": date_range["latest"],
        })

    def _serve_events(self, qs: dict):
        camera = _first(qs, "camera")
        etype = _first(qs, "type")
        date = _first(qs, "date")
        search = _first(qs, "search")
        limit = min(int(_first(qs, "limit") or 30), 200)
        offset_val = int(_first(qs, "offset") or 0)

        clauses, params = [], []
        if camera:
            clauses.append("camera = ?")
            params.append(camera)
        if etype:
            clauses.append("type = ?")
            params.append(etype)
        if date:
            clauses.append("timestamp LIKE ?")
            params.append(date + "%")
        if search:
            clauses.append("detections LIKE ?")
            params.append(f"%{search}%")

        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        sql = f"SELECT * FROM events{where} ORDER BY timestamp DESC LIMIT ? OFFSET ?"
        params += [limit, offset_val]

        with self._db() as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(sql, params).fetchall()

        self._send_json([dict(r) for r in rows])

    def _serve_event(self, event_id: int):
        with self._db() as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone()
        if row is None:
            self._send_error(HTTPStatus.NOT_FOUND, "Event not found")
            return
        self._send_json(dict(row))

    def _delete_event(self, event_id: int):
        with self._db() as conn:
            # Optionally delete snapshot file
            row = conn.execute("SELECT snapshot_path FROM events WHERE id = ?", (event_id,)).fetchone()
            if row is None:
                self._send_error(HTTPStatus.NOT_FOUND, "Event not found")
                return
            snap = row[0]
            if snap:
                p = Path(snap)
                if p.is_file():
                    p.unlink(missing_ok=True)
            conn.execute("DELETE FROM events WHERE id = ?", (event_id,))
        self._send_json({"deleted": event_id})

    def _serve_timeline(self, qs: dict):
        """Events per hour per camera for the last 24 hours."""
        with self._db() as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("""
                SELECT camera,
                       strftime('%Y-%m-%d %H:00', timestamp) AS hour,
                       COUNT(*) AS count,
                       SUM(CASE WHEN type='detection' THEN 1 ELSE 0 END) AS detections,
                       AVG(motion_score) AS avg_motion
                FROM events
                WHERE timestamp >= datetime('now', '-24 hours')
                GROUP BY camera, hour
                ORDER BY hour
            """).fetchall()
        self._send_json([dict(r) for r in rows])

    def _serve_live_status(self):
        """Serve the live per-camera status file for wall page indicators."""
        status_path = Path("analysis/data/live_status.json")
        if status_path.exists():
            try:
                data = json.loads(status_path.read_text())
                self._send_json(data)
                return
            except Exception:
                pass
        self._send_json({})

    def _serve_snapshot(self, path: str):
        # Path is /api/snapshots/<snapshot_path>
        # snapshot_path in the DB is an absolute or relative filesystem path.
        # We accept either the raw path or just the portion under SNAPSHOT_ROOT.
        raw = path.removeprefix("/api/snapshots/")
        # URL-decode
        from urllib.parse import unquote
        raw = unquote(raw)

        # Try the path as-is first (the DB stores full relative paths like
        # "analysis/data/snapshots/front_door/2026-11-28/120000_000000.jpg")
        candidate = Path(raw)
        if not candidate.is_file():
            candidate = SNAPSHOT_ROOT / raw
        if not candidate.is_file():
            self._send_error(HTTPStatus.NOT_FOUND, "Snapshot not found")
            return

        # Basic path traversal guard
        try:
            candidate.resolve().relative_to(Path.cwd())
        except ValueError:
            self._send_error(HTTPStatus.FORBIDDEN, "Forbidden")
            return

        mime = mimetypes.guess_type(str(candidate))[0] or "application/octet-stream"
        data = candidate.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", len(data))
        self.send_header("Cache-Control", "public, max-age=86400")
        self.end_headers()
        self.wfile.write(data)

    # ---------- helpers ----------

    def _db(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def _send_json(self, obj):
        body = json.dumps(obj, default=str).encode()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", len(body))
        self.end_headers()
        self.wfile.write(body)

    def _send_error(self, status: HTTPStatus, msg: str):
        body = json.dumps({"error": msg}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", len(body))
        self.end_headers()
        self.wfile.write(body)


def _first(qs: dict, key: str) -> str | None:
    """Return first query-string value or None."""
    vals = qs.get(key)
    return vals[0] if vals else None


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Wyze Wall event dashboard")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"HTTP port (default {DEFAULT_PORT})")
    parser.add_argument("--db", default=DEFAULT_DB, help=f"SQLite DB path (default {DEFAULT_DB})")
    args = parser.parse_args()

    DashboardHandler.db_path = args.db

    # Ensure the DB exists (create tables if needed so the dashboard works even before the pipeline runs)
    db_path = Path(args.db)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(db_path)) as conn:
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

    server = HTTPServer(("0.0.0.0", args.port), DashboardHandler)
    print(f"Dashboard: http://localhost:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping.")
        server.server_close()


if __name__ == "__main__":
    main()
