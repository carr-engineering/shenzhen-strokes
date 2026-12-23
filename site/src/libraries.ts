/** What the site says about each library. `size` is what its demo downloads besides the strokes; build.mjs fills it in. */
declare const SIZES: Record<string, string>;
export type Library = 'web' | 'react-native' | 'flutter' | 'kotlin';

export const libraries: Record<Library, { name: string; note: string; install: string; code: string; size: string }> = {
  web: {
    name: 'Web', size: '',
    note: 'TypeScript on a canvas, about 14 KB of code. A page that shows one character downloads about 140 KB of strokes, not the whole file.',
    install: 'npm install @hanzi-animator/canvas @hanzi-animator/strokes',
    code: `import { createHanziAnimator } from '@hanzi-animator/canvas';

const hanzi = createHanziAnimator(canvas, {
  data: { url: '/strokes.hzp' }, // from @hanzi-animator/strokes
  onComplete: ({ totalMistakes }) => console.log(totalMistakes),
});

await hanzi.setCharacter('永');
hanzi.play();      // watch
hanzi.startQuiz(); // or write it`,
  },
  'react-native': {
    name: 'React Native', size: SIZES['react-native']!,
    note: 'One component on react-native-svg. No native code of its own, so it also runs in Expo Go.',
    install: 'npm install @hanzi-animator/react-native @hanzi-animator/strokes react-native-svg',
    code: `import { HanziView, createStrokesProvider } from '@hanzi-animator/react-native';

const strokes = createStrokesProvider(
  () => import('@hanzi-animator/strokes/base64'),
);

<HanziView
  character="永"
  provider={strokes}
  start="quiz" // or "play"
  onComplete={({ totalMistakes }) => console.log(totalMistakes)}
/>`,
  },
  flutter: {
    name: 'Flutter', size: SIZES.flutter!,
    note: 'One widget in plain Dart. The strokes come with the package.',
    install: 'flutter pub add hanzi_animator',
    code: `import 'package:hanzi_animator/hanzi_animator.dart';

HanziView(
  '永',
  start: HanziStart.quiz, // or HanziStart.play
  onComplete: (mistakes, perStroke) => print(mistakes),
)`,
  },
  kotlin: {
    name: 'Kotlin', size: SIZES.kotlin!,
    note: 'Compose Multiplatform for Android, iOS, desktop and web. The parts without a user interface can be used alone.',
    install: `implementation("engineering.carr:shenzhen-hanzi-animator-compose:0.1.0")
implementation("engineering.carr:shenzhen-hanzi-animator-bundled-data:0.1.0")`,
    code: `val strokes = BundledStrokeOrderProvider(scope)
// Android: pass androidBundledDataSource(context.assets) too

HanziStrokePractice(
    character = "永",
    provider = strokes,
    onQuizComplete = { println(it.totalMistakes) },
)`,
  },
};
