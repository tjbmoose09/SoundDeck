# SoundDeck

SoundDeck gives the computer that plays your audio a mixing desk you can use from its desktop or a paired phone. Set speaker and microphone levels, control playback, watch a live spectrum, shape a ten-band EQ and save the result as a listening profile. Audio processing stays on the host. Your phone sends controls over the local network.

[Download SoundDeck](https://github.com/tjbmoose09/SoundDeck/releases/latest)

## Watch the controls

| Walkthrough | What you will see |
| --- | --- |
| [Mixer and media](https://github.com/tjbmoose09/SoundDeck/releases/download/v1.0.0/mixer-and-media.mp4) | Change outputs, adjust volume, mute the microphone, use transport controls and find phone pairing. |
| [EQ and calibration](https://github.com/tjbmoose09/SoundDeck/releases/download/v1.0.0/eq-and-calibration.mp4) | Read the spectrum, edit a band, save a curve and review a room measurement. |
| [Music search and playback](https://github.com/tjbmoose09/SoundDeck/releases/download/v1.0.0/music-search.mp4) | Search a provider, open a track on the host and find it again in the local index. |

The clips use the shipping UI with sample devices, tracks and measurements. Each includes narration and on-screen captions.

## Install

Download the archive for your OS and extract it before running the installer. Each installer sets up Python dependencies in a private environment and registers SoundDeck for your desktop login. The computer needs an active audio session. The service listens on TCP 8765.

### Windows x64

Install 64-bit Python 3.13 and the Microsoft Edge WebView2 Runtime. Open PowerShell in the extracted SoundDeck folder.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Install-Windows.ps1
```

Open **SoundDeck** from Start. The dedicated desktop window can be pinned from its taskbar menu. Task Scheduler runs the **SoundDeck** task when you sign in. The program installs in `%LOCALAPPDATA%\Programs\SoundDeck`. The installer accepts `-Python` for a specific Python executable, `-NoStart` to defer launch and `-NoStartup` to skip login registration.

### macOS

The macOS package is a preview. Its bundle, login configuration and Python 3.13 dependencies for Apple silicon and Intel were checked off-host. Native audio and microphone permission prompts still need verification on a Mac. Install Python 3.13 with pip and venv, then open Terminal in the extracted SoundDeck folder.

```sh
PYTHON=python3.13 ./install.sh
```

Open **SoundDeck** in your user Applications folder. It opens the local controller in your default browser. A per-user LaunchAgent starts the audio service at sign-in. Core Audio supplies the device controls your hardware exposes. Volume on some USB, HDMI and digital devices is controlled by the hardware.

For live system EQ and its output spectrum, install **BlackHole 2ch** and use Audio MIDI Setup to give BlackHole and your stereo output the same sample rate. Choose the physical output in SoundDeck, then enable EQ. Grant microphone access when you choose calibration and Automation access for Apple Music or supported browser control when macOS requests it. [BlackHole project](https://github.com/ExistentialAudio/BlackHole)

### Linux desktop

Use Python 3.12 or newer with pip and venv, and a user session running PulseAudio or PipeWire with PulseAudio compatibility. On Debian or Ubuntu the utility packages are `python3-venv pulseaudio-utils xdg-utils playerctl`. Install those with your package manager, then run the installer from the extracted folder.

```sh
./install.sh
```

Open **SoundDeck** in the applications menu. Its desktop entry opens the local interface in your browser. An XDG autostart entry starts the service at login. The EQ creates a temporary stereo sink called **SoundDeck EQ** and forwards the processed signal to your selected output. Bypassing EQ restores the previous route.

Both Unix installers support `--no-start` and `--no-startup`. To use your phone, pass the host's actual private IPv4 address and subnet when installing, for example `./install.sh --lan 192.168.1.25/24`. The default is loopback. On Windows, phone access uses interfaces with a **Private** network profile. If the host firewall prompts for access, select the private network.

## Use the deck

- **Desktop and phone.** On the host, open `http://127.0.0.1:8765/`. Choose **Phone access** and open the pairing link on your phone while on the same trusted LAN. The service uses HTTP. Keep the host awake and signed in. Each host stores its own profiles, track index and pairing key.
- **Mixer & media.** Select a playback device and a recording device. Use the dial or slider to set their level. Windows shows endpoint meters and follows the active system media session, including album art, TV and movie indicators when the player supplies metadata. Linux transport uses MPRIS through playerctl. The macOS transport follows Apple Music. Unix players show available track text with a generic record label.
- **Sound studio.** The spectrum covers 25 Hz to 20 kHz. Drag a point to shape the EQ, or use the band selector and gain buttons for half-decibel steps. Positive gain reserves headroom. Enable EQ to hear the curve. Save and load named curves from any paired screen. Windows uses the Audient EVO 4 **Loop-back 1/2** playback device for processing. Windows and Linux can monitor the output spectrum with EQ bypassed. On macOS the spectrum measures the processed BlackHole route. Exclusive-mode or explicitly routed apps may continue to use a different output.
- **Speaker calibration.** Choose a speaker and a physical microphone. Place the mic at ear height at the listening position, pause playback and turn off direct mic monitoring. **Start measurement** plays a short series of tones. The deck checks signal quality across eight bands from 63 Hz to 8 kHz and suggests cuts of up to 6 dB. Review the measured response and suggested curve, then choose **Use correction** and save a profile. The measurement includes the microphone's own response.
- **Music.** Search YouTube Music, SoundCloud or the local track index. **Auto** prioritizes detected provider tabs on Windows and supported macOS browsers. Linux searches both providers in Auto mode. **Play** sends the track to the host. Windows and macOS try to reuse a supported provider tab. Linux and the browser fallback open the track URL in the default browser. A provider may require sign-in or a click to begin playback. The local index can find previously discovered tracks offline. Streaming requires the provider.

## Updates and stored data

Bypass EQ and close the desktop window before updating. Stop SoundDeck using its Windows scheduled task, macOS LaunchAgent, or Linux service process, then extract the new release and run its installer. Your personal data lives in `%LOCALAPPDATA%\SoundDeck` on Windows, `~/Library/Application Support/SoundDeck` on macOS and `${XDG_DATA_HOME:-~/.local/share}/sounddeck` on Linux. Restart SoundDeck after changing an installation. To revoke all phone pairings, stop the service, remove its `pairing-key.txt` and start it again.

## Build and verify

`python scripts/package.py` creates the release archives and SHA-256 manifest in `dist/`. The GitHub Actions workflow installs the archives on Windows, macOS and Ubuntu, exercises the installed HTTP controller, and routes a tone through a virtual Linux speaker. Windows desktop sources and build scripts are in `desktop/`. The bundled WebView2 redistributables and notices are under `desktop/` and `notices/`.
