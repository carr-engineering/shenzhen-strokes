import { createHanziAnimator, createPackProvider, defaultStyle, outlinePath, strokeColor, type PackedCharacter } from '@carr-engineering/shenzhen-strokes-web';
import { libraries, type Library } from './libraries.js';
import { createPlayer } from './player.js';

const $ = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const STROKES = 'strokes/strokes.hzp';
const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;

// The first character fetches only its own part of the file; the panel below needs all of it.
const single = createPackProvider({ url: STROKES }), all = createPackProvider({ url: STROKES, partial: false, keep: 600 });

const hero = createPlayer($('hero'), single);
hero.show({ character: '永', mode: calm ? 'quiz' : 'play' });

// 笔画, a stroke more in every box
const copybook = $('copybook');
const boxes = Array.from({ length: 18 }, () => copybook.appendChild(document.createElement('canvas')));
const pages = Promise.all(['笔', '画'].map(c => single.load(c))).then(orders => {
  const steps = orders.flatMap(order => order ? order.strokes.map((_, i) => ({ order, i })) : []);
  const draw = () => steps.slice(0, boxes.length).forEach(({ order, i }, k) => {
    const canvas = boxes[k]!, size = canvas.clientWidth, ratio = devicePixelRatio || 1, context = canvas.getContext('2d')!;
    canvas.width = canvas.height = Math.round(size * ratio);
    const scale = size * 0.84 / 1024 * ratio;
    context.setTransform(scale, 0, 0, scale, size * 0.08 * ratio, size * 0.08 * ratio);
    for (const [j, stroke] of order.strokes.slice(0, i + 1).entries()) { context.fillStyle = j === i ? '#A9722B' : '#1F2D26'; context.fill(new Path2D(outlinePath(stroke))); }
  });
  let width = 0;
  new ResizeObserver(() => { if (copybook.clientWidth !== width) { width = copybook.clientWidth; draw(); } }).observe(copybook);
});
pages.catch(() => copybook.parentElement!.remove());

// ---- libraries

function tabs(host: HTMLElement, choose: (library: Library) => void) {
  const buttons = (Object.keys(libraries) as Library[]).map(key => {
    const button = Object.assign(document.createElement('button'), { type: 'button', textContent: libraries[key].name });
    button.role = 'tab'; button.dataset.library = key;
    button.addEventListener('click', () => select(key));
    return button;
  });
  host.append(...buttons);
  const select = (library: Library) => { for (const b of buttons) b.setAttribute('aria-selected', String(b.dataset.library === library)); choose(library); };
  return select;
}
const sample = createPlayer($('library-player'), single);
const showLibrary = tabs(document.querySelector('#libraries .tabs')!, key => {
  const { note, install, code } = libraries[key];
  $('library-note').textContent = note; $('install').textContent = install; $('code').textContent = code;
  sample.show({ library: key, character: '龍', mode: 'quiz' });
});
showLibrary('web');

// ---- every character

interface Entry { character: string; pinyin: string; jyutping: string; meaning: string; radical: string; simplified: string; traditional: string; plain: string }
const plain = (text: string) => text.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
let entries: Entry[] = [], shown: Entry[] = [];
const byCharacter = new Map<string, Entry>();
const grid = $('grid'), rows = $('rows'), found = $('found'), search = $<HTMLInputElement>('search');

function drawGlyph(canvas: HTMLCanvasElement, order: PackedCharacter, only?: ReadonlySet<number>) {
  const ratio = devicePixelRatio || 1, size = canvas.clientWidth || 56, context = canvas.getContext('2d')!;
  canvas.width = canvas.height = Math.round(size * ratio);
  const pad = size * 0.1, scale = (size - 2 * pad) / 1024;
  context.setTransform(ratio * scale, 0, 0, ratio * scale, ratio * pad, ratio * pad);
  order.strokes.forEach((stroke, i) => {
    context.fillStyle = only ? (only.has(i) ? strokeColor(defaultStyle, true, stroke) : defaultStyle.outline) : defaultStyle.stroke;
    context.fill(new Path2D(outlinePath(stroke)));
  });
}

