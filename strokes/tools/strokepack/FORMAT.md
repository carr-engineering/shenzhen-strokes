# Stroke pack (HZP1)

One file with every character. A reader keeps it in memory as it is and builds a character when asked, reading a few
hundred bytes for it. `read.py` is the reference decoder; `StrokePack.kt` in `codec` must agree with it to 0.02 units.

## How a character is stored

- **Shape model.** Strokes fall into about 50 clusters. A cluster has a mean stroke and its main directions of change; a
  stroke is a cluster number and a few small whole numbers (how far along each direction). A stroke is 72 points: 32 along
  each side from start tip to end tip, 8 along the centre. 1.5% need up to two local moves, and the odd ones (`EXACT`)
  a step for every point.
- **Shared parts.** 4,400 part drawings used by more than one character, most used first, in blocks of 4.
- **Recipes.** Characters in code-point order, in blocks of 16. A character lists its parts: a shared part with a box
  (centre and size, steps of 2 and 3 units) and a weight per stroke (steps of 8%), or a part of its own, whose strokes
  follow the block's recipes. Then: which part each stroke belongs to (only if parts interleave), the radical, and the
  direct children with their labels and layouts.
- **Parts tree.** `parts` in every reader follows the direct children from character to character. 850 characters have a
  group that is no character by itself, such as 𭕄 above 凶 in 脳; the label text says how those are nested.

After decoding: `calm` takes the ripple of rounding out of even edges, `place` fits shared parts into their boxes, and
`thin` draws a smooth curve through the points, keeping corners and dropping points the curve passes through anyway.

## Layout

`HZP1`, varints (characters, shared parts, clusters, correction clusters, 16, 4, labels, table bytes, directory bytes, long
label bytes), previous-cluster groups, frequency tables, directory, the label text (labels longer than one character, then
the inner layouts of `groups.py`; one per line), clusters, shared parts, characters, CRC-32 (big endian).

Everything after the tables is static rANS: 12-bit tables, state in [2^23, 2^31), bytes in reading order. Numbers are a
table symbol plus plain low bits (`coder.py`). Tables are numbered in the order of `CONTEXTS` in `read.py`.

## Making one

    python strokes/tools/strokepack/pack.py OUT.hzp      # about 6 minutes; --limit and --placed set the largest edge error
    python strokes/tools/strokepack/check.py OUT.hzp     # every stroke, label and grouping against the finished drawings
    python strokes/tools/strokepack/sheet.py OUT.hzp sheet.png 巧女爱
    python strokes/tools/strokepack/parity.py OUT.hzp strokes/fixtures/strokepack-parity.json.gz   # then :codec:jvmTest

Limits: 6.5 units of 1024 for a stored shape and 9 where a shared one is placed; both 1.4 times tighter for HSK characters.
