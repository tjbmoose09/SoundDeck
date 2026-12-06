"""Frequency analysis, streaming equalization and acoustic measurement."""
import numpy as np
from scipy import signal

FREQ = np.array([31.5, 63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000])
SPECTRUM = np.geomspace(25, 20000, 88)
FLOOR = -90


def spectrum(samples, rate):
    window = np.hanning(len(samples))
    bins = np.fft.rfftfreq(len(window), 1 / rate)
    amplitudes = np.abs(np.fft.rfft(samples * window[:, None], axis=0)).max(axis=1)
    amplitudes *= 2 / window.sum()
    edges = np.sqrt(SPECTRUM[1:] * SPECTRUM[:-1])
    limits = np.searchsorted(bins, np.r_[23, edges, 21000])
    nearest = np.minimum(len(bins) - 1, np.searchsorted(bins, SPECTRUM))
    peaks = [max(amplitudes[a:b], default=amplitudes[k]) for a, b, k in zip(limits, limits[1:], nearest)]
    return np.clip(20 * np.log10(np.maximum(peaks, 1e-8)), FLOOR, 0).round(1).tolist()


class Equalizer:
    """Minimum-phase FIR, with automatic headroom and a block fade on edits."""
    taps = 2048

    def __init__(self, rate, channels, gains):
        self.rate = rate
        self.history = np.zeros((self.taps - 1, channels), dtype=np.float32)
        self.previous = self.kernel = self.design(gains)

    def design(self, gains):
        length = 16384
        bins = np.fft.rfftfreq(length, 1 / self.rate)
        curve = np.interp(np.log(np.maximum(1, bins)), np.log(FREQ), gains)
        log_amp = (curve - max(0, max(gains))) * np.log(10) / 20
        cepstrum = np.fft.irfft(log_amp)
        cepstrum[1:length // 2] *= 2
        cepstrum[length // 2 + 1:] = 0
        kernel = np.fft.irfft(np.exp(np.fft.rfft(cepstrum)))[:self.taps].copy()
        kernel[-256:] *= np.hanning(512)[256:]
        return kernel.astype(np.float32)[:, None]

    def process(self, block):
        data = np.concatenate((self.history, block))
        self.history = data[-(self.taps - 1):].copy()
        kernel = self.kernel
        out = signal.fftconvolve(data, kernel, mode="valid", axes=0)
        if self.previous is not kernel:
            old = signal.fftconvolve(data, self.previous, mode="valid", axes=0)
            out = old + (out - old) * np.linspace(0, 1, len(out), dtype=np.float32)[:, None]
            self.previous = kernel
        return np.clip(out, -1, 1).astype(np.float32, copy=False)


def stimulus(rate):
    # Padding at both ends allows the input and output clocks to start separately.
    duration = int(rate * .48)
    t = np.arange(duration) / rate
    envelope = signal.windows.tukey(duration, .18)
    tones = [.0316 * np.sin(2 * np.pi * f * t) * envelope for f in FREQ[1:-1]]
    return np.r_[np.zeros(rate), np.concatenate(tones), np.zeros(rate // 2)].astype(np.float32)


def correction(recording, reference, rate):
    """Align the recording, reject ambient-only or clipped input, then cut room peaks."""
    if len(recording) < len(reference) - rate // 4 or not np.isfinite(recording).all():
        raise ValueError("The microphone recording was incomplete. Check the selected input and try again.")
    best = None
    for mic in recording.T:
        if np.max(np.abs(mic)) >= .99:
            continue
        correlation = signal.correlate(mic, reference, mode="full", method="fft")
        lags = signal.correlation_lags(len(mic), len(reference))
        valid = np.flatnonzero((lags >= -rate // 4) & (lags <= rate))
        index = valid[np.argmax(np.abs(correlation[valid]))]
        score = abs(correlation[index]) / max(1e-12, np.linalg.norm(mic) * np.linalg.norm(reference))
        if best is None or score > best[0]:
            best = score, int(lags[index]), mic
    if best is None:
        raise ValueError("The recording clipped. Lower microphone gain and measure again.")
    if best[0] < .07:
        raise ValueError("The microphone could not identify the test tones. Check the speaker and microphone, then try again.")
    _, lag, mic = best
    span = int(.48 * rate)
    width = int(.23 * rate)
    noise = mic[int(.15 * rate):int(.15 * rate) + width]
    levels = []
    for i, hz in enumerate(FREQ[1:-1]):
        start = rate + lag + i * span + int(.15 * rate)
        part = mic[start:start + width]
        projection = np.hanning(width) * np.exp(-2j * np.pi * hz * np.arange(width) / rate)
        if len(part) != width:
            levels.append(None)
            continue
        amplitude = 4 * abs(np.dot(part, projection)) / width
        background = 4 * abs(np.dot(noise, projection)) / width
        coherent = amplitude / max(1e-9, np.sqrt(2 * np.mean(part ** 2)))
        levels.append(20 * np.log10(amplitude) if amplitude > max(.00015, 5 * background) and coherent > .55 else None)
    measured = [level for level in levels if level is not None]
    if len(measured) < 5:
        raise ValueError("Too few frequencies rose above the room noise. Pause other audio and check the microphone position.")
    target = np.median(measured)
    gains = [0.] + [round(float(np.clip(target - x, -6, 0)), 1) if x is not None else 0. for x in levels] + [0.]
    return {"curve": gains, "measured": len(measured),
            "response": [None] + [round(float(x - target), 1) if x is not None else None for x in levels] + [None]}