const cells = new Map<number, HTMLButtonElement>();
let columns = 1, cell = 68, waiting: number[] = [], drawing = 0, on = -1;
let preview: { cell: HTMLButtonElement; stop(): void } | null = null;

function layout() {
  cell = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--cell'));
  columns = Math.max(1, Math.floor(rows.clientWidth / cell));
  cell = rows.clientWidth / columns;
  rows.style.setProperty('--cell', `${cell}px`);
  rows.style.height = `${Math.ceil(shown.length / columns) * cell}px`;
  for (const button of cells.values()) button.remove();
  cells.clear(); stopPreview(); fill();
}

function fill() {
  const first = Math.max(0, Math.floor(grid.scrollTop / cell) - 2) * columns;
  const last = Math.min(shown.length, (Math.ceil((grid.scrollTop + grid.clientHeight) / cell) + 2) * columns);
  for (const [i, button] of cells) if (i < first || i >= last) { if (preview?.cell === button) stopPreview(); button.remove(); cells.delete(i); }
  const fresh = document.createDocumentFragment();
  for (let i = first; i < last; i++) {
    if (cells.has(i)) continue;
    const entry = shown[i]!, button = document.createElement('button');
    button.type = 'button'; button.className = 'cell'; button.tabIndex = -1; button.dataset.index = String(i);
    button.style.left = `${(i % columns) * cell}px`; button.style.top = `${Math.floor(i / columns) * cell}px`;
    button.setAttribute('aria-label', [entry.character, entry.pinyin].join(' ').trim());
    button.append(document.createElement('canvas'));
    cells.set(i, button); fresh.append(button); waiting.push(i);
  }
  rows.append(fresh); mark();
  drawing ||= requestAnimationFrame(drawSome);
}

/** Draws for a few milliseconds a frame, so that scrolling stays smooth. */
async function drawSome() {
  const until = performance.now() + 9;
  while (waiting.length && performance.now() < until) {
    const i = waiting.shift()!, button = cells.get(i);
    if (!button || button.dataset.drawn) continue;
    const order = await all.load(shown[i]!.character);
    if (order && cells.get(i) === button) { drawGlyph(button.querySelector('canvas')!, order); button.dataset.drawn = '1'; }
  }
  drawing = waiting.length ? requestAnimationFrame(drawSome) : 0;
}

function startPreview(button: HTMLButtonElement) {
  if (preview?.cell === button) return;
  stopPreview();
  const still = button.querySelector('canvas')!, canvas = document.createElement('canvas'), holder = document.createElement('div');
  holder.className = 'play'; holder.append(canvas); button.append(holder);
  const animator = createHanziAnimator(canvas, { provider: all, padding: cell * 0.1, style: { showGrid: false, background: 'transparent' }, animation: { speedMultiplier: 1.4, loop: false } });
  preview = { cell: button, stop() { animator.dispose(); holder.remove(); still.style.visibility = ''; } };
  const mine = preview;
  void animator.setCharacter(shown[Number(button.dataset.index)]!.character).then(() => { if (preview === mine) { still.style.visibility = 'hidden'; animator.play(); } });
}
function stopPreview() { preview?.stop(); preview = null; }

const cellOf = (event: Event) => (event.target as Element).closest<HTMLButtonElement>('.cell');
rows.addEventListener('pointerover', event => { const button = cellOf(event); if (button && event.pointerType !== 'touch') startPreview(button); });
rows.addEventListener('pointerleave', stopPreview);
rows.addEventListener('click', event => { const button = cellOf(event); if (button) { on = Number(button.dataset.index); mark(); open(shown[on]!.character); } });
grid.addEventListener('scroll', () => fill(), { passive: true });

