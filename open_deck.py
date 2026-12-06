"""Start the local audio service at login or open its desktop interface."""
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parent
URL = "http://127.0.0.1:" + os.environ.get("SOUNDDECK_PORT", "8765") + "/"


def ready():
    try:
        with urllib.request.urlopen(URL+"manifest.webmanifest", timeout=.5) as reply:
            import json
            return json.load(reply).get("name") == "SoundDeck"
    except (OSError, ValueError):
        return False


if __name__ == "__main__":
    if "--serve" in sys.argv:
        if not ready():
            os.execv(sys.executable, [sys.executable,"-B",str(ROOT/"server.py")])
    else:
        if not ready():
            subprocess.Popen([sys.executable,"-B",str(ROOT/"server.py")],start_new_session=True,stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            for _ in range(60):
                if ready(): break
                time.sleep(.25)
            else:
                raise SystemExit("SoundDeck did not start. Check server.log in the SoundDeck application data directory.")
        webbrowser.open(URL)
