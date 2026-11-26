"""Webcam capture + MediaPipe face tracking."""
import math
import time

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions, vision

from config import RESOURCE_DIR

MODEL_PATH = RESOURCE_DIR / "models" / "face_landmarker.task"   # MediaPipe Face Landmarker model


def list_cameras() -> list[str]:
    """Camera names in DirectShow order (index = position in list)."""
    try:
        from pygrabber.dshow_graph import FilterGraph
        return FilterGraph().get_input_devices()
    except Exception:
        return [f"Camera {i}" for i in range(4)]


def default_camera(names: list[str]) -> str:
    """First real webcam: skips virtual cameras such as the OBS one."""
    return next((n for n in names if "virtual" not in n.lower()), names[0] if names else "")


def open_camera(name: str, width: int, height: int) -> cv2.VideoCapture:
    """Open a webcam by name, so it still works when Windows renumbers the cameras."""
    names = list_cameras()
    if name not in names:
        name = default_camera(names)
    cap = cv2.VideoCapture(names.index(name) if name in names else 0, cv2.CAP_DSHOW)
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))  # needed for 720p+ at 30fps
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    cap.set(cv2.CAP_PROP_FPS, 30)
    return cap


class FaceTracker:
    def __init__(self):
        opts = vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(MODEL_PATH)),
            running_mode=vision.RunningMode.VIDEO,
            num_faces=1,
            output_facial_transformation_matrixes=True,
        )
        self._lm = vision.FaceLandmarker.create_from_options(opts)
        self._last_ts = 0

    def process(self, frame_bgr: np.ndarray) -> dict | None:
        """Returns {'landmarks': Nx2 pixels, 'yaw','pitch','roll' (rad), 'x','y' (cm)} or None."""
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        ts = max(int(time.monotonic() * 1000), self._last_ts + 1)
        self._last_ts = ts
        res = self._lm.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), ts)
        if not res.face_landmarks:
            return None
        m = np.asarray(res.facial_transformation_matrixes[0])
        r = m[:3, :3]
        h, w = frame_bgr.shape[:2]
        landmarks = np.array([(p.x * w, p.y * h) for p in res.face_landmarks[0]], np.float32)
        return {
            "landmarks": landmarks,
            "yaw": math.atan2(r[0, 2], r[2, 2]),
            "pitch": math.asin(max(-1.0, min(1.0, -r[1, 2]))),
            "roll": math.atan2(r[1, 0], r[1, 1]),
            "x": float(m[0, 3]),
            "y": float(m[1, 3]),
        }

    def close(self):
        self._lm.close()


class OneEuro:
    """One Euro filter: smooth when still, responsive when moving fast."""

    def __init__(self):
        self.x = None
        self.dx = 0.0

    @staticmethod
    def _alpha(cutoff, dt):
        tau = 1.0 / (2 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def __call__(self, x, dt, min_cutoff, beta):
        if self.x is None:
            self.x = x
            return x
        dt = max(dt, 1e-3)
        dx = (x - self.x) / dt
        a_d = self._alpha(1.0, dt)
        self.dx = a_d * dx + (1 - a_d) * self.dx
        a = self._alpha(min_cutoff + beta * abs(self.dx), dt)
        self.x = a * x + (1 - a) * self.x
        return self.x
