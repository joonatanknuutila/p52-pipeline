'use strict';

const fs       = require('fs');
const path     = require('path');
const INTER_CSS = require('./fonts');

const EASING = 'cubic-bezier(0.16, 1, 0.3, 1)';

// ── Caption HTML ──────────────────────────────────────────────────────────────

// Animation definitions keyed by name (referenced from styles.js)
const ANIM_DEFS = {
  'fade-up': {
    reset:  { transform: 'translateY(20px) scale(0.94)', filter: 'blur(4px)' },
    trans:  (d) => `opacity ${d}ms cubic-bezier(0.16,1,0.3,1), transform ${d}ms cubic-bezier(0.16,1,0.3,1), filter ${d}ms cubic-bezier(0.16,1,0.3,1)`
  },
  'scale-blur': {
    reset:  { transform: 'translateY(12px) scale(1.12)', filter: 'blur(8px)' },
    trans:  (d) => `opacity ${d}ms cubic-bezier(0.34,1.4,0.64,1), transform ${d}ms cubic-bezier(0.34,1.4,0.64,1), filter ${d}ms cubic-bezier(0.16,1,0.3,1)`
  },
  'slide-up': {
    reset:  { transform: 'translateY(36px) scale(0.96)', filter: 'none' },
    trans:  (d) => `opacity ${d}ms cubic-bezier(0.16,1,0.3,1), transform ${d}ms cubic-bezier(0.16,1,0.3,1)`
  },
  'blur-clear': {
    reset:  { transform: 'scale(0.96)', filter: 'blur(14px)' },
    trans:  (d) => `opacity ${d}ms cubic-bezier(0.16,1,0.3,1), filter ${d}ms cubic-bezier(0.16,1,0.3,1), transform ${d}ms cubic-bezier(0.16,1,0.3,1)`
  },
  'soft-rise': {
    reset:  { transform: 'translateY(12px)', filter: 'none' },
    trans:  (d) => `opacity ${d}ms cubic-bezier(0.25,0.46,0.45,0.94), transform ${d}ms cubic-bezier(0.25,0.46,0.45,0.94)`
  }
};

// Font size is fixed per orientation — set in styles.js, used as-is everywhere.
// No per-caption scaling. Sizes are chosen to fit the longest expected caption (7 words)
// in exactly 2 lines. splitLongCaptions() in llm_enhance.js enforces the word cap upstream.

// Conservative Inter weight-300 glyph width ratio.
// Slightly over-estimated to ensure simulated widths exceed real widths.
const CHAR_WIDTH_300 = 0.62;

// Simulate flex-wrap line count for a word list at given geometry.
function countRows(words, fs, availWidth, wordGapPx) {
  let rowWidth = 0;
  let rows = 1;
  for (let i = 0; i < words.length; i++) {
    const wPx = words[i].length * fs * CHAR_WIDTH_300 + (i < words.length - 1 ? wordGapPx : 0);
    if (rowWidth + wPx > availWidth && rowWidth > 0) {
      rows++;
      rowWidth = words[i].length * fs * CHAR_WIDTH_300;
    } else {
      rowWidth += wPx;
    }
  }
  return rows;
}

// Hard 2-line enforcement — recursive so split halves are also checked.
// Accounts for word gaps and checks break_before segments individually.
function enforceMaxLines(captions, fs, vpW, hPad, wordGapEm) {
  const availWidth = vpW - hPad * 2;
  const wordGapPx  = (wordGapEm || 0.28) * fs;
  const result = [];
  for (const cap of captions) {
    const bp = cap.break_before;
    const overflows = bp != null && bp > 0 && bp < cap.words.length
      ? countRows(cap.words.slice(0, bp), fs, availWidth, wordGapPx) > 1 ||
        countRows(cap.words.slice(bp),    fs, availWidth, wordGapPx) > 1
      : countRows(cap.words, fs, availWidth, wordGapPx) > 2;

    if (!overflows) {
      result.push(cap);
      continue;
    }
    const at = (cap.break_before != null && cap.break_before > 0 && cap.break_before < cap.words.length)
      ? cap.break_before
      : Math.ceil(cap.words.length / 2);
    const fraction = at / cap.words.length;
    const midTime  = cap.start + (cap.end - cap.start) * fraction;
    const left = { ...cap, words: cap.words.slice(0, at),
      emphasized:     cap.emphasized     ? cap.emphasized.slice(0, at)     : cap.words.slice(0, at).map(() => false),
      low_confidence: cap.low_confidence ? cap.low_confidence.slice(0, at) : cap.words.slice(0, at).map(() => false),
      break_before: null, end: midTime, transition_out: 'hard_cut' };
    const right = { ...cap, words: cap.words.slice(at),
      emphasized:     cap.emphasized     ? cap.emphasized.slice(at)     : cap.words.slice(at).map(() => false),
      low_confidence: cap.low_confidence ? cap.low_confidence.slice(at) : cap.words.slice(at).map(() => false),
      break_before: null, start: midTime };
    // Recursively check each half — handles pathological long-word cases
    for (const half of enforceMaxLines([left, right], fs, vpW, hPad, wordGapEm)) {
      result.push(half);
    }
  }
  return result;
}

