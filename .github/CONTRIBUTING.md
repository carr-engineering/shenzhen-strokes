# Working on Shenzhen Strokes

```sh
python3 strokes/update.py     # once after cloning: puts the stroke file into each package
```

| Folder | What it is | Build and test |
| --- | --- | --- |
| `strokes/` | The stroke file, its generator and checks ([how it is made](../strokes/tools/DATA_PROVENANCE.md)) | `python3 -m unittest discover -s strokes/tools -p 'test_*.py'` |
| `js/` | JavaScript packages: data, core, web, react-native | `npm ci && npm run build && npm test` |
| `flutter/` | Flutter package and example | `flutter test && flutter analyze` |
| `kotlin/` | Kotlin modules; `examples/` has an app for Android, iOS, desktop and web | `./gradlew jvmTest`, `./gradlew :example:run` |
| `site/` | The demo site | [site/README.md](../site/README.md) |

Node 22, JDK 17, Python 3.14 and Flutter 3.22 or later.

## Updating the strokes

`strokes/strokes.hzp` is the only original. Every package holds a copy made by one command:

```sh
uv run --with numpy python strokes/update.py NEW.hzp
```

It checks the new file, raises the version of the drawings (new drawings: last number, added characters: middle, removed
characters: first), rewrites every copy and records new expected results for the tests. Then run the tests above.
No code changes are needed. `python3 strokes/update.py --check` fails if a copy is out of date; the automatic
checks run it.

Two scripts look for strokes that run into each other. Run both on a new file before you accept it, and look at what
they list; a clean result is not proof that a drawing looks right. The first one
needs the reference fonts that `strokes/tools/partgen/place.py` names; the second needs nothing.

```sh
# parts that overlap or touch where an open Kai font keeps them apart
uv run --with numpy,scipy,opencv-python-headless,pillow,fonttools python strokes/tools/partgen/collide.py --pack NEW.hzp
# strokes that lie on each other more than in any hand-drawn character
uv run --with numpy,scipy,opencv-python-headless,pillow,fonttools python strokes/tools/partgen/merge.py --pack NEW.hzp
```

`strokes/tools/partgen/untangle.py` fixes what they find, and holds the few characters placed by hand.

## One behaviour in three languages

The Kotlin, TypeScript and Dart engines must agree. Two files in `strokes/fixtures` hold what the Kotlin engine does, and
the other two are tested against them: `strokepack-parity.json.gz` (reading) and `session-parity.json.gz` (animation
and judging strokes). After changing the Kotlin engine on purpose, record the second one again:

```sh
cd kotlin && WRITE_SESSION_PARITY=1 ./gradlew :codec:jvmTest --tests '*SessionParity*'
```

Releases are described in [docs/RELEASING.md](../docs/RELEASING.md).
