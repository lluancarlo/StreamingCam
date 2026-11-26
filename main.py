"""StreamingCam: python main.py"""
import sys

from config import APP_DIR, FROZEN

if FROZEN:  # the .exe has no console: write output to a log file instead
    sys.stdout = sys.stderr = open(APP_DIR / "log.txt", "w", encoding="utf-8", buffering=1)

from ui import App  # noqa: E402

if __name__ == "__main__":
    App().mainloop()
