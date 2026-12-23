#!/usr/bin/env python3
"""Compose every character from the standard part library, with spacing between parts.

Reads build/partgen/state.pkl (standard.py): for each character its parts (label, strokes, box,
the library drawing used) and its layout tree (⿰ ⿱ ⿲ ⿳ and the enclosures, down to the parts).

1. Place each part's library drawing into the part's box and even the stroke weight (generate.py).
2. Spacing: at every layout node whose children are whole parts, measure the clearance between
   neighbouring children (the shortest distance between their outlines) and bring it to the one of
   the open Kai font (place.py), or of the hand drawing for characters that have one: each child
   grows or shrinks a little on the shared side (⿰ ⿱ ⿲ ⿳), the inner part inside its enclosure
   (⿴ ⿵ ⿶ ⿷ ⿸ ⿹ ⿺). Never under --gap, never by more than --cap of a part's size.
3. Pull apart what still runs together and is separate in the font (untangle.py).
4. Write build/partgen/explorer/ (index.json + shards) for the review explorer, and a report.

Needs numpy and scipy.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import math
import multiprocessing
import pickle
import shutil
import sqlite3
import sys
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
from colour import colour, mappings
import structure  # noqa: E402
from generate import geometry_error  # noqa: E402
import pen  # noqa: E402
from score import Reference  # noqa: E402
from relations import glyph, raster  # noqa: E402
from untangle import BY_HAND, by_hand, untangle  # noqa: E402
import generate_stroke_data as codec  # noqa: E402

ROOT = HERE.parent.parent
OUT = ROOT / "build/partgen"
DECOMPOSITION = ROOT.parents[1] / "shenzhen-dictionary/pipeline/out/packs/decomposition.db"
SIDE = "⿰⿲"
STACK = "⿱⿳"
ENCLOSE = "⿴⿵⿶⿷⿸⿹⿺"


# ---- composing ------------------------------------------------------------------------------

def clearance(pa, pb, far=60.0):
    if not len(pa) or not len(pb):
        return math.inf
    lo, hi = pb.min(0) - far, pb.max(0) + far               # further apart than this never matters
    near = pa[((pa > lo) & (pa < hi)).all(1)]
    if not len(near):
        return far
    return float(min(cKDTree(near).query(pb, k=1)[0].min(), far))


def canvas(box):
    """A part's box, kept on the 1024 canvas."""
    return [min(max(float(v), lo), hi) for v, lo, hi in zip(box, (4, 24, -120, -100), (1000, 1020, 876, 896))]


