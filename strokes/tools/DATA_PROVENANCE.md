# Stroke data provenance

## The stroke file

`strokes/strokes.hzp` holds 25,048 characters in 1.16 MB ([format](strokepack/FORMAT.md)). Unlike the
HZB1 packs below it is not lossless: its drawings are regenerated from shared parts by `strokes/tools/partgen/`, and
stored within a few units of 1,024. `structure.tsv` is the one parts table; corrections go in
`structure-decisions.tsv`. `compose.py` draws the characters, `structure.py check` and `check.py` verify them,
then `strokepack/pack.py`, `check.py` and `parity.py` write and verify the pack. The intermediate library in
`build/partgen/` is not committed; the reference fonts are read from outside this repository. `strokes/update.py` puts the file into every package.

## Source corpus and HZB1 packs

The rest of this page is about the input of that work: the original drawings, and the lossless packs that the drawing tools and tests read.
No package ships them.

The lossless HZB1 packs in `strokes/build/source-packs/` are generated
by `strokes/tools/generate_stroke_data.py`. The archived input is the current complete
corpus, including occurrence-based component metadata, previously stored in the
256 JSON/gzip shards. Generation never substitutes an older Git version.

| Field | Value |
| --- | --- |
| Glyph source | https://github.com/chanind/hanzi-writer-data |
| Glyph commit | `68d10a4b21150cae5e1ebbd223eed289cf32d90c` |
| Glyph source file | `data/all.json` |
| Component source (primary) | https://github.com/parsimonhi/animCJK |
| AnimCJK commit | `5bcfadee2ecdea8f87bea22fef6985017b116191` |
| AnimCJK files | `dictionaryZhHans.txt` (SHA-256 `90b7bcb0…89be`), `dictionaryZhHant.txt` (SHA-256 `8dcd443a…7b9d`): `acjk` field |
| Component source (fallback) | https://github.com/skishore/makemeahanzi |
| Component commit | `618dbab8a8ddefb958763c8b4afbaa741a4460de` |
| Component source fields | `dictionary.txt`: `decomposition`, `matches` |
| Component layer | `strokes/fixtures/component-units.json`, committed; built by `strokes/tools/build_components.py` |
| Characters | 9,574 |
| Canonical enriched input | `strokes/fixtures/source-data.json.gz` |
| Decoded input SHA-256 | `d6db1e36007c41b2d68132975bfc132a64f50b9ceae4254730918ba8ea3d5ced` |
| Original resource hashes | `strokes/fixtures/source-manifest.json` |
| HZB1 decoded native archive | 8,672,382 bytes |
| Android/JVM gzip 9 archive | 6,865,840 bytes |
| iOS Brotli 11 archive | 5,825,784 bytes |
| Web | 1,024 raw HZB1 blocks, gzip/Brotli HTTP sidecars |

The measured defaults were generated with Python 3.14.7, zlib 1.2.12, Node 22.19.0
and Node's built-in Brotli encoder. Profile manifests record generator tool
versions and decoded resource sizes/hashes. The source hash is mandatory for
custom inputs. Different compressor versions may alter encoded bytes while
preserving identical decoded data; use the recorded versions for byte-identical
release regeneration.

### Licensing and modifications

The pinned **hanzi-writer-data glyph dataset is under the Arphic Public License**,
not the MIT license used by Hanzi Writer's JavaScript application. Glyphs derive
from Make Me a Hanzi and the Arphic PL fonts. The complete pinned upstream
`ARPHICPL.TXT` is included as
`bundled-data/src/commonMain/resources/licenses/Arphic-Public-License.txt`.

Component metadata is derived from AnimCJK's LGPL dictionary files and, where AnimCJK has
no usable entry, Make Me a Hanzi's LGPL-3.0-or-later `dictionary.txt`. Its upstream COPYING, LGPL and GPL texts are included alongside
Arphic's license. The complete enriched source archive is retained for inspection
and modification; regeneration instructions are below.

Modifications are lossless binary encoding, the component layer (below), target
compression profiles, and indexing. Stroke order and numeric geometry are preserved.

### Component layer

