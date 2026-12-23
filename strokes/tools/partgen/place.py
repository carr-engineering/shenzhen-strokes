#!/usr/bin/env python3
"""Where an open Kai font puts every part of every character, and how big.

For each character of build/partgen/state.pkl, its library parts are laid over the font's glyph:
every part gets a box of its own, moved and stretched until the outlines agree. Points only pair
up when the outlines run the same way there, and a poor match is tried again from other starts, so
a part cannot settle one stroke off (肏: 肉 used to land on its own second stroke).

Where the font's ink for a part (or a group of parts) is separate from its neighbours, the box is
then taken from that ink itself, and so is the clearance between neighbours at every level.

UKai first (our common strokes come from it), then Taiwan's TW-Kai. Characters in neither font, or
whose glyph has another form, borrow from placed characters with the same parts in the same spots.
Characters that were drawn by hand (the base library, AnimCJK, the Cantonese additions) keep their
layout and are not in the output.

Writes build/partgen/placed.pkl {character: {"font", "boxes" (one per part), "err",
"goals" {(parts, parts): clearance, 0 where they touch}}}; font is "similar" for borrowed layouts.
"""
import argparse
import collections
import copy
import gzip
import json
import multiprocessing as mp
import pickle
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from scipy.spatial import cKDTree

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import pen  # noqa: E402

ROOT = HERE.parents[1]
OUT = ROOT / "build/partgen"
REFS = ROOT.parents[1] / "shenzhen-dictionary/work/coverage"
TURN = 45.0                      # units a point may be off for a quarter turn of direction
CELL = 3.0                       # raster cell for outlines, canvas units
SPAN = int(1300 / CELL)
GOOD = 18.0                      # a fit this close needs no second opinion
FAR = 30.0                       # past this the glyph is another form of the character


def outline(loops):
    """(points, outward normals) of the union of closed loops, and its mask."""
    im = np.zeros((SPAN, SPAN), np.uint8)
    for lp in loops:                                        # one by one: strokes overlap, and stay filled
        cv2.fillPoly(im, [np.rint((lp + 200) / CELL * 16).astype(np.int32)], 1, shift=4)
    return trace(im), im


def trace(im):
    P, N = [], []
    cs, _ = cv2.findContours(im, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    for c in cs:
        c = c[:, 0].astype(float)
        if len(c) < 12:
            continue
        t = np.roll(c, -4, 0) - np.roll(c, 4, 0)
        t /= np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-6)
        P.append(c[::3] * CELL - 200)
        N.append(np.stack([t[::3, 1], -t[::3, 0]], 1))       # holes run the other way round, so this holds for both
    return (np.vstack(P), np.vstack(N)) if P else (np.zeros((0, 2)), np.zeros((0, 2)))