class Composer:
    def __init__(self, records, density, target):
        self.records, self.density, self.target = records, density, target

    def draw_part(self, p, box, n):
        """[(stroke index, path, control points, median, sampled outline)] for part p in box."""
        src = self.records[p["from"]]
        drawn = pen.draw(src, p["sidx"], pen.box_of(src, p["sidx"]), box, n, self.density, self.target,
                         keep=p["kind"] == "whole")
        return [(i, *d) for i, d in zip(p["idx"], drawn)]

    def compose(self, ch, info, rec, spacing, gap, cap, own=(), ease=0.6):
        """own: indexes of the parts to draw from this character's own strokes.
        ease: how much of the font's clearance to open where fitted parts come too close; 0 only measures."""
        n = len(rec["strokes"])
        parts = [{**p, "from": ch, "sidx": p["idx"], "kind": "own"} if k in own else p
                 for k, p in enumerate(info["parts"])]
        fell_back = []
        boxes = [canvas(p["box"]) for p in parts]
        drawn = [self.draw_part(p, boxes[k], n) for k, p in enumerate(parts)]
        part_of = {}
        for k, p in enumerate(parts):
            for s in p["idx"]:
                part_of[s] = k
        orig_ink = [pen.path(st).ink for st in rec["strokes"]] if spacing else []
        moves = []

        def strokes_of(tree):
            op, kids = tree[0], tree[1]
            if not op and kids and not isinstance(kids[0], tuple):
                return list(kids[0])
            return [s for k in kids for s in strokes_of(k)]

        def group(tree):
            """Part indexes of a subtree, or None when the subtree cuts through a part."""
            S = strokes_of(tree)
            ks = {part_of[s] for s in S}
            if sum(len(parts[k]["idx"]) for k in ks) != len(S):
                return None
            return sorted(ks)

        def gen_ink(ks):
            pts = [d[4] for k in ks for d in drawn[k]]
            return np.vstack(pts) if pts else np.zeros((0, 2))

        def orig_of(ks):
            pts = [orig_ink[s] for k in ks for s in parts[k]["idx"]]
            return np.vstack(pts) if pts else np.zeros((0, 2))

        def extent(ks):
            b = np.array([boxes[k] for k in ks])
            return b[:, 0].min(), b[:, 1].max(), b[:, 2].min(), b[:, 3].max()

        def scale(ks, ax, anchor, f):
            for k in ks:
                b = boxes[k]
                lo, hi = (0, 1) if ax == "x" else (2, 3)
                b[lo] = anchor + (b[lo] - anchor) * f
                b[hi] = anchor + (b[hi] - anchor) * f
                if b[hi] - b[lo] < 4:
                    m = (b[hi] + b[lo]) / 2
                    b[lo], b[hi] = m - 2, m + 2

        def redraw(ks):
            for k in ks:
                drawn[k] = self.draw_part(parts[k], boxes[k], n)

        def wrapped(ga, gb):
            """One group sits mostly inside the other's box (灰: 火 under the arm of 厂)."""
            ea, eb = extent(ga), extent(gb)
            ix = max(0.0, min(ea[1], eb[1]) - max(ea[0], eb[0]))
            iy = max(0.0, min(ea[3], eb[3]) - max(ea[2], eb[2]))
            area = lambda e: max(e[1] - e[0], 1) * max(e[3] - e[2], 1)  # noqa: E731
            return ix * iy > 0.5 * min(area(ea), area(eb))

        want = gap * self.target(0, n)          # share of a typical horizontal stroke's width here
        font = info.get("goals")                # clearances of an open Kai font (place.py), when it set the boxes

        def visit(tree):
            op, kids = tree[0], tree[1]
            if not op or not kids or not isinstance(kids[0], tuple):
                return
            groups = [group(k) for k in kids]
            if any(g is None or not g for g in groups):
                return
            base = op.lstrip("~")
            loose = op.startswith("~")                       # strokes written in turns; still apart if the font says so (㘝)
            if loose and len(groups) == 2 and info.get("font") in ("ukai", "twkai"):
                loose = (font or {}).get((tuple(groups[0]), tuple(groups[1])), 0) < 8
            if spacing and not loose and base in SIDE + STACK + ENCLOSE:
                pairs = list(zip(range(len(groups)), range(1, len(groups)))) if base in SIDE + STACK else [(0, 1)]
                for a, b in pairs:
                    if base in ENCLOSE and len(groups) != 2:
                        break
                    g_org = clearance(orig_of(groups[a]), orig_of(groups[b]))
                    if font is not None:
                        g_org = font.get((tuple(groups[a]), tuple(groups[b])), g_org)
                        # one group may touch a neighbour at one point only: close is right, running together is not
                        goal = max(min(g_org, 200.0), 0.5 * want)
                        fitted = info.get("font") in ("ukai", "twkai")
                        if g_org < 4 and (fitted or clearance(orig_of(groups[a]), orig_of(groups[b])) < 2):
                            continue                         # joined in the font (㔐: 韭 hangs from 一)
                        if fitted and clearance(gen_ink(groups[a]), gen_ink(groups[b])) < g_org:
                            # our strokes fill the fitted box a little differently: open a gap, but
                            # do not squeeze the parts out of shape for the last bit of it (㐜)
                            goal = max(min(goal, 16.0), ease * goal) if ease >= 0.5 else ease * goal
                    elif g_org < 2:             # parts that touch or cross in the hand drawing are meant to
                        moves.append((base, a, b, g_org, clearance(gen_ink(groups[a]), gen_ink(groups[b]))))
                        continue
                    else:
                        goal = max(g_org, want)
                    # borrowed layouts and overlapping parts may need more room than a fitted one
                    room = {"similar": 3.5}.get(info.get("font"), 1.0) * cap
                    for _ in range(8 if ease else 0):
                        g_gen = clearance(gen_ink(groups[a]), gen_ink(groups[b]), 60.0 if font is None else 200.0)
                        depth = sum(pen.touch(x[4], y[4]) for i in groups[a] for x in drawn[i]
                                    for j in groups[b] for y in drawn[j]) if g_gen < 4 else 0
                        short = goal - g_gen + (min(8 + depth / 4, 40) if depth else 0)
                        if abs(short) < 3 or not self.give(base, groups, a, b, short, extent, scale,
                                                           max(room, 2.2 * cap) if depth else room, gen_ink):
                            break
                        redraw(groups[a] + groups[b])
                    g_end = clearance(gen_ink(groups[a]), gen_ink(groups[b]))
                    if g_end < 0.5 * min(goal, 2 * want) and font is None:
                        # still touching where they should not: the shared drawing does not fit this
                        # spot (灰: a wide 火 under the arm of 厂), use the own one
                        for k in groups[a] + groups[b]:
                            if parts[k]["from"] != ch and parts[k].get("rough") != "raw":
                                parts[k] = {**parts[k], "from": ch, "sidx": parts[k]["idx"], "kind": "crossing"}
                                boxes[k] = canvas(parts[k]["box"])
                                fell_back.append(k)
                        redraw(groups[a] + groups[b])
                        g_end = clearance(gen_ink(groups[a]), gen_ink(groups[b]))
                    moves.append((base, a, b, g_org, g_end))
            for k in kids:
                visit(k)

        self.limits = {}
        visit(info["layout"])
        S, M, comps, inks = [None] * n, [None] * n, [None] * n, [None] * n
        for k, d in enumerate(drawn):
            for i, path, xy, med, inks[i] in d:
                S[i], M[i], comps[i] = path.text(xy), np.rint(med).astype(int).tolist(), k
        return {"strokes": S, "medians": M, "strokeComponents": comps, "parts": parts, "ink": inks,
                "fell_back": sorted(set(fell_back))}, boxes, moves

    def best(self, ch, info, rec, gap, cap):
        """Compose, look for defects, and redraw what caused them until the character is clean.

        A part that collides or lost a join is drawn from the character's own strokes. When that is
        not enough the spacing goes. The attempt with the least wrong wins. -> (unspaced, spaced, moves, defects left)"""
        ink = [pen.path(st).ink for st in rec["strokes"]]
        for p in info["parts"]:
            if p.get("swapped"):                             # its joins are those of the drawing it now uses
                src = self.records[p["from"]]
                a, b = (np.asarray(pen.box_of(r, i), float) for r, i in ((src, p["sidx"]), (rec, p["idx"])))
                for i, j in zip(p["idx"], p["sidx"]):
                    ink[i] = (pen.path(src["strokes"][j]).ink - a[[0, 2]]) / (a[[1, 3]] - a[[0, 2]]) * (b[[1, 3]] - b[[0, 2]]) + b[[0, 2]]
        ref = Reference(ink)
        if info.get("font") in ("ukai", "twkai"):
            return self.settle(ch, info, rec, gap, cap, ref)
        own, tried = set(), []
        # parts whose ink runs together in the font: their overlap is no fault
        joined = {tuple(sorted((i, j))) for (a, b), g in (info.get("goals") or {}).items()
                  if g < 4 and info.get("font") in ("ukai", "twkai") for i in a for j in b}
        rough = {k for k, p in enumerate(info["parts"]) if "rough" in p}
        for spacing in (True, True, True, False):
            res, _, moves = self.compose(ch, info, rec, spacing, gap, cap, own)
            bad = ref.defects(res["ink"], res["medians"], res["strokeComponents"], rough)
            if "goals" in info:                              # the font decides how close parts are, not the old layout
                bad = [b for b in bad if b[0] != "tight" and not (b[0] == "broken" and len(b[2]) > 1)]
                bad = [(b[0], 0.05 * b[1], b[2]) if b[0] == "collide" and tuple(sorted(b[2])) in joined else b for b in bad]
                bad = [b for b in bad if b[1] >= 0.5]
            tried.append((sum(b[1] for b in bad) + (1.9 if own & rough else 0), len(tried), res, moves, bad, set(own)))
            if not bad:
                break
            blame = {k for b in bad for k in b[2] if info["parts"][k]["from"] != ch} - own
            blame -= {k for k in rough if info["parts"][k]["rough"] == "raw"}
            if "goals" in info and sum(b[1] for b in bad) < 5:
                blame = set()                                # place.py chose these drawings by the font: small faults are better
            if sum(b[1] for b in bad if b[0] in ("collide", "broken")) < 1.9:
                blame -= rough            # these would show traced strokes: only for a real collision
            if not blame and spacing and len(tried) < 3 and own:
                continue
            own |= blame
        _, _, res, moves, bad, used = min(tried, key=lambda t: t[:2])
        res["fell_back"] = sorted(set(res["fell_back"]) | used)
        if "old" in info and sum(b[1] for b in bad) >= (6 if info["font"] != "similar" else 3):
            # the shared drawings do not fit the font's boxes: the earlier layout, pulled in to the font's gaps
            back = {k: v for k, v in info.items() if k != "old"}
            back.update(font="similar", parts=[{**p, "box": b} for p, b in zip(info["parts"], info["old"])])
            other = self.best(ch, back, rec, gap, cap)
            if sum(b[1] for b in other[3]) < (0.35 if info["font"] != "similar" else 0.5) * sum(b[1] for b in bad):
                return other
        plain, _, _ = self.compose(ch, info, rec, False, gap, cap, used | set(res["fell_back"]))
        return plain, res, moves, [(b[0], round(b[1], 1)) for b in bad]

    def settle(self, ch, info, rec, gap, cap, ref):
        """A character whose boxes were fitted to a font: open the gaps between its parts, but move
        them as little as possible. Tries more and less spacing, the parts' own strokes and the
        layout from before the fit, and takes the one that costs least."""
        joined = {tuple(sorted((i, j))) for (a, b), g in info["goals"].items() if g < 4 for i in a for j in b}
        span = lambda ink: np.array([[*i.min(0), *i.max(0)] for i in ink])  # noqa: E731
        at = None
        a, b = np.array(info["old"], float), np.array([p["box"] for p in info["parts"]], float)
        for i, j in ((0, 1), (2, 3)):                        # the earlier layout, in the space the font gives the character
            lo, hi, to, end = a[:, i].min(), a[:, j].max(), b[:, i].min(), b[:, j].max()
            a[:, [i, j]] = (a[:, [i, j]] - lo) / max(hi - lo, 1) * (end - to) + to
        old = {**{k: v for k, v in info.items() if k != "old"}, "font": "similar",
               "parts": [{**p, "box": x} for p, x in zip(info["parts"], a.tolist())]}
        tried, blame = [], set()

        def attempt(way, ease, own=frozenset(), wide=1):
            nonlocal at
            res, _, moves = self.compose(ch, way, rec, True, gap, wide * cap, own, ease)
            if at is None:
                at = span(res["ink"])                        # where the fit puts every stroke
            bad = [b for b in ref.defects(res["ink"], res["medians"], res["strokeComponents"], {k for k, p in enumerate(info["parts"]) if "rough" in p})
                   if b[0] != "tight" and not (b[0] == "broken" and len(b[2]) > 1)]
            bad = [(b[0], 0.05 * b[1], b[2]) if b[0] == "collide" and tuple(sorted(b[2])) in joined else b for b in bad]
            bad = [b for b in bad if b[1] >= 0.5]
            cost = np.abs(span(res["ink"]) - at).mean() + 2.2 * sum(min(b[1], 12) for b in bad) + 6 * any(b[0] == "collide" and b[1] >= 1 for b in bad) + (6 if own else 0) + (9 if way is old else 0)
            for _, _, _, goal, g in moves:
                if goal >= 4:
                    cost += 0.7 * max(min(goal, 14) - g, 0) + (0.4 * max(g - goal - 6, 0) if goal < 90 else 0)
            tried.append((cost, len(tried), res, moves, bad, set(own)))
            return bad

        bad = attempt(info, 0)
        if tried[0][0] > 1:
            for ease in (0.2, 0.4, 0.6, 1.0):
                attempt(info, ease)
            if any(b[0] == "collide" for b in min(tried, key=lambda t: t[:2])[4]):
                for more in (2, 3):                          # still touching: let the parts give way further (㐡)
                    attempt(info, 0.4, wide=more)
            bad = min(tried, key=lambda t: t[:2])[4]
            blame = {k for b in bad for k in b[2] if info["parts"][k]["from"] != ch and "rough" not in info["parts"][k]}
            if sum(b[1] for b in bad) >= 3:
                if blame:
                    attempt(info, 0.4, frozenset(blame))
                attempt(old, 0.6)
        _, _, res, moves, bad, used = min(tried, key=lambda t: t[:2])
        res["fell_back"] = sorted(set(res["fell_back"]) | used)
        plain, _, _ = self.compose(ch, info, rec, False, gap, cap, used)
        return plain, res, moves, [(b[0], round(float(b[1]), 1)) for b in bad]

    def give(self, op, groups, a, b, short, extent, scale, cap, gen_ink):
        """Move groups a and b apart by `short` units of clearance in total, by shrinking each a
        little away from the other. False when both are at the cap."""
        moved = False

        def shrink(ks, ax, anchor, size, amount, limit):
            nonlocal moved
            key = (tuple(ks), ax)
            used = self.limits.get(key, 0.0)
            if amount > 0:
                amount = min(amount, max(limit * size - used, 0.0))
            else:                                            # too far apart: grow towards the other
                amount = -min(-amount, max(limit * size + used, 0.0))
            if abs(amount) < 1 or size <= 0:
                return
            scale(ks, ax, anchor, (size - amount) / size)
            self.limits[key] = used + amount
            moved = True

        if op in ENCLOSE:                      # the inner part shrinks away from its frame
            inner = groups[b]
            x0, x1, y0, y1 = extent(inner)
            w, h = x1 - x0, y1 - y0
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            ax = {"⿸": (x1, y0), "⿹": (x0, y0), "⿺": (x1, y1), "⿵": (cx, y0), "⿶": (cx, y1),
                  "⿷": (x1, cy), "⿴": (cx, cy)}[op]
            pa, pb = gen_ink(groups[a]), gen_ink(inner)
            d, _ = cKDTree(pa).query(pb)
            if short > 0 and d.min() < 14:                   # back away from where it touches (㐡: the hook of 九 on the right)
                at = pb[d < d.min() + 4].mean(0)
                off = (at - (cx, cy)) / (w / 2, h / 2)
                big = np.abs(off) > np.abs(off).max() - 0.1  # straight back, not into a corner as well
                ax = (x0 if off[0] > 0 else x1) if big[0] else None, (y0 if off[1] > 0 else y1) if big[1] else None
                if ax[0] is not None:
                    shrink(inner, "x", ax[0], w, short, 0.6 * cap)
                if ax[1] is not None:
                    shrink(inner, "y", ax[1], h, short, 0.6 * cap)
                return moved
            shrink(inner, "x", ax[0], w, short * (2 if ax[0] == cx else 1), 0.6 * cap)
            shrink(inner, "y", ax[1], h, short * (2 if ax[1] == cy else 1), 0.6 * cap)
            return moved

        # side by side or stacked: each part gives way on the side that faces the other. Where one
        # part sits mostly inside the other's box (灰: 火 under the arm of 厂) only that part moves.
        ea, eb = extent(groups[a]), extent(groups[b])
        area = lambda e: max(e[1] - e[0], 1) * max(e[3] - e[2], 1)  # noqa: E731
        ix = max(0.0, min(ea[1], eb[1]) - max(ea[0], eb[0]))
        iy = max(0.0, min(ea[3], eb[3]) - max(ea[2], eb[2]))
        inside_b, inside_a = ix * iy / area(eb), ix * iy / area(ea)
        ca, cb = gen_ink(groups[a]).mean(axis=0), gen_ink(groups[b]).mean(axis=0)
        d = cb - ca
        if op in SIDE:
            d[1] *= 0.3                        # mostly across
        elif op in STACK:
            d[0] *= 0.3                        # mostly up and down
        wts = np.abs(d) / max(np.abs(d).sum(), 1e-6)
        wts[wts < 0.25] = 0
        wts /= max(wts.sum(), 1e-6)
        movers = [(groups[b], eb, 1)] if inside_b > 0.5 else [(groups[a], ea, -1)] if inside_a > 0.5 \
            else [(groups[a], ea, -1), (groups[b], eb, 1)]
        share = short / len(movers)
        limit = 0.6 * cap if len(movers) == 1 else cap
        for ks, e, sign in movers:
            x0, x1, y0, y1 = e
            if wts[0]:      # anchor on the far side: the side facing the other part moves in
                shrink(ks, "x", x1 if sign * d[0] > 0 else x0, x1 - x0, share * wts[0] * 1.4, limit)
            if wts[1]:
                shrink(ks, "y", y1 if sign * d[1] > 0 else y0, y1 - y0, share * wts[1] * 1.4, limit)
        return moved


