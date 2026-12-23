# @hanzi-animator/react-native

Chinese stroke order animation and handwriting practice for React Native. It draws with `react-native-svg` and has no
native code of its own. [Try it](https://szstrokes.carr.engineering).

```sh
npm install @hanzi-animator/react-native @hanzi-animator/strokes react-native-svg
```

```tsx
import { HanziView, createStrokesProvider } from '@hanzi-animator/react-native';

// Once, outside your components. The strokes are in your app, so it works offline.
const strokes = createStrokesProvider(() => import('@hanzi-animator/strokes/base64'));

<HanziView
  character="永"
  provider={strokes}
  size={280}
  start="quiz"          // "play", "quiz" or "none"
  onComplete={({ totalMistakes }) => console.log(totalMistakes)}
/>
```

A ref gives you `play`, `pause`, `stepForward`, `stepBackward`, `revealAll`, `reset`, `startQuiz`, `showHint` and `state`.
Other props: `padding`, `showOutline`, `colors`, `animation`, `recognition`, `hintAfterMistakes`, `onLoadState`,
`onStrokeResult`. Needs React Native 0.72 or later and React 18 or later.

Code: MIT. The drawings are under the Arphic Public License; show it in your app's licence screen.
