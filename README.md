# Glaze Wanderer v2.0 | Palace of Glaze

Standalone multi-platform LIVE alerts with your custom POG mascot on Discord. Uses free standard GitHub Actions runners (public repo) or your own PC. No paid Discord bot required. No changes to palaceofglaze.life.

## 1. Create a Discord webhook

Server Settings → Integrations → Webhooks → New Webhook. Use a normal text channel, ideally a private test channel first.

- Name: **Glaze Wanderer**
- Avatar: upload your POG mascot image directly in Discord (free).
- Channel: your livestream alerts channel.
- Click Copy Webhook URL. Keep the URL private; anyone who has it can post as your webhook.

No bot token or Discord premium subscription is needed. Discord may show its normal APP/BOT indicator. Optional: set role_id in config.json to a Discord role ID; leave empty for no pings. Test notifications never ping anyone.

## 2. Configure creator accounts

Edit config.json. OkejiO and Jangie are initially enabled on TikTok; the other known TikTok usernames are disabled until confirmed. Each entry represents **one platform account**. A member can have one entry for each platform, with the same display name.

Example entry types (replace the example handles before adding; do not overwrite your actual existing entries):
```json
[
  {"platform": "tiktok", "username": "exampleuser", "display_name": "Creator", "enabled": true},
  {"platform": "twitch", "username": "exampleuser", "display_name": "Creator", "enabled": true},
  {"platform": "youtube", "username": "@exampleuser", "display_name": "Creator", "enabled": true}
]
```
TikTok and Twitch: username only (no @). YouTube: @handle (ASCII letters, numbers, dots, underscores, hyphens) or case-sensitive UC channel ID (24 characters total). Use the channel ID for non-ASCII handles. Do not configure both the handle and ID of the same YouTube channel, or you may receive duplicate notifications.

Up to 15 enabled platform accounts total; this is an application guard rather than a provider subscription limit. Streams on different platforms naturally produce separate notifications.

Branding: sender_name is Glaze Wanderer; embed_color is Crystal Gold #C5A45D. Leave avatar_url empty to use the Discord-uploaded mascot.

## 3. Prepare free platform access

| Platform | Credentials | Detection |
|---|---|---|
| TikTok | None | Unofficial TikTokLive library; can fail or be blocked |
| Twitch | TWITCH_CLIENT_ID, TWITCH_CLIENT_SECRET | Official Helix Streams API; all tracked logins checked in one batch |
| YouTube | YOUTUBE_API_KEY | Official YouTube Data API v3; search quota rotation |

### Twitch (free developer registration)
1. Sign in at https://dev.twitch.tv/console/apps. Verify account email and enable 2FA.
2. Register an application, e.g. Glaze Wanderer plus a unique suffix if necessary. If a redirect URL is required, use http://localhost:3000 (no user OAuth redirect is used by this monitor).
3. Choose the appropriate application category and Confidential client type if offered.
4. Open Manage; copy Client ID and create a New Secret.
5. Put them only in GitHub repository secrets named TWITCH_CLIENT_ID and TWITCH_CLIENT_SECRET (or enter when the local launcher prompts). Never put them in config.json.

### YouTube (free default API quota)
1. Visit https://console.cloud.google.com/ and create a separate project named Glaze Wanderer. Do not enable paid services or billing for this setup.
2. APIs & Services → Library → YouTube Data API v3 → Enable.
3. APIs & Services → Credentials → Create credentials → API key. Restrict the key to YouTube Data API v3. Keep it secret.
4. Save it in the GitHub repository secret YOUTUBE_API_KEY, or enter when the local launcher prompts.
5. Enable actual YouTube creator entries in config.json.

The standard YouTube quota includes 100 search requests per day. This monitor makes at most one scheduled YouTube search every 20 minutes across all configured channels (at most ~72/day, or ~75 in a 25-hour quota day). Each account takes its turn:
- 1 YouTube creator: about 20 minutes between checks.
- 2: about 40 minutes.
- 3: about 60 minutes.
- 5: about 100 minutes.

Actual runtime/deployment scheduling may add delay. Short streams may be missed. Manual check mode checks all enabled channels and consumes extra search quota, so use it sparingly. Do not create additional projects to evade quota restrictions. If YouTube status must be near-real-time for many channels, consider a permitted provider or an approved higher quota rather than bypassing this cap. A channel broadcasting several simultaneous videos is represented by one selected public live video; this version is not intended to track every concurrent broadcast on that channel.

## 4. Deploy on GitHub for free

**Public repository means public code, creator handles, logs and session state.** Never upload private member data or secrets. If you cannot accept that visibility, use the Windows local method instead. GitHub's standard runner usage is free for public repositories; do not choose a paid/larger runner.