function mark() { for (const [i, button] of cells) button.classList.toggle('on', i === on && document.activeElement === grid); }
grid.addEventListener('focus', () => { if (on < 0) on = 0; mark(); });
grid.addEventListener('blur', mark);
grid.addEventListener('keydown', event => {
  const step = ({ ArrowRight: 1, ArrowLeft: -1, ArrowDown: columns, ArrowUp: -columns } as Record<string, number>)[event.key];
  if (event.key === 'Enter' && shown[on]) { event.preventDefault(); open(shown[on]!.character); return; }
  if (!step || !shown.length) return;
  event.preventDefault();
  on = Math.min(shown.length - 1, Math.max(0, on + step));
  const top = Math.floor(on / columns) * cell;
  if (top < grid.scrollTop) grid.scrollTop = top; else if (top + cell > grid.scrollTop + grid.clientHeight) grid.scrollTop = top + cell - grid.clientHeight;
  fill();
  const button = cells.get(on);
  if (button) startPreview(button);
});

function filter() {
  const text = search.value.trim();
  if (!text) shown = entries;
  else {
    const typed = [...text].map(c => byCharacter.get(c)).filter(e => e !== undefined);
    const query = plain(text), word = new RegExp(`\\b${query.replace(/[^\p{L}\p{N} ]/gu, '')}`, 'u');
    shown = typed.length ? [...new Set(typed)] : query.replace(/[^\p{L}\p{N}]/gu, '')
      ? [...entries.filter(e => e.plain.split(' ').some(p => p === query)), ...entries.filter(e => !e.plain.split(' ').some(p => p === query) && (e.plain.startsWith(query) || word.test(e.meaning.toLowerCase())))] : [];
  }
  found.textContent = shown.length ? `${shown.length.toLocaleString('en')} characters` : 'No character matches. Try a character, pinyin without tones, or an English word.';
  on = -1; waiting = []; grid.scrollTop = 0; layout();
}
search.addEventListener('input', filter);

let ready: Promise<void> | null = null;
const loadAll = () => ready ??= (async () => {
  found.textContent = 'Loading';
  const [table] = await Promise.all([fetch('unihan.tsv').then(r => { if (!r.ok) throw new Error(String(r.status)); return r.text(); }), all.load('永')]);
  entries = table.trimEnd().split('\n').map(line => {
    const [character = '', pinyin = '', jyutping = '', meaning = '', radical = '', simplified = '', traditional = ''] = line.split('\t');
    return { character, pinyin, jyutping, meaning, radical, simplified, traditional, plain: plain(pinyin) };
  });
  for (const entry of entries) byCharacter.set(entry.character, entry);
  filter();
  let width = rows.clientWidth;
  new ResizeObserver(() => { if (rows.clientWidth !== width) { width = rows.clientWidth; layout(); } }).observe(grid);
})().catch(error => { ready = null; found.textContent = 'The characters could not be loaded. Reload the page to try again.'; throw error; });
new IntersectionObserver((seen, observer) => { if (seen.some(s => s.isIntersecting)) { observer.disconnect(); void loadAll(); } }, { rootMargin: '600px' }).observe(grid);

// ---- one character

const dialog = $<HTMLDialogElement>('details'), viewer = createPlayer($('details-player'), all);
let current = '';
const showDetailLibrary = tabs(dialog.querySelector('.tabs')!, library => { if (current) viewer.show({ library, character: current }); });
dialog.querySelector('.close')!.addEventListener('click', () => dialog.close());
dialog.addEventListener('click', event => { if (event.target === dialog) dialog.close(); });
dialog.addEventListener('close', () => { viewer.clear(); current = ''; history.replaceState(null, '', location.pathname); });

const layouts: Record<string, string> = { '⿰': 'side by side', '⿱': 'one above the other', '⿲': 'three side by side', '⿳': 'three stacked', '⿴': 'one inside the other', '⿵': 'open below', '⿶': 'open above', '⿷': 'open on the right', '⿸': 'around the top left', '⿹': 'around the top right', '⿺': 'around the bottom left', '⿻': 'overlapping', '⿼': 'open on the left', '⿽': 'around the bottom right' };

