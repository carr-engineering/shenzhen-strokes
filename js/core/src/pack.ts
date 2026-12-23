import type { CharacterPart, PackedCharacter, Point, Stroke, StrokeChild } from './types.js';

/**
 * Reader for stroke packs (HZP1), ported from StrokePack.kt; the format is described in
 * strokes/tools/strokepack/FORMAT.md. Keeps the packed bytes and builds one character per call.
 */
export class StrokePack {
  readonly characterCount: number;
  readonly byteLength: number;
  private readonly d: Uint8Array;
  private readonly perBlock: number;
  private readonly perPart: number;
  private readonly clusterCount: number;
  private readonly groupOf: Uint8Array;
  private readonly tables: Table[];
  private readonly partSize: number[] = [];
  private readonly partLabel: number[] = [];
  private readonly names: string[] = [];
  private readonly firstOf: number[] = [];
  private readonly layouts = new Map<string, string>();
  private readonly modelAt: number[];
  private readonly partAt: number[];
  private readonly blockAt: number[];
  private readonly clusters: (Cluster | undefined)[] = [];

  /** `require` is for packs that arrive in pieces (see remote.ts): it throws when a range is not there yet. */
  constructor(bytes: Uint8Array, private readonly require?: (ranges: readonly Range[]) => void) {
    if (bytes.length < 32) throw new Error('Invalid pack length');
    this.d = bytes; this.byteLength = bytes.length;
    const end = bytes.length - 4;
    if (!require) {
      const stored = ((bytes[end]! << 24) | (bytes[end + 1]! << 16) | (bytes[end + 2]! << 8) | bytes[end + 3]!) >>> 0;
      if (crc32(bytes, end) !== stored) throw new Error('Pack checksum mismatch');
    }
    const h = readHead(bytes);
    this.characterCount = h.count; this.clusterCount = h.clusters; this.perBlock = h.perBlock; this.perPart = h.perPart;
    require?.([[0, h.bodyAt]]);
    let at = h.tablesAt;
    this.groupOf = bytes.subarray(at, at += h.clusters + 1);
    const head = new Bytes(bytes, at);
    this.tables = Array.from({ length: CONTEXTS }, () => new Table(Array.from({ length: limit(head.uv(), 4096) }, () => head.uv())));
    if (head.at !== h.directoryAt) throw new Error('Invalid pack tables');
    const r = new Coder(bytes, h.directoryAt, this.tables);
    for (let i = 0; i < h.shared; i++) { this.partSize.push(limit(r.count(SIZE) + 1, MAX_STROKES)); this.partLabel.push(r.count(LABEL)); }
    const blocks = Math.ceil(h.count / h.perBlock);
    for (let i = 0, last = 0; i < blocks; i++) this.firstOf.push(last += r.count(START));
    // Names longer than one character are listed at the end of the directory.
    const long = decodeUtf8(bytes.subarray(h.directoryAt + h.directorySize, h.bodyAt)).split('\n');
    let named = 0;
    for (let i = 0, last = 0; i < h.names; i++) { last += r.number(GLYPH); this.names.push(last ? String.fromCodePoint(last) : has(long, named++)); }
    // What is left: a layout with a dot for each part, then the characters built that way.
    for (const line of long.slice(named)) {
      const layout = /^[.⿰-⿽]+/.exec(line)?.[0];
      if (!layout) continue;
      if (!isLayout(layout)) throw new Error('Invalid pack layouts');
      for (const character of line.slice(layout.length)) this.layouts.set(character, layout);
    }
    const [blockSizes, partSizes, modelSizes] = [blocks, Math.ceil(h.shared / h.perPart), h.clusters + h.corrections]
      .map(n => Array.from({ length: n }, () => r.count(BYTES)));
    r.finish(h.directoryAt + h.directorySize);
    at = h.bodyAt;
    const offsets = (sizes: number[]) => [at, ...sizes.map(size => at += size)];
    this.modelAt = offsets(modelSizes!); this.partAt = offsets(partSizes!); this.blockAt = offsets(blockSizes!);
    if (at !== end) throw new Error('Pack length mismatch');
    require?.([[this.modelAt[0]!, this.modelAt[this.modelAt.length - 1]!]]);
  }

