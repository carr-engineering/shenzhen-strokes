import type { Point, RecognitionOptions, RecognitionStatus, StrokeOrder } from './types.js';

/** Ported from StrokeRecognizer.kt and StrokeGeometry.kt; test/session.test.mjs compares the two. */
export type RecognitionConfig = Required<RecognitionOptions>;
export interface Match { status: RecognitionStatus; averageDistance: number }

const defaults: RecognitionConfig = {
  leniency: 1, startTolerance: 250, endTolerance: 250, averageDistanceTolerance: 350, outlineVisibleDistanceMultiplier: 0.5, maxDistanceTolerance: 260,
  coverageDistanceTolerance: 150, minCoverage: 0.6, minLengthRatio: 0.35, maxLengthRatio: 2.35, frechetTolerance: 0.4, sampleCount: 30, laterStrokeDistanceAdvantage: 8,
};

export function recognitionConfig(options: RecognitionOptions = {}): RecognitionConfig {
  const c = { ...defaults };
  for (const key of Object.keys(defaults) as (keyof RecognitionConfig)[]) if (options[key] !== undefined) c[key] = options[key]!;
  if (!Object.values(c).every(v => Number.isFinite(v) && v >= 0)) throw new RangeError('Recognition options must be finite and non-negative');
  if (!(c.leniency > 0 && c.outlineVisibleDistanceMultiplier > 0 && c.minCoverage <= 1 && c.minLengthRatio > 0 && c.maxLengthRatio >= c.minLengthRatio)) throw new RangeError('Invalid recognition options');
  if (!Number.isInteger(c.sampleCount) || c.sampleCount < 8 || c.sampleCount > 512) throw new RangeError('sampleCount must be a whole number from 8 to 512');
  return c;
}

/** Matches a trace against one stroke; also notices strokes drawn backwards or out of order. */
export function recognize(trace: readonly Point[], order: StrokeOrder, index: number, outlineVisible: boolean, config: RecognitionConfig): Match {
  const expected = order.strokes[index];
  if (!expected) return { status: 'MissingExpectedMedian', averageDistance: Infinity };
  const input = distinct(trace);
  const result = match(input, distinct(expected.median), outlineVisible, config);
  if (result.status === 'EmptyInput' || result.status === 'MissingExpectedMedian') return result;
  if (result.status !== 'Accepted') {
    const backwards = match([...input].reverse(), distinct(expected.median), outlineVisible, config);
    return backwards.status === 'Accepted' ? { ...result, status: 'Reversed' } : result;
  }
  for (const later of order.strokes.slice(index + 1)) {
    const other = match(input, distinct(later.median), outlineVisible, config);
    if (other.status === 'Accepted' && other.averageDistance + config.laterStrokeDistanceAdvantage < result.averageDistance) return { ...result, status: 'WrongStrokeOrder' };
  }
  return result;
}

function match(input: readonly Point[], expected: readonly Point[], outlineVisible: boolean, c: RecognitionConfig): Match {
  const no = (status: RecognitionStatus): Match => ({ status, averageDistance: Infinity });
  if (input.length < 2) return no('EmptyInput');
  if (expected.length < 2) return no('MissingExpectedMedian');
  const inputLength = polylineLength(input), expectedLength = polylineLength(expected);
  if (inputLength <= 0 || expectedLength <= 0) return no('TooShort');
  if (distance(input[0]!, expected[0]!) > c.startTolerance * c.leniency) return no('WrongStart');
  if (distance(input[input.length - 1]!, expected[expected.length - 1]!) > c.endTolerance * c.leniency) return no('WrongEnd');
  if ((inputLength + 25) / (expectedLength + 25) * c.leniency < c.minLengthRatio) return no('TooShort');
  if (inputLength / expectedLength > c.maxLengthRatio * c.leniency) return no('BadLength');
  const inputSamples = resample(input, c.sampleCount), expectedSamples = resample(expected, c.sampleCount);
  const distances = inputSamples.map(p => distanceToPolyline(p, expectedSamples));
  const averageDistance = average(distances);
  const coverage = expectedSamples.filter(p => distanceToPolyline(p, inputSamples) <= c.coverageDistanceTolerance * c.leniency).length / expectedSamples.length;
  const accepted = averageDistance <= c.averageDistanceTolerance * (outlineVisible ? c.outlineVisibleDistanceMultiplier : 1) * c.leniency
    && Math.max(...distances) <= c.maxDistanceTolerance * c.leniency
    && coverage >= c.minCoverage / Math.max(c.leniency, 1)
    && directionSimilarity(input, expected) > 0
    && shapeDistance(input, expected) <= c.frechetTolerance * c.leniency;
  return { status: accepted ? 'Accepted' : 'OffPath', averageDistance };
}

