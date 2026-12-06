"""Persistent studio settings and the lifecycle of the Windows audio streams."""
import sys
import json
import logging
import math
import os
import threading
import time
import uuid



import platform_audio as audio
from dsp import FLOOR, FREQ, SPECTRUM
from streams import AudioHost, Analyzer, Bridge, BUS_NAME, Measurement


def write_json(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    os.replace(tmp, path)


def curve(value):
    if not isinstance(value, list) or len(value) != len(FREQ) or any(
        type(x) not in (int, float) or not math.isfinite(x) or abs(x) > 12 for x in value
    ):
        raise ValueError("Use ten band gains between −12 and +12 dB.")
    return [round(x, 1) for x in value]


class Studio:
    def __init__(self, folder):
        self.lock = threading.RLock()
        self.file = folder / "studio.json"
        self.journal = folder / "playback-route.json"
        self.settings = {"curve": [0.] * len(FREQ), "profiles": {}, "profile": "", "want": None}
        settings_warning = ""
        if self.file.exists():
            try:
                saved = json.loads(self.file.read_text(encoding="utf-8"))
                settings = {"curve": curve(saved["curve"]),
                            "profiles": {k: curve(v) for k, v in saved["profiles"].items()},
                            "profile": saved["profile"], "want": saved["want"]}
                if not isinstance(settings["profile"], str) or not isinstance(settings["want"], (str, type(None))):
                    raise ValueError("Invalid studio settings.")
                self.settings.update(settings)
            except (ValueError, TypeError, KeyError, AttributeError):
                self.file.rename(self.file.with_name("studio-invalid-" + uuid.uuid4().hex + ".json"))
                settings_warning = "The saved studio settings could not be read. A backup was kept and the flat curve was loaded."
        self.revision = uuid.uuid4().hex
        self.host = self.bridge = self.route = self.analyzer = self.measurement = None
        self.monitor_id = None
        self.monitor_name = ""
        self.monitor_error = ""
        self.error = settings_warning
        self.cal = {"phase": "idle"}
        self.last_view = self.last_check = 0.
        self.stop = threading.Event()

    @property
    def output(self):
        return self.route["output"] if self.route else None

    def save(self, **changes):
        updated = {**self.settings, **changes}
        write_json(self.file, updated)
        self.settings = updated
        self.revision = uuid.uuid4().hex

    def close_monitor(self):
        if self.analyzer:
            self.analyzer.close()
        self.analyzer = self.monitor_id = None

    def hardware(self, fresh=False):
        if fresh and not self.bridge and not self.measurement:
            self.close_monitor()
            if self.host:
                self.host.terminate()
                self.host = None
        if not self.host:
            self.host = AudioHost()
        return self.host

    def restore(self, enum, route):
        defaults = audio.default_ids(enum, 0)
        present = [d["id"] for d in audio.devices(enum, 0) if d["id"] != route["bus"]]
        for role, old in enumerate(route["original"]):
            if old == route["bus"] or defaults[role] != route["bus"]:
                continue
            target = old if old in present else next((d for d in defaults if d in present), None)
            if not target and present:
                target = present[0]
            if target:
                audio.set_role(enum, target, role)
        if sys.platform.startswith("linux"):
            audio.backend.release_bus(route.get("module"))
        self.journal.unlink(missing_ok=True)

    def enable(self, enum, expected):
        if self.bridge:
            return
        if self.journal.exists():
            self.restore(enum, json.loads(self.journal.read_text()))
        defaults = audio.default_ids(enum, 0)
        if not defaults[1] or expected != defaults[1]:
            raise ValueError("The playback device changed. Select a speaker and try again.")
        dest = defaults[1]
        module = audio.backend.ensure_bus() if sys.platform.startswith("linux") else None
        route = None
        bridge = None
        try:
            names = {d["id"]: d["name"] for d in audio.devices(enum, 0)}
            buses = [key for key, name in names.items() if name == BUS_NAME]
            if len(buses) != 1 or buses[0] == dest or dest not in names:
                raise ValueError(f"Make {BUS_NAME} available and select a separate physical playback device in Mixer.")
            route = {"bus": buses[0], "output": dest, "original": defaults, "module": module}
            if not sys.platform.startswith("linux"):
                bridge = Bridge(self.hardware(fresh=True), names[dest], self.settings["curve"])
            write_json(self.journal, route)
            for role, endpoint in enumerate(defaults):
                if endpoint == dest:
                    audio.set_role(enum, buses[0], role)
            if audio.default_ids(enum, 0)[1] != buses[0]:
                raise OSError("The system did not activate the loopback route.")
            # PulseAudio may move all existing streams on a default change.
            # Open our physical render stream after that move to avoid feeding the bus back into itself.
            if sys.platform.startswith("linux"):
                bridge = Bridge(self.hardware(fresh=True), names[dest], self.settings["curve"])
            self.save(want=dest)
        except Exception:
            try:
                if route:
                    self.restore(enum, route)
                elif module:
                    audio.backend.release_bus(module)
            finally:
                if bridge:
                    bridge.close()
            raise
        self.bridge, self.route = bridge, route
        self.error = ""

    def bypass(self, enum, remember=True):
        if self.route:
            self.restore(enum, self.route)
            self.bridge.close()
            self.bridge = self.route = None
        if remember and self.settings["want"]:
            self.save(want=None)

    def start(self):
        if self.journal.exists() or self.settings["want"]:
            try:
                with self.lock, audio.audio_session() as enum:
                    self.resume(enum)
            except (OSError, RuntimeError, ValueError, KeyError):
                self.error = "Could not resume the previous EQ route. Choose the playback device in Mixer and enable EQ again."
                logging.exception("Could not resume audio processing")
        threading.Thread(target=self.watch, daemon=True, name="SoundDeck studio").start()

    def resume(self, enum):
        if self.journal.exists():
            self.restore(enum, json.loads(self.journal.read_text()))
        want = self.settings["want"]
        if want and audio.default_ids(enum, 0)[1] == want:
            self.enable(enum, want)
        elif want:
            self.save(want=None)

    def shutdown(self):
        self.stop.set()
        with self.lock, audio.audio_session() as enum:
            self.cancel()
            self.bypass(enum, remember=False)
            self.close_monitor()
            if self.host:
                self.host.terminate()
                self.host = None

    def cancel(self):
        if self.measurement:
            self.measurement.close()
            self.measurement = None
            self.cal = {"phase": "idle"}

    def watch(self):
        while not self.stop.wait(.3):
            if not self.host and not self.route and time.monotonic() - self.last_view >= 4:
                continue
            try:
                with self.lock, audio.audio_session() as enum:
                    self.tick(enum)
            except Exception:
                logging.exception("Studio polling failed")
                self.stop.wait(2)

    def tick(self, enum):
        now = time.monotonic()
        job = self.measurement
        if job and now - job.started >= 6.4:
            try:
                self.cal.update(job.finish(), phase="review")
            except (ValueError, OSError) as exc:
                self.cal = {"phase": "error", "message": str(exc)}
            finally:
                self.measurement = None
        viewing = now - self.last_view < 4
        if not viewing and self.analyzer:
            self.close_monitor()
        if not (viewing or self.route or self.measurement):
            if self.host:
                self.host.terminate()
                self.host = None
            return
        if now - self.last_check < 1.0:
            return
        self.last_check = now
        default = audio.default_ids(enum, 0)[1]
        if self.route:
            live = {d["id"] for d in audio.devices(enum, 0)}
            if default != self.route["bus"] or self.output not in live or not self.bridge.active():
                self.bypass(enum)
                self.error = "EQ was bypassed after system playback changed."
                default = audio.default_ids(enum, 0)[1]
        target = self.output or default
        if self.measurement and (target != self.cal["output"] or audio.default_ids(enum, 1)[1] != self.cal["input"]):
            self.cancel()
            self.cal = {"phase": "error", "message": "The audio devices changed during measurement. Start a new measurement."}
        if sys.platform == "darwin" and self.bridge and viewing:
            self.close_monitor()
            self.monitor_name = audio.name_for(enum, target)
            self.monitor_error = ""
            return
        if viewing and (self.monitor_id != target or not self.analyzer or not self.analyzer.active()):
            self.close_monitor()
            self.monitor_error = ""
            self.monitor_name = ""
            try:
                if not target:
                    raise ValueError("Select a playback device in Mixer.")
                name = audio.name_for(enum, target)
                self.analyzer = Analyzer(self.hardware(fresh=True), name)
                self.monitor_id, self.monitor_name = target, name
            except (ValueError, OSError, RuntimeError) as exc:
                self.monitor_error = str(exc)

    def spectrum(self):
        with self.lock:
            self.last_view = time.monotonic()
            if sys.platform == "darwin" and self.bridge:
                import numpy as np
                from dsp import spectrum
                blocks = self.bridge.processed.copy()
                data = np.frombuffer(b"".join(blocks),np.float32).reshape(-1,2)[-8192:]
                return {"levels": spectrum(data,self.bridge.rate) if len(data)>=512 else [FLOOR]*len(SPECTRUM),
                        "ready": True, "device": self.monitor_name, "error": ""}
            return {"levels": self.analyzer.read() if self.analyzer else [FLOOR] * len(SPECTRUM),
                    "device": self.monitor_name, "ready": bool(self.analyzer), "error": self.monitor_error}

    def state(self):
        with self.lock:
            cal = self.cal.copy()
            if self.measurement:
                cal["progress"] = min(99, int(100 * (time.monotonic() - self.measurement.started) / 6.4))
            return {"bus": BUS_NAME, "curve": self.settings["curve"], "frequencies": FREQ.tolist(),
                    "profiles": list(self.settings["profiles"]), "profile": self.settings["profile"],
                    "revision": self.revision, "enabled": bool(self.bridge), "error": self.error,
                    "calibration": cal}

    def command(self, data):
        with self.lock, audio.audio_session() as enum:
            op = data.get("action")
            if data.get("revision") != self.revision and op != "cancel":
                raise ValueError("Studio settings changed on another screen. Refresh the curve and try again.")
            if self.measurement and op != "cancel":
                raise ValueError("Finish or cancel the current measurement first.")
            profiles = self.settings["profiles"].copy()
            name = data.get("name", "")
            if not isinstance(name, str):
                raise ValueError("Enter a profile name.")
            name = name.strip()
            if op in ("curve", "recall", "use"):
                profile = ""
                if op == "curve":
                    gains = curve(data.get("curve"))
                elif op == "recall":
                    if name not in profiles:
                        raise ValueError("Select a saved profile.")
                    gains, profile = profiles[name], name
                else:
                    if self.cal["phase"] != "review" or self.cal["output"] != (self.output or audio.default_ids(enum, 0)[1]):
                        raise ValueError("Measure the selected playback device first.")
                    gains = self.cal["curve"]
                kernel = self.bridge.eq.design(gains) if self.bridge else None
                self.save(curve=gains, profile=profile)
                if self.bridge:
                    self.bridge.eq.kernel = kernel
                if op == "use":
                    self.cal = {"phase": "idle"}
            elif op == "save":
                if not 1 <= len(name) <= 48 or any(ord(c) < 32 for c in name):
                    raise ValueError("Enter a profile name of 1–48 printable characters.")
                if name not in profiles and len(profiles) >= 64:
                    raise ValueError("The profile library is full. Delete a profile first.")
                profiles[name] = self.settings["curve"]
                self.save(profiles=profiles, profile=name)
            elif op == "delete":
                if name not in profiles:
                    raise ValueError("Select a saved profile.")
                del profiles[name]
                self.save(profiles=profiles, profile="" if name == self.settings["profile"] else self.settings["profile"])
            elif op == "enable":
                self.enable(enum, data.get("output"))
            elif op == "bypass":
                self.bypass(enum)
            elif op == "measure":
                devices = audio.read_state(enum, self.output)
                selected = []
                for key in ("output", "input"):
                    row = devices[key]
                    if not row["default"] or row["default"] != data.get(key) or row["muted"] or row["volume"] == 0:
                        raise ValueError("Select and unmute the speaker and microphone in Mixer first.")
                    selected.append(next(d["name"] for d in row["devices"] if d["id"] == row["default"]))
                if BUS_NAME in selected or devices["input"]["default"].endswith(".monitor") or any(x in selected[1].casefold() for x in ("loop-back", "loopback", "stereo mix", "virtual cable")):
                    raise ValueError("Select physical speakers and a room microphone in Mixer.")
                self.measurement = Measurement(self.hardware(fresh=True), *selected)
                self.cal = {"phase": "running", "output": data["output"], "input": data["input"]}
            elif op == "cancel":
                self.cancel()
                self.cal = {"phase": "idle"}
            else:
                raise ValueError("Unknown studio action.")
            return self.state()
