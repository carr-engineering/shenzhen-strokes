#!/usr/bin/env python3
"""Regression checks for the local standard.py state and compose.py explorer."""
import json
import math
import pickle
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from assign import _strokes  # noqa: E402
from build_components import load_corpus  # noqa: E402
from colour import mappings  # noqa: E402
from constraints import check_tree  # noqa: E402
from extend import READ_OFF  # noqa: E402

OUT = HERE.parents[1] / "build/partgen"


def check_axis(ch, tree, medians):
    op, kids, _ = tree
    if not op:
        return
    axis = op.lstrip("~")
    if axis in ("⿰", "⿲", "⿱", "⿳"):
        horizontal = axis in ("⿰", "⿲")
        centers = []
        for child in kids:
            pts = [x if horizontal else -y for s in _strokes(child) for x, y in medians[s]]
            centers.append(sum(pts) / len(pts))
        if any(x >= y for x, y in zip(centers, centers[1:])):
            raise ValueError(f"{ch}: {op} children out of spatial order")
    for child in kids:
        check_axis(ch, child, medians)


def owners(groups, n):
    result = [None] * n
    for k, strokes in enumerate(groups):
        if not strokes:
            raise ValueError("empty part")
        for i in strokes:
            if not 0 <= i < n or result[i] is not None:
                raise ValueError(f"invalid or duplicate stroke {i}")
            result[i] = k
    if None in result:
        raise ValueError("unassigned stroke")
    return result


def main():
    state = pickle.loads((OUT / "state.pkl").read_bytes())
    rows = state["chars"]
    copies = state.get("copies") or {}                       # code points that share another character's drawing
    records = state["extra"] | (state.get("base") or load_corpus()[0])
    display = mappings(state)
    if rows.keys() & copies.keys() or not rows.keys() | copies.keys() == records.keys() == display.keys():
        raise ValueError("state coverage mismatch")
    explorer = OUT / "explorer"
    index = json.loads((explorer / "index.json").read_bytes())["chars"]
    seen, finished = [], {}
    for shard in sorted((explorer / "d").glob("*.json"), key=lambda p: int(p.stem)):
        for row in json.loads(shard.read_bytes()):
            ch = row["c"]
            seen.append((ch, int(shard.stem)))
            finished[ch] = row
            if ch in copies:                                 # they come last, after the drawings they share
                if row != {**finished[copies[ch]], "c": ch}:
                    raise ValueError(f"{ch}: unlike {copies[ch]}, whose drawing it shares")
                continue
            info = rows[ch]
            rec = records[ch]
            n = len(rec["strokes"])
            tree = info["layout"]
            if ch not in READ_OFF and len(row["Q"]) > 1:     # placed piece by piece, or whole: no layout
                check_tree(ch, tree)
                check_axis(ch, tree, rec["medians"])
            n_kids = len(row["Q"])                           # which parts: structure.py check
            if owners([[i for i, k in enumerate(row["q"]) if k == j] for j in range(n_kids)], n) != row["q"]:
                raise ValueError(f"{ch}: a direct part without strokes")
            parts = info["parts"]
            drawn = owners([p["idx"] for p in parts], n)
            if (drawn != row.get("d", row["p"]) or len(row["o"]) != n or len(row["g"]) != n
                    or [p["label"] for p in parts] != [p["l"] for p in row.get("D", row["P"])]):
                raise ValueError(f"{ch}: fitted parts changed in explorer")
            for p in parts:
                src = records[p["from"]]
                if (len(p["idx"]) != len(p["sidx"]) or len(set(p["sidx"])) != len(p["idx"])
                        or any(not 0 <= i < len(src["strokes"]) for i in p["sidx"])
                        or not all(math.isfinite(v) for v in p["box"] + [p["err"]])):
                    raise ValueError(f"{ch}: invalid donor")
            if list(dict.fromkeys(row["p"])) != list(range(len(row["P"]))) or len(row["p"]) != n:
                raise ValueError(f"{ch}: inconsistent smallest parts")
    if seen != [(r[0], r[-1]) for r in index] or len(finished) != len(seen) or finished.keys() != rows.keys() | copies.keys():
        raise ValueError("duplicate, missing or misplaced explorer records")
    print(len(seen), "records validated")


if __name__ == "__main__":
    main()
