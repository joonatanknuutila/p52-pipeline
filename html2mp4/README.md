# html2mp4

Converts an HTML animation to an MP4 video by driving a headless Chromium instance frame-by-frame with a fully synthetic time clock.

## Usage

```bash
node html2mp4.js <input.html> --duration 31 --fps 60 --width 1920 --height 1080 --output output.mp4
```

| Argument | Default | Description |
|---|---|---|
| `--duration` | `5` | Length of the recording in seconds |
| `--fps` | `60` | Frames per second |
| `--width` | `1920` | Viewport width in pixels |
| `--height` | `1080` | Viewport height in pixels |
| `--output` | `output.mp4` | Output file path |

## Dependencies

- Node.js
- `puppeteer` — headless Chromium
- `minimist` — argument parsing
- `ffmpeg` — video encoding (must be in PATH)

```bash
npm install
brew install ffmpeg
```

## How it works

### 1. Startup & argument parsing

`minimist` parses CLI args with defaults and resolves the input HTML to an absolute path.

### 2. Browser launch

Puppeteer spawns a headless Chromium process with flags that disable throttling, vsync, and background process de-prioritisation — all things that would cause timing drift during capture.

### 3. Time injection

Before the page loads, a script is injected via `evaluateOnNewDocument` that overrides the page's entire concept of time:

- `Date.now()` and `performance.now()` return a fake clock
- `setTimeout` / `setInterval` callbacks are stored in a queue instead of scheduled for real
- `requestAnimationFrame` wraps each callback to receive the fake timestamp
- CSS animations and transitions are intercepted via `animationstart` / `transitionstart` and immediately paused so they don't run on real time
- `window.__tickFrame()` is exposed — calling it advances the fake clock by exactly one frame interval and fires everything that is due

### 4. Page load

`page.goto()` opens the HTML file. `waitUntil: 'networkidle0'` waits until the page is fully settled. At this point the page is frozen in fake time — no animations are moving, no timers have fired.

### 5. ffmpeg spawn

ffmpeg is started as a child process with its stdin open as a pipe. It is configured to accept a stream of PNG images and encode them into H.264 MP4. It sits waiting for data.

### 6. Capture loop

For each frame:

1. `page.screenshot()` takes a PNG snapshot of the current frozen state and returns it as a buffer in memory
2. The buffer is written directly to ffmpeg's stdin pipe — no disk writes
3. `__tickFrame()` is called inside a `page.evaluate()` — this advances fake time by `1000/fps` ms, fires any `setTimeout` callbacks whose deadline has passed, and advances every CSS animation's `currentTime` by one frame
4. `requestAnimationFrame(resolve)` fires, letting all rAF-driven canvas loops run one iteration with the new fake timestamp
5. A wall-clock wait pads out any remaining real time so each frame takes at least `1/fps` seconds of real time to settle

### 7. Encoding

When the loop finishes, `ffmpeg.stdin.end()` signals end of stream. ffmpeg encodes all received PNGs into an H.264 MP4 and exits. The process awaits its close event to confirm success.

### 8. Cleanup

Browser closes. Done.

---

The key insight is that the page never experiences real time — it lives entirely in a manually-advanced fake timeline. Every mechanism the HTML uses to animate (CSS, JS timers, rAF, canvas) is intercepted and driven frame-by-frame by the capture loop, producing a perfectly deterministic recording.
