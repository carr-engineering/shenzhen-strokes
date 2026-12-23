import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {gunzipSync} from 'node:zlib';
import {StrokeSession} from '../dist/index.js';
import {recognitionConfig, recognize} from '../dist/recognizer.js';

const rows = JSON.parse(gunzipSync(await readFile(new URL('../../../strokes/fixtures/session-parity.json.gz', import.meta.url))));
const points = flat => Array.from({length: flat.length / 2}, (_, i) => [flat[2 * i], flat[2 * i + 1]]);
const orderOf = row => ({character: row.character, components: null, supportsPractice: true, strokes: row.medians.map(m => ({commands: [], coordinates: [], median: points(m), isRadical: false, componentIndex: null}))});
const order = orderOf(rows.find(r => r.character === '永')), good = order.strokes.map(s => s.median);

test('judges strokes and times playback as the Kotlin library does', () => {
  let tries = 0;
  for (const row of rows) {
    const o = orderOf(row);
    for (const t of row.tries) { tries++; assert.equal(recognize(points(t.trace), o, t.stroke, t.outline, recognitionConfig({leniency: t.leniency})).status, t.status, `${row.character} ${t.stroke}`); }
    for (const [at, progress] of row.frames) {
      const s = new StrokeSession(o, {animation: {loop: false}}); s.play(); s.advance(at);
      const now = s.snapshot().progress; progress.forEach((p, i) => assert.ok(Math.abs(p - now[i]) < 0.005, `${row.character} at ${at}`));
    }
  }
  assert.ok(tries >= 1000);
});

test('a practice run: mistakes, hint, completion', () => {
  const s = new StrokeSession(order); assert.equal(s.submitStroke(good[0]).status, 'EmptyInput');
  assert.equal(s.startQuiz(), true);
  for (const wrong of [1, 2]) { const r = s.submitStroke([...good[0]].reverse()); assert.equal(r.accepted, false); assert.equal(r.totalMistakes, wrong); assert.equal(r.hintVisible, wrong === 2); }
  assert.equal(s.submitStroke([[1, 1]]).status, 'EmptyInput');
  good.forEach((m, i) => { const r = s.submitStroke(m); assert.equal(r.accepted, true); assert.equal(r.complete, i === good.length - 1); });
  assert.deepEqual(s.snapshot().mistakesPerStroke, [2, 0, 0, 0, 0]); assert.deepEqual(s.snapshot().progress, [1, 1, 1, 1, 1]);
  assert.equal(s.submitStroke(good[0]).status, 'EmptyInput'); s.reset(); assert.equal(s.snapshot().totalMistakes, 0);
});

test('playback pauses, resumes, loops and ends', () => {
  const s = new StrokeSession(order); s.play(); s.advance(400); s.pause(); s.advance(9999); assert.equal(s.snapshot().elapsedMillis, 400);
  s.play(); assert.equal(s.snapshot().elapsedMillis, 400); s.advance(1e6); assert.equal(s.snapshot().mode, 'Idle'); assert.deepEqual(s.snapshot().progress, [1, 1, 1, 1, 1]);
  s.stepBackward(); assert.deepEqual(s.snapshot().progress, [1, 1, 1, 1, 0]); s.reset(); s.stepBackward(); s.stepForward(); assert.deepEqual(s.snapshot().progress, [1, 0, 0, 0, 0]);
  const l = new StrokeSession(order, {animation: {loop: true, strokeDurationMillis: 100, delayBetweenStrokesMillis: 0}}); l.play(); l.advance(550); assert.deepEqual(l.snapshot().progress, [0.5, 0, 0, 0, 0]); assert.equal(l.snapshot().playing, true);
});

test('characters supplied by an application are checked', () => {
  const change = edit => { const o = structuredClone(order); edit(o); return () => new StrokeSession(o); };
  assert.doesNotThrow(change(() => {}));
  for (const edit of [
    o => { o.strokes = []; }, o => { o.character = ''; }, o => { o.strokes[0].commands = [0.5]; }, o => { o.strokes[0].commands = [1]; o.strokes[0].coordinates = [1, 2]; },
    o => { o.strokes[0].commands = [0]; o.strokes[0].coordinates = [NaN, 1]; }, o => { o.strokes[0].commands = [0]; }, o => { o.strokes[0].median[0] = ['1', 2]; },
    ...['0', 0.5, Infinity, -1, 2].map(i => o => { o.components = ['a', 'b']; o.strokes[0].componentIndex = i; }), o => { o.strokes[0].median = [[1, 1]]; },
  ]) assert.throws(change(edit), TypeError, String(edit));
  for (const options of [{hintAfterMistakes: 0}, {animation: {speedMultiplier: 0}}, {animation: {minStrokeDurationMillis: 9, maxStrokeDurationMillis: 1}}, {recognition: {sampleCount: 1e9}}, {recognition: {leniency: NaN}}]) assert.throws(() => new StrokeSession(order, options), RangeError);
  const s = new StrokeSession(order); s.startQuiz(); assert.throws(() => s.submitStroke([[0, 0], [NaN, 1]]), RangeError);
});
