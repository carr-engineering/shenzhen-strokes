# shenzhen_strokes

Chinese stroke order animation and handwriting practice for Flutter. The strokes of 25,048 characters come with the
package (1.2 MB), so it works offline. Plain Dart, with no other dependencies.
[Try it](https://strokes.carr.engineering).

```sh
flutter pub add shenzhen_strokes
```

```dart
import 'package:shenzhen_strokes/shenzhen_strokes.dart';

HanziView(
  '永',
  size: 280,
  start: HanziStart.quiz, // or HanziStart.play
  onComplete: (totalMistakes, mistakesPerStroke) => print(totalMistakes),
)
```

Pass a `HanziController` to play, pause, step, reveal, reset, start practice or show a hint. `HanziStyle` sets colours
and pen widths, `AnimationOptions` the speed, and `RecognitionOptions(leniency: …)` how strict practice is.

To read strokes without a widget: `final order = await HanziStrokes.instance.load('永');`

To take a character apart level by level: `final root = await HanziStrokes.instance.parts('湖');` Its `children` are 氵 and
胡, those of 胡 are 古 and 月, and so on. Every part has its layout (`operator`) and its `strokes`.

The code is MIT. The drawings are under the Arphic Public License; the package adds both to Flutter's licence page.
