"""Platform adapters. Public stream metadata only; no downloads or login cookies."""
from dataclasses import dataclass
import json
import os
import re
import time
import urllib.parse
import urllib.request

PLATFORMS = {"tiktok": "TikTok", "twitch": "Twitch", "youtube": "YouTube"}
IDENTIFIERS = {
    "tiktok": re.compile(r"[A-Za-z0-9_.]{1,24}"),
    "twitch": re.compile(r"[A-Za-z0-9_]{1,25}"),
    "youtube": re.compile(r"(?:UC[A-Za-z0-9_-]{22}|@[A-Za-z0-9_.-]{3,30})"),
}
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")

@dataclass(frozen=True)
class Live:
    session_id: str

def key(creator):
    platform = creator["platform"]
    ident = creator["username"]
    if platform != "youtube" or ident.startswith("@"):
        ident = ident.lower()
    return platform + ":" + ident

def live_url(creator, result=True):
    platform, ident = creator["platform"], creator["username"]
    if platform == "tiktok":
        return "https://www.tiktok.com/@" + ident + "/live"
    if platform == "twitch":
        return "https://www.twitch.tv/" + ident.lower()
    if isinstance(result, Live):
        if not VIDEO_ID.fullmatch(result.session_id):
            raise ValueError("Invalid YouTube video ID")
        return "https://www.youtube.com/watch?v=" + result.session_id
    return "https://www.youtube.com/" + (ident if ident.startswith("@") else "channel/" + ident) + "/live"

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def api_json(url, query=None, headers=None, form=None):
    if query:
        url += "?" + urllib.parse.urlencode(query, doseq=True)
    req = urllib.request.Request(url, headers=headers or {},
        data=urllib.parse.urlencode(form).encode() if form is not None else None)
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=15) as response:
        return json.load(response)

_twitch_token = ("", "", 0.0)

def twitch_results(creators):
    """One Helix request for all configured Twitch logins; failures are unknown."""
    global _twitch_token
    unknown = {key(c): None for c in creators}
    if not creators:
        return unknown
    client = os.getenv("TWITCH_CLIENT_ID", "")
    secret = os.getenv("TWITCH_CLIENT_SECRET", "")
    if not client or not secret:
        print("Twitch: missing TWITCH_CLIENT_ID or TWITCH_CLIENT_SECRET")
        return unknown
    try:
        token_client, token, expiry = _twitch_token
        if token_client != client or time.monotonic() >= expiry or not token:
            data = api_json("https://id.twitch.tv/oauth2/token", form={
                "client_id": client, "client_secret": secret,
                "grant_type": "client_credentials"})
            token = data["access_token"]
            # Refresh at most hourly in long-running local mode.
            _twitch_token = (client, token, time.monotonic() + max(0, min(3500, int(data["expires_in"]) - 60)))
        data = api_json("https://api.twitch.tv/helix/streams",
            query={"user_login": [c["username"].lower() for c in creators], "first": 100},
            headers={"Client-Id": client, "Authorization": "Bearer " + token})
        if not isinstance(data["data"], list) or data.get("pagination", {}).get("cursor"):
            raise ValueError("Incomplete stream response")
        result = {key(c): False for c in creators}
        for row in data["data"]:
            sid = str(row["id"])
            if not sid.isdigit():
                raise ValueError("Invalid stream ID")
            result_key = "twitch:" + row["user_login"].lower()
            if result_key in result:
                result[result_key] = Live(sid)
        return result
    except Exception as exc:
        _twitch_token = ("", "", 0)
        print("Twitch: UNKNOWN (" + type(exc).__name__ + ")")
        return unknown

def youtube_result(creator):
    """Official YouTube search. One search per selected channel, no pagination."""
    api_key = os.getenv("YOUTUBE_API_KEY", "")
    if not api_key:
        print("YouTube: missing YOUTUBE_API_KEY")
        return None
    try:
        channel_id = creator["username"]
        if channel_id.startswith("@"):
            resolved = api_json("https://www.googleapis.com/youtube/v3/channels", query={
                "part": "id", "forHandle": channel_id, "key": api_key})
            records = resolved["items"]
            if len(records) != 1 or not re.fullmatch(r"UC[A-Za-z0-9_-]{22}", records[0]["id"]):
                raise ValueError("YouTube handle could not be resolved")
            channel_id = records[0]["id"]
        data = api_json("https://www.googleapis.com/youtube/v3/search", query={
            "part": "snippet", "channelId": channel_id, "type": "video",
            "eventType": "live", "maxResults": 5, "key": api_key})
        items = data["items"]
        if not isinstance(items, list):
            raise ValueError("Invalid YouTube search response")
        if not items:
            return False
        # Search order is not a stable indicator when a channel has simultaneous streams.
        # Select a stable video ID if multiple public broadcasts exist.
        ids = []
        for item in items:
            video = item["id"]["videoId"]
            if not VIDEO_ID.fullmatch(video) or item["snippet"]["channelId"] != channel_id:
                raise ValueError("Unexpected YouTube result")
            ids.append(video)
        return Live(sorted(ids)[0])
    except Exception as exc:
        print("YouTube: UNKNOWN (" + type(exc).__name__ + ")")
        return None

def choose_youtube(creators, state, now, interval=1200):
    """Persist quota reservation before the call; rotate one channel per 20 min."""
    if not creators:
        return None
    meta = state.data.setdefault("_youtube_quota", {})
    last = meta.get("last_search", 0)
    if now < last + interval:
        return None
    next_index = int(meta.get("next_index", 0)) % len(creators)
    meta.update({"last_search": now, "next_index": (next_index + 1) % len(creators)})
    state.save()
    return creators[next_index]
