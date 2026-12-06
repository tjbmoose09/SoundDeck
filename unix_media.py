"""MPRIS on Linux and the Music application on macOS."""
import subprocess
import sys


def run(*args):
    try:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=2.5)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return ""
    return proc.stdout.strip() if proc.returncode == 0 else ""


def state():
    if sys.platform == "darwin":
        text = run("osascript", "-l", "JavaScript", "-e", """
            const m=Application('Music'); if(m.running() && m.playerState()!=='stopped') {
                const t=m.currentTrack(); [m.playerState(), t.name(), t.artist()].join('\\t');
            }""")
        if not text:
            return {"session": None}
        fields = text.split("\t") + ["", ""]
        source, app = "Music", "Apple Music"
        status, title, artist = fields[:3]
    else:
        text = run("playerctl", "--all-players", "metadata", "--format",
                   "{{playerInstance}}\t{{status}}\t{{title}}\t{{artist}}")
        rows = [line.split("\t") for line in text.splitlines() if "\t" in line]
        if not rows:
            return {"session": None}
        fields = next((r for r in rows if len(r)>1 and r[1]=="Playing"), rows[0]) + ["", ""]
        source, status, title, artist = fields[:4]
        app = source.split(".")[0]
    return {"session": {"source": source, "app": app, "playing": status.lower()=="playing",
                        "kind": "music" if artist else "unknown", "title": title, "artist": artist,
                        "status": status.capitalize(), "artwork": None,
                        "controls": {"playPause": True, "previous": True, "next": True}}}


def change(action, source):
    current = state().get("session")
    if not current or current["source"] != source:
        raise ValueError("The active player changed.")
    if sys.platform == "darwin":
        verb = {"playPause":"playpause","previous":"previous track","next":"next track"}[action]
        cmd = ["osascript", "-e", 'tell application "Music" to ' + verb]
    else:
        cmd = ["playerctl", "--player=" + source, {"playPause":"play-pause","previous":"previous","next":"next"}[action]]
    try:
        subprocess.run(cmd, capture_output=True, timeout=3, check=True)
    except (subprocess.SubprocessError, OSError) as error:
        raise ValueError("This player could not apply the requested transport control.") from error


def image(token):
    return None
