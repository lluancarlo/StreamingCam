# StreamingCam

![StreamingCam](docs/screenshot.png)

Stream without showing your face. StreamingCam replaces your webcam with a picture, such as a horse,
a potato or anything else, that moves with your head. Your real eyes and mouth are cut out of the
webcam and pasted onto the picture, so it blinks and talks with you. Add accessories such as
sunglasses or a headset on top.

The result is sent to OBS as a virtual camera, on a green background ready for a chroma key.

## Download

Get `StreamingCam.exe` from the [Releases](../../releases) page. It is a single file; just run it.

You need **Windows 10/11**, a **webcam** and **[OBS Studio](https://obsproject.com/)**, which provides the virtual camera.

## Use it in OBS

1. Start StreamingCam.
2. In OBS, add a **Video Capture Device** source and pick **OBS Virtual Camera**.
   Don't press OBS's own "Start Virtual Camera" button.
3. Right-click the source → **Filters** → add **Chroma Key** to remove the green.

Sit straight, relax your face and press **Calibrate neutral pose** in the Camera tab.

Don't add your real webcam to OBS as well: a webcam can only be used by one app at a time.

## Run from source (development)

You need Python 3.12.

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

## Build the exe

```powershell
pip install pyinstaller==6.22.3
pyinstaller StreamingCam.spec --noconfirm --distpath publish --workpath build
```

This creates `publish\StreamingCam.exe`.

GitHub builds it automatically on every push to `main` or `master`. To publish a release, push a version tag:

```powershell
git tag v1.0.0
git push origin v1.0.0
```

## Add your own faces and accessories

- **Faces:** put a PNG with a transparent background in `faces/` and add it to `faces/faces.json`
  with the position of its eyes and mouth. Fine-tune them in the app's **Real face** tab and press
  **Save positions to faces.json**.
- **Accessories:** put a PNG with a transparent background in `accessories/`. It appears in the
  **Accessories** tab. Starting sizes and positions can be set in `accessories/accessories.json`.

## Project files

| File | What it does |
|---|---|
| `main.py` | Starts the app |
| `ui.py` | Settings window and preview |
| `engine.py` | Main loop: webcam → tracking → picture → virtual camera |
| `tracking.py` | Webcam and face tracking (MediaPipe) |
| `faces2d.py` | Face pictures and accessories |
| `overlay.py` | Cuts out your real eyes and mouth and pastes them on the picture |
| `config.py` | Settings, saved to `settings.json` |
| `StreamingCam.spec` | Build settings for the exe |
