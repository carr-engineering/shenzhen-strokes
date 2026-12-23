#!/usr/bin/env python3
"""Find drawings whose parts collide, by comparison with an open Kai font (relations.py).

    collide.py [OUT.json] [--rows DIR | --new | --pack FILE.hzp] [--only CHARS|@file]

--new looks at the last `compose.py --only`. Writes [character, how bad, kind, parts, font found,
distance from the font's ink] for every drawing."""

from __future__ import annotations

import argparse
import collections
import json
import multiprocessing as mp
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
sys.path.append(str(Path(__file__).resolve().parents[1] / "strokepack"))
import against  # noqa: E402
import pen  # noqa: E402
import place  # noqa: E402
import read  # noqa: E402
import shape  # noqa: E402
from relations import Relations, glyph, raster  # noqa: E402
from untangle import differ  # noqa: E402

_G = {}
ROOT = Path(__file__).resolve().parents[2]


def measure(char, strokes, part):
    """strokes: outlines as path text, or as arrays of points."""
    inks = [pen.path(s).ink if isinstance(s, str) else s for s in strokes]
    names = sorted(set(part))
    font = next((f for fonts in place._G["fonts"].values() for f in fonts if char in f.has and f.loops(char)), None)
    trace = place._G["rec"].get(char)
    if len(names) < 2 or not (font or trace):
        return char, 0.0, "", [], bool(font), 0.0
    ink = glyph(font.loops(char)) if font else raster([pen.path(s).ink for s in trace["strokes"]])      # in no open font: the source's own tracing
    masks = [raster([s for s, p in zip(inks, part) if p == k]) for k in names]
    bad = Relations(masks, ink).faults(masks)
    far = round(1000 * differ(inks, ink), 1)
    return (char, bad[0][0], bad[0][1], [names[k] for k in bad[0][2]], bool(font), far) if bad else (char, 0.0, "", [], bool(font), far)


def work(rows):
    if not place._G:
        place.start()
    if isinstance(rows[0], Path):                           # the finished file, as every library reads it
        pack = _G.setdefault("pack", read.Pack(rows[0].read_bytes()))
        out = []
        for c in rows[1]:
            h = pack.read(c)
            out.append(measure(c, [shape.drawn(v[read.RING]) for v in h["strokes"]], h["owner"]))
        return out
    return [measure(c, [against.unpack(s) if packed else s for s in g], p) for c, g, p, packed in rows]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", nargs="?", type=Path, default=ROOT / "build/partgen/collide.json")
    ap.add_argument("--rows", type=Path, default=ROOT / "build/partgen/explorer/d")
    ap.add_argument("--new", action="store_true")
    ap.add_argument("--pack", type=Path)
    ap.add_argument("--only", default="")
    ap.add_argument("--jobs", type=int, default=3)
    a = ap.parse_args()
    only = set(Path(a.only[1:]).read_text() if a.only.startswith("@") else a.only)
    if a.new:
        rows = [(c, v["after"], v["comp"], False) for c, v in json.loads((ROOT / "build/partgen/spacing-sheet.json").read_text()).items()]
    elif a.pack:
        rows = [(c,) for c in read.Pack(a.pack.read_bytes()).characters()]
    else:
        rows = [(r["c"], r["g"], r["p"], True) for path in sorted(a.rows.glob("*.json")) for r in json.loads(path.read_text())]
    rows = [r for r in rows if not only or r[0] in only]
    n = min(150, len(rows))
    jobs = [(a.pack, [r[0] for r in rows[i::n]]) if a.pack else rows[i::n] for i in range(n)]
    with mp.get_context("spawn").Pool(a.jobs) as pool:
        found = [m for part in pool.imap_unordered(work, jobs) for m in part]
    found.sort(key=lambda m: -m[1])
    a.out.write_text(json.dumps(found, ensure_ascii=False))
    kinds = collections.Counter((m[2], "1+" if m[1] >= 1 else "0.5+" if m[1] >= 0.5 else "0.3+" if m[1] >= 0.3 else "less") for m in found if m[2])
    print(f"{len(rows)} drawings, {sum(m[4] for m in found)} with a font to compare; at fault: {dict(sorted(kinds.items()))}")
    print(" ".join(f"{m[0]}{m[1]}{m[2][0]}" for m in found[:80] if m[2]))


if __name__ == "__main__":
    main()
