"""Read and control the current Windows system media session."""

import asyncio
import hashlib
import logging
import multiprocessing
from pathlib import Path
import re
import sys
import threading
import time

def load_windows_media():
    global Manager, Status, MediaPlaybackType, DataReader
    import winrt.windows.foundation
    import winrt.windows.foundation.collections
    from winrt.windows.media import MediaPlaybackType
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status
    from winrt.windows.storage.streams import DataReader

    from winrt.runtime import ApartmentType, init_apartment, uninit_apartment
    init_apartment(ApartmentType.MULTI_THREADED)
    return uninit_apartment

LOCK = threading.Lock()
ART_LIMIT = 2 * 1024 * 1024
artwork_token = None
artwork = None
artwork_track = None
artwork_deadline = 0
_connection = None
_process = None

TV_TITLE = re.compile(
    r"\bs\d{1,3}(?:[ ._-]*e\d{1,4})\b|\b(?:season|episode|ep\.?)\s*\d+\b"
    r"|\b\d{1,2}x\d{2,3}\b|\s[-–]\s\d{1,4}\s[-–]\s",
    re.IGNORECASE,
)
MOVIE_TITLE = re.compile(r"\b(?:movie|feature film|full film)\b|\((?:19|20)\d{2}\)$", re.IGNORECASE)
APP_NAMES = {
    "jellyfinmediaplayer": "Jellyfin",
    "firefox": "Firefox",
    "msedge": "Microsoft Edge",
    "chrome": "Chrome",
    "spotify": "Spotify",
    "vlc": "VLC",
    "hayase": "Hayase",
}


def source_name(source):
    normalized = source.casefold()
    for executable, name in APP_NAMES.items():
        if executable in normalized:
            return name
    return source.rsplit("\\", 1)[-1].removesuffix(".exe")


def classify(properties, playback_type, source):
    kind = properties.playback_type or playback_type
    unknown = kind in (None, MediaPlaybackType.UNKNOWN)
    if kind == MediaPlaybackType.MUSIC:
        return "music"
    if kind == MediaPlaybackType.VIDEO or unknown:
        description = " ".join((properties.title, properties.subtitle))
        if TV_TITLE.search(description):
            return "tv"
        if MOVIE_TITLE.search(description):
            return "movie"
    if kind == MediaPlaybackType.VIDEO:
        return "video"
    if unknown and (properties.album_title or "spotify" in source.casefold()):
        return "music"
    return "media"


async def current_session():
    manager = await Manager.request_async()
    return manager.get_current_session()


async def read_artwork(reference):
    if not reference:
        return None
    with await reference.open_read_async() as stream:
        if not 0 < stream.size <= ART_LIMIT:
            return None
        size = stream.size
        with DataReader(stream) as reader:
            if await reader.load_async(size) != size:
                return None
            data = bytes(reader.read_buffer(size))
    if data.startswith(b"\xff\xd8\xff"):
        return data, "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return data, "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return data, "image/webp"
    return None


async def snapshot():
    global artwork, artwork_track, artwork_token, artwork_deadline
    session = await current_session()
    if session is None:
        artwork_track = artwork_token = artwork = None
        return {"session": None}
    info = session.get_playback_info()
    if info is None or info.playback_status == Status.CLOSED:
        artwork_track = artwork_token = artwork = None
        return {"session": None}
    try:
        properties = await session.try_get_media_properties_async()
    except OSError as error:
        if (getattr(error, "winerror", 0) & 0xFFFFFFFF) != 0x80070015:
            raise
        return {"session": None}  # The player is opening or switching the item.
    source = session.source_app_user_model_id
    playing = info.playback_status == Status.PLAYING
    controls = info.controls
    media_kind = classify(properties, info.playback_type, source)
    track = (source, properties.title, properties.artist, properties.album_title, media_kind)
    if track != artwork_track or time.monotonic() >= artwork_deadline:
        artwork = None
        if media_kind == "music":
            try:
                artwork = await asyncio.wait_for(read_artwork(properties.thumbnail), timeout=1.25)
            except (TimeoutError, OSError, RuntimeError):
                logging.debug("Could not read album artwork", exc_info=True)
        artwork_token = hashlib.blake2s(artwork[0]).hexdigest() if artwork else None
        artwork_track = track
        artwork_deadline = time.monotonic() + (2 if media_kind == "music" and artwork is None else 15)
    return {"session": {
        "source": source,
        "app": source_name(source),
        "title": properties.title or "Untitled media",
        "artist": properties.artist,
        "subtitle": properties.subtitle,
        "album": properties.album_title,
        "kind": media_kind,
        "playing": playing,
        "status": info.playback_status.name.capitalize(),
        "artwork": artwork_token,
        "controls": {
            "playPause": controls.is_play_pause_toggle_enabled or (
                controls.is_pause_enabled if playing else controls.is_play_enabled
            ),
            "previous": controls.is_previous_enabled,
            "next": controls.is_next_enabled,
        },
    }}


