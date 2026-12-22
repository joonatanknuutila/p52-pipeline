#!/usr/bin/env node
'use strict';

const path = require('path');
const fs = require('fs');
const readline = require('readline');
const { execSync } = require('child_process');

const argv = require('minimist')(process.argv.slice(2), {
  boolean: ['preview', 'auto', 'horizontal', 'vertical', 'html-only', 'from-cues'],
  string:  ['style', 'orientation'],
  default: { preview: false, auto: false, horizontal: false, vertical: false, 'html-only': false, 'from-cues': false, style: '', orientation: '' }
});

// --orientation portrait|landscape as alias for --vertical|--horizontal
if (argv.orientation === 'portrait')  argv.vertical   = true;
if (argv.orientation === 'landscape') argv.horizontal = true;

const { transcribe }   = require('./transcribe');
const { analyze }      = require('./analyze');
const { enhance } = require('./llm_enhance');
const { generate, buildPreviewHtml } = require('./generate');
const { render }       = require('./render');
const { resolveStyle } = require('./styles');

const inputFile = argv._[0];

if (!inputFile) {
  console.error('Usage: node caption.js <input> [--preview] [--auto] [--horizontal] [--vertical] [--html-only] [--from-cues] [--style <name>]');
  console.error('  --horizontal      render 1920x1080 only');
  console.error('  --vertical        render 1080x1920 only');
  console.error('  --html-only       generate HTML and open in browser, skip MP4 render');
  console.error('  --from-cues       skip transcribe/analyze/enhance, reload from saved cues JSON');
  console.error('  --style <name>    minimal | bold | editorial  (default: auto from tone)');
  process.exit(1);
}

// Resolve which formats to render
async function resolveFormats() {
  if (argv.horizontal || argv.vertical) {
    const f = [];
    if (argv.horizontal) f.push('horizontal');
    if (argv.vertical)   f.push('vertical');
    return f;
  }
  return new Promise(resolve => {
    const rl = readline.createInterface({ input: process.stdin, output: process.stdout });
    rl.question('Render orientation? [v]ertical / [h]orizontal / [b]oth (default: v): ', ans => {
      rl.close();
      const a = ans.trim().toLowerCase();
      if (a === 'h')                    resolve(['horizontal']);
      else if (a === 'b' || a === 'both') resolve(['horizontal', 'vertical']);
      else                              resolve(['vertical']);
    });
  });
}

// Set to true when animation components are ready for production
const ANIMATIONS_ENABLED = false; // TODO: re-enable when animation components are polished

const absInput  = path.resolve(inputFile);
const baseName  = path.basename(absInput, path.extname(absInput));
const outputDir = path.resolve(__dirname, 'output', baseName);
const cuesPath  = path.join(outputDir, `${baseName}_cues.json`);

async function waitForEnter() {
  return new Promise(resolve => {
    const rl = readline.createInterface({ input: process.stdin, output: process.stdout });
    rl.question('Review cues and press Enter to render or Ctrl+C to cancel\n', () => {
      rl.close();
      resolve();
    });
  });
}

(async () => {
  let cues;

  if (argv['from-cues']) {
    // Fast path: skip transcribe/analyze/enhance — reload saved cues for style iteration
    if (!fs.existsSync(cuesPath)) {
      console.error(`No saved cues at ${cuesPath} — run without --from-cues first`);
      process.exit(1);
    }
    cues = JSON.parse(fs.readFileSync(cuesPath, 'utf8'));
    console.log(`Loaded ${cues.captions.length} captions from saved cues`);
  } else {
    // 1. Transcribe
    console.log('Transcribing…');
    const words = transcribe(absInput);
    console.log(`  ${words.length} words detected`);

    // 2. Analyze
    console.log('Analyzing…');
    cues = analyze(words, path.basename(absInput));
    console.log(`  Tone: ${cues.tone} | Captions: ${cues.captions.length}`);

    // 3. LLM enhancement — regroup, emphasis, line breaks
    console.log('Enhancing captions…');
    cues.captions = await enhance(cues.captions);

    // 4. Save cues JSON
    fs.mkdirSync(path.join(outputDir, 'captions'),   { recursive: true });
    fs.mkdirSync(path.join(outputDir, 'animations'), { recursive: true });
    fs.writeFileSync(cuesPath, JSON.stringify(cues, null, 2));
    console.log(`  Saved: ${cuesPath}`);
  }

  const style = resolveStyle(argv.style, cues.tone);
  console.log(`  Style: ${style.name}`);

  if (argv.preview) {
    console.log('\n── Cue JSON ──────────────────────────────────────────────────');
    console.log(JSON.stringify(cues, null, 2));
    process.exit(0);
  }

  // 5. Approval gate (skipped in html-only mode)
  if (!argv.auto && !argv['html-only']) {
    await waitForEnter();
  }

  // 6. Generate HTML
  console.log('Generating HTML…');
  const htmlFiles = generate(cues, outputDir, ANIMATIONS_ENABLED, style);
  console.log(`  ${htmlFiles.length} file(s) generated`);

  // 7. HTML-only mode: write a preview HTML and open in browser, then exit
  if (argv['html-only']) {
    const previewPath = path.join(outputDir, `${baseName}_preview.html`);
    fs.writeFileSync(previewPath, buildPreviewHtml(cues, style));
    console.log(`  Opening preview: ${previewPath}`);
    execSync(`open -a "Google Chrome" "${previewPath}"`);
    process.exit(0);
  }

  // 8. Render
  const formats = await resolveFormats();
  console.log(`Rendering… (${formats.join(' + ')})`);
  const mp4Files = render(htmlFiles, cues, outputDir, formats);

  console.log('\n── Output files ──────────────────────────────────────────────');
  console.log(`  ${cuesPath}`);
  for (const f of htmlFiles) console.log(`  ${f}`);
  for (const f of mp4Files)  console.log(`  ${f}`);
})().catch(err => { console.error(err); process.exit(1); });