  /** All characters in code-point order. Reads every recipe, which takes a moment. */
  characters(): string[] {
    this.require?.([[this.blockAt[0]!, this.blockAt[this.blockAt.length - 1]!]]);
    const out: string[] = [];
    for (let b = 0; b < this.firstOf.length; b++) this.scan(b, -1, cp => out.push(String.fromCodePoint(cp)));
    return out;
  }

  /** The character with its strokes and both groupings of them, or null if the pack lacks it. */
  read(character: string): PackedCharacter | null {
    const found = this.find(character);
    if (!found) return null;
    const { recipe, reader, ownSizes } = found;
    this.require?.(recipe.parts.filter(p => p.ref >= 0).map(p => { const b = Math.floor(p.ref / this.perPart); return [this.partAt[b]!, this.partAt[b + 1]!] as const; }));
    // Parts of its own follow the recipes in the order they are listed, so all up to the last are read.
    const own: Shape[][] = [];
    const lastOwn = Math.max(...recipe.parts.map(p => p.own));
    for (let k = 0; k <= lastOwn; k++) own.push(this.strokes(reader, ownSizes[k]!));
    const placed = recipe.parts.map(p => p.own >= 0 ? own[p.own]! : place(this.shared(p.ref), p.box!, p.weights!));
    const next = placed.map(() => 0);
    const strokes = recipe.owner.map((k, i): Stroke => {
      const v = has(has(placed, k), next[k]!++);
      const median: Point[] = [];
      for (let m = SIDES; m < POINTS; m++) median.push([v[2 * m]!, Y_BASE - v[2 * m + 1]!]);
      return { ...outline(v), median, isRadical: recipe.radical[i]!, componentIndex: k };
    });
    return {
      character, strokes, components: recipe.parts.map(p => has(this.names, p.label)),
      supportsPractice: strokes.every(s => hasLength(s.median)),
      operator: operator(recipe.op), children: recipe.children, childOfStroke: recipe.childOf,
    };
  }

  /** The character taken apart level by level, down to its smallest parts, or null if the pack lacks it. */
  parts(character: string): CharacterPart | null {
    const recipe = this.find(character)?.recipe;
    let budget = MAX_PARTS;
    const divide = (label: string, strokes: number[], made: Recipe | undefined, depth: number): CharacterPart => {
      if (budget-- <= 0 || depth >= MAX_DEPTH) throw new Error('Corrupt pack: too many parts');
      if (!made || made.children.length < 2) return { label, operator: null, strokes, children: [] };
      const fits = strokes.length === made.childOf.length;
      const children = made.children.map((child, q) =>
        divide(child.label, fits ? strokes.filter((_, i) => made.childOf[i] === q) : [], this.find(child.label)?.recipe, depth + 1));
      const layout = this.layouts.get(label);
      if (!layout) return { label, operator: operator(made.op), strokes, children };
      let at = 0, next = 0;
      const group = (): CharacterPart => {
        const op = has(layout, at++);
        if (op === '.') return has(children, next++);
        const inside = Array.from({ length: arity(op) }, group);
        return { label: op + inside.map(p => p.label).join(''), operator: op, strokes: inside.flatMap(p => p.strokes).sort((a, b) => a - b), children: inside };
      };
      const whole = group();
      if (next !== children.length) throw new Error('Corrupt pack: layout does not fit');
      return { label, operator: whole.operator, strokes, children: whole.children };
    };
    return recipe ? divide(character, recipe.owner.map((_, i) => i), recipe, 0) : null;
  }

  // ---- recipes

