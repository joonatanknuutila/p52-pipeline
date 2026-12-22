'use strict';

const nlp = require('compromise');

// ── Tone keyword sets ─────────────────────────────────────────────────────────

const TONE_KEYWORDS = {
  tech: [
    'revenue', 'growth', 'ai', 'data', 'percent', 'market', 'billion', 'million',
    'algorithm', 'model', 'compute', 'gpu', 'chip', 'neural', 'training', 'inference',
    'performance', 'benchmark', 'efficiency', 'latency', 'throughput'
  ],
  editorial: [
    'research', 'study', 'according', 'however', 'but', 'although', 'despite',
    'found', 'shows', 'suggests', 'evidence', 'report', 'analysis', 'because',
    'therefore', 'which means', 'in fact', 'actually'
  ],
  luxury: [
    'experience', 'feel', 'design', 'product', 'customer', 'brand', 'quality',
    'craft', 'vision', 'created', 'built', 'imagine', 'future', 'world', 'life'
  ]
};

// ── Animation trigger definitions ─────────────────────────────────────────────

const ANIMATION_TRIGGERS = [
  {
    component: 'data-counter',
    keywords: ['percent', '%', 'million', 'billion', 'thousand', 'x faster', 'x more'],
    extract(text) {
      const m = text.match(/(\d[\d,.]*)\s*(percent|%|million|billion|thousand|x faster|x more)/i);
      if (!m) return null;
      const raw = m[1].replace(/,/g, '');
      return { value: parseFloat(raw), unit: m[2].replace('%', 'percent') };
    }
  },
  {
    component: 'bar-chart',
    keywords: ['grew', 'increased', 'decreased', 'dropped', 'rose', 'vs', 'compared',
               'higher', 'lower', 'outperformed'],
    extract(text) {
      return { comparison: text.trim() };
    }
  },
  {
    component: 'list-builder',
    keywords: ['three', 'two', 'four', 'five', 'first', 'second', 'third',
               'reasons', 'steps', 'things', 'factors', 'ways'],
    extract(text) {
      const m = text.match(/\b(two|three|four|five|\d)\b/i);
      const count = m ? ({ two: 2, three: 3, four: 4, five: 5 }[m[1].toLowerCase()] || parseInt(m[1])) : 3;
      return { count };
    }
  },
  {
    component: 'word-emphasis',
    keywords: ['fastest', 'biggest', 'largest', 'first ever', 'never', 'always',
               'most', 'least', 'only', 'revolutionary', 'breakthrough'],
    extract(text) {
      const kw = ['fastest', 'biggest', 'largest', 'first ever', 'never', 'always',
                  'most', 'least', 'only', 'revolutionary', 'breakthrough'];
      for (const k of kw) {
        if (text.toLowerCase().includes(k)) return { phrase: k };
      }
      return { phrase: text.trim() };
    }
  },
  {
    component: 'timeline',
    keywords: ['since', 'years', 'from', 'to', 'history', 'began', 'started',
               'founded', 'ago', 'decade', 'century'],
    extract(text) {
      const years = text.match(/\b(1\d{3}|20\d{2})\b/g);
      return years ? { from: years[0], to: years[1] || null } : { range: text.trim() };
    }
  },
];

// ── Helpers ───────────────────────────────────────────────────────────────────

function sentenceText(words) {
  return words.map(w => w.word).join(' ');
}

const TONE_PRIORITY = ['editorial', 'tech', 'luxury'];

function scoreTone(sentences) {
  const scores = { tech: 0, editorial: 0, luxury: 0 };
  for (const sentence of sentences) {
    const text = sentenceText(sentence).toLowerCase();
    for (const [tone, keywords] of Object.entries(TONE_KEYWORDS)) {
      for (const kw of keywords) {
        if (text.includes(kw)) scores[tone]++;
      }
    }
  }
  const best = Object.entries(scores).sort((a, b) => {
    if (b[1] !== a[1]) return b[1] - a[1];
    return TONE_PRIORITY.indexOf(a[0]) - TONE_PRIORITY.indexOf(b[0]);
  })[0];
  return best[1] > 0 ? best[0] : 'editorial';
}

function detectAnimation(sentence, tone) {
  const text = sentenceText(sentence);
  const lower = text.toLowerCase();

  for (const trigger of ANIMATION_TRIGGERS) {
    if (trigger.keywords.some(kw => lower.includes(kw))) {
      const data = trigger.extract(text);
      if (data) return { component: trigger.component, data };
    }
  }

  return null;
}

