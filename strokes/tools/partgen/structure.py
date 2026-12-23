#!/usr/bin/env python3
"""The parts of every character: one table, strokes/tools/partgen/structure.tsv, that the drawings, the app and the website share.

    structure.py propose    rebuild the table from the two earlier sources (dictionary IDS and the drawings' own layouts)
    structure.py own        which strokes belong to each part -> owned.pkl

A row is a character and its structure (an ideographic description sequence; empty when it is not taken apart).
Rules of the proposal, in order:
  1. a decision in structure-decisions.tsv
  2. radicals and their forms stay whole
  3. the dictionary's sequence when its parts add up to the strokes drawn, else the drawings' own layout when that does,
     else the dictionary's
  4. one name for one shape: ALIAS; 衣 written around something is 衣, not 亠 and 𧘇
"""
from __future__ import annotations

import argparse
import collections
import json
import pickle
import sqlite3
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from assign import ARITY, parse_ids  # noqa: E402

OUT = HERE.parents[1] / "build/partgen"
TABLE, DECIDED = HERE / "structure.tsv", HERE / "structure-decisions.tsv"
ALIAS = {"㇒": "丿", "𡭔": "小", "𫩠": "尚", "𰁜": "亦", "⺝": "月", "𫜹": "彐", "⺕": "彐", "𰆊": "卩", "𠘧": "几", "𤣩": "王",
         "⺶": "羊", "⺤": "爫", "⺫": "罒"}


def flat(t):
    return [t] if isinstance(t, str) else [x for k in t[1] for x in flat(k)]


def text(t):
    return t if isinstance(t, str) else t[0] + "".join(map(text, t[1]))


def tree(ids, inner=None):
    def conv(t):
        if t[0] == "leaf":
            return (inner and inner(t[1])) or ALIAS.get(t[1], t[1])
        kids = [conv(k) for k in t[2]]
        if t[1] == "⿳" and kids[0] == "亠" and kids[2] == "𧘇":
            return ("⿴", ["衣", kids[1]])
        return (t[1], kids)
    return conv(parse_ids(ids)) if ids else None


def read_table(path=TABLE):
    rows = {}
    for line in path.read_text().splitlines():
        if line and line[0] != "#":
            c, ids = line.split("\t")[:2]
            rows[c] = ids
    return rows


def fixed_strokes(path=DECIDED):
    """{character: strokes of each part} for the decisions that name them."""
    out = {}
    for line in path.read_text().splitlines():
        f = line.split("\t")
        if line[:1] != "#" and len(f) == 3:
            out[f[0]] = [[i for r in part.split(",") for a, _, b in [r.partition("-")] for i in range(int(a) - 1, int(b or a))]
                         for part in f[2].split(" ")]
    return out


def of_layout(layout):
    """The drawings' own top split, down to the first parts that are characters."""
    if not layout[0]:
        return None

    def go(t):
        if len(t[2]) == 1 and t[2] not in "？?":
            return ALIAS.get(t[2], t[2])
        if t[0]:
            return (t[0].lstrip("~"), [go(k) for k in t[1]])
        try:
            return tree(t[2])
        except ValueError:
            return t[2]
    return (layout[0].lstrip("~"), [go(k) for k in layout[1]])


def propose(state, db):
    rows = {c: (i, json.loads(p or "[]"), n) for c, i, p, n in
            sqlite3.connect(db).execute("select ch, ids, parts, strokes from decomp")}
    rec = {**state["extra"], **state["base"]}
    count = lambda c: len(rec[c]["strokes"]) if c in rec else (rows.get(c) or (0, 0, None))[2]  # noqa: E731
    inner = lambda c: tree(rows[c][0], inner) if c.startswith("&U-s") and rows[c][0] else None  # noqa: E731

    def total(t):
        n = [count(c) for c in flat(t)]
        return None if None in n else sum(n)

    decided = read_table(DECIDED)
    out, how, odd = {}, collections.Counter(), []
    for c in sorted(set(rows) | set(state["chars"])):
        if c.startswith("&"):
            continue
        if c in decided:
            out[c] = "" if decided[c] == "=" else decided[c]
            how["decided"] += 1
            continue
        try:
            d = tree(rows[c][0], inner) if c in rows else None
        except ValueError:
            d = None
        lay = of_layout(state["chars"][c]["layout"]) if c in state["chars"] else None
        n = len(rec[c]["strokes"]) if c in rec else None
        pick = d
        if d is None:
            how["whole"] += 1
        elif n is None or total(d) == n:
            how["dictionary"] += 1
        elif lay and total(lay) == n and sorted(flat(lay)) != sorted(flat(d)):
            pick, _ = lay, how.update(["drawings"])
        else:
            how["dictionary, strokes do not add up"] += 1
            odd.append((c, text(d), total(d), n))
        if pick and c in flat(pick):
            pick = None
        out[c] = text(pick) if pick else ""
    for c in out:                                            # a compatibility code point is the character it stands for
        same = unicodedata.normalize("NFKC", c)
        if same in out and same != c and not "\u2e80" <= c <= "\u2fdf":
            out[c] = out[same]
    TABLE.write_text("# character\tstructure (see structure.py)\n" + "".join(f"{c}\t{i}\n" for c, i in sorted(out.items())))
    print(len(out), dict(how))
    return odd


