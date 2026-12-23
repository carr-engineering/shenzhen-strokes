"""Replace strokes traced from a skeleton with the closest hand-drawn stroke of the corpus.

The donor is scaled into the traced stroke's place, then bent a little so that both ends land where
the trace ends (joins stay joined), and brought to the usual weight. Needs numpy and scipy.
"""
import numpy as np
from scipy.spatial import cKDTree

from fit_experiment import resample
from generate import densify, length, reweight, svg, width
import generate_stroke_data as codec

S = 16


def feature(p):
    l = np.linalg.norm(np.diff(p, axis=-2), axis=-1).sum(-1)
    c = (p - p.mean(-2, keepdims=True)) / (l[..., None, None] + 1)
    return np.concatenate([c.reshape(*c.shape[:-2], -1), 0.35 * np.log(l + 1)[..., None]], -1)


def ending(median):
    """1 or -1 when the stroke ends in a hook (a sharp turn on its last stretch), and which way; else 0."""
    p = resample(median, 40)
    d = p[2:] - p[:-2]
    a = np.degrees(np.unwrap(np.arctan2(d[:, 1], d[:, 0])))
    late = a[int(len(a) * 0.72):]
    turn = late[-1] - late[0]
    return 0 if abs(turn) < 50 else int(np.sign(turn))


def angles(p):
    d = np.diff(p, axis=-2)
    return np.unwrap(np.arctan2(d[..., 1], d[..., 0]), axis=-1)


class Brushes:
    def __init__(self, corpus, target):
        self.corpus, self.target = corpus, target
        self.keys = [(ch, i) for ch, r in corpus.items() for i in range(len(r["strokes"])) if len(r["medians"][i]) > 1]
        self.lines = np.stack([resample(corpus[c]["medians"][i], S) for c, i in self.keys])
        self.tree = cKDTree(feature(self.lines))

    def redraw(self, median, n):
        """-> (svg path, median, error) for a traced median in a character of n strokes."""
        want = resample(median, S)
        _, near = self.tree.query(feature(want), k=80)
        best = None
        end0, bend0 = ending(median), angles(want)
        for k in near:
            ch, i = self.keys[k]
            line = self.lines[k]
            lo, hi, a, b = line.min(0), line.max(0), want.min(0), want.max(0)
            # a flat or upright stroke has no meaningful scale on its short side: use the long side's
            s = (b - a + 1) / (hi - lo + 1)
            long = int(np.argmax(hi - lo))
            if min(hi - lo) < 0.3 * max(hi - lo):
                s = np.full(2, s[long])
            s = np.clip(s, 0.45, 2.2)
            fitted = (line - line.mean(0)) * s + want.mean(0)
            err = np.linalg.norm(fitted - want, axis=1).mean() + 25 * abs(np.log(s[0] / s[1])) \
                + 10 * abs(np.log(s[long])) + 0.25 * abs(len(self.corpus[ch]["strokes"]) - n) \
                + 12 * np.abs((angles(line) - bend0 + np.pi) % (2 * np.pi) - np.pi).mean()
            if ending(self.corpus[ch]["medians"][i]) != end0:
                err += 40                       # a hook where the trace has none, or the reverse
            if best is None or err < best[0]:
                best = (err, ch, i, s, line.mean(0), want.mean(0), fitted)
        err, ch, i, s, c0, c1, fitted = best
        rec = self.corpus[ch]
        d0, d1 = want[0] - fitted[0], want[-1] - fitted[-1]
        dense = densify(fitted)
        t_dense = np.linspace(0, 1, len(dense))

        def move(xy):
            xy = (np.asarray(xy, float).reshape(-1, 2) - c0) * s + c1
            t = t_dense[np.linalg.norm(xy[:, None] - dense[None], axis=-1).argmin(1)][:, None]
            return xy + (1 - t) ** 2 * d0 + t ** 2 * d1

        cmds = [(op, tuple(move(c).ravel()) if c else ()) for op, c in codec.parse_path(rec["strokes"][i])]
        med = move(rec["medians"][i])
        cmds = [(op, tuple(float(round(v)) for v in c)) for op, c in cmds]
        med = [[round(x), round(y)] for x, y in med]
        w = width(cmds, med)
        if w:
            from standard import stroke_class
            cmds = reweight(cmds, med, min(max(self.target(stroke_class(med), n) / w, 0.6), 1.6))
        return svg(cmds), med, float(err)


def repair(records, traced, corpus, target, limit=70):
    """-> {character: record} with the traced strokes redrawn. A trace no real stroke resembles stays."""
    b = Brushes(corpus, target)
    out, errs = {}, []
    for ch, idx in traced.items():
        r = records[ch]
        st, md = list(r["strokes"]), list(r["medians"])
        for i in idx:
            path, med, e = b.redraw(md[i], len(st))
            errs.append((e, ch, i))
            if e < limit:
                st[i], md[i] = path, med
        out[ch] = dict(r, strokes=st, medians=md)
    return out, sorted(errs, reverse=True)
