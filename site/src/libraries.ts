/** What the site says about each library. `size` is what its demo downloads besides the strokes; build.mjs fills it in. */
declare const SIZES: Record<string, string>, VERSION: string;
export type Library = 'web' | 'react-native' | 'flutter' | 'kotlin';

export const libraries: Record<Library, { name: string; note: string; install: string; code: string; size: string }> = {
  web: {
    name: 'Web', size: '',
    note: 'TypeScript on a canvas, about 14 KB of code. A page that shows one character downloads about 140 KB of strokes, not the whole file.',
    install: 'npm install @carr-engineering/shenzhen-strokes-web @carr-engineering/shenzhen-strokes-data',
    code: `import { createHanziAnimator } from '@carr-engineering/shenzhen-strokes-web';

const hanzi = createHanziAnimator(canvas, {
  data: { url: '/strokes.hzp' }, // from @carr-engineering/shenzhen-strokes-data
  onComplete: ({ totalMistakes }) => console.log(totalMistakes),
});

await hanzi.setCharacter('永');
hanzi.play();      // watch
hanzi.startQuiz(); // or write it`,
  },
  'react-native': {
    name: 'React Native', size: SIZES['react-native']!,
    note: 'One component on react-native-svg. No native code of its own, so it also runs in Expo Go.',
    install: 'npm install @carr-engineering/shenzhen-strokes-react-native @carr-engineering/shenzhen-strokes-data react-native-svg',
    code: `import { HanziView, createStrokesProvider } from '@carr-engineering/shenzhen-strokes-react-native';

const strokes = createStrokesProvider(
  () => import('@carr-engineering/shenzhen-strokes-data/base64'),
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
    install: 'flutter pub add shenzhen_strokes',
    code: `import 'package:shenzhen_strokes/shenzhen_strokes.dart';

HanziView(
  '永',
  start: HanziStart.quiz, // or HanziStart.play
  onComplete: (mistakes, perStroke) => print(mistakes),
)`,
  },
  kotlin: {
    name: 'Kotlin', size: SIZES.kotlin!,
    note: 'Compose Multiplatform for Android, iOS, desktop and web. The parts without a user interface can be used alone.',
    install: `implementation("engineering.carr:shenzhen-strokes-compose:${VERSION}")
implementation("engineering.carr:shenzhen-strokes-bundled-data:${VERSION}")`,
    code: `val strokes = BundledStrokeOrderProvider(scope)
// Android: pass androidBundledDataSource(context.assets) too

HanziStrokePractice(
    character = "永",
    provider = strokes,
    onQuizComplete = { println(it.totalMistakes) },
)`,
  },
};
