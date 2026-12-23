// One self-contained file for pages without a bundler, and a check that it stays small.
import {build} from 'esbuild';
import {readFile} from 'node:fs/promises';
import {gzipSync} from 'node:zlib';
import {fileURLToPath} from 'node:url';
const at = name => fileURLToPath(new URL(`../dist/${name}`, import.meta.url));
await build({entryPoints: [at('index.js')], outfile: at('shenzhen-strokes.min.js'), bundle: true, minify: true, format: 'esm', target: 'es2020', legalComments: 'none'});
const bytes = await readFile(at('shenzhen-strokes.min.js')), gzip = gzipSync(bytes, {level: 9}).length;
console.log(`shenzhen-strokes.min.js: ${bytes.length} bytes, ${gzip} gzipped`);
if (gzip > 16 * 1024) throw new Error('The web bundle grew past 16 KB gzipped');