  private find(character: string) {
    const cp = character.codePointAt(0);
    if (cp === undefined || character.length !== (cp > 0xffff ? 2 : 1)) return null;
    let low = 0, high = this.firstOf.length - 1;
    while (low < high) { const mid = (low + high + 1) >>> 1; if (this.firstOf[mid]! <= cp) low = mid; else high = mid - 1; }
    this.require?.([[this.blockAt[low]!, this.blockAt[low + 1]!]]);
    return this.scan(low, cp);
  }

  private scan(block: number, wanted: number, seen?: (cp: number) => void) {
    const r = new Coder(this.d, this.blockAt[block]!, this.tables), ownSizes: number[] = [];
    let before: number[] = [], cp = this.firstOf[block]!, hit: Recipe | null = null;
    const n = Math.min(this.perBlock, this.characterCount - block * this.perBlock);
    for (let i = 0; i < n; i++) {
      if (i > 0) cp += r.count(GAP) + 1;
      const recipe = this.recipe(r, before, ownSizes);
      before = recipe.parts.map(p => p.ref);
      if (cp === wanted) hit = recipe;
      seen?.(cp);
    }
    return hit && { recipe: hit as Recipe, reader: r, ownSizes };
  }

  private recipe(r: Coder, before: number[], ownSizes: number[]): Recipe {
    const n = limit(r.count(PARTS) + 1, MAX_STROKES), op = r.symbol(OP), parts: PartUse[] = [];
    for (let k = 0; k < n; k++) {
      const t = r.symbol(REF);
      if (t === 0) {
        const size = limit(r.count(SOLO) + 1, MAX_STROKES);
        parts.push({ own: ownSizes.length, ref: -1, size, label: r.count(LABEL) });
        ownSizes.push(size);
        continue;
      }
      const ref = t === 1 || t === 3 ? has(before, k) : r.count(RANK), partSize = has(this.partSize, ref);
      const label = t > 2 ? r.count(LABEL) : this.partLabel[ref]!;
      const box = [0, 1, 2, 3].map(i => r.number(BOX + i));
      let last = 0;
      const weights = Array.from({ length: partSize }, () => last = r.number(WEIGHTS + clamp(last, -2, 2) + 2));
      parts.push({ own: -1, ref, size: weights.length, label, box, weights });
    }
    const total = limit(parts.reduce((sum, p) => sum + p.size, 0), MAX_STROKES);
    const owner = r.symbol(MIXED) === 1
      ? Array.from({ length: total }, () => r.symbol(OWNER))
      : parts.flatMap((p, k) => new Array<number>(p.size).fill(k));
    const rad = r.count(RADICAL);
    const radical = owner.map(k => rad === 1 ? r.raw(1) === 1 : k === rad - 2);
    const kids = r.count(KIDS), plain = (kids & 1) === 0, childCount = limit((kids >> 1) + 1, MAX_STROKES);
    const of = Array.from({ length: plain ? n : total }, () => childCount === 1 ? 0 : r.symbol(KID));
    const children: StrokeChild[] = [];
    for (let q = 0; q < childCount; q++) {
      const o = r.symbol(KID_OP);
      const at = of.indexOf(q);
      const label = r.symbol(NAMED) === 1 ? has(parts, plain ? at : has(owner, at)).label : r.count(LABEL);
      children.push({ label: has(this.names, label), operator: operator(o) });
    }
    return { op, parts, owner, radical, children, childOf: plain ? owner.map(k => has(of, k)) : of };
  }

  // ---- shapes: 32 points along each side of a stroke, tips shared, then 8 along its centre; x, y pairs, y up

  private cluster(j: number): Cluster {
    const known = this.clusters[j];
    if (known) return known;
    has(this.modelAt, j + 1);
    const r = new Coder(this.d, this.modelAt[j]!, this.tables);
    const n = limit(r.count(SHIFT), 64), mean = r.running(MEAN, 0.5);
    const guess = j >= this.clusterCount ? null : Array.from({ length: 30 }, (_, i) => r.number(GUESS) * (i % 15 === 0 ? 0.25 : 1 / 512));
    const classes: number[] = [];
    const directions = Array.from({ length: n }, () => { const shift = limit(r.count(SHIFT), 30); classes.push(AMOUNT + limit(r.count(CLASS), NEXT - AMOUNT - 1)); return r.running(BASIS, 1 / (1 << shift)); });
    r.finish(this.modelAt[j + 1]!);
    return this.clusters[j] = { mean, guess, directions, classes };
  }

