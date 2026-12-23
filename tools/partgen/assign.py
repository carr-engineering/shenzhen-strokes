"""Match a character's parts to its strokes by shape.

A decomposition says which parts a character has; the strokes each part owns come from AnimCJK's
stroke order, which is not always ours (亾: AnimCJK writes 𠃊 first, our drawing writes 人 first),
and characters without an AnimCJK entry have only an IDS (倫 = ⿰亻侖). solve() tries the ways a
part's strokes can sit in the writing order: blocks in each order, and for two parts one wrapped
around the other (国, 乘). Each candidate is scored by how well every part's library drawings fit
its strokes, plus a penalty when parts are not where the operator puts them (⿰ left of, ⿱ above).
"""
from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field

import numpy as np

ALT_COUNT = {"艹": 4, "辶": 4, "⻌": 4}   # traditional forms drawn with one more stroke
UNKNOWN = 30.0        # score of a part the library has no drawing for
LAYOUT = 40.0         # penalty for a part on the wrong side of its operator
ARITY = {c: 2 for c in "⿰⿱⿴⿵⿶⿷⿸⿹⿺⿻⿼⿽"} | {"⿲": 3, "⿳": 3}
TOKEN = re.compile(r"&[^;]+;|.", re.S)


@dataclass(eq=False)
class T:
    label: str
    count: int
    op: str = ""
    children: list["T"] = field(default_factory=list)


# ---- trees ---------------------------------------------------------------------------------

def from_acjk(node, strokes_fn, display_label):
    """Generic tree from an AnimCJK parse; the pieces of a split component become one child."""
    kids, seen = [], {}
    for c in node.children:
        k = c.identity()
        sub = from_acjk(c, strokes_fn, display_label)
        if c.split and k in seen:
            prev = seen[k]
            prev.count += sub.count
            prev.children = []
            continue
        if c.split:
            sub.children = []
        seen[k] = sub
        kids.append(sub)
    return T(display_label(node), len(strokes_fn(node)), node.idc or "", kids)


def acjk_layout(root, strokes_fn, label_fn, rec=None):
    """Layout tree (op, [child trees], label) of an AnimCJK parse; a leaf is ("", [strokes], label).
    An operator with a split child (禾 … 禾 around 北) is marked "~op": its parts interleave."""
    # A split may resume *outside* its original parent (成, 年, 柬).
    # Attach its continuation to the first path, retaining the actual stroke index.
    chains = []
    parents = {}
    for path in strokes_fn(root):
        chain = []
        for node in path:
            if node.split:
                chain = list(parents.setdefault(node.identity(), tuple(chain)))
            chain.append(node)
        chains.append(chain)

    def build(node, S, depth):
        groups, order = {}, []
        own = []
        for s in S:
            ch = chains[s]
            if len(ch) <= depth:
                own.append(s)
                continue
            k = ch[depth].identity()
            if k not in groups:
                groups[k] = []
                order.append((k, ch[depth]))
            groups[k].append(s)
        if not order or own:
            return ("", [sorted(S)], label_fn(node))

        if len(order) == 1:
            return build(order[0][1], groups[order[0][0]], depth + 1)
        split = any(n.split for _, n in order)
        kids = [build(n, groups[k], depth + 1) for k, n in order]
        if (node.idc or "") in SIDES and len(kids) == 2:
            kids = frame_first(kids, rec)
        return (("~" if split else "") + (node.idc or ""), kids, label_fn(node))

    return build(root, list(range(len(chains))), 0)


def parse_ids(text):
    toks = TOKEN.findall(text or "")
    pos = 0

    def item():
        nonlocal pos
        if pos >= len(toks):
            raise ValueError("short IDS")
        t = toks[pos]; pos += 1
        if t in ARITY:
            return ("op", t, [item() for _ in range(ARITY[t])])
        if t in "⿾⿿〾？?":
            raise ValueError("unsupported IDS")
        return ("leaf", t)

    tree = item()
    if pos != len(toks):
        raise ValueError("trailing IDS")
    return tree


def from_ids(ch, ids_of, count_of, stop, depth=0):
    """Generic tree from IDS rows, expanded until stop(label) (a known library part)."""
    n = count_of(ch)
    if n is None:
        return None
    node = T(ch, n)
    text = ids_of(ch)
    if depth > 8 or not text or (depth and stop(ch)):
        return node
    try:
        tree = parse_ids(text)
    except ValueError:
        return node
    if tree[0] == "leaf":
        return node
    built = _build(tree, ids_of, count_of, stop, depth)
    if built is not None and built.count != n:
        _widen(built, n - built.count)
    if built is None or built.count != n:
        return node
    built.label = ch
    return built


def _widen(node, k):
    """Use the longer traditional form of up to k parts (蓮 = ⿱艹連 drawn with a 4-stroke 艹)."""
    if k <= 0:
        return 0
    if not node.children:
        if node.label in ALT_COUNT and node.count < ALT_COUNT[node.label]:
            node.count = ALT_COUNT[node.label]
            return 1
        return 0
    done = 0
    for c in node.children:
        done += _widen(c, k - done)
    node.count = sum(c.count for c in node.children)
    return done


