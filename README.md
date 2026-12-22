# p52-pipeline

Editing automation for talking-head videos. It takes raw footage to a DaVinci Resolve timeline
with the silence removed, zooms on the lines that matter, and animated captions.

I built it for Project 52, my short-form video series about building with AI. The software does
the repetitive work. I still choose the final takes.

```
raw footage
  ├─ transcribe     Whisper, word-level timestamps
  ├─ trim-silence   FFmpeg silence detection -> versioned Resolve timeline
  │    (I pick the takes in Resolve)
  ├─ zoom           Gemini marks the key lines -> keyframed Fusion push-ins
  └─ captions       timeline audio -> animated captions -> overlay on V2
```

## What's in here

| Folder | What it does |
|---|---|
| `p52/` | Python CLI: transcription, trimming, zoom planning, Resolve control, QA |
| `caption-engine/` | Node.js: turns timed words into animated HTML captions in several styles |
| `html2mp4/` | Node.js: renders any HTML animation to MP4, one exact frame at a time |
| `tests/` | Unit tests plus a real FFmpeg trim on a generated clip |

## Design choices

- **Cuts come from the waveform, not the transcript.** Whisper's word timestamps weren't accurate
  enough for cutting. FFmpeg's `silencedetect` finds the cuts; the transcript is only used for meaning.
- **Source frames use the clip's own frame rate.** Using the timeline's rate shifts every cut
  when the camera and the timeline differ.
- **The model suggests, the code limits.** Gemini returns clip numbers. The code checks them and
  caps them at 20% of the clips. If the call fails, the edit continues with standard zooms.
- **The browser never sees real time.** `html2mp4` replaces the page's clock, timers and CSS animation
  time, then moves them forward one frame per screenshot. A slow machine can't drop frames.
- **Rebuilds are skipped when nothing changed.** Inputs are hashed. Each new cut gets a new timeline
  version, so earlier ones are never overwritten.

## Try it without Resolve

Needs Python 3.12+, [uv](https://docs.astral.sh/uv/) and FFmpeg.

```bash
uv sync
mkdir -p episodes/EP01/raw        # put a clip here
uv run python -m p52 trim-silence --episode EP01 --plan-only
```

This writes `speech_spans.json` and `timeline.plan.json`, and prints a QA report.

## Full workflow

Also needs macOS on Apple Silicon, DaVinci Resolve Studio with external scripting set to Local,
Node.js 18+, and Gemini access through Vertex AI (`VERTEX_PROJECT` and `VERTEX_LOCATION` in `.env`).

```bash
(cd html2mp4 && npm install) && (cd caption-engine && npm install)

uv run python -m p52 transcribe   --episode EP01
uv run python -m p52 autobuild    --episode EP01             # vertical project + trimmed timeline
uv run python -m p52 zoom         --episode EP01 --dry-run   # print the plan first
uv run python -m p52 zoom         --episode EP01
uv run python -m p52 captions     --episode EP01 --style bold
```

Defaults such as the silence threshold, padding and zoom amounts are in `EpisodeConfig` (`p52/episode.py`).

## Tests

```bash
uv run pytest
```

Resolve is replaced with a fake in the tests, so they run on any machine with FFmpeg.

## How it was built

I designed the workflow and tested it on my own episodes. I wrote the code with AI coding agents.
