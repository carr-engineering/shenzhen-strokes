"""Last step of compose.py: pull apart parts that collide although an open Kai font keeps them separate (龘: the upper 龍
ran into the lower ones). Each part moves and stretches as a whole, as little as possible and towards the font's ink.
When that is not enough, a part is replaced by another hand drawing of it that fits its spot better (𦔮: the narrow 耳 of 取).
What counts as a collision is measured in relations.py; collide.py measures it again over all drawings."""

from __future__ import annotations

import cv2
import numpy as np

import pen
from fit_experiment import resample
from relations import FAR, K, MOST, Relations, away, raster, shared

LIMITS = 0.18, 0.4                                          # most of its size an edge of a part may move; more only if still at fault
ROOM = np.array([0.0, -110.0, 1010.0, 895.0])
WAYS = [np.array(w, float) for w in ((1, 0, 0, 0), (0, 1, 0, 0), (0, 0, -1, 0), (0, 0, 0, -1), (-1, 0, 0, 0), (0, -1, 0, 0), (0, 0, 1, 0), (0, 0, 0, 1),
                                     (1, 0, 1, 0), (-1, 0, -1, 0), (0, 1, 0, 1), (0, -1, 0, -1), (.5, .5, -.5, -.5))]


# judged by eye: where a part has to go before the search can finish the job, {character: {part or strokes: change of x0 y0 x1 y1}}
BY_HAND = {"覤": {0: (0, 0, -110, 0), 1: (90, 0, 0, 0)}, "覞": {0: (0, 0, -110, 0), 1: (100, 0, 0, 0)},
           "䙸": {1: (105, 0, 15, 0)}, "甝": {1: (45, 60, 45, 0)},
           # 圭 stands on the long foot of the first stroke, not across it; "foot": lower a stroke below y1 by d, stretching it from y0
           "奊": {(4, 5, 6, 7, 8, 9): (0, 262, 0, 12)},
           "䜁": {(7,): ("foot", 767, 667, 215), (11, 12, 13, 14, 15, 16): (0, 45, 0, 45)},
           # "take": the same strokes of another character, drawn into the box (or where they stand there)
           "㰎": {1: ("take", "攜", (3, 4, 5), 504, 690, 892, 885), 2: ("box", 416, -38, 919, 675)},
           "䥴": {1: ("take", "攜", (3, 4, 5), 536, 690, 897, 880), 2: ("box", 458, -15, 934, 672)},
           "㼇": {1: ("take", "攜", (3, 4, 5), 460, 700, 836, 885), 2: ("box", 349, -55, 929, 685)},
           "觽": {1: ("take", "攜", (3, 4, 5), 504, 690, 850, 880), 2: ("box", 414, -46, 938, 670)},
           "𦔮": {0: ("take", "耴", (0, 1, 2, 3, 4, 5)), 1: ("take", "耴", (6,))},
           "㕗": {1: (0, 0, 0, -35), 2: ("box", 530, 350, 870, 750)},
           "龘": {0: ("box", 225, 442, 842, 862), 1: ("box", 72, -22, 488, 414), 2: ("box", 516, -40, 966, 408)},
           # too many strokes for the usual pen
           "㢴": {(3, 4, 5, 6, 7, 8): ("thin", 0.4)}}

# 瓦 on the left keeps its first strokes short, so that the other part stands inside its hook
TILE = {(0,): ("box", 80, 650, 440, 765), (1,): ("box", 60, 40, 320, 668), (2,): ("box", 200, -25, 965, 555), (3,): ("box", 205, 268, 325, 372)}
BY_HAND |= {c: {**TILE, 1: ("box", *box)} for c, box in {"瓩": (480, 85, 890, 760), "瓰": (460, 130, 985, 805), "瓲": (465, 118, 860, 805),
                                                         "瓼": (500, 160, 885, 765), "甅": (420, 110, 910, 760)}.items()}


