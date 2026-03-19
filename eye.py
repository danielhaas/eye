#!/usr/bin/env python3
"""Eye-gaze window focus: track iris position via webcam, activate the window you look at."""

import json
import sys
import time
from pathlib import Path

import cv2
import dbus
import mediapipe as mp
import numpy as np

# MediaPipe iris landmark indices (available with refine_landmarks=True)
LEFT_IRIS_CENTER = 468
RIGHT_IRIS_CENTER = 473
# Eye corner landmarks for normalization
LEFT_EYE_INNER = 133
LEFT_EYE_OUTER = 33
RIGHT_EYE_INNER = 362
RIGHT_EYE_OUTER = 263

CALIBRATION_FILE = Path(__file__).parent / "calibration.json"


def get_dbus_service():
    """Connect to the GNOME Shell eye-gaze D-Bus service."""
    bus = dbus.SessionBus()
    try:
        proxy = bus.get_object("com.eye.WindowService", "/com/eye/WindowService")
        return dbus.Interface(proxy, "com.eye.WindowService")
    except dbus.exceptions.DBusException as e:
        print(f"Cannot connect to D-Bus service: {e}")
        print("Make sure the GNOME Shell extension is enabled and you've logged out/in.")
        sys.exit(1)


def get_screen_info(service):
    """Get monitor geometry from the extension."""
    monitors = json.loads(service.GetScreenSize())
    primary = next((m for m in monitors if m["primary"]), monitors[0])
    return primary, monitors


def get_iris_position(landmarks):
    """Extract normalized iris gaze position (0-1 range) relative to eye corners.

    This removes head movement from the equation — only eye gaze direction remains.
    Returns (gaze_x, gaze_y) averaged from both eyes.
    """
    def eye_gaze(iris_idx, inner_idx, outer_idx):
        iris = landmarks[iris_idx]
        inner = landmarks[inner_idx]
        outer = landmarks[outer_idx]
        # Horizontal: ratio of iris position between eye corners
        dx = outer.x - inner.x
        if abs(dx) < 1e-6:
            return None
        gx = (iris.x - inner.x) / dx
        # Vertical: use iris y relative to midpoint of corners
        mid_y = (inner.y + outer.y) / 2
        dy = abs(outer.x - inner.x)  # use eye width as scale for vertical
        gy = (iris.y - mid_y) / dy
        return gx, gy

    left = eye_gaze(LEFT_IRIS_CENTER, LEFT_EYE_INNER, LEFT_EYE_OUTER)
    right = eye_gaze(RIGHT_IRIS_CENTER, RIGHT_EYE_INNER, RIGHT_EYE_OUTER)

    if left and right:
        return ((left[0] + right[0]) / 2, (left[1] + right[1]) / 2)
    return left or right


