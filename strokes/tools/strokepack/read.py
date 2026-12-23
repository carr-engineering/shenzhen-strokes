"""Reference decoder of a stroke pack: one character at a time, touching only the blocks it needs.

The Kotlin decoder (codec: StrokePack.kt) follows this file step by step.
"""
from __future__ import annotations

import bisect
import sys
import zlib
from functools import lru_cache
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import shape  # noqa: E402
from coder import LOW, Reader  # noqa: E402

SIDE, MED, NS, POINTS = 32, 8, 64, 72
RING = [*range(SIDE), *range(NS - 2, SIDE, -1)]
CENTRE, EXTENT, WEIGHT, PLACE, BUMP = 2.0, 3.0, 0.08, 2.0, 2.0
OPS = " ⿰⿱⿲⿳⿴⿵⿶⿷⿸⿹⿺⿻⿼⿽"
UNIT = np.r_[0.25, np.full(14, 1 / 512)]
CONTEXTS = ([f"c{i}" for i in range(8)] + [f"q{i}" for i in range(30)] + ["p0", "p1", "f0", "f1", "m", "b", "e", "more", "fine"]
            + ["basis", "mean", "shift", "class", "guess", "size", "bytes", "label", "start", "glyph"]
            + ["gap", "parts", "op", "ref", "rank", "x", "w", "y", "h"] + [f"t{i}" for i in range(5)]
            + ["solo", "mixed", "owner", "radical", "kids", "kid", "kidop", "named"])


