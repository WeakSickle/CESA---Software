"""
Phone-friendly web page for the nest camera (for a Raspberry Pi with no screen).

Start it:   python3 camera_ui.py --web          (or: python3 camera_web.py)
Then open:  http://<the Pi's address>:8080     on a phone or laptop on the same Wi-Fi
            (with the Pi's own hotspot on: http://10.42.0.1:8080)

Recording starts by itself when the page server starts (so the Pi still records after a
power cut, even if nobody opens the page). From the page you can:
  - see if it is recording, for how long, and how much space is left
  - start / stop recording
  - take a quick look through the camera (one picture)
  - download recent videos to the phone

It only uses Python's built-in web server, so nothing extra needs installing.
"""

import argparse
import json
import os
import signal
import subprocess
import threading
import time
from collections import deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

import camera_headless
from camera_core import (camera_link, describe_source, find_ffmpeg, free_space, human_size,
                         is_network_camera, load_settings)

DEFAULT_PORT = 8080
SNAPSHOT_WIDTH = 480
SNAPSHOT_TIMEOUT = 25          # seconds; a Pi Zero needs a few seconds to decode one picture
RECENT_FILES = 12


# ----------------------------------------------------------------------------- recorder control
class Controller:
    """Runs the recorder in a background thread and keeps track of what it is doing."""

    def __init__(self, settings):
        self.settings = settings
        self._lock = threading.Lock()
        self._thread = None
        self._stop = None
        self.state = "stopped"          # stopped | starting | recording | waiting
        self.recording_since = None
        self.messages = deque(maxlen=20)
        camera_headless.add_log_listener(self._on_log)

    def _on_log(self, msg):
        self.messages.append(f"{datetime.now():%H:%M:%S}  {msg}")
        if msg.startswith("Recording"):
            self.state = "recording"
            self.recording_since = time.time()
        elif "Retrying" in msg or "Reconnecting" in msg or msg.startswith("Could not open") \
                or msg.startswith("No picture") or msg.startswith("ERROR"):
            self.state = "waiting"
            self.recording_since = None

    def is_running(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self):
        with self._lock:
            if self.is_running():
                return False
            self._stop = threading.Event()
            self.state = "starting"
            self._thread = threading.Thread(target=self._run, args=(self._stop,), daemon=True)
            self._thread.start()
            return True

    def _run(self, stop):
        try:
            camera_headless.record(self.settings, stop)
        except Exception as e:                       # never let the page die with the recorder
            camera_headless.log(f"ERROR: recorder crashed: {e}")
        finally:
            self.state = "stopped"
            self.recording_since = None

    def stop(self):
        with self._lock:
            if not self.is_running():
                return False
            self._stop.set()
            thread = self._thread
        thread.join(timeout=30)                       # the last file is finished properly
        camera_headless.log("Stopped from the web page.")
        return True


# ----------------------------------------------------------------------------- helpers
def list_videos(folder):
    try:
        names = [n for n in os.listdir(folder) if n.lower().endswith(".mp4")]
    except OSError:
        return []
    paths = [os.path.join(folder, n) for n in names]
    paths = [p for p in paths if os.path.isfile(p)]
    return sorted(paths, key=os.path.getmtime, reverse=True)


