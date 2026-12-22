'use strict';

const Anthropic = require('@anthropic-ai/sdk');
const fs   = require('fs');
const path = require('path');

function loadApiKey() {
  if (process.env.ANTHROPIC_API_KEY) return process.env.ANTHROPIC_API_KEY;
  try {
    const envFile = fs.readFileSync(path.join(__dirname, '.env'), 'utf8');
    const m = envFile.match(/^ANTHROPIC_API_KEY=(.+)$/m);
    if (m) return m[1].trim().replace(/^["']|["']$/g, '');
  } catch (_) {}
  return null;
}

// Uses Claude to find semantically natural line-break positions for each caption.
// Falls back gracefully if no API key is available.
async function refineBreaks(captions) {
  const apiKey = loadApiKey();
  if (!apiKey) {
    console.log('  (LLM line breaks skipped — set ANTHROPIC_API_KEY to enable)');
    return captions;
  }

  const toRefine = captions.filter(c => c.words.length > 4);
  if (toRefine.length === 0) return captions;

  const client = new Anthropic({ apiKey });
  const lines  = toRefine.map((c, i) => `${i}: ${c.words.join(' ')}`).join('\n');

  let breaks;
  try {
    const msg = await client.messages.create({
      model:      'claude-haiku-4-5-20251001',
      max_tokens: 256,
      messages: [{
        role:    'user',
        content: `For each caption below, give the best word index (1..N-1) at which to break the line for a 2-line display. Break at natural phrase or clause boundaries — where a speaker would naturally pause. If no break is needed, return null. Reply with ONLY a JSON array of integers or nulls, one per caption. Example: [3, null, 2]\n\n${lines}`
      }]
    });
    const text = msg.content[0].text.trim();
    breaks = JSON.parse(text.match(/\[[\s\S]*\]/)[0]);
  } catch (err) {
    console.warn('  (LLM break refinement failed:', err.message, '— using timing-based breaks)');
    return captions;
  }

  let j = 0;
  return captions.map(c => {
    if (c.words.length <= 4) return c;
    const b = breaks[j++];
    if (b != null && Number.isInteger(b) && b > 0 && b < c.words.length) {
      return { ...c, break_before: b };
    }
    return c;
  });
}

module.exports = { refineBreaks };
