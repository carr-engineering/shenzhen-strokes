import { forwardRef, memo, useCallback, useEffect, useId, useImperativeHandle, useMemo, useReducer, useRef, useState } from 'react';
import { View, type GestureResponderEvent, type StyleProp, type ViewStyle } from 'react-native';
import { ClipPath, Defs, G, Line, Path, Rect, Svg } from 'react-native-svg';
import {
  defaultLightStyle, linePath, linePrefix, outlinePath, strokeColor, StrokeSession,
  type AnimationOptions, type AnimatorStyle, type Point, type RecognitionOptions, type RecognitionResult, type SessionState, type Stroke, type StrokeOrder, type StrokeOrderProvider,
} from '@carr-engineering/shenzhen-strokes-core';

export type LoadState = 'loading' | 'missing' | 'loaded' | 'error';

export interface HanziViewProps {
  character: string;
  /** Create it once, outside your components, and share it: it keeps recent characters. */
  provider: StrokeOrderProvider;
  /** Width and height. */
  size?: number;
  padding?: number;
  /** What to do when a character has loaded. */
  start?: 'play' | 'quiz' | 'full' | 'none';
  showOutline?: boolean;
  colors?: Partial<AnimatorStyle>;
  /** Read when a character loads. */
  animation?: AnimationOptions;
  recognition?: RecognitionOptions;
  hintAfterMistakes?: number;
  style?: StyleProp<ViewStyle>;
  accessibilityLabel?: string;
  onLoadState?: (state: LoadState, error?: unknown) => void;
  onStateChange?: (state: SessionState | null) => void;
  onStrokeResult?: (result: RecognitionResult) => void;
  onComplete?: (summary: { totalMistakes: number; mistakesPerStroke: number[] }) => void;
}

export interface HanziViewHandle {
  play(): void; pause(): void; stepForward(): void; stepBackward(): void; revealAll(): void; reset(): void;
  startQuiz(): boolean; showHint(): void; state(): SessionState | null;
}

const HINT_MS = 520, FLASH_MS = 220;

