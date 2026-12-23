import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {gunzipSync} from 'node:zlib';
import {StrokePack, StrokeSession, checkOrder, decodeBase64, toHanziWriter} from '../dist/index.js';

const fixture = name => readFile(new URL(`../../../strokes/fixtures/${name}`, import.meta.url));
const bytes = new Uint8Array(await readFile(new URL('../../../strokes/strokes.hzp', import.meta.url)));
const pack = new StrokePack(bytes);

test('draws the same characters as the reference reader', async () => {
  const expected = JSON.parse(gunzipSync(await fixture('strokepack-parity.json.gz')));
  assert.ok(Object.keys(expected).length > 50);
  let worst = 0;
  for (const [character, want] of Object.entries(expected)) {
    const got = pack.read(character);
    assert.equal(got.operator ?? '', want.op, character);
    assert.deepEqual(got.components, want.parts, character);
    assert.deepEqual(got.strokes.map(s => s.componentIndex), want.owner, character);
    assert.deepEqual(got.strokes.map(s => Number(s.isRadical)), want.radical, character);
    assert.deepEqual(got.childOfStroke, want.child, character);
    assert.deepEqual(got.children.map(c => [c.operator ?? '', c.label]), want.children, character);
    assert.deepEqual(row(pack.parts(character)), want.tree, character);
    got.strokes.forEach((stroke, i) => {
      for (const [a, b] of [[stroke.coordinates, want.strokes[i][0]], [stroke.median.flat(), want.strokes[i][1]]]) {
        assert.equal(a.length, b.length, `${character} ${i}`);
        a.forEach((v, k) => { worst = Math.max(worst, Math.abs(v - b[k])); });
      }
    });
  }
  assert.ok(worst < 0.02, `off by ${worst}`);
});

test('reads every character, and each can be animated and practised', () => {
  const all = pack.characters();
  assert.equal(all.length, pack.characterCount);
  assert.equal(new Set(all).size, all.length);
  for (const character of all) {
    const order = pack.read(character);
    checkOrder(order);
    assert.ok(order.supportsPractice, character);
    assert.ok(order.strokes.every(s => s.coordinates.every(v => v > -200 && v < 1224)), character);
  }
});

test('takes every character apart as the parts table does, and shares out its strokes', async () => {
  const table = new Map((await readFile(new URL('../../../strokes/tools/partgen/structure.tsv', import.meta.url), 'utf8')).split('\n').slice(1, -1).map(line => line.split('\t')));
  let most = 0, deepest = 0;
  for (const character of pack.characters()) {
    const root = pack.parts(character), all = [];
    const walk = (part, depth) => {
      all.push(part); deepest = Math.max(deepest, depth);
      const given = part.children.flatMap(child => child.strokes);
      if (given.length) assert.deepEqual(given.sort((a, b) => a - b), part.strokes, character);
      part.children.forEach(child => walk(child, depth + 1));
    };
    walk(root, 1); most = Math.max(most, all.length);
    assert.equal(root.children.length ? root.operator + root.children.map(p => p.label).join('') : '', table.get(character), character);
    assert.equal(root.strokes.length, pack.read(character).strokes.length, character);
  }
  assert.ok(most < 200 && deepest < 16, `${most} parts, ${deepest} levels`);
});

test('unknown and odd input gives null', () => {
  for (const text of ['Z', '', '永永', '\ud800', '😀']) { assert.equal(pack.read(text), null); assert.equal(pack.parts(text), null); }
});

test('refuses a file that was cut short or damaged', () => {
  for (const cut of [0, 10, 31, 1000, bytes.length - 1]) assert.throws(() => new StrokePack(bytes.slice(0, cut)));
  const damaged = bytes.slice(); damaged[500000] ^= 1;
  assert.throws(() => new StrokePack(damaged), /checksum/);
  assert.throws(() => new StrokePack(Uint8Array.from({length: 64}, () => 255)));
});

test('a hostile file with a valid checksum can only throw or give a bounded, checked result', () => {
  let seed = 7, refused = 0, drawn = 0;
  const random = n => { seed = (Math.imul(seed, 1103515245) + 12345) >>> 0; return Math.floor(seed / 2 ** 32 * n); };
  const head = 20314, began = performance.now();
  for (let round = 0; round < 150; round++) {
    const bad = bytes.slice();
    const where = [head, 70000, bytes.length - 4][round % 3];
    for (let k = 0; k <= random(6); k++) bad[4 + random(where - 4)] = random(256);
    seal(bad);
    let open;
    try { open = new StrokePack(bad); } catch (error) { assert.ok(error instanceof Error); refused++; continue; }
    for (const character of '永龘的我') try {
      const order = open.read(character); open.parts(character);
      if (order) { assert.ok(order.strokes.length <= 255); drawn++; }
    } catch (error) { assert.ok(error instanceof Error); refused++; }
  }
  assert.ok(refused > 50 && drawn > 50, `${refused} refused, ${drawn} drawn`);
  assert.ok(performance.now() - began < 30000);
});

test('base64 round trip and bad text', () => {
  for (const n of [0, 1, 2, 3, 100]) assert.deepEqual(Buffer.from(decodeBase64(Buffer.from(bytes.slice(0, n)).toString('base64'))), Buffer.from(bytes.slice(0, n)));
  for (const bad of ['abc', 'ab*=', 'é===', '=abc']) assert.throws(() => decodeBase64(bad));
});

test('Hanzi Writer data has its shape and orientation', () => {
  const order = pack.read('河'), data = toHanziWriter(order);
  assert.equal(data.strokes.length, 8); assert.equal(data.medians.length, 8);
  assert.deepEqual(data.radStrokes, [0, 1, 2]);
  assert.match(data.strokes[0], /^M[-\d. ]+(C[-\d. ]+)+Z$/);
  assert.ok(Math.abs(data.medians[0][0][1] - (900 - order.strokes[0].median[0][1])) < 0.01);
  assert.equal(new StrokeSession(order).startQuiz(), true);
});

const row = part => [part.label, part.operator, part.strokes, part.children.map(row)];
function seal(d) {
  let crc = -1;
  for (let i = 0; i < d.length - 4; i++) { crc ^= d[i]; for (let k = 0; k < 8; k++) crc = crc & 1 ? (crc >>> 1) ^ 0xedb88320 : crc >>> 1; }
  new DataView(d.buffer).setUint32(d.length - 4, ~crc >>> 0);
}
