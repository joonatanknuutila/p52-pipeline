'use strict';

const Anthropic = require('@anthropic-ai/sdk');
const fs   = require('fs');
const path = require('path');

const MAX_CAPTIONS     = 200;
const MAX_MERGE_GAP_MS = 800; // never merge across a pause longer than this
const MAX_WORDS        = 10;  // hard cap — 2 lines × ~5 words avg

function loadApiKey() {
  if (process.env.ANTHROPIC_API_KEY) return process.env.ANTHROPIC_API_KEY;
  const candidates = [
    path.join(__dirname, '../.env'),
    path.join(__dirname, '.env'),
  ];
  for (const f of candidates) {
    try {
      const text = fs.readFileSync(f, 'utf8');
      const m = text.match(/^ANTHROPIC_API_KEY=(.+)$/m);
      if (m) return m[1].trim().replace(/^["']|["']$/g, '');
    } catch (_) {}
  }
  return null;
}

// ── Pre-processing: fix fragments before LLM ─────────────────────────────────
// Whisper/analyze.js sometimes produces fragments that span sentence boundaries.
// The LLM can only merge — it can't split. So we pre-split here.

// Only trigger on common function words that actually start new sentences.
// We deliberately exclude proper nouns (Claude, Telegram, Project 52, etc.)
// which appear capitalized mid-sentence.
const SENTENCE_STARTERS = new Set([
  'The', 'In', 'Now', 'So', 'And', 'But', 'If', 'When', 'Where',
  'What', 'How', 'Why', 'This', 'That', 'These', 'Those', 'It',
  'He', 'She', 'We', 'They', 'Down', 'Up', 'Here', 'There', 'See',
]);

function isSentenceStartWord(word) {
  return SENTENCE_STARTERS.has(word);
}

function sliceCaption(cap, from, to, newEnd, newStart) {
  const w  = cap.words.slice(from, to);
  const fr = from / cap.words.length;
  const start = newStart !== null ? newStart : cap.start + (cap.end - cap.start) * (from / cap.words.length);
  const end   = newEnd   !== null ? newEnd   : cap.start + (cap.end - cap.start) * (to   / cap.words.length);
  return {
    ...cap,
    words:          w,
    emphasized:     (cap.emphasized     || []).slice(from, to),
    low_confidence: (cap.low_confidence || []).slice(from, to),
    // Only the tail slice inherits the parent's sentence-ending punctuation.
    ends_sentence:  (to === cap.words.length) ? cap.ends_sentence : false,
    start,
    end,
  };
}

// Split any fragment that contains an internal sentence boundary,
// or ends with a trailing conjunction (which should belong to the next fragment).
function preprocessFragments(captions) {
  const TRAILING_CONJ = new Set(['and', 'but', 'so', 'or']);
  const result = [];

  for (const cap of captions) {
    // 1. Internal sentence boundary: find first capitalized non-"I" word after position 0
    let splitAt = -1;
    for (let i = 1; i < cap.words.length; i++) {
      if (isSentenceStartWord(cap.words[i])) { splitAt = i; break; }
    }
    if (splitAt > 0) {
      const midTime = cap.start + (cap.end - cap.start) * (splitAt / cap.words.length);
      const left  = sliceCaption(cap, 0, splitAt, midTime, null);
      const right = sliceCaption(cap, splitAt, cap.words.length, null, midTime);
      left.ends_sentence = true; // the split point IS a sentence boundary
      result.push(...preprocessFragments([left]), ...preprocessFragments([right]));
      continue;
    }

    // 2. Trailing conjunction: split it off so the LLM merges it forward
    const last = (cap.words[cap.words.length - 1] || '').toLowerCase();
    if (cap.words.length > 1 && TRAILING_CONJ.has(last)) {
      const at      = cap.words.length - 1;
      const midTime = cap.start + (cap.end - cap.start) * (at / cap.words.length);
      result.push(sliceCaption(cap, 0, at, midTime, null));
      result.push(sliceCaption(cap, at, cap.words.length, null, midTime));
      continue;
    }

    result.push(cap);
  }
  return result;
}

// ── Deterministic line-break positioning ─────────────────────────────────────
// Finds the best word index to start line 2 within a caption.
// Rules are based on English phrase integrity, not LLM guessing.
// Returns null for short captions (≤4 words).
function computeBreakBefore(words) {
  const n = words.length;
  if (n <= 4) return null;

  const w = words.map(s => s.toLowerCase().replace(/[^a-z']/g, ''));

  // Words that must NOT be the last word on line 1 (they introduce what follows)
  const CLING_LEFT = new Set([
    // Determiners / pronouns
    'a', 'an', 'the', 'my', 'your', 'his', 'her', 'its', 'our', 'their',
    'this', 'that', 'these', 'those', 'no', 'every', 'each', 'any', 'some',
    // Conjunctions (they belong with what follows)
    'and', 'but', 'so', 'or', 'nor',
    // Infinitive / negation
    'to', 'not',
    // Ordinal modifiers (precede nouns)
    'first', 'second', 'third', 'fourth', 'fifth', 'last', 'next',
    // Unambiguous pre-noun modifiers (only words that are almost always adjectives before a noun)
    'fully', 'highly', 'animated', 'agentic',
  ]);

  // Words that must NOT be the first word on line 2 (they belong with what precedes)
  const CLING_RIGHT = new Set([
    // Verb particles / adverbs
    'away', 'up', 'out', 'down', 'off', 'over', 'around', 'along',
    'through', 'back', 'together', 'apart', 'forward', 'ahead',
    // Contractions
    "'s", "'ve", "'re", "'ll", "'d", "'m", "n't",
  ]);

  // Preferred split-before words (prepositions and subordinating conjunctions)
  const PREFER_BEFORE = new Set([
    'and', 'but', 'so', 'because', 'which', 'that', 'where', 'if', 'when',
    'while', 'as', 'in', 'at', 'from', 'with', 'for', 'on', 'through',
    'into', 'onto', 'upon', 'by', 'about', 'against', 'between', 'among',
    'after', 'before', 'during', 'until', 'of', 'via',
  ]);

  const mid = Math.ceil(n / 2);

  // Minimum 2 words on each line; protect compound pairs
  function isLegal(pos) {
    if (pos < 2 || pos > n - 2) return false;  // prevent 1-word lines
    if (CLING_LEFT.has(w[pos - 1]))  return false;
    if (CLING_RIGHT.has(w[pos]))     return false;
    return true;
  }

  // Phase 1 — find a PREFERRED break (prep/conj) nearest to mid
  for (let offset = 0; offset < n; offset++) {
    for (const pos of [mid - offset, mid + offset].filter((p, i, a) => p > 0 && p < n && a.indexOf(p) === i)) {
      if (!isLegal(pos)) continue;
      if (PREFER_BEFORE.has(w[pos])) return pos;
    }
  }

  // Phase 2 — fall back to nearest legal position to mid
  for (let offset = 0; offset < n; offset++) {
    for (const pos of [mid - offset, mid + offset].filter((p, i, a) => p > 0 && p < n && a.indexOf(p) === i)) {
      if (isLegal(pos)) return pos;
    }
  }

  return mid; // last resort
}

// ── Safety net ────────────────────────────────────────────────────────────────
// Split any caption that still exceeds MAX_WORDS.
// Uses computeBreakBefore to find a linguistically aware split point.
function splitLongCaptions(captions) {
  const result = [];
  for (const cap of captions) {
    if (cap.words.length <= MAX_WORDS) {
      result.push(cap);
      continue;
    }
    const at       = computeBreakBefore(cap.words) ?? Math.ceil(cap.words.length / 2);
    const fraction = at / cap.words.length;
    const midTime  = cap.start + (cap.end - cap.start) * fraction;
    result.push({
      ...cap,
      words:          cap.words.slice(0, at),
      emphasized:     cap.emphasized     ? cap.emphasized.slice(0, at)     : cap.words.slice(0, at).map(() => false),
      low_confidence: cap.low_confidence ? cap.low_confidence.slice(0, at) : cap.words.slice(0, at).map(() => false),
      break_before:   null,
      end:            midTime,
      transition_out: 'hard_cut',
      row_count:      1,
    });
    result.push({
      ...cap,
      words:          cap.words.slice(at),
      emphasized:     cap.emphasized     ? cap.emphasized.slice(at)     : cap.words.slice(at).map(() => false),
      low_confidence: cap.low_confidence ? cap.low_confidence.slice(at) : cap.words.slice(at).map(() => false),
      break_before:   null,
      start:          midTime,
      row_count:      1,
    });
  }
  return result;
}

// ── LLM enhance ───────────────────────────────────────────────────────────────
// LLM does TWO things only:
//   1. Merge adjacent fragments into phrase-complete caption cards
//   2. Flag emphasized words
// Line breaks (break_before) are computed deterministically after, NOT by the LLM.
async function enhance(captions) {
  const apiKey = loadApiKey();
  if (!apiKey) {
    console.log('  (LLM enhance skipped — set ANTHROPIC_API_KEY to enable)');
    return applyBreaksAndSplit(splitLongCaptions(captions));
  }

  if (captions.length > MAX_CAPTIONS) {
    console.warn(`  (LLM enhance skipped — ${captions.length} captions exceeds safety limit of ${MAX_CAPTIONS})`);
    return applyBreaksAndSplit(splitLongCaptions(captions));
  }

  // Pre-split fragments at sentence boundaries and trailing conjunctions
  captions = preprocessFragments(captions);

  const transcript = captions.map(c => c.words.join(' ')).join(' ');

  // A fragment starts a new sentence iff the PREVIOUS fragment ended one.
  // ends_sentence is derived from real .!? punctuation in analyze.js — reliable,
  // unlike the capitalization whitelist which misses many sentence starts.
  const sentenceStart = captions.map((c, i) =>
    i > 0 && captions[i - 1].ends_sentence === true);

  const captionLines = captions.map((c, i) => {
    const duration   = (c.end - c.start).toFixed(1);
    // If the next fragment starts a new sentence, inflate the pause so
    // the LLM's MAX_MERGE_GAP_MS constraint prevents merging across it.
    const nextIsSentenceStart = i < captions.length - 1 && sentenceStart[i + 1];
    const rawPause = i < captions.length - 1
      ? Math.round((captions[i + 1].start - c.end) * 1000)
      : 0;
    const pauseAfter = nextIsSentenceStart ? 99999 : rawPause;
    const marker     = sentenceStart[i] ? ' ⚡SENTENCE_START' : '';
    return `${i}: "${c.words.join(' ')}" | ${duration}s | pause_after: ${pauseAfter}ms${marker}`;
  }).join('\n');

  const prompt = `You are a caption editor for short-form video. Your ONLY job is to:
1. Merge adjacent transcript fragments into natural, phrase-complete caption cards
2. Flag the most meaningful words for emphasis

Full transcript:
"${transcript}"

Transcript fragments with timing:
${captionLines}

━━━ TASK 1: MERGE INTO CAPTION CARDS ━━━

HARD RULES:
- NEVER merge across a pause_after > ${MAX_MERGE_GAP_MS}ms — hard speech boundary
- MAX ${MAX_WORDS} WORDS PER CARD. Count every word before merging. Stop if it would exceed ${MAX_WORDS}.
- Every index 0..${captions.length - 1} appears exactly once. Keep original order.
- NEVER merge across a sentence boundary. Fragments marked ⚡SENTENCE_START start a new sentence — they must begin a new card. Never merge a ⚡SENTENCE_START fragment with the preceding fragment.
- NEVER end a card with a conjunction (and, but, so, or, because, that) — merge that word into the next card instead.
- NEVER create a single-word card. A card must have at least 2 words.

PHRASE INTEGRITY — keep these word groups in the same card:
- Particle verbs: "blown away", "time codes", "stay up", "set up", "up to date"
- Prepositional phrases stay whole: "at 7 o'clock", "through Telegram", "as an input", "from scratch", "into a video"
- Article/adj + noun: "an audio file", "a drastic understatement", "animated HTML captions", "fully working MP4"

SPLIT CARDS AT:
1. Clause boundaries (before: and, but, so, because, which, that, where, if)
2. Before prepositional phrases (when subject+verb is already complete)
3. After commas
4. Between subject and predicate when both are 3+ words

EXAMPLES FROM THIS SCRIPT:

BAD — "blown away" split across cards:
  card: "that I was blown" | card: "away would be a drastic"
GOOD — phrase complete:
  card: "that I was blown away"  (5 words)
  card: "would be a drastic understatement"  (5 words)

BAD — sentence boundary crossed:
  card: "not yet that technical The first program"
GOOD — sentence boundary respected:
  card: "not yet that technical"
  card: "The first program I made"

BAD — "time codes" split:
  card: "then processes and time" | card: "codes it and after"
GOOD:
  card: "then processes and time codes it"  (6 words)
  card: "and after that"  (3 words)

BAD — article separated from noun:
  card: "that takes an" | card: "audio file as an input"
GOOD:
  card: "that takes an audio file"  (5 words)
  card: "as an input"  (3 words)

BAD — preposition stranded:
  card: "and every morning at" | card: "7 o'clock sends me"
GOOD:
  card: "and every morning"  (3 words)
  card: "at 7 o'clock"  (4 words)
  card: "sends me the summary"  (4 words)

BAD — over-merged (12 words):
  card: "stay up to date on what has happened during the last 24 hours"
GOOD — split at clause boundary:
  card: "stay up to date"  (4 words)
  card: "on what has happened"  (4 words)
  card: "during the last 24 hours"  (5 words)

━━━ TASK 2: EMPHASIS ━━━

Flag 1–2 most content-bearing words per card. One boolean per word.
Skip: the, a, an, is, are, was, were, I, it, in, on, at, to, of, and, but, so, that, this, have, had, be, been, will, would, could, just, very, also, not, my, we, do, did

━━━ OUTPUT ━━━

Use the set_captions tool. "groups" = arrays of fragment indices per card. "captions" = one entry per card with emphasized array only (no break positions — those are handled separately).`;

  let result;
  try {
    const client = new Anthropic({ apiKey });
    const tool = {
      name:        'set_captions',
      description: 'Output the regrouped caption data with emphasis flags.',
      input_schema: {
        type: 'object',
        required: ['groups', 'captions'],
        properties: {
          groups: {
            type: 'array',
            description: 'Each element is an array of input fragment indices that form one caption card.',
            items: { type: 'array', items: { type: 'integer' } },
          },
          captions: {
            type: 'array',
            description: 'One entry per card.',
            items: {
              type: 'object',
              required: ['emphasized'],
              properties: {
                emphasized: {
                  type: 'array',
                  items: { type: 'boolean' },
                  description: 'One boolean per word in the merged card. true = visually emphasize.',
                },
              },
            },
          },
        },
      },
    };

    const msg = await client.messages.create({
      model:       'claude-sonnet-4-6',
      max_tokens:  4096,
      temperature: 0,
      tools:       [tool],
      tool_choice: { type: 'tool', name: 'set_captions' },
      messages:    [{ role: 'user', content: prompt }],
    });

    const toolUse = msg.content.find(b => b.type === 'tool_use' && b.name === 'set_captions');
    if (!toolUse) {
      console.warn('  (LLM enhance: no tool_use block in response)');
      return applyBreaksAndSplit(splitLongCaptions(captions));
    }
    result = toolUse.input;
  } catch (err) {
    console.warn('  (LLM enhance failed:', err.message, '— using original captions)');
    return applyBreaksAndSplit(splitLongCaptions(captions));
  }

  // ── Validate ──────────────────────────────────────────────────────────────
  if (!Array.isArray(result.groups) || !Array.isArray(result.captions)) {
    console.warn('  (LLM enhance: unexpected shape — using original captions)');
    return applyBreaksAndSplit(splitLongCaptions(captions));
  }
  if (result.groups.length !== result.captions.length) {
    console.warn('  (LLM enhance: groups/captions length mismatch — using original captions)');
    return applyBreaksAndSplit(splitLongCaptions(captions));
  }

  const seen = new Set();
  for (const group of result.groups) {
    for (const idx of group) {
      if (!Number.isInteger(idx) || idx < 0 || idx >= captions.length || seen.has(idx)) {
        console.warn('  (LLM enhance: invalid group indices — using original captions)');
        return applyBreaksAndSplit(splitLongCaptions(captions));
      }
      seen.add(idx);
    }
  }
  if (seen.size !== captions.length) {
    console.warn('  (LLM enhance: missing indices — using original captions)');
    return applyBreaksAndSplit(splitLongCaptions(captions));
  }

  // ── Reconstruct ───────────────────────────────────────────────────────────
  // Hard guarantee: a card never spans a sentence boundary, regardless of how
  // the LLM grouped fragments. Each group is partitioned into sentence-bounded
  // chunks — split after any fragment whose ends_sentence is true (unless it is
  // the group's final fragment). The per-card emphasis array is sliced to match.
  const enhanced = [];
  result.groups.forEach((group, i) => {
    const meta       = result.captions[i];
    const groupWords = group.flatMap(idx => captions[idx].words).length;
    const metaEmph   = Array.isArray(meta.emphasized) && meta.emphasized.length === groupWords
      ? meta.emphasized
      : null;

    const chunks = [];
    let chunk = [];
    group.forEach((idx, gi) => {
      chunk.push(idx);
      const isLastInGroup = gi === group.length - 1;
      if (captions[idx].ends_sentence && !isLastInGroup) {
        chunks.push(chunk);
        chunk = [];
      }
    });
    if (chunk.length) chunks.push(chunk);

    let wordOffset = 0;
    for (const sub of chunks) {
      const caps    = sub.map(idx => captions[idx]);
      const words   = caps.flatMap(c => c.words);
      const lowConf = caps.flatMap(c => c.low_confidence || c.words.map(() => false));
      const emphasized = metaEmph
        ? metaEmph.slice(wordOffset, wordOffset + words.length)
        : words.map(() => false);
      wordOffset += words.length;

      enhanced.push({
        words,
        emphasized,
        low_confidence: lowConf,
        break_before:   null,   // computed below, after splitting
        ends_sentence:  caps[caps.length - 1].ends_sentence === true,
        start:          caps[0].start,
        end:            caps[caps.length - 1].end,
        transition_out: caps[caps.length - 1].transition_out,
        row_count:      Math.ceil(words.length / 6),
      });
    }
  });

  console.log(`  ${captions.length} → ${enhanced.length} captions after LLM enhancement`);

  // Safety net first, then apply deterministic line breaks
  return applyBreaksAndSplit(splitLongCaptions(enhanced));
}

// Apply computeBreakBefore to every caption after splitting is done.
function applyBreaksAndSplit(captions) {
  return captions.map(cap => ({
    ...cap,
    break_before: computeBreakBefore(cap.words),
  }));
}

module.exports = { enhance };
