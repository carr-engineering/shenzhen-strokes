"""Place a shared part drawing into a box: scale, even the stroke weight, keep every join.

All geometry stays in floats until the finished stroke is written. Outlines are arrays of control
points, sampled through a cached template, so a part costs well under a millisecond.
"""
from __future__ import annotations

from functools import lru_cache

import cv2
import numpy as np

import generate_stroke_data as codec
from generate import SHORT, length
from standard import stroke_class

LIMITS = (0.22, 2.2)      # how far one stroke's weight may be corrected
BAND = (0.86, 1.17)       # finished weight against the usual one for that kind of stroke
DOT = (0.75, 1.35)


class Path:
    """A parsed outline: control points plus the index and weights that sample it."""

    def __init__(self, text):
        cmds = codec.parse_path(text)
        self.ops = [(op, len(c) // 2) for op, c in cmds]
        self.xy = np.array([v for _, c in cmds for v in c], float).reshape(-1, 2)
        seg, at, cur = [], 0, 0
        for op, n in self.ops:
            if op in "LQC":
                seg.append([cur, *range(at, at + n)])
            if n:
                at += n
                cur = at - 1
        chord = max((np.linalg.norm(self.xy[s[-1]] - self.xy[s[0]]) for s in seg), default=1)
        k = int(np.clip(np.ceil(chord / 8), 3, 24))
        t = np.arange(1, k + 1) / k
        u = 1 - t
        table = {2: [u, t], 3: [u * u, 2 * u * t, t * t], 4: [u**3, 3 * u * u * t, 3 * u * t * t, t**3]}
        self.index = np.array([s + [0] * (4 - len(s)) for s in seg])
        zero = np.zeros_like(t)
        self.mix = np.array([np.stack(table[len(s)] + [zero] * (4 - len(s)), 1) for s in seg])

        self.ink = self.sample(self.xy)
        self.box = (*self.xy.min(0), *self.xy.max(0))

    def sample(self, xy):
        return np.einsum("skc,scd->skd", self.mix, xy[self.index]).reshape(-1, 2)

    def text(self, xy):
        q, at, out = np.rint(xy).astype(int), 0, []
        for op, n in self.ops:
            out.append(op)
            out.extend(map(str, q[at: at + n].ravel()))
            at += n
        return " ".join(out)


class Curves:
    """Usual stroke widths by stroke count, as tables: density(n) and target(stroke class, n)."""

    def __init__(self, corpus):
        from generate import density_curve
        from standard import class_widths
        d, t = density_curve(corpus), class_widths(corpus)
        self.d = [d(n) for n in range(37)]
        self.t = [[t(c, n) for n in range(37)] for c in range(5)]

    def density(self, n):
        return self.d[min(n, 36)]

    def target(self, c, n):
        return self.t[c][min(n, 36)]


path = lru_cache(maxsize=6000)(Path)


def shoelace(p):
    x, y = p[:, 0], p[:, 1]
    return abs(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1))) / 2


def project(xy, line):
    """Nearest point of a polyline to every row of xy."""
    a, d = line[:-1], np.diff(line, axis=0)
    t = np.clip(((xy[:, None] - a) * d).sum(-1) / np.maximum((d * d).sum(-1), 1e-6), 0, 1)
    near = a + t[..., None] * d
    k = ((near - xy[:, None]) ** 2).sum(-1).argmin(1)
    return near[np.arange(len(xy)), k]


def touch(a, b, k=0.25):
    """Pixels two sampled outlines share, on a quarter-size grid cut to where their boxes meet."""
    lo = np.maximum(a.min(0), b.min(0)) - 4
    hi = np.minimum(a.max(0), b.max(0)) + 4
    if (hi <= lo).any():
        return 0
    w, h = np.ceil((hi - lo) * k).astype(int) + 1
    ims = []
    for p in (a, b):
        im = np.zeros((h, w), np.uint8)
        cv2.fillPoly(im, [np.rint((p - lo) * k * 16).astype(np.int32)], 1, shift=4)
        ims.append(im)
    return int(cv2.countNonZero(ims[0] & ims[1]))


@lru_cache(maxsize=20000)
def joins(paths):
    """Pairs of strokes that touch in a drawing (scaling a drawing never changes this)."""
    s = [path(p).ink for p in paths]
    return tuple((i, j) for i in range(len(s)) for j in range(i + 1, len(s)) if touch(s[i], s[j]) >= 3)


