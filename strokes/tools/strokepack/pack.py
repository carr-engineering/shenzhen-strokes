#!/usr/bin/env python3
"""Pack every finished character into one small file: a shape model, shared parts, and a recipe per character.

    python strokes/tools/strokepack/pack.py OUT.hzp [--step 8] [--clusters 64] [--limit 5]

Input is the review page's drawings (build/partgen/explorer), so what was approved is what is packed.
FORMAT.md describes the file; read.py is the reference decoder and check.py compares every stroke.
"""
from __future__ import annotations

import argparse
import collections
import json
import pickle
import struct
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import coder  # noqa: E402
import groups  # noqa: E402
import read  # noqa: E402
import recipe  # noqa: E402
import shape  # noqa: E402
import shapes  # noqa: E402

OUT = recipe.OUT
GROUP, SHARED = 16, 4                # characters per block, shared parts per block
CENTRE, EXTENT, WEIGHT, PLACE, BUMP = 2.0, 3.0, 0.08, 2.0, 2.0
COMMON = 1.4                          # HSK characters are stored more exactly: people see them most
SHARPER = 1.15                       # shared shapes against single ones: rounding their placement adds error
CLASSES = 30                         # tables for shape amounts, by how large they usually are
OPS = " ⿰⿱⿲⿳⿴⿵⿶⿷⿸⿹⿺⿻⿼⿽"
NS = 2 * shape.SIDE
RING = np.r_[0:shape.SIDE, NS - 2:shape.SIDE:-1]       # outline order; the tips are shared


# ---- step 1: how each character is put together ----------------------------------------------

def fit_some(jobs):
    out = []
    for c, g, parts in jobs:
        g = [recipe.unpack(x)[1] for x in g]
        row = []
        for src, ways, st, md, at in parts:
            best = None
            for idx in ways:
                r = recipe.solve([st[i] for i in idx], [md[i] for i in idx], [g[i] for i in at])
                if best is None or r[3].max() < best[4].max():
                    best = (tuple(idx), *r)
                if r[3].max() < 1.5:
                    break
            row.append((src, best, at))
        out.append((c, row))
    return out


def fits(X, rec):
    """{character: [(source character, (source strokes, scale, offset, weights, errors), own strokes)]}"""
    P = {c: [shape.parse(s) for s in r["strokes"]] for c, r in rec.items()}
    jobs = []
    for c, r in X.items():
        ops, by, row = [g.split(" ")[0] for g in r["g"]], collections.defaultdict(list), []
        for i, p in enumerate(r["p"]):
            by[p].append(i)
        for k, p in enumerate(r["P"]):
            src, want = p.get("f") or c, [ops[i] for i in by[k]]
            have = [o for o, _ in P[src]]
            ways = [by[k]] if src == c and [have[i] for i in by[k]] == want else recipe.matches(have, want)
            if not ways:                                     # drawn from an earlier version: keep it as it is
                src, ways = c, [by[k]]
            row.append((src, ways, [q for _, q in P[src]], [np.asarray(m, float) for m in rec[src]["medians"]], by[k]))
        same = all(len(P[s][w[i]][1]) == len(recipe.unpack(r["g"][a[i]])[1]) for s, W, _, _, a in row for w in W[:1] for i in range(len(a)))
        jobs.append((c, r["g"], row if same else [(s, [], q, m, a) for s, W, q, m, a in row]))
    with ProcessPoolExecutor(4) as pool:
        return dict(x for y in pool.map(fit_some, [jobs[i: i + 120] for i in range(0, len(jobs), 120)]) for x in y)


def kept_fits(X, rec):
    """fits(), remembered until the drawings change."""
    stamp = max(p.stat().st_mtime for p in (*(OUT / "explorer/d").glob("*.json"), OUT / "state.pkl", Path(recipe.__file__)))
    kept = OUT / "pack-fits.pkl"
    if kept.exists() and kept.stat().st_mtime > stamp:
        return pickle.loads(kept.read_bytes())
    F = fits(X, rec)
    kept.write_bytes(pickle.dumps(F))
    return F


class Part:
    """A library part: strokes as (ops, points, median), used by one or many characters."""

    def __init__(self, strokes, label):
        self.strokes, self.label = strokes, label
        self.code = self.pts = None
        self.big = 1.0                       # > 1: must be stored more exactly