function transitionType(pauseMs) {
  if (pauseMs < 300)       return 'hard_cut';
  if (pauseMs <= 800)      return 'fast_fade';
  return 'full_fade';
}

// ── Emphasis detection ────────────────────────────────────────────────────────

const ALL_TONE_KWS = new Set(Object.values(TONE_KEYWORDS).flat());

// Words that should never be emphasized regardless of position
const STOP_WORDS = new Set([
  'the', 'a', 'an', 'and', 'or', 'but', 'so', 'yet', 'for', 'nor',
  'in', 'on', 'at', 'to', 'of', 'by', 'with', 'from', 'into', 'onto',
  'that', 'this', 'these', 'those', 'it', 'its',
  'i', 'we', 'you', 'they', 'he', 'she', 'us', 'our', 'your', 'their',
  'is', 'are', 'was', 'were', 'be', 'been', 'being',
  'have', 'has', 'had', 'do', 'does', 'did',
  'will', 'would', 'could', 'should', 'may', 'might', 'can',
  'not', 'no', 'nor', 'than', 'then', 'there', 'here',
  'when', 'where', 'how', 'who', 'which', 'what',
  'all', 'any', 'both', 'each', 'more', 'most', 'other', 'some',
  'very', 'just', 'also', 'about', 'actually', 'fully',
  'get', 'got', 'let', 'make', 'made', 'go', 'going',
  'as', 'if', 'up', 'out', 'so', 'than', 'too', 'now',
  'help', 'turn', 'part', 'are', 'been', 'do', 'does'
]);

// Superlatives, intensifiers, and high-signal startup/pitch words
const EMPHASIS_KEYWORDS = new Set([
  // superlatives / intensifiers
  'best', 'only', 'never', 'every', 'always', 'first', 'last', 'free',
  'full', 'real', 'true', 'top', 'zero', 'exactly',
  // startup / pitch domain
  'funding', 'funded', 'equity', 'accelerator', 'cohort', 'startup',
  'venture', 'pitch', 'launch', 'scale', 'build', 'grow', 'idea',
  'company', 'founders', 'founder', 'summer', 'internship', 'internships',
  'weeks', 'accommodation', 'focus', 'coach', 'coaches', 'coached',
  'program', 'apply', 'join', 'team', 'teams',
]);

// Prosody: words spoken significantly slower than their length predicts are stressed
// ~65ms per character is average casual speech pace
const MS_PER_CHAR = 65;
const PROSODY_STRESS_RATIO = 1.6; // word takes 60% longer than expected → stressed

function isProsodicallyStressed(w) {
  const chars = w.word.replace(/[^a-zA-Z0-9]/g, '').length;
  if (chars < 3) return false; // too short to be meaningful
  const expectedMs = chars * MS_PER_CHAR;
  const actualMs = (w.end - w.start) * 1000;
  return actualMs / expectedMs >= PROSODY_STRESS_RATIO;
}

function getPosEmphSet(wordObjs) {
  const sentence = wordObjs.map(w => w.word).join(' ');
  const doc = nlp(sentence);
  const emphSet = new Set();
  // Nouns (including proper nouns) and adjectives are semantically heavy.
  // compromise may return multi-word phrases — split each into individual tokens.
  const tagged = doc.nouns().out('array').concat(doc.adjectives().out('array'));
  for (const phrase of tagged) {
    for (const token of phrase.split(/\s+/)) {
      const clean = token.replace(/[^a-zA-Z]/g, '').toLowerCase();
      if (clean) emphSet.add(clean);
    }
  }
  return emphSet;
}

function detectEmphasis(wordObjs) {
  const posEmph = getPosEmphSet(wordObjs);
  return wordObjs.map((w, i) => {
    const clean = w.word.replace(/[^a-zA-Z]/g, '').toLowerCase();
    if (STOP_WORDS.has(clean)) return false;          // never emphasize stop words
    if (/\d/.test(w.word)) return true;               // numbers always emphasized
    if (ALL_TONE_KWS.has(clean)) return true;         // tone keywords
    if (EMPHASIS_KEYWORDS.has(clean)) return true;    // domain / intensifier keywords
    if (isProsodicallyStressed(w)) return true;       // speaker stressed this word
    if (posEmph.has(clean)) return true;              // noun or adjective (POS tagging)
    // Last content word of a multi-word caption — the punchline
    if (i === wordObjs.length - 1 && wordObjs.length > 2) return true;
    // Proper nouns (capitalized mid-sentence)
    if (i > 0 && /^[A-Z]/.test(w.word)) return true;
    return false;
  });
}