def storage_estimate(folder, videos, segment_minutes):
    """Hours of recording left, from the size of recent full-length files (rough guide)."""
    free = free_space(folder)
    seconds = float(segment_minutes) * 60
    recent = [p for p in videos[1:8]                  # skip the newest (may still be recording)
              if time.time() - os.path.getmtime(p) < 24 * 3600]
    if free is None or seconds <= 0 or not recent:
        return free, None
    sizes = sorted(os.path.getsize(p) for p in recent)
    typical = sizes[len(sizes) // 2]                  # median: ignores short files from stop/start
    if typical <= 0:
        return free, None
    return free, free / (typical / seconds) / 3600


def take_snapshot(link):
    """Return one JPEG picture from the camera, or raise RuntimeError."""
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        raise RuntimeError("ffmpeg is not installed.")
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error"]
    if link.lower().startswith("rtsp"):
        cmd += ["-rtsp_transport", "tcp"]
    # decode only a key frame: a complete picture (not a black/grey half-frame), and less CPU
    cmd += ["-skip_frame", "nokey"]
    cmd += ["-i", link, "-frames:v", "1", "-vf", f"scale={SNAPSHOT_WIDTH}:-2",
            "-q:v", "6", "-f", "image2pipe", "-vcodec", "mjpeg", "-"]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=SNAPSHOT_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise RuntimeError("The camera did not send a picture in time.")
    if r.returncode != 0 or not r.stdout:
        raise RuntimeError("Could not get a picture from the camera.")
    return r.stdout


# ----------------------------------------------------------------------------- web server
class Handler(BaseHTTPRequestHandler):
    controller = None                 # set in serve()
    snapshot_lock = threading.Lock()

    def log_message(self, *args):     # keep the service log clean
        pass

    # --- small helpers
    def _send(self, code, body, content_type="application/json", extra_headers=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, code=200):
        self._send(code, json.dumps(data))

    # --- routes
    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            self._send(200, PAGE, "text/html; charset=utf-8")
        elif path == "/api/status":
            self._json(self.status())
        elif path == "/api/snapshot.jpg":
            self.snapshot()
        elif path.startswith("/files/"):
            self.download(unquote(path[len("/files/"):]))
        else:
            self._send(404, "Not found", "text/plain")

    def do_POST(self):
        path = urlparse(self.path).path
        c = self.controller
        if path == "/api/start":
            c.start()
            self._json({"ok": True})
        elif path == "/api/stop":
            c.stop()
            self._json({"ok": True})
        else:
            self._send(404, "Not found", "text/plain")

    def status(self):
        c = self.controller
        s = c.settings
        folder = s["save_dir"]
        videos = list_videos(folder)
        free, hours_left = storage_estimate(folder, videos, s["segment_minutes"])
        recording = c.is_running()
        files = []
        for i, p in enumerate(videos[:RECENT_FILES]):
            files.append({
                "name": os.path.basename(p),
                "size": human_size(os.path.getsize(p)),
                "time": datetime.fromtimestamp(os.path.getmtime(p)).strftime("%d %b %H:%M"),
                "in_progress": recording and i == 0 and time.time() - os.path.getmtime(p) < 15,
            })
        seg = s["segment_minutes"]
        return {
            "state": c.state if recording else "stopped",
            "recording_seconds": int(time.time() - c.recording_since) if c.recording_since else 0,
            "camera": describe_source(s["camera"]),
            "mode": "Direct save (low CPU)"
                    if is_network_camera(s["camera"]) and s.get("stream_copy", True) else "Re-encode",
            "segment": f"New file every {seg:g} min" if seg > 0 else "One single file",
            "free_space": human_size(free) if free is not None else "unknown",
            "hours_left": round(hours_left, 1) if hours_left is not None else None,
            "video_count": len(videos),
            "files": files,
            "pi_time": int(time.time()),
            "messages": list(c.messages)[-6:],
        }

    def snapshot(self):
        link = camera_link(self.controller.settings["camera"], self.controller.settings)
        if not is_network_camera(link):
            self._send(400, "The quick look only works with an IP camera.", "text/plain")
            return
        if not self.snapshot_lock.acquire(blocking=False):
            self._send(429, "Already taking a picture, please wait.", "text/plain")
            return
        try:
            jpg = take_snapshot(link)
            self._send(200, jpg, "image/jpeg")
        except RuntimeError as e:
            self._send(502, str(e), "text/plain")
        finally:
            self.snapshot_lock.release()

    def download(self, name):
        folder = self.controller.settings["save_dir"]
        safe = os.path.basename(name)
        path = os.path.join(folder, safe)
        if safe != name or not safe.lower().endswith(".mp4") or not os.path.isfile(path):
            self._send(404, "File not found", "text/plain")
            return
        size = os.path.getsize(path)
        self.send_response(200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Content-Length", str(size))
        self.send_header("Content-Disposition", f'attachment; filename="{safe}"')
        self.end_headers()
        with open(path, "rb") as f:
            while True:
                chunk = f.read(64 * 1024)
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    break


def serve(settings, port=DEFAULT_PORT, record_on_start=True):
    controller = Controller(settings)
    Handler.controller = controller
    try:
        server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    except OSError as e:
        camera_headless.log(f"ERROR: could not start the web page on port {port}: {e}")
        raise SystemExit(1)
    server.daemon_threads = True

    def shut_down(*_):
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGINT, shut_down)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, shut_down)

    camera_headless.log("Camera App - web page")
    camera_headless.log(f"Camera: {describe_source(settings['camera'])}")
    camera_headless.log(f"Saving to: {settings['save_dir']}")
    camera_headless.log(f"Open http://<this Pi's address>:{port} on a phone or laptop "
                        f"(Pi hotspot: http://10.42.0.1:{port}). Ctrl+C to stop.")
    if record_on_start:
        controller.start()
    try:
        server.serve_forever(poll_interval=0.5)
    finally:
        controller.stop()
        server.server_close()
        camera_headless.log("Web page stopped.")