# ---- strokes for the parts ---------------------------------------------------------------------

def leaves(t):
    if not t[0] and t[1] and not isinstance(t[1][0], tuple):
        return list(t[1][0])
    return [s for k in t[1] for s in leaves(k)]


class Owner:
    """Which strokes of a character make each of its parts."""

    def __init__(self, state, table):
        from standard import fit_error, shape
        self.chars, self.rec = state["chars"], {**state["extra"], **state["base"]}
        self.table, self.fit, self.shape = table, fit_error, shape
        places = collections.defaultdict(list)
        for c, i in self.chars.items():
            if c not in state["base"]:
                continue
            for t in self.nodes(i["layout"]):
                if t[2] and t[2] != c:
                    places[ALIAS.get(t[2], t[2]), len(leaves(t))].append((not state["hsk"].get(c), c, sorted(leaves(t))))
        self.places, self.refs, self.fixed = places, {}, fixed_strokes()

    def nodes(self, t):
        yield t
        if t[0]:
            for k in t[1]:
                yield from self.nodes(k)

    def ref(self, label, n):
        """Shapes of a part with n strokes: on its own and as it sits in other characters."""
        if (label, n) not in self.refs:
            out = [self.shape(self.rec[label], list(range(n)))[0]] if label in self.rec and len(self.rec[label]["strokes"]) == n else []
            out += [self.shape(self.rec[c], idx)[0] for _, c, idx in sorted(self.places.get((label, n), ()))[:: max(1, len(self.places.get((label, n), ())) // 24)]]
            self.refs[label, n] = out
        return self.refs[label, n]

    def drawn(self, label):
        """Stroke counts the part is drawn with, most usual first."""
        n = collections.Counter()
        if label in self.rec:
            n[len(self.rec[label]["strokes"])] += 3
        for (l, k), v in self.places.items() if label not in self._counts else ():
            self._counts[l][k] += len(v)
        n.update(self._counts.get(label, {}))
        return [k for k, _ in n.most_common()]

    _counts = collections.defaultdict(collections.Counter)

    def by_layout(self, c, want):
        """From the drawing's own layout, when it has these very parts."""
        got = []

        def go(t, top=False):
            l = ALIAS.get(t[2], t[2])
            if not top and l in want and (not t[0] or l not in ("",)):
                got.append((l, sorted(leaves(t))))
            elif t[0]:
                for k in t[1]:
                    go(k)
            else:
                got.append((l, sorted(leaves(t))))
        go(self.chars[c]["layout"], True)
        if [l for l, _ in got] == want:
            return [s for _, s in got]
        if sorted(l for l, _ in got) == sorted(want):
            pool = collections.defaultdict(list)
            for l, s in got:
                pool[l].append(s)
            return [pool[l].pop(0) for l in want]
        return None

    def solve(self, c, t):
        """By shape. -> strokes per part and how far the worst part is from anything known (None: no way found)."""
        from assign import T, solve
        from fit_experiment import bbox
        rec = self.rec[c]
        n, want = len(rec["strokes"]), flat(t)
        if not self._counts:
            for (l, k), v in self.places.items():
                self._counts[l][k] += len(v)
        known = [self.drawn(l)[:4] if l[0] != "&" else [] for l in want]
        best = None
        import itertools
        ways = set(w for w in itertools.product(*[k or [None] for k in known]) if None not in w and sum(w) == n)
        # a part nobody has drawn (often one without a code point) takes the strokes the others leave
        rest = [i for i, k in enumerate(known) if not k] or range(len(want))
        for w in list(ways) or [w for i in rest for w in [tuple(
                n - sum((known[j] or [1])[0] for j in range(len(want)) if j != i) if k == i else (known[k] or [1])[0] for k in range(len(want)))] if w[i] > 0]:
            it = iter(w)

            def build(u):
                if isinstance(u, str):
                    return T(u, next(it))
                kids = [build(k) for k in u[1]]
                return T(text(u), sum(k.count for k in kids), u[0], kids)

            def score(label, idx):
                r = self.ref(label, len(idx))
                if not r:
                    return 45.0
                norm, dims, _ = self.shape(rec, idx)
                return float(min(self.fit(x, norm[None], dims[None])[0] for x in r))
            root = build(t)
            err, parts, _ = solve(root, rec, lambda node: not node.children, score, lambda idx: bbox(rec, idx), with_layout=True)
            # solve() sorts by first stroke: back to the order of the structure
            pool = collections.defaultdict(list)
            for l, _, idx in parts:
                pool[l, len(idx)].append(sorted(idx))
            got = [pool[l, k].pop(0) if pool[l, k] else None for l, k in zip(want, w)]
            if None in got:
                continue
            worst = max(score(l, i) for l, i in zip(want, got))
            if best is None or err < best[0]:
                best = err, got, worst
        return best and best[1:]

    def of(self, c):
        """-> (structure, [(label, strokes)], how, doubt)"""
        ids, n = self.table.get(c, ""), len(self.rec[c]["strokes"])
        t = tree(ids) if ids else None
        if t is None:
            return "", [(c, list(range(n)))], "whole", 0
        want = flat(t)
        got = self.fixed.get(c) or self.by_layout(c, want)
        if got and c not in self.fixed and any(l[0] == "&" for l in want):    # a piece without a code point: an old layout
            if any(l[0] != "&" and len(s) != (self.drawn(l) or [len(s)])[0] for l, s in zip(want, got)):   # may have left it
                got = None                                                    # one stroke and given the rest to its neighbour
        if got and sorted(s for g in got for s in g) == list(range(n)):
            return t[0], list(zip(want, got)), "layout", 0
        got = self.solve(c, t)
        if not got:
            return "", [(c, list(range(n)))], "failed", 99
        return t[0], list(zip(want, got[0])), "shape", got[1]


def regroup(row, kids, table, records, leaves_of):
    """Put the parts into a finished row (compose.py): q and Q are the direct children, p and P the smallest parts.
    A smallest part never lies in two children: where a drawing does (千 in 我 = 手 戈), it is cut there.
    kids: (structure, [(label, strokes)]); leaves_of(character) -> its own smallest parts [(label, strokes)]."""
    op, kids = kids
    n = len(row["g"])
    raw, drawn = row.get("d", row["p"]), row.get("D", row["P"])
    q = [0] * n
    for k, (_, S) in enumerate(kids):
        for i in S:
            q[i] = k
    row.update(op=op, q=q, Q=[{"l": l, "op": table.get(l, "")[:1] if len(kids) > 1 else ""} for l, _ in kids])
    owner, labels = list(row["p"]), [dict(x) for x in row["P"]]
    out, name = [None] * n, {}
    for k, (label, S) in enumerate(kids):
        S = sorted(S)
        mine = {owner[i] for i in S}
        cut = any(q[i] != k for i in range(n) if owner[i] in mine)
        cut = cut or any(labels[o]["l"] == row["c"] for o in mine)     # placed by hand (extend.py): the pieces have no names
        if not table.get(label) or len(kids) == 1:           # not taken apart any further
            for i in S:
                out[i] = (k, 0)
            name[k, 0] = label
        elif cut:
            own = leaves_of(label) if label in records and len(records[label]["strokes"]) == len(S) else [(label, range(len(S)))]
            if any(l == label for l, _ in own):
                own = [(label, range(len(S)))]
            for j, (l, idx) in enumerate(own):
                name[k, j] = l
                for i in idx:
                    out[S[i]] = (k, j)
        else:
            known = {}                                       # the same pieces have the names the child gives them
            if label in records and len(records[label]["strokes"]) == len(S):
                known = {frozenset(S[i] for i in idx): l for l, idx in leaves_of(label) if l != label}
            for o in mine:
                piece = frozenset(i for i in S if owner[i] == o)
                l = label if len(mine) == 1 else known.get(piece, labels[o]["l"])
                own = flat(tree(table[label]))
                if l == label and len(own) == len(mine):     # named after the whole child: the table knows better
                    l = own[sorted(mine, key=lambda j: min(i for i in S if owner[i] == j)).index(o)]
                name[k, 1000 + o] = ALIAS.get(l, l)
                for i in piece:
                    out[i] = (k, 1000 + o)
    keys = list(dict.fromkeys(out))
    row["p"] = [keys.index(x) for x in out]
    if all(len({(raw[i]) for i in range(n) if out[i] == key}) == 1 for key in keys):
        row["P"] = [{**drawn[raw[out.index(key)]], "l": name[key]} for key in keys]
    else:
        row["P"] = [{**(drawn[raw[out.index(key)]] if len({raw[i] for i in range(n) if out[i] == key}) == 1 else
                        {"k": "group", "f": row["c"], "e": 0.0}), "l": name[key]} for key in keys]
    row.update(d=raw, D=drawn)
    if row["p"] == raw and [x["l"] for x in row["P"]] == [x["l"] for x in drawn]:
        row.pop("d"), row.pop("D")


DICTIONARY = HERE.parents[3] / "shenzhen-dictionary/pipeline/strokes/parts.tsv"


def finished():
    for f in sorted((OUT / "explorer/d").glob("*.json"), key=lambda p: int(p.stem)):
        yield from json.loads(f.read_text())


def export():
    """The parts and stroke count of every finished drawing, for the dictionary and the website."""
    table = read_table()
    rows = sorted((r["c"], len(r["g"]), table[r["c"]]) for r in finished())
    DICTIONARY.write_text("# Written by strokes/tools/partgen/structure.py export in the stroke library. Do not edit: change\n"
                          "# structure-decisions.tsv there. Columns: character, strokes as drawn, parts (empty: not divided).\n"
                          + "".join(f"{c}\t{n}\t{ids}\n" for c, n, ids in rows))
    print(DICTIONARY, len(rows))


def radical(r, strokes, names):
    """Which strokes of a finished row are the radical. The part that carries its name, where the strokes marked
    earlier (often by eye, on another drawing) are missing or cut across the parts."""
    rad = set(strokes or ())
    if rad and any(rad <= {i for i, q in enumerate(r["q"]) if q == k} for k in range(len(r["Q"]))):
        return sorted(rad)
    named = [{i for i, q in enumerate(r[own]) if q == k} for own, parts in (("q", "Q"), ("p", "P"))
             for k, p in enumerate(r[parts]) if p["l"] in names]
    return sorted(max(named, key=lambda s: len(s & rad)) if named else rad)


def check():
    """Every finished drawing shows exactly the parts of the table, each drawn, none across two children."""
    table, bad, n = read_table(), collections.defaultdict(list), 0
    for r in finished():
        c, n = r["c"], n + 1
        want = [k if isinstance(k, str) else text(k) for k in flat(tree(table[c]))] if table[c] else None
        if want and [q["l"] for q in r["Q"]] != want:
            bad["children unlike the table"].append(c)
        if not want and len(r["Q"]) != 1:
            bad["divided, but whole in the table"].append(c)
        if set(r["q"]) != set(range(len(r["Q"]))) or set(r["p"]) != set(range(len(r["P"]))):
            bad["a part without strokes"].append(c)
        if len(r["P"]) > 1 and c in [p["l"] for p in r["P"]]:
            bad["its own smallest part"].append(c)
        size = collections.Counter(r["q"])
        if any(p["l"] == r["Q"][k]["l"] and r["p"].count(o) != size[k]
               for o, p in enumerate(r["P"]) for k in {q for x, q in zip(r["p"], r["q"]) if x == o}):
            bad["a piece named after the whole part"].append(c)
        if len(set(zip(r["p"], r["q"]))) != len(r["P"]):
            bad["a part across two children"].append(c)
        if len(r["Q"]) > 1 and any(q["l"] == c for q in r["Q"]):
            bad["its own part"].append(c)
        if not len(r["p"]) == len(r["q"]) == len(r["g"]):
            bad["strokes without a part"].append(c)
    print(n, "drawings;", {k: len(v) for k, v in bad.items()} or "all agree with the parts table")
    for k, v in bad.items():
        print(" ", k, "".join(v[:60]))
    sys.exit(bool(bad))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=("propose", "own", "export", "check"))
    ap.add_argument("--db", type=Path, default=HERE.parents[3] / "shenzhen-dictionary/work/partgen/structure/ids-before.db")
    a = ap.parse_args()
    if a.step in ("export", "check"):
        return (export if a.step == "export" else check)()
    state = pickle.loads((OUT / "state.pkl").read_bytes())
    if a.step == "propose":
        odd = propose(state, a.db)
        print(len(odd), "do not add up:", "  ".join(f"{c} {i} {t}/{n}" for c, i, t, n in odd[:400]))
    else:
        o = Owner(state, read_table())
        got = {c: o.of(c) for c in state["chars"]}
        (OUT / "owned.pkl").write_bytes(pickle.dumps(got))
        print(collections.Counter(v[2] for v in got.values()))
        print("doubtful:", " ".join(f"{c}{v[3]:.0f}" for c, v in sorted(got.items(), key=lambda x: -x[1][3]) if v[3] > 30))


if __name__ == "__main__":
    main()
