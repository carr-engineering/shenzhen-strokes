import type { AnimationOptions, AnimatorStyle, PackProviderOptions, RecognitionOptions, RecognitionResult, SessionState, StrokeOrderProvider } from '@carr-engineering/shenzhen-strokes-core';

export interface AnimatorLabels { canvas: string; play: string; pause: string; previous: string; next: string; reveal: string; reset: string; quiz: string; hint: string; outline: string; loading: string; missing: string; error: string; retry: string; ready: string; complete: string; accepted: string; tryAgain: string; practiceUnavailable: string }
export interface AnimatorOptions {
  character?: string; provider?: StrokeOrderProvider; data?: PackProviderOptions; style?: Partial<AnimatorStyle>; labels?: Partial<AnimatorLabels>;
  maxCanvasSize?: number; padding?: number; controlMinSize?: number; controlHorizontalGap?: number; controlVerticalGap?: number; canvasControlGap?: number; hintAfterMistakes?: number; animation?: AnimationOptions; recognition?: RecognitionOptions;
  onStateChange?: (state: SessionState | null) => void; onLoadState?: (state: 'loading' | 'missing' | 'loaded' | 'error', error?: unknown) => void;
  onStrokeResult?: (result: RecognitionResult) => void; onComplete?: (summary: { totalMistakes: number; mistakesPerStroke: number[] }) => void;
}
export interface HanziAnimator {
  setCharacter(character: string): Promise<void>; updateOptions(options: Partial<AnimatorOptions>): void; state(): SessionState | null;
  play(): void; pause(): void; stepForward(): void; stepBackward(): void; revealAll(): void; reset(): void; startQuiz(): void; showHint(): void; setOutline(visible: boolean): void; dispose(): void;
}
export interface HanziPractice extends HanziAnimator { readonly element: HTMLElement; readonly canvas: HTMLCanvasElement }
