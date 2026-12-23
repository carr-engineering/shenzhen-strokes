#!/usr/bin/env python3
"""Every character of a stroke pack as plain drawings, for readers of the older HZB1 archives.

    from unpack import glyphs
    glyphs(Path("strokes.hzp"))["江"]
    {"strokes": [SVG path], "medians": [[[x, y]]], "radStrokes": [stroke], "leaves": [label], "leafOf": [leaf of
     stroke], "children": [label], "childOf": [child of stroke]}

Coordinates are whole units of the 1,024 canvas, y up from the baseline at 900, as in Make Me a Hanzi. Rounding moves an
edge by at most 0.7 units. About a minute with four processes.
"""
from __future__ import annotations

import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import read  # noqa: E402
import shape  # noqa: E402

_PACK = {}


def path(v):
    """The outline shape.thin() draws, as an SVG path on whole units."""
    start, curves = shape.thin(v[read.RING])
    x, y = np.rint(start[0]).astype(int)
    body = "".join("C" + " ".join(str(n) for n in c.ravel()) for c in np.rint(curves).astype(int))
    return f"M{x} {y}{body}Z"


def glyph(pack, ch):
    r = pack.read(ch)
    medians = []
    for v in r["strokes"]:
        points = np.rint(v[read.NS:]).astype(int).tolist()
        medians.append([p for i, p in enumerate(points) if i == 0 or p != points[i - 1]])
    return {"strokes": [path(v) for v in r["strokes"]], "medians": medians,
            "radStrokes": [i for i, on in enumerate(r["radical"]) if on],
            "leaves": [pack.names[p["label"]] for p in r["parts"]], "leafOf": list(r["owner"]),
            "children": [label for _, label in r["children"]], "childOf": list(r["child"])}


def characters(pack):
    """Every character of the pack, in code-point order."""
    out = []
    for g, first in enumerate(pack.start):
        r = read.Reader(pack.d, pack.off[2][g], pack.look)
        cp, prev, solos = first, [], []
        for i in range(min(pack.group, pack.n - g * pack.group)):
            if i:
                cp += r.cnt("gap") + 1
            _, prev = pack.recipe(r, prev, solos)
            out.append(chr(cp))
    return out


def _some(job):
    file, chars, shape.SLACK = job
    if file not in _PACK:
        _PACK[file] = read.Pack(Path(file).read_bytes())
    return [(ch, glyph(_PACK[file], ch)) for ch in chars]


def glyphs(file, slack=shape.SLACK, workers=4):
    """{character: drawing}. [slack]: how far a dropped outline point may lie from the curve."""
    chars = characters(read.Pack(Path(file).read_bytes()))
    jobs = [(str(file), chars[i: i + 128], slack) for i in range(0, len(chars), 128)]
    with ProcessPoolExecutor(workers) as pool:
        return {ch: g for part in pool.map(_some, jobs) for ch, g in part}
