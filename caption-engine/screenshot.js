'use strict';

// Takes a screenshot of an HTML file at a given timestamp (ms) and saves to outPath.
// Usage: node screenshot.js <html-file> <timestamp-ms> <out.png>

const puppeteer = require('../html2mp4/node_modules/puppeteer');
const path = require('path');

const [,, htmlFile, tsArg, outFile] = process.argv;
const tsMs = parseInt(tsArg, 10) || 3000;

(async () => {
  const browser = await puppeteer.launch({
    args: ['--no-sandbox', '--disable-setuid-sandbox',
           '--window-size=1080,1920', '--disable-web-security']
  });
  const page = await browser.newPage();
  await page.setViewport({ width: 1080, height: 1920 });

  // Block external font requests so the page doesn't hang
  await page.setRequestInterception(true);
  page.on('request', req => {
    if (req.url().startsWith('https://fonts.googleapis.com') ||
        req.url().startsWith('https://fonts.gstatic.com')) {
      req.abort();
    } else {
      req.continue();
    }
  });

  await page.goto('file://' + path.resolve(htmlFile), { waitUntil: 'domcontentloaded' });

  // Advance page time to tsMs so the caption setTimeouts have fired
  await page.evaluate(ms => new Promise(r => setTimeout(r, ms)), tsMs);

  await page.screenshot({ path: outFile, type: 'png' });
  await browser.close();
  console.log('Screenshot saved:', outFile);
})().catch(e => { console.error(e); process.exit(1); });
