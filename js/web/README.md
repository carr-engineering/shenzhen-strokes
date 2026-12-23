# @carr-engineering/shenzhen-strokes-web

Chinese stroke order animation and handwriting practice on a canvas, for any website. About 14 KB of code.
[Try it](https://strokes.carr.engineering).

```sh
npm install @carr-engineering/shenzhen-strokes-web @carr-engineering/shenzhen-strokes-data
```

Put `strokes.hzp` from `@carr-engineering/shenzhen-strokes-data` where your site can serve it. Then draw on your own canvas:

```ts
import { createHanziAnimator } from '@carr-engineering/shenzhen-strokes-web';

const hanzi = createHanziAnimator(document.querySelector('canvas')!, {
  data: { url: '/strokes.hzp' },
  onStrokeResult: result => console.log(result.status),
  onComplete: ({ totalMistakes }) => console.log(totalMistakes),
});
await hanzi.setCharacter('永');
hanzi.play();      // or hanzi.startQuiz()
hanzi.dispose();   // when you remove the canvas
```

Or let the package make the canvas and its buttons:

```ts
import { mountHanziPractice } from '@carr-engineering/shenzhen-strokes-web';

mountHanziPractice(document.querySelector('#practice')!, {
  character: '永',
  data: { url: '/strokes.hzp' },
  labels: { play: '播放', quiz: '练习' },
});
```

Without a build tool, use the single file `dist/shenzhen-strokes.min.js` in a `<script type="module">`.

- **Methods:** `play`, `pause`, `stepForward`, `stepBackward`, `revealAll`, `reset`, `startQuiz`, `showHint`, `setOutline`, `updateOptions`, `state`, `dispose`.
- **Options:** colours and pen widths (`style`), speed and looping (`animation`), how strict practice is (`recognition.leniency`), `hintAfterMistakes`, `labels`.
- **Several views on a page:** create one `createPackProvider({ url })` and pass it to each as `provider`, so the file is loaded once.
- **Server:** support for byte ranges keeps the first character at about 140 KB. Don't compress the file; it already is.
- **Browsers:** current Chrome, Edge, Firefox and Safari. Your content security policy needs no `unsafe-eval`.

Code: MIT. The drawings are under the Arphic Public License.