/** Shows a character's strokes, plays them in order and lets the user practise them by finger. */
export const HanziView = forwardRef<HanziViewHandle, HanziViewProps>(function HanziView(props, ref) {
  const { character, provider, size = 280, padding = 12, start = 'play', showOutline = true, accessibilityLabel } = props;
  const colors = useMemo<AnimatorStyle>(() => ({ ...defaultLightStyle, ...props.colors }), [props.colors]);
  const latest = useRef(props);
  latest.current = props;
  const [order, setOrder] = useState<StrokeOrder | null>(null);
  const [, redraw] = useReducer((n: number) => n + 1, 0);
  const session = useRef<StrokeSession | null>(null);
  const trace = useRef<Point[]>([]);
  const clock = useRef({ frame: 0, base: null as number | null, hintFrom: 0, flashUntil: 0, touching: false });
  const id = useId().replace(/\W/g, '');

  const tick = useCallback((time: number) => {
    const c = clock.current, s = session.current;
    c.frame = 0;
    if (!s) return;
    const before = s.snapshot();
    if (before.playing) { c.base ??= time - before.elapsedMillis; s.advance(time - c.base); latest.current.onStateChange?.(s.snapshot()); }
    if (c.flashUntil && now() >= c.flashUntil) { c.flashUntil = 0; trace.current = []; }
    redraw();
    if (s.snapshot().playing || c.flashUntil || (before.hintVisible && now() < c.hintFrom + HINT_MS)) c.frame ||= requestAnimationFrame(tick);
  }, []);

  const changed = useCallback((hintBefore: boolean) => {
    const c = clock.current, state = session.current?.snapshot() ?? null;
    if (state?.hintVisible && !hintBefore) c.hintFrom = now();
    latest.current.onStateChange?.(state);
    redraw();
    if (session.current) c.frame ||= requestAnimationFrame(tick);
  }, [tick]);

  const act = useCallback(<T,>(work: (s: StrokeSession) => T): T | undefined => {
    const s = session.current;
    if (!s) return undefined;
    const hintBefore = s.snapshot().hintVisible;
    trace.current = []; clock.current.base = null; clock.current.flashUntil = 0; clock.current.touching = false;
    const result = work(s);
    changed(hintBefore);
    return result;
  }, [changed]);

  useEffect(() => {
    let current = true;
    session.current = null; trace.current = []; clock.current.base = null; clock.current.flashUntil = 0; clock.current.touching = false;
    setOrder(null);
    const tell = (state: LoadState, error?: unknown) => { if (current) latest.current.onLoadState?.(state, error); };
    tell('loading');
    provider.load(character).then(found => {
      if (!current) return;
      if (!found) { tell('missing'); return; }
      const { animation, recognition, hintAfterMistakes, start: first = 'play', showOutline: outline = true } = latest.current;
      const s = new StrokeSession(found, { animation, recognition, hintAfterMistakes });
      s.outlineVisible = outline;
      session.current = s;
      setOrder(found);
      tell('loaded');
      if (!current) return;
      act(it => { if (first === 'play') it.play(); else if (first === 'quiz') it.startQuiz(); else if (first === 'full') it.revealAll(); });
    }).catch(error => tell('error', error));
    return () => { current = false; if (clock.current.frame) cancelAnimationFrame(clock.current.frame); clock.current.frame = 0; };
  }, [character, provider, act]);

  useEffect(() => { if (session.current) { session.current.outlineVisible = showOutline; redraw(); } }, [showOutline]);

  useImperativeHandle(ref, () => ({
    play: () => { act(s => s.play()); }, pause: () => { act(s => s.pause()); },
    stepForward: () => { act(s => s.stepForward()); }, stepBackward: () => { act(s => s.stepBackward()); },
    revealAll: () => { act(s => s.revealAll()); }, reset: () => { act(s => s.reset()); },
    startQuiz: () => act(s => s.startQuiz()) ?? false, showHint: () => { act(s => s.showHint()); },
    state: () => session.current?.snapshot() ?? null,
  }), [act]);

  const drawing = () => { const s = session.current?.snapshot(); return s?.mode === 'Quiz' && !s.complete; };
  const scale = 1024 / Math.max(1, size - 2 * padding);
  const point = (e: GestureResponderEvent): Point => [(e.nativeEvent.locationX - padding) * scale, (e.nativeEvent.locationY - padding) * scale];
  const add = (e: GestureResponderEvent) => { const p = point(e); if (Number.isFinite(p[0]) && Number.isFinite(p[1])) trace.current = [...trace.current, p]; };
  const finish = () => {
    const s = session.current, c = clock.current;
    if (!s || !c.touching) return;
    c.touching = false;
    const before = s.snapshot(), result = s.submitStroke(trace.current), after = s.snapshot();
    if (result.accepted || result.status === 'EmptyInput') trace.current = []; else c.flashUntil = now() + FLASH_MS;
    latest.current.onStrokeResult?.(result);
    if (result.complete && !before.complete) latest.current.onComplete?.({ totalMistakes: after.totalMistakes, mistakesPerStroke: after.mistakesPerStroke });
    changed(before.hintVisible);
  };

  const state = order && session.current ? session.current.snapshot() : null;
  const hint = state?.mode === 'Quiz' && state.hintVisible ? Math.min(1, Math.max(0.001, (now() - clock.current.hintFrom) / HINT_MS)) : 0;
  const line = { stroke: colors.grid, strokeWidth: 2 * scale, strokeDasharray: [8 * scale, 5 * scale] };
  return (
    <View
      style={[{ width: size, height: size, backgroundColor: colors.background }, props.style]}
      accessible accessibilityRole="image" accessibilityLabel={accessibilityLabel ?? character}
      onStartShouldSetResponder={drawing} onMoveShouldSetResponder={drawing}
      onResponderGrant={e => { clock.current.touching = true; clock.current.flashUntil = 0; trace.current = []; add(e); redraw(); }}
      onResponderMove={e => { if (clock.current.touching) { add(e); redraw(); } }}
      onResponderRelease={e => { if (clock.current.touching) add(e); finish(); }}
      onResponderTerminate={() => { clock.current.touching = false; trace.current = []; redraw(); }}
      onResponderTerminationRequest={() => false}
    >
      {/* Touches must land on the View, so that their position is measured from its corner. */}
      <View pointerEvents="none">
        <Svg width={size} height={size} viewBox={`${-padding * scale} ${-padding * scale} ${size * scale} ${size * scale}`}>
          {colors.showGrid && <G>
            <Line x1={0} y1={0} x2={1024} y2={1024} {...line} /><Line x1={1024} y1={0} x2={0} y2={1024} {...line} />
            <Line x1={512} y1={0} x2={512} y2={1024} {...line} /><Line x1={0} y1={512} x2={1024} y2={512} {...line} />
          </G>}
          {order && state && order.strokes.map((stroke, i) => (
            <StrokeShape key={i} id={`${id}s${i}`} stroke={stroke} style={colors} color={strokeColor(colors, !!order.components, stroke)}
              outline={state.outlineVisible} progress={state.progress[i] ?? 0} hint={i === state.currentStroke ? hint : 0} />
          ))}
          {state?.complete && <Rect x={0} y={0} width={1024} height={1024} fill="none" stroke={colors.radical} strokeWidth={4 * scale} />}
          {trace.current.length > 1 && <Path d={linePath(trace.current)} fill="none" stroke={clock.current.flashUntil ? colors.error : colors.trace} strokeWidth={colors.traceWidth} strokeLinecap="round" strokeLinejoin="round" />}
        </Svg>
      </View>
    </View>
  );
});

interface ShapeProps { id: string; stroke: Stroke; style: AnimatorStyle; color: string; outline: boolean; progress: number; hint: number }

/** One stroke; only the one being drawn renders again on each frame. */
const StrokeShape = memo(function StrokeShape({ id, stroke, style, color, outline, progress, hint }: ShapeProps) {
  const d = useMemo(() => outlinePath(stroke), [stroke]);
  const pen = (share: number, ink: string) => (
    <Path d={linePath(linePrefix(stroke.median, share, style.medianStartExtension))} clipPath={`url(#${id})`} fill="none" stroke={ink} strokeWidth={style.revealWidth} strokeLinecap="round" strokeLinejoin="round" />
  );
  const partial = progress > 0 && progress < 1;
  return (
    <G>
      {outline && <Path d={d} fill={style.outline} />}
      {(partial || hint > 0) && <Defs><ClipPath id={id}><Path d={d} /></ClipPath></Defs>}
      {progress >= 1 ? <Path d={d} fill={color} /> : partial ? pen(progress, color) : null}
      {hint > 0 && pen(hint, style.hint)}
    </G>
  );
});

const now = () => (globalThis as { performance?: { now(): number } }).performance?.now() ?? Date.now();
