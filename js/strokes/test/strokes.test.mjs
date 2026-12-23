import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFile} from 'node:fs/promises';
import {StrokePack, decodeBase64} from '@hanzi-animator/core';
import base64 from '@hanzi-animator/strokes/base64';

test('both forms of the data are the file that info.json describes', async () => {
  const info = JSON.parse(await readFile(new URL('../info.json', import.meta.url), 'utf8'));
  const manifest = JSON.parse(await readFile(new URL('../package.json', import.meta.url), 'utf8'));
  const file = new Uint8Array(await readFile(new URL(import.meta.resolve('@hanzi-animator/strokes/strokes.hzp'))));
  for (const bytes of [file, decodeBase64(base64)]) assert.equal(createHash('sha256').update(bytes).digest('hex'), info.sha256);
  assert.equal(new StrokePack(file).characterCount, info.characters);
  assert.equal(manifest.version, info.version);
});
