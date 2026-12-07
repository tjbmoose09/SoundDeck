"""Install the SoundDeck service and a desktop shortcut for the signed-in user."""
import argparse
import ipaddress
import os
from pathlib import Path
import plistlib
import shlex
import shutil
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parents[1]


def executable(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf8")
    path.chmod(0o755)


def desktop_file(path, launcher, icon, serve=False):
    # The Desktop Entry Exec field has its own quoting rules.
    quoted = str(launcher).replace("\\", "\\\\").replace('"','\\"').replace("$","\\$").replace("\x60","\\\x60").replace("%","%%")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('[Desktop Entry]\nType=Application\nName=SoundDeck\nExec="' + quoted + '"' +
                    (' --serve' if serve else '') + '\nTerminal=false\nCategories=AudioVideo;Audio;\nIcon=' + str(icon) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-start", action="store_true", help="install without starting the service")
    parser.add_argument("--no-startup", action="store_true", help="skip login registration")
    parser.add_argument("--lan", metavar="IP/PREFIX", help="allow paired phones on this private IPv4 subnet")
    args = parser.parse_args()
    mac = sys.platform == "darwin"
    if mac and not (ROOT/"mac_audio.py").exists():
        parser.error("This is the Linux distribution. The archived macOS preview is in the v1.0.0 release.")
    if not mac and sys.platform != "linux":
        parser.error("Use Install-Windows.ps1 on Windows.")
    if sys.version_info < (3, 12):
        parser.error("Use Python 3.12 or newer.")
    if args.lan:
        net = ipaddress.ip_interface(args.lan)
        if not any(isinstance(net, ipaddress.IPv4Interface) and net.network.subnet_of(ipaddress.ip_network(block))
                   for block in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")):
            parser.error("Provide your computer's private LAN IPv4 address and prefix.")
    if not mac:
        missing = [p for p in ("pactl","parec","pacat","xdg-open") if not shutil.which(p)]
        if missing:
            parser.error("Missing " + ", ".join(missing) + ". Install pulseaudio-utils and xdg-utils first.")
    home = Path.home()
    data = home/"Library/Application Support/SoundDeck" if mac else Path(os.getenv("XDG_DATA_HOME",home/".local/share"))/"sounddeck"
    app = data/"app"
    app.mkdir(mode=0o700, parents=True, exist_ok=True)
    source_files = [*ROOT.glob("*.py"), ROOT/"requirements.txt"]
    if mac:
        source_files.append(ROOT/"mac_browser.js")
    for src in source_files:
        shutil.copy2(src, app/src.name)
    shutil.copytree(ROOT/"web", app/"web", dirs_exist_ok=True)
    (app/"web"/"youtube.js").unlink(missing_ok=True)
    python = data/"venv/bin/python"
    if not python.exists():
        venv.EnvBuilder(with_pip=True).create(data/"venv")
    subprocess.run([str(python),"-m","pip","install","--disable-pip-version-check","-r",str(app/"requirements.txt")],check=True)
    env = {"SOUNDDECK_DATA_DIR": str(data)}
    if args.lan:
        env["SOUNDDECK_LAN"] = args.lan
    launcher = data/"SoundDeck"
    exports = "".join("export " + k + "=" + shlex.quote(v) + "\n" for k,v in env.items())
    executable(launcher, "#!/bin/sh\nset -eu\n" + exports +
               "exec " + shlex.quote(str(python)) + " " + shlex.quote(str(app/"open_deck.py")) + ' "$@"\n')
    if mac:
        bundle = home/"Applications/SoundDeck.app/Contents"
        executable(bundle/"MacOS/SoundDeck", "#!/bin/sh\nexec " + shlex.quote(str(launcher)) + "\n")
        info = {"CFBundleIdentifier":"io.github.sounddeck.controller","CFBundleName":"SoundDeck","CFBundleExecutable":"SoundDeck",
                "CFBundlePackageType":"APPL","CFBundleShortVersionString":"1.0.0",
                "NSMicrophoneUsageDescription":"SoundDeck measures your speakers with the microphone when you start calibration."}
        (bundle/"Info.plist").write_bytes(plistlib.dumps(info))
        if not args.no_startup:
            target = home/"Library/LaunchAgents/io.github.sounddeck.controller.plist"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(plistlib.dumps({"Label":"io.github.sounddeck.controller","ProgramArguments":[str(launcher),"--serve"],
                                               "RunAtLoad":True,"EnvironmentVariables":env}))
            if not args.no_start:
                domain = "gui/" + str(os.getuid())
                subprocess.run(["launchctl","bootout",domain+"/io.github.sounddeck.controller"],capture_output=True)
                subprocess.run(["launchctl","bootstrap",domain,str(target)],check=True)
    else:
        icons = app/"web/icon-192.png"
        desktop_file(data.parent/"applications/SoundDeck.desktop", launcher, icons)
        if not args.no_startup:
            desktop_file(Path(os.getenv("XDG_CONFIG_HOME",home/".config"))/"autostart/SoundDeck.desktop",launcher,icons,True)
    if not args.no_start:
        subprocess.run([str(launcher)], check=True)
    print("SoundDeck installed at " + str(app))
    print("Open SoundDeck from your applications or visit http://127.0.0.1:8765/.")


if __name__ == "__main__":
    main()
