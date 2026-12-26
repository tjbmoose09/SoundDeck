"""MPRIS on Linux and the Music application on macOS."""
import subprocess
from collections import OrderedDict
import threading
import sys
import re
import time
import base64
import hashlib
from functools import lru_cache
from urllib.parse import parse_qs, urlsplit

_covers = OrderedDict()
_cover_lock = threading.Lock()
_art_hosts = {"i1.sndcdn.com", "i2.sndcdn.com", "i.ytimg.com", "img.youtube.com",
              "lh3.googleusercontent.com", "lh3.google.com", "i.scdn.co", "image-cdn-ak.spotifycdn.com"}


def cover_token(ref):
    try:
        uri = urlsplit(ref)
        allowed = (uri.scheme == "https" and uri.netloc in _art_hosts and len(ref) < 8192) or (
            ref.startswith(("data:image/png;base64,", "data:image/jpeg;base64,")) and len(ref) < 400000)
    except ValueError:
        allowed = False
    if not allowed:
        return None
    token = hashlib.sha256(ref.encode()).hexdigest()
    with _cover_lock:
        _covers[token] = ref
        _covers.move_to_end(token)
        if len(_covers) > 24:
            _covers.popitem(last=False)
    return token


@lru_cache(maxsize=3)
def read_cover(ref):
    if ref.startswith("data:"):
        try:
            data = base64.b64decode(ref.partition(",")[2], validate=True)
        except ValueError:
            return None
    else:
        import requests
        try:
            with requests.get(ref, stream=True, allow_redirects=False, timeout=(2, 3)) as response:
                if response.status_code != 200:
                    return None
                data = bytearray()
                for chunk in response.iter_content(32768):
                    data.extend(chunk)
                    if len(data) > 2*1024*1024:
                        return None
        except requests.RequestException:
            return None
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return bytes(data), "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return bytes(data), "image/jpeg"
    return None


def run(*args):
    try:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=2.5)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return ""
    return proc.stdout.strip() if proc.returncode == 0 else ""


def provider_players():
    """Match only players that report an identifiable music provider."""
    text = run("playerctl", "--all-players", "metadata", "--format",
               "{{playerInstance}}\t{{status}}\t{{xesam:url}}")
    players = []
    for line in text.splitlines():
        fields = line.split("\t")
        if len(fields) < 2 or not re.fullmatch(r"[A-Za-z0-9_.-]+", fields[0]):
            continue
        name, status = fields[:2]
        try:
            host = urlsplit(fields[2]).hostname if len(fields) > 2 else ""
        except ValueError:
            continue
        provider = {"music.youtube.com":"youtube", "soundcloud.com":"soundcloud", "www.soundcloud.com":"soundcloud"}.get(host)
        if host in ("www.youtube.com", "youtube.com", "m.youtube.com") and re.search(
                r"firefox|chrom(?:e|ium)|brave|msedge|microsoft.?edge|opera|vivaldi|plasma.browser.integration|librewolf|floorp", name, re.I):
            provider = "video"
        if not provider:
            provider = {"youtube-music":"youtube", "ytmdesktop":"youtube", "soundcloud":"soundcloud"}.get(name.split(".")[0].lower())
        if provider:
            players.append((provider, name, status))
    return sorted(players, key=lambda row: row[2] != "Playing")


def same_track(provider, target, current):
    try:
        wanted, actual = urlsplit(target), urlsplit(current)
        allowed = ("www.youtube.com", "youtube.com", "m.youtube.com") if provider == "video" else (wanted.hostname,"www."+wanted.hostname)
        if actual.scheme != "https" or actual.hostname not in allowed:
            return False
        if provider in ("youtube", "video"):
            return actual.path == wanted.path and parse_qs(actual.query).get("v") == parse_qs(wanted.query).get("v")
        return actual.path.rstrip("/") == wanted.path.rstrip("/")
    except (TypeError, ValueError):
        return False


def open_track(provider, url):
    """Return the MPRIS player and transport state only after it reports the requested URI."""
    for service, name, _ in provider_players():
        if provider != service:
            continue
        cmd = ["playerctl", "--player=" + name]
        try:
            subprocess.run([*cmd, "open", url], capture_output=True, timeout=2, check=True)
            until = time.monotonic() + 2.5
            while time.monotonic() < until:
                current = run(*cmd, "metadata", "xesam:url")
                if same_track(provider, url, current):
                    if run(*cmd, "status") != "Playing":
                        run(*cmd, "play")
                    return name, run(*cmd, "status") == "Playing"
                time.sleep(.15)
        except (OSError, subprocess.SubprocessError):
            continue
    return None


def state():
    art = None
    video = False
    if sys.platform == "darwin":
        text = run("osascript", "-l", "JavaScript", "-e", """
            const m=Application('Music'); if(m.running() && m.playerState()!=='stopped') {
                const t=m.currentTrack(); [m.playerState(), t.name(), t.artist()].join('\\t');
            }""")
        if not text:
            return {"session": None}
        fields = text.split("\t") + ["", ""]
        source, app = "Music", "Apple Music"
        status, title, artist = fields[:3]
    else:
        text = run("playerctl", "--all-players", "metadata", "--format",
                   "{{playerInstance}}\t{{status}}\t{{title}}\t{{artist}}\t{{xesam:url}}\t{{mpris:artUrl}}")
        rows = [line.split("\t") for line in text.splitlines() if "\t" in line]
        if not rows:
            return {"session": None}
        fields = next((r for r in rows if len(r)>1 and r[1]=="Playing"), rows[0]) + [""]*5
        source, status, title, artist = fields[:4]
        app = source.split(".")[0]
        art = cover_token(fields[5])
        video = bool(re.search(r"\.(mp4|mkv|webm|avi|mov)(?:[?#]|$)", fields[4], re.I))
    kind = "music" if artist or art else "media"
    if video:
        kind = "tv" if re.search(r"\bS\d{1,2}E\d{1,3}\b", title, re.I) else "video"
    return {"session": {"source": source, "app": app, "playing": status.lower()=="playing",
                        "kind": kind, "title": title, "artist": artist,
                        "status": status.capitalize(), "artwork": art,
                        "controls": {"playPause": True, "previous": True, "next": True}}}


def change(action, source):
    current = state().get("session")
    if not current or current["source"] != source:
        raise ValueError("The active player changed.")
    if sys.platform == "darwin":
        verb = {"playPause":"playpause","previous":"previous track","next":"next track"}[action]
        cmd = ["osascript", "-e", 'tell application "Music" to ' + verb]
    else:
        cmd = ["playerctl", "--player=" + source, {"playPause":"play-pause","previous":"previous","next":"next"}[action]]
    try:
        subprocess.run(cmd, capture_output=True, timeout=3, check=True)
    except (subprocess.SubprocessError, OSError) as error:
        raise ValueError("This player could not apply the requested transport control.") from error


def image(token):
    with _cover_lock:
        ref = _covers.get(token)
    return read_cover(ref) if ref else None


def sessions():
    if sys.platform == "darwin":
        item = state()["session"]
        return {"sessions": [item] if item else []}
    import mpris_remote
    return mpris_remote.run()


def control(payload):
    if sys.platform == "darwin":
        from remote import check_target
        check_target(payload, state()["session"])
        return change(payload["action"], payload["source"])
    import mpris_remote
    return mpris_remote.run(payload)
