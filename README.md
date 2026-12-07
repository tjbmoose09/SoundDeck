# SoundDeck

SoundDeck gives the computer that plays your audio a mixing desk you can use from its desktop or a paired phone. Set speaker and microphone levels, control playback, watch a live spectrum, shape a ten-band EQ and save the result as a listening profile. Audio processing stays on the host. Your phone sends controls over the local network.

[Download SoundDeck for Linux](https://github.com/tjbmoose09/SoundDeck/releases/download/v1.1.0/SoundDeck-1.1.0-linux.tar.gz) · [Windows and other release files](https://github.com/tjbmoose09/SoundDeck/releases/latest)

## Watch the controls

| Walkthrough | What you will see |
| --- | --- |
| [Live Linux EQ](https://github.com/tjbmoose09/SoundDeck/releases/download/v1.1.0/linux-live.mp4) | Follow two tones through a live PipeWire session, cut 1 kHz by 9 dB and bypass the route. |
| [Mixer and media](https://github.com/tjbmoose09/SoundDeck/releases/download/v1.1.0/mixer-and-media.mp4) | Change outputs, adjust volume, mute the microphone, use transport controls and find phone pairing. |
| [EQ and calibration](https://github.com/tjbmoose09/SoundDeck/releases/download/v1.1.0/eq-and-calibration.mp4) | Read the spectrum, edit a band, save a curve and review a room measurement. |
| [Music search and playback](https://github.com/tjbmoose09/SoundDeck/releases/download/v1.1.0/music-search.mp4) | Search a provider, open a track on the host and find it again in the local index. |

The Linux clip records the shipping UI connected to a running PipeWire audio graph with virtual speakers. The other three clips use the same UI with sample devices, tracks and measurements. Each includes narration and on-screen captions.

## Install

Download the archive for your OS and extract it before running the installer. Each installer sets up Python dependencies in a private environment and registers SoundDeck for your desktop login. The computer needs an active audio session. The service listens on TCP 8765.

### Linux desktop

Use Python 3.12 or newer with pip and venv, and a user session running PulseAudio or PipeWire with PulseAudio compatibility. On Debian or Ubuntu the utility packages are `python3-venv pulseaudio-utils xdg-utils playerctl`. Install those with your package manager, then run the installer from the extracted folder.

```sh
./install.sh
```

Open **SoundDeck** in the applications menu. Its desktop entry opens the local interface in your browser. An XDG autostart entry starts the service at login. The EQ creates a temporary stereo sink called **SoundDeck EQ** and forwards the processed signal to your selected output. Bypassing EQ restores the previous route.

The Linux installer supports `--no-start` and `--no-startup`. To use your phone, pass the host's actual private IPv4 address and subnet when installing, for example `./install.sh --lan 192.168.1.25/24`. The default is loopback. On Windows, phone access uses interfaces with a **Private** network profile. If the host firewall prompts for access, select the private network.

### Windows x64

Install 64-bit Python 3.13 and the Microsoft Edge WebView2 Runtime. Open PowerShell in the extracted SoundDeck folder.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Install-Windows.ps1
```

Open **SoundDeck** from Start. The dedicated desktop window can be pinned from its taskbar menu. Task Scheduler runs the **SoundDeck** task when you sign in. The program installs in `%LOCALAPPDATA%\Programs\SoundDeck`. The installer accepts `-Python` for a specific Python executable, `-NoStart` to defer launch and `-NoStartup` to skip login registration.

The archived macOS preview and its installation guide are available in the [v1.0.0 release](https://github.com/tjbmoose09/SoundDeck/releases/tag/v1.0.0).

## Use the deck

- **Desktop and phone.** On the host, open `http://127.0.0.1:8765/`. Choose **Phone access** and open the pairing link on your phone while on the same trusted LAN. The service uses HTTP. Keep the host awake and signed in. Each host stores its own profiles, track index and pairing key.
- **Mixer & media.** Select a playback device and a recording device. Use the dial or slider to set their level. Windows shows endpoint meters and follows the active system media session, including album art, TV and movie indicators when the player supplies metadata. Linux reads the active MPRIS player through playerctl. The record can show embedded cover images and artwork from supported music-service image hosts. Local video files use a video or episodic TV icon when their metadata identifies them.
- **Sound studio.** The spectrum covers 25 Hz to 20 kHz. Drag a point to shape the EQ, or use the band selector and gain buttons for half-decibel steps. Positive gain reserves headroom. Enable EQ to hear the curve. Save and load named curves from any paired screen. Windows uses the Audient EVO 4 **Loop-back 1/2** playback device for processing. Windows and Linux can monitor the output spectrum with EQ bypassed. Exclusive-mode or explicitly routed apps may continue to use a different output.
- **Speaker calibration.** Choose a speaker and a physical microphone. Place the mic at ear height at the listening position, pause playback and turn off direct mic monitoring. **Start measurement** plays a short series of tones. The deck checks signal quality across eight bands from 63 Hz to 8 kHz and suggests cuts of up to 6 dB. Review the measured response and suggested curve, then choose **Use correction** and save a profile. The measurement includes the microphone's own response.
- **Music.** Search YouTube Music, SoundCloud or the local track index. **Auto** prioritizes detected players and searches both catalogs when neither is identified. On Linux, SoundDeck looks for an MPRIS player reporting the matching provider. It asks that player to open the track and checks its reported URL and playback state. If the player cannot open the track or confirm the URL, SoundDeck sends it to the default browser. Windows first tries to reuse a supported provider tab. A provider may require sign-in or a click to begin playback. The local index can find previously discovered tracks offline. Streaming requires the provider.

### YouTube videos

Open **YouTube** to search the regular video catalog by title or channel, or paste a watch, youtu.be, Shorts or live video link and choose **Load video**. A timestamp in a shared link carries over to the embedded player. Results and pasted video titles also appear in the local index.

On a paired phone, **Play on** defaults to **Host PC**. SoundDeck sends the video to an open deck on the host. If no deck answers, it opens a local SoundDeck player in the host’s default browser. Choose **This device** to watch inside the phone’s SoundDeck page. If YouTube requires a click, use the play button in the video. For videos with embedding restrictions, choose **Open on YouTube**. **Close video** stops the embedded player.

## Updates and stored data

Bypass EQ and close the desktop window before updating. Stop SoundDeck using its Windows scheduled task or Linux service process, then extract the new release and run its installer. Your personal data lives in `%LOCALAPPDATA%\SoundDeck` on Windows and `${XDG_DATA_HOME:-~/.local/share}/sounddeck` on Linux. Restart SoundDeck after changing an installation. To revoke all phone pairings, stop the service, remove its `pairing-key.txt` and start it again.

## Build and verify

`python scripts/package.py` creates the release archives and SHA-256 manifest in `dist/`. The verification workflow targets Windows and two Linux audio configurations, PipeWire-Pulse and PulseAudio. Linux tests send a tone through EQ, read the output spectrum, restore routing, and exercise MPRIS transport and browser handoff on a private D-Bus session. Windows desktop sources and build scripts are in `desktop/`. The bundled WebView2 redistributables and notices are under `desktop/` and `notices/`.
