"""Cut the real eyes and mouth out of the webcam and paste them onto the face picture.

The cut-out hugs the eye/mouth opening: its height follows how open it is, so a closed mouth
is a thin strip and an open mouth grows downward, always at the same scale.
"""
import cv2
import numpy as np

from faces2d import blend

# MediaPipe face mesh landmark ids in the raw (non-mirrored) webcam image:
# (image-left corner, image-right corner, top, bottom)
REGIONS = {
    "eye_person_right": (33, 133, 159, 145),
    "eye_person_left": (362, 263, 386, 374),
    "mouth": (61, 291, 0, 17),
}
# cut-out size: width = corner distance * w;  height = opening * h + corner distance * h_min
PAD = {"eye": (1.45, 1.5, 0.3), "mouth": (1.2, 1.25, 0.08)}
CANVAS_W = {"eye": 160, "mouth": 200}   # crop resolution (width in pixels)
# where each part goes on the face picture (keys in faces.json)
SLOTS = (("left_eye", "eye"), ("right_eye", "eye"), ("mouth", "mouth"))


def _mask(w, h, feather):
    """Soft-edged ellipse, 0..1."""
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.sqrt(((x + 0.5) / w * 2 - 1) ** 2 + ((y + 0.5) / h * 2 - 1) ** 2)
    a = np.clip((1 - d) / max(feather, 1e-3), 0, 1)
    return (a * a * (3 - 2 * a))[..., None]  # smoothstep


class FaceOverlay:
    def __init__(self):
        self._geo = {}  # smoothed crop size per region (reduces jitter)

    def _crop(self, frame, pts, region, kind):
        """Crop that hugs the opening, aligned with the eye/mouth corners.
        Returns (RGB crop, vertical offset, height); offset/height are in crop widths from the corner line."""
        a, b, top, bottom = (pts[i] for i in REGIONS[region])
        u = b - a
        dist = float(np.linalg.norm(u))
        if dist < 2:
            return None
        u /= dist
        v = np.array([-u[1], u[0]], np.float32)      # perpendicular, pointing down
        ref = (a + b) / 2                            # middle of the corner line
        t_top, t_bot = float((top - ref) @ v), float((bottom - ref) @ v)
        pw, ph, pmin = PAD[kind]
        geo = np.array([dist * pw, abs(t_bot - t_top) * ph + dist * pmin, (t_top + t_bot) / 2])
        if region in self._geo:
            geo = self._geo[region] * 0.4 + geo * 0.6
        self._geo[region] = geo
        cw, ch, off = geo

        w = CANVAS_W[kind]
        h = max(4, int(round(w * ch / cw)))
        tl = ref + v * off - u * cw / 2 - v * ch / 2
        m = cv2.getAffineTransform(np.float32([tl, tl + u * cw, tl + v * ch]), np.float32([[0, 0], [w, 0], [0, h]]))
        crop = cv2.warpAffine(frame, m, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        return cv2.cvtColor(crop, cv2.COLOR_BGR2RGB).astype(np.float32), off / cw, ch / cw

    def compose(self, img, frame, landmarks, face, m, s, alpha=1.0):
        """Paste the real eyes/mouth onto img (RGB uint8, in place); m = face picture -> screen matrix,
        alpha = opacity (used to fade out when the face is lost)."""
        # mirror: the person's left eye shows on the left of the screen
        regions = {"left_eye": "eye_person_left" if s.mirror else "eye_person_right",
                   "right_eye": "eye_person_right" if s.mirror else "eye_person_left",
                   "mouth": "mouth"}
        lin = m[:, :2]
        for slot, kind in SLOTS:
            spot = face.face.get(slot)
            if not spot or not (s.overlay_eyes if kind == "eye" else s.overlay_mouth):
                continue
            res = self._crop(frame, landmarks, regions[slot], kind)
            if res is None:
                continue
            crop, off, rel_h = res
            if s.mirror:
                crop = crop[:, ::-1]
            size, dy, feather, brightness = (
                (s.overlay_eye_size, s.overlay_eye_y, s.overlay_eye_feather, s.overlay_eye_brightness) if kind == "eye"
                else (s.overlay_mouth_size, s.overlay_mouth_y, s.overlay_mouth_feather, s.overlay_mouth_brightness))
            if brightness != 1.0:
                crop = np.clip(crop * brightness, 0, 255)

            # target on screen: the eye/mouth line from faces.json, width = paste width
            wd = spot["size"] * face.w * size
            # eye distance: left eye moves left, right eye moves right (relative to the paste width)
            dx = {"left_eye": -s.overlay_eye_spacing, "right_eye": s.overlay_eye_spacing}.get(slot, 0.0) * wd
            center = lin @ np.array([spot["x"] * face.w + dx, spot["y"] * face.h - dy * wd], np.float32) + m[:, 2]
            U, V = lin[:, 0] * wd, lin[:, 1] * wd     # screen vectors: one paste width right / down
            tl = center + V * off - U / 2 - V * rel_h / 2
            ch, cw = crop.shape[:2]
            to_screen = cv2.getAffineTransform(np.float32([[0, 0], [cw, 0], [0, ch]]),
                                               np.float32([tl, tl + U, tl + V * rel_h]))
            blend(img, np.concatenate([np.ascontiguousarray(crop), _mask(cw, ch, feather) * alpha], axis=2), to_screen)