class Pack:
    def __init__(self, data):
        assert data[:4] == b"HZP1" and zlib.crc32(data[:-4]) == int.from_bytes(data[-4:], "big")
        self.d, at = data, 4

        def uv():
            nonlocal at
            v = sh = 0
            while True:
                b = data[at]
                at += 1
                v |= (b & 127) << sh
                sh += 7
                if b < 128:
                    return v
        self.n, shared, clusters, fine, self.group, self.per, names, tab, head, text = (uv() for _ in range(10))
        end = at + clusters + 1 + tab
        self.grp = data[at: at + clusters + 1]
        at += clusters + 1
        self.look = {}
        for c in CONTEXTS:
            cum = [0]
            for _ in range(uv()):
                cum.append(cum[-1] + uv())
            assert cum[-1] == 4096
            self.look[c] = cum
        assert at == end
        r = Reader(data, at, self.look)
        self.size, self.tag = [], []
        for _ in range(shared):
            self.size.append(r.cnt("size") + 1)
            self.tag.append(r.cnt("label"))
        self.start, last = [], 0
        for _ in range(-(-self.n // self.group)):
            last += r.cnt("start")
            self.start.append(last)
        long = iter(data[at + head: at + head + text].decode().split("\n"))
        self.names, last = [], 0
        for _ in range(names):
            last += r.num("glyph")
            self.names.append(chr(last) if last else next(long))
        self.layout = {}                                      # groups.py
        for line in long:
            k = next(i for i, x in enumerate(line) if x != "." and x not in OPS)
            self.layout.update(dict.fromkeys(line[k:], line[:k]))
        rows = [[r.cnt("bytes") for _ in range(k)] for k in (len(self.start), -(-shared // self.per), clusters + fine)]
        assert r.x == LOW and r.at == at + head
        at += head + text
        self.off = []
        for row in (rows[2], rows[1], rows[0]):
            o = [at]
            for v in row:
                o.append(o[-1] + v)
            self.off.append(o)
            at = o[-1]
        assert at == len(data) - 4

    @lru_cache(maxsize=None)
    def cluster(self, j):
        r = Reader(self.d, self.off[0][j], self.look)
        n = r.cnt("shift")
        mean = np.cumsum([[r.num("mean"), r.num("mean")] for _ in range(POINTS)], 0) / 2
        guess = np.array([[r.num("guess") for _ in range(15)] for _ in range(2)]) * UNIT if j < len(self.grp) - 1 else None
        dirs, cls = [], []
        for _ in range(n):
            s = r.cnt("shift")
            cls.append(f"q{r.cnt('class')}")
            dirs.append(np.cumsum([[r.num("basis"), r.num("basis")] for _ in range(POINTS)], 0) * 2.0 ** -s)
        assert r.x == LOW
        return mean, guess, dirs, cls

    def part(self, r, n, build=True):
        out, prev, was = [], None, len(self.grp) - 1
        for i in range(n):
            j = r.sym(f"c{self.grp[was]}")
            was = j
            mean, guess, dirs, cls = self.cluster(j)
            v = mean.copy()
            for d, c in zip(dirs, cls):
                q = r.num(c)
                if q:
                    v += q * d
            for _ in range(r.sym("more")):
                add, _, dirs, cls = self.cluster(len(self.grp) - 1 + r.sym("fine"))
                v += add
                for d, c in zip(dirs, cls):
                    q = r.num(c)
                    if q:
                        v += q * d
            k = "p" if i else "f"
            z = np.array([r.num(k + "0"), r.num(k + "1")])
            if prev is None:
                at = np.array([512.0, 388.0])
            else:
                a, b, c, e = prev[:NS].min(0), prev[:NS].max(0), v[:NS].min(0), v[:NS].max(0)
                at = guess @ np.r_[1.0, (a + b) / 2, b - a, prev[0], prev[SIDE - 1], e - c, v[0], v[SIDE - 1]]
            v = v + at + z * PLACE
            prev = v.copy()
            moves = r.cnt("m")
            if moves == 3:                       # stored point by point
                v += np.cumsum([[r.num("e"), r.num("e")] for _ in range(POINTS)], 0) * BUMP
                moves = 0
            for _ in range(moves):
                p = r.raw(6)
                move = np.array([r.num("b"), r.num("b")]) * BUMP
                for o, w in ((-2, 0.2), (-1, 0.7), (0, 1.0), (1, 0.7), (2, 0.2)):
                    v[RING[(p + o) % len(RING)]] += w * move
            v[RING] = shape.calm(v[RING])
            v[SIDE], v[NS - 1] = v[0], v[SIDE - 1]
            out.append(v)
        return out

    @lru_cache(maxsize=64)
    def shared(self, ref):
        r = Reader(self.d, self.off[1][ref // self.per], self.look)
        for k in range(ref - ref % self.per, ref):
            self.part(r, self.size[k])
        return self.part(r, self.size[ref])

    def read(self, ch):
        g = bisect.bisect_right(self.start, ord(ch)) - 1
        if g < 0:
            return None
        r = Reader(self.d, self.off[2][g], self.look)
        cp, prev, before, hit = self.start[g], [], 0, None
        solos = []
        for i in range(min(self.group, self.n - g * self.group)):
            if i:
                cp += r.cnt("gap") + 1
            rec, prev = self.recipe(r, prev, solos)
            if cp == ord(ch):
                hit = rec
        if hit is None:
            return None
        want = [p for p in hit["parts"] if p["solo"] is not None]
        for k in range(1 + max((p["solo"] for p in want), default=-1)):
            v = self.part(r, solos[k])
            for p in want:
                if p["solo"] == k:
                    p["strokes"] = v
        for p in hit["parts"]:
            if p["solo"] is None:
                p["strokes"] = self.place(self.shared(p["ref"]), p["box"], p["weights"])
        its = [iter(p["strokes"]) for p in hit["parts"]]
        hit["strokes"] = [next(its[k]) for k in hit["owner"]]
        return hit

    def parts(self, ch):
        """The character as a tree down to its smallest parts: (label, layout, its strokes, parts).
        No strokes are given below a part that is drawn with more or fewer strokes here than on its own."""
        root = self.read(ch)
        return root and self.divide(ch, list(range(len(root["owner"]))), root)

    def divide(self, label, strokes, rec):
        if not rec or len(rec["children"]) < 2:
            return label, None, strokes, []
        fits, kids = len(strokes) == len(rec["child"]), []
        for q, (_, name) in enumerate(rec["children"]):
            mine = [s for s, k in zip(strokes, rec["child"]) if k == q] if fits else []
            kids.append(self.divide(name, mine, self.read(name) if len(name) == 1 else None))
        layout, rest = iter(self.layout.get(label) or rec["op"] + "." * len(kids)), iter(kids)

        def build(op):
            if op == ".":
                return next(rest)
            inside = [build(next(layout)) for _ in range(3 if op in "⿲⿳" else 2)] if label in self.layout else list(rest)
            return op + "".join(p[0] for p in inside), op, sorted(s for p in inside for s in p[2]), inside
        _, op, _, inside = build(next(layout))
        return label, op, strokes, inside

    def characters(self):
        out = []
        for g, cp in enumerate(self.start):
            r, prev = Reader(self.d, self.off[2][g], self.look), []
            for i in range(min(self.group, self.n - g * self.group)):
                if i:
                    cp += r.cnt("gap") + 1
                _, prev = self.recipe(r, prev, [])
                out.append(chr(cp))
        return out

    def recipe(self, r, prev, solos):
        n = r.cnt("parts") + 1
        op, parts, refs = OPS[r.sym("op")], [], []
        for k in range(n):
            t = r.sym("ref")
            if t == 0:
                size = r.cnt("solo") + 1
                parts.append({"solo": len(solos), "n": size, "label": r.cnt("label")})
                solos.append(size)
                refs.append(-1)
                continue
            ref = prev[k] if t in (1, 3) else r.cnt("rank")
            label = r.cnt("label") if t > 2 else self.tag[ref]
            refs.append(ref)
            box = [r.num(c) for c in ("x", "w", "y", "h")]
            w, last = [], 0
            for _ in range(self.size[ref]):
                last = r.num(f"t{min(max(last, -2), 2) + 2}")
                w.append(last)
            parts.append({"solo": None, "ref": ref, "n": self.size[ref], "label": label, "box": box, "weights": w})
        total = sum(p["n"] for p in parts)
        owner = [r.sym("owner") for _ in range(total)] if r.sym("mixed") else [k for k, p in enumerate(parts) for _ in range(p["n"])]
        rad = r.cnt("radical")
        radical = [bool(r.raw(1)) for _ in range(total)] if rad == 1 else [k == rad - 2 for k in owner]
        kids = r.cnt("kids")
        plain, count = not kids & 1, kids // 2 + 1
        if count == 1:
            of = [0] * (n if plain else total)
        else:
            of = [r.sym("kid") for _ in range(n if plain else total)]
        child = [of[k] for k in owner] if plain else of
        labels = []
        for q in range(count):
            o = OPS[r.sym("kidop")]
            if r.sym("named"):
                labels.append((o, next(p["label"] for k, p in enumerate(parts) if of[k] == q) if plain else
                               parts[owner[child.index(q)]]["label"]))
            else:
                labels.append((o, r.cnt("label")))
        return {"op": op, "parts": parts, "owner": owner, "radical": radical, "child": child,
                "children": [(o, self.names[l]) for o, l in labels]}, refs

    def place(self, strokes, box, weights):
        a = np.min([v[:NS].min(0) for v in strokes], 0)
        b = np.max([v[:NS].max(0) for v in strokes], 0)
        ext, mid = np.maximum(b - a, 1), (a + b) / 2
        s = 1 + np.array([box[1], box[3]]) * EXTENT / ext
        t = mid + np.array([box[0], box[2]]) * CENTRE - mid * s
        out = []
        for v, w in zip(strokes, weights):
            v = v * s
            if w:
                m = v[NS:]
                d = np.diff(m, axis=0)
                p = v[:NS]
                u = np.clip(((p[:, None] - m[:-1]) * d).sum(-1) / np.maximum((d * d).sum(-1), 1e-6), 0, 1)
                near = m[:-1] + u[..., None] * d
                k = ((near - p[:, None]) ** 2).sum(-1).argmin(1)
                near = near[np.arange(NS), k]
                v = np.vstack([near + (p - near) * np.exp(w * WEIGHT), m])
            out.append(v + t)
        return out


def outline(v):
    return v[RING]
