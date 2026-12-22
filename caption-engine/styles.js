'use strict';

/**
 * Caption style presets.
 * Select via --style flag or auto-mapped from tone in analyze.js.
 *
 * To add a new style: duplicate an entry and change the values.
 * No other files need to be touched.
 */

const STYLES = {

  // ── Modern, minimal, elegant — default
  clean: {
    fontWeight:    600,
    fontSize:      { landscape: 58, portrait: 64 },
    letterSpacing: '0.5px',
    lineHeight:    1.22,
    color:         '#FFC300',
    textShadow:    '2px 2px 4px rgba(136,136,136,0.7)',
    textStroke:    '0px',
    wordGap:       0.28,
    rowGap:        0.20,
    animation:     'soft-rise',  // options: fade-up | scale-blur | slide-up | blur-clear | soft-rise
    animDuration:  520,
    stagger:       85,
    emphWeight:    900,
    emphStyle:     'normal',
    emphColor:     '#FFC300',    // emphasis is weight-only — no color break
  },

  // ── Classic clean, universal
  minimal: {
    fontWeight:    400,
    fontSize:      { landscape: 66, portrait: 72 },
    letterSpacing: '0px',
    lineHeight:    1.18,
    color:         '#ffffff',
    textShadow:    '0 1px 6px rgba(0,0,0,0.8)',
    textStroke:    '0px',
    wordGap:       0.25,
    rowGap:        0.18,
    animation:     'fade-up',
    animDuration:  480,
    stagger:       80,
    emphWeight:    600,
    emphStyle:     'normal',
    emphColor:     '#ffe87c',
  },

  // ── Heavy, social-native, high impact
  bold: {
    fontWeight:    900,
    fontSize:      { landscape: 76, portrait: 78 },
    letterSpacing: '-2px',
    lineHeight:    1.05,
    color:         '#ffffff',
    textShadow:    '2px 3px 0 rgba(0,0,0,0.8), 0 0 40px rgba(0,0,0,0.6)',
    textStroke:    '1px rgba(0,0,0,0.5)',
    wordGap:       0.14,
    rowGap:        0.11,
    animation:     'scale-blur',
    animDuration:  400,
    stagger:       60,
    emphWeight:    900,
    emphStyle:     'normal',
    emphColor:     '#ffe44d',
  },

  // ── High-energy, kinetic, viral-social
  kinetic: {
    fontWeight:    800,
    fontSize:      { landscape: 74, portrait: 82 },
    letterSpacing: '-2.5px',
    lineHeight:    1.08,
    color:         '#ffffff',
    textShadow:    '0 2px 12px rgba(0,0,0,0.95)',
    textStroke:    '1px rgba(0,0,0,0.4)',
    wordGap:       0.16,
    rowGap:        0.13,
    animation:     'slide-up',
    animDuration:  320,
    stagger:       55,
    emphWeight:    900,
    emphStyle:     'normal',
    emphColor:     '#ff5e3a',
  },

  // ── Refined, long-form, editorial
  editorial: {
    fontWeight:    400,
    fontSize:      { landscape: 58, portrait: 60 },
    letterSpacing: '0px',
    lineHeight:    1.25,
    color:         '#f0f0f0',
    textShadow:    '1px 2px 6px rgba(0,0,0,0.85)',
    textStroke:    '0px',
    wordGap:       0.31,
    rowGap:        0.21,
    animation:     'blur-clear',
    animDuration:  600,
    stagger:       100,
    emphWeight:    600,
    emphStyle:     'italic',
    emphColor:     '#f0f0f0',
  },

};

// Auto-map from analyze.js tone → style name
const TONE_TO_STYLE = {
  tech:      'bold',
  editorial: 'clean',
  luxury:    'editorial',
};

function resolveStyle(styleName, tone) {
  if (styleName && STYLES[styleName]) return { name: styleName, ...STYLES[styleName] };
  const auto = TONE_TO_STYLE[tone] || 'clean';
  return { name: auto, ...STYLES[auto] };
}

module.exports = { STYLES, resolveStyle };
