# Working on Shenzhen Strokes

```sh
python3 tools/update_strokes.py     # once after cloning: puts the stroke file into each package
```

| Folder | What it is | Build and test |
| --- | --- | --- |
| `js/` | JavaScript packages: core, canvas, react-native, strokes | `npm ci && npm run build && npm test` |
| `flutter/` | Flutter package and example | `flutter test && flutter analyze` |
| `core`, `codec`, `data`, `bundled-data`, `json`, `library`, `material3` | Kotlin modules | `./gradlew jvmTest` |
| `sample`, `androidApp`, `iosApp` | Kotlin samples | `./gradlew :sample:run` |
| `site/` | The demo site | [site/README.md](site/README.md) |
| `tools/` | Stroke data: generator, file format, checks | [tools/DATA_PROVENANCE.md](tools/DATA_PROVENANCE.md) |

Node 22, JDK 17, Python 3.14 and Flutter 3.22 or later.

## Updating the strokes

`tools/fixtures/strokes.hzp` is the only original. Every package holds a copy made by one command:

```sh
uv run --with numpy python tools/update_strokes.py NEW.hzp
```

It checks the new file, raises the data version (new drawings: last number, added characters: middle, removed
characters: first), rewrites every copy and records new expected results for the tests. Then run the tests above.
No code changes are needed. `python3 tools/update_strokes.py --check` fails if a copy is out of date; the automatic
checks run it.

Two scripts look for strokes that run into each other. Run both on a new file before you accept it, and look at what
they list; a clean result is not proof that a drawing looks right. The first one
needs the reference fonts that `tools/partgen/place.py` names; the second needs nothing.

```sh
# parts that overlap or touch where an open Kai font keeps them apart
uv run --with numpy,scipy,opencv-python-headless,pillow,fonttools python tools/partgen/collide.py --pack NEW.hzp
# strokes that lie on each other more than in any hand-drawn character
uv run --with numpy,scipy,opencv-python-headless,pillow,fonttools python tools/partgen/merge.py --pack NEW.hzp
```

`tools/partgen/untangle.py` fixes what they find, and holds the few characters placed by hand.

## One behaviour in three languages

The Kotlin, TypeScript and Dart engines must agree. Two files in `tools/fixtures` hold what the Kotlin engine does, and
the other two are tested against them: `strokepack-parity.json.gz` (reading) and `session-parity.json.gz` (animation
and judging strokes). After changing the Kotlin engine on purpose, record the second one again:

```sh
WRITE_SESSION_PARITY=1 ./gradlew :codec:jvmTest --tests '*SessionParity*'
```

Releases are described in [docs/RELEASING.md](docs/RELEASING.md).
