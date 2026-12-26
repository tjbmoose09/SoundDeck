"""Run with dbus-run-session. Test playerctl against a real, isolated MPRIS service."""
from pathlib import Path
import os
import sys
import subprocess
import tempfile
import time

IFACE = "org.mpris.MediaPlayer2.Player"
FIRST = "https://music.youtube.com/watch?v=aaaaaaaaaaa"
SECOND = "https://music.youtube.com/watch?v=bbbbbbbbbbb"
PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9ZzvMAAAAASUVORK5CYII="


def serve():
    import dbus
    import dbus.service
    from dbus.mainloop.glib import DBusGMainLoop
    from gi.repository import GLib
    DBusGMainLoop(set_as_default=True)
    props = "org.freedesktop.DBus.Properties"
    class Player(dbus.service.Object):
        url = FIRST
        status = "Playing"
        @dbus.service.method(props, in_signature="s",out_signature="a{sv}")
        def GetAll(self, interface):
            if interface == IFACE:
                return {"PlaybackStatus":self.status,"CanControl":True,"CanPlay":True,"CanPause":True,
                        "CanGoNext":True,"CanGoPrevious":True,"Metadata":dbus.Dictionary({
                            "xesam:url":self.url,"xesam:title":"Demo track","xesam:artist":dbus.Array(["Demo artist"],signature="s"),
                            "mpris:artUrl":PNG,"mpris:trackid":dbus.ObjectPath("/demo/track")},signature="sv")}
            return {"Identity":"SoundDeck test player","DesktopEntry":"sounddecktest","CanRaise":False,"CanQuit":False}
        @dbus.service.method(props,in_signature="ss",out_signature="v")
        def Get(self, interface, name): return self.GetAll(interface)[name]
        @dbus.service.method(IFACE,in_signature="s")
        def OpenUri(self, uri):
            self.url = str(uri)
            self.status = "Paused"
        @dbus.service.method(IFACE)
        def Play(self): self.status = "Playing"
        @dbus.service.method(IFACE)
        def PlayPause(self): self.status = "Paused" if self.status=="Playing" else "Playing"

    bus = dbus.service.BusName("org.mpris.MediaPlayer2.chromium.sounddecktest",bus=dbus.SessionBus())
    player = Player(bus,"/org/mpris/MediaPlayer2")
    GLib.MainLoop().run()


def verify(app):
    subprocess.run([sys.executable, str(Path(__file__).with_name("remote_mpris.py")), str(app)],
                   check=True, timeout=45)
    sys.path.insert(0, str(Path(app).resolve()))
    import unix_media
    from music import Music
    player = subprocess.Popen(["/usr/bin/python3", __file__, "--player"])
    try:
        for _ in range(50):
            if unix_media.provider_players(): break
            if player.poll() is not None: raise RuntimeError("Test player exited")
            time.sleep(.08)
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            music=Music(folder)
            assert music.detect()==["youtube"]
            session=unix_media.state()["session"]
            assert session["artist"]=="Demo artist" and session["kind"]=="music" and session["artwork"]
            assert unix_media.image(session["artwork"])[1]=="image/png"
            unix_media.change("playPause",session["source"])
            assert unix_media.state()["session"]["playing"] is False
            music.launch({"provider":"youtube","url":SECOND,"title":"Requested track"})
            assert "Playing" in music.status()["message"] and "sounddecktest" in music.status()["message"]
            assert unix_media.run("playerctl","metadata","xesam:url")==SECOND
            opener = folder/"xdg-open"
            opener.write_text('#!/bin/sh\nprintf "%s" "$1" > "$SOUNDDECK_TEST_URI"\n')
            opener.chmod(0o755)
            os.environ["PATH"] = str(folder)+os.pathsep+os.environ["PATH"]
            os.environ["SOUNDDECK_TEST_URI"] = str(folder/"opened")
            link="https://soundcloud.com/demo/example"
            music.launch({"provider":"soundcloud","url":link,"title":"Example"})
            assert (folder/"opened").read_text()==link
            video="https://www.youtube.com/watch?v=ccccccccccc&t=12s"
            music.launch({"provider":"video","url":video,"title":"Video"})
            assert (folder/"opened").read_text()==video
            unix_media.run("playerctl","open","https://www.youtube.com/watch?v=aaaaaaaaaaa")
            music.launch({"provider":"video","url":video,"title":"Video"})
            assert unix_media.run("playerctl","metadata","xesam:url")==video
            assert "Playing" in music.status()["message"] and "chromium" in music.status()["message"]
            print("Verified MPRIS discovery, play/pause, album art, URI reuse, confirmed playback and unmatched-provider browser handoff.")
    finally:
        player.terminate()
        player.wait(timeout=5)


if __name__=="__main__":
    if sys.argv[1]=="--player": serve()
    else: verify(sys.argv[1])
