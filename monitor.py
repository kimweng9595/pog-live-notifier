"""Glaze Wanderer: TikTok, Twitch and YouTube LIVE -> branded Discord webhook."""
import argparse
import asyncio
import contextlib
import getpass
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from platforms import PLATFORMS, IDENTIFIERS, Live, key as creator_key, live_url, twitch_results, youtube_result, choose_youtube

ROOT = Path(__file__).resolve().parent
WEBHOOK_RE = re.compile(r"https://discord\.com/api/webhooks/\d+/[A-Za-z0-9_-]+")
ROLE_RE = re.compile(r"\d{17,20}")

def validate_config(cfg):
    name = cfg["sender_name"]
    if not isinstance(name, str) or not 1 <= len(name) <= 80:
        raise ValueError("sender_name must contain 1–80 characters")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", cfg["embed_color"]):
        raise ValueError("Invalid embed_color")
    avatar = cfg.get("avatar_url", "")
    if avatar and not avatar.startswith("https://"):
        raise ValueError("avatar_url must be empty or an HTTPS image URL")
    role = cfg.get("role_id", "")
    if role and not ROLE_RE.fullmatch(role):
        raise ValueError("role_id must be empty or a Discord role ID")
    if not isinstance(cfg["poll_seconds"], int) or cfg["poll_seconds"] < 60:
        raise ValueError("poll_seconds must be at least 60")
    if not isinstance(cfg["offline_confirmations"], int) or not 2 <= cfg["offline_confirmations"] <= 5:
        raise ValueError("offline_confirmations must be 2–5")
    seen = set()
    for c in cfg["creators"]:
        platform = c.get("platform")
        u = c["username"]
        if platform not in IDENTIFIERS or not isinstance(u, str) or not IDENTIFIERS[platform].fullmatch(u):
            raise ValueError("Invalid platform or account identifier")
        ident = creator_key(c)
        if ident in seen:
            raise ValueError("Duplicate creator account")
        seen.add(ident)
        if not isinstance(c["display_name"], str) or not 1 <= len(c["display_name"]) <= 70:
            raise ValueError("Invalid display_name")
        if not isinstance(c["enabled"], bool):
            raise ValueError("enabled must be true or false")
    enabled = [c for c in cfg["creators"] if c["enabled"]]
    if not 1 <= len(enabled) <= 15:
        raise ValueError("Enable between 1 and 15 platform accounts")
    return cfg

def make_payload(cfg, creator=None, result=True):
    test = creator is None
    title = "Glaze Wanderer • Test notification"
    description = "Your Palace of Glaze webhook is connected. This is a test, not a live stream."
    if not test:
        title = "🔴 " + creator["display_name"] + " is LIVE on " + PLATFORMS[creator["platform"]] + "!"
        description = ("Another adventure begins in the Jianghu.\n"
                       "Come hang out and support our fellow Palace of Glaze creator!")
    embed = {
        "title": title, "description": description,
        "color": int(cfg["embed_color"][1:], 16),
        "footer": {"text": "Glaze Wanderer • Palace of Glaze"},
        "timestamp": datetime.now(timezone.utc).isoformat()
    }
    if not test:
        link = live_url(creator, result)
        embed.update({"url": link, "fields": [{"name": "Watch on " + PLATFORMS[creator["platform"]], "value": f"[Open livestream]({link})"}]})
    payload = {"username": cfg["sender_name"], "embeds": [embed],
               "allowed_mentions": {"parse": [], "users": [], "roles": []}}
    if cfg.get("avatar_url"):
        payload["avatar_url"] = cfg["avatar_url"]
    role = cfg.get("role_id")
    if role and not test:
        payload["content"] = f"<@&{role}>"
        payload["allowed_mentions"]["roles"] = [role]
    return payload

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def deliver(url, payload):
    """Return sent, rejected (known no message), or uncertain (never auto-retry)."""
    if not WEBHOOK_RE.fullmatch(url):
        raise ValueError("Use a standard https://discord.com/api/webhooks/... URL")
    req = urllib.request.Request(url + "?wait=true", method="POST",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "Glaze-Wanderer/2.0"})
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=15) as response:
            if response.status == 200:
                return "sent"
            return "uncertain"
    except urllib.error.HTTPError as e:
        # Explicit 4xx rejection, including Discord rate limits, is safe to retry next cycle.
        if 400 <= e.code < 500 and e.code not in (408,):
            print(f"Discord rejected request (HTTP {e.code}); retry next poll if still live.")
            return "rejected"
        print(f"Discord response uncertain (HTTP {e.code}); no automatic resend.")
        return "uncertain"
    except (OSError, urllib.error.URLError):
        print("Discord delivery uncertain (network error); no automatic resend.")
        return "uncertain"

