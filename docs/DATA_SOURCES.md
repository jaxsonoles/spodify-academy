# Data sources (ingest)

How Spodify Academy learns what you listened to and finds a transcript for it.
Code: `backend/academy/{spotify,youtube,podcasts}.py` and `backend/academy/transcripts/`.
Researched and measured on my home server (8 cores, no GPU, residential internet)
in December 2026.

## Summary

| Need | Source | Key needed | Status |
|---|---|---|---|
| What you listened to | Spotify Web API (saved shows' episodes, saved episodes, now playing) | Spotify app (client id + secret), owner needs Premium | Implemented, unit-tested with mocked HTTP; not yet run live (no keys) |
| Find a show's RSS feed | Apple iTunes Search API | none | Works |
| Transcript, publisher-provided | RSS `<podcast:transcript>` (VTT / SRT / JSON / HTML / text) | none | Works (Acquired, Lenny's, Stuff You Should Know, Darknet Diaries, Buzzsprout shows, Podcasting 2.0) |
| Transcript, YouTube | captions via `youtube-transcript-api`, search + metadata via `yt-dlp` | none | Works from a residential IP |
| Transcript, last resort | local `faster-whisper` (`base.en`, CPU int8) on the episode audio | none | Works; a 2 h episode takes roughly 8–18 min depending on load |

Spotify never gives us transcripts. Its Web API has no transcript endpoint, and
the in-app transcripts can't be reached through it. Every transcript comes from
somewhere else.

## Transcript lookup order

`find_transcript(EpisodeQuery, progress)` tries these in order and returns the first hit:

1. **Known YouTube id** (`q.youtube_id`, a bare id or any YouTube URL): fetch that video's captions.
   This is the path for YouTube imports.
2. **RSS transcript.** Uses `q.rss_feed_url`, or looks up the show on Apple Podcasts by
   name (it must fuzzy-match at 85 or more). Then it finds the item by `rss_guid`, or
   by fuzzy title (score 85 or more, or 70 or more when the release date is within
   2 days). It then downloads that item's `<podcast:transcript>`, preferring English
   and the formats VTT > JSON > SRT > HTML > plain text. Plain-text and HTML
   transcripts have no timing, so their timestamps are estimated from word position
   and the episode duration (`meta.timing = "estimated"`).
3. **YouTube search.** Searches for `"{show} {title}"`, then `"{show} {title without
   '123.' / '(Part 1)'}"`, then `"{title}"`. Each result is scored on title similarity
   (rapidfuzz, with the show name, episode numbers and `| Show Name` suffixes
   removed). A video is accepted only when:
   * its title scores 75 or more and its duration is within ±15% (at least ±4 min)
     of the Spotify duration, or
   * its title scores 88 or more when either duration is unknown, or
   * its title scores 50 or more, the channel is the show's, the duration agrees,
     and the upload date is within 2 days of the release date. Some shows
     retitle episodes for YouTube, e.g. "729. Watergate: The Rise of Richard Nixon
     (Part 1)" became "Watergate: The Bizarre Road to Nixon's Political Scandal".

   Clips under 5 minutes are always rejected. `meta.match_score`, `meta.matched_by`
   (`search` / `search+date` / `youtube_id`) and `meta.duration_delta` record why a
   video was accepted. A wrong transcript is worse than none, so weak matches are rejected.
4. **Local whisper** runs on the RSS enclosure audio (or on the matched YouTube
   video's audio if its captions were disabled). It is skipped when there is no
   public audio, which is the case for Spotify-exclusive shows.

Caption preference: manual English, then auto-generated English, then manual in
any language, then auto-generated in any language. Cleaning removes `[Music]`,
`[Applause]`, `(laughter)`, `♪…♪`, `>>` and tags, decodes HTML entities (even when
double-encoded), and removes the rolling-caption overlap where each cue repeats
the previous cue's tail. Overlaps of 2 or more words are removed; one-word overlaps
are kept, so "going to / to the store" stays intact. YouTube's auto captions for
these shows now come punctuated.

On failure, `TranscriptNotFound` carries a message for the UI that lists why each
step failed, e.g.:

> No transcript found: RSS feed: no episode in the feed matches the title (best title similarity 56); no matching YouTube video (closest: "Electric Sheep in HD Psy Trance…", 161 min, duration differs by 222%); no public audio file to transcribe locally

### Cache

Transcripts are cached as JSON under `data/transcripts/`:
`youtube_<videoId>.json`, `rss_<sha1(url)>.json` and `whisper_<sha1(audio,model)>.json`.
There is also a `lookup_<sha1(show,title,guid,ytid)>.json` pointer, so a repeat
`find_transcript` for the same episode does no network work at all. Delete a file
to force a refetch.

## Spotify

### What the API gives us (Personal tier, Dec 2026)

| Endpoint | Scope | Use |
|---|---|---|
| `GET /me/shows` | `user-library-read` | followed podcasts |
| `GET /shows/{id}/episodes` | (`user-read-playback-position` for `resume_point`) | recent episodes, each with `resume_point {fully_played, resume_position_ms}` |
| `GET /me/episodes` | `user-library-read` + `user-read-playback-position` | "Your Episodes" (saved), with `resume_point` |
| `GET /me/player/currently-playing?additional_types=episode` | `user-read-currently-playing` | the episode playing now, with `progress_ms` |
| `GET /me` | none | display name and avatar |

We request exactly three scopes: `user-read-playback-position user-library-read user-read-currently-playing`.

What it doesn't give us:
* **No podcast listening log.** `GET /me/player/recently-played` returns tracks only ("Currently doesn't support podcast episodes").
  History is rebuilt from `resume_point`, so it has no listened-at timestamps.
  `listening_history()` sorts the playing episode first, then the rest by release date.
* **Shows you don't follow are invisible** unless the episode is playing during a sync
  or you saved it to Your Episodes. Tell the user to follow the shows they want quizzes
  for, and have the scheduler poll `listening_history()` (which includes now-playing)
  regularly.
* Only the newest `episodes_per_show` (20) episodes of each followed show are checked.
  `listening_history(limit=50, max_shows=50, episodes_per_show=20)` makes about
  3 + number of shows requests.
* No transcripts and no audio URLs. Use the show name, title, duration and release date to search elsewhere.

### Developer-access changes that affect us

* **Feb 2026** ([blog](https://developer.spotify.com/blog/2026-02-06-update-on-developer-access-and-platform-security), [migration guide](https://developer.spotify.com/documentation/web-api/tutorials/february-2026-migration-guide)):
  Development Mode became "personal, non-commercial". The app owner must have Spotify
  Premium (if it lapses, the app stops working), there is one dev Client ID per
  developer, and an app can have at most 5 authorized users. Several endpoints were
  removed: `GET /shows` and `GET /episodes` (batch), and per-type save/remove calls,
  which moved to `/me/library`. The show `publisher` field was dropped. Every endpoint
  we use stayed.
* **Dec 2026** ([changelog](https://developer.spotify.com/personal/documentation/web-api/references/changes/december-2026), [access tiers](https://developer.spotify.com/personal/documentation/web-api/concepts/access-tiers)):
  Development Mode was renamed the Personal tier. It still allows the owner plus up
  to 5 users added in User Management, and the owner still needs Premium. Batch
  endpoints and the Show `publisher` field are back. Extended Quota became the
  "Business tier" and requires a registered business.
* **Rate limits** ([docs](https://developer.spotify.com/documentation/web-api/concepts/rate-limits)): Spotify publishes no numbers.
  It applies short-window rate limits plus account-level quotas shared across your
  Personal apps. On a plain `429` we wait `Retry-After` and retry up to 3 times, or
  fail with "try again in N min" if the wait is over 30 s. On a `429` with
  `reason: QUOTA_EXCEEDED` we stop immediately, as Spotify asks, and report when the
  quota resets.
* **Redirect URIs** ([docs](https://developer.spotify.com/documentation/web-api/concepts/redirect_uri)): they must be HTTPS, except
  loopback IPs (`http://127.0.0.1:PORT/...`; the name `localhost` is rejected). The
  match must be exact in scheme, host, port, path and trailing slash. Ours is
  `${ACADEMY_PUBLIC_URL}/api/spotify/callback`, for example
  `https://your-machine.your-tailnet.ts.net:8446/api/spotify/callback`, which is HTTPS through `tailscale serve`.

### One-time setup

1. Make sure the Spotify account that will own the app has **Premium**.
2. Go to <https://developer.spotify.com/dashboard>, log in, and click **Create app**.
   * App name: `Spodify Academy`, with any description.
   * Redirect URI: `${ACADEMY_PUBLIC_URL}/api/spotify/callback`, e.g. `https://your-machine.your-tailnet.ts.net:8446/api/spotify/callback`. Click **Add**. It must match exactly, with no trailing slash.
   * APIs used: tick **Web API**.
   * Accept the terms, then **Save**.
3. Open the app's **Settings**. Copy the **Client ID**, click **View client secret**, and copy the secret.
4. Put both in the repo's `.env`:
   ```
   SPOTIFY_CLIENT_ID=...
   SPOTIFY_CLIENT_SECRET=...
   # optional, defaults to {ACADEMY_PUBLIC_URL}/api/spotify/callback
   SPOTIFY_REDIRECT_URI=https://your-machine.your-tailnet.ts.net:8446/api/spotify/callback
   ```
   Restart the service.
5. If anyone other than the app owner will connect, add their name and Spotify email under **User Management** (5 users max).
   Otherwise their API calls get `403`, which the app reports as "Spotify refused the request (403)…".
6. In the app, go to Settings, then **Connect Spotify**. Approve the three scopes and you are sent back to `/?spotify=connected`.

Tokens are stored in the `settings` table under `spotify_token` (`access_token`,
`refresh_token`, `expires_at`). They refresh automatically 2 minutes before expiry,
and on any `401`. If the refresh token is revoked (`invalid_grant`), the token is
deleted and `SpotifyAuthError` is raised, so the UI shows "Connect Spotify" again.

## YouTube

* **Captions:** `youtube-transcript-api` 1.2.x (`YouTubeTranscriptApi().list(id)`, then `.fetch()`), with a 30 s HTTP timeout and one retry.
  It needs no key. It uses YouTube's internal player API, so it can break when YouTube
  changes things; upgrade the package if it does. If YouTube flags the IP
  (`RequestBlocked`/`IpBlocked`), we report "YouTube is temporarily blocking caption
  requests from this server" and fall through to the next source. Residential IPs
  are rarely blocked; cloud IPs usually are.
* **Search and metadata:** `yt-dlp` `ytsearchN:` in flat mode, which takes about 1–2 s.
  It returns id, title, channel and duration, but not the upload date. For the date
  check, `video_metadata()` fetches the full info (2–4 s).
* **No YouTube Data API key.** It would add upload dates to search results,
  but costs 100 quota units per search (100 searches a day on the free tier) and can't
  fetch captions for videos you don't own.
* Measured: search, match and captions for a 2 h episode took about 3–8 s in total.

## RSS / Apple Podcasts

* `https://itunes.apple.com/search?media=podcast&entity=podcast&term=…` needs no key and
  returns `feedUrl`. Apple asks for at most about 20 calls a minute; we make one per
  lookup.
* Feeds are parsed with ElementTree, because feedparser keeps only one
  `<podcast:transcript>` per item. Feeds are downloaded up to 60 MB (Tim Ferriss's feed
  is 30 MB) and cached in memory for 10 min.
* `<podcast:transcript url type language rel>` ([spec](https://github.com/Podcastindex-org/podcast-namespace/blob/main/docs/tags/transcript.md)): an item can
  have several tags. The types are `text/vtt`, `application/x-subrip` (also seen as
  `application/srt`), `application/json` (`{"version","segments":[{startTime,endTime,speaker,body}]}`),
  `text/html` and `text/plain`.
* Survey of 26 popular feeds (Dec 2026). With transcript tags: Acquired (newer
  episodes, VTT + txt), Lenny's Podcast (Substack VTT), Stuff You Should Know, Behind
  the Bastards and Odd Lots (all iHeart/Omny: VTT + SRT + txt), Darknet Diaries (PRX
  VTT), Dwarkesh, Buzzcast and other Buzzsprout shows (VTT/SRT/JSON/HTML), and Podcasting
  2.0 (SRT). Without: Huberman Lab, Lex Fridman, Freakonomics, Hidden Brain, The Rest
  Is History, Science Vs, Radiolab, 99% Invisible, Planet Money, The Daily, Hard Fork,
  My First Million, and Tim Ferriss. Most of those have YouTube captions instead.

## Local whisper

* Package: `faster-whisper` 1.2.1 (CTranslate2 4.9, CPU, int8). It installs cleanly from
  wheels on Python 3.13 and 3.14 and is a regular dependency.
* Benchmark on a 5-minute clip (8 cores, no GPU, with the box under normal load):

  | model | download | speed | 2 h episode |
  |---|---|---|---|
  | `base.en` (default) | 145 MB | ~14× realtime | ~8–9 min |
  | `small.en` | 480 MB | ~3× realtime | ~37 min |
  | `distil-small.en` | 330 MB | ~5× realtime | ~24 min, dropped half the words, not usable |

  End to end, including the download and ffmpeg decode, a 15-minute episode took 137 s
  (6.7× realtime) while other work was running.
* Audio is decoded by the system `ffmpeg` into a 16 kHz mono WAV in a temp dir and fed
  in 20-minute chunks, so RAM stays around 1 GB even for 4 h episodes. We pass numpy
  arrays because faster-whisper 1.2.1's own PyAV decoding breaks with PyAV 17
  (`metadata_errors` TypeError).
* The model downloads from Hugging Face on first use into `data/models/`.
* Environment variables: `ACADEMY_WHISPER=0` disables it; `ACADEMY_WHISPER_MODEL` sets
  the model (default `base.en`); `ACADEMY_WHISPER_THREADS` defaults to the core count
  minus 2.
* `whisper_available()` in `academy.transcripts` backs the `whisper_available` field of `GET /api/settings`.

## Known failure modes

| Symptom | Cause | What happens |
|---|---|---|
| Spotify episode, no transcript anywhere | Spotify-exclusive show: no public RSS, not on YouTube | `TranscriptNotFound` ("no public audio file to transcribe locally") |
| YouTube video found but wrong length | the YouTube cut differs from the audio cut (ads, extra intro) by more than 15% | rejected; falls through to whisper if there's RSS audio |
| Retitled YouTube upload | show renames episodes for YouTube | accepted only through the channel + duration + date check |
| Caption fetch blocked | YouTube rate-limits or blocks the IP | readable message; next source |
| RSS transcript is a stub ("coming soon") | under 200 words | ignored; next source |
| Plain-text RSS transcript | no timing information | timestamps estimated (`meta.timing="estimated"`) |
| Spotify `403` | user not in User Management, or the owner's Premium lapsed | `SpotifyError` explaining both |
| Spotify `invalid_grant` on refresh | user revoked access | token deleted, `SpotifyAuthError`, UI asks to reconnect |
| Long episode with whisper | 4 h at ~7–14× realtime | 17–35 min of CPU; progress messages every 5 s |

## Errors callers should catch

* `transcripts.TranscriptNotFound`: show the message as is.
* `spotify.SpotifyAuthError`: not configured, not connected, or revoked; show "Connect Spotify". It subclasses `spotify.SpotifyError`, the other Spotify failures.
* `youtube.YouTubeError` and `podcasts.PodcastError` come from the direct helpers (`video_metadata`, `search_videos`, `search_podcasts`, `feed_episodes`). Their messages are readable too.