  private shared(ref: number): Shape[] {
    const first = ref - ref % this.perPart, r = new Coder(this.d, this.partAt[first / this.perPart]!, this.tables);
    for (let k = first; k < ref; k++) this.strokes(r, this.partSize[k]!);
    return this.strokes(r, this.partSize[ref]!);
  }

  private strokes(r: Coder, n: number): Shape[] {
    const out: Shape[] = [];
    let before = this.clusterCount, prev: Shape | null = null;
    for (let i = 0; i < n; i++) {
      const j = r.symbol(has(this.groupOf, before));
      before = j;
      const c = this.cluster(j), v = c.mean.slice();
      addTo(v, c, r);
      for (let more = r.symbol(MORE); more > 0; more--) {
        const extra = this.cluster(this.clusterCount + r.symbol(FINE));
        for (let k = 0; k < v.length; k++) v[k]! += extra.mean[k]!;
        addTo(v, extra, r);
      }
      const start = prev ? NEXT : FIRST;
      const zx = r.number(start), zy = r.number(start + 1);
      let x = 512, y = 388;
      if (prev) {
        const f = features(prev, v);
        x = 0; y = 0;
        for (let k = 0; k < 15; k++) { x += has(c.guess ?? [], k) * f[k]!; y += c.guess![15 + k]! * f[k]!; }
      }
      x += zx * PLACE; y += zy * PLACE;
      for (let k = 0; k < POINTS; k++) { v[2 * k]! += x; v[2 * k + 1]! += y; }
      prev = v.slice();
      const moves = r.count(MOVES);
      if (moves === WHOLE) {
        for (let k = 0, a = 0, b = 0; k < POINTS; k++) {
          a += r.number(EXACT); b += r.number(EXACT);
          v[2 * k]! += a * PLACE; v[2 * k + 1]! += b * PLACE;
        }
      } else for (let m = 0; m < moves; m++) {
        const at = r.raw(6), dx = r.number(BUMP) * PLACE, dy = r.number(BUMP) * PLACE;
        for (let o = -2; o <= 2; o++) {
          const k = RING_POINT[(at + o + RING) % RING]!;
          v[2 * k]! += KERNEL[o + 2]! * dx; v[2 * k + 1]! += KERNEL[o + 2]! * dy;
        }
      }
      calm(v);
      out.push(v);
    }
    return out;
  }
}

export type Range = readonly [from: number, to: number];
/** 72 points as x, y pairs, y up. */
type Shape = Float64Array;
interface PartUse { own: number; ref: number; size: number; label: number; box?: number[]; weights?: number[] }
interface Recipe { op: number; parts: PartUse[]; owner: number[]; radical: boolean[]; children: StrokeChild[]; childOf: number[] }
interface Cluster { mean: Shape; guess: number[] | null; directions: Shape[]; classes: number[] }

const Y_BASE = 900, SIDE = 32, SIDES = 64, POINTS = 72, RING = 62, PLACE = 2, WHOLE = 3;
const OPERATORS = ' ⿰⿱⿲⿳⿴⿵⿶⿷⿸⿹⿺⿻⿼⿽';
const KERNEL = [0.2, 0.7, 1, 0.7, 0.2];
/** Outline order: down one side, back up the other; both tips belong to the first side. */
const RING_POINT = Array.from({ length: RING }, (_, i) => i < SIDE ? i : SIDES - 2 - (i - SIDE));

