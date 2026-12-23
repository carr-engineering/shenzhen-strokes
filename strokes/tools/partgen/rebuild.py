"""Rebuild characters that were traced from a printed-style (Song) font skeleton.

Such a trace has its strokes in roughly the right places, but with print proportions and no brush
shapes, so repairing it stroke by stroke never looks right. Here only its structure is used:

  chunks   the largest pieces that some hand-drawn character also contains, borrowed whole, so the
           strokes and the space between them come from one drawing
  boxes    where each chunk goes: from how hand-drawn characters with the same layout share the
           space, then fitted to a Kai drawing of the same character when there is one
  strokes  a piece no hand-drawn character contains gets hand-drawn single strokes (brush.py)

Run after reviewed.py and before library.py: reads reviewed.pkl and state.pkl (layouts only), writes
build/partgen/rebuilt.pkl {character: record}. --references holds the AnimCJK graphics and the UKai font.
"""
import argparse
import collections
import itertools
import sys
from pathlib import Path

import cv2
import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.spatial import cKDTree

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import pen  # noqa: E402
from brush import Brushes, ending
from fit_experiment import resample
from standard import stroke_class

S = 9
FRAMES = "⿴⿵⿶⿷⿸⿹⿺"
# judged by eye: the smallest part holding these two strokes is drawn along the trace as one
ALONG = {"臯": (6, 11), "橰": (10, 15), "羀": (0, 6)}


def leaves(tree):
    op, kids = tree[0], tree[1]
    if not op and kids and not isinstance(kids[0], tuple):
        return list(kids[0])
    return [s for k in kids for s in leaves(k)]


def children(tree):
    op, kids = tree[0], tree[1]
    return kids if op and kids and isinstance(kids[0], tuple) else []


def crossings(medians):
    """Pairs of strokes whose pen lines cut through each other, not only touch at an end."""
    L = [resample(m, 20) for m in medians]
    out = set()
    for i in range(len(L)):
        a, b = L[i][:-1], np.diff(L[i], axis=0)
        for j in range(i + 1, len(L)):
            c, d = L[j][:-1], np.diff(L[j], axis=0)
            if (L[i].max(0) < L[j].min(0)).any() or (L[j].max(0) < L[i].min(0)).any():
                continue
            den = b[:, None, 0] * d[None, :, 1] - b[:, None, 1] * d[None, :, 0]
            den = np.where(np.abs(den) < 1e-9, np.inf, den)
            r = c[None] - a[:, None]
            t = (r[..., 0] * d[None, :, 1] - r[..., 1] * d[None, :, 0]) / den
            u = (r[..., 0] * b[:, None, 1] - r[..., 1] * b[:, None, 0]) / den
            hit = np.argwhere((t >= 0) & (t <= 1) & (u >= 0) & (u <= 1))
            if len(hit):
                x, y = hit[0]
                p, q = (x + t[x, y]) / 19, (y + u[x, y]) / 19
                out.add((i, j, bool(0.12 < p < 0.88 and 0.12 < q < 0.88)))
    return out


def collisions(before, after, piece):
    """Stroke pairs of different pieces that cut through each other now and did not in the trace."""
    old = {x[:2] for x in crossings(before)}
    return sorted(x[:2] for x in crossings(after) if x[2] and x[:2] not in old and piece[x[0]] != piece[x[1]])


def overlap(strokes, pieces, cell=4.0):
    """Area, in canvas units squared, that the ink of different pieces shares."""
    total, one = np.zeros((256, 256), np.uint8), np.zeros((256, 256), np.uint8)
    for idx in pieces:
        one[:] = 0
        for i in idx:
            cv2.fillPoly(one, [np.rint((pen.path(strokes[i]).ink + [0, 124]) / cell).astype(np.int32)], 1)
        total += one
    return float((total > 1).sum()) * cell * cell


def same_order(ref, rec):
    """The reference's strokes put into the character's own (reviewed) order, matched by place and direction."""
    L = [np.stack([resample(m, S) for m in r["medians"]]) for r in (rec, ref)]
    (a, da), (b, db) = map(unit, L)
    cost = np.linalg.norm(a[:, None] - b[None], axis=-1).mean(-1)
    row, col = linear_sum_assignment(cost)
    if cost[row, col].max() > 0.22:                         # another form of the character (剏 with 刅)
        return None
    return dict(ref, strokes=[ref["strokes"][j] for j in col], medians=[ref["medians"][j] for j in col])


def unit(pts):
    """Pen lines (n, S, 2) scaled to a unit box, and the size of that box."""
    lo, hi = pts.reshape(-1, 2).min(0), pts.reshape(-1, 2).max(0)
    d = np.maximum(hi - lo, 40)
    return (pts - (lo + hi) / 2) / d, d