// ── Caption normalization ─────────────────────────────────────────────────────

// Prefer splitting before these words — they start new phrases naturally
const SPLIT_WORDS = new Set([
  'in', 'on', 'at', 'to', 'and', 'but', 'so', 'that', 'with',
  'for', 'from', 'into', 'or', 'as', 'if', 'when', 'where', 'who', 'which'
]);

function bestSplitPoint(wordObjs) {
  const mid = Math.floor(wordObjs.length / 2);
  for (let offset = 0; offset <= 3; offset++) {
    const after = mid + offset;
    const before = mid - offset;
    if (after < wordObjs.length - 1 &&
        SPLIT_WORDS.has(wordObjs[after].word.replace(/[^a-zA-Z]/g, '').toLowerCase())) {
      return after;
    }
    if (before > 0 &&
        SPLIT_WORDS.has(wordObjs[before].word.replace(/[^a-zA-Z]/g, '').toLowerCase())) {
      return before;
    }
  }
  return mid; // fallback to midpoint
}

// Returns a break_before index for a caption, or null.
// Prefers the largest internal timing gap; falls back to linguistic split.
function findBreakBefore(wordStrings, wordObjs) {
  if (wordStrings.length <= 5) return null;

  // ── Timing-based: find the biggest internal pause ─────────────────────────
  if (wordObjs && wordObjs.length === wordStrings.length) {
    let maxGap = 0;
    let maxIdx = -1;
    for (let i = 1; i < wordObjs.length - 1; i++) {
      const gap = (wordObjs[i].start - wordObjs[i - 1].end) * 1000;
      // Only consider positions in the middle 50% of the caption
      const frac = i / wordObjs.length;
      if (gap > maxGap && frac >= 0.25 && frac <= 0.75) {
        maxGap = gap;
        maxIdx = i;
      }
    }
    if (maxIdx > 0 && maxGap > 40) return maxIdx;
  }

  // ── Linguistic fallback: split word near midpoint ──────────────────────────
  const mid = Math.floor(wordStrings.length / 2);
  for (let offset = 0; offset <= 3; offset++) {
    const after  = mid + offset;
    const before = mid - offset;
    if (after < wordStrings.length - 1 &&
        SPLIT_WORDS.has(wordStrings[after].replace(/[^a-zA-Z]/g, '').toLowerCase())) {
      return after;
    }
    if (before > 0 &&
        SPLIT_WORDS.has(wordStrings[before].replace(/[^a-zA-Z]/g, '').toLowerCase())) {
      return before;
    }
  }
  return mid;
}

// ── Speech rate → density config ──────────────────────────────────────────────

function calcSpeechRate(words) {
  if (words.length < 4) return 2.5;
  const duration = words[words.length - 1].end - words[0].start;
  if (duration <= 0) return 2.5;
  return words.length / duration; // words per second
}

function getDensityConfig(wordsPerSec) {
  if (wordsPerSec > 3.5) return { maxWords: 6, minWords: 2 };  // fast speaker: shorter groups
  if (wordsPerSec < 1.8) return { maxWords: 9, minWords: 4 };  // slow speaker: longer groups
  return { maxWords: 8, minWords: 3 };                          // normal pace
}

function normalizeCaptions(sentences, density) {
  const MAX_WORDS = density ? density.maxWords : 8;
  const MIN_WORDS = density ? density.minWords : 3;

  // Split pass — repeat until no group exceeds the ceiling
  let current = sentences;
  let changed = true;
  while (changed) {
    changed = false;
    const next = [];
    for (const s of current) {
      if (s.words.length <= MAX_WORDS) {
        next.push(s);
        continue;
      }
      const at = bestSplitPoint(s.words);
      next.push({ words: s.words.slice(0, at), pauseAfterMs: 0 });
      next.push({ words: s.words.slice(at),    pauseAfterMs: s.pauseAfterMs });
      changed = true;
    }
    current = next;
  }

  // Merge pass — absorb groups below the floor into the following group.
  // Never merge across a sentence boundary (.!?) — new sentence = new block.
  const merged = [];
  let i = 0;
  while (i < current.length) {
    const lastWord = current[i].words[current[i].words.length - 1].word;
    const endsSentence = SENTENCE_END.test(lastWord);
    if (current[i].words.length < MIN_WORDS && i + 1 < current.length && !endsSentence) {
      merged.push({
        words:        [...current[i].words, ...current[i + 1].words],
        pauseAfterMs:  current[i + 1].pauseAfterMs
      });
      i += 2;
    } else {
      merged.push(current[i]);
      i++;
    }
  }
  return merged;
}