class Font:
    def __init__(self, path, index=0):
        from fontTools.ttLib import TTCollection, TTFont
        from PIL import ImageFont
        f = TTCollection(path).fonts[index] if str(path).endswith("ttc") else TTFont(path, lazy=True)
        self.has = {chr(c) for c in f.getBestCmap()}
        self.font = ImageFont.truetype(str(path), 512, index=index)
        self.scale, self.shift = np.ones(2), np.zeros(2)

    def loops(self, ch):
        from PIL import Image, ImageDraw
        im = Image.new("L", (640, 640), 0)
        ImageDraw.Draw(im).text((64, 32), ch, font=self.font, fill=255)
        cs, tree = cv2.findContours((np.array(im) > 127).astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
        return [c[:, 0].astype(float) * [2, -2] * self.scale + self.shift for c in cs if len(c) > 12]

    def calibrate(self, records, chars):
        """Put the font where our hand-drawn characters are."""
        r = []
        for ch in chars:
            if ch in self.has and (lp := self.loops(ch)):
                p, b = np.vstack(lp), pen.box_of(records[ch], range(len(records[ch]["strokes"])))
                r.append((*p.min(0), *p.max(0), *b))
        r = np.array(r)
        scale = np.array([np.median((r[:, 5 + 2 * a] - r[:, 4 + 2 * a]) / (r[:, 2 + a] - r[:, a])) for a in (0, 1)])
        self.shift = np.array([np.median((r[:, 5 + 2 * a] + r[:, 4 + 2 * a]) / 2 - scale[a] * (r[:, 2 + a] + r[:, a]) / 2)
                               for a in (0, 1)])
        self.scale = scale

    def glyph(self, ch):
        """(points, normals), mask with holes open."""
        im = np.zeros((SPAN, SPAN), np.uint8)
        cv2.fillPoly(im, [np.rint((lp + 200) / CELL * 16).astype(np.int32) for lp in self.loops(ch)], 1, shift=4)
        return trace(im), im


def feature(p, n):
    return np.hstack([p, n * TURN])


class Fit:
    """Boxes of several parts on one glyph. parts: [(points, normals) in the part's own unit box]"""

    def __init__(self, parts, target, lone=()):
        """lone: for each part (width, height) of its drawing when it is a single stroke, else None"""
        self.lone = list(lone) or [None] * len(parts)
        self.U = np.vstack([p for p, _ in parts])
        self.N = np.vstack([n for _, n in parts])
        self.which = np.concatenate([np.full(len(p), k) for k, (p, _) in enumerate(parts)])
        self.k = len(parts)
        step = max(1, len(target[0]) // 700)
        self.t, self.tn = target[0][::step], target[1][::step]
        self.tree = cKDTree(feature(self.t, self.tn))

    def swap(self, k, part, lone=None):
        """The same fit with another drawing for part k."""
        f = copy.copy(self)
        f.lone = [*self.lone[:k], lone, *self.lone[k + 1:]]
        rest = self.which != k
        f.U, f.N = np.vstack([self.U[rest], part[0]]), np.vstack([self.N[rest], part[1]])
        f.which = np.concatenate([self.which[rest], np.full(len(part[0]), k)])
        return f

    def by_part(self, v):
        """Error of each part, from both sides."""
        f = feature(*self.place(v))
        a = np.minimum(self.tree.query(f)[0], 80)
        b, i = cKDTree(f).query(feature(self.t, self.tn))
        b, near = np.minimum(b, 80), self.which[i]
        return np.array([max(a[self.which == k].mean(), b[near == k].mean() if (near == k).sum() > 8 else 0) for k in range(self.k)])

    def place(self, v):
        w = v[self.which]
        size = w[:, [1, 3]] - w[:, [0, 2]]
        n = self.N / size                                    # stretching turns the outline
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
        return self.U * size + w[:, [0, 2]], n

    def run(self, v, softs):
        v = v.copy()
        for soft in softs:
            q, n = self.place(v)
            f = feature(q, n)
            d0, i0 = self.tree.query(f)
            d1, i1 = cKDTree(f).query(feature(self.t, self.tn))
            u, k = np.vstack([self.U, self.U[i1]]), np.concatenate([self.which, self.which[i1]])
            goal, d = np.vstack([self.t[i0], self.t]), np.concatenate([d0, d1])
            w = 1 / (1 + (d / soft) ** 2) ** 2
            w[: len(q)] /= len(q)
            w[len(q):] /= len(self.t)
            for c in range(self.k):
                m = k == c
                for ax, (i, j) in enumerate(((0, 1), (2, 3))):
                    A = np.stack([1 - u[m, ax], u[m, ax]], 1)
                    W = w[m][:, None]
                    keep = np.eye(2) * 0.04 * W.sum()
                    v[c, [i, j]] = np.linalg.solve(A.T @ (A * W) + keep + 1e-9 * np.eye(2),
                                                   A.T @ (goal[m, ax:ax + 1] * W)[:, 0] + keep @ v[c, [i, j]])
                    if v[c, j] - v[c, i] < 24:
                        mid = (v[c, i] + v[c, j]) / 2
                        v[c, i], v[c, j] = mid - 12, mid + 12
                self.thin(v, c)
        return v, self.error(v)

    def thin(self, v, c):
        """A lone stroke keeps its thickness: 一 must not swell to cover the part below it (㔐)."""
        if self.lone[c]:
            w0, h0 = self.lone[c]
            along, across = (0, 2) if w0 > h0 else (2, 0)
            if max(w0, h0) > 2 * min(w0, h0):
                grow = min((v[c, along + 1] - v[c, along]) / max(w0, h0), 1.0) ** 0.5
                usual, now = min(w0, h0) * grow, v[c, across + 1] - v[c, across]
                size, mid = np.clip(now, 0.7 * usual, 1.3 * usual), (v[c, across] + v[c, across + 1]) / 2
                v[c, [across, across + 1]] = mid - size / 2, mid + size / 2

    def error(self, v):
        """How far apart the outlines still are, both ways; the worse direction counts more."""
        f = feature(*self.place(v))
        a = np.minimum(self.tree.query(f)[0], 80).mean()
        b = np.minimum(cKDTree(f).query(feature(self.t, self.tn))[0], 80).mean()
        return float(0.35 * min(a, b) + 0.65 * max(a, b))

    def solve(self, start, good=13.0):
        lo, hi = start[:, [0, 2]].min(0), start[:, [1, 3]].max(0)
        tl, th = self.t.min(0), self.t.max(0)
        v = start.copy()
        for ax, (i, j) in enumerate(((0, 1), (2, 3))):
            v[:, [i, j]] = (start[:, [i, j]] - lo[ax]) / (hi[ax] - lo[ax]) * (th[ax] - tl[ax]) + tl[ax]
        first = v
        best, e = self.run(v, np.geomspace(110, 12, 22))
        for turn in range(2):
            if e < good:
                break
            before = e
            for c in range(self.k):                          # let each part reach over its neighbours
                for base in ((best, first) if not turn else (best,)):
                    for i, d in ((0, -1), (1, 1), (2, -1), (3, 1)):
                        t = base.copy()
                        ax = i // 2
                        t[c, i] = np.clip(t[c, i] + d * 130, tl[ax], th[ax])
                        if abs(t[c, i] - base[c, i]) < 30:
                            continue
                        w, x = self.run(t, (60, 40, 26, 18))
                        if x < e - 0.3:
                            best, e = w, x
            if e < before:
                best, e = self.run(best, (30, 20, 14, 10))
            if e > before - 0.3:
                break
        return best, e


def members(info):
    """tree node -> tuple of part indexes, or None where the node cuts through a part."""
    of = {s: k for k, p in enumerate(info["parts"]) for s in p["idx"]}
    size = [len(p["idx"]) for p in info["parts"]]

    def strokes(t):
        return list(t[1][0]) if not t[0] and t[1] and not isinstance(t[1][0], tuple) else [s for x in t[1] for s in strokes(x)]

    def group(t):
        S = strokes(t)
        ks = sorted({of[s] for s in S})
        return tuple(ks) if sum(size[k] for k in ks) == len(S) else None
    return group


def nodes(info):
    """[(operator, [part group of each child], [child label])] from the top down, where children are whole parts."""
    group, out = members(info), []

    def visit(t):
        if not t[0] or not t[1] or not isinstance(t[1][0], tuple):
            return
        g = [group(k) for k in t[1]]
        if len(g) > 1 and all(g):
            out.append((t[0].lstrip("~"), g, [k[2] for k in t[1]]))
        for k in t[1]:
            visit(k)
    visit(info["layout"])
    return out


def kids(info):
    n = nodes(info)
    return n[0][1] if n and sum(map(len, n[0][1])) == len(info["parts"]) else None


def extent(boxes, ks):
    b = boxes[list(ks)]
    return np.array([b[:, 0].min(), b[:, 1].max(), b[:, 2].min(), b[:, 3].max()])


def move(boxes, ks, to):
    """Carry the boxes of a group along when the group's own box becomes `to`."""
    e = extent(boxes, ks)
    for k in ks:
        for i, j in ((0, 1), (2, 3)):
            f = (to[j] - to[i]) / max(e[j] - e[i], 1e-6)
            boxes[k, [i, j]] = to[i] + (boxes[k, [i, j]] - e[i]) * f


def settle(fit, v, info, im, trust=False):
    """Take boxes and clearances from the glyph's separate pieces of ink. -> boxes, goals, refused

    trust: take even boxes far from the fitted ones (a new start for the fit)."""
    q, n = fit.place(v)
    trees = [cKDTree(q[fit.which == k]) for k in range(fit.k)]
    count, lab = cv2.connectedComponents(im, connectivity=8)
    ink = []                                                 # (points, parts they belong to)
    for c in range(1, count):
        p, _ = trace((lab == c).astype(np.uint8))
        if len(p) >= 5:
            # the part that explains most of the piece, then any part needed for what is left: lying close
            # to a neighbour is not belonging to it (鴪: the end of 穴 beside the first dot of 鳥)
            d = np.stack([t.query(p)[0] for t in trees])
            near, left, who = d.argmin(0), np.ones(len(p), bool), set()
            while left.mean() > (0.1 if who else 0):
                k = int(np.bincount(near[left], minlength=fit.k).argmax())
                if k in who:
                    break
                who.add(k)
                left &= d[k] > 26
            ink.append((p, who))
    v, refused, goals = v.copy(), 0, {}

    def snap(ks):
        nonlocal refused
        mine = [(p, o) for p, o in ink if o & set(ks)]
        if not mine or any(o - set(ks) for _, o in mine) or set().union(*(o for _, o in mine)) != set(ks):
            return
        p = np.vstack([p for p, _ in mine])
        to = np.array([p[:, 0].min(), p[:, 0].max(), p[:, 1].min(), p[:, 1].max()])
        if to[1] - to[0] < 12 or to[3] - to[2] < 12:
            return
        if trust:
            return move(v, ks, to)
        if np.abs(to - extent(v, ks)).max() > 85:
            refused += 1                                     # another form of the part, or a piece given to the wrong one
            return
        # ends of strokes differ between two hands: meet halfway between the ink's extent and the strokes' places
        move(v, ks, (to + extent(v, ks)) / 2)
        for k in ks:
            fit.thin(v, k)

    snap(tuple(range(fit.k)))
    for _, groups, _ in nodes(info):
        for g in groups:
            snap(g)
        for a, b in zip(groups, groups[1:]):
            A = [p for p, o in ink if o & set(a)]
            B = [p for p, o in ink if o & set(b)]
            if any(o & set(a) and o & set(b) for _, o in ink):
                goals[a, b] = 0.0
            elif A and B:
                goals[a, b] = float(cKDTree(np.vstack(A)).query(np.vstack(B))[0].min())
    return v, goals, refused


_G = {}


def start():
    st = pickle.loads((OUT / "state.pkl").read_bytes())
    rec = {**st["extra"], **st["base"]}
    tw = REFS / "twkai"
    uk, a = Font(REFS / "usr/share/fonts/truetype/arphic/ukai.ttc"), Font(tw / "TW-Kai.ttf")
    some = [c for c in sorted(st["base"]) if "\u4e00" <= c <= "\u9fff"][200:9000:60]
    for f in (uk, a):
        f.calibrate(rec, some)
    more = [Font(tw / f"TW-Kai-Ext-{x}.ttf") for x in "BG"]
    for f in more:
        f.scale, f.shift = a.scale, a.shift
    # every drawing of every part: {(label, strokes): {(character, strokes): (uses, spots)}}
    pool = collections.defaultdict(dict)
    for c, i in sorted(st["chars"].items()):
        for p in i["parts"]:
            slot = tuple(p.get("slot") or ())
            keys = [] if p["from"] == c and i["set"] == "released" else [(p["from"], tuple(p["sidx"]))]
            if i["set"] == "base":
                keys.append((c, tuple(p["idx"])))
            for key in dict.fromkeys(keys):
                used, spots = pool[p["label"], len(p["idx"])].setdefault(key, [0, set()])
                pool[p["label"], len(p["idx"])][key][0] = used + 1
                spots.add(slot)
    _G.update(pool=dict(pool), base=st["base"], chars=st["chars"], rec=rec, fonts={"ukai": [uk], "twkai": [a, *more]}, shapes={})


def shape(p):
    """A library part's outline in its unit box."""
    key = (p["from"], tuple(p["sidx"]))
    if key not in _G["shapes"]:
        r = _G["rec"][p["from"]]
        b = np.asarray(pen.box_of(r, p["sidx"]), float)
        (pts, n), _ = outline([pen.path(r["strokes"][i]).ink for i in p["sidx"]])
        size = b[[1, 3]] - b[[0, 2]]
        step = max(1, len(pts) // 240)
        n = n[::step] * size
        _G["shapes"][key] = ((pts[::step] - b[[0, 2]]) / size, n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9))
    return _G["shapes"][key]


def lone(c, idx):
    b = pen.box_of(_G["rec"][c], idx)
    return (b[1] - b[0], b[3] - b[2]) if len(idx) == 1 else None


def lines(rec, idx):
    """Medians of some strokes, eight points each, in the unit box of their outlines."""
    b = np.asarray(pen.box_of(rec, idx), float)
    out = []
    for i in idx:
        m = np.asarray(rec["medians"][i], float)
        d = np.r_[0, np.cumsum(np.hypot(*np.diff(m, axis=0).T))]
        t = np.linspace(0, d[-1], 8)
        out.append(np.stack([np.interp(t, d, m[:, 0]), np.interp(t, d, m[:, 1])], 1))
    return (np.array(out) - b[[0, 2]]) / (b[[1, 3]] - b[[0, 2]])


def drawings(ch, k, box, most=9):
    """Other drawings of a part: the library's first, then pieces of hand-drawn characters.
    -> [(from, strokes)], only those whose strokes come in the same order"""
    p, rec = _G["chars"][ch]["parts"][k], _G["rec"]
    key = p["label"], len(p["idx"])
    have = (p["from"], tuple(p["sidx"]))
    slot, shape_ = tuple(p.get("slot") or ()), (box[1] - box[0]) / max(box[3] - box[2], 1)
    rows = []
    for (c, idx), (used, sl) in _G["pool"].get(key, {}).items():
        if (c, idx) != have and c != ch:
            b = pen.box_of(rec[c], idx)
            off = abs(np.log((b[1] - b[0]) / max(b[3] - b[2], 1) / shape_))
            rows.append((off + (0 if slot in sl else 0.25) - (0.35 if used > 1 else 0) , c, idx))
    if p["label"] in _G["base"] and p["label"] != ch and len(rec[p["label"]]["strokes"]) == len(p["idx"]):
        rows.append((0.0, p["label"], tuple(range(len(p["idx"])))))
    mine, out = lines(rec[ch], p["idx"]), []
    for _, c, idx in sorted(rows):
        if np.linalg.norm(lines(rec[c], idx) - mine, axis=-1).mean(1).max() < 0.36 and (c, idx) not in out:
            out.append((c, idx))
        if len(out) == most:
            break
    return out


def one(ch):
    if not _G:
        start()
    info = _G["chars"][ch]
    first = [shape(p) for p in info["parts"]]
    boxes = np.array([p["box"] for p in info["parts"]], float)
    tried = []
    for name, fonts in _G["fonts"].items():
        f = next((f for f in fonts if ch in f.has), None)
        if not f:
            continue
        (p, n), im = f.glyph(ch)
        if len(p) < 20:
            continue
        fit = Fit(first, (p, n), [lone(q["from"], q["sidx"]) for q in info["parts"]])
        v, e = fit.solve(boxes)
        swap = {}
        # a drawing from another spot may not suit this one (㔐: 一 as the slanted stroke of 或): try the others
        for _ in range(2):
            each, before = fit.by_part(v), e
            for k in np.argsort(-each):
                mine = info["parts"][k]["from"] == ch and k not in swap      # composed long ago, maybe badly
                if each[k] < 14 and not mine:
                    continue
                # a part of one stroke hardly moves the whole error, so its own counts too
                keep, now = None, e + 0.2 * each[k]
                for c, idx in drawings(ch, k, v[k]):
                    g = fit.swap(k, shape({"from": c, "sidx": idx}), lone(c, idx))
                    w, x = g.run(v, (45, 28, 18, 12))
                    # a small stroke blown up never looks drawn for the spot; making one smaller does little harm
                    src = np.asarray(pen.box_of(_G["rec"][c], idx), float)
                    grow = np.log(max(w[k][1] - w[k][0], w[k][3] - w[k][2]) / max(src[1] - src[0], src[3] - src[2], 1))
                    y = x + 0.2 * g.by_part(w)[k] + 4 * max(grow - 0.35, -grow - 1.0, 0)
                    if y < (keep[0] if keep else now + (2.0 if mine else -1.0)):
                        keep = y, x, w, g, (c, idx)
                if keep:
                    _, e, v, fit, swap[int(k)] = keep
                    each = fit.by_part(v)
            if e > before - 1:
                break
        # the ink's own boxes, where they agree with the fit; a fit started from the ink; or the fit alone
        ways = [(v, e, *settle(fit, v, info, im))]
        w, x = fit.run(settle(fit, v, info, im, trust=True)[0], (40, 26, 18, 12))
        ways.append((w, x, *settle(fit, w, info, im)))
        best = None
        for raw, x, snapped, goals, refused in ways:
            for boxes_, bonus in ((snapped, 3.0), (raw, 0.0)):
                y = fit.error(boxes_)
                score = y - bonus + 2 * refused * (bonus > 0)
                if best is None or score < best[0]:
                    best = score, x, y, boxes_, goals, refused
        _, x, y, v, goals, refused = best
        tried.append((y > FAR, y, {"font": name, "boxes": v.round(1).tolist(), "err": round(x, 1), "after": round(y, 1),
                                   "refused": refused, "goals": goals, "swap": swap}))
        if y < GOOD:
            break
    return ch, min(tried, key=lambda t: t[:2]) if tried else None


# ---- characters the fonts cannot settle -------------------------------------------------------

def borrow(info, places, sizes):
    """Layout of a character from those with the same part in the same spot. None when there are too few."""
    ns = nodes(info)
    if not ns or sum(map(len, ns[0][1])) != len(info["parts"]):
        return None
    op, groups, labels = ns[0]
    n = [sum(len(info["parts"][k]["idx"]) for k in g) for g in groups]
    v = np.array([p["box"] for p in info["parts"]], float)
    gaps = []
    for s, g in enumerate(groups):
        rows = places.get((op, len(groups), s, labels[s]), [])
        w = 1.0
        if len(rows) < 4:                                    # any part of about this size there
            rows, w = sizes.get((op, len(groups), s), []), 0.0
        if len(rows) < 8 and w == 0.0:
            return None
        far = np.array([sum(abs(np.log(x / y)) for x, y in zip(r[0], n)) for r in rows])
        near = [rows[i] for i in far.argsort()[:15]]
        to = np.median([r[1] for r in near], 0)
        gaps.append([r[2] for r in near])
        move(v, g, to)
    goals = {(a, b): float(np.median([r[i] for r in gaps[i] + gaps[i + 1]]))
             for i, (a, b) in enumerate(zip(groups, groups[1:]))}
    return {"font": "similar", "boxes": v.round(1).tolist(), "err": 0.0, "refused": 0, "goals": goals}


def lend(chars, placed):
    """What borrow() looks up: {(operator, children, slot, label): [(stroke counts, box, gaps)]}, and without labels."""
    places, sizes = collections.defaultdict(list), collections.defaultdict(list)
    for ch, r in placed.items():
        ns = nodes(chars[ch])
        if not ns or sum(map(len, ns[0][1])) != len(chars[ch]["parts"]):
            continue
        op, groups, labels = ns[0]
        gaps = [r["goals"].get(p) for p in zip(groups, groups[1:])]
        if None in gaps:
            continue
        n, b = [sum(len(chars[ch]["parts"][k]["idx"]) for k in g) for g in groups], np.array(r["boxes"])
        for s, g in enumerate(groups):
            row = (n, extent(b, g), gaps)
            places[op, len(groups), s, labels[s]].append(row)
            sizes[op, len(groups), s].append(row)
    return places, sizes


def by_hand(chars):
    """Characters with a hand-drawn layout of their own."""
    f = ROOT.parents[1] / "shenzhen-dictionary/pipeline/strokes/expansion/released.json.gz"
    ev = json.loads(gzip.decompress(f.read_bytes()))["evidence"]
    return {c for c, i in chars.items() if i["set"] != "released" or ev[c]["method"] in ("ZhHans", "ZhHant", "Ja")}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", default="", help="redo just these characters")
    args = ap.parse_args()
    t = time.time()
    chars = pickle.loads((OUT / "state.pkl").read_bytes())["chars"]
    hand = by_hand(chars)
    todo = [c for c in args.only] or sorted(set(chars) - hand)
    with mp.get_context("spawn").Pool(7) as pool:
        res = dict(pool.imap_unordered(one, todo, chunksize=12))
    placed = {c: r[2] for c, r in res.items() if r and not r[0]}
    if args.only:
        old = pickle.loads((OUT / "placed.pkl").read_bytes())
        for c, r in res.items():
            if r:
                old["placed" if not r[0] else "tried"][c] = r[2] if not r[0] else r
                print(c, r[0], round(r[1], 1), r[2]["font"], r[2]["swap"])
        (OUT / "placed.pkl").write_bytes(pickle.dumps(old))
        return
    places, sizes = lend(chars, placed)
    kept = []
    for c in todo:
        if c not in placed and len(chars[c]["parts"]) > 1:
            r = borrow(chars[c], places, sizes)
            if r:
                placed[c] = r
        if c not in placed:
            kept.append(c)
    (OUT / "placed.pkl").write_bytes(pickle.dumps({"placed": placed, "tried": {c: r for c, r in res.items() if r and r[0]}}))
    print(f"{len(todo)} characters:", dict(collections.Counter(r["font"] for r in placed.values())),
          f"keep their layout: {len(kept)}", "".join(kept)[:60], f"{time.time() - t:.0f} s")


if __name__ == "__main__":
    main()
