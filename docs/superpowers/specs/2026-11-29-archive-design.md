# kexp-cli archive — design (short)

## Intent
Listen to a specific DJ from KEXP's two-week archive instead of whatever is on air now, without leaving the terminal. Find the show with filters, then play it.

## Goals
- `kexp --list-archives` lists every show in the archive window: date, time slot, program, DJ.
- `--date YYYY-MM-DD` and `--show TEXT` narrow the list.
- `kexp --stream-archive` with the same filters plays the show if exactly one matches. With several matches it prints them and exits 1 without playing; with none it says so and exits 1.
- Playback starts at the show's start, prints the track lines from that broadcast as they come up (same format as live), and stops at the show's end.

## Non-goals
- Interactive keys or a picker.
- Playing by URL, or listing MP3 URLs.
- The show currently on air (KEXP publishes its file only after the slot ends).

## Approaches
1. **Filters select the show; the CLI resolves the stream** — chosen. Starts at the exact moment, can follow along with track info, and crosses file boundaries.
2. `--stream-archive URL` — rejected. Archive files start ~10 minutes before the show, so you'd begin in the previous show, and you'd need the URL from somewhere.

## Design
- **Show list:** one call, `GET /v2/shows/?start_time_after=<now − 14 days>&limit=200` (~120 results, newest first). A show ends where the next one starts. The newest show (on air, no end yet) is dropped. Listed oldest first, so the most recent are nearest the prompt.
- **Filters:** `--show` is a case-insensitive substring match against the program name or any host name (`--show "la rock"` finds Sunday Soul). `--date` matches the show's start date in local time.
- **List line:** `Sun 2026-11-29  18:00–21:01  Sunday Soul with Supreme La Rock`.
- **Stream lookup:** `GET https://api.kexp.org/get_streaming_url/?bitrate=128&timestamp=<ISO>&location=1` returns `sg-url` (≈3-hour MP3) and `sg-offset` (seconds into it), or nulls when the moment is outside the archive.
- **Playback:** ffplay as today, with `-ss <offset>` before the URL; volume and `--eq` apply as for live. The archive player tracks its *broadcast position* (show start + seconds played). Whenever ffplay exits — the file ended or the connection dropped — it looks up the stream for the current position and restarts there, so file boundaries and drops are handled the same way. When the position reaches the show's end it stops and the CLI exits.
- **Track info:** the same `Tracker`, but each poll fetches `GET /v2/plays/?limit=1&airdate_before=<position>` instead of the latest play.
- **Code:** new `archive.py` (show list, filtering, stream lookup), archive support in `player.py`, list formatting in `display.py`, flags in `cli.py`. Tests use fixture JSON and fake fetch/popen/clock, as now.

## My calls (correct any)
- `--list-archives` and `--stream-archive` can't be used together; `--date`/`--show` without either is an error.
- `--quality` doesn't apply to archives (they're a single 128 kbps MP3); it's ignored there.
- `--date` takes only `YYYY-MM-DD`.
- If the chosen show has just aged out of the archive, playback says "no longer in the archive" and exits 1.
- Header when playing: `Playing archive: Sunday Soul with Supreme La Rock, Sun Nov 29 18:00 (EQ default) — Ctrl+C to stop`.
