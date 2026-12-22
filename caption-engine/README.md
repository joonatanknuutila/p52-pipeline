# caption-engine

Turns an audio file into an animated caption MP4. Word-level timestamps from Whisper drive per-word animations with automatic emphasis detection, semantic line breaking, and multiple visual styles.

## Pipeline

```
audio → transcribe.js → analyze.js → llm_breaks.js → generate.js → render.js → MP4
          (Whisper)      (semantic)    (Claude API)     (HTML/CSS)   (Puppeteer+ffmpeg)
```

1. **transcribe** — runs `whisperx` via Python subprocess, returns word-level timestamps + confidence scores
2. **analyze** — groups words into captions, detects tone, emphasis, line breaks; calibrates group size to speech rate
3. **llm_breaks** — optional Claude Haiku API call to refine line-break positions semantically (skipped if no API key)
4. **generate** — builds timestamped HTML/CSS with per-word `setTimeout` animations; Inter font embedded as base64
5. **render** — captures frames with Puppeteer, pipes to ffmpeg at 30fps

## Requirements

- Node.js 18+
- Python 3 with `whisperx`
- ffmpeg in PATH
- `html2mp4` present at `../html2mp4/html2mp4.js`

```bash
npm install
pip3 install whisperx --break-system-packages
```

Optional — LLM line breaks:
```bash
echo "ANTHROPIC_API_KEY=your-key" > .env
```

## Usage

```bash
node caption.js <audio> [options]
```

| Flag | Description |
|---|---|
| `--vertical` | render 1080×1920 only |
| `--horizontal` | render 1920×1080 only |
| `--orientation portrait\|landscape` | alias for `--vertical` / `--horizontal` |
| `--style <name>` | override auto style (see below) |
| `--preview` | print cues JSON and exit, no render |
| `--auto` | skip the approval prompt |

**Example**
```bash
node caption.js my-talk.mp3 --vertical --style kinetic
```

Output lands in `output/<name>/captions/`. Both orientations are rendered by default.

## Styles

Defined in `styles.js`. Auto-selected from detected tone, or override with `--style`.

| Style | Weight | Animation | Emphasis | Tone mapping |
|---|---|---|---|---|
| `clean` | 300 | soft-rise | weight-only (600) | editorial · **default** |
| `minimal` | 400 | fade-up | yellow `#ffe87c` | — |
| `bold` | 900 | scale-blur | yellow `#ffe44d` | tech |
| `kinetic` | 800 | slide-up | orange `#ff5e3a` | — |
| `editorial` | 400 | blur-clear | italic off-white | luxury |

## Emphasis detection

A word is emphasized if any of the following is true:

- Contains digits (numbers always emphasized)
- In the tone keyword set (tech / editorial / luxury vocabulary)
- In the domain keyword set — startup/pitch words, superlatives, intensifiers
- **Prosodically stressed** — spoken 60%+ slower than its character count predicts (uses Whisper timestamps)
- **Noun or adjective** — detected via `compromise` POS tagging
- Proper noun (capitalized mid-sentence)
- Last content word of a multi-word caption

Words with Whisper confidence < 0.6 render at 55% opacity.

## Caption density

Group size (words per caption) is calibrated to speech rate automatically:

| Speech rate | Max words | Min words |
|---|---|---|
| Fast (>3.5 w/s) | 6 | 2 |
| Normal | 8 | 3 |
| Slow (<1.8 w/s) | 9 | 4 |

## Line breaks

Break position is determined in order:
1. **LLM** — Claude Haiku picks the most natural phrase boundary (requires `ANTHROPIC_API_KEY`)
2. **Timing gap** — largest internal pause between consecutive words (from Whisper timestamps)
3. **Linguistic fallback** — nearest preposition or conjunction to the midpoint

## Debug screenshots

Inspect a specific caption frame without rendering the full video:

```bash
node screenshot.js output/<name>/<name>_captions_portrait.html <timestamp_ms> /tmp/out.png
```

## Output structure

```
output/<name>/
  <name>_cues.json                          # timestamped caption data
  <name>_captions_landscape.html            # 1920×1080 caption overlay
  <name>_captions_portrait.html             # 1080×1920 caption overlay
  captions/
    <name>_captions_landscape_1920x1080.mp4
    <name>_captions_portrait_1080x1920.mp4
```
