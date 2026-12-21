import os
import subprocess
from datetime import datetime

RECORD_DIR = os.path.expanduser("~/recordings")
os.makedirs(RECORD_DIR, exist_ok=True)

RTSP_URL = "rtsp://127.0.0.1:8554/cam"
temp_file = os.path.join(RECORD_DIR, "recording_in_progress.mp4")

cmd = [
    "ffmpeg",
    "-rtsp_transport", "tcp",
    "-fflags", "+genpts",
    "-i", RTSP_URL,
    "-c:v", "copy",
    "-an",
    "-movflags", "+faststart",
    "-y",
    temp_file
]

start_ts = None
proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE, text=True, bufsize=1)

print("Connecting to stream... Press Ctrl+C to stop.")
try:
    for line in proc.stderr:
        if "frame=" in line:
            if start_ts is None:
                start_ts = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
                print(f"\nFirst incoming frame received at {start_ts}. Recording...")
            print(f"\r{line.strip()}", end="", flush=True)
except KeyboardInterrupt:
    print("\nFinalizing MP4 file...")
    try:
        proc.stdin.write("q\n")
        proc.stdin.flush()
    except Exception:
        pass
    proc.wait(timeout=10)

end_ts = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
if start_ts is None:
    start_ts = end_ts

if os.path.exists(temp_file) and os.path.getsize(temp_file) > 10000:
    final_file = os.path.join(RECORD_DIR, f"cam_{start_ts}_to_{end_ts}.mp4")
    os.rename(temp_file, final_file)
    print(f"Saved: {final_file} ({os.path.getsize(final_file) // 1024} KB)")
else:
    print("No playable video frames were captured.")
