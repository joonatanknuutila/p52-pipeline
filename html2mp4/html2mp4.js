#!/usr/bin/env node

const puppeteer = require('puppeteer');
const { spawn } = require('child_process');
const path = require('path');
const fs = require('fs');
const minimist = require('minimist');

const argv = minimist(process.argv.slice(2), {
  default: { duration: null, fps: 60, width: 1920, height: 1080, output: 'output.mp4' },
  boolean: ['audio', 'auto'],
  string:  ['cues'],
});

const [inputFile] = argv._;
if (!inputFile) {
  console.error('Usage: html2mp4.js <input.html> [--duration 5] [--fps 30] [--width 1920] [--height 1080] [--output output.mp4]');
  process.exit(1);
}

const { fps, width, height } = argv;

function detectDuration(htmlFile) {
  const src = fs.readFileSync(htmlFile, 'utf8');
  const matches = [...src.matchAll(/setTimeout\s*\([^,]+,\s*(\d+)\s*\)/g)];
  if (!matches.length) return null;
  const maxMs = Math.max(...matches.map(m => parseInt(m[1], 10)));
  return maxMs / 1000 + 2;
}

const duration = argv.duration !== null ? argv.duration : (detectDuration(path.resolve(argv._[0])) ?? 5);
if (argv.duration === null) console.log(`Auto-detected duration: ${duration}s (last setTimeout + 2s)`);

function resolveOutput(requested) {
  if (!fs.existsSync(requested)) return requested;
  const ext = path.extname(requested);
  const base = requested.slice(0, -ext.length);
  let n = 2;
  while (fs.existsSync(`${base}_v${n}${ext}`)) n++;
  return `${base}_v${n}${ext}`;
}

const output = resolveOutput(argv.output);
if (output !== argv.output) console.log(`Output already exists — writing to: ${output}`);

const totalFrames = Math.round(duration * fps);
const frameInterval = 1000 / fps;

