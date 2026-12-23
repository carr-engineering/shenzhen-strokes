import type { Point, Stroke, StrokeOrder } from './types.js';

const LETTERS = 'MLQCZ', SIZES = [2, 2, 4, 6, 0];
const round = (v: number) => Math.round(v * 100) / 100;

/** The outline as SVG path data, in the 1024 box. `flip` turns y up around 900, as Hanzi Writer stores it. */
export function outlinePath(stroke: Stroke, flip = false): string {
  let at = 0;
  return stroke.commands.map(command => {
    const size = SIZES[command]!, values = stroke.coordinates.slice(at, at += size);
    return LETTERS[command]! + values.map((v, i) => round(flip && i % 2 ? 900 - v : v)).join(' ');
  }).join('');
}

/** The first part of a line, `progress` from 0 to 1. `before` lengthens its start, so that a wide pen covers the tip. */
export function linePrefix(points: readonly Point[], progress: number, before = 0): Point[] {
  if (points.length < 2 || !(progress > 0)) return [];
  const [a, b] = [points[0]!, points[1]!], first = Math.hypot(b[0] - a[0], b[1] - a[1]);
  const line = before && first ? [[a[0] - (b[0] - a[0]) / first * before, a[1] - (b[1] - a[1]) / first * before] as const, ...points] : points;
  let left = 0;
  for (let i = 1; i < line.length; i++) left += Math.hypot(line[i]![0] - line[i - 1]![0], line[i]![1] - line[i - 1]![1]);
  left *= Math.min(1, progress);
  const out: Point[] = [line[0]!];
  for (let i = 1; i < line.length; i++) {
    const from = line[i - 1]!, to = line[i]!, size = Math.hypot(to[0] - from[0], to[1] - from[1]);
    if (left >= size) { out.push(to); left -= size; continue; }
    const t = size ? left / size : 0;
    out.push([from[0] + (to[0] - from[0]) * t, from[1] + (to[1] - from[1]) * t]);
    break;
  }
  return out;
}

export const linePath = (points: readonly Point[]): string => points.map((p, i) => `${i ? 'L' : 'M'}${round(p[0])} ${round(p[1])}`).join('');

export interface HanziWriterCharacter { strokes: string[]; medians: [number, number][][]; radStrokes: number[] }

/** The same character in the JSON shape that Hanzi Writer's `charDataLoader` expects. */
export function toHanziWriter(order: StrokeOrder): HanziWriterCharacter {
  return {
    strokes: order.strokes.map(s => outlinePath(s, true)),
    medians: order.strokes.map(s => s.median.map(([x, y]) => [round(x), round(900 - y)])),
    radStrokes: order.strokes.flatMap((s, i) => s.isRadical ? [i] : []),
  };
}
