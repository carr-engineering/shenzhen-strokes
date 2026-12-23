"""Recover how each finished character was put together: library part, box, stroke weights.

A finished stroke is its library stroke moved by the part's scale and offset, its outline then pushed
in or out around the median by one factor (pen.draw). Both are read back from the finished drawing,
so the packer needs nothing but the drawings and where each part came from.
"""
from __future__ import annotations

import collections
import json
import pickle
import re
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / 'partgen'), str(HERE.parent)]          # the pickles hold their classes
ROOT = HERE.parent.parent
OUT = ROOT / "build/partgen"
NUM = re.compile(r"-?[\d.]+")


def ops(text):
    return "".join(c for c in text if c in "MLQCZ")


def points(text):
    return np.array(NUM.findall(text), float).reshape(-1, 2)


def digits():
    return "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz-_"


def project(xy, line):
    """Nearest point of a polyline to every row of xy (pen.project)."""
    a, d = line[:-1], np.diff(line, axis=0)
    t = np.clip(((xy[:, None] - a) * d).sum(-1) / np.maximum((d * d).sum(-1), 1e-6), 0, 1)
    near = a + t[..., None] * d
    k = ((near - xy[:, None]) ** 2).sum(-1).argmin(1)
    return near[np.arange(len(xy)), k]


def matches(sources, want, limit=40):
    """Ways to find these path shapes among the source strokes, in order; unbroken runs come first."""
    n = len(want)
    runs = [list(range(i, i + n)) for i in range(len(sources) - n + 1) if sources[i: i + n] == want]
    out = list(runs)

    def grow(at, done):
        if len(out) >= limit:
            return
        if len(done) == n:
            if done not in runs:
                out.append(list(done))
            return
        for j in range(at, len(sources)):
            if sources[j] == want[len(done)]:
                grow(j + 1, done + [j])
    grow(0, [])
    return out


def solve(src, med, dst, rounds=6):
    """(scale xy, offset xy, weight per stroke, largest control point error) taking src strokes to dst."""
    n = [len(s) for s in src]
    S, T = np.vstack(src), np.vstack(dst)
    f = np.ones(len(src))
    s, t = np.ones(2), np.zeros(2)
    own = np.repeat(np.arange(len(src)), n)
    for k in (0, 1):
        x = S[:, k] - S[:, k].mean()
        v = (x * x).sum()
        s[k] = (x @ T[:, k]) / v if v > 1 else 1.0
    s = np.where(s < 0.05, 1.0, s)
    foot = None
    for r in range(rounds):
        foot = np.vstack([project(a * s, m * s) if len(m) > 1 else np.repeat(m * s, len(a), 0) for a, m in zip(src, med)]) / s
        d = S - foot
        # weights given the box
        t = (T - (foot + d * f[own, None]) * s).mean(0)
        e, g = T - foot * s - t, d * s
        num, den = np.bincount(own, (e * g).sum(1)), np.bincount(own, (g * g).sum(1))
        f = np.clip(num / np.maximum(den, 1e-6), 0.2, 2.6)
        # box given the weights
        M = foot + d * f[own, None]
        for k in (0, 1):
            x = M[:, k] - M[:, k].mean()
            v = (x * x).sum()
            if v > 40:
                s[k] = max((x @ T[:, k]) / v, 0.05)
            t[k] = T[:, k].mean() - s[k] * M[:, k].mean()
    err = np.abs(T - (foot + (S - foot) * f[own, None]) * s - t).max(1)
    return s, t, f, np.maximum.reduceat(err, np.r_[0, np.cumsum(n)[:-1]])


ALPHA = digits()
WORTH = {"M": 1, "L": 1, "Q": 2, "C": 3, "Z": 0}


def unpack(text):
    """(path ops, control points) of a review page drawing: VLQ deltas, x and y in turn."""
    op, _, body = text.partition(" ")
    vals, z, sh = [], 0, 0
    for c in body:
        d = ALPHA.index(c)
        z |= (d & 31) << sh
        sh += 5
        if d < 32:
            vals.append((z >> 1) ^ -(z & 1))
            z = sh = 0
    return op, np.cumsum(np.array(vals, float).reshape(-1, 2), 0)


def drawings():
    """{character: review page record}: the finished drawings, 25,032 characters."""
    out = {}
    for f in sorted((OUT / "explorer/d").glob("*.json"), key=lambda p: int(p.stem)):
        for r in json.loads(f.read_text()):
            out[r["c"]] = r
    return out


def records():
    st = pickle.loads((OUT / "state.pkl").read_bytes())
    return {**st["extra"], **st["base"]}
