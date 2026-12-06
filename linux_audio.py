"""PulseAudio and PipeWire's PulseAudio compatibility server."""
import json
import os
import subprocess
from contextlib import nullcontext

BUS_ID = "sounddeck_eq"
audio_session = nullcontext


def pactl(*args):
    try:
        result = subprocess.run(["pactl", *args], text=True, capture_output=True,
                                timeout=3, env={**os.environ, "LC_ALL": "C"})
    except (OSError, subprocess.TimeoutExpired) as error:
        raise OSError("Install pulseaudio-utils and start your desktop audio session.") from error
    if result.returncode:
        raise OSError(result.stderr.strip() or "PulseAudio did not accept the request.")
    return result.stdout.strip()


def entries(flow):
    rows = json.loads(pactl("--format=json", "list", "sources" if flow else "sinks"))
    rows = rows or []
    for row in rows:
        if row["name"] == BUS_ID:
            row["description"] = "SoundDeck EQ"
    return rows


def devices(enum, flow):
    return [{"id": r["name"], "name": r["description"]} for r in entries(flow)]


def default_ids(enum, flow):
    return [None, pactl("get-default-source" if flow else "get-default-sink") or None]


def set_default(flow, endpoint):
    pactl("set-default-source" if flow else "set-default-sink", endpoint)


def ensure_bus():
    if any(d["name"] == BUS_ID for d in entries(0)):
        return None
    return pactl("load-module", "module-null-sink", "sink_name=" + BUS_ID,
                 "sink_properties=device.description=SoundDeck_EQ", "rate=48000", "channels=2")


def release_bus(module):
    if module and default_ids(None, 0)[1] != BUS_ID:
        for sink in entries(0):
            if sink["name"] == BUS_ID and str(sink.get("owner_module")) == str(module):
                pactl("unload-module", str(module))
                break


def read_state(enum, output_override=None):
    result = {}
    for flow, channel in enumerate(("output", "input")):
        rows = entries(flow)
        key = output_override if not flow and output_override else default_ids(enum, flow)[1]
        current = next((r for r in rows if r["name"] == key), {})
        levels = [int(c["value_percent"].rstrip("%")) for c in current.get("volume", {}).values()]
        result[channel] = {"default": current.get("name"), "volume": min(100, round(sum(levels)/len(levels))) if levels else None,
                           "muted": current.get("mute"), "peak": None,
                           "devices": [{"id": r["name"], "name": r["description"]} for r in rows]}
    return result


def change(enum, channel, action, value, expected, output_override=None):
    flow = int(channel == "input")
    if action == "device":
        if value not in {d["id"] for d in devices(enum, flow)}:
            raise ValueError("The selected device is unavailable.")
        set_default(flow, value)
        return
    key = output_override if not flow and output_override else default_ids(enum, flow)[1]
    if not key or expected != key:
        raise ValueError("The audio device changed. Try again.")
    prefix = "set-source-" if flow else "set-sink-"
    pactl(prefix + action, key, f"{value}%" if action == "volume" else str(int(value)))
