"""Address MPRIS players by live D-Bus owner, even when another app has focus."""
import asyncio
import math
import re

from dbus_fast import Message, MessageType, Variant
from dbus_fast.aio import MessageBus

from remote import check_target, track_key
from unix_media import cover_token

BUS = "org.freedesktop.DBus"
ROOT = "org.mpris.MediaPlayer2"
PLAYER = ROOT + ".Player"
PROPS = "org.freedesktop.DBus.Properties"
PATH = "/org/mpris/MediaPlayer2"
REPEAT = {"None": "off", "Track": "one", "Playlist": "all"}
TRANSPORT = {"playPause": "PlayPause", "previous": "Previous", "next": "Next", "stop": "Stop"}


async def call(bus, destination, interface, member, signature="", *args):
    reply = await asyncio.wait_for(bus.call(Message(
        destination=destination, path="/org/freedesktop/DBus" if interface == BUS else PATH,
        interface=interface, member=member, signature=signature, body=list(args)
    )), timeout=1)
    if reply.message_type != MessageType.METHOD_RETURN:
        raise ValueError("The player closed or declined the request.")
    return reply.body[0] if reply.body else None


def number(value, default=0):
    return value if type(value) in (int, float) and math.isfinite(value) else default


def describe(name, owner, props, identity):
    info = {k: v.value for k, v in props.items()}
    meta = {k: v.value for k, v in info.get("Metadata", {}).items()}
    status = info.get("PlaybackStatus", "Stopped")
    playing = status == "Playing"
    can = info.get("CanControl", False)
    title = meta.get("xesam:title") or "Untitled media"
    artist = ", ".join(meta.get("xesam:artist", []))
    track = meta.get("mpris:trackid", "")
    art = cover_token(meta.get("mpris:artUrl", ""))
    duration = max(0, number(meta.get("mpris:length")) / 1e6)
    position = max(0, number(info.get("Position")) / 1e6)
    rate = number(info.get("Rate"), 1)
    low, high = number(info.get("MinimumRate"), 1), number(info.get("MaximumRate"), 1)
    video = re.search(r"\.(mp4|mkv|webm|avi|mov)(?:[?#]|$)|//(?:www\.)?youtube\.com/", meta.get("xesam:url", ""), re.I)
    return {
        "source": track_key(name, owner), "app": identity or name.split(".")[3],
        "status": status, "playing": playing, "title": title, "artist": artist,
        "album": meta.get("xesam:album", ""), "artwork": art,
        "kind": "video" if video else "music" if artist or art else "media",
        "track": track_key(track, title, artist, meta.get("xesam:url"), duration),
        "duration": duration, "position": min(position, duration) if duration else position,
        "shuffle": info.get("Shuffle"), "repeat": REPEAT.get(info.get("LoopStatus")),
        "rate": rate, "minRate": low, "maxRate": high,
        "controls": {
            "playPause": can and info.get("CanPause" if playing else "CanPlay", False),
            "next": can and info.get("CanGoNext", False),
            "previous": can and info.get("CanGoPrevious", False),
            "stop": can and status != "Stopped",
            "seek": bool(can and info.get("CanSeek") and duration and track and
                         track != "/org/mpris/MediaPlayer2/TrackList/NoTrack"),
            "shuffle": can and "Shuffle" in info,
            "repeat": can and info.get("LoopStatus") in REPEAT,
            "rate": can and "Rate" in info and low < high,
        }
    }


async def read_player(bus, name, target):
    owner = await call(bus, BUS, BUS, "GetNameOwner", "s", name)
    if target and track_key(name, owner) != target:
        return None
    props, identity = await asyncio.gather(
        call(bus, owner, PROPS, "GetAll", "s", PLAYER),
        call(bus, owner, PROPS, "Get", "ss", ROOT, "Identity"), return_exceptions=True)
    if isinstance(props, Exception):
        raise props
    return owner, props, describe(name, owner, props, getattr(identity, "value", ""))


async def operate(bus, payload=None):
    names = await call(bus, BUS, BUS, "ListNames")
    target = payload["source"] if payload else None
    rows = await asyncio.gather(*(read_player(bus, name, target) for name in sorted(names)
                                  if name.startswith(ROOT + ".")), return_exceptions=True)
    players = [row for row in rows if isinstance(row, tuple)]
    if not payload:
        return {"sessions": [row[2] for row in players],
                "partial": any(isinstance(row, Exception) for row in rows)}
    if not players:
        raise ValueError("That player closed or is unavailable. Select an open player.")
    owner, props, item = players[0]
    check_target(payload, item)
    action, value = payload["action"], payload.get("value")
    if action in TRANSPORT:
        verb = TRANSPORT[action]
        if action == "playPause":
            verb = "Pause" if item["playing"] else "Play"
        await call(bus, owner, PLAYER, verb)
    elif action == "seek":
        track = props["Metadata"].value["mpris:trackid"].value
        await call(bus, owner, PLAYER, "SetPosition", "ox", track, round(value * 1e6))
    else:
        if action == "shuffle":
            prop, variant = "Shuffle", Variant("b", value)
        elif action == "rate":
            prop, variant = "Rate", Variant("d", float(value))
        else:
            prop, variant = "LoopStatus", Variant("s", next(k for k, v in REPEAT.items() if v == value))
        await call(bus, owner, PROPS, "Set", "ssv", PLAYER, prop, variant)


async def request(payload):
    try:
        async with asyncio.timeout(3.2):
            bus = await MessageBus().connect()
            try:
                return await operate(bus, payload)
            finally:
                bus.disconnect()
                await bus.wait_for_disconnect()
    except ValueError:
        raise
    except Exception as error:
        raise OSError("Could not reach the desktop media bus.") from error


def run(payload=None):
    return asyncio.run(request(payload))
