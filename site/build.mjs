// Builds the demo site into site/dist. The Flutter and Kotlin demos are built first by their own tools (README.md).
//   node site/build.mjs && python3 site/serve.py
import { access, cp, mkdir, readdir, readFile, rename, rm, writeFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { brotliCompressSync, constants, gzipSync } from 'node:zlib';

const site = path.dirname(fileURLToPath(import.meta.url)), root = path.dirname(site), dist = path.join(site, 'dist');
const { build } = createRequire(path.join(root, 'js/package.json'))('esbuild');
// A demo whose own build is gone is taken over from the last site build; only its strokes are renewed.
const demos = { flutter: 'flutter/example/build/web', kotlin: 'kotlin/examples/shared/build/dist/wasmJs/productionExecutable' }, kept = path.join(site, '.demos');
const there = file => access(file).then(() => true, () => false);
await mkdir(kept, { recursive: true });
for (const [name, from] of Object.entries(demos)) {
  if (!await there(path.join(root, from)) && await there(path.join(dist, 'run', name)) && !await there(path.join(kept, name))) await rename(path.join(dist, 'run', name), path.join(kept, name));
}
await rm(dist, { recursive: true, force: true });
await mkdir(path.join(dist, 'strokes'), { recursive: true });

const info = JSON.parse(await readFile(path.join(root, 'strokes/strokes.json'), 'utf8'));
await cp(path.join(root, 'strokes/strokes.hzp'), path.join(dist, 'strokes/strokes.hzp'));
for (const file of ['robots.txt', 'sitemap.xml', 'style.css', 'unihan.tsv', 'brand/icon.svg', 'brand/figtree-black.woff2', ...(await readdir(path.join(site, 'brand/web'))).map(f => `brand/web/${f}`)]) await cp(path.join(site, file), path.join(dist, path.basename(file)));
await cp(path.join(root, 'docs/overview.png'), path.join(dist, 'overview.png'));
await cp(path.join(root, 'docs/licenses'), path.join(dist, 'licenses'), { recursive: true });
await cp(path.join(root, 'NOTICE'), path.join(dist, 'licenses/NOTICE.txt'));
// Set by the release workflow; a build on your own computer has no version.
const version = process.env.VERSION ?? '0.0.0', published = (process.env.PUBLISHED ?? '').split(' ');
const registries = [['npm', 'npm', 'https://www.npmjs.com/org/carr-engineering'], ['pub.dev', 'pub.dev', 'https://pub.dev/packages/shenzhen_strokes'], ['maven', 'Maven Central', 'https://central.sonatype.com/namespace/engineering.carr']]
  .filter(([key]) => published.includes(key)).map(([, name, url]) => `<a href="${url}">${name}</a>`);
const releases = `<a href="https://github.com/carr-engineering/shenzhen-strokes/releases">${version === '0.0.0' ? 'Releases' : `Version ${version}`}</a>`;
const release = `Free to use, also in commercial apps.${registries.length ? ` On ${new Intl.ListFormat('en').format(registries)}.` : ''} ${releases}`;
const page = (await readFile(path.join(site, 'index.html'), 'utf8')).replaceAll('25,048', info.characters.toLocaleString('en')).replaceAll('1.2 MB', `${(info.bytes / 1e6).toFixed(1)} MB`);
await writeFile(path.join(dist, 'index.html'), page.replace('<!--release-->', release));

// React Native, through react-native-web
const common = { bundle: true, minify: true, format: 'esm', target: 'es2022', legalComments: 'linked', logLevel: 'error' };
const shell = (name, script) => `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>${name}</title><style>body{margin:0;overflow:hidden}</style></head><body><div id="root"></div><script type="module" src="${script}"></script></body></html>`;
await build({
  ...common, outfile: path.join(dist, 'run/react-native/app.js'), jsx: 'automatic', nodePaths: [path.join(root, 'js/node_modules')],
  stdin: { contents: "import {createRoot} from 'react-dom/client'; import {App} from './App.tsx'; createRoot(document.getElementById('root')).render(<App />);", loader: 'tsx', resolveDir: path.join(root, 'js/react-native/example') },
  alias: { 'react-native': 'react-native-web' }, resolveExtensions: ['.web.tsx', '.web.ts', '.web.js', '.tsx', '.ts', '.js', '.json'],
  define: { 'process.env.NODE_ENV': '"production"', global: 'globalThis', __DEV__: 'false' }, loader: { '.js': 'jsx' },
});
await writeFile(path.join(dist, 'run/react-native/index.html'), shell('React Native', 'app.js'));

for (const [name, skip] of [['flutter', /\.symbols$|\.map$|\.last_build_id$|canvaskit\/(experimental_webparagraph|skwasm|wimp)|flutter_service_worker/], ['kotlin', /\.map$|\/(strokes|composeResources)($|\/)/]]) {
  const fresh = path.join(root, demos[name]), old = path.join(kept, name), to = path.join(dist, 'run', name);
  if (await there(fresh)) { await cp(fresh, to, { recursive: true, filter: file => !skip.test(file) }); await rm(old, { recursive: true, force: true }); }
  else if (await there(old)) await rename(old, to);
  else throw new Error(`The ${name} demo is missing: build it first (site/README.md)`);
}
await rm(kept, { recursive: true, force: true });
// The demos run inside the page; on their own they are no search results.
for (const name of ['react-native', 'flutter', 'kotlin']) {
  const file = path.join(dist, 'run', name, 'index.html'), html = await readFile(file, 'utf8'), tag = '<meta name="robots" content="noindex">';
  if (!html.includes('<head>')) throw new Error(`The ${name} demo has no <head>`);
  if (!html.includes(tag)) await writeFile(file, html.replace('<head>', `<head>${tag}`));
}
await cp(path.join(root, 'strokes/strokes.hzp'), path.join(dist, 'run/flutter/assets/packages/shenzhen_strokes/assets/strokes.hzp'));

const files = async dir => (await Promise.all((await readdir(dir, { withFileTypes: true })).map(e => e.isDirectory() ? files(path.join(dir, e.name)) : [path.join(dir, e.name)]))).flat();
const packed = {};
for (const file of await files(dist)) {
  const bytes = await readFile(file);
  if (/\.(br|gz)$/.test(file)) continue;
  if (!/\.(html|css|js|mjs|json|svg|tsv|wasm|ttf|bin)$/.test(file) || bytes.length < 1024) { packed[file] = bytes.length; continue; }
  const br = brotliCompressSync(bytes, { params: { [constants.BROTLI_PARAM_QUALITY]: bytes.length > 4e6 ? 9 : 11 } });
  await writeFile(`${file}.br`, br); await writeFile(`${file}.gz`, gzipSync(bytes, { level: 9 }));
  packed[file] = br.length;
}
// What a visitor downloads to run a demo; fonts, fallback engines and licence lists are not fetched.
const size = name => { const total = Object.entries(packed).filter(([f]) => f.includes(`/run/${name}/`) && !/composeResources|assets\/|canvaskit\/chromium|NOTICES|icons/.test(f)).reduce((sum, [, n]) => sum + n, 0); return total > 1e6 ? `${(total / 1e6).toFixed(1)} MB` : `${Math.round(total / 1e3)} KB`; };
const SIZES = Object.fromEntries(['react-native', 'flutter', 'kotlin'].map(name => [name, size(name)]));
await build({ ...common, entryPoints: [path.join(site, 'src/main.ts')], outfile: path.join(dist, 'main.js'), nodePaths: [path.join(root, 'js/node_modules')], define: { SIZES: JSON.stringify(SIZES), VERSION: JSON.stringify(version) } });
const main = await readFile(path.join(dist, 'main.js'));
await writeFile(path.join(dist, 'main.js.br'), brotliCompressSync(main)); await writeFile(path.join(dist, 'main.js.gz'), gzipSync(main));
console.log('demo downloads', SIZES, 'main.js', brotliCompressSync(main).length, 'bytes compressed');