// ── Step 1: sentence grouping ─────────────────────────────────────────────────

const PHRASE_END    = /[.!?,;:]$/;
const SENTENCE_END  = /[.!?]$/;   // strong boundary — always starts a new block

function groupSentences(words) {
  if (!words.length) return [];

  const sentences = [];
  let current = [words[0]];

  for (let i = 1; i < words.length; i++) {
    const pauseMs      = (words[i].start - words[i - 1].end) * 1000;
    const enoughWords  = current.length >= 3;
    const endsPhrase   = PHRASE_END.test(words[i - 1].word);
    const endsSentence = SENTENCE_END.test(words[i - 1].word);

    // Always break at sentence boundaries (.!?) — new sentence = new block.
    // Also break on long pauses when there are enough words or a phrase marker.
    if (endsSentence || (pauseMs >= 300 && (enoughWords || endsPhrase))) {
      sentences.push({ words: current, pauseAfterMs: pauseMs });
      current = [words[i]];
    } else {
      current.push(words[i]);
    }
  }
  sentences.push({ words: current, pauseAfterMs: 0 });

  return sentences;
}

// ── Main analyze function ─────────────────────────────────────────────────────

function analyze(words, sourcePath) {
  // Validate timestamps: drop words with zero-length or overlapping spans
  let prevEnd = -Infinity;
  words = words.filter(w => {
    if (w.start >= w.end) {
      console.warn(`[analyze] skipping "${w.word}": start(${w.start}) >= end(${w.end})`);
      return false;
    }
    if (w.start < prevEnd) {
      console.warn(`[analyze] skipping "${w.word}": overlaps previous word (start ${w.start} < ${prevEnd})`);
      return false;
    }
    prevEnd = w.end;
    return true;
  });

  const speechRate = calcSpeechRate(words);
  const density    = getDensityConfig(speechRate);
  const sentences  = normalizeCaptions(groupSentences(words), density);
  const tone = scoreTone(sentences.map(s => s.words));
  const fonts = { primary: 'Inter', mono: 'Inter' };

  const duration = words.length ? words[words.length - 1].end : 0;

  const captions = sentences.map((s) => {
    const pauseMs = s.pauseAfterMs;
    const wordStrings = s.words.map(w => w.word.replace(/[^a-zA-Z0-9'\-]/g, '').trim()).filter(Boolean);
    // Capture the sentence boundary from the RAW last word before punctuation is
    // stripped above. Downstream (llm_enhance) has no other reliable signal.
    const lastRaw = s.words[s.words.length - 1].word;
    return {
      words:          wordStrings,
      emphasized:     detectEmphasis(s.words),
      low_confidence: s.words.map(w => w.confidence != null && w.confidence < 0.6),
      break_before:   findBreakBefore(wordStrings, s.words),
      ends_sentence:  SENTENCE_END.test(lastRaw),
      start:          s.words[0].start,
      end:            s.words[s.words.length - 1].end,
      transition_out: transitionType(pauseMs),
      row_count:      Math.ceil(s.words.length / 6)
    };
  });

  if (captions.length > 0) {
    captions[captions.length - 1].transition_out = 'full_fade';
  }

  const animations = sentences.map(s => {
    const start = s.words[0].start;
    const end = s.words[s.words.length - 1].end;
    const sentDuration = end - start;
    const result = detectAnimation(s.words, tone);

    if (!result) return null;
    const { component, data } = result;

    const animDuration = component === 'word-emphasis'
      ? Math.min(1.5, sentDuration)
      : sentDuration;

    return {
      component,
      start,
      end,
      duration: parseFloat(animDuration.toFixed(3)),
      data,
      tone
    };
  }).filter(Boolean);

  return {
    source: sourcePath,
    duration: parseFloat(duration.toFixed(3)),
    tone,
    fonts,
    captions,
    animations
  };
}

module.exports = { analyze };
