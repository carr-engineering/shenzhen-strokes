"""Find the defects a reader sees in a composed character, by comparison with its reference drawing.

  edge     ink outside the canvas
  weight   a stroke far too thin or too heavy for its direction and the character's stroke count
  collide  strokes of different parts run into each other where the reference keeps them apart
  broken   strokes that join in the reference and no longer do
  tight    parts with almost no space left where the reference has a clear gap
"""
from __future__ import annotations

import cv2
import numpy as np

from generate import length

N = 256
K = N / 1024


def raster(ink):
    """ink: sampled outline, y up with the canvas from -124 to 900."""
    im = np.zeros((N, N), np.uint8)
    cv2.fillPoly(im, [np.rint((ink * [1, -1] + [0, 900]) * K * 16).astype(np.int32)], 1, shift=4)
    return im


def area(ink):
    x, y = ink[:, 0], ink[:, 1]
    return abs(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1))) / 2


def direction(m):
    """0 horizontal, 1 vertical, 2 falling, 3 bent, 4 dot."""
    m = np.asarray(m, float)
    l = length(m)
    d = m[-1] - m[0]
    if l < 130:
        return 4
    if np.linalg.norm(d) < 0.8 * l:
        return 3
    if abs(d[1]) < 0.36 * abs(d[0]):
        return 0
    if abs(d[0]) < 0.3 * abs(d[1]):
        return 1
    return 2


FACTOR = (0.83, 1.04, 0.95, 0.92, 1.0)


def weights(strokes, medians):
    """Width of each stroke against the usual one, None for dots."""
    n = len(strokes)
    usual = min(55, max(36, 57.5 - 0.72 * n))
    out = []
    for s, m in zip(strokes, medians):
        k = direction(m)
        out.append(None if k == 4 else area(s) / max(length(m), 1) / (usual * FACTOR[k]))
    return out


class Reference:
    def __init__(self, strokes):
        self.masks = np.stack([raster(s) for s in strokes])
        self.shared = self.overlap(self.masks)
        self.dist = {}

    @staticmethod
    def overlap(masks):
        f = masks.reshape(len(masks), -1)[:, ::1].astype(np.float32)
        return (f @ f.T).astype(int)

    def defects(self, strokes, medians, part_of, rough=()):
        """strokes: sampled outlines -> [(name, severity, part indexes)]; severity 1 is just visible.

        rough: parts whose reference is a traced skeleton. There a join only counts as lost when the
        strokes are clearly apart, because the hand drawing joins them in slightly other places."""
        n, out = len(strokes), []
        for i, p in enumerate(strokes):
            over = max(-p[:, 0].min(), p[:, 0].max() - 1024, p[:, 1].max() - 900, -124 - p[:, 1].min(), 0)
            if over > 6:
                out.append(("edge", over / 12, {part_of[i]}))
        for i, w in enumerate(weights(strokes, medians)):
            if w and not 0.62 <= w <= 1.55:
                out.append(("weight", 1 + abs(np.log(w)), {part_of[i]}))
        masks = np.stack([raster(s) for s in strokes])
        new = self.overlap(masks)
        for i in range(n):
            for j in range(i + 1, n):
                a, b, pair = self.shared[i, j], new[i, j], {part_of[i], part_of[j]}
                if len(pair) > 1 and a <= 2 and b > 5:
                    out.append(("collide", 1 + b / 20, pair))
                elif a >= 8 and b < 2:
                    if pair & set(rough):
                        d = cv2.distanceTransform(1 - masks[i], cv2.DIST_L2, 3)[masks[j] > 0].min(initial=99)
                        if d < 9:
                            continue
                    out.append(("broken", 1.0 + a / 60, pair))
        parts = sorted(set(part_of))
        if 1 < len(parts) <= 14:
            who = np.array(part_of)
            for k in parts:
                if k not in self.dist:
                    m = self.masks[who == k].max(0)
                    self.dist[k] = m, cv2.distanceTransform(1 - m, cv2.DIST_L2, 3)
            now = {k: masks[who == k].max(0) for k in parts}
            for x, a in enumerate(parts):
                d = cv2.distanceTransform(1 - now[a], cv2.DIST_L2, 3)
                for b in parts[x + 1:]:
                    before = self.dist[a][1][self.dist[b][0] > 0].min(initial=99)
                    after = d[now[b] > 0].min(initial=99)
                    if before >= 3 and after < 0.45 * min(before, 6):
                        out.append(("tight", 1.0, {a, b}))
        return out
