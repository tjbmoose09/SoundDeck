"""Offline remote control, simulated LAN, and persistence checks."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
import ipaddress
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

APP = Path(sys.argv.pop(1) if len(sys.argv) > 1 else ".").resolve()
sys.path.insert(0, str(APP))
from pairing import Pairings
from remote import validate


class PairingTests(unittest.TestCase):
    def test_once_expiry_and_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            pairs = Pairings(root)
            code = pairs.issue()
            with patch("pairing.time.monotonic", return_value=10**15):
                self.assertIsNone(pairs.exchange(code, "test", "phone"))
            code = pairs.issue()
            with ThreadPoolExecutor(max_workers=5) as pool:
                results = list(pool.map(lambda n: pairs.exchange(code, str(n), "phone"), range(5)))
            keys = list(filter(None, results))
            self.assertEqual(len(keys), 1)
            key = keys[0]
            self.assertTrue(pairs.devices()[0]["active"])
            with patch("pairing.time.time", return_value=10**15):
                self.assertFalse(pairs.devices()[0]["active"])
            pairs.close()
            self.assertNotIn(key.encode(), (root / "devices.sqlite3").read_bytes())
            pairs = Pairings(root)
            self.assertFalse(pairs.devices()[0]["active"])
            self.assertTrue(pairs.authenticate(key, "wifi"))
            self.assertEqual(pairs.devices()[0]["address"], "wifi")
            pairs.manage("revokeAll")
            pairs.close()
            pairs = Pairings(root)
            self.assertIsNone(pairs.authenticate(key, "wifi"))
            pairs.close()

    def test_control_validation(self):
        for action, value in (("rate", True), ("rate", float("inf")), ("repeat", "playlist"),
                              ("shuffle", 1), ("seek", -1), ("seek", float("nan")), ("other", 0)):
            with self.assertRaises(ValueError):
                validate(dict(action=action, value=value, source="a", track="x"))

    def test_http(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, SOUNDDECK_DATA_DIR=tmp):
            import server

            class SimulatedPhone(server.Request):
                def allowed_host(self):
                    ok = super().allowed_host()
                    if self.headers.get("Test-Phone"):
                        self.is_local = False
                    return ok

            server.LOCAL_DATA = Path(tmp)
            server.STUDIO = server.MUSIC = Mock()
            server.LAN = (ipaddress.ip_interface("192.168.1.3/24"),)
            with server.Server(("127.0.0.1", 0), SimulatedPhone) as http:
                server.PORT = http.server_address[1]
                worker = threading.Thread(target=http.serve_forever, daemon=True)
                worker.start()

                def req(path, body=None, phone=None, status=200, **extra):
                    client = HTTPConnection("127.0.0.1", server.PORT, timeout=4)
                    headers = {"X-SoundDeck": "1", "Content-Type": "application/json", **extra}
                    if phone is not None:
                        headers.update({"Test-Phone": "1", "X-SoundDeck-Key": phone})
                    client.request("POST" if body is not None else "GET", "/api/" + path,
                                   json.dumps(body) if body is not None else None, headers)
                    res = client.getresponse()
                    data = json.loads(res.read())
                    client.close()
                    self.assertEqual(res.status, status, (path, data))
                    return data

                try:
                    req("devices", status=403, Origin="http://other")
                    req("remote", phone="x"*32, status=401)
                    req("devices", {"action": "invite"}, phone="", status=403)
                    keys = []
                    for label in ("Phone", "Tablet"):
                        invite = req("devices", {"action": "invite"})
                        self.assertIn("#pair=" + invite["code"], invite["links"][0])
                        self.assertTrue(invite["images"][0].startswith("data:image/png;base64,"))
                        req("remote", phone=invite["code"], status=401)
                        body = dict(code=invite["code"], name=label)
                        req("pair", body, "", 401, Origin="http://other")
                        keys.append(req("pair", body, "")["key"])
                        req("pair", body, "", 401)
                    a, b = keys
                    self.assertNotEqual(a, b)
                    self.assertEqual(req("access", phone=a), {"desktop": False})
                    req("devices", phone=a, status=403)
                    req("devices", {"action": "revokeAll"}, a, 403)
                    rows = req("devices")["devices"]
                    self.assertEqual(len(rows), 2)
                    self.assertNotIn("digest", rows[0])
                    first = next(d["id"] for d in rows if d["name"] == "Phone")
                    data = req("devices", dict(action="rename", id=first, name="Bedside"))
                    self.assertIn("Bedside", [d["name"] for d in data["devices"]])
                    with patch.object(server.media, "sessions", return_value={"sessions": []}), \
                         patch.object(server.media, "control") as send:
                        self.assertEqual(req("remote", phone=b)["sessions"], [])
                        req("remote", {"source": "app", "action": "invalid"}, b, 400)
                        body = {"source": "app", "action": "playPause"}
                        req("remote", body, a)
                        req("devices", dict(action="revoke", id=first))
                        req("remote", body, a, 401)
                        req("media", phone=a, status=401)
                        req("state", phone=a, status=401)
                        req("studio", phone=a, status=401)
                        req("music", {"action": "status"}, a, 401)
                        send.assert_called_once_with(body)
                        req("remote", phone=b)
                    req("unpair", {}, b)
                    req("access", phone=b, status=401)
                    history = req("devices")
                    self.assertEqual(history["devices"], [])
                    self.assertEqual(history["activity"][0]["event"], "Removed")
                    self.assertFalse(req("devices", {"action": "clearHistory"})["activity"])
                    code = req("devices", {"action": "invite"})["code"]
                    req("devices", {"action": "revokeAll"})
                    req("pair", dict(code=code, name="again"), "", 401)
                finally:
                    http.shutdown()
                    worker.join()


class WindowsTests(unittest.TestCase):
    def test_two_players_same_app(self):
        if not (APP / "media.py").exists():
            self.skipTest("Windows backend excluded from Linux package")
        import media
        status = NS(PLAYING=1, CLOSED=0)
        repeat = NS(NONE=0, TRACK=1, LIST=2)

        def player(title):
            controls = NS(is_play_pause_toggle_enabled=True, is_next_enabled=True, is_previous_enabled=False,
                          is_stop_enabled=True, is_playback_position_enabled=True, is_repeat_enabled=True,
                          is_shuffle_enabled=True, is_playback_rate_enabled=True, is_fast_forward_enabled=False,
                          is_rewind_enabled=False, is_pause_enabled=True)
            playing = NS(name="PLAYING")
            status.PLAYING = playing
            info = NS(playback_status=playing, playback_rate=1, auto_repeat_mode=0, is_shuffle_active=False,
                      controls=controls, playback_type=None)
            props = NS(title=title, artist="Artist", album_title="Album", subtitle="", thumbnail=None)
            timeline = NS(start_time=timedelta(seconds=5), end_time=timedelta(seconds=185),
                          position=timedelta(seconds=30), min_seek_time=timedelta(seconds=5),
                          max_seek_time=timedelta(seconds=185), last_updated_time=datetime.now(timezone.utc))
            return NS(source_app_user_model_id="chrome.exe", get_playback_info=lambda: info,
                      get_timeline_properties=lambda: timeline, try_get_media_properties_async=AsyncMock(return_value=props),
                      try_pause_async=AsyncMock(return_value=True), try_change_playback_position_async=AsyncMock(return_value=True),
                      try_change_shuffle_active_async=AsyncMock(return_value=True), try_skip_next_async=AsyncMock(return_value=True))

        one, two = player("Movie"), player("Playlist")
        live = [one, two]
        with patch.multiple(media, create=True, identity=id, Status=status, Repeat=repeat, _open={},
                            _remote_manager=NS(get_sessions=lambda: live), classify=lambda *_: "music"):
            a, b = asyncio.run(media.list_players())["sessions"]
            self.assertNotEqual(a["source"], b["source"])
            live.reverse()
            self.assertEqual(b["source"], asyncio.run(media.list_players())["sessions"][0]["source"])

            def send(action, **params):
                asyncio.run(media.send_remote(dict(source=b["source"], action=action, **params)))
            send("playPause")
            one.try_pause_async.assert_not_awaited()
            two.try_pause_async.assert_awaited_once()
            send("seek", track=b["track"], value=15)
            two.try_change_playback_position_async.assert_awaited_once_with(200000000)
            send("shuffle", value=True)
            two.try_change_shuffle_active_async.assert_awaited_once_with(True)
            with self.assertRaises(ValueError):
                send("seek", track="expired", value=15)
            with self.assertRaises(ValueError):
                send("previous")
            live.remove(two)
            with self.assertRaises(ValueError):
                send("next")
            one.try_skip_next_async.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