def warped(ops, xy, med, s, t, f):
    foot = recipe.project(xy * s, med * s) if len(med) > 1 else np.repeat(med * s, len(xy), 0)
    return ops, foot + (xy * s - foot) * f + t, med * s + t


def library(X, rec, F, hsk):
    """Shared parts (most used first) and, per character, how each of its parts is made."""
    uses = collections.defaultdict(list)
    for c, row in F.items():
        for k, (src, best, at) in enumerate(row):
            if best is not None and best[4].max() <= (2.5 if c in hsk else 4.5):
                uses[(src, best[0])].append((c, k))
    shared, made = [], {}
    for key in sorted((k for k, v in uses.items() if len(v) > 1), key=lambda k: (-len(uses[k]), k)):
        src, idx = key
        label = collections.Counter(X[c]["P"][k]["l"] for c, k in uses[key]).most_common(1)[0][0]
        B = [F[c][k][1] for c, k in uses[key]]
        s = np.exp(np.median(np.log([b[1] for b in B]), 0))
        P = [shape.parse(rec[src]["strokes"][i]) for i in idx]
        M = [np.asarray(rec[src]["medians"][i], float) for i in idx]
        lo = np.min([p.min(0) for _, p in P], 0)
        hi = np.max([p.max(0) for _, p in P], 0)
        t = np.median([b[1] * (lo + hi) / 2 + b[2] for b in B], 0) - s * (lo + hi) / 2
        f = np.exp(np.mean(np.log([b[3] for b in B]), 0))
        for (c, k), b in zip(uses[key], B):
            made[c, k] = (len(shared), b[1] / s, b[2] - t * b[1] / s, b[3] / f)
        part = Part([warped(o, p, m, s, t, g) for (o, p), m, g in zip(P, M, f)], label)
        part.big = (COMMON if any(c in hsk for c, _ in uses[key]) else 1) * SHARPER * max(1.0, float(np.percentile([(b[1] / s).max() for b in B], 95)))
        shared.append(part)
    return shared, made


def alone(X, rec, F, c, k, hsk):
    """A part kept exactly as this character draws it."""
    src, best, at = F[c][k]
    out = []
    for j, i in enumerate(at):
        ops, p = recipe.unpack(X[c]["g"][i])
        if best is not None and best[4].max() <= 40:
            m = np.asarray(rec[src]["medians"][best[0][j]], float) * best[1] + best[2]
        else:
            m, q = np.asarray(rec[c]["medians"][i], float), shape.parse(rec[c]["strokes"][i])[1]
            m = (m - q.min(0)) / np.maximum(np.ptp(q, axis=0), 1) * np.ptp(p, axis=0) + p.min(0)
        out.append((ops, p, m))
    part = Part(out, X[c]["P"][k]["l"])
    part.big = COMMON if c in hsk else 1.0
    return part


# ---- step 2: shapes ---------------------------------------------------------------------------