def by_hand(strokes, medians, part_of, moves, records):
    S, M = list(strokes), [np.asarray(m, float) for m in medians]
    for k, v in moves.items():
        at = k if isinstance(k, tuple) else [i for i, p in enumerate(part_of) if p == k]
        if v[0] == "foot":
            _, y0, y1, d = v
            for i in at:
                path = pen.path(strokes[i])
                down = lambda p: np.c_[p[:, 0], p[:, 1] - d * np.clip((y0 - p[:, 1]) / (y0 - y1), 0, 1)]  # noqa: B023, E731
                S[i], M[i] = path.text(down(path.xy)), down(M[i])
            continue
        if v[0] == "thin":
            for i in at:
                path = pen.path(strokes[i])
                S[i] = path.text(path.xy + v[1] * (on_line(path.xy, M[i]) - path.xy))
            continue
        if v[0] == "take":
            other = records[v[1]]
            for i, j in zip(at, v[2], strict=True):
                S[i], M[i] = other["strokes"][j], np.asarray(other["medians"][j], float)
        pts = np.vstack([pen.path(S[i]).ink for i in at])
        lo, hi = pts.min(0), pts.max(0)
        if v[0] in ("box", "take"):
            box = np.array(v[-4:], float) if len(v) > 4 else np.r_[lo, hi]
        else:
            box = np.r_[lo, hi] + v
        fit = lambda p: (p - lo) * (box[2:] - box[:2]) / (hi - lo) + box[:2]  # noqa: B023, E731
        for i in at:
            path = pen.path(S[i])
            S[i], M[i] = path.text(fit(path.xy)), fit(M[i])
    return S, [np.rint(m).astype(int).tolist() for m in M]


def on_line(points, line):
    """The nearest point of the stroke's middle line for every point."""
    a, d = line[:-1], np.diff(line, axis=0)
    t = np.clip(((points[:, None] - a) * d).sum(2) / np.maximum((d ** 2).sum(1), 1), 0, 1)
    q = a + t[..., None] * d
    return q[np.arange(len(q)), np.linalg.norm(points[:, None] - q, axis=2).argmin(1)]


def soft(im):
    return cv2.GaussianBlur(im.astype(np.float32), (0, 0), 6)


def untangle(strokes, medians, part_of, font, others=None, least=0.3):
    """-> (strokes, medians) with the parts apart, or None when nothing is wrong or nothing better was found.

    font: the same character's ink (relations.glyph). others(part, box): other drawings [(strokes, medians)] of that part, drawn into the box."""
    first = now = fault(strokes, part_of, font)
    far = 1.03 * differ(strokes, font) + 0.002              # a new drawing may not take it further from the font
    if first[0] < least:
        return None
    best = strokes, medians
    moved = arrange(strokes, medians, part_of, font)
    if moved and differ(moved[0], font) < 1.4 * far + 0.06 and (left := fault(moved[0], part_of, font))[0] < now[0]:
        best, now = moved, left
        far = max(far, 1.03 * differ(moved[0], font) + 0.002)
    for _ in range(3 if others else 0):
        if now[0] < least:
            break
        tries = []
        for k in now[1]:
            at = [i for i, p in enumerate(part_of) if p == k]
            pts = np.vstack([pen.path(best[0][i]).ink for i in at])
            boxes = [[pts[:, 0].min(), pts[:, 0].max(), pts[:, 1].min(), pts[:, 1].max()]]
            boxes += [b for b in [spot(best[0], part_of, k, font)] if b]
            for box in boxes:
                for S, M in others(k, box):
                    if not same_form([best[1][i] for i in at], M):
                        continue
                    way = list(best[0]), list(best[1])
                    for i, a, b in zip(at, S, M):
                        way[0][i], way[1][i] = a, b
                    tries.append((fault(way[0], part_of, font)[0] + 60 * differ(way[0], font), len(tries), way))
        better = None
        for _, _, way in sorted(tries, key=lambda t: t[:2])[:4]:
            for w in (way, arrange(*way, part_of, font)):
                if w and differ(w[0], font) < far and (left := fault(w[0], part_of, font))[0] < 0.8 * now[0] and (better is None or left[0] < better[1][0]):
                    better = w, left
        if not better:
            break
        best, now = better
    if now[0] >= least:                                     # follow the font's own proportions
        for free in (0.5, 0.25):
            w = arrange(*best, part_of, font, (0.35, 0.6), free)
            if w and differ(w[0], font) < far and (left := fault(w[0], part_of, font))[0] < 0.7 * now[0]:
                best, now = w, left
                if now[0] < least:
                    break
    if now[0] >= least:                                     # last: loose strokes of a part may give way a little (the dots of 庶)
        fine = pieces(best[0], part_of, now[1])
        if len(set(fine)) > len(set(part_of)) and (w := arrange(*best, fine, font, (0.12,))):
            kept = all(same_form([best[1][i] for i, p in enumerate(part_of) if p == k], [w[1][i] for i, p in enumerate(part_of) if p == k])
                       for k in now[1])
            if kept and differ(w[0], font) < far and (left := fault(w[0], part_of, font))[0] < 0.7 * now[0]:
                best, now = w, left
    return best if now[0] < 0.7 * first[0] else None