def _build(t, ids_of, count_of, stop, depth):
    if t[0] == "leaf":
        return from_ids(t[1], ids_of, count_of, stop, depth + 1)
    kids = [_build(c, ids_of, count_of, stop, depth) for c in t[2]]
    if any(k is None for k in kids):
        return None
    return T("".join([t[1]] + [k.label for k in kids]), sum(k.count for k in kids), t[1], kids)


# ---- solving -------------------------------------------------------------------------------

def solve(root, rec, leaf_fn, score_fn, box_fn, cap=4000, with_layout=False):
    """Best [(label, slot, [stroke indexes])] for the tree over all of rec's strokes, and its score
    (stroke-weighted mean part score). leaf_fn(node) -> bool, score_fn(label, idx) -> float.
    with_layout also returns the layout tree: (op, [child trees], label) with a leaf as ("", [strokes], label)."""
    memo = {}
    budget = [cap]

    def best(node, S, slot):
        key = (id(node), S)
        if key in memo:
            return memo[key]
        budget[0] -= 1
        if not node.children or leaf_fn(node) or budget[0] < 0 or len(S) == 0 \
                or sum(c.count for c in node.children) != len(S):
            out = (score_fn(node.label, list(S)) * len(S), [(node.label, slot, list(S))], ("", [list(S)], node.label))
            memo[key] = out
            return out
        counts = [c.count for c in node.children]
        cands = []
        for perm in itertools.permutations(range(len(counts))):
            parts, at = [None] * len(counts), 0
            for i in perm:
                parts[i] = S[at: at + counts[i]]
                at += counts[i]
            cands.append(parts)
        if len(counts) == 2:
            for a in (0, 1):
                b, na, nb = 1 - a, counts[a], counts[1 - a]
                for j in range(1, na):
                    parts = [None, None]
                    parts[a] = S[:j] + S[j + nb:]
                    parts[b] = S[j: j + nb]
                    cands.append(parts)
        result = None
        for parts in cands:
            total, leaves, kids = layout(node.op, parts), [], []
            for i, (c, p) in enumerate(zip(node.children, parts)):
                s, lv, ly = best(c, tuple(p), (node.op, i))
                total += s
                leaves += lv
                kids.append(ly)
            if result is None or total < result[0]:
                # an operator whose parts interleave in the writing order (one wrapped around the
                # other) is kept in the tree but marked so spacing leaves it alone
                at_ = {v: k for k, v in enumerate(S)}
                contiguous = all([at_[v] for v in p] == list(range(at_[p[0]], at_[p[0]] + len(p))) for p in parts if len(p))
                result = (total, leaves, (node.op if contiguous else "~" + node.op, kids, node.label))
        memo[key] = result
        return result

    def layout(op, parts):
        if op not in "⿰⿱⿲⿳⿴⿵⿶⿷⿸⿹⿺" or any(len(p) == 0 for p in parts):
            return 0.0
        boxes = [box_fn(list(p)) for p in parts]
        cx = [(b[0] + b[1]) / 2 for b in boxes]
        cy = [(b[2] + b[3]) / 2 for b in boxes]
        pen = 0.0
        if op in "⿰⿲":
            pen = sum(LAYOUT for a, b in zip(cx, cx[1:]) if a >= b)
        elif op in "⿱⿳":
            pen = sum(LAYOUT for a, b in zip(cy, cy[1:]) if a <= b)      # y up: top part is higher
        elif len(boxes) == 2:
            o, i = boxes
            if not (o[0] - 30 <= cx[1] <= o[1] + 30 and o[2] - 30 <= cy[1] <= o[3] + 30):
                pen = LAYOUT
        return pen * sum(map(len, parts))

    S = tuple(range(len(rec["strokes"])))
    total, leaves, tree = best(root, S, ("", 0))
    leaves.sort(key=lambda lv: lv[2][0])
    if with_layout:
        return total / len(S), leaves, tree
    return total / len(S), leaves


def leaf_score(refs, fit_error, shape, rec):
    """score_fn for solve(): the best fit of any library drawing of the part (label, count)."""
    def score(label, idx):
        ref = refs.get((label, len(idx)))
        if not ref:
            return UNKNOWN
        norm, dims, _ = shape(rec, idx)
        return float(min(fit_error(r, norm[None], dims[None])[0] for r in ref))
    return score


# ---- geometric repair ----------------------------------------------------------------------

SIDES = {"⿴": "LRTB", "⿵": "LRT", "⿶": "LRB", "⿷": "LTB", "⿸": "LT", "⿹": "RT", "⿺": "LB"}


def _points(rec, S):
    return np.asarray([p for s in S for p in rec["medians"][s]], float)