class Library:
    """Every piece of every hand-drawn character, by number of strokes."""

    def __init__(self, base, chars):
        self.base = dict(base)
        self.nodes = collections.defaultdict(list)          # n -> [(char, idx, label, op, slot)]
        self.splits = collections.defaultdict(list)         # (op, children) -> [(labels, counts, boxes in parent)]
        shapes, sizes, boxes = (collections.defaultdict(list) for _ in range(3))
        for ch, info in chars.items():
            if ch not in base:
                continue
            rec = base[ch]
            lines = np.stack([resample(m, S) for m in rec["medians"]])

            def visit(tree, op, slot):
                idx = sorted(leaves(tree))
                if not idx:
                    return
                u, d = unit(lines[idx])
                n = len(idx)
                self.nodes[n].append((ch, idx, tree[2], op, slot))
                shapes[n].append(u)
                sizes[n].append(d)
                boxes[n].append(pen.box_of(rec, idx))
                kids = children(tree)
                if kids:
                    b = np.array(pen.box_of(rec, idx))
                    o, e = b[[0, 2]], b[[1, 3]] - b[[0, 2]]
                    kb = []
                    for k in kids:
                        c = np.array(pen.box_of(rec, sorted(leaves(k))))
                        kb.append(np.concatenate([(c[[0, 2]] - o) / e, (c[[1, 3]] - o) / e]))
                    self.splits[(tree[0].lstrip("~"), len(kids))].append(
                        ([k[2] for k in kids], [len(leaves(k)) for k in kids], np.array(kb), e[0] / e[1], op == "", b))
                for i, k in enumerate(kids):
                    visit(k, tree[0].lstrip("~"), i)

            visit(info["layout"], "", 0)
        self.grass(shapes, sizes, boxes)
        self.shapes = {n: np.stack(v) for n, v in shapes.items()}
        self.sizes = {n: np.stack(v) for n, v in sizes.items()}
        self.boxes = {n: np.array(v) for n, v in boxes.items()}
        kinds = {c: [stroke_class(m) for m in r["medians"]] for c, r in self.base.items()}
        self.kinds = {n: np.array([[kinds[x[0]][i] for i in x[1]] for x in v]) for n, v in self.nodes.items()}

    def grass(self, shapes, sizes, boxes):
        """Pieces drawn with a four-stroke 艹 (華 萬 夢), again with the three-stroke one."""
        def usual(n):
            k = [i for i, x in enumerate(self.nodes[n]) if x[2] == "艹" and x[3] == "⿱" and x[4] == 0]
            mid = np.median([shapes[n][i] for i in k], 0)
            i = min(k, key=lambda i: np.linalg.norm(shapes[n][i] - mid))
            return self.nodes[n][i], mid

        (three, tidx, *_), _ = usual(3)
        _, four = usual(4)
        src, tb = self.base[three], pen.box_of(self.base[three], tidx)
        for n in list(self.nodes):
            if n < 6:
                continue
            for i, (ch, idx, label, op, slot) in enumerate(list(self.nodes[n])):
                rec, head = self.base[ch], idx[:4]
                u, d = unit(np.stack([resample(rec["medians"][j], S) for j in head]))
                rest = np.array(pen.box_of(rec, idx[4:]))
                hb = np.array(pen.box_of(rec, head), float)
                if np.linalg.norm(u - four, axis=-1).mean(-1).max() > 0.16 or hb[2] < rest[3] - 0.35 * (rest[3] - rest[2]):
                    continue
                move = lambda xy: (np.asarray(xy, float).reshape(-1, 2) - np.array(tb)[[0, 2]]) / (np.array(tb)[[1, 3]] - np.array(tb)[[0, 2]]) * (hb[[1, 3]] - hb[[0, 2]]) + hb[[0, 2]]  # noqa: E731
                paths = [pen.path(src["strokes"][j]) for j in tidx]
                key = f"{ch}/{label}/3"
                self.base[key] = {"strokes": [p.text(move(p.xy)) for p in paths] + [rec["strokes"][j] for j in idx[4:]],
                                  "medians": [np.rint(move(src["medians"][j])).astype(int).tolist() for j in tidx] + [rec["medians"][j] for j in idx[4:]]}
                u, d = unit(np.stack([resample(m, S) for m in self.base[key]["medians"]]))
                self.nodes[n - 1].append((key, list(range(n - 1)), label, op, slot))
                shapes[n - 1].append(u)
                sizes[n - 1].append(d)
                boxes[n - 1].append(boxes[n][i])

    def match(self, lines, label, op, slot, box, top=12):
        """Pieces with the same strokes as `lines`: [(cost, node index)], best first.

        The trace only says which strokes these are. How they should look is taken from the part's
        usual form in this position (訁 on the left, not 言 below), at about this height and width."""
        n = len(lines)
        if n not in self.shapes:
            return []
        u, d = unit(lines)
        X, D, nodes = self.shapes[n], self.sizes[n], self.nodes[n]
        gap = np.linalg.norm(X.mean(2) - u.mean(1), axis=-1)                          # m, n: stroke places
        a, b = X[:, :, -1] - X[:, :, 0], (u[:, -1] - u[:, 0])[None]
        # direction in real proportions: flattening a box must not change what counts as the same stroke
        la, lb = a * D[:, None], b * d
        cos = (la * lb).sum(-1) / np.maximum(np.linalg.norm(la, axis=-1) * np.linalg.norm(lb, axis=-1), 1e-6)
        small = np.minimum(np.linalg.norm(a, axis=-1), np.linalg.norm(b, axis=-1)) < 0.16
        same = np.array([x[2] == label for x in nodes])
        ok = (gap.max(1) < 0.24) & (small | (cos > 0.55)).all(1)
        # print and Kai can differ more within one part (小 against ⺌ on top of 𧴪), when Kai is sure of its form
        loose = same & ~ok & (gap.max(1) < 0.36) & ((small | (cos > 0.1)).sum(1) >= n - (2 if n > 6 else 0))
        # two strokes of the same part traced in each other's place: the hand drawing has the right order
        loose |= same & ((gap >= 0.24).sum(1) == 2) & (n > 4) & (small | (cos > 0.55)).all(1)
        ok |= loose
        shape = np.linalg.norm(X - u, axis=-1).mean((1, 2))
        # the same part, but with a dot where this one has a line (氐 in 詆): only when nothing else is there
        wrong = ((self.kinds[n] != np.array([stroke_class(l) for l in lines])) & (cos < 0.82)).sum(1)
        place = np.array([x[3] == op and x[4] == slot for x in nodes])
        # handwriting may turn a stroke in this position (the first dot of 火 below another part)
        here = ok & same & place
        for allow in range(int(wrong[here].min()) if here.sum() >= 3 else 0, n):
            if (ok & same & (wrong <= allow)).sum() >= min(3, (ok & same).sum()):
                ok &= ~same | (wrong <= allow)
                break
        if (ok & ~same).any():                              # a part under another name: stroke by stroke the same kind
            kind = [(stroke_class(l), ending(l)) for l in lines]
            for m in np.flatnonzero(ok & ~same):
                ch, idx = nodes[m][:2]
                md = self.base[ch]["medians"]
                ok[m] = shape[m] < 0.1 and gap[m].max() < 0.16 and all(
                    (stroke_class(np.asarray(md[i], float)), ending(md[i])) == k for i, k in zip(idx, kind))
        if not ok.any():
            return []
        group = ok & place if (ok & place).sum() >= 3 else ok
        usual = np.median(X[group], 0)
        odd = np.linalg.norm(X - usual, axis=-1).mean(-1).max(1)                      # its least usual stroke
        aspect = np.abs(np.log(D[:, 0] / D[:, 1]) - np.log((box[1] - box[0]) / (box[3] - box[2])))
        if n == 1:
            aspect = np.minimum(aspect, 0.3)
        size = np.abs(np.log(D.max(1) / max(box[1] - box[0], box[3] - box[2])))
        cost = 3 * odd + shape + 0.5 * aspect + 0.15 * size + 0.35 * ~same + (0.9 if op in FRAMES and slot == 0 else 0.35) * ~place + (0.0 if same.sum() >= 5 else 0.25 if n > 6 else 1.2) * loose
        order = [int(m) for m in np.argsort(np.where(ok, cost, np.inf)) if ok[m]]
        # half the list: the best; the other half: other proportions, for when a reference can decide
        rest = [m for m in order[top // 2:] if same[m]]
        step = max(1, len(rest) // (top // 2))
        by = sorted(rest, key=lambda m: D[m, 0] / D[m, 1])[::step][: top // 2]
        like = sorted(rest, key=lambda m: shape[m])[:3]     # and the closest to the trace (瓜 with its long last stroke)
        return [(float(cost[m]), m) for m in dict.fromkeys(order[: top // 2] + like + by)]

    def share(self, op, labels, counts, aspect, whole):
        """How hand-drawn characters split a box between such children: boxes in the parent, 0..1."""
        rows = self.splits.get((op, len(labels)), [])
        if len(rows) < 5:
            return None
        cost = np.array([sum(0.55 * (a != b) + abs(np.log((m + 1.0) / (k + 1.0))) for a, b, m, k in zip(r[0], labels, r[1], counts))
                         + 0.5 * abs(np.log(r[3] / aspect)) + 0.5 * (r[4] != whole) for r in rows])
        near = np.argsort(cost)[:9]
        w = np.exp(-3 * (cost[near] - cost[near[0]]))
        kb = np.stack([rows[i][2] for i in near])
        # how much to believe it, per child: a lot when these characters have the very same part there
        same = np.array([[a == b for a, b in zip(rows[i][0], labels)] for i in near], float)
        trust = 0.35 + 0.45 * (same * w[:, None]).sum(0) / w.sum()
        if op == "⿻" or min(counts) == 1:
            trust[:] = 0.15                                 # single and overlaid strokes: no usual share
        elif op in FRAMES and not same[:, 0].any():
            trust[:] = 0.2                                  # another frame shares its space differently
        return (kb * w[:, None, None]).sum(0) / w.sum(), trust, \
            (np.stack([rows[i][5] for i in near]) * w[:, None]).sum(0) / w.sum()


class Kai:
    """Outline points of a Kai font's glyphs, in canvas units."""

    def __init__(self, path, base):
        from fontTools.ttLib import TTCollection
        from PIL import ImageFont
        self.has = {chr(c) for c in TTCollection(path).fonts[0].getBestCmap()}
        self.font = ImageFont.truetype(str(path), 512, index=0)
        rows = []
        for ch in list(base)[500:3500:20]:                  # where the font puts what the corpus puts
            if ch in self.has:
                p = self.raw(ch)
                b = pen.box_of(base[ch], range(len(base[ch]["strokes"])))
                rows.append((*p.min(0), *p.max(0), b[0], b[2], b[1], b[3]))
        r = np.array(rows, float)
        self.scale = np.array([np.median((r[:, 6 + a] - r[:, 4 + a]) / (r[:, 2 + a] - r[:, a])) for a in (0, 1)])
        self.shift = np.array([np.median((r[:, 6 + a] + r[:, 4 + a]) / 2 - self.scale[a] * (r[:, 2 + a] + r[:, a]) / 2) for a in (0, 1)])

    def raw(self, ch):
        return np.vstack(self.loops(ch))

    def loops(self, ch):
        from PIL import Image, ImageDraw
        im = Image.new("L", (640, 640), 0)
        ImageDraw.Draw(im).text((64, 32), ch, font=self.font, fill=255)
        cs, _ = cv2.findContours((np.array(im) > 127).astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
        return [c[::3, 0].astype(float) * [2, -2] for c in cs]

    def mask(self, ch):
        """The glyph on a 300 x 300 grid of 4.5 units, from -150."""
        im = np.zeros((300, 300), np.uint8)
        cs = [np.rint((c * self.scale + self.shift + 150) / 4.5).astype(np.int32) for c in self.loops(ch)]
        cv2.fillPoly(im, cs, 1)                             # even-odd: holes stay open
        return im

    def outline(self, ch):
        return self.raw(ch) * self.scale + self.shift if ch in self.has and self.loops(ch) else None


def fit(chunks, target):
    """Move and scale the chunks until their outlines lie on the target's. chunks: [(points, own box, box)]

    Every round pairs each point with the nearest one of the other drawing, both ways, and solves
    the boxes exactly for those pairs; far pairs count less and less. -> (boxes, mean distance)"""
    tree = cKDTree(target)
    start = np.array([c[2] for c in chunks], float)
    tgt = target[:: max(1, len(target) // 700)]
    U, which = [], []                                       # points as shares of their chunk's box
    for k, (ink, own, _) in enumerate(chunks):
        p = ink[:: max(1, len(ink) // 260)]
        own = np.asarray(own, float)
        U.append((p - own[[0, 2]]) / (own[[1, 3]] - own[[0, 2]]))
        which.append(np.full(len(p), k))
    U, which = np.vstack(U), np.concatenate(which)
    lo, hi = start[:, [0, 2]].min(0), start[:, [1, 3]].max(0)
    tl, th = target.min(0), target.max(0)
    v = start.copy()
    for ax, (i, j) in enumerate(((0, 1), (2, 3))):          # the whole first: same extent as the target
        v[:, [i, j]] = (start[:, [i, j]] - lo[ax]) / (hi[ax] - lo[ax]) * (th[ax] - tl[ax]) + tl[ax]

    def place(v):
        return U * (v[which][:, [1, 3]] - v[which][:, [0, 2]]) + v[which][:, [0, 2]]

    for soft in np.geomspace(70, 10, 28):
        q = place(v)
        d0, i0 = tree.query(q)
        d1, i1 = cKDTree(q).query(tgt)
        u, k = np.vstack([U, U[i1]]), np.concatenate([which, which[i1]])
        goal = np.vstack([target[i0], tgt])
        d = np.concatenate([d0, d1])
        w = 1 / (1 + (d / soft) ** 2) ** 2
        w[: len(q)] /= len(q)
        w[len(q):] /= len(tgt)
        for c in range(len(chunks)):
            m = k == c
            for ax, (i, j) in enumerate(((0, 1), (2, 3))):
                A = np.stack([1 - u[m, ax], u[m, ax]], 1)
                W = w[m][:, None]
                keep = np.eye(2) * 0.06 * W.sum()           # stay near the last position when unsure
                v[c, [i, j]] = np.linalg.solve(A.T @ (A * W) + keep + 1e-9 * np.eye(2),
                                               A.T @ (goal[m, ax:ax + 1] * W)[:, 0] + keep @ v[c, [i, j]])
                if v[c, j] - v[c, i] < 12:
                    v[c, i], v[c, j] = v[c].take([i, j]).mean() - 6, v[c].take([i, j]).mean() + 6
    q = place(v)
    return v, float((np.minimum(tree.query(q)[0], 60).mean() + np.minimum(cKDTree(q).query(tgt)[0], 60).mean()) / 2)


class Rebuilder:
    def __init__(self, base, chars, curves, kai=None, drawn=None, lib=None, brush=None):
        self.chars, self.curves = chars, curves
        self.lib = lib or Library(base, chars)
        self.base = self.lib.base
        self.brush = brush or Brushes(base, curves.target)
        self.kai, self.drawn = kai, drawn or {}

    def plan(self, ch, rec, how="usual", loose=()):
        """[(stroke indexes, candidates, box)]: the largest known chunks, placed by layout."""
        lines = np.stack([resample(m, S) for m in rec["medians"]])
        out = []

        def visit(tree, op, slot, box, whole, path=()):
            idx = sorted(leaves(tree))
            if not idx:
                return
            if 0 < len(lines) - len(idx) < 3 and (box[1] - box[0]) > 700 and (box[3] - box[2]) > 700:
                op, slot = "", 0                            # it fills the character, so it is written as on its own
            found = self.lib.match(lines[idx], tree[2], op, slot, box) if len(idx) > 1 or tree[2] in "一丨" else []
            if how in ("trace", "own") and found:                    # donors most like the trace, not most usual
                u = unit(lines[idx])[0]
                X = self.lib.shapes[len(idx)]
                found = sorted(((c - 0.0, m) for c, m in found), key=lambda t: np.linalg.norm(X[t[1]] - u, axis=-1).mean(1).max())
            if path in loose:                               # its pieces ran into each other: along the trace
                b = np.array(pen.box_of(rec, idx), float)
                out.append((idx, [], b if not path else box, path))
                return
            kids = children(tree)
            if op == "⿻" and not (found and found[0][0] < 0.7):    # interlocked: nothing else will fit
                out.append((idx, [], box, path))
                return
            if found and found[0][0] < 1.3:
                out.append((idx, found, box, path))
                return
            if not kids and not found:
                part = self.known(tree[2], lines[idx])
                if part:
                    def own(t):
                        return (t[0], [own(k) for k in children(t)], t[2]) if children(t) else ("", [[idx[i] for i in leaves(t)]], t[2])
                    visit(own(part), op, slot, box, whole, path)
                    return
            if not kids:
                two = self.halves(lines, idx, box, rec) if len(idx) > 1 else None
                out.extend([(*t[:3], path + (("⿻", i),)) for i, t in enumerate(two)] if two else [(idx, found, box, path)])
                return
            counts = [len(leaves(k)) for k in kids]
            aspect = (box[1] - box[0]) / (box[3] - box[2])
            s = self.lib.share(tree[0].lstrip("~"), [k[2] for k in kids], counts, aspect, whole)
            traced = np.array(pen.box_of(rec, idx))
            kb = []
            for i, k in enumerate(kids):
                c = np.array(pen.box_of(rec, sorted(leaves(k))))
                own = np.concatenate([(c[[0, 2]] - traced[[0, 2]]) / (traced[[1, 3]] - traced[[0, 2]]),
                                      (c[[1, 3]] - traced[[0, 2]]) / (traced[[1, 3]] - traced[[0, 2]])])
                kb.append(own if s is None else s[1][i] * s[0][i] + (1 - s[1][i]) * own)
            if whole and s is not None:
                box = s[2]
            o, e = np.array([box[0], box[2]]), np.array([box[1] - box[0], box[3] - box[2]])
            for i, k in enumerate(kids):
                a, b = kb[i][:2] * e + o, kb[i][2:] * e + o
                visit(k, tree[0].lstrip("~"), i, np.array([a[0], b[0], a[1], b[1]]), False, path + ((tree[0].lstrip("~"), i),))

        visit(self.chars[ch]["layout"], "", 0, np.array([45.0, 975.0, -75.0, 850.0]), True)
        return out

    def reference(self, ch, rec):
        ref = self.drawn.get(ch)
        return same_order(ref, rec) if ref and len(ref["strokes"]) == len(rec["strokes"]) else None

    def known(self, label, lines):
        """The layout of a part we have with one stroke more or less than here (闞 with another 敢),
        in this character's strokes: only the piece with the odd stroke is left without a drawing."""
        rec, n = self.base.get(label), len(lines)
        if rec is None or n < 6 or abs(len(rec["strokes"]) - n) != 1 or not children(self.chars[label]["layout"]):
            return None
        m = len(rec["strokes"])
        full = np.stack([resample(x, S) for x in rec["medians"]])
        a, b = (lines, full) if m > n else (full, lines)     # b has the extra stroke
        best = min(((np.linalg.norm(unit(a)[0] - unit(np.delete(b, k, 0))[0], axis=-1).mean(), k) for k in range(len(b))))
        if best[0] > 0.11:
            return None
        k = best[1]

        def carry(tree):
            kids = children(tree)
            if kids:
                return (tree[0], [c for c in map(carry, kids) if leaves(c)], tree[2])
            idx = sorted(leaves(tree))
            if m > n:
                own = [i - (i > k) for i in idx if i != k]
            else:                                            # the extra stroke joins the piece before it
                own = [i + (i >= k) for i in idx] + ([k] if (k - 1 if k else 0) in idx else [])
            return ("", [sorted(own)], tree[2] if len(own) == len(idx) else tree[2] + "?")

        return carry(self.chars[label]["layout"])

    def halves(self, lines, idx, box, rec):
        """A part without a good drawing, cut in two pieces that have one (𡉀 = 八 over 土)."""
        best, whole = None, np.array(pen.box_of(rec, idx), float)
        for k in range(1, len(idx)):
            got, cost = [], 0.0
            if cKDTree(np.vstack([resample(rec["medians"][i], 24) for i in idx[:k]])).query(
                    np.vstack([resample(rec["medians"][i], 24) for i in idx[k:]]))[0].min() < 45:
                continue                                    # they touch: cutting there would lose the join
            for part in (idx[:k], idx[k:]):
                b = np.array(pen.box_of(rec, part), float)
                for l, h in ((0, 1), (2, 3)):
                    b[[l, h]] = (b[[l, h]] - whole[l]) / (whole[h] - whole[l]) * (box[h] - box[l]) + box[l]
                found = self.lib.match(lines[part], None, "", 0, b)
                if not found:
                    break
                got.append((part, found, b, (None, None, "")))
                cost += found[0][0] + (0.4 if len(part) == 1 else 0.0)
            if len(got) == 2 and (best is None or cost < best[0]):
                best = (cost, got)
        return best and best[1]

    def build(self, ch, rec):
        """-> (record, report) with every stroke hand drawn.

        The usual way first. When pieces run into each other or one is squashed out of proportion:
        donors closer to the trace, then the trace's own spacing, then new strokes along the trace for
        the smallest part that holds the trouble. The attempt with the least trouble wins."""
        tries = []
        unit_ = self.curves.target(0, len(rec["strokes"])) ** 2
        for how in ("usual", "strokes") if ch in ALONG else ("usual", "trace", "own", "strokes"):
            loose = ()
            if how == "strokes":
                last = min(tries, key=lambda t: t[1]["trouble"])[1]
                paths = {i: path for (idx, _), path in zip(last["chunks"], last["paths"]) for i in idx}
                loose = {tuple(x for x, y in itertools.takewhile(lambda t: t[0] == t[1], zip(paths[i], paths[j])))
                         for i, j in ([ALONG[ch]] if ch in ALONG else last["crossed"])}
                if not loose and last["over"] < 1:
                    continue
                loose = loose or {()}                       # overlapping without a crossing: all of it
            r, rep = self.attempt(ch, rec, "usual" if loose else how, loose)
            pieces = [idx for idx, _ in rep["chunks"]]
            piece = {i: k for k, idx in enumerate(pieces) for i in idx}
            bad = collisions(rec["medians"], r["medians"], piece)
            over = max(0.0, overlap(r["strokes"], pieces) - 1.2 * overlap(rec["strokes"], pieces)) / unit_
            rep.update(tries=how, crossed=bad, over=round(over, 2))
            rep["trouble"] = len(bad) + max(0.0, over - 0.35) + 2 * max(0.0, rep["bent"] - 0.55) + 0.12 * ("trace", "own", "strokes").count(how) * (1 + (how != "trace"))
            tries.append((r, rep))
            if ch in ALONG:
                if how == "strokes":
                    return r, rep
            elif rep["trouble"] < 0.13:
                break
        return min(tries, key=lambda t: t[1]["trouble"])

    @staticmethod
    def tilt(medians, rise=0.11):
        """Print strokes run level, written ones climb to the right: slant the piece until they do."""
        M = [np.asarray(m, float) for m in medians]
        flat = [m[-1] - m[0] for m in M if stroke_class(m) == 0 and abs(m[-1][0] - m[0][0]) > 90]
        if not flat:
            return M
        k = np.clip(rise - np.median([d[1] / d[0] for d in flat]), 0, rise)
        c = np.vstack(M)[:, 0].mean()
        return [np.stack([m[:, 0], m[:, 1] + k * (m[:, 0] - c)], 1) for m in M]

    def attempt(self, ch, rec, how, loose=()):
        n = len(rec["strokes"])
        chunks = []
        for idx, found, box, path in self.plan(ch, rec, how, loose):
            if found:
                node = self.lib.nodes[len(idx)][found[0][1]]
                src, sidx = self.base[node[0]], node[1]
            else:                                           # no such piece: real strokes along the trace
                st, md = [], []
                for med in self.tilt([rec["medians"][i] for i in idx]):
                    p, m, _ = self.brush.redraw(med, n)
                    st.append(p)
                    md.append(m)
                src, sidx, node = {"strokes": st, "medians": md}, list(range(len(idx))), None
            if how == "own":
                box = pen.box_of(rec, idx)
            chunks.append({"idx": idx, "src": src, "sidx": sidx, "box": np.array(box, float), "trace": np.array(pen.box_of(rec, idx), float), "from": node, "found": found, "path": path})
        kind, err = "layout", None
        target = None
        ref = self.reference(ch, rec)
        if how == "own":
            ref = None
        elif ref:
            kind, target = "animcjk", np.vstack([pen.path(s).ink for s in ref["strokes"]])
        elif self.kai:
            target = self.kai.outline(ch)
            kind = "kai" if target is not None else kind
        if target is not None:
            boxes, err = self.fitted(chunks, target)
            # another drawing of the same piece may suit this place better
            for c in chunks:
                for cost, m in c["found"][1:]:
                    node = self.lib.nodes[len(c["idx"])][m]
                    old = {k: c[k] for k in ("src", "sidx", "from")}
                    c.update(src=self.base[node[0]], sidx=node[1], **{"from": node})
                    b2, e2 = self.fitted(chunks, target, boxes)
                    if e2 < err - 0.35:
                        boxes, err = b2, e2
                    else:
                        c.update(old)
            for c, b in zip(chunks, boxes):
                c["box"] = np.array(b, float)
            if kind == "animcjk":
                self.adopt(chunks, ref)
            # the font reaches further out than the canvas: bring the whole back in
            b = np.array([c["box"] for c in chunks])
            for l, h, a, z in ((0, 1, 28.0, 996.0), (2, 3, -96.0, 872.0)):
                lo, hi = b[:, l].min(), b[:, h].max()
                k = min(1.0, (z - a) / (hi - lo))
                at = np.clip(lo, a, z - (hi - lo) * k)
                for c in chunks:
                    c["box"][l], c["box"][h] = (c["box"][l] - lo) * k + at, (c["box"][h] - lo) * k + at
        if target is None:
            self.hold(chunks, rec, n)
        self.part(ch, chunks, rec, n, target, ref)

        def bent(c):
            """How far the piece is from the proportions it was drawn in."""
            sb = pen.box_of(c["src"], c["sidx"])
            a, b = [max(x[1] - x[0], 90) / max(x[3] - x[2], 90) for x in (sb, c["box"])]
            return abs(float(np.log(a / b))) if len(c["idx"]) > 2 else 0.0

        S_, M_ = [None] * n, [None] * n
        for c in chunks:
            sb = pen.box_of(c["src"], c["sidx"])
            box = self.settle(c)
            for i, (p, xy, med, _) in zip(c["idx"], pen.draw(c["src"], c["sidx"], sb, box, n, self.curves.density, self.curves.target)):
                S_[i], M_[i] = p.text(xy), np.rint(med).astype(int).tolist()
        rep = {"how": kind, "err": err, "chunks": [(c["idx"], (c["from"][0], c["from"][2]) if c["from"] else None) for c in chunks],
               "paths": [c["path"] for c in chunks], "bent": round(max([bent(c) for c in chunks], default=0.0), 2)}
        return dict(rec, strokes=S_, medians=M_), rep

    def hold(self, chunks, rec, n):
        """A lone stroke that touches a piece (丿 on 王 in 玍) follows it to where it now is, so the
        join survives. Only used without a reference, which would place it better."""
        M = [resample(m, 24) for m in rec["medians"]]
        width = self.curves.target(0, n)
        for c in chunks:
            if len(c["idx"]) > 1 or c["from"]:
                continue
            tree = cKDTree(M[c["idx"][0]])
            near = [(min(tree.query(M[i])[0].min() for i in o["idx"]), k) for k, o in enumerate(chunks) if len(o["idx"]) > 1]
            if not near or min(near)[0] > 0.6 * width:
                continue
            o = chunks[min(near)[1]]
            for l, h in ((0, 1), (2, 3)):
                a, b = o["trace"][l], o["trace"][h]
                k = (o["box"][h] - o["box"][l]) / max(b - a, 1)
                c["box"][l], c["box"][h] = [o["box"][l] + (c["trace"][e] - a) * k for e in (l, h)]
            c["held"] = True

    def lines(self, c):
        a, b = np.array(pen.box_of(c["src"], c["sidx"]), float), np.asarray(c["box"], float)
        return [(resample(c["src"]["medians"][j], S) - a[[0, 2]]) / (a[[1, 3]] - a[[0, 2]]) * (b[[1, 3]] - b[[0, 2]]) + b[[0, 2]]
                for j in c["sidx"]]

    def adopt(self, chunks, ref):
        """Where a borrowed piece leaves a stroke far from the hand-drawn reference (申 in 痩 is
        shorter than anywhere else), use the reference's own strokes for that piece."""
        for c in chunks:
            want = [resample(ref["medians"][i], S) for i in c["idx"]]
            off = max(np.linalg.norm(g - w, axis=1).max() for g, w in zip(self.lines(c), want))
            if off > 55:
                c.update(src=ref, sidx=list(c["idx"]), box=np.array(pen.box_of(ref, c["idx"]), float), **{"from": ("=", None, "")})

    def ink(self, c, n):
        return [d[3] for d in pen.draw(c["src"], c["sidx"], pen.box_of(c["src"], c["sidx"]), self.settle(c), n, self.curves.density, self.curves.target)]

    @staticmethod
    def settle(c):
        """The chunk's box; a flat or upright piece keeps its own thickness."""
        sb, box = pen.box_of(c["src"], c["sidx"]), np.array(c["box"], float)
        for lo, hi in ((0, 1), (2, 3)):
            if sb[hi] - sb[lo] < 90:
                mid, half = (box[lo] + box[hi]) / 2, (sb[hi] - sb[lo]) / 2
                box[lo], box[hi] = mid - half, mid + half
        return box

    def part(self, ch, chunks, rec, n, target=None, ref=None):
        """Pieces that touch though the character keeps them apart give way until there is a gap."""
        want = 0.5 * self.curves.target(0, n)
        width = self.curves.target(0, n)
        blobs = None
        if target is not None:                              # which connected blob of the reference each piece lies on
            im = np.zeros((300, 300), np.uint8)
            if ref:
                loops = [pen.path(t).ink for t in ref["strokes"]]
                for p in loops:
                    cv2.fillPoly(im, [np.rint((p + 150) / 4.5).astype(np.int32)], 1)
            else:
                im = self.kai.mask(ch)
            count, lab = cv2.connectedComponents(im)
            yx = np.argwhere(lab > 0)
            near = cKDTree(yx[:, ::-1] * 4.5 - 150)
            blobs = []
            for c in chunks:
                got = set()
                for l in self.lines(c):                     # by stroke, so one stray point does not count
                    ids = lab[tuple(yx[near.query(l)[1]].T)]
                    got.add(int(np.bincount(ids).argmax()))
                blobs.append(got)

        near = {}
        lines = [resample(m, 24) for m in rec["medians"]]
        trust = 0.5 if blobs is not None else 0.15          # without a reference only a real crossing counts
        held = {c["idx"][0] for c in chunks if c.get("held")}

        def joined(i, j, p, q):
            """Do the strokes p of piece i and q of piece j belong together? (indexes in the character)"""
            if blobs is not None and not blobs[i] & blobs[j]:
                return False
            if blobs is None:
                a, b = chunks[i]["path"], chunks[j]["path"]
                k = next((k for k, (x, y) in enumerate(zip(a, b)) if x != y), None)
                if k is not None and a[k][0] != "⿻" and min(len(chunks[i]["idx"]), len(chunks[j]["idx"])) > 1:
                    return False                            # neighbours, not overlaid strokes: they stay apart
            if (p, q) not in near:
                near[p, q] = cKDTree(lines[p]).query(lines[q])[0].min() < (0.6 if {p, q} & held else trust) * width
            return near[p, q]

        for _ in range(16):
            strokes, moved = [self.ink(c, n) for c in chunks], False
            for i in range(len(chunks)):
                for j in range(i + 1, len(chunks)):
                    d, at = min(((lambda r: (r[0].min(), (q[r[0].argmin()] + p[r[1][r[0].argmin()]]) / 2))(cKDTree(p).query(q))
                                 for x, p in zip(chunks[i]["idx"], strokes[i]) for y, q in zip(chunks[j]["idx"], strokes[j])
                                 if not joined(i, j, x, y)), key=lambda t: t[0], default=(1e9, None))
                    if d >= want:
                        continue
                    a, b = chunks[i]["box"], chunks[j]["box"]
                    area = [(x[1] - x[0]) * (x[3] - x[2]) for x in (a, b)]
                    over = [max(min(a[h], b[h]) - max(a[l], b[l]), 0) for l, h in ((0, 1), (2, 3))]
                    small = int(area[1] < area[0])
                    inside = over[0] * over[1] > 0.5 * area[small]
                    # a piece tucked into the other's space (包 above the long stroke of 瓜) moves alone
                    for box in ([(a, b)[small]] if inside else [a, b]):
                        size = np.array([box[1] - box[0], box[3] - box[2]])
                        gone = np.array([at[0] - box[0], box[1] - at[0], at[1] - box[2], box[3] - at[1]]) / size.repeat(2)
                        if not inside:                      # side by side: along the axis they share least
                            gone[[2, 3] if over[0] / size[0] < over[1] / size[1] else [0, 1]] += 9
                        side = int(np.argmin(gone))
                        if size[side // 2] > 110:
                            box[side] += 0.4 * want * (-1 if side % 2 else 1)
                            moved = True
            if not moved:
                break

    def fitted(self, chunks, target, start=None):
        items = []
        for k, c in enumerate(chunks):
            ink = np.vstack([pen.path(c["src"]["strokes"][j]).ink for j in c["sidx"]])
            items.append((ink, pen.box_of(c["src"], c["sidx"]), c["box"] if start is None else start[k]))
        runs = [fit(items, target)]
        if start is None:                                   # a second start: where the trace has them
            runs.append(fit([(i, o, c["trace"]) for (i, o, _), c in zip(items, chunks)], target))
        return min(runs, key=lambda r: r[1])


_R = {}


def _start(path, font):
    import pickle

    base, chars, curves, drawn, traces, lib, brush = pickle.loads(open(path, "rb").read())
    _R.update(r=Rebuilder(base, chars, curves, Kai(font, base), drawn, lib, brush), traces=traces)


def _one(ch):
    return ch, *_R["r"].build(ch, _R["traces"][ch])


def main():
    import json
    import multiprocessing
    import pickle
    import tempfile

    root = Path(__file__).resolve().parents[2]
    out = root / "build/partgen"
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--references", type=Path, default=root.parents[1] / "shenzhen-dictionary/work/coverage")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--only", help="rebuild just these characters and keep the rest of rebuilt.pkl")
    args = ap.parse_args()
    from brush import repair

    rv = pickle.loads((out / "reviewed.pkl").read_bytes())
    chars, base = pickle.loads((out / "state.pkl").read_bytes())["chars"], rv["base"]
    curves = pen.Curves(base)
    fixed, _ = repair(rv["exp"], rv["traced"], base, curves.target)
    traces = {c: {**rv["exp"][c], **fixed.get(c, {})} for c in rv["printed"]}
    drawn = {}
    for name in ("Ja", "ZhHant", "ZhHans"):
        for line in (args.references / f"graphics{name}.txt").open():
            r = json.loads(line)
            if r["character"] in traces:
                drawn[r["character"]] = r
    todo = sorted(args.only) if args.only else rv["printed"]
    font = str(args.references / "usr/share/fonts/truetype/arphic/ukai.ttc")
    with tempfile.NamedTemporaryFile(suffix=".pkl") as f:
        f.write(pickle.dumps((base, chars, curves, drawn, traces, Library(base, chars), Brushes(base, curves.target))))
        f.flush()
        # spawn, not fork: workers forked after the library is built hang on macOS
        with multiprocessing.get_context("spawn").Pool(args.jobs, _start, (f.name, font)) as pool:
            got = {c: (r, rep) for c, r, rep in pool.imap_unordered(_one, todo, chunksize=8 if len(todo) > 50 else 1)}
    wrong = [c for c, (r, _) in got.items() if len(r["strokes"]) != len(traces[c]["strokes"])]
    if wrong:
        sys.exit(f"stroke count changed: {wrong}")
    done = pickle.loads((out / "rebuilt.pkl").read_bytes()) if args.only else {}
    done.update({c: r for c, (r, _) in got.items()})
    (out / "rebuilt.pkl").write_bytes(pickle.dumps({c: done[c] for c in rv["printed"]}))
    print(len(got), dict(collections.Counter(f"{r['how']}/{r['tries']}" for _, r in got.values())))
    print("look at:", " ".join(f"{c}{r['trouble']:.1f}" for c, (_, r) in sorted(got.items(), key=lambda t: -t[1][1]["trouble"]) if r["trouble"] >= 0.3))


if __name__ == "__main__":
    main()