def pieces(strokes, part_of, split):
    """part_of, with the parts in `split` divided into strokes that touch each other."""
    ink = [raster([pen.path(s).ink]) for s in strokes]
    out = [(p, 0) for p in part_of]
    for k in split:
        at = [i for i, p in enumerate(part_of) if p == k]
        group = {i: i for i in at}
        for i in at:
            wide = cv2.dilate(ink[i], np.ones((5, 5), np.uint8))
            for j in at:
                if group[i] != group[j] and (wide & ink[j]).any():
                    old, new = group[j], group[i]
                    group = {a: new if g == old else g for a, g in group.items()}
        for i in at:
            out[i] = (k, group[i])
    return out


def same_form(a, b):
    """Two drawings (pen lines) of one part: every stroke in about the same place and running the same way."""
    def unit(lines):
        r = [resample(np.asarray(m, float), 9) for m in lines]
        p = np.vstack(r)
        lo, wide = p.min(0), np.maximum(np.ptp(p, axis=0), 0.25 * np.ptp(p, axis=0).max() + 1)
        return [(x - lo) / wide for x in r]
    off = [float(np.linalg.norm(x - y, axis=1).mean()) for x, y in zip(unit(a), unit(b))]
    return len(a) == len(b) and np.mean(off) < 0.09 and max(off) < 0.2


def fault(strokes, part_of, font):
    """(how bad in all, the parts involved)"""
    names = sorted(set(part_of))
    if not 2 <= len(names) <= 14:
        return 0.0, []
    ink = [[pen.path(s).ink for s, p in zip(strokes, part_of) if p == k] for k in names]
    masks = [raster(x) for x in ink]
    rel = Relations(masks, font)
    bad = [f for f in rel.faults(masks) if f[0] >= 0.3]
    for a, b in rel.gap:                                    # strokes that lie on each other, whatever the font does there
        if (o := shared(ink[a], ink[b], (rel.width * K) ** 2)) > MOST:
            bad.append((0.5 + o - MOST, "merged", (a, b)))
    return sum(f[0] for f in bad), sorted({names[k] for f in bad for k in f[2]})


def differ(strokes, font):
    mine = raster([pen.path(s).ink if isinstance(s, str) else s for s in strokes])
    return float(np.abs(soft(mine) - soft(font) * float(mine.sum()) / max(float(font.sum()), 1)).mean())


def spot(strokes, part_of, name, font):
    """Where the font has this part: [x0, x1, y0, y1], for our wider pen."""
    names = sorted(set(part_of))
    masks = [raster([pen.path(s).ink for s, p in zip(strokes, part_of) if p == k]) for k in names]
    rel = Relations(masks, font)
    y, x = np.nonzero(rel.theirs[names.index(name)])
    if len(x) < 20:
        return None
    wide = max(rel.width - rel.thin, 0) / 2
    return [x.min() / K - 20 - wide, x.max() / K - 20 + wide, 920 - y.max() / K - wide, 920 - y.min() / K + wide]