def calibrate(cap, face_mesh, primary_monitor):
    """Run calibration: user looks at points on screen, we record iris positions."""
    mon_x = primary_monitor["x"]
    mon_y = primary_monitor["y"]
    mon_w = primary_monitor["width"]
    mon_h = primary_monitor["height"]

    margin = 80
    # 5-point calibration: corners + center
    cal_points = [
        (mon_x + margin, mon_y + margin),                          # top-left
        (mon_x + mon_w - margin, mon_y + margin),                  # top-right
        (mon_x + mon_w - margin, mon_y + mon_h - margin),          # bottom-right
        (mon_x + margin, mon_y + mon_h - margin),                  # bottom-left
        (mon_x + mon_w // 2, mon_y + mon_h // 2),                  # center
    ]

    # Create fullscreen calibration window
    cv2.namedWindow("Calibrate", cv2.WINDOW_NORMAL)
    cv2.setWindowProperty("Calibrate", cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)

    screen_points = []
    iris_points = []

    for i, (px, py) in enumerate(cal_points):
        # Draw target dot
        frame_display = np.zeros((mon_h, mon_w, 3), dtype=np.uint8)
        # Convert absolute screen coords to window-relative coords
        cx, cy = px - mon_x, py - mon_y
        cv2.circle(frame_display, (cx, cy), 20, (0, 255, 0), -1)
        cv2.circle(frame_display, (cx, cy), 5, (255, 255, 255), -1)
        cv2.putText(frame_display, f"Look at the dot ({i+1}/{len(cal_points)})",
                    (mon_w // 2 - 200, mon_h // 2),
                    cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)
        cv2.putText(frame_display, "Press SPACE when focused on it",
                    (mon_w // 2 - 250, mon_h // 2 + 40),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, (200, 200, 200), 1)
        cv2.imshow("Calibrate", frame_display)

        # Wait for user to press space, collecting iris samples
        samples = []
        collecting = False
        while True:
            key = cv2.waitKey(30) & 0xFF
            if key == ord(" "):
                if not collecting:
                    collecting = True
                    samples = []
                    continue
                else:
                    break
            if key == 27:  # ESC to abort
                cv2.destroyAllWindows()
                return None

            ret, frame = cap.read()
            if not ret:
                continue
            frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            results = face_mesh.process(frame_rgb)
            if results.multi_face_landmarks:
                pos = get_iris_position(results.multi_face_landmarks[0].landmark)
                if pos and collecting:
                    samples.append(pos)

        if len(samples) < 3:
            print(f"Warning: only {len(samples)} samples for point {i+1}, need at least 3")
            # Still proceed but accuracy may suffer

        if samples:
            avg_x = sum(s[0] for s in samples) / len(samples)
            avg_y = sum(s[1] for s in samples) / len(samples)
            iris_points.append([avg_x, avg_y])
            screen_points.append([px, py])

    cv2.destroyAllWindows()

    if len(iris_points) < 3:
        print("Not enough calibration points. Need at least 3.")
        return None

    # Compute affine transform using least squares
    iris_arr = np.array(iris_points, dtype=np.float64)
    screen_arr = np.array(screen_points, dtype=np.float64)

    # Add ones column for affine: [gx, gy, 1] @ M = [sx, sy]
    A = np.column_stack([iris_arr, np.ones(len(iris_arr))])
    # Solve for transform matrix using least squares
    M_x, _, _, _ = np.linalg.lstsq(A, screen_arr[:, 0], rcond=None)
    M_y, _, _, _ = np.linalg.lstsq(A, screen_arr[:, 1], rcond=None)

    transform = {"M_x": M_x.tolist(), "M_y": M_y.tolist()}

    # Save calibration
    CALIBRATION_FILE.write_text(json.dumps(transform, indent=2))
    print(f"Calibration saved to {CALIBRATION_FILE}")
    return transform


def load_calibration():
    """Load existing calibration if available."""
    if CALIBRATION_FILE.exists():
        data = json.loads(CALIBRATION_FILE.read_text())
        print("Loaded existing calibration.")
        return data
    return None


def iris_to_screen(gaze_x, gaze_y, transform):
    """Apply calibration transform to get screen coordinates."""
    vec = np.array([gaze_x, gaze_y, 1.0])
    sx = np.dot(vec, transform["M_x"])
    sy = np.dot(vec, transform["M_y"])
    return sx, sy


def find_window_at(windows, x, y):
    """Find the topmost window containing point (x, y)."""
    for win in windows:
        wx, wy = win["x"], win["y"]
        if wx <= x <= wx + win["width"] and wy <= y <= wy + win["height"]:
            return win
    return None


def run_tracking(cap, face_mesh, service, transform):
    """Main tracking loop."""
    print("\nTracking started. Press Ctrl+C to stop.")
    print("A small debug window shows gaze position. Press 'q' or ESC to quit.\n")

    # Smoothing state (exponential moving average)
    smooth_x, smooth_y = None, None
    alpha = 0.3  # smoothing factor (lower = smoother but more lag)

    # Debounce state
    candidate_window_id = None
    candidate_since = 0
    debounce_time = 0.6  # seconds before switching

    # Throttle window queries
    last_window_query = 0
    cached_windows = []
    window_query_interval = 0.5  # seconds

    # Get screen info for debug display
    primary, _ = get_screen_info(service)

    # Debug visualization
    debug_w, debug_h = 400, 250
    cv2.namedWindow("Eye Gaze", cv2.WINDOW_NORMAL)
    cv2.resizeWindow("Eye Gaze", debug_w, debug_h)

    current_focused_id = None

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                continue

            frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            results = face_mesh.process(frame_rgb)

            # Debug display
            debug_frame = np.zeros((debug_h, debug_w, 3), dtype=np.uint8)

            if results.multi_face_landmarks:
                pos = get_iris_position(results.multi_face_landmarks[0].landmark)
                if pos:
                    gx, gy = pos
                    sx, sy = iris_to_screen(gx, gy, transform)

                    # Smoothing
                    if smooth_x is None:
                        smooth_x, smooth_y = sx, sy
                    else:
                        smooth_x = alpha * sx + (1 - alpha) * smooth_x
                        smooth_y = alpha * sy + (1 - alpha) * smooth_y

                    # Debug: show gaze position
                    rel_x = int((smooth_x - primary["x"]) / primary["width"] * debug_w)
                    rel_y = int((smooth_y - primary["y"]) / primary["height"] * debug_h)
                    rel_x = max(0, min(debug_w - 1, rel_x))
                    rel_y = max(0, min(debug_h - 1, rel_y))
                    cv2.circle(debug_frame, (rel_x, rel_y), 8, (0, 255, 0), -1)
                    cv2.putText(debug_frame, f"({int(smooth_x)}, {int(smooth_y)})",
                                (10, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)

                    # Query windows periodically
                    now = time.time()
                    if now - last_window_query > window_query_interval:
                        try:
                            cached_windows = json.loads(service.GetWindows())
                            last_window_query = now
                            current_focused_id = next(
                                (w["id"] for w in cached_windows if w["focused"]), None)
                        except dbus.exceptions.DBusException:
                            pass

                    # Find window at gaze
                    target = find_window_at(cached_windows, smooth_x, smooth_y)

                    if target:
                        cv2.putText(debug_frame, f"-> {target['title'][:40]}",
                                    (10, 45), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (200, 200, 200), 1)

                        if target["id"] != current_focused_id:
                            if target["id"] != candidate_window_id:
                                candidate_window_id = target["id"]
                                candidate_since = now
                            elif now - candidate_since >= debounce_time:
                                try:
                                    service.ActivateWindow(dbus.UInt32(target["id"]))
                                    current_focused_id = target["id"]
                                    candidate_window_id = None
                                    print(f"Focused: {target['title']}")
                                except dbus.exceptions.DBusException as e:
                                    print(f"Activate failed: {e}")
                        else:
                            candidate_window_id = None
            else:
                cv2.putText(debug_frame, "No face detected",
                            (10, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 1)

            cv2.imshow("Eye Gaze", debug_frame)
            key = cv2.waitKey(33) & 0xFF  # ~30 FPS
            if key in (27, ord("q")):
                break

    except KeyboardInterrupt:
        pass
    finally:
        cv2.destroyAllWindows()
        print("Tracking stopped.")


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Eye-gaze window focus tracker")
    parser.add_argument("--recalibrate", action="store_true",
                        help="Force recalibration even if calibration file exists")
    parser.add_argument("--camera", type=int, default=0,
                        help="Camera device index (default: 0)")
    parser.add_argument("--smooth", type=float, default=0.3,
                        help="Smoothing factor 0-1 (lower=smoother, default: 0.3)")
    parser.add_argument("--debounce", type=float, default=0.6,
                        help="Seconds before switching windows (default: 0.6)")
    args = parser.parse_args()

    # Connect to GNOME Shell extension
    print("Connecting to GNOME Shell extension...")
    service = get_dbus_service()
    primary, monitors = get_screen_info(service)
    print(f"Primary monitor: {primary['width']}x{primary['height']} at ({primary['x']},{primary['y']})")

    # Open webcam
    print(f"Opening camera {args.camera}...")
    cap = cv2.VideoCapture(args.camera)
    if not cap.isOpened():
        print(f"Cannot open camera {args.camera}")
        sys.exit(1)

    # Initialize MediaPipe Face Mesh with iris tracking
    face_mesh = mp.solutions.face_mesh.FaceMesh(
        max_num_faces=1,
        refine_landmarks=True,
        min_detection_confidence=0.5,
        min_tracking_confidence=0.5,
    )

    # Calibration
    transform = None if args.recalibrate else load_calibration()
    if transform is None:
        print("\nStarting calibration...")
        print("Instructions:")
        print("  1. A green dot will appear on screen")
        print("  2. Look at the dot, then press SPACE to start recording")
        print("  3. Keep looking at the dot, press SPACE again to confirm")
        print("  4. Repeat for each point")
        print("  Press ESC to abort\n")
        transform = calibrate(cap, face_mesh, primary)
        if transform is None:
            print("Calibration failed.")
            cap.release()
            sys.exit(1)

    # Convert lists back to numpy arrays
    transform["M_x"] = np.array(transform["M_x"])
    transform["M_y"] = np.array(transform["M_y"])

    # Run tracking
    run_tracking(cap, face_mesh, service, transform)

    cap.release()


if __name__ == "__main__":
    main()