function open(character: string) {
  current = character;
  history.replaceState(null, '', `#${encodeURIComponent(character)}`);
  if (!dialog.open) { dialog.showModal(); showDetailLibrary(viewer.library); } else viewer.show({ character });
  void describe(character).catch(() => { $('meaning').textContent = 'The details could not be loaded.'; });
}

async function describe(character: string) {
  await loadAll();
  const order = await all.load(character), entry = byCharacter.get(character);
  if (!order || !entry || current !== character) return;
  $('details-title').textContent = character;
  $('readings').replaceChildren(...[[entry.pinyin, 'Mandarin'], [entry.jyutping, 'Cantonese']].filter(([value]) => value).flatMap(([value, label]) => [document.createTextNode(`${value} `), Object.assign(document.createElement('span'), { textContent: label })]));
  $('meaning').textContent = entry.meaning || 'Unihan has no meaning for this character.';
  const [radical, rest] = entry.radical.split('.');
  // The Kangxi radicals block holds the 214 radicals in order.
  const sign = radical ? String.fromCodePoint(0x2F00 + parseInt(radical, 10) - 1).normalize('NFKC') : '';
  const facts: [string, string][] = [['Strokes', String(order.strokes.length)]];
  if (radical) facts.push(['Radical', `${sign} (number ${parseInt(radical, 10)})${Number(rest) > 0 ? `, plus ${rest} ${rest === '1' ? 'stroke' : 'strokes'}` : ''}`]);
  if (entry.simplified) facts.push(['Simplified', [...entry.simplified].join(' ')]);
  if (entry.traditional) facts.push(['Traditional', [...entry.traditional].join(' ')]);
  facts.push(['Unicode', `U+${character.codePointAt(0)!.toString(16).toUpperCase().padStart(4, '0')}`]);
  $('facts').replaceChildren(...facts.flatMap(([name, value]) => [Object.assign(document.createElement('dt'), { textContent: name }), Object.assign(document.createElement('dd'), { textContent: value })]));

  const parts = $('parts');
  if (order.children.length < 2) parts.textContent = 'This character is one shape; it has no smaller parts.';
  else {
    parts.replaceChildren(...order.children.map((child, k) => {
      const button = document.createElement('button'), known = byCharacter.get(child.label), text = document.createElement('span');
      button.type = 'button'; button.className = 'part'; button.disabled = !known || child.label === character;
      const name = document.createElement('b'), small = document.createElement('small');
      name.textContent = [[...child.label].length === 1 ? child.label : '', known?.pinyin].filter(Boolean).join('  ') || 'Part without a name';
      small.textContent = known?.meaning || (known ? 'Unihan has no meaning for this part.' : 'Only used inside other characters.');
      text.append(name, small);
      const canvas = document.createElement('canvas'); button.append(canvas, text);
      button.addEventListener('click', () => open(child.label));
      queueMicrotask(() => drawGlyph(canvas, order, new Set(order.childOfStroke.flatMap((c, i) => c === k ? [i] : []))));
      return button;
    }));
  }
  const smallest = $('smallest'), pieces = order.components ?? [];
  smallest.replaceChildren();
  if (order.children.length > 1) {
    const layoutName = order.operator && layouts[order.operator];
    if (layoutName) smallest.append(Object.assign(document.createElement('p'), { textContent: `Arrangement: ${layoutName}.` }));
    if (pieces.length > order.children.length) {
      smallest.append('Smallest parts: ');
      pieces.forEach((piece, k) => { const mark = document.createElement('i'); mark.textContent = piece; mark.style.color = strokeColor(defaultStyle, true, { isRadical: false, componentIndex: k }); smallest.append(mark); });
    }
  }
}

const fromAddress = () => { let text = ''; try { text = decodeURIComponent(location.hash.slice(1)); } catch { /* not ours */ } if ([...text].length === 1) open(text); };
addEventListener('hashchange', fromAddress);
fromAddress();
