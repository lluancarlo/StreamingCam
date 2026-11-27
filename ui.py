"""Settings window with live preview."""
import tkinter as tk
from tkinter import colorchooser

import customtkinter as ctk
from PIL import Image

from config import Settings
from engine import Engine
from faces2d import (FACE_Z, NEW_ACCESSORY_Z, REAL_FACE_Z, accessory_defaults, accessory_images, load_faces,
                     new_accessory, save_faces)
from tracking import default_camera, list_cameras

PREVIEW_W = 640
DEFAULTS = Settings()   # values the reset buttons go back to
CHANGED = "#7cc8ff"     # light blue: value differs from the default
LABEL_COLOR = ctk.ThemeManager.theme["CTkLabel"]["text_color"]
SWITCH_COLOR = ctk.ThemeManager.theme["CTkSwitch"]["text_color"]


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("StreamingCam")
        self.geometry("1100x700")
        ctk.set_appearance_mode("dark")
        self.s = Settings.load()
        self.engine = Engine(self.s)
        self.output_window = None

        # left: previews
        left = ctk.CTkFrame(self)
        left.pack(side="left", fill="both", expand=True, padx=8, pady=8)
        self.preview = ctk.CTkLabel(left, text="")
        self.preview.pack(pady=(8, 4))
        self.webcam = ctk.CTkLabel(left, text="")
        self.webcam.pack(pady=4)
        self.status = ctk.CTkLabel(left, text="", anchor="w", justify="left")
        self.status.pack(fill="x", padx=8, pady=4)

        # right: settings tabs
        tabs = ctk.CTkTabview(self, width=400)
        tabs.pack(side="right", fill="y", padx=8, pady=8)
        self._build_camera(self._scroll(tabs, "Camera"))
        self._build_tracking(self._scroll(tabs, "Tracking"))
        self._build_face(self._scroll(tabs, "Face"))
        self._build_real_face(self._scroll(tabs, "Real face"))
        self._build_accessories(self._scroll(tabs, "Accessories"))
        self._build_output(self._scroll(tabs, "Output"))

        self.protocol("WM_DELETE_WINDOW", self._close)
        self.engine.start()
        self.after(33, self._tick)

    # ---------------------------------------------------------------- helpers
    @staticmethod
    def _scroll(tabs, name):
        tabs.add(name)
        f = ctk.CTkScrollableFrame(tabs.tab(name))
        f.pack(fill="both", expand=True)
        return f

    @staticmethod
    def _row(parent, pady=3):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", pady=pady)
        return row

    @staticmethod
    def _reset_button(row, command):
        """Small button on the right of a row that puts the setting back to its default.
        Disabled while the setting is already at its default."""
        btn = ctk.CTkButton(row, text="↺", width=26, height=22, fg_color="gray30", hover_color="gray40",
                            text_color_disabled="gray45", command=command)
        btn.pack(side="right", padx=(6, 0))
        return btn

    @staticmethod
    def _set_reset_state(btn, changed):
        btn.configure(state="normal" if changed else "disabled",
                      fg_color="gray30" if changed else "gray22")

    def _setting(self, attr, get, put, default):
        """A setting is either a Settings attribute name, or get/put functions + a default."""
        if attr is not None:
            return (lambda: getattr(self.s, attr)), (lambda v: setattr(self.s, attr, v)), getattr(DEFAULTS, attr)
        return get, put, default

    def _slider(self, parent, label, attr, lo, hi, on_change=None, get=None, put=None, default=None,
                steps=None, fmt="{:.2f}"):
        get, put, default = self._setting(attr, get, put, default)
        row = self._row(parent)
        top = ctk.CTkFrame(row, fg_color="transparent")
        top.pack(fill="x")

        def changed(v):
            v = float(v)
            put(v)
            refresh(v)
            if on_change:
                on_change()

        def set_value(v):
            sl.set(v)
            changed(v)

        def refresh(v):
            differs = abs(v - default) > 0.005
            value.configure(text=fmt.format(v), text_color=CHANGED if differs else LABEL_COLOR)
            self._set_reset_state(reset, differs)

        reset = self._reset_button(top, lambda: set_value(default))
        ctk.CTkLabel(top, text=f"{label}:", anchor="w").pack(side="left")
        value = ctk.CTkLabel(top, text="", anchor="w")
        value.pack(side="left", padx=(4, 0))
        sl = ctk.CTkSlider(row, from_=lo, to=hi, command=changed, number_of_steps=steps)
        sl.set(get())
        sl.pack(fill="x")
        refresh(float(get()))
        return set_value

    def _switch(self, parent, label, attr, on_change=None, get=None, put=None, default=None):
        get, put, default = self._setting(attr, get, put, default)
        var = tk.BooleanVar(value=get())

        def changed():
            put(var.get())
            refresh()
            if on_change:
                on_change()

        def reset():
            var.set(default)
            changed()

        def refresh():
            differs = var.get() != default
            sw.configure(text_color=CHANGED if differs else SWITCH_COLOR)
            self._set_reset_state(btn, differs)

        row = self._row(parent, pady=4)
        btn = self._reset_button(row, reset)
        sw = ctk.CTkSwitch(row, text=label, variable=var, command=changed)
        sw.pack(side="left")
        refresh()

    def _color(self, parent, label, attr, on_change=None):
        default = getattr(DEFAULTS, attr)

        def set_color(c):
            setattr(self.s, attr, c)
            refresh()
            if on_change:
                on_change()

        def pick():
            c = colorchooser.askcolor(getattr(self.s, attr), title=label)[1]
            if c:
                set_color(c)

        def refresh():
            c = getattr(self.s, attr)
            differs = c.lower() != default.lower()
            btn.configure(fg_color=c, border_width=2 if differs else 0, border_color=CHANGED)
            self._set_reset_state(reset, differs)

        row = self._row(parent)
        reset = self._reset_button(row, lambda: set_color(default))
        btn = ctk.CTkButton(row, text=label, command=pick, text_color="black")
        btn.pack(side="left", fill="x", expand=True)
        refresh()

    def _option(self, parent, values, current, command, default):
        """Dropdown with a reset button; command(value) is called on change."""
        var = tk.StringVar(value=current)
        theme = ctk.ThemeManager.theme["CTkOptionMenu"]

        def changed(v):
            refresh()
            command(v)

        def reset():
            var.set(default)
            changed(default)

        def refresh():
            differs = var.get() != default
            menu.configure(text_color=CHANGED if differs else theme["text_color"],
                           fg_color="gray25" if differs else theme["fg_color"],
                           button_color="gray30" if differs else theme["button_color"])
            self._set_reset_state(btn, differs)

        row = self._row(parent)
        btn = self._reset_button(row, reset)
        menu = ctk.CTkOptionMenu(row, values=values, command=changed, variable=var)
        menu.pack(side="left", fill="x", expand=True)
        refresh()

    @staticmethod
    def _note(parent, text):
        ctk.CTkLabel(parent, text=text, wraplength=340, justify="left", text_color="gray70").pack(
            anchor="w", pady=(8, 2))

    # ---------------------------------------------------------------- tabs
    def _build_camera(self, p):
        names = list_cameras() or ["No webcam found"]
        default = default_camera(names)
        current = self.s.camera_name if self.s.camera_name in names else default

        def pick(v):
            self.s.camera_name = v
            self.engine.reopen_camera()

        self._note(p, "Webcam")
        self._option(p, names, current, pick, default)

        def pick_res(v):
            self.s.camera_width, self.s.camera_height = map(int, v.split("x"))
            self.engine.reopen_camera()

        self._option(p, ["640x480", "1280x720", "1920x1080"], f"{self.s.camera_width}x{self.s.camera_height}",
                     pick_res, f"{DEFAULTS.camera_width}x{DEFAULTS.camera_height}")
        self._switch(p, "Mirror (face moves like a mirror)", "mirror")
        self._switch(p, "Show webcam preview", "show_webcam")
        self._note(p, "Look straight at the screen with a relaxed face, then press Calibrate.")
        ctk.CTkButton(p, text="Calibrate neutral pose", command=self.engine.calibrate).pack(fill="x", pady=4)

    def _build_tracking(self, p):
        self._slider(p, "Smoothing", "smoothing", 0, 1)
        self._slider(p, "Responsiveness", "responsiveness", 0, 1)
        self._slider(p, "Head rotation", "head_gain", 0, 2)
        self._slider(p, "Follow head position", "follow_position", 0, 1)
        self._switch(p, "Idle motion (breathing)", "idle_motion")

    def _build_face(self, p):
        try:
            names = [f["name"] for f in load_faces()]
        except Exception as e:
            names = []
            self._note(p, f"Could not read faces/faces.json: {e}")

        def pick(v):
            self.s.face_name = v
            self.engine.reload_face()
            self._fill_accessory_list()

        if names:
            current = self.s.face_name if self.s.face_name in names else names[0]
            self._note(p, "Face picture (add more in faces/faces.json)")
            default = DEFAULTS.face_name if DEFAULTS.face_name in names else names[0]
            self._option(p, names, current, pick, default)
        self._note(p, "Framing")
        self._slider(p, "Zoom", "zoom", 0.4, 2.5)
        self._slider(p, "Move left/right", "offset_x", -0.6, 0.6)
        self._slider(p, "Move up/down", "offset_y", -0.6, 0.6)

    def _build_real_face(self, p):
        self._note(p, "Your real eyes and mouth from the webcam, pasted on the picture.")
        self._switch(p, "Real eyes", "overlay_eyes")
        self.set_eye_size = self._slider(p, "Eye size", "overlay_eye_size", 0.3, 3)
        self.set_eye_y = self._slider(p, "Eye up/down", "overlay_eye_y", -1, 1)
        self.set_eye_spacing = self._slider(p, "Eye distance", "overlay_eye_spacing", -1, 1)
        self._slider(p, "Eye edge softness", "overlay_eye_feather", 0.05, 1)
        self._slider(p, "Eye brightness", "overlay_eye_brightness", 0.5, 3)
        self._switch(p, "Real mouth", "overlay_mouth")
        self.set_mouth_size = self._slider(p, "Mouth size", "overlay_mouth_size", 0.3, 3)
        self.set_mouth_y = self._slider(p, "Mouth up/down", "overlay_mouth_y", -1, 1)
        self._slider(p, "Mouth edge softness", "overlay_mouth_feather", 0.05, 1)
        self._slider(p, "Mouth brightness", "overlay_mouth_brightness", 0.5, 3)
        self._note(p, "Make the size, up/down and distance values above the new default for this face:")
        ctk.CTkButton(p, text="Save positions to faces.json", command=self._save_positions).pack(fill="x", pady=4)

    def _save_positions(self):
        s = self.s
        try:
            faces = load_faces()
            face = next((f for f in faces if f["name"] == s.face_name), faces[0])
            h_over_w = Image.open(face["_path"]).height / Image.open(face["_path"]).width
            for name, size, dy, dx in (("left_eye", s.overlay_eye_size, s.overlay_eye_y, -s.overlay_eye_spacing),
                                       ("right_eye", s.overlay_eye_size, s.overlay_eye_y, s.overlay_eye_spacing),
                                       ("mouth", s.overlay_mouth_size, s.overlay_mouth_y, 0.0)):
                f = face.get(name)
                if f:
                    f["size"] = round(f["size"] * size, 4)
                    f["x"] = round(f["x"] + dx * f["size"], 4)
                    f["y"] = round(f["y"] - dy * f["size"] / h_over_w, 4)
            save_faces(faces)
        except Exception as e:
            self.engine.status = f"Could not save faces.json: {e}"
            return
        for setter, v in ((self.set_eye_size, 1.0), (self.set_eye_y, 0.0), (self.set_eye_spacing, 0.0),
                          (self.set_mouth_size, 1.0), (self.set_mouth_y, 0.0)):
            setter(v)
        self.engine.reload_face()
        self.engine.status = f"Saved positions for '{face['name']}' to faces.json"

    def _build_accessories(self, p):
        self._note(p, f"Accessories for the current face. Z-index: the face picture is {FACE_Z} and your "
                      f"real eyes/mouth are {REAL_FACE_Z}. Below {FACE_Z} = behind the face, "
                      f"{FACE_Z}-{REAL_FACE_Z - 1} = on the face under your real eyes/mouth, "
                      f"{REAL_FACE_Z}+ = on top. Pictures come from the accessories folder.")
        images = accessory_images()
        row = self._row(p)
        if images:
            choice = tk.StringVar(value=images[0])
            ctk.CTkButton(row, text="Add accessory", width=120,
                          command=lambda: self._add_accessory(choice.get())).pack(side="right", padx=(6, 0))
            ctk.CTkOptionMenu(row, values=images, variable=choice).pack(side="left", fill="x", expand=True)
        else:
            self._note(row, "No PNG pictures in the accessories folder.")
        self.accessory_list = ctk.CTkFrame(p, fg_color="transparent")
        self.accessory_list.pack(fill="x")
        self._fill_accessory_list()

    def _current_face(self) -> dict:
        try:
            faces = load_faces()
        except Exception:
            return {"name": self.s.face_name}
        return next((f for f in faces if f["name"] == self.s.face_name), faces[0] if faces else {"name": ""})

    def _add_accessory(self, image):
        face = self._current_face()
        self.s.face_accessories.setdefault(face["name"], []).append(new_accessory(image, face))
        self._fill_accessory_list()

    def _remove_accessory(self, items, item):
        items.remove(item)
        self._fill_accessory_list()

    def _fill_accessory_list(self):
        """(Re)build the accessory cards for the current face."""
        if not hasattr(self, "accessory_list"):
            return
        for w in self.accessory_list.winfo_children():
            w.destroy()
        face = self._current_face()
        items = self.s.face_accessories.setdefault(face["name"], [])
        if not items:
            self._note(self.accessory_list, f"No accessories on '{face['name']}' yet.")
        for i, item in enumerate(items):
            d = accessory_defaults(item["image"], face)
            card = ctk.CTkFrame(self.accessory_list)
            card.pack(fill="x", pady=6)
            inner = ctk.CTkFrame(card, fg_color="transparent")
            inner.pack(fill="x", padx=8, pady=6)
            head = self._row(inner)
            ctk.CTkButton(head, text="Remove", width=70, height=24, fg_color="#8a2d2d", hover_color="#a33",
                          command=lambda it=item: self._remove_accessory(items, it)).pack(side="right")
            ctk.CTkLabel(head, text=f"{i + 1}. {item['image']}", font=ctk.CTkFont(weight="bold")).pack(side="left")

            def getter(key, it=item):
                return lambda: it[key]

            def putter(key, it=item):
                return lambda v: it.__setitem__(key, v)

            self._switch(inner, "Visible", None, get=getter("visible"), put=putter("visible"), default=True)
            self._slider(inner, "Size", None, 0.1, 4, get=getter("size"), put=putter("size"), default=d["size"])
            self._slider(inner, "Move left/right", None, -1, 1, get=getter("x"), put=putter("x"), default=d["x"])
            self._slider(inner, "Move up/down", None, -1, 1, get=lambda it=item: -it["y"],   # slider: up = positive
                         put=lambda v, it=item: it.__setitem__("y", -v), default=-d["y"])
            self._slider(inner, "Z-index", None, -10, 30, get=getter("z"), default=NEW_ACCESSORY_Z,
                         put=lambda v, it=item: it.__setitem__("z", int(round(v))), steps=40, fmt="{:.0f}")

    def _build_output(self, p):
        def pick_res(v):
            self.s.output_width, self.s.output_height = map(int, v.split("x"))
            self.engine.restart_virtual_camera()

        self._note(p, "Output resolution")
        self._option(p, ["1280x720", "1920x1080", "1080x1080", "720x1280"],
                     f"{self.s.output_width}x{self.s.output_height}", pick_res,
                     f"{DEFAULTS.output_width}x{DEFAULTS.output_height}")
        self._color(p, "Background colour (green = chroma key)", "background")
        self._switch(p, "Send to OBS Virtual Camera", "virtual_camera", self.engine.restart_virtual_camera)
        self._note(p, "In OBS: add a 'Video Capture Device' source and pick 'OBS Virtual Camera' "
                      "(don't press OBS's own 'Start Virtual Camera'). Add a Chroma Key filter to remove "
                      "the green.\nOr open the output window below and use 'Window Capture'.")
        ctk.CTkButton(p, text="Open output window", command=self._open_output).pack(fill="x", pady=3)
        ctk.CTkButton(p, text="Save settings", command=self._save).pack(fill="x", pady=(16, 3))

    # ---------------------------------------------------------------- runtime

    def _open_output(self):
        if self.output_window is not None and self.output_window.winfo_exists():
            self.output_window.lift()
            return
        self.output_window = ctk.CTkToplevel(self)
        self.output_window.title("StreamingCam Output")
        self.output_label = ctk.CTkLabel(self.output_window, text="")
        self.output_label.pack(fill="both", expand=True)

    def _tick(self):
        e = self.engine
        img = e.output_frame
        if img is not None:
            pil = Image.fromarray(img)
            h = int(PREVIEW_W * pil.height / pil.width)
            self.preview.configure(image=ctk.CTkImage(pil, size=(PREVIEW_W, h)))
            if self.output_window is not None and self.output_window.winfo_exists():
                self.output_label.configure(image=ctk.CTkImage(pil, size=pil.size))
        cam_frame = e.webcam_frame
        if self.s.show_webcam and cam_frame is not None:
            cam = Image.fromarray(cam_frame)
            self.webcam.configure(image=ctk.CTkImage(cam, size=cam.size))
        else:
            self.webcam.configure(image=None)
        face = "face tracked" if e.face_found else "NO FACE"
        self.status.configure(text=f"{e.fps:4.1f} fps  |  {face}\n{e.status}")
        self.after(33, self._tick)

    def _save(self):
        self.s.save()
        self.engine.status = "Settings saved"

    def _close(self):
        self.engine.stop()
        self.s.save()
        self.destroy()
