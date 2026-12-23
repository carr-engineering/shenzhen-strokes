"""Static rANS: numbers are split into a modelled token and plain low bits; tables are learned once and stored.

The state stays under 2^31, so Kotlin and JavaScript decode it with ordinary signed 32-bit integers.
"""
from __future__ import annotations

import collections
import math

BITS = 12
LOW = 1 << 23


def wide(a):
    """Bucket of a >= 0: widths 2 2 4 4 8 8 16 16 ... -> (bucket, extra bits, value of them)."""
    b, w = 0, 1
    while a >= 1 << w:
        a -= 1 << w
        b += 1
        w = 1 + b // 2
    return b, w, a


def signed(v):
    if -8 < v < 8:
        return (2 * v if v >= 0 else -2 * v - 1), 0, 0
    b, w, x = wide(abs(v) - 8)
    return 15 + 2 * b + (v < 0), w, x


def count(v):
    if v < 12:
        return v, 0, 0
    b, w, x = wide(v - 12)
    return 12 + b, w, x


class Notes:
    """What to write, recorded first: the tables come from all notes together."""

    def __init__(self):
        self.items = []

    def sym(self, ctx, s):
        self.items.append((ctx, int(s), 0, 0))

    def num(self, ctx, v):
        self.items.append((ctx, *signed(int(v))))

    def cnt(self, ctx, v):
        assert v >= 0
        self.items.append((ctx, *count(int(v))))

    def raw(self, bits, v):
        self.items.append((None, 0, bits, int(v)))


def tables(notes, contexts):
    """{context: frequencies summing to 4096}, every token that occurs getting at least 1."""
    seen = {c: collections.Counter() for c in contexts}
    for n in notes:
        for ctx, s, _, _ in n.items:
            if ctx is not None:
                seen[ctx][s] += 1
    out = {}
    for ctx, c in seen.items():
        if not c:
            out[ctx] = [1 << BITS]
            continue
        total, f = sum(c.values()), [0] * (max(c) + 1)
        for s, n in c.items():
            f[s] = max(1, round(n * (1 << BITS) / total))
        while (gap := (1 << BITS) - sum(f)):
            # give or take where it costs the least
            s = max((s for s in c if f[s] > 1 or gap > 0),
                    key=lambda s: c[s] * math.log2((f[s] + (gap > 0) - (gap < 0)) / f[s]))
            f[s] += 1 if gap > 0 else -1
        out[ctx] = f
    return out


def encode(items, freq):
    """Bytes of one stream. Written backwards, so the decoder reads forwards; it must end at LOW."""
    start = {}
    x, out = LOW, bytearray()

    def put(at, f, bits):
        nonlocal x
        top = ((LOW >> bits) << 8) * f
        while x >= top:
            out.append(x & 255)
            x >>= 8
        x = ((x // f) << bits) + x % f + at
    for ctx, s, w, v in reversed(items):
        if w > 12:
            put(v >> 12, 1, w - 12)
            put(v & 4095, 1, 12)
        elif w:
            put(v, 1, w)
        if ctx is not None:
            if ctx not in start:
                a, t = [], 0
                for f in freq[ctx]:
                    a.append(t)
                    t += f
                start[ctx] = a
            put(start[ctx][s], freq[ctx][s], BITS)
    return x.to_bytes(4, "big") + bytes(reversed(out))


class Reader:
    def __init__(self, data, at, look):
        self.d, self.at, self.look = data, at + 4, look
        self.x = int.from_bytes(data[at: at + 4], "big")

    def _fill(self):
        while self.x < LOW:
            self.x = (self.x << 8) | self.d[self.at]
            self.at += 1

    def raw(self, w):
        if w > 12:
            lo = self.raw(12)
            return (self.raw(w - 12) << 12) | lo
        v = self.x & ((1 << w) - 1)
        self.x >>= w
        self._fill()
        return v

    def sym(self, ctx):
        cum = self.look[ctx]
        v = self.x & ((1 << BITS) - 1)
        s = 0
        while cum[s + 1] <= v:
            s += 1
        self.x = (cum[s + 1] - cum[s]) * (self.x >> BITS) + v - cum[s]
        self._fill()
        return s

    def _wide(self, b):
        w, base = 1, 0
        for k in range(b):
            base += 1 << w
            w = 1 + (k + 1) // 2
        return base + self.raw(w)

    def num(self, ctx):
        t = self.sym(ctx)
        if t < 15:
            return -(t + 1) // 2 if t & 1 else t // 2
        v = 8 + self._wide((t - 15) // 2)
        return -v if (t - 15) & 1 else v

    def cnt(self, ctx):
        t = self.sym(ctx)
        return t if t < 12 else 12 + self._wide(t - 12)


def look(freq):
    out = {}
    for ctx, f in freq.items():
        c = [0]
        for v in f:
            c.append(c[-1] + v)
        out[ctx] = c
    return out


if __name__ == "__main__":
    import random
    r = random.Random(1)
    n = Notes()
    want = []
    for _ in range(20000):
        k = r.randrange(4)
        v = int(r.gauss(0, 10 ** r.uniform(0, 3.3)))
        {0: lambda: n.num("a", v), 1: lambda: n.cnt("b", abs(v)), 2: lambda: n.sym("c", abs(v) % 7), 3: lambda: n.raw(17, abs(v))}[k]()
        want.append((k, v if k == 0 else abs(v) % 7 if k == 2 else abs(v)))
    f = tables([n], "abc")
    data = encode(n.items, f)
    d = Reader(data, 0, look(f))
    for k, v in want:
        got = {0: lambda: d.num("a"), 1: lambda: d.cnt("b"), 2: lambda: d.sym("c"), 3: lambda: d.raw(17)}[k]()
        assert got == v, (k, v, got)
    assert d.x == LOW and d.at == len(data)
    print("coder ok", len(data))
