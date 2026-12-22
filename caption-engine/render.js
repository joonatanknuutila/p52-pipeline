'use strict';

const { execSync } = require('child_process');
const path = require('path');

const HTML2MP4 = path.resolve(__dirname, '../html2mp4/html2mp4.js');

const CONFIGS = {
  horizontal: { suffix: '1920x1080', width: 1920, height: 1080 },
  vertical:   { suffix: '1080x1920', width: 1080, height: 1920 }
};

function renderFile(htmlFile, duration, outputBase, formats) {
  const outputs = [];
  for (const fmt of formats) {
    const cfg = CONFIGS[fmt];
    const outputPath = `${outputBase}_${cfg.suffix}.mp4`;
    execSync(
      `node "${HTML2MP4}" "${htmlFile}" --width ${cfg.width} --height ${cfg.height} --duration ${duration} --fps 30 --output "${outputPath}"`,
      { stdio: 'inherit' }
    );
    outputs.push(outputPath);
  }
  return outputs;
}

function render(htmlFiles, cues, outputDir, formats) {
  formats = formats || ['horizontal', 'vertical'];
  const allOutputs = [];

  for (const htmlFile of htmlFiles) {
    const htmlBase = path.basename(htmlFile, '.html');

    const isAnimation = htmlFile.includes(path.sep + 'animations' + path.sep);
    const mp4Dir      = isAnimation
      ? path.join(outputDir, 'animations')
      : path.join(outputDir, 'captions');
    const outputBase  = path.join(mp4Dir, htmlBase);

    let duration = cues.duration;
    if (isAnimation) {
      const m = htmlFile.match(/_(\d+)_(\d+)-(\d+)_(\d+)\.html$/);
      if (m) {
        const start = parseFloat(`${m[1]}.${m[2]}`);
        const end   = parseFloat(`${m[3]}.${m[4]}`);
        duration    = parseFloat((end - start).toFixed(3));
      }
    }

    // Caption HTMLs are orientation-specific — render each at its exact resolution
    if (htmlFile.includes('_captions_landscape.html') && formats.includes('horizontal')) {
      const out = `${outputBase}_1920x1080.mp4`;
      const cfg = CONFIGS.horizontal;
      execSync(`node "${HTML2MP4}" "${htmlFile}" --width ${cfg.width} --height ${cfg.height} --duration ${duration} --fps 30 --output "${out}"`, { stdio: 'inherit' });
      allOutputs.push(out);
    } else if (htmlFile.includes('_captions_portrait.html') && formats.includes('vertical')) {
      const out = `${outputBase}_1080x1920.mp4`;
      const cfg = CONFIGS.vertical;
      execSync(`node "${HTML2MP4}" "${htmlFile}" --width ${cfg.width} --height ${cfg.height} --duration ${duration} --fps 30 --output "${out}"`, { stdio: 'inherit' });
      allOutputs.push(out);
    } else if (isAnimation) {
      allOutputs.push(...renderFile(htmlFile, duration, outputBase, formats));
    }
  }

  return allOutputs;
}

module.exports = { render };
