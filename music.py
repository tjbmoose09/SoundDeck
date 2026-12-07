"""Search and index media, and hand playback to the selected device."""
import hashlib
import json
import logging
import os
import re
import secrets
import sqlite3
import subprocess
import threading
import time
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

import requests
import youtube_video

MUSIC_SERVICES = ("youtube", "soundcloud")
SERVICES = {"youtube": "YouTube Music", "soundcloud": "SoundCloud", "video": "YouTube"}
HELPER = Path(__file__).resolve().parent / "desktop" / "MusicWindow.exe"
CACHE_SECONDS = 15 * 60
LIMIT = 12
SC_PATH = re.compile(r"/[A-Za-z0-9_-]+/[A-Za-z0-9_-]+")
SC_RESERVED = {"search", "discover", "you", "pages", "charts", "upload", "settings", "stations", "terms-of-use"}


def valid_url(provider, url):
    if not isinstance(url, str):
        return False
    if provider == "youtube":
        return bool(re.fullmatch(r"https://music\.youtube\.com/watch\?v=[\w-]{11}", url, re.ASCII))
    if provider == "video":
        return url.startswith(youtube_video.WATCH) and bool(youtube_video.VIDEO_ID.fullmatch(url[len(youtube_video.WATCH):]))
    parts = urlsplit(url)
    return (provider == "soundcloud" and parts.scheme == "https" and parts.netloc == "soundcloud.com"
            and not parts.query and not parts.fragment and bool(SC_PATH.fullmatch(parts.path))
            and parts.path.split("/")[1].lower() not in SC_RESERVED)


class TrackLinks(HTMLParser):
    """Read the public track list SoundCloud includes in its search results page."""
    def __init__(self):
        super().__init__()
        self.noscript = self.heading = False
        self.path = ""
        self.title = []
        self.rows = []

    def handle_starttag(self, tag, attrs):
        if tag == "noscript":
            self.noscript = True
        if self.noscript and tag == "h2":
            self.heading = True
        if self.heading and tag == "a":
            self.path = dict(attrs).get("href") or ""
            self.title = []

    def handle_data(self, data):
        if self.path:
            self.title.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.path:
            url = "https://soundcloud.com" + self.path
            title = "".join(self.title).strip()
            if title and valid_url("soundcloud", url):
                self.rows.append((url, title, "@" + self.path.split("/")[1], ""))
            self.path = ""
        if tag == "h2":
            self.heading = False
        if tag == "noscript":
            self.noscript = self.heading = False


class TimedSession(requests.Session):
    def request(self, method, url, **kwargs):
        kwargs.setdefault("timeout", (3, 7))
        return super().request(method, url, **kwargs)


def catalog(provider, query):
    with TimedSession() as session:
        if provider == "video":
            return youtube_video.search(session, query, LIMIT)
        if provider == "youtube":
            from ytmusicapi import YTMusic
            rows = YTMusic(requests_session=session).search(query, filter="songs", limit=LIMIT)
            return [("https://music.youtube.com/watch?v=" + r["videoId"], r["title"],
                     ", ".join(a["name"] for a in r.get("artists", []) if a.get("name")), r.get("duration") or "")
                    for r in rows if r.get("videoId") and r.get("title")]
        response = session.get("https://soundcloud.com/search/sounds", params={"q": query},
                               headers={"User-Agent": "Mozilla/5.0 (compatible; SoundDeck/1.0)"})
        response.raise_for_status()
        page = response.content.decode("utf-8", "replace")
        if "<noscript><ul>" not in page and "<noscript>" not in page:
            raise RuntimeError("The SoundCloud search page was unavailable.")
        parser = TrackLinks()
        parser.feed(page)
        return parser.rows


def bridge(*args, timeout=8):
    if sys.platform != "win32":
        if sys.platform.startswith("linux") and args[0] == "list":
            from unix_media import provider_players
            return "\n".join(dict.fromkeys(row[0] for row in provider_players()))
        if sys.platform == "darwin" and args[0] in ("list", "reuse"):
            out = subprocess.run(["osascript", "-l", "JavaScript", str(HELPER.parent.parent/"mac_browser.js"), *args],
                                 capture_output=True, text=True, timeout=timeout, check=True).stdout.strip()
            return "mac|" + out if out and args[0]=="reuse" else out
        return ""
    run = subprocess.run([str(HELPER), *args], stdin=subprocess.DEVNULL, capture_output=True,
                         text=True, encoding="utf-8", errors="replace", timeout=timeout,
                         creationflags=subprocess.CREATE_NO_WINDOW, check=True)
    return run.stdout.strip()


