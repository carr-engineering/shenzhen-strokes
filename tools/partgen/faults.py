#!/usr/bin/env python3
"""Drawings that went wrong in ways a distance to the font hides: strokes merged into a blob, a part drawn over
another, gaps closed or opened. Each finished drawing is compared with the same character in an open Kai font.

    faults.py [OUT.json] [--rows build/partgen/explorer/d] [--top 200]

Writes [character, score, gaps, blob, overlap, blur] worst first. A score of 1 is worth a look: about one drawing in
three hundred deserves it, and at 2 the drawing is nearly always broken."""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import sys
from pathlib import Path

import cv2
import numpy as np

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
import against  # noqa: E402
import pen  # noqa: E402
import place  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SIZE = 320


def raster(loops: list) -> np.ndarray:
    out = np.zeros((SIZE, SIZE), np.uint8)
    cv2.fillPoly(out, [np.rint(np.c_[l[:, 0] + 20, 920 - l[:, 1]] * SIZE / 1064 * 8).astype(np.int32) for l in loops], 1, shift=3)
    return out


def gaps(ink: np.ndarray) -> int:
    n, _, stats, _ = cv2.connectedComponentsWithStats(1 - ink, connectivity=4)
    return int((stats[1:, 4] >= 12).sum()) - 1


def measure(char: str, strokes: list[str]) -> tuple | None:
    font = next((f for fonts in place._G["fonts"].values() for f in fonts if char in f.has and f.loops(char)), None)
    if not font:
        return None
    each = [raster([pen.path(against.unpack(s)).ink]) for s in strokes]
    ours, theirs = np.maximum.reduce(each), raster(font.loops(char))
    blob = cv2.distanceTransform(ours, 2, 5).max() / max(cv2.distanceTransform(theirs, 2, 5).max(), 1)
    overlap = sum(int(o.sum()) for o in each) / max(int(ours.sum()), 1)
    soft = [cv2.GaussianBlur(x.astype(np.float32), (0, 0), 9) for x in (ours, theirs)]
    blur, gap = float(np.abs(soft[0] - soft[1]).max()), gaps(ours) - gaps(theirs)
    score = max((blob - 1) / 0.2, (overlap - 1.05) / 0.055, abs(gap) / 4, (blur - 0.5) / 0.35)
    return char, round(float(score), 2), gap, round(float(blob), 2), round(overlap, 2), round(blur, 2)


def work(rows: list) -> list:
    if not place._G:
        place.start()
    return [m for char, strokes in rows if (m := measure(char, strokes))]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("out", nargs="?", type=Path, default=ROOT / "build/partgen/faults.json")
    ap.add_argument("--rows", type=Path, default=ROOT / "build/partgen/explorer/d")
    ap.add_argument("--top", type=int, default=200)
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args()
    rows = []
    for path in sorted(a.rows.glob("*.json")):
        data = json.loads(path.read_text())
        rows += [(r["c"], r["g"]) for r in (data.values() if isinstance(data, dict) else data)]
    with mp.get_context("spawn").Pool(a.jobs) as pool:
        found = [m for part in pool.imap_unordered(work, [rows[i::200] for i in range(200)]) for m in part]
    found.sort(key=lambda m: -m[1])
    a.out.write_text(json.dumps(found, ensure_ascii=False))
    print(f"{len(rows)} drawings, {len(found)} with a font to compare; {sum(m[1] >= 1 for m in found)} score 1 or more")
    print("".join(m[0] for m in found[: a.top]))


if __name__ == "__main__":
    main()
