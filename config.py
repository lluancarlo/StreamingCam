"""User settings, saved to settings.json next to the app."""
import json
import os
import sys
from dataclasses import dataclass, asdict, field, fields
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
# folder the user sees (next to the .exe when packaged) and folder with bundled files
APP_DIR = Path(sys.executable).parent if FROZEN else Path(__file__).resolve().parent
RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))
SETTINGS_FILE = APP_DIR / "settings.json"


@dataclass
class Settings:
    # Camera
    camera_name: str = ""           # empty = first real webcam
    camera_width: int = 1280
    camera_height: int = 720
    mirror: bool = True
    show_webcam: bool = True

    # Tracking feel
    smoothing: float = 0.5          # 0 = raw/jittery, 1 = very smooth/laggy
    responsiveness: float = 0.5     # how fast quick moves cut through smoothing
    head_gain: float = 1.0          # multiplier on head rotation
    follow_position: float = 0.3    # how much the face follows head movement left/right/up/down
    idle_motion: bool = True

    # Neutral pose (set by "Calibrate")
    neutral_yaw: float = 0.0
    neutral_pitch: float = 0.0
    neutral_roll: float = 0.0
    neutral_x: float = 0.0
    neutral_y: float = 0.0
    calibrated: bool = False

    # Face picture (from faces/faces.json)
    face_name: str = "Horse"
    zoom: float = 1.0
    offset_x: float = 0.0
    offset_y: float = 0.0

    # Real eyes / mouth pasted on the picture
    overlay_eyes: bool = True
    overlay_mouth: bool = True
    overlay_eye_size: float = 1.0
    overlay_mouth_size: float = 1.0
    overlay_eye_y: float = 0.0      # move up/down (relative to the eye size)
    overlay_mouth_y: float = 0.0
    overlay_eye_spacing: float = 0.0  # move the eyes apart (+) or together (-), relative to the eye size
    overlay_eye_feather: float = 0.35     # softness of the cut-out edge
    overlay_mouth_feather: float = 0.35
    overlay_eye_brightness: float = 1.0   # brighten the pasted part (dark rooms)
    overlay_mouth_brightness: float = 1.0

    # Accessories added to each face: face name -> list of
    # {"image", "visible", "size", "x", "y", "z"} (see faces2d.py for what the values mean)
    face_accessories: dict = field(default_factory=dict)

    # Output
    output_width: int = 1280
    output_height: int = 720
    output_fps: int = 30
    background: str = "#00ff00"
    virtual_camera: bool = True

    @classmethod
    def load(cls) -> "Settings":
        s = cls()
        if SETTINGS_FILE.exists():
            try:
                data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
                names = {f.name for f in fields(cls)}
                for k, v in data.items():
                    if k in names:
                        setattr(s, k, v)
            except (OSError, json.JSONDecodeError) as e:
                print(f"Could not read settings.json, using defaults: {e}")
        return s

    def save(self) -> None:
        write_atomic(SETTINGS_FILE, json.dumps(asdict(self), indent=2))


def write_atomic(path: Path, text: str) -> None:
    """Write to a temporary file, then swap it in: a crash mid-write can't corrupt the file."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def resolve_path(p: str) -> Path:
    """Relative paths are looked up next to the app, then in the bundled files."""
    path = Path(p)
    if path.is_absolute():
        return path
    return APP_DIR / path if (APP_DIR / path).exists() else RESOURCE_DIR / path


def hex_to_rgb(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