1. Visit https://github.com/new and create a separate public repository named **glaze-wanderer**. It must not be your existing website repository.
2. Extract the ZIP. Upload the contents of the Glaze-Wanderer folder (not the folder itself). In GitHub, Add file → Upload files. Verify monitor.py, platforms.py, config.json, state.json, requirements.txt, tests and .github/workflows/glaze-wanderer.yml appear at root. If the nested workflow was not uploaded, use Add file → Create new file and name it .github/workflows/glaze-wanderer.yml; paste the exact contents from the extracted file. Commit to the default branch.
3. Settings → Secrets and variables → Actions → Secrets → New repository secret. Add DISCORD_WEBHOOK_URL, and only if corresponding accounts are enabled, TWITCH_CLIENT_ID, TWITCH_CLIENT_SECRET and YOUTUBE_API_KEY.
4. Settings → Actions → General: ensure GitHub Actions are allowed. The workflow uses contents: write for persistent state commits. Do not relax any settings on the POG website repository. If the isolated default branch rejects state pushes, the alert run stops rather than risk a duplicate.
5. Actions → Glaze Wanderer → Run workflow, mode check: compare logs with actual creator statuses (test one known live and offline). Mode test: sends a labeled Discord test message with no mention. Confirm correct name, mascot, and channel. Mode once sends actual alerts and records state.
6. Settings → Secrets and variables → Actions → Variables: create repository variable GLAZE_WANDERER_ENABLED with value true to enable the schedule. Leaving it absent or false skips scheduled runs. Scheduled runs occur roughly every 10 minutes (Twitch, TikTok); YouTube uses the rotation above.
7. To stop, set variable false or disable the workflow. A running job may finish; cancel if necessary. Check Actions regularly. Schedules may be delayed or dropped and GitHub can disable inactive public schedules after 60 days.

If uploading via Git instead, initialize a new repo inside the extracted folder, add all files, commit, add origin, push main. Never upload a .env or API token. If you already have the old POG Live repository/workflow running, **disable it first**, preserve older state, and migrate active TikTok keys from plain username to tiktok:username before starting this version. For fresh installations use the provided empty state.json. Run only one copy of the monitor.

## 5. Windows (free software; laptop must stay on)
Install Python 3.12 from https://www.python.org/downloads/. Extract the ZIP.
1. Double-click Setup-Windows.bat to install dependency and run offline tests.
2. Double-click Check-Streams.bat: prompts for enabled official API credentials and checks configured accounts without sending.
3. Double-click Test-Discord.bat: paste the secret webhook URL when prompted (hidden entry); sends a labeled test.
4. Double-click Start-Glaze-Wanderer.bat: paste webhook and enabled platform API credentials when prompted. It runs continuously, checking TikTok and Twitch roughly every 2 minutes and rotating YouTube as above.
5. Ctrl+C stops. Keep state.json to avoid duplicate alerts. Do not run simultaneously with GitHub.

## 6. Duplicate prevention and known limitations

- Accounts are isolated by platform and handle/channel ID. Same creator streaming on different platforms triggers separate notifications.
- Twitch and YouTube use stable stream/video IDs and remember recent session IDs (up to ten prior sessions). TikTok uses a confirmed online/offline transition since a stable room ID is not supplied by the status adapter. Two consecutive offline results rearm TikTok; errors are UNKNOWN, not offline. Very brief TikTok outages may be missed; incorrect offline signals can still cause repeats.
- State reservation is saved before posting, with a Git commit/push in cloud mode. A crash or uncertain network outcome intentionally suppresses automatic resend; a specific rejected HTTP response can be retried. No exactly-once guarantee for Discord webhooks.
- Initial deployment can notify already-live creators. Don't delete state blindly. Keep only public handles and statuses in the repository; remove stale entries when creators opt out. YouTube public API data is subject to its developer policies; do not use this state as a long-term archive.
- If Twitch or YouTube credentials are missing or an API call fails, the corresponding status is UNKNOWN; other platforms can continue. Check logs, credentials and quota. Twitch and YouTube official APIs still require real connectivity tests.
- TikTok's unofficial dependency may break at any time; no bypass, login, cookies, CAPTCHA circumvention or paid subscription is included. If GitHub-hosted requests are blocked, use the supported provider/API route or a local test and respect platform limits.
- Public GitHub standard runners are free under current policy, while private repo compute is metered. Do not assume private hosting at 10-minute cadence is free. No paid plan or larger runners are needed for this package.

## 7. POG website compatibility
This is separate from your Lovable Cloud/Supabase site. Later, an authenticated backend endpoint could accept state from this monitor and expose public creator LIVE badges, with a freshness window. Do not put Discord URLs or provider secrets in the frontend. Existing website database, RLS, admin access, usage and credits require review and approval before integration. See integration/README.md. No website modifications made.

## Verification
Offline tests cover branded payloads, role/mention safety, platform-scoped state, stable-ID deduplication, failed and uncertain delivery, API response handling, YouTube rotation and handle lookup. Actual credentials, live API connectivity and GitHub schedule have not been tested.

Official references:
- Discord: https://docs.discord.com/developers/resources/webhook
- Twitch: https://dev.twitch.tv/docs/authentication/register-app and https://dev.twitch.tv/docs/api/reference/streams
- YouTube: https://developers.google.com/youtube/data/reference/rest/v3/search/list and https://developers.google.com/youtube/data/determine_quota_cost
- TikTok unofficial dependency: https://github.com/isaackogan/TikTokLive
- GitHub billing: https://docs.github.com/en/actions/concepts/billing-and-usage
- Lovable backend: https://docs.lovable.dev/features/cloud
