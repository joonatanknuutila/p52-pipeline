'use strict';

const { execSync } = require('child_process');
const path = require('path');
const fs = require('fs');
const os = require('os');

const PYTHON_SCRIPT = `
import sys, json
import whisperx

audio_path = sys.argv[1]
device = 'cpu'
compute_type = 'int8'

# 1. Transcribe with Whisper large-v3 (force English to avoid Finnish misdetection)
model = whisperx.load_model('large-v3', device, compute_type=compute_type, language='en')
audio = whisperx.load_audio(audio_path)
result = model.transcribe(audio, language='en')

# 2. Forced alignment — wav2vec2 gives frame-accurate word timestamps
align_model, metadata = whisperx.load_align_model(language_code='en', device=device)
result = whisperx.align(result['segments'], align_model, metadata, audio, device)

words = []
for seg in result['segments']:
    for w in seg.get('words', []):
        words.append({
            'word': w['word'].strip(),
            'start': round(w.get('start', 0), 3),
            'end': round(w.get('end', 0), 3),
            'confidence': round(w.get('score', 0.95), 3),
        })

print(json.dumps(words))
`;

function transcribe(audioPath) {
  const absPath = path.resolve(audioPath);

  const tmpScript = path.join(os.tmpdir(), `whisperx_transcribe_${process.pid}.py`);
  fs.writeFileSync(tmpScript, PYTHON_SCRIPT);

  let raw;
  try {
    raw = execSync(
      `python3 "${tmpScript}" "${absPath}"`,
      { encoding: 'utf8', stdio: ['pipe', 'pipe', 'pipe'] }
    );
  } catch (err) {
    const msg = err.stderr || err.message || '';
    if (msg.includes('ModuleNotFoundError') || msg.includes('No module named')) {
      console.error('Error: whisperx is not installed.');
      console.error('Install it with: pip3 install whisperx --break-system-packages');
      process.exit(1);
    }
    console.error(err.stderr || err.message);
    throw err;
  } finally {
    try { fs.unlinkSync(tmpScript); } catch (_) {}
  }

  // WhisperX logs to stdout via PyAnnote — extract the JSON array line
  const jsonLine = raw.split('\n').find(l => l.trim().startsWith('['));
  if (!jsonLine) throw new Error('No JSON found in WhisperX output:\n' + raw);

  let words;
  try {
    words = JSON.parse(jsonLine.trim());
  } catch (e) {
    throw new Error('Failed to parse WhisperX output:\n' + raw);
  }

  return words;
}

module.exports = { transcribe };
