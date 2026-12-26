"""SoundDeck's local HTTP server."""

import ctypes
from ctypes import wintypes
import ipaddress
import json
import logging
import os
import socket
import subprocess
import threading
import signal
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from logging.handlers import RotatingFileHandler
from pathlib import Path

import segno

import platform_audio as audio
from pairing import Pairings
import remote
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
STUDIO = None
MUSIC = None
AUDIO_LOCK = threading.RLock()
LAN = ()
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/remote.js": ("remote.js", "text/javascript; charset=utf-8"),
    "/remote.css": ("remote.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/studio.js": ("studio.js", "text/javascript; charset=utf-8"),
    "/studio.css": ("studio.css", "text/css; charset=utf-8"),
    "/music.js": ("music.js", "text/javascript; charset=utf-8"),
    "/music.css": ("music.css", "text/css; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/theme.js": ("theme.js", "text/javascript; charset=utf-8"),
    "/themes.css": ("themes.css", "text/css; charset=utf-8"),
    "/widget.html": ("widget.html", "text/html; charset=utf-8"),
    "/widgets.js": ("widgets.js", "text/javascript; charset=utf-8"),
    "/widgets.css": ("widgets.css", "text/css; charset=utf-8"),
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
                         "base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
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

    def same_origin(self):
        if self.headers.get("X-SoundDeck") != "1":
            return False
        origin = self.headers.get("Origin")
        if origin and origin != f"http://{self.headers.get('Host')}":
            return False
        return True

    def authorized(self):
        if not self.same_origin():
            return False
        if self.is_local:
            return True
        self.device = self.server.pairings.authenticate(
            self.headers.get("X-SoundDeck-Key", ""), self.client_address[0])
        return self.device is not None

    def device_list(self):
        pairs = self.server.pairings
        return self.json(200, {"devices": pairs.devices(), "activity": pairs.activity(), **pairs.pending()})

    def do_GET(self):
        if not self.allowed_host():
            return self.json(403, {"error": "SoundDeck is available on the PC and its private LAN."})
        if self.path in ASSETS:
            filename, content_type = ASSETS[self.path]
            return self.reply(200, (WEB / filename).read_bytes(), content_type)
        if self.path == "/api/access":
            if not self.authorized():
                return self.json(401, {"error": "Pair this browser again."})
            return self.json(200, {"desktop": self.is_local})
        if self.path == "/api/devices":
            if not self.is_local or not self.same_origin():
                return self.json(403, {"error": "Manage devices on the host computer."})
            return self.device_list()
        if self.path == "/api/remote":
            if not self.authorized():
                return self.json(401, {"error": "Pair this browser again."})
            try:
                return self.json(200, media.sessions())
            except (OSError, RuntimeError, ValueError):
                logging.warning("Cannot list media players", exc_info=True)
                return self.json(503, {"error": "Media players are temporarily unavailable."})
        if self.path in ("/api/studio", "/api/spectrum"):
            if not self.authorized():
                return self.json(401, {"error": "Pair this browser again."})
            return self.json(200, STUDIO.state() if self.path == "/api/studio" else STUDIO.spectrum())
        if self.path == "/api/state":
            if not self.authorized():
                return self.json(401, {"error": "Pair this browser again."})
            try:
                with AUDIO_LOCK, audio.audio_session() as enumerator:
                    state = audio.read_state(enumerator, STUDIO.output)
                return self.json(200, state)
            except OSError:
                logging.exception("Could not read audio")
                return self.json(503, {"error": "System audio is temporarily unavailable."})
        if self.path == "/api/media" or self.path.startswith("/api/artwork/"):
            if not self.authorized():
                return self.json(401, {"error": "Pair this browser again."})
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
        if self.path == "/api/devices" and not self.is_local:
            return self.json(403, {"error": "Manage devices on the host computer."})
        if not (self.same_origin() if self.path == "/api/pair" else self.authorized()):
            return self.json(401, {"error": "Pair this browser again."})
        if self.path not in ("/api/change", "/api/media", "/api/studio", "/api/music",
                             "/api/pair", "/api/devices", "/api/unpair", "/api/remote"):
            return self.json(404, {"error": "Page not found."})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 4096 or self.headers.get_content_type() != "application/json":
                raise ValueError("Invalid request.")
            payload = json.loads(self.rfile.read(size))
            if not isinstance(payload, dict):
                raise ValueError("Invalid request.")
            pairs = self.server.pairings
            if self.path == "/api/pair":
                if self.is_local:
                    raise ValueError("Open the link on your phone.")
                key = pairs.exchange(payload.get("code"), payload.get("name"), self.client_address[0])
                if not key:
                    return self.json(401, {"error": "This code is invalid, expired or already used."})
                return self.json(200, {"key": key})
            if self.path == "/api/unpair":
                if self.is_local:
                    raise ValueError("Use Phone access on this computer.")
                pairs.manage("revoke", self.device)
                return self.json(200, {"ok": True})
            if self.path == "/api/devices":
                action = payload.get("action")
                if action == "invite":
                    code = pairs.issue()
                    links = [f"http://{item.ip}:{PORT}/#pair={code}" for item in LAN]
                    images = [segno.make_qr(link, error="m").png_data_uri(scale=5) for link in links]
                    return self.json(200, {"code": code, "links": links, "images": images,
                                           "remaining": pairs.TTL})
                pairs.manage(action, payload.get("id"), payload.get("name"))
                return self.device_list()
            if self.path == "/api/remote":
                remote.validate(payload)
                media.control(payload)
                return self.json(200, {"ok": True})
            if self.path == "/api/music":
                action = payload.get("action")
                if action == "sources":
                    return self.json(200, MUSIC.overview())
                if action == "search":
                    return self.json(200, MUSIC.search(payload))
                if action == "play":
                    return self.json(200, MUSIC.submit(payload.get("id"), url=payload.get("url")))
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
            target = "music" if self.path == "/api/music" else "media" if self.path in ("/api/media", "/api/remote") else "audio"
            return self.json(503, {"error": f"The system could not apply the {target} change."})
        self.json(200, state)


class Server(ThreadingHTTPServer):
    def server_bind(self):
        global STUDIO, AUDIO_LOCK, MUSIC
        if sys.platform == "win32":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()
        self.pairings = Pairings(LOCAL_DATA)
        # WinRT uses Windows spawn. Load DSP libraries only in the serving process.
        if STUDIO is None:
            from studio import Studio
            STUDIO = Studio(LOCAL_DATA)
            AUDIO_LOCK = STUDIO.lock
        if MUSIC is None:
            from music import Music
            MUSIC = Music(LOCAL_DATA)

    def server_close(self):
        super().server_close()
        if hasattr(self, "pairings"):
            self.pairings.close()
            del self.pairings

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