def frame_first(kids, rec):
    """AnimCJK lists an enclosure's parts in writing order (⿺壬廴); put the frame first: the
    part whose centreline box is the larger."""
    if rec is None:
        return kids
    def area(k):
        p = _points(rec, _strokes(k))
        return float(np.prod(p.max(axis=0) - p.min(axis=0))) if len(p) else 0.0
    return kids if area(kids[0]) >= area(kids[1]) else [kids[1], kids[0]]


def violation(op, sets, rec, margin=12.0, interior=40.0):
    """0 when the strokes sit where op puts them; otherwise the share of misplaced centreline points."""
    if any(len(x) == 0 for x in sets):
        return 1.0
    pts = [_points(rec, x) for x in sets]
    if op in "⿰⿲⿱⿳":
        ax = 0 if op in "⿰⿲" else 1
        bad = 0.0
        for a, b in zip(pts, pts[1:]):
            if ax == 1:               # y is up: the first part is the higher one
                a, b = -a, -b
            ca, cb = np.median(a[:, ax]), np.median(b[:, ax])
            if ca >= cb:
                return 1.0
            mid = (ca + cb) / 2
            bad = max(bad, float((a[:, ax] > mid + margin).mean() + (b[:, ax] < mid - margin).mean()) / 2)
        return bad
    if op in SIDES and len(sets) == 2:
        outer = pts[0]
        x0, y0 = outer.min(axis=0)
        x1, y1 = outer.max(axis=0)
        stray = 0
        for s in sets[1]:                      # an enclosed stroke reaching the frame's edge
            q = np.asarray(rec["medians"][s], float)
            out = np.zeros(len(q), bool)
            for side in SIDES[op]:
                out |= {"L": q[:, 0] < x0 + margin, "R": q[:, 0] > x1 - margin,
                        "B": q[:, 1] < y0 + margin, "T": q[:, 1] > y1 - margin}[side]
            stray += out.mean() > 0.5
        lost = 0
        for s in sets[0]:                      # a frame stroke far from every edge of the frame
            q = np.asarray(rec["medians"][s], float)
            d = np.minimum.reduce([q[:, 0] - x0, x1 - q[:, 0], q[:, 1] - y0, y1 - q[:, 1]])
            lost += d.min() > max(interior, 0.08 * max(x1 - x0, y1 - y0))
        return stray / len(sets[1]) + lost / len(sets[0])
    return 0.0


def _strokes(t):
    if not t[0] and t[1] and not isinstance(t[1][0], tuple):
        return list(t[1][0])
    return [s for k in t[1] for s in _strokes(k)]


def _remap(t, m):
    if not t[0] and t[1] and not isinstance(t[1][0], tuple):
        return (t[0], [sorted(m[s] for s in t[1][0])], t[2])
    return (t[0], [_remap(k, m) for k in t[1]], t[2])


def repair(layout, rec, score_fn=None, limit=0.12, weight=40.0):
    """Fix enclosures whose frame is closed after what it encloses (鹵: the bottom stroke of the frame
    is written after the dots inside), which a split by writing order gets wrong. At each enclosure
    whose strokes do not sit inside their frame, try the frame wrapped around the enclosed part and
    keep it when the parts' library drawings plus the geometry fit clearly better.
    -> (layout, {old: new stroke}, [(label, op, before, after)])."""
    perm = {s: s for s in range(len(rec["strokes"]))}
    fixed = []
    score_fn = score_fn or (lambda label, idx: 0.0)

    def cost(base, labels, sets):
        n = sum(map(len, sets))
        fit = sum(score_fn(l, list(x)) * len(x) for l, x in zip(labels, sets)) / n
        return fit + weight * violation(base, sets, rec)

    def visit(t):
        op, kids, label = t
        if not op or not kids or not isinstance(kids[0], tuple):
            return t
        base = op.lstrip("~")
        sets = [_strokes(k) for k in kids]
        # only full frames close after their contents (囗 鹵 and 匚): ⿸ ⿹ ⿵ ⿶ ⿺ never do
        if not op.startswith("~") and base in "⿴⿷" and len(sets) == 2 and all(sets) \
                and violation(base, sets, rec) > limit:
            labels = [k[2] for k in kids]
            S = sorted(s for x in sets for s in x)
            no, ni = len(sets[0]), len(sets[1])
            cands = [[S[:j] + S[j + ni:], S[j: j + ni]] for j in range(1, no)]
            now = cost(base, labels, sets)
            best = min(cands, key=lambda c: cost(base, labels, c), default=None)
            if best is not None and cost(base, labels, best) < now - 5 \
                    and violation(base, best, rec) <= limit:
                m = {}
                for old, new in zip(sets, best):
                    m.update(zip(sorted(old), sorted(new)))
                kids = [_remap(k, m) for k in kids]
                fixed.append((label, base, round(now, 1), round(cost(base, labels, best), 1)))
                for s0, s1 in list(perm.items()):
                    if s1 in m:
                        perm[s0] = m[s1]
        return (op, [visit(k) for k in kids], label)

    out = visit(layout)
    return out, perm, fixed


__all__ = ["violation", "repair", "T", "acjk_layout", "from_acjk", "from_ids", "solve", "leaf_score", "UNKNOWN", "np"]