// Table numbers, in the order the pack stores them.
const AMOUNT = 8, NEXT = 38, FIRST = 40, MOVES = 42, BUMP = 43, EXACT = 44, MORE = 45, FINE = 46, BASIS = 47, MEAN = 48, SHIFT = 49,
  CLASS = 50, GUESS = 51, SIZE = 52, BYTES = 53, LABEL = 54, START = 55, GLYPH = 56, GAP = 57, PARTS = 58, OP = 59, REF = 60, RANK = 61,
  BOX = 62, WEIGHTS = 66, SOLO = 71, MIXED = 72, OWNER = 73, RADICAL = 74, KIDS = 75, KID = 76, KID_OP = 77, NAMED = 78, CONTEXTS = 79;

/** No real character comes near this; it keeps a hostile file from asking for huge arrays. */
const MAX_STROKES = 255;
/** No character has more than 8 levels or 26 parts. */
const MAX_DEPTH = 32, MAX_PARTS = 2048;
const arity = (op: string) => op === '⿲' || op === '⿳' ? 3 : 2;
/** Exactly one whole layout, and no longer than a real one could be. */
function isLayout(text: string): boolean {
  let open = 1;
  for (let i = 0; i < text.length && open > 0; i++) { open += text[i] === '.' ? -1 : arity(text[i]!) - 1; if (open === 0) return i === text.length - 1 && i < 64; }
  return false;
}
function limit(value: number, most: number): number { if (value > most) throw new Error('Corrupt pack: value out of range'); return value; }
/** Looks up an index that came from the file. */
function has<T>(list: ArrayLike<T>, index: number): T {
  const value = list[index];
  if (value === undefined) throw new Error('Corrupt pack: index out of range');
  return value;
}
const clamp = (v: number, low: number, high: number) => v < low ? low : v > high ? high : v;
const operator = (i: number) => i === 0 ? null : has(OPERATORS, i);
const hasLength = (median: readonly Point[]) => median.some(p => Math.hypot(p[0] - median[0]![0], p[1] - median[0]![1]) > 1);

/** Sizes from the first bytes of a pack; `bodyAt` is where the tables end. */
export function readHead(d: Uint8Array) {
  if (d[0] !== 72 || d[1] !== 90 || d[2] !== 80 || d[3] !== 49) throw new Error('Unsupported pack version');
  const b = new Bytes(d, 4);
  const [count, shared, clusters, corrections, perBlock, perPart, names, tableSize, directorySize, textSize] = Array.from({ length: 10 }, () => b.uv()) as [number, number, number, number, number, number, number, number, number, number];
  if (!count || !shared || !clusters || !perBlock || !perPart 
    || count > 200000 || shared > 200000 || names > 200000 || clusters > 1024 || corrections > 1024 || perBlock > 1024 || perPart > 1024) throw new Error('Invalid pack counts');
  const tablesAt = b.at, directoryAt = tablesAt + clusters + 1 + tableSize;
  if (directoryAt + directorySize + textSize > d.length - 4) throw new Error('Invalid pack length');
  return { count, shared, clusters, corrections, perBlock, perPart, names, directorySize, tablesAt, directoryAt, bodyAt: directoryAt + directorySize + textSize };
}

function addTo(v: Shape, c: Cluster, r: Coder) {
  c.directions.forEach((direction, d) => {
    const q = r.number(c.classes[d]!);
    if (q) for (let k = 0; k < v.length; k++) v[k]! += q * direction[k]!;
  });
}

function features(prev: Shape, cur: Shape): number[] {
  const f = [1];
  for (let d = 0; d < 2; d++) {
    let a = Infinity, b = -Infinity, u = Infinity, w = -Infinity;
    for (let k = 0; k < SIDES; k++) {
      const p = prev[2 * k + d]!, q = cur[2 * k + d]!;
      if (p < a) a = p; if (p > b) b = p;
      if (q < u) u = q; if (q > w) w = q;
    }
    const tip = 2 * (SIDE - 1) + d;
    f[1 + d] = (a + b) / 2; f[3 + d] = b - a; f[5 + d] = prev[d]!; f[7 + d] = prev[tip]!;
    f[9 + d] = w - u; f[11 + d] = cur[d]!; f[13 + d] = cur[tip]!;
  }
  return f;
}

