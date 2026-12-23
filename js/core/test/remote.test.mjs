import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {StrokePack, createPackProvider} from '../dist/index.js';

const bytes = new Uint8Array(await readFile(new URL('../../../strokes/strokes.hzp', import.meta.url)));
const whole = new StrokePack(bytes);

/** A small web server in memory. */
function server({ranges = true, headers = true} = {}) {
  const s = {requests: 0, sent: 0, version: '"1"', data: bytes, fail: false};
  s.fetch = async (url, init) => {
    s.requests++;
    if (s.fail) return new Response('no', {status: 503});
    const range = /^bytes=(\d+)-(\d+)$/.exec(init?.headers?.Range ?? '');
    if (!range || !ranges) { s.sent += s.data.length; return new Response(s.data, {headers: {ETag: s.version}}); }
    const from = Number(range[1]), piece = s.data.slice(from, Number(range[2]) + 1);
    s.sent += piece.length;
    return new Response(piece, {status: 206, headers: headers ? {'Content-Range': `bytes ${from}-${from + piece.length - 1}/${s.data.length}`, ETag: s.version} : {}});
  };
  return s;
}

test('fetches only the pieces a character needs', async () => {
  const s = server(), provider = createPackProvider({fetch: s.fetch});
  assert.deepEqual(await provider.load('永'), whole.read('永'));
  assert.ok(s.sent < 160_000, `${s.sent} bytes for the first character`);
  const first = s.sent;
  await Promise.all([...'的我爱你好学中国人大'].map(async c => assert.deepEqual(await provider.load(c), whole.read(c))));
  assert.ok(s.sent - first < 250_000, `${s.sent - first} bytes for ten more`);
  const before = s.requests; await provider.load('永'); assert.equal(s.requests, before);
  console.log(`first character ${first} bytes, ten more ${s.sent - first} bytes, ${s.requests} requests`);
  assert.deepEqual(await provider.parts('贏'), whole.parts('贏')); assert.equal(await provider.parts('Z'), null);
  assert.equal(await provider.load('Z'), null); assert.equal(await provider.load(' '), null);
  assert.equal((await provider.characters()).length, whole.characterCount);
});

test('falls back to the whole file when ranges do not work', async () => {
  for (const kind of [{ranges: false}, {headers: false}]) {
    const s = server(kind), provider = createPackProvider({fetch: s.fetch});
    assert.deepEqual(await provider.load('龍'), whole.read('龍'));
    await provider.load('永'); assert.ok(s.requests <= 2);
  }
  const s = server(), provider = createPackProvider({fetch: s.fetch, partial: false});
  await provider.load('永'); assert.equal(s.sent, bytes.length);
});

test('never mixes two versions of the file', async () => {
  const s = server(), provider = createPackProvider({fetch: s.fetch});
  await provider.load('永');
  s.version = '"2"';
  assert.deepEqual(await provider.load('龘'), whole.read('龘'));
  let n = 0; const real = s.fetch;
  const restless = createPackProvider({fetch: (u, i) => { s.version = `"v${n++}"`; return real(u, i); }});
  assert.deepEqual(await restless.load('龘'), whole.read('龘'));
});

test('an error is reported and the next request tries again', async () => {
  const s = server(), provider = createPackProvider({fetch: s.fetch});
  s.fail = true; await assert.rejects(provider.load('永'), /503/);
  s.fail = false; assert.ok(await provider.load('永'));
  s.fail = true; await assert.rejects(provider.load('龘'), /503/);
  s.fail = false; assert.ok(await provider.load('龘'));
});

test('cancelling one caller leaves the others alone', async () => {
  const s = server(), provider = createPackProvider({fetch: s.fetch}), stop = new AbortController();
  const a = provider.load('永', stop.signal), b = provider.load('永');
  stop.abort();
  await assert.rejects(a, {name: 'AbortError'});
  assert.ok(await b);
  await assert.rejects(provider.load('我', stop.signal), {name: 'AbortError'});
});

test('takes bytes directly, once', async () => {
  let calls = 0; const provider = createPackProvider({bytes: async () => { calls++; return bytes; }});
  await Promise.all([provider.load('永'), provider.load('我')]); assert.equal(calls, 1);
});