# ----------------------------------------------------------------------------- the page
PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Nest Camera</title>
<style>
  :root { --bg:#f4f5f2; --card:#fff; --ink:#1d2320; --muted:#68716c; --line:#dde1dc;
          --rec:#c62828; --ok:#2e7d32; --wait:#b26a00; --btn:#24312b; }
  * { box-sizing: border-box; }
  body { margin:0; font:16px/1.45 system-ui, -apple-system, "Segoe UI", sans-serif;
         background:var(--bg); color:var(--ink); }
  header { padding:16px 18px 8px; }
  h1 { font-size:20px; margin:0; }
  .sub { color:var(--muted); font-size:13px; }
  main { padding:0 12px 28px; max-width:560px; margin:0 auto; }
  .card { background:var(--card); border:1px solid var(--line); border-radius:14px;
          padding:16px; margin:12px 0; }
  .status { display:flex; align-items:center; gap:12px; }
  .dot { width:16px; height:16px; border-radius:50%; background:#9aa19c; flex:none; }
  .dot.recording { background:var(--rec); animation:pulse 1.4s infinite; }
  .dot.waiting, .dot.starting { background:var(--wait); }
  @keyframes pulse { 50% { opacity:.35; } }
  .big { font-size:22px; font-weight:650; }
  .row { display:flex; justify-content:space-between; padding:6px 0;
         border-top:1px solid var(--line); font-size:15px; }
  .row:first-of-type { border-top:none; }
  .row span:first-child { color:var(--muted); }
  .buttons { display:flex; gap:10px; margin-top:14px; }
  button { flex:1; font:inherit; font-weight:600; font-size:17px; padding:14px;
           border-radius:12px; border:none; color:#fff; background:var(--btn); }
  button.start { background:var(--ok); } button.stop { background:var(--rec); }
  button:disabled { opacity:.4; }
  button.light { background:#e7ebe7; color:var(--ink); width:100%; }
  #shot { width:100%; border-radius:10px; margin-top:12px; display:none; background:#000; }
  .hint { color:var(--muted); font-size:13px; margin-top:8px; }
  .warn { background:#fff4e0; border-color:#f0c77a; display:none; }
  ul { list-style:none; margin:0; padding:0; }
  li { display:flex; justify-content:space-between; align-items:center; padding:9px 0;
       border-top:1px solid var(--line); font-size:14px; gap:8px; }
  li:first-child { border-top:none; }
  li a { color:#1b5e9a; text-decoration:none; font-weight:600; }
  .small { color:var(--muted); font-size:12px; }
  pre { white-space:pre-wrap; font-size:12px; color:var(--muted); margin:0; }
  details summary { cursor:pointer; color:var(--muted); font-size:14px; }
</style>
</head>
<body>
<header>
  <h1>Nest Camera</h1>
  <div class="sub" id="camera">Connecting…</div>
</header>
<main>
  <div class="card">
    <div class="status">
      <div class="dot" id="dot"></div>
      <div>
        <div class="big" id="state">Connecting…</div>
        <div class="small" id="since"></div>
      </div>
    </div>
    <div class="buttons">
      <button class="start" id="startBtn" onclick="act('start')">Start</button>
      <button class="stop" id="stopBtn" onclick="act('stop')">Stop</button>
    </div>
  </div>

  <div class="card warn" id="clockWarn">
    The Pi's clock is <b id="clockDiff"></b> different from this phone, so the times in
    the file names may be wrong.
  </div>

  <div class="card">
    <div class="row"><span>Free space</span><b id="free">–</b></div>
    <div class="row"><span>Recording time left</span><b id="left">–</b></div>
    <div class="row"><span>Videos saved</span><b id="count">–</b></div>
    <div class="row"><span>Mode</span><span id="mode">–</span></div>
    <div class="row"><span>Files</span><span id="segment">–</span></div>
  </div>

  <div class="card">
    <button class="light" id="lookBtn" onclick="look()">Quick look through the camera</button>
    <img id="shot" alt="Camera picture">
    <div class="hint" id="lookHint">Takes one picture (a few seconds on the Pi).</div>
  </div>

  <div class="card">
    <b>Recent videos</b>
    <ul id="files"><li class="small">None yet.</li></ul>
  </div>

  <div class="card">
    <details><summary>Recorder log</summary><pre id="log"></pre></details>
  </div>
</main>
<script>
const $ = id => document.getElementById(id);
const LABEL = { recording:"Recording", waiting:"Waiting for camera…",
                starting:"Starting…", stopped:"Not recording" };
let busy = false;

function fmt(sec) {
  const h = Math.floor(sec/3600), m = Math.floor(sec%3600/60), s = sec%60;
  return (h ? h+"h " : "") + (h||m ? m+"m " : "") + s+"s";
}

async function refresh() {
  try {
    const r = await fetch("/api/status", {cache:"no-store"});
    const d = await r.json();
    $("camera").textContent = d.camera;
    $("dot").className = "dot " + d.state;
    $("state").textContent = LABEL[d.state] || d.state;
    $("since").textContent = d.state === "recording" ? "for " + fmt(d.recording_seconds) : "";
    if (!busy) {
      $("startBtn").disabled = d.state !== "stopped";
      $("stopBtn").disabled = d.state === "stopped";
    }
    $("free").textContent = d.free_space;
    $("left").textContent = d.hours_left == null ? "not known yet"
                            : "about " + d.hours_left + " h";
    $("count").textContent = d.video_count;
    $("mode").textContent = d.mode;
    $("segment").textContent = d.segment;
    const diff = Math.abs(Date.now()/1000 - d.pi_time);
    $("clockWarn").style.display = diff > 120 ? "block" : "none";
    $("clockDiff").textContent = diff > 3600 ? Math.round(diff/3600) + " h"
                                             : Math.round(diff/60) + " min";
    const ul = $("files");
    ul.innerHTML = "";
    if (!d.files.length) ul.innerHTML = '<li class="small">None yet.</li>';
    d.files.forEach(f => {
      const li = document.createElement("li");
      const left = document.createElement("div");
      left.innerHTML = "<div></div><div class='small'></div>";
      left.children[0].textContent = f.name;
      left.children[1].textContent = f.time + " · " + f.size;
      li.appendChild(left);
      if (f.in_progress) {
        const s = document.createElement("span"); s.className = "small";
        s.textContent = "recording…"; li.appendChild(s);
      } else {
        const a = document.createElement("a");
        a.href = "/files/" + encodeURIComponent(f.name); a.textContent = "Download";
        li.appendChild(a);
      }
      ul.appendChild(li);
    });
    $("log").textContent = d.messages.join("\n");
  } catch (e) {
    $("state").textContent = "Can't reach the Pi";
    $("dot").className = "dot";
  }
}

async function act(what) {
  busy = true;
  $("startBtn").disabled = $("stopBtn").disabled = true;
  $("state").textContent = what === "start" ? "Starting…" : "Stopping (finishing the file)…";
  try { await fetch("/api/" + what, {method:"POST"}); } catch (e) {}
  busy = false;
  refresh();
}

async function look() {
  $("lookBtn").disabled = true;
  $("lookHint").textContent = "Getting a picture…";
  try {
    const r = await fetch("/api/snapshot.jpg?t=" + Date.now(), {cache:"no-store"});
    if (!r.ok) throw new Error(await r.text());
    const url = URL.createObjectURL(await r.blob());
    $("shot").src = url; $("shot").style.display = "block";
    $("lookHint").textContent = "Picture taken at " + new Date().toLocaleTimeString() + ".";
  } catch (e) {
    $("lookHint").textContent = "No picture: " + e.message;
  }
  $("lookBtn").disabled = false;
}

refresh();
setInterval(() => { if (!document.hidden) refresh(); }, 3000);
</script>
</body>
</html>
"""


def main():
    p = argparse.ArgumentParser(description="Web page to control the nest camera.")
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    p.add_argument("--camera", help="camera IP address, rtsp:// link or video file")
    p.add_argument("--no-record", action="store_true", help="don't start recording automatically")
    args = p.parse_args()
    settings = load_settings()
    if args.camera:
        settings["camera"] = args.camera
    serve(settings, args.port, record_on_start=not args.no_record)


if __name__ == "__main__":
    main()