def box_of(rec, idx):
    """x0, x1, y0, y1 of some strokes (fit_experiment.bbox, from the cache)."""
    b = np.array([path(rec["strokes"][i]).box for i in idx])
    x0, y0, x1, y1 = b[:, 0].min(), b[:, 1].min(), b[:, 2].max(), b[:, 3].max()
    return x0, max(x1, x0 + 20), y0, max(y1, y0 + 20)


def draw(rec, sidx, sbox, box, n, density, target, keep=False):
    """[(path text, median, sampled outline)] for strokes sidx of rec, moved from sbox into box."""
    o, d = np.array([sbox[0], sbox[2]], float), np.array([sbox[1] - sbox[0], sbox[3] - sbox[2]], float)
    q, e = np.array([box[0], box[2]], float), np.array([box[1] - box[0], box[3] - box[2]], float)
    scale = e / d
    ratio = density(n) / density(len(rec["strokes"]))
    texts = tuple(rec["strokes"][j] for j in sidx)
    P = [path(t) for t in texts]
    flat, near, meds, f = [], [], [], []
    for p, j in zip(P, sidx):
        m0 = np.asarray(rec["medians"][j], float)
        m, xy = (m0 - o) * scale + q, (p.xy - o) * scale + q
        l0, l1 = length(m0), length(m)
        g = 1.0
        if min(l0, l1) >= 25:
            w0, w1 = shoelace(p.ink) / l0, shoelace(p.sample(xy)) / l1
            if l1 < SHORT or l0 < SHORT:
                g = float(np.clip(w0 * ratio * np.sqrt(l1 / l0 / max(ratio, 0.1)).clip(0.8, 1.2) / w1, *DOT))
            else:
                usual = target(stroke_class(m), n)
                want = np.sqrt(w0 * ratio * usual)
                if keep:                              # a hand-drawn whole: only pull in outliers
                    want = w1
                g = float(np.clip(np.clip(want, BAND[0] * usual, BAND[1] * usual) / w1, *LIMITS))
                if keep and 0.75 < w1 / usual < 1.35:
                    g = 1.0
        flat.append(xy)
        near.append(project(xy, m) if len(m) > 1 else np.repeat(m, len(xy), 0))
        meds.append(m)
        f.append(g if abs(g - 1) > 0.02 else 1.0)
    out = [a + (x - a) * g for x, a, g in zip(flat, near, f)]
    ink = [p.sample(x) for p, x in zip(P, out)]
    pairs = joins(texts) if len(P) > 1 else ()
    for step in (0.5, 0.0):                            # thinning pulled a join apart: thin less
        lost = {k for i, j in pairs if min(f[i], f[j]) < 1 and touch(ink[i], ink[j]) < 2 for k in (i, j) if f[k] < 1}
        if not lost:
            break
        for i, j in pairs:                             # first let the thinner stroke reach over the small gap
            if touch(ink[i], ink[j]) < 2:
                a, b = (i, j) if f[i] <= f[j] else (j, i)
                d = np.linalg.norm(ink[a][:, None] - ink[b][None], axis=-1)
                x, y = np.unravel_index(d.argmin(), d.shape)
                if d[x, y] < 30:                   # a longer reach would bend the stroke
                    at, step_ = ink[a][x].copy(), (ink[b][y] - ink[a][x]) * (1 + 7 / max(d[x, y], 1))
                    out[a] = out[a] + step_ * np.exp(-(np.linalg.norm(out[a] - at, axis=1, keepdims=True) / 45) ** 2)
                    ink[a] = P[a].sample(out[a])
        lost = {k for i, j in pairs if min(f[i], f[j]) < 1 and touch(ink[i], ink[j]) < 2 for k in (i, j) if f[k] < 1}
        if not lost:
            break
        for k in lost:
            f[k] = f[k] ** step if step else 1.0
            out[k] = near[k] + (flat[k] - near[k]) * f[k]
            ink[k] = P[k].sample(out[k])
    # the new weights changed the part's extent: bring it back into its box
    lo, hi = np.min([x.min(0) for x in out], 0), np.max([x.max(0) for x in out], 0)
    s = np.where(e > 130, e / np.maximum(hi - lo, 1), 1.0).clip(0.85, 1.15)
    c0, c1 = (lo + hi) / 2, q + e / 2
    fin = lambda x: (x - c0) * s + c1                  # noqa: E731
    return [(p, fin(x), fin(m), fin(i)) for p, x, m, i in zip(P, out, meds, ink)]
