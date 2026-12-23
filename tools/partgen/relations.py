"""How the parts of a drawing lie to each other, against an open Kai font of the same character.

The font's ink is divided among our parts. For each two parts this gives the font's gap between them, or the places where
the font joins them. A drawing is at fault where two parts
  overlap  outside a place where the font joins them,
  touch    although the font leaves a gap there,
  crowd    each other: under a third of the gap there should be.
Our pen is wider than the font's; the gap there should be is the font's less that difference."""

from __future__ import annotations

import cv2
import numpy as np

cv2.setNumThreads(0)                                        # compose.py forks its workers; OpenCV's own threads would hang them
SIZE = 400
K = SIZE / 1064                                             # canvas units to cells, with 20 units of margin
FAR = 99.0
MOST = 2.12                                                 # ink two strokes share at most in any of the 9,848 hand-drawn characters, in pen squares


def shared(one, other, square):
    """The most ink a stroke of one part shares with a stroke of another, in squares of the pen's width."""
    both = raster(one) & raster(other)
    if both.sum() < 1.4 * square:
        return 0.0
    a, b = [raster([x]) for x in one], [raster([x]) for x in other]
    return max(float((x & y).sum()) for x in a for y in b) / square


def _fill(im, loops):
    return cv2.fillPoly(im, [np.rint(np.c_[l[:, 0] + 20, 920 - l[:, 1]] * K * 8).astype(np.int32) for l in loops], 1, shift=3)


def raster(loops):                                          # strokes: one by one, they stay filled where they cross
    im = np.zeros((SIZE, SIZE), np.uint8)
    for l in loops:
        _fill(im, [l])
    return im


def glyph(loops):                                           # a font's outline: its counters stay open
    return _fill(np.zeros((SIZE, SIZE), np.uint8), loops)


def away(mask):
    """Distance of every cell to the mask, in canvas units."""
    return cv2.distanceTransform(1 - mask, cv2.DIST_L2, 5) / K


def pen_width(ink):
    """The usual thickness of a stroke, in canvas units."""
    d = cv2.distanceTransform(ink, cv2.DIST_L2, 5)
    ridge = d[(ink > 0) & (d >= cv2.dilate(d, np.ones((3, 3))) - 1e-3)]
    return max(2 * float(np.median(ridge)) / K, 12.0) if len(ridge) else 40.0


class Relations:
    def __init__(self, masks, font):
        """masks: our parts; font: the same character's ink."""
        n = len(masks)
        self.width = pen_width(np.maximum.reduce(masks))
        self.thin = pen_width(font)
        count, label = cv2.connectedComponents(font, connectivity=8)
        near = np.stack([away(m) for m in masks]).argmin(0)
        owner = np.where(font > 0, near, -1)
        for c in range(1, count):                           # a piece of ink that is nearly all one part's is that part's
            here = label == c
            votes = np.bincount(near[here], minlength=n)
            if votes.max() >= 0.8 * votes.sum():
                owner[here] = votes.argmax()
        theirs = [(owner == k).astype(np.uint8) for k in range(n)]
        self.theirs = theirs
        dist = [away(m) if m.any() else np.full(m.shape, FAR, np.float32) for m in theirs]
        self.gap, self.free, self.joints = {}, {}, {}
        for a in range(n):
            for b in range(a + 1, n):
                if not theirs[a].any() or not theirs[b].any():
                    self.gap[a, b], self.free[a, b] = 0.0, None      # nothing to compare with
                    continue
                gap = float(dist[a][theirs[b] > 0].min()) - 1 / K
                if gap > 1:
                    self.gap[a, b], self.free[a, b] = gap, 1.0
                else:                                       # joined: contact is right near the joint only
                    joint = ((dist[a] < 1.6 / K) & (dist[b] < 1.6 / K)).astype(np.uint8)
                    self.joints[a, b] = cv2.connectedComponents(cv2.dilate(joint, np.ones((5, 5), np.uint8)))[0] - 1
                    self.gap[a, b], self.free[a, b] = 0.0, (away(joint) > 1.6 * self.width).astype(np.uint8)

    def need(self, pair):
        """The gap our wider pen should leave, in canvas units; 0 where parts may meet."""
        return max(self.gap[pair] - max(self.width - self.thin, 0), 0.0)

    def between(self, masks, pair):
        """(overlap in squares of the pen's width, our gap), without the places where the font joins the two."""
        a, b, free = masks[pair[0]], masks[pair[1]], self.free[pair]
        if free is None:
            return 0.0, FAR
        extra = 0.0
        if not isinstance(free, float):                     # at a joint, a stroke's width across per crossing, and no more
            extra = max(float((a & b & (1 - free)).sum()) / (self.width * K) ** 2 - 1.4 * max(self.joints[pair], 1), 0.0)
            a, b = a & free, b & free
            if not a.any() or not b.any():
                return extra, FAR
        over = float((a & b).sum()) / (self.width * K) ** 2 + extra
        return over, 0.0 if over else max(float(away(a)[b > 0].min()) - 1 / K, 0.0)

    def faults(self, masks):
        """[(how bad, kind, pair)], worst first. 1 and more is plainly visible, below 0.3 not worth a look."""
        out = []
        for pair in self.gap:
            over, gap = self.between(masks, pair)
            need = self.need(pair)
            if over >= 0.04:
                out.append((round(0.3 + 2 * over, 2), "overlap", pair))
            elif isinstance(self.free[pair], float) and need >= 8:
                if gap < 2.5:
                    out.append((round(0.3 + min(need, 40) / 60, 2), "touch", pair))
                elif gap < need / 3 and need >= 18:
                    out.append((round(0.3 * (1 - gap / need), 2), "crowd", pair))
        return sorted(out, reverse=True)
