"""WASAPI streams used by SoundDeck. Audio buffers stay on the host."""
import threading
import time
import logging
from collections import deque

import numpy as np
import sys
from platform_audio import BUS_NAME

if sys.platform == "win32":
    import pyaudiowpatch as pa
    AudioHost = pa.PyAudio
    CONTINUE = pa.paContinue
else:
    from unix_streams import AudioHost
    CONTINUE = 0

from dsp import Equalizer, FLOOR, SPECTRUM, correction, spectrum, stimulus

BLOCK = 480
def loopback(host, device):
    if sys.platform == "win32":
        return host.get_wasapi_loopback_analogue_by_dict(device)
    return host.loopback(device)


def endpoint(host, name, direction):
    if sys.platform != "win32":
        return host.endpoint(name, direction)
    api = host.get_host_api_info_by_type(pa.paWASAPI)["index"]
    channel_key = "maxInputChannels" if direction == "input" else "maxOutputChannels"
    matches = [item for item in host.get_device_info_generator()
               if item["name"] == name and item["hostApi"] == api and
               item[channel_key] and not item["isLoopbackDevice"]]
    if len(matches) != 1:
        raise ValueError(f"Windows could not uniquely identify {name}. Reconnect it or choose another device.")
    return matches[0]


class Streams:
    def __init__(self):
        self.streams = []

    def open(self, host, device, direction, callback):
        is_input = direction == "input"
        channels = device["maxInputChannels" if is_input else "maxOutputChannels"]
        if sys.platform == "win32":
            stream = host.open(format=pa.paFloat32, channels=channels, rate=int(device["defaultSampleRate"]),
                               frames_per_buffer=BLOCK, stream_callback=callback, start=False,
                               **{direction: True, direction + "_device_index": device["index"]})
        else:
            stream = host.stream(device["index"], direction, int(device["defaultSampleRate"]), channels, BLOCK, callback)
        self.streams.append(stream)
        return stream

    def close(self):
        while self.streams:
            stream = self.streams.pop()
            try:
                if stream.is_active():
                    stream.stop_stream()
            except (ValueError, OSError):
                logging.debug("WASAPI stream ended before stop", exc_info=True)
            try:
                stream.close()
            except (ValueError, OSError):
                logging.debug("WASAPI stream already closed", exc_info=True)

    def active(self):
        try:
            return bool(self.streams) and all(s.is_active() for s in self.streams)
        except (ValueError, OSError):
            return False


class Analyzer(Streams):
    def __init__(self, host, name):
        super().__init__()
        device = loopback(host, endpoint(host, name, "output"))
        self.rate = int(device["defaultSampleRate"])
        self.channels = device["maxInputChannels"]
        self.blocks = deque(maxlen=24)
        self.last = 0.

        def capture(data, count, timing, flags):
            self.blocks.append(data)
            self.last = time.monotonic()
            return None, CONTINUE

        try:
            self.open(host, device, "input", capture).start_stream()
        except Exception:
            self.close()
            raise

    def read(self):
        blocks = self.blocks.copy()
        if time.monotonic() - self.last > .45 or not blocks:
            return [FLOOR] * len(SPECTRUM)
        waveform = np.frombuffer(b"".join(blocks), np.float32).reshape(-1, self.channels)[-8192:]
        return spectrum(waveform, self.rate) if len(waveform) >= 512 else [FLOOR] * len(SPECTRUM)


class Bridge(Streams):
    """Read the virtual playback endpoint, EQ both channels and render to the physical device."""
    def __init__(self, host, destination, gains):
        super().__init__()
        source = loopback(host, endpoint(host, BUS_NAME, "output"))
        target = endpoint(host, destination, "output")
        if destination == BUS_NAME or source["defaultSampleRate"] != target["defaultSampleRate"]:
            raise ValueError("Choose a separate physical output and set both playback devices to the same sample rate in the system audio settings.")
        if source["maxInputChannels"] != 2 or target["maxOutputChannels"] != 2:
            raise ValueError("Choose a stereo playback device for the EQ route.")
        self.eq = Equalizer(int(target["defaultSampleRate"]), 2, gains)
        self.pending = bytearray()
        self.guard = threading.Lock()
        self.primed = False
        self.processed = deque(maxlen=24)
        self.rate = int(target["defaultSampleRate"])

        def capture(data, frames, timing, flags):
            block = self.eq.process(np.frombuffer(data, np.float32).reshape(-1, 2))
            with self.guard:
                chunk = block.tobytes()
                self.pending.extend(chunk)
                if sys.platform == "darwin":
                    self.processed.append(chunk)
                if len(self.pending) > 8 * BLOCK * 8:
                    del self.pending[:len(self.pending) - 4 * BLOCK * 8]
            return None, CONTINUE

        def render(data, frames, timing, flags):
            size = frames * 8
            with self.guard:
                if not self.primed and len(self.pending) >= size * 2:
                    self.primed = True
                if not self.primed:
                    return bytes(size), CONTINUE
                out = bytes(self.pending[:size])
                del self.pending[:size]
                if len(out) < size:
                    self.primed = False
            return out.ljust(size, b"\0"), CONTINUE

        try:
            self.open(host, source, "input", capture).start_stream()
            self.open(host, target, "output", render).start_stream()
        except Exception:
            self.close()
            raise


class Measurement(Streams):
    def __init__(self, host, speaker, microphone):
        super().__init__()
        sink = endpoint(host, speaker, "output")
        source = endpoint(host, microphone, "input")
        self.rate = int(sink["defaultSampleRate"])
        self.input_rate = int(source["defaultSampleRate"])
        self.channels = source["maxInputChannels"]
        self.reference = stimulus(self.rate)
        self.position = 0
        self.blocks = []
        self.started = time.monotonic()
        self.speaker = speaker
        self.microphone = microphone

        def capture(data, frames, timing, flags):
            if len(self.blocks) < 4096:
                self.blocks.append(data)
            return None, CONTINUE

        def render(data, frames, timing, flags):
            block = self.reference[self.position:self.position + frames]
            self.position += len(block)
            samples = np.repeat(block, sink["maxOutputChannels"]).tobytes()
            return samples.ljust(frames * sink["maxOutputChannels"] * 4, b"\0"), CONTINUE

        try:
            self.open(host, source, "input", capture).start_stream()
            self.open(host, sink, "output", render).start_stream()
        except Exception:
            self.close()
            raise

    def finish(self):
        self.close()
        if self.position != len(self.reference) or not self.blocks:
            raise ValueError("The audio device did not complete the measurement. Check the selected devices.")
        raw = np.frombuffer(b"".join(self.blocks), np.float32).reshape(-1, self.channels)
        if self.input_rate != self.rate:
            from scipy.signal import resample_poly
            factor = int(np.gcd(self.rate, self.input_rate))
            raw = resample_poly(raw, self.rate // factor, self.input_rate // factor, axis=0)
        return correction(raw, self.reference, self.rate)
