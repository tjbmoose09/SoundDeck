"""Regular YouTube video links and the public video search results page."""
import json
import re
from urllib.parse import parse_qs, urlsplit

WATCH = "https://www.youtube.com/watch?v="
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}
LINK_ERROR = "Paste a YouTube video link, such as a watch, Shorts, live, or youtu.be link."


def timestamp(value):
    if re.fullmatch(r"\d{1,9}s?", value, re.ASCII):
        return int(value.rstrip("s"))
    match = re.fullmatch(r"(?:(\d{1,5})h)?(?:(\d{1,4})m)?(?:(\d{1,4})s)?", value, re.ASCII)
    if match and value:
        hours, minutes, seconds = (int(n or 0) for n in match.groups())
        return hours*3600 + minutes*60 + seconds
    return 0


def parse_link(value):
    if not isinstance(value, str) or len(value) > 2048:
        raise ValueError(LINK_ERROR)
    value = value.strip()
    if not value or re.search(r"[\x00-\x20\x7f\\]", value):
        raise ValueError(LINK_ERROR)
    uri = urlsplit(value if "://" in value else "https://" + value)
    host = uri.netloc.lower()
    if uri.scheme not in ("https", "http"):
        raise ValueError(LINK_ERROR)
    args = parse_qs(uri.query, keep_blank_values=True)
    path = uri.path.rstrip("/").split("/")
    if host in HOSTS and uri.path == "/watch" and len(args.get("v", [])) == 1:
        video_id = args["v"][0]
    elif host == "youtu.be" and len(path) == 2:
        video_id = path[1]
    elif len(path) == 3 and ((host in HOSTS and path[1] in ("shorts","live","embed")) or
                            (host in ("youtube-nocookie.com","www.youtube-nocookie.com") and path[1] == "embed")):
        video_id = path[2]
    else:
        raise ValueError(LINK_ERROR)
    if not VIDEO_ID.fullmatch(video_id):
        raise ValueError(LINK_ERROR)
    offset = args.get("t") or args.get("start") or parse_qs(uri.fragment).get("t") or [""]
    return video_id, timestamp(offset[0])


def youtube_text(field):
    return field.get("simpleText") or "".join(item.get("text", "") for item in field.get("runs", []))


def search(session, query, limit):
    response = session.get("https://www.youtube.com/results",
                           params={"search_query": query, "sp": "EgIQAQ==", "hl": "en"})
    response.raise_for_status()
    page = response.text
    marker = re.search(r'(?:var\s+ytInitialData|window\["ytInitialData"\])\s*=\s*', page)
    if not marker:
        raise ValueError("YouTube search is unavailable.")
    data, _ = json.JSONDecoder().raw_decode(page, marker.end())
    # Limit traversal to search results, excluding sidebar recommendations and ads.
    content = data.get("contents", {}).get("twoColumnSearchResultsRenderer", {}).get("primaryContents", {})
    if "sectionListRenderer" not in content:
        raise ValueError("YouTube did not provide a results list.")
    rows = []
    for section in content["sectionListRenderer"].get("contents", []):
        for entry in section.get("itemSectionRenderer", {}).get("contents", []):
            video = entry.get("videoRenderer", {})
            video_id = video.get("videoId", "")
            title = youtube_text(video.get("title", {}))
            if VIDEO_ID.fullmatch(video_id) and title:
                rows.append((WATCH + video_id, title, youtube_text(video.get("ownerText", {})),
                             youtube_text(video.get("lengthText", {}))))
                if len(rows) == limit:
                    return rows
    return rows
