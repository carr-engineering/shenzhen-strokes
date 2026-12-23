import { distance, polylineLength, recognitionConfig, recognize } from './recognizer.js';
import type { AnimationOptions, Point, RecognitionResult, SessionOptions, SessionState, StrokeOrder } from './types.js';

/**
 * Playback, stepping and practice for one character, ported from StrokeSession.kt. Holds no timer and draws nothing:
 * the host calls `advance` with its clock and redraws from `snapshot`.
 */
export class StrokeSession {
  private readonly starts: number[] = [];
  private readonly durations: number[];
  private readonly total: number;
  private readonly loop: boolean;
  private readonly recognition;
  private readonly hintAfterMistakes: number;
  private mode: SessionState['mode'] = 'Idle';
  private playing = false;
  private elapsed = 0;
  private revealed = 0;
  private current = 0;
  private mistakes: number[] = [];
  private mistakesHere = 0;
  private hint = false;
  private complete = false;
  outlineVisible = true;

  constructor(readonly order: StrokeOrder, options: SessionOptions = {}) {
    checkOrder(order);
    this.recognition = recognitionConfig(options.recognition);
    this.hintAfterMistakes = options.hintAfterMistakes ?? 2;
    if (!Number.isInteger(this.hintAfterMistakes) || this.hintAfterMistakes <= 0) throw new RangeError('hintAfterMistakes must be a positive integer');
    const { durations, delay, loop } = timing(order, options.animation);
    this.durations = durations; this.loop = loop;
    let at = 0;
    for (const duration of durations) { this.starts.push(at); at += duration + delay; }
    this.total = Math.max(0, at - delay);
    this.clear();
  }

  snapshot(): SessionState {
    const n = this.order.strokes.length, done = this.mode === 'Quiz' ? (this.complete ? n : this.current) : this.revealed;
    return {
      mode: this.mode, playing: this.playing, supportsPractice: this.order.supportsPractice, elapsedMillis: this.elapsed, currentStroke: this.current,
      progress: this.mode === 'Animating' ? this.frame() : this.order.strokes.map((_, i) => i < done ? 1 : 0),
      outlineVisible: this.outlineVisible, hintVisible: this.hint, complete: this.complete,
      totalMistakes: this.mistakes.reduce((a, b) => a + b, 0), mistakesPerStroke: this.complete ? [...this.mistakes] : [],
    };
  }

  /** Starts, or carries on after `pause`. */
  play(): void {
    if (!this.order.strokes.length) return;
    const elapsed = this.mode === 'Animating' ? this.elapsed : 0;
    this.clear(); this.mode = 'Animating'; this.playing = true; this.elapsed = elapsed;
  }
  pause(): void { this.playing = false; }
  /** `elapsedMillis` counts from the start of playback, including the time before a pause. */
  advance(elapsedMillis: number): void {
    if (!this.playing || !Number.isFinite(elapsedMillis)) return;
    this.elapsed = Math.max(0, Math.trunc(elapsedMillis));
    if (!this.loop && this.elapsed >= this.total) this.revealAll();
  }
  stepForward(): void { this.reveal(this.revealed + 1); }
  stepBackward(): void { this.reveal(this.revealed - 1); }
  revealAll(): void { this.reveal(this.order.strokes.length); }
  reset(): void { this.reveal(0); }

  /** Returns false when the character has no usable centre lines to compare with. */
  startQuiz(): boolean {
    this.reset();
    if (this.order.supportsPractice) this.mode = 'Quiz';
    return this.order.supportsPractice;
  }
  showHint(): void { if (this.mode === 'Quiz' && !this.complete) this.hint = true; }

  /** Takes one drawn stroke in glyph units (1024 box, y down). */
  submitStroke(trace: readonly Point[]): RecognitionResult {
    if (this.mode !== 'Quiz' || this.complete) return this.result('EmptyInput');
    if (!trace.every(p => Number.isFinite(p[0]) && Number.isFinite(p[1]))) throw new RangeError('Trace points must be finite');
    const { status } = recognize(trace, this.order, this.current, this.outlineVisible, this.recognition);
    if (status === 'Accepted') {
      this.mistakesHere = 0; this.hint = false;
      if (this.current === this.order.strokes.length - 1) this.complete = true; else this.current++;
    } else if (status !== 'EmptyInput' && status !== 'MissingExpectedMedian') {
      this.mistakes[this.current]!++;
      if (++this.mistakesHere >= this.hintAfterMistakes) this.hint = true;
    }
    return this.result(status);
  }