def update_observation(entry, result, threshold):
    """Track an observed live session using two consecutive offline confirmations."""
    if result is None:
        entry["offline_count"] = 0
        return False
    if result is False:
        entry["offline_count"] = min(threshold, entry.get("offline_count", 0) + 1)
        if entry["offline_count"] >= threshold and not entry.get("session_id"):
            entry["delivery"] = "idle"
        return False
    entry["offline_count"] = 0
    if isinstance(result, Live):
        if entry.get("session_id") != result.session_id:
            history = entry.setdefault("recent_sessions", [])
            if entry.get("session_id") and entry.get("delivery") in ("reserved", "sent", "uncertain"):
                history.append(entry["session_id"])
                entry["recent_sessions"] = history[-10:]
            entry.update({"session_id": result.session_id,
                          "delivery": "sent" if result.session_id in history else "idle"})
    return entry.get("delivery", "idle") == "idle"

class State:
    def __init__(self, path, git=False):
        self.path, self.git = path, git
        self.data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(self.data, dict):
            raise ValueError("Invalid state file; do not delete it while running")
    def save(self):
        value = json.dumps(self.data, indent=2, sort_keys=True) + "\n"
        if self.path.read_text(encoding="utf-8") != value:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(value, encoding="utf-8")
            os.replace(tmp, self.path)
        if self.git:
            # Only write state.json; a failed push aborts before sending any unreserved alert.
            subprocess.run(["git", "add", "--", "state.json"], check=True, cwd=ROOT)
            result = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=ROOT)
            if result.returncode == 1:
                subprocess.run(["git", "commit", "-m", "Update GLAZE WANDERER session state", "--", "state.json"], check=True, cwd=ROOT)
                subprocess.run(["git", "push", "origin", "HEAD"], check=True, cwd=ROOT)
            elif result.returncode != 0:
                raise RuntimeError("Cannot inspect git state")

@contextlib.contextmanager
def lock_file():
    """OS lock released on process exit (including crashes)."""
    with (ROOT / "monitor.lock").open("a+b") as f:
        f.seek(0, 2)
        if f.tell() == 0:
            f.write(b"0")
            f.flush()
        f.seek(0)
        if os.name == "nt":
            import msvcrt
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                raise RuntimeError("Another Glaze Wanderer monitor is running")
            try:
                yield
            finally:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise RuntimeError("Another Glaze Wanderer monitor is running")
            try:
                yield
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)

async def probe(username):
    # No login, cookies, proxies, CAPTCHA bypass, or livestream chat connection.
    # This is an unofficial dependency: a public status error is UNKNOWN, not OFFLINE.
    client = None
    try:
        from TikTokLive import TikTokLiveClient
        client = TikTokLiveClient(unique_id="@" + username)
        result = await asyncio.wait_for(client.is_live(), timeout=20)
        if type(result) is not bool:
            raise TypeError("Non-boolean status")
        return result
    except Exception as e:
        print(f"@{username}: status unavailable ({type(e).__name__})")
        return None
    finally:
        try:
            if client is not None:
                await asyncio.wait_for(client.close(), timeout=5)
        except Exception:
            pass

