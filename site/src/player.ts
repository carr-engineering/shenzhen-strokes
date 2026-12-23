import { createHanziAnimator, type HanziAnimator, type RecognitionStatus, type StrokeOrderProvider } from '@carr-engineering/shenzhen-strokes-web';
import { libraries, type Library } from './libraries.js';

export type Mode = 'play' | 'quiz';

const advice: Partial<Record<RecognitionStatus, string>> = {
  Reversed: 'Right stroke, wrong direction.', WrongStrokeOrder: 'That stroke comes later.', WrongStart: 'Start somewhere else.', WrongEnd: 'It should end somewhere else.',
  TooShort: 'Make it longer.', BadLength: 'Make it shorter.', OffPath: 'Follow the shape more closely.',
};

/** A character that plays or takes strokes, drawn by the library that is chosen. */
export function createPlayer(host: HTMLElement, provider: StrokeOrderProvider) {
  host.innerHTML = '<div class="stage"></div><div class="controls"><button type="button" data-mode="play">Watch</button><button type="button" data-mode="quiz">Practise</button><button type="button" data-hint hidden>Hint</button></div><p class="feedback" role="status"></p>';
  const stage = host.querySelector<HTMLElement>('.stage')!, feedback = host.querySelector<HTMLElement>('.feedback')!, hint = host.querySelector<HTMLButtonElement>('[data-hint]')!;
  const buttons = [...host.querySelectorAll<HTMLButtonElement>('[data-mode]')];
  let library: Library = 'web', character = '', mode: Mode = 'play', animator: HanziAnimator | null = null, frame: HTMLIFrameElement | null = null;

  const paint = () => {
    for (const button of buttons) button.setAttribute('aria-pressed', String(button.dataset.mode === mode));
    hint.hidden = !(library === 'web' && mode === 'quiz');
  };
  const begin = () => {
    if (!animator) return;
    const steps = animator.state()?.progress.length;
    if (mode === 'quiz') { animator.startQuiz(); feedback.textContent = steps === 1 ? 'Write its one stroke.' : `Write the first of ${steps} strokes.`; }
    else { animator.play(); feedback.textContent = ''; }
  };
  const run = async () => {
    paint();
    if (!character) return;
    if (library !== 'web') {
      const hash = `#c=${encodeURIComponent(character)}&mode=${mode}&n=${Date.now()}`;
      feedback.textContent = mode === 'quiz' ? 'Write the character in the square.' : '';
      if (frame?.contentWindow) { frame.contentWindow.location.hash = hash; return; }
      clear();
      const wait = Object.assign(document.createElement('p'), { className: 'wait', textContent: `Loading the ${libraries[library].name} version (${libraries[library].size})` });
      frame = Object.assign(document.createElement('iframe'), { src: `run/${library}/${hash}`, title: `${character}, drawn by the ${libraries[library].name} library` });
      stage.append(wait, frame);
      return;
    }
    if (!animator) {
      clear();
      const canvas = document.createElement('canvas');
      stage.append(canvas);
      animator = createHanziAnimator(canvas, {
        provider, maxCanvasSize: 1000,
        onLoadState: state => { feedback.textContent = state === 'error' ? 'The strokes could not be loaded. Check your connection and try again.' : ''; },
        onStrokeResult: result => {
          if (result.status === 'EmptyInput') return;
          const now = animator!.state()!;
          feedback.textContent = result.complete ? '' : result.accepted ? `Good. Stroke ${now.currentStroke + 1} of ${now.progress.length}.` : advice[result.status] ?? 'Try that stroke again.';
        },
        onComplete: ({ totalMistakes }) => { feedback.textContent = totalMistakes ? `Done, with ${totalMistakes} ${totalMistakes === 1 ? 'mistake' : 'mistakes'}.` : 'Done, with no mistakes.'; },
      });
    }
    const wanted = character;
    await animator.setCharacter(wanted);
    if (wanted === character && animator?.state()) begin();
  };
  const clear = () => { animator?.dispose(); animator = null; frame = null; stage.replaceChildren(); };

  for (const button of buttons) button.addEventListener('click', () => { mode = button.dataset.mode as Mode; paint(); if (library === 'web' && animator?.state()) begin(); else void run(); });
  hint.addEventListener('click', () => animator?.showHint());
  paint();
  return {
    show(next: { character?: string; library?: Library; mode?: Mode }) {
      if (next.library && next.library !== library) { clear(); library = next.library; }
      character = next.character ?? character; mode = next.mode ?? mode;
      void run();
    },
    get library() { return library; },
    clear,
  };
}