// Preview HTML: same styling as the real output but captions cycle every 2s in a loop.
// Viewport is scaled to fit any browser window. Use for style iteration — no audio needed.
function buildPreviewHtml(cues, style) {
  const vpW = 1080, vpH = 1920, hPad = 72, bottomPct = 22;
  const fs = style.fontSize.portrait;
  const captions = enforceMaxLines(cues.captions, fs, vpW, hPad, style.wordGap);
  const anim = ANIM_DEFS[style.animation] || ANIM_DEFS['fade-up'];
  const dur  = style.animDuration;
  const stagger = style.stagger;
  const DWELL = 2200; // ms per caption in preview

  const groups = captions.map((cap, i) => {
    const emphFontSize = Math.round(fs * 1.12);
    const breakAt = cap.break_before != null ? cap.break_before
                  : cap.words.length > 5     ? Math.floor(cap.words.length / 2)
                  : -1;
    const spans = cap.words.map((w, wi) => {
      const isEmph  = cap.emphasized && cap.emphasized[wi];
      const emphClass = isEmph ? ' emph' : '';
      const sizeStyle = isEmph ? ` style="font-size:${emphFontSize}px"` : '';
      const br = wi === breakAt ? '<div class="line-break"></div>' : '';
      return `${br}<span class="word${emphClass}" id="g${i}w${wi}"${sizeStyle}>${w}</span>`;
    }).join('');
    return `<div class="cap-group" id="g${i}">${spans}</div>`;
  }).join('\n  ');

  // Counter overlay
  const counter = `<div id="counter" style="position:fixed;top:16px;right:20px;font-family:monospace;font-size:13px;color:rgba(255,255,255,0.4);z-index:999;"></div>`;

  return `<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>Caption Preview</title>
  <style>
    ${INTER_CSS}
    * { margin: 0; padding: 0; box-sizing: border-box; }
    html, body { width: 100%; height: 100%; background: #000; }
    .stage {
      width: ${vpW}px;
      height: ${vpH}px;
      background: #000;
      position: relative;
      transform-origin: top left;
    }
    .cap-group {
      position: absolute;
      bottom: ${bottomPct}%;
      left: ${hPad}px;
      right: ${hPad}px;
      display: flex;
      flex-wrap: wrap;
      justify-content: center;
      align-items: baseline;
      align-content: flex-end;
      font-size: ${fs}px;
      gap: 0 ${style.wordGap}em;
      row-gap: ${style.rowGap}em;
      opacity: 0;
    }
    .line-break { flex-basis: 100%; height: 0; }
    .word {
      display: inline-block;
      font-family: 'Inter', sans-serif;
      font-size: inherit;
      font-weight: ${style.fontWeight};
      color: ${style.color};
      line-height: ${style.lineHeight};
      letter-spacing: ${style.letterSpacing};
      -webkit-text-stroke: ${style.textStroke};
      opacity: 0;
      will-change: opacity, transform, filter;
      text-shadow: ${style.textShadow};
      transform-origin: bottom center;
    }
    .word.emph {
      font-weight: ${style.emphWeight};
      font-style: ${style.emphStyle};
      color: ${style.emphColor};
    }
  </style>
</head>
<body>
  <div class="stage" id="stage">
    ${groups}
  </div>
  ${counter}
  <script>
    // Scale stage to fit browser window
    function scale() {
      var s = document.getElementById('stage');
      var r = Math.min(window.innerWidth / ${vpW}, window.innerHeight / ${vpH});
      s.style.transform = 'scale(' + r + ')';
      s.style.marginLeft = ((window.innerWidth  - ${vpW} * r) / 2) + 'px';
      s.style.marginTop  = ((window.innerHeight - ${vpH} * r) / 2) + 'px';
    }
    scale();
    window.addEventListener('resize', scale);

    var captions = ${JSON.stringify(captions.map(c => c.words))};
    var current = 0;
    var animTrans = ${JSON.stringify(anim.trans(dur))};
    var animReset = ${JSON.stringify(anim.reset)};

    function showCaption(i) {
      document.querySelectorAll('.cap-group').forEach(function(g) { g.style.opacity = '0'; });
      var g = document.getElementById('g' + i);
      if (!g) return;
      g.style.opacity  = '1';
      g.style.fontSize = '${fs}px';
      document.getElementById('counter').textContent = (i + 1) + ' / ' + captions.length;
      Array.from(g.querySelectorAll('.word')).forEach(function(w) {
        w.style.transition = 'none';
        w.style.opacity    = '0';
        w.style.transform  = animReset.transform;
        w.style.filter     = animReset.filter;
      });
      Array.from(g.querySelectorAll('.word')).forEach(function(w, wi) {
        setTimeout(function() {
          w.style.transition = animTrans;
          w.style.opacity    = '1';
          w.style.transform  = 'none';
          w.style.filter     = 'none';
        }, 50 + wi * ${stagger});
      });
    }

    function next() {
      showCaption(current);
      current = (current + 1) % captions.length;
      setTimeout(next, ${DWELL});
    }
    next();
  </script>
</body>
</html>`;
}