def process_observation(cfg, state, creator, result, send):
    key = creator_key(creator)
    entry = state.data.setdefault(key, {"delivery": "idle", "offline_count": 0})
    should_send = update_observation(entry, result, cfg["offline_confirmations"])
    if should_send:
        # Persist BEFORE POST: a crash after sending cannot re-send on next run.
        payload = make_payload(cfg, creator, result)
        entry["delivery"] = "reserved"
        state.save()
        outcome = send(payload)
        entry["delivery"] = "idle" if outcome == "rejected" else outcome
        state.save()
        print(f"@{key}: alert {outcome}")
    else:
        state.save()

def prompt_platform_keys(cfg):
    enabled = {c["platform"] for c in cfg["creators"] if c["enabled"]}
    if not sys.stdin.isatty():
        return
    for platform, keys in (("twitch", ["TWITCH_CLIENT_ID", "TWITCH_CLIENT_SECRET"]), ("youtube", ["YOUTUBE_API_KEY"])):
        if platform in enabled:
            for name in keys:
                if not os.environ.get(name):
                    os.environ[name] = getpass.getpass(f"{name} (hidden, blank to skip): ").strip()

async def cycle(cfg, state, send, dry=False, detector=probe):
    enabled = [c for c in cfg["creators"] if c["enabled"]]
    twitch = [c for c in enabled if c["platform"] == "twitch"]
    youtube = [c for c in enabled if c["platform"] == "youtube"]
    results = twitch_results(twitch)
    # A dry run can test each configured YouTube channel once; scheduled calls rotate.
    selected = None if dry or not os.getenv("YOUTUBE_API_KEY") else choose_youtube(youtube, state, time.time())
    total, unknown = 0, 0
    for creator in enabled:
        key = creator_key(creator)
        platform = creator["platform"]
        if platform == "youtube" and not dry and os.getenv("YOUTUBE_API_KEY") and selected != creator:
            print(f"{key}: skipped (quota rotation)")
            continue
        total += 1
        if platform == "tiktok":
            result = await detector(creator["username"])
        elif platform == "twitch":
            result = results[key]
        else:
            result = youtube_result(creator)
        unknown += result is None
        print(f"{key}: " + ("UNKNOWN" if result is None else "LIVE" if result else "offline"))
        if not dry:
            process_observation(cfg, state, creator, result, send)
        if platform == "tiktok":
            await asyncio.sleep(1)
    return unknown == 0, total > 0 and unknown == total

def get_webhook():
    url = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    if not url and sys.stdin.isatty():
        url = getpass.getpass("Paste your Discord webhook URL (hidden): ").strip()
    if not WEBHOOK_RE.fullmatch(url):
        raise ValueError("Missing or invalid Discord webhook URL (keep it private)")
    return url

def main():
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["check", "test", "once", "loop"])
    p.add_argument("--git-state", action="store_true")
    args = p.parse_args()
    cfg = validate_config(json.loads((ROOT / "config.json").read_text(encoding="utf-8")))
    if args.mode == "test":
        return 0 if deliver(get_webhook(), make_payload(cfg)) == "sent" else 1
    prompt_platform_keys(cfg)
    if args.mode == "check":
        complete, _ = asyncio.run(cycle(cfg, None, None, dry=True))
        return 0 if complete else 1
    if args.git_state and args.mode != "once":
        raise ValueError("--git-state is for scheduled single runs only")
    webhook = get_webhook()
    send = lambda payload: deliver(webhook, payload)
    with lock_file():
        state = State(ROOT / "state.json", git=args.git_state)
        while True:
            cfg = validate_config(json.loads((ROOT / "config.json").read_text(encoding="utf-8")))
            complete, all_unknown = asyncio.run(cycle(cfg, state, send))
            if args.mode == "once":
                return 0 if complete else 1
            # Back off if every check failed (e.g. platform outage); no repeated rapid requests.
            time.sleep(max(cfg["poll_seconds"], 600 if all_unknown else 0))

if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("Glaze Wanderer stopped.")
    except Exception as e:
        # Avoid printing raw third-party exceptions which may include secret URLs.
        print("Glaze Wanderer stopped:", type(e).__name__)
        if isinstance(e, ValueError):
            print("Check config.json, state.json and webhook settings.")
        sys.exit(1)
