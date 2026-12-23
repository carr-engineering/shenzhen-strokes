#!/usr/bin/env python3
"""Draw characters as finished, as decoded from a pack, and the two overlaid (red: only before, blue: only after).

    python strokes/tools/strokepack/sheet.py PACK OUT.png CHARACTERS|@file [--size 300] [--cols 3]
"""
import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import read  # noqa: E402
import recipe  # noqa: E402
import shape  # noqa: E402


def ink(polys, size, over=4):
    n = size * over
    im = np.zeros((n, n), np.uint8)
    for p in polys:
        q = np.stack([p[:, 0], 900 - p[:, 1]], 1) * n / 1024
        cv2.fillPoly(im, [np.rint(q * 16).astype(np.int32)], 255, cv2.LINE_AA, shift=4)
    return cv2.resize(im, (size, size), interpolation=cv2.INTER_AREA)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pack")
    ap.add_argument("out")
    ap.add_argument("chars")
    ap.add_argument("--size", type=int, default=300)
    ap.add_argument("--cols", type=int, default=3)
    a = ap.parse_args()
    text = Path(a.chars[1:]).read_text().strip() if a.chars[0] == "@" else a.chars
    P, X, cells = read.Pack(Path(a.pack).read_bytes()), recipe.drawings(), []
    for c in text:
        A = ink([shape.flatten(*recipe.unpack(g), step=2.0) for g in X[c]["g"]], a.size)
        B = ink([shape.drawn(v[read.RING], 10) for v in P.read(c)["strokes"]], a.size)
        over = np.stack([255 - A, 255 - np.maximum(A, B), 255 - B], -1)             # BGR
        cells.append(np.hstack([cv2.cvtColor(255 - A, cv2.COLOR_GRAY2BGR), cv2.cvtColor(255 - B, cv2.COLOR_GRAY2BGR), over]))
    cells += [np.full_like(cells[0], 255)] * (-len(cells) % a.cols)
    pad = [cv2.copyMakeBorder(c, 0, 4, 0, 10, cv2.BORDER_CONSTANT, value=(170, 170, 170)) for c in cells]
    cv2.imwrite(a.out, np.vstack([np.hstack(pad[i: i + a.cols]) for i in range(0, len(pad), a.cols)]))


if __name__ == "__main__":
    main()