// Build a single caption HTML for one specific orientation — no media queries,
// no responsive logic. All values are hardcoded for the given viewport.
// Hero caption font sizes — large, cinematic, single word fills frame
const HERO_FONT_SIZE = { portrait: 210, landscape: 168 };

function buildCaptionHtml(cues, style, orientation) {
  const anim    = ANIM_DEFS[style.animation] || ANIM_DEFS['fade-up'];
  const dur     = style.animDuration;
  const stagger = style.stagger;

  const isPortrait = orientation === 'portrait';
  const vpW      = isPortrait ? 1080 : 1920;
  const vpH      = isPortrait ? 1920 : 1080;
  const hPad     = isPortrait ?   72 :   80;
  const bottomPct = isPortrait ? 22 : 16;
  const baseFontSize = isPortrait ? style.fontSize.portrait : style.fontSize.landscape;
  const fs = baseFontSize; // single fixed size for the entire video
  const heroFs = isPortrait ? HERO_FONT_SIZE.portrait : HERO_FONT_SIZE.landscape;

  // Hard constraint: split any caption that would overflow 2 lines at this orientation's geometry
  // Hero captions are single words — skip enforceMaxLines for them, run on normal captions only
  const normalCaptions = (cues.captions || []).filter(c => c.display_mode !== 'hero');
  const enforcedNormal = enforceMaxLines(normalCaptions, fs, vpW, hPad, style.wordGap);

  // Rebuild full caption list preserving hero captions at their original positions by timestamp
  const heroCaptions = (cues.captions || []).filter(c => c.display_mode === 'hero');
  const allCaptions = [...enforcedNormal, ...heroCaptions].sort((a, b) => a.start - b.start);

  // Pre-build word spans — emph font-size baked inline to avoid reflow on animation
  const groups = allCaptions.map((cap, i) => {
    const isHero = cap.display_mode === 'hero';

    if (isHero) {
      const word = (cap.words[0] || '').toUpperCase();
      return `<div class="cap-group cap-group-hero" id="g${i}"><span class="word" id="g${i}w0">${word}</span></div>`;
    }

    const emphFontSize = Math.round(fs * 1.12);
    const breakAt = cap.break_before != null ? cap.break_before
                  : cap.words.length > 5     ? Math.floor(cap.words.length / 2)
                  : -1;
    const spans = cap.words.map((w, wi) => {
      const isEmph   = cap.emphasized     && cap.emphasized[wi];
      const isLowConf = cap.low_confidence && cap.low_confidence[wi];
      const emphClass = isEmph ? ' emph' : '';
      const lcAttr    = isLowConf ? ' data-lc="1"' : '';
      const sizeStyle = isEmph ? ` style="font-size:${emphFontSize}px"` : '';
      const br = wi === breakAt ? '<div class="line-break"></div>' : '';
      return `${br}<span class="word${emphClass}" id="g${i}w${wi}"${sizeStyle}${lcAttr}>${w}</span>`;
    }).join('');
    return `<div class="cap-group" id="g${i}" data-fs="${fs}">${spans}</div>`;
  }).join('\n  ');

  // JS timing blocks
  const blocks = allCaptions.map((cap, i) => {
    const showMs = Math.round(cap.start * 1000);
    const hideMs = Math.round(cap.end   * 1000);
    const outMs  = cap.transition_out === 'hard_cut'  ?   0
                 : cap.transition_out === 'fast_fade' ?  60
                 : 160;

    const isHero = cap.display_mode === 'hero';

    if (isHero) {
      return `
      // ── Hero ${i}: ${JSON.stringify(cap.words[0])}
      setTimeout(function() {
        document.querySelectorAll('.cap-group').forEach(function(g) { g.style.opacity = '0'; g.style.transition = 'none'; });
        var g = document.getElementById('g${i}');
        g.style.opacity = '1';
        var w = document.getElementById('g${i}w0');
        if (w) { w.style.transition = 'none'; w.style.opacity = '0'; w.style.transform = 'scale(0.55)'; w.style.filter = 'blur(10px)'; }
      }, ${showMs});
      setTimeout(function() {
        var w = document.getElementById('g${i}w0');
        if (!w) return;
        w.style.transition = 'opacity 220ms ease, transform 380ms cubic-bezier(0.34,1.4,0.64,1), filter 220ms ease';
        w.style.opacity = '1';
        w.style.transform = 'scale(1)';
        w.style.filter = 'none';
      }, ${showMs + 50});
      setTimeout(function() {
        var g = document.getElementById('g${i}');
        g.style.transition = 'opacity 80ms ease';
        g.style.opacity = '0';
      }, ${hideMs});`;
    }

    const wordTriggers = cap.words.map((_, wi) => {
      return `
      setTimeout(function() {
        var w = document.getElementById('g${i}w${wi}');
        if (!w) return;
        w.style.transition = ${JSON.stringify(anim.trans(dur))};
        w.style.opacity    = '1';
        w.style.transform  = 'none';
        w.style.filter     = 'none';
      }, ${showMs + 50 + wi * stagger});`;
    }).join('');

    return `
      // ── Sentence ${i}: ${JSON.stringify(cap.words.join(' '))}
      setTimeout(function() {
        document.querySelectorAll('.cap-group').forEach(function(g) { g.style.opacity = '0'; });
        var g = document.getElementById('g${i}');
        g.style.opacity  = '1';
        g.style.fontSize = '${fs}px';
        Array.from(g.querySelectorAll('.word')).forEach(function(w) {
          w.style.transition = 'none';
          w.style.opacity    = '0';
          w.style.transform  = ${JSON.stringify(anim.reset.transform)};
          w.style.filter     = ${JSON.stringify(anim.reset.filter)};
        });
      }, ${showMs});
${wordTriggers}
      setTimeout(function() {
        var g = document.getElementById('g${i}');
        g.style.transition = 'opacity ${outMs}ms ease';
        g.style.opacity    = '0';
      }, ${hideMs});`;
  }).join('\n');

  return `<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <style>
    ${INTER_CSS}
    * { margin: 0; padding: 0; box-sizing: border-box; }
    body {
      width: ${vpW}px;
      height: ${vpH}px;
      background: #000;
      overflow: hidden;
      position: relative;
    }
    .cap-group {
      position: absolute;
      bottom: ${bottomPct}%;
      left: ${hPad}px;
      right: ${hPad}px;
      display: flex;
      flex-wrap: wrap;
      justify-content: center;
      align-items: baseline;
      align-content: flex-end;
      font-size: ${baseFontSize}px;
      gap: 0 ${style.wordGap}em;
      row-gap: ${style.rowGap}em;
      opacity: 0;
    }
    .cap-group-hero {
      position: absolute;
      top: 0;
      left: 0;
      right: 0;
      bottom: 0;
      display: flex;
      justify-content: center;
      align-items: center;
      font-size: ${heroFs}px;
      opacity: 0;
    }
    .cap-group-hero .word {
      font-family: 'Inter', sans-serif;
      font-size: ${heroFs}px;
      font-weight: 900;
      color: #ffffff;
      letter-spacing: -8px;
      line-height: 1;
      text-shadow: 0 6px 48px rgba(0,0,0,0.95), 0 0 120px rgba(255,255,255,0.08);
      -webkit-text-stroke: 0px;
      opacity: 0;
      transform-origin: center center;
      will-change: opacity, transform, filter;
    }
    .line-break {
      flex-basis: 100%;
      height: 0;
    }
    .word {
      display: inline-block;
      font-family: 'Inter', sans-serif;
      font-size: inherit;
      font-weight: ${style.fontWeight};
      color: ${style.color};
      line-height: ${style.lineHeight};
      letter-spacing: ${style.letterSpacing};
      -webkit-text-stroke: ${style.textStroke};
      opacity: 0;
      will-change: opacity, transform, filter;
      text-shadow: ${style.textShadow};
      transform-origin: bottom center;
    }
    .word.emph {
      font-weight: ${style.emphWeight};
      font-style: ${style.emphStyle};
      color: ${style.emphColor};
    }
  </style>
</head>
<body>
  ${groups}
  <script>
    (function() {
${blocks}
    })();
  </script>
</body>
</html>`;
}

