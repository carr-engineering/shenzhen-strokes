/** A point in a 1024 × 1024 box, y down. */
export type Point = readonly [x: number, y: number];

/**
 * One stroke. `commands`: 0 move (2 coordinates), 1 line (2), 2 quadratic (4), 3 cubic (6), 4 close (0);
 * all coordinates are absolute. `median` runs along the centre, in writing direction.
 */
export interface Stroke {
  readonly commands: readonly number[];
  readonly coordinates: readonly number[];
  readonly median: readonly Point[];
  readonly isRadical: boolean;
  /** Index into `StrokeOrder.components`. */
  readonly componentIndex: number | null;
}

export interface StrokeOrder {
  readonly character: string;
  readonly strokes: readonly Stroke[];
  /** The smallest parts, down to radicals. */
  readonly components: readonly string[] | null;
  readonly supportsPractice: boolean;
}

export interface StrokeChild { readonly label: string; readonly operator: string | null }

/** One part of a character, with the parts it is made of in turn. */
export interface CharacterPart {
  /** A character; or a layout such as `⿱𭕄凶` for a group that is no character by itself; or `&…;` for the few parts Unicode lacks. */
  readonly label: string;
  /** How `children` are placed, such as ⿰, or null for a smallest part. */
  readonly operator: string | null;
  /** Indexes into the whole character's strokes. Empty below a part written with more or fewer strokes here than alone. */
  readonly strokes: readonly number[];
  readonly children: readonly CharacterPart[];
}

/** A character from a stroke pack, which also knows its direct children: 氵 and 工 for 江. */
export interface PackedCharacter extends StrokeOrder {
  /** Layout of the direct children, such as ⿰, or null for a single shape. */
  readonly operator: string | null;
  readonly children: readonly StrokeChild[];
  /** For each stroke, its index in `children`. */
  readonly childOfStroke: readonly number[];
}

export interface StrokeOrderProvider { load(character: string, signal?: AbortSignal): Promise<StrokeOrder | null> }

export interface AnimationOptions {
  strokeDurationMillis?: number; minStrokeDurationMillis?: number; maxStrokeDurationMillis?: number; speedMultiplier?: number;
  strokeSpeedViewportUnitsPerSecond?: number; delayBetweenStrokesMillis?: number; loop?: boolean;
}

/** Distances are in glyph units (the box is 1024 wide). A `leniency` above 1 accepts looser strokes. */
export interface RecognitionOptions {
  leniency?: number; startTolerance?: number; endTolerance?: number; averageDistanceTolerance?: number; outlineVisibleDistanceMultiplier?: number;
  maxDistanceTolerance?: number; coverageDistanceTolerance?: number; minCoverage?: number; minLengthRatio?: number; maxLengthRatio?: number;
  frechetTolerance?: number; sampleCount?: number; laterStrokeDistanceAdvantage?: number;
}

export interface SessionOptions { animation?: AnimationOptions; recognition?: RecognitionOptions; hintAfterMistakes?: number }

export type RecognitionStatus = 'Accepted' | 'EmptyInput' | 'MissingExpectedMedian' | 'TooShort' | 'Reversed' | 'WrongStart' | 'WrongEnd' | 'WrongStrokeOrder' | 'BadLength' | 'OffPath';

export interface SessionState {
  mode: 'Idle' | 'Animating' | 'Quiz'; playing: boolean; supportsPractice: boolean; elapsedMillis: number; currentStroke: number;
  /** 0 to 1 for each stroke. */
  progress: number[];
  outlineVisible: boolean; hintVisible: boolean; complete: boolean; totalMistakes: number; mistakesPerStroke: number[];
}

export interface RecognitionResult { accepted: boolean; status: RecognitionStatus; complete: boolean; hintVisible: boolean; totalMistakes: number }
