"""Turn a stroke (outline path + median) into a fixed-length vector of corresponding points, and measure drawings.

The outline is cut at the stroke's two tips into a left and a right side, each sampled at SIDE points
spaced closer where the outline bends. The median follows as MED evenly spaced points.
"""
from __future__ import annotations

import re

import numpy as np

SIDE, MED = 32, 8
TOKEN = re.compile(r"[MLQCZ]|-?[\d.]+")
WORTH = {"M": 1, "L": 1, "Q": 2, "C": 3, "Z": 0}


def parse(text):
    """(ops, control points) of an SVG path in absolute M L Q C Z."""
    tok = TOKEN.findall(text)
    return "".join(t for t in tok if t in WORTH), np.array([t for t in tok if t not in WORTH], float).reshape(-1, 2)


def flatten(ops, pts, step=4.0):
    """The outline as a dense closed polyline (n, 2)."""
    at, cur, out = 0, None, []
    for op in ops:
        n = WORTH[op]
        p = pts[at: at + n]
        at += n
        if op == "M":
            out.append(p)
        elif n:
            c = np.vstack([cur, p])
            k = max(1, int(np.ceil(np.linalg.norm(np.diff(c, axis=0), axis=1).sum() / step)))
            t = np.arange(1, k + 1)[:, None] / k
            u = 1 - t
            out.append(u * c[0] + t * c[1] if n == 1 else
                       u * u * c[0] + 2 * u * t * c[1] + t * t * c[2] if n == 2 else
                       u**3 * c[0] + 3 * u * u * t * c[1] + 3 * u * t * t * c[2] + t**3 * c[3])
        if n:
            cur = p[-1]
    q = np.vstack(out)
    keep = np.linalg.norm(q - np.roll(q, 1, 0), axis=1) > 1e-6
    return q[keep] if keep.sum() > 2 else q


def even(p, n, bend=0.0):
    """n points along an open polyline; bend > 0 crowds them where it turns."""
    d = np.linalg.norm(np.diff(p, axis=0), axis=1)
    s = np.r_[0, np.cumsum(d)]
    if s[-1] <= 0:
        return np.repeat(p[:1], n, 0)
    if bend:
        m = max(16, int(s[-1] / 3))
        g = np.linspace(0, s[-1], m + 1)
        q = np.stack([np.interp(g, s, p[:, k]) for k in (0, 1)], 1)
        v = np.diff(q, axis=0)
        a = np.unwrap(np.arctan2(v[:, 1], v[:, 0]))
        turn = np.r_[0, np.abs(np.diff(a)), 0]                       # at each grid point
        turn = np.convolve(np.minimum(turn, 1.6), [0.25, 0.5, 0.25], "same")
        w = g[1] + bend * (turn[:-1] + turn[1:]) / 2
        c = np.r_[0, np.cumsum(w)]
        g2 = np.interp(np.linspace(0, c[-1], n), c, g)
        return np.stack([np.interp(g2, s, p[:, k]) for k in (0, 1)], 1)
    g = np.linspace(0, s[-1], n)
    return np.stack([np.interp(g, s, p[:, k]) for k in (0, 1)], 1)