// ── Animation HTML shell ──────────────────────────────────────────────────────

function animationShell(title, bodyContent, scriptContent) {
  return `<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>${title}</title>
  <style>
    ${INTER_CSS}

    :root {
      --accent:     #ffffff;
      --accent-dim: rgba(255,255,255,0.3);
      --accent-sub: rgba(255,255,255,0.1);
      --bg:         #000000;
      --ease:       ${EASING};
    }

    * { margin: 0; padding: 0; box-sizing: border-box; }

    body {
      width: 100vw;
      height: 100vh;
      background: var(--bg);
      display: flex;
      align-items: center;
      justify-content: center;
      overflow: hidden;
      font-family: 'Inter', sans-serif;
      color: var(--accent);
    }

    .wrap {
      width: 85%;
      text-align: center;
    }

    /* 9:16 layout adjustments */
    @media (max-aspect-ratio: 1/1) {
      .wrap { width: 88%; }
    }
  </style>
</head>
<body>
  <div class="wrap">
    ${bodyContent}
  </div>
  <script>
${scriptContent}
  </script>
</body>
</html>`;
}

// ── Animation components ──────────────────────────────────────────────────────

function buildDataCounter(anim) {
  const { value, unit } = anim.data;
  const durationMs = Math.round(anim.duration * 1000);

  const body = `
    <div id="counter" style="display:flex;align-items:baseline;justify-content:center;gap:0.15em;opacity:0;transform:translateY(12px);">
      <span id="num" style="font-size:clamp(80px,16vw,220px);font-weight:900;line-height:1;font-variant-numeric:tabular-nums;">0</span>
      <span style="font-size:clamp(36px,6vw,90px);font-weight:700;color:var(--accent-dim);padding-top:0.1em;">${unit || ''}</span>
    </div>`;

  const script = `
    (function() {
      var wrap  = document.getElementById('counter');
      var numEl = document.getElementById('num');
      var target = ${value};
      var dur    = ${durationMs};
      var start  = null;

      wrap.style.transition = 'opacity 400ms var(--ease), transform 400ms var(--ease)';
      requestAnimationFrame(function() { requestAnimationFrame(function() {
        wrap.style.opacity   = '1';
        wrap.style.transform = 'translateY(0)';
        requestAnimationFrame(function tick(ts) {
          if (!start) start = ts;
          var p = Math.min((ts - start) / dur, 1);
          var e = 1 - Math.pow(1 - p, 3);
          numEl.textContent = Math.round(e * target).toLocaleString();
          if (p < 1) requestAnimationFrame(tick);
        });
      }); });
    })();`;

  return animationShell('Data Counter', body, script);
}

