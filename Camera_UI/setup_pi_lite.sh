#!/bin/bash
# One-step setup for a Raspberry Pi running Raspberry Pi OS Lite (no desktop).
#
# Installs what the camera app needs, saves the camera address, runs a short test
# recording and turns on auto-start, so the Pi records every time it is powered on.
#
#   Usage:   bash setup_pi_lite.sh <camera IP or rtsp:// link>
#   Example: bash setup_pi_lite.sh 192.168.1.192
#
# Run it from the Camera_UI folder (or anywhere: it finds its own folder).

set -e
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CAMERA="$1"

if [ -z "$CAMERA" ]; then
    echo "Please give the camera's IP address (or full rtsp:// link), e.g.:"
    echo "    bash setup_pi_lite.sh 192.168.1.192"
    exit 1
fi

step() { echo; echo "=== $1 ==="; }

step "1/5  Making downloads more reliable"
# The Pi Zero W often fails apt downloads over IPv6 / weak Wi-Fi: use IPv4 and retry.
sudo tee /etc/apt/apt.conf.d/99nest-camera > /dev/null <<'EOF'
Acquire::ForceIPv4 "true";
Acquire::Retries "5";
EOF
echo "Done."

step "2/5  Installing packages (this can take 10-20 minutes on a Pi Zero)"
sudo apt-get update
sudo apt-get install -y --no-install-recommends ffmpeg python3-opencv python3-numpy git
echo "Done."

step "3/5  Saving the camera address"
cd "$DIR"
python3 - "$CAMERA" <<'EOF'
import sys
from camera_core import load_settings, save_settings, describe_source
s = load_settings()
s["camera"] = sys.argv[1].strip()
s["stream_copy"] = True          # direct save: lowest CPU, best for the Pi Zero
err = save_settings(s)
if err:
    sys.exit("Could not save settings: " + err)
print("Camera set to:", describe_source(s["camera"]))
print("Videos will be saved in:", s["save_dir"])
EOF

step "4/5  Test recording (20 seconds)"
sudo systemctl stop nest-camera 2>/dev/null || true      # free the camera if auto-start is already on
if ping -c 2 -W 2 "$(echo "$CAMERA" | sed -E 's#^[a-z]+://([^@/]*@)?##; s#[:/].*$##')" > /dev/null 2>&1; then
    echo "Camera answers on the network."
else
    echo "WARNING: the camera does not answer ping. Check its cable/power and IP address."
fi
BEFORE=$(find ~ -name "*.mp4" 2>/dev/null | wc -l)
python3 camera_ui.py --headless --duration 20 || true
AFTER=$(find ~ -name "*.mp4" 2>/dev/null | wc -l)
if [ "$AFTER" -gt "$BEFORE" ]; then
    echo "Test OK: $((AFTER - BEFORE)) new video file(s) saved."
else
    echo "WARNING: no new video was saved. Check the camera IP / login before relying on auto-start."
    echo "         You can find the right link with:  python3 find_rtsp.py <camera IP>"
fi

step "5/5  Turning on auto-start"
bash "$DIR/install_autostart.sh"

echo
echo "All done. Unplug and re-plug the Pi to check that it starts recording by itself:"
echo "    systemctl status nest-camera      (should say: active (running))"
echo "    ls -lh ~/Pictures/CameraApp       (new files every 2 minutes)"
