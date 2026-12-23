<img src="site/brand/web/icon-192.png" alt="" width="96" align="right">

# Shenzhen Strokes

Stroke order for **25,048 hanzi** in one **1.2 MB** file. Watch a character being written, or write it and have each
stroke checked. For web, React Native, Flutter and Kotlin.

[![The character 永 drawn stroke by stroke, and characters coloured by their parts](docs/overview.png)](https://szstrokes.carr.engineering)

**[Try it in your browser](https://szstrokes.carr.engineering)**

## Libraries

| For | Package | Start here |
| --- | --- | --- |
| Web | `@hanzi-animator/canvas` | [js/canvas](js/canvas/README.md) |
| React Native | `@hanzi-animator/react-native` | [js/react-native](js/react-native/README.md) |
| Flutter | `hanzi_animator` | [flutter](flutter/README.md) |
| Android, iOS, desktop and web with Compose | `engineering.carr:shenzhen-hanzi-animator-compose` | [docs/kotlin.md](docs/kotlin.md) |
| JavaScript without a user interface | `@hanzi-animator/core` | [js/core](js/core/README.md) |

Version 0.1.0 is being prepared and is not on npm, pub.dev or Maven Central yet.

## Features

- Plays a character stroke by stroke, with pause, step and speed.
- Practice mode checks each stroke's shape, direction and order, and gives a hint after repeated mistakes.
- Knows each character's parts, and colours the strokes by part.
- Works offline. Characters are built when they are needed, not unpacked to disk.
- On the web, a page with one character downloads about 140 KB of strokes instead of the whole file.
- No telemetry, and no network use except the stroke file on the web. The core has no dependencies.

## Compared with other projects

| Project | For | Characters | Data size | Practice |
| --- | --- | ---: | ---: | --- |
| **Shenzhen Strokes** | Web, React Native, Flutter, Kotlin | **25,048** | **1.2 MB** | Yes |
| [Hanzi Writer](https://github.com/chanind/hanzi-writer) | Web | 9,574 | 13.5 MB | Yes |
| [hanzi-stroke-data](https://www.npmjs.com/package/@michaelledger/hanzi-stroke-data) | Data for Hanzi Writer | 12,536 | 18.6 MB | Through Hanzi Writer |
| [AnimCJK](https://github.com/parsimonhi/animCJK) | SVG and data files | 10,838 | 55.6 MB | Not checked |
| [KanjiVG](https://github.com/KanjiVG/kanjivg) | SVG files, Japanese | 6,713 | 30.4 MB | No, data only |
| [taiwan-strokes](https://www.npmjs.com/package/taiwan-strokes) | Data files | 6,063 | 14.2 MB | No, data only |

Sizes are for the complete data, checked in December 2026. AnimCJK and KanjiVG are measured uncompressed.
Hanzi Writer is a smaller download for a page with one character, because each character is its own file.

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

- A wrong stroke or a bug: [open an issue](https://github.com/carr-engineering/shenzhen-hanzi-animator-kmp/issues) and name the character.
- A security problem: see [SECURITY.md](SECURITY.md).

To work on the code or update the strokes, see [CONTRIBUTING.md](CONTRIBUTING.md).
