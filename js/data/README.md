# @carr-engineering/shenzhen-strokes-data

Stroke-order drawings of 25,048 Chinese characters for the Shenzhen Strokes packages.

| File | Use |
| --- | --- |
| `@carr-engineering/shenzhen-strokes-data/strokes.hzp` | The 1.2 MB stroke file. Copy it to your web server, or import it as an asset URL. |
| `@carr-engineering/shenzhen-strokes-data/base64` | The same data as text (1.5 MB), for React Native. |
| `@carr-engineering/shenzhen-strokes-data/info.json` | Version, number of characters and SHA-256. |

`info.json` has a version of its own for the drawings: the last number rises when drawings improve, the middle one when
characters are added, the first when any are removed.

The drawings are under the **Arphic Public License**, not MIT. Keep the files in `licenses/` and `NOTICE` with your app.
Report a wrong stroke [here](https://github.com/carr-engineering/shenzhen-strokes/issues).
