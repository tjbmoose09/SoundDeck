"""One-use LAN invites and revocable, browser-specific credentials."""
import hashlib
import hmac
import secrets
import sqlite3
import threading
import time


class Pairings:
    TTL = 300
    ACTIVE = 15

    def __init__(self, directory):
        self.lock = threading.Lock()
        self.invite = None
        self.seen = {}
        self.db = sqlite3.connect(directory / "devices.sqlite3", check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        with self.db:
            self.db.execute("""CREATE TABLE IF NOT EXISTS devices (
                id TEXT PRIMARY KEY, digest BLOB NOT NULL UNIQUE, name TEXT NOT NULL,
                paired INTEGER NOT NULL, last INTEGER NOT NULL, address TEXT NOT NULL
            )""")

            self.db.execute("""CREATE TABLE IF NOT EXISTS activity (
                seq INTEGER PRIMARY KEY AUTOINCREMENT, stamp INTEGER NOT NULL,
                name TEXT NOT NULL, event TEXT NOT NULL, address TEXT NOT NULL
            )""")

    def _record(self, name, event, address):
        self.db.execute("INSERT INTO activity(stamp, name, event, address) VALUES (?, ?, ?, ?)",
                        (int(time.time()), name, event, address))
        self.db.execute("DELETE FROM activity WHERE seq <= (SELECT MAX(seq) - 25 FROM activity)")

    def activity(self):
        with self.lock:
            return [dict(row) for row in self.db.execute(
                "SELECT stamp, name, event, address FROM activity ORDER BY seq DESC")]

    def issue(self):
        with self.lock:
            code = secrets.token_hex(10)
            self.invite = code, time.monotonic() + self.TTL
            return code

    @staticmethod
    def label(name):
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 48 or not name.strip().isprintable():
            raise ValueError("Enter a device name of 1 to 48 characters.")
        return name.strip()

    @staticmethod
    def digest(key):
        return hashlib.sha256(key.encode()).digest()

    def exchange(self, code, name, address):
        name = self.label(name)
        with self.lock:
            if (not self.invite or time.monotonic() >= self.invite[1] or
                    not isinstance(code, str) or
                    not hmac.compare_digest(code.strip().lower().encode(), self.invite[0].encode())):
                return None
            key = "sd2." + secrets.token_urlsafe(32)
            device = secrets.token_hex(12)
            now = int(time.time())
            with self.db:
                self.db.execute("INSERT INTO devices VALUES (?, ?, ?, ?, ?, ?)",
                                (device, self.digest(key), name, now, now, address))
                self._record(name, "Paired", address)
            self.invite = None
            self.seen[device] = now
            return key

    def authenticate(self, key, address):
        if not key.startswith("sd2.") or len(key) != 47:
            return None
        with self.lock:
            row = self.db.execute("SELECT id, name, last, address FROM devices WHERE digest=?",
                                  (self.digest(key),)).fetchone()
            if row is None:
                return None
            now = int(time.time())
            device = row["id"]
            resumed = now - self.seen.get(device, row["last"]) > self.ACTIVE
            self.seen[device] = now
            # Spectrum requests arrive several times per second. Batch disk writes.
            if resumed or now - row["last"] >= 30 or row["address"] != address:
                with self.db:
                    if resumed or row["address"] != address:
                        self._record(row["name"], "Reconnected", address)
                    self.db.execute("UPDATE devices SET last=?, address=? WHERE id=?", (now, address, device))
            return device

    def devices(self):
        with self.lock:
            now = int(time.time())
            result = []
            for row in self.db.execute("SELECT id, name, paired, last, address FROM devices ORDER BY paired DESC, id"):
                item = dict(row)
                item["last"] = self.seen.get(item["id"], item["last"])
                item["active"] = item["id"] in self.seen and now - item["last"] <= self.ACTIVE
                result.append(item)
            return result

    def manage(self, action, device=None, name=None):
        with self.lock, self.db:
            if action == "revokeAll":
                for row in self.db.execute("SELECT name, address FROM devices"):
                    self._record(row["name"], "Removed", row["address"])
                self.db.execute("DELETE FROM devices")
                self.invite = None
                self.seen.clear()
            elif action == "clearHistory":
                self.db.execute("DELETE FROM activity")
            elif action == "cancel":
                self.invite = None
            elif action in ("rename", "revoke") and isinstance(device, str):
                if action == "rename":
                    cursor = self.db.execute("UPDATE devices SET name=? WHERE id=?", (self.label(name), device))
                else:
                    row = self.db.execute("SELECT name, address FROM devices WHERE id=?", (device,)).fetchone()
                    if row:
                        self._record(row["name"], "Removed", row["address"])
                    cursor = self.db.execute("DELETE FROM devices WHERE id=?", (device,))
                    self.seen.pop(device, None)
                if not cursor.rowcount:
                    raise ValueError("This device is no longer paired.")
            else:
                raise ValueError("Invalid device action.")

    def pending(self):
        with self.lock:
            left = max(0, int(self.invite[1] - time.monotonic())) if self.invite else 0
            return {"remaining": left, "code": self.invite[0] if left else None}

    def close(self):
        with self.lock, self.db:
            self.db.executemany("UPDATE devices SET last=? WHERE id=?",
                                [(stamp, device) for device, stamp in self.seen.items()])
        self.db.close()