# ---- compact outline text for the explorer ---------------------------------------------------

ALPHA = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz-_"


def pack_num(v):
    z = (v << 1) ^ (v >> 31) if v >= 0 else ((-v) << 1) - 1
    out = ""
    while True:
        if z < 32:
            return out + ALPHA[z]
        out += ALPHA[32 + (z & 31)]
        z >>= 5


def pack_path(cmds):
    """'MQQL..' + ' ' + numbers as deltas: one string per stroke."""
    letters, nums, prev = "", "", [0, 0]
    for cmd, c in cmds:
        letters += cmd
        for i, v in enumerate(c):
            v = int(round(v))
            nums += pack_num(v - prev[i % 2])
            prev[i % 2] = v
    return letters + " " + nums


_G = {}


def compose_one(ch):
    """Worker: plain and spaced compositions of one character."""
    info, rec, cmp_ = _G["chars"][ch], _G["records"][ch], _G["composer"]
    plain, spaced, moves, left = cmp_.best(ch, info, rec, _G["gap"], _G["cap"])

    def others(k, box):
        """The most used hand drawings of part k, drawn into the box."""
        p, out = info["parts"][k], []
        pool = _G["pool"].get((p["label"], len(p["idx"])), {})
        for c, idx in sorted(pool, key=lambda key: (-pool[key][0], key))[:40]:
            if c in cmp_.records and (c, list(idx)) != (p["from"], list(p["sidx"])):
                d = cmp_.draw_part({**p, "from": c, "sidx": list(idx), "kind": "variant"}, np.array(box, float), len(rec["strokes"]))
                out.append(([path.text(xy) for _, path, xy, _, _ in d], [np.rint(m).astype(int).tolist() for _, _, _, m, _ in d]))
        return out

    if info["set"] != "base" and ch not in _G["approved"]:    # hand-drawn and approved ones stay as they are
        font = next((f for f in _G["fonts"] if ch in f.has and f.loops(ch)), None)
        # in no open font: the source's own tracing says what belongs apart
        ink = glyph(font.loops(ch)) if font else raster([pen.path(st).ink for st in rec["strokes"]])
        if ch in BY_HAND:
            spaced = {**spaced, **dict(zip(("strokes", "medians"), by_hand(spaced["strokes"], spaced["medians"], spaced["strokeComponents"], BY_HAND[ch], cmp_.records)))}
        if apart := untangle(spaced["strokes"], spaced["medians"], spaced["strokeComponents"], ink, others):
            spaced = {**spaced, "strokes": apart[0], "medians": apart[1]}
    g0 = geometry_error(rec, plain) if info["source"] != "none" else 0.0
    g1 = geometry_error(rec, spaced) if info["source"] != "none" else 0.0
    plain.pop("ink"), spaced.pop("ink")
    return ch, plain, spaced, moves, g0, g1, left