Each character's pieces (the parts its strokes are coloured by), stroke memberships and radical
strokes come from `strokes/fixtures/component-units.json`, not from the corpus. The layer records a
`tier` per character, highest confidence first:

| Tier | Source |
| --- | --- |
| `verified` | Checked against the pinned drawing order, including exact stroke exceptions |
| `reviewed` | `strokes/tools/component-overrides.tsv`, checked by a person |
| `proposed` | `strokes/tools/component-overrides.tsv`, not yet checked (mechanical repairs) |
| `animcjk` | AnimCJK, Simplified file first, when the entry parses and its stroke count equals ours |
| `fallback` | the corpus' Make Me a Hanzi top-level components, when every stroke is mapped and the split is not mostly loose strokes |
| `whole` | the character as one piece (one colour); `why` gives the reason |

Pieces are cut at "AnimCJK depth" (`strokes/tools/acjk.py`, `radical_units`): a character that is itself a
radical is one piece; otherwise the radical AnimCJK marks is one piece and never split, unless it is
a single stroke; every other component stays whole; loose strokes beside the radical form one piece.
Every stroke belongs to a piece. Radical strokes come from AnimCJK's radical mark where it has one.

`component-strokes.tsv` records one-based, inclusive stroke ranges for order differences
and missing radical marks. A dash retains the existing pieces. The layer keeps an explicit
`strokeOverride` flag even for radical-only changes. The validator requires one complete
partition in first-stroke order and the radical within a single occurrence. The
`verified` tier distinguishes path checks from human review. Never copy these stroke
numbers to a different version of the drawings without checking the geometry.

The layer is deterministic: the pinned corpus, AnimCJK files and overrides give a byte-identical
file, one character per line so a changed split is a one-line diff. After changing an input:

```sh
python3 strokes/tools/build_components.py           # rewrite the layer; report in build/reports/component-units.md
python3 strokes/tools/build_components.py --check   # fail when the committed layer is out of date
```

`generate_stroke_data.py` refuses a layer built from another corpus and records the layer's
SHA-256 as `componentsSha256` in every profile manifest.

### Regeneration and tests

Neither the packs nor the source corpus are committed. The corpus is pinned as the
release asset [`stroke-source-d6db1e36`](https://github.com/carr-engineering/shenzhen-strokes/releases/tag/stroke-source-d6db1e36)
(archive SHA-256 `04d7c735a9ebd3273915bbfd7798924643ad81c3f47991b9dd0fe3e0f64268f1`).
Building the libraries does not need them. Run this before changing the generator:

```sh
strokes/tools/prepare_bundled_data.sh            # download + verify the corpus, generate the packs if needed
python3 -m unittest discover -s tools -p test_generate_stroke_data.py
```

It downloads and verifies the corpus and the AnimCJK files when they are missing, and runs
`strokes/tools/generate_stroke_data.py` unless each profile's `manifest.json` already names this
corpus and component layer (`--force` regenerates anyway). With the recorded tool versions, generation is
byte-identical to the packs that were previously committed.

Generation validates the pinned source, then numerically decodes and compares
every character in every generated profile before replacing the output resources.
Output directories are staged and individually replaced with rollback on a failed
rename. gzip timestamps and filename headers are fixed. Records and indexes are
ordered by Unicode code point.

Options: `--web-shards 1024`, `--native-shards 1|16`, `--characters '你好'`,
`--ios-codec brotli|apple-lzma`, `--source PATH --source-sha256 HASH`, `--components PATH|none`
(`none` keeps a custom source's own component metadata), and `--output PATH`. Apple LZMA generation uses macOS's built-in Compression library;
select `IosStrokeCompression.Lzma` in the corresponding iOS reader. The default
packaging/readers expect one native archive and 1,024 web shards; supply matching
`shardCount` for custom profiles.

Web `.hzb.br` and `.hzb.gz` are server negotiation sidecars. Serve the `.hzb` URL
with `Content-Encoding: br` or `gzip` and `Vary: Accept-Encoding`; a normal browser
fetch then returns decoded HZB1 bytes. Do not explicitly request a sidecar and
pass its compressed contents to the codec. Native compressed data deliberately
uses opaque `.hzb` names to prevent Android asset processing from stripping a
`.gz` suffix and decompressing the asset.