function buildBarChart(anim) {
  const bars = anim.data.bars || [
    { label: anim.data.comparison || '', value: 75 }
  ];
  const maxVal    = Math.max(...bars.map(b => b.value));
  const durationMs = Math.round(anim.duration * 1000);
  const stagger    = 150;
  const barDur     = Math.max(600, durationMs - stagger * (bars.length - 1));

  const barHtml = bars.map((b, i) => {
    const pct = ((b.value / maxVal) * 100).toFixed(1);
    return `
      <div style="display:flex;flex-direction:column;align-items:center;flex:1;gap:12px;">
        <span id="val-${i}" style="font-size:clamp(16px,2.2vw,32px);font-weight:700;opacity:0;transition:opacity 300ms var(--ease);">${b.value}</span>
        <div style="width:min(100%,140px);height:clamp(140px,28vh,380px);background:var(--accent-sub);border-radius:4px;display:flex;align-items:flex-end;overflow:hidden;">
          <div id="bar-${i}" style="width:100%;height:0%;background:var(--accent);border-radius:4px;transition:height ${barDur}ms var(--ease);"></div>
        </div>
        <span style="font-size:clamp(12px,1.6vw,22px);font-weight:700;color:var(--accent-dim);letter-spacing:0.06em;text-transform:uppercase;">${b.label}</span>
      </div>`;
  }).join('');

  const body = `<div id="chart" style="display:flex;align-items:flex-end;gap:clamp(12px,3vw,48px);width:100%;opacity:0;">${barHtml}</div>`;

  const script = `
    (function() {
      var chart = document.getElementById('chart');
      chart.style.transition = 'opacity 300ms var(--ease)';
      requestAnimationFrame(function() { requestAnimationFrame(function() {
        chart.style.opacity = '1';
        ${bars.map((_, i) => `
        setTimeout(function() {
          document.getElementById('bar-${i}').style.height = '${((bars[i].value / maxVal) * 100).toFixed(1)}%';
          setTimeout(function() { document.getElementById('val-${i}').style.opacity = '1'; }, ${barDur});
        }, ${i * stagger});`).join('')}
      }); });
    })();`;

  return animationShell('Bar Chart', body, script);
}