async def transport(action, source):
    session = await current_session()
    if session is None or session.source_app_user_model_id != source:
        raise ValueError("The active player changed. Try again.")
    info = session.get_playback_info()
    controls = info.controls
    if action == "playPause":
        if info.playback_status == Status.PLAYING and controls.is_pause_enabled:
            accepted = await session.try_pause_async()
        elif info.playback_status != Status.PLAYING and controls.is_play_enabled:
            accepted = await session.try_play_async()
        else:
            accepted = controls.is_play_pause_toggle_enabled and await session.try_toggle_play_pause_async()
    elif action == "previous":
        accepted = controls.is_previous_enabled and await session.try_skip_previous_async()
    else:
        accepted = controls.is_next_enabled and await session.try_skip_next_async()
    if not accepted:
        raise ValueError("The active player did not accept that control.")


def worker(connection):
    """Keep WinRT in one process, on one apartment and event loop."""
    with connection:
        try:
            uninitialize = load_windows_media()
        except ImportError:
            connection.send(("missing", None))
            return
        with asyncio.Runner() as runner:
            try:
                while True:
                    command, args = connection.recv()
                    try:
                        if command == "state":
                            result = runner.run(asyncio.wait_for(snapshot(), timeout=3))
                        elif command == "image":
                            result = artwork if args[0] == artwork_token else None
                        else:
                            result = runner.run(asyncio.wait_for(transport(*args), timeout=3))
                        connection.send(("ok", result))
                    except ValueError as error:
                        connection.send(("invalid", str(error)))
                    except Exception as error:
                        connection.send(("error", str(error)))
            except (EOFError, OSError):
                return
            finally:
                uninitialize()


def reset_worker():
    global _connection, _process
    if _connection:
        _connection.close()
        _connection = None
    if _process:
        if _process.is_alive():
            _process.terminate()
        _process.join()
        _process.close()
        _process = None


def call_worker(command, *args):
    global _connection, _process
    with LOCK:
        if _process is None or not _process.is_alive():
            reset_worker()
            ctx = multiprocessing.get_context("spawn")
            ctx.set_executable(str(Path(sys.executable).with_name("pythonw.exe")))
            local, remote = ctx.Pipe()
            process = ctx.Process(target=worker, args=(remote,), daemon=True, name="SoundDeck Media")
            try:
                process.start()
            except OSError:
                local.close()
                raise
            finally:
                remote.close()
            _connection, _process = local, process
        try:
            _connection.send((command, args))
            if not _connection.poll(3.6):
                raise TimeoutError("The Windows media process timed out.")
            status, value = _connection.recv()
        except (EOFError, OSError) as error:
            reset_worker()
            raise OSError("Windows media process disconnected.") from error
        if status == "missing":
            if command == "state":
                return {"session": None, "unavailable": True}
            raise ValueError("Windows media controls are unavailable.")
        if status == "invalid":
            raise ValueError(value)
        if status == "error":
            raise OSError(value)
        return value


def state():
    return call_worker("state")


def image(token):
    return call_worker("image", token)


def change(action, source):
    call_worker("change", action, source)