def arrange(strokes, medians, part_of, font, limits=LIMITS, free=1.0):
    """Move and stretch the parts. -> (strokes, medians). free: under 1, follow the font
    more and mind the parts' own proportions less."""
    names = sorted(set(part_of))
    if not 2 <= len(names) <= 14:
        return None
    ink = [[pen.path(strokes[i]).ink for i, p in enumerate(part_of) if p == k] for k in names]
    masks = [raster(x) for x in ink]
    rel = Relations(masks, font)
    wrong = rel.faults(masks)
    pairs = list(rel.gap)
    box = np.array([[*np.vstack(x).min(0), *np.vstack(x).max(0)] for x in ink])     # x0 y0 x1 y1
    size = np.maximum(np.c_[box[:, 2:] - box[:, :2]], 1)
    size4 = np.c_[size, size]
    goal = soft(font) * float(np.maximum.reduce(masks).sum()) / max(float(font.sum()), 1)

    def place(k, v, pts):
        lo, hi = box[k, :2] + v[:2], box[k, 2:] + v[2:]
        return (pts - box[k, :2]) / size[k] * (hi - lo) + lo

    def draw(k, v):
        return raster([place(k, v, x) for x in ink[k]])

    def closest(a, b):
        return max(float(away(a)[b > 0].min()) - 1 / K, 0.0) if a.any() and b.any() else FAR

    before = {p: closest(masks[p[0]], masks[p[1]]) if not isinstance(rel.free[p], float) else 0.0 for p in pairs}

    square = (rel.width * K) ** 2

    def clash(now, p, vs):
        over, gap = rel.between(now, p)
        c = 5.0 * over
        if float((now[p[0]] & now[p[1]]).sum()) > 1.4 * square:
            c += 2.5 * max(shared(*([place(k, vs[k], x) for x in ink[k]] for k in p), square) - 1.5, 0)
        if isinstance(rel.free[p], float):
            want = min(max(0.75 * rel.need(p), 8.0), 24.0)
            c += 2.0 * max(want - gap, 0) / want + (1.0 if gap < 2.5 else 0)
        elif rel.free[p] is not None:                       # joined in the font: stay joined
            c += 1.5 * min(max(closest(now[p[0]], now[p[1]]) - before[p], 0) / 12, 1.5)
        return c

    def shape(vs):
        c = 0.0
        for k, v in enumerate(vs):
            grown = (v[2:] - v[:2]) / size[k]
            c += 5 * float(np.abs(v).mean()) / 100 + 5 * float(np.abs(grown).sum()) + 5 * abs(float(grown[0] - grown[1])) + 25 * float(np.maximum(np.abs(grown) - 0.2, 0).sum())
        return c * free

    def look(now):
        return 45 / free * float(np.abs(soft(np.maximum.reduce(now)) - goal).mean())

    def refine(vs, limits):
        now = [draw(k, v) if v.any() else masks[k] for k, v in enumerate(vs)]
        each = {p: clash(now, p, vs) for p in pairs}
        best = sum(each.values()) + shape(vs) + look(now)
        for limit in limits:
            busy = sorted({k for _, _, p in rel.faults(now) for k in p}) if limit == LIMITS[1] and free == 1 else range(len(names))
            if not busy and (limit != LIMITS[1] or max(each.values(), default=0) < 1):
                break
            busy = busy or range(len(names))
            for step in (32, 16, 8):
                for _ in range(2):                          # one part after the other, each to its best place
                    moved = False
                    for k in busy:
                        for w in WAYS:
                            while True:
                                v = vs[k] + w * step
                                at = box[k] + v
                                if (np.abs(v) > limit * size4[k] + 14).any() or (at[:2] < ROOM[:2]).any() or (at[2:] > ROOM[2:]).any() or (at[2:] - at[:2] < 0.45 * size[k]).any():
                                    break
                                old, now[k] = now[k], draw(k, v)
                                trial = [v if j == k else u for j, u in enumerate(vs)]
                                new = {p: clash(now, p, trial) for p in pairs if k in p}
                                c = sum(new.values()) + sum(e for p, e in each.items() if k not in p) + shape(trial)
                                if c < best - 0.02:         # the look only ever adds
                                    c += look(now)
                                if c >= best - 0.02:
                                    now[k] = old
                                    break
                                best, vs, moved = c, trial, True
                                each.update(new)
                    if not moved:
                        break
        return best, vs, sum(b[0] for b in rel.faults(now))

    still = [np.zeros(4) for _ in names]
    found = [refine(still, limits)]
    start = list(still)
    for k, m in enumerate(rel.theirs):                      # also from each part's place in the font
        if m.any():
            y, x = np.nonzero(m)
            wide = max(rel.width - rel.thin, 0) / 2
            to = np.array([x.min() / K - 20 - wide, 920 - y.max() / K - wide, x.max() / K - 20 + wide, 920 - y.min() / K + wide])
            to = np.r_[np.maximum(to[:2], ROOM[:2]), np.minimum(to[2:], ROOM[2:])]
            if (np.abs(to - box[k]) < 0.6 * size4[k] + 14).all() and ((to[2:] - to[:2]) > 0.5 * size[k]).all():
                start[k] = to - box[k]
    if limits[-1] > 0.3 and any(v.any() for v in start) and (found[0][0] > 2 or free < 1):
        found.append(refine(start, (0.6,)))
    _, vs, _ = min(found, key=lambda f: f[0])
    at = {p: k for k, p in enumerate(names)}
    S = [pen.path(s).text(place(at[p], vs[at[p]], pen.path(s).xy)) for s, p in zip(strokes, part_of)]
    M = [np.rint(place(at[p], vs[at[p]], np.asarray(m, float))).astype(int).tolist() for m, p in zip(medians, part_of)]
    return S, M