/** Takes the ripple of rounding out of an edge, only where it runs evenly, so corners and tips stay. */
function calm(v: Shape) {
  const n = RING;
  let x = RING_POINT.map(p => v[2 * p]!), y = RING_POINT.map(p => v[2 * p + 1]!);
  for (let pass = 0; pass < 2; pass++) {
    const len = x.map((_, i) => { const j = (i + 1) % n; return length(x[j]! - x[i]!, y[j]! - y[i]!); });
    const gentle = x.map((_, i) => {
      const h = (i + n - 1) % n, j = (i + 1) % n;
      return (x[i]! - x[h]!) * (x[j]! - x[i]!) + (y[i]! - y[h]!) * (y[j]! - y[i]!) > 0.9 * len[i]! * len[h]!;
    });
    const nx = x.slice(), ny = y.slice();
    for (let i = 0; i < n; i++) {
      const g = (i + n - 2) % n, h = (i + n - 1) % n, j = (i + 1) % n, k = (i + 2) % n;
      if (!gentle[h] || !gentle[i] || !gentle[j]) continue;
      if (Math.max(len[g]!, len[h]!, len[i]!, len[j]!) >= 2 * Math.min(len[g]!, len[h]!, len[i]!, len[j]!)) continue;
      nx[i] = (10 * x[i]! + 4 * (x[h]! + x[j]!) - x[g]! - x[k]!) / 16;
      ny[i] = (10 * y[i]! + 4 * (y[h]! + y[j]!) - y[g]! - y[k]!) / 16;
    }
    x = nx; y = ny;
  }
  RING_POINT.forEach((p, i) => { v[2 * p] = x[i]!; v[2 * p + 1] = y[i]!; });
  for (let d = 0; d < 2; d++) { v[2 * SIDE + d] = v[d]!; v[2 * (SIDES - 1) + d] = v[2 * (SIDE - 1) + d]!; }
}

/** Fits a shared part into its box and gives each stroke its weight. */
function place(strokes: Shape[], box: number[], weights: number[]): Shape[] {
  const s = [0, 0], t = [0, 0];
  for (let d = 0; d < 2; d++) {
    let a = Infinity, b = -Infinity;
    for (const v of strokes) for (let k = 0; k < SIDES; k++) { const p = v[2 * k + d]!; if (p < a) a = p; if (p > b) b = p; }
    const mid = (a + b) / 2;
    s[d] = 1 + box[2 * d + 1]! * 3 / Math.max(b - a, 1);
    t[d] = mid + box[2 * d]! * 2 - mid * s[d]!;
  }
  return strokes.map((v, i) => {
    const out = v.map((p, k) => p * s[k & 1]!);
    if (weights[i]) {
      const f = Math.exp(weights[i]! * 0.08);
      for (let k = 0; k < SIDES; k++) {
        const px = out[2 * k]!, py = out[2 * k + 1]!;
        let best = Infinity, nx = px, ny = py;
        for (let m = SIDES; m < POINTS - 1; m++) {
          const ax = out[2 * m]!, ay = out[2 * m + 1]!, dx = out[2 * m + 2]! - ax, dy = out[2 * m + 3]! - ay;
          const u = clamp(((px - ax) * dx + (py - ay) * dy) / Math.max(dx * dx + dy * dy, 1e-6), 0, 1);
          const qx = ax + u * dx, qy = ay + u * dy, e = (qx - px) ** 2 + (qy - py) ** 2;
          if (e < best) { best = e; nx = qx; ny = qy; }
        }
        out[2 * k] = nx + (px - nx) * f; out[2 * k + 1] = ny + (py - ny) * f;
      }
    }
    return out.map((p, k) => p + t[k & 1]!);
  });
}

