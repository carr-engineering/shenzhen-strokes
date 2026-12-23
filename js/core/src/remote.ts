import { readHead, StrokePack, type Range } from './pack.js';
import type { CharacterPart, PackedCharacter } from './types.js';

export interface PackProviderOptions {
  /** Address of strokes.hzp. Use one that changes with the data, such as strokes.hzp?v=2: a page must not mix two versions. */
  url?: string | URL;
  /** Or the bytes themselves, or a function that gets them (called once, on first use). */
  bytes?: Uint8Array | (() => Promise<Uint8Array>);
  /** Fetch only the pieces a character needs (default), or the whole file once with `false`. Falls back by itself. */
  partial?: boolean;
  /** How many characters stay decoded. */
  keep?: number;
  fetch?: typeof fetch;
}

export interface PackProvider {
  load(character: string, signal?: AbortSignal): Promise<PackedCharacter | null>;
  /** The first character taken apart level by level, down to its smallest parts, or null if there is no drawing. */
  parts(character: string): Promise<CharacterPart | null>;
  characters(): Promise<string[]>;
}

interface Source { need: (ranges: readonly Range[]) => Promise<void>; pack: StrokePack }

const PAGE = 4096, FIRST = 34 * PAGE, MAX_SIZE = 64 * 1024 * 1024;
class Missing extends Error { constructor(readonly ranges: readonly Range[]) { super('Pack range not loaded'); } }

/** Reads characters from a stroke pack: about 140 KB for the first one, then a few KB each, where the server supports ranges. */
export function createPackProvider(options: PackProviderOptions = {}): PackProvider {
  const { bytes, partial = true, keep = 64 } = options;
  const url = options.url ?? './strokes.hzp', get = options.fetch ?? ((input, init) => fetch(input, init));
  const recent = new Map<string, PackedCharacter>();
  let opening: Promise<Source> | null = null, changes = 0;

  const open = () => {
    if (opening) return opening;
    const mine: Promise<Source> = read().catch(error => { if (opening === mine) opening = null; throw error; });
    return opening = mine;
  };
  const read = async (): Promise<Source> => {
    const all = (data: Uint8Array): Source => ({ pack: new StrokePack(data), need: async () => {} });
    if (bytes) return all(typeof bytes === 'function' ? await bytes() : bytes);
    if (partial && changes < 2) { const source = await openPartial(url, get); if (source) return source; }
    return all(await body(await get(url)));
  };

  /** The file was replaced while we read it: start again with the new one, and in one piece if that happens twice. */
  const again = (error: unknown) => { if (!(error instanceof Changed) || changes >= 2) throw error; changes++; opening = null; };

  const run = async <T>(work: (pack: StrokePack) => T): Promise<T> => {
    for (;;) {
      const mine = open();
      try {
        const source = await mine;
        for (;;) {
          try { return work(source.pack); } catch (error) {
            if (!(error instanceof Missing)) throw error;
            await source.need(error.ranges);
          }
        }
      } catch (error) { if (opening !== null && opening !== mine) continue; again(error); }
    }
  };
  return {
    async load(text, signal) {
      const character = Array.from(text.trim())[0];
      if (!character) return null;
      stopIfAborted(signal);
      const known = recent.get(character);
      if (known) { recent.delete(character); recent.set(character, known); return known; }
      const found = await abortable(run(pack => pack.read(character)), signal);
      if (found && keep > 0) {
        recent.set(character, found);
        if (recent.size > keep) recent.delete(recent.keys().next().value!);
      }
      return found;
    },
    parts: async text => { const character = Array.from(text.trim())[0]; return character ? run(pack => pack.parts(character)) : null; },
    characters: () => run(pack => pack.characters()),
  };
}

class Changed extends Error {}

/** Null when the server does not answer ranges in a way we can use; the caller then loads the whole file. */
async function openPartial(url: string | URL, get: typeof fetch): Promise<Source | null> {
  const ask = (from: number, to: number) => get(url, { headers: { Range: `bytes=${from}-${to - 1}` } });
  const first = await ask(0, FIRST);
  const size = Number(/^bytes 0-\d+\/(\d+)$/.exec(first.headers.get('Content-Range') ?? '')?.[1]);
  if (first.status === 200) { const data = await body(first); return { pack: new StrokePack(data), need: async () => {} }; }
  if (first.status !== 206 || !Number.isSafeInteger(size) || size <= FIRST || size > MAX_SIZE) return null;
  const version = first.headers.get('ETag') ?? first.headers.get('Last-Modified');
  const data = new Uint8Array(size), here = new Uint8Array(Math.ceil(size / PAGE));
  const put = (from: number, piece: Uint8Array) => { data.set(piece, from); here.fill(1, from / PAGE, Math.ceil((from + piece.length) / PAGE)); };
  put(0, await body(first, FIRST));

  const pending = new Map<number, Promise<void>>();
  const need = async (ranges: readonly Range[]) => {
    const pages = new Set<number>();
    for (const [from, to] of ranges) for (let p = Math.floor(from / PAGE); p * PAGE < to; p++) if (!here[p]) pages.add(p);
    const fresh = [...pages].filter(p => !pending.has(p)).sort((a, b) => a - b);
    for (let i = 0; i < fresh.length;) {
      let j = i + 1;
      while (j < fresh.length && fresh[j] === fresh[j - 1]! + 1) j++;
      const run = fresh.slice(i, j), from = run[0]! * PAGE, to = Math.min(size, (run[run.length - 1]! + 1) * PAGE);
      const work = (async () => {
        const answer = await ask(from, to);
        const same = answer.headers.get('Content-Range') === `bytes ${from}-${to - 1}/${size}` && (answer.headers.get('ETag') ?? answer.headers.get('Last-Modified')) === version;
        if (answer.status === 200 || answer.status === 416 || (answer.status === 206 && !same)) throw new Changed('Stroke data changed on the server');
        put(from, await body(answer, to - from));
      })().finally(() => run.forEach(p => pending.delete(p)));
      run.forEach(p => pending.set(p, work));
      i = j;
    }
    await Promise.all([...pages].map(p => pending.get(p)));
  };
  const require = (ranges: readonly Range[]) => {
    const missing = ranges.filter(([from, to]) => { for (let p = Math.floor(from / PAGE); p * PAGE < to; p++) if (!here[p]) return true; return false; });
    if (missing.length) throw new Missing(missing);
  };
  readHead(data);
  for (;;) {
    try { return { pack: new StrokePack(data, require), need }; } catch (error) {
      if (!(error instanceof Missing)) throw error;
      await need(error.ranges);
    }
  }
}

async function body(response: Response, expected?: number): Promise<Uint8Array> {
  if (!response.ok) throw new Error(`Stroke data request failed (${response.status})`);
  const data = new Uint8Array(await response.arrayBuffer());
  if (data.length > MAX_SIZE || (expected !== undefined && data.length !== expected)) throw new Error('Stroke data has the wrong length');
  return data;
}

function aborted(): Error { const error = new Error('Load cancelled'); error.name = 'AbortError'; return error; }
function stopIfAborted(signal?: AbortSignal) { if (signal?.aborted) throw aborted(); }
/** Cancels one caller's wait; the download carries on for others and for next time. */
function abortable<T>(work: Promise<T>, signal?: AbortSignal): Promise<T> {
  if (!signal) return work;
  return new Promise((resolve, reject) => {
    const stop = () => reject(aborted());
    signal.addEventListener('abort', stop, { once: true });
    work.then(resolve, reject).finally(() => signal.removeEventListener('abort', stop));
    if (signal.aborted) stop();
  });
}
