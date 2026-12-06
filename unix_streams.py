"""Blocking PulseAudio pipes on Linux and Core Audio callbacks on macOS."""
import subprocess
import sys
import threading

from platform_audio import BUS_NAME, backend


class PulseStream:
    def __init__(self, device, direction, rate, channels, frames, callback):
        self.capture = direction == "input"
        self.frames = frames
        self.size = frames * channels * 4
        self.callback = callback
        self.command = ["parec" if self.capture else "pacat", "--raw", "--format=float32le",
                        "--client-name=SoundDeck", "--stream-name=SoundDeck", "--latency-msec=35",
                        "--rate=" + str(rate), "--channels=" + str(channels), "--device=" + device]
        self.proc = self.worker = None
        self.stop = threading.Event()

    def start_stream(self):
        self.proc = subprocess.Popen(self.command, stdin=subprocess.DEVNULL if self.capture else subprocess.PIPE,
                                     stdout=subprocess.PIPE if self.capture else subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
        self.worker = threading.Thread(target=self.run, daemon=True)
        self.worker.start()

    def run(self):
        try:
            while not self.stop.is_set():
                if self.capture:
                    data = self.proc.stdout.read(self.size)
                    if len(data) != self.size:
                        break
                    self.callback(data, self.frames, None, 0)
                else:
                    data, _ = self.callback(None, self.frames, None, 0)
                    self.proc.stdin.write(data)
                    self.proc.stdin.flush()
        except (OSError, ValueError):
            pass

    def is_active(self):
        return self.worker is not None and self.worker.is_alive() and self.proc.poll() is None

    def stop_stream(self):
        self.stop.set()
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        if self.worker:
            self.worker.join(timeout=1)

    def close(self):
        self.stop_stream()
        if self.proc:
            pipe = self.proc.stdout if self.capture else self.proc.stdin
            if pipe:
                pipe.close()


class MacStream:
    def __init__(self, device, direction, rate, channels, frames, callback):
        import sounddevice as sd
        def capture(data, count, timing, flags):
            callback(bytes(data), count, timing, flags)
        def render(data, count, timing, flags):
            data[:] = callback(None, count, timing, flags)[0]
        factory = sd.RawInputStream if direction == "input" else sd.RawOutputStream
        try:
            self.stream = factory(device=device, channels=channels, samplerate=rate, dtype="float32",
                                  blocksize=frames, callback=capture if direction == "input" else render)
        except sd.PortAudioError as error:
            raise OSError("Core Audio could not open the selected device. Check its format and microphone permission.") from error

    def start_stream(self):
        import sounddevice as sd
        try:
            self.stream.start()
        except sd.PortAudioError as error:
            raise OSError("Core Audio could not start the stream. Check the device and microphone permission.") from error
    def stop_stream(self): self.stream.abort()
    def is_active(self): return self.stream.active
    def close(self): self.stream.close()


class AudioHost:
    def terminate(self):
        pass  # Each stream owns its native handle.

    def endpoint(self, name, direction):
        cap = direction == "input"
        if sys.platform == "darwin":
            import sounddevice as sd
            key = "max_input_channels" if cap else "max_output_channels"
            matches = [d for d in sd.query_devices() if d["name"] == name and d[key]]
            if len(matches) != 1:
                raise ValueError("Choose an available device with a unique name.")
            d = matches[0]
            return {"index": d["index"], "name": name, "defaultSampleRate": d["default_samplerate"],
                    "maxInputChannels": min(2,d[key]) if cap else 0, "maxOutputChannels": min(2,d[key]) if not cap else 0}
        matches = [d for d in backend.entries(int(cap)) if d["description"] == name]
        if len(matches) != 1:
            raise ValueError("Choose an available device with a unique name.")
        return {"index": matches[0]["name"], "name": name, "defaultSampleRate": 48000,
                "maxInputChannels": 2 if cap else 0, "maxOutputChannels": 0 if cap else 2}

    def loopback(self, device):
        if sys.platform == "darwin":
            if device["name"] != BUS_NAME:
                raise ValueError("Enable EQ with BlackHole 2ch to analyze Mac playback.")
            return self.endpoint(BUS_NAME, "input")
        return {**device, "index": device["index"] + ".monitor", "maxInputChannels": 2, "maxOutputChannels": 0}

    def stream(self, device, direction, rate, channels, frames, callback):
        factory = MacStream if sys.platform == "darwin" else PulseStream
        return factory(device, direction, rate, channels, frames, callback)