/** A smooth outline through the points that keeps corners and leaves out points the curve passes through anyway. */
function outline(v: Shape): { commands: number[]; coordinates: number[] } {
  const n = RING, x = RING_POINT.map(p => v[2 * p]!), y = RING_POINT.map(p => v[2 * p + 1]!);
  const len = x.map((_, i) => { const j = (i + 1) % n; return length(x[j]! - x[i]!, y[j]! - y[i]!); });
  const tx: number[] = [], ty: number[] = [], sharp: boolean[] = [];
  for (let i = 0; i < n; i++) {
    const h = (i + n - 1) % n, j = (i + 1) % n;
    const ax = x[i]! - x[h]!, ay = y[i]! - y[h]!, bx = x[j]! - x[i]!, by = y[j]! - y[i]!;
    sharp.push(ax * bx + ay * by < 0.5 * len[i]! * len[h]!);
    const a = len[i]! / Math.max(len[h]!, 1e-6), b = len[h]! / Math.max(len[i]!, 1e-6);
    const ux = ax * a + bx * b, uy = ay * a + by * b, l = Math.max(length(ux, uy), 1e-9);
    tx.push(ux / l); ty.push(uy / l);
  }
  const hands = (a: number, b: number) => {
    const dx = (x[b]! - x[a]!) / 3, dy = (y[b]! - y[a]!) / 3, third = length(dx, dy);
    return [
      x[a]! + (sharp[a] ? dx : tx[a]! * third), y[a]! + (sharp[a] ? dy : ty[a]! * third),
      x[b]! - (sharp[b] ? dx : tx[b]! * third), y[b]! - (sharp[b] ? dy : ty[b]! * third),
    ] as const;
  };
  const spare = (a: number, b: number) => {
    let whole = 0;
    for (let i = a; i !== b;) { whole += len[i]!; i = (i + 1) % n; if (i !== b && sharp[i]) return false; }
    const c = hands(a, b);
    let at = len[a]!;
    for (let i = (a + 1) % n; i !== b; i = (i + 1) % n) {
      const u = at / Math.max(whole, 1e-9), w = 1 - u, p = w * w * w, q = 3 * w * w * u, r = 3 * w * u * u, s = u * u * u;
      const ex = p * x[a]! + q * c[0] + r * c[2] + s * x[b]! - x[i]!, ey = p * y[a]! + q * c[1] + r * c[3] + s * y[b]! - y[i]!;
      if (ex * ex + ey * ey > 0.25) return false;
      at += len[i]!;
    }
    return true;
  };
  let keep = x.map((_, i) => i);
  for (let pass = 0; pass < 3; pass++) {
    const out = [keep[0]!];
    for (let k = 1; k < keep.length;) {
      const after = keep[(k + 1) % keep.length]!;
      if (keep.length > 8 && spare(out[out.length - 1]!, after)) { if (k + 1 < keep.length) out.push(after); k += 2; }
      else out.push(keep[k++]!);
    }
    keep = out;
  }
  const commands = [0], coordinates = [x[keep[0]!]!, Y_BASE - y[keep[0]!]!];
  keep.forEach((a, k) => {
    const b = keep[(k + 1) % keep.length]!, c = hands(a, b);
    commands.push(3);
    coordinates.push(c[0], Y_BASE - c[1], c[2], Y_BASE - c[3], x[b]!, Y_BASE - y[b]!);
  });
  commands.push(4);
  return { commands, coordinates };
}

const length = (x: number, y: number) => Math.sqrt(x * x + y * y);

// ---- entropy decoding: static rANS with 12-bit tables; the state stays under 2^31

class Table {
  private readonly start: number[] = [0];
  constructor(frequencies: number[]) {
    for (const f of frequencies) this.start.push(this.start[this.start.length - 1]! + f);
    if (this.start[this.start.length - 1] !== 4096) throw new Error('Invalid table');
  }
  symbol(slot: number): number {
    let low = 0, high = this.start.length - 2;
    while (low < high) { const mid = (low + high + 1) >> 1; if (this.start[mid]! <= slot) low = mid; else high = mid - 1; }
    return low;
  }
  from(s: number) { return this.start[s]!; }
}