export const distance = (a: Point, b: Point) => Math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2);
const average = (values: number[]) => values.reduce((a, b) => a + b, 0) / values.length;
const along = (a: Point, b: Point, t: number): Point => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];

export function polylineLength(points: readonly Point[]): number {
  let total = 0;
  for (let i = 1; i < points.length; i++) total += distance(points[i - 1]!, points[i]!);
  return total;
}

function distinct(points: readonly Point[]): Point[] {
  const out: Point[] = [];
  for (const p of points) if (!out.length || distance(out[out.length - 1]!, p) > 1) out.push(p);
  return out;
}

function resample(points: readonly Point[], count: number): Point[] {
  const at = [0];
  for (let i = 1; i < points.length; i++) at.push(at[i - 1]! + distance(points[i - 1]!, points[i]!));
  const total = at[at.length - 1]!;
  let k = 1;
  return Array.from({ length: count }, (_, i) => {
    const target = i === count - 1 ? total : total / (count - 1) * i;
    while (k < at.length - 1 && at[k]! < target) k++;
    const from = at[k - 1]!, size = at[k]! - from;
    return size === 0 ? points[k]! : along(points[k - 1]!, points[k]!, Math.min(1, Math.max(0, (target - from) / size)));
  });
}

function distanceToPolyline(p: Point, line: readonly Point[]): number {
  let best = Infinity;
  for (let i = 1; i < line.length; i++) {
    const a = line[i - 1]!, b = line[i]!, dx = b[0] - a[0], dy = b[1] - a[1], square = dx * dx + dy * dy;
    const t = square <= 0 ? 0 : Math.min(1, Math.max(0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / square));
    best = Math.min(best, distance(p, [a[0] + dx * t, a[1] + dy * t]));
  }
  return best;
}

function directionSimilarity(input: readonly Point[], expected: readonly Point[]): number {
  const steps = (points: readonly Point[]) => points.slice(1).map((p, i): Point => {
    const from = points[i]!, l = distance(p, from);
    return [(p[0] - from[0]) / l, (p[1] - from[1]) / l];
  });
  const wanted = steps(expected);
  return average(steps(input).map(a => Math.max(...wanted.map(b => a[0] * b[0] + a[1] * b[1]))));
}

function shapeDistance(input: readonly Point[], expected: readonly Point[]): number {
  const a = normalize(input), b = normalize(expected);
  return Math.min(...[Math.PI / 16, Math.PI / 32, 0, -Math.PI / 32, -Math.PI / 16].map(angle => {
    const cos = Math.cos(angle), sin = Math.sin(angle);
    return frechet(a, b.map(([x, y]) => [cos * x - sin * y, sin * x + cos * y]));
  }));
}

function normalize(points: readonly Point[]): Point[] {
  const sampled = resample(points, 30), mx = average(sampled.map(p => p[0])), my = average(sampled.map(p => p[1]));
  const moved = sampled.map(([x, y]): Point => [x - mx, y - my]), first = moved[0]!, last = moved[moved.length - 1]!;
  const scale = Math.sqrt((first[0] ** 2 + first[1] ** 2 + last[0] ** 2 + last[1] ** 2) / 2);
  return scale <= 0.0001 ? moved : moved.map(([x, y]) => [x / scale, y / scale]);
}

function frechet(a: readonly Point[], b: readonly Point[]): number {
  let row: number[] = [];
  a.forEach((p, i) => {
    const above = row;
    row = [];
    b.forEach((q, j) => {
      const before = i === 0 ? (j === 0 ? 0 : row[j - 1]!) : j === 0 ? above[0]! : Math.min(above[j]!, above[j - 1]!, row[j - 1]!);
      row.push(Math.max(before, distance(p, q)));
    });
  });
  return row[row.length - 1]!;
}
