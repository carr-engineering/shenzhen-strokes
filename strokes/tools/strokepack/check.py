#!/usr/bin/env python3
"""Decode a pack and compare every stroke, label and grouping with the finished drawings.

    python strokes/tools/strokepack/check.py PACK [--every N] [--over 7]
"""
from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import read  # noqa: E402
import recipe  # noqa: E402
import shape  # noqa: E402

_G = {}


def wiggle(p, n=96):
    """Turning per stroke that cancels itself out: the left-right wobble of an edge, in radians."""
    q = shape.even(np.vstack([p, p[:1]]), n + 1)[:-1]
    v = np.roll(q, -1, 0) - q
    a = np.arctan2(v[:, 1], v[:, 0])
    t = (np.roll(a, -1) - a + np.pi) % (2 * np.pi) - np.pi
    return float(np.minimum(np.maximum(t, 0).sum(), np.maximum(-t, 0).sum()))


def run(a):
    path, rows = a
    if path not in _G:
        _G[path] = read.Pack(Path(path).read_bytes())
    P, out = _G[path], []
    for r in rows:
        h = P.read(r["c"])
        bad = []
        if h is None:
            out.append((r["c"], ["missing"], []))
            continue
        if len(h["strokes"]) != len(r["g"]): bad.append("strokes")  # noqa: E701
        if h["owner"] != r["p"]: bad.append("parts")  # noqa: E701
        if [P.names[p["label"]] for p in h["parts"]] != [p["l"] for p in r["P"]]: bad.append("part labels")  # noqa: E701
        if h["child"] != r["q"]: bad.append("children")  # noqa: E701
        if h["children"] != [(q["op"] or " ", q["l"]) for q in r["Q"]]: bad.append("child labels")  # noqa: E701
        if h["op"].strip() != r["op"]: bad.append("layout")  # noqa: E701
        D = [shape.flatten(*recipe.unpack(g), step=6.0) for g in r["g"]]
        e = [(*shape.apart(d, shape.drawn(v[read.RING])), wiggle(shape.drawn(v[read.RING])) - wiggle(d)) for d, v in zip(D, h["strokes"])]
        out.append((r["c"], bad, [(round(x[0], 1), round(x[2], 2), round(x[3], 2)) for x in e]))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("pack")
    ap.add_argument("--every", type=int, default=1)
    ap.add_argument("--over", type=float, default=7)
    a = ap.parse_args()
    X = list(recipe.drawings().values())[:: a.every]
    with ProcessPoolExecutor(4) as pool:
        R = [x for y in pool.map(run, [(a.pack, X[i: i + 60]) for i in range(0, len(X), 60)]) for x in y]
    hsk = {r[0] for r in json.loads((recipe.OUT / "explorer/index.json").read_text())["chars"] if r[3]}
    h = np.array([x[0] for c, _, s in R if c in hsk for x in s])
    print("HSK only, largest edge error: median %.1f, 99%% %.1f, worst %.1f" % tuple(np.percentile(h, [50, 99, 100])))
    e = np.array([x for _, _, s in R for x in s])
    print(f"{len(R)} characters, {len(e)} strokes; wrong structure: {sum(bool(b) for _, b, _ in R)}", [(c, b) for c, b, _ in R if b][:8])
    print("largest edge error per stroke, of 1024: median %.1f, 95%% %.1f, 99%% %.1f, worst %.1f; typical (rms) %.2f"
          % (*np.percentile(e[:, 0], [50, 95, 99, 100]), e[:, 1].mean()))
    print("extra wobble of the edge (radians): median %.2f, 95%% %.2f, 99%% %.2f, worst %.2f" % tuple(np.percentile(e[:, 2], [50, 95, 99, 100])))
    lumpy = sorted(((max(x[2] for x in s), c) for c, b, s in R if s), reverse=True)
    print("lumpiest:", " ".join(f"{c}{x:.1f}" for x, c in lumpy[:30]))
    worst = sorted(((max(x[0] for x in s), c) for c, b, s in R if s), reverse=True)
    print(f"characters with a stroke over {a.over}: {sum(x > a.over for x, _ in worst)}", " ".join(f"{c}{x:.0f}" for x, c in worst[:40]))
    (recipe.OUT / "pack-errors.json").write_text(json.dumps({c: s for c, _, s in R}, ensure_ascii=False))


if __name__ == "__main__":
    main()
