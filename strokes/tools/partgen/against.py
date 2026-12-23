#!/usr/bin/env python3
"""Compare finished characters with an open Kai font: the faults that checks against our own drawing miss.

    against.py measure OUT.json CHARS|@file|rare [--data DIR]     distance, part by part, and stroke weight
    against.py sheet OUT.png CHARS|@file --before DIR [--data DIR] [--cols 4] [--size 170]

DIR is an explorer folder, or "new" for the last `compose.py --only`. Distances are in canvas units
(1024 wide); about 13 is our strokes laid well over the font, above 22 the difference shows.
"""
import argparse
import json
import multiprocessing as mp
import sys
from pathlib import Path

import cv2
import numpy as np
from scipy.spatial import cKDTree

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
import pen  # noqa: E402
import place  # noqa: E402
from compose import ALPHA  # noqa: E402
from score import FACTOR, direction  # noqa: E402

OUT = place.OUT
_D = {}


def unpack(text):
    """The explorer's packed outline (compose.pack_path) back to SVG path text."""
    ops, nums = text.split(" ")
    vals, z, sh = [], 0, 0
    for c in nums:
        d = ALPHA.index(c)
        z |= (d & 31) << sh
        sh += 5
        if d < 32:
            vals.append((z >> 1) ^ -(z & 1))
            z = sh = 0
    out, at, i = [], [0, 0], 0
    for op in ops:
        out.append(op)
        for j in range({"M": 2, "L": 2, "Q": 4, "C": 6, "Z": 0}[op]):
            at[j % 2] += vals[i]
            out.append(str(at[j % 2]))
            i += 1
    return " ".join(out)


class Drawings:
    def __init__(self, folder):
        self.new = json.loads((OUT / "spacing-sheet.json").read_text()) if folder == "new" else None
        if not self.new:
            self.dir, self.seen = Path(folder), {}
            self.pos = {r[0]: i for i, r in enumerate(json.loads((self.dir / "index.json").read_text())["chars"])}

    def __getitem__(self, c):
        if self.new:
            return [pen.path(s).ink for s in self.new[c]["after"]]
        k = self.pos[c] // 120
        if k not in self.seen:
            self.seen[k] = {r["c"]: r["g"] for r in json.loads((self.dir / f"d/{k}.json").read_text())}
        return [pen.path(unpack(s)).ink for s in self.seen[k][c]]


def init(folder):
    place.start()
    _D["d"] = Drawings(folder)


def heavy(ink, medians):
    """Thickness of each stroke against the character's usual one, from the outline alone."""
    out = []
    for p, m in zip(ink, medians):
        q = np.roll(p, -1, 0)
        area = abs((p[:, 0] * q[:, 1] - q[:, 0] * p[:, 1]).sum()) / 2
        half = np.hypot(*(q - p).T).sum() / 2                # length + width of a plain stroke
        long = (half + np.sqrt(max(half * half - 4 * area, 0))) / 2
        k = direction(m)
        out.append((k, long, area / max(long, 1) / FACTOR.get(k, 1) if isinstance(FACTOR, dict) else area / max(long, 1) / FACTOR[k]))
    big = [w for k, l, w in out if k != 4 and l > 90]
    if len(big) < 2:
        return []
    return [w / np.median(big) for w in big]


def glyphs(c):
    for name, fonts in place._G["fonts"].items():
        f = next((f for f in fonts if c in f.has), None)
        if f:
            (t, tn), im = f.glyph(c)
            if len(t) >= 20:
                yield name, t, tn, im


def measure(c):
    G = place._G
    info, ink = G["chars"][c], _D["d"][c]
    w = heavy(ink, G["rec"][c]["medians"])
    out = {"c": c, "wmax": float(max(w, default=1)), "wmin": float(min(w, default=1))}
    best = {}
    for name, t, tn, im in glyphs(c):
        P = [place.outline([ink[i] for i in p["idx"]])[0] for p in info["parts"]]
        q, n = np.vstack([p for p, _ in P]), np.vstack([n for _, n in P])
        own = np.concatenate([np.full(len(p), j) for j, (p, _) in enumerate(P)])
        a, b = place.feature(q, n), place.feature(t, tn)
        d0 = np.minimum(cKDTree(b).query(a)[0], 80)
        d1, near = cKDTree(a).query(b)
        d1, o1 = np.minimum(d1, 80), own[near]
        part = [float(max(d0[own == j].mean(), d1[o1 == j].mean() if (o1 == j).sum() > 8 else 0)) for j in range(len(P))]
        ext = float(np.abs(np.r_[q.min(0) - t.min(0), q.max(0) - t.max(0)]).max())
        e = {"font": name, "err": float(max(d0.mean(), d1.mean())), "part": max(part), "parts": part, "ext": ext}
        if not best or e["err"] < best["err"]:
            best = e
    return {**out, **best}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=("measure", "sheet"))
    ap.add_argument("out", type=Path)
    ap.add_argument("chars")
    ap.add_argument("--data", default=str(OUT / "explorer"))
    ap.add_argument("--before", default="")
    ap.add_argument("--cols", type=int, default=4)
    ap.add_argument("--size", type=int, default=170)
    ap.add_argument("--jobs", type=int, default=6)
    a = ap.parse_args()
    chars = a.chars
    if chars[0] == "@":
        chars = Path(chars[1:]).read_text().strip()
    elif chars == "rare":
        chars = [r[0] for r in json.loads((OUT / "explorer/index.json").read_text())["chars"] if r[1] != "b"]
    if a.what == "measure":
        with mp.get_context("spawn").Pool(a.jobs, init, (a.data,)) as pool:
            a.out.write_text(json.dumps(pool.map(measure, list(chars), chunksize=20), ensure_ascii=False))
        return
    init(a.data)
    before, S = Drawings(a.before) if a.before else None, a.size
    n = 3 if before else 2
    W = n * S + 12
    im = np.full((-(-len(chars) // a.cols) * (S + 6), a.cols * W), 178, np.uint8)
    for x, c in enumerate(chars):
        cells = []
        for d in ([before] if before else []) + [_D["d"]]:
            m = np.full((S, S), 255, np.uint8)
            for s in d[c]:
                cv2.fillPoly(m, [np.rint(np.c_[s[:, 0], 900 - s[:, 1]] * S / 1024 * 16).astype(np.int32)], 0, cv2.LINE_AA, 4)
            cells.append(m)
        g = next(glyphs(c), None)
        m = np.full((S, S), 255, np.uint8)
        if g:                                                # the mask starts at -200, y up
            k = place.CELL
            M = np.float32([[S * k / 1024, 0, -200 * S / 1024], [0, -S * k / 1024, 1100 * S / 1024]])
            m = 255 - (cv2.warpAffine(g[3].astype(np.float32), M, (S, S), flags=cv2.INTER_AREA) * 165).astype(np.uint8)
        cells.append(m)
        y, z = x // a.cols * (S + 6), x % a.cols * W
        im[y:y + S, z:z + n * S] = np.hstack(cells)
    cv2.imwrite(str(a.out), im)


if __name__ == "__main__":
    main()
