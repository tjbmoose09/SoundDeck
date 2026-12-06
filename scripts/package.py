"""Build the three SoundDeck release archives from an explicit runtime file list."""
from pathlib import Path
import argparse
import hashlib
import tarfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
COMMON = """README.md requirements.txt dsp.py streams.py studio.py platform_audio.py music.py server.py""".split()
UNIX = """open_deck.py install.sh scripts/install_unix.py unix_streams.py unix_media.py linux_audio.py mac_audio.py mac_browser.js""".split()
WINDOWS = """audio.py media.py launch.pyw SoundDeck.ico Install-Windows.ps1 Install-Startup.ps1""".split()


def assets(folder):
    return [str(p.relative_to(ROOT).as_posix()) for p in (ROOT/folder).iterdir() if p.is_file()]


def build(out, version):
    out.mkdir(parents=True, exist_ok=True)
    hashes = []
    for platform in ("windows-x64", "macos", "linux"):
        files = COMMON + assets("web")
        if platform == "windows-x64":
            files += WINDOWS + assets("desktop") + assets("notices")
            path = out/f"SoundDeck-{version}-{platform}.zip"
            with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
                for name in sorted(files):
                    archive.write(ROOT/name, "SoundDeck/"+name)
        else:
            files += UNIX
            path = out/f"SoundDeck-{version}-{platform}.tar.gz"
            with tarfile.open(path, "w:gz") as archive:
                for name in sorted(files):
                    info = archive.gettarinfo(str(ROOT/name), "SoundDeck/"+name)
                    info.uid = info.gid = 0
                    info.uname = info.gname = ""
                    info.mode = 0o755 if name == "install.sh" else 0o644
                    with (ROOT/name).open("rb") as data:
                        archive.addfile(info, data)
        hashes.append(hashlib.sha256(path.read_bytes()).hexdigest()+"  "+path.name)
    for video in sorted((ROOT/"demos").glob("*.mp4")):
        hashes.append(hashlib.sha256(video.read_bytes()).hexdigest()+"  "+video.name)
    (out/"SHA256SUMS").write_text("\n".join(hashes)+"\n", encoding="ascii")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT/"dist")
    parser.add_argument("--version", default="1.0.0")
    args = parser.parse_args()
    build(args.out, args.version)
