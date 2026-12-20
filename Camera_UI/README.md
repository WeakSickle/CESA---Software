# Camera App

A simple camera recorder for people with no coding experience. It can run **with a window**
(buttons) or **without a window** (records in the background, uses less power).

## Starting the app

| Where | How |
|---|---|
| Windows laptop | Double-click **`Start_Camera_App.bat`** (first time installs what it needs) |
| Raspberry Pi | `python3 camera_ui.py` then choose **1** (window) or **2** (no window) |
| Raspberry Pi, straight to no window | `python3 camera_ui.py --headless` (stop with **Ctrl+C**) |

The window needs a screen (desktop or VNC). Over SSH, or on a Pi without a desktop,
the app automatically records without a window.

## Choosing the camera

In the **Camera** box at the top of the window:

- `0` = laptop camera, `1`-`3` = USB camera
- or type just the **IP camera's address**, e.g. `192.168.1.192` — the app builds the full link from the
  IP Camera User / Password / RTSP Path in Settings (defaults: `admin`, `123456`, `/stream0`)
- or paste a full **IP camera link**, e.g. `rtsp://user:password@192.168.1.10:554/stream1`
- or a video file path (handy for testing without a camera)

## Buttons

- **Start Camera / Stop Camera** – live view on/off
- **Take Photo** – saves a `.png`
- **Start Recording / Stop Recording** – saves `.mp4` files. By default a **new file starts
  every 2 minutes**, named with the date and time, e.g. `cam_2026-11-24_10-15-30.mp4`.
  If power is lost, only the last few minutes are affected.
- **Settings** – see below. Settings are remembered (in `camera_settings.json`) and are also
  used by the no-window mode and the auto-start.
- **Change Folder / Open Folder** – where files are saved (default: `Pictures/CameraApp`)

## Settings

| Setting | Meaning | Recommended |
|---|---|---|
| Resolution | Picture size. Smaller = smaller files | 640x480 |
| Frame Rate | Pictures per second | 5 (enough for birds) |
| Video Format | How the video is compressed | H.264 |
| Quality | Medium is a good balance, Low = smallest files | Medium |
| Black & White | Slightly smaller files | Off |
| Date/Time on Video | Prints the date and time in the corner of the video | On |
| New File Every | Length of each video file | 2 minutes |
| File Name Prefix | Text at the start of each file name | e.g. the site name |
| IP Camera Direct Save | IP cameras only: saves the camera's own video without re-compressing it. Uses very little CPU (best for the Pi Zero), but resolution, frame rate and quality then come from the **camera's own settings** | On |

## Raspberry Pi OS Lite (no desktop) – recommended for the field

The Lite system has no desktop, so more of the Pi Zero's memory and CPU are left for recording.
Everything is done over SSH.

1. Flash **Raspberry Pi OS Lite (32-bit)** with Raspberry Pi Imager. In the Imager's
   settings, set the hostname, user name and password, Wi-Fi, and turn on SSH.
2. Log in with `ssh <user>@<hostname>.local`, then:

```bash
sudo apt-get update && sudo apt-get install -y git
git clone https://github.com/WeakSickle/CESA---Software.git
cd CESA---Software && git checkout segments-ip-camera && cd Camera_UI
bash setup_pi_lite.sh 192.168.1.192      # the camera's IP address (or rtsp:// link)
```

`setup_pi_lite.sh` installs the packages, saves the camera address, makes a 20-second test
recording and turns on auto-start. Then unplug and re-plug the Pi: it should start recording
by itself.

## Phone web page (no screen needed)

On a Pi without a desktop, the camera can be controlled from a phone's web browser:
see if it is recording and how much space is left, start/stop recording, take a quick
look through the camera, and download recent videos.

```bash
python3 camera_ui.py --web                 # try it now (Ctrl+C to stop)
bash install_autostart.sh --web            # or: start it every time the Pi turns on
```

Open `http://<hostname>.local:8080` on a phone or laptop on the same Wi-Fi.
Recording starts by itself when the page starts, so the Pi still records after a power cut.

In the field there is no Wi-Fi, so the Pi can make its own:

```bash
bash setup_hotspot.sh on NestCam <password>   # Pi makes the Wi-Fi "NestCam"
bash setup_hotspot.sh off                     # back to normal Wi-Fi
```

Then join the `NestCam` Wi-Fi on the phone and open **http://10.42.0.1:8080**
(SSH: `ssh <user>@10.42.0.1`).

## Raspberry Pi: record automatically when it turns on

```bash
bash install_autostart.sh            # turn auto-start on
systemctl status nest-camera         # is it running?
journalctl -u nest-camera -f         # live log (Ctrl+C to leave)
sudo systemctl stop nest-camera      # stop for now (do this before opening the window)
bash install_autostart.sh --remove   # turn auto-start off
```

Auto-start uses the camera and settings saved in `camera_settings.json`. On Lite, set the camera
with `setup_pi_lite.sh`; with a desktop you can also use the window version
(`python3 camera_ui.py --gui`, then Settings -> Save). If the camera drops out, recording
restarts by itself every few seconds.

Raspberry Pi packages needed (no pip):
```bash
sudo apt install python3-opencv ffmpeg                       # no-window recording (Lite)
sudo apt install python3-pil.imagetk python3-tk              # only for the window version
```

## Troubleshooting

- **"Camera not found"**: check the camera is plugged in / has power, close other apps using it
  (Zoom, Teams, Meet), try another camera number, or check the IP camera link and password.
- **Picture too blurry**: open Settings and choose a higher Quality or Resolution
  (with IP Camera Direct Save on, change the camera's own settings instead).
- **Window doesn't open on the Pi**: you are probably connected with SSH. Use VNC, or record
  without a window.

## Files

| File | What it is |
|---|---|
| `camera_ui.py` | The app (window + start-up choice) |
| `camera_core.py` | Recording logic (no window needed) |
| `camera_headless.py` | Recording without a window |
| `install_autostart.sh` | Auto-start on the Raspberry Pi |
| `setup_pi_lite.sh` | One-step setup on Raspberry Pi OS Lite (no desktop) |
| `camera_web.py` | Phone web page to control the camera (`camera_ui.py --web`) |
| `setup_hotspot.sh` | Makes the Pi create its own Wi-Fi for the phone |
| `compression_test.py` | Compares file sizes of different settings using any video |
| `camera_settings.json` | Saved settings (created automatically, not uploaded to GitHub) |

## Known limits

- With IP Camera Direct Save, file size depends on the camera's own settings. A camera
  sending 25 fps at full quality makes about **800 MB per hour**, so lower the frame rate
  and bit rate in the camera's own settings page.
- The Pi Zero has no battery-backed clock. Without internet, the time can be wrong after a
  power cut, so file names and the date/time on the video may be off until it is synced.
- The IP camera link (including its password) is saved in `camera_settings.json` on the device.
