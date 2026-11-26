"""2D faces: a picture (faces/*.png) moved by head tracking, defined in faces/faces.json,
plus accessories (any PNG in accessories/) drawn in layers around it."""
import json
import math
import shutil

import cv2
import numpy as np

from config import APP_DIR, resolve_path, write_atomic

FACES_FILE = "faces/faces.json"   # a faces folder next to the app wins over the one built into the .exe
ACCESSORIES_DIR = "accessories"
ACCESSORIES_FILE = "accessories/accessories.json"

# z-index of the fixed layers: accessories below FACE_Z go behind the face picture,
# between FACE_Z and REAL_FACE_Z go under your real eyes/mouth, the rest on top
FACE_Z = 0
REAL_FACE_Z = 10
NEW_ACCESSORY_Z = 20


def load_faces() -> list[dict]:
    path = resolve_path(FACES_FILE)
    faces = json.loads(path.read_text(encoding="utf-8")).get("faces", [])
    for f in faces:
        f["_path"] = path.parent / f["image"]
    return faces


def save_faces(faces: list[dict]) -> None:
    """Always saves next to the app; the first save copies the built-in faces folder out of the .exe."""
    path = APP_DIR / FACES_FILE
    if not path.exists():
        shutil.copytree(resolve_path(FACES_FILE).parent, path.parent, dirs_exist_ok=True)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["faces"] = [{k: v for k, v in f.items() if not k.startswith("_")} for f in faces]
    write_atomic(path, json.dumps(data, indent=2))


def accessory_images() -> list[str]:
    """PNG file names in the accessories folder."""
    folder = resolve_path(ACCESSORIES_DIR)
    return sorted(p.name for p in folder.glob("*.png")) if folder.is_dir() else []


def accessory_defaults(image: str, face: dict) -> dict:
    """Starting size/x/y for an accessory: the face's own defaults, else accessories.json, else centred."""
    out = {"size": 1.0, "x": 0.0, "y": 0.0}
    try:
        catalog = json.loads(resolve_path(ACCESSORIES_FILE).read_text(encoding="utf-8"))
        out.update(catalog.get("defaults", {}).get(image, {}))
    except FileNotFoundError:
        pass
    out.update(face.get("accessory_defaults", {}).get(image, {}))
    return out


def new_accessory(image: str, face: dict) -> dict:
    """A new accessory item as stored in settings.json."""
    return {"image": image, "visible": True, "z": NEW_ACCESSORY_Z, **accessory_defaults(image, face)}


def _read_rgba(path):
    img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if img is None:
        raise FileNotFoundError(path)
    if img.shape[2] == 3:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2BGRA)
    return cv2.cvtColor(img, cv2.COLOR_BGRA2RGBA)


class Face2D:
    def __init__(self, face: dict):
        self.face = face
        self.name = face["name"]
        self.rgba = _read_rgba(face["_path"])
        self.h, self.w = self.rgba.shape[:2]

    def transform(self, pose, s):
        """2x3 matrix from face-picture pixels to screen pixels, moved by the head pose."""
        W, H = s.output_width, s.output_height
        yaw, pitch, roll, px, py = pose
        scale = H * 0.92 * s.zoom / self.h
        size = self.h * scale
        cx = W / 2 + s.offset_x * W + math.sin(yaw) * size * 0.3 + px * s.follow_position * H / 40
        cy = H / 2 + s.offset_y * H + math.sin(pitch) * size * 0.25 - py * s.follow_position * H / 40
        sx = scale * (0.75 + 0.25 * math.cos(yaw))     # slight squash when turning
        sy = scale * (0.85 + 0.15 * math.cos(pitch))
        c, sn = math.cos(-roll), math.sin(-roll)        # screen y points down
        m = np.array([[c * sx, -sn * sy, 0], [sn * sx, c * sy, 0]], np.float32)
        m[:, 2] = np.array([cx, cy]) - m[:, :2] @ np.array([self.w / 2, self.h / 2])
        return m

    def draw(self, out, m):
        blend(out, self.rgba, m)


class AccessoryImages:
    """Loads accessory pictures on first use and keeps them."""

    def __init__(self):
        self._cache = {}

    def get(self, image: str):
        if image not in self._cache:
            try:
                self._cache[image] = _read_rgba(resolve_path(ACCESSORIES_DIR) / image)
            except FileNotFoundError:
                self._cache[image] = None
        return self._cache[image]

    def draw(self, out, face: Face2D, m, item: dict):
        """Draw one accessory item; size/x/y are relative to the face picture (x/y from its centre)."""
        rgba = self.get(item["image"])
        if rgba is None:
            return
        h, w = rgba.shape[:2]
        k = item["size"] * face.w / w
        cx, cy = face.w * (0.5 + item["x"]), face.h * (0.5 + item["y"])
        a = np.array([[k, 0, cx - k * w / 2], [0, k, cy - k * h / 2]], np.float32)
        mm = np.empty((2, 3), np.float32)       # accessory pixels -> face pixels -> screen
        mm[:, :2] = m[:, :2] @ a[:, :2]
        mm[:, 2] = m[:, :2] @ a[:, 2] + m[:, 2]
        blend(out, rgba, mm)


def blend(dst, rgba, m):
    """Alpha-blend an RGBA image (uint8, or float with alpha 0..1) onto dst through a 2x3 affine,
    only inside its bounding box."""
    H, W = dst.shape[:2]
    h, w = rgba.shape[:2]
    corners = np.array([[0, 0, 1], [w, 0, 1], [0, h, 1], [w, h, 1]], np.float32) @ m.T
    x0, y0 = np.floor(corners.min(0)).astype(int)
    x1, y1 = np.ceil(corners.max(0)).astype(int)
    x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, W), min(y1, H)
    if x1 - x0 < 1 or y1 - y0 < 1:
        return
    mm = m.copy()
    mm[:, 2] -= (x0, y0)
    warped = cv2.warpAffine(rgba, mm, (x1 - x0, y1 - y0), flags=cv2.INTER_LINEAR,
                            borderMode=cv2.BORDER_CONSTANT, borderValue=0)
    a = warped[..., 3:4].astype(np.float32) / (255 if rgba.dtype == np.uint8 else 1)
    roi = dst[y0:y1, x0:x1].astype(np.float32)
    dst[y0:y1, x0:x1] = (roi * (1 - a) + warped[..., :3] * a).astype(np.uint8)