class Music:
    def __init__(self, folder):
        self.db = folder / "music-index.sqlite3"
        self.player_lock = threading.Lock()
        self.detection_lock = threading.Lock()
        self.detected_at, self.players = 0., []
        self.pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="SoundDeck catalog")
        self.slots = threading.BoundedSemaphore(3)
        self.job = {}
        self.host_video = None
        with self.connection() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS tracks (
                    id TEXT UNIQUE NOT NULL, provider TEXT NOT NULL, url TEXT NOT NULL,
                    title TEXT NOT NULL, artist TEXT NOT NULL, duration TEXT NOT NULL, seen INTEGER NOT NULL
                );
                CREATE VIRTUAL TABLE IF NOT EXISTS terms USING fts5(title,artist,content='tracks',content_rowid='rowid');
                CREATE TRIGGER IF NOT EXISTS track_added AFTER INSERT ON tracks BEGIN
                    INSERT INTO terms(rowid,title,artist) VALUES(new.rowid,new.title,new.artist); END;
                CREATE TRIGGER IF NOT EXISTS track_removed AFTER DELETE ON tracks BEGIN
                    INSERT INTO terms(terms,rowid,title,artist) VALUES('delete',old.rowid,old.title,old.artist); END;
                CREATE TRIGGER IF NOT EXISTS track_updated AFTER UPDATE OF title,artist ON tracks BEGIN
                    INSERT INTO terms(terms,rowid,title,artist) VALUES('delete',old.rowid,old.title,old.artist);
                    INSERT INTO terms(rowid,title,artist) VALUES(new.rowid,new.title,new.artist); END;
                CREATE TABLE IF NOT EXISTS searches (
                    provider TEXT, query TEXT, stamp INTEGER, ids TEXT, PRIMARY KEY(provider,query)
                );
            """)

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.db, timeout=5)) as db:
            db.row_factory = sqlite3.Row
            with db:
                yield db

    def detect(self):
        with self.detection_lock:
            if time.monotonic() - self.detected_at > 4:
                try:
                    lines = bridge("list", timeout=4).splitlines()
                    self.players = list(dict.fromkeys(x for x in lines if x in SERVICES))
                except (OSError, subprocess.SubprocessError):
                    self.players = []
                self.detected_at = time.monotonic()
            return self.players.copy()

    def overview(self):
        with self.connection() as db:
            count = db.execute("SELECT count(*) FROM tracks").fetchone()[0]
        return {"players": self.detect(), "count": count}

    def local(self, query, provider=None):
        tokens = re.findall(r"[^\W_]+", query, re.UNICODE)
        if not tokens:
            return []
        expression = " AND ".join('"' + t + '"*' for t in tokens)
        with self.connection() as db:
            return [dict(row) for row in db.execute("""
                SELECT t.id,t.provider,t.title,t.artist,t.duration FROM terms
                JOIN tracks t ON t.rowid=terms.rowid WHERE terms MATCH ? AND (? IS NULL OR t.provider=?)
                ORDER BY bm25(terms,2,1), t.seen DESC LIMIT 30
            """, (expression, provider, provider))]

    @staticmethod
    def indexed_rows(db, ids):
        fields = "id,provider,title,artist,duration"
        rows = [db.execute("SELECT " + fields + " FROM tracks WHERE id=?", (i,)).fetchone() for i in ids]
        return [dict(row) for row in rows if row]

    def lookup(self, provider, query):
        norm = query.casefold()
        with self.connection() as db:
            hit = db.execute("SELECT ids,stamp FROM searches WHERE provider=? AND query=?", (provider, norm)).fetchone()
            if hit and time.time() - hit["stamp"] < CACHE_SECONDS:
                return self.indexed_rows(db, json.loads(hit["ids"])), ""
        try:
            found = catalog(provider, query)
        except Exception as exc:
            logging.warning("Catalog unavailable: %s (%s)", provider, type(exc).__name__)
            cached = []
            if hit:
                with self.connection() as db:
                    cached = self.indexed_rows(db, json.loads(hit["ids"]))
            return cached or self.local(query, provider), SERVICES[provider] + " is unavailable. Showing any indexed matches."
        now = int(time.time())
        ids = []
        with self.connection() as db:
            for url, title, artist, duration in found:
                if not valid_url(provider, url):
                    continue
                track_id = hashlib.sha256(url.encode()).hexdigest()[:32]
                if track_id in ids:
                    continue
                db.execute("""INSERT INTO tracks VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                    title=excluded.title,artist=excluded.artist,duration=excluded.duration,seen=excluded.seen""",
                           (track_id, provider, url, title[:400], artist[:400], duration[:12], now))
                ids.append(track_id)
                if len(ids) == LIMIT:
                    break
            db.execute("INSERT OR REPLACE INTO searches VALUES(?,?,?,?)", (provider, norm, now, json.dumps(ids)))
            db.execute("DELETE FROM searches WHERE stamp < ?", (now - 30 * 86400,))
            return self.indexed_rows(db, ids), ""

    def search(self, payload):
        query = payload.get("query")
        mode = payload.get("provider")
        if not isinstance(query, str) or not 1 <= len(query.strip()) <= 160 or mode not in (*SERVICES, "auto", "index"):
            raise ValueError("Enter a song or artist and choose a search source.")
        query = " ".join(query.split())
        if mode == "index":
            return {"rows": self.local(query), "sources": [], "warnings": []}
        if not self.slots.acquire(blocking=False):
            raise ValueError("Other searches are finishing. Try again in a moment.")
        try:
            providers = (self.detect() or list(MUSIC_SERVICES)) if mode == "auto" else [mode]
            results = [self.pool.submit(self.lookup, p, query) for p in providers]
            pairs = [f.result() for f in results]
            rows = [batch[i] for i in range(max((len(b) for b, _ in pairs), default=0))
                    for batch, _ in pairs if i < len(batch)]
            return {"rows": rows, "sources": providers, "warnings": [w for _, w in pairs if w]}
        finally:
            self.slots.release()

    def indexed_track(self, track_id):
        if not isinstance(track_id, str) or not re.fullmatch("[0-9a-f]{32}", track_id):
            raise ValueError("Choose a track from the search results.")
        with self.connection() as db:
            row = db.execute("SELECT * FROM tracks WHERE id=?", (track_id,)).fetchone()
        if not row or not valid_url(row["provider"], row["url"]):
            raise ValueError("This track is no longer indexed. Search for it again.")
        return dict(row)

    def resolve_video(self, payload):
        if "url" in payload:
            video_id, start = youtube_video.parse_link(payload["url"])
            url = youtube_video.WATCH + video_id
            track_id = hashlib.sha256(url.encode()).hexdigest()[:32]
            with self.connection() as db:
                known = db.execute("SELECT title,artist FROM tracks WHERE id=?", (track_id,)).fetchone()
            if known:
                title, artist = known
            else:
                title, artist = "YouTube video " + video_id, ""
                try:
                    with TimedSession() as session:
                        response = session.get("https://www.youtube.com/oembed", params={"url": url, "format":"json"}, timeout=(2,3))
                        response.raise_for_status()
                        info = response.json()
                    if isinstance(info, dict) and isinstance(info.get("title"), str):
                        title = info["title"][:400] or title
                        artist = str(info.get("author_name") or "")[:400]
                except (requests.RequestException, ValueError):
                    pass  # A private or restricted video can still be opened on YouTube.
                with self.connection() as db:
                    db.execute("INSERT OR IGNORE INTO tracks VALUES(?,?,?,?,?,?,?)",
                               (track_id, "video", url, title, artist, "", int(time.time())))
        else:
            row = self.indexed_track(payload.get("id"))
            if row["provider"] != "video":
                raise ValueError("Choose a regular YouTube video.")
            video_id, start = youtube_video.parse_link(row["url"])
            title, artist = row["title"], row["artist"]
        return {"videoId": video_id, "start": start, "title": title, "channel": artist}

    def send_video(self, video, open_host):
        with self.player_lock:
            if self.job.get("pending"):
                raise ValueError("Another item is opening. Try again in a moment.")
            received = threading.Event()
            self.host_video = (video, received)
            self.job = {"id": secrets.token_hex(8), "pending": True, "message": "Sending video to SoundDeck on the host…"}
            threading.Thread(target=self.wait_for_host, args=(received, open_host), daemon=True).start()
            return self.job.copy()

    def wait_for_host(self, received, open_host):
        if received.wait(2.5):
            return
        try:
            open_host()
            if received.wait(18):
                return
        except (OSError, subprocess.SubprocessError):
            pass
        with self.player_lock:
            if self.host_video and self.host_video[1] is received:
                self.host_video = None
                self.job.update(pending=False, message="The host player did not respond. Open SoundDeck on the host and try again.")

    def take_video(self):
        with self.player_lock:
            if not self.host_video:
                return None
            video, received = self.host_video
            self.host_video = None
            received.set()
            self.job.update(pending=False, message="Sent “" + video["title"] + "” to the host player. If paused, press Play there.")
            return video

    def submit(self, track_id):
        row = self.indexed_track(track_id)
        if row["provider"] == "video":
            raise ValueError("Open this video in the YouTube tab.")
        with self.player_lock:
            if self.job.get("pending"):
                raise ValueError("A track is opening. Wait a moment before choosing another.")
            self.job = {"id": secrets.token_hex(8), "pending": True, "message": "Opening " + row["title"] + " on the PC…"}
            job = self.job.copy()
            threading.Thread(target=self.launch, args=(dict(row),), daemon=True, name="SoundDeck player").start()
            return job

    def launch(self, row):
        url = row["url"]
        result = "Could not open the track. Try again from the Music tab."
        try:
            if sys.platform.startswith("linux"):
                from unix_media import open_track
                player = open_track(row["provider"], url)
                if player:
                    name, playing = player
                    result = ("Playing" if playing else "Opened") + " “" + row["title"] + "” in " + name + "."
                else:
                    browser = subprocess.Popen(["xdg-open", url], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    try:
                        if browser.wait(timeout=1.5) != 0:
                            raise OSError("The desktop URL handler failed.")
                    except subprocess.TimeoutExpired:
                        pass  # Some desktop handlers stay open for the life of the browser.
                    result = "Sent “" + row["title"] + "” to your default browser. If playback is paused, press Play on the provider page."
                return
            try:
                target = bridge("reuse", row["provider"], url, timeout=10)
            except (OSError, subprocess.SubprocessError):
                target = ""
            reuse = re.fullmatch(r"reused\|([A-Za-z]+)\|(\d+)", target)
            if target.startswith("mac|"):
                where = target[4:]
            elif reuse:
                where = reuse[1]
            else:
                if sys.platform == "win32":
                    os.startfile(url)
                else:
                    opener = "open" if sys.platform == "darwin" else "xdg-open"
                    subprocess.Popen([opener, url], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                where = "your default browser"
            with self.player_lock:
                self.job["message"] = "Opened in " + where + ". Checking playback…"
            try:
                status = bridge("play", row["provider"], url, *([reuse[2]] if reuse else []), timeout=17)
            except (OSError, subprocess.SubprocessError):
                status = ""
            if status.startswith("playing|"):
                result = "Playing “" + row["title"] + "” in " + status.partition("|")[2] + " on the PC."
            elif status.startswith("signin|"):
                result = SERVICES[row["provider"]] + " is asking you to sign in on the PC to play “" + row["title"] + "”."
            elif status.startswith("ad|"):
                result = "YouTube Music has queued “" + row["title"] + "” after an ad in " + status.partition("|")[2] + "."
            else:
                result = "Opened “" + row["title"] + "” in " + where + ". If playback is paused, press Play on the provider page."
        except OSError:
            logging.warning("The desktop could not open the music provider")
        finally:
            with self.player_lock:
                self.job.update(pending=False, message=result)

    def status(self):
        with self.player_lock:
            return self.job.copy()
