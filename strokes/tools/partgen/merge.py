#!/usr/bin/env python3
"""Find single strokes that run into each other, also inside one part, where collide.py cannot see it (奊: 圭 stood across
the first stroke's foot). Two strokes that cross share about a square of the pen's width; strokes that lie on each other
share much more, and so do three strokes over one spot. Needs no font.

    merge.py [OUT.json] [--new | --pack FILE.hzp] [--only CHARS|@file]

Writes [character, how bad, strokes]: shared ink in squares of the pen's width. Compare with the hand-drawn characters."""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
sys.path.append(str(HERE.parent / "strokepack"))
import against  # noqa: E402
import pen  # noqa: E402
import read  # noqa: E402
import shape  # noqa: E402
from relations import K, pen_width, raster  # noqa: E402

ROOT = HERE.parents[1]
_G = {}


def measure(char, inks):
    masks = [raster([i]) for i in inks]
    if len(masks) < 2:
        return char, 0.0, []
    square = (pen_width(np.maximum.reduce(masks)) * K) ** 2
    span = [(*i.min(0), *i.max(0)) for i in inks]
    worst = 0.0, []
    for a in range(len(masks)):
        for b in range(a + 1, len(masks)):
            if span[a][0] < span[b][2] and span[b][0] < span[a][2] and span[a][1] < span[b][3] and span[b][1] < span[a][3]:
                worst = max(worst, (float((masks[a] & masks[b]).sum()) / square, [a, b]))
    return char, round(worst[0], 2), worst[1]


def work(rows):
    if isinstance(rows[0], Path):
        pack = _G.setdefault("pack", read.Pack(rows[0].read_bytes()))
        return [measure(c, [shape.drawn(v[read.RING]) for v in pack.read(c)["strokes"]]) for c in rows[1]]
    return [measure(c, [pen.path(against.unpack(s) if packed else s).ink for s in g]) for c, g, packed in rows]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", nargs="?", type=Path, default=ROOT / "build/partgen/merge.json")
    ap.add_argument("--new", action="store_true")
    ap.add_argument("--pack", type=Path)
    ap.add_argument("--only", default="")
    ap.add_argument("--jobs", type=int, default=3)
    a = ap.parse_args()
    only = set(Path(a.only[1:]).read_text() if a.only.startswith("@") else a.only)
    if a.pack:
        rows = [(c,) for c in read.Pack(a.pack.read_bytes()).characters()]
    elif a.new:
        rows = [(c, v["after"], False) for c, v in json.loads((ROOT / "build/partgen/spacing-sheet.json").read_text()).items()]
    else:
        rows = [(r["c"], r["g"], True) for p in sorted((ROOT / "build/partgen/explorer/d").glob("*.json")) for r in json.loads(p.read_text())]
    rows = [r for r in rows if not only or r[0] in only]
    n = min(150, len(rows))
    with mp.get_context("spawn").Pool(a.jobs) as pool:
        found = [m for part in pool.imap_unordered(work, [(a.pack, [r[0] for r in rows[i::n]]) if a.pack else rows[i::n] for i in range(n)]) for m in part]
    found.sort(key=lambda m: -m[1])
    a.out.write_text(json.dumps(found, ensure_ascii=False))
    print(len(found), "drawings;", {f"{t}+": sum(m[1] >= t for m in found) for t in (2, 2.5, 3, 4)})
    print(" ".join(f"{m[0]}{m[1]}" for m in found[:80]))


if __name__ == "__main__":
    main()
