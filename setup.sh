#!/bin/bash
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
EXT_UUID="eye-gaze@eye.local"
EXT_DIR="$HOME/.local/share/gnome-shell/extensions/$EXT_UUID"

echo "=== Eye Gaze Window Focus - Setup ==="
echo

# Install Python dependencies
echo "1. Installing Python dependencies..."
pip install --user mediapipe opencv-contrib-python numpy 2>/dev/null || \
pip install mediapipe opencv-contrib-python numpy
echo "   Done."
echo

# Symlink GNOME Shell extension
echo "2. Installing GNOME Shell extension..."
mkdir -p "$(dirname "$EXT_DIR")"
if [ -L "$EXT_DIR" ]; then
    rm "$EXT_DIR"
elif [ -d "$EXT_DIR" ]; then
    echo "   Warning: $EXT_DIR exists and is a directory, backing up..."
    mv "$EXT_DIR" "${EXT_DIR}.bak"
fi
ln -sf "$SCRIPT_DIR/extension" "$EXT_DIR"
echo "   Symlinked to $EXT_DIR"
echo

# Enable extension
echo "3. Enabling extension..."
gnome-extensions enable "$EXT_UUID" 2>/dev/null || true
echo "   Done."
echo

echo "=== Setup complete ==="
echo
echo "IMPORTANT: You must log out and log back in for the extension to load."
echo "           (Wayland does not support restarting GNOME Shell in-place)"
echo
echo "After logging back in, run:"
echo "   python3 $SCRIPT_DIR/eye.py"
echo
echo "Options:"
echo "   --recalibrate    Force new calibration"
echo "   --camera N       Use camera device N (default: 0)"
echo "   --smooth 0.3     Smoothing factor (0-1, lower=smoother)"
echo "   --debounce 0.6   Seconds before switching windows"
