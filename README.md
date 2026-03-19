# Eye Gaze Window Focus

Focus windows by looking at them. Uses your webcam to track where your eyes are pointing and automatically activates the window under your gaze.

Built for **GNOME on Wayland** (Fedora, Ubuntu, etc.).

## How it works

1. **MediaPipe Face Mesh** detects iris positions from your webcam in real-time
2. A **calibration step** maps iris movement to screen coordinates using an affine transform
3. Iris position is normalized relative to eye corners, so head movement doesn't break tracking
4. A **GNOME Shell extension** exposes window positions and activation over D-Bus (the only way on Wayland)
5. Gaze coordinates are smoothed and debounced to prevent flickering between windows

## Requirements

- GNOME Shell 45+ on Wayland
- Python 3.10+
- A webcam

## Setup

```bash
git clone git@github.com:danielhaas/eye.git
cd eye
./setup.sh
```

Then **log out and log back in** — required for the GNOME Shell extension to load on Wayland.

## Usage

```bash
python3 eye.py
```

On first run, you'll go through a 5-point calibration:

1. A green dot appears on screen
2. Look at it, press **Space** to start recording
3. Keep looking, press **Space** again to confirm
4. Repeat for all 5 points (corners + center)

After calibration, tracking starts. A small debug window shows your estimated gaze position.

### Options

| Flag | Default | Description |
|------|---------|-------------|
| `--recalibrate` | | Force new calibration |
| `--camera N` | `0` | Webcam device index |
| `--smooth F` | `0.3` | Smoothing factor (0–1, lower = smoother) |
| `--debounce F` | `0.6` | Seconds of sustained gaze before switching |

### Tips

- Sit at a consistent distance from the screen during calibration and use
- Recalibrate if you move your chair or adjust your monitor
- Lower the `--smooth` value if tracking feels jittery
- Increase `--debounce` if windows switch too eagerly

## Architecture

```
Webcam → MediaPipe Face Mesh (iris landmarks)
       → Normalize iris position relative to eye corners
       → Apply calibration affine transform → Screen coordinates
       → D-Bus → GNOME Shell Extension → Activate window
```

### Files

| File | Purpose |
|------|---------|
| `eye.py` | Main application — calibration, tracking, window activation |
| `extension/extension.js` | GNOME Shell extension — D-Bus service for window management |
| `extension/metadata.json` | Extension metadata |
| `setup.sh` | Installs dependencies and enables the extension |

### Why a GNOME Shell extension?

Wayland's security model prevents external processes from reading window positions or activating windows. The only way to do this on GNOME/Wayland is from inside GNOME Shell itself, via an extension that exposes a D-Bus interface.

## License

MIT