  private result(status: RecognitionResult['status']): RecognitionResult {
    return { accepted: status === 'Accepted', status, complete: this.complete, hintVisible: this.hint, totalMistakes: this.mistakes.reduce((a, b) => a + b, 0) };
  }
  private frame(): number[] {
    const at = this.loop && this.total > 0 ? this.elapsed % this.total : this.elapsed;
    return this.durations.map((duration, i) => Math.min(1, Math.max(0, (at - this.starts[i]!) / duration)));
  }
  private reveal(count: number): void { this.clear(); this.revealed = Math.min(this.order.strokes.length, Math.max(0, count)); }
  private clear(): void {
    this.mode = 'Idle'; this.playing = false; this.elapsed = 0; this.revealed = 0; this.current = 0;
    this.mistakes = this.order.strokes.map(() => 0); this.mistakesHere = 0; this.hint = false; this.complete = false;
  }
}

function timing(order: StrokeOrder, o: AnimationOptions = {}) {
  const least = o.minStrokeDurationMillis ?? 280, most = o.maxStrokeDurationMillis ?? 850, speed = o.speedMultiplier ?? 1, delay = o.delayBetweenStrokesMillis ?? 120;
  const fixed = o.strokeDurationMillis, pace = o.strokeSpeedViewportUnitsPerSecond;
  const positive = (v: number) => Number.isFinite(v) && v > 0;
  if (!positive(least) || !positive(most) || most < least || !positive(speed) || !Number.isFinite(delay) || delay < 0
    || (fixed !== undefined && !positive(fixed)) || (pace !== undefined && !positive(pace))) throw new RangeError('Invalid animation options');
  const durations = order.strokes.map(stroke => {
    if (fixed !== undefined) return fixed;
    const length = polylineLength(stroke.median);
    const wanted = pace === undefined ? (length + 600) / (3 * speed) : length > 0 ? length / pace * 1000 : least;
    return Math.min(most, Math.max(least, Math.round(wanted)));
  });
  return { durations, delay, loop: o.loop ?? false };
}

const SIZES = [2, 2, 4, 6, 0];

/** Characters may come from the application, so nothing about their shape is taken for granted. */
export function checkOrder(order: StrokeOrder): void {
  const fail = (what: string): never => { throw new TypeError(`Invalid stroke order: ${what}`); };
  if (typeof order.character !== 'string' || !order.character.trim()) fail('character');
  const parts = order.components;
  if (parts !== null && !(Array.isArray(parts) && parts.length <= 1024 && parts.every(p => typeof p === 'string' && p.trim()))) fail('components');
  if (!Array.isArray(order.strokes) || !order.strokes.length || order.strokes.length > 1024) fail('strokes');
  for (const s of order.strokes) {
    if (!Array.isArray(s.commands) || s.commands.length > 65536 || !Array.isArray(s.coordinates) || !Array.isArray(s.median) || s.median.length > 65536) fail('stroke');
    let wanted = 0;
    for (const c of s.commands) { const size = SIZES[c]; if (size === undefined) fail('command'); wanted += size!; }
    if (s.commands.length && s.commands[0] !== 0) fail('outline must start with a move');
    if (wanted !== s.coordinates.length || !s.coordinates.every(Number.isFinite)) fail('coordinates');
    if (!s.median.every((p: Point) => Number.isFinite(p[0]) && Number.isFinite(p[1]))) fail('median');
    if (s.componentIndex !== null && !(Number.isInteger(s.componentIndex) && s.componentIndex >= 0 && parts && s.componentIndex < parts.length)) fail('component index');
  }
  if (order.supportsPractice && !order.strokes.every(s => s.median.some((p: Point) => distance(p, s.median[0]!) > 1))) fail('supportsPractice without centre lines');
}
