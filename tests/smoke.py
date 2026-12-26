"""Exercise the installed server on an isolated port with a fresh profile library."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request


def verify(app):
    subprocess.run([sys.executable, str(Path(__file__).with_name("remote_pairing.py")), str(app)],
                   check=True, timeout=45)
    with tempfile.TemporaryDirectory() as folder:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        env = {**os.environ, "SOUNDDECK_PORT": str(port), "SOUNDDECK_DATA_DIR": folder}
        env.pop("SOUNDDECK_LAUNCHER_PID", None)
        env.pop("SOUNDDECK_LAN", None)
        sentinel = None
        if sys.platform == "win32":
            # Test the same shutdown signal the Windows Task Scheduler launcher supplies.
            sentinel = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"], stdin=subprocess.PIPE)
            env["SOUNDDECK_LAUNCHER_PID"] = str(sentinel.pid)
        proc = subprocess.Popen([sys.executable, "-B", str(app/"server.py")], env=env)
        base = f"http://127.0.0.1:{port}"
        def api(resource, payload=None):
            request = urllib.request.Request(base+resource, headers={"X-SoundDeck":"1", "Content-Type":"application/json"},
                                             data=None if payload is None else json.dumps(payload).encode())
            with urllib.request.urlopen(request, timeout=12) as response:
                return json.load(response)
        try:
            for _ in range(180):
                if proc.poll() is not None:
                    raise RuntimeError("Server exited during startup.")
                try:
                    if api("/manifest.webmanifest")["name"] == "SoundDeck":
                        break
                except OSError:
                    time.sleep(.25)
            else:
                raise RuntimeError("SoundDeck did not listen.")
            try:
                urllib.request.urlopen(base+"/api/studio")
            except urllib.error.HTTPError as error:
                assert error.code == 401
            else:
                raise AssertionError("Protected endpoint accepted missing request header")
            assert api("/api/devices")["devices"] == []
            for asset in ["/remote.css", "/remote.js"]:
                with urllib.request.urlopen(base + asset, timeout=5) as response:
                    assert response.read() == (app / "web" / asset[1:]).read_bytes()
            state = api("/api/studio")
            gains = [0] * len(state["frequencies"])
            gains[4] = -3
            def command(action, **fields):
                nonlocal state
                state = api("/api/studio", {"action":action,"revision":state["revision"],**fields})
            command("curve", curve=gains)
            command("save", name="Reference")
            command("curve", curve=[0]*len(gains))
            command("recall", name="Reference")
            assert state["curve"] == gains
            assert "Reference" in json.loads((Path(folder)/"studio.json").read_text())["profiles"]
            assert len(api("/api/spectrum")["levels"]) == 88
            assert "session" in api("/api/media")
            assert api("/api/music", {"action":"search","query":"Reference", "provider":"index"})["rows"] == []
            try:
                devices = api("/api/state")
                assert all("devices" in devices[channel] for channel in ("input","output"))
            except urllib.error.HTTPError as e:
                # A Windows runner without the Windows Audio service has no endpoint enumerator.
                if e.code != 503 or sys.platform != "win32" or not os.getenv("GITHUB_ACTIONS"):
                    raise
                print("Windows runner has no audio service")
            print("Passed installed UI manifest, access control, profile round-trip, spectrum, devices and index.")
        finally:
            if sentinel:
                sentinel.stdin.close()
                sentinel.wait(timeout=10)
            else:
                proc.terminate()
            proc.wait(timeout=20)


if __name__ == "__main__":
    verify(Path(sys.argv[1]).resolve())
