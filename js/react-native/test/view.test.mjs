// The real component with React, on stand-ins for the native views: checks behaviour, not pixels.
import test, {before} from 'node:test';
import assert from 'node:assert/strict';
import {readFile, rm} from 'node:fs/promises';
import {build} from 'esbuild';
import React, {act, createRef} from 'react';
import renderer from 'react-test-renderer';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let clock = 0, frames = [];
globalThis.requestAnimationFrame = work => { frames.push(work); return frames.length; };
globalThis.cancelAnimationFrame = id => { frames[id - 1] = null; };
performance.now = () => clock;
const run = ms => act(async () => { for (const end = clock + ms; clock < end;) { clock += 16; const now = frames; frames = []; now.forEach(f => f?.(clock)); } });

let rn, bytes;
before(async () => {
  bytes = new Uint8Array(await readFile(new URL('../../../tools/fixtures/strokes.hzp', import.meta.url)));
  const out = new URL('./.view.bundle.mjs', import.meta.url).pathname;
  const stub = names => names.map(n => `export const ${n} = '${n}';`).join('');
  await build({entryPoints: [new URL('../dist/index.js', import.meta.url).pathname], outfile: out, bundle: true, format: 'esm', external: ['react', 'react/*'], logLevel: 'error', plugins: [{name: 'stubs', setup(b) {
    b.onResolve({filter: /^react-native(-svg)?$/}, a => ({path: a.path, namespace: 'stub'}));
    b.onLoad({filter: /.*/, namespace: 'stub'}, a => ({contents: a.path === 'react-native' ? stub(['View']) : stub(['Svg', 'ClipPath', 'Defs', 'G', 'Line', 'Path', 'Rect'])}));
  }}]});
  try { rn = await import(out); } finally { await rm(out); }
});

const show = async (props, ref = createRef()) => {
  const provider = props.provider ?? rn.createPackProvider({bytes});
  let tree; await act(async () => { tree = renderer.create(React.createElement(rn.HanziView, {ref, provider, ...props})); });
  await act(async () => { await new Promise(r => setTimeout(r, 20)); });
  return {tree, ref, provider, paths: () => tree.root.findAllByType('Path')};
};
const touch = ([x, y], scale = 256 / 1024) => ({nativeEvent: {locationX: 12 + x * scale, locationY: 12 + y * scale}});

test('plays to the end, then stops asking for frames', async () => {
  const states = [], {tree, ref, paths} = await show({character: '永', onLoadState: s => states.push(s)});
  assert.deepEqual(states, ['loading', 'loaded']); assert.equal(ref.current.state().playing, true);
  await run(600); assert.equal(ref.current.state().progress[0], 1); assert.ok(paths().some(p => p.props.clipPath));
  await act(async () => ref.current.pause()); await run(9000); assert.equal(ref.current.state().progress[4], 0);
  await act(async () => ref.current.play()); await run(100); assert.equal(ref.current.state().progress[4], 0);
  await run(9000); assert.deepEqual(ref.current.state().progress, [1, 1, 1, 1, 1]);
  frames = frames.filter(Boolean); assert.equal(frames.length, 0);
  assert.ok(paths().every(p => /^M[-\d. LCZ]+$/.test(p.props.d)));
  await act(async () => tree.unmount());
});

test('practice by finger: wrong, hint, then all of them', async () => {
  const results = []; let summary;
  const {tree, provider, ref} = await show({character: '十', start: 'quiz', onStrokeResult: r => results.push(r.status), onComplete: s => { summary = s; }});
  const order = await provider.load('十'), box = () => tree.root.findAllByType('View')[0].props;
  const draw = async points => {
    assert.equal(box().onStartShouldSetResponder(), true);
    await act(async () => box().onResponderGrant(touch(points[0])));
    for (const p of points.slice(1)) await act(async () => box().onResponderMove(touch(p)));
    await act(async () => box().onResponderRelease(touch(points.at(-1))));
  };
  const [first, second] = order.strokes.map(s => s.median);
  await draw([...first].reverse()); await draw([...first].reverse());
  assert.equal(ref.current.state().hintVisible, true); await run(1000);
  await draw(first); await draw(second);
  assert.deepEqual(results, ['Reversed', 'Reversed', 'Accepted', 'Accepted']);
  assert.deepEqual(summary, {totalMistakes: 2, mistakesPerStroke: [2, 0]});
  assert.equal(box().onStartShouldSetResponder(), false);
  await act(async () => tree.unmount());
});

test('missing characters, errors, overtaken and unmounted loads', async () => {
  const states = [], onLoadState = s => states.push(s);
  await show({character: 'Z', onLoadState}); assert.equal(states.at(-1), 'missing');
  await show({character: '永', onLoadState, provider: rn.createPackProvider({bytes: async () => new Uint8Array(100)})}); assert.equal(states.at(-1), 'error');
  let release; const slow = rn.createPackProvider({bytes: () => new Promise(r => { release = () => r(bytes); })});
  states.length = 0;
  const {tree, ref} = await show({character: '永', provider: slow, onLoadState});
  await act(async () => tree.update(React.createElement(rn.HanziView, {ref, character: '我', provider: slow, onLoadState})));
  await act(async () => { release(); await new Promise(r => setTimeout(r, 20)); });
  assert.deepEqual(states, ['loading', 'loading', 'loaded']); assert.equal(ref.current.state().progress.length, 7);
  await act(async () => tree.unmount());
});

test('the strokes package works as the source', async () => {
  const text = Buffer.from(bytes).toString('base64');
  for (const source of [text, async () => ({default: text})]) assert.equal((await rn.createStrokesProvider(source).load('永')).strokes.length, 5);
});
