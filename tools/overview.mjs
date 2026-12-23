// Draws docs/overview.svg, the picture in the README: node tools/overview.mjs (after `npm run build` in js/)
import { readFileSync, writeFileSync } from 'node:fs';
import { defaultStyle, linePath, linePrefix, outlinePath, StrokePack, strokeColor } from '../js/core/dist/index.js';

const root = new URL('../', import.meta.url);
const pack = new StrokePack(new Uint8Array(readFileSync(new URL('tools/fixtures/strokes.hzp', root))));
const info = JSON.parse(readFileSync(new URL('tools/fixtures/strokes.json', root)));
const style = defaultStyle;
let id = 0;

/** `drawn` strokes are finished; the next one is half way if `half`. */
function glyph(character, x, y, size, drawn = Infinity, half = false) {
  const order = pack.read(character);
  const body = order.strokes.map((stroke, i) => {
    const d = outlinePath(stroke), color = strokeColor(style, true, stroke);
    if (i < drawn) return `<path d="${d}" fill="${color}"/>`;
    const ghost = `<path d="${d}" fill="#D9DDD5"/>`;
    if (!half || i !== drawn) return ghost;
    const clip = `c${id++}`, pen = linePath(linePrefix(stroke.median, 0.55, style.medianStartExtension));
    return `${ghost}<clipPath id="${clip}"><path d="${d}"/></clipPath><path d="${pen}" clip-path="url(#${clip})" fill="none" stroke="${color}" stroke-width="${style.revealWidth}" stroke-linecap="round" stroke-linejoin="round"/>`;
  }).join('');
  return `<g transform="translate(${x} ${y}) scale(${size / 1024})">${body}</g>`;
}

// A copybook: 永 a stroke more in every box, then characters coloured by their parts.
const line = '#BFD9C6', faint = '#E3EFE6', frame = '#2F6B4A';
const boxes = (x, y, size, count) => Array.from({ length: count }, (_, k) => {
  const left = x + k * size, middle = left + size / 2;
  return `<path d="M${middle} ${y}v${size}M${left} ${y + size / 2}h${size}" stroke="${faint}" stroke-width="2"/><rect x="${left}" y="${y}" width="${size}" height="${size}" fill="none" stroke="${line}" stroke-width="2"/>`;
}).join('') + `<rect x="${x}" y="${y}" width="${size * count}" height="${size}" fill="none" stroke="${frame}" stroke-width="4"/>`;
const steps = [1, 2, 3, 4, 5, 6].map((n, k) => glyph('永', 60 + k * 180 + 14, 40 + 14, 152, n - 1, n < 6));
const row = [...'龍森國飛鹽龘'].map((c, k) => glyph(c, 60 + k * 180 + 14, 260 + 14, 152));
const text = (x, y, size, weight, color, words) => `<text x="${x}" y="${y}" font-family="Figtree,system-ui,-apple-system,Segoe UI,Helvetica,Arial,sans-serif" font-size="${size}" font-weight="${weight}" fill="${color}">${words}</text>`;
writeFileSync(new URL('docs/overview.svg', root), `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 600" role="img" aria-label="The character 永 drawn stroke by stroke, and six characters coloured by their parts"><rect width="1200" height="600" fill="#FFFFFF"/>${boxes(60, 40, 180, 6)}${steps.join('')}${boxes(60, 260, 180, 6)}${row.join('')}${text(60, 510, 40, 900, '#1F2D26', `Stroke order for ${info.characters.toLocaleString('en')} hanzi`)}${text(60, 555, 26, 400, '#55645B', `One ${(info.bytes / 1e6).toFixed(1)} MB file. Web, React Native, Flutter and Kotlin.`)}</svg>\n`);
