"""Shared command validation for explicitly selected media sessions."""
import hashlib
import math


def track_key(*fields):
    return hashlib.sha256(repr(fields).encode()).hexdigest()[:24]


def validate(payload):
    source, action, value = (payload.get(k) for k in ("source", "action", "value"))
    if not isinstance(source, str) or not 1 <= len(source) <= 512:
        raise ValueError("Select an open player.")
    number = type(value) in (int, float) and 0 <= value <= 10**9 and math.isfinite(value)
    if action in ("playPause", "previous", "next", "stop", "rewind", "fastForward"):
        return
    if action == "shuffle" and type(value) is bool:
        return
    if action == "repeat" and value in ("off", "one", "all"):
        return
    if action == "rate" and number and .25 <= value <= 4:
        return
    if action == "seek" and number and isinstance(payload.get("track"), str):
        return
    raise ValueError("Invalid remote control or value.")


def check_target(payload, item):
    validate(payload)
    if not item or item["source"] != payload["source"]:
        raise ValueError("That player closed. Select an open player.")
    action = payload["action"]
    if not item["controls"].get(action):
        raise ValueError("This player does not support that control right now.")
    if action == "seek":
        if payload["track"] != item["track"]:
            raise ValueError("The track changed. Check the timeline and try again.")
        if not item.get("minSeek", 0) <= payload["value"] <= item.get("maxSeek", item["duration"]):
            raise ValueError("That position is outside the seekable range.")
    if action == "rate" and not item.get("minRate", .25) <= payload["value"] <= item.get("maxRate", 4):
        raise ValueError("That speed is outside the player's range.")
