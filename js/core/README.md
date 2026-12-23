# @carr-engineering/shenzhen-strokes-core

Reads Chinese character strokes and runs stroke-order animation and handwriting practice, without any user interface.
No dependencies. For a ready-made view use
[`@carr-engineering/shenzhen-strokes-web`](https://github.com/carr-engineering/shenzhen-strokes/tree/main/js/web) or
[`@carr-engineering/shenzhen-strokes-react-native`](https://github.com/carr-engineering/shenzhen-strokes/tree/main/js/react-native).

```ts
import { createPackProvider, outlinePath, StrokeSession } from '@carr-engineering/shenzhen-strokes-core';

const strokes = createPackProvider({ url: '/strokes.hzp' });
const order = await strokes.load('永');      // null if there is no drawing
const paths = order.strokes.map(outlinePath); // SVG paths in a 1024 × 1024 square, y down

const practice = new StrokeSession(order);
practice.startQuiz();
practice.submitStroke([[420, 110], [560, 210]]); // { accepted, status, … }
```

- `createPackProvider({ url })` downloads about 140 KB for the first character and a few KB for later ones, if the server
  supports byte ranges. Otherwise it loads the whole 1.2 MB file once. Pass `bytes` if you already have the file.
- `new StrokePack(bytes)` reads a file you already have, without promises. `characters()` lists what it holds.
- Each character has `children` (its direct parts) and `components` (its smallest parts), and each stroke says which it belongs to.
- `toHanziWriter(order)` gives the data format of Hanzi Writer, for its `charDataLoader`.

The strokes are in `@carr-engineering/shenzhen-strokes-data`. Code: MIT.