def settled(v, dense, limit=1.5, most=40):
    """Move sample points onto corners the even sampling cut off, keeping them in order along the outline."""
    ring, n = v[RING].copy(), len(dense)
    at = ((ring[:, None] - dense[None]) ** 2).sum(-1).argmin(1)
    step = (np.diff(at) + n // 2) % n - n // 2
    if (step < 0).sum() > (step > 0).sum():
        dense, at = dense[::-1], n - 1 - at
    rel = np.maximum.accumulate(np.r_[0, np.where((d := (at[1:] - at[0]) % n) > n - 4, 0, d)])
    fixed, skip = np.zeros(len(ring), bool), np.zeros(n, bool)
    for _ in range(most):
        line = shape.smooth(ring, 3)
        s, d = line, np.roll(line, -1, 0) - line
        t = np.clip(((dense[:, None] - s) * d).sum(-1) / np.maximum((d * d).sum(-1), 1e-9), 0, 1)
        far = ((dense[:, None] - s - t[..., None] * d) ** 2).sum(-1).min(1)
        far[skip] = 0
        i = int(far.argmax())
        if far[i] <= limit**2:
            break
        r = (i - at[0]) % n
        k = int(np.searchsorted(rel, r))
        near = sorted({k - 1, k % len(ring)}, key=lambda j: min((rel[j] - r) % n, (r - rel[j]) % n) + 1e6 * (j in (0, shape.SIDE - 1)))
        near = [j for j in near if not fixed[j]]
        if not near or (near[0] == 0 and k > 1 and r < n - 8):
            skip[i] = True
            continue
        j = near[0]
        ring[j], fixed[j] = dense[i], True
        if j:
            rel[j] = r
    v = v.copy()
    v[RING] = ring
    v[shape.SIDE], v[NS - 1] = v[0], v[shape.SIDE - 1]
    return v


def picked(v, dense):
    """For odd outlines: per side, the outline's own points, each next one where the polygon is furthest off."""
    n, a = len(dense), [int(((dense - v[k]) ** 2).sum(1).argmin()) for k in (0, shape.SIDE - 1)]
    mid = int(((dense - v[shape.SIDE // 2]) ** 2).sum(1).argmin())
    if (mid - a[0]) % n > (a[1] - a[0]) % n:
        dense, a = dense[::-1], [n - 1 - k for k in a]
    if min((a[1] - a[0]) % n, (a[0] - a[1]) % n) < n // 8:       # 〇: its tips meet, so cut the ring in half
        a[1] = (a[0] + n // 2) % n
    if n < 3 * shape.SIDE:
        return v
    run = [dense[np.arange(a[0], a[0] + (a[1] - a[0]) % n + 1) % n], dense[np.arange(a[1], a[1] + (a[0] - a[1]) % n + 1) % n][::-1]]
    out = v.copy()
    for side, line in enumerate(run):
        keep = [0, len(line) - 1]
        while len(keep) < shape.SIDE:
            best = (-1.0, 0)
            for i, j in zip(keep, keep[1:]):
                if j - i > 1:
                    d = line[j] - line[i]
                    w = line[i + 1: j] - line[i]
                    t = np.clip((w @ d) / max(d @ d, 1e-9), 0, 1)
                    e = np.linalg.norm(w - t[:, None] * d, axis=1) + 0.01 * np.minimum(np.arange(1, j - i), np.arange(j - i - 1, 0, -1))
                    best = max(best, (float(e.max()), i + 1 + int(e.argmax())))
            keep = sorted([*keep, best[1]])
        out[side * shape.SIDE: (side + 1) * shape.SIDE] = line[keep]
    return out


def settle(v, dense):
    """The sampling of an outline that draws it best."""
    def off(u):
        return shape.apart(dense, shape.smooth(u[RING], 3))[0]
    e = off(v)
    if e <= 1.5:
        return v
    best = min(((off(u), k, u) for k, u in enumerate((settled(v, dense), v))), key=lambda x: x[:2])
    if best[0] > 3:
        best = min(best, (off(u := picked(v, dense)) + 1, 2, u), key=lambda x: x[:2])
    return best[2]


def corners(m, true, limit=3.0):
    """The centreline samples, moved onto corners they cut off."""
    m = m.copy()
    q = shape.even(true, 60) if len(true) > 1 else true
    for _ in range(6):
        d = np.diff(m, axis=0)
        t = np.clip(((q[:, None] - m[:-1]) * d).sum(-1) / np.maximum((d * d).sum(-1), 1e-9), 0, 1)
        e = ((q[:, None] - m[:-1] - t[..., None] * d) ** 2).sum(-1)
        i = int(e.min(1).argmax())
        if e[i].min() <= limit**2:
            break
        k = int(e[i].argmin())
        m[min(max(k + (t[i, k] > 0.5), 1), len(m) - 2)] = q[i]
    return m


def vectors(strokes):
    D = [shape.flatten(o, p) for o, p, _ in strokes]
    V = [settle(shape.vector(*s), d) for s, d in zip(strokes, D)]
    for v, (_, _, m) in zip(V, strokes):
        v[NS:] = corners(v[NS:], np.asarray(m, float))
    return np.array(V, np.float32), D


KERNEL = np.array([0.2, 0.7, 1.0, 0.7, 0.2])


def bump(ring, at, move):
    n = len(ring)
    for j, w in zip((-2, -1, 0, 1, 2), KERNEL):
        ring[(at + j) % n] += w * move


def mend(v, dense, limit, most=8):
    """Small local moves that bring a rebuilt outline within the limit: [(ring index, dx, dy)]."""
    ring, out = v[RING].copy(), []
    while True:
        s, d = ring, np.roll(ring, -1, 0) - ring
        T = np.clip(((dense[:, None] - s) * d).sum(-1) / np.maximum((d * d).sum(-1), 1e-9), 0, 1)
        gap = dense[:, None] - (s + T[..., None] * d)
        e = (gap**2).sum(-1)
        k = e.argmin(1)
        far = np.sqrt(e[np.arange(len(k)), k])
        s2, d2 = dense, np.roll(dense, -1, 0) - dense
        T2 = np.clip(((ring[:, None] - s2) * d2).sum(-1) / np.maximum((d2 * d2).sum(-1), 1e-9), 0, 1)
        gap2 = s2 + T2[..., None] * d2 - ring[:, None]
        e2 = (gap2**2).sum(-1)
        k2 = e2.argmin(1)
        far2 = np.sqrt(e2[np.arange(len(k2)), k2])
        worst = max(far.max(), far2.max())
        if worst <= limit or len(out) == most:
            return out, worst
        if far.max() >= far2.max():
            i = int(far.argmax())
            at, move = (k[i] + (T[i, k[i]] > 0.5)) % len(ring), gap[i, k[i]]
        else:
            at = int(far2.argmax())
            move = gap2[at, k2[at]]
        q = np.rint(move / BUMP).astype(int)
        if not q.any():
            return out, worst
        out.append((int(at), int(q[0]), int(q[1])))
        bump(ring, at, q * BUMP)


def mend_some(a):
    return [mend(v, d, limit) for v, d, limit in a]


def gap(v, dense):
    return shape.apart(dense, shape.smooth(shape.calm(v[RING]), 3))[0]


def gap_some(a):
    return [gap(*x) for x in a]


def pooled(f, items, size):
    with ProcessPoolExecutor(4) as pool:
        return list(pool.map(f, [items[i: i + size] for i in range(0, len(items), size)]))


FEATURES = 15


def features(prev, cur):
    """What a stroke's position is guessed from: the previous stroke as placed, this one's shape around 0."""
    S = shape.SIDE
    a, b = prev[:NS].min(0), prev[:NS].max(0)
    u, v = cur[:NS].min(0), cur[:NS].max(0)
    return np.r_[1.0, (a + b) / 2, b - a, prev[0], prev[S - 1], v - u, cur[0], cur[S - 1]]


def prepare(parts):
    R = pooled(vectors, [s for p in parts for s in p.strokes], 600)
    V = np.concatenate([r[0] for r in R]).astype(float)
    mid = (V[:, :NS].min(1) + V[:, :NS].max(1)) / 2
    return V - mid[:, None], mid, [d for r in R for d in r[1]]


LAYERS = 1
EXACT = 3                            # a stroke that needs this many local moves is stored point by point


def code_shapes(parts, ready, a, M, fine, G, limit, log, step):
    """Code every stroke of these parts: cluster a[i], amounts, position; where the limit asks for it, up to
    two layers of learned corrections (fine), and local moves for the last few. Returns (fine, G)."""
    X, mid, dense = ready
    Q, Y = [None] * len(X), np.empty_like(X)
    for j, m in enumerate(M):
        i = np.flatnonzero(a == j)
        if len(i):
            q = m.amounts(X[i])
            Y[i] = m.rebuild(q)
            for r, z in zip(i, q):
                Q[r] = z
    big = [p.big for p in parts for _ in p.strokes]
    more = [[] for _ in X]
    for layer in range(LAYERS):
        gaps = np.array([x for y in pooled(gap_some, [(Y[i] + mid[i], dense[i]) for i in range(len(X))], 600) for x in y])
        off = np.flatnonzero(gaps > limit / np.array(big))
        log(f"layer {layer + 1}: {len(off)} of {len(X)} strokes over the limit")
        if not len(off):
            break
        R = np.concatenate([shapes.across(M[a[i]].mean, (X[i] - Y[i])[None]) for i in off])
        if fine is None:
            fine, near = shapes.train(R, 12, step * 0.75, 0.6, plain=True)
            log(f"{len(fine)} correction clusters, {sum(len(m.dirs) for m in fine)} directions")
        else:
            near = shapes.nearest(R, fine, step * 0.75)
        for j, m in enumerate(fine):
            i = np.flatnonzero(near == j)
            if len(i):
                q = m.amounts(R[i])
                Y[off[i]] += m.rebuild(q)
                for r, z in zip(off[i], q):
                    more[r].append((j, z))
    fixes = [x for y in pooled(mend_some, [(Y[i] + mid[i], dense[i], limit / big[i]) for i in range(len(X))], 600) for x in y]
    log(f"{len(X)} strokes: {sum(bool(f) for f, _ in fixes)} mended with {sum(len(f) for f, _ in fixes)} moves, "
        f"{sum(e > limit / b for (_, e), b in zip(fixes, big))} still over the limit")
    exact = {i for i, (f, e) in enumerate(fixes) if len(f) >= EXACT or e > limit / big[i]}
    log(f"{len(exact)} strokes stored point by point")
    if G is None:                                             # learn to guess a stroke's position from the one before
        first, n = np.zeros(len(X), bool), 0
        for p in parts:
            first[n] = True
            n += len(p.strokes)
        A = np.array([features(Y[i - 1] + mid[i - 1], Y[i]) if not first[i] else np.zeros(FEATURES) for i in range(len(X))])
        G = np.zeros((len(M), 2, FEATURES), int)
        for j in range(len(M)):
            i = np.flatnonzero((a == j) & ~first)
            if len(i) > 30:
                K = A[i].T @ A[i] + np.diag(np.r_[1e-3, np.full(FEATURES - 1, 3000.0)])
                G[j] = np.rint(np.linalg.solve(K, A[i].T @ mid[i]).T * np.r_[4.0, np.full(FEATURES - 1, 512.0)]).astype(int)
    n = 0
    for p in parts:
        p.code, p.pts, prev = [], [], None
        p.err = [2.5 if n + i in exact else fixes[n + i][1] for i in range(len(p.strokes))]
        for _ in p.strokes:
            guess = np.array([512.0, 388.0]) if prev is None else (G[a[n]] * read.UNIT) @ features(prev, Y[n])
            z = np.rint((mid[n] - guess) / PLACE).astype(int)
            v = Y[n] + guess + z * PLACE
            prev = v.copy()
            ring = v[RING]
            moves = fixes[n][0]
            if n in exact:
                moves = np.rint((X[n] - Y[n]) / BUMP).astype(int)
                v, ring = v + moves * BUMP, None
            else:
                for at, x, y in moves:
                    bump(ring, at, np.array([x, y]) * BUMP)
                v[RING] = ring
            v[RING] = shape.calm(v[RING])
            v[shape.SIDE] = v[0]
            v[NS - 1] = v[shape.SIDE - 1]
            p.code.append((int(a[n]), Q[n], z, moves, more[n]))
            p.pts.append(v)
            n += 1
    return fine, G


def rounded(part, made):
    """The whole numbers a character stores to place a shared part: (x, w, y, h), stroke weights."""
    _, s, t, f = made
    P = np.vstack([v[:NS] for v in part.pts])
    lo, hi = P.min(0), P.max(0)
    ext, mid = np.maximum(hi - lo, 1), (lo + hi) / 2
    c = np.rint((mid * s + t - mid) / CENTRE)
    e = np.maximum(np.rint((s - 1) * ext / EXTENT), -np.floor(0.9 * ext / EXTENT))
    return [int(c[0]), int(e[0]), int(c[1]), int(e[1])], [int(v) for v in np.rint(np.log(f) / WEIGHT)]


def misses(jobs):
    """Largest edge error of each placed part."""
    out = []
    for key, pts, box, w, g, limit in jobs:
        V = read.Pack.place(None, pts, box, w)
        if max(shape.apart(shape.flatten(*recipe.unpack(x), step=6.0), shape.smooth(v[RING], 3))[0] for x, v in zip(g, V)) > limit:
            out.append(key)
    return out


# ---- step 3: writing --------------------------------------------------------------------------

def uv(n):
    out = bytearray()
    while n > 127:
        out.append(n & 127 | 128)
        n >>= 7
    out.append(n)
    return bytes(out)


def classes(M, fine, parts):
    """A table class per cluster direction, by its mean amount; and the previous-cluster groups."""
    tot = [np.zeros(len(m.dirs)) for m in M]
    n = np.zeros(len(M))
    follow = np.full((len(M) + 1, len(M)), 0.02)
    for p in parts:
        prev = len(M)
        for j, q, _, _, _ in p.code:
            tot[j] += np.abs(q)
            n[j] += 1
            follow[prev, j] += 1
            prev = j
    cls = [np.clip(np.rint(3 * np.log2(t / max(k, 1) + 0.03) + 13), 0, CLASSES - 1).astype(int) for t, k in zip(tot, n)]
    big, m = [np.zeros(len(f.dirs)) for f in fine], np.zeros(len(fine))
    for p in parts:
        for *_, more in p.code:
            for j, q in more:
                big[j] += np.abs(q)
                m[j] += 1
    cls += [np.clip(np.rint(3 * np.log2(t / max(k, 1) + 0.03) + 13), 0, CLASSES - 1).astype(int) for t, k in zip(big, m)]
    P = follow / follow.sum(1, keepdims=True)
    w = follow.sum(1)
    grp = np.argsort(np.argsort(-w)) % 8
    for _ in range(20):                                       # group rows whose successors look alike
        C = np.array([follow[grp == g].sum(0) + 0.02 for g in range(8)])
        C /= C.sum(1, keepdims=True)
        grp = (-(P[:, None] * np.log2(C[None])).sum(-1)).argmin(1)
    return cls, grp


def note_part(n, p, cls, grp):
    base = prev = len(grp) - 1
    for i, (j, q, z, moves, more) in enumerate(p.code):
        n.sym(f"c{grp[prev]}", j)
        for k, v in zip(cls[j], q):
            n.num(f"q{k}", v)
        n.sym("more", len(more))
        for f, amounts in more:
            n.sym("fine", f)
            for k, v in zip(cls[base + f], amounts):
                n.num(f"q{k}", v)
        for k in (0, 1):
            n.num(f"{'p' if i else 'f'}{k}", z[k])
        whole = isinstance(moves, np.ndarray)
        n.cnt("m", EXACT if whole else len(moves))
        if whole:
            for v in np.diff(moves, axis=0, prepend=0).ravel():
                n.num("e", v)
        for at, x, y in () if whole else moves:
            n.raw(6, at)
            n.num("b", x)
            n.num("b", y)
        prev = j


CONTEXTS = ([f"c{i}" for i in range(8)] + [f"q{i}" for i in range(CLASSES)] + ["p0", "p1", "f0", "f1", "m", "b", "e", "more", "fine"]
            + ["basis", "mean", "shift", "class", "guess", "size", "bytes", "label", "start", "glyph"]
            + ["gap", "parts", "op", "ref", "rank", "x", "w", "y", "h"] + [f"t{i}" for i in range(5)]
            + ["solo", "mixed", "owner", "radical", "kids", "kid", "kidop", "named"])


def note_model(M, G, cls, grp):
    """One stream per cluster, so a reader can unpack only the ones it meets."""
    out = []
    for m, g, c in zip(M, [*G, *([None] * (len(M) - len(G)))], cls):
        n = coder.Notes()
        n.cnt("shift", len(m.dirs))
        for v in np.diff(m.zm, axis=0, prepend=0).ravel():
            n.num("mean", v)
        for v in g.ravel() if g is not None else ():
            n.num("guess", v)
        for s, k, z in zip(m.shift, c, m.zb):
            n.cnt("shift", s)
            n.cnt("class", k)
            for v in np.diff(z, axis=0, prepend=0).ravel():
                n.num("basis", v)
        out.append(n)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out")
    ap.add_argument("--step", type=float, default=8.0)
    ap.add_argument("--clusters", type=int, default=64)
    ap.add_argument("--limit", type=float, default=6.5, help="largest edge error of a stored shape, of 1024")
    ap.add_argument("--placed", type=float, default=9.0, help="largest edge error of a shared shape where it is used")
    a = ap.parse_args()
    t0 = time.time()
    log = lambda s: print(f"[{time.time() - t0:5.1f}s] {s}", flush=True)  # noqa: E731
    X, rec = recipe.drawings(), recipe.records()
    F = kept_fits(X, rec)
    log(f"{len(X)} characters, {sum(map(len, F.values()))} parts")
    hsk = {r[0] for r in json.loads((OUT / "explorer/index.json").read_text())["chars"] if r[3]}
    shared, made = library(X, rec, F, hsk)
    order = sorted(X, key=ord)
    solo = {(c, k): alone(X, rec, F, c, k, hsk) for c in order for k in range(len(F[c])) if (c, k) not in made}
    log(f"{len(shared)} shared parts used {len(made)} times, {len(solo)} parts used once")
    parts = shared + list(solo.values())
    ready = prepare(parts)
    M, near = shapes.train(ready[0], a.clusters, a.step, 0.5)
    log(f"{len(M)} clusters, {sum(len(m.dirs) for m in M)} directions")
    fine, G = code_shapes(parts, ready, near, M, None, None, a.limit, log, a.step)
    jobs = [((c, k), shared[m[0]].pts, *rounded(shared[m[0]], m), [X[c]["g"][i] for i in F[c][k][2]], a.placed / (COMMON if c in hsk else 1))
            for (c, k), m in made.items() if max(shared[m[0]].err) * m[1].max() + F[c][k][1][4].max() + 25 * abs(np.log(m[3])).max() > a.placed / (COMMON if c in hsk else 1) - 2]   # the others cannot
    poor = sorted(x for y in pooled(misses, jobs, 400) for x in y)
    log(f"{len(poor)} uses of shared parts miss by more than {a.placed}: stored on their own")
    if poor:
        extra = [alone(X, rec, F, c, k, hsk) for c, k in poor]
        ready = prepare(extra)
        code_shapes(extra, ready, shapes.nearest(ready[0], M, a.step), M, fine, G, a.limit, log, a.step)
        for key, p in zip(poor, extra):
            solo[key] = p
            del made[key]
    left = collections.Counter(m[0] for m in made.values())
    keep = sorted(left, key=lambda r: (-left[r], r))
    renum = {r: i for i, r in enumerate(keep)}
    shared = [shared[r] for r in keep]
    made = {k: (renum[m[0]], *m[1:]) for k, m in made.items()}
    parts = shared + list(solo.values())
    cls, grp = classes(M, fine, parts)

    names = collections.Counter(p.label for p in parts)
    for c in order:
        for q in X[c]["Q"]:
            names[q["l"]] += 1
    # by use, but inside a run of equally long codes by code point: the list itself is then cheap too
    names = [l for l, _ in sorted(names.items(), key=lambda x: (-x[1], x[0]))]
    names = {l: i for i, l in enumerate(x for _, x in sorted(
        (coder.count(i)[0], l) for i, l in enumerate(names)))}

    chars, prevrefs, kinds = [], [], collections.Counter()
    for g in range(0, len(order), GROUP):
        n, tail, prevrefs = coder.Notes(), [], []
        for i, c in enumerate(order[g: g + GROUP]):
            r, row = X[c], F[c]
            if i:
                n.cnt("gap", ord(c) - ord(order[g + i - 1]) - 1)
            n.cnt("parts", len(row) - 1)
            n.sym("op", OPS.index(r["op"] or " "))
            refs = []
            for k, (_, _, at) in enumerate(row):
                if (c, k) in solo:
                    n.sym("ref", 0)
                    n.cnt("solo", len(at) - 1)
                    n.cnt("label", names[solo[c, k].label])
                    tail.append(solo[c, k])
                    refs.append(-1)
                    continue
                ref = made[c, k][0]
                box, weights = rounded(shared[ref], made[c, k])
                same = k < len(prevrefs) and prevrefs[k] == ref
                n.sym("ref", (1 if same else 2) + 2 * (r["P"][k]["l"] != shared[ref].label))
                if not same:
                    n.cnt("rank", ref)
                if r["P"][k]["l"] != shared[ref].label:
                    n.cnt("label", names[r["P"][k]["l"]])
                refs.append(ref)
                for name, v in zip("xwyh", box):
                    n.num(name, v)
                last = 0
                for v in weights:
                    n.num(f"t{np.clip(last, -2, 2) + 2}", v)
                    last = v
            prevrefs = refs
            whole = [p for p, (_, _, at) in enumerate(row) for _ in at]
            n.sym("mixed", whole != r["p"])
            if whole != r["p"]:
                for p in r["p"]:
                    n.sym("owner", p)
            rad = set(r["r"])
            hit = [k for k, (_, _, at) in enumerate(row) if rad and rad == set(at)]
            n.cnt("radical", hit[0] + 2 if hit else 1 if rad else 0)
            if rad and not hit:
                for i2 in range(len(r["p"])):
                    n.raw(1, i2 in rad)
            kid = [sorted({q for p, q in zip(r["p"], r["q"]) if p == k}) for k in range(len(row))]
            plain = all(len(q) == 1 for q in kid)
            n.cnt("kids", (len(r["Q"]) - 1) * 2 + (not plain))
            if len(r["Q"]) > 1:
                for q in ([q[0] for q in kid] if plain else r["q"]):
                    n.sym("kid", q)
            for q, info in enumerate(r["Q"]):
                n.sym("kidop", OPS.index(info["op"] or " "))
                mine = [k for k in range(len(row)) if kid[k] == [q]]
                easy = len(mine) == 1 and r["P"][mine[0]]["l"] == info["l"]
                n.sym("named", easy)
                if not easy:
                    n.cnt("label", names[info["l"]])
        for p in tail:
            note_part(n, p, cls, grp)
        chars.append(n)
    lib = []
    for g in range(0, len(shared), SHARED):
        n = coder.Notes()
        for p in shared[g: g + SHARED]:
            note_part(n, p, cls, grp)
        lib.append(n)
    model = note_model(M + fine, G, cls, grp)

    # the directory needs the block sizes, the tables need the directory: sizes settle in two rounds
    sizes = [[300] * len(chars), [300] * len(lib), [1000] * len(model)]
    for _ in range(4):
        head = coder.Notes()
        for p in shared:
            head.cnt("size", len(p.strokes) - 1)
            head.cnt("label", names[p.label])
        last = 0
        for g in range(0, len(order), GROUP):
            head.cnt("start", ord(order[g]) - last)
            last = ord(order[g])
        last = 0
        for l in names:
            head.num("glyph", ord(l) - last if len(l) == 1 else -last)
            last = ord(l) if len(l) == 1 else 0
        for row in sizes:
            for v in row:
                head.cnt("bytes", v)
        freq = coder.tables([head, *chars, *lib, *model], CONTEXTS)
        blocks = [[coder.encode(n.items, freq) for n in row] for row in (chars, lib, model)]
        new = [[len(b) for b in row] for row in blocks]
        if new == sizes:
            break
        sizes = new
    text = "\n".join([*(l for l in names if len(l) > 1), *groups.lines(order)]).encode()
    tab = b"".join(uv(len(freq[c])) + b"".join(uv(v) for v in freq[c]) for c in CONTEXTS)
    group = bytes(int(v) for v in grp)
    h = coder.encode(head.items, freq)
    out = b"HZP1" + b"".join(uv(v) for v in (len(order), len(shared), len(M), len(fine), GROUP, SHARED, len(names), len(tab), len(h), len(text)))
    pieces = {"header": out, "tables": group + tab, "directory": h, "labels": text,
              "model": b"".join(blocks[2]), "shared parts": b"".join(blocks[1]), "characters": b"".join(blocks[0])}
    data = b"".join(pieces.values())
    data += struct.pack(">I", __import__("zlib").crc32(data))
    Path(a.out).write_bytes(data)
    log(f"{a.out}: {len(data):,} bytes")
    for k, v in pieces.items():
        print(f"  {k:13} {len(v):9,}")
    # where the bits go
    cost = collections.Counter()
    for n in [head, *chars, *lib, *model]:
        for ctx, s, w, _ in n.items:
            k = "raw" if ctx is None else ctx if ctx in ("basis", "mean", "label", "rank", "bytes", "named", "solo") else ctx[0] if ctx[0] in "cqpft" and ctx[1:].isdigit() else ctx
            cost[k] += w + (0 if ctx is None else 12 - np.log2(freq[ctx][s]))
    print("  KB:", ", ".join(f"{k} {v / 8000:.1f}" for k, v in cost.most_common()))


if __name__ == "__main__":
    main()