const LOW = 1 << 23;

class Coder {
  private at: number;
  private x = 0;
  constructor(private readonly d: Uint8Array, begin: number, private readonly tables: Table[]) {
    this.at = begin;
    for (let i = 0; i < 4; i++) this.x = (this.x << 8) | this.byte();
  }
  private byte(): number { if (this.at >= this.d.length) throw new Error('Truncated pack'); return this.d[this.at++]!; }
  symbol(context: number): number {
    const t = has(this.tables, context), slot = this.x & 4095, s = t.symbol(slot), from = t.from(s);
    this.x = (t.from(s + 1) - from) * (this.x >>> 12) + slot - from;
    while (this.x < LOW) this.x = (this.x << 8) | this.byte();
    return s;
  }
  raw(bits: number): number {
    if (bits > 12) { const low = this.raw(12); return (this.raw(bits - 12) << 12) | low; }
    const v = this.x & ((1 << bits) - 1);
    this.x >>>= bits;
    while (this.x < LOW) this.x = (this.x << 8) | this.byte();
    return v;
  }
  private wide(bucket: number): number {
    let bits = 1, base = 0;
    for (let k = 0; k < bucket; k++) { base += 1 << bits; bits = 1 + ((k + 1) >> 1); }
    if (bits > 24) throw new Error('Invalid number');
    return base + this.raw(bits);
  }
  number(context: number): number {
    const t = this.symbol(context);
    if (t < 15) return t & 1 ? -(t + 1) / 2 : t / 2;
    const v = 8 + this.wide((t - 15) >> 1);
    return (t - 15) & 1 ? -v : v;
  }
  count(context: number): number { const t = this.symbol(context); return t < 12 ? t : 12 + this.wide(t - 12); }
  /** x, y pairs stored as steps from the pair before. */
  running(context: number, scale: number): Shape {
    const out = new Float64Array(POINTS * 2);
    for (let i = 0, a = 0, b = 0; i < out.length; i += 2) { out[i] = (a += this.number(context)) * scale; out[i + 1] = (b += this.number(context)) * scale; }
    return out;
  }
  /** The state must return to where the writer began: catches any misread. */
  finish(end: number) { if (this.x !== LOW || this.at !== end) throw new Error('Corrupt pack block'); }
}

class Bytes {
  constructor(private readonly d: Uint8Array, public at: number) {}
  uv(): number {
    for (let v = 0, shift = 0; shift < 28; shift += 7) {
      if (this.at >= this.d.length) throw new Error('Truncated pack');
      const b = this.d[this.at++]!;
      v |= (b & 127) << shift;
      if (b < 128) return v;
    }
    throw new Error('Number too long');
  }
}

function crc32(d: Uint8Array, end: number): number {
  const table = Array.from({ length: 256 }, (_, i) => { let c = i; for (let k = 0; k < 8; k++) c = c & 1 ? (c >>> 1) ^ 0xedb88320 : c >>> 1; return c; });
  let crc = -1;
  for (let i = 0; i < end; i++) crc = (crc >>> 8) ^ table[(crc ^ d[i]!) & 255]!;
  return ~crc >>> 0;
}

/** Enough UTF-8 for part names; React Native's engine has not always had TextDecoder. */
function decodeUtf8(d: Uint8Array): string {
  let out = '';
  for (let i = 0; i < d.length;) {
    const b = d[i++]!, more = b < 128 ? 0 : b < 224 ? 1 : b < 240 ? 2 : 3;
    let cp = more ? b & (63 >> more) : b;
    for (let k = 0; k < more; k++) cp = (cp << 6) | (d[i++]! & 63);
    out += String.fromCodePoint(cp);
  }
  return out;
}
