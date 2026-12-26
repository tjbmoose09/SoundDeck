"""Run under dbus-run-session with no other players. Exercise two live MPRIS services."""
import asyncio
from pathlib import Path
import sys

from dbus_fast import Message, Variant

sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import mpris_remote as remote


async def player(name):
    bus = await remote.MessageBus().connect()
    log = []
    props = {
        "PlaybackStatus": Variant("s", "Playing"),
        "Position": Variant("x", 12000000),
        "Metadata": Variant("a{sv}", {
            "mpris:trackid": Variant("o", "/track/1"), "mpris:length": Variant("x", 180000000),
            "xesam:title": Variant("s", "Song " + name), "xesam:artist": Variant("as", ["A", "B"])}),
        "CanControl": Variant("b", True), "CanPause": Variant("b", True),
        "CanSeek": Variant("b", True), "Shuffle": Variant("b", False),
        "LoopStatus": Variant("s", "None"), "Rate": Variant("d", 1.0),
        "MinimumRate": Variant("d", 0.5), "MaximumRate": Variant("d", 2.0)
    }

    def handle(msg):
        if msg.path != remote.PATH:
            return None
        if msg.member == "GetAll":
            return Message.new_method_return(msg, "a{sv}", [props])
        if msg.member == "Get":
            return Message.new_method_return(msg, "v", [Variant("s", name)])
        log.append((msg.member, msg.body))
        return Message.new_method_return(msg)

    bus.add_message_handler(handle)
    await bus.request_name(remote.ROOT + "." + name)
    return bus, log


async def verify():
    a, first = await player("demoA")
    b, second = await player("demoB")
    try:
        result = await remote.request(None)
        assert not result["partial"]
        left, right = result["sessions"]
        assert left["app"] == "demoA" and right["app"] == "demoB"
        assert right["duration"] == 180 and right["position"] == 12 and right["artist"] == "A, B"
        base = {"source": right["source"], "track": right["track"]}
        for action, value in [("playPause", None), ("seek", 21.5), ("shuffle", True),
                              ("repeat", "all"), ("rate", 1.25)]:
            await remote.request(dict(base, action=action, value=value))
        assert not first
        assert second[:2] == [("Pause", []), ("SetPosition", ["/track/1", 21500000])]
        assert [(args[1], args[2].value) for verb, args in second[2:] if verb == "Set"] == [
            ("Shuffle", True), ("LoopStatus", "Playlist"), ("Rate", 1.25)]
        for change in [dict(action="next"), dict(action="seek", value=2, track="gone"),
                       dict(action="seek", value=181), dict(action="rate", value=3)]:
            try:
                await remote.request({**base, **change})
            except ValueError:
                pass
            else:
                raise AssertionError(change)
        assert len(second) == 5
        b.disconnect()
        await b.wait_for_disconnect()
        b, replacement = await player("demoB")
        try:
            await remote.request(dict(base, action="playPause"))
        except ValueError:
            pass
        else:
            raise AssertionError("A restarted player inherited the previous session")
        assert not replacement and not first
        print("Verified live MPRIS targeting, capability checks, timeline, shuffle, repeat, speed and restart.")
    finally:
        a.disconnect()
        b.disconnect()
        await asyncio.gather(a.wait_for_disconnect(), b.wait_for_disconnect())


if __name__ == "__main__":
    asyncio.run(verify())