function buildListBuilder(anim) {
  const count = anim.data.count || 3;
  const durationMs = Math.round(anim.duration * 1000);
  const itemDelay  = Math.round(durationMs / (count + 1));

  const items = Array.from({ length: count }, (_, i) => `
    <div id="item-${i}" style="display:flex;align-items:center;gap:clamp(12px,2vw,28px);text-align:left;opacity:0;transform:translateX(-20px);transition:opacity 400ms var(--ease),transform 400ms var(--ease);margin:clamp(10px,1.5vh,20px) 0;">
      <div style="flex-shrink:0;width:3px;height:clamp(24px,3.5vh,44px);background:var(--accent);border-radius:2px;"></div>
      <span style="font-size:clamp(20px,3vw,48px);font-weight:600;line-height:1.2;">Item ${i + 1}</span>
    </div>`).join('');

  const script = `
    (function() {
      ${Array.from({ length: count }, (_, i) => `
      setTimeout(function() {
        var el = document.getElementById('item-${i}');
        el.style.opacity   = '1';
        el.style.transform = 'translateX(0)';
      }, ${(i + 1) * itemDelay});`).join('')}
    })();`;

  return animationShell('List Builder', `<div style="text-align:left;">${items}</div>`, script);
}

function buildTimeline(anim) {
  const from = anim.data.from || '';
  const to   = anim.data.to   || 'Now';
  const durationMs = Math.round(anim.duration * 1000);

  const body = `
    <div id="tl" style="width:100%;opacity:0;">
      <div style="display:flex;align-items:center;justify-content:space-between;gap:24px;">
        <span style="font-size:clamp(24px,4vw,60px);font-weight:700;white-space:nowrap;">${from}</span>
        <div style="flex:1;height:2px;background:var(--accent-sub);overflow:hidden;">
          <div id="line" style="height:100%;width:0%;background:var(--accent);transition:width ${durationMs}ms var(--ease);"></div>
        </div>
        <span style="font-size:clamp(24px,4vw,60px);font-weight:700;white-space:nowrap;">${to}</span>
      </div>
    </div>`;

  const script = `
    (function() {
      var tl   = document.getElementById('tl');
      var line = document.getElementById('line');
      tl.style.transition = 'opacity 300ms var(--ease)';
      requestAnimationFrame(function() { requestAnimationFrame(function() {
        tl.style.opacity = '1';
        line.style.width = '100%';
      }); });
    })();`;

  return animationShell('Timeline', body, script);
}