# ---- main -----------------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--gap", type=float, default=0.3, help="least clearance between parts that do not touch, as a share of the typical stroke width")
    ap.add_argument("--cap", type=float, default=0.10, help="largest share of its size a part gives up on one side")
    ap.add_argument("--only", default="", help="compose only these characters (quick look)")
    ap.add_argument("--redo", help="write the whole set, composing only these characters again; the rest come from the last full run")
    ap.add_argument("--explorer", type=Path, default=OUT / "explorer")
    ap.add_argument("--mandarin", type=Path, default=ROOT.parents[1] / "shenzhen-dictionary/pipeline/out/mandarin.db")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--approved", type=Path, default=ROOT.parents[1] / "shenzhen-dictionary/work/stroke-marks/approved.json")
    args = ap.parse_args()

    state = pickle.loads((OUT / "state.pkl").read_bytes())
    if "curves" not in state:
        sys.exit("run library.py first")
    records = {**state["extra"], **state["base"]}
    composer = Composer(records, state["curves"].density, state["curves"].target)
    chars = state["chars"]
    if (OUT / "placed.pkl").exists():                        # place.py: boxes and clearances of an open Kai font
        for c, r in pickle.loads((OUT / "placed.pkl").read_bytes())["placed"].items():
            chars[c] = {**chars[c], "goals": r["goals"], "font": r["font"], "old": [p["box"] for p in chars[c]["parts"]],
                        "parts": [{**p, "box": b, **({"from": w[0], "sidx": list(w[1]), "kind": "variant", "swapped": True} if w else {})}
                                  for p, b, w in ((p, b, r.get("swap", {}).get(k))
                                                  for k, (p, b) in enumerate(zip(chars[c]["parts"], r["boxes"])))]}
    todo = [c for c in args.only] if args.only else sorted(chars, key=ord)
    freq = {}
    if args.mandarin.exists():
        con = sqlite3.connect(args.mandarin)
        try:
            freq = {c: i for i, (c,) in enumerate(con.execute("select ch from hsk_char order by level, rowid"))}
        except sqlite3.Error:
            pass

    last = pickle.loads((OUT / "composed.pkl").read_bytes()) if args.redo is not None else {}
    fresh = [c for c in todo if c not in last or c in args.redo] if last else todo
    results = {}

    rows, out, stats, moves_of = {}, {}, collections.Counter(), {}
    gaps = collections.defaultdict(list)
    import place
    place.start()
    _G.update(composer=composer, chars=chars, records=records, gap=args.gap, cap=args.cap, fonts=[f for fs in place._G["fonts"].values() for f in fs], pool=place._G["pool"],
              approved=set(json.loads(args.approved.read_text())) if args.approved.exists() else set())
    ctx = multiprocessing.get_context("fork")
    with ctx.Pool(args.jobs) as pool:
        made_now = pool.imap(compose_one, fresh, chunksize=16)
        for x, c in enumerate(todo):
            results[c] = next(made_now) if c not in last or c in args.redo else last[c]
            ch, plain, spaced, moves, g0, g1, left = results[c]
            info, rec = chars[ch], records[ch]
            changed = [i for i, (a, b) in enumerate(zip(plain["strokes"], spaced["strokes"])) if a != b]
            stats["spaced chars"] += bool(changed)
            stats["fallback chars"] += bool(spaced["fell_back"])
            for op, a, b, go, gs in moves:
                gaps[op].append((go, gs))
            rows[ch] = {"set": info["set"], "source": info["source"], "hsk": state["hsk"].get(ch, 0),
                        "geometry": round(g1, 1), "geometry_plain": round(g0, 1), "spaced": len(changed), "defects": left}
            out[ch] = (info, rec, plain, spaced, changed)
            moves_of[ch] = [[op, a, b, round(go, 1), round(gs, 1)] for op, a, b, go, gs in moves]
            if x % 2000 == 0:
                print(x, ch, file=sys.stderr, flush=True)

    if args.only:
        sheet = {}
        for ch in todo:
            info, rec, plain, spaced, changed = out[ch]
            sheet[ch] = {**rows[ch], "original": rec["strokes"], "plain": plain["strokes"], "after": spaced["strokes"],
                         "comp": spaced["strokeComponents"], "moves": moves_of[ch], "layout": str(info["layout"])[:300]}
        (OUT / "spacing-sheet.json").write_text(json.dumps(sheet, ensure_ascii=False))
        print(json.dumps(rows, ensure_ascii=False, indent=0))
        return

    (OUT / "composed.pkl.new").write_bytes(pickle.dumps(results, protocol=5))
    (OUT / "composed.pkl.new").rename(OUT / "composed.pkl")

    # ---- report -------------------------------------------------------------------------------
    report = {"chars": len(rows), "spaced_chars": stats["spaced chars"], "fallback_chars": stats["fallback chars"],
              "gap": args.gap, "cap": args.cap,
              "by_set": {}, "spacing": {}}
    for s in sorted({r["set"] for r in rows.values()}):
        v = np.array([r["geometry"] for r in rows.values() if r["set"] == s and r["source"] != "none"])
        p = np.array([r["geometry_plain"] for r in rows.values() if r["set"] == s and r["source"] != "none"])
        report["by_set"][s] = {"n": int(sum(r["set"] == s for r in rows.values())), "median": float(np.median(v)),
                               "median_before_spacing": float(np.median(p)), "p90": float(np.percentile(v, 90)),
                               "max": float(v.max()),
                               "sources": dict(collections.Counter(r["source"] for r in rows.values() if r["set"] == s))}
    for op, v in gaps.items():
        v = np.array(v)
        report["spacing"][op] = {"nodes": len(v), "orig_median": float(np.median(v[:, 0])),
                                 "spaced_median": float(np.median(v[:, 1]))}
    left = collections.Counter(d for r in rows.values() for d in {d for d, _ in r["defects"]})
    report["defects"] = {"characters": sum(bool(r["defects"]) for r in rows.values()), **left}
    (OUT / "defects.json").write_text(json.dumps({c: r["defects"] for c, r in rows.items() if r["defects"]},
                                                 ensure_ascii=False))
    (OUT / "compose-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1))
    print(json.dumps(report, ensure_ascii=False, indent=1))

    # ---- explorer data ------------------------------------------------------------------------
    table = structure.read_table()
    owned = structure.Owner({**state, "chars": chars}, table)
    owned = {c: owned.of(c) for c in rows}
    (OUT / "owned.pkl").write_bytes(pickle.dumps(owned))
    made = {}

    def smallest(c):
        """[(label, strokes)] of a character's own smallest parts, as the finished rows have them."""
        if c not in made:
            m = display[c]
            kids = {frozenset(S): l for l, S in owned[c][1]} if c in owned else {}      # one name for one piece
            found = [(l, [i for i, o in enumerate(m["strokeComponents"]) if o == k]) for k, l in enumerate(m["components"])]
            drawn = {frozenset(p["idx"]): p["label"] for p in chars[c]["parts"]} if c in chars else {}
            made[c] = [(kids.get(frozenset(S)) or (drawn.get(frozenset(S), l) if l in kids.values() else l), S) for l, S in found]
        return made[c]

    order = sorted(rows, key=lambda c: (rows[c]["hsk"] or 99, freq.get(c, 1 << 30), rows[c]["set"] != "base", ord(c)))
    order += sorted(state.get("copies") or {}, key=ord)      # compatibility code points: another character's drawing
    done = {}
    display = mappings(state)
    exp = args.explorer
    (exp / "d").mkdir(parents=True, exist_ok=True)
    # drawings the reviewer approved (marker.py) stay exactly as they were seen
    kept, passed = {}, json.loads(args.approved.read_text()) if args.approved.exists() else {}
    for old in (exp / "d").glob("*.json") if passed else ():
        for r in json.loads(old.read_text()):
            if r["c"] in passed and passed[r["c"]]["drawing"] == hashlib.sha1("|".join(r["g"]).encode()).hexdigest()[:12]:
                kept[r["c"]] = r
    print(f"approved drawings kept: {len(kept)} of {len(passed)}")
    fresh = exp.with_name(exp.name + ".new")                # written aside, then swapped in: never half a set
    shutil.rmtree(fresh, ignore_errors=True)
    (fresh / "d").mkdir(parents=True)
    db = sqlite3.connect(DECOMPOSITION)
    index_radical = dict(db.execute("select ch, radical from decomp"))
    written = collections.defaultdict(set)
    for form, r in db.execute("select form, radical from radical_form"):
        written[r].add(form)

    def finish(row, ch):
        """Colours, parts and the radical's strokes."""
        colour(row, display[ch])
        structure.regroup(row, owned[ch][:2], table, records, smallest)
        r = index_radical.get(ch)
        row["r"] = structure.radical(row, records[ch].get("radStrokes"), {r} | written[r])

    per = 120
    index = []
    for si in range(0, len(order), per):
        shard = []
        for ch in order[si: si + per]:
            if ch not in rows:
                same = state["copies"][ch]
                shard.append({**done[same][0], "c": ch})
                index.append([ch, *done[same][1][1:-1], si // per])
                continue
            if ch in kept:
                row = kept[ch]
                row.update(p=row.pop("d", row["p"]), P=row.pop("D", row["P"]))
                finish(row, ch)
                shard.append(row)
                r = rows[ch]
                index.append([ch, r["set"][0], r["source"][0], r["hsk"], r["geometry"], r["spaced"], si // per])
                done[ch] = shard[-1], index[-1]
                continue
            info, rec, plain, spaced, changed = out[ch]
            n = len(rec["strokes"])
            part_of = [0] * n
            for k, p in enumerate(info["parts"]):
                for s in p["idx"]:
                    part_of[s] = k
            shard.append({
                "c": ch,
                "o": [pack_path(codec.parse_path(s)) for s in rec["strokes"]],
                "g": [pack_path(codec.parse_path(s)) for s in spaced["strokes"]],
                "b": {str(i): pack_path(codec.parse_path(plain["strokes"][i])) for i in changed},
                "p": part_of,
                "P": [{"l": p["label"], "k": p["kind"], "f": p["from"], "e": round(p["err"], 1)} for p in spaced["parts"]],
            })
            finish(shard[-1], ch)
            r = rows[ch]
            index.append([ch, r["set"][0], r["source"][0], r["hsk"], r["geometry"], r["spaced"], si // per])
            done[ch] = shard[-1], index[-1]
        (fresh / "d" / f"{si // per}.json").write_text(json.dumps(shard, ensure_ascii=False, separators=(",", ":")))
    (fresh / "index.json").write_text(json.dumps({"report": report, "chars": index}, ensure_ascii=False,
                                               separators=(",", ":")))
    before = exp.with_name(exp.name + ".old")
    shutil.rmtree(before, ignore_errors=True)
    exp.rename(before)
    fresh.rename(exp)
    shutil.rmtree(before)
    total = sum(f.stat().st_size for f in (exp / "d").glob("*.json"))
    print(f"explorer: {len(index)} characters, {len(order) // per + 1} shards, {total / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
