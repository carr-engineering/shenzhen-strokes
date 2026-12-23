// Time old and new stroke files in Node: node bench.mjs ENGINE.mjs old|new FILE(.gz ok) [characters]
import { readFileSync } from "node:fs";
import { gunzipSync } from "node:zlib";
import { pathToFileURL } from "node:url";
const [engine, kind, file, text = "的我爱你好学中国人大来时会说生年能对出发面经理现实开门问题电话天气高兴谢朋友喜欢觉得漂亮便宜贵龍體鬱麗靈聽寫讀書點邊過還這"] = process.argv.slice(2);
const E = await import(pathToFileURL(engine));
const raw = readFileSync(file);
const t0 = performance.now();
const plain = raw[0] === 31 ? gunzipSync(raw) : raw;
const bytes = new Int8Array(plain.buffer, plain.byteOffset, plain.length);
const pack = kind === "new" ? E.openPack(bytes) : E.decodeArchive(bytes);
const t1 = performance.now();
const chars = [...text];
if (!pack.strokeOrder(chars[0])) throw new Error("missing");
const t2 = performance.now();
const each = chars.slice(1).map((c) => { const t = performance.now(); if (!pack.strokeOrder(c)) throw new Error(c); return performance.now() - t; }).sort((a, b) => a - b);
console.log("RESULT", (t1 - t0).toFixed(1), (t2 - t1).toFixed(2), each[each.length >> 1].toFixed(3), each[Math.floor(each.length * 0.95)].toFixed(3));
