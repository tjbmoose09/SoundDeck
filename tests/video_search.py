"""Offline regressions for regular YouTube search, bookmarks and paired-player delivery."""
import json
from pathlib import Path
import sys
import tempfile
import threading
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
from music import Music, MUSIC_SERVICES
import youtube_video as yt

ID = "abc_DEF-123"
URL = yt.WATCH + ID


def verify():
    for link, start in [
        (URL,0), ("youtu.be/"+ID+"?t=1m3s&si=share",63),
        ("https://m.youtube.com/shorts/"+ID,0), ("https://youtube.com/live/"+ID+"#t=2m",120),
        ("https://www.youtube-nocookie.com/embed/"+ID+"?start=120",120),
        ("https://youtube.com/watch?list=sample&v="+ID+"&t=100",100),
    ]:
        assert yt.parse_link(link) == (ID,start)
    for url in [None,"","https://youtube.com/@channel", "https://youtube.com/playlist?list=a",
                "https://www.youtube.com.example.org/watch?v="+ID, "https://youtube.com@elsewhere.test/watch?v="+ID,
                "https://youtu.be/"+ID+"/extra", URL+"&v=other", "file://youtu.be/"+ID]:
        try: yt.parse_link(url)
        except ValueError: pass
        else: raise AssertionError("Invalid video link accepted")
    item = {"videoRenderer":{"videoId":ID,"title":{"runs":[{"text":"Map reading"}]},
                             "ownerText":{"simpleText":"Trainer"},"lengthText":{"simpleText":"3:48"}}}
    data = {"contents":{"twoColumnSearchResultsRenderer":{"primaryContents":{"sectionListRenderer":{
        "contents":[{"itemSectionRenderer":{"contents":[{"playlistRenderer":{}},item]}}]}}}}}
    sess = Mock()
    sess.get.return_value.text = "<script>var ytInitialData = " + json.dumps(data) + ";</script>"
    assert yt.search(sess, "map reading", 2)==[(URL,"Map reading","Trainer","3:48")]
    with tempfile.TemporaryDirectory() as d:
        music = Music(Path(d))
        with patch("music.catalog",return_value=yt.search(sess, "map", 2)) as catalog:
            answer = music.search({"provider":"video","query":"map"})
            assert len(answer["rows"])==1 and answer["sources"]==["video"]
            music.search({"provider":"video","query":"MAP"})
            assert catalog.call_count==1
        row = answer["rows"][0]
        assert music.local("map")==[row]
        bookmark = music.resolve_video({"id":row["id"]})
        timed = music.resolve_video({"url":"https://youtu.be/"+ID+"?t=12"})
        assert bookmark == {**timed,"start":0} and timed["start"]==12
        assert timed["title"]=="Map reading" and music.overview()["count"]==1
        opened=Mock()
        job=music.send_video(timed,opened)
        assert job["pending"] and music.take_video()==timed
        assert music.take_video() is None and not music.status()["pending"] and not opened.called
        delivered=threading.Event()
        def open_host():
            assert music.take_video()==bookmark
            delivered.set()
        music.send_video(bookmark,open_host)
        assert delivered.wait(5)
        with patch.object(music,"detect",return_value=[]), patch("music.catalog",return_value=[]):
            assert music.search({"provider":"auto","query":"new search"})["sources"]==list(MUSIC_SERVICES)
        music.pool.shutdown()
    print("YouTube URLs, timestamps, video-only search, cache, local index, host delivery and music Auto passed.")


if __name__=="__main__": verify()
