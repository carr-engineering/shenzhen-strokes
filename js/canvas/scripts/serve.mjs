// Demo server for this folder: answers byte ranges, as any ordinary web server does.
import http from 'node:http';
import {readFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const strokes = fileURLToPath(new URL('../../../tools/fixtures/strokes.hzp', import.meta.url));
const types = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json'};
const port = Number(process.env.PORT ?? 8085);
http.createServer(async (request, response) => {
  try {
    const pathname = decodeURIComponent(new URL(request.url ?? '/', 'http://localhost').pathname);
    const file = pathname === '/demo/strokes.hzp' ? strokes : path.resolve(root, pathname === '/' ? 'demo/index.html' : pathname.slice(1));
    if (file !== strokes && !file.startsWith(root + path.sep)) { response.writeHead(403).end(); return; }
    const content = await readFile(file), range = /^bytes=(\d+)-(\d+)$/.exec(request.headers.range ?? '');
    const headers = {'Content-Type': types[path.extname(file)] ?? 'application/octet-stream', 'Cache-Control': 'no-cache', 'Accept-Ranges': 'bytes', ETag: `"${createHash('sha256').update(content).digest('hex').slice(0, 16)}"`};
    if (!range || Number(range[1]) >= content.length) { response.writeHead(200, headers).end(content); return; }
    const from = Number(range[1]), piece = content.subarray(from, Number(range[2]) + 1);
    response.writeHead(206, {...headers, 'Content-Range': `bytes ${from}-${from + piece.length - 1}/${content.length}`}).end(piece);
  } catch { response.writeHead(404).end('Not found'); }
}).listen(port, '127.0.0.1', () => console.log(`Demo: http://127.0.0.1:${port}`));
