"""Background loop: webcam -> face tracking -> move 2D face -> paste real eyes/mouth -> virtual camera."""
import math
import threading
import time
import traceback

import cv2
import numpy as np

from config import hex_to_rgb
from faces2d import FACE_Z, REAL_FACE_Z, AccessoryImages, Face2D, load_faces
from overlay import FaceOverlay
from tracking import FaceTracker, OneEuro, open_camera

CAMERA_RETRY = 3.0   # seconds between attempts to reopen a busy/unplugged webcam
FACE_HOLD = 0.5      # seconds to keep the last real eyes/mouth when tracking drops
FACE_FADE = 0.3      # then fade them out over this long


class Engine:
    def __init__(self, settings):
        self.s = settings
        self.status = "Starting..."
        self.output_frame = None     # latest output (RGB)
        self.webcam_frame = None     # latest webcam frame (RGB, small)
        self.fps = 0.0
        self.face_found = False
        self._reload_face = True
        self._reopen_camera = True
        self._restart_vcam = True
        self._calibrate = False
        self._running = False
        self._filters = {}

    # ---- requests from the UI thread
    def reload_face(self):
        self._reload_face = True

    def reopen_camera(self):
        self._reopen_camera = True

    def restart_virtual_camera(self):
        self._restart_vcam = True

    def calibrate(self):
        self._calibrate = True

    def start(self):
        self._running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._running = False
        if hasattr(self, "_thread"):
            self._thread.join(timeout=3)

    # ---- main loop
    def _run(self):
        try:
            self._loop()
        except Exception as e:
            traceback.print_exc()
            self.status = f"Error: {e}"

    def _loop(self):
        tracker = FaceTracker()
        face_overlay = FaceOverlay()
        accessory_images = AccessoryImages()
        cap, vcam, face, frame = None, None, None, None
        last_face = None             # (frame, landmarks, time) of the last tracked face
        read_fails, next_retry = 0, 0.0
        last_t = time.monotonic()
        while self._running:
            s = self.s
            now = time.monotonic()
            if self._reopen_camera or (cap is None and now >= next_retry):
                self._reopen_camera = False
                if cap is not None:
                    cap.release()
                cap, read_fails = open_camera(s.camera_name, s.camera_width, s.camera_height), 0
                if cap.isOpened():
                    self.status = "Webcam ready"
                else:
                    cap.release()
                    cap, next_retry = None, now + CAMERA_RETRY
                    self.status = "Webcam busy or unplugged, retrying..."
            if self._reload_face:
                self._reload_face = False
                try:
                    faces = load_faces()
                    entry = next((f for f in faces if f["name"] == s.face_name), faces[0])
                    face = Face2D(entry)
                    self.status = f"Loaded face: {entry['name']}"
                except Exception as e:
                    traceback.print_exc()
                    self.status = f"Could not load face: {e}"
                    face = None
            if self._restart_vcam:
                self._restart_vcam = False
                if vcam is not None:
                    vcam.close()
                    vcam = None
                if s.virtual_camera:
                    try:
                        import pyvirtualcam
                        vcam = pyvirtualcam.Camera(s.output_width, s.output_height, s.output_fps)
                        self.status = f"Virtual camera on: {vcam.device}"
                    except Exception as e:
                        self.status = f"Virtual camera unavailable: {e}"

            result, ok = None, False
            if cap is not None:
                ok, new_frame = cap.read()
                if ok:
                    frame, read_fails = new_frame, 0
                    result = tracker.process(frame)
                    small = cv2.resize(frame, (320, int(320 * frame.shape[0] / frame.shape[1])))
                    if s.mirror:
                        small = cv2.flip(small, 1)
                    self.webcam_frame = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
                else:
                    read_fails += 1
                    if read_fails >= 30:  # about a second without frames: unplugged or taken by another app
                        cap.release()
                        cap, next_retry = None, now + CAMERA_RETRY
                        self.status = "Webcam busy or unplugged, retrying..."
            if not ok:
                self.webcam_frame = None
                time.sleep(0.03)

            # when tracking drops for a moment, keep the last real eyes/mouth, then fade them out
            now = time.monotonic()
            if result is not None:
                last_face = (frame, result["landmarks"], now)
            paste, paste_alpha = None, 0.0
            if last_face is not None:
                age = now - last_face[2]
                paste_alpha = 1.0 if age < FACE_HOLD else max(0.0, 1 - (age - FACE_HOLD) / FACE_FADE)
                if paste_alpha > 0:
                    paste = last_face
            dt = now - last_t
            last_t = now
            self.fps = 0.9 * self.fps + 0.1 * (1 / max(dt, 1e-3))
            self.face_found = result is not None

            pose = self._pose(result, dt)
            bg = hex_to_rgb(s.background)
            img = np.empty((s.output_height, s.output_width, 3), np.uint8)
            img[:] = np.array(bg) * 255
            if face is not None:
                m = face.transform(pose, s)
                # layers by z-index: accessories behind the face, face, accessories, real eyes/mouth, accessories
                items = [a for a in s.face_accessories.get(face.name, []) if a.get("visible", True)]
                items.sort(key=lambda a: a["z"])  # stable: equal z keeps list order
                layers = [(FACE_Z, lambda: face.draw(img, m))]
                if paste is not None:
                    layers.append((REAL_FACE_Z, lambda: face_overlay.compose(
                        img, paste[0], paste[1], face, m, s, paste_alpha)))
                layers += [(a["z"] + 0.5 if a["z"] >= FACE_Z else a["z"],   # same z as a fixed layer: draw above it
                            lambda a=a: accessory_images.draw(img, face, m, a)) for a in items]
                for _, draw in sorted(layers, key=lambda layer: layer[0]):
                    draw()
            self.output_frame = img
            if vcam is not None:
                if img.shape[1] != vcam.width or img.shape[0] != vcam.height:
                    self._restart_vcam = True
                else:
                    vcam.send(img)
        if cap is not None:
            cap.release()
        if vcam is not None:
            vcam.close()
        tracker.close()

    # ---- head tracking -> pose
    def _f(self, name, value, dt):
        """Smooth one value with a One Euro filter."""
        s = self.s
        f = self._filters.setdefault(name, OneEuro())
        return f(value, dt, 0.3 + (1 - s.smoothing) * 4.0, s.responsiveness * 1.5)

    def _pose(self, r, dt):
        """(yaw, pitch, roll) in radians and (x, y) head offset in cm, relative to the neutral pose."""
        s = self.s
        if r is not None:
            if self._calibrate or not s.calibrated:
                self._calibrate = False
                s.neutral_yaw, s.neutral_pitch, s.neutral_roll = r["yaw"], r["pitch"], r["roll"]
                s.neutral_x, s.neutral_y = r["x"], r["y"]
                s.calibrated = True
                self.status = "Calibrated neutral pose"
            sign = -1 if s.mirror else 1
            yaw = sign * (r["yaw"] - s.neutral_yaw)
            pitch = r["pitch"] - s.neutral_pitch
            roll = sign * (r["roll"] - s.neutral_roll)
            px = sign * (r["x"] - s.neutral_x)
            py = r["y"] - s.neutral_y
        else:  # no face: drift back to neutral
            yaw = pitch = roll = px = py = 0.0
        yaw = self._f("yaw", yaw, dt) * s.head_gain
        pitch = self._f("pitch", pitch, dt) * s.head_gain
        roll = self._f("roll", roll, dt) * s.head_gain
        px = self._f("px", px, dt)
        py = self._f("py", py, dt)
        if s.idle_motion:  # gentle breathing
            t = time.time()
            pitch += math.sin(t * 0.7) * math.radians(1.0)
            py += math.sin(t * 1.3) * 0.25
        return yaw, pitch, roll, px, py