def vector(ops, pts, median, bend=50.0):
    """(2*SIDE + MED, 2) points: left side from start to end tip, right side likewise, then the median."""
    q, m = flatten(ops, pts), np.asarray(median, float)
    if np.dot(q[:, 0], np.roll(q[:, 1], -1)) - np.dot(q[:, 1], np.roll(q[:, 0], -1)) < 0:
        q = q[::-1]
    m6 = even(m, 12)
    size = np.ptp(q, axis=0).max()
    reach = min(30.0, 0.15 * size)

    def tip(a, b):
        d = a - b
        d = d / max(np.linalg.norm(d), 1e-6)
        r = q - a
        ahead, off = r @ d, np.abs(r @ np.array([-d[1], d[0]]))
        return int(np.argmax(ahead - 1.2 * off - 0.02 * np.maximum(ahead - reach, 0) ** 2))
    i, j = tip(m6[0], m6[1]), tip(m6[-1], m6[-2])
    if i == j:
        j = (i + len(q) // 2) % len(q)
    q = np.roll(q, -i, 0)
    j = (j - i) % len(q)
    a, b = q[: j + 1], np.vstack([q[j:], q[:1]])[::-1]
    return np.vstack([even(a, SIDE, bend), even(b, SIDE, bend), even(m, MED)])


def ring(v):
    """Outline points of a vector in drawing order (the shared tips once)."""
    return np.vstack([v[:SIDE], v[SIDE: 2 * SIDE][::-1][1:-1]])


def calm(ring, passes=2):
    """Take the ripple of rounding out of an edge: only where it runs evenly, so corners and tips stay."""
    p = ring
    for _ in range(passes):
        out = np.roll(p, -1, 0) - p
        ln = np.linalg.norm(out, axis=1)
        lp = np.roll(ln, 1)
        gentle = (np.roll(out, 1, 0) * out).sum(1) > 0.9 * ln * lp
        near = np.stack([np.roll(ln, 2), lp, ln, np.roll(ln, -1)])
        ok = gentle & np.roll(gentle, 1) & np.roll(gentle, -1) & (near.max(0) < 2 * near.min(0))
        q = (10 * p + 4 * (np.roll(p, 1, 0) + np.roll(p, -1, 0)) - np.roll(p, 2, 0) - np.roll(p, -2, 0)) / 16
        p = np.where(ok[:, None], q, p)
    return p


CORNER = 0.5                         # cosine: a sharper turn than 60 degrees stays a corner


def curve(ring):
    """A smooth closed outline through the points: (n, 3, 2) cubic controls, segment i from point i to i + 1."""
    p, nx = ring, np.roll(ring, -1, 0)
    out = nx - p
    ln = np.linalg.norm(out, axis=1)
    into, lp = np.roll(out, 1, 0), np.roll(ln, 1)
    turn = (into * out).sum(1) / np.maximum(ln * lp, 1e-9)
    # direction at each point: of the circle through it and its neighbours (the shorter side counts more)
    t = into * (ln / np.maximum(lp, 1e-6))[:, None] + out * (lp / np.maximum(ln, 1e-6))[:, None]
    t /= np.maximum(np.linalg.norm(t, axis=1), 1e-9)[:, None]
    sharp = turn < CORNER
    a = np.where(sharp[:, None], out / 3, t * ln[:, None] / 3)
    e = np.roll(np.where(sharp[:, None], into / 3, t * lp[:, None] / 3), -1, 0)
    return np.stack([p + a, nx - e, nx], 1)


def smooth(ring, k=4):
    """The curve through the points as a dense closed polyline."""
    c = curve(ring)
    t = (np.arange(1, k + 1) / k)[None, :, None]
    u = 1 - t
    return (u**3 * ring[:, None] + 3 * u * u * t * c[:, None, 0] + 3 * u * t * t * c[:, None, 1] + t**3 * c[:, None, 2]).reshape(-1, 2)


def tangents(p):
    """(unit direction, is a corner) at each point of a closed outline."""
    out = np.roll(p, -1, 0) - p
    ln = np.linalg.norm(out, axis=1)
    into, lp = np.roll(out, 1, 0), np.roll(ln, 1)
    sharp = (into * out).sum(1) < CORNER * ln * lp
    t = into * (ln / np.maximum(lp, 1e-6))[:, None] + out * (lp / np.maximum(ln, 1e-6))[:, None]
    return t / np.maximum(np.linalg.norm(t, axis=1), 1e-9)[:, None], sharp


SLACK = 0.5


def thin(p):
    """The outline to draw: (points, cubic controls), without points the curve passes through anyway."""
    t, sharp = tangents(p)
    n = len(p)

    def hands(a, b):
        third = np.linalg.norm(p[b] - p[a]) / 3
        return (p[a] + (p[b] - p[a]) / 3 if sharp[a] else p[a] + t[a] * third,
                p[b] - (p[b] - p[a]) / 3 if sharp[b] else p[b] - t[b] * third)

    def spare(a, b):
        c, d = hands(a, b)
        run = [a]
        while run[-1] != b:
            run.append((run[-1] + 1) % n)
        seg = [float(np.linalg.norm(p[j] - p[i])) for i, j in zip(run, run[1:])]
        whole, at = sum(seg), 0.0
        for i, w in zip(run[1:-1], seg):
            at += w
            u = at / max(whole, 1e-9)
            q = (1 - u) ** 3 * p[a] + 3 * (1 - u) ** 2 * u * c + 3 * (1 - u) * u * u * d + u**3 * p[b]
            if sharp[i] or ((q - p[i]) ** 2).sum() > SLACK**2:
                return False
        return True
    keep = list(range(n))
    for _ in range(3):
        out, k = [keep[0]], 1
        while k < len(keep):
            after = keep[(k + 1) % len(keep)]
            if len(keep) > 8 and spare(out[-1], after):
                if k + 1 < len(keep):
                    out.append(after)
                k += 2
            else:
                out.append(keep[k])
                k += 1
        keep = out
    ends = keep[1:] + keep[:1]
    return p[keep], np.array([[*hands(a, b), p[b]] for a, b in zip(keep, ends)])


def drawn(p, k=6):
    """What thin() draws, as a dense closed polyline."""
    a, c = thin(p)
    t = (np.arange(1, k + 1) / k)[None, :, None]
    u = 1 - t
    return (u**3 * a[:, None] + 3 * u * u * t * c[:, None, 0] + 3 * u * t * t * c[:, None, 1] + t**3 * c[:, None, 2]).reshape(-1, 2)


def apart(a, b):
    """(largest, 95th percentile, rms) distance between two closed polylines, both ways."""
    def one(p, q):
        s, d = q, np.roll(q, -1, 0) - q
        t = np.clip(((p[:, None] - s) * d).sum(-1) / np.maximum((d * d).sum(-1), 1e-9), 0, 1)
        return np.sqrt((((s + t[..., None] * d) - p[:, None]) ** 2).sum(-1).min(1))
    e = np.r_[one(a, b), one(b, a)]
    return e.max(), np.percentile(e, 95), np.sqrt((e * e).mean())