function buildWordEmphasis(anim) {
  const phrase     = anim.data.phrase || '';
  const durationMs = Math.round(anim.duration * 1000);

  const body = `
    <div id="word" style="font-size:clamp(64px,12vw,160px);font-weight:900;text-transform:uppercase;letter-spacing:0.04em;opacity:0;transform:scale(0.95);transition:opacity 500ms var(--ease),transform 500ms var(--ease);">
      ${phrase}
    </div>`;

  const script = `
    (function() {
      var el = document.getElementById('word');
      requestAnimationFrame(function() { requestAnimationFrame(function() {
        el.style.opacity   = '1';
        el.style.transform = 'scale(1)';
      }); });
      setTimeout(function() {
        el.style.transition = 'opacity 300ms ease, transform 300ms ease';
        el.style.opacity    = '0';
        el.style.transform  = 'scale(1.05)';
      }, ${Math.max(durationMs - 350, 200)});
    })();`;

  return animationShell('Word Emphasis', body, script);
}

function buildQuoteHighlight(anim) {
  const quote      = anim.data.quote || '';
  const durationMs = Math.round(anim.duration * 1000);
  const words      = quote.split(' ');
  const wordDelay  = 120;
  const underlineDelay = words.length * wordDelay + 200;

  const wordSpans = words.map((w, i) =>
    `<span id="qw-${i}" style="display:inline-block;opacity:0;transform:translateY(6px);transition:opacity 300ms var(--ease),transform 300ms var(--ease);white-space:pre;">${i < words.length - 1 ? w + ' ' : w}</span>`
  ).join('');

  const body = `
    <div style="display:flex;flex-direction:column;align-items:center;gap:clamp(16px,2.5vh,32px);width:100%;">
      <div style="font-size:clamp(20px,3.5vw,56px);font-weight:600;font-style:italic;line-height:1.35;text-align:center;">${wordSpans}</div>
      <div style="width:100%;height:1px;background:var(--accent-sub);overflow:hidden;">
        <div id="uline" style="height:100%;width:0%;background:var(--accent);transition:width 600ms var(--ease);"></div>
      </div>
    </div>`;

  const script = `
    (function() {
      ${words.map((_, i) => `
      setTimeout(function() {
        var el = document.getElementById('qw-${i}');
        el.style.opacity   = '1';
        el.style.transform = 'translateY(0)';
      }, ${200 + i * wordDelay});`).join('')}
      setTimeout(function() {
        document.getElementById('uline').style.width = '100%';
      }, ${underlineDelay});
    })();`;

  return animationShell('Quote Highlight', body, script);
}

function buildAnimationHtml(anim) {
  switch (anim.component) {
    case 'data-counter':    return buildDataCounter(anim);
    case 'bar-chart':       return buildBarChart(anim);
    case 'list-builder':    return buildListBuilder(anim);
    case 'timeline':        return buildTimeline(anim);
    case 'word-emphasis':   return buildWordEmphasis(anim);
    case 'quote-highlight': return buildQuoteHighlight(anim);
    default:                return buildQuoteHighlight(anim);
  }
}

// ── Entry point ───────────────────────────────────────────────────────────────

function generate(cues, outputDir, animationsEnabled, style) {
  const baseName = path.basename(cues.source, path.extname(cues.source));
  const generated = [];

  // One HTML per orientation — hardcoded px values, no media queries
  for (const orientation of ['landscape', 'portrait']) {
    const html = buildCaptionHtml(cues, style, orientation);
    const captionPath = path.join(outputDir, `${baseName}_captions_${orientation}.html`);
    fs.writeFileSync(captionPath, html);
    generated.push(captionPath);
  }

  // Animation HTMLs — skipped when animations are frozen
  if (animationsEnabled) {
    for (const anim of cues.animations) {
      const startStr = anim.start.toFixed(1).replace('.', '_');
      const endStr   = anim.end.toFixed(1).replace('.', '_');
      const filename = `${baseName}_${anim.component}_${startStr}-${endStr}.html`;
      const animPath = path.join(outputDir, 'animations', filename);
      fs.writeFileSync(animPath, buildAnimationHtml(anim));
      generated.push(animPath);
    }
  }

  return generated;
}

module.exports = { generate, buildPreviewHtml };
