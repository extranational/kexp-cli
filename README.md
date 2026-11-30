# kexp-cli

Listen to [KEXP](https://www.kexp.org)'s live stream from your terminal, without a browser.

```
> kexp
Playing KEXP (high) — Ctrl+C to stop
On air: The Afternoon Show with Larry Mizell, Jr.
14:54  James Brown – Get Up, Get Into It and Get Involved (In the Jungle Groove)
14:58  — air break —
```

It checks for new tracks every 30 seconds. If the stream drops, playback restarts on its own.

## Requirements

- Python 3.10+
- `ffplay`, which comes with ffmpeg: `winget install ffmpeg` (or `brew install ffmpeg`, `apt install ffmpeg`)

## Install

From this folder:

```
uv tool install --editable .
```

The `kexp` command is then available in any terminal.

## Usage

```
kexp                     # 160 kbps AAC
kexp --quality low       # 64 kbps AAC
kexp --volume 40         # 0-100, default 100
```

Press Ctrl+C to stop.

## Development

```
uv run pytest
```

## License

MIT. See [LICENSE](LICENSE).
