<h1><img src="site/brand/icon-rounded.svg" alt="" width="60" align="center">&nbsp; Shenzhen Strokes</h1>

Stroke order for **25,048 hanzi** in one **1.2 MB** file. Watch a character being written, or write it and have each
stroke checked. Or take it apart: 湖 is 氵 and 胡, 胡 is 古 and 月. For web, React Native, Flutter and
Kotlin.

[![The character 永 drawn stroke by stroke, and characters coloured by their parts](docs/overview.png)](https://strokes.carr.engineering)

**[Try it in your browser](https://strokes.carr.engineering)**

## Quick start

On a web page:

```sh
npm install @carr-engineering/shenzhen-strokes-web @carr-engineering/shenzhen-strokes-data
```

```ts
import { createHanziAnimator } from '@carr-engineering/shenzhen-strokes-web';

const hanzi = createHanziAnimator(canvas, { data: { url: '/strokes.hzp' } }); // the file from @carr-engineering/shenzhen-strokes-data
await hanzi.setCharacter('永');
hanzi.play();      // watch it
hanzi.startQuiz(); // or write it
```

| For | Package | Guide |
| --- | --- | --- |
| Web | `@carr-engineering/shenzhen-strokes-web` | [js/web](js/web/README.md) |
| React Native | `@carr-engineering/shenzhen-strokes-react-native` | [js/react-native](js/react-native/README.md) |
| Flutter | `shenzhen_strokes` | [flutter](flutter/README.md) |
| Kotlin: Android, iOS, desktop and web with Compose | `engineering.carr:shenzhen-strokes-compose` | [docs/kotlin.md](docs/kotlin.md) |
| JavaScript without a user interface | `@carr-engineering/shenzhen-strokes-core` | [js/core](js/core/README.md) |

The libraries are public and free to use, also in commercial apps. Get them from
[npm](https://www.npmjs.com/org/carr-engineering), [pub.dev](https://pub.dev/packages/shenzhen_strokes) and
[Maven Central](https://central.sonatype.com/namespace/engineering.carr); you need no account or key. The
[licences](#data-sources) ask you to keep their texts in your app.

Versions are dates: `2026.1223.1` is the first release of
23 December 2026. Pin an exact version; [release notes](https://github.com/carr-engineering/shenzhen-strokes/releases)
say when something breaks.

## Features

- Plays a character stroke by stroke, with pause, step and speed.
- Practice mode checks each stroke's shape, direction and order, and gives a hint after repeated mistakes.
- Knows each character's parts, and colours the strokes by part.
- Works offline. Characters are built when they are needed, not unpacked to disk.
- On the web, a page with one character downloads about 140 KB of strokes instead of the whole file.
- No telemetry, and no network use except the stroke file on the web. The core has no dependencies.

## Compared with other projects

| Project | Works with | Hanzi | All data | One hanzi | Practice | Parts | Drawings' licence |
| --- | --- | ---: | ---: | ---: | --- | --- | --- |
| **Shenzhen Strokes** | Web, React Native, Flutter, Kotlin | **25,024** | **1.2 MB** | 145 KB, then 4–12 KB | Yes | Yes | Arphic |
| [Hanzi Writer](https://github.com/chanind/hanzi-writer) | Web | 9,565 | 9.3 MB | 1.5 KB | Yes | Radical only | Arphic |
| [hanzi-stroke-data](https://www.npmjs.com/package/@michaelledger/hanzi-stroke-data) | Hanzi Writer | 12,527 | 12.5 MB | 1.6 KB | With Hanzi Writer | Radical only | Arphic |
| [taiwan-strokes](https://www.npmjs.com/package/taiwan-strokes) | Hanzi Writer | 6,063 | 9.9 MB | 2.4 KB | With Hanzi Writer | No | CC BY-NC-ND |
| [AnimCJK](https://github.com/parsimonhi/animCJK) | SVG files | 10,839 | 15.5 MB | 1.5 KB | No | Yes | Arphic |
| [KanjiVG](https://github.com/KanjiVG/kanjivg) | SVG files, Japanese | 6,431 | 2.6 MB | 0.8 KB | No | Yes | CC BY-SA |

- **Hanzi:** kana, radicals and single strokes aren't counted, so our 25,048 characters become 25,024.
- **All data:** every project compressed the same way, with Brotli at its highest setting.
- **One hanzi:** the download to show one character on a web page. For a few characters the others load less, because each
  character is its own file.
- **AnimCJK** has separate Chinese, Japanese and Korean forms, and kana. With one form each it is 10.5 MB. We have one
  form per character.
- **KanjiVG** stores the middle line of each stroke, not its shape.

Measured in December 2026 with [compare_projects.py](strokes/tools/compare_projects.py).

**Limits:** one drawing per character, so no regional variants, and no kana. Rare characters are assembled from the
parts of common ones. A script compares them with an open Kai font; most have not been checked by a person.

## Data sources

| Data | Source | Licence |
| --- | --- | --- |
| Stroke shapes and order | [Make Me a Hanzi](https://github.com/skishore/makemeahanzi) through [hanzi-writer-data](https://github.com/chanind/hanzi-writer-data), from the Arphic fonts | Arphic Public License |
| Parts of characters | [AnimCJK](https://github.com/parsimonhi/animCJK), Make Me a Hanzi, [BabelStone IDS](https://www.babelstone.co.uk/CJK/IDS.HTML) and our corrections | LGPL and others, see [NOTICE](NOTICE) |
| Readings and meanings (demo site only) | [Unihan](https://www.unicode.org/charts/unihan.html) | Unicode License v3 |

The code is [MIT](LICENSE). The drawings are not: apps that ship them must include the Arphic Public License, which
comes with every package, and changed drawings must stay freely available.

## Problems

- A wrong stroke or a bug: [open an issue](https://github.com/carr-engineering/shenzhen-strokes/issues) and name the character.
- A security problem: see [SECURITY.md](.github/SECURITY.md).

## In this repository

| Folder | Holds |
| --- | --- |
| [`strokes/`](strokes) | The stroke file, and the tools that make and check it |
| [`js/`](js) | Web and React Native packages |
| [`flutter/`](flutter) | Flutter package |
| [`kotlin/`](kotlin) | Kotlin packages and examples |
| [`site/`](site) | [strokes.carr.engineering](https://strokes.carr.engineering) |
| [`docs/`](docs) | Kotlin guide, releases, licences |

To change the code or the strokes, see [CONTRIBUTING.md](.github/CONTRIBUTING.md).
