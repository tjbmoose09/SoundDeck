"""Run only in an isolated PulseAudio session. No sound is sent to speakers."""
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import numpy as np

sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import linux_audio as pulse
from studio import Studio
from dsp import SPECTRUM

original = pulse.default_ids(None, 0)[1]
target = "sounddeck_test_output"
assert target not in {d["id"] for d in pulse.devices(None, 0)}
assert pulse.BUS_ID not in {d["id"] for d in pulse.devices(None, 0)}
module = pulse.pactl("load-module","module-null-sink","sink_name="+target,"rate=48000","channels=2")
try:
    pulse.set_default(0,target)
    pulse.change(None, "output", "volume", 80, target)
    assert pulse.read_state(None)["output"]["volume"] == 80
    with tempfile.TemporaryDirectory() as data:
        deck = Studio(Path(data))
        try:
            deck.enable(None,target)
            assert pulse.default_ids(None,0)[1] == pulse.BUS_ID
            stereo = np.repeat((.12*np.sin(2*np.pi*1000*np.arange(48000*8)/48000)).astype("float32"), 2)
            with tempfile.TemporaryFile() as signal:
                signal.write(stereo.tobytes())
                signal.seek(0)
                with subprocess.Popen(["pacat","--raw","--format=float32le","--rate=48000","--channels=2",
                                       "--device="+pulse.BUS_ID],stdin=signal) as playback:
                    steady = []
                    for _ in range(45):
                        deck.spectrum()
                        deck.tick(None)
                        levels = deck.spectrum()["levels"]
                        if max(levels) > -55:
                            assert 850 < SPECTRUM[int(np.argmax(levels))] < 1150
                            steady.append(max(levels))
                            if len(steady) >= 5:
                                break
                        time.sleep(.11)
                    assert len(steady) >= 5, "1 kHz signal did not reach the destination monitor"
                    baseline = float(np.median(steady))
                    deck.command({"revision": deck.revision, "action":"curve", "curve":[0,0,0,0,0,-9,0,0,0,0]})
                    matched = 0
                    for _ in range(30):
                        time.sleep(.12)
                        levels = deck.spectrum()["levels"]
                        cut = baseline - max(levels)
                        matched = matched+1 if 7 < cut < 11 else 0
                        if matched >= 3: break
                    assert matched >= 3, "The destination did not register the requested 9 dB cut"
            deck.bypass(None)
            assert pulse.default_ids(None,0)[1] == target
            assert pulse.BUS_ID not in {d["id"] for d in pulse.devices(None,0)}
            print(f"Verified routed 1 kHz tone, measured {cut:.1f} dB cut, endpoint volume and route restoration.")
        finally:
            deck.shutdown()
finally:
    pulse.set_default(0, original)
    pulse.pactl("unload-module",module)
