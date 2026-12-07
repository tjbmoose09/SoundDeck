"""SoundDeck's local HTTP server."""

import hmac
import ctypes
from ctypes import wintypes
import ipaddress
import json
import logging
import os
import secrets
import socket
import subprocess
import threading
import webbrowser
import signal
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from logging.handlers import RotatingFileHandler
from pathlib import Path

import platform_audio as audio
if sys.platform == "win32":
    import media
else:
    import unix_media as media


PORT = int(os.environ.get("SOUNDDECK_PORT", "8765"))
WEB = Path(__file__).resolve().parent / "web"
if sys.platform == "win32":
    data_root = Path(os.environ["LOCALAPPDATA"]) / "SoundDeck"
elif sys.platform == "darwin":
    data_root = Path.home() / "Library/Application Support/SoundDeck"
else:
    data_root = Path(os.environ.get("XDG_DATA_HOME", Path.home()/".local/share")) / "sounddeck"
LOCAL_DATA = Path(os.environ.get("SOUNDDECK_DATA_DIR", data_root))
LOCAL_DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
KEY_FILE = LOCAL_DATA / "pairing-key.txt"
try:
    with os.fdopen(os.open(KEY_FILE, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w", encoding="ascii") as key_file:
        key_file.write(secrets.token_urlsafe(24))
except FileExistsError:
    pass
KEY = KEY_FILE.read_text(encoding="ascii").strip()
if len(KEY) != 32:
    raise RuntimeError("SoundDeck pairing key must be 32 characters.")

STUDIO = None
MUSIC = None
AUDIO_LOCK = threading.RLock()
LAN = ()
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/studio.js": ("studio.js", "text/javascript; charset=utf-8"),
    "/studio.css": ("studio.css", "text/css; charset=utf-8"),
    "/music.js": ("music.js", "text/javascript; charset=utf-8"),
    "/youtube.js": ("youtube.js", "text/javascript; charset=utf-8"),
    "/music.css": ("music.css", "text/css; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
    "/icon-192.png": ("icon-192.png", "image/png"),
    "/icon-512.png": ("icon-512.png", "image/png"),
}


def refresh_networks():
    global LAN
    if sys.platform != "win32":
        LAN = ()
        value = os.environ.get("SOUNDDECK_LAN", "")
        if value:
            interface = ipaddress.ip_interface(value)
            private = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
            if not isinstance(interface, ipaddress.IPv4Interface) or not any(interface.network.subnet_of(ipaddress.ip_network(n)) for n in private):
                raise ValueError("SOUNDDECK_LAN must identify a private IPv4 interface and its subnet.")
            try:
                with socket.socket() as probe:
                    probe.bind((str(interface.ip), 0))
                LAN = (interface,)
            except OSError:
                pass
        return
    try:
        command = (
            "Get-NetConnectionProfile | Where-Object NetworkCategory -eq Private | "
            "ForEach-Object { Get-NetIPAddress -AddressFamily IPv4 "
            "-InterfaceIndex $_.InterfaceIndex -AddressState Preferred } | "
            "Select-Object IPAddress,PrefixLength | ConvertTo-Json -Compress"
        )
        result = subprocess.run(
            [r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",
             "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True, text=True, check=True, timeout=12,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        entries = json.loads(result.stdout or "[]")
        if isinstance(entries, dict):
            entries = [entries]
        interfaces = (ipaddress.ip_interface(f"{row['IPAddress']}/{row['PrefixLength']}") for row in entries)
        LAN = tuple(item for item in interfaces if item.ip.is_private and
                    not item.ip.is_link_local and not item.ip.is_loopback and item.network.prefixlen < 31)
    except (ValueError, KeyError, OSError, subprocess.SubprocessError):
        LAN = ()
        logging.exception("Could not read private network interfaces")


def watch_networks():
    delay = threading.Event()
    while True:
        delay.wait(30)
        refresh_networks()


def watch_launcher():
    """Release the listener when Task Scheduler ends the hidden launcher."""
    pid = os.environ.get("SOUNDDECK_LAUNCHER_PID")
    if not pid:
        return
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    handle = kernel.OpenProcess(0x00100000, False, int(pid))  # SYNCHRONIZE
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())

    def exit_with_launcher():
        kernel.WaitForSingleObject(handle, 0xFFFFFFFF)
        try:
            if STUDIO:
                STUDIO.shutdown()
        finally:
            os._exit(0)

    threading.Thread(target=exit_with_launcher, daemon=True).start()


class Request(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(5)
        super().setup()

    def log_message(self, *_args):
        pass

    def reply(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' blob:; style-src 'self' 'unsafe-inline'; "
                         "frame-src https://www.youtube-nocookie.com; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def json(self, status, value):
        self.reply(status, json.dumps(value).encode(), "application/json; charset=utf-8")

    def allowed_host(self):
        host = self.headers.get("Host", "").lower()
        local = self.connection.getsockname()[0]
        peer = ipaddress.ip_address(self.client_address[0])
        self.is_local = peer.is_loopback and local == "127.0.0.1"
        if self.is_local:
            return host in {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
        return host == f"{local}:{PORT}" and any(
            str(interface.ip) == local and peer in interface.network for interface in LAN
        )

    def authorized(self):
        if self.headers.get("X-SoundDeck") != "1":
            return False
        origin = self.headers.get("Origin")
        if origin and origin != f"http://{self.headers.get('Host')}":
            return False
        key = self.headers.get("X-SoundDeck-Key", "").encode("utf-8")
        return self.is_local or hmac.compare_digest(key, KEY.encode("ascii"))

    def do_GET(self):
        if not self.allowed_host():
            return self.json(403, {"error": "SoundDeck is available on the PC and its private LAN."})
        if self.path in ASSETS:
            filename, content_type = ASSETS[self.path]
            return self.reply(200, (WEB / filename).read_bytes(), content_type)
        if self.path == "/api/access":
            if not self.authorized():
                return self.json(401, {"error": "Enter your pairing key."})
            links = [f"http://{item.ip}:{PORT}/#key={KEY}" for item in LAN] if self.is_local else []
            return self.json(200, {"desktop": self.is_local, "links": links, "key": KEY if self.is_local else None})
        if self.path in ("/api/studio", "/api/spectrum"):
            if not self.authorized():
                return self.json(401, {"error": "Enter your pairing key."})
            return self.json(200, STUDIO.state() if self.path == "/api/studio" else STUDIO.spectrum())
        if self.path == "/api/state":
            if not self.authorized():
                return self.json(401, {"error": "Enter your pairing key."})
            try:
                with AUDIO_LOCK, audio.audio_session() as enumerator:
                    state = audio.read_state(enumerator, STUDIO.output)
                if self.is_local and MUSIC.host_video:
                    state["hostVideoPending"] = True
                return self.json(200, state)
            except OSError:
                logging.exception("Could not read audio")
                return self.json(503, {"error": "System audio is temporarily unavailable."})
        if self.path == "/api/media" or self.path.startswith("/api/artwork/"):
            if not self.authorized():
                return self.json(401, {"error": "Enter your pairing key."})
            try:
                if self.path == "/api/media":
                    return self.json(200, media.state())
                cover = media.image(self.path.removeprefix("/api/artwork/"))
            except (OSError, RuntimeError):
                logging.warning("Could not read the Windows media session", exc_info=True)
                return self.json(503, {"error": "Media is temporarily unavailable."})
            if cover:
                return self.reply(200, *cover)
        return self.json(404, {"error": "Page not found."})

    def do_POST(self):
        if not self.allowed_host():
            return self.json(403, {"error": "SoundDeck is available on the PC and its private LAN."})
        if not self.authorized():
            return self.json(401, {"error": "Enter your pairing key."})
        if self.path not in ("/api/change", "/api/media", "/api/studio", "/api/music"):
            return self.json(404, {"error": "Page not found."})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 4096 or self.headers.get_content_type() != "application/json":
                raise ValueError("Invalid request.")
            payload = json.loads(self.rfile.read(size))
            if not isinstance(payload, dict):
                raise ValueError("Invalid request.")
            if self.path == "/api/music":
                action = payload.get("action")
                if action == "sources":
                    return self.json(200, MUSIC.overview())
                if action == "search":
                    return self.json(200, MUSIC.search(payload))
                if action in ("video", "send-video"):
                    video = MUSIC.resolve_video(payload)
                    if action == "send-video":
                        video = MUSIC.send_video(video, lambda: webbrowser.open_new_tab(f"http://127.0.0.1:{PORT}/#youtube"))
                    return self.json(200, video)
                if action == "host-video":
                    if not self.is_local:
                        return self.json(403, {"error": "Only the host can receive a video."})
                    return self.json(200, {"video": MUSIC.take_video()})
                if action == "play":
                    return self.json(200, MUSIC.submit(payload.get("id")))
                if action == "status":
                    return self.json(200, MUSIC.status())
                raise ValueError("Unknown music action.")
            if self.path == "/api/studio":
                return self.json(200, STUDIO.command(payload))
            if self.path == "/api/media":
                action, source = payload.get("action"), payload.get("source")
                if action not in ("playPause", "next", "previous") or not isinstance(source, str):
                    raise ValueError("Invalid media control.")
                media.change(action, source)
                return self.json(200, {"ok": True})
            channel, action, value = (payload.get(field) for field in ("channel", "action", "value"))
            valid_value = (
                (action == "volume" and type(value) is int and 0 <= value <= 100)
                or (action == "mute" and type(value) is bool)
                or (action == "device" and isinstance(value, str))
            )
            if channel not in ("output", "input") or not valid_value:
                raise ValueError("Invalid audio control or value.")
            with AUDIO_LOCK, audio.audio_session() as enumerator:
                if action == "device" and channel == "output" and STUDIO.route and value != STUDIO.output:
                    if value == STUDIO.route["bus"] or value not in {d["id"] for d in audio.devices(enumerator, 0)}:
                        raise ValueError("Choose a physical output or bypass Studio EQ first.")
                    STUDIO.bypass(enumerator)
                if not (action == "device" and channel == "output" and value == STUDIO.output):
                    audio.change(enumerator, channel, action, value, payload.get("expectedDevice"), STUDIO.output)
                state = audio.read_state(enumerator, STUDIO.output)
        except ValueError as error:
            return self.json(400, {"error": str(error)})
        except (TimeoutError, OSError, RuntimeError):
            logging.exception("Could not apply %s", self.path)
            target = "music" if self.path == "/api/music" else "media" if self.path == "/api/media" else "audio"
            return self.json(503, {"error": f"The system could not apply the {target} change."})
        self.json(200, state)


class Server(ThreadingHTTPServer):
    def server_bind(self):
        global STUDIO, AUDIO_LOCK, MUSIC
        if sys.platform == "win32":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()
        # WinRT uses Windows spawn. Load DSP libraries only in the serving process.
        if STUDIO is None:
            from studio import Studio
            STUDIO = Studio(LOCAL_DATA)
            AUDIO_LOCK = STUDIO.lock
        if MUSIC is None:
            from music import Music
            MUSIC = Music(LOCAL_DATA)

    allow_reuse_address = False
    request_queue_size = 32


if __name__ == "__main__":
    logging.basicConfig(
        handlers=[RotatingFileHandler(LOCAL_DATA / "server.log", maxBytes=262144, backupCount=1)],
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
    )
    try:
        if sys.platform == "win32":
            watch_launcher()
        bind = "0.0.0.0" if sys.platform == "win32" or os.environ.get("SOUNDDECK_LAN") else "127.0.0.1"
        with Server((bind, PORT), Request) as server:
            STUDIO.start()
            refresh_networks()
            threading.Thread(target=watch_networks, daemon=True).start()
            logging.info("SoundDeck listening on TCP %d", PORT)
            if sys.platform != "win32":
                def stop_server(*_):
                    threading.Thread(target=server.shutdown, daemon=True).start()
                signal.signal(signal.SIGTERM, stop_server)
            try:
                server.serve_forever()
            finally:
                STUDIO.shutdown()
    except Exception:
        logging.exception("SoundDeck could not run")
        raise