(async () => {
  const absoluteInput = path.resolve(inputFile);
  console.log(`Capturing ${totalFrames} frames at ${fps}fps (${duration}s) — ${width}x${height}`);

  const browser = await createBrowser(width, height);

  const page = await browser.newPage();
  await page.setViewport({ width, height });

  // Inject time overrides before the page loads so animations use fake time
  await page.evaluateOnNewDocument((interval) => {
    let fakeNow = Date.now();

    // Override Date
    const OrigDate = Date;
    class FakeDate extends OrigDate {
      constructor(...args) { args.length ? super(...args) : super(fakeNow); }
      static now() { return fakeNow; }
    }
    window.Date = FakeDate;

    // Override performance.now()
    const origPerfNow = performance.now.bind(performance);
    let fakePerf = origPerfNow();
    performance.now = () => fakePerf;

    // Timer queue for setTimeout / setInterval
    let timerIdCounter = 1;
    const timeouts = [];   // { id, deadline, fn }
    const intervals = [];  // { id, ms, nextDeadline, fn }

    window.setTimeout = (fn, ms = 0, ...args) => {
      const id = timerIdCounter++;
      timeouts.push({ id, deadline: fakeNow + ms, fn: () => fn(...args) });
      return id;
    };
    window.clearTimeout = (id) => {
      const idx = timeouts.findIndex(t => t.id === id);
      if (idx !== -1) timeouts.splice(idx, 1);
    };

    window.setInterval = (fn, ms = 0, ...args) => {
      const id = timerIdCounter++;
      intervals.push({ id, ms, nextDeadline: fakeNow + ms, fn: () => fn(...args) });
      return id;
    };
    window.clearInterval = (id) => {
      const idx = intervals.findIndex(t => t.id === id);
      if (idx !== -1) intervals.splice(idx, 1);
    };

    function fireDueTimers() {
      // Fire all due timeouts (may enqueue more, so iterate until stable)
      let fired;
      do {
        fired = false;
        for (let i = timeouts.length - 1; i >= 0; i--) {
          if (timeouts[i].deadline <= fakeNow) {
            const [t] = timeouts.splice(i, 1);
            t.fn();
            fired = true;
          }
        }
      } while (fired);

      // Fire all due intervals (each fires once per tick at most)
      for (const t of intervals) {
        if (t.nextDeadline <= fakeNow) {
          t.fn();
          t.nextDeadline += t.ms;
        }
      }
    }

    // Override requestAnimationFrame to pass fake timestamp to callbacks
    const origRAF = window.requestAnimationFrame.bind(window);
    window.requestAnimationFrame = (cb) => origRAF(() => cb(fakePerf));

    // CSS animation / transition control via Web Animations API
    const managedAnims = new WeakSet();

    function pauseAndManage(anim) {
      if (managedAnims.has(anim)) return;
      managedAnims.add(anim);
      const ct = anim.currentTime ?? 0;
      anim.pause();
      anim.currentTime = ct;
    }

    // Intercept animations and transitions as they start
    document.addEventListener('animationstart',  () => document.getAnimations().forEach(pauseAndManage), true);
    document.addEventListener('transitionstart', () => document.getAnimations().forEach(pauseAndManage), true);

    // Expose tick function for the capture loop to advance time
    window.__tickFrame = () => {
      fakeNow += interval;
      fakePerf += interval;
      fireDueTimers();
      // Advance all CSS animations and transitions by exactly one frame interval
      document.getAnimations().forEach(anim => {
        pauseAndManage(anim);
        anim.currentTime = (anim.currentTime ?? 0) + interval;
      });
    };
  }, frameInterval);

  await page.goto(`file://${absoluteInput}`, { waitUntil: 'networkidle0' });

  const ffmpeg = spawn('ffmpeg', [
    '-y',
    '-framerate', String(fps),
    '-f', 'image2pipe',
    '-vcodec', 'png',
    '-i', 'pipe:0',
    '-c:v', 'libx264',
    '-preset', 'slow',
    '-crf', '18',
    '-pix_fmt', 'yuv420p',
    '-colorspace', 'bt709',
    '-color_primaries', 'bt709',
    '-color_trc', 'bt709',
    '-movflags', '+faststart',
    output,
  ], { stdio: ['pipe', 'inherit', 'inherit'] });

  for (let i = 0; i < totalFrames; i++) {
    const buffer = await page.screenshot({ type: 'png' });
    const ok = ffmpeg.stdin.write(buffer);
    if (!ok) await new Promise(resolve => ffmpeg.stdin.once('drain', resolve));
    if (i % fps === 0) console.log(`  frame ${i}/${totalFrames}`);
    if (i < totalFrames - 1) {
      const frameStart = Date.now();
      await page.evaluate(() => new Promise(resolve => {
        window.__tickFrame();
        requestAnimationFrame(resolve);
      }));
      const elapsed = Date.now() - frameStart;
      const remaining = frameInterval - elapsed;
      if (remaining > 0) await new Promise(resolve => setTimeout(resolve, remaining));
    }
  }

  ffmpeg.stdin.end();
  await new Promise((resolve, reject) => {
    ffmpeg.on('close', code => code === 0 ? resolve() : reject(new Error(`ffmpeg exited with code ${code}`)));
  });

  await browser.close();
  console.log(`Done: ${output}`);

  if (argv.audio) {
    console.log('Audio pipeline coming soon.');
  }
})().catch(err => {
  console.error(err);
  process.exit(1);
});

async function createBrowser(width, height) {
  if (process.env.PUPPETEER_BROWSER_WS_ENDPOINT) {
    return puppeteer.connect({ browserWSEndpoint: process.env.PUPPETEER_BROWSER_WS_ENDPOINT });
  }
  if (process.env.PUPPETEER_BROWSER_URL) {
    return puppeteer.connect({ browserURL: process.env.PUPPETEER_BROWSER_URL });
  }

  try {
    return await puppeteer.launch({
      headless: 'new',
      executablePath: process.env.PUPPETEER_EXECUTABLE_PATH || undefined,
      args: [
        `--window-size=${width},${height}`,
        '--no-sandbox',
        '--disable-setuid-sandbox',
        '--disable-web-security',
        '--disable-background-timer-throttling',
        '--disable-backgrounding-occluded-windows',
        '--disable-renderer-backgrounding',
        '--disable-gpu-vsync',
      ]
    });
  } catch (err) {
    const details = String(err && (err.stack || err.message || err));
    if (details.includes('Failed to launch the browser process')) {
      throw new Error(
        'Puppeteer could not launch Chromium from this process. On macOS this can happen ' +
        'inside a restricted sandbox when Chrome cannot register its Mach bootstrap services. ' +
        'Start Chrome with remote debugging outside the sandbox and rerun with ' +
        'PUPPETEER_BROWSER_URL=http://127.0.0.1:9222, or run this renderer from a normal shell.\n\n' +
        details
      );
    }
    throw err;
  }
}
